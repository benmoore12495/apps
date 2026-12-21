"""Render marts into a single self-contained static dashboard: site/index.html.

No external JS/CSS: data is embedded as JSON and charts are drawn with vanilla JS + SVG, so the
page works from GitHub Pages, a file share, or an email attachment."""
from __future__ import annotations

import datetime as dt
import json
import math

import numpy as np
import pandas as pd

from .common import CFG, MARTS, ROOT, exists, load

SITE = ROOT / "site"


def _records(df: pd.DataFrame, cols=None, n=None):
    if cols:
        df = df[[c for c in cols if c in df]]
    if n:
        df = df.head(n)
    out = []
    for r in df.to_dict("records"):
        clean = {}
        for k, v in r.items():
            if isinstance(v, (pd.Timestamp, dt.date)):
                v = None if pd.isna(v) else str(v)[:10]
            elif isinstance(v, (float, np.floating)):
                v = None if (v is None or math.isnan(v) or math.isinf(v)) else round(float(v), 4)
            elif isinstance(v, (np.integer,)):
                v = int(v)
            elif isinstance(v, (np.bool_,)):
                v = bool(v)
            elif v is pd.NaT or (not isinstance(v, (str, bool, int)) and pd.isna(v)):
                v = None
            clean[k] = v
        out.append(clean)
    return out


def _series(keys, since="2015-01-01", monthly=True):
    s = load("indicator_series", MARTS)
    s = s[s["key"].isin(keys) & (s["date"] >= since)].copy()
    if monthly:
        s["date"] = pd.to_datetime(s["date"]).dt.to_period("M").dt.to_timestamp()
        s = s.groupby(["key", "date"], as_index=False)["value"].last()
    return {k: [[str(d)[:10], round(float(v), 3)] for d, v in zip(g["date"], g["value"])]
            for k, g in s.groupby("key")}


def payload(private: bool = False) -> dict:
    ind = load("indicators", MARTS)
    p = {"generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M UTC"), "region": CFG["region_name"],
         "indicators": _records(ind.sort_values(["segment", "label"])), "private": private}
    p["spark"] = _series(list(ind["key"]), since="2016-01-01")
    p["rates"] = _series(["mortgage30", "prime", "ust10"], since="2018-01-01")
    p["dq"] = _series([f"dq90_{f}" for f in CFG["counties"]] + [f"dq3089_{f}" for f in CFG["counties"]], since="2008-01-01")
    if exists("mortgage_forecast", MARTS):
        p["forecast"] = _records(load("mortgage_forecast", MARTS),
                                 ["county", "FIPSCode", "date", "dq_90_plus", "dq_30_89", "forecast_date", "forecast_dq_90_plus",
                                  "forecast_stress", "forecast_rmse", "model_r2", "beta_d12_unemp", "beta_dq_30_89"])
    if exists("sb_units", MARTS):
        sb = load("sb_units", MARTS)
        p["sb_top"] = _records(sb, ["BorrName", "BorrCity", "NaicsDescription", "BankName", "GrossApproval", "ApprovalDate",
                                    "FixedorVariableInterestInd", "InitialInterestRate", "rate_now_est", "payment_shock_pct",
                                    "pd_4y_base", "pd_4y_stress"], n=40)
        v = sb[sb["FixedorVariableInterestInd"] == "V"]
        p["sb_summary"] = {"active": int(len(sb)), "balance": float(sb["GrossApproval"].sum()),
                           "variable_share": float((sb["FixedorVariableInterestInd"] == "V").mean()),
                           "median_shock_var": float(v["payment_shock_pct"].median()) if len(v) else None,
                           "share_shock_10": float((v["payment_shock_pct"] >= 0.10).mean()) if len(v) else None,
                           "expected_defaults": float(sb["pd_4y_base"].sum()),
                           "prime_now": float(sb["prime_now"].iloc[0]) if len(sb) else None}
        p["sb_model"] = json.loads((MARTS / "sb_model_report.json").read_text())
        r = load("sb_resolved", MARTS)
        co = r[r["LoanStatus"] == "CHGOFF"].dropna(subset=["ChargeOffDate"])
        co = co[co["ChargeOffDate"] >= "2015-01-01"]
        q = co.groupby(co["ChargeOffDate"].dt.to_period("Q")).agg(n=("BorrName", "size"), usd=("GrossChargeOffAmount", "sum"))
        q = q.reindex(pd.period_range(q.index.min(), q.index.max(), freq="Q"), fill_value=0)
        p["sb_chgoff_q"] = [[str(k), int(v.n), float(v.usd)] for k, v in q.iterrows()]
        p["sb_recent_chgoffs"] = _records(co.sort_values("ChargeOffDate", ascending=False),
                                          ["BorrName", "BorrCity", "NaicsDescription", "GrossApproval", "ApprovalDate",
                                           "ChargeOffDate", "GrossChargeOffAmount", "InitialInterestRate"], n=25)
    if exists("sb_units", MARTS) and not private:
        # public build: no business names next to default scores -- aggregate by industry instead
        p.pop("sb_top", None); p.pop("sb_recent_chgoffs", None)
        sb = load("sb_units", MARTS)
        g = sb.groupby("NaicsDescription").agg(loans=("GrossApproval", "size"), approved=("GrossApproval", "sum"),
                                               variable_share=("FixedorVariableInterestInd", lambda s: (s == "V").mean()),
                                               median_shock=("payment_shock_pct", "median"), mean_pd=("pd_4y_base", "mean"))
        p["sb_by_industry"] = _records(g[g["loans"] >= 5].sort_values("mean_pd", ascending=False).reset_index(), n=30)
    if private:
        for t, n in (("opp_offmarket", 60), ("opp_listing_matches", 100), ("opp_listings_target", 100)):
            if exists(t, MARTS):
                p[t] = _records(load(t, MARTS), n=n)
    if exists("cre_units", MARTS):
        c_all = load("cre_units", MARTS)
        c = c_all[~c_all["resolved"]]
        p["cre"] = _records(c, ["propertyName", "propertyCity", "property_type", "balance_alloc", "maturityDate",
                                "months_to_maturity", "note_rate_pct", "refi_rate", "dscr_at_refi", "debt_yield",
                                "physicalOccupancySecuritization_pct", "mostRecentPhysicalOccupancy_pct", "noi_change_vs_uw",
                                "payment_status", "risk_flags", "risk_score", "largestTenant", "trust"])
        p["cre_summary"] = {
            "n_resolved": int(c_all["resolved"].sum()), "n": int(len(c)), "balance": float(c["balance_alloc"].sum()),
            "delinquent_bal": float(c.loc[c["delinquent"], "balance_alloc"].sum()),
            "n_delinquent": int(c["delinquent"].sum()), "n_special": int(c["in_special_servicing"].sum()),
            "maturing_24m_bal": float(c.loc[c["months_to_maturity"] <= 24, "balance_alloc"].sum()),
            "refi_wall_n": int(c["refi_wall_risk"].sum()),
            "refi_wall_bal": float(c.loc[c["refi_wall_risk"], "balance_alloc"].sum()),
            "by_type": _records(c.groupby("property_type").agg(n=("balance_alloc", "size"), balance=("balance_alloc", "sum"),
                                median_dscr_refi=("dscr_at_refi", "median"),
                                median_occ=("mostRecentPhysicalOccupancy_pct", "median")).reset_index()
                                .sort_values("balance", ascending=False)),
        }
        p["cre_maturity"] = _records(c.assign(y=pd.to_datetime(c["maturityDate"]).dt.year)
                                     .groupby("y")["balance_alloc"].sum().reset_index())
    if exists("home_tract", MARTS):
        t = load("home_tract", MARTS)
        p["tracts"] = _records(t, ["census_tract", "county", "purchases_5y", "median_rate", "share_fha", "share_dti_45plus",
                                   "median_mtm_ltv", "share_mtm_ltv_over_94", "evictions_12w", "evictions_12w_prior_yr",
                                   "tract_income_pct_msa", "fragility_score"], n=20)
    if exists("home_vintages", MARTS):
        p["vintages"] = _records(load("home_vintages", MARTS).sort_values(["county", "activity_year"]))
    if exists("zip_housing", MARTS):
        p["zips"] = _records(load("zip_housing", MARTS))
    p["banks"] = _series(["cb_nc_cre", "cb_nc_ci", "cb_nc_constr"], since="2021-01-01", monthly=False)
    return p


def run():
    """site/index.html: public-safe (committed). site/private/index.html: names + opportunities (gitignored)."""
    for private, out in ((False, SITE / "index.html"), (True, SITE / "private" / "index.html")):
        out.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(payload(private), default=str).replace("</", "<\\/")
        out.write_text(TEMPLATE.replace("__DATA__", data))
        print(f"wrote {out}")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Credit Stress Tracker - Smyrna / Marietta / Austell</title>
<style>
.viz-root{color-scheme:light;--surface-1:#fff;--page:#f9f9f9;--text-primary:#191919;--text-secondary:#666;
 --grid:#e7e7e7;--axis:#c2c2c2;--border:rgba(11,11,11,.10);--s1:#257de0;--s2:#f47230;--s3:#00b894;
 --good:#0aac23;--warning:#fbb315;--serious:#f18a59;--critical:#dc3c3d;}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;
 --page:#0b0b0b;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#303030;--axis:#474747;--border:rgba(255,255,255,.10);
 --s1:#338ced;--s2:#e76624;--s3:#00a888;}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-1:#191919;--page:#0b0b0b;--text-primary:#efefef;
 --text-secondary:#9c9c9c;--grid:#303030;--axis:#474747;--border:rgba(255,255,255,.10);--s1:#338ced;--s2:#e76624;--s3:#00a888;}
*{box-sizing:border-box}body{margin:0}
.viz-root{background:var(--page);color:var(--text-primary);font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;min-height:100vh}
main{max-width:1180px;margin:0 auto;padding:24px 20px 60px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:36px 0 4px}h3{font-size:14px;margin:18px 0 6px}
.sub{color:var(--text-secondary);margin:0 0 14px}
.card{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:16px;margin:12px 0}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:860px){.grid2{grid-template-columns:1fr}}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}
.tile{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:12px}
.tile .v{font-size:22px;font-weight:650}.tile .l{color:var(--text-secondary);font-size:12px}
table{border-collapse:collapse;width:100%;font-size:12.5px}th,td{padding:6px 8px;font-variant-numeric:tabular-nums;border-bottom:1px solid var(--grid);text-align:left;vertical-align:top}
th{color:var(--text-secondary);font-weight:600;position:sticky;top:0;background:var(--surface-1)}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.scroll{max-height:440px;overflow:auto}
.status{display:inline-flex;align-items:center;gap:6px;font-weight:600;white-space:nowrap}
.dot{width:10px;height:10px;border-radius:50%;display:inline-block}
svg text{fill:var(--text-secondary);font-size:11px}.legend{display:flex;gap:16px;flex-wrap:wrap;color:var(--text-secondary);font-size:12px;margin:4px 0}
.key{display:inline-block;width:14px;height:2px;vertical-align:middle;margin-right:6px}
.tip{position:fixed;pointer-events:none;background:var(--surface-1);border:1px solid var(--border);border-radius:8px;padding:8px 10px;
 font-size:12px;box-shadow:0 4px 14px rgba(0,0,0,.12);display:none;z-index:9}.tip b{font-size:13px}
.note{color:var(--text-secondary);font-size:12px}.toggle{float:right}
button{font:inherit;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--border);border-radius:6px;padding:4px 10px;cursor:pointer}
details summary{cursor:pointer;color:var(--text-secondary)}
</style></head>
<body><div class="viz-root"><main>
<button class="toggle" id="theme">Toggle theme</button>
<h1>Credit Stress Tracker</h1>
<p class="sub" id="hdr"></p>
<div class="card"><b>How to read this.</b> A loan defaults when two things happen together: the borrower <i>can't pay</i>
(lost income, a rising variable-rate payment, falling rents) <i>and can't get out</i> (can't sell or refinance because of thin
equity, or because refinancing at today's rates doesn't work). Rates hit each group through a different channel:
<b>homeowners</b> are mostly locked into fixed rates, so stress builds through jobs and equity; <b>small businesses</b> on
variable SBA loans feel prime-rate changes immediately; <b>commercial property</b> feels rates when the loan matures and has to be refinanced.</div>

<h2>Stress board</h2><p class="sub">Each indicator against its own history since 2012. Risk percentile = where today sits in that history, oriented so 100 = the worst reading since 2012. Signal: red = high percentile and worsening over the past year; amber = elevated or worsening; green = neither.</p>
<div class="card scroll" style="max-height:none"><table id="board"></table></div>

<h2>Rates</h2><p class="sub">The input that sets everything else. Weekly, Freddie Mac PMMS + Federal Reserve H.15.</p>
<div class="card"><div class="legend" id="rates-legend"></div><div id="rates"></div></div>

<h2>Homes</h2>
<div class="grid2">
 <div class="card"><h3>Mortgages 90+ days delinquent</h3><p class="note">CFPB/FHFA National Mortgage Database, monthly, county.</p>
  <div class="legend" id="dq-legend"></div><div id="dq"></div></div>
 <div class="card"><h3>6-month forecast of 90+ day delinquency</h3><p class="note" id="fc-note"></p><table id="fc"></table></div>
</div>
<div class="card"><h3>For-sale market by ZIP (Realtor.com, latest month)</h3><p class="note">Rising listings and falling pending ratio = sellers can't get out at their price. YoY in parentheses.</p><div class="scroll"><table id="zips"></table></div></div>
<div class="card"><h3>Recent buyers by purchase year: how much equity cushion?</h3><p class="note">HMDA owner-occupied purchase mortgages. Mark-to-market LTV = estimated balance today / estimated value today
(origination value moved by the county change in listing $/sqft). Above ~94% a seller can't cover a 6% sales cost.</p><div class="scroll"><table id="vint"></table></div></div>
<div class="card"><h3>Most fragile census tracts</h3><p class="note">Ranked on share FHA, share with debt-to-income over 45%, share with little equity, and recent eviction filings (equal weight).</p><div class="scroll"><table id="tracts"></table></div></div>

<h2>Small businesses</h2>
<div class="tiles" id="sb-tiles"></div>
<div class="card"><h3>SBA loans charged off per quarter, target ZIPs</h3><p class="note">Realized defaults from the SBA FOIA file (borrower level).</p><div id="chg"></div></div>
<div class="card"><h3 id="sb-title">Highest modelled default risk: active SBA loans in target ZIPs</h3><p class="note" id="sb-note"></p><div class="scroll"><table id="sb"></table></div></div>
<div class="card" id="sbco-card"><h3>Most recent charge-offs</h3><div class="scroll"><table id="sbco"></table></div></div>
<div id="opp" style="display:none">
<h2>Acquisition screen (private)</h2>
<div class="card note"><b>What this looks for:</b> businesses with a sound operation but a strained balance sheet. Distress caused by
a loan payment that jumped with prime is fixable by a buyer with clean financing; distress from a weak industry or bad operations transfers to you.
<b>Financial distress</b> = modelled default risk + payment shock, weighted by how much is still owed. <b>Operational quality</b> = low historical
charge-off rate for the industry + years survived. <b>Owed now</b> is a rough price floor: the SBA lender holds a lien and must be paid off or agree to a short sale.
These are screens built from public records, not verified facts about any business. Use them to decide whom to research or contact, nothing more.</div>
<div class="card"><h3>Off-market candidates: active SBA borrowers, ranked</h3><div class="scroll"><table id="opp-off"></table></div></div>
<div class="card"><h3>Listings that may belong to a stressed SBA borrower</h3><p class="note">Listings are usually anonymized, so these are <i>candidates</i>
matched on city, industry and size (an acquisition loan typically funds ~70-90% of the price). A franchise or business name appearing in the listing is a strong match. Confirm with the broker.</p><div class="scroll"><table id="opp-match"></table></div></div>
<div class="card"><h3>Target-area listings, cheapest by price ÷ cash flow</h3><p class="note">Main-street businesses typically sell at ~2-3.5× SDE. Under 2× is either a bargain or a problem.</p><div class="scroll"><table id="opp-list"></table></div></div>
</div>

<h2>Commercial real estate</h2>
<div class="tiles" id="cre-tiles"></div>
<div class="card"><h3>CMBS-financed properties in the target area</h3><p class="note">SEC EDGAR loan-level filings (exhibit EX-102), monthly. Refi rate = 10-yr Treasury + an assumed spread by property type,
30-yr amortization. Flags: delinquent, in special servicing, matures within 24 months, DSCR at refi below 1.25, debt yield below 8%, occupancy down 10+ points, NOI down 15%+ since underwriting.</p>
<div class="scroll"><table id="cre"></table></div></div>
<div class="grid2"><div class="card"><h3>By property type</h3><table id="cretype"></table></div>
<div class="card"><h3>Georgia community banks (<$10B): noncurrent loans</h3><p class="note">FDIC call reports, quarterly. Most small-business and CRE debt is held by banks, not CMBS.</p><div class="legend" id="bank-legend"></div><div id="banks"></div></div></div>

<h2>Sources &amp; caveats</h2>
<div class="card note" id="sources"></div>
</main><div class="tip" id="tip"></div></div>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const $ = id => document.getElementById(id);
const css = v => getComputedStyle(document.querySelector('.viz-root')).getPropertyValue(v).trim();
const fmt = {
  pct:(v,d=1)=>v==null?'-':(v*100).toFixed(d)+'%', num:(v,d=2)=>v==null?'-':Number(v).toFixed(d),
  usd:v=>v==null?'-':(Math.abs(v)>=1e6?'$'+(v/1e6).toFixed(1)+'M':Math.abs(v)>=1e3?'$'+(v/1e3).toFixed(0)+'K':'$'+Math.round(v)),
  int:v=>v==null?'-':Math.round(v).toLocaleString(), sign:(v,d=2)=>v==null?'-':(v>0?'+':'')+Number(v).toFixed(d)};
$('theme').onclick=()=>{const r=document.documentElement;const dark=r.dataset.theme?r.dataset.theme==='dark':matchMedia('(prefers-color-scheme: dark)').matches;r.dataset.theme=dark?'light':'dark';drawCharts();};
$('hdr').textContent = `${D.region} · built ${D.generated}`;
const tip=$('tip');
function showTip(e, title, rows){tip.replaceChildren();const t=document.createElement('div');t.style.color=css('--text-secondary');t.textContent=title;tip.append(t);
 rows.forEach(([color,label,val])=>{const r=document.createElement('div');const b=document.createElement('b');b.textContent=val+' ';const k=document.createElement('span');k.className='key';k.style.background=color;
 const l=document.createElement('span');l.textContent=label;r.append(k,b,l);tip.append(r);});
 tip.style.display='block';const x=Math.min(e.clientX+14,innerWidth-tip.offsetWidth-8);tip.style.left=x+'px';tip.style.top=(e.clientY+14)+'px';}
const hideTip=()=>tip.style.display='none';
function table(el, cols, rows){el.replaceChildren();const th=document.createElement('tr');
 cols.forEach(c=>{const h=document.createElement('th');h.textContent=c[0];if(c[2])h.className='n';th.append(h)});el.append(th);
 rows.forEach(r=>{const tr=document.createElement('tr');cols.forEach(c=>{const td=document.createElement('td');const v=c[1](r);
  if(v instanceof Node)td.append(v);else td.textContent=v==null?'-':v;if(c[2])td.className='n';tr.append(td)});el.append(tr)});}
const NS='http://www.w3.org/2000/svg';const mk=(t,a)=>{const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);return e};
function niceTicks(lo,hi,n=5){const s=(hi-lo)/n;const p=Math.pow(10,Math.floor(Math.log10(s)));const m=[1,2,2.5,5,10].find(m=>m*p>=s)*p;
 const out=[];for(let v=Math.floor(lo/m)*m;v<=hi+1e-9;v+=m)out.push(+v.toFixed(6));return out;}
function lineChart(el, series, {h=260, unit='%', dp=2, yMin=null}={}){
 el.replaceChildren();const W=el.clientWidth||900,H=h,m={l:44,r:70,t:10,b:24};
 const all=series.flatMap(s=>s.pts);if(!all.length)return;
 const xs=all.map(p=>+new Date(p[0])),ys=all.map(p=>p[1]);
 const x0=Math.min(...xs),x1=Math.max(...xs);let y0=yMin??Math.min(0,...ys),y1=Math.max(...ys)*1.08;
 const ticks=niceTicks(y0,y1);y1=Math.max(y1,ticks[ticks.length-1]);
 const X=t=>m.l+(t-x0)/(x1-x0)*(W-m.l-m.r),Y=v=>H-m.b-(v-y0)/(y1-y0)*(H-m.t-m.b);
 const svg=mk('svg',{width:W,height:H,role:'img'});
 ticks.forEach(v=>{svg.append(mk('line',{x1:m.l,x2:W-m.r,y1:Y(v),y2:Y(v),stroke:css('--grid')}));const t=mk('text',{x:m.l-6,y:Y(v)+4,'text-anchor':'end'});t.textContent=v+(unit==='%'?'%':'');svg.append(t)});
 const yrs=[];for(let y=new Date(x0).getFullYear();y<=new Date(x1).getFullYear();y++)yrs.push(y);
 const step=Math.ceil(yrs.length/10);yrs.forEach((y,i)=>{if(i%step)return;const t=+new Date(y+'-01-01');if(t<x0)return;const tx=mk('text',{x:X(t),y:H-6,'text-anchor':'middle'});tx.textContent=y;svg.append(tx)});
 svg.append(mk('line',{x1:m.l,x2:W-m.r,y1:Y(y0),y2:Y(y0),stroke:css('--axis')}));
 const ends=[];
 series.forEach(s=>{const d=s.pts.map((p,i)=>(i?'L':'M')+X(+new Date(p[0])).toFixed(1)+' '+Y(p[1]).toFixed(1)).join('');
  svg.append(mk('path',{d,fill:'none',stroke:s.color,'stroke-width':2,'stroke-linejoin':'round','stroke-linecap':'round','stroke-dasharray':s.dash||''}));
  const l=s.pts[s.pts.length-1];ends.push({y:Y(l[1]),x:X(+new Date(l[0])),s,l});});
 ends.sort((a,b)=>a.y-b.y);let last=-99;ends.forEach(e=>{svg.append(mk('circle',{cx:e.x,cy:e.y,r:4,fill:e.s.color,stroke:css('--surface-1'),'stroke-width':2}));
  let ly=Math.max(e.y+4,last+13);last=ly;const t=mk('text',{x:e.x+8,y:ly});t.textContent=e.l[1].toFixed(dp)+(unit==='%'?'%':'');t.style.fill=css('--text-primary');svg.append(t)});
 const cross=mk('line',{y1:m.t,y2:H-m.b,stroke:css('--axis'),visibility:'hidden'});svg.append(cross);
 const hit=mk('rect',{x:m.l,y:0,width:W-m.l-m.r,height:H,fill:'transparent'});svg.append(hit);
 hit.addEventListener('pointermove',e=>{const r=svg.getBoundingClientRect();const t=x0+(e.clientX-r.left-m.l)/(W-m.l-m.r)*(x1-x0);
  let best=null;series.forEach(s=>s.pts.forEach(p=>{const d=Math.abs(+new Date(p[0])-t);if(!best||d<best.d)best={d,date:p[0]}}));
  cross.setAttribute('x1',X(+new Date(best.date)));cross.setAttribute('x2',X(+new Date(best.date)));cross.setAttribute('visibility','visible');
  const rows=series.map(s=>{let q=null;s.pts.forEach(p=>{if(p[0]<=best.date)q=p});return [s.color,s.name,q?q[1].toFixed(dp)+(unit==='%'?'%':''):'-']});
  showTip(e,best.date.slice(0,7),rows)});
 hit.addEventListener('pointerleave',()=>{cross.setAttribute('visibility','hidden');hideTip()});
 el.append(svg);}
function legend(el, series){el.replaceChildren();series.forEach(s=>{const sp=document.createElement('span');const k=document.createElement('span');k.className='key';k.style.background=s.color;sp.append(k,document.createTextNode(s.name));el.append(sp)})}
function barChart(el, rows, {h=200}={}){ // rows: [label, value, extra]
 el.replaceChildren();const W=el.clientWidth||900,H=h,m={l:36,r:10,t:16,b:24};const mx=Math.max(1,...rows.map(r=>r[1]));
 const ticks=niceTicks(0,mx,4);const top=ticks[ticks.length-1];const Y=v=>H-m.b-v/top*(H-m.t-m.b);
 const svg=mk('svg',{width:W,height:H});ticks.forEach(v=>{svg.append(mk('line',{x1:m.l,x2:W-m.r,y1:Y(v),y2:Y(v),stroke:css('--grid')}));const t=mk('text',{x:m.l-6,y:Y(v)+4,'text-anchor':'end'});t.textContent=v;svg.append(t)});
 const slot=(W-m.l-m.r)/rows.length,bw=Math.min(24,slot-2);
 rows.forEach((r,i)=>{const x=m.l+i*slot+(slot-bw)/2,y=Y(r[1]),hgt=H-m.b-y;
  if(hgt>0){const rad=Math.min(4,hgt);svg.append(mk('path',{d:`M${x} ${H-m.b}V${y+rad}Q${x} ${y} ${x+rad} ${y}H${x+bw-rad}Q${x+bw} ${y} ${x+bw} ${y+rad}V${H-m.b}Z`,fill:css('--s1')}))}
  const hit=mk('rect',{x:m.l+i*slot,y:m.t,width:slot,height:H-m.t-m.b,fill:'transparent'});hit.addEventListener('pointermove',e=>showTip(e,r[0],[[css('--s1'),'loans charged off',r[1]],[css('--s1'),'dollars lost',fmt.usd(r[2])]]));hit.addEventListener('pointerleave',hideTip);svg.append(hit);
  if(r[0].endsWith('Q1')&&i%Math.ceil(rows.length/40*4)===0){const t=mk('text',{x:x+bw/2,y:H-6,'text-anchor':'middle'});t.textContent=r[0].slice(0,4);svg.append(t)}});
 svg.append(mk('line',{x1:m.l,x2:W-m.r,y1:Y(0),y2:Y(0),stroke:css('--axis')}));el.append(svg);}
function status(sig){const map={red:['--critical','Stressed'],amber:['--serious','Watch'],green:['--good','OK']};const [c,l]=map[sig]||['--axis','-'];
 const s=document.createElement('span');s.className='status';const d=document.createElement('span');d.className='dot';d.style.background=css(c);
 const icon=document.createElement('span');icon.textContent=sig==='red'?'▲':sig==='amber'?'●':'✓';icon.style.color=css(c);s.append(icon,document.createTextNode(l));return s;}
function spark(key){const pts=(D.spark[key]||[]);const W=110,H=26;const svg=mk('svg',{width:W,height:H});if(pts.length<2)return svg;
 const ys=pts.map(p=>p[1]);const lo=Math.min(...ys),hi=Math.max(...ys)||1;const X=i=>i/(pts.length-1)*(W-6)+1,Y=v=>H-3-(v-lo)/((hi-lo)||1)*(H-6);
 svg.append(mk('path',{d:pts.map((p,i)=>(i?'L':'M')+X(i)+' '+Y(p[1])).join(''),fill:'none',stroke:css('--s1'),'stroke-width':1.5}));
 svg.append(mk('circle',{cx:X(pts.length-1),cy:Y(ys[ys.length-1]),r:2.5,fill:css('--s1')}));return svg;}
const v2=(v,u)=>v==null?'-':u==='%'?Number(v).toFixed(2)+'%':u==='count'?fmt.int(v):Number(v).toFixed(2);
function drawStatic(){
 const order={red:0,amber:1,green:2};const inds=[...D.indicators].sort((a,b)=>(order[a.signal]-order[b.signal])||a.segment.localeCompare(b.segment));
 table($('board'),[['Signal',r=>status(r.signal)],['Segment',r=>r.segment],['Indicator',r=>r.label],['Latest',r=>v2(r.latest,r.unit),1],['As of',r=>{const sp=document.createElement('span');sp.style.whiteSpace='nowrap';sp.textContent=r.latest_date;return sp}],
  ['1 yr ago',r=>v2(r.year_ago,r.unit),1],['Risk pctile',r=>r.pctile_since_2012==null?'-':Math.round(r.pctile_since_2012),1],['Since 2016',r=>spark(r.key)],['Note',r=>r.note||'']],inds);
 if(D.forecast){const f=D.forecast[0];$('fc-note').textContent=`Panel model across 7 metro counties: 90+ rate in 6 months from today's 90+ rate, 30-89 day rate (it leads), 12-month change in unemployment and mortgage rates. R² ${fmt.num(f.model_r2)}, typical error ±${fmt.num(f.forecast_rmse)} pts. +1 pt unemployment adds ${fmt.num(f.beta_d12_unemp)} pts. Stress = +1 pt unemployment & +1 pt rates.`;
  table($('fc'),[['County',r=>r.county],['90+ now',r=>fmt.num(r.dq_90_plus,1)+'%',1],['30-89 now',r=>fmt.num(r.dq_30_89,1)+'%',1],['Forecast',r=>fmt.num(r.forecast_dq_90_plus,2)+'%',1],['Stress',r=>fmt.num(r.forecast_stress,2)+'%',1],['For',r=>(r.forecast_date||'').slice(0,7)]],
  [...D.forecast].sort((a,b)=>b.forecast_dq_90_plus-a.forecast_dq_90_plus));}
 if(D.zips)table($('zips'),[['ZIP',r=>r.postal_code],['Place',r=>r.place],['Median list',r=>fmt.usd(r.median_listing_price)+' ('+fmt.pct(r.median_listing_price_yy)+')',1],
  ['Active listings',r=>fmt.int(r.active_listing_count)+' ('+fmt.pct(r.active_listing_count_yy,0)+')',1],['Days on market',r=>fmt.int(r.median_days_on_market)+' ('+fmt.pct(r.median_days_on_market_yy,0)+')',1],
  ['Price-cut share',r=>fmt.pct(r.price_reduced_share,0),1],['Pending ratio',r=>fmt.num(r.pending_ratio,2)+' ('+fmt.pct(r.pending_ratio_yy,0)+')',1]],D.zips);
 if(D.vintages)table($('vint'),[['County',r=>r.county],['Purchase year',r=>r.activity_year],['Loans',r=>fmt.int(r.loans),1],['Median rate',r=>fmt.num(r.median_rate,2)+'%',1],['FHA share',r=>fmt.pct(r.share_fha,0),1],
  ['Price chg since',r=>fmt.pct(r.price_change_since_orig,0),1],['Median MTM LTV',r=>fmt.num(r.median_mtm_ltv,0)+'%',1],['Share LTV>94%',r=>fmt.pct(r.share_mtm_ltv_over_94,0),1]],D.vintages);
 if(D.tracts)table($('tracts'),[['Tract',r=>r.census_tract],['County',r=>r.county],['Buys (5y)',r=>fmt.int(r.purchases_5y),1],['Median rate',r=>fmt.num(r.median_rate,2)+'%',1],['FHA',r=>fmt.pct(r.share_fha,0),1],
  ['DTI>45%',r=>fmt.pct(r.share_dti_45plus,0),1],['LTV>94% now',r=>fmt.pct(r.share_mtm_ltv_over_94,0),1],['Evictions 12w',r=>fmt.int(r.evictions_12w)+' (yr ago '+fmt.int(r.evictions_12w_prior_yr)+')',1],['Score',r=>fmt.int(r.fragility_score),1]],D.tracts);
 if(D.sb_summary){const s=D.sb_summary,mo=D.sb_model;const tiles=[[fmt.int(s.active),'active SBA loans in target ZIPs'],[fmt.usd(s.balance),'originally approved'],[fmt.pct(s.variable_share,0),'variable-rate (pegged to prime)'],
  [s.prime_now+'%','prime rate now'],[fmt.pct(s.share_shock_10,0),'of variable loans paying 10%+ more than at origination'],[fmt.num(s.expected_defaults,0),'expected charge-offs over 4 yrs (model)']];
  const el=$('sb-tiles');el.replaceChildren();tiles.forEach(([v,l])=>{const d=document.createElement('div');d.className='tile';const a=document.createElement('div');a.className='v';a.textContent=v;const b=document.createElement('div');b.className='l';b.textContent=l;d.append(a,b);el.append(d)});
  $('sb-note').textContent=`Logistic model trained on ${fmt.int(mo.n_train)} Georgia SBA loans approved ${mo.train_window} (outcome: ${mo.outcome}; base rate ${fmt.pct(mo.base_rate)}). Holdout AUC ${mo.auc_holdout}, which is good at ranking risk. Stress = prime +1 pt & unemployment +1 pt. Payment shock = estimated payment now vs at origination (variable loans reset with prime).`;
  if(!D.private){$('sb-title').textContent='Default risk by industry: active SBA loans in target ZIPs';$('sbco-card').style.display='none';
   table($('sb'),[['Industry',r=>r.NaicsDescription],['Active loans',r=>r.loans,1],['Approved',r=>fmt.usd(r.approved),1],['Variable share',r=>fmt.pct(r.variable_share,0),1],['Median pmt shock',r=>fmt.pct(r.median_shock,0),1],['Avg 4-yr PD',r=>fmt.pct(r.mean_pd),1]],D.sb_by_industry||[]);}
  else table($('sb'),[['Borrower',r=>r.BorrName],['City',r=>r.BorrCity],['Industry',r=>r.NaicsDescription],['Lender',r=>r.BankName],['Amount',r=>fmt.usd(r.GrossApproval),1],['Approved',r=>r.ApprovalDate],['Type',r=>r.FixedorVariableInterestInd==='V'?'Variable':'Fixed'],
   ['Rate then → now',r=>fmt.num(r.InitialInterestRate,2)+' → '+fmt.num(r.rate_now_est,2),1],['Pmt shock',r=>fmt.pct(r.payment_shock_pct,0),1],['PD base',r=>fmt.pct(r.pd_4y_base),1],['PD stress',r=>fmt.pct(r.pd_4y_stress),1]],D.sb_top);
  if(D.private)table($('sbco'),[['Borrower',r=>r.BorrName],['City',r=>r.BorrCity],['Industry',r=>r.NaicsDescription],['Amount',r=>fmt.usd(r.GrossApproval),1],['Approved',r=>r.ApprovalDate],['Charged off',r=>r.ChargeOffDate],['Loss',r=>fmt.usd(r.GrossChargeOffAmount),1]],D.sb_recent_chgoffs);}
 if(D.cre_summary){const s=D.cre_summary;const tiles=[[fmt.int(s.n),'CMBS-financed properties'],[fmt.usd(s.balance),'loan balance (allocated)'],[fmt.int(s.n_delinquent)+' / '+fmt.usd(s.delinquent_bal),'delinquent (count / balance)'],
  [fmt.int(s.n_special),'in special servicing'],[fmt.usd(s.maturing_24m_bal),'maturing within 24 months'],[fmt.int(s.refi_wall_n)+' / '+fmt.usd(s.refi_wall_bal),'maturing within 24 months and refi doesn’t work']];
  const el=$('cre-tiles');el.replaceChildren();tiles.forEach(([v,l])=>{const d=document.createElement('div');d.className='tile';const a=document.createElement('div');a.className='v';a.textContent=v;const b=document.createElement('div');b.className='l';b.textContent=l;d.append(a,b);el.append(d)});
  table($('cre'),[['Property',r=>r.propertyName],['City',r=>r.propertyCity],['Type',r=>r.property_type],['Balance',r=>fmt.usd(r.balance_alloc),1],['Matures',r=>(r.maturityDate||'').slice(0,7)],
   ['Note → refi rate',r=>fmt.num(r.note_rate_pct,2)+' → '+fmt.num(r.refi_rate,2),1],['DSCR at refi',r=>fmt.num(r.dscr_at_refi,2),1],['Debt yield',r=>fmt.pct(r.debt_yield),1],
   ['Occupancy then → now',r=>fmt.num(r.physicalOccupancySecuritization_pct,0)+' → '+fmt.num(r.mostRecentPhysicalOccupancy_pct,0),1],['NOI vs UW',r=>fmt.pct(r.noi_change_vs_uw,0),1],['Status',r=>r.payment_status],['Flags',r=>r.risk_flags]],D.cre);
  table($('cretype'),[['Type',r=>r.property_type],['Properties',r=>r.n,1],['Balance',r=>fmt.usd(r.balance),1],['Median DSCR at refi',r=>fmt.num(r.median_dscr_refi,2),1],['Median occupancy',r=>fmt.num(r.median_occ,0)+'%',1]],s.by_type);}
 if(D.private){$('opp').style.display='block';
  table($('opp-off'),[['Business',r=>r.BorrName],['Address',r=>r.BorrStreet+', '+r.BorrCity],['Industry',r=>r.NaicsDescription],['Lender',r=>r.BankName],
   ['Loan',r=>fmt.usd(r.GrossApproval),1],['Owed now (est.)',r=>fmt.usd(r.est_balance_now),1],['Yrs',r=>fmt.num(r.loan_age_years,1),1],['Pmt shock',r=>fmt.pct(r.payment_shock_pct,0),1],
   ['Industry loss rate',r=>fmt.pct(r.industry_chgoff_rate),1],['Distress',r=>fmt.int(r.financial_distress),1],['Quality',r=>fmt.int(r.operational_quality),1],['Type',r=>r.distress_type],['Score',r=>fmt.num(r.opportunity_score,0),1]],D.opp_offmarket||[]);
  const ml=D.opp_listing_matches||[];if(!ml.length){$('opp-match').textContent='No listings loaded yet: drop CSV exports or alert emails into data/inbox/listings/ and rerun.';}
  else table($('opp-match'),[['Listing',r=>{const a=document.createElement('a');a.textContent=r.listing_title||'(untitled)';if(/^https?:/.test(r.listing_url||''))a.href=r.listing_url;a.target='_blank';a.rel='noopener noreferrer';return a}],
   ['City',r=>r.listing_city],['Asking',r=>fmt.usd(r.asking_price),1],['Cash flow',r=>fmt.usd(r.cash_flow),1],['Possible borrower',r=>r.BorrName],['Industry',r=>r.NaicsDescription],
   ['Owed (est.)',r=>fmt.usd(r.est_balance_now),1],['Pmt shock',r=>fmt.pct(r.payment_shock_pct,0),1],['Match',r=>fmt.num(r.match_score,2),1],['Basis',r=>r.match_basis]],ml);
  const lt=D.opp_listings_target||[];if(!lt.length){$('opp-list').textContent='No listings loaded yet.';}
  else table($('opp-list'),[['Listing',r=>{const a=document.createElement('a');a.textContent=r.title||'(untitled)';if(/^https?:/.test(r.url||''))a.href=r.url;a.target='_blank';a.rel='noopener noreferrer';return a}],['City',r=>r.city||r.county],
   ['Category',r=>r.category],['Asking',r=>fmt.usd(r.asking_price),1],['Cash flow',r=>fmt.usd(r.cash_flow),1],['Revenue',r=>fmt.usd(r.revenue),1],['Price ÷ CF',r=>fmt.num(r.price_to_cash_flow,2),1],['Source',r=>r.source]],lt);}
 const src=[['Rates','Freddie Mac PMMS (weekly); Federal Reserve H.15 (prime, fed funds, Treasuries). Optional: FRED (with a free API key) for bank delinquency rates and GA claims.'],
  ['Mortgage delinquency','CFPB/FHFA National Mortgage Database: county 30-89 and 90+ day rates, monthly since 2008, ~2-quarter lag.'],
  ['Home originations','FFIEC HMDA loan-level data (tract, rate, LTV, DTI, FHA), annual, ~6-month lag.'],
  ['Listings','Realtor.com research data by ZIP and county (monthly). Listing prices, not sale prices.'],
  ['Small business','SBA 7(a)/504 FOIA loan-level data, quarterly. Shows final outcomes only (paid in full or charged off); current delinquency of active loans is not public, hence the model.'],
  ['CRE','SEC EDGAR CMBS asset-level data (Form ABS-EE, EX-102), monthly. Covers CMBS only (~15-20% of CRE debt); balances of portfolio loans are allocated by appraised value; pari-passu pieces are summed.'],
  ['Banks','FDIC BankFind API call-report data for every Georgia bank, quarterly.'],
  ['Renters','Eviction Lab tracking system, Atlanta site: filings by tract, weekly.'],
  ['Jobs','BLS Local Area Unemployment Statistics (county), monthly.'],
  ['Not yet included','Property-level listings and pre-foreclosure notices (paid: RentCast / ATTOM; connectors ready); HUD USPS vacancy (restricted access); Cobb tax-delinquency list (PDF).']];
 const s=$('sources');s.replaceChildren();src.forEach(([a,b])=>{const p=document.createElement('p');const st=document.createElement('b');st.textContent=a+': ';p.append(st,document.createTextNode(b));s.append(p)});
}
function drawCharts(){
 const rs=[{name:'30-yr mortgage',pts:D.rates.mortgage30||[],color:css('--s1')},{name:'Prime',pts:D.rates.prime||[],color:css('--s2')},{name:'10-yr Treasury',pts:D.rates.ust10||[],color:css('--s3')}];
 legend($('rates-legend'),rs);lineChart($('rates'),rs,{});
 const fips=Object.keys(D.dq).filter(k=>k.startsWith('dq90_'));const names={'dq90_13067':'Cobb','dq90_13097':'Douglas'};
 const ds=fips.map((k,i)=>({name:names[k]||k,pts:D.dq[k],color:css(i?'--s2':'--s1')}));legend($('dq-legend'),ds);lineChart($('dq'),ds,{dp:1});
 if(D.sb_chgoff_q)barChart($('chg'),D.sb_chgoff_q);
 const bn={cb_nc_cre:'Nonres CRE',cb_nc_ci:'C&I (business)',cb_nc_constr:'Construction'};
 const bs=Object.keys(bn).filter(k=>D.banks[k]).map((k,i)=>({name:bn[k],pts:D.banks[k],color:css(['--s1','--s2','--s3'][i])}));legend($('bank-legend'),bs);lineChart($('banks'),bs,{h:220});
 drawStatic();
}
drawCharts();addEventListener('resize',()=>{clearTimeout(window._rt);window._rt=setTimeout(drawCharts,150)});
</script></body></html>"""
