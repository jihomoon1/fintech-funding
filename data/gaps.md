# Data gaps (DRAFT for Checkpoint 1)

Rule: if a category isn't reported or the mapping is unclear, it stays blank and is logged here.

## Applies to every company (structural)
- **Sub-category detail is not available.** The SEC `companyfacts` API contains only top-level, standard US-GAAP tags. Splits such as "warehouse facility vs. securitization notes vs. senior notes" are usually reported as sub-labels inside the filing and are NOT in this API. Most companies therefore only have a total-debt number.
- **Customer-held funds are excluded from funding** (decision from Jiho): e.g. Coinbase customer custodial funds, PayPal and Block customer balances.
- **Buybacks are year-to-date in 10-Qs.** Q4 will be derived as full-year (10-K) minus nine-month YTD (Q3 10-Q).

## By company
| Company | Category | Gap | Reason |
|---|---|---|---|
| HOOD | deposits | blank, all quarters | Bank-sweep deposits sit at partner banks, off Robinhood's balance sheet (explain in methodology) |
| HOOD | secured_debt | blank | No tag reported |
| HOOD | convertible_notes | 3 of 23 quarters | Tag `ConvertibleDebtNoncurrent` has values for only 3 quarter-ends |
| HOOD | other debt | 2 of 23 quarters | `LongTermDebtNoncurrent` has only 2025-12-31 and 2026-09-30; instrument unclear |
| HOOD | total_equity | latest 4 quarters need a different tag | `StockholdersEquity` stops after 2025-09-30; fallback tag includes non-controlling interest |
| SOFI | secured / convertible / unsecured split | blank | Only a total-debt tag exists |
| SOFI | deposits | 2021-03 to 2021-09 | Tag `Deposits` has no values before 2021-12-31 (reason not verified) |
| SOFI | buybacks | after 2023-12 | Tag has no values after the FY2023 10-K; can't tell zero from not-reported |
| AFRM | secured_debt (securitization) | 2025-06 to 2026-09 (6 quarters) | `SecuredDebt` stops after 2025-03-31 |
| AFRM | convertible_notes | 2021-09 | No value |
| AFRM | total debt | inconsistent definition | `LongTermDebt` equals the sum of parts at 2024-12 and 2025-03, but at 2024-06-30 it equals the line of credit alone. Use sum of parts, not `LongTermDebt` |
| COIN | convertible / senior notes split | blank | Only combined `LongTermDebt`; convertible tag has one value (2021-06-30) |
| COIN | total debt | 2021-03 to 2022-03 | `LongTermDebt` has no values |
| COIN | ShortTermBorrowings | not mapped | Unclear what it represents |
| UPST | all splits | blank | Only a total-debt tag exists |
| UPST | cash | two tags | `Cash` ends 2024-09; `CashAndCashEquivalentsAtCarryingValue` starts 2023-12 |
| XYZ | secured / other debt | blank in quarterly series | Jiho's decision. The warehouse tags were later verified against the 10-K balance sheet; the split is in the 10-K snapshot |
| XYZ | total debt | 2021-03 to 2023-09 | `LongTermDebt` has no values |
| PYPL | debt, current portion | most quarters | Current portion tags exist for only 2 to 3 quarters, so total debt is understated for most quarters |
| PYPL | deposits | blank | PayPal's funding isn't deposits; customer balances excluded |

## Still to decide when building
- **Duplicates:** the same period appears in several filings (original 10-K/10-Q plus later comparatives). Proposed rule: use the filing for that period itself (so the source link is the right filing), not later comparatives.

---
# Updates after Jiho's decisions (10-K snapshot work)

## Verified findings
- **Affirm tags vs. balance-sheet labels (checked against the FY2026 10-K, exact value matches):**
  `ConvertibleDebt` = "Convertible senior notes, net" (1,129,581 / 1,153,000 in $K, June 2026 / June 2025);
  `LineOfCredit` = "Funding debt" (3,333,248 / 1,622,808);
  `SecuredDebt` = "Notes issued by securitization trusts" (5,331,229 / 4,833,855).
- **Why Affirm's `SecuredDebt` stops after 2025-03-31 in the SEC API:** from the FY2025 10-K onward Affirm tags that line with a company-specific *member* (`afrm:NotesIssuedBySecuritizationTrustsMember` on `DebtInstrumentAxis`). It is a standard tag plus a custom dimension, and the `companyfacts` API leaves out dimensioned values. The securitization split for Jun 2025 to Sep 2026 therefore comes from the 10-K snapshot only.
- **Block warehouse tags verified (time series left blank per Jiho):** `SecuredDebtCurrent` = "Warehouse funding facilities, current"; `LongTermLineOfCredit` = "Warehouse funding facilities, non-current". Values match the FY2025 10-K balance sheet exactly (466,942 and 897,941 in $K). Available to map if Jiho wants it.

## Snapshot-specific gaps and calls
| Company | Item | Treatment |
|---|---|---|
| All | Customer-held funds | Excluded and listed in `data/snapshot_excluded.csv` (HOOD payables to users and securities loaned; COIN customer custodial fund liabilities and obligation to return collateral; PYPL funds payable to customers; XYZ customers payable; UPST payable to investors; AFRM payable to third-party loan owners) |
| HOOD | Debt | No debt line on the balance sheet. 10-K text says no borrowings outstanding under revolving credit facilities at 2025-12-31, recorded as a documented 0 |
| HOOD | Deposits | Blank. Sweep deposits sit at partner banks, off the balance sheet |
| HOOD | Equity | Total stockholders' equity of 9,151M includes 11M non-controlling interest |
| XYZ | Deposits | Blank. Cash flow statement shows "interest-bearing deposits" (net increase 55.5M) but no deposit balance appears as a balance-sheet line |
| XYZ | Equity | Total stockholders' equity includes noncontrolling interests of (34.4)M |
| AFRM | Funding debt | Mapped to secured_debt because the 10-K text describes it as SPV borrowings "secured by loan collateral", although the line label alone is vague. Easy to move to other_debt |
| AFRM | Fiscal year | FY ends June 30, 2026, six months later than the other six (Dec 31, 2025). Not like-for-like in the headline chart |
| SOFI | Revolving credit facility, Other financing, Residual interests classified as debt | other_debt (labels don't say secured or unsecured) |
| UPST | Risk retention financing facility | other_debt (label doesn't say secured or unsecured) |
| COIN | Short-term borrowings (452.1M) | other_debt. Text: borrowings in crypto assets and stablecoins for institutional financing; secured status not stated |
| COIN, XYZ, PYPL | "Senior Notes" / "notes" | Put in unsecured_notes_other_debt. The label says "senior notes", not "unsecured"; flagged for Jiho's review |
| PYPL | Paidy Credit Agreement (575M) | Figure comes from 10-K text ("approximately $575 million"), not a table. Included so debt ties to the balance sheet (9,412 + 575 = 9,987) |
| PYPL | Current portion of term debt (1,396M) | Sits inside "accrued expenses and other current liabilities". Included via the term-debt table total |

## Correction, December 5, 2026: Robinhood borrowing

Earlier versions showed Robinhood with zero debt in the 10-K snapshot. That was wrong. The 10-K's statement that there were
"no borrowings outstanding" refers to the revolving credit facilities. The Credit Card Funding Trust had an outstanding balance of
borrowing principal and interest of $602 million at December 31, 2025 ($131 million at December 31, 2024). It is now shown as
secured debt. The figure includes accrued interest; principal alone is not printed.

## Update, December 5, 2026: PayPal quarterly debt
The current part of PayPal's debt is now read from each 10-Q and 10-K (`scripts/paypal_debt.py`, output `data/paypal_current_debt.json`). This replaces the "total debt is understated for most quarters" gap above. Where there is no short-term debt line on the balance sheet, only the current portion of term debt is counted, so small other short-term borrowings may be missing. March and June 2021 show no current portion in the footnote.

## Risk views: known gaps
- Regulatory capital figures found only for SoFi, Robinhood and Coinbase.
- Upstart prints warehouse capacity but not the unused amount, so none is counted in liquidity.
- No unused credit line was found for Coinbase (search result, not a stated zero).
- Loan quality measures are defined differently by each company and are not comparable across companies. Coinbase records no allowance on its institutional loans.
- Whether debt that fell due during 2026 was repaid has not been checked for every company.

## Update, December 7, 2026: latest quarter (September 30, 2026)
- Maturity wall and liquidity now use each company's latest 10-Q (`data/risk_extract_q3.json`, made by `scripts/fetch_10q.py`, the agents' extraction and `scripts/curate_extract.py`). Debt is grouped as through 2027, 2028 to 2029, and 2030 and later, so coverage is cash plus unused unsecured credit over debt due through 2027.
- Coinbase's 10-Q has no year table. The year split is the 10-K schedule with the repaid 2026 notes removed; it adds to 6,002.46 against the 10-Q's "$6.0 billion".
- Coinbase and Upstart have nothing scheduled through 2027, so they have no coverage ratio.
- Still unconfirmed after the 10-Q: Affirm's 2026 convertible notes (due November 15, 2026, after the filing was signed), PayPal's October 1, 2026 notes, PayPal's yen note due June 9, 2026, and Block's 2026 warehouse amount.
- Debt sold after September 30, 2026 is in the deal log but not the maturity wall: Block $2,870 million (December 1, 2026), Robinhood $500 million (October 15, 2026), Upstart $200 million revolver.
- Robinhood's Credit Card Funding Trust: the 10-Q gives a 1,550 limit and 839 outstanding, but not the usable amount, so no Trust capacity is counted.
- Block and PayPal revolver sizes: PayPal's 5,000 is the 10-K figure (the 10-Q gives a combined 5,600 with the Paidy loan).

## Update, December 7, 2026: loan spreads
- Computed only for SoFi (both rates printed) and Affirm (calculated from printed dollars and printed average balances, with the quarter annualized by four).
- Upstart: not computed. Interest expense over average warehouse, risk retention and securitization debt gives 12.6%, against printed warehouse rates of about 5 to 6%, and the 10-Q reclassified convertible interest into the line without restating 2025.
- Robinhood: card yield is net of funding cost; margin loans have no printed funding rate.
- Block, PayPal, Coinbase: loan income is not separable from other revenue.

## Update, December 7, 2026: rate sensitivity and two companies not yet added
- Rate sensitivity covers only the funding costs that companies print: SoFi (four lines), Robinhood’s card trust (one year pair) and Affirm (calculated). Each row compares two periods, so it is a clue, not a measurement.
- Block, Coinbase and PayPal notes are fixed-rate, so no comparison is made; Upstart’s printed warehouse rates are not comparable year to year.
- Happen, Inc. (LendingClub until June 2026, ticker HAPN) and Dave (DAVE) were downloaded and their year-end funding checked against the balance sheet, but they are NOT on the site: they still need quarterly tag maps and written filing quotes. Work in progress is not published.

## Update, December 8, 2026: yearly funding mix
- The Funding mix chart is now yearly (fiscal year-ends from 2021), read from each year's own 10-K, so all seven companies use the same categories.
- Coinbase FY2021 is blank: that 10-K prints no per-note carrying amounts, only rounded principal and discounts.
- Robinhood has no debt line before 2024. Its 2024 figure (credit card trust borrowing) is principal plus interest from the contractual-obligations table, so approximate.
- PayPal: current term debt is not on the balance-sheet face, so its totals are not tied exactly. Paidy amounts are approximate, from filing text.
- Block: FY2021 and FY2022 include PPP loan facility advances in secured debt. FY2021 pieces exceed the printed long-term debt line by 0.455 ($M) because the 2022 convertible notes sit outside that line.
- Affirm and Robinhood print no debt total, so their pieces are the balance-sheet lines themselves.
- The quarterly debt, cash and buyback charts still use the SEC quarterly feed and keep its gaps.
