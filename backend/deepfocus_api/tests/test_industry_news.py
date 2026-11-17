import asyncio
from datetime import datetime

import pytest

from deepfocus_api import industry_news


NOW = datetime(2026, 11, 17, 16, tzinfo=industry_news.BEIJING)


def _article(title, identifier=1, *, stamp="2026-11-17 15:00:00", url=None):
    return {"title": title, "date": stamp, "source_name": "财经媒体",
            "url": url or f"http://finance.eastmoney.com/a/2026111739328360{identifier:02}.html"}


@pytest.mark.parametrize("symbol,title,noise", [
    ("600519", "酒业观察：白酒行业企稳提质", "盘面回顾：白酒行业ETF上涨"),
    ("300750", "整车下场参与电池研发推动产业体系重构", "宁德时代公布动力电池回收计划"),
    ("002594", "四川：1—10月新能源汽车产量增长", "比亚迪发布新能源汽车销量公告"),
])
def test_public_events_require_industry_headline_safe_original_and_publication_time(symbol, title, noise):
    articles = [
        _article(noise), _article(title, 2), _article(title, 3, stamp="2026-11-17 16:01:00"),
        _article(title, 4, stamp="2026-11-16 15:00:00"), _article(title, 5, stamp="2026-11-17"),
        _article(title, 6, url="https://finance.eastmoney.com.example.org/a/202611173932836062.html"),
        _article(title, 7, url="https://finance.eastmoney.com/api/202611173932836062.html"),
    ]
    rows = industry_news._public_events(symbol, articles, now=NOW, days=1)
    assert [row["title"] for row in rows] == [title]
    source = rows[0]["sources"][0]
    assert rows[0]["scope"] == "related"
    assert source["url"] == articles[1]["url"].replace("http:", "https:")
    assert source["published_at"] == "2026-11-17T07:00:00+00:00"


def test_original_is_attached_only_to_same_industry_headline_and_day(monkeypatch):
    class FrozenClock(datetime):
        @classmethod
        def now(cls, _tz):
            return NOW

    matched = "白酒行业批价跟踪：核心渠道动销变化"
    old = "白酒行业渠道库存更新"
    company = "白酒行业发布消费指引及运营数据"
    new = "仁怀加快建设世界酱香白酒核心产区"

    async def source(_keyword):
        return [_article(t, i) for i, t in enumerate((matched, old, company, new))]

    monkeypatch.setattr(industry_news, "datetime", FrozenClock)
    monkeypatch.setattr(industry_news, "_articles", source)
    rows = [{"id": str(i), "scope": scope, "title": title, "last_seen": day, "sources": []}
            for i, (title, scope, day) in enumerate([
                (matched, "related", "2026-11-17T06:50:00+00:00"),
                (old, "related", "2026-11-16T08:00:00+00:00"),
                (company, "company", "2026-11-17T06:00:00+00:00"),
            ])]
    merged = asyncio.run(industry_news.add_public_industry_events("600519", rows, days=7, limit=10))
    by_title = {row["title"]: row for row in merged}
    assert len(merged) == 4
    assert by_title[matched]["id"] == rows[0]["id"] and by_title[matched]["sources"]
    assert not by_title[old]["sources"]
    assert by_title[company] == rows[2]
    assert by_title[new]["scope"] == "related" and by_title[new]["sources"]
    assert all(row["sources"] == [] for row in rows)


def test_refresh_is_shared_and_keeps_last_good_rows_on_failure(monkeypatch):
    calls = 0
    expected = [_article("酒业观察：白酒行业企稳提质")]

    async def source(_keyword, _limit):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0)
        if calls == 1:
            return expected
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(industry_news, "search_public_news", source)
    monkeypatch.setattr(industry_news, "_recent", {})
    monkeypatch.setattr(industry_news, "_refreshes", {})

    async def checks():
        first, second = await asyncio.gather(*(industry_news._articles("白酒行业") for _ in range(2)))
        assert first == second == expected and calls == 1
        industry_news._recent["白酒行业"] = (0, expected)
        assert await industry_news._articles("白酒行业") == expected
        assert await industry_news._articles("白酒行业") == expected

    asyncio.run(checks())
    assert calls == 2
