import { FormEvent, Fragment, useCallback, useEffect, useState } from "react";
import { api, download } from "./api";
import { serverText, useT } from "./i18n";

interface Entry { id: number; created_at: string; actor: string; action: string; target: string | null; details: Record<string, unknown> | null }
const PREFIXES = ["", "auth.", "submission.", "report.", "recon.", "kpi.", "connector.", "feed.", "ai.", "user.", "audit."];
const PAGE = 100;

export function Audit() {
  const t = useT();
  const [filter, setFilter] = useState({ action: "", actor: "", date_from: "", date_to: "" });
  const [rows, setRows] = useState<Entry[]>([]);
  const [more, setMore] = useState(false);
  const [error, setError] = useState("");
  const [check, setCheck] = useState<{ kind: string; text: string } | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  const query = (extra: Record<string, string> = {}) =>
    new URLSearchParams(Object.entries({ ...filter, ...extra }).filter(([, v]) => v) as [string, string][]).toString();

  const load = useCallback(async (before?: number) => {
    setError("");
    try {
      const page = await api<Entry[]>(`/audit?${query({ limit: String(PAGE), ...(before ? { before_id: String(before) } : {}) })}`);
      setRows((r) => (before ? [...r, ...page] : page));
      setMore(page.length === PAGE);
    } catch (e) {
      setError(serverText(t, e instanceof Error ? e.message : String(e)));
    }
  }, [filter]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps

  async function verify() {
    const r = await api<{ ok: boolean; rows: number; broken_at: number | null }>("/audit/verify");
    setCheck(r.ok ? { kind: "ok", text: `${t.auditOk} (${r.rows})` } : { kind: "error", text: `${t.auditBroken} #${r.broken_at}` });
  }

  return (
    <div className="stack">
      <section className="card">
        <h2>{t.auditTitle}</h2>
        <p className="muted">{t.auditHelp}</p>
        <form className="row" onSubmit={(e: FormEvent) => { e.preventDefault(); load(); }}>
          <label>{t.auditAction}
            <select value={filter.action} onChange={(e) => setFilter({ ...filter, action: e.target.value })}>
              {PREFIXES.map((p) => <option key={p} value={p}>{p ? p.slice(0, -1) : t.all}</option>)}
            </select>
          </label>
          <label>{t.auditActor}<input placeholder="name@company.com / system" value={filter.actor}
                                       onChange={(e) => setFilter({ ...filter, actor: e.target.value.trim() })} /></label>
          <label>{t.from}<input type="date" value={filter.date_from} onChange={(e) => setFilter({ ...filter, date_from: e.target.value })} /></label>
          <label>{t.to}<input type="date" value={filter.date_to} onChange={(e) => setFilter({ ...filter, date_to: e.target.value })} /></label>
          <button>{t.auditShow}</button>
          <button type="button" className="secondary" onClick={() => download(`/audit.csv?${query()}`, "audit_log.csv")}>{t.downloadCsv}</button>
          <button type="button" className="secondary" onClick={verify}>{t.auditVerify}</button>
        </form>
        {check && <p className={`msg ${check.kind}`} role="status">{check.text}</p>}
        {error && <p className="msg error" role="alert">{error}</p>}
      </section>
      <section className="card">
        <div className="table-wrap">
          <table>
            <thead><tr><th>#</th><th>{t.time}</th><th>{t.auditActor}</th><th>{t.auditAction}</th><th>{t.auditTarget}</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <Fragment key={r.id}>
                  <tr onClick={() => setOpen(open === r.id ? null : r.id)} className="clickable">
                    <td className="num">{r.id}</td>
                    <td>{new Date(r.created_at).toLocaleString()}</td>
                    <td>{r.actor}</td>
                    <td><code>{r.action}</code></td>
                    <td><small>{r.target ?? ""}</small></td>
                  </tr>
                  {open === r.id && r.details && (
                    <tr><td colSpan={5}><pre className="details">{JSON.stringify(r.details, null, 2)}</pre></td></tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
        {rows.length === 0 && <p className="muted">{t.noData}</p>}
        {more && <button type="button" className="secondary" onClick={() => load(rows[rows.length - 1].id)}>{t.loadMore}</button>}
      </section>
    </div>
  );
}
