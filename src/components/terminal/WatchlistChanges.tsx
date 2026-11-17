import React, { useEffect, useState } from 'react';
import { apiGet } from '../../services/apiClient';
import { visiblePoll } from '../../utils/visiblePoll';
import './watchlist-changes.css';

const MAX_SYMBOLS = 16;
const PREVIEW_ROWS = 6;

interface StockChange {
  title: string;
  date: string;
  time: string;
  source: string;
  url: string;
}

interface StockChangeRow {
  symbol: string;
  date: string;
  coverage: { disclosures: boolean; reports: boolean };
  items: StockChange[];
}

export default function WatchlistChanges({
  symbols, nameOf,
}: {
  symbols: string[];
  nameOf: (symbol: string) => string;
}) {
  const eligible = symbols.filter(symbol => /^(?:[03689]\d{5}|4\d{5})$/.test(symbol));
  const key = eligible.slice(0, MAX_SYMBOLS).join(',');
  const [snapshot, setSnapshot] = useState<{ key: string; date: string; items: StockChangeRow[] } | null>(null);
  const [failedKey, setFailedKey] = useState('');
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    if (!key) return;
    const controller = new AbortController();
    let loading = false;
    const load = async () => {
      if (loading) return;
      loading = true;
      try {
        const data = await apiGet<{ date: string; results: StockChangeRow[] }>('/api/stock/changes', {
          params: { symbols: key }, signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        setSnapshot({ key, date: data.date, items: data.results });
        setFailedKey('');
      } catch {
        if (!controller.signal.aborted) setFailedKey(key);
      } finally {
        loading = false;
      }
    };
    void load();
    const timer = visiblePoll(load, 180_000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [key]);

  if (!key) return null;
  const data = snapshot?.key === key ? snapshot : null;
  const failed = failedKey === key;
  const rows = data?.items ?? [];
  return (
    <section className="bbt-watch-changes" aria-label="自选今日变化">
      <header>
        <h2>自选今日变化</h2>
        {data && <span>{data.date} · A 股</span>}
      </header>
      {!data && <p role="status">{failed ? '事件来源暂不可用' : '正在查询公司公告和相关新闻…'}</p>}
      {data && failed && <p role="status">刷新失败，以下为上次查询</p>}
      {rows.length > 0 && (
        <ul>
          {rows.slice(0, expanded ? MAX_SYMBOLS : PREVIEW_ROWS).map(row => {
            const item = row.items[0];
            const hasCoverage = row.coverage.disclosures || row.coverage.reports;
            const label = item
              ? (item.date === row.date ? (item.time || '今日') : `最近 ${item.date.slice(5)}`)
              : hasCoverage ? '未查到近 7 天公司事件' : '来源暂不可用';
            return (
              <li key={row.symbol}>
                <a className="bbt-watch-change-stock" href={`/stock/${row.symbol}#today-changes`}>{nameOf(row.symbol)}</a>
                <span className="bbt-watch-change-event">
                  <small>{label}</small>
                  {item && <a href={item.url} target="_blank" rel="noopener noreferrer" title={`${item.title} · ${item.source}`}>{item.title}</a>}
                  {hasCoverage && (!row.coverage.disclosures || !row.coverage.reports) && (
                    <small>{row.coverage.reports ? '公告来源暂不可用' : '新闻来源暂不可用'}</small>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {rows.length > PREVIEW_ROWS && (
        <button type="button" className="bbt-watch-change-more" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          {expanded ? '收起' : `查看全部 ${rows.length} 只`}
        </button>
      )}
      {eligible.length > MAX_SYMBOLS && <p>展示自选里的前 {MAX_SYMBOLS} 只 A 股。</p>}
    </section>
  );
}
