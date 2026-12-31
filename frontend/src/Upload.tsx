import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, Board, Branch, Issue, Me, preferredType, Processing, ReportType, rememberType, Submission } from "./api";
import { issueText, serverText, time, today, useT } from "./i18n";
import { ChatReport } from "./ChatReport";
import { DsrPage } from "./Field";
import { ProcessingBadge, StatusBadge } from "./StatusBoard";

export function Upload({ me, reportTypes }: { me: Me; reportTypes: ReportType[] }) {
  const t = useT();
  const isSubmitter = me.role === "submitter";
  const [reportType, setReportType] = useState(preferredType(reportTypes));
  const [date, setDate] = useState(today());
  const [branches, setBranches] = useState<Branch[]>([]);
  const [branchId, setBranchId] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ kind: "ok" | "late" | "error"; text: string; issues?: Issue[] } | null>(null);
  const [files, setFiles] = useState<Submission[]>([]);
  const [own, setOwn] = useState<Record<string, Board>>({});
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!isSubmitter) api<Branch[]>("/branches").then((b) => { setBranches(b); setBranchId(b[0]?.id ?? ""); });
  }, [isSubmitter]);

  const refresh = useCallback(() => {
    if (!reportType) return;
    const q = new URLSearchParams({ report_type: reportType, business_date: date });
    api<Submission[]>(`/submissions?${q}`).then(setFiles).catch(() => setFiles([]));
    if (isSubmitter)
      Promise.all(reportTypes.map((rt) =>
        api<Board>(`/status?${new URLSearchParams({ report_type: rt.code, business_date: date })}`)))
        .then((boards) => setOwn(Object.fromEntries(boards.map((b) => [b.report_type, b]))));
  }, [reportType, date, isSubmitter, reportTypes]);

  useEffect(refresh, [refresh]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const file = fileInput.current?.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append("report_type", reportType);
    form.append("business_date", date);
    if (!isSubmitter) form.append("branch_id", branchId);
    form.append("file", file);
    setBusy(true);
    setResult(null);
    try {
      const r = await api<{ late: boolean; processing: Processing; issues: Issue[] }>("/submissions",
                                                                                    { method: "POST", body: form });
      if (r.processing === "rejected")
        setResult({ kind: "error", text: t.resRejected, issues: r.issues.filter((i) => i.severity !== "info") });
      else if (r.processing === "needs_mapping") setResult({ kind: "late", text: t.resNeedsMapping });
      else {
        const text = r.processing === "accepted" ? t.resAccepted : t.receivedOnTime;
        setResult(r.late ? { kind: "late", text: `${t.receivedLate} ${text}` } : { kind: "ok", text });
      }
      fileInput.current!.value = "";
      refresh();
    } catch (err) {
      setResult({ kind: "error", text: serverText(t, err instanceof Error ? err.message : String(err)) });
    } finally {
      setBusy(false);
    }
  }

  if (!reportTypes.length) return <p className="card">{t.noReportTypes}</p>;
  const selected = reportTypes.find((rt) => rt.code === reportType);

  return (
    <div className="stack">
      {isSubmitter && (
        <section className="card">
          <h2>{t.yourStatus}</h2>
          <ul className="own-status">
            {reportTypes.map((rt) => {
              const row = own[rt.code]?.branches[0];
              return (
                <li key={rt.code}>
                  <span>{rt.name} <small>({t.cutoff} {rt.cutoff.slice(0, 5)})</small></span>
                  {row ? <StatusBadge status={row.status} /> : <span className="muted">…</span>}
                </li>
              );
            })}
          </ul>
        </section>
      )}

      <ChatReport branchId={isSubmitter ? null : branchId} onSent={refresh} />
      {isSubmitter && reportTypes.some((rt) => rt.code === "order_memo") && <DsrPage branchId={null} checkIn />}

      <form className="card" onSubmit={submit}>
        <h2>{t.tabUpload}</h2>
        <div className="row">
          <label>
            {t.reportType}
            <select value={reportType} onChange={(e) => { setReportType(e.target.value); rememberType(e.target.value); }}>
              {reportTypes.map((rt) => <option key={rt.code} value={rt.code}>{rt.name}</option>)}
            </select>
          </label>
          <label>
            {t.date}
            <input type="date" value={date} max={today()} required onChange={(e) => setDate(e.target.value)} />
          </label>
          {!isSubmitter && (
            <label>
              {t.branch}
              <select value={branchId} onChange={(e) => setBranchId(e.target.value)}>
                {branches.map((b) => <option key={b.id} value={b.id}>{b.code} · {b.name}</option>)}
              </select>
            </label>
          )}
        </div>
        {selected && <p className="muted">{t.cutoff}: {selected.cutoff.slice(0, 5)} ({selected.timezone})</p>}
        <label>
          {t.file}
          <input ref={fileInput} type="file" required accept=".xlsx,.xls,.csv" />
        </label>
        {result && (
          <div className={`msg ${result.kind}`} role="status">
            {result.text}
            {result.issues && <ul className="issues">{result.issues.map((i, n) => <li key={n}>{issueText(t, i)}</li>)}</ul>}
          </div>
        )}
        <button disabled={busy}>{busy ? t.uploading : t.upload}</button>
      </form>

      <section className="card">
        <h2>{t.todaysFiles}</h2>
        {files.length === 0 ? <p className="muted">{t.noFiles}</p> : (
          <ul className="files">
            {files.map((f) => (
              <li key={f.id}>
                <div>
                  <span>{!isSubmitter && <b>{f.branch} </b>}{f.original_name}</span>{" "}
                  <ProcessingBadge processing={f.processing} />
                  {f.processing === "rejected" && (
                    <ul className="issues">
                      {f.issues.filter((i) => i.severity !== "info").slice(0, 10).map((i, n) => <li key={n}>{issueText(t, i)}</li>)}
                    </ul>
                  )}
                </div>
                <small className="muted">{time(f.received_at)} · {t.via} {f.channel}</small>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
