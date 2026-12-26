import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "./api";
import { serverText, today, useT } from "./i18n";

interface Trend {
  code: string; version: number; name: string; unit: string | null; agg: string;
  dates: string[]; total: (string | null)[]; branches: Record<string, (string | null)[]>;
}
interface RankRow {
  code: string; name: string; rank: number; expected: number; on_time: number; late: number; missing: number;
  rejected_files: number; on_time_pct: number | null;
}
interface Series { key: string; label: string; color: string; values: (number | null)[] }

// Validated categorical order (dataviz reference palette, light): identity follows the branch, never its rank.
const PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const MAX_LINES = PALETTE.length;

const num = (v: string | null) => (v === null ? null : Number(v));
const fmt = (v: number | null, unit: string | null) =>
  v === null ? "—" : `${v.toLocaleString("en-IN", { maximumFractionDigits: 2 })}${unit ? ` ${unit}` : ""}`;
const short = (d: string) => new Date(d + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" });

function niceTicks(max: number): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / 4, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw)!;
  return Array.from({ length: Math.ceil(max / step) + 1 }, (_, i) => +(i * step).toPrecision(12));
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(600);
  useLayoutEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(240, e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

function LineChart({ dates, series, unit, height, label }: {
  dates: string[]; series: Series[]; unit: string | null; height: number; label: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const pad = { l: 52, r: 12, t: 10, b: 24 };
  const vals = series.flatMap((s) => s.values).filter((v): v is number => v !== null);
  const ticks = niceTicks(Math.max(0, ...vals));
  const top = ticks[ticks.length - 1];
  const x = (i: number) => pad.l + (dates.length < 2 ? 0 : (i * (width - pad.l - pad.r)) / (dates.length - 1));
  const y = (v: number) => pad.t + (1 - v / top) * (height - pad.t - pad.b);
  const paths = series.map((s) => {
    let d = "", pen = false;
    s.values.forEach((v, i) => {  // a missing day breaks the line: never drawn through, never 0
      if (v === null) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    const lone = s.values.map((v, i) => (v !== null && s.values[i - 1] == null && s.values[i + 1] == null ? i : -1)).filter((i) => i >= 0);
    return { ...s, d, lone };
  });
  const xLabels = [...new Set([0, Math.floor((dates.length - 1) / 2), dates.length - 1])];

  function move(clientX: number, el: SVGRectElement) {
    const box = el.getBoundingClientRect();
    const i = Math.round(((clientX - box.left) / box.width) * (dates.length - 1));
    setHover(Math.min(dates.length - 1, Math.max(0, i)));
  }

  return (
    <div className="chart" ref={ref}>
      <svg width={width} height={height} role="img" aria-label={label}>
        {ticks.map((tk) => (
          <g key={tk}>
            <line x1={pad.l} x2={width - pad.r} y1={y(tk)} y2={y(tk)} className="grid" />
            <text x={pad.l - 6} y={y(tk)} className="axis" textAnchor="end" dominantBaseline="middle">
              {tk.toLocaleString("en-IN", { notation: tk >= 100000 ? "compact" : "standard" })}
            </text>
          </g>
        ))}
        {xLabels.map((i) => (
          <text key={i} x={x(i)} y={height - 6} className="axis"
                textAnchor={i === 0 ? "start" : i === dates.length - 1 ? "end" : "middle"}>{short(dates[i])}</text>
        ))}
        {paths.map((p) => (
          <g key={p.key}>
            <path d={p.d} fill="none" stroke={p.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            {p.lone.map((i) => <circle key={i} cx={x(i)} cy={y(p.values[i]!)} r={4} fill={p.color} stroke="#fff" strokeWidth={2} />)}
          </g>
        ))}
        {hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={height - pad.b} className="crosshair" />
            {paths.map((p) => p.values[hover] !== null && (
              <circle key={p.key} cx={x(hover)} cy={y(p.values[hover]!)} r={4} fill={p.color} stroke="#fff" strokeWidth={2} />
            ))}
          </g>
        )}
        <rect x={pad.l - 8} y={0} width={width - pad.l - pad.r + 16} height={height} fill="transparent"
              onMouseMove={(e) => move(e.clientX, e.currentTarget)} onMouseLeave={() => setHover(null)} />
      </svg>
      {hover !== null && (
        <div className="tip" style={{ left: Math.min(x(hover) + 10, width - 170), top: 4 }}>
          <b>{short(dates[hover])}</b>
          {series.map((s) => (
            <div key={s.key}>{series.length > 1 && <i style={{ background: s.color }} />}{s.label}: {fmt(s.values[hover], unit)}</div>
          ))}
        </div>
      )}
    </div>
  );
}

function lastValue(k: Trend): [number | null, string | null] {
  for (let i = k.total.length - 1; i >= 0; i--) if (k.total[i] !== null) return [num(k.total[i]), k.dates[i]];
  return [null, null];
}

function Detail({ k }: { k: Trend }) {
  const t = useT();
  const all = Object.keys(k.branches);  // sorted by the API; color = position in this full list
  const [shown, setShown] = useState<string[]>(all.slice(0, MAX_LINES));
  const series = all.slice(0, MAX_LINES).filter((b) => shown.includes(b))
    .map((b) => ({ key: b, label: b, color: PALETTE[all.indexOf(b)], values: k.branches[b].map(num) }));
  return (
    <section className="card">
      <h2>{k.name} <small className="muted">· {t.byBranch}</small></h2>
      <div className="legend" role="group" aria-label={t.byBranch}>
        {all.slice(0, MAX_LINES).map((b) => (
          <label key={b} className="inline">
            <input type="checkbox" checked={shown.includes(b)}
                   onChange={(e) => setShown(e.target.checked ? [...shown, b] : shown.filter((x) => x !== b))} />
            <i style={{ background: PALETTE[all.indexOf(b)] }} />{b}
          </label>
        ))}
      </div>
      {all.length > MAX_LINES && <p className="muted">{t.firstBranches.replace("{n}", String(MAX_LINES))}</p>}
      <LineChart dates={k.dates} series={series} unit={k.unit} height={260} label={`${k.name}, ${t.byBranch}`} />
      <details>
        <summary>{t.showTable}</summary>
        <div className="table-wrap">
          <table>
            <thead><tr><th>{t.date}</th>{all.map((b) => <th key={b}>{b}</th>)}<th>{t.total}</th></tr></thead>
            <tbody>
              {k.dates.map((d, i) => (
                <tr key={d}>
                  <td>{d}</td>
                  {all.map((b) => <td key={b} className="num">{fmt(num(k.branches[b][i]), null)}</td>)}
                  <td className="num"><b>{fmt(num(k.total[i]), null)}</b></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}

function Ranking({ days }: { days: number }) {
  const t = useT();
  const [rows, setRows] = useState<RankRow[] | null>(null);
  useEffect(() => {
    api<{ branches: RankRow[] }>(`/ranking?days=${days}`).then((r) => setRows(r.branches)).catch(() => setRows([]));
  }, [days]);
  if (!rows || rows.length === 0) return null;
  return (
    <section className="card">
      <h2>{t.rankTitle} <small className="muted">· {t.lastDays.replace("{n}", String(days))}</small></h2>
      <p className="muted">{t.rankHelp}</p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>#</th><th>{t.rankBranch}</th><th className="num">{t.rankOnTime}</th><th className="num">{t.rankLate}</th>
              <th className="num">{t.rankMissing}</th><th className="num">{t.rankRejected}</th><th className="num">{t.rankExpected}</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.code}>
                <td>{r.rank}</td><td>{r.name} <small className="muted">{r.code}</small></td>
                <td className="num"><b>{r.on_time_pct === null ? "–" : `${r.on_time_pct}%`}</b></td>
                <td className="num">{r.late}</td><td className="num">{r.missing}</td>
                <td className="num">{r.rejected_files}</td><td className="num">{r.expected}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

interface PersonRow {
  rank: number; branch: string; name: string; days: number; amount: string; strike_rate: number | null;
  lines_per_call: number | null; last_day: string | null; signal: { direction: "high" | "low"; usual: string } | null;
}

/** DSR leaderboard: sales over the period, strike rate, lines per call, and a flag when the last day is unusual. */
function People({ end, days }: { end: string; days: number }) {
  const t = useT();
  const [data, setData] = useState<{ report_name?: string; people: PersonRow[] } | null>(null);
  useEffect(() => {
    api<{ report_name?: string; people: PersonRow[] }>(`/ranking/people?end=${end}&days=${Math.min(days, 92)}`)
      .then(setData).catch(() => setData(null));
  }, [end, days]);
  if (!data || data.people.length === 0) return null;
  return (
    <section className="card">
      <h2>{t.peopleTitle} <small className="muted">· {data.report_name} · {t.lastDays.replace("{n}", String(days))}</small></h2>
      <p className="muted">{t.peopleHelp}</p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>#</th><th>{t.peopleName}</th><th className="num">{t.peopleSales}</th><th className="num">{t.peopleDays}</th>
              <th className="num">{t.peopleStrike}</th><th className="num">{t.peopleLpc}</th><th className="num">{t.peopleLast}</th></tr>
          </thead>
          <tbody>
            {data.people.map((p) => (
              <tr key={`${p.branch}-${p.name}`}>
                <td>{p.rank}</td><td>{p.name} <small className="muted">{p.branch}</small></td>
                <td className="num"><b>{fmt(Number(p.amount), "Tk")}</b></td><td className="num">{p.days}</td>
                <td className="num">{p.strike_rate === null ? "–" : `${p.strike_rate}%`}</td>
                <td className="num">{p.lines_per_call ?? "–"}</td>
                <td className="num">{p.last_day === null ? "–" : fmt(Number(p.last_day), null)}
                  {p.signal && <span className="badge signal" title={`${t.usual} ${fmt(Number(p.signal.usual), null)}`}>
                    {p.signal.direction === "high" ? "↑" : "↓"} {t[`signal_${p.signal.direction}`]}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function Dashboard() {
  const t = useT();
  const [end, setEnd] = useState(today());
  const [days, setDays] = useState(30);
  const [data, setData] = useState<Trend[] | null>(null);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<string | null>(null);

  useEffect(() => {
    setData(null);
    setError("");
    api<Trend[]>(`/kpis/trend?end=${end}&days=${days}`)
      .then((d) => { setData(d); setPicked((p) => p ?? d[0]?.code ?? null); })
      .catch((e) => setError(serverText(t, e instanceof Error ? e.message : String(e))));
  }, [end, days]);  // eslint-disable-line react-hooks/exhaustive-deps

  const selected = data?.find((k) => k.code === picked);
  return (
    <div className="stack">
      <section className="card">
        <h2>{t.dashTitle}</h2>
        <div className="row">
          <label>{t.until}<input type="date" value={end} max={today()} onChange={(e) => e.target.value && setEnd(e.target.value)} /></label>
          <label>{t.period}
            <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {[7, 30, 90].map((n) => <option key={n} value={n}>{t.lastDays.replace("{n}", String(n))}</option>)}
            </select>
          </label>
        </div>
        <p className="muted">{t.dashHelp}</p>
        {error && <p className="msg error" role="alert">{error}</p>}
        {!data && !error && <p className="muted">{t.loading}</p>}
        {data && data.length === 0 && <p className="muted">{t.noKpis}</p>}
      </section>
      {data && data.length > 0 && (
        <div className="kpi-grid">
          {data.map((k) => {
            const [v, d] = lastValue(k);
            return (
              <div key={k.code} className={`card kpi-card${k.code === picked ? " picked" : ""}`} onClick={() => setPicked(k.code)}>
                <button type="button" className="link kpi-name" aria-pressed={k.code === picked}>{k.name}</button>
                <span className="hero">{fmt(v, k.unit)}</span>
                <small className="muted">{d ? `${t.latest}: ${short(d)}` : t.noData}</small>
                <LineChart dates={k.dates} series={[{ key: "total", label: t.total, color: "#1d232a", values: k.total.map(num) }]}
                           unit={k.unit} height={110} label={`${k.name}, ${t.total}`} />
              </div>
            );
          })}
        </div>
      )}
      {selected && <Detail key={`${selected.code}-${end}-${days}`} k={selected} />}
      <Ranking days={days} />
      <People end={end} days={days} />
    </div>
  );
}
