"""Local labor market: BLS LAUS unemployment for target counties, Atlanta MSA, Georgia.
Works without a key (v2 public: 25 req/day). BLS_API_KEY raises limits."""
import datetime as dt
import os

import pandas as pd

from ..common import CFG, _session, log, save

def _series():
    s = {}
    for fips, name in {**CFG["counties"], **CFG["benchmark_counties"]}.items():
        s[f"LAUCN{fips}0000000003"] = (name, "unemployment_rate")
        s[f"LAUCN{fips}0000000006"] = (name, "labor_force")
    s["LAUMT131206000000003"] = ("Atlanta MSA", "unemployment_rate")
    s["LASST130000000000003"] = ("Georgia", "unemployment_rate")
    s["LNS14000000"] = ("United States", "unemployment_rate")
    return s


def run():
    series = _series()
    ids = list(series)
    key = os.environ.get("BLS_API_KEY")
    this_year = dt.date.today().year
    rows = []
    # v2 without key allows 10 years/request; pull 2 windows
    for start, end in ((this_year - 19, this_year - 10), (this_year - 9, this_year)):
        for i in range(0, len(ids), 25):
            body = {"seriesid": ids[i:i + 25], "startyear": str(start), "endyear": str(end)}
            if key:
                body["registrationkey"] = key
            r = _session.post("https://api.bls.gov/publicAPI/v2/timeseries/data/", json=body, timeout=60)
            j = r.json()
            if j.get("status") != "REQUEST_SUCCEEDED":
                log.warning("BLS: %s", j.get("message"))
            for s in j.get("Results", {}).get("series", []):
                geo, measure = series[s["seriesID"]]
                for d in s["data"]:
                    if not d["period"].startswith("M") or d["period"] == "M13":
                        continue
                    rows.append({"series_id": s["seriesID"], "geo": geo, "measure": measure,
                                 "date": pd.Timestamp(int(d["year"]), int(d["period"][1:]), 1),
                                 "value": pd.to_numeric(d["value"], errors="coerce")})
    df = pd.DataFrame(rows).drop_duplicates(["series_id", "date"]).sort_values(["series_id", "date"])
    save(df, "labor_laus")
