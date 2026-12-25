"""Plain-English interpretation cards. The wording is written here; every number is computed from the
snapshot and the yearly KPIs, with the arithmetic shown, so the text cannot drift from the charts."""

NAMES = {"HOOD": "Robinhood", "SOFI": "SoFi", "AFRM": "Affirm", "COIN": "Coinbase", "UPST": "Upstart", "XYZ": "Block", "PYPL": "PayPal"}


UPST_PIECE = {"convertible_notes": "convertible notes", "secured_debt": "secured (warehouse) debt", "securitization": "securitization debt",
              "unsecured_notes_other_debt": "senior notes", "other_debt": "other debt", "deposits": "deposits", "total_equity": "equity"}


def long_date(iso):
    import datetime
    d = datetime.date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def money(x, d=2):                         # USD millions, negatives in parentheses
    a = f"{abs(x) / 1e6:,.{d}f}"
    return f"({a})" if x < 0 else a


def pct(x, d=1):
    return f"({abs(x):.{d}f}%)" if x < 0 else f"{x:.{d}f}%"


def signed(x, d=1):
    return f"+{x:.{d}f}%" if x >= 0 else f"−{abs(x):.{d}f}%"


def names(tks):
    n = [NAMES[t] for t in tks]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1]


def latest(rows, key=None):
    for r in reversed(rows):
        if r["net_income"] is not None and (key is None or r.get(key) is not None):
            return r
    return None


def make_plain(summary, kpis):
    snap = {t: summary[t]["snapshot"]["chart"] for t in kpis}
    eq = {t: snap[t]["mix_pct"].get("total_equity", 0.0) for t in kpis}
    cards = []

    # 1. how much of the funding is the owners' own money
    half = sorted([t for t in kpis if eq[t] >= 50], key=lambda t: -eq[t])
    rest = sorted([t for t in kpis if eq[t] < 50], key=lambda t: -eq[t])
    hood, upst = snap["HOOD"], snap["UPST"]
    cards.append(dict(
        h="Most of these companies run mainly on their owners’ money.",
        big=f"{len(half)} of 7",
        text=[f"Think of buying a house. Equity is your down payment, and everything else (loans, or in a bank’s case customers’ deposits) is the mortgage. "
              f"{len(half)} of the 7 put in more than half themselves: {names(half)}.",
              f"The other {len(rest)} lean on other people’s money. {names(rest)} each have less than half in equity. "
              f"SoFi is a bank, so {summary['SOFI']['snapshot']['chart']['mix_pct']['deposits']:.1f}% of its funding is customer deposits. "
              f"Upstart’s largest piece is {UPST_PIECE[max(upst['mix_pct'], key=upst['mix_pct'].get)]} ({max(upst['mix_pct'].values()):.1f}%)."],
        math=f"Equity share = equity ÷ (deposits + debt + equity), latest 10-K. Robinhood: {money(hood['values_usd']['total_equity'])} ÷ {money(hood['total_funding_usd'])} = {eq['HOOD']:.1f}%. "
             f"Upstart: {money(upst['values_usd']['total_equity'])} ÷ {money(upst['total_funding_usd'])} = {eq['UPST']:.1f}%. ($M)"))

    # 2. profits: what makes low debt possible
    lat = {t: latest(kpis[t]) for t in kpis}
    roe = {t: lat[t]["roe_pct"] for t in kpis if lat[t]["roe_pct"] is not None}
    order = sorted(roe, key=lambda t: -roe[t])
    fy22 = {t: next((r for r in kpis[t] if r["fy"] == 2022), None) for t in kpis}
    prof22 = [t for t in kpis if fy22[t] and fy22[t]["net_income"] is not None and fy22[t]["net_income"] > 0]
    prof_now = [t for t in kpis if lat[t]["net_income"] > 0]
    top = order[0]
    # the company with the highest ROE among those not on a June fiscal year, for a like-for-like headline example
    ex = next((t for t in order if t != "AFRM"), order[0])
    afrm = lat["AFRM"]
    # the pre-tax income and the tax-benefit quote below are typed from Affirm's FY2026 10-K
    assert afrm["fiscal_year_end"] == "2026-06-30", "Affirm text in plain.py is typed for fiscal 2026: update it for the new 10-K"
    cards.append(dict(
        h="Profits are new for most of them, and that is what makes low debt possible.",
        big=f"{len(prof_now)} of 7 vs {len(prof22)} of 7",
        text=[f"In their latest full year, {len(prof_now)} of 7 made a profit. In fiscal 2022 only {len(prof22)} did ({names(prof22) if prof22 else 'none'}). "
              f"A company that loses money has to raise cash from somewhere: selling shares, borrowing, or taking deposits. A company that earns more than it spends can fund growth itself.",
              f"Return on equity (ROE) says how much profit each $100 of owners’ money produced in a year. "
              + " ".join(f"{NAMES[t]} {pct(roe[t])}," for t in order[:-1]) + f" and {NAMES[order[-1]]} {pct(roe[order[-1]])}. "
              f"Affirm’s {pct(roe['AFRM'])} for the year ended {long_date(afrm['fiscal_year_end'])} is mostly a one-time accounting item: its 10-K says it released a tax valuation allowance, "
              f"“resulting in a non-cash income tax benefit of approximately $1.5 billion.” Pre-tax income was 492.73 ($M), which is {pct(100 * 492.727e6 / afrm['equity'])} of year-end equity."],
        math=f"ROE = net income ÷ year-end equity. {NAMES[ex]} {lat[ex]['fiscal_year_end'][:4]}: {money(lat[ex]['net_income'])} ÷ {money(lat[ex]['equity'])} = {lat[ex]['roe_pct']:.1f}%. ($M)"))

    # 3. share count
    idx = {t: lat[t]["share_index"] for t in kpis if lat[t]["share_index"] is not None}
    chg = {t: idx[t] - 100.0 for t in idx}
    shrink = [t for t in sorted(chg, key=lambda t: chg[t]) if chg[t] < 0]
    grew = sorted([t for t in chg if chg[t] >= 0], key=lambda t: chg[t])
    big = max(chg, key=lambda t: chg[t])
    sofi_row = lat["SOFI"]
    base_sofi = next(r for r in kpis["SOFI"] if r["fy"] == 2022)
    cards.append(dict(
        h=f"Only {names(shrink)} {'is' if len(shrink) == 1 else 'are'} shrinking the share count. The rest are issuing more.",
        big=f"{signed(chg[shrink[0]]) if shrink else '0.0%'} vs {signed(chg[big])}",
        text=[f"Every share is a slice of the company. When a company creates new shares, to raise money or to pay employees, each existing slice gets smaller. That is dilution. "
              f"Buybacks do the opposite: they retire shares.",
              "Change in average share count since fiscal 2022: " + ", ".join(f"{NAMES[t]} {signed(chg[t])}" for t in sorted(chg, key=lambda t: chg[t])) + ".",
              "These counts also move when a company buys another company with stock (Block’s Afterpay deal closed in early 2022), so the number is a signal, not a precise measure of fundraising."],
        math=f"Index = average basic shares ÷ fiscal 2022 average basic shares × 100. SoFi {sofi_row['fiscal_year_end'][:4]}: {sofi_row['shares_basic'] / 1e6:,.1f}M ÷ {base_sofi['shares_basic'] / 1e6:,.1f}M × 100 = {sofi_row['share_index']:.1f}, so {signed(chg['SOFI'])}."))

    # 4. cash returned
    bb = {}
    for t in kpis:
        r = latest(kpis[t], "buyback_pct_cfo")
        if r:
            bb[t] = r
    order_bb = sorted(bb, key=lambda t: -bb[t]["buyback_pct_cfo"])
    none_bb = [t for t in kpis if t not in bb]
    pp = bb[order_bb[0]]
    cards.append(dict(
        h="Mature, steady earners send most of their cash back. Growth-stage firms keep it.",
        big=f"{pct(pp['buyback_pct_cfo'])}",
        text=[f"A buyback is a company using its cash to buy its own shares from investors. Comparing it to the cash the business generates from operations shows how much of that cash goes back out. "
              + ", ".join(f"{NAMES[t]} {pct(bb[t]['buyback_pct_cfo'])} (FY{bb[t]['fiscal_year_end'][:4]})" for t in order_bb) + ".",
              f"{names(none_bb)} {'has' if len(none_bb) == 1 else 'have'} no usable figure. For lenders, operating cash flow includes the loans they make, so it is often negative, and a ratio would mean nothing. "
              f"A figure of 0.0% means the filing reported zero buybacks that year. At payments and crypto firms, operating cash flow can also swing with customer funds, so treat these ratios as rough."],
        math=f"Buybacks ÷ operating cash flow. {NAMES[order_bb[0]]} FY{pp['fiscal_year_end'][:4]}: {money(pp['buybacks'])} ÷ {money(pp['operating_cash_flow'])} = {pp['buyback_pct_cfo']:.1f}%. ($M)"))

    return dict(
        cards=cards,
        synthesis=[
            "Put the three views together and the companies fall into rough groups. This is my interpretation of the pattern, not something the filings say.",
            "A bank (SoFi) funds loans with deposits, which are cheap but regulated, and has been growing its share count while it scales. "
            "Lenders that borrow against their loans (Affirm, Upstart) use debt that is tied to loan pools, and they also issue shares. "
            "The cash-generating platforms (PayPal, Block, Coinbase, Robinhood) rely mostly on equity, and the ones with the steadiest profits (PayPal first) are the ones sending cash back. "
            "In every group, the funding mix follows what the business does and how reliably it earns."],
        glossary=[
            dict(term="Equity", text="The owners’ stake: money shareholders put in plus profits the company kept. It never has to be paid back."),
            dict(term="Debt", text="Borrowed money that must be repaid with interest by a set date."),
            dict(term="Deposits", text="Money customers keep at a bank. The bank can lend it out but customers can withdraw it, so it is regulated."),
            dict(term="Warehouse line / securitization", text="Borrowing backed by a pool of loans. The debt shrinks as the loans are repaid."),
            dict(term="Convertible note", text="A loan that can later turn into shares. It usually carries a low interest rate in exchange for that possibility."),
            dict(term="Buyback", text="A company buying its own shares from investors, which shrinks the share count."),
            dict(term="Dilution", text="Each share becoming a smaller slice of the company because more shares were created."),
            dict(term="Return on equity (ROE)", text="Yearly profit divided by owners’ money. Higher means more profit per dollar invested."),
            dict(term="Net margin", text="Profit as a share of revenue: the cents kept from each dollar of sales."),
            dict(term="Operating cash flow", text="Cash the business generates from its day-to-day operations, before investing and financing."),
        ])
