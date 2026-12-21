"""County mortgage delinquency (30-89 and 90+ days) from the CFPB/FHFA National Mortgage
Database. Monthly back to 2008, published quarterly with ~1-2 quarter lag.
Keeps every Georgia county (for a panel model) + metro + state + national rows."""
import re

import pandas as pd

from ..common import CFG, cached_download, get_text, save

PAGE = "https://www.consumerfinance.gov/data-research/mortgage-performance-trends/download-the-data/"


def _latest(links, kind, bucket):
    pat = re.compile(rf"{kind}MortgagesPercent-{bucket}DaysLate-thru-(\d{{4}}-\d{{2}})\.csv")
    best = max((m.group(1), l) for l in links if (m := pat.search(l)))
    return best[1]


def run():
    html = get_text(PAGE)
    links = set(re.findall(r'https://files\.consumerfinance\.gov[^"]+\.csv', html))
    frames = []
    for kind in ("County", "MetroArea", "State"):
        for bucket, label in (("30-89", "dq_30_89"), ("90-plus", "dq_90_plus")):
            url = _latest(links, kind, bucket)
            df = pd.read_csv(cached_download(url, source="cfpb_nmdb", max_age_hours=24 * 7), dtype=str)
            if "FIPSCode" in df:
                df["FIPSCode"] = df["FIPSCode"].str.strip("'\" ")
            keep = df["RegionType"].isin(["National"])
            if kind == "County":
                keep |= df["FIPSCode"].fillna("").str.zfill(5).str.startswith(CFG["state_fips"])
            elif kind == "MetroArea":
                keep |= df["Name"].str.contains(CFG["msa_name_contains"], na=False)
            else:
                keep |= df["Name"].eq("Georgia")
            df = df[keep]
            ids = [c for c in ("RegionType", "State", "Name", "FIPSCode", "CBSACode") if c in df]
            long = df.melt(id_vars=ids, var_name="month", value_name="pct")
            long["metric"] = label
            frames.append(long)
    out = pd.concat(frames)
    out["date"] = pd.to_datetime(out["month"], format="%Y-%m", errors="coerce")
    out["pct"] = pd.to_numeric(out["pct"], errors="coerce")
    out = out.dropna(subset=["date", "pct"]).drop(columns="month").drop_duplicates()
    out["FIPSCode"] = out["FIPSCode"].fillna("").str.replace("-", "")
    save(out, "mortgage_delinquency")
