"""A-share disclosures and directly related public reporting for the watchlist."""

import asyncio
import re
import time
from collections import OrderedDict
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from .eastmoney_announcements import fetch_stock_announcements
from .stock_name_index import name_of_code
from .stock_news import fetch_stock_news

BEIJING = ZoneInfo("Asia/Shanghai")
MAX_SYMBOLS = 16
_CODE = re.compile(r"(?:[03689]\d{5}|4\d{5})\Z")
_ROUNDUP = re.compile(r"榜单|获机构调研[（(]|等[0-9一二三四五六七八九十]+股|主力资金净流入|盘后交易")
_cache = OrderedDict()
_inflight = {}
_slots = asyncio.Semaphore(4)


def is_supported_symbol(symbol: str) -> bool:
    return bool(_CODE.fullmatch(symbol))


def beijing_today() -> date:
    return datetime.now(BEIJING).date()


def _safe_url(value) -> str:
    try:
        parts = urlsplit(str(value or ""))
        host = parts.hostname or ""
        if parts.username or parts.password or parts.port or parts.scheme not in {"http", "https"}:
            return ""
        if not (host.endswith(".eastmoney.com") or host in {"static.cninfo.com.cn", "pdf.dfcfw.com"}):
            return ""
        if not parts.path.endswith((".html", ".pdf")):
            return ""
        return urlunsplit(("https", host, parts.path, "", ""))
    except ValueError:
        return ""


def _event_item(row, *, kind: str, today: date):
    if not isinstance(row, dict):
        return None
    title = str(row.get("title") or "").strip()[:180]
    raw_date = str(row.get("date") or "").strip()
    link = _safe_url(row.get("url"))
    try:
        event_day = date.fromisoformat(raw_date[:10])
    except ValueError:
        return None
    if not title or not link or not today - timedelta(days=6) <= event_day <= today:
        return None
    clock = raw_date[11:16] if re.fullmatch(r"\d{2}:\d{2}", raw_date[11:16]) else ""
    return {
        "title": title, "date": event_day.isoformat(), "time": clock, "kind": kind,
        "source": "东方财富公告" if kind == "disclosure" else str(row.get("source_name") or "东方财富资讯")[:40],
        "url": link,
    }


def summarize_changes(symbol: str, today: date, disclosures, news) -> dict:
    name = name_of_code(symbol) or symbol
    # An upstream code search may also return articles where the name appears only
    # in a long list. Require the named company in the headline for media reports.
    names = {name} if name != symbol and len(name) >= 2 else set()
    if name == "贵州茅台":
        names.add("茅台")
    reports = [
        row for row in (news if isinstance(news, list) else [])
        if isinstance(row, dict) and any(alias in str(row.get("title") or "") for alias in names)
        and not _ROUNDUP.search(str(row.get("title") or ""))
    ]
    announcement_rows = disclosures.get("items") if isinstance(disclosures, dict) else None
    rows = []
    for kind, group in (("disclosure", announcement_rows or []), ("report", reports)):
        rows.extend(item for row in group if (item := _event_item(row, kind=kind, today=today)))
    rows.sort(key=lambda row: (row["date"], row["kind"] == "disclosure", row["time"]), reverse=True)
    seen_titles, seen_urls, items = set(), set(), []
    for row in rows:
        title_key = re.sub(r"[\W_]+", "", row["title"].casefold())
        if title_key in seen_titles or row["url"] in seen_urls:
            continue
        items.append(row)
        seen_titles.add(title_key)
        seen_urls.add(row["url"])
        if len(items) == 3:
            break
    coverage = {"disclosures": isinstance(announcement_rows, list), "reports": isinstance(news, list)}
    return {"symbol": symbol, "date": today.isoformat(), "coverage": coverage, "items": items}


async def _load(symbol: str, today: date):
    try:
        async with asyncio.timeout(5):
            async with _slots:
                disclosures, news = await asyncio.gather(
                    asyncio.wait_for(fetch_stock_announcements(symbol, days=7, limit=12), 3),
                    asyncio.wait_for(fetch_stock_news(symbol, "CN", limit=20, strict=True), 3),
                    return_exceptions=True,
                )
    except TimeoutError:
        disclosures, news = None, None
    result = summarize_changes(symbol, today, disclosures, news)
    ttl = 180 if all(result["coverage"].values()) else 45
    _cache[symbol] = (time.monotonic() + ttl, result)
    _cache.move_to_end(symbol)
    if len(_cache) > 512:
        _cache.popitem(last=False)
    return result


async def stock_changes(symbol: str, today: date):
    cached = _cache.get(symbol)
    if cached and cached[0] > time.monotonic() and cached[1]["date"] == today.isoformat():
        _cache.move_to_end(symbol)
        return cached[1]
    key = (symbol, today)
    task = _inflight.get(key)
    if task is None:
        if len(_inflight) >= 24:
            return summarize_changes(symbol, today, None, None)
        task = asyncio.create_task(_load(symbol, today))
        _inflight[key] = task
        task.add_done_callback(lambda _: _inflight.pop(key, None))
    return await asyncio.shield(task)
