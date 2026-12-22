import { useEffect, useState } from "react";
import { api, FieldSpec, getAiStatus, Issue, Processing } from "./api";
import { issueText, serverText, useT } from "./i18n";

interface Preview {
  branch_id: string; branch_code: string; report_type: string; processing: Processing; issues: Issue[];
  fields: FieldSpec[]; sheets: string[]; sheet: string; header_row: number; headers: string[];
  rows: unknown[][]; total_rows: number; suggested: Record<string, string>;
  current_mapping: { version: number; columns: Record<string, string> } | null;
}

export function Mapping({ submissionId, onClose }: { submissionId: string; onClose: () => void }) {
  const t = useT();
  const [sheet, setSheet] = useState<string | null>(null);
  const [headerRow, setHeaderRow] = useState<number | null>(null);
  const [p, setP] = useState<Preview | null>(null);
  const [columns, setColumns] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<{ kind: string; text: string } | null>(null);
  const [aiOn, setAiOn] = useState(false);
  const [hints, setHints] = useState<Record<string, string>>({});
  useEffect(() => { getAiStatus().then((s) => setAiOn(!!s?.server_enabled && s.mode === "aggregates")); }, []);

  async function suggest() {
    if (!p) return;
    setMessage(null);
    try {
      const r = await api<{ suggestions: Record<string, { column: string; confidence: string }> }>("/ai/mapping-suggest", {
        method: "POST", body: JSON.stringify({ submission_id: submissionId, sheet: p.sheet, header_row: p.header_row }) });
      const filled = { ...columns };
      for (const [field, s] of Object.entries(r.suggestions)) if (!filled[field]) filled[field] = s.column;  // never overwrite a choice
      setColumns(filled);
      setHints(Object.fromEntries(Object.entries(r.suggestions).map(([f, s]) => [f, s.confidence])));
      setMessage({ kind: "late", text: t.aiHintNote });
    } catch (e) {
      setMessage({ kind: "error", text: serverText(t, e instanceof Error ? e.message : String(e)) });
    }
  }

  useEffect(() => {
    const q = new URLSearchParams();
    if (sheet) q.set("sheet", sheet);
    if (headerRow) q.set("header_row", String(headerRow));
    api<Preview>(`/submissions/${submissionId}/preview?${q}`)
      .then((data) => {
        setP(data);
        // keep the saved mapping where its columns still exist in this file, fill the rest from suggestions
        const saved = data.current_mapping?.columns ?? {};
        setColumns(Object.fromEntries(data.fields.map((f) => {
          const pick = [saved[f.name], data.suggested[f.name]].find((c) => c && data.headers.includes(c));
          return [f.name, pick ?? ""];
        })));
      })
      .catch((e) => setMessage({ kind: "error", text: serverText(t, e.message) }));
  }, [submissionId, sheet, headerRow, t]);

  async function save() {
    if (!p) return;
    setMessage(null);
    try {
      const r = await api<{ version: number; reprocessed: { processing: Processing }[] }>("/mappings", {
        method: "POST",
        body: JSON.stringify({ branch_id: p.branch_id, report_type: p.report_type, sheet: p.sheet,
                               header_row: p.header_row, columns }),
      });
      const counts = r.reprocessed.reduce((acc, x) => ({ ...acc, [x.processing]: (acc[x.processing] ?? 0) + 1 }),
                                          {} as Record<string, number>);
      const detail = Object.entries(counts).map(([k, n]) => `${t[`p_${k}` as keyof typeof t] ?? k}: ${n}`).join(", ");
      setMessage({ kind: "ok", text: `${t.mapSaved} ${r.version}. ${r.reprocessed.length} ${t.reprocessed}${detail ? ` (${detail})` : ""}` });
    } catch (e) {
      setMessage({ kind: "error", text: serverText(t, e instanceof Error ? e.message : String(e)) });
    }
  }

  if (!p) return <section className="card">{message ? <p className={`msg ${message.kind}`}>{message.text}</p> : t.loading}</section>;
  const missingRequired = p.fields.some((f) => f.required && !columns[f.name]);

  return (
    <div className="stack">
      <section className="card">
        <div className="row spread">
          <h2>{t.mapTitle} {p.branch_code} · {p.report_type}</h2>
          <button type="button" className="secondary" onClick={onClose}>{t.back}</button>
        </div>
        {p.issues.filter((i) => i.severity !== "info").length > 0 && (
          <ul className="issues">{p.issues.slice(0, 5).map((i, n) => <li key={n}>{issueText(t, i)}</li>)}</ul>
        )}
        <div className="row">
          <label>
            {t.sheet}
            <select value={p.sheet} onChange={(e) => { setSheet(e.target.value); setHeaderRow(null); }}>
              {p.sheets.map((s) => <option key={s}>{s}</option>)}
            </select>
          </label>
          <label>
            {t.headerRow}
            <input type="number" min={1} max={p.total_rows} value={p.header_row}
                   onChange={(e) => setHeaderRow(Math.max(1, Number(e.target.value) || 1))} />
          </label>
        </div>

        <table className="mapping">
          <thead><tr><th>{t.field}</th><th>{t.sourceColumn}</th></tr></thead>
          <tbody>
            {p.fields.map((f) => (
              <tr key={f.name}>
                <td>
                  <b>{f.label ?? f.name}</b> <small className="muted">{f.name}{f.required ? ` · ${t.required}` : ""}</small>
                  {hints[f.name] && <span className={`badge ${hints[f.name] === "high" ? "on_time" : "late"}`}>AI · {t[`conf_${hints[f.name]}` as "conf_high"]}</span>}
                </td>
                <td>
                  <select aria-label={f.label ?? f.name} value={columns[f.name] ?? ""}
                          onChange={(e) => setColumns({ ...columns, [f.name]: e.target.value })}>
                    <option value="">{t.notInFile}</option>
                    {p.headers.map((h) => <option key={h} value={h}>{h}</option>)}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {message && <p className={`msg ${message.kind}`} role="status">{message.text}</p>}
        <div className="row actions">
          <button type="button" onClick={save} disabled={missingRequired}>{t.saveMapping}</button>
          {aiOn && <button type="button" className="secondary" onClick={suggest}>{t.aiSuggest}</button>}
        </div>
      </section>

      <section className="card">
        <h2>{t.previewOf}</h2>
        <div className="table-wrap">
          <table className="preview">
            <tbody>
              {p.rows.map((r, i) => (
                <tr key={i} className={i + 1 === p.header_row ? "header-row" : i + 1 < p.header_row ? "above" : ""}
                    onClick={() => setHeaderRow(i + 1)}>
                  <th>{i + 1}</th>
                  {r.map((c, j) => <td key={j}>{c === null ? "" : String(c)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
