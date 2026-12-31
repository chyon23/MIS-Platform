import { useEffect, useState } from "react";
import { api } from "./api";
import { serverText, useT } from "./i18n";
import { CheckIn, FieldOps } from "./FieldOps";

interface DsrInfo {
  dsr: string; date: string;
  today: { memos: number; shops: number; amount: string };
  month: { days_reported: number; sales: string; returns: string };
  overdue: { total: string; items: { branch: string; party: string; invoice_no: string; days: number; due: string }[] } | null;
  target: { target: string; achieved_pct: number; selling_days_left: number; need_per_day: string | null } | null;
  cross_sell: { branch: string; party: string; offer: { sku: string; name: string; shops: number }[] }[];
}
interface Lost { branch: string; party: string; dsr: string; last_order: string; days_since: number; usual_gap_days: number; avg_order: string }
interface Cover { branch: string; sku: string; stock: string; per_day: string; days_left: number; reorder: number }

const tk = (v: string) => Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 });
const DSR_KEY = "mis_dsr";

/** A DSR's own page: today's orders, this month's sales, and the invoices to collect. */
export function DsrPage({ branchId, checkIn = false }: { branchId: string | null; checkIn?: boolean }) {
  const t = useT();
  const [names, setNames] = useState<string[]>([]);
  const [dsr, setDsr] = useState(localStorage.getItem(DSR_KEY) ?? "");
  const [info, setInfo] = useState<DsrInfo | null>(null);
  const [error, setError] = useState("");
  const q = (extra: Record<string, string> = {}) => new URLSearchParams({ ...(branchId ? { branch_id: branchId } : {}), ...extra });
  useEffect(() => { api<string[]>(`/insights/dsrs?${q()}`).then(setNames).catch(() => setNames([])); }, [branchId]);
  useEffect(() => {
    if (!dsr.trim()) { setInfo(null); return; }
    localStorage.setItem(DSR_KEY, dsr);
    setError("");
    api<DsrInfo>(`/insights/dsr?${q({ dsr })}`).then(setInfo)
      .catch((e) => { setInfo(null); setError(serverText(t, e instanceof Error ? e.message : String(e))); });
  }, [dsr, branchId, t]);
  if (!names.length && !dsr) return null;
  return (
    <section className="card">
      <h2>{t.dsrTitle}</h2>
      <label>{t.dsrPick}
        <select value={dsr} onChange={(e) => setDsr(e.target.value)}>
          <option value="">—</option>
          {[...new Set([...names, ...(dsr ? [dsr] : [])])].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </label>
      {error && <p className="msg error" role="alert">{error}</p>}
      {checkIn && dsr && <CheckIn dsr={dsr} />}
      {info && (
        <>
          <div className="stat-row">
            <div className="card stat money"><span>{t.dsrToday}</span><p><b>{tk(info.today.amount)}</b><small>Tk</small></p>
              <small className="muted">{t.dsrMemos(info.today.memos, info.today.shops)}</small></div>
            <div className="card stat money"><span>{t.dsrMonth}</span><p><b>{tk(info.month.sales)}</b><small>Tk</small></p>
              <small className="muted">{t.dsrDays(info.month.days_reported)}</small></div>
            {info.target && (
              <div className="card stat money"><span>{t.dsrTarget}</span><p><b>{info.target.achieved_pct}</b><small>%</small></p>
                <small className="muted">{t.dsrTargetOf(tk(info.target.target))}
                  {info.target.need_per_day && ` · ${t.dsrNeed(tk(info.target.need_per_day), info.target.selling_days_left)}`}</small></div>
            )}
            {info.overdue && (
              <div className="card stat money"><span>{t.dsrToCollect}</span><p><b>{tk(info.overdue.total)}</b><small>Tk</small></p></div>
            )}
          </div>
          {info.cross_sell.length > 0 && (
            <>
              <h3>{t.crossTitle}</h3>
              <ul className="cross-sell">{info.cross_sell.map((x) => (
                <li key={`${x.branch}-${x.party}`}><b>{x.party}</b>: {x.offer.map((o) => o.name || o.sku).join(", ")}</li>))}</ul>
            </>
          )}
          {info.overdue && info.overdue.items.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t.party}</th><th>{t.invoiceNo}</th><th className="num">{t.daysLabel}</th><th className="num">Tk</th></tr></thead>
                <tbody>{info.overdue.items.map((i) => (
                  <tr key={`${i.branch}-${i.invoice_no}`}><td>{i.party}</td><td>{i.invoice_no}</td>
                    <td className="num">{i.days}</td><td className="num">{tk(i.due)}</td></tr>))}</tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}

/** For MIS and the owner: regular shops that stopped ordering, and stock that runs out soon. */
export function Field() {
  const t = useT();
  const [lost, setLost] = useState<{ min_days: number; shops: Lost[] } | null>(null);
  const [cover, setCover] = useState<{ rate_days: number; cover_days: number; warn_days: number; items: Cover[] } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const fail = (e: unknown) => setError(serverText(t, e instanceof Error ? e.message : String(e)));
    api<typeof lost>("/insights/lost-shops").then(setLost).catch(fail);
    api<typeof cover>("/insights/stock-cover").then(setCover).catch(fail);
  }, [t]);
  return (
    <div className="stack">
      {error && <p className="msg error" role="alert">{error}</p>}
      <section className="card">
        <h2>{t.lostTitle}</h2>
        <p className="muted">{t.lostHelp(lost?.min_days ?? 10)}</p>
        {lost && !lost.shops.length && <p className="msg ok">{t.lostNone}</p>}
        {lost && lost.shops.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t.party}</th><th>{t.branch}</th><th>DSR</th><th>{t.lastOrderDate}</th>
                <th className="num">{t.daysSince}</th><th className="num">{t.usualGap}</th><th className="num">{t.avgOrder}</th></tr></thead>
              <tbody>{lost.shops.map((s) => (
                <tr key={`${s.branch}-${s.party}`}><td>{s.party}</td><td>{s.branch}</td><td>{s.dsr}</td><td>{s.last_order}</td>
                  <td className="num"><b>{s.days_since}</b></td><td className="num">{s.usual_gap_days}</td>
                  <td className="num">{tk(s.avg_order)}</td></tr>))}</tbody>
            </table>
          </div>
        )}
      </section>
      <section className="card">
        <h2>{t.coverTitle}</h2>
        {cover && <p className="muted">{t.coverHelp(cover.rate_days, cover.warn_days, cover.cover_days)}</p>}
        {cover && !cover.items.length && <p className="msg ok">{t.coverNone}</p>}
        {cover && cover.items.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead><tr><th>SKU</th><th>{t.branch}</th><th className="num">{t.stockNow}</th><th className="num">{t.perDay}</th>
                <th className="num">{t.daysLeft}</th><th className="num">{t.reorder}</th></tr></thead>
              <tbody>{cover.items.map((c) => (
                <tr key={`${c.branch}-${c.sku}`}><td>{c.sku}</td><td>{c.branch}</td><td className="num">{c.stock}</td>
                  <td className="num">{c.per_day}</td><td className="num"><b>{c.days_left}</b></td><td className="num">{c.reorder}</td></tr>))}</tbody>
            </table>
          </div>
        )}
      </section>
      <FieldOps />
      <DsrPage branchId={null} />
    </div>
  );
}
