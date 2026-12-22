import { useCallback, useEffect, useState } from "react";
import { api, Board, download, Me, preferredType, Processing, ReportType, rememberType, Status } from "./api";
import { time, today, useT } from "./i18n";
import { Mapping } from "./Mapping";

// Problems first: missing, then late, then not-yet-due, then fine.
const ORDER: Record<Status, number> = { missing: 0, rejected: 1, late: 2, pending: 3, on_time: 4 };

export function StatusBadge({ status }: { status: Status }) {
  const t = useT();
  return <span className={`badge ${status}`}>{t[status]}</span>;
}

export function ProcessingBadge({ processing }: { processing: Processing | null }) {
  const t = useT();
  if (!processing) return <span className="muted">—</span>;
  const tone = { accepted: "on_time", rejected: "missing", needs_mapping: "late", unprocessed: "pending" }[processing];
  return <span className={`badge ${tone}`}>{t[`p_${processing}`]}</span>;
}

export function StatusBoard({ me, reportTypes }: { me: Me; reportTypes: ReportType[] }) {
  const t = useT();
  const [reportType, setReportType] = useState(preferredType(reportTypes));
  const [date, setDate] = useState(today());
  const [board, setBoard] = useState<Board | null>(null);
  const [error, setError] = useState("");
  const [mappingFor, setMappingFor] = useState<string | null>(null);
  const canDownload = me.role === "admin" || me.role === "mis_officer";

  const load = useCallback(() => {
    if (!reportType) return;
    setError("");
    api<Board>(`/status?${new URLSearchParams({ report_type: reportType, business_date: date })}`)
      .then(setBoard)
      .catch((e) => setError(e.message));
  }, [reportType, date]);

  useEffect(() => {
    load();
    const id = setInterval(load, 60_000);
    return () => clearInterval(id);
  }, [load]);

  if (!reportTypes.length) return <p className="card">{t.noReportTypes}</p>;
  if (mappingFor) return <Mapping submissionId={mappingFor} onClose={() => { setMappingFor(null); load(); }} />;
  const rows = [...(board?.branches ?? [])].sort(
    (a, b) => ORDER[a.status] - ORDER[b.status] || a.branch_code.localeCompare(b.branch_code));
  const counts = rows.reduce((acc, r) => ({ ...acc, [r.status]: (acc[r.status] ?? 0) + 1 }), {} as Record<Status, number>);

  return (
    <section className="card">
      <div className="row">
        <label>
          {t.reportType}
          <select value={reportType} onChange={(e) => { setReportType(e.target.value); rememberType(e.target.value); }}>
            {reportTypes.map((rt) => <option key={rt.code} value={rt.code}>{rt.name}</option>)}
          </select>
        </label>
        <label>
          {t.date}
          <input type="date" value={date} max={today()} onChange={(e) => setDate(e.target.value)} />
        </label>
        <button type="button" className="secondary" onClick={load}>{t.refresh}</button>
      </div>

      {error && <p className="msg error" role="alert">{error}</p>}
      {board && (
        <>
          <div className="summary">
            <p className="big"><b>{board.received}</b>/{board.expected} <span>{t.submitted}</span></p>
            <p className="muted">{t.cutoff}: {board.cutoff.slice(0, 5)} ({board.timezone})</p>
            <div className="counts">
              {(["missing", "rejected", "late", "pending", "on_time"] as Status[]).map((s) =>
                counts[s] ? <span key={s}><StatusBadge status={s} /> {counts[s]}</span> : null)}
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t.colBranch}</th><th>{t.colStatus}</th><th>{t.colCheck}</th><th>{t.colFirst}</th><th>{t.colLast}</th>
                  <th>{t.colVersions}</th>{canDownload && <th />}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.branch_id} className={r.status}>
                    <td><b>{r.branch_code}</b> <span className="muted">{r.branch_name}</span></td>
                    <td><StatusBadge status={r.status} /></td>
                    <td>
                      <ProcessingBadge processing={r.processing} />
                      {canDownload && r.submission_id && r.processing !== "accepted" && (
                        <> <button type="button" className="link" onClick={() => setMappingFor(r.submission_id)}>
                          {r.processing === "rejected" ? t.seeErrors : t.setUpMapping}</button></>
                      )}
                    </td>
                    <td>{time(r.first_at)}</td>
                    <td>{time(r.last_at)}</td>
                    <td>{r.versions || "—"}</td>
                    {canDownload && (
                      <td>
                        {r.submission_id && (
                          <button type="button" className="link"
                                  onClick={() => download(`/submissions/${r.submission_id}/file`, `${r.branch_code}.xlsx`)}>
                            {t.download}
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
