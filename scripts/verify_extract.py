"""Check every extracted figure against its source file: the evidence must appear word for word, must contain the
number as written, and the stored value must equal that number times the stated scale. Anything failing is dropped."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "data" / "raw" / "extract"
Q3 = ROOT / "data" / "raw" / "extract_q3"
A = ROOT / "data" / "raw" / "extract_a"
A_SECTIONS = ["spread"]
H = ROOT / "data" / "raw" / "extract_h"
H_SECTIONS = ["history"]
Q3_SECTIONS = ["due_2026", "debt_now", "cash_now", "undrawn_now", "new_since_yearend", "capital_now"]
SECTIONS = ["maturity", "cash", "undrawn", "cost", "credit", "capital", "deals", "balance_sheet"]
CAPITAL_FIELDS = ("net_capital_usd_m", "net_capital_required_usd_m", "capital_surplus_usd_m")   # printed in the same table row, in millions
TICKERS = ["HOOD", "SOFI", "AFRM", "COIN", "UPST", "XYZ", "PYPL"]


def norm(s):
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def main(EX=EX, SECTIONS=SECTIONS):
    out, total, bad, cache = {}, 0, [], {}
    for tk in TICKERS:
        if not (EX / f"{tk}.json").exists():
            continue                      # not extracted yet
        d = json.loads((EX / f"{tk}.json").read_text())
        for sec in SECTIONS:
            keep = []
            for it in d.get(sec) or []:
                total += 1
                path = Path(it["file"])
                path = path if path.is_absolute() else ROOT / path
                text = cache.setdefault(path, norm(path.read_text()))
                ev, aw = norm(it["evidence"]), str(it["as_written"]).strip()
                try:
                    num = float(re.sub(r"(?i)\s*(billion|million|thousand)s?$", "", re.sub(r"[,$%()\s]", "", aw).replace("billion", " billion").replace("million", " million").replace("thousand", " thousand")).replace(" ", "") or "x")
                    ok = ev in text and re.search(r"(?<![\d.,])" + re.escape(aw) + r"(?!\d|[.,]\d)", ev) is not None \
                        and abs(abs(it["value"]) - abs(num * it["scale"])) < max(1e-6, abs(it["value"]) * 1e-9)
                except (ValueError, TypeError, KeyError):
                    ok = ev in text and aw in ev and it.get("value") in (None, 0)
                # other dollar fields stored on the same line (for example Coinbase net capital, requirement and surplus)
                # must also appear in the evidence, not just the one headline value
                for k, v in it.items():
                    if ok and k in CAPITAL_FIELDS and isinstance(v, (int, float)):
                        shown = f"{v:,.0f}" if v == int(v) else f"{v:,}"
                        ok = re.search(r"(?<![\d.,])" + re.escape(shown) + r"(?!\d|[.,]\d)", ev) is not None
                # sign: "( 76 )" or "-76" must be stored negative. A positive figure may be stored negative only when the
                # line is a deduction by its own label ("Less: ...", "Unamortized discount").
                if ok and isinstance(it.get("value"), (int, float)) and it["value"] != 0:
                    neg_written = "(" in aw or aw.startswith(("-", "\u2212", "\u2013"))
                    deduction = re.search(r"(?i)^less\b|unamortized|issuance cost|discount", str(it.get("label", "")))
                    if (neg_written and it["value"] > 0) or (not neg_written and it["value"] < 0 and not deduction):
                        ok = False
                if ok:
                    it["source_file"] = path.name
                    keep.append(it)
                else:
                    bad.append((tk, sec, aw, it.get("value"), ev[:90], ev in text))
            d[sec] = keep
        out[tk] = d
    return out, total, bad


if __name__ == "__main__":
    import sys
    q3, qa, qh = "--q3" in sys.argv, "--a" in sys.argv, "--h" in sys.argv
    out, total, bad = main(Q3, Q3_SECTIONS) if q3 else main(A, A_SECTIONS) if qa else main(H, H_SECTIONS) if qh else main()
    SECTIONS = Q3_SECTIONS if q3 else A_SECTIONS if qa else H_SECTIONS if qh else SECTIONS
    print("checked", total, "failed", len(bad))
    for b in bad[:25]:
        print("  ", b)
    for tk, d in out.items():
        print(tk, {s: len(d[s]) for s in SECTIONS if d[s]})
