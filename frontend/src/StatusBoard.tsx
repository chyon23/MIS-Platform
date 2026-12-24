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
  const [filter, setFilter] = useState<Status | "all">("all");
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
  const visible = filter === "all" ? rows : rows.filter((r) => r.status === filter);
  const PROBLEMS: Status[] = ["missing", "rejected", "late", "on_time"];

  return (
    <div className="stack">
      {board && (
        <div className="stat-row">
          <div className="card stat"><span>{t.statReceived}</span>
            <p><b>{board.received}</b><small>/ {board.expected} · {t.cutoff} {board.cutoff.slice(0, 5)}</small></p></div>
          {PROBLEMS.map((s) => (
            <div key={s} className="card stat"><span>{t[s]}</span>
              <p><b>{counts[s] ?? 0}</b><small><i className={`dot ${s}`} />{board.expected ? `${Math.round(100 * (counts[s] ?? 0) / board.expected)}%` : ""}</small></p></div>
          ))}
        </div>
      )}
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
          <div className="pills" role="group" aria-label={t.colStatus}>
            {(["all", "missing", "rejected", "late", "pending", "on_time"] as const).map((s) =>
              s === "all" || counts[s] ? (
                <button key={s} type="button" className={filter === s ? "active" : ""} aria-pressed={filter === s}
                        onClick={() => setFilter(s)}>
                  {s === "all" ? t.filterAll : t[s]} <small>{s === "all" ? rows.length : counts[s]}</small>
                </button>) : null)}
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
                {visible.map((r) => (
                  <tr key={r.branch_id} className={r.status}>
                    <td><span className="who-cell"><span className="avatar sm" aria-hidden="true">{r.branch_name.slice(0, 2).toUpperCase()}</span>
                      <span><b>{r.branch_name}</b><small>{r.branch_code}</small></span></span></td>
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
    </div>
  );
}
