"""Download and cache SEC EDGAR data for Fons.

What this does, in plain English:
  1. Downloads the SEC's ticker -> CIK list (CIK = the SEC's ID number for a company).
  2. Looks up the CIK for each of our 7 tickers (never typed by hand).
  3. Downloads each company's "company facts" file (every number it ever
     tagged in an SEC filing) and saves it in data/raw/ so we only download once.

Run:  python scripts/fetch.py            (uses cache if present)
      python scripts/fetch.py --refresh  (re-download everything)
"""
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"

# The SEC requires every request to identify who is asking ("Your Name your.email@example.com").
# We keep that out of the code so it never lands in a public repo. It is read from the
# SEC_USER_AGENT environment variable, or from config/user_agent.txt (which git ignores).
def _user_agent():
    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    f = ROOT / "config" / "user_agent.txt"
    if not ua and f.exists():
        ua = f.read_text().strip()
    if not ua:
        raise SystemExit(
            "The SEC requires a User-Agent that identifies you.\n"
            "Create config/user_agent.txt containing one line, e.g.:  Your Name your.email@example.com\n"
            "(or set the SEC_USER_AGENT environment variable). The file is git-ignored."
        )
    return ua

TICKERS = ["HOOD", "SOFI", "AFRM", "COIN", "UPST", "XYZ", "PYPL"]

TICKER_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"

# SEC allows 10 requests/second. We wait 0.25s between requests (~4/sec) to stay well under.
MIN_SECONDS_BETWEEN_REQUESTS = 0.25
_last_request = 0.0


def _get(url, as_text=False):
    """One polite HTTP GET: waits if needed, always sends the User-Agent."""
    global _last_request
    wait = MIN_SECONDS_BETWEEN_REQUESTS - (time.time() - _last_request)
    if wait > 0:
        time.sleep(wait)
    for attempt in range(4):                      # the SEC answers 429 or 503 when it is busy: wait, then try again
        resp = requests.get(url, headers={"User-Agent": _user_agent(), "Accept-Encoding": "gzip, deflate"}, timeout=60)
        _last_request = time.time()
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < 3:
            time.sleep(2 * 2 ** attempt)
            continue
        break
    resp.raise_for_status()
    return resp.text if as_text else resp.json()


def _cached(path, url, refresh=False):
    """Return JSON from the local cache, or download it and save it."""
    if path.exists() and not refresh:
        return json.loads(path.read_text())
    print(f"  downloading {url}")
    data = _get(url)
    path.write_text(json.dumps(data))
    return data


SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
DOC_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accn_nodash}/{doc}"


def latest_10k(ticker, cik, refresh=False):
    """Find the most recent 10-K via the SEC submissions list. Returns a dict."""
    sub = _cached(RAW / f"{ticker}_submissions.json", SUBMISSIONS_URL.format(cik=cik), refresh)
    r = sub["filings"]["recent"]
    for i, form in enumerate(r["form"]):
        if form == "10-K":  # list is newest-first
            accn = r["accessionNumber"][i]
            return dict(
                accession=accn,
                filed=r["filingDate"][i],
                period_end=r["reportDate"][i],
                doc=r["primaryDocument"][i],
                url=DOC_URL.format(cik=cik, accn_nodash=accn.replace("-", ""), doc=r["primaryDocument"][i]),
                index_url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/{accn}-index.htm",
            )
    raise SystemExit(f"No 10-K found for {ticker}")


def fetch_10k_html(ticker, info, refresh=False):
    """Download (and cache) the 10-K main document as HTML text."""
    d = RAW / "10k"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{ticker}_{info['accession']}.html"
    if path.exists() and not refresh:
        return path
    print(f"  downloading {info['url']}")
    path.write_text(_get(info["url"], as_text=True))
    return path


def fetch_10ks(ciks, refresh=False):
    """Find + download the latest 10-K for every company; save a summary to data/raw/latest_10k.json."""
    out = {}
    for t, i in ciks.items():
        info = latest_10k(t, i["cik"], refresh)
        fetch_10k_html(t, info, refresh)
        out[t] = dict(info, cik=i["cik"], name=i["name"])
    (RAW / "latest_10k.json").write_text(json.dumps(out, indent=1))
    return out


def lookup_ciks(refresh=False):
    """Map each ticker to its CIK using the SEC's own list."""
    RAW.mkdir(parents=True, exist_ok=True)
    table = _cached(RAW / "company_tickers.json", TICKER_URL, refresh)
    by_ticker = {row["ticker"].upper(): row for row in table.values()}
    result = {}
    for t in TICKERS:
        if t not in by_ticker:
            raise SystemExit(f"Ticker {t} not found in SEC ticker list - stop and check.")
        row = by_ticker[t]
        result[t] = {"cik": int(row["cik_str"]), "name": row["title"]}
    return result


def fetch_all(refresh=False):
    ciks = lookup_ciks(refresh)
    for t, info in ciks.items():
        path = RAW / f"{t}_CIK{info['cik']:010d}.json"
        _cached(path, FACTS_URL.format(cik=info["cik"]), refresh)
    return ciks


if __name__ == "__main__":
    ciks = fetch_all(refresh="--refresh" in sys.argv)
    fetch_10ks(ciks, refresh="--refresh" in sys.argv)
    for t, info in ciks.items():
        print(f"{t:5} CIK {info['cik']:>10}  {info['name']}")
