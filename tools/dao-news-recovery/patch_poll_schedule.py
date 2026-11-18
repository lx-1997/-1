"""Build collector candidates with separate news and article poll schedules."""

import argparse
import ast
from pathlib import Path

from patch_collector import replace_once


NEWS_CLOCK = '''def _news_poll_interval(now: Optional[float] = None) -> float:
    """快讯轮询按北京时间分时：08:00-24:00 每分钟，其余每 10 分钟。"""
    current = time.localtime(now)
    return 60.0 if 8 <= current.tm_hour < 24 else 600.0


'''


def collector_candidate(source):
    source = replace_once(source, 'FUTOU_ARTICLE_DAY_INTERVAL", "60"', 'FUTOU_ARTICLE_DAY_INTERVAL", "300"')
    source = replace_once(source, 'FUTOU_ARTICLE_NIGHT_INTERVAL", "180"', 'FUTOU_ARTICLE_NIGHT_INTERVAL", "600"')
    source = replace_once(source, 'def _article_poll_interval(', NEWS_CLOCK + 'def _article_poll_interval(')
    source = replace_once(source, '文章轮询按北京时间分时：08:00-24:00 每分钟，其余时段每 3 分钟。',
                          '文章轮询按北京时间分时：08:00-24:00 每 5 分钟，其余时段每 10 分钟。')
    old = '_next_interval(NEWS_INTERVAL)'
    if source.count(old) != 2:
        raise ValueError('Expected two news scheduling calls')
    source = source.replace(old, '_news_poll_interval()')
    source = replace_once(source,
        'next_news_interval = _news_poll_interval()      # 每轮独立随机间隔（降频降调）',
        'next_news_interval = _news_poll_interval()')
    source = replace_once(source,
        '    print(f"脚本开始运行（仅快讯），基准间隔 {NEWS_INTERVAL} 秒/次（每轮随机 1.0~1.4 倍；非交易时段放缓至 "\n'
        '          f"{_NEWS_OFFHOURS_MIN // 60}~{_NEWS_OFFHOURS_MAX // 60} 分钟）")',
        '    print("脚本开始运行（仅快讯），08:00-24:00 每 60 秒，其余时段每 600 秒")')
    ast.parse(source)
    return source


def article_candidate(source):
    source = replace_once(source,
        '文章 08:00-24:00 每分钟、其余每 3 分钟，',
        '文章 08:00-24:00 每 {X.ARTICLE_DAY_INTERVAL // 60} 分钟、其余每 {X.ARTICLE_NIGHT_INTERVAL // 60} 分钟，')
    ast.parse(source)
    return source


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--article-runner', action='store_true')
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error('Use a separate candidate output')
    transform = article_candidate if args.article_runner else collector_candidate
    args.output.write_text(transform(args.source.read_text()), encoding='utf-8')
