"""Businesses-for-sale listings, loaded from files you drop in data/inbox/listings/ (gitignored).

Why files and not scraping: BizBuySell / BizQuest / BusinessesForSale have no public API and
their terms restrict automated collection, so this module only reads data you obtained legitimately:
  * CSV/XLSX exports from a paid aggregator (SMB Listings Pro, Kumo) or anything you compile by hand
  * saved-search ALERT EMAILS from BizBuySell/BizQuest/LoopNet saved as .eml/.html/.txt
    (or pulled from Gmail by a Claude session with the Gmail connector)
Column names are matched loosely (see SYNONYMS), so most exports load without editing.

Typical listing fields: title, location (city/county, rarely the business name), category,
asking price, cash flow (SDE), revenue, listing URL/ID, date. Listings are usually anonymised, which
is why matching to SBA borrowers in build.py is probabilistic (city + industry + size), not exact.
"""
from __future__ import annotations

import email
import html as htmlmod
import re
from email import policy
from pathlib import Path

import pandas as pd

from ..common import CFG, DATA, log, save, zip5

INBOX = DATA / "inbox" / "listings"

SYNONYMS = {
    "title": ["title", "listing_title", "headline", "name", "business_name", "listing_name"],
    "asking_price": ["asking_price", "askingprice", "price", "list_price", "listing_price", "asking"],
    "cash_flow": ["cash_flow", "cashflow", "sde", "seller_discretionary_earnings", "discretionary_earnings",
                  "owner_cash_flow"],
    "ebitda": ["ebitda"],
    "revenue": ["revenue", "gross_revenue", "gross_sales", "sales", "annual_revenue"],
    "city": ["city", "town"],
    "state": ["state", "st", "state_code"],
    "zip": ["zip", "zipcode", "zip_code", "postal_code"],
    "county": ["county"],
    "location": ["location", "address", "city_state", "market"],
    "category": ["category", "industry", "business_type", "sector", "type", "subcategory"],
    "url": ["url", "link", "listing_url", "source_url"],
    "listing_id": ["listing_id", "id", "ad_id", "listingid"],
    "listed_date": ["listed_date", "date_listed", "listing_date", "first_seen", "date_added", "date", "posted"],
    "source": ["source", "marketplace", "site", "platform"],
    "description": ["description", "summary", "details"],
    "real_estate": ["real_estate", "real_estate_included", "realestate"],
    "seller_financing": ["seller_financing", "owner_financing", "financing"],
    "established": ["established", "year_established", "year_founded", "founded"],
    "employees": ["employees", "num_employees", "staff"],
    "reason_for_selling": ["reason_for_selling", "reason"],
}


def money(v) -> float | None:
    """'$1.2M' -> 1200000; '$450,000' -> 450000; 'Not Disclosed' -> None."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lower().replace(",", "")
    m = re.search(r"\$?\s*(\d+(?:\.\d+)?)\s*(k|m|mm|million|thousand)?", s)
    if not m:
        return None
    x = float(m.group(1))
    mult = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6}.get(m.group(2) or "", 1)
    return x * mult


def _norm_cols(df: pd.DataFrame) -> pd.DataFrame:
    lower = {re.sub(r"[^a-z0-9]+", "_", c.lower()).strip("_"): c for c in df.columns}
    out = pd.DataFrame(index=df.index)
    for std, alts in SYNONYMS.items():
        for a in alts:
            if a in lower:
                out[std] = df[lower[a]]
                break
    return out


def _from_table(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path) if path.suffix.lower() in (".xlsx", ".xls") else pd.read_csv(path)
    out = _norm_cols(df)
    out["source_file"] = path.name
    return out


# --- alert emails -------------------------------------------------------------------------------
LISTING_URL = re.compile(r"https?://(?:www\.)?(bizbuysell|bizquest|businessesforsale|loopnet|dealstream|"
                         r"businessbroker)\.(?:com|net)/[^\s\"'<>)]+", re.I)
PRICE_RE = re.compile(r"(?:asking\s*price|price)\s*[:\-]?\s*(\$[\d,\.]+\s*[kKmM]?|not disclosed)", re.I)
CF_RE = re.compile(r"(?:cash\s*flow|sde)\s*[:\-]?\s*(\$[\d,\.]+\s*[kKmM]?|not disclosed)", re.I)
REV_RE = re.compile(r"(?:gross\s*revenue|revenue)\s*[:\-]?\s*(\$[\d,\.]+\s*[kKmM]?|not disclosed)", re.I)
LOC_RE = re.compile(r"\b([A-Z][a-zA-Z\. ]{2,30}), *(GA|Georgia)\b")
COUNTY_RE = re.compile(r"\b([A-Z][a-z]+)\s+County,?\s*(GA|Georgia)\b")


def _email_text(path: Path) -> str:
    raw = path.read_bytes()
    if path.suffix.lower() == ".eml":
        msg = email.message_from_bytes(raw, policy=policy.default)
        part = msg.get_body(preferencelist=("html", "plain"))
        body = part.get_content() if part else ""
    else:
        body = raw.decode("utf-8", "replace")
    if "<" in body and ">" in body:  # crude HTML -> text, keeping hrefs so URLs survive
        body = re.sub(r'<a[^>]+href="([^"]+)"[^>]*>', r" \1 ", body, flags=re.I)
        body = re.sub(r"<(br|/p|/div|/tr|/li|/h\d)[^>]*>", "\n", body, flags=re.I)
        body = re.sub(r"<[^>]+>", " ", body)
        body = htmlmod.unescape(body)
    return re.sub(r"[ \t]+", " ", body)


def parse_alert_text(text: str, source_file: str = "") -> pd.DataFrame:
    """Split an alert email into one block per listing URL and pull fields from each block.
    Best-effort: alert formats change; check results against a real email when you first use it."""
    hits = list(LISTING_URL.finditer(text))
    rows = []
    seen = set()
    for i, m in enumerate(hits):
        url = m.group(0).rstrip(".,")
        lid = re.search(r"/(\d{5,})/?", url)
        key = lid.group(1) if lid else url
        if key in seen or re.search(r"unsubscribe|preferences|login|privacy|terms", url, re.I):
            continue
        seen.add(key)
        # alert emails put the link first, then that listing's details: block = this URL .. next URL
        end = hits[i + 1].start() if i + 1 < len(hits) else min(len(text), m.end() + 800)
        block = text[m.end():end]
        lines = [l.strip() for l in block.splitlines() if len(l.strip()) > 8 and "http" not in l]
        price, cf, rev = PRICE_RE.search(block), CF_RE.search(block), REV_RE.search(block)
        loc, cty = LOC_RE.search(block), COUNTY_RE.search(block)
        rows.append({"title": lines[0] if lines else None, "url": url, "listing_id": key,
                     "asking_price": price.group(1) if price else None, "cash_flow": cf.group(1) if cf else None,
                     "revenue": rev.group(1) if rev else None, "city": loc.group(1).strip() if loc else None,
                     "county": cty.group(1) if cty else None, "state": "GA" if (loc or cty) else None,
                     "source": m.group(1).lower(), "description": " ".join(lines[1:4])[:400],
                     "source_file": source_file})
    return pd.DataFrame(rows)


def _target_places():
    places = {p.lower() for p in CFG["zips"].values()}
    counties = {c.lower() for c in CFG["counties"].values()}
    return places, counties


def run():
    INBOX.mkdir(parents=True, exist_ok=True)
    frames = []
    for p in sorted(INBOX.iterdir()):
        try:
            if p.suffix.lower() in (".csv", ".xlsx", ".xls"):
                frames.append(_from_table(p))
            elif p.suffix.lower() in (".eml", ".html", ".htm", ".txt"):
                frames.append(parse_alert_text(_email_text(p), p.name))
        except Exception as e:  # noqa: BLE001
            log.warning("listings: could not read %s: %s", p.name, e)
    if not frames:
        log.info("listings: no files in %s (drop CSV exports or alert emails there)", INBOX)
        return
    df = pd.concat(frames, ignore_index=True)
    for c in SYNONYMS:
        if c not in df:
            df[c] = None
    # split "Marietta, GA" style locations
    loc = df["location"].astype(str).str.extract(r"^\s*([^,(]+?)\s*,\s*([A-Z]{2})\b")
    df["city"] = df["city"].fillna(loc[0])
    df["state"] = df["state"].fillna(loc[1])
    cty = df["location"].astype(str).str.extract(r"([A-Z][a-z]+)\s+County")[0]
    df["county"] = df["county"].fillna(cty).astype("string").str.replace(r"\s*County$", "", regex=True)
    for c in ("asking_price", "cash_flow", "ebitda", "revenue"):
        df[c] = df[c].map(money)
    df["zip5"] = zip5(df["zip"]).where(df["zip"].notna())
    df["listed_date"] = pd.to_datetime(df["listed_date"], errors="coerce")
    df["city_norm"] = df["city"].astype("string").str.lower().str.strip()
    places, counties = _target_places()
    df["in_target_area"] = (df["zip5"].isin(CFG["zip_set"]) | df["city_norm"].isin(places)
                            | df["county"].astype("string").str.lower().isin(counties)).fillna(False)
    df["price_to_cash_flow"] = df["asking_price"] / df["cash_flow"].where(df["cash_flow"] > 0)
    df["price_to_revenue"] = df["asking_price"] / df["revenue"].where(df["revenue"] > 0)
    df = df.drop_duplicates(subset=["url"] if df["url"].notna().any() else None, keep="last")
    save(df.drop(columns=["location"], errors="ignore"), "listings")
    log.info("listings: %s loaded, %s in target area", len(df), int(df["in_target_area"].sum()))
