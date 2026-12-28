// Paper layouts: mark the boxes of a company's invoice or memo form once, on a sample photo. Later photos of that
// form are read by our own OCR service from those boxes, with no AI and no cost (see backend/app/layouts.py).
import { FormEvent, MouseEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, ReportType } from "./api";
import { serverText, useT } from "./i18n";

type Box = [number, number, number, number];  // x, y, w, h as fractions of the sample's width and height
interface Mark { kind: "field" | "table" | "column"; name: string; box: Box; after?: string; before?: string }
interface Layout { id: string; name: string; report_type: string; created_at: string }
interface Reading { template: string | null; inliers: number; rows?: Record<string, string>[]; unclear?: { row: number; field: string }[] }

function spec(marks: Mark[], stopWords: string, stopColumn: string, stopField: string) {
  const table = marks.find((m) => m.kind === "table");
  return {
    fields: marks.filter((m) => m.kind === "field").map(({ name, box, after, before }) =>
      ({ name, box, ...(after ? { after } : {}), ...(before ? { before } : {}) })),
    ...(table ? { table: {
      box: table.box,
      columns: marks.filter((m) => m.kind === "column").map((m) => ({ name: m.name, x0: m.box[0], x1: m.box[0] + m.box[2] })),
      stop_words: stopWords.split(",").map((s) => s.trim()).filter(Boolean),
      ...(stopColumn ? { stop_column: stopColumn } : {}), ...(stopField ? { stop_field: stopField } : {}),
    } } : {}),
    first_row_only: stopField ? [stopField] : [],
  };
}

function Marker({ src, marks, onAdd }: { src: string; marks: Mark[]; onAdd: (b: Box) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<{ x: number; y: number; x2: number; y2: number } | null>(null);
  const at = (e: MouseEvent) => {
    const r = ref.current!.getBoundingClientRect();
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
  };
  const style = (b: Box) => ({ left: `${b[0] * 100}%`, top: `${b[1] * 100}%`, width: `${b[2] * 100}%`, height: `${b[3] * 100}%` });
  return (
    <div ref={ref} className="layout-marker"
         onMouseDown={(e) => { e.preventDefault(); const p = at(e); setDrag({ ...p, x2: p.x, y2: p.y }); }}
         onMouseMove={(e) => { if (drag) { const p = at(e); setDrag({ ...drag, x2: p.x, y2: p.y }); } }}
         onMouseUp={() => {
           if (drag) {
             const b: Box = [Math.min(drag.x, drag.x2), Math.min(drag.y, drag.y2), Math.abs(drag.x2 - drag.x), Math.abs(drag.y2 - drag.y)];
             if (b[2] > 0.01 && b[3] > 0.005) onAdd(b);
           }
           setDrag(null);
         }}>
      <img src={src} alt="" draggable={false} />
      {marks.map((m, i) => <div key={i} className={`mark ${m.kind}`} style={style(m.box)}><span>{m.name || m.kind}</span></div>)}
      {drag && <div className="mark drawing" style={style([Math.min(drag.x, drag.x2), Math.min(drag.y, drag.y2),
                                                         Math.abs(drag.x2 - drag.x), Math.abs(drag.y2 - drag.y)])} />}
    </div>
  );
}

function TryPhoto({ layout, fields }: { layout: Layout; fields: string[] }) {
  const t = useT();
  const [result, setResult] = useState<Reading | null>(null);
  const [error, setError] = useState("");
  async function send(file: File) {
    setError("");
    setResult(null);
    const fd = new FormData();
    fd.append("photo", file);
    try {
      setResult(await api<Reading>(`/layouts/${layout.id}/try`, { method: "POST", body: fd }));
    } catch (err) {
      setError(serverText(t, err instanceof Error ? err.message : String(err)));
    }
  }
  const cols = fields.filter((f) => result?.rows?.some((r) => r[f]));
  const unsure = new Set((result?.unclear ?? []).map((u) => `${u.row}:${u.field}`));
  return (
    <div>
      <label className="inline">{t.layoutTry} <input type="file" accept="image/png,image/jpeg,image/webp"
                                                     onChange={(e) => e.target.files?.[0] && send(e.target.files[0])} /></label>
      {error && <p className="msg error" role="alert">{error}</p>}
      {result && !result.template && <p className="msg late">{t.layoutNoMatch}</p>}
      {result?.rows && (
        <div className="table-wrap"><table>
          <thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>{result.rows.map((r, i) => (
            <tr key={i}>{cols.map((c) => <td key={c} className={unsure.has(`${i + 1}:${c}`) ? "check" : ""}>{r[c]}</td>)}</tr>
          ))}</tbody>
        </table></div>
      )}
    </div>
  );
}

export function Layouts() {
  const t = useT();
  const [layouts, setLayouts] = useState<Layout[]>([]);
  const [types, setTypes] = useState<ReportType[]>([]);
  const [name, setName] = useState("");
  const [type, setType] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [src, setSrc] = useState("");
  const [marks, setMarks] = useState<Mark[]>([]);
  const [kind, setKind] = useState<Mark["kind"]>("field");
  const [field, setField] = useState("");
  const [after, setAfter] = useState("");
  const [before, setBefore] = useState("");
  const [stopWords, setStopWords] = useState("Total, মোট");
  const [stopColumn, setStopColumn] = useState("");
  const [stopField, setStopField] = useState("");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api<Layout[]>("/layouts").then(setLayouts);
    api<ReportType[]>("/report-types").then((all) => { setTypes(all); setType((x) => x || all[0]?.code || ""); });
  }, []);
  useEffect(load, [load]);
  useEffect(() => { if (!file) return setSrc(""); const u = URL.createObjectURL(file); setSrc(u); return () => URL.revokeObjectURL(u); }, [file]);
  const fields = types.find((x) => x.code === type)?.fields.map((f) => f.name) ?? [];
  const columns = marks.filter((m) => m.kind === "column").map((m) => m.name);

  function add(box: Box) {
    if (kind === "table") return setMarks([...marks.filter((m) => m.kind !== "table"), { kind, name: "", box }]);
    if (!field) return setError(t.layoutPickField);
    setError("");
    setMarks([...marks, { kind, name: field, box, ...(kind === "field" && after ? { after } : {}),
                          ...(kind === "field" && before ? { before } : {}) }]);
  }
  async function save(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setError("");
    setMsg("");
    const fd = new FormData();
    fd.append("name", name);
    fd.append("report_type", type);
    fd.append("spec", JSON.stringify(spec(marks, stopWords, stopColumn, stopField)));
    fd.append("sample", file);
    try {
      await api("/layouts", { method: "POST", body: fd });
      setMsg(t.saved);
      setName(""); setFile(null); setMarks([]);
      load();
    } catch (err) {
      setError(serverText(t, err instanceof Error ? err.message : String(err)));
    }
  }
  async function remove(id: string) {
    await api(`/layouts/${id}`, { method: "DELETE" });
    load();
  }

  return (
    <section className="card">
      <h2>{t.layouts}</h2>
      <p className="muted">{t.layoutsHelp}</p>
      {layouts.map((l) => (
        <div key={l.id} className="layout-item">
          <b>{l.name}</b> <small className="muted">{l.report_type}</small>{" "}
          <button type="button" className="link" onClick={() => remove(l.id)}>{t.remove}</button>
          <TryPhoto layout={l} fields={types.find((x) => x.code === l.report_type)?.fields.map((f) => f.name) ?? []} />
        </div>
      ))}
      <form onSubmit={save}>
        <h3>{t.layoutNew}</h3>
        <div className="row">
          <label>{t.name}<input required maxLength={80} value={name} onChange={(e) => setName(e.target.value)}
                                placeholder="ABC Traders invoice" /></label>
          <label>{t.reportType}<select value={type} onChange={(e) => { setType(e.target.value); setMarks([]); }}>
            {types.map((x) => <option key={x.code} value={x.code}>{x.name}</option>)}</select></label>
          <label>{t.layoutSample}<input type="file" accept="image/png,image/jpeg,image/webp" required
                                        onChange={(e) => { setFile(e.target.files?.[0] ?? null); setMarks([]); }} /></label>
        </div>
        {src && <>
          <p className="muted">{t.layoutDrawHelp}</p>
          <div className="row">
            <label>{t.layoutBoxKind}<select value={kind} onChange={(e) => setKind(e.target.value as Mark["kind"])}>
              <option value="field">{t.layoutKindField}</option>
              <option value="table">{t.layoutKindTable}</option>
              <option value="column">{t.layoutKindColumn}</option>
            </select></label>
            {kind !== "table" && <label>{t.field}<select value={field} onChange={(e) => setField(e.target.value)}>
              <option value="">—</option>{fields.map((f) => <option key={f}>{f}</option>)}</select></label>}
            {kind === "field" && <>
              <label>{t.layoutAfter}<input value={after} maxLength={40} onChange={(e) => setAfter(e.target.value)} placeholder="Memo No" /></label>
              <label>{t.layoutBefore}<input value={before} maxLength={40} onChange={(e) => setBefore(e.target.value)} placeholder="Date" /></label>
            </>}
          </div>
          <Marker src={src} marks={marks} onAdd={add} />
          <ul className="layout-marks">
            {marks.map((m, i) => (
              <li key={i}>{m.kind === "table" ? t.layoutKindTable : `${m.kind === "column" ? t.layoutKindColumn : t.layoutKindField}: ${m.name}`}
                {m.after ? ` (${t.layoutAfter} "${m.after}")` : ""}{m.before ? ` (${t.layoutBefore} "${m.before}")` : ""}{" "}
                <button type="button" className="link" onClick={() => setMarks(marks.filter((_, k) => k !== i))}>{t.remove}</button></li>
            ))}
          </ul>
          {marks.some((m) => m.kind === "table") && (
            <div className="row">
              <label>{t.layoutStopWords}<input value={stopWords} onChange={(e) => setStopWords(e.target.value)} /></label>
              <label>{t.layoutStopColumn}<select value={stopColumn} onChange={(e) => setStopColumn(e.target.value)}>
                <option value="">—</option>{columns.map((c) => <option key={c}>{c}</option>)}</select></label>
              <label>{t.layoutStopField}<select value={stopField} onChange={(e) => setStopField(e.target.value)}>
                <option value="">—</option>{fields.map((f) => <option key={f}>{f}</option>)}</select></label>
            </div>
          )}
          <button disabled={!marks.length || !name}>{t.layoutSave}</button>
        </>}
      </form>
      {msg && <p className="msg ok" role="status">{msg}</p>}
      {error && <p className="msg error" role="alert">{error}</p>}
    </section>
  );
}
