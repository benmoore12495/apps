"""Georgia bank health from FDIC call reports (BankFind API, quarterly, no key).

Banks are where most small-business and CRE credit actually sits (CMBS is only a slice), so the
balance sheets of local/community banks are the best public window on loan stress that is not
securitized: noncurrent (90+ days or nonaccrual) rates by loan type, CRE concentration vs capital,
net charge-offs. Amounts are in $000s."""
import pandas as pd

from ..common import CFG, http_get, save

API = "https://api.fdic.gov/banks"
FIELDS = ["REPDTE", "CERT", "NAME", "ASSET", "LNLSNET", "EQ", "RBCT1J", "RBC1AAJ", "IDT1CER", "ROA",
          "LNRE", "LNRECONS", "LNRENRES", "LNRENROW", "LNRENROT", "LNREMULT", "LNRERES", "LNCI",
          "NCLNLSR", "NTLNLSR", "NCRE", "NCRECONS", "NCRENRES", "NCREMULT", "NCRERES", "NCCI",
          "P3RE", "NTRE", "NTCI"]


def run(quarters: int = 24):
    inst = http_get(f"{API}/institutions", params={
        "filters": f"STALP:{CFG['state_abbr']} AND ACTIVE:1",
        "fields": "CERT,NAME,CITY,COUNTY,STCNTY,ASSET,ZIP", "limit": 1000}).json()
    banks = pd.DataFrame([d["data"] for d in inst["data"]])
    start = (pd.Timestamp.today() - pd.DateOffset(months=3 * quarters)).strftime("%Y%m%d")
    rows, offset = [], 0
    while True:  # one bulk query for every GA bank-quarter (avoids per-bank rate limits)
        j = http_get(f"{API}/financials", params={
            "filters": f"STALP:{CFG['state_abbr']} AND REPDTE:[{start} TO 99999999]",
            "fields": ",".join(FIELDS), "limit": 10000, "offset": offset}).json()
        rows += [d["data"] for d in j["data"]]
        offset += 10000
        if offset >= j["meta"]["total"]:
            break
    fin = pd.DataFrame(rows)
    fin["date"] = pd.to_datetime(fin["REPDTE"], format="%Y%m%d")
    fin = fin.merge(banks[["CERT", "CITY", "COUNTY", "ZIP"]], on="CERT", how="left")
    fin["hq_in_target_county"] = fin["COUNTY"].isin(list(CFG["counties"].values()))
    metro = list(CFG["counties"].values()) + list(CFG["benchmark_counties"].values()) + ["Cherokee", "Forsyth", "Henry"]
    fin["hq_in_metro_atlanta"] = fin["COUNTY"].isin(metro)
    # Regulatory CRE concentration: (construction + multifamily + non-owner-occ nonres) / capital
    cre = fin[["LNRECONS", "LNREMULT", "LNRENROT"]].sum(axis=1)
    fin["cre_to_capital"] = cre / fin["RBCT1J"].where(fin["RBCT1J"] > 0)
    fin["construction_to_capital"] = fin["LNRECONS"] / fin["RBCT1J"].where(fin["RBCT1J"] > 0)
    for num, den, name in (("NCRE", "LNRE", "noncurrent_re_rate"), ("NCRENRES", "LNRENRES", "noncurrent_cre_nonres_rate"),
                           ("NCRECONS", "LNRECONS", "noncurrent_construction_rate"),
                           ("NCREMULT", "LNREMULT", "noncurrent_multifamily_rate"),
                           ("NCRERES", "LNRERES", "noncurrent_1to4_rate"), ("NCCI", "LNCI", "noncurrent_ci_rate")):
        fin[name] = fin[num] / fin[den].where(fin[den] > 0)
    save(fin, "banks_ga_financials")
