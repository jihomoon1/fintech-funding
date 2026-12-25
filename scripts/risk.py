"""Risk views: debt coming due, liquidity, cost of funds, credit quality, capital, deal log, scorecard.

Inputs: data/risk_extract.json (figures taken from 10-Ks and 8-Ks; each one was checked by
scripts/verify_extract.py to appear word for word in the filing), plus goodwill/intangibles from the SEC
company-facts data. Anything computed here carries its arithmetic. Missing stays missing."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMES = {"HOOD": "Robinhood", "SOFI": "SoFi", "AFRM": "Affirm", "COIN": "Coinbase", "UPST": "Upstart", "XYZ": "Block", "PYPL": "PayPal"}
TICKERS = list(NAMES)

AS_OF = "2026-09-30"
GROUPS = [("through2027", "Through 2027"), ("y2829", "2028–2029"), ("later", "2030 and later")]

# Which latest-quarter figures count toward each company's debt schedule, picked by (value, group) so a changed
# extract fails loudly. Groups: T = due through 2027, M = 2028-2029, L = 2030 and later. USD millions.
T, M, L = "through2027", "y2829", "later"
MAT_Q3 = {
    "HOOD": [(839.0, T), (2200.0, M), (500.0, L)],
    "SOFI": [(428.022, T), (486.0, M), (862.5, M)],
    "AFRM": [(221.321, T), (591.298, M), (811.868, M), (1361.972, L), (181.014, L), (7152.588, L)],
    "UPST": [(74.307, M), (684.547, M), (500.0, L), (795.31, L)],
    "XYZ": [(575.0, T), (1200.0, L), (1000.0, L), (2000.0, L), (1000.0, L), (515.039, T), (549.437, M), (479.064, M)],
    "PYPL": [(1250.0, T), (1083.0, T), (1797.0, M), (1512.0, M), (1011.0, L), (6700.0, L)],
}
MAT_PRINTED_TOTAL = {"HOOD": 3539.0, "SOFI": 1776.522, "AFRM": 10320.061, "UPST": 2054.164, "XYZ": 7318.54, "PYPL": 13353.0}
MATURITY_NOTE = {
    "HOOD": "The Credit Card Funding Trust (839.00, revolving; its balance rose from 602.00 at year-end), the 2029 convertible notes and a $500 million asset-backed issue from July 2026. Does not include $500 million issued October 15, 2026.",
    "SOFI": "The 10-Q maturity table: revolver and convertible notes. The 2026 convertible notes were paid in cash on October 15, 2026, after this date. Leaves out about $2,097 million of warehouse and securitization debt that the table does not schedule, and deposits.",
    "AFRM": "Fiscal years ending June, so “through 2027” is through June 2027 and “2028–2029” is July 2027 to June 2029. Funding debt and securitizations are shown at final contractual dates; loan repayments may retire them sooner.",
    "COIN": "No year-by-year table in the 10-Q. The 10-Q says $6.0 billion of notes mature 2028 to 2032; the split by year is from the 10-K with the repaid 2026 notes removed (it adds to 6,002.46). Excludes short-term crypto and stablecoin borrowing of 748.78.",
    "UPST": "All borrowings on the balance sheet. The 10-Q shows nothing due through 2027. A $200 million revolver signed October 16, 2026 is not included.",
    "XYZ": "Warehouse facilities plus senior and convertible notes. Excludes $2,870 million of notes priced December 1, 2026, after this date, which may fund repayment.",
    "PYPL": "The 10-Q maturity table plus $200 million of commercial paper, which the filing says sits in short-term debt. The table includes a 46 line with no printed year split, shown here under the table’s own buckets. Total is the table plus commercial paper.",
}

# Liquidity picks at September 30, 2026: (value, section, source). source q3 = latest 10-Q, ye = 10-K year-end.
LIQ = {
    "HOOD": dict(liquid=[(5829.0, "cash_now"), (164.0, "cash_now")], unsecured=[(1125.0, "undrawn_now")], other=[(3325.0, "undrawn_now")],
                 note="Liquid assets include $164 million of stablecoin. The secured line (3,325) belongs to the brokerage. The Credit Card Funding Trust has a 1,550 limit across six lines with 839 outstanding, but how much of that is usable is not stated, so it is not counted."),
    "SOFI": dict(liquid=[(2809.582, "cash_now"), (4315.605, "cash_now")], unsecured=[(50.0, "undrawn_now")], other=[(5126.675, "undrawn_now"), (884.483, "undrawn_now"), (148.429, "undrawn_now")],
                 note="Investments exclude securities pledged to the Federal Home Loan Bank and securitizations. Deposits can leave, which this does not model. Warehouse and Federal Home Loan Bank capacity needs collateral; the filing does not say whether the revolver does."),
    "AFRM": dict(liquid=[(2072.399, "cash_now"), (659.95, "cash_now"), (272.858, "cash_now")], unsecured=[(675.0, "undrawn_now")], other=[(5900.0, "undrawn_now")],
                 note="The 5,900 of funding-debt capacity needs loans as collateral. The 2026 convertible notes (221.32) were due November 15, 2026, after the filing was signed."),
    "COIN": dict(liquid=[(8603.791, "cash_now"), (217.092, "cash_now")], unsecured=[], other=[],
                 note="No unused credit line was found in the latest 10-Q. That is the result of a search, not a stated zero. Cash includes payment stablecoins. Nothing is scheduled to come due through 2027."),
    "UPST": dict(liquid=[(461.484, "cash_now")], unsecured=[], other=[(650.0, "undrawn_now"), (200.0, "undrawn_now")],
                 note="Other capacity is capacity minus drawn: warehouses 650.00 − 327.60 = 322.40 and the risk retention facility 200.00 − 105.31 = 94.69 (the 10-Q does not print the unused amounts). Part of the warehouse capacity is uncommitted. 340.08 of the cash also counts toward possible losses under co-investment arrangements. A $200 million revolver signed October 16, 2026 had 175 drawn four days later."),
    "XYZ": dict(liquid=[(7859.314, "cash_now"), (385.234, "cash_now"), (198.429, "cash_now")], unsecured=[(900.0, "undrawn_now")], other=[(809.3, "undrawn_now")],
                note="Customer funds are excluded. Block priced $2,870 million of new notes on December 1, 2026, after this date."),
    "PYPL": dict(liquid=[(13337.0, "cash_now")], unsecured=[(5000.0, "undrawn_now@ye")], other=[],
                 note="The 10-Q total excludes about $1.7 billion of strategic investments. About $7,100 million is held by foreign subsidiaries. The revolver size (5,000) is from the 10-K; the 10-Q gives only a combined 5,600 including the Paidy loan. The revolver also backs the commercial paper program."),
}


def load():
    return json.loads((ROOT / "data" / "risk_extract.json").read_text())


def load_q3():
    return json.loads((ROOT / "data" / "risk_extract_q3.json").read_text())


def check_fresh():
    """The text in this file (dates, notes, repayment status) is written for the 10-Qs dated AS_OF. If a newer 10-Q has been
    downloaded, stop and say so instead of publishing old prose next to new data. Set FONS_ALLOW_STALE_RISK=1 to override."""
    import os
    p = ROOT / "data" / "raw" / "latest_10q.json"
    if not p.exists() or os.environ.get("FONS_ALLOW_STALE_RISK"):
        return                                          # raw downloads are not committed
    stale = [f"{tk}: newest 10-Q is for {m['period_end']} ({m['accession']})" for tk, m in json.loads(p.read_text()).items()
             if tk in TICKERS and m["period_end"] != AS_OF]
    if stale:
        raise SystemExit(f"risk.py text and data/risk_extract_q3.json are for {AS_OF}, but a newer 10-Q is downloaded:\n  " + "\n  ".join(stale) +
                         "\nRe-extract the new 10-Q figures (see README, step 8), update the dates and notes in scripts/risk.py, then rebuild.")


def pick(ex, tk, sec, value, used=None, has=None):
    """Find the extract item with this value. With `used` (a set), each item can be taken only once, so two
    items with the same amount (for example Block's two 1,000 notes) resolve to two different filing lines."""
    hits = [x for x in ex[tk][sec] if abs(x["value"] - value) < 0.0005 and (used is None or id(x) not in used)
            and (has is None or has.lower() in f'{x.get("instrument", "")} {x.get("label", "")} {x.get("bucket", "")}'.lower())]
    assert hits, f"{tk} {sec} {value} not found in extract (or every match was already used)"
    if used is not None:
        used.add(id(hits[0]))
    return hits[0]


def ev(x):
    return dict(evidence=x["evidence"], link=x["link"], accession=x["accession"], form=x["form"])


def m2(x):
    return f"({abs(x):,.2f})" if x < 0 else f"{x:,.2f}"


def maturity(ex, q3):
    out = {}
    for tk in TICKERS:
        g = {k: 0.0 for k, _ in GROUPS}
        items = []
        if tk == "COIN":                     # no year table in the 10-Q: 10-K schedule without the repaid 2026 notes
            for x in ex["COIN"]["maturity"]:
                if x["bucket"] == "2026":
                    continue
                k = M if x["bucket"] in ("2028", "2029") else L
                g[k] += x["value"]
                items.append(dict(bucket=x["bucket"] + " (from the 10-K)", instrument=x.get("instrument", ""), value=x["value"], group=k, **ev(x)))
            asof = "10-K year-end schedule, 2026 notes removed"
        else:
            used = set()
            for value, k in MAT_Q3[tk]:
                x = pick(q3, tk, "debt_now", value, used)
                g[k] += value
                items.append(dict(bucket=str(x.get("bucket", "")), instrument=x.get("instrument", ""), value=value, group=k, **ev(x)))
        if tk == "PYPL":
            cp = pick(q3, "PYPL", "due_2026", 200.0)
            g[T] += 200.0
            items.append(dict(bucket="2026–2027", instrument="Commercial paper (in short-term debt)", value=200.0, group=T, **ev(cp)))
        total = sum(g.values())
        if tk in MAT_PRINTED_TOTAL:
            printed = MAT_PRINTED_TOTAL[tk] + (200.0 if tk == "PYPL" else 0.0)
            assert abs(total - printed) < 0.01, (tk, total, printed)
        else:
            assert abs(total - 6002.457) < 0.01, total
        out[tk] = dict(groups=g, total=total, as_of=AS_OF if tk != "COIN" else "2026-09-30 (year split from 10-K)", items=items, note=MATURITY_NOTE[tk])
    return out


# Net cash check at September 30, 2026: total debt as each 10-Q prints it, minus cash and cash equivalents ($M).
# Each entry is (section, value, text the filing line must contain). Every figure is looked up in the checked extract.
NETCASH = {
    "HOOD": dict(debt=[("debt_now", 2700.0, "Long-term borrowings total"), ("debt_now", 839.0, "printed total")], cash=("cash_now", 5829.0, "balance sheet"), printed=3539.0),
    "SOFI": dict(debt=[("debt_now", 3862.925, "total debt")], cash=("cash_now", 2809.582, "Cash and cash equivalents")),
    "AFRM": dict(debt=[("debt_now", 10320.061, "printed total")], cash=("cash_now", 2072.399, "Cash and cash equivalents"), printed=10320.061),
    "COIN": dict(debt=[("debt_now", 5900.0, "carrying amount")], cash=("cash_now", 8603.791, "Cash and cash equivalents"), short_term=True),
    "UPST": dict(debt=[("debt_now", 2054.164, "Total payments due")], cash=("cash_now", 461.484, "Cash and cash equivalents"), printed=2054.164),
    "XYZ": dict(debt=[("debt_now", 5775.0, "Total notes"), ("debt_now", 1543.54, "Warehouse")], cash=("cash_now", 7859.314, "Cash and cash equivalents"), printed=7318.54),
    "PYPL": dict(debt=[("debt_now", 13353.0, "Maturity table"), ("due_2026", 200.0, None)], cash=("cash_now", 7160.0, "Cash and cash equivalents"), printed=13553.0),
}


def netcash_takeaway(extra_debt):
    import datetime as _dt
    from plain import NAMES
    q3, rows = load_q3(), []
    for tk, spec in NETCASH.items():
        used, debt = set(), 0.0
        for sec, v, has in spec["debt"]:
            debt += pick(q3, tk, sec, v, used, has)["value"]
        if spec.get("short_term"):
            e = extra_debt.get(tk)
            assert e is not None, f"{tk} short-term borrowings at {AS_OF} not found in the SEC data"
            debt += e["val"] / 1e6
        if "printed" in spec:
            assert abs(debt - spec["printed"]) < 0.01, (tk, debt, spec["printed"])    # ties to the total the filing prints
        sec, v, has = spec["cash"]
        cash = pick(q3, tk, sec, v, None, has)["value"]
        rows.append((tk, debt, cash, debt - cash))
    held = sorted((r for r in rows if r[3] < 0), key=lambda r: r[3])
    return dict(headline=f"{len(held)} of {len(rows)} hold more cash than debt: " + ", ".join(NAMES[r[0]] for r in held) + ".",
                number=f"{len(held)} of {len(rows)}",
                math="; ".join(f"{NAMES[t]}: {m2(d)} debt - {m2(c)} cash = {m2(n)}" for t, d, c, n in held),
                basis=f"Latest 10-Q, {_dt.date.fromisoformat(AS_OF):%B} {_dt.date.fromisoformat(AS_OF).day}, {AS_OF[:4]}, $M. Debt is the total each filing prints, including warehouse lines (Coinbase adds its short-term borrowings and PayPal its commercial paper). "
                      f"Cash is cash and cash equivalents only; investments are not counted. Net debt = debt - cash; negative means net cash. "
                      f"The other {len(rows) - len(held)} were checked the same way and have net debt: " + ", ".join(f"{NAMES[t]} {m2(n)}" for t, d, c, n in sorted(rows, key=lambda r: r[3]) if n >= 0) + ".")


def repayments(q3):
    text = {
        ("HOOD", 839.0): ("Revolving, not repaid", "Outstanding balance of principal and interest rose from 602 at December 31, 2025 to 839. It borrows and repays on a rolling basis."),
        ("SOFI", 428.022): ("Due after the quarter: paid in cash", "Still outstanding at September 30, 2026. The 10-Q says it matured October 15, 2026 and was settled entirely in cash."),
        ("AFRM", 221.321): ("Outstanding; due after filing", "Due November 15, 2026. The 10-Q was signed November 5, so how it was settled is not in the filings reviewed. No 8-K covers it; the report for the quarter ending December 31, 2026 (due early 2027) should show it."),
        ("COIN", 1273.013): ("Repaid", "Paid at maturity on June 1, 2026. The cash flow statement shows repayment of long-term debt of 1,273.013. The 10-Q does not say whether any was settled in shares."),
        ("UPST", 66.5): ("Repaid in cash", "Paid at maturity in August 2026 (10-Q: $66.5 million plus interest)."),
        ("XYZ", 1000.0): ("Repaid in cash", "Paid at maturity on June 1, 2026."),
        ("XYZ", 575.0): ("Repaid in cash", "Paid on May 1, 2026. No conversion to shares."),
        ("XYZ", 466.942): ("Rolling, not a repayment signal", "The balance sheet shows the current part of the warehouse facilities at 447.44 on September 30, 2026 against 466.94 at year-end. These lines are renewed or replaced as loans are repaid."),
        ("PYPL", 1250.0): ("Outstanding; due the day after", "Due October 1, 2026, one day after the quarter ended. The 10-Q does not say what was done and no 8-K covers it; the next annual report (due early 2027) should show it."),
        ("PYPL", 147.0): ("Not stated", "Due June 9, 2026. The line shows a dash at September 30, 2026, but the 10-Q never says it was repaid. The next annual report (due early 2027) should settle it."),
        ("PYPL", 200.0): ("Outstanding", "Commercial paper stays in short-term debt: 200 at both December 31, 2025 and September 30, 2026."),
    }
    dues = {("HOOD", 839.0): "Revolving (2026 in the 10-K)", ("SOFI", 428.022): "October 15, 2026", ("AFRM", 221.321): "November 15, 2026", ("COIN", 1273.013): "June 1, 2026",
            ("UPST", 66.5): "August 15, 2026", ("XYZ", 1000.0): "June 1, 2026", ("XYZ", 575.0): "May 1, 2026", ("XYZ", 466.942): "Rolling (2026 in the 10-K)",
            ("PYPL", 1250.0): "October 1, 2026", ("PYPL", 147.0): "June 9, 2026", ("PYPL", 200.0): "Within 397 days"}
    chosen = {}
    for tk in TICKERS:
        for x in q3[tk]["due_2026"]:
            k2 = next((k for k in text if k[0] == tk and abs(k[1] - x["value"]) < 0.05), None)
            if k2 is not None:
                chosen[k2] = (tk, x)               # a later item for the same debt (a subsequent-event note) replaces the earlier one
    rows = []
    for k2, (tk, x) in chosen.items():
        status, detail = text[k2]
        due = dues.get(k2, x.get("due_date", ""))
        rows.append(dict(company=tk, instrument=x.get("instrument", ""), due=due, amount=k2[1], status=status, detail=detail, **ev(x)))
    rows.sort(key=lambda r: TICKERS.index(r["company"]))
    assert len(rows) == 11, len(rows)
    return rows


def liquidity(q3, ex, mat):
    out = {}
    for tk, c in LIQ.items():
        def get(vals):
            rows = []
            for v, sec in vals:
                src = ex if sec.endswith("@ye") else q3
                sec2 = sec.split("@")[0] if sec.endswith("@ye") else sec
                if sec2 == "undrawn_now":
                    sec2 = "undrawn" if src is ex else "undrawn_now"
                x = pick(src, tk, sec2, v)
                used = x.get("unused_usd_m", v) if sec2 == "undrawn_now" else v
                rows.append(dict(label=x.get("label") or x.get("facility", ""), value=used, **ev(x)))
            return rows
        liquid, uns, oth = get(c["liquid"]), get(c["unsecured"]), get(c["other"])
        a, b, due = sum(r["value"] for r in liquid), sum(r["value"] for r in uns), mat[tk]["groups"]["through2027"]
        cover = (a + b) / due if due else None
        math = (f"({' + '.join(m2(r['value']) for r in liquid + uns)}) ÷ {m2(due)} = {cover:.1f}x" if cover else "No debt scheduled through 2027.")
        out[tk] = dict(liquid=a, unsecured=b, other=sum(r["value"] for r in oth), due_next=due, coverage=cover, math=math,
                       liquid_items=liquid, unsecured_items=uns, other_items=oth, note=c["note"], as_of=AS_OF)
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


def capital(ex, summary, q3):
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

    # the prior-period figures typed below must each exist in the checked extract
    for tk_, ent_, met_, val_ in [("SOFI", "SoFi Bank", "CET1", 16.4), ("SOFI", "SoFi Bank", "Total risk-based", 16.6), ("SOFI", "SoFi Bank", "leverage", 13.5),
                                  ("SOFI", "bank holding company", "CET1", 16.0), ("COIN", "CB Inc", "net capital", 2795.0), ("COIN", "CCTC", "net capital", 745.0)]:
        assert any(abs(x["value"] - val_) < 1e-6 and ent_.lower() in x.get("entity", "").lower() and met_.lower() in x.get("metric", "").lower() for x in ex[tk_]["capital"]), (tk_, ent_, met_, val_)

    def row(tk, entity, metric, value, required, unit):
        x = next(x for x in ex[tk]["capital"] if abs(x["value"] - value) < 1e-6 and entity.split()[-1].lower() in x.get("entity", "").lower())
        reg.append(dict(company=tk, entity=entity, metric=metric, value=value, required=required, unit=unit, period=x.get("period", ""), **ev(x)))
    for label, value, req, prior in [("SoFi Bank CET1 ratio", 14.9, "7.0%", 16.4), ("SoFi Bank total risk-based capital ratio", 15.0, "10.5%", 16.6), ("SoFi Bank Tier 1 leverage ratio", 13.1, "4.0%", 13.5)]:
        x = next(x for x in q3["SOFI"]["capital_now"] if abs(x["value"] - value) < 1e-9 and label.split()[2].lower() in x["label"].lower() or abs(x["value"] - value) < 1e-9 and label.split()[-2].lower() in x["label"].lower())
        reg.append(dict(company="SOFI", entity="SoFi Bank", metric=label.replace("SoFi Bank ", "").capitalize(), value=value, required=req, unit="pct", period="September 30, 2026", prior=prior, prior_period="December 31, 2025", **ev(x)))
    sofi_h = [x for x in ex["SOFI"]["capital"] if "Technologies" in x.get("entity", "") and abs(x["value"] - 22.8) < 1e-6][0]
    reg.append(dict(company="SOFI", entity="SoFi Technologies (holding company)", metric="Common equity Tier 1 ratio (estimated)", value=22.8, required="7.0%", unit="pct", period="December 31, 2025 (estimated)", prior=16.0, prior_period="December 31, 2024", **ev(sofi_h)))
    x = pick(ex, "HOOD", "capital", 3532.0)
    reg.append(dict(company="HOOD", entity="Robinhood Securities (RHS)", metric="Net capital", value=3532.0, required="$373M", unit="usd", period="December 31, 2025", prior=None, prior_period="", **ev(x)))
    for lab, entity in (("CB Inc.", "Coinbase Inc."), ("CCTC", "Coinbase Custody Trust (CCTC)")):
        x = next(i for i in q3["COIN"]["capital_now"] if i["label"].startswith(lab))
        net, req, surplus = x["net_capital_required_usd_m"], x["net_capital_usd_m"], x["capital_surplus_usd_m"]
        # the extractor swapped the labels; net capital minus the requirement must equal the surplus, which fixes the order
        assert abs(net - req - surplus) < 0.5, (lab, net, req, surplus)
        pri = next(i for i in ex["COIN"]["capital"] if i["entity"].startswith("CB Inc") and abs(i["value"] - 2795) < 1e-6) if lab == "CB Inc." else None
        reg.append(dict(company="COIN", entity=entity, metric="Net capital", value=net, required="$" + f"{req:,.0f}M", unit="usd", period="September 30, 2026",
                        prior=2795.0 if lab == "CB Inc." else 745.0, prior_period="December 31, 2025", **ev(x)))
    return dict(tangible=tangible, regulatory=reg,
                note="Regulatory figures were found only for SoFi, Robinhood and Coinbase, and Robinhood\u2019s is still year-end. Block, PayPal, Affirm and Upstart did not print comparable ratios in what was reviewed. For Coinbase, the extractor swapped the net capital and requirement labels; I fixed the order using net capital minus requirement = surplus.")


PRECISION = {("SOFI", 450.0): "year", ("SOFI", 15600.0): "year", ("SOFI", 11000.0): "year", ("XYZ", 2300.0): "year", ("XYZ", 4500.0): "year",
             ("XYZ", 840.0): "year", ("UPST", 100.0, "2025-06-30"): "month", ("COIN", 2000.0): "month", ("COIN", 790.195): "year",
             ("PYPL", 7000.0): "year", ("PYPL", 6000.0): "year", ("PYPL", 15000.0): "month", ("PYPL", 130.0): "month"}


def deals(ex, q3):
    rows = []
    for tk in TICKERS:
        for x in ex[tk]["deals"]:
            prec = PRECISION.get((tk, x["value"], x["date"])) or PRECISION.get((tk, x["value"])) or "day"
            rows.append(dict(company=tk, date=x["date"], precision=prec, type=x["type"], amount=x["value"], currency=x.get("currency", "USD"),
                             summary=x["summary"], counterparties=x.get("counterparties") or [], **ev(x)))
    import datetime as dt
    day = lambda d: dt.date.fromisoformat(d[:10])
    base = list(rows)
    def seen(tk, amount, d):                              # same company, within 10 days, amounts within 5% (the 10-Q may show a later amount)
        return len(d) == 10 and any(r["company"] == tk and r["precision"] == "day" and abs((day(r["date"]) - day(d)).days) <= 10
                                    and abs(r["amount"] - amount) <= 0.05 * max(r["amount"], amount) for r in base)
    for tk in TICKERS:
        for x in q3[tk]["new_since_yearend"]:
            d = str(x.get("date", ""))
            if x["value"] <= 0 or x.get("type") == "buyback_executed" or "planned" in str(x.get("type", "")) or not d[:4].isdigit():
                continue                                    # no date, or a nine-month total rather than a deal
            if seen(tk, x["value"], d):
                continue                                    # already in the log from the 8-Ks (the 10-Q may show a later amount)
            ok = re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", d) is not None
            prec = "day" if len(d) == 10 and ok else "month" if len(d) == 7 and ok else "year"
            date = d if prec == "day" else d + "-01" if prec == "month" else d[:4] + "-12-31"
            if not ok:
                date, prec = d[:4] + "-12-31", "year"
            typ = re.sub(r"\s*\(.*?\)", "", str(x.get("type", "other")).replace("_", " ")).strip()
            rows.append(dict(company=tk, date=date, precision=prec, type=typ, amount=x["value"], currency="USD",
                             summary=x.get("summary", ""), counterparties=[], **ev(x)))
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


def load_a():
    return json.loads((ROOT / "data" / "risk_extract_a.json").read_text())


def spread(ea):
    """What the loans earn minus what the funding costs, only where the filings allow it (SoFi, Affirm).
    SoFi prints both rates. Affirm prints neither, so each is calculated from printed dollars and printed average balances."""
    def sp(tk, role, period, contains=""):
        hits = [x for x in ea[tk]["spread"] if x["role"] == role and x["period"].startswith(period) and contains.lower() in x["label"].lower()]
        assert hits, (tk, role, period, contains)
        return hits[0]

    rows = []
    for period, label in (("FY2024", "Fiscal 2024"), ("FY2025", "Fiscal 2025"), ("9M2025", "Nine months to September 2025"), ("9M2026", "Nine months to September 2026")):
        y = sp("SOFI", "printed_yield", period, "Loans average yield")
        c = sp("SOFI", "printed_funding_cost", period, "Total interest-bearing liabilities")
        n = sp("SOFI", "printed_nim", period)
        rows.append(dict(company="SOFI", period=label, yield_pct=y["value"], cost_pct=c["value"], spread=round(y["value"] - c["value"], 2), nim=n["value"], method="Both rates printed in SoFi’s average balance table",
                         math=f"{y['value']:.2f}% loan yield − {c['value']:.2f}% average cost of all interest-bearing liabilities = {y['value'] - c['value']:.2f} points. Net interest margin as printed: {n['value']:.2f}%.",
                         sources=[ev(y), ev(c)]))
    for period, label, mult in (("FY2025", "Fiscal 2025 (year to June 2025)", 1), ("FY2026", "Fiscal 2026 (year to June 2026)", 1),
                                ("3M Sep 2025", "Quarter to September 2025, annualized", 4), ("3M Sep 2026", "Quarter to September 2026, annualized", 4)):
        inc, loans = sp("AFRM", "loan_interest_income", period), sp("AFRM", "avg_loans_printed", period)
        fc, debt = sp("AFRM", "funding_interest_expense", period), sp("AFRM", "avg_funding_printed", period)
        yv, cv = mult * inc["value"] / loans["value"] * 100, mult * fc["value"] / debt["value"] * 100
        tag = f"{mult} × " if mult != 1 else ""
        rows.append(dict(company="AFRM", period=label, yield_pct=yv, cost_pct=cv, spread=round(yv - cv, 2), nim=None, method="Calculated from printed dollars and printed average balances",
                         math=f"Yield: {tag}{m2(inc['value'])} interest income ÷ {m2(loans['value'])} average loans = {yv:.2f}%. Cost: {tag}{m2(fc['value'])} funding costs ÷ {m2(debt['value'])} average funding debt (printed rounded to $0.1 billion) = {cv:.2f}%. ($M)",
                         sources=[ev(inc), ev(loans), ev(fc), ev(debt)]))
    rows.sort(key=lambda r: (["SOFI", "AFRM"].index(r["company"]), ["Fiscal 2024", "Fiscal 2025", "Fiscal 2025 (year to June 2025)", "Fiscal 2026 (year to June 2026)", "Nine months to September 2025", "Quarter to September 2025, annualized", "Nine months to September 2026", "Quarter to September 2026, annualized"].index(r["period"])))
    # Upstart: show why it is not computed
    u = lambda role, period, contains="": sp("UPST", role, period, contains)
    inc, exp = u("loan_interest_income", "FY2025", "Total Company"), u("funding_interest_expense", "FY2025", "Total Company")
    wb, wr, sb = u("debt_begin", "FY2025", "Warehouse"), u("debt_end", "FY2025", "Warehouse"), u("debt_begin_securitization_notes", "FY2025")
    se, rr = u("debt_end_securitization_notes", "FY2025"), u("debt_end_risk_retention", "FY2025")
    begin, end = wb["value"] + sb["value"], wr["value"] + se["value"] + rr["value"]
    avg = (begin + end) / 2
    implied = 100 * exp["value"] / avg
    unavailable = [
        dict(company="UPST", why=f"Computing it gives a funding cost that cannot be right. Interest expense {m2(exp['value'])} ÷ average funding of warehouse, risk retention and securitization debt {m2(avg)} (the average of {m2(begin)} and {m2(end)}) = {implied:.1f}%, but its warehouse rates are about 5 to 6%. The expense line includes more than interest on these balances, and the 10-Q changed what the line holds without restating the prior year.",
             evidence=[ev(exp), ev(wr)]),
    ]
    def one(tk, role, period, contains, why):
        x = sp(tk, role, period, contains)
        return x
    cardn, margin, trust = sp("HOOD", "printed_yield", "FY2025", "Credit card"), sp("HOOD", "printed_yield", "FY2025", "Margin"), sp("HOOD", "printed_funding_cost", "FY2025", "Trust")
    unavailable.append(dict(company="HOOD", why=f"Its credit card yield of {cardn['value']:.2f}% is already net of funding cost, so it cannot be set against the Credit Card Funding Trust’s {trust['value']:.2f}% rate. Margin loans (yield {margin['value']:.2f}%) are funded by customer cash and securities lending, which have no printed rate.",
                            evidence=[ev(cardn), ev(trust), ev(margin)]))
    wh = sp("XYZ", "funding_interest_expense", "FY2025")
    unavailable.append(dict(company="XYZ", why=f"Block prints warehouse interest ({m2(wh['value'])} in 2025, recorded inside general and administrative expense) but its loan revenue is fees, not interest, so there is no yield to compare.", evidence=[ev(wh)]))
    unavailable.append(dict(company="PYPL", why="PayPal prints no interest on its loans and no funding cost for them. Its loan revenue sits inside transaction revenue, and its debt funds the whole company.", evidence=[]))
    ci = sp("COIN", "loan_interest_income", "FY2025")
    unavailable.append(dict(company="COIN", why=f"Coinbase’s “interest and finance fee income” ({m2(ci['value'])} in 2025) mixes interest on customer funds with loan interest and fees, and its interest expense is mostly coupons on corporate notes, so neither side isolates the loans.", evidence=[ev(ci)]))
    return dict(rows=rows, unavailable=unavailable,
                headline="Only two of the seven companies print enough to compare what their loans earn with what funding costs.")


# ---- rate sensitivity: how much of the Fed's rate change reached each funding cost ----
import csv as _csv
import datetime as _dt


def _effr():
    return {r["date"]: float(r["effr_percent"]) for r in _csv.DictReader(open(ROOT / "data" / "effr_daily.csv"))}


def _avg(effr, start, end):
    v = [x for d, x in effr.items() if start <= d <= end]
    assert len(v) > 20, (start, end, len(v))
    return sum(v) / len(v), len(v)


def rates(ea, spr):
    effr = _effr()
    P = {  # period label -> (start, end) of the days the figure covers
        "FY2024": ("2024-01-01", "2024-12-31"), "FY2025": ("2025-01-01", "2025-12-31"), "9M2025": ("2025-01-01", "2025-09-30"), "9M2026": ("2026-01-01", "2026-09-30"),
        "AFRM FY2025": ("2024-07-01", "2025-06-30"), "AFRM FY2026": ("2025-07-01", "2026-06-30"), "AFRM Q1 FY2026": ("2025-07-01", "2025-09-30"), "AFRM Q1 FY2027": ("2026-07-01", "2026-09-30"),
    }
    series = []   # (company, series name, [(period key, value, source items)])

    def printed(tk, contains, periods):
        out = []
        for per in periods:
            x = next(x for x in ea[tk]["spread"] if x["role"] == "printed_funding_cost" and x["period"] == per and contains.lower() in x["label"].lower())
            out.append((per, x["value"], [ev(x)]))
        return out

    for name, contains in (("Interest-bearing deposits", "Total interest-bearing deposits"), ("Warehouse facilities", "Warehouse facilities"),
                           ("Securitization debt", "Securitization debt"), ("All interest-bearing liabilities", "Total interest-bearing liabilities")):
        series.append(("SOFI", name, printed("SOFI", contains, ["FY2024", "FY2025", "9M2025", "9M2026"])))
    series.append(("HOOD", "Credit card funding trust", printed("HOOD", "Credit Card Funding Trust weighted", ["FY2024", "FY2025"])))
    amap = {"AFRM FY2025": "Fiscal 2025 (year to June 2025)", "AFRM FY2026": "Fiscal 2026 (year to June 2026)", "AFRM Q1 FY2026": "Quarter to September 2025, annualized", "AFRM Q1 FY2027": "Quarter to September 2026, annualized"}
    series.append(("AFRM", "Funding costs (calculated)", [(k, next(r for r in spr["rows"] if r["company"] == "AFRM" and r["period"] == v)["cost_pct"],
                                                           next(r for r in spr["rows"] if r["company"] == "AFRM" and r["period"] == v)["sources"][2:]) for k, v in amap.items()]))
    pairs = {"SOFI": [("FY2024", "FY2025"), ("9M2025", "9M2026")], "HOOD": [("FY2024", "FY2025")], "AFRM": [("AFRM FY2025", "AFRM FY2026"), ("AFRM Q1 FY2026", "AFRM Q1 FY2027")]}
    rows = []
    for tk, name, pts in series:
        d = {k: (v, src) for k, v, src in pts}
        for a, b in pairs[tk]:
            fa, fb = _avg(effr, *P[a])[0], _avg(effr, *P[b])[0]
            ca, cb = d[a][0], d[b][0]
            dc, df = cb - ca, fb - fa
            rows.append(dict(company=tk, series=name, from_period=a.replace("AFRM ", ""), to_period=b.replace("AFRM ", ""), cost_from=ca, cost_to=cb, fed_from=fa, fed_to=fb,
                             change_cost=dc, change_fed=df, share=(dc / df if abs(df) > 0.05 else None),
                             math=f"Funding cost {ca:.2f}% → {cb:.2f}% = {dc:+.2f} points. Average Fed funds rate {fa:.2f}% → {fb:.2f}% = {df:+.2f} points. " + (f"{dc:+.2f} ÷ {df:+.2f} = {dc / df * 100:.0f}% of the Fed’s move." if abs(df) > 0.05 else "The Fed’s average rate barely moved, so no share is computed."),
                             sources=d[a][1] + d[b][1]))
    monthly = {}
    for dte, x in effr.items():
        monthly.setdefault(dte[:7], []).append(x)
    return dict(rows=rows, monthly=[dict(month=k, rate=sum(v) / len(v)) for k, v in sorted(monthly.items()) if len(v) >= 10], last_date=max(effr),
                source="Effective federal funds rate (EFFR), New York Fed, https://markets.newyorkfed.org",
                fixed=[dict(company="XYZ", text="Block’s notes are fixed-rate (coupons from 0.25% to 6.5%), so its note interest does not move with the Fed until the notes are replaced."),
                       dict(company="COIN", text="Coinbase’s notes are fixed-rate (0% to 3.625% coupons), so the same applies."),
                       dict(company="PYPL", text="PayPal’s notes are almost all fixed-rate; one $450 million note due 2028 floats with the compounded SOFR rate."),
                       dict(company="UPST", text="Upstart’s warehouse lines are priced as a spread over a benchmark rate (2.4% to 5.5% above it), so they move with rates; its convertible notes are fixed.")])


def scorecard(summary, kpis, mat, liq, cap, cred, spr):
    tang = {r["company"]: r for r in cap["tangible"]}
    loan = {"HOOD": "Credit card", "SOFI": "All loans", "AFRM": "Consumer loans held", "UPST": "Loans on balance sheet", "XYZ": "Buy-now-pay-later receivables", "PYPL": "Consumer loans"}
    rows = []
    for tk in TICKERS:
        k = [r for r in kpis[tk] if r["net_income"] is not None][-1]
        c = next((r for r in cred if r["company"] == tk and r["segment"] == loan.get(tk) and r["unit"] == "pct"), None)
        rows.append(dict(company=tk, fy_end=summary[tk]["snapshot"]["fiscal_year_end"],
                         equity_share=summary[tk]["snapshot"]["chart"]["mix_pct"].get("total_equity", 0.0),
                         roe=k["roe_pct"], share_change=(k["share_index"] - 100) if k["share_index"] is not None else None,
                         due_next=mat[tk]["groups"]["through2027"], liquidity=liq[tk]["liquid"] + liq[tk]["unsecured"], coverage=liq[tk]["coverage"],
                         tangible_share=tang[tk]["share"], spread=next((r["spread"] for r in spr["rows"] if r["company"] == tk and r["period"] in ("Fiscal 2025", "Fiscal 2026 (year to June 2026)")), None), loan_value=c["latest"] if c else None, loan_label=f"{c['measure']} ({c['segment']})" if c else "No comparable figure"))
    return rows


def build(summary, kpis):
    check_fresh()
    ex, q3 = load(), load_q3()
    mat = maturity(ex, q3)
    liq = liquidity(q3, ex, mat)
    cred = credit(ex)
    cap = capital(ex, summary, q3)
    spr = spread(load_a())
    rts = rates(load_a(), spr)
    return dict(as_of=AS_OF, maturity=mat, repayments=repayments(q3), liquidity=liq, cost=cost(ex), credit=cred, capital=cap, deals=deals(ex, q3), hood=balance_sheet(ex),
                spread=spr, rates=rts, scorecard=scorecard(summary, kpis, mat, liq, cap, cred, spr))
