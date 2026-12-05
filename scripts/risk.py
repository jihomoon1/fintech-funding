"""Risk views: debt coming due, liquidity, cost of funds, credit quality, capital, deal log, scorecard.

Inputs: data/risk_extract.json (figures taken from 10-Ks and 8-Ks; each one was checked by
scripts/verify_extract.py to appear word for word in the filing), plus goodwill/intangibles from the SEC
company-facts data. Anything computed here carries its arithmetic. Missing stays missing."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMES = {"HOOD": "Robinhood", "SOFI": "SoFi", "AFRM": "Affirm", "COIN": "Coinbase", "UPST": "Upstart", "XYZ": "Block", "PYPL": "PayPal"}
TICKERS = list(NAMES)

# Which verified figures count toward liquidity, picked by value so a changed extract fails loudly. USD millions.
LIQ = {
    "HOOD": dict(liquid=[4261.0, 152.0], unsecured=[1125.0], other=[2650.0],
                 note="Liquid assets include $152 million of stablecoin. The unused unsecured line is the parent revolver; the secured one belongs to the brokerage and was replaced by a $3,250 million facility in March 2026."),
    "SOFI": dict(liquid=[4929.452, 2211.358], unsecured=[50.0], other=[7180.0, 238.835, 147.6],
                 note="Does not count the risk that deposits leave. Warehouse and Federal Home Loan Bank capacity needs collateral; the filing does not say whether the $147.60 million of revolver capacity does."),
    "AFRM": dict(liquid=[1630.038, 647.811, 324.831], unsecured=[675.0], other=[5300.0],
                 note="The $5,300 million of funding-debt capacity needs loans as collateral."),
    "COIN": dict(liquid=[11285.452000000001, 309.765], unsecured=[], other=[],
                 note="No unused credit line was found in the 10-K or recent 8-Ks. That is the result of a search, not a stated zero. Cash includes payment stablecoins."),
    "UPST": dict(liquid=[652.388], unsecured=[], other=[],
                 note="The filing prints warehouse capacity but not the unused amount. $160.06 million of this cash also counts toward possible losses under co-investment arrangements."),
    "XYZ": dict(liquid=[6564.092000000001, 517.777, 188.887], unsecured=[775.0], other=[323.9],
                note="Customer funds are excluded. The revolver was raised to $900 million in January 2026."),
    "PYPL": dict(liquid=[12848.0], unsecured=[5000.0], other=[],
                 note="Includes long-term investments; $7,500 million is held by foreign subsidiaries. The revolver also backs the commercial paper program ($200 million outstanding)."),
}
MATURITY_NOTE = {
    "HOOD": "Only the Credit Card Funding Trust; the figure includes interest. Convertible notes of $2,200 million sold in June 2026 are not in this year-end schedule.",
    "SOFI": "Revolver and convertible notes only. Leaves out $54.11 million of student loan securitization debt, and deposits.",
    "AFRM": "Fiscal years ending June. Funding debt and securitizations are shown at final contractual dates; loan repayments may retire them sooner.",
    "COIN": "Senior and convertible notes. Excludes $452.1 million of short-term crypto and stablecoin borrowing with no stated schedule.",
    "UPST": "All borrowings on the balance sheet.",
    "XYZ": "Warehouse facilities plus senior and convertible notes.",
    "PYPL": "Term debt and Paidy, plus $200 million of commercial paper placed in 2026. The Q3 2026 report restates year-end short-term debt as $1,596 million, which is $200 million more than the $1,396 million of current term debt; treating that as the commercial paper is my inference. Excludes $2,000 million of notes issued in May 2026.",
}


def load():
    return json.loads((ROOT / "data" / "risk_extract.json").read_text())


def pick(ex, tk, sec, value):
    hits = [x for x in ex[tk][sec] if abs(x["value"] - value) < 0.0005]
    assert hits, f"{tk} {sec} {value} not found in risk_extract.json"
    return hits[0]


def ev(x):
    return dict(evidence=x["evidence"], link=x["link"], accession=x["accession"], form=x["form"])


def m2(x):
    return f"({abs(x):,.2f})" if x < 0 else f"{x:,.2f}"


def maturity(ex):
    out = {}
    for tk in TICKERS:
        base = 2027 if tk == "AFRM" else 2026           # first fiscal year after the balance-sheet date
        g = dict(next=0.0, y23=0.0, y45=0.0, later=0.0)
        items = []
        for x in ex[tk]["maturity"]:
            b = x["bucket"]
            if b == "thereafter":
                k = "later"
            else:
                off = int(b) - base
                assert off >= 0, (tk, b)
                k = "next" if off == 0 else "y23" if off <= 2 else "y45" if off <= 4 else "later"
            g[k] += x["value"]
            items.append(dict(bucket=b, instrument=x.get("instrument", ""), value=x["value"], **ev(x)))
        out[tk] = dict(groups=g, total=sum(g.values()), first_year=base, items=items, note=MATURITY_NOTE[tk])
    return out


def liquidity(ex, mat):
    out = {}
    for tk, c in LIQ.items():
        def get(vals, secs):
            rows = []
            for v in vals:
                sec = next(s for s in secs if any(abs(x["value"] - v) < 1e-6 for x in ex[tk][s]))
                x = pick(ex, tk, sec, v)
                rows.append(dict(label=x.get("label") or x.get("facility", ""), value=v, **ev(x)))
            return rows
        liquid = get(c["liquid"], ["cash"])
        uns = get(c["unsecured"], ["undrawn"])
        oth = get(c["other"], ["undrawn"])
        a, b, due = sum(r["value"] for r in liquid), sum(r["value"] for r in uns), mat[tk]["groups"]["next"]
        cover = (a + b) / due if due else None
        math = (f"({' + '.join(m2(r['value']) for r in liquid + uns)}) ÷ {m2(due)} = {cover:.1f}x" if cover else "No debt scheduled for the next year.")
        out[tk] = dict(liquid=a, unsecured=b, other=sum(r["value"] for r in oth), due_next=due, coverage=cover, math=math,
                       liquid_items=liquid, unsecured_items=uns, other_items=oth, note=c["note"])
    return out


def cost(ex):
    rows = []
    for tk in TICKERS:
        for x in ex[tk]["cost"]:
            measure = x.get("measure", "")
            if "spread over" in x["instrument"] or "margin" in x["instrument"].lower():
                measure = "spread over a benchmark rate"
            unit = "usd" if "interest expense" in measure.lower() else "pct"
            rows.append(dict(company=tk, instrument=x["instrument"], measure=measure, period=x.get("period", ""), value=x["value"], unit=unit, **ev(x)))
    dep, wh = pick(ex, "SOFI", "cost", 3.4), pick(ex, "SOFI", "cost", 5.31)
    highlight = dict(
        h="SoFi’s own numbers show why deposits matter.",
        text="In 2025 SoFi paid less on its interest-bearing deposits than on its warehouse borrowing. This is the clearest like-for-like funding-cost comparison in these filings.",
        math=f"Warehouse {wh['value']:.2f}% − deposits {dep['value']:.2f}% = {wh['value'] - dep['value']:.2f} percentage points.",
        bars=[dict(label="Interest-bearing deposits", value=dep["value"], **ev(dep)), dict(label="Warehouse facilities", value=wh["value"], **ev(wh))])
    return dict(rows=rows, highlight=highlight)


def credit(ex):
    rows = []

    def direct(tk, segment, measure, latest, prior, unit="pct"):
        a, b = pick(ex, tk, "credit", latest), pick(ex, tk, "credit", prior) if prior is not None else None
        rows.append(dict(company=tk, segment=segment, measure=measure, latest=a["value"], prior=b["value"] if b else None, unit=unit,
                         math="As printed in the filing.", **ev(a)))

    def ratio(tk, segment, measure, num, den, pnum, pden):
        n = [pick(ex, tk, "credit", v)["value"] for v in num]
        p = [pick(ex, tk, "credit", v)["value"] for v in pnum]
        d, pd = pick(ex, tk, "credit", den)["value"], pick(ex, tk, "credit", pden)["value"]
        a, b = 100 * sum(n) / d, 100 * sum(p) / pd
        math = f"Latest: ({' + '.join(m2(v) for v in n)}) ÷ {m2(d)} = {a:.2f}%. Prior: ({' + '.join(m2(v) for v in p)}) ÷ {m2(pd)} = {b:.2f}%. ($M, calculated)"
        rows.append(dict(company=tk, segment=segment, measure=measure, latest=a, prior=b, unit="pct", math=math, **ev(pick(ex, tk, "credit", num[0]))))

    direct("SOFI", "All loans", "Net charge-off rate", 2.07, 2.63)
    direct("SOFI", "Personal loans", "Net charge-off rate", 2.86, 3.54)
    direct("SOFI", "Student loans", "Net charge-off rate", 0.72, 0.64)
    direct("SOFI", "Credit card", "Net charge-off rate", 7.15, 14.46)
    ratio("AFRM", "Consumer loans held", "30 or more days past due (30–119 days)", [95.995, 77.621, 63.887], 9466.38, [66.944, 56.633, 47.732], 6957.58) if False else None
    a = [x for x in ex["AFRM"]["credit"]]
    val = lambda v: next(x["value"] for x in a if abs(x["value"] - v) < 0.01)
    ratio("AFRM", "Consumer loans held", "30–119 days past due", [val(95.995), val(77.621), val(63.887)], val(9466.38), [val(66.944), val(56.633), val(47.732)], val(6957.58))
    ratio("AFRM", "Consumer loans held", "Allowance for losses as share of loans", [val(563.295)], val(9560.74), [val(396.929)], val(7025.53))
    u = lambda v: next(x["value"] for x in ex["UPST"]["credit"] if abs(x["value"] - v) < 0.01)
    ratio("UPST", "Loans on balance sheet", "More than 90 days past due", [u(17.685)], u(1038.52), [u(11.236)], u(858.44))
    z = lambda v: next(x["value"] for x in ex["XYZ"]["credit"] if abs(x["value"] - v) < 0.01)
    ratio("XYZ", "Buy-now-pay-later receivables", "90 or more days past due", [z(101.021)], z(2910.19), [z(80.817)], z(2706.67))
    ratio("XYZ", "Buy-now-pay-later receivables", "Allowance for losses as share of balance", [z(239.865)], z(2910.19), [z(201.793)], z(2706.67))
    direct("PYPL", "Consumer loans", "More than 90 days outstanding", 1.4, 1.6)
    direct("PYPL", "Consumer loans", "Net charge-off rate (annualized, fourth quarter)", 4.0, 4.5)
    direct("PYPL", "Merchant loans", "More than 90 days outstanding", 3.5, 2.8)
    direct("PYPL", "Merchant loans", "Net charge-off rate (annualized, fourth quarter)", 7.3, 5.3)
    direct("HOOD", "Credit card", "All balances past due", 5.0, 7.0)
    direct("HOOD", "Credit card", "90 or more days past due", 2.0, 3.0)
    direct("HOOD", "Margin lending", "Margin balances ($M)", 16823.0, 7909.0, "usd")
    direct("COIN", "Institutional loans", "Loans outstanding ($M)", next(x["value"] for x in ex["COIN"]["credit"] if abs(x["value"] - 1354.69) < 0.01),
           next(x["value"] for x in ex["COIN"]["credit"] if abs(x["value"] - 644.165) < 0.01), "usd")
    return rows


def capital(ex, summary):
    latest = json.loads((ROOT / "data" / "raw" / "latest_10k.json").read_text()) if (ROOT / "data" / "raw" / "latest_10k.json").exists() else None
    tangible = []
    for tk in TICKERS:
        m = latest[tk]
        facts = json.loads(next((ROOT / "data" / "raw").glob(f"{tk}_CIK*.json")).read_text())["facts"]["us-gaap"]

        def at(tag):
            rows = [r for u in facts.get(tag, {}).get("units", {}).values() for r in u if r["accn"] == m["accession"] and r["end"] == m["period_end"]]
            return rows[0]["val"] / 1e6 if rows else None
        eq = summary[tk]["snapshot"]["chart"]["values_usd"]["total_equity"] / 1e6
        gw = at("Goodwill")
        intang = at("IntangibleAssetsNetExcludingGoodwill")
        note = ""
        if intang is None:
            intang = at("FiniteLivedIntangibleAssetsNet")
            note = "Only finite-lived intangibles are tagged."
        ok = gw is not None and intang is not None
        t = eq - gw - intang if ok else None
        tangible.append(dict(company=tk, equity=eq, goodwill=gw, intangibles=intang, tangible=t, share=100 * t / eq if ok else None, note=note,
                             math=f"{m2(eq)} − {m2(gw)} − {m2(intang)} = {m2(t)}" if ok else "Not tagged.",
                             link=summary[tk]["snapshot"]["source_link"], accession=m["accession"]))
    reg = []

    def row(tk, entity, metric, value, required, unit):
        x = next(x for x in ex[tk]["capital"] if abs(x["value"] - value) < 1e-6 and entity.split()[-1].lower() in x.get("entity", "").lower())
        reg.append(dict(company=tk, entity=entity, metric=metric, value=value, required=required, unit=unit, period=x.get("period", ""), **ev(x)))
    row("SOFI", "SoFi Bank", "Common equity Tier 1 ratio", 16.4, "7.0%", "pct")
    row("SOFI", "SoFi Bank", "Total risk-based capital ratio", 16.6, "10.5%", "pct")
    row("SOFI", "SoFi Bank", "Tier 1 leverage ratio", 13.5, "4.0%", "pct")
    sofi_h = [x for x in ex["SOFI"]["capital"] if "Technologies" in x.get("entity", "") and abs(x["value"] - 22.8) < 1e-6][0]
    reg.append(dict(company="SOFI", entity="SoFi Technologies (holding company)", metric="Common equity Tier 1 ratio (estimated)", value=22.8, required="7.0%", unit="pct", period=sofi_h.get("period", ""), **ev(sofi_h)))
    for tk, entity, value, req in [("HOOD", "Robinhood Securities (RHS)", 3532.0, "$373M"), ("COIN", "Coinbase Inc.", 2795.0, "$1,166M"), ("COIN", "Coinbase Custody Trust (CCTC)", 745.0, "$336M")]:
        x = pick(ex, tk, "capital", value)
        reg.append(dict(company=tk, entity=entity, metric="Net capital", value=value, required=req, unit="usd", period=x.get("period", ""), **ev(x)))
    return dict(tangible=tangible, regulatory=reg,
                note="Regulatory figures were found only for SoFi, Robinhood and Coinbase. Block, PayPal, Affirm and Upstart did not print comparable ratios in what was reviewed.")


PRECISION = {("SOFI", 450.0): "year", ("SOFI", 15600.0): "year", ("SOFI", 11000.0): "year", ("XYZ", 2300.0): "year", ("XYZ", 4500.0): "year",
             ("XYZ", 840.0): "year", ("UPST", 100.0, "2025-06-30"): "month", ("COIN", 2000.0): "month", ("COIN", 790.195): "year",
             ("PYPL", 7000.0): "year", ("PYPL", 6000.0): "year", ("PYPL", 15000.0): "month", ("PYPL", 130.0): "month"}


def deals(ex):
    rows = []
    for tk in TICKERS:
        for x in ex[tk]["deals"]:
            prec = PRECISION.get((tk, x["value"], x["date"])) or PRECISION.get((tk, x["value"])) or "day"
            rows.append(dict(company=tk, date=x["date"], precision=prec, type=x["type"], amount=x["value"], currency=x.get("currency", "USD"),
                             summary=x["summary"], counterparties=x.get("counterparties") or [], **ev(x)))
    return sorted(rows, key=lambda r: r["date"], reverse=True)


def balance_sheet(ex):
    rows = [dict(label=x["label"], value=x["value"], **ev(x)) for x in ex["HOOD"]["balance_sheet"]]
    liab = {r["value"] for r in rows}
    parts = [11986.0, 11626.0, 3782.0, 463.0, 914.0, 215.0]
    assert set(parts) <= liab and abs(sum(parts) - 28986.0) < 0.5 and 28986.0 in liab
    debt, equity = 602.0, 9151.0
    wide = 100 * equity / (equity + 28986.0)
    return dict(
        parts=[next(r for r in rows if r["value"] == v) for v in parts], total_liabilities=28986.0, equity=equity, total_assets=38137.0,
        text="The funding mix counts only deposits, borrowings and equity. Robinhood’s balance sheet is mostly other obligations: money it owes customers, and securities lent out. They are not borrowings it chose to raise, but they are claims on the company.",
        math=f"Equity share in the funding mix: {m2(equity)} ÷ ({m2(equity)} + {m2(debt)}) = {100 * equity / (equity + debt):.1f}%. "
             f"Equity share of the whole balance sheet: {m2(equity)} ÷ ({m2(equity)} + {m2(28986.0)}) = {wide:.1f}%. ($M)")


def scorecard(summary, kpis, mat, liq, cap, cred):
    tang = {r["company"]: r for r in cap["tangible"]}
    loan = {"HOOD": "Credit card", "SOFI": "All loans", "AFRM": "Consumer loans held", "UPST": "Loans on balance sheet", "XYZ": "Buy-now-pay-later receivables", "PYPL": "Consumer loans"}
    rows = []
    for tk in TICKERS:
        k = [r for r in kpis[tk] if r["net_income"] is not None][-1]
        c = next((r for r in cred if r["company"] == tk and r["segment"] == loan.get(tk) and r["unit"] == "pct"), None)
        rows.append(dict(company=tk, fy_end=summary[tk]["snapshot"]["fiscal_year_end"],
                         equity_share=summary[tk]["snapshot"]["chart"]["mix_pct"].get("total_equity", 0.0),
                         roe=k["roe_pct"], share_change=(k["share_index"] - 100) if k["share_index"] is not None else None,
                         due_next=mat[tk]["groups"]["next"], liquidity=liq[tk]["liquid"] + liq[tk]["unsecured"], coverage=liq[tk]["coverage"],
                         tangible_share=tang[tk]["share"], loan_value=c["latest"] if c else None, loan_label=f"{c['measure']} ({c['segment']})" if c else "No comparable figure"))
    return rows


def build(summary, kpis):
    ex = load()
    mat = maturity(ex)
    liq = liquidity(ex, mat)
    cred = credit(ex)
    cap = capital(ex, summary)
    return dict(maturity=mat, liquidity=liq, cost=cost(ex), credit=cred, capital=cap, deals=deals(ex), hood=balance_sheet(ex),
                scorecard=scorecard(summary, kpis, mat, liq, cap, cred))
