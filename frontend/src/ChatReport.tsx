import { FormEvent, useEffect, useRef, useState } from "react";
import { api, FieldSpec, Issue, Processing } from "./api";
import { issueText, serverText, useT } from "./i18n";

interface Draft {
  report_type: string | null; report_name?: string; business_date?: string; fields?: FieldSpec[];
  rows?: Record<string, string>[]; issues?: Issue[]; check?: { row: number; field: string }[];
  from_photo?: boolean; question: string; photos: string[];
}

/** Report by message or photo: the AI fills the report, the sender checks every value, nothing is saved before Send. */
export function ChatReport({ branchId, onSent }: { branchId: string | null; onSent: () => void }) {
  const t = useT();
  const [enabled, setEnabled] = useState(false);
  const [text, setText] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "late" | "error"; text: string; issues?: Issue[] } | null>(null);
  const photoInput = useRef<HTMLInputElement>(null);

  useEffect(() => { api<{ enabled: boolean }>("/chat/enabled").then((r) => setEnabled(r.enabled)).catch(() => {}); }, []);
  if (!enabled) return null;

  async function read(e: FormEvent) {
    e.preventDefault();
    const form = new FormData();
    form.append("text", text);
    if (branchId) form.append("branch_id", branchId);
    for (const f of Array.from(photoInput.current?.files ?? [])) form.append("photos", f);
    setBusy(true); setMsg(null); setDraft(null);
    try {
      const d = await api<Draft>("/chat/read", { method: "POST", body: form });
      if (!d.report_type) setMsg({ kind: "late", text: d.question });
      else setDraft(d);
    } catch (err) {
      setMsg({ kind: "error", text: serverText(t, err instanceof Error ? err.message : String(err)) });
    } finally { setBusy(false); }
  }

  async function send() {
    if (!draft?.report_type) return;
    setBusy(true); setMsg(null);
    try {
      const r = await api<{ late: boolean; processing: Processing; issues: Issue[] }>("/chat/submit", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ branch_id: branchId, report_type: draft.report_type, business_date: draft.business_date,
                               rows: draft.rows, photos: draft.photos, message: text }),
      });
      if (r.processing === "rejected")
        setMsg({ kind: "error", text: t.resRejected, issues: r.issues.filter((i) => i.severity !== "info") });
      else {
        setMsg(r.late ? { kind: "late", text: `${t.receivedLate} ${t.resAccepted}` } : { kind: "ok", text: t.resAccepted });
        setDraft(null); setText("");
        if (photoInput.current) photoInput.current.value = "";
      }
      onSent();
    } catch (err) {
      setMsg({ kind: "error", text: serverText(t, err instanceof Error ? err.message : String(err)) });
    } finally { setBusy(false); }
  }

  const edit = (i: number, field: string, value: string) =>
    setDraft((d) => d && { ...d, rows: d.rows!.map((r, n) => (n === i ? { ...r, [field]: value } : r)) });
  const drop = (i: number) => setDraft((d) => d && { ...d, rows: d.rows!.filter((_, n) => n !== i) });
  const flagged = (i: number, field: string) => !!draft?.check?.some((c) => c.row === i + 1 && c.field === field);

  return (
    <section className="card">
      <h2>{t.chatTitle}</h2>
      <p className="muted">{t.chatHelp}</p>
      <form onSubmit={read} className="stack">
        <label>
          {t.chatMessage}
          <textarea rows={3} value={text} maxLength={4000} placeholder={t.chatExample} onChange={(e) => setText(e.target.value)} />
        </label>
        <label>
          {t.chatPhotos}
          <input ref={photoInput} type="file" multiple accept="image/jpeg,image/png,image/webp" capture="environment" />
        </label>
        <button disabled={busy}>{busy && !draft ? t.chatReading : t.chatRead}</button>
      </form>

      {draft?.rows && (
        <div className="stack chat-draft">
          <p><strong>{draft.report_name}</strong> · {t.date}{" "}
            <input type="date" value={draft.business_date} onChange={(e) => setDraft({ ...draft, business_date: e.target.value })} />
          </p>
          {draft.question && <p className="msg late" role="status">{draft.question}</p>}
          <p className="muted">{draft.from_photo ? t.chatCheckPhoto : t.chatCheckText}</p>
          <div className="table-wrap">
            <table>
              <thead><tr>{draft.fields!.map((f) => <th key={f.name}>{f.label ?? f.name}{f.required ? " *" : ""}</th>)}<th /></tr></thead>
              <tbody>
                {draft.rows.map((r, i) => (
                  <tr key={i}>
                    {draft.fields!.map((f) => (
                      <td key={f.name}>
                        <input className={flagged(i, f.name) ? "check" : undefined} value={r[f.name] ?? ""}
                               aria-label={`${f.label ?? f.name} ${i + 1}`} onChange={(e) => edit(i, f.name, e.target.value)} />
                      </td>
                    ))}
                    <td><button type="button" className="link" onClick={() => drop(i)}>{t.chatRemove}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!!draft.issues?.length && (
            <ul className="issues">{draft.issues.filter((i) => i.severity !== "info").map((i, n) => <li key={n}>{issueText(t, i)}</li>)}</ul>
          )}
          <div className="row">
            <button type="button" disabled={busy || !draft.rows.length} onClick={send}>{busy ? t.uploading : t.chatSend}</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => setDraft(null)}>{t.chatDiscard}</button>
          </div>
        </div>
      )}
      {msg && (
        <div className={`msg ${msg.kind}`} role="status">
          {msg.text}
          {msg.issues && <ul className="issues">{msg.issues.map((i, n) => <li key={n}>{issueText(t, i)}</li>)}</ul>}
        </div>
      )}
    </section>
  );
}
