import React, { useEffect, useState } from 'react';
import { apiGet } from '../../services/apiClient';
import { visiblePoll } from '../../utils/visiblePoll';
import WatchlistEventTimeline, { type WatchlistChange } from './WatchlistEventTimeline';
import './watchlist-changes.css';

const MAX_SYMBOLS = 16;
const PREVIEW_ROWS = 6;

interface StockChangeRow {
  symbol: string;
  date: string;
  coverage: { disclosures: boolean; reports: boolean };
  items: WatchlistChange[];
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
  const [selected, setSelected] = useState('');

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
  const rows = key.split(',').map(symbol => ({ symbol, row: data?.items.find(item => item.symbol === symbol) }));
  const selectedRow = rows.find(item => item.symbol === selected)?.row;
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
          {rows.slice(0, expanded ? MAX_SYMBOLS : PREVIEW_ROWS).map(({ symbol, row }) => {
            const item = row?.items[0];
            const hasCoverage = row && (row.coverage.disclosures || row.coverage.reports);
            const label = item
              ? (item.date === row?.date ? (item.time || '今日') : `最近 ${item.date.slice(5)}`)
              : hasCoverage ? '未查到近 7 天公司事件' : '';
            return (
              <li key={symbol}>
                <button type="button" className="bbt-watch-change-row" aria-haspopup="dialog"
                  aria-label={`${nameOf(symbol)} · 事件时间线`} onClick={() => setSelected(symbol)}>
                  <span className="bbt-watch-change-stock">{nameOf(symbol)}{label && <small>{label}</small>}</span>
                  <span className="bbt-watch-change-event">{item?.title || '查看事件时间线'}</span>
                  <span className="bbt-watch-change-arrow" aria-hidden="true">›</span>
                </button>
                {row && (!row.coverage.disclosures || !row.coverage.reports) && (
                  <small className="bbt-watch-change-coverage">{!hasCoverage ? '公告和新闻来源暂不可用' : row.coverage.reports ? '公告来源暂不可用' : '新闻来源暂不可用'}</small>
                )}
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
      {selected && rows.some(item => item.symbol === selected) && (
        <WatchlistEventTimeline key={selected} symbol={selected} name={nameOf(selected)} today={data?.date || ''}
          changes={selectedRow?.items ?? []}
          coverageNote={failed ? '公告与新闻刷新失败' : selectedRow && (!selectedRow.coverage.disclosures || !selectedRow.coverage.reports) ? '部分公告或新闻来源暂不可用' : ''}
          onClose={() => setSelected('')} />
      )}
    </section>
  );
}
