"""Public industry originals for the watchlist pilot."""

import asyncio
import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .stock_news import search_public_news

BEIJING = ZoneInfo("Asia/Shanghai")
MAX_PUBLIC_EVENTS = 4
_SECTORS = {
    "600519": ("白酒行业", r"白酒|酱香酒|酒业", r"行业|产业|产区|批价|动销|渠道|价盘|名酒"),
    "300750": ("动力电池", r"动力(?:锂|蓄)?电池|锂电(?:池|产业链)|锂离子电池|储能电池|电池研发|磷酸铁锂",
               r"行业|产业|产量|装机|出货|回收|价格|需求|供需|整车"),
    "002594": ("新能源汽车", r"新能源汽车|新能源车|电动汽车|新能源乘用车|纯电动车|车市|整车",
               r"行业|产业|产量|产销|销量|渗透率|出口|回收|政策|研发"),
}
_ISSUER_MARKERS = {"600519": r"贵州茅台|i茅台", "300750": r"宁德时代|\bCATL\b", "002594": r"比亚迪|\bBYD\b|王传福"}
_NOISE = re.compile(r"ETF|基金|解盘|收评|盘面|涨停|涨超|连板|资金流|机构调研|调研快报|推广|直播|是公司|为公司|我司|互动平台|董秘", re.I)
_ARTICLE = re.compile(r"https?://(?:finance|stock|futures)\.eastmoney\.com/a/(\d{16,20})\.html\Z")
_recent: dict[str, tuple[float, list[dict]]] = {}
_refreshes: dict[str, asyncio.Task] = {}


async def _refresh(keyword: str) -> list[dict]:
    try:
        rows = await asyncio.wait_for(search_public_news(keyword, 30), timeout=3.0)
    except (RuntimeError, TimeoutError, asyncio.TimeoutError):
        _, rows = _recent.get(keyword, (0, []))
        ttl = 45
    else:
        ttl = 300
    _recent[keyword] = (time.monotonic() + ttl, rows)
    return rows


async def _articles(keyword: str) -> list[dict]:
    expires, cached = _recent.get(keyword, (0, []))
    if time.monotonic() < expires:
        return cached
    task = _refreshes.get(keyword)
    if task is None:
        task = asyncio.create_task(_refresh(keyword))
        _refreshes[keyword] = task
        task.add_done_callback(lambda _: _refreshes.pop(keyword, None))
    return await asyncio.shield(task)


def _title_key(title: str) -> str:
    return re.sub(r"[\W_]+", "", title.casefold())


def _public_events(symbol: str, articles: list[dict], *, now: datetime, days: int) -> list[dict]:
    _, subject, event = _SECTORS[symbol]
    today = now.astimezone(BEIJING).date()
    cutoff = today - timedelta(days=min(days, 7) - 1)
    rows = []
    for item in articles:
        title = (item.get("title") or "").strip()
        source = (item.get("source_name") or "").strip()
        url = item.get("url") or ""
        link = _ARTICLE.fullmatch(url)
        stamp = str(item.get("date") or "")
        if not (link and title and source and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", stamp)):
            continue
        if (_NOISE.search(title) or re.search(_ISSUER_MARKERS[symbol], title, re.I)
                or not re.search(subject, title) or not re.search(event, title)):
            continue
        try:
            published = datetime.fromisoformat(stamp).replace(tzinfo=BEIJING)
        except ValueError:
            continue
        if published > now or published.date() < cutoff:
            continue
        published_at = published.astimezone(timezone.utc).isoformat()
        rows.append({
            "id": f"industry-news:{link[1]}", "scope": "related", "title": title,
            "last_seen": published_at, "source_type": "公开行业报道",
            "sources": [{"name": f"{source}（东方财富转载）" if not source.startswith("东方财富") else source,
                         "url": "https://" + url.split("://", 1)[1], "published_at": published_at}],
        })
    distinct = []
    ids = set()
    for row in sorted(rows, key=lambda row: row["last_seen"], reverse=True):
        key = _title_key(row["title"])
        day = _beijing_day(row["last_seen"])
        if row["id"] in ids or any(day == other_day and min(len(key), len(other)) >= 12 and (key in other or other in key)
               for _, other, other_day in distinct):
            continue
        distinct.append((row, key, day))
        ids.add(row["id"])
    return [row for row, _, _ in distinct]


async def add_public_industry_events(symbol: str, timeline: list[dict], *, days: int, limit: int) -> list[dict]:
    sector = _SECTORS.get(symbol)
    if sector is None:
        return timeline
    articles = await _articles(sector[0])
    public = _public_events(symbol, articles, now=datetime.now(BEIJING), days=days)
    if not public:
        return timeline
    rows = list(timeline)
    by_title = {_title_key(row["title"]): row for row in rows}
    urls = {source["url"] for row in rows for source in row["sources"]}
    additions = 0
    for article in public:
        source = article["sources"][0]
        if source["url"] in urls:
            continue
        key = _title_key(article["title"])
        existing = by_title.get(key)
        if existing:
            if (existing["scope"] == "related" and not existing["sources"]
                    and _beijing_day(existing["last_seen"]) == _beijing_day(article["last_seen"])):
                replacement = {**existing, "sources": [source]}
                rows[rows.index(existing)] = replacement
                by_title[key] = replacement
        elif additions < MAX_PUBLIC_EVENTS:
            rows.append(article)
            by_title[key] = article
            additions += 1
        urls.add(source["url"])
    return sorted(rows, key=lambda row: row["last_seen"], reverse=True)[:limit]


def _beijing_day(value: str):
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    return stamp.astimezone(BEIJING).date() if stamp.tzinfo else stamp.date()
