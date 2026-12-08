"""Download every 10-K from fiscal 2021 on (not just the latest) and make plain-text copies.
Output: data/raw/10k_hist/{T}_{period_end}.html, data/raw/txt/{T}_10k_{period_end}.txt, data/raw/10k_hist/index.json
Used for the yearly funding-mix history (the quarterly SEC data feed is too patchy)."""
import json
import time

import fetch
from fetch_extra import to_text

RAW = fetch.RAW
TICKERS = ["HOOD", "SOFI", "AFRM", "COIN", "UPST", "XYZ", "PYPL"]
EARLIEST = "2021-03-31"      # first fiscal year-end we want (Affirm's June 2021 is the earliest that matters)


def tenks(cik, sub):
    """All 10-K filings (newest first) from the submissions file, including older archived pages."""
    out = []
    pages = [sub["filings"]["recent"]]
    for f in sub["filings"].get("files", []):
        time.sleep(1.0)
        pages.append(fetch._get(f"https://data.sec.gov/submissions/{f['name']}"))
    for r in pages:
        for i, form in enumerate(r["form"]):
            if form == "10-K" and r["reportDate"][i] >= EARLIEST:
                out.append(dict(accession=r["accessionNumber"][i], filed=r["filingDate"][i], period_end=r["reportDate"][i], doc=r["primaryDocument"][i]))
    return sorted(out, key=lambda x: x["period_end"])


def main():
    (RAW / "10k_hist").mkdir(exist_ok=True)
    (RAW / "txt").mkdir(exist_ok=True)
    ciks = fetch.lookup_ciks()
    index = {}
    for tk in TICKERS:
        cik = ciks[tk]["cik"]
        sub = json.loads((RAW / f"{tk}_submissions.json").read_text())
        index[tk] = []
        for k in tenks(cik, sub):
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{k['accession'].replace('-', '')}/{k['doc']}"
            html = RAW / "10k_hist" / f"{tk}_{k['period_end']}.html"
            txt = RAW / "txt" / f"{tk}_10k_{k['period_end']}.txt"
            if not txt.exists():
                time.sleep(1.0)
                html.write_text(fetch._get(url, as_text=True))
                txt.write_text(to_text(html.read_text(errors="ignore")))
            index[tk].append(dict(k, url=url, file=str(txt.relative_to(fetch.ROOT)) if hasattr(fetch, "ROOT") else str(txt)))
        print(tk, [(x["period_end"], x["filed"]) for x in index[tk]])
    (RAW / "10k_hist" / "index.json").write_text(json.dumps(index, indent=1))


if __name__ == "__main__":
    main()
