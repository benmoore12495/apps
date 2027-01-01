"""Rates & national credit backdrop.

No-key sources (always run):
  * Freddie Mac PMMS weekly 30y/15y mortgage rate
  * Federal Reserve H.15 Treasury constant-maturity yields (daily)
Optional (FRED_API_KEY env var, free at fred.stlouisfed.org): prime rate, fed funds,
bank delinquency rates by loan type, GA initial claims, Atlanta HPI.
If no key, we try FRED's public fredgraph.csv (works from many networks, blocked from some).
"""
import io
import os

import pandas as pd

from ..common import get_text, http_get, log, save

H15_TCM = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series="
           "bf17364827e38702b42a58cf8eaa3f78&lastobs=8000&filetype=csv"
           "&label=include&layout=seriescolumn")

FRED_SERIES = {
    "PRIME_W": "Bank prime rate, weekly (Fed H.15)",
    "FEDFUNDS_W": "Fed funds effective, weekly (Fed H.15)",
    "MORTGAGE30US": "30-yr fixed mortgage rate (Freddie Mac PMMS)",
    "DGS10": "10-yr Treasury yield (Fed H.15)",
    "DPRIME": "Bank prime loan rate (drives variable SBA 7(a) payments)",
    "FEDFUNDS": "Effective fed funds rate",
    "SOFR": "Secured overnight financing rate (floating CRE debt index)",
    "DRSFRMACBS": "Delinquency rate: single-family residential mortgages, all banks",
    "DRCRELEXFACBS": "Delinquency rate: CRE loans ex farmland, all banks",
    "DRBLACBS": "Delinquency rate: business loans, all banks",
    "DRCCLACBS": "Delinquency rate: credit card loans, all banks",
    "DRCLACBS": "Delinquency rate: consumer loans, all banks",
    "GAICLAIMS": "Initial unemployment claims, Georgia (weekly)",
    "ATNHPIUS12060Q": "FHFA house price index, Atlanta MSA",
    "BAMLH0A0HYM2": "High-yield credit spread (market stress)",
}


def pmms() -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(get_text("https://www.freddiemac.com/pmms/docs/PMMS_history.csv")))
    df["date"] = pd.to_datetime(df["date"], format="mixed")
    out = []
    for col, sid in (("pmms30", "MORTGAGE30US"), ("pmms15", "MORTGAGE15US")):
        s = pd.to_numeric(df[col], errors="coerce")
        out.append(pd.DataFrame({"date": df["date"], "series_id": sid, "value": s}))
    return pd.concat(out).dropna()


def h15() -> pd.DataFrame:
    raw = get_text(H15_TCM)
    df = pd.read_csv(io.StringIO(raw), skiprows=5)
    df = df.rename(columns={df.columns[0]: "date"})
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    names = {"RIFLGFCY02_N.B": "DGS2", "RIFLGFCY05_N.B": "DGS5", "RIFLGFCY10_N.B": "DGS10",
             "RIFLGFCM03_N.B": "DGS3MO", "RIFLGFCY30_N.B": "DGS30"}
    long = df.melt(id_vars="date", value_vars=[c for c in names if c in df], var_name="series_id")
    long["series_id"] = long["series_id"].map(names)
    long["value"] = pd.to_numeric(long["value"], errors="coerce")
    return long.dropna()


H15_WEEKLY_POLICY = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series="
                     "8e83f7f17c5cea4d190d85ae6737639f&lastobs=2000&filetype=csv&label=include&layout=seriescolumn")


def h15_policy() -> pd.DataFrame:
    """Weekly fed funds effective + bank prime rate (no key)."""
    df = pd.read_csv(io.StringIO(get_text(H15_WEEKLY_POLICY)), skiprows=5)
    df = df.rename(columns={df.columns[0]: "date"})
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    names = {"RIFSPFF_N.WW": "FEDFUNDS_W", "RIFSPBLP_N.WW": "PRIME_W"}
    long = df.melt(id_vars="date", value_vars=[c for c in names if c in df], var_name="series_id")
    long["series_id"] = long["series_id"].map(names)
    long["value"] = pd.to_numeric(long["value"], errors="coerce")
    return long.dropna()


def fred(series: list[str]) -> pd.DataFrame:
    key = os.environ.get("FRED_API_KEY")
    frames = []
    broken = False
    for sid in series:
        if broken:
            break
        try:
            if key:
                j = http_get("https://api.stlouisfed.org/fred/series/observations",
                             params={"series_id": sid, "api_key": key, "file_type": "json",
                                     "observation_start": "2000-01-01"}).json()
                d = pd.DataFrame(j["observations"])[["date", "value"]]
            else:
                d = pd.read_csv(io.StringIO(get_text(
                    f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}", retries=1, timeout=15)))
                d.columns = ["date", "value"]
            d["date"] = pd.to_datetime(d["date"])
            d["value"] = pd.to_numeric(d["value"], errors="coerce")
            d["series_id"] = sid
            frames.append(d.dropna())
        except Exception as e:  # noqa: BLE001
            log.warning("FRED %s unavailable (%s). Set FRED_API_KEY to enable.", sid, e)
            broken = not key  # public endpoint blocked from this network: don't wait on every series
    return pd.concat(frames) if frames else pd.DataFrame(columns=["date", "value", "series_id"])


def run():
    # Save whatever succeeds: one hanging endpoint must not discard the
    # mortgage rate and Treasury yields that already downloaded fine.
    parts = []
    for name, fn in (("pmms", pmms), ("h15", h15), ("h15_policy", h15_policy),
                     ("fred", lambda: fred(list(FRED_SERIES)))):
        try:
            parts.append(fn())
        except Exception as e:  # noqa: BLE001
            log.warning("rates part %s failed (%s); continuing without it", name, e)
    if not parts:
        raise RuntimeError("all rates sources failed")
    df = pd.concat(parts, ignore_index=True)
    df["description"] = df["series_id"].map(FRED_SERIES)
    save(df[["date", "series_id", "value", "description"]], "rates_macro")
