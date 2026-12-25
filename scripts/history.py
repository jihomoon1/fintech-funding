"""Yearly funding mix, fiscal 2021 on, from each year's own 10-K (data/funding_history_extract.json).
Every figure was checked word for word against its filing (verify_extract.py --h). Here we add the pieces up,
test them against the balance sheet, and compute shares. A year that does not tie out is flagged, never silently kept."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATS = ["deposits", "secured_debt", "securitization", "convertible_notes", "unsecured_notes_other_debt", "other_debt"]
DEBT = ["secured_debt", "securitization", "convertible_notes", "unsecured_notes_other_debt", "other_debt", "debt_adjustment"]
TOL = 1.0    # USD millions allowed between the pieces and the printed balance-sheet total


# What each company's printed balance-sheet debt line actually covers (so we compare like with like):
#   SOFI: Debt line = warehouse + securitization + converts + revolver - unamortized costs (residual interests are a separate line)
#   UPST: Borrowings = warehouse + risk retention + converts - discount (securitization notes are a separate line)
#   XYZ / COIN: Long-term debt + current portion = senior and convertible notes only (warehouse, crypto borrowings are separate lines)
#   PYPL: current part of term debt is not on the balance sheet face, so no complete tie is possible
#   HOOD / AFRM: no debt total is printed (the debt lines are the balance sheet lines themselves)
def tie_test(tk, g, vals):
    printed = sum(i["value"] for c in ("tie_debt_current", "tie_debt_noncurrent", "tie_total_debt") for i in g.get(c, []))
    has = any(c in g for c in ("tie_debt_current", "tie_debt_noncurrent", "tie_total_debt"))
    if tk == "HOOD" and g.get("tie_no_debt"):
        return dict(kind="stated_zero", note="The 10-K states there were no outstanding borrowings under its credit facilities, so debt is zero.")
    if tk in ("HOOD", "AFRM"):
        return dict(kind="none", note="No debt total is printed; the figures are the balance sheet lines themselves.")
    if tk == "PYPL":
        return dict(kind="partial", note="PayPal does not print the current part of its term debt on the balance sheet, so the total cannot be tied exactly.")
    if not has:
        return dict(kind="missing", note="No balance-sheet debt total was found to compare against.")
    if tk == "SOFI":
        pieces = sum(i["value"] for c in DEBT for i in g.get(c, []) if not (c == "other_debt" and "esidual" in i["label"]))
    elif tk == "UPST":
        pieces = sum(i["value"] for c in DEBT if c != "securitization" for i in g.get(c, []))
    else:   # XYZ, COIN: notes only
        pieces = sum(i["value"] for c in ("convertible_notes", "unsecured_notes_other_debt") for i in g.get(c, []))
    t = dict(kind="exact", pieces=round(pieces, 3), printed=round(printed, 3), diff=round(pieces - printed, 3), ok=abs(pieces - printed) <= TOL)
    dep_printed = sum(i["value"] for i in g.get("tie_deposits", []))
    if "tie_deposits" in g and "deposits" in vals:
        t["deposits_ok"] = abs(vals["deposits"] - dep_printed) <= TOL
    return t


def build():
    ex = json.loads((ROOT / "data" / "funding_history_extract.json").read_text())
    out = {}
    for tk, d in ex.items():
        by = {}
        for it in d["history"]:
            by.setdefault(it["fy_end"], {}).setdefault(it["category"], []).append(it)
        rows = []
        for fy in sorted(by):
            g = by[fy]
            vals = {c: round(sum(i["value"] for i in g.get(c, [])), 4) for c in CATS + ["debt_adjustment", "total_equity"] if c in g}
            if "total_equity" not in vals:
                rows.append(dict(fy_end=fy, usable=False, why="Equity not found"))
                continue
            debt = sum(vals.get(c, 0.0) for c in DEBT)
            tie = tie_test(tk, g, vals)
            if tie["kind"] == "exact" and not tie["ok"]:
                rows.append(dict(fy_end=fy, usable=False, why="Not enough reported to build a split that matches the balance sheet (pieces "+f"{tie['pieces']:,.1f}"+" vs printed "+f"{tie['printed']:,.1f}"+" $M)", tie=tie))
                continue
            total = vals.get("deposits", 0.0) + debt + vals["total_equity"]
            mix = {c: 100.0 * vals[c] / total for c in CATS + ["total_equity"] if c in vals}
            src = {c: [dict(label=i["label"], evidence=i["evidence"], link=i["link"], accession=i["accession"], form=i["form"], note=i.get("note", "")) for i in g[c]]
                   for c in vals if c in g}
            if g.get("tie_no_debt"):
                src["no_debt_statement"] = [dict(label=i["label"], evidence=i["evidence"], link=i["link"], accession=i["accession"], form=i["form"], note=i.get("note", "")) for i in g["tie_no_debt"]]
            rows.append(dict(fy_end=fy, usable=True, values=vals, debt=round(debt, 3), total=round(total, 3), mix_pct=mix, tie=tie, sources=src))
        out[tk] = rows
    return out


if __name__ == "__main__":
    h = build()
    for tk, rows in h.items():
        for r in rows:
            if r["usable"]:
                print(tk, r["fy_end"], f"total {r['total']:,.0f}", {k: round(v) for k, v in r["mix_pct"].items()}, "TIE", r["tie"])
            else:
                print(tk, r["fy_end"], r["why"])
