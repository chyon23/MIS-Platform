import { useCallback, useEffect, useState } from "react";
import { api, download, getAiStatus, Me, preferredType, ReportType, rememberType } from "./api";
import { serverText, time, today, useT } from "./i18n";

type RunStatus = "pending_approval" | "approved" | "rejected" | "superseded" | "distributed";
interface FlashRow {
  branch_code: string; branch_name: string; day_status: "accepted" | "missing" | "not_accepted";
  today: string | null; mtd: string; days_reported: number; target: string | null; mtd_target: string | null;
  achievement_pct: string | null;
}
interface FlashSummary {
  branches_reported: number; branches_total: number; rows: FlashRow[];
  total: { today: string; mtd: string; target: string; mtd_target: string; achievement_pct: string | null };
}
interface StockRow {
  branch_code: string; branch_name: string; day_status: FlashRow["day_status"]; sku_count?: number; qty?: string;
  value?: string; unpriced?: number; low?: number; zero?: number; negative?: number; unknown?: number;
  prev_date?: string | null; value_change?: string | null;
}
interface StockSummary {
  branches_reported: number; branches_total: number; rows: StockRow[]; alerts_total: number;
  alerts: { branch_code: string; sku: string; name: string | null; qty: string; reorder_level: string | null;
            kind: "negative" | "zero" | "low" }[];
  total: { qty: string; value: string; low: number; zero: number; negative: number; unknown: number };
}
interface DailySummary {
  branches_reported: number; branches_total: number; columns: { code: string; name: string; unit: string | null }[];
  rows: ({ branch_code: string; branch_name: string; day_status: "accepted" | "missing" | "not_accepted" } & Record<string, string | null>)[];
  total: Record<string, string | null>;
}
type Template = "sales_flash" | "stock_position" | "daily_summary" | "monthly_pack";
interface Run {
  id: string; template: Template; version: number; status: RunStatus; sha256: string; pdf_sha256: string | null;
  generated_at: string; generated_by: string;
  decided_at: string | null; decided_by: string | null; decision_note: string | null; distributed_at: string | null;
  recipients: string[] | null;
  summary: FlashSummary | StockSummary | DailySummary;
  diff: { branch: string; field: string; old: string | number | null; new: string | number | null }[] | null;
  revises_version: number | null;
}

const num = (v: string | null) => (v === null ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
const TONE: Record<RunStatus, string> = {
  pending_approval: "late", approved: "on_time", distributed: "on_time", rejected: "missing", superseded: "pending",
};

// The money field a sales flash adds up: "amount" in older report types, "net_sales" in the business models.
const moneyField = (rt?: ReportType) => (rt?.fields.some((f) => f.name === "amount") ? "amount"
  : rt?.fields.some((f) => f.name === "net_sales") ? "net_sales" : null);
// Stock (qty, no money) → stock position; money → sales flash; anything else → daily summary of its KPIs.
const guessTemplate = (rt?: ReportType): Template =>
  moneyField(rt) ? "sales_flash" : rt?.fields.some((f) => f.name === "qty") ? "stock_position" : "daily_summary";

function SummaryFigures({ s, open }: { s: DailySummary; open: boolean }) {
  const t = useT();
  const cols = s.columns;
  return (
    <>
      <p>
        <b>{s.branches_reported}/{s.branches_total}</b> {t.branchesReported}
        {cols.slice(0, 3).map((c) => <span key={c.code}> · {c.name} <b>{num(s.total[c.code])}{c.unit ? ` ${c.unit}` : ""}</b></span>)}
      </p>
      {open && (
        <div className="table-wrap">
          <table>
            <thead><tr><th>{t.colBranch}</th>{cols.map((c) => <th key={c.code}>{c.name}{c.unit ? ` (${c.unit})` : ""}</th>)}</tr></thead>
            <tbody>
              {s.rows.map((r) => (
                <tr key={r.branch_code} className={r.day_status === "accepted" ? "" : "missing"}>
                  <td><b>{r.branch_code}</b> <span className="muted">{r.branch_name}</span></td>
                  {r.day_status === "accepted" ? cols.map((c) => <td key={c.code} className="num">{num(r[c.code])}</td>)
                    : <td colSpan={cols.length}><span className="badge missing">{r.day_status === "missing" ? t.missing : t.notAccepted}</span></td>}
                </tr>
              ))}
              <tr><td><b>{t.total}</b></td>{cols.map((c) => <td key={c.code} className="num"><b>{num(s.total[c.code])}</b></td>)}</tr>
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function FlashFigures({ s, open }: { s: FlashSummary; open: boolean }) {
  const t = useT();
  return (
    <>
      <p>
        <b>{s.branches_reported}/{s.branches_total}</b> {t.branchesReported} · {t.todayTotal} <b>{num(s.total.today)}</b> ·
        MTD <b>{num(s.total.mtd)}</b> · {t.achievement} <b>{s.total.achievement_pct ?? "—"}%</b>
      </p>
      {open && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>{t.colBranch}</th><th>{t.todayTotal}</th><th>MTD</th><th>{t.days}</th>
                <th>{t.targetAmount}</th><th>{t.mtdTarget}</th><th>{t.achievement}</th></tr>
            </thead>
            <tbody>
              {s.rows.map((r) => (
                <tr key={r.branch_code} className={r.day_status === "accepted" ? "" : "missing"}>
                  <td><b>{r.branch_code}</b> <span className="muted">{r.branch_name}</span></td>
                  <td>{r.day_status === "accepted" ? num(r.today)
                    : <span className="badge missing">{r.day_status === "missing" ? t.missing : t.notAccepted}</span>}</td>
                  <td>{num(r.mtd)}</td><td>{r.days_reported}</td><td>{num(r.target)}</td>
                  <td>{num(r.mtd_target)}</td><td>{r.achievement_pct ? `${r.achievement_pct}%` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function StockFigures({ s, open }: { s: StockSummary; open: boolean }) {
  const t = useT();
  const tone = { negative: "missing", zero: "late", low: "pending" } as const;
  return (
    <>
      <p>
        <b>{s.branches_reported}/{s.branches_total}</b> {t.branchesReported} · {t.stockValue} <b>{num(s.total.value)}</b> ·
        {" "}{t.low} <b>{s.total.low}</b> · {t.outOfStock} <b>{s.total.zero}</b> ·
        {" "}{t.negativeStock} <b className={s.total.negative ? "flag-text" : ""}>{s.total.negative}</b>
      </p>
      {open && (
        <>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>{t.colBranch}</th><th>SKU</th><th>{t.stockValue}</th><th>{t.low}</th><th>{t.outOfStock}</th>
                  <th>{t.negativeStock}</th><th>{t.notInList}</th><th>{t.valueChange}</th></tr>
              </thead>
              <tbody>
                {s.rows.map((r) => (
                  <tr key={r.branch_code} className={r.day_status === "accepted" ? "" : "missing"}>
                    <td><b>{r.branch_code}</b> <span className="muted">{r.branch_name}</span></td>
                    {r.day_status === "accepted" ? (
                      <>
                        <td>{r.sku_count}</td><td>{num(r.value ?? null)}</td><td>{r.low}</td><td>{r.zero}</td>
                        <td>{r.negative ? <span className="badge missing">{r.negative}</span> : 0}</td><td>{r.unknown}</td>
                        <td>{r.value_change ? num(r.value_change) : "—"}</td>
                      </>
                    ) : (
                      <td colSpan={7}><span className="badge missing">{r.day_status === "missing" ? t.missing : t.notAccepted}</span></td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {s.alerts.length > 0 && (
            <div className="table-wrap">
              <h3>{t.stockAlerts} ({s.alerts_total})</h3>
              <table>
                <thead><tr><th>{t.colBranch}</th><th>SKU</th><th>{t.name}</th><th>{t.closingQty}</th><th>{t.reorderLevel}</th><th /></tr></thead>
                <tbody>
                  {s.alerts.map((a, i) => (
                    <tr key={i}>
                      <td>{a.branch_code}</td><td><b>{a.sku}</b></td><td>{a.name ?? <span className="muted">{t.notInList}</span>}</td>
                      <td>{num(a.qty)}</td><td>{num(a.reorder_level)}</td>
                      <td><span className={`badge ${tone[a.kind]}`}>{t[`alert_${a.kind}`]}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}

function AiSummary({ runId, canDraft }: { runId: string; canDraft: boolean }) {
  const t = useT();
  const [draft, setDraft] = useState<{ text: string; model: string | null } | null>(null);
  const [aiOn, setAiOn] = useState(false);
  const [msg, setMsg] = useState("");
  useEffect(() => {
    api<{ text: string; model: string | null } | null>(`/ai/reports/${runId}/summary`).then(setDraft).catch(() => setDraft(null));
    getAiStatus().then((s) => setAiOn(!!s?.server_enabled && s.mode === "aggregates"));
  }, [runId]);
  async function make() {
    setMsg("");
    try {
      const r = await api<{ text: string; source: "ai" | "template" }>(`/ai/reports/${runId}/summary`, {
        method: "POST", body: JSON.stringify({ lang: t.lang }) });
      setDraft({ text: r.text, model: r.source === "ai" ? "ai" : null });
      if (r.source === "template") setMsg(t.aiRejected);
    } catch (e) {
      setMsg(serverText(t, e instanceof Error ? e.message : String(e)));
    }
  }
  if (!draft && !(aiOn && canDraft)) return null;
  return (
    <div className="ai-summary">
      {draft && <p>{draft.text} <span className={`badge ${draft.model ? "signal" : "pending"}`}>{draft.model ? t.aiDrafted : t.templateText}</span></p>}
      {msg && <p className="msg late">{msg}</p>}
      {aiOn && canDraft && <button type="button" className="link" onClick={make}>{draft ? t.aiRedo : t.aiDraft}</button>}
    </div>
  );
}

interface Schedule { id: string; report_type: string; template: Template; run_at: string; day_offset: 0 | 1; active: boolean }

function AutoRun({ reportType, template, amountField, canEdit }: {
  reportType: string; template: Template; amountField: string | null; canEdit: boolean;
}) {
  const t = useT();
  const [form, setForm] = useState({ run_at: "11:00", day_offset: 0 as 0 | 1, active: false });
  const [msg, setMsg] = useState<{ kind: string; text: string } | null>(null);
  useEffect(() => {
    setMsg(null);
    api<Schedule[]>("/reports/schedules").then((list) => {
      const s = list.find((x) => x.report_type === reportType && x.template === template);
      setForm(s ? { run_at: s.run_at.slice(0, 5), day_offset: s.day_offset, active: s.active } : { run_at: "11:00", day_offset: 0, active: false });
    });
  }, [reportType, template]);
  async function save() {
    try {
      await api("/reports/schedules", { method: "PUT", body: JSON.stringify({ report_type: reportType, template, ...form,
        ...(amountField ? { amount_field: amountField } : {}) }) });
      setMsg({ kind: "ok", text: t.saved });
    } catch (e) {
      setMsg({ kind: "error", text: serverText(t, e instanceof Error ? e.message : String(e)) });
    }
  }
  return (
    <section className="card">
      <h2>{t.autoTitle}</h2>
      <p className="muted">{t.autoHelp}</p>
      <fieldset className="row" disabled={!canEdit}>
        <label className="inline"><input type="checkbox" checked={form.active}
                                         onChange={(e) => setForm({ ...form, active: e.target.checked })} /> {t.autoOn}</label>
        <label>{t.autoAt}<input type="time" value={form.run_at} onChange={(e) => setForm({ ...form, run_at: e.target.value })} /></label>
        <label>{t.autoWhich}
          <select value={form.day_offset} onChange={(e) => setForm({ ...form, day_offset: Number(e.target.value) as 0 | 1 })}>
            <option value={0}>{t.autoToday}</option>
            <option value={1}>{t.autoYesterday}</option>
          </select>
        </label>
        {canEdit && <button type="button" onClick={save}>{t.save}</button>}
      </fieldset>
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
    </section>
  );
}

export function Reports({ me, reportTypes }: { me: Me; reportTypes: ReportType[] }) {
  const t = useT();
  const [reportType, setReportType] = useState(preferredType(reportTypes));
  const currentType = reportTypes.find((rt) => rt.code === reportType);
  const [template, setTemplate] = useState<Template>(guessTemplate(reportTypes.find((r) => r.code === preferredType(reportTypes))));
  const [date, setDate] = useState(today());
  const [runs, setRuns] = useState<Run[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [recipients, setRecipients] = useState("");
  const [msg, setMsg] = useState<{ kind: string; text: string } | null>(null);
  const isStaff = me.role === "admin" || me.role === "mis_officer";
  const canApprove = me.role === "admin" || me.role === "approver";

  const load = useCallback(() => {
    if (!reportType) return;
    api<Run[]>(`/reports/runs?${new URLSearchParams({ report_type: reportType, business_date: date })}`).then((r) => {
      setRuns(r);
      setOpen((o) => o ?? r[0]?.id ?? null);
    });
    api<string[]>(`/reports/recipients/${reportType}`).then((r) => setRecipients(r.join("\n")));
  }, [reportType, date]);
  useEffect(load, [load]);

  async function act(path: string, body?: object, okText?: string) {
    setMsg(null);
    try {
      await api(path, { method: "POST", body: JSON.stringify(body ?? {}) });
      if (okText) setMsg({ kind: "ok", text: okText });
      setNote("");
      load();
    } catch (e) {
      setMsg({ kind: "error", text: serverText(t, e instanceof Error ? e.message : String(e)) });
    }
  }

  async function saveRecipients() {
    try {
      await api(`/reports/recipients/${reportType}`, { method: "PUT",
        body: JSON.stringify({ emails: recipients.split(/[\s,;]+/).filter(Boolean) }) });
      setMsg({ kind: "ok", text: t.recipientsSaved });
      load();
    } catch (e) {
      setMsg({ kind: "error", text: serverText(t, e instanceof Error ? e.message : String(e)) });
    }
  }

  if (!reportTypes.length) return <p className="card">{t.noReportTypes}</p>;

  return (
    <div className="stack">
      <section className="card">
        <div className="row">
          <label>
            {t.reportType}
            <select value={reportType} onChange={(e) => {
              setReportType(e.target.value);
              rememberType(e.target.value);
              setTemplate(guessTemplate(reportTypes.find((rt) => rt.code === e.target.value)));
              setOpen(null);
            }}>
              {reportTypes.map((rt) => <option key={rt.code} value={rt.code}>{rt.name}</option>)}
            </select>
          </label>
          <label>
            {t.date}
            <input type="date" value={date} max={today()} onChange={(e) => { setDate(e.target.value); setOpen(null); }} />
          </label>
          {isStaff && (
            <label>
              {t.layout}
              <select value={template} onChange={(e) => setTemplate(e.target.value as Template)}>
                <option value="sales_flash">{t.tpl_sales_flash}</option>
                <option value="stock_position">{t.tpl_stock_position}</option>
                <option value="daily_summary">{t.tpl_daily_summary}</option>
                <option value="monthly_pack">{t.tpl_monthly_pack}</option>
              </select>
            </label>
          )}
          {isStaff && (
            <button type="button" onClick={() => act("/reports/runs", { report_type: reportType, business_date: date, template,
                                                       ...(moneyField(currentType) ? { amount_field: moneyField(currentType) } : {}) },
                                                       t.generated).then(() => setOpen(null))}>
              {t.generate}
            </button>
          )}
        </div>
        <p className="muted">{t.reportHelp}</p>
        {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
      </section>
      <AutoRun reportType={reportType} template={template} amountField={moneyField(currentType)} canEdit={isStaff} />

      {runs.length === 0 && <p className="card muted">{t.noRuns}</p>}
      {runs.map((run) => {
        const mine = run.generated_by === me.email;
        return (
          <section key={run.id} className="card">
            <div className="row spread">
              <h2>
                {t[`tpl_${run.template}`]} · {t.version} {run.version}{" "}
                <span className={`badge ${TONE[run.status]}`}>{t[`run_${run.status}`]}</span>
              </h2>
              <button type="button" className="link" onClick={() => setOpen(open === run.id ? null : run.id)}>
                {open === run.id ? t.hide : t.show}
              </button>
            </div>
            <p className="muted">
              {t.generatedBy} {run.generated_by} · {time(run.generated_at)}
              {run.decided_by && <> · {t.decidedBy} {run.decided_by} · {time(run.decided_at)}</>}
              {run.decision_note && <> · “{run.decision_note}”</>}
              {run.distributed_at && <> · {t.sentTo} {run.recipients?.join(", ")} · {time(run.distributed_at)}</>}
            </p>
            {run.diff && (
              <details className="msg late" open={run.status === "pending_approval"}>
                <summary>{t.revisedOf.replace("{v}", String(run.revises_version))} ({run.diff.length} {t.changes})</summary>
                {run.diff.length === 0 ? <p>{t.noChanges}</p> : (
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>{t.branch}</th><th>{t.figure}</th><th>{t.before}</th><th>{t.after}</th></tr></thead>
                      <tbody>
                        {run.diff.map((d, i) => (
                          <tr key={i}><td>{d.branch}</td><td>{d.field}</td>
                            <td className="num">{d.old ?? "—"}</td><td className="num"><b>{d.new ?? "—"}</b></td></tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </details>
            )}
            {run.template === "stock_position" ? <StockFigures s={run.summary as StockSummary} open={open === run.id} />
              : run.template === "daily_summary" ? <SummaryFigures s={run.summary as DailySummary} open={open === run.id} />
              : <FlashFigures s={run.summary as FlashSummary} open={open === run.id} />}

            <AiSummary runId={run.id} canDraft={isStaff && run.status !== "distributed" && run.status !== "superseded"} />
            <div className="row actions">
              <button type="button" className="secondary"
                      onClick={() => download(`/reports/runs/${run.id}/file`, `report_v${run.version}.xlsx`)}>
                {t.downloadExcel}
              </button>
              {run.pdf_sha256 && (
                <button type="button" className="secondary"
                        onClick={() => download(`/reports/runs/${run.id}/pdf`, `report_v${run.version}.pdf`)}>
                  {t.downloadPdf}
                </button>
              )}
              {canApprove && run.status === "pending_approval" && !mine && (
                <>
                  <input aria-label={t.note} placeholder={t.note} value={note} onChange={(e) => setNote(e.target.value)} />
                  <button type="button" onClick={() => act(`/reports/runs/${run.id}/approve`,
                    { sha256: run.sha256, note: note || null }, t.approvedMsg)}>{t.approve}</button>
                  <button type="button" className="secondary" disabled={note.trim().length < 3}
                          onClick={() => act(`/reports/runs/${run.id}/reject`, { note }, t.rejectedMsg)}>{t.reject}</button>
                </>
              )}
              {canApprove && run.status === "pending_approval" && mine && <span className="muted">{t.notOwn}</span>}
              {isStaff && run.status === "approved" && (
                <button type="button" onClick={() => act(`/reports/runs/${run.id}/distribute`, {}, t.sentMsg)}>{t.send}</button>
              )}
            </div>
            <small className="muted">SHA-256 {run.sha256.slice(0, 16)}…</small>
          </section>
        );
      })}

      <section className="card">
        <h2>{t.recipients}</h2>
        <textarea rows={3} value={recipients} readOnly={me.role !== "admin"} aria-label={t.recipients}
                  onChange={(e) => setRecipients(e.target.value)} />
        {me.role === "admin" && <button type="button" className="secondary" onClick={saveRecipients}>{t.save}</button>}
      </section>
    </div>
  );
}
