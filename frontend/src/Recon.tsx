import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, download, Me, ReportType } from "./api";
import { serverText, time, today, useT } from "./i18n";

type Kind = "exact" | "tolerance" | "group" | "difference" | "left_only" | "right_only";
type RunStatus = "open" | "submitted" | "signed_off" | "superseded";
interface Side { report_type: string; amount_field: string; branch_field: string | null; label: string }
interface Def { code: string; name: string; left_side: Side; right_side: Side; tolerance_abs: string; tolerance_pct: string }
interface Run {
  id: string; version: number; status: RunStatus; created_by: string; created_at: string; submitted_by: string | null;
  signed_by: string | null; signed_at: string | null;
  summary: { counts: Record<Kind, number>; exceptions: number; left_total: string; right_total: string; net_difference: string };
}
interface Item {
  id: string; branch_code: string; kind: Kind; left_amount: string | null; right_amount: string | null; difference: string;
  sources: { left: { file: string; row: number }[]; right: { file: string; row: number }[] };
  note: string | null; noted_by: string | null;
}

const EXC: Kind[] = ["difference", "left_only", "right_only"];
const TONE: Record<Kind, string> = { exact: "on_time", tolerance: "on_time", group: "on_time", difference: "missing",
                                     left_only: "late", right_only: "late" };
const RUN_TONE: Record<RunStatus, string> = { open: "late", submitted: "pending", signed_off: "on_time", superseded: "pending" };
const num = (v: string | null) => (v === null ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 }));

function NewDef({ reportTypes, onDone }: { reportTypes: ReportType[]; onDone: (code: string) => void }) {
  const t = useT();
  const numeric = (rt: string) => reportTypes.find((r) => r.code === rt)?.fields.filter((f) => f.type === "number" || f.type === "integer") ?? [];
  const textual = (rt: string) => reportTypes.find((r) => r.code === rt)?.fields.filter((f) => f.type === "text") ?? [];
  const blank = (rt: string, label: string): Side => ({ report_type: rt, amount_field: numeric(rt)[0]?.name ?? "", branch_field: null, label });
  const [form, setForm] = useState({ code: "", name: "", tolerance_abs: "1", tolerance_pct: "0",
                                     left: blank(reportTypes[0]?.code ?? "", "A"), right: blank(reportTypes[1]?.code ?? "", "B") });
  const [msg, setMsg] = useState("");

  const sideEditor = (key: "left" | "right") => {
    const s = form[key];
    const set = (patch: Partial<Side>) => setForm({ ...form, [key]: { ...s, ...patch } });
    return (
      <fieldset className="side">
        <legend>{key === "left" ? t.leftSide : t.rightSide}</legend>
        <label>{t.label}<input required value={s.label} onChange={(e) => set({ label: e.target.value })} /></label>
        <label>{t.reportType}
          <select value={s.report_type} onChange={(e) => set({ report_type: e.target.value, amount_field: numeric(e.target.value)[0]?.name ?? "", branch_field: null })}>
            {reportTypes.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
          </select>
        </label>
        <label>{t.amountField}
          <select value={s.amount_field} onChange={(e) => set({ amount_field: e.target.value })}>
            {numeric(s.report_type).map((f) => <option key={f.name}>{f.name}</option>)}
          </select>
        </label>
        <label>{t.branchFrom}
          <select value={s.branch_field ?? ""} onChange={(e) => set({ branch_field: e.target.value || null })}>
            <option value="">{t.submittingBranch}</option>
            {textual(s.report_type).map((f) => <option key={f.name} value={f.name}>{t.fieldInFile}: {f.name}</option>)}
          </select>
        </label>
      </fieldset>
    );
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api("/recon/defs", { method: "POST", body: JSON.stringify({ ...form, left: form.left, right: form.right }) });
      onDone(form.code);
    } catch (err) {
      setMsg(serverText(t, err instanceof Error ? err.message : String(err)));
    }
  }

  return (
    <form onSubmit={submit}>
      <div className="row">
        <label>{t.skuCode}<input required pattern="[a-z0-9_]{1,40}" value={form.code} placeholder="sales_vs_bank"
                                 onChange={(e) => setForm({ ...form, code: e.target.value.toLowerCase() })} /></label>
        <label>{t.name}<input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
        <label>{t.tolAbs}<input type="number" min={0} step="0.01" value={form.tolerance_abs}
                                onChange={(e) => setForm({ ...form, tolerance_abs: e.target.value })} /></label>
        <label>{t.tolPct}<input type="number" min={0} max={100} step="0.01" value={form.tolerance_pct}
                                onChange={(e) => setForm({ ...form, tolerance_pct: e.target.value })} /></label>
      </div>
      <div className="row">{sideEditor("left")}{sideEditor("right")}</div>
      {msg && <p className="msg error" role="alert">{msg}</p>}
      <button>{t.create}</button>
    </form>
  );
}

export function Recon({ me, reportTypes }: { me: Me; reportTypes: ReportType[] }) {
  const t = useT();
  const [defs, setDefs] = useState<Def[]>([]);
  const [code, setCode] = useState("");
  const [date, setDate] = useState(today());
  const [runs, setRuns] = useState<Run[]>([]);
  const [items, setItems] = useState<Item[]>([]);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [returnNote, setReturnNote] = useState("");
  const [msg, setMsg] = useState<{ kind: string; text: string } | null>(null);
  const isStaff = me.role === "admin" || me.role === "mis_officer";
  const canSign = me.role === "admin" || me.role === "approver";

  const loadDefs = useCallback(() => {
    api<Def[]>("/recon/defs").then((d) => { setDefs(d); setCode((c) => c || d[0]?.code || ""); });
  }, []);
  const load = useCallback(() => {
    if (!code) return;
    api<Run[]>(`/recon/runs?${new URLSearchParams({ recon: code, business_date: date })}`).then((r) => {
      setRuns(r);
      if (r[0]) api<Item[]>(`/recon/runs/${r[0].id}/items`).then(setItems);
      else setItems([]);
    });
  }, [code, date]);
  useEffect(loadDefs, [loadDefs]);
  useEffect(load, [load]);

  async function act(path: string, body: object, ok: string) {
    setMsg(null);
    try {
      await api(path, { method: "POST", body: JSON.stringify(body) });
      setMsg({ kind: "ok", text: ok });
      load();
    } catch (e) {
      setMsg({ kind: "error", text: serverText(t, e instanceof Error ? e.message : String(e)) });
    }
  }

  const def = defs.find((d) => d.code === code);
  const run = runs[0];
  const mineToSign = run && (run.created_by === me.email || run.submitted_by === me.email);

  return (
    <div className="stack">
      <section className="card">
        {defs.length > 0 && (
          <div className="row">
            <label>{t.reconciliation}
              <select value={code} onChange={(e) => setCode(e.target.value)}>
                {defs.map((d) => <option key={d.code} value={d.code}>{d.name}</option>)}
              </select>
            </label>
            <label>{t.date}<input type="date" value={date} max={today()} onChange={(e) => setDate(e.target.value)} /></label>
            {isStaff && <button type="button" onClick={() => act("/recon/runs", { recon: code, business_date: date }, t.reconRan)}>{t.runRecon}</button>}
          </div>
        )}
        {def && (
          <p className="muted">{def.left_side.label} ↔ {def.right_side.label} · {t.tolerance}: {num(def.tolerance_abs)} / {Number(def.tolerance_pct)}%</p>
        )}
        <p className="muted">{t.reconHelp}</p>
        {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
        {isStaff && (
          <details>
            <summary>{t.newRecon}</summary>
            <NewDef reportTypes={reportTypes} onDone={(c) => { loadDefs(); setCode(c); setMsg({ kind: "ok", text: t.saved }); }} />
          </details>
        )}
      </section>

      {code && !run && <p className="card muted">{t.noReconRuns}</p>}
      {run && def && (
        <section className="card">
          <div className="row spread">
            <h2>{t.version} {run.version} <span className={`badge ${RUN_TONE[run.status]}`}>{t[`recon_${run.status}`]}</span></h2>
          </div>
          <p className="muted">
            {t.generatedBy} {run.created_by} · {time(run.created_at)}
            {run.submitted_by && <> · {t.submittedBy} {run.submitted_by}</>}
            {run.signed_by && <> · {t.signedBy} {run.signed_by} · {time(run.signed_at)}</>}
          </p>
          <p>
            {def.left_side.label} <b>{num(run.summary.left_total)}</b> · {def.right_side.label} <b>{num(run.summary.right_total)}</b> ·
            {" "}{t.netDiff} <b>{num(run.summary.net_difference)}</b> ·
            {" "}{t.exceptionsCount} <b className={run.summary.exceptions ? "flag-text" : ""}>{run.summary.exceptions}</b>
          </p>
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t.colBranch}</th><th>{t.result}</th><th>{def.left_side.label}</th><th>{def.right_side.label}</th>
                <th>{t.difference}</th><th>{t.sourceRows}</th><th>{t.explanation}</th></tr></thead>
              <tbody>
                {items.map((i) => (
                  <tr key={i.id} className={EXC.includes(i.kind) ? "missing" : ""}>
                    <td><b>{i.branch_code}</b></td>
                    <td><span className={`badge ${TONE[i.kind]}`}>{t[`kind_${i.kind}`]}</span></td>
                    <td>{num(i.left_amount)}</td><td>{num(i.right_amount)}</td><td>{num(i.difference)}</td>
                    <td><small className="muted">
                      {[...i.sources.left, ...i.sources.right].slice(0, 4).map((s) => `${s.file}:${s.row}`).join(", ")}
                      {i.sources.left.length + i.sources.right.length > 4 ? " …" : ""}</small></td>
                    <td>
                      {EXC.includes(i.kind) && run.status === "open" && isStaff ? (
                        <div className="note-edit">
                          <input aria-label={t.explanation} value={notes[i.id] ?? i.note ?? ""}
                                 onChange={(e) => setNotes({ ...notes, [i.id]: e.target.value })} />
                          <button type="button" className="link" disabled={(notes[i.id] ?? "").trim().length < 3}
                                  onClick={() => act(`/recon/items/${i.id}/note`, { note: notes[i.id] }, t.saved)}>{t.save}</button>
                        </div>
                      ) : (i.note ? <span>{i.note} <small className="muted">({i.noted_by})</small></span> : EXC.includes(i.kind) ? "—" : "")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="row actions">
            <button type="button" className="secondary"
                    onClick={() => download(`/recon/runs/${run.id}/excel`, `recon_v${run.version}.xlsx`)}>{t.downloadExcel}</button>
            {isStaff && run.status === "open" && (
              <button type="button" onClick={() => act(`/recon/runs/${run.id}/submit`, {}, t.reconSubmitted)}>{t.submitForSignOff}</button>
            )}
            {canSign && run.status === "submitted" && !mineToSign && (
              <>
                <button type="button" onClick={() => act(`/recon/runs/${run.id}/decide`, { decision: "sign_off" }, t.reconSigned)}>{t.signOff}</button>
                <input aria-label={t.note} placeholder={t.returnReason} value={returnNote} onChange={(e) => setReturnNote(e.target.value)} />
                <button type="button" className="secondary" disabled={returnNote.trim().length < 3}
                        onClick={() => act(`/recon/runs/${run.id}/decide`, { decision: "return", note: returnNote }, t.reconReturned)}>{t.returnIt}</button>
              </>
            )}
            {canSign && run.status === "submitted" && mineToSign && <span className="muted">{t.notOwnRecon}</span>}
          </div>
        </section>
      )}
    </div>
  );
}
