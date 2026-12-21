"""HMDA loan-level mortgage originations (first-lien purchases + refis) for target counties.

Why: CFPB delinquency is a lagging, county-level number. HMDA tells us *who borrowed when and
on what terms*: by census tract, the rate, LTV, DTI, FHA share, property value. Combined with
price changes since origination it gives a mark-to-market equity estimate for recent buyers --
the people who crack first if prices soften. Annual, ~6-9 month lag."""
import datetime as dt

import pandas as pd

from ..common import CFG, cached_download, log, save

API = "https://ffiec.cfpb.gov/v2/data-browser-api/view/csv"
KEEP = ["activity_year", "census_tract", "county_code", "loan_type", "loan_purpose", "lien_status",
        "occupancy_type", "loan_amount", "loan_to_value_ratio", "interest_rate", "rate_spread",
        "loan_term", "property_value", "income", "debt_to_income_ratio", "derived_dwelling_category",
        "intro_rate_period", "total_units", "tract_median_age_of_housing_units",
        "tract_to_msa_income_percentage"]


def run(first_year: int = 2018):
    frames = []
    for year in range(first_year, dt.date.today().year):
        for county in CFG["counties"]:
            try:
                p = cached_download(API, source="hmda", max_age_hours=24 * 30,
                                    params={"counties": county, "years": year, "actions_taken": 1},
                                    suffix=f"_{county}_{year}.csv")
                df = pd.read_csv(p, usecols=lambda c: c in KEEP, dtype=str, low_memory=False)
                frames.append(df)
            except Exception as e:  # noqa: BLE001  (latest year not published yet)
                log.info("HMDA %s %s not available: %s", county, year, e)
    df = pd.concat(frames, ignore_index=True)
    for c in ("loan_amount", "loan_to_value_ratio", "interest_rate", "rate_spread", "loan_term",
              "property_value", "income", "activity_year"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df[(df["lien_status"] == "1") & (df["derived_dwelling_category"].str.contains("Single Family", na=False))]
    df["loan_type_name"] = df["loan_type"].map({"1": "Conventional", "2": "FHA", "3": "VA", "4": "USDA"})
    df["purpose"] = df["loan_purpose"].map({"1": "Purchase", "31": "Refi", "32": "Cash-out refi"}).fillna("Other")
    save(df, "hmda_originations")
