"""Transform clean source tables into unit tables, models and stress indicators (data/marts).

Framing (first principles): a loan defaults when BOTH
  (1) the borrower can't pay  -- income/NOI falls or the payment rises (variable rates, refi), AND
  (2) the borrower can't exit -- can't sell or refinance (negative equity, or refi doesn't pencil).
Each segment gets measures for both triggers.

Marts written:
  sb_units            one row per active SBA loan in target ZIPs, with payment shock + modelled PD
  sb_model_report     model metadata (AUC, calibration, coefficients)
  cre_units           one row per CMBS-financed property in target area, with refi-shock metrics
  home_tract          per census tract: recent-buyer leverage, mark-to-market LTV, evictions
  zip_housing         per ZIP: latest listing-market conditions + YoY
  mortgage_forecast   6-month-ahead county 90+ day delinquency forecast (panel model)
  indicators          one row per indicator: latest, year-ago, percentile, signal
  indicator_series    long time series behind the indicators (for charts)
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re

import duckdb
import numpy as np
import pandas as pd

from .common import CFG, CLEAN, DATA, MARTS, exists, load, save

log = logging.getLogger("tracker.build")
TODAY = pd.Timestamp(dt.date.today())


# ----------------------------------------------------------------------------- helpers
def _rate_series(sid: str) -> pd.DataFrame:
    r = load("rates_macro")
    return r[r.series_id == sid][["date", "value"]].sort_values("date").reset_index(drop=True)


def _asof(left: pd.DataFrame, on: str, series: pd.DataFrame, name: str) -> pd.DataFrame:
    """Attach the latest series value on/before left[on]."""
    left = left.copy()
    left["_k"] = pd.to_datetime(left[on]).astype("datetime64[ns]")
    s = series.rename(columns={"date": "_k", "value": name}).copy()
    s["_k"] = s["_k"].astype("datetime64[ns]")
    idx = left.index
    out = pd.merge_asof(left.reset_index().sort_values("_k").dropna(subset=["_k"]),
                        s.sort_values("_k"), on="_k", direction="backward")
    out = out.set_index("index").reindex(idx)
    left[name] = out[name]
    return left.drop(columns="_k")


def monthly_payment(principal, annual_rate_pct, months):
    r = np.asarray(annual_rate_pct, dtype=float) / 1200.0
    n = np.asarray(months, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        pmt = np.where(r > 0, principal * r / (1 - (1 + r) ** -n), principal / n)
    return pmt


def pct_rank(series: pd.Series, value) -> float:
    s = series.dropna()
    return float((s <= value).mean() * 100) if len(s) else np.nan


# ----------------------------------------------------------------------------- small business
SB_NUM = ["log_amount", "term_years", "rate_spread", "is_variable", "guaranty_share", "log_jobs",
          "d_prime_x_variable", "d_unemp", "is_franchise", "is_revolver", "is_504"]
SB_CAT = ["naics2", "business_age", "processing"]


def _sb_features(df: pd.DataFrame, prime: pd.DataFrame, unemp: pd.DataFrame, horizon_end: pd.Series) -> pd.DataFrame:
    df = _asof(df, "ApprovalDate", prime, "prime_at_approval")
    df = _asof(df, "ApprovalDate", unemp, "unemp_at_approval")
    tmp = df.assign(_h=horizon_end)
    tmp = _asof(tmp, "_h", prime, "prime_at_h")
    tmp = _asof(tmp, "_h", unemp, "unemp_at_h")
    df["prime_at_h"], df["unemp_at_h"] = tmp["prime_at_h"], tmp["unemp_at_h"]
    rate = df["InitialInterestRate"]
    df["is_504"] = (df["Program"] == "504").astype(int)
    df["is_variable"] = (df["FixedorVariableInterestInd"] == "V").astype(int)
    df["rate_spread"] = (rate - df["prime_at_approval"]).clip(-3, 10)
    df["log_amount"] = np.log1p(df["GrossApproval"])
    df["term_years"] = (df["TermInMonths"] / 12).clip(0, 30)
    df["guaranty_share"] = (df["SBAGuaranteedApproval"] / df["GrossApproval"]).clip(0, 1).fillna(0)
    df["log_jobs"] = np.log1p(df["JobsSupported"].fillna(0).clip(0, 500))
    df["d_prime"] = (df["prime_at_h"] - df["prime_at_approval"]).fillna(0)
    df["d_prime_x_variable"] = df["d_prime"] * df["is_variable"]
    df["d_unemp"] = (df["unemp_at_h"] - df["unemp_at_approval"]).fillna(0)
    df["is_franchise"] = df["FranchiseCode"].notna().astype(int) if "FranchiseCode" in df else 0
    df["is_revolver"] = (df.get("RevolverStatus", "N") == "Y").astype(int) if "RevolverStatus" in df else 0
    df["naics2"] = df["NaicsCode"].astype(str).str[:2].where(df["NaicsCode"].notna(), "NA")
    df["business_age"] = df.get("BusinessAge", pd.Series("NA", index=df.index)).fillna("NA")
    top = df["ProcessingMethod"].value_counts().index[:8] if "ProcessingMethod" in df else []
    df["processing"] = df.get("ProcessingMethod", pd.Series("NA", index=df.index)).where(
        lambda s: s.isin(top), "Other").fillna("Other")
    for c in SB_NUM:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    return df


def build_small_business():
    from sklearn.compose import ColumnTransformer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    sba = load("sba_loans_ga")
    sba = sba[sba["GrossApproval"] > 0]
    prime = _rate_series("PRIME_W")
    laus = load("labor_laus")
    unemp = laus[(laus.geo == "Georgia") & (laus.measure == "unemployment_rate")][["date", "value"]]
    asof = sba["AsOfDate"].max()
    H = pd.DateOffset(years=4)  # outcome window: charged off within 4 years of approval

    # ---- training cohort: loans old enough to have a full 4-yr outcome window
    tr = sba[sba["LoanStatus"].isin(["PIF", "CHGOFF", "EXEMPT"]) &
             (sba["ApprovalDate"] <= asof - H) & (sba["ApprovalDate"] >= "2010-01-01")].copy()
    tr["y"] = ((tr["LoanStatus"] == "CHGOFF") & (tr["ChargeOffDate"] <= tr["ApprovalDate"] + H)).astype(int)
    tr = _sb_features(tr, prime, unemp, tr["ApprovalDate"] + H)

    pre = ColumnTransformer([("num", StandardScaler(), SB_NUM),
                             ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=30), SB_CAT)])
    model = Pipeline([("pre", pre), ("lr", LogisticRegression(max_iter=2000, C=0.5))])
    Xtr, Xte, ytr, yte = train_test_split(tr[SB_NUM + SB_CAT], tr["y"], test_size=0.25,
                                          random_state=7, stratify=tr["y"])
    model.fit(Xtr, ytr)
    p_te = model.predict_proba(Xte)[:, 1]
    auc = roc_auc_score(yte, p_te)
    model.fit(tr[SB_NUM + SB_CAT], tr["y"])  # refit on all
    names = model.named_steps["pre"].get_feature_names_out()
    coefs = pd.Series(model.named_steps["lr"].coef_[0], index=names).sort_values()
    deciles = pd.qcut(p_te, 5, labels=False, duplicates="drop")
    calib = pd.DataFrame({"pred": p_te, "actual": yte.values, "q": deciles}).groupby("q").mean()

    # ---- score active loans in target area: base (actual rates/unemployment today) and stress
    act = sba[(sba["LoanStatus"].isin(["EXEMPT", "COMMIT"])) & sba["in_target_area"]].copy()
    now_end = pd.Series(TODAY, index=act.index)
    act = _sb_features(act, prime, unemp, now_end)
    act["pd_4y_base"] = model.predict_proba(act[SB_NUM + SB_CAT])[:, 1]
    stress = act.copy()
    stress["d_prime_x_variable"] = (stress["d_prime"] + 1.0) * stress["is_variable"]
    stress["d_unemp"] = stress["d_unemp"] + 1.0
    act["pd_4y_stress"] = model.predict_proba(stress[SB_NUM + SB_CAT])[:, 1]
    prime_now = prime["value"].iloc[-1]
    act["prime_now"] = prime_now
    act["rate_now_est"] = np.where(act["is_variable"] == 1,
                                   act["InitialInterestRate"] + (prime_now - act["prime_at_approval"]),
                                   act["InitialInterestRate"])
    term = act["TermInMonths"].clip(lower=12)
    act["pmt_at_origination"] = monthly_payment(act["GrossApproval"], act["InitialInterestRate"], term)
    act["pmt_now_est"] = monthly_payment(act["GrossApproval"], act["rate_now_est"], term)
    act["pmt_plus100bp"] = monthly_payment(act["GrossApproval"],
                                           act["rate_now_est"] + act["is_variable"] * 1.0, term)
    act["payment_shock_pct"] = act["pmt_now_est"] / act["pmt_at_origination"] - 1
    act["loan_age_years"] = (TODAY - act["ApprovalDate"]).dt.days / 365.25
    act["risk_percentile"] = act["pd_4y_base"].rank(pct=True) * 100
    keep = ["BorrName", "BorrStreet", "BorrCity", "BorrZip5", "place", "NaicsCode", "NaicsDescription",
            "BusinessType", "BusinessAge", "BankName", "Program", "GrossApproval", "SBAGuaranteedApproval",
            "ApprovalDate", "loan_age_years", "TermInMonths", "FixedorVariableInterestInd",
            "InitialInterestRate", "prime_at_approval", "prime_now", "rate_now_est",
            "pmt_at_origination", "pmt_now_est", "pmt_plus100bp", "payment_shock_pct", "JobsSupported",
            "FranchiseName", "LoanStatus", "pd_4y_base", "pd_4y_stress", "risk_percentile"]
    act = act[[c for c in keep if c in act]].sort_values("pd_4y_base", ascending=False)
    save(act, "sb_units", MARTS)

    # resolved outcomes in target area (realized defaults, for the "what has already cracked" view)
    res = sba[sba["in_target_area"] & sba["LoanStatus"].isin(["CHGOFF", "PIF"])].copy()
    res["chgoff_q"] = res["ChargeOffDate"].dt.to_period("Q").astype(str)
    save(res[["BorrName", "BorrCity", "place", "NaicsDescription", "GrossApproval", "ApprovalDate",
              "LoanStatus", "ChargeOffDate", "GrossChargeOffAmount", "PaidInFullDate", "chgoff_q",
              "FixedorVariableInterestInd", "InitialInterestRate"]], "sb_resolved", MARTS)

    report = {"auc_holdout": round(float(auc), 3), "n_train": int(len(tr)), "base_rate": float(tr["y"].mean()),
              "outcome": "charged off within 4 years of approval", "train_window": f"2010 to {(asof - H).date()}",
              "sba_as_of": str(asof.date()), "prime_now": float(prime_now),
              "calibration_by_quintile": calib.round(4).reset_index().to_dict("records"),
              "top_risk_drivers": coefs.tail(8).round(3).to_dict(), "top_protective": coefs.head(8).round(3).to_dict(),
              "n_active_target": int(len(act))}
    (MARTS / "sb_model_report.json").write_text(json.dumps(report, indent=2, default=str))
    log.info("SBA model AUC %.3f on holdout; %s active target loans scored", auc, len(act))


# ----------------------------------------------------------------------------- CRE
# Refi spread over the 10-yr Treasury by property type (bp). Assumptions -- edit to taste.
REFI_SPREAD = {"Multifamily": 1.70, "Industrial": 1.90, "Warehouse": 1.90, "Retail": 2.40,
               "Self storage": 2.00, "Office": 3.00, "Lodging": 3.20, "Mixed use": 2.50,
               "Manufactured housing": 1.80, "Healthcare": 2.80}


def build_cre():
    if not exists("cmbs_loans"):
        log.warning("no cmbs_loans yet")
        return
    c = load("cmbs_loans")
    if c.empty:
        return
    ten = _rate_series("DGS10")["value"].iloc[-1]
    c["refi_rate"] = ten + c["property_type"].map(REFI_SPREAD).fillna(2.50)
    c["n_props"] = c.get("_loan_n_properties", pd.Series(1, index=c.index)).fillna(1).clip(lower=1)
    tot_val = c.get("_loan_total_valuation", pd.Series(np.nan, index=c.index))
    share = (c["valuationSecuritizationAmount"] / tot_val.where(tot_val > 0)).where(c["n_props"] > 1, 1.0)
    c["alloc_share"] = share.fillna(1.0 / c["n_props"])
    c["balance_alloc"] = c["reportPeriodEndActualBalanceAmount"] * c["alloc_share"]
    pos = lambda x: x.where(x > 0)  # single-tenant net-lease deals often report NOI as 0 = not reported
    c["noi"] = pos(c["mostRecentNetOperatingIncomeAmount"]).fillna(pos(c["netOperatingIncomeSecuritizationAmount"]))
    c["noi_uw"] = pos(c["netOperatingIncomeSecuritizationAmount"])
    c["noi_change_vs_uw"] = c["noi"] / c["noi_uw"].where(c["noi_uw"] > 0) - 1
    c["months_to_maturity"] = ((c["maturityDate"] - TODAY).dt.days / 30.44).round(1)
    # Pari-passu notes: one property can sit in several trusts. Collapse to one row per property,
    # summing each trust's piece of the balance, keeping property-level metrics once.
    c["prop_key"] = (c["propertyName"].str.upper().str.replace(r"[^A-Z0-9]", "", regex=True).str[:30]
                     + "_" + c["propertyZip5"])
    c = c.sort_values("reportingPeriodEndDate")
    agg = {"balance_alloc": "sum", "trust": lambda s: "; ".join(sorted(set(s)))}
    first = [col for col in c.columns if col not in agg and col != "prop_key"]
    g = c.groupby("prop_key")
    p = g[first].last().join(g.agg(agg))
    p["note_rate_pct"] = p["reportPeriodInterestRate_pct"].fillna(p["originalInterestRate_pct"])
    const_refi = monthly_payment(1.0, p["refi_rate"], 360) * 12
    p["debt_service_refi"] = p["balance_alloc"] * const_refi
    p["dscr_at_refi"] = p["noi"] / p["debt_service_refi"].where(p["debt_service_refi"] > 0)
    p["debt_yield"] = p["noi"] / p["balance_alloc"].where(p["balance_alloc"] > 0)
    p["ltv_current"] = p["balance_alloc"] / (p["mostRecentValuationAmount"] * p["alloc_share"]).where(lambda s: s > 0)
    p["occupancy_change_pts"] = p["mostRecentPhysicalOccupancy_pct"] - p["physicalOccupancySecuritization_pct"]
    p["rate_gap_pts"] = p["refi_rate"] - p["note_rate_pct"]
    p["delinquent"] = p["paymentStatusLoanCode"].astype(str).isin(["1", "2", "3", "5", "6"])
    p["resolved"] = p["balance_alloc"].fillna(0) <= 0  # paid off or liquidated: no longer at risk
    p.loc[p["resolved"], "payment_status"] = "Paid off / liquidated"
    p["in_special_servicing"] = p.get("mostRecentSpecialServicerTransferDate", pd.Series(pd.NaT, index=p.index)).notna() & \
        p.get("mostRecentMasterServicerReturnDate", pd.Series(pd.NaT, index=p.index)).isna()
    p["occupancy_change_pts"] = p["occupancy_change_pts"].where(p["mostRecentPhysicalOccupancy_pct"] > 0)
    flags = pd.DataFrame({
        "delinquent": p["delinquent"],
        "special_servicing": p["in_special_servicing"],
        "matures_24m": p["months_to_maturity"].between(-999, 24),
        "refi_dscr_lt_125": p["dscr_at_refi"] < 1.25,
        "debt_yield_lt_8": p["debt_yield"] < 0.08,
        "occupancy_down_10": p["occupancy_change_pts"] <= -10,
        "noi_down_15": p["noi_change_vs_uw"] <= -0.15,
    })
    flags = flags.mul(~p["resolved"], axis=0).astype(bool)
    p["risk_flags"] = flags.apply(lambda r: ", ".join(k for k, v in r.items() if v), axis=1)
    p["refi_wall_risk"] = flags["matures_24m"] & (flags["refi_dscr_lt_125"] | flags["debt_yield_lt_8"])
    p["risk_score"] = (flags.astype(int) * pd.Series({"delinquent": 4, "special_servicing": 3, "matures_24m": 1,
                       "refi_dscr_lt_125": 2, "debt_yield_lt_8": 1, "occupancy_down_10": 1, "noi_down_15": 1})).sum(axis=1)
    cols = ["propertyName", "propertyAddress", "propertyCity", "propertyZip5", "place", "propertyCounty",
            "property_type", "yearBuiltNumber", "netRentableSquareFeetNumber", "unitsBedsRoomsNumber",
            "trust", "n_props", "alloc_share", "balance_alloc", "originationDate", "maturityDate", "months_to_maturity",
            "note_rate_pct", "refi_rate", "rate_gap_pts", "noi_uw", "noi", "noi_change_vs_uw", "dscr_at_refi",
            "mostRecentDebtServiceCoverageNetOperatingIncomePercentage", "debt_yield", "ltv_current",
            "physicalOccupancySecuritization_pct", "mostRecentPhysicalOccupancy_pct", "occupancy_change_pts",
            "largestTenant", "leaseExpirationLargestTenantDate", "payment_status", "delinquent",
            "in_special_servicing", "resolved", "refi_wall_risk", "risk_flags", "risk_score", "primaryServicerName",
            "reportingPeriodEndDate"]
    p = p[[x for x in cols if x in p]].sort_values(["risk_score", "balance_alloc"], ascending=False)
    save(p.reset_index(drop=True), "cre_units", MARTS)


# ----------------------------------------------------------------------------- homes
def _dti_mid(s: pd.Series) -> pd.Series:
    m = {"<20%": 15, "20%-<30%": 25, "30%-<36%": 33, "50%-60%": 55, ">60%": 65, "Exempt": np.nan}
    return pd.to_numeric(s.map(m).fillna(s), errors="coerce")


def build_homes():
    h = load("hmda_originations")
    h = h[(h["occupancy_type"] == "1")].copy()  # owner-occupied
    h["dti"] = _dti_mid(h["debt_to_income_ratio"])
    h["county_fips"] = h["county_code"].astype(str).str.zfill(5)
    # Price index: Realtor.com median listing $/sqft by county (annual mean), latest month vs origination yr
    cm = load("housing_county_monthly")
    cm["year"] = cm["date"].dt.year
    ppsf = cm.groupby(["county_fips", "year"])["median_listing_price_per_square_foot"].mean()
    latest = cm.sort_values("date").groupby("county_fips")["median_listing_price_per_square_foot"].last()
    def growth(row):
        y = max(int(row.activity_year), int(cm["year"].min()))
        try:
            return latest[row.county_fips] / ppsf[(row.county_fips, y)] - 1
        except KeyError:
            return np.nan
    gy = h[["county_fips", "activity_year"]].drop_duplicates()
    gy["price_change_since_orig"] = gy.apply(growth, axis=1)
    h = h.merge(gy, on=["county_fips", "activity_year"], how="left")
    # amortised balance today (approx): standard amortisation at the note rate
    age_m = ((TODAY.year - h["activity_year"]) * 12 + 6).clip(lower=0)
    r = h["interest_rate"].fillna(6.5) / 1200
    n = h["loan_term"].fillna(360).clip(lower=60)
    with np.errstate(over="ignore", invalid="ignore"):
        bal_frac = ((1 + r) ** n - (1 + r) ** age_m) / ((1 + r) ** n - 1)
    h["balance_now"] = h["loan_amount"] * bal_frac.clip(0, 1)
    h["value_now"] = h["property_value"] * (1 + h["price_change_since_orig"])
    h["mtm_ltv"] = h["balance_now"] / h["value_now"].where(h["value_now"] > 0) * 100
    recent = h[(h["activity_year"] >= TODAY.year - 5) & (h["purpose"] == "Purchase")]
    t = recent.groupby("census_tract").agg(
        county_fips=("county_fips", "first"),
        purchases_5y=("loan_amount", "size"),
        median_rate=("interest_rate", "median"),
        share_fha=("loan_type_name", lambda s: (s == "FHA").mean()),
        share_ltv_95plus=("loan_to_value_ratio", lambda s: (s >= 95).mean()),
        share_dti_45plus=("dti", lambda s: (s >= 45).mean()),
        median_mtm_ltv=("mtm_ltv", "median"),
        share_mtm_ltv_over_94=("mtm_ltv", lambda s: (s > 94).mean()),  # ~can't sell net of 6% costs
        share_underwater=("mtm_ltv", lambda s: (s > 100).mean()),
        median_income_k=("income", "median"),
        median_property_value=("property_value", "median"),
        tract_income_pct_msa=("tract_to_msa_income_percentage", "first"),
    )
    # evictions: last 12 weeks vs same 12 weeks a year earlier, by tract
    if exists("evictions_tract_weekly"):
        ev = load("evictions_tract_weekly")
        ev = ev[ev["type"].str.contains("Tract", na=False)]
        end = ev["week_date"].max()
        cur = ev[ev["week_date"] > end - pd.Timedelta(weeks=12)].groupby("GEOID")["filings_2020"].sum()
        prev = ev[(ev["week_date"] <= end - pd.Timedelta(weeks=52)) &
                  (ev["week_date"] > end - pd.Timedelta(weeks=64))].groupby("GEOID")["filings_2020"].sum()
        base = ev[ev["week_date"] > end - pd.Timedelta(weeks=12)].groupby("GEOID")["filings_avg"].sum()
        t = t.join(pd.DataFrame({"evictions_12w": cur, "evictions_12w_prior_yr": prev,
                                 "evictions_12w_prepandemic_avg": base}), how="left")
    t = t[t["purchases_5y"] >= 10]
    t["county"] = t["county_fips"].map(CFG["counties"])
    t["fragility_score"] = (t["share_fha"].rank(pct=True) + t["share_dti_45plus"].rank(pct=True)
                            + t["share_mtm_ltv_over_94"].rank(pct=True)
                            + t.get("evictions_12w", pd.Series(0, index=t.index)).rank(pct=True)) / 4 * 100
    save(t.reset_index().sort_values("fragility_score", ascending=False), "home_tract", MARTS)
    # vintage table (county x origination year): how levered each cohort is
    v = h[h["purpose"] == "Purchase"].groupby(["county_fips", "activity_year"]).agg(
        loans=("loan_amount", "size"), median_rate=("interest_rate", "median"),
        share_fha=("loan_type_name", lambda s: (s == "FHA").mean()),
        median_mtm_ltv=("mtm_ltv", "median"), share_mtm_ltv_over_94=("mtm_ltv", lambda s: (s > 94).mean()),
        price_change_since_orig=("price_change_since_orig", "first")).reset_index()
    v["county"] = v["county_fips"].map(CFG["counties"])
    save(v, "home_vintages", MARTS)


def build_zip_housing():
    z = load("housing_zip_monthly").sort_values("date")
    last = z.groupby("postal_code").tail(1)
    cols = ["postal_code", "place", "date", "median_listing_price", "median_listing_price_yy",
            "active_listing_count", "active_listing_count_yy", "new_listing_count_yy", "median_days_on_market",
            "median_days_on_market_yy", "price_reduced_share", "price_reduced_share_yy", "pending_ratio",
            "pending_ratio_yy", "total_listing_count"]
    save(last[[c for c in cols if c in last]].sort_values("active_listing_count_yy", ascending=False),
         "zip_housing", MARTS)


# ----------------------------------------------------------------------------- mortgage forecast
def build_mortgage_forecast(h: int = 6):
    """Panel OLS on metro-Atlanta counties: 90+dq(t+h) ~ 90+dq(t) + 30-89dq(t) + d12 unemp(t) + d12 30yr rate(t).
    Simple, transparent, and it uses the fact that 30-89 day delinquencies lead 90+."""
    dq = load("mortgage_delinquency")
    dq = dq[dq["RegionType"] == "County"].pivot_table(index=["FIPSCode", "date"], columns="metric", values="pct").reset_index()
    laus = load("labor_laus")
    names = {**CFG["counties"], **CFG["benchmark_counties"]}
    u = laus[(laus.measure == "unemployment_rate") & laus.geo.isin(names.values())].copy()
    u["FIPSCode"] = u["geo"].map({v: k for k, v in names.items()})
    u = u.sort_values("date")
    u["d12_unemp"] = u.groupby("FIPSCode")["value"].diff(12)
    m30 = _rate_series("MORTGAGE30US").set_index("date")["value"].resample("MS").mean()
    d12_rate = (m30 - m30.shift(12)).rename("d12_rate").reset_index()
    df = dq.merge(u[["FIPSCode", "date", "d12_unemp"]], on=["FIPSCode", "date"]).merge(d12_rate, on="date")
    df = df.sort_values(["FIPSCode", "date"])
    df["target"] = df.groupby("FIPSCode")["dq_90_plus"].shift(-h)
    X_cols = ["dq_90_plus", "dq_30_89", "d12_unemp", "d12_rate"]
    train = df.dropna(subset=X_cols + ["target"])
    # include the 2009-10 bust (macro sensitivity lives there); drop COVID forbearance distortion
    train = train[(train["date"] >= "2009-01-01") &
                  ~train["date"].between("2020-03-01", "2021-12-31")]
    X = np.column_stack([np.ones(len(train))] + [train[c] for c in X_cols])
    beta, *_ = np.linalg.lstsq(X, train["target"].values, rcond=None)
    resid = train["target"].values - X @ beta
    rmse = float(np.sqrt(np.mean(resid ** 2)))
    r2 = 1 - resid.var() / train["target"].var()
    latest = df.dropna(subset=X_cols).groupby("FIPSCode").tail(1)
    Xl = np.column_stack([np.ones(len(latest))] + [latest[c] for c in X_cols])
    latest = latest.assign(forecast_dq_90_plus=Xl @ beta,
                           forecast_date=latest["date"] + pd.DateOffset(months=h),
                           forecast_rmse=rmse, model_r2=r2)
    # stress: +1pt unemployment, +1pt mortgage rate
    Xs = Xl.copy(); Xs[:, 3] += 1.0; Xs[:, 4] += 1.0
    latest["forecast_stress"] = Xs @ beta
    latest["county"] = latest["FIPSCode"].map(names)
    latest = latest.assign(**{f"beta_{n}": b for n, b in zip(["const"] + X_cols, beta)})
    save(latest, "mortgage_forecast", MARTS)


# ----------------------------------------------------------------------------- indicators
def build_indicators():
    series, rows = [], []

    def add(key, label, segment, s: pd.Series, higher_is_worse=True, unit="%", note=""):
        s = s.dropna().sort_index()
        if s.empty:
            return
        latest_d, latest = s.index[-1], s.iloc[-1]
        prior = s[s.index <= latest_d - pd.DateOffset(years=1)]
        yr_ago = prior.iloc[-1] if len(prior) else np.nan
        hist = s[s.index >= "2012-01-01"]
        pr = pct_rank(hist, latest) if len(hist) >= 12 else np.nan  # too little history to rank
        worse = (latest - yr_ago) * (1 if higher_is_worse else -1)
        risk_pct = pr if higher_is_worse else 100 - pr  # always: 100 = worst reading since 2012
        if np.isnan(risk_pct):
            signal = "amber" if latest > 0 else "green"
        else:
            signal = "red" if risk_pct >= 85 and worse > 0 else "amber" if (risk_pct >= 65 or worse > 0) else "green"
        rows.append(dict(key=key, label=label, segment=segment, latest=latest, latest_date=latest_d,
                         year_ago=yr_ago, change_1y=latest - yr_ago, pctile_since_2012=risk_pct, signal=signal,
                         unit=unit, note=note))
        series.append(pd.DataFrame({"key": key, "date": s.index, "value": s.values}))

    r = load("rates_macro")
    rs = lambda sid: r[r.series_id == sid].set_index("date")["value"]
    add("mortgage30", "30-yr mortgage rate", "Rates", rs("MORTGAGE30US"))
    add("prime", "Prime rate (variable SBA loans reset off this)", "Rates", rs("PRIME_W"))
    add("ust10", "10-yr Treasury (CRE refi base)", "Rates", rs("DGS10"))

    dq = load("mortgage_delinquency") if exists("mortgage_delinquency") else pd.DataFrame(
        columns=["FIPSCode", "metric", "date", "pct"])
    if dq.empty:
        log.warning("mortgage_delinquency missing; delinquency indicators skipped this run")
    for fips, name in CFG["counties"].items():
        d = dq[dq.FIPSCode == fips]
        add(f"dq3089_{fips}", f"{name}: mortgages 30-89 days late", "Homes",
            d[d.metric == "dq_30_89"].set_index("date")["pct"], note="CFPB/FHFA NMDB; leads 90+")
        add(f"dq90_{fips}", f"{name}: mortgages 90+ days late", "Homes",
            d[d.metric == "dq_90_plus"].set_index("date")["pct"])

    laus = load("labor_laus") if exists("labor_laus") else pd.DataFrame(
        columns=["geo", "measure", "date", "value"])
    if laus.empty:
        log.warning("labor_laus missing; jobs indicators skipped this run")
    for geo in CFG["counties"].values():
        u = laus[(laus.geo == geo) & (laus.measure == "unemployment_rate")].set_index("date")["value"]
        add(f"unemp_{geo}", f"{geo}: unemployment rate", "Jobs", u, note="BLS LAUS, not seasonally adj.")
        # Sahm-style: 3m avg minus min of prior 12m 3m-avgs
        u3 = u.rolling(3, min_periods=2).mean()  # tolerate the Oct-2025 shutdown gap
        add(f"sahm_{geo}", f"{geo}: unemployment vs 12m low (Sahm-style)", "Jobs",
            u3 - u3.rolling(12, min_periods=9).min().shift(1), unit="pts",
            note=">0.5 historically marks recessions")

    if exists("housing_zip_monthly"):
        z = load("housing_zip_monthly")
        agg = z.groupby("date").agg(active=("active_listing_count", "sum"), reduced=("price_reduced_count", "sum"),
                                    total=("total_listing_count", "sum"), pending=("pending_listing_count", "sum"))
        add("listings", "Target ZIPs: active for-sale listings", "Homes", agg["active"], unit="count",
            note="Realtor.com; rising supply = sellers can't get out")
        add("price_reduced", "Target ZIPs: share of listings with price cut", "Homes",
            agg["reduced"] / agg["active"] * 100)
        add("pending_ratio", "Target ZIPs: pending / active (demand)", "Homes",
            agg["pending"] / agg["active"], higher_is_worse=False, unit="ratio")

    if exists("evictions_tract_weekly"):
        ev = load("evictions_tract_weekly")
        ev = ev[ev["county_fips"].isin(CFG["county_set"]) & ev["type"].str.contains("Tract", na=False)]
        w = ev.groupby("week_date")["filings_2020"].sum()
        add("evictions", "Cobb+Douglas eviction filings (8-wk avg)", "Renters", w.rolling(8).mean(),
            unit="per wk", note="Eviction Lab")

    if exists("banks_ga_financials"):
        b = load("banks_ga_financials")
        mb = b[b["hq_in_metro_atlanta"]]
        def wavg(g, num, den):
            return g[num].sum() / g[den].sum() * 100
        q = mb.groupby("date")
        add("bank_nc_cre", "Metro ATL-HQ banks: noncurrent nonres CRE loans", "CRE",
            q.apply(lambda g: wavg(g, "NCRENRES", "LNRENRES")), note="FDIC call reports")
        add("bank_nc_constr", "Metro ATL-HQ banks: noncurrent construction (mostly Ameris)", "CRE",
            q.apply(lambda g: wavg(g, "NCRECONS", "LNRECONS")))
        add("bank_nc_ci", "Metro ATL-HQ banks: noncurrent C&I (business) loans", "Small business",
            q.apply(lambda g: wavg(g, "NCCI", "LNCI")))
        add("bank_nc_1to4", "Metro ATL-HQ banks: noncurrent 1-4 family mortgages", "Homes",
            q.apply(lambda g: wavg(g, "NCRERES", "LNRERES")))
        cb = b[b["ASSET"] < 10_000_000].groupby("date")  # community banks (<$10B), not dominated by one name
        add("cb_nc_cre", "GA community banks (<$10B): noncurrent nonres CRE", "CRE",
            cb.apply(lambda g: wavg(g, "NCRENRES", "LNRENRES")))
        add("cb_nc_constr", "GA community banks (<$10B): noncurrent construction", "CRE",
            cb.apply(lambda g: wavg(g, "NCRECONS", "LNRECONS")))
        add("cb_nc_ci", "GA community banks (<$10B): noncurrent C&I", "Small business",
            cb.apply(lambda g: wavg(g, "NCCI", "LNCI")))
        ga = b.groupby("date")
        add("ga_bank_nc_cre", "All GA banks: noncurrent nonres CRE loans", "CRE",
            ga.apply(lambda g: wavg(g, "NCRENRES", "LNRENRES")))

    if exists("sba_loans_ga"):
        s = load("sba_loans_ga")
        t = s[s["in_target_area"] & (s["LoanStatus"] == "CHGOFF")]
        q = t.set_index("ChargeOffDate").resample("QS")["GrossChargeOffAmount"].agg(["size", "sum"])
        q = q[q.index >= "2012-01-01"]
        # drop the in-progress quarter (incomplete)
        q = q[q.index < s["AsOfDate"].max().to_period("Q").start_time]
        add("sba_chgoffs", "Target ZIPs: SBA loans charged off per quarter (4q avg)", "Small business",
            q["size"].rolling(4).mean(), unit="loans", note="SBA FOIA; realized defaults")

    if exists("cmbs_loans_history"):
        ch = load("cmbs_loans_history")
        if not ch.empty:
            ch["delinq"] = ch["paymentStatusLoanCode"].astype(str).isin(["1", "2", "3", "5", "6"])
            g = ch.groupby("reportingPeriodEndDate").apply(
                lambda d: (d["reportPeriodEndActualBalanceAmount"] * d["delinq"]).sum() /
                d["reportPeriodEndActualBalanceAmount"].sum() * 100)
            add("cmbs_dq", "Target-area CMBS balance delinquent", "CRE", g, note="SEC EX-102; history builds monthly")

    ind = pd.DataFrame(rows)
    save(ind, "indicators", MARTS)
    save(pd.concat(series, ignore_index=True), "indicator_series", MARTS)


# ----------------------------------------------------------------------------- acquisition screen
# Words that mean the same industry in listing-speak vs NAICS-speak.
INDUSTRY_SYNONYMS = {
    "salon": "beauty", "barber": "beauty", "spa": "beauty", "nail": "beauty",
    "restaurant": "food", "cafe": "food", "pizza": "food", "bakery": "food", "eating": "food", "bar": "food",
    "catering": "food", "pub": "food", "tavern": "food", "taverns": "food", "bars": "food", "grill": "food", "snack": "food", "coffee": "food", "drinking": "food",
    "daycare": "childcare", "child": "childcare", "preschool": "childcare",
    "trucking": "freight", "truckload": "freight", "logistics": "freight", "transportation": "freight",
    "hvac": "hvac", "heating": "hvac", "conditioning": "hvac", "plumbing": "hvac",
    "laundromat": "laundry", "laundries": "laundry", "drycleaners": "laundry", "dry": "laundry",
    "landscaping": "landscape", "lawn": "landscape", "auto": "automotive", "automotive": "automotive",
    "car": "automotive", "repair": "repair", "dental": "dental", "dentists": "dental",
    "chiropractors": "chiro", "chiropractic": "chiro", "fitness": "fitness", "gym": "fitness",
    "physical": "fitness", "cleaning": "cleaning", "janitorial": "cleaning", "janitor": "cleaning",
    "accountants": "accounting", "accounting": "accounting", "cpa": "accounting", "tax": "accounting",
    "insurance": "insurance", "liquor": "liquor", "convenience": "cstore", "gas": "cstore",
    "pharmacy": "pharmacy", "pharmacies": "pharmacy", "veterinary": "vet", "pet": "pet",
    "hotel": "lodging", "motel": "lodging", "roofing": "construction", "contractors": "construction",
    "construction": "construction", "remodeling": "construction", "home": "home", "health": "health",
    "staffing": "staffing", "employment": "staffing", "printing": "printing", "sign": "printing",
    "franchise": "", "business": "", "services": "", "service": "", "for": "", "sale": "", "and": "",
    "other": "", "all": "", "the": "", "of": "", "in": "", "established": "", "profitable": "",
}


def _itokens(text) -> set:
    toks = re.findall(r"[a-z]+", str(text or "").lower())
    out = set()
    for t in toks:
        t2 = INDUSTRY_SYNONYMS.get(t, t.rstrip("s") if len(t) > 4 else t)
        if t2 and len(t2) > 2:
            out.add(t2)
    return out


def build_opportunities():
    """Find businesses that may be cheap because the CAPITAL STRUCTURE is stressed, not the operation.

    First principles: a business with good unit economics but a loan whose payment jumped (variable
    rate) or that was over-levered is worth more to a buyer with clean financing than to its current
    owner. Distress from a dying industry or bad operations is not an opportunity: it transfers to you.
    So we score: (a) financial distress (model PD, payment shock), (b) operational resilience
    (industry's historical charge-off rate is LOW, business has survived several years), and
    (c) a rough price floor = what's still owed to the lender (they must be paid or agree to a short sale).
    Output is LOCAL ONLY (gitignored): it names private businesses.
    """
    if not exists("sb_units", MARTS):
        return
    sb = load("sb_units", MARTS)
    ga = load("sba_loans_ga")
    res = ga[ga["LoanStatus"].isin(["PIF", "CHGOFF"])].copy()
    res["n4"] = res["NaicsCode"].astype(str).str[:4]
    res["n2"] = res["NaicsCode"].astype(str).str[:2]
    r4 = res.groupby("n4")["LoanStatus"].agg(lambda s: (s == "CHGOFF").mean()).where(res.groupby("n4").size() >= 25)
    r2 = res.groupby("n2")["LoanStatus"].agg(lambda s: (s == "CHGOFF").mean())
    sb["n4"] = sb["NaicsCode"].astype(str).str[:4]
    sb["n2"] = sb["NaicsCode"].astype(str).str[:2]
    sb["industry_chgoff_rate"] = sb["n4"].map(r4).fillna(sb["n2"].map(r2))
    # remaining balance (approx): amortise original amount at current est. rate over the term
    rate = sb["rate_now_est"].fillna(sb["InitialInterestRate"]).fillna(8.0) / 1200
    n = sb["TermInMonths"].clip(lower=12).fillna(120)
    k = (sb["loan_age_years"] * 12).clip(lower=0)
    with np.errstate(over="ignore", invalid="ignore"):
        frac = ((1 + rate) ** n - (1 + rate) ** k) / ((1 + rate) ** n - 1)
    sb["est_balance_now"] = (sb["GrossApproval"] * frac.clip(0, 1)).where(k < n, 0.0)
    pr = lambda s: s.rank(pct=True)
    sb["remaining_share"] = (sb["est_balance_now"] / sb["GrossApproval"]).clip(0, 1)
    # a loan that is mostly repaid isn't pressuring the owner, however high its rate went
    sb["financial_distress"] = ((0.6 * pr(sb["pd_4y_base"]) + 0.4 * pr(sb["payment_shock_pct"].fillna(0)))
                                * (0.4 + 0.6 * sb["remaining_share"])) * 100
    sb["operational_quality"] = (0.6 * (1 - pr(sb["industry_chgoff_rate"].fillna(sb["industry_chgoff_rate"].median())))
                                 + 0.4 * pr(sb["loan_age_years"].clip(upper=10))) * 100
    sb["distress_type"] = np.where((sb["payment_shock_pct"] >= 0.10) & (sb["operational_quality"] >= 50),
                                   "rate-driven (fixable with new financing)",
                                   np.where(sb["financial_distress"] >= 70, "operational / industry", "low distress"))
    sb["opportunity_score"] = (0.55 * sb["financial_distress"] + 0.45 * sb["operational_quality"]).round(1)
    cols = ["BorrName", "BorrStreet", "BorrCity", "BorrZip5", "place", "NaicsDescription", "BusinessType",
            "BankName", "GrossApproval", "est_balance_now", "remaining_share", "ApprovalDate", "loan_age_years",
            "FixedorVariableInterestInd", "InitialInterestRate", "rate_now_est", "payment_shock_pct",
            "pd_4y_base", "industry_chgoff_rate", "JobsSupported", "FranchiseName",
            "financial_distress", "operational_quality", "distress_type", "opportunity_score"]
    off = sb[(sb["GrossApproval"] >= 50_000) & (sb["remaining_share"] >= 0.15)][[c for c in cols if c in sb]]  # micro loans say little about the business
    save(off.sort_values("opportunity_score", ascending=False), "opp_offmarket", MARTS)

    # ---- listings: cheap screen + probabilistic match to SBA borrowers
    if not exists("listings"):
        log.info("no listings loaded; skipping listing match")
        return
    L = load("listings")
    L = L[L["in_target_area"]].reset_index(drop=True)
    if L.empty:
        return
    L["ltokens"] = (L["title"].fillna("") + " " + L["category"].fillna("")).map(_itokens)
    sb_all = sb.copy()
    sb_all["city_norm"] = sb_all["BorrCity"].str.lower().str.strip()
    sb_all["itok"] = sb_all["NaicsDescription"].map(_itokens)
    # name tokens that are distinctive: drop any word that appears in industry vocabulary
    vocab = set(re.findall(r"[a-z]+", " ".join(ga["NaicsDescription"].dropna().unique()).lower())) | set(INDUSTRY_SYNONYMS) | {
        "group", "enterprises", "enterprise", "holdings", "company", "ventures", "solutions", "partners", "academy",
        "center", "shop", "llc", "corp", "georgia", "atlanta", "marietta", "smyrna", "austell", "kennesaw", "acworth",
        "douglasville", "mableton", "cobb", "express", "premier", "quality", "best", "first", "american"}
    sb_all["name_tok"] = sb_all["BorrName"].fillna("").str.lower().str.findall(r"[a-z]{4,}") \
        .map(lambda t: {w for w in t if w not in vocab})
    sb_all["fr_tok"] = sb_all["FranchiseName"].fillna("").str.lower().str.findall(r"[a-z]{4,}").map(set)
    matches = []
    for _, l in L.iterrows():
        cand = sb_all
        if pd.notna(l.get("city_norm")) and l["city_norm"]:
            cand = cand[cand["city_norm"] == l["city_norm"]]
        elif pd.notna(l.get("zip5")):
            cand = cand[cand["BorrZip5"] == l["zip5"]]
        if pd.notna(l.get("listed_date")):
            cand = cand[cand["ApprovalDate"] < l["listed_date"]]
        if cand.empty:
            continue
        lt = l["ltokens"]
        text_tok = set(re.findall(r"[a-z]{4,}", f"{l.get('title','')} {l.get('description','')}".lower()))
        ind = cand["itok"].map(lambda t: len(t & lt) / max(1, min(len(t), len(lt))) if lt else 0)
        # a name hit needs the franchise brand, or every distinctive word of the borrower's name, in the listing
        name = cand.apply(lambda r: 1.0 if (r["fr_tok"] and r["fr_tok"] <= text_tok) or
                          (r["name_tok"] and r["name_tok"] <= text_tok) else 0.0, axis=1)
        if pd.notna(l.get("asking_price")) and l["asking_price"] > 0:
            ratio = l["asking_price"] / cand["GrossApproval"]
            size = np.exp(-np.abs(np.log(ratio / 1.4)))  # acquisition loans fund ~70-90% of price
        else:
            size = pd.Series(0.5, index=cand.index)
        score = (0.55 * ind + 0.25 * size + 0.20 * (cand["financial_distress"] / 100)).where(name == 0, 0.95)
        top = cand.assign(match_score=score, industry_sim=ind, size_fit=size, name_hit=name) \
            .nlargest(3, "match_score")
        keep = (top["match_score"] >= 0.5) & ((top["size_fit"] >= 0.25) | (top["name_hit"] > 0))
        for _, c in top[keep].iterrows():
            matches.append({
                "listing_title": l.get("title"), "listing_url": l.get("url"), "listing_city": l.get("city"),
                "listing_category": l.get("category"), "asking_price": l.get("asking_price"),
                "cash_flow": l.get("cash_flow"), "revenue": l.get("revenue"),
                "price_to_cash_flow": l.get("price_to_cash_flow"), "listed_date": l.get("listed_date"),
                "BorrName": c["BorrName"], "BorrStreet": c["BorrStreet"], "NaicsDescription": c["NaicsDescription"],
                "GrossApproval": c["GrossApproval"], "ApprovalDate": c["ApprovalDate"], "est_balance_now": c["est_balance_now"],
                "payment_shock_pct": c["payment_shock_pct"], "pd_4y_base": c["pd_4y_base"],
                "distress_type": c["distress_type"], "match_score": round(float(c["match_score"]), 3),
                "match_basis": "name/franchise in listing" if c["name_hit"] else
                               f"same city; industry sim {c['industry_sim']:.2f}; size fit {c['size_fit']:.2f}",
                "price_vs_loan_owed": (l.get("asking_price") or np.nan) / c["est_balance_now"] if c["est_balance_now"] else np.nan,
            })
    save(pd.DataFrame(matches), "opp_listing_matches", MARTS)
    cheap = L.assign(cheap_rank=L["price_to_cash_flow"].rank()).sort_values("price_to_cash_flow")
    save(cheap.drop(columns=["ltokens"]), "opp_listings_target", MARTS)


def build_warehouse():
    """A DuckDB file with a view per parquet table, for ad-hoc SQL."""
    db = duckdb.connect(str(DATA / "warehouse.duckdb"))
    for layer, schema in ((CLEAN, "clean"), (MARTS, "marts")):
        db.execute(f"create schema if not exists {schema}")
        for p in sorted(layer.glob("*.parquet")):
            db.execute(f"create or replace view {schema}.{p.stem} as select * from read_parquet('{p}')")
    db.close()


def run():
    for step in (build_small_business, build_cre, build_homes, build_zip_housing,
                 build_mortgage_forecast, build_indicators, build_opportunities, build_warehouse):
        try:
            step()
        except Exception:  # noqa: BLE001
            log.exception("build step %s failed", step.__name__)
            if step is build_indicators:
                # Indicators are the dashboard. Re-rendering the old file with
                # a fresh timestamp is worse than failing the run loudly.
                raise
