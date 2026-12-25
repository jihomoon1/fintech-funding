# Fons

**The question:** how do fintech companies fund their growth, and how much cash do they hand back to shareholders?

Fons compares seven public companies: Robinhood (HOOD), SoFi (SOFI), Affirm (AFRM), Coinbase (COIN), Upstart (UPST), Block (XYZ) and PayPal (PYPL). The site is organised in tabs: **Scorecard** (all seven on one screen), **Funding** (deposits, debt and equity mix), **Risk** (debt coming due, liquidity, cost of funds, loan quality, capital), **Performance** (share count, profit, cash returned), **Companies** (analysis of each firm with filing quotes), **Deals** (financing since 2025) and **Method**. Everything comes from free SEC EDGAR filings, and every number links back to the filing it came from.

The output is a static website in `site/`. **Live site:** https://fintech-funding-tracker.vercel.app

## Data source

- **SEC EDGAR**, the SEC's free public database. Company ID numbers (CIKs) are looked up from `https://www.sec.gov/files/company_tickers.json`, never typed by hand.
- **Yearly funding mix (fiscal 2021 on):** each company's own 10-Ks, downloaded by `scripts/fetch_10k_history.py`, read into `data/raw/extract_h` (every figure quoted word for word), checked by `scripts/verify_extract.py --h`, and kept in `data/funding_history_extract.json`. `scripts/history.py` adds the pieces and tests them against the balance-sheet debt total where one is printed. A year that does not match is left blank, never filled in.
- **Quarterly series (2021 on):** the SEC's XBRL "company facts" API (`data.sec.gov/api/xbrl/companyfacts`).
- **Latest fiscal-year snapshot:** each company's most recent 10-K, read line by line from the debt footnote and balance sheet.
- The SEC requires every request to identify the sender with a User-Agent header (your name and email), and asks for fewer than 10 requests per second. `scripts/fetch.py` sends the header from `config/user_agent.txt` (git-ignored) and waits between requests. Downloads are cached in `data/raw/`, which is not committed.

## Method

1. **Tag mapping.** Companies label the same thing with different XBRL tags. `config/tag_map.yaml` maps each company's tags to standard categories: deposits, secured debt, securitization, convertible notes, unsecured/senior notes, debt not split, equity, cash and buybacks. Nothing is guessed. If a category isn't reported or the mapping is unclear, it stays blank and is logged in `data/gaps.md` and `data/gaps_auto.md`.
2. **De-duplication.** The same period appears in many filings. The earliest filing that reports it is kept, so each source link points to the original report.
3. **Buybacks.** Quarterly reports show cash paid for buybacks year to date. Single quarters are derived: Q2 = six months minus three, Q3 = nine months minus six, Q4 = full year (10-K) minus nine months. If a needed figure is missing, the quarter is left blank.
4. **Completeness.** A quarter only gets total debt, net debt and a funding mix when every required category is reported. Missing is never treated as zero.
5. **10-K snapshot.** Each line is mapped by its exact label, and the sums are checked against the totals the filing prints where the filing prints one. `scripts/snapshot_10k.py` prints `SKIPPED` or `NO CHECK DEFINED` for the snapshots with no printed total to tie to (Affirm, Robinhood), and PayPal's check is weak because its Paidy line was set to the gap. A line whose label doesn't say what kind of debt it is goes in "other debt". Customer-held funds (for example Coinbase custodial funds and PayPal customer balances) are excluded and listed in `data/snapshot_excluded.csv`.
6. **Why a snapshot at all.** The SEC's structured data leaves out values that companies tag with their own sub-labels (for example Affirm's securitization notes after March 2025), so the quarterly series mostly has one total-debt number. The 10-K snapshot recovers the split for the latest year.
7. **Risk and deal figures.** Taken from the latest 10-Ks and recent 8-Ks into `data/risk_extract.json`. `scripts/verify_extract.py` checks each figure appears word for word in the filing text. That does not prove a label is right; the liquidity picks in `scripts/risk.py` were chosen by hand.
8. **Latest quarter and spreads.** `scripts/fetch_10q.py` downloads the newest 10-Q for each company; the figures in `data/risk_extract_q3.json` (debt due, cash, unused credit, what happened to 2026 maturities) and `data/risk_extract_a.json` (loan yields and funding costs) were read from filings and checked by `scripts/verify_extract.py`; `scripts/curate_extract.py` writes the committed files.
9. **Rates.** `scripts/fetch_rates.py` downloads the daily effective federal funds rate from the New York Fed (`data/effr_daily.csv`). The Risk tab compares its change with the change in each company’s printed funding cost.
10. **Traceability.** `data/funding.csv` stores, for every value, the accession number, form type, period end and a link to the filing on sec.gov.

## Limitations

- Seven companies, and most snapshots are for fiscal years ending December 2025. Affirm's fiscal year ends in June.
- Filing checks: every figure is matched word for word to the filing, including its sign (a figure printed in parentheses must be stored negative), and Coinbase's three net-capital numbers are each checked. Robinhood's debt is zero for FY2021-2023 because each 10-K states there were no outstanding borrowings. `risk.py` stops the build if a newer 10-Q is downloaded than the one its text was written for (override with `FONS_ALLOW_STALE_RISK=1`).
- Quarterly debt is one total for most companies, and some totals are incomplete (Block's is notes only; Coinbase's leaves out short-term borrowings). Robinhood's quarterly debt is left blank, because the SEC feed misses its Credit Card Funding Trust borrowing. PayPal's quarterly debt includes commercial paper only where the balance sheet has a short-term debt line (it began issuing in November 2025, so March 2026 is left blank). The net-cash takeaway uses the debt totals printed in each 10-Q instead.
- "Senior notes" are grouped under unsecured notes, but filing labels say "senior" without always saying "unsecured".
- Buybacks as a share of market cap are not shown. That needs share prices from a source that is free and reliable.
- This describes funding structure only. It is not investment advice.

## How to run

You need Python 3.10 or newer.

```bash
python3 -m venv .venv                      # a private toolbox for this project
source .venv/bin/activate
pip install -r requirements.txt
echo "Your Name your.email@example.com" > config/user_agent.txt   # the SEC asks who is calling; this file is git-ignored
python scripts/build.py                    # downloads (or reads cache), builds everything
```

`build.py` writes `data/funding.csv`, `data/summary.json`, `data/snapshot_10k.csv`, the gaps logs, and copies `summary.json` into `site/data/`.

To view the site:

```bash
cd site
python3 -m http.server 8000
```

Then open http://localhost:8000. The page must be served over http, because browsers block a page from reading local data files when it is opened by double-click.

The `site/` folder is self-contained and can be deployed as-is (for example on Vercel, with `site` as the root directory).

## Project layout

```
config/tag_map.yaml     which SEC tag fills which category, per company
scripts/fetch.py        download and cache SEC data
scripts/build.py        build funding.csv and summary.json (one command)
scripts/snapshot_10k.py latest 10-K funding split with reconciliation checks
scripts/ixbrl_tables.py reads 10-K tables using the filing's own XBRL dates
scripts/kpis.py         yearly profit, share count and buyback measures
scripts/plain.py        plain-English cards
scripts/risk.py         risk views, scorecard and deal log
scripts/fetch_extra.py  download 8-Ks and 10-K text (needed only to re-verify)
scripts/verify_extract.py  check every risk figure against filing text
scripts/paypal_debt.py  read PayPal's current debt from each report
config/analysis.json    per-company analysis text
data/                   outputs, gaps logs (data/raw/ is not committed)
site/                   the website (index.html + data/summary.json)
```

## Next

- **Add LendingClub (LC) and Dave (DAVE).**
- **Rate sensitivity:** overlay the Fed funds rate on each company's funding cost.
- **Check 2026 repayments** for debt that has passed its due date.
