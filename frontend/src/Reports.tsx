import { useCallback, useEffect, useState } from "react";
import { api, download, Me, ReportType } from "./api";
import { serverText, time, today, useT } from "./i18n";

type RunStatus = "pending_approval" | "approved" | "rejected" | "superseded" | "distributed";
interface FlashRow {
  branch_code: string; branch_name: string; day_status: "accepted" | "missing" | "not_accepted";
  today: string | null; mtd: string; days_reported: number; target: string | null; mtd_target: string | null;
  achievement_pct: string | null;
}
interface Run {
  id: string; version: number; status: RunStatus; sha256: string; pdf_sha256: string | null; generated_at: string;
  generated_by: string;
  decided_at: string | null; decided_by: string | null; decision_note: string | null; distributed_at: string | null;
  recipients: string[] | null;
  summary: { branches_reported: number; branches_total: number; rows: FlashRow[];
             total: { today: string; mtd: string; target: string; mtd_target: string; achievement_pct: string | null } };
}

const num = (v: string | null) => (v === null ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
const TONE: Record<RunStatus, string> = {
  pending_approval: "late", approved: "on_time", distributed: "on_time", rejected: "missing", superseded: "pending",
};

export function Reports({ me, reportTypes }: { me: Me; reportTypes: ReportType[] }) {
  const t = useT();
  const [reportType, setReportType] = useState(reportTypes[0]?.code ?? "");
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
            <select value={reportType} onChange={(e) => { setReportType(e.target.value); setOpen(null); }}>
              {reportTypes.map((rt) => <option key={rt.code} value={rt.code}>{rt.name}</option>)}
            </select>
          </label>
          <label>
            {t.date}
            <input type="date" value={date} max={today()} onChange={(e) => { setDate(e.target.value); setOpen(null); }} />
          </label>
          {isStaff && (
            <button type="button" onClick={() => act("/reports/runs", { report_type: reportType, business_date: date },
                                                       t.generated).then(() => setOpen(null))}>
              {t.generate}
            </button>
          )}
        </div>
        <p className="muted">{t.reportHelp}</p>
        {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
      </section>

      {runs.length === 0 && <p className="card muted">{t.noRuns}</p>}
      {runs.map((run) => {
        const mine = run.generated_by === me.email;
        const s = run.summary;
        return (
          <section key={run.id} className="card">
            <div className="row spread">
              <h2>
                {t.version} {run.version} <span className={`badge ${TONE[run.status]}`}>{t[`run_${run.status}`]}</span>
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
            <p>
              <b>{s.branches_reported}/{s.branches_total}</b> {t.branchesReported} · {t.todayTotal} <b>{num(s.total.today)}</b> ·
              MTD <b>{num(s.total.mtd)}</b> · {t.achievement} <b>{s.total.achievement_pct ?? "—"}%</b>
            </p>

            {open === run.id && (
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
