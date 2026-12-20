"""SBA 7(a) and 504 loan-level FOIA data: the small-business unit table.

Each row is one business loan: borrower name + street address, lender, NAICS industry, amount,
initial rate, fixed vs variable, term, jobs, and outcome (PIF = paid in full, CHGOFF = charged
off, with date and dollar loss). Updated quarterly.

We keep ALL Georgia loans (training data for the default model) and flag those in target ZIPs.
Note: the public file shows terminal outcomes only -- current delinquency of active loans is not
public, which is why we *model* risk for active loans instead of observing it."""
import re

import pandas as pd

from ..common import CFG, cached_download, get_text, log, save, zip5

PAGE = "https://data.sba.gov/dataset/7a-504-foia"


def _files(html):
    links = sorted(set(re.findall(r'https://data\.sba\.gov/sites/default/files/uploaded_resources/FOIA_[^"]+\.csv', html)))
    want = [l for l in links if re.search(r"FOIA_7a_FY20(1|2)0|FOIA_504_FY2010", l)]
    return want


def run():
    files = _files(get_text(PAGE))
    if not files:
        raise RuntimeError("No SBA FOIA links found on dataset page")
    frames = []
    for url in files:
        log.info("SBA: streaming %s", url.rsplit("/", 1)[-1])
        p = cached_download(url, source="sba", max_age_hours=24 * 30)
        for chunk in pd.read_csv(p, dtype=str, chunksize=200_000, encoding_errors="replace", low_memory=False):
            chunk.columns = [c.strip() for c in chunk.columns]
            state_col = "BorrState" if "BorrState" in chunk else "BorrState"
            g = chunk[(chunk[state_col] == "GA") | (chunk.get("ProjectState") == "GA")]
            frames.append(g)
    df = pd.concat(frames, ignore_index=True)
    df["Program"] = df["Program"].str.strip()
    df["BorrZip5"] = zip5(df["BorrZip"])
    for c in ("GrossApproval", "SBAGuaranteedApproval", "InitialInterestRate", "TermInMonths",
              "GrossChargeOffAmount", "JobsSupported"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ("ApprovalDate", "FirstDisbursementDate", "PaidInFullDate", "ChargeOffDate", "AsOfDate"):
        if c in df:
            df[c] = pd.to_datetime(df[c], errors="coerce")
    df["LoanStatus"] = df["LoanStatus"].str.replace(" ", "").str.upper()
    df["in_target_area"] = df["BorrZip5"].isin(CFG["zip_set"])
    df["place"] = df["BorrZip5"].map(CFG["zips"])
    save(df, "sba_loans_ga")
