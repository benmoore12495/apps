"""CRE property-level units from SEC EDGAR CMBS asset-level data (Form ABS-EE, Exhibit 102).

Every public CMBS trust files, monthly, one XML record per loan with its collateral properties:
name, address, ZIP, county, property type, sq ft/units, appraised value, occupancy (at
securitization and most recent), revenue/NOI, DSCR, note rate, balance, maturity, payment status
(current / 30 / 60 / 90+ / matured non-performing), special servicing transfer dates.

Pipeline:
  discover  -- scan the latest filing of every CMBS trust (~250 trusts, ~0.5-5MB each) and remember
               which trusts hold collateral in our counties/ZIPs  -> data/clean/cmbs_watchlist
  track     -- monthly: re-pull only watch-listed trusts (fast).  Discover again monthly-ish.
Each run appends a dated snapshot so we build our own loan-level history.

SEC fair-access: <=10 req/s and a User-Agent with contact info (SEC_USER_AGENT env var).
Coverage caveat: CMBS is ~15-20% of CRE debt. Bank/life-co/agency loans aren't here (see fdic.py).
"""
import datetime as dt
import os
import re
import time
import xml.etree.ElementTree as ET

import pandas as pd

from ..common import CFG, CLEAN, cached_download, exists, http_get, load, log, save, zip5

SEC = "https://www.sec.gov"
NAME_RE = re.compile(r"commercial mortgage|mortgage trust 20|mortgage securities trust|"
                     r"^(BANK|BANK5|BBCMS|BMO|BENCHMARK|COMM|CSAIL|CD|CFCRE|DBJPM|JPMBB|JPMCC|JPMDB|"
                     r"MSBAM|WFRBS|UBS|CGCMT|GSMS|3650R|WELLS FARGO COMMERCIAL|MORGAN STANLEY CAPITAL I)\b",
                     re.I)
EXCLUDE_RE = re.compile(r"auto|card|equipment|lease|student|receivable|residential|RMBS|sequoia|"
                        r"home loan|verus|towd point|flagstar|onslow|JP Morgan Mortgage Trust", re.I)
PAYMENT_STATUS = {"0": "Current", "A": "In grace", "B": "Late <30d", "1": "30-59d", "2": "60-89d",
                  "3": "90+d", "4": "Matured balloon (performing)", "5": "Matured balloon (non-performing)",
                  "6": "Non-performing", }
PROPERTY_TYPE = {"MF": "Multifamily", "OF": "Office", "RT": "Retail", "IN": "Industrial", "LO": "Lodging",
                 "MU": "Mixed use", "SS": "Self storage", "WH": "Warehouse", "MH": "Manufactured housing",
                 "HC": "Healthcare", "CH": "Coop housing", "SE": "Securities", "ZZ": "Missing", "98": "Other"}


def _ua():
    return {"User-Agent": os.environ.get("SEC_USER_AGENT", CFG["sec_user_agent_default"]),
            "Accept-Encoding": "gzip, deflate"}


def _sec_get(url, **kw):
    time.sleep(0.12)  # stay under 10 req/s
    return http_get(url, headers=_ua(), **kw)


def latest_cmbs_filings(days: int = 75) -> pd.DataFrame:
    """Latest ABS-EE filing per CMBS-looking trust over the last `days`."""
    today = dt.date.today()
    rows = []
    for d in {today, today - dt.timedelta(days=days)}:
        q = (d.month - 1) // 3 + 1
        url = f"{SEC}/Archives/edgar/full-index/{d.year}/QTR{q}/form.idx"
        p = cached_download(url, source="edgar_index", max_age_hours=12, headers=_ua())
        for line in open(p, encoding="latin-1"):
            if line.startswith("ABS-EE "):
                parts = re.split(r"\s{2,}", line.strip())
                if len(parts) >= 5:
                    rows.append(dict(company=parts[1], cik=parts[2], filed=parts[3], path=parts[4]))
    df = pd.DataFrame(rows)
    df = df[df["company"].str.contains(NAME_RE) & ~df["company"].str.contains(EXCLUDE_RE)]
    df["filed"] = pd.to_datetime(df["filed"])
    df = df[df["filed"] >= pd.Timestamp(today - dt.timedelta(days=days))]
    return df.sort_values("filed").groupby("cik").tail(1)


def _ex102_url(path: str):
    acc = path.rsplit("/", 1)[-1].replace(".txt", "")
    cik = path.split("/")[2]
    base = f"{SEC}/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
    items = _sec_get(f"{base}/index.json").json()["directory"]["item"]
    for it in items:
        n = it["name"].lower()
        if n.endswith(".xml") and "102" in n:
            size = int(it.get("size") or 0)
            return f"{base}/{it['name']}", size
    return None, 0


def _strip(tag):
    return tag.rsplit("}", 1)[-1]


def parse_ex102(path, keep_property) -> list[dict]:
    """Stream-parse EX-102; return one row per (loan, property) where keep_property(prop) is True."""
    rows = []
    for _, el in ET.iterparse(path, events=("end",)):
        if _strip(el.tag) != "assets":
            continue
        loan, props = {}, []
        for c in el:
            t = _strip(c.tag)
            if t == "property":
                props.append({_strip(p.tag): (p.text or "").strip() for p in c if len(p) == 0})
            elif len(c) == 0:
                loan[t] = (c.text or "").strip()
        # loan-level totals so a portfolio loan's balance can be allocated to each property
        def _f(x):
            try:
                return float(x)
            except (TypeError, ValueError):
                return 0.0
        loan["_loan_total_valuation"] = sum(_f(p.get("valuationSecuritizationAmount")) for p in props)
        loan["_loan_total_noi"] = sum(_f(p.get("mostRecentNetOperatingIncomeAmount")) for p in props)
        loan["_loan_n_properties"] = len(props)
        for p in props:
            if keep_property(p):
                rows.append({**loan, **p})
        el.clear()
    return rows


def _target_filter():
    counties = {v.lower() for v in CFG["counties"].values()}
    zips = CFG["zip_set"]

    def keep(p):
        if p.get("propertyState", "").upper() != CFG["state_abbr"]:
            return False
        z = re.sub(r"\D", "", p.get("propertyZip", ""))[:5].zfill(5)
        cty = p.get("propertyCounty", "").lower().replace(" county", "").strip()
        return z in zips or cty in counties
    return keep


def run(mode: str = "auto", max_file_mb: int = 120):
    filings = latest_cmbs_filings()
    wl = load("cmbs_watchlist") if exists("cmbs_watchlist") else pd.DataFrame(columns=["cik", "discovered_at"])
    watch = set(wl["cik"])
    last_disc = pd.to_datetime(wl["discovered_at"]).max() if "discovered_at" in wl and len(wl) else pd.Timestamp(0)
    # new trusts are issued every month, so re-scan everything roughly monthly
    discover = mode == "discover" or (mode == "auto" and (not watch or pd.Timestamp.now() - last_disc > pd.Timedelta(days=28)))
    todo = filings if discover else filings[filings["cik"].isin(watch)]
    log.info("CMBS: %s mode, %s trusts to scan", "discover" if discover else "track", len(todo))
    keep = _target_filter()
    rows, hits = [], set()
    for i, f in enumerate(todo.itertuples(), 1):
        try:
            url, size = _ex102_url(f.path)
            if not url or size > max_file_mb * 1e6:
                continue
            p = cached_download(url, source="edgar_ex102", max_age_hours=24 * 20, headers=_ua())
            got = parse_ex102(p, keep)
            for r in got:
                r.update(trust=f.company, cik=f.cik, filed=f.filed, ex102_url=url)
            if got:
                hits.add(f.cik)
                log.info("  [%s/%s] %s: %s target properties", i, len(todo), f.company, len(got))
            rows += got
            if discover:
                p.unlink(missing_ok=True)  # don't hoard GBs of XML for non-target trusts
        except Exception as e:  # noqa: BLE001
            log.warning("CMBS %s failed: %s", f.company, e)
    if discover:
        save(pd.DataFrame({"cik": sorted(hits | (watch & set(filings["cik"]))),
                           "discovered_at": pd.Timestamp.now().isoformat()}), "cmbs_watchlist")
    df = _normalize(pd.DataFrame(rows))
    save(df, "cmbs_loans")
    # append to history (dedup on trust/loan/property/reporting period)
    hist = load("cmbs_loans_history") if exists("cmbs_loans_history") else df.iloc[0:0]
    hist = pd.concat([hist, df]).drop_duplicates(
        ["cik", "assetNumber", "propertyName", "reportingPeriodEndDate"], keep="last")
    save(hist.drop(columns=["_loaded_at"], errors="ignore"), "cmbs_loans_history")


def _normalize(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    num = [c for c in df.columns if re.search(r"(Amount|Percentage|percentage|Number|Ratio)$", c)
           or c.startswith("_loan_")]
    for c in num:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in [c for c in df.columns if c.endswith("Date")]:
        df[c] = pd.to_datetime(df[c], format="%m-%d-%Y", errors="coerce")
    df["propertyZip5"] = zip5(df["propertyZip"])
    df["place"] = df["propertyZip5"].map(CFG["zips"])
    df["property_type"] = df["propertyTypeCode"].map(PROPERTY_TYPE).fillna(df["propertyTypeCode"])
    df["payment_status"] = df["paymentStatusLoanCode"].astype(str).map(PAYMENT_STATUS).fillna(df["paymentStatusLoanCode"])
    # rates in EX-102 are decimals (0.0425); express as percent
    for c in ("originalInterestRatePercentage", "reportPeriodInterestRatePercentage"):
        if c in df:
            df[c.replace("Percentage", "_pct")] = df[c] * 100
    for c in ("physicalOccupancySecuritizationPercentage", "mostRecentPhysicalOccupancyPercentage"):
        if c in df:
            df[c.replace("Percentage", "_pct")] = df[c] * 100
    return df
