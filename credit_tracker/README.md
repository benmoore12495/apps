# Credit Stress Tracker: Smyrna, Marietta, Austell (Cobb + Douglas, GA)

A data pipeline that tracks whether higher interest rates are turning into defaults for real local
households, small businesses and commercial properties, and flags where they are likely to show up next.

Dashboard: `site/index.html` (self-contained; opens from disk or GitHub Pages).

## The idea, from first principles

A loan goes bad when **two triggers happen together**:

1. **Can't pay**: income or NOI falls, or the payment rises.
2. **Can't get out**: the borrower can't sell or refinance (thin or negative equity, or a refi at today's rates doesn't pencil).

Rates reach each segment through a different channel, so each needs its own measurements:

| Segment | How rates bite | "Can't pay" measures | "Can't get out" measures |
|---|---|---|---|
| **Homes** | Weakly. ~All are 30-yr fixed, so stress comes from jobs and from recent buyers' thin equity | County unemployment, Sahm-style trigger, 30-89 day delinquency (leads 90+), evictions | Mark-to-market LTV of 2021-25 buyers (HMDA), listings piling up, pending ratio |
| **Small business** | **Immediately.** ~80-90% of SBA 7(a) loans float off prime | Per-borrower payment shock since origination, modelled probability of default (PD), bank C&I noncurrent rates | Realized SBA charge-offs |
| **CRE** | **At maturity.** Loans written at 3-4% refinance at 7-8% | NOI vs underwriting, occupancy trend, CMBS delinquency, special servicing | DSCR and debt yield at today's refi rate, maturity wall, bank CRE noncurrent rates |

## Data sources (all public and free unless noted)

| Source | Grain | Cadence / lag | What it gives | Module |
|---|---|---|---|---|
| **SBA 7(a)/504 FOIA** | **Each business loan** (name, street address, NAICS, lender, amount, rate, fixed/variable, term, jobs, outcome, charge-off $) | Quarterly, ~1 mo | Small-business unit table + training data for the default model | `sources/sba.py` |
| **SEC EDGAR CMBS, Form ABS-EE EX-102** | **Each CMBS loan and property** (address, type, sq ft, value, occupancy, NOI, DSCR, rate, maturity, payment status, servicer) | Monthly | CRE unit table; refi-shock math | `sources/cmbs.py` |
| **FFIEC HMDA** | Each mortgage origination, by census tract (rate, LTV, DTI, FHA/VA, value, income) | Annual, ~6 mo | Recent-buyer leverage, mark-to-market LTV by tract | `sources/hmda.py` |
| **CFPB/FHFA National Mortgage Database** | County (every GA county), metro, state | Monthly data, published quarterly, ~2 qtr lag | Mortgages 30-89 and 90+ days delinquent since 2008 | `sources/cfpb_nmdb.py` |
| **Realtor.com research** | ZIP and county | Monthly | Active and new listings, price cuts, days on market, pending ratio | `sources/realtor.py` |
| **FDIC BankFind (call reports)** | Each GA bank | Quarterly, ~2 mo | Noncurrent CRE, construction, multifamily, 1-4 family and C&I loans; CRE concentration | `sources/fdic.py` |
| **Eviction Lab** | Census tract | Weekly | Eviction filings vs pre-pandemic baseline | `sources/evictions.py` |
| **BLS LAUS** | County, MSA, state | Monthly, ~1 mo | Unemployment, labor force | `sources/bls.py` |
| **Freddie Mac PMMS; Fed H.15** | National | Weekly | 30-yr mortgage rate, prime, fed funds, Treasuries | `sources/rates.py` |
| FRED (optional key) | National | Varies | Bank delinquency rates by loan type, GA claims, HY spreads | `sources/rates.py` |
| RentCast (paid, optional) | **Each listing** | Daily | For-sale status, list price, days on market | `sources/paid_listings.py` |
| ATTOM (paid, optional) | **Each property** | Daily | Pre-foreclosure (GA notice of sale), auction, REO; recorded mortgages | `sources/paid_listings.py` |

### What I looked at and did not use (yet)

- **Freddie/Fannie loan-level performance**: the best data for training a mortgage default model (3-digit ZIP "300" covers the area). It needs a free registration and the files are large. It's the next upgrade for the home-level model.
- **HUD USPS vacancy by tract** (residential and business vacancy): the best occupancy measure, but access is limited to government, education and nonprofit users.
- **Cobb Tax Commissioner delinquent-tax list** (PDF, parcel level): a good early-distress signal, but the download was blocked from this environment. It's worth adding with a PDF parser.
- **Cobb parcel / assessor bulk data**: sold by the county (~$22K countywide) or through ReportAllUSA / Landrecords. RentCast or ATTOM cover the same need per property for much less.
- **Foreclosure notices** (MDJ legal ads, georgiapublicnotice.com): Georgia forecloses out of court, so the notice of sale is the first public default signal. These are scrapeable, but ATTOM is the clean way to get them.
- **Census ACS / County Business Patterns**: annual structural context; needs a free key.
- **CourtListener bankruptcy dockets (N.D. Ga)**: possible future source for business bankruptcies by name.

### Is paid data on the critical path?

The **small-business** and **CRE** layers are already unit level and free. The gap is **homes at the property level**:
- is this house for sale, and at what price → **RentCast** (published plans from free to about $449/mo)
- is it in pre-foreclosure → **ATTOM** (about $95/mo entry, quoted on request above that)

Both connectors are written and switch on when `RENTCAST_API_KEY` / `ATTOM_API_KEY` are set. Start with RentCast. Add ATTOM only if you want foreclosure events by address.

## Unit tables and models (`data/marts/`)

| Table | One row per | Key fields |
|---|---|---|
| `sb_units` | active SBA loan in target ZIPs | borrower, industry, lender, rate then/now, payment shock, PD base/stress, risk percentile |
| `sb_resolved` | paid-off / charged-off SBA loan in target ZIPs | charge-off date and loss |
| `cre_units` | CMBS-financed property in target area | balance (allocated), maturity, note vs refi rate, DSCR at refi, debt yield, occupancy then/now, NOI vs underwriting, payment status, risk flags |
| `home_tract` | census tract | 5-yr purchase volume, FHA share, DTI>45% share, mark-to-market LTV, evictions, fragility score |
| `home_vintages` | county × purchase year | median rate, FHA share, price change since purchase, share with LTV>94% |
| `zip_housing` | ZIP | listings, price, days on market, price cuts, pending ratio (+YoY) |
| `mortgage_forecast` | metro county | 6-month-ahead 90+ delinquency forecast, base and stress |
| `indicators` / `indicator_series` | indicator | latest, year-ago, risk percentile since 2012, red/amber/green |

**Models (deliberately simple and transparent):**

- **SBA default (`build_small_business`)**: logistic regression on ~19K Georgia SBA loans approved 2010–2022.
  - **Outcome:** charged off within 4 years of approval.
  - **Features:** spread over prime at approval, fixed/variable, prime change × variable, change in Georgia unemployment, size, term, guaranty share, industry, business age, processing program.
  - **Performance:** holdout AUC ≈ 0.86, well calibrated by quintile.
  - **Caveat:** 2010–2022 had little rate variation, so the model learns rate sensitivity weakly. The direct payment-shock calculation is the rate channel to watch.
  - **Caveat:** active loans' current delinquency isn't public. These are risk scores, not observed delinquencies.
- **County mortgage forecast (`build_mortgage_forecast`)**: panel regression over 7 metro counties, 2009 onward, excluding the 2020–21 forbearance period.
  - **Formula:** 90+ rate in 6 months ~ 90+ now + 30-89 now + 12-month change in unemployment + 12-month change in the mortgage rate.
  - **Fit:** R² 0.96, typical error ±0.47 pts.
  - **Sensitivity:** +1 pt unemployment adds about 0.33 pts of 90+ delinquency. Mortgage rates add roughly zero, consistent with a market that's mostly fixed-rate.
- **CRE refi shock (`build_cre`)**: refi rate = 10-yr Treasury + an assumed spread by property type (`REFI_SPREAD` in `build.py`), amortized over 30 years.
  - Flags properties that mature within 24 months and fail DSCR 1.25 or an 8% debt yield at that rate.
  - Portfolio-loan balances are allocated by appraised value. Pari-passu note pieces are summed across trusts.
- **Home mark-to-market LTV (`build_homes`)**: estimates today's balance by amortizing each HMDA loan, and today's value as origination value × the county change in listing price per sq ft. **Caveat:** listing prices are not sale prices, and county-level price moves blur tract-level differences.

## Running it

```bash
cd credit_tracker
pip install -r requirements.txt
export SEC_USER_AGENT="Your Name you@example.com"   # SEC asks for contact info
python -m tracker all            # extract -> build -> report  (~10 min first run; SBA/Realtor files are large)
python -m tracker extract --only rates,bls        # just some sources
python -m tracker extract --only cmbs --cmbs-mode discover   # full re-scan of all ~380 CMBS trusts (~6 min)
python -m tracker build && python -m tracker report
duckdb data/warehouse.duckdb "select propertyName, dscr_at_refi from marts.cre_units order by risk_score desc limit 10"
```

Change the geography in `config.yaml` (counties, ZIPs). Everything downstream follows it.

**Storage layout:**
- `data/raw/`: downloads exactly as received; a disposable cache, gitignored.
- `data/clean/`: one Parquet table per source, filtered to Georgia or the target area; rebuilt every run.
- `data/marts/`: unit tables, model outputs and indicators; committed.
- `data/warehouse.duckdb`: SQL views over all Parquet tables.
- `site/`: the dashboard.

Sources that only show current state (CMBS loan status) are appended to a committed history table, `cmbs_loans_history`, so a time series builds up.

**Scheduling:** `.github/workflows/credit-tracker.yml` runs every Thursday, then commits the marts and dashboard back to the repo.
- Add the repository secret `SEC_USER_AGENT`.
- Optionally add `FRED_API_KEY` (free), `BLS_API_KEY` (free), `RENTCAST_API_KEY` and `ATTOM_API_KEY`.

If the committed data outgrows git, point `common.py`'s `CLEAN`/`MARTS` at an S3/R2/GCS bucket or MotherDuck. The table layout stays the same.

## Acquisition screen (private, local only)

The goal: find businesses that are cheap because their **balance sheet** is stressed, not their **operation**.
A business whose variable-rate SBA payment jumped is worth more to a buyer with clean financing than to its owner.
A business in a weak industry is not a bargain, because those problems come with it. `build_opportunities` produces:

| Table (gitignored) | What it is |
|---|---|
| `opp_offmarket` | Active SBA borrowers with ≥$50K loans and ≥15% still owed, scored on financial distress (PD, payment shock, weighted by balance owed) and operational quality (the industry's historical Georgia charge-off rate, years survived). Includes an estimate of what's still owed: the lender's lien is the practical price floor unless it agrees to a short sale. |
| `opp_listing_matches` | Business-for-sale listings in the target area, each matched to up to 3 SBA borrowers that could be the seller: same city, industry similarity, price vs loan size, or a name/franchise appearing in the listing. Listings are usually anonymized, so treat these as leads to confirm with the broker. |
| `opp_listings_target` | Target-area listings ranked by asking price ÷ cash flow (main-street norm is ~2–3.5× SDE). |

Open it at `site/private/index.html` after `python -m tracker all`. **Never commit it**: this repo is public, and the
page lists named private businesses next to model scores built from public records. Those scores are screening
estimates, not facts about any business.

### Getting listings in (`data/inbox/listings/`, gitignored)

BizBuySell, BizQuest and BusinessesForSale have **no public API**, and their terms restrict scraping, so the pipeline only reads files:

- **Free:** create saved-search email alerts on BizBuySell, BizQuest and LoopNet (Cobb, Douglas and Paulding counties, GA) and save the
  alert emails (`.eml`/`.html`) into the folder. The parser pulls URL, title, city/county, asking price, cash flow and revenue.
  It was tested on synthetic samples; check it against your first real alert.
- **Paid aggregators** (any CSV/XLSX export loads; column names are matched loosely):
  **SMB Listings** (smblistings.ai: free tier 100 listings/mo, Pro ~$199/mo for 10K/mo with an API and CSV export, per a third-party directory; verify on their site),
  **Kumo** (withkumo.com: aggregates broker listings; saved-search CSV export).
  An API connector can be added once you have a key and their docs.
- **Closed-deal comps for valuation:** BIZCOMPS and DealStats (BVR) sell small-business transaction data (day pass or subscription).

## Roadmap

1. **Freddie Mac loan-level data:** train a proper mortgage default model on ZIP3 300 and score the HMDA vintages with it.
2. **RentCast listings** as the home unit table, plus weekly snapshots to track listings that sit, get price cuts, or are withdrawn.
3. **Cobb delinquent tax list:** parse the PDF into a parcel-level table.
4. **History snapshots** of `sb_units` and `zip_housing`, so we can backtest which signals led.
5. **SMB Listings API connector** once a key is available; daily listing snapshots to catch price cuts and relistings.
6. **Business-level public signals:** Georgia Secretary of State dissolutions, N.D. Ga bankruptcy filings (CourtListener) and WARN notices, matched to SBA borrowers by name and address.
