"""Check every extracted figure against its source file: the evidence must appear word for word, must contain the
number as written, and the stored value must equal that number times the stated scale. Anything failing is dropped."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "data" / "raw" / "extract"
SECTIONS = ["maturity", "cash", "undrawn", "cost", "credit", "capital", "deals", "balance_sheet"]
TICKERS = ["HOOD", "SOFI", "AFRM", "COIN", "UPST", "XYZ", "PYPL"]


def norm(s):
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def main():
    out, total, bad, cache = {}, 0, [], {}
    for tk in TICKERS:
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
                    num = float(re.sub(r"[,$%()\s]", "", aw))
                    ok = ev in text and re.search(r"(?<![\d.,])" + re.escape(aw) + r"(?!\d|[.,]\d)", ev) is not None \
                        and abs(abs(it["value"]) - abs(num * it["scale"])) < max(1e-6, abs(it["value"]) * 1e-9)
                except (ValueError, TypeError, KeyError):
                    ok = ev in text and aw in ev and it.get("value") in (None, 0)
                if ok:
                    it["source_file"] = path.name
                    keep.append(it)
                else:
                    bad.append((tk, sec, aw, it.get("value"), ev[:90], ev in text))
            d[sec] = keep
        out[tk] = d
    return out, total, bad


if __name__ == "__main__":
    out, total, bad = main()
    print("checked", total, "failed", len(bad))
    for b in bad[:25]:
        print("  ", b)
    for tk, d in out.items():
        print(tk, {s: len(d[s]) for s in SECTIONS if d[s]})
