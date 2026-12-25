"""Read the tables in a 10-K and attach each number's official date + XBRL tag.

Why: a 10-K table is just text in columns, and columns are easy to misread
(some filings put the newest year first, some last; "-" cells shift things).
But every number in a modern 10-K is also wrapped in an "inline XBRL" tag that
says exactly which period it belongs to. We use those dates, not column positions.

parse_filing(path) -> list of tables; each table = {"idx": n, "rows": [row, ...]}
row = {"label": text as written in the filing, "facts": [fact, ...]}
fact = {"tag", "end", "start", "dims", "value_usd"}   ("dims" empty = whole company)
"""
import re
import warnings
from pathlib import Path

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)


def _clean(s):
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def _contexts(soup):
    ctx = {}
    for c in soup.find_all("xbrli:context"):
        inst = c.find("xbrli:instant")
        end = c.find("xbrli:enddate")
        start = c.find("xbrli:startdate")
        dims = tuple(
            sorted(
                (m.get("dimension", ""), _clean(m.get_text()))
                for m in c.find_all("xbrldi:explicitmember")
            )
        )
        ctx[c.get("id")] = dict(
            end=_clean((inst or end).get_text()) if (inst or end) else None,
            start=_clean(start.get_text()) if start else None,
            dims=dims,
        )
    return ctx


def _num(tag):
    """Convert an ix:nonFraction tag to a signed number in USD (None if not USD)."""
    unit = (tag.get("unitref") or "").upper()
    if "USD" not in unit:
        return None
    if "SHARE" in unit:                          # dollars per share is not a dollar amount
        return None
    txt = _clean(tag.get_text())
    if txt == "":                                # empty or nil fact: missing, never zero
        return None
    if txt in ("-", "—", "–"):                   # a dash is zero only when the tag's format says so
        if "zero" not in (tag.get("format") or "").lower():
            return None
        val = 0.0
    else:
        try:
            val = float(txt.replace(",", ""))
        except ValueError:
            return None
    val *= 10 ** int(tag.get("scale") or 0)
    return -val if tag.get("sign") == "-" else val


def parse_filing(path):
    soup = BeautifulSoup(Path(path).read_text(encoding="utf-8", errors="ignore"), "lxml")
    ctx = _contexts(soup)
    tables = []
    for i, tb in enumerate(soup.find_all("table")):
        rows = []
        for tr in tb.find_all("tr"):
            cells = tr.find_all(["td", "th"])
            if not cells:
                continue
            label = _clean(cells[0].get_text(" ", strip=True))
            facts = []
            for f in tr.find_all("ix:nonfraction"):
                v = _num(f)
                c = ctx.get(f.get("contextref"))
                if v is None or not c:
                    continue
                facts.append(dict(tag=f.get("name"), end=c["end"], start=c["start"], dims=c["dims"], value_usd=v))
            if label or facts:
                rows.append(dict(label=label, facts=facts))
        if rows:
            tables.append(dict(idx=i, rows=rows))
    return tables


def find_rows(tables, label_regex, table_idx=None):
    """All rows whose label matches (case-insensitive), optionally in one table."""
    rx = re.compile(label_regex, re.I)
    out = []
    for t in tables:
        if table_idx is not None and t["idx"] != table_idx:
            continue
        for r in t["rows"]:
            if rx.search(r["label"]):
                out.append((t["idx"], r))
    return out
