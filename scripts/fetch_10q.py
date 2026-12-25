"""Download each company's most recent 10-Q as plain text (data/raw/txt/{T}_10q.txt) and refresh the filing lists.
Used to check what happened to debt that came due after the 10-K year-end. Cached in data/raw/, not committed."""
import json
import time

import fetch
import fetch_extra

RAW = fetch.RAW


def main():
    ciks = fetch.fetch_all()
    (RAW / "txt").mkdir(parents=True, exist_ok=True)
    out = {}
    for tk, info in ciks.items():
        sub = fetch._cached(RAW / f"{tk}_submissions.json", fetch.SUBMISSIONS_URL.format(cik=info["cik"]), refresh=True)
        r = sub["filings"]["recent"]
        i = next(i for i, f in enumerate(r["form"]) if f == "10-Q")        # newest first
        accn, doc = r["accessionNumber"][i], r["primaryDocument"][i]
        url = f"https://www.sec.gov/Archives/edgar/data/{info['cik']}/{accn.replace('-', '')}/{doc}"
        time.sleep(1)
        (RAW / "txt" / f"{tk}_10q.txt").write_text(fetch_extra.to_text(fetch._get(url, as_text=True)))
        out[tk] = dict(accession=accn, period_end=r["reportDate"][i], filed=r["filingDate"][i], url=url, file=str(RAW / "txt" / f"{tk}_10q.txt"))
        print(tk, out[tk]["period_end"], out[tk]["filed"], accn)
    (RAW / "latest_10q.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
