"""Turn the checked extractions (data/raw/extract, data/raw/extract_q3) into the two committed files the build reads:
data/risk_extract.json (10-K and 8-K figures, fiscal year-end) and data/risk_extract_q3.json (latest 10-Q, September 30, 2026).
Every figure was checked by verify_extract.py to appear word for word in its filing. Each one gets its filing link here.
Run: .venv/bin/python scripts/curate_extract.py"""
import json
from pathlib import Path

import verify_extract as v

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"


def urls():
    u = {}
    for t, m in json.loads((RAW / "latest_10k.json").read_text()).items():
        u[f"{t}_10k.txt"] = (m["url"], m["accession"], "10-K")
    for t, m in json.loads((RAW / "latest_10q.json").read_text()).items():
        u[f"{t}_10q.txt"] = (m["url"], m["accession"], "10-Q")
    for t, lst in json.loads((RAW / "8k_index.json").read_text()).items():
        for k in lst:
            u[f"{t}_{k['accession']}.txt"] = (k["url"], k["accession"], "8-K")
    for t, lst in json.loads((RAW / "10k_hist" / "index.json").read_text()).items():
        for k in lst:
            u[f"{t}_10k_{k['period_end']}.txt"] = (k["url"], k["accession"], "10-K")
    return u


def build(out, sections, bad):
    assert not bad, bad[:3]
    u, res = urls(), {}
    for tk, d in out.items():
        for s in sections:
            for it in d[s]:
                it["link"], it["accession"], it["form"] = u[it["source_file"]]
                it.pop("file", None)
        res[tk] = {s: d[s] for s in sections}
        res[tk].update({k: d[k] for k in ("definitions", "not_found") if k in d})
    return res


def main():
    for name, ex, sec in (("risk_extract.json", v.EX, v.SECTIONS), ("risk_extract_q3.json", v.Q3, v.Q3_SECTIONS), ("risk_extract_a.json", v.A, v.A_SECTIONS), ("funding_history_extract.json", v.H, v.H_SECTIONS)):
        out, total, bad = v.main(ex, sec)
        res = build(out, sec, bad)
        (ROOT / "data" / name).write_text(json.dumps(res, indent=1, ensure_ascii=False))
        print(name, total, "figures,", sum(len(x) for d in res.values() for x in d.values()), "kept")


if __name__ == "__main__":
    main()
