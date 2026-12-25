"""Download recent debt-related 8-Ks and make plain-text copies of the 10-Ks (all cached in data/raw/, not committed).
8-K items 1.01 (material agreement), 2.03 (new debt obligation) and 8.01 (other events) are where new credit
lines, note issues and securitizations usually show up."""
import json
import re
import time
import warnings

import requests
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

import fetch

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
RAW = fetch.RAW
SINCE = "2025-01-01"


def to_text(html):
    t = BeautifulSoup(html, "lxml").get_text(" ")
    return re.sub(r"\s+", " ", t.replace("\xa0", " "))


def main():
    latest = json.loads((RAW / "latest_10k.json").read_text())
    (RAW / "txt").mkdir(exist_ok=True)
    (RAW / "8k").mkdir(exist_ok=True)
    index = {}
    for tk, m in latest.items():
        src = RAW / "10k" / f"{tk}_{m['accession']}.html"         # the filing the pipeline actually uses, not just any cached one
        if not src.exists():
            src = sorted((RAW / "10k").glob(f"{tk}_*.html"))[-1]
        (RAW / "txt" / f"{tk}_10k.txt").write_text(to_text(src.read_text(errors="ignore")))
        sub = json.loads((RAW / f"{tk}_submissions.json").read_text())
        r = sub["filings"]["recent"]
        index[tk] = []
        for form, date, items, accn, doc in zip(r["form"], r["filingDate"], r["items"], r["accessionNumber"], r["primaryDocument"]):
            if form != "8-K" or date < SINCE or not any(k in items for k in ("1.01", "2.03", "8.01")):
                continue
            url = f"https://www.sec.gov/Archives/edgar/data/{m['cik']}/{accn.replace('-', '')}/{doc}"
            path = RAW / "8k" / f"{tk}_{accn}.txt"
            if not path.exists():
                for attempt in range(4):            # SEC says "slow down" with a 429: wait longer each time
                    try:
                        time.sleep(1.0)
                        path.write_text(to_text(fetch._get(url, as_text=True)))
                        break
                    except requests.HTTPError as e:
                        if e.response.status_code != 429 or attempt == 3:
                            raise
                        time.sleep(60 * (attempt + 1))
            index[tk].append(dict(accession=accn, filed=date, items=items, url=url, file=str(path)))
        print(tk, len(index[tk]), "8-Ks")
    (RAW / "8k_index.json").write_text(json.dumps(index, indent=1))


if __name__ == "__main__":
    main()
