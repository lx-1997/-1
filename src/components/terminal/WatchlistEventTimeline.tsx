import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { getStockStoryTimeline, type StockStoryEvent, type StorySourceRef } from '../../services/storyService';
import './watchlist-event-timeline.css';

export interface WatchlistChange {
  title: string;
  date: string;
  time: string;
  source: string;
  url: string;
  kind?: string;
}

interface TimelineEntry {
  id: string;
  title: string;
  date: string;
  time: string;
  label: string;
  sources: StorySourceRef[];
}

const beijingClock = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

function originalUrl(value: string) {
  try {
    const url = new URL(value);
    if ((url.protocol === 'https:' || url.protocol === 'http:') && !url.username && !url.password) return url.href;
  } catch { /* An absent or malformed URL has no original link. */ }
  return '';
}

function buildTimeline(stories: StockStoryEvent[], changes: WatchlistChange[]) {
  const changesBySource = new Map<string, WatchlistChange>();
  for (const item of changes) {
    if (item.kind && item.kind !== 'report' && item.kind !== 'disclosure') continue;
    const identity = originalUrl(item.url) || item.title;
    if (!changesBySource.has(identity)) changesBySource.set(identity, item);
  }
  const company: TimelineEntry[] = Array.from(changesBySource, ([identity, item]) => ({
    id: `change:${identity}`, title: item.title, date: item.date, time: item.time,
    label: item.kind === 'disclosure' ? '公司公告' : '媒体报道',
    sources: [{ name: item.source, url: item.url, published_at: '' }],
  }));
  const related: TimelineEntry[] = [];
  const titles = new Set(company.map(item => item.title));
  const urls = new Set(company.flatMap(item => item.sources.map(source => originalUrl(source.url))).filter(Boolean));
  for (const story of stories) {
    if (titles.has(story.title) || story.sources.some(source => urls.has(originalUrl(source.url)))) continue;
    const published = story.sources[0]?.published_at;
    const stamp = new Date(published || story.last_seen);
    const [date = '', time = ''] = Number.isNaN(stamp.valueOf()) ? [] : beijingClock.format(stamp).split(' ');
    const group = story.scope === 'company' ? company : related;
    group.push({ id: story.id, title: story.title, date, time: published ? time : '',
      label: [story.source_type, !story.sources.length && '站内事件线索'].filter(Boolean).join(' · '), sources: story.sources });
    titles.add(story.title);
    for (const source of story.sources) {
      const url = originalUrl(source.url);
      if (url) urls.add(url);
    }
  }
  const sort = (a: TimelineEntry, b: TimelineEntry) => `${b.date} ${b.time}`.localeCompare(`${a.date} ${a.time}`);
  return { company: company.sort(sort), related: related.sort(sort) };
}

export default function WatchlistEventTimeline({ symbol, name, today, changes, coverageNote, onClose }: {
  symbol: string;
  name: string;
  today: string;
  changes: WatchlistChange[];
  coverageNote: string;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const [scope, setScope] = useState<StockStoryEvent['scope']>('company');
  const [stories, setStories] = useState<StockStoryEvent[]>([]);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [retry, setRetry] = useState(0);

  useLayoutEffect(() => {
    const panel = dialog.current;
    const opener = document.activeElement;
    panel?.showModal();
    heading.current?.focus({ preventScroll: true });
    return () => {
      panel?.close();
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true });
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setStatus('loading');
    void getStockStoryTimeline(symbol, controller.signal).then(data => {
      if (controller.signal.aborted) return;
      if (!Array.isArray(data.timeline) || data.symbol !== symbol) throw new Error('Invalid timeline response');
      setStories(data.timeline);
      setStatus('ready');
    }).catch(() => {
      if (!controller.signal.aborted) setStatus('error');
    });
    return () => controller.abort();
  }, [symbol, retry]);

  const groups = buildTimeline(stories, changes);
  const todayInBeijing = today || beijingClock.format(new Date()).split(' ')[0];
  const entries = groups[scope];
  const dateGroups = new Map<string, TimelineEntry[]>();
  for (const item of entries) {
    const day = dateGroups.get(item.date) || [];
    day.push(item);
    dateGroups.set(item.date, day);
  }

  return createPortal(
    <dialog ref={dialog} className="bbt-event-drawer" aria-labelledby="bbt-event-heading"
      onCancel={event => { event.preventDefault(); onClose(); }}
      onKeyDown={event => event.stopPropagation()} onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
      <div className="bbt-event-sheet">
        <header className="bbt-event-header">
          <button type="button" className="bbt-event-back" onClick={onClose}>← 返回自选</button>
          <h2 id="bbt-event-heading" ref={heading} tabIndex={-1}>{name === symbol ? symbol : <>{name} <span>{symbol}</span></>}<small>事件时间线</small></h2>
          <div className="bbt-event-scopes" role="group" aria-label="事件分类">
            {(['company', 'related'] as const).map(key => (
              <button key={key} type="button" aria-pressed={scope === key} onClick={() => {
                if (key === scope) return;
                setScope(key);
                if (scroll.current) scroll.current.scrollTop = 0;
              }}>
                {key === 'company' ? '公司事件' : '行业相关'}
                {status === 'ready' && <span>{groups[key].length}</span>}
              </button>
            ))}
          </div>
        </header>
        <div ref={scroll} className="bbt-event-scroll">
          <p className="bbt-event-note">{scope === 'company' ? '近 30 天站内事件 · 近 7 天公告与新闻' : '近 30 天行业动态与关联公司'} · 北京时间</p>
          {scope === 'company' && coverageNote && <p className="bbt-event-note">{coverageNote}</p>}
          {status === 'loading' && <p className="bbt-event-status" role="status">正在加载事件线索…</p>}
          {status === 'error' && <p className="bbt-event-status" role="status">事件线索暂不可用 <button type="button" onClick={() => setRetry(value => value + 1)}>重试</button></p>}
          {status === 'ready' && entries.length === 0 && (
            <p className="bbt-event-status">{scope === 'company' ? '近 30 天暂未收录公司事件' : '近 30 天暂未收录行业相关事件'}</p>
          )}
          {Array.from(dateGroups, ([date, items]) => (
            <section className="bbt-event-day" key={date}>
              <h3>{date === todayInBeijing ? '今天 · ' : ''}{date || '日期待核实'}</h3>
              <ol>
                {items.map(item => (
                  <li key={item.id}>
                    <p className="bbt-event-meta">{[item.time, item.label].filter(Boolean).join(' · ')}</p>
                    <h4>{item.title}</h4>
                    <div className="bbt-event-sources">
                      {item.sources.length === 0 && <span>暂无可直达的原文</span>}
                      {item.sources.map(source => {
                        const href = originalUrl(source.url);
                        return href
                          ? <a key={href} href={href} target="_blank" rel="noopener noreferrer" aria-label={`原文 · ${item.title} · ${source.name}`}>
                              <span>{source.name || '来源'}</span> 原文 <span aria-hidden="true">↗</span>
                            </a>
                          : <span key={source.name}>{source.name ? `${source.name} · ` : ''}暂无可直达的原文</span>;
                      })}
                    </div>
                  </li>
                ))}
              </ol>
            </section>
          ))}
          <a className="bbt-event-stock-page" href={`/stock/${symbol}#today-changes`}>个股资料 ↗</a>
        </div>
      </div>
    </dialog>, document.body,
  );
}
