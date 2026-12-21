"""Housing supply/demand by ZIP and county from Realtor.com research data (monthly).
Active listings, new listings, price reductions, days on market, pending ratio.
The ZIP history file is ~850MB, so we stream it in chunks and keep only target ZIPs."""
import pandas as pd

from ..common import CFG, cached_download, save

BASE = "https://econdata.s3-us-west-2.amazonaws.com/Reports/Core/"


def _filter(fname, keycol, keep, width):
    path = cached_download(BASE + fname, source="realtor", max_age_hours=24 * 6)
    out = []
    for chunk in pd.read_csv(path, chunksize=500_000, dtype={keycol: str}, low_memory=False):
        chunk = chunk[chunk["month_date_yyyymm"].astype(str).str.fullmatch(r"\d{6}")]
        k = chunk[keycol].astype(str).str.zfill(width)
        out.append(chunk[k.isin(keep)].assign(**{keycol: k[k.isin(keep)]}))
    df = pd.concat(out)
    df["date"] = pd.to_datetime(df["month_date_yyyymm"].astype(str), format="%Y%m")
    return df


def run():
    z = _filter("RDC_Inventory_Core_Metrics_Zip_History.csv", "postal_code", CFG["zip_set"], 5)
    z["place"] = z["postal_code"].map(CFG["zips"])
    save(z, "housing_zip_monthly")
    counties = CFG["county_set"] | set(CFG["benchmark_counties"])
    c = _filter("RDC_Inventory_Core_Metrics_County_History.csv", "county_fips", counties, 5)
    save(c, "housing_county_monthly")
