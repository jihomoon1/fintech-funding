"""Build data/snapshot_10k.csv: each company's funding split from its latest 10-K.

How it works (plain English):
  - For each company we list, BY HAND, which line of which table in the 10-K goes
    into which funding category (the RULES below). Nothing is guessed by code.
  - The code looks up that line by its exact label, then reads the number that the
    filing's own XBRL tags attach to the fiscal-year-end date (not "column 2").
  - It checks that the pieces add up to the totals printed in the filing and
    prints PASS/FAIL for every check. Any FAIL means stop and investigate.

Categories:
  deposits, secured_debt (label says warehouse/secured), securitization (label says
  securitization), convertible_notes, unsecured_notes_other_debt (plain "notes" /
  "senior notes"), other_debt (label doesn't say what kind), debt_adjustment
  (unamortized discounts/issuance costs, so debt ties to the balance sheet), total_equity.

Run:  python scripts/snapshot_10k.py
"""
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ixbrl_tables as ix  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "snapshot_10k.csv"
OUT_EXCL = ROOT / "data" / "snapshot_excluded.csv"

EQ = r"^Total (stockholders|shareholders).{0,2} equity$"

# Each rule: category, table (number inside the 10-K file), label (regex on the row label),
# tag (the XBRL tag whose value we take), neg (flip sign), note.
# A rule with "manual" gives a value typed from the filing TEXT (not a table) - used rarely.
RULES = {
    "AFRM": dict(fy_end="2026-06-30", rules=[
        dict(cat="convertible_notes", table=22, label=r"^Convertible senior notes, net$", tag="ConvertibleDebt"),
        dict(cat="securitization", table=22, label=r"^Notes issued by securitization trusts$", tag="SecuredDebt",
             note="Tagged SecuredDebt with company member NotesIssuedBySecuritizationTrustsMember (why the SEC API drops it after Mar 2025)"),
        dict(cat="secured_debt", table=22, label=r"^Funding debt$", tag="LineOfCredit",
             note="Label is vague, but the 10-K text says funding debt facilities are bankruptcy-remote SPV borrowings 'secured by loan collateral'. Jiho: veto -> other_debt if you disagree"),
        dict(cat="total_equity", table=22, label=EQ, tag="StockholdersEquity"),
    ], excluded=[dict(table=22, label=r"^Payable to third-party loan owners$", reason="Owed to loan buyers (operating), not funding")]),
    "SOFI": dict(fy_end="2025-12-31", rules=[
        dict(cat="deposits", table=140, label=r"^Total deposits$", tag="Deposits"),
        dict(cat="secured_debt", table=203, label=r"^Personal loan warehouse facilities$", tag="DebtInstrumentCarryingAmount"),
        dict(cat="secured_debt", table=203, label=r"^Student loan warehouse facilities$", tag="DebtInstrumentCarryingAmount"),
        dict(cat="secured_debt", table=203, label=r"^Risk retention warehouse facilities", tag="DebtInstrumentCarryingAmount"),
        dict(cat="other_debt", table=203, label=r"^Revolving credit facility", tag="DebtInstrumentCarryingAmount", note="Label does not say secured/unsecured"),
        dict(cat="convertible_notes", table=203, label=r"^Convertible senior notes, due 2026", tag="DebtInstrumentCarryingAmount"),
        dict(cat="convertible_notes", table=203, label=r"^Convertible senior notes, due 2029", tag="DebtInstrumentCarryingAmount"),
        dict(cat="other_debt", table=203, label=r"^Other financing", tag="DebtInstrumentCarryingAmount", note="Label does not say what kind"),
        dict(cat="securitization", table=203, label=r"^Personal loan securitizations$", tag="DebtInstrumentCarryingAmount"),
        dict(cat="securitization", table=203, label=r"^Student loan securitizations$", tag="DebtInstrumentCarryingAmount"),
        dict(cat="debt_adjustment", table=203, label=r"^Less: unamortized debt issuance costs", tag="DebtInstrumentUnamortizedDiscountPremiumAndDebtIssuanceCostsNet", neg=True),
        dict(cat="other_debt", table=140, label=r"^Residual interests classified as debt$", tag="BeneficialInterest",
             note="Separate balance-sheet line from 'Debt'; not part of the debt-note total"),
        dict(cat="total_equity", table=140, label=r"^Total permanent equity$", tag="StockholdersEquity"),
    ], excluded=[]),
    "HOOD": dict(fy_end="2025-12-31", rules=[
        dict(cat="secured_debt", manual=602e6, label="Credit Card Funding Trust: outstanding balance of borrowing principal and interest (10-K text)", table="text",
             note="Corrected December 5, 2026: an earlier version showed zero. The revolving credit facilities had no borrowings, but the Trust did. Figure includes accrued interest."),
        dict(cat="total_equity", table=46, label=EQ, tag="StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
             note="Includes $11M non-controlling interest"),
    ], excluded=[
        dict(table=46, label=r"^Payables to users$", reason="Customer-held funds"),
        dict(table=46, label=r"^Securities loaned$", reason="Customer-securities activity, not funding"),
    ]),
    "COIN": dict(fy_end="2025-12-31", rules=[
        dict(cat="convertible_notes", table=64, label=r"2026 Convertible Notes", tag="LongTermDebt", note="Net carrying amount"),
        dict(cat="convertible_notes", table=64, label=r"2029 Convertible Notes", tag="LongTermDebt", note="Net carrying amount"),
        dict(cat="convertible_notes", table=64, label=r"2030 Convertible Notes", tag="LongTermDebt", note="Net carrying amount"),
        dict(cat="convertible_notes", table=64, label=r"2032 Convertible Notes", tag="LongTermDebt", note="Net carrying amount"),
        dict(cat="unsecured_notes_other_debt", table=64, label=r"2028 Senior Notes", tag="LongTermDebt", note="Net carrying amount; label says 'Senior Notes' (secured status not stated in label)"),
        dict(cat="unsecured_notes_other_debt", table=64, label=r"2031 Senior Notes", tag="LongTermDebt", note="Net carrying amount; label says 'Senior Notes' (secured status not stated in label)"),
        dict(cat="other_debt", table=34, label=r"^Short-term borrowings$", tag="ShortTermBorrowings",
             note="10-K text: borrowings denominated in crypto assets and payment stablecoins for institutional financing; secured status not stated"),
        dict(cat="total_equity", table=34, label=EQ, tag="StockholdersEquity"),
    ], excluded=[
        dict(table=34, label=r"^Customer custodial fund liabilities$", reason="Customer-held funds"),
        dict(table=34, label=r"^Obligation to return collateral$", reason="Collateral held for others, not funding"),
    ]),
    "UPST": dict(fy_end="2025-12-31", rules=[
        dict(cat="secured_debt", table=68, label=r"^Warehouse credit facilities$", tag="LongTermAndShortTermDebtGross"),
        dict(cat="other_debt", table=68, label=r"^Risk retention financing facility$", tag="LongTermAndShortTermDebtGross", note="Label does not say secured/unsecured"),
        dict(cat="convertible_notes", table=68, label=r"^Convertible senior notes$", tag="LongTermAndShortTermDebtGross", note="Principal; discount shown on its own line"),
        dict(cat="debt_adjustment", table=68, label=r"^Unamortized debt discount$", tag="DebtInstrumentUnamortizedDiscount", neg=True),
        dict(cat="securitization", table=23, label=r"^Payable to securitization note holders", tag="PayableToSecuritizationNoteHoldersAtFairValue",
             note="Separate balance-sheet line from 'Borrowings'"),
        dict(cat="total_equity", table=23, label=EQ, tag="StockholdersEquity"),
    ], excluded=[
        dict(table=23, label=r"^Payable to investors$", reason="Owed to loan investors (operating), not funding"),
    ]),
    "XYZ": dict(fy_end="2025-12-31", rules=[
        dict(cat="secured_debt", table=26, label=r"^Warehouse funding facilities, current$", tag="SecuredDebtCurrent"),
        dict(cat="secured_debt", table=26, label=r"^Warehouse funding facilities, non-current$", tag="LongTermLineOfCredit"),
        dict(cat="unsecured_notes_other_debt", table=63, label=r"^2026 Senior Notes", tag="LongTermDebt", note="Net carrying value; label says 'Senior Notes'"),
        dict(cat="unsecured_notes_other_debt", table=63, label=r"^2030 Senior Notes", tag="LongTermDebt", note="Net carrying value; label says 'Senior Notes'"),
        dict(cat="unsecured_notes_other_debt", table=63, label=r"^2031 Senior Notes", tag="LongTermDebt", note="Net carrying value; label says 'Senior Notes'"),
        dict(cat="unsecured_notes_other_debt", table=63, label=r"^2032 Senior Notes", tag="LongTermDebt", note="Net carrying value; label says 'Senior Notes'"),
        dict(cat="unsecured_notes_other_debt", table=63, label=r"^2033 Senior Notes", tag="LongTermDebt", note="Net carrying value; label says 'Senior Notes'"),
        dict(cat="convertible_notes", table=63, label=r"^2026 Convertible Notes", tag="LongTermDebt", note="Net carrying value"),
        dict(cat="convertible_notes", table=63, label=r"^2027 Convertible Notes", tag="LongTermDebt", note="Net carrying value"),
        dict(cat="total_equity", table=26, label=EQ, tag="StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
             note="Includes noncontrolling interests of $(34.4)M"),
    ], excluded=[
        dict(table=26, label=r"^Customers payable$", reason="Customer-held funds"),
    ]),
    "PYPL": dict(fy_end="2025-12-31", rules=[
        dict(cat="unsecured_notes_other_debt", table=178, label=r"^Total term debt$", tag="DebtInstrumentCarryingAmount",
             note="Principal of all fixed/floating-rate notes (incl. 1,396M due within a year, shown in accrued expenses). Label says 'notes'; secured status not stated"),
        dict(cat="debt_adjustment", table=178, label=r"^Unamortized premium \(discount\)", tag="DebtInstrumentUnamortizedDiscountPremiumAndDebtIssuanceCostsNet", neg=True),
        dict(cat="other_debt", manual=575_000_000.0, table="text",
             label="Paidy Credit Agreement: 'JPY 90.0 billion (approximately $575 million as of December 31, 2025) was drawn down' (Note 12 text)",
             note="Approximate figure from filing text, not a table; equals the gap between balance-sheet long-term debt and the term-debt table"),
        dict(cat="unsecured_notes_other_debt", manual=200_000_000.0, table="text",
             label="Commercial Paper Notes: 'There were $ 200 million outstanding in Commercial Paper Notes as of December 31, 2025' (Note 12 text)",
             note="From filing text, not a table. Recorded in accrued expenses and other current liabilities; the program started in November 2025"),
        dict(cat="total_equity", table=81, label=r"^Total equity$", tag="StockholdersEquity"),
    ], excluded=[
        dict(table=81, label=r"^Funds payable and amounts due to customers$", reason="Customer-held funds"),
    ]),
}

# Reconciliation checks: (name, [categories or "excl"], expected) - expected comes from filing numbers
# typed from the balance sheet so the pieces must add up to what the filing itself prints.
CHECKS = {
    "AFRM": [("Balance sheet: convertible + securitization + funding debt (no total line printed)", None, None)],
    "SOFI": [("Debt note total (rows 'Debt'): warehouse+revolver+converts+other fin+securitizations - adjustment = balance-sheet Debt 1,815,162,000",
              ["secured_debt", "other_debt", "convertible_notes", "securitization", "debt_adjustment"], 1_815_162_000.0, ["Residual interests"])],
    "COIN": [("Notes (converts + senior) = current portion 1,269,585,000 + long-term debt 5,937,034,000",
              ["convertible_notes", "unsecured_notes_other_debt"], 7_206_619_000.0, [])],
    "UPST": [("Warehouse + risk retention + converts - discount = Borrowings 1,829,145,000",
              ["secured_debt", "other_debt", "convertible_notes", "debt_adjustment"], 1_829_145_000.0, [])],
    "XYZ": [("Senior + convertible notes = current portion 1,573,259,000 + long-term debt 5,715,759,000",
             ["convertible_notes", "unsecured_notes_other_debt"], 7_289_018_000.0, []),
            ("Warehouse facilities current + non-current = 466,942,000 + 897,941,000",
             ["secured_debt"], 1_364_883_000.0, [])],
    "PYPL": [("Term debt - discount + Paidy + commercial paper 200,000,000 = current portion 1,396,000,000 + long-term debt 9,987,000,000 + commercial paper 200,000,000 (weak check: the Paidy figure was set to the gap, so this ties by construction)",
              ["unsecured_notes_other_debt", "debt_adjustment", "other_debt"], 11_583_000_000.0, [])],
}


def pick_value(table_rows, label_rx, tag, fy_end):
    """Find the row by label and return (row_label, value, tag_used)."""
    rx = re.compile(label_rx, re.I)
    hits = []
    for r in table_rows:
        if not rx.search(r["label"]):
            continue
        facts = [f for f in r["facts"] if f["end"] == fy_end and (tag is None or f["tag"].split(":")[-1] == tag)]
        if facts:
            hits.append((r["label"], facts))
    if len(hits) != 1:
        raise SystemExit(f"Rule '{label_rx}' matched {len(hits)} rows with a {tag} value at {fy_end} - fix the rule.")
    label, facts = hits[0]
    vals = {f["value_usd"] for f in facts}
    if len(vals) != 1:
        raise SystemExit(f"Row '{label}' has several different values at {fy_end}: {vals}")
    return label, facts[0]["value_usd"], facts[0]["tag"].split(":")[-1]


def main():
    latest = json.loads((RAW / "latest_10k.json").read_text())
    rows, excl, failed = [], [], False
    for tk, cfg in RULES.items():
        info = latest[tk]
        tables = {t["idx"]: t["rows"] for t in ix.parse_filing(RAW / "10k" / f"{tk}_{info['accession']}.html")}
        common = dict(company=tk, fiscal_year_end=cfg["fy_end"], form="10-K",
                      accession=info["accession"], source_link=info["url"])
        for rule in cfg["rules"]:
            if "manual" in rule:
                label, val, tag = rule["label"], rule["manual"], ""
                table = "text"
            else:
                label, val, tag = pick_value(tables[rule["table"]], rule["label"], rule.get("tag"), cfg["fy_end"])
                table = rule["table"]
                if rule.get("neg"):
                    val = -abs(val)
            rows.append(dict(common, category=rule["cat"], value_usd=f"{val:.2f}", filing_label=label,
                             source_table=table, xbrl_tag=tag, notes=rule.get("note", "")))
        for ex in cfg["excluded"]:
            label, val, tag = pick_value(tables[ex["table"]], ex["label"], None, cfg["fy_end"])
            excl.append(dict(company=tk, fiscal_year_end=cfg["fy_end"], filing_label=label,
                             value_usd=f"{val:.2f}", reason=ex["reason"], source_link=info["url"]))

    # Reconciliation checks
    print("\nRECONCILIATION CHECKS")
    for tk_ in sorted({r["company"] for r in rows} - set(CHECKS)):
        print(f"  NO CHECK DEFINED for {tk_}: its snapshot is not tied to a printed total")
    for tk, checks in CHECKS.items():
        for chk in checks:
            if chk[1] is None:
                print(f"  SKIPPED {tk}: {chk[0]} (the filing prints no total to tie to)")
                continue
            name, cats, expected, skip_labels = chk
            total = 0.0
            for r in rows:
                if r["company"] != tk or r["category"] not in cats:
                    continue
                if any(r["filing_label"].startswith(s) for s in skip_labels):
                    continue
                total += float(r["value_usd"])
            ok = abs(total - expected) < 1.0
            failed |= not ok
            print(f"  {'PASS' if ok else 'FAIL'} {tk}: {name}\n        computed {total:,.0f} vs filing {expected:,.0f}")

    fields = ["company", "fiscal_year_end", "category", "value_usd", "filing_label", "source_table",
              "xbrl_tag", "form", "accession", "source_link", "notes"]
    with open(OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    with open(OUT_EXCL, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(excl[0].keys()))
        w.writeheader()
        w.writerows(excl)
    print(f"\nwrote {OUT.relative_to(ROOT)} ({len(rows)} rows) and {OUT_EXCL.relative_to(ROOT)} ({len(excl)} rows)")
    if failed:
        raise SystemExit("One or more reconciliation checks FAILED.")


if __name__ == "__main__":
    main()
