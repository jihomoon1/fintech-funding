"""Build the Fons data.   Run:  python scripts/build.py

Steps (plain English):
  1. Make sure the SEC data is downloaded (uses the local cache in data/raw/ if present).
  2. For every company and quarter-end, read each category using config/tag_map.yaml.
  3. De-duplicate: the same number appears in many filings. We keep the EARLIEST filing that
     reports it for that period (the original report), so the source link is the right filing.
  4. Buybacks: 10-Qs report cash paid year-to-date. We convert to single quarters:
        Q1 = 3-month YTD;  Q2 = 6M - 3M;  Q3 = 9M - 6M;  Q4 = 12M (10-K) - 9M.
     If a needed YTD figure is missing, the quarter is left blank (never guessed).
  5. Compute funding mix, total debt, net debt. A quarter whose required categories are not all
     reported is marked incomplete and gets NO totals.
  6. Write data/funding.csv, data/summary.json, data/gaps_auto.md; run the 10-K snapshot.
"""
import csv
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch  # noqa: E402
import snapshot_10k  # noqa: E402
import kpis  # noqa: E402
import plain  # noqa: E402
import risk  # noqa: E402
import history  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
PYPL_CP_START = "2025-11-30"   # PayPal began issuing commercial paper in November 2025 (FY2025 10-K)
FORMS = ("10-K", "10-Q", "10-K/A", "10-Q/A")
DEBT_CATS = ["secured_debt", "securitization", "convertible_notes", "unsecured_notes_other_debt", "debt_unsplit"]
MIX_CATS = ["deposits"] + DEBT_CATS + ["total_equity"]
START_YEAR = 2021


def link(cik, accn):
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/{accn}-index.htm"


def quarter_ends(last):
    out = []
    for y in range(START_YEAR, last.year + 1):
        for m, d in ((3, 31), (6, 30), (9, 30), (12, 31)):
            q = date(y, m, d)
            if q <= last:
                out.append(q.isoformat())
    return out


def usd_entries(facts, tag):
    body = facts["facts"].get("us-gaap", {}).get(tag)
    if not body:
        return []
    return [e for e in body["units"].get("USD", []) if e["form"] in FORMS]


def earliest(entries, keyfn):
    """Keep one entry per key: the earliest-filed (original) report. Also count restatements."""
    best, restated = {}, 0
    for e in entries:
        k = keyfn(e)
        cur = best.get(k)
        if cur is None:
            best[k] = e
            continue
        first, second = sorted((cur, e), key=lambda x: (x["filed"], x["accn"]))
        best[k] = first
        if second["val"] != first["val"]:
            restated += 1
    return best, restated


def instants(facts, tag):
    ents = [e for e in usd_entries(facts, tag) if "start" not in e]
    return earliest(ents, lambda e: e["end"])


def months_between(start, end):
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days
    m = round(days / 30.44)
    return m if m in (3, 6, 9, 12) and abs(days - m * 30.44) < 12 else None


def quarterly_from_ytd(facts, tag):
    """Return {quarter_end: (value, derivation_text, entry)} for a cash-flow style tag."""
    ents = []
    for e in usd_entries(facts, tag):
        if "start" not in e:
            continue
        m = months_between(e["start"], e["end"])
        if m:
            ents.append(dict(e, months=m))
    best, _ = earliest(ents, lambda e: (e["start"], e["end"]))
    by_start = {(start, e_["months"]): e_ for (start, _), e_ in best.items()}
    out, conflicts = {}, []
    for (start, end), e in best.items():
        m = e["months"]
        if m == 3:
            val, why = e["val"], f"3-month figure (YTD3) {e['accn']}"
        else:
            prev = by_start.get((start, m - 3))
            if not prev:
                continue  # missing earlier YTD -> cannot derive, leave blank
            val = e["val"] - prev["val"]
            why = f"YTD{m} {e['accn']} ({e['val']:,.0f}) - YTD{m-3} {prev['accn']} ({prev['val']:,.0f})"
        if end in out and end >= f"{START_YEAR}-01-01" and abs(out[end][0] - val) > 1:
            conflicts.append((end, out[end][0], val))
        if end not in out or m == 3:
            out[end] = (val, why, e)
    return out, conflicts


CHART_CATS = ["deposits", "secured_debt", "securitization", "convertible_notes", "unsecured_notes_other_debt", "other_debt", "total_equity"]


def add_chart_mix(summary):
    """Headline-chart shares: gross carrying values (discount/issuance-cost adjustments are not drawn)."""
    for tk, s in summary.items():
        tot = s["snapshot"]["totals"]["category_totals"]
        gross = {k: tot.get(k, 0.0) for k in CHART_CATS}
        funding = sum(gross.values())
        s["snapshot"]["chart"] = dict(
            values_usd=gross, total_funding_usd=funding,
            mix_pct={k: 100.0 * v / funding for k, v in gross.items()},
            adjustment_usd=tot.get("debt_adjustment", 0.0))


def m(x):
    return f"{abs(x) / 1e6:,.2f}" if x >= 0 else f"({abs(x) / 1e6:,.2f})"


def make_takeaways(summary):
    names = {tk: s["name"].replace(", Inc.", "").replace(" Holdings", "").replace(" Technologies", "").replace(" Markets", "").replace(" Global", "")
             for tk, s in summary.items()}
    ch = {tk: s["snapshot"]["chart"] for tk, s in summary.items()}
    fy = {tk: s["snapshot"]["fiscal_year_end"] for tk, s in summary.items()}
    out = []

    tk = max(ch, key=lambda t: ch[t]["mix_pct"].get("deposits", 0.0))
    also_dep = [names[t] for t in ch if t != tk and ch[t]["mix_pct"].get("deposits", 0.0) > 0]
    out.append(dict(headline=f"{names[tk]} leans hardest on deposits.", number=f"{ch[tk]['mix_pct']['deposits']:.1f}%",
        math=f"{m(ch[tk]['values_usd']['deposits'])} deposits / {m(ch[tk]['total_funding_usd'])} total funding ($M)",
        basis=f"10-K snapshot, fiscal year ended {fy[tk]}. " + ("No other company in this set has a deposits line in its funding." if not also_dep else f"Also has deposits: {', '.join(also_dep)}.")))

    tk = max(ch, key=lambda t: ch[t]["mix_pct"].get("convertible_notes", 0.0))
    out.append(dict(headline=f"{names[tk]} relies most on convertible notes.", number=f"{ch[tk]['mix_pct']['convertible_notes']:.1f}%",
        math=f"{m(ch[tk]['values_usd']['convertible_notes'])} convertible notes / {m(ch[tk]['total_funding_usd'])} total funding ($M)",
        basis=f"10-K snapshot, fiscal year ended {fy[tk]}."))

    ab = {t: ch[t]["values_usd"]["secured_debt"] + ch[t]["values_usd"]["securitization"] for t in ch}
    tk = max(ab, key=lambda t: ab[t] / ch[t]["total_funding_usd"])
    out.append(dict(headline=f"{names[tk]} funds most of its balance sheet with asset-backed debt.", number=f"{100 * ab[tk] / ch[tk]['total_funding_usd']:.1f}%",
        math=f"{m(ch[tk]['values_usd']['secured_debt'])} secured + {m(ch[tk]['values_usd']['securitization'])} securitization = {m(ab[tk])} / {m(ch[tk]['total_funding_usd'])} ($M)",
        basis=f"10-K snapshot, fiscal year ended {fy[tk]}. Asset-backed = secured/warehouse debt plus securitization debt."))

    # buybacks: four reported quarters ending at the latest common quarter-end
    latest = max(q["period_end"] for s in summary.values() for q in s["quarters"])
    ttm, missing = {}, []
    for t, s in summary.items():
        qs = s["quarters"]
        idx = next((i for i, q in enumerate(qs) if q["period_end"] == latest), None)
        win = qs[idx - 3: idx + 1] if idx is not None and idx >= 3 else []
        vals = [q["values"].get("buybacks") for q in win]
        if len(vals) == 4 and None not in vals:
            ttm[t] = sum(vals)
        else:
            missing.append(names[t])
    if ttm:
        tk = max(ttm, key=ttm.get)
        parts = " + ".join(m(summary[tk]["quarters"][i]["values"]["buybacks"]) for i in range(len(summary[tk]["quarters"]) - 4, len(summary[tk]["quarters"])))
        ranked = ", ".join(f"{names[t]} {m(v)}" for t, v in sorted(ttm.items(), key=lambda kv: -kv[1]))
        out.append(dict(headline=f"{names[tk]} returned the most cash through buybacks.", number=f"${m(ttm[tk])}M",
            math=f"{parts} = {m(ttm[tk])} ($M, four quarters ending {latest})",
            basis=f"Quarterly series, cash paid to repurchase stock. Ranking: {ranked}. Not ranked (a quarter is missing): {', '.join(missing)}."))

    return out


def make_methodology(cfg, ciks):
    import re as _re
    gaps = (ROOT / "data" / "gaps.md").read_text().splitlines()
    rows = [[c.strip().replace("`", "") for c in l.strip().strip("|").split("|")] for l in gaps if l.startswith("|") and not l.startswith("|---")]
    quarterly = [r for r in rows if len(r) == 4 and r[0] != "Company"]
    snapshot = [r for r in rows if len(r) == 3 and r[0] not in ("Company",)]
    tag_map = {tk: {k: v for k, v in c.items() if k in ("deposits", "secured_debt", "securitization", "convertible_notes",
               "unsecured_notes_other_debt", "debt_unsplit", "total_equity", "cash", "buybacks")} for tk, c in cfg.items()}
    excl = list(csv.DictReader(open(ROOT / "data" / "snapshot_excluded.csv")))
    return dict(tag_map=tag_map, gaps_quarterly=[dict(company=r[0], category=r[1], gap=r[2], reason=r[3]) for r in quarterly],
                gaps_snapshot=[dict(company=r[0], item=r[1], treatment=r[2]) for r in snapshot],
                excluded=[dict(company=e["company"], label=e["filing_label"], value_usd=float(e["value_usd"]), reason=e["reason"]) for e in excl])


def make_analysis(summary):
    """Per-company funding analysis. Prose lives in config/analysis.json; quotes in data/tenk_quotes.json (each was
    checked to appear word for word in the 10-K text). Percentages are filled in from the snapshot so they cannot drift."""
    import re
    cfg = json.loads((ROOT / "config" / "analysis.json").read_text())
    quotes = json.loads((ROOT / "data" / "tenk_quotes.json").read_text())
    out = dict(intro=cfg["intro"], lens=cfg["lens"], firms={})
    for tk, a in cfg["firms"].items():
        mix = summary[tk]["snapshot"]["chart"]["mix_pct"]
        g = lambda k: mix.get(k, 0.0)
        tok = {"eq": g("total_equity"), "deposits": g("deposits"), "secured": g("secured_debt"), "secur": g("securitization"),
               "conv": g("convertible_notes"), "unsec": g("unsecured_notes_other_debt"),
               "debt_nondep": g("secured_debt") + g("securitization") + g("convertible_notes") + g("unsecured_notes_other_debt") + g("other_debt")}
        def fill(t):
            t = re.sub(r"\{(\w+)\}", lambda m: "%.1f%%" % tok[m.group(1)], t)   # KeyError = unknown token, on purpose
            assert "{" not in t, t
            return t
        snap = summary[tk]["snapshot"]
        def q(i):
            r = quotes[tk][i]
            return dict(topic=r["topic"], section=r["section"], quote=r["quote"], link=snap["source_link"], accession=snap["accession"])
        out["firms"][tk] = dict(
            tldr=fill(a["tldr"]), facts=[q(i) for i in a["facts"]], why_filing=[q(i) for i in a["why_filing"]],
            why_read=[fill(x) for x in a["why_read"]], risk_capacity=fill(a["risk_capacity"]),
            risks=[dict(h=r["h"], **q(r["q"])) for r in a["risks"]], capital_return=[q(i) for i in a["capital_return"]])
    return out


def main():
    ciks = fetch.fetch_all()
    fetch.fetch_10ks(ciks)
    cfg = yaml.safe_load((ROOT / "config" / "tag_map.yaml").read_text())
    records, summary, gap_lines = [], {}, ["# Auto-generated gaps (scripts/build.py) - do not edit by hand\n"]
    extra_debt = {}     # debt the quarterly tag map leaves out, needed for the net-cash takeaway

    for tk, info in ciks.items():
        cik = info["cik"]
        facts = json.loads((RAW / f"{tk}_CIK{cik:010d}.json").read_text())
        c = cfg[tk]
        if tk == "COIN":
            extra_debt["COIN"] = instants(facts, "ShortTermBorrowings")[0].get(risk.AS_OF)
        series = {}   # category -> {end: (value, entry, tag, derivation)}
        restatements = 0
        for cat in ["deposits"] + DEBT_CATS + ["total_equity", "cash"]:
            series[cat] = {}
            for tag in c.get(cat, []) or []:
                got, restated = instants(facts, tag)
                restatements += restated
                for end, e in got.items():
                    series[cat].setdefault(end, (e["val"], e, tag, ""))   # first tag in priority wins
        if tk == "PYPL":   # add current debt, which the SEC data feed omits (scripts/paypal_debt.py)
            cur = json.loads((ROOT / "data" / "paypal_current_debt.json").read_text())
            for end, (val, e, tag, _) in list(series["debt_unsplit"].items()):
                extra = cur.get(end)
                # after commercial paper began, only the balance-sheet short-term debt line (DebtCurrent) includes it
                if extra is None or (end >= PYPL_CP_START and extra["tag"] != "DebtCurrent"):
                    del series["debt_unsplit"][end]          # missing is never treated as zero
                    continue
                why = f"long-term {val:,.0f} (accession {e['accn']}) + current {extra['value']:,.0f} ({extra['tag']}, accession {extra['accession']})"
                series["debt_unsplit"][end] = (val + extra["value"], e, f"{tag} + {extra['tag']}", why)
        series["buybacks"] = {}
        for tag in c.get("buybacks", []) or []:
            got, conflicts = quarterly_from_ytd(facts, tag)
            for end, (val, why, e) in got.items():
                series["buybacks"].setdefault(end, (val, e, tag, why))
            if conflicts:
                gap_lines.append(f"- {tk}: {len(conflicts)} buyback quarter(s) where a direct 3-month figure and the YTD-derived figure differ: {conflicts[:3]}")

        last = max(date.fromisoformat(e) for e in series["total_equity"])
        quarters = []
        for end in quarter_ends(last):
            vals, srcs = {}, {}
            for cat, s in series.items():
                if end in s:
                    v, e, tag, why = s[end]
                    vals[cat] = v
                    srcs[cat] = dict(accession=e["accn"], form=e["form"], tag=tag, link=link(cik, e["accn"]), derivation=why)
                    records.append(dict(company=tk, period_end=end, category=cat, value_usd=f"{v:.2f}",
                                        source_link=link(cik, e["accn"]), accession=e["accn"], form=e["form"],
                                        xbrl_tag=tag, derivation=why))
            complete = all(any(cat in vals for cat in group) for group in c["required"]) and not c.get("blank_debt", False)
            q = dict(period_end=end, complete=complete, values=vals, sources=srcs)
            if complete:
                debt = sum(vals.get(k, 0.0) for k in DEBT_CATS)
                funding = debt + vals.get("deposits", 0.0) + vals["total_equity"]
                q["total_debt"] = debt
                q["total_funding"] = funding
                # with zero or negative equity the shares would add to more than 100%, so no mix is computed
                q["mix_pct"] = {k: 100.0 * vals[k] / funding for k in MIX_CATS if k in vals} if vals["total_equity"] > 0 and funding > 0 else {}
                if "cash" in vals:
                    q["net_debt"] = debt - vals["cash"]
            quarters.append(q)

        # auto gap log
        miss = {cat: [q["period_end"] for q in quarters if cat not in q["values"]]
                for cat in ["deposits"] + DEBT_CATS + ["total_equity", "cash", "buybacks"] if c.get(cat)}
        gap_lines.append(f"\n## {tk}")
        for cat, m in miss.items():
            if m:
                gap_lines.append(f"- {cat}: no value for {len(m)} of {len(quarters)} quarter-ends ({m[0]} ... {m[-1]})")
        inc = [q["period_end"] for q in quarters if not q["complete"]]
        gap_lines.append(f"- INCOMPLETE quarters (no totals/mix computed): {len(inc)} of {len(quarters)}: {inc}")
        gap_lines.append(f"- restated values seen across filings (earliest kept): {restatements}")
        summary[tk] = dict(name=info["name"], cik=cik, caveat=c.get("caveat", ""), split_status=c.get("split_status", ""), quarters=quarters)

    # ---- write funding.csv ----
    fields = ["company", "period_end", "category", "value_usd", "source_link", "accession", "form", "xbrl_tag", "derivation"]
    records.sort(key=lambda r: (r["company"], r["period_end"], r["category"]))
    with open(ROOT / "data" / "funding.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(records)

    # ---- 10-K snapshot ----
    snapshot_10k.main()
    snap = {}
    with open(ROOT / "data" / "snapshot_10k.csv") as fh:
        for r in csv.DictReader(fh):
            snap.setdefault(r["company"], dict(fiscal_year_end=r["fiscal_year_end"], accession=r["accession"],
                                               source_link=r["source_link"], rows=[]))["rows"].append(
                dict(category=r["category"], value_usd=float(r["value_usd"]), filing_label=r["filing_label"], notes=r["notes"]))
    for tk, s in snap.items():
        tot = {}
        for r in s["rows"]:
            tot[r["category"]] = tot.get(r["category"], 0.0) + r["value_usd"]
        debt = sum(tot.get(k, 0.0) for k in DEBT_CATS + ["other_debt", "debt_adjustment"])
        funding = debt + tot.get("deposits", 0.0) + tot.get("total_equity", 0.0)
        s["totals"] = dict(category_totals=tot, total_debt=debt, total_funding=funding,
                           mix_pct={k: 100.0 * v / funding for k, v in tot.items()})
        summary[tk]["snapshot"] = s

    add_chart_mix(summary)
    kpi_rows = kpis.build()   # yearly KPIs from 10-K annual figures -> data/kpi_annual.csv
    out = dict(generated=datetime.now(timezone.utc).isoformat(timespec="seconds"), companies=summary,
               takeaways=make_takeaways(summary) + [risk.netcash_takeaway(extra_debt)], methodology=make_methodology(cfg, ciks), analysis=make_analysis(summary), kpis=kpi_rows, plain=plain.make_plain(summary, kpi_rows),
               risk=risk.build(summary, kpi_rows), history=history.build())
    text = json.dumps(out, indent=1)
    (ROOT / "data" / "summary.json").write_text(text)
    (ROOT / "site" / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "site" / "data" / "summary.json").write_text(text)   # the site folder must be self-contained for deployment
    (ROOT / "data" / "gaps_auto.md").write_text("\n".join(gap_lines) + "\n")
    print(f"\nwrote data/funding.csv ({len(records)} rows), data/summary.json, data/gaps_auto.md")
    print_latest(summary)


def print_latest(summary):
    print("\nLATEST COMPLETE QUARTER, funding mix % (time series: coarse, SEC API tags only)")
    hdr = f"{'Co':5}{'Quarter':12}{'Deposits':>9}{'Secured':>9}{'Securtz':>9}{'Convert':>9}{'Unsec':>9}{'DebtUnspl':>10}{'Equity':>9}{'Debt $M':>12}{'Cash $M':>11}{'NetDebt $M':>12}"
    print(hdr)
    for tk, s in summary.items():
        done = [q for q in s["quarters"] if q["complete"]]
        if not done:
            print(f"{tk:5}no complete quarter")
            continue
        q = done[-1]
        m = q["mix_pct"]
        f = lambda k: f"{m[k]:.1f}%" if k in m else "-"
        nd = q.get("net_debt")
        nd_s = f"({abs(nd)/1e6:,.2f})" if nd is not None and nd < 0 else (f"{nd/1e6:,.2f}" if nd is not None else "-")
        cash = q["values"].get("cash")
        print(f"{tk:5}{q['period_end']:12}{f('deposits'):>9}{f('secured_debt'):>9}{f('securitization'):>9}{f('convertible_notes'):>9}"
              f"{f('unsecured_notes_other_debt'):>9}{f('debt_unsplit'):>10}{f('total_equity'):>9}{q['total_debt']/1e6:>12,.2f}"
              f"{(cash/1e6 if cash is not None else float('nan')):>11,.2f}{nd_s:>12}")
        newest = s["quarters"][-1]
        if newest["period_end"] != q["period_end"]:
            print(f"      (note: newest quarter {newest['period_end']} is incomplete, so not shown)")


if __name__ == "__main__":
    main()
