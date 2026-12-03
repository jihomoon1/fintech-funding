"""Yearly KPIs for all seven companies, from the SEC's XBRL company facts (10-K annual figures only).

Three views:
  A. Share count   - weighted-average BASIC shares, indexed to the first full year (FY2022 = 100).
                     Basic, not diluted: diluted switches meaning between loss years and profit years.
  B. Self-funding  - net margin (net income / revenue) and return on equity (net income / ending equity).
  C. Cash returned - buybacks as a share of operating cash flow.

Same rules as build.py: tags from a fixed list, earliest-filed report wins for each (tag, fiscal year end),
missing stays blank (never zero), every value keeps its accession number and filing link.
"""
import csv
import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"

BASE_FY = 2022           # first full year: HOOD (IPO 2021) and SOFI (merger 2021) are partial years in FY2021
TICKERS = ["HOOD", "SOFI", "AFRM", "COIN", "UPST", "XYZ", "PYPL"]

# priority-ordered tags per metric. kind: "dur" = full-year flow, "inst" = balance at fiscal year end
TAGS = {
    "net_income": ("dur", ["NetIncomeLoss"]),
    "shares_basic": ("dur", ["WeightedAverageNumberOfSharesOutstandingBasic"]),
    "revenue": ("dur", ["Revenues", "RevenuesNetOfInterestExpense"]),          # SoFi only has the second
    "equity": ("inst", ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]),
    "operating_cash_flow": ("dur", ["NetCashProvidedByUsedInOperatingActivities"]),
    "buybacks": ("dur", ["PaymentsForRepurchaseOfCommonStock"]),
}
FILE_MAP = {}


def link(cik, accn):
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/{accn}-index.htm"


def _rows(facts, tag):
    u = facts.get(tag)
    return [r for unit in u["units"].values() for r in unit] if u else []


def _annual(rows, kind):
    """{period_end: row} from 10-K filings, earliest-filed wins."""
    out = {}
    for r in rows:
        if r.get("form") not in ("10-K", "10-K/A"):
            continue
        if kind == "dur":
            if "start" not in r:
                continue
            days = (dt.date.fromisoformat(r["end"]) - dt.date.fromisoformat(r["start"])).days
            if not 350 <= days <= 380:
                continue
        elif "start" in r:
            continue
        if r["end"] < "2021-01-01":
            continue
        cur = out.get(r["end"])
        if cur is None or (r["filed"], r["accn"]) < (cur["filed"], cur["accn"]):
            out[r["end"]] = r
    return out


def build():
    result, flat = {}, []
    for tk in TICKERS:
        f = next(RAW.glob(f"{tk}_CIK*.json"))
        data = json.loads(f.read_text())
        cik = data["cik"]
        facts = data["facts"]["us-gaap"]
        series = {}
        for metric, (kind, tags) in TAGS.items():
            got = {}
            for tag in tags:                      # first tag that has a value for a year wins
                for end, r in _annual(_rows(facts, tag), kind).items():
                    got.setdefault(end, dict(value=r["val"], tag=tag, accession=r["accn"], form=r["form"], filed=r["filed"],
                                             link=link(cik, r["accn"])))
            series[metric] = got
        years = sorted(series["net_income"])      # the spine: fiscal years in which a full-year net income exists
        rows = []
        for end in years:
            v = {m: series[m].get(end) for m in TAGS}
            val = lambda m: v[m]["value"] if v[m] else None
            ni, rev, eq, cfo, bb, sh = (val(m) for m in ("net_income", "revenue", "equity", "operating_cash_flow", "buybacks", "shares_basic"))
            rows.append(dict(
                fiscal_year_end=end, fy=int(end[:4]),
                net_income=ni, revenue=rev, equity=eq, operating_cash_flow=cfo, buybacks=bb, shares_basic=sh,
                net_margin_pct=(100.0 * ni / rev) if ni is not None and rev else None,
                roe_pct=(100.0 * ni / eq) if ni is not None and eq and eq > 0 else None,
                buyback_pct_cfo=(100.0 * bb / cfo) if bb is not None and cfo and cfo > 0 else None,
                sources={m: dict(tag=v[m]["tag"], accession=v[m]["accession"], form=v[m]["form"], link=v[m]["link"]) for m in TAGS if v[m]}))
            for m in TAGS:
                if v[m]:
                    flat.append(dict(company=tk, fiscal_year_end=end, metric=m, value=v[m]["value"], xbrl_tag=v[m]["tag"],
                                     accession=v[m]["accession"], form=v[m]["form"], filed=v[m]["filed"], source_link=v[m]["link"]))
        base = next((r for r in rows if r["fy"] == BASE_FY and r["shares_basic"]), None)
        for r in rows:
            r["share_index"] = (100.0 * r["shares_basic"] / base["shares_basic"]) if base and r["shares_basic"] else None
        result[tk] = rows
    with (ROOT / "data" / "kpi_annual.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["company", "fiscal_year_end", "metric", "value", "xbrl_tag", "accession", "form", "filed", "source_link"])
        w.writeheader()
        w.writerows(flat)
    return result


if __name__ == "__main__":
    res = build()
    for tk, rows in res.items():
        print(tk)
        for r in rows:
            f = lambda x, d=1: "  -  " if x is None else f"{x:,.{d}f}"
            print(f"  {r['fiscal_year_end']} NI {f(r['net_income'] and r['net_income']/1e6)} rev {f(r['revenue'] and r['revenue']/1e6)} eq {f(r['equity'] and r['equity']/1e6)} "
                  f"CFO {f(r['operating_cash_flow'] and r['operating_cash_flow']/1e6)} BB {f(r['buybacks'] and r['buybacks']/1e6)} "
                  f"| sh {f(r['shares_basic'] and r['shares_basic']/1e6)} idx {f(r['share_index'])} margin {f(r['net_margin_pct'])} roe {f(r['roe_pct'])} bb/cfo {f(r['buyback_pct_cfo'])}")
