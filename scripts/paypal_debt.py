"""PayPal's current debt is not in the SEC data feed for most quarters, so read it from each 10-Q and 10-K.

Writes data/paypal_current_debt.json: for each period end, the current debt figure, its XBRL tag and the filing.
Preference: the balance sheet's short-term debt line (DebtCurrent), else the debt footnote's current portion of
term debt (LongTermDebtCurrent) plus any other short-term borrowings tagged for the same date.
Downloads are cached in data/raw/pypl/ (not committed). Run: .venv/bin/python scripts/paypal_debt.py"""
import json
import re
import time

import fetch
import ixbrl_tables

def link(cik, accn):
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/{accn}-index.htm"


def main():
    sub = json.loads((fetch.RAW / "PYPL_submissions.json").read_text())
    r, cik = sub["filings"]["recent"], int(sub["cik"])
    d = fetch.RAW / "pypl"
    d.mkdir(exist_ok=True)
    later, notes = {}, {}
    for i, form in reversed(list(enumerate(r["form"]))):      # oldest filing first, so the earliest report of each figure is kept
        rd, accn = r["reportDate"][i], r["accessionNumber"][i]
        if form not in ("10-Q", "10-K") or rd < "2021-03-01":
            continue
        p = d / f"{rd}.htm"
        if not p.exists():
            time.sleep(1)
            p.write_text(fetch._get(fetch.DOC_URL.format(cik=cik, accn_nodash=accn.replace("-", ""), doc=r["primaryDocument"][i]), as_text=True))
        balance, note = None, None
        for tb in ixbrl_tables.parse_filing(str(p)):
            for row in tb["rows"]:
                for f in row["facts"]:
                    tag = f["tag"].split(":")[-1]
                    if tag == "DebtCurrent" and not f["dims"]:               # balance sheet "Short-term debt", all dates shown
                        later.setdefault(f["end"], dict(value=f["value_usd"], tag=tag, label=row["label"], accession=accn, form=form, link=link(cik, accn)))
                    if tag == "LongTermDebtCurrent" and f["end"] == rd and row["label"].lower().startswith("less: current portion"):
                        note = note or dict(value=abs(f["value_usd"]), tag=tag, label=row["label"], accession=accn, form=form, link=link(cik, accn))
        if note is None:
            # no "current portion" row: accept zero only if the footnote's carrying amount equals the balance sheet long-term debt
            txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>|&#160;", " ", p.read_text()))
            m = re.search(r"Total carrying amount of term debt \$ ([\d,]+)", txt)
            lt = [f["value_usd"] for tb in ixbrl_tables.parse_filing(str(p)) for row in tb["rows"] for f in row["facts"]
                  if f["tag"].endswith(":LongTermDebtNoncurrent") and f["end"] == rd and not f["dims"]]
            assert m and lt and abs(float(m.group(1).replace(",", "")) * 1e6 - lt[0]) < 5e5, f"cannot confirm zero current debt for {rd}"
            note = dict(value=0.0, tag="none (footnote shows no current portion)", label="Total carrying amount of term debt equals long-term debt",
                        accession=accn, form=form, link=link(cik, accn))
        notes[rd] = note
    out = {}
    for rd, note in notes.items():
        best = later.get(rd) or note          # the balance sheet line is more complete (includes commercial paper)
        assert best, f"no current debt found for {rd}"
        out[rd] = best
        print(rd, best["tag"], best["value"] / 1e6, best["form"], "footnote:", note and note["value"] / 1e6)
    (fetch.ROOT / "data" / "paypal_current_debt.json").write_text(json.dumps(out, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
