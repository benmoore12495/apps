"""Eviction filings by census tract, weekly (Eviction Lab tracking system, Atlanta site).
Renter distress shows up here months before it reaches landlords' DSCR in CMBS reports."""
import pandas as pd

from ..common import CFG, cached_download, save

URL = "https://evictionlab.org/uploads/atlanta_weekly.csv"


def run():
    df = pd.read_csv(cached_download(URL, source="evictions", max_age_hours=24 * 3), dtype={"GEOID": str})
    df["county_fips"] = df["GEOID"].str[:5]
    df = df[df["county_fips"].isin(CFG["county_set"] | set(CFG["benchmark_counties"]))]
    df["week_date"] = pd.to_datetime(df["week_date"])
    save(df, "evictions_tract_weekly")
