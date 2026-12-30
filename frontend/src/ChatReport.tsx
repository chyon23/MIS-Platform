import { FormEvent, useEffect, useRef, useState } from "react";
import { api, FieldSpec, Issue, Processing } from "./api";
import { issueText, serverText, useT } from "./i18n";
import { dropInput, isNetworkError, listInputs, outbox, Queued, saveInput, setOutbox } from "./offline";

interface Credit { party: string; due: string; order: string; old_due: string; old_days: number; limit: string | null; over_limit: boolean; after_order: string }
interface Draft {
  report_type: string | null; report_name?: string; business_date?: string; fields?: FieldSpec[];
  rows?: Record<string, string>[]; issues?: Issue[]; check?: { row: number; field: string }[];
  from_photo?: boolean; from_voice?: boolean; heard?: string; question: string; photos: string[]; sent_before?: string | null; layout?: string;
  by_rules?: boolean; repeat_of?: { memo_no: string; date: string }; earlier_from?: number; base?: string;
}

/** Report by message or photo: the AI fills the report, the sender checks every value, nothing is saved before Send. */
export function ChatReport({ branchId, onSent }: { branchId: string | null; onSent: () => void }) {
  const t = useT();
  const [enabled, setEnabled] = useState(false);
  const [voice, setVoice] = useState(false);
  const [recorder, setRecorder] = useState<MediaRecorder | null>(null);
  const [recording, setRecording] = useState<{ blob: Blob; seconds: number } | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [text, setText] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "late" | "error"; text: string; issues?: Issue[] } | null>(null);
  const photoInput = useRef<HTMLInputElement>(null);
  const [parties, setParties] = useState<string[]>([]);
  const [party, setParty] = useState("");
  const [waiting, setWaiting] = useState<Queued[]>([]);       // inputs saved on the phone while offline
  const [opened, setOpened] = useState<Queued | null>(null);   // the saved input now in the form
  const [unsent, setUnsent] = useState(outbox().length);      // confirmed reports waiting for the network
  const [credit, setCredit] = useState<Credit[]>([]);

  const refreshWaiting = () => listInputs().then(setWaiting).catch(() => {});
  async function flushOutbox() {
    const items = outbox();
    const left = [];
    let refused = 0;
    for (const body of items) {
      try { await api("/chat/submit", { method: "POST", body: JSON.stringify(body) }); }
      catch (err) { if (isNetworkError(err)) left.push(body); else refused++; }  // a refusal is not retried forever
    }
    setOutbox(left); setUnsent(left.length);
    if (refused) setMsg({ kind: "error", text: t.outboxRefused(refused) });
    if (left.length < items.length) onSent();
  }
  useEffect(() => {
    api<{ enabled: boolean; voice: boolean }>("/chat/enabled")
      .then((r) => { setEnabled(r.enabled); setVoice(r.voice && !!navigator.mediaDevices?.getUserMedia); }).catch(() => {});
    api<{ party: string }[]>(`/insights/parties${branchId ? `?branch_id=${branchId}` : ""}`)
      .then((r) => setParties(r.map((p) => p.party))).catch(() => setParties([]));
    refreshWaiting();
    flushOutbox();
    window.addEventListener("online", flushOutbox);
    return () => window.removeEventListener("online", flushOutbox);
  }, [branchId]);
  useEffect(() => {
    if (!recorder) return;
    const id = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [recorder]);
  useEffect(() => { if (recorder?.state === "recording" && elapsed >= 180) recorder.stop(); }, [recorder, elapsed]);  // 3 min max
  useEffect(() => {  // an order memo: the shop's dues against its credit limit, again as quantities change
    if (draft?.report_type !== "order_memo" || !draft.rows?.length) { setCredit([]); return; }
    const id = setTimeout(() => api<Credit[]>("/insights/credit", { method: "POST", body: JSON.stringify({ branch_id: branchId, rows: draft.rows }) })
      .then(setCredit).catch(() => setCredit([])), 400);
    return () => clearTimeout(id);
  }, [draft?.report_type, draft?.rows, branchId]);
  if (!enabled) return null;

  async function startRecording() {
    setMsg(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      const parts: Blob[] = [];
      const started = Date.now();
      rec.ondataavailable = (e) => parts.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((tr) => tr.stop());
        setRecording({ blob: new Blob(parts, { type: rec.mimeType }), seconds: Math.round((Date.now() - started) / 1000) });
        setRecorder(null);
      };
      rec.start();
      setElapsed(0);
      setRecorder(rec);
    } catch {
      setMsg({ kind: "error", text: t.chatMicDenied });
    }
  }

  async function read(e: FormEvent) {
    e.preventDefault();
    const form = new FormData();
    form.append("text", text);
    if (branchId) form.append("branch_id", branchId);
    const photos = [...Array.from(photoInput.current?.files ?? []), ...(opened?.photos ?? [])];
    photos.forEach((f, i) => form.append("photos", f, `photo${i}.${f.type.split("/")[1] ?? "jpg"}`));
    if (recording) form.append("audio", recording.blob, recording.blob.type.includes("ogg") ? "voice.ogg" : recording.blob.type.includes("mp4") ? "voice.m4a" : "voice.webm");
    setBusy(true); setMsg(null); setDraft(null);
    try {
      const d = await api<Draft>("/chat/read", { method: "POST", body: form });
      if (!d.report_type) setMsg({ kind: "late", text: d.question });
      else setDraft(d);
      if (opened?.id) { await dropInput(opened.id); setOpened(null); refreshWaiting(); }
    } catch (err) {
      if (isNetworkError(err) && !opened) {  // no network: keep it on the phone instead of losing it
        await saveInput({ at: new Date().toISOString(), text, branchId, photos, audio: recording?.blob ?? null });
        setText(""); setRecording(null);
        if (photoInput.current) photoInput.current.value = "";
        setMsg({ kind: "late", text: t.offSaved }); refreshWaiting();
      } else setMsg({ kind: "error", text: serverText(t, err instanceof Error ? err.message : String(err)) });
    } finally { setBusy(false); }
  }

  function openWaiting(q: Queued) {
    setOpened(q); setText(q.text); setDraft(null); setMsg(null);
    setRecording(q.audio ? { blob: q.audio, seconds: 0 } : null);
  }

  async function lastOrder() {
    setBusy(true); setMsg(null); setDraft(null);
    try {
      const q = new URLSearchParams({ party, ...(branchId ? { branch_id: branchId } : {}) });
      setDraft(await api<Draft>(`/insights/last-order?${q}`));
    } catch (err) {
      setMsg({ kind: "error", text: serverText(t, err instanceof Error ? err.message : String(err)) });
    } finally { setBusy(false); }
  }

  async function send() {
    if (!draft?.report_type) return;
    setBusy(true); setMsg(null);
    const body = { branch_id: branchId, report_type: draft.report_type, business_date: draft.business_date,
                   rows: draft.rows, photos: draft.photos, message: text, base: draft.base };
    try {
      const r = await api<{ late: boolean; processing: Processing; issues: Issue[] }>("/chat/submit", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      if (r.processing === "rejected")
        setMsg({ kind: "error", text: t.resRejected, issues: r.issues.filter((i) => i.severity !== "info") });
      else {
        const warn = r.issues.filter((i) => i.severity === "warn");  // accepted, but worth a look (e.g. a memo sent before)
        setMsg({ kind: r.late || warn.length ? "late" : "ok", text: r.late ? `${t.receivedLate} ${t.resAccepted}` : t.resAccepted,
                 issues: warn.length ? warn : undefined });
        setDraft(null); setText(""); setRecording(null);
        if (photoInput.current) photoInput.current.value = "";
      }
      onSent();
    } catch (err) {
      if (isNetworkError(err)) {  // confirmed already: it goes by itself when the network is back
        setOutbox([...outbox(), body]); setUnsent(outbox().length);
        setDraft(null); setText(""); setRecording(null);
        if (photoInput.current) photoInput.current.value = "";
        setMsg({ kind: "late", text: t.offQueued });
      } else setMsg({ kind: "error", text: serverText(t, err instanceof Error ? err.message : String(err)) });
    } finally { setBusy(false); }
  }

  const edit = (i: number, field: string, value: string) =>
    setDraft((d) => d && { ...d, rows: d.rows!.map((r, n) => (n === i ? { ...r, [field]: value } : r)) });
  const drop = (i: number) => setDraft((d) => d && { ...d, rows: d.rows!.filter((_, n) => n !== i),
                                                     earlier_from: d.earlier_from !== undefined && i < d.earlier_from ? d.earlier_from - 1 : d.earlier_from });
  const flagged = (i: number, field: string) => !!draft?.check?.some((c) => c.row === i + 1 && c.field === field);
  // a failed check on a cell outranks a hint: red first, then yellow
  const failed = (i: number, field: string) =>
    !!draft?.issues?.some((x) => x.severity !== "info" && x.row === i + 1 && x.field === field);
  const toLook = draft?.rows ? draft.rows.reduce((n, _, i) => n + draft.fields!.filter((f) => failed(i, f.name) || flagged(i, f.name)).length, 0) : 0;

  return (
    <section className="card">
      <h2>{t.chatTitle}</h2>
      <p className="muted">{t.chatHelp}</p>
      {unsent > 0 && <p className="msg late" role="status">{t.offOutbox(unsent)}</p>}
      {waiting.length > 0 && (
        <div className="msg late" role="status">
          {t.offWaiting(waiting.length)}{" "}
          {waiting.map((q) => (
            <button key={q.id} type="button" className="link" disabled={busy} onClick={() => openWaiting(q)}>
              {new Date(q.at).toLocaleTimeString()}{q.text ? ` · ${q.text.slice(0, 24)}` : ""}</button>
          ))}
        </div>
      )}
      {opened && <p className="muted">{t.offOpened(opened.photos.length)}</p>}
      {parties.length > 0 && (
        <div className="row">
          <label>{t.lastOrder}
            <input list="mis-parties" value={party} placeholder={t.lastOrderPick} onChange={(e) => setParty(e.target.value)} />
          </label>
          <datalist id="mis-parties">{parties.map((p) => <option key={p} value={p} />)}</datalist>
          <button type="button" className="secondary" disabled={busy || !party.trim()} onClick={lastOrder}>{t.lastOrderLoad}</button>
        </div>
      )}
      <form onSubmit={read} className="stack">
        <label>
          {t.chatMessage}
          <textarea rows={3} value={text} maxLength={4000} placeholder={t.chatExample} onChange={(e) => setText(e.target.value)} />
        </label>
        <label>
          {t.chatPhotos}
          <input ref={photoInput} type="file" multiple accept="image/jpeg,image/png,image/webp" capture="environment" />
        </label>
        {voice && (
          <div className="row">
            {recorder ? (
              <button type="button" className="secondary" onClick={() => recorder.stop()}>
                {t.chatStop} ({Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, "0")})
              </button>
            ) : recording ? (
              <span>{t.chatRecorded} ({recording.seconds} s){" "}
                <button type="button" className="link" onClick={() => setRecording(null)}>{t.chatRemove}</button></span>
            ) : (
              <button type="button" className="secondary" disabled={busy} onClick={startRecording}>{t.chatRecord}</button>
            )}
          </div>
        )}
        <button disabled={busy || !!recorder}>{busy && !draft ? (recording ? t.chatListening : t.chatReading) : t.chatRead}</button>
      </form>

      {draft?.rows && (
        <div className="stack chat-draft">
          <p><strong>{draft.report_name}</strong> · {t.date}{" "}
            <input type="date" value={draft.business_date} onChange={(e) => setDraft({ ...draft, business_date: e.target.value })} />
          </p>
          {draft.sent_before && <p className="msg error" role="alert">{t.chatSentBefore.replace("{date}", draft.sent_before)}</p>}
          {draft.heard && <p className="muted">{t.chatHeard}: “{draft.heard}”</p>}
          {draft.layout && <p className="muted">{t.chatByLayout(draft.layout)}</p>}
          {draft.by_rules && <p className="muted">{t.chatByRules}</p>}
          {draft.repeat_of && <p className="muted">{t.lastOrderOf(draft.repeat_of.memo_no, draft.repeat_of.date)}</p>}
          {draft.question && <p className="msg late" role="status">{draft.question}</p>}
          {credit.map((c) => (
            <p key={c.party} className="msg error" role="alert">
              {t.creditWarn(c.party, c.due)}{c.over_limit && ` ${t.creditOver(c.limit!, c.after_order)}`}
              {Number(c.old_due) > 0 && ` ${t.creditOld(c.old_days, c.old_due)}`}
            </p>
          ))}
          <p className="muted">{draft.from_photo ? t.chatCheckPhoto : draft.from_voice ? t.chatCheckVoice : t.chatCheckText}</p>
          <p className={toLook ? "msg late" : "msg ok"} role="status">
            {toLook ? t.chatToLook.replace("{n}", String(toLook)) : t.chatNothingFlagged}</p>
          <div className="table-wrap">
            <table>
              <thead><tr>{draft.fields!.map((f) => <th key={f.name}>{f.label ?? f.name}{f.required ? " *" : ""}</th>)}<th /></tr></thead>
              <tbody>
                {draft.rows.map((r, i) => (
                  <tr key={i} className={draft.earlier_from !== undefined && i >= draft.earlier_from ? "earlier" : undefined}>
                    {draft.fields!.map((f) => (
                      <td key={f.name}>
                        <input className={failed(i, f.name) ? "failed" : flagged(i, f.name) ? "check" : undefined} value={r[f.name] ?? ""}
                               aria-label={`${f.label ?? f.name} ${i + 1}`} onChange={(e) => edit(i, f.name, e.target.value)} />
                      </td>
                    ))}
                    <td><button type="button" className="link" onClick={() => drop(i)}>{t.chatRemove}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {draft.earlier_from !== undefined && draft.earlier_from < draft.rows.length && <p className="muted">{t.earlierRows}</p>}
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
