"""Download the effective federal funds rate (EFFR), daily, from the New York Fed's public rates API.
Sends no personal details. Output: data/effr_daily.csv (date, percent). Source: https://markets.newyorkfed.org/static/docs/markets-api.html"""
import csv
import datetime as dt
import time
from pathlib import Path

import requests

URL = "https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json"


def main(start=dt.date(2021, 1, 1)):
    rows, d = {}, start
    while d <= dt.date.today():
        end = min(dt.date(d.year, 12, 31), dt.date.today())
        for attempt in range(3):
            try:
                r = requests.get(URL, params={"startDate": d.isoformat(), "endDate": end.isoformat()}, headers={"User-Agent": "fintech-funding-student-project"}, timeout=40)
                r.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 2:
                    raise
                time.sleep(5)
        for x in r.json()["refRates"]:
            rows[x["effectiveDate"]] = x["percentRate"]
        d = dt.date(d.year + 1, 1, 1)
        time.sleep(1)
    out_path = Path(__file__).resolve().parent.parent / "data" / "effr_daily.csv"
    with open(out_path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "effr_percent"])
        for k in sorted(rows):
            w.writerow([k, rows[k]])
    print(len(rows), "days", min(rows), "to", max(rows))


if __name__ == "__main__":
    main()
