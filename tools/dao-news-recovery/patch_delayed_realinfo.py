#!/usr/bin/env python3
"""Build a candidate for the deployed DAO collector without copying its settings."""

import argparse
import ast
from pathlib import Path

from patch_collector import replace_once


COLLECTOR_ANCHOR = 'def fetch_realinfo_items() -> list:\n'
ARCHIVE = '''_archived_delayed_realinfo = {}


def _archive_delayed_realinfo(items: list, now: float) -> None:
    """Store recent, late arrivals without marking them sent or notifying groups."""
    from dao_event_store import record_event

    for item in reversed(items):
        timestamp = _realinfo_timestamp(item)
        source_id = str(item.get("id") or "").strip()
        title = str(item.get("name") or "").strip()
        if not (source_id and title and timestamp and 0 <= now - timestamp <= 48 * 3600):
            continue
        if source_id in _archived_delayed_realinfo:
            continue
        source_time = str(item.get("createtime_text") or "").strip()
        if not source_time:
            source_time = datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
        try:
            event_id = record_event("realinfo", source_id=source_id, title=title, content=title,
                                    source_time=source_time, raw=item)
            if event_id is not None:
                _archived_delayed_realinfo[source_id] = None
                if len(_archived_delayed_realinfo) > 512:
                    del _archived_delayed_realinfo[next(iter(_archived_delayed_realinfo))]
        except Exception as exc:
            print(f"延迟快讯入库失败 id={source_id}: {type(exc).__name__}")


'''

OLD_FILTER = '''        # Preserve upstream timestamps; stale data must reach the freshness guard.
        today = datetime.now().strftime("%Y-%m-%d")
        if REALINFO_REQUIRE_TODAY:
            today_items = [
                item for item in items
                if str(item.get("createtime_text") or item.get("_group_date") or "").startswith(today)
            ]
            if today_items:
                items = today_items
            else:
                latest_date = max(str(item.get("createtime_text") or item.get("_group_date") or "")[:10] for item in items)
                print(f"快讯 API 当前无今日数据（最新日期 {latest_date}），跳过以避免推送旧快讯")
                # 富投 token 失效不返 401，而是 code=200 悄悄降级只回昨天数据；「无今日数据」即此特征
                # → 主动账密登录刷新 token（refresh_api_token 自带 5min 冷却，不会刷爆）。
                refresh_api_token(f"快讯无今日数据(最新{latest_date})，疑似token静默失效")
                return []

        if REALINFO_MAX_AGE_SECONDS > 0:
            now = time.time()
            fresh_items = []
            for item in items:
                ts = _realinfo_timestamp(item)
                if ts <= 0 or now - ts <= REALINFO_MAX_AGE_SECONDS:
                    fresh_items.append(item)
                elif PUSH_DEBUG:
                    print(f"[调试] 跳过过旧快讯 id={item.get('id')} age={int(now - ts)}s")
            items = fresh_items
        items.sort(key=lambda item: (_realinfo_timestamp(item), int(item.get("id") or 0)), reverse=True)
        return items
'''

NEW_FILTER = '''        now = time.time()
        today = datetime.now().strftime("%Y-%m-%d")
        items.sort(key=_realinfo_timestamp, reverse=True)
        fresh_items, delayed_items = [], []
        for item in items:
            timestamp = _realinfo_timestamp(item)
            if not timestamp or timestamp > now + 300:
                continue
            age = now - timestamp
            is_today = datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d") == today
            if ((REALINFO_REQUIRE_TODAY and not is_today)
                    or (REALINFO_MAX_AGE_SECONDS > 0 and age > REALINFO_MAX_AGE_SECONDS)):
                delayed_items.append(item)
            else:
                fresh_items.append(item)
        if delayed_items:
            _archive_delayed_realinfo(delayed_items, now)
        if not fresh_items and delayed_items:
            latest = datetime.fromtimestamp(_realinfo_timestamp(delayed_items[0])).isoformat(sep=" ")
            print(f"快讯 API 暂无可实时推送的数据；最新发布时间 {latest}，延迟条目仅入库")
        return fresh_items
'''


def make_candidate(source):
    source = replace_once(source, COLLECTOR_ANCHOR, ARCHIVE + COLLECTOR_ANCHOR)
    source = replace_once(source, OLD_FILTER, NEW_FILTER)
    ast.parse(source)
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("candidate must use a separate path")
    candidate = make_candidate(args.source.read_text(encoding="utf-8"))
    args.output.write_text(candidate, encoding="utf-8")


if __name__ == "__main__":
    main()
