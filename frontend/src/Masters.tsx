import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, download, Issue } from "./api";
import { issueText, serverText, useT } from "./i18n";

type Kind = "skus" | "targets" | "dsr_targets" | "parties" | "beat_plans" | "schemes";
interface UploadResult { saved: boolean; inserted?: number; updated?: number; issues: Issue[] }
interface Sku { code: string; name: string; category: string | null; unit_price: string | null; reorder_level: string | null }
interface Target { branch_code: string; branch_name: string; amount: string | null }

const money = (v: string | null) => (v === null ? "—" : Number(v).toLocaleString("en-IN"));

function UploadBox({ kind, onSaved }: { kind: Kind; onSaved: () => void }) {
  const t = useT();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ kind: string; text: string; issues?: Issue[] } | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const file = input.current?.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    setBusy(true);
    setResult(null);
    try {
      const r = await api<UploadResult>(`/masters/${kind}/upload`, { method: "POST", body: form });
      const shown = r.issues.filter((i) => i.severity !== "info");
      if (r.saved) {
        setResult({ kind: "ok", text: `${t.masterSaved}: ${r.inserted} ${t.added}, ${r.updated} ${t.updated}` });
        input.current!.value = "";
        onSaved();
      } else setResult({ kind: "error", text: t.masterNotSaved, issues: shown });
    } catch (err) {
      setResult({ kind: "error", text: serverText(t, err instanceof Error ? err.message : String(err)) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit}>
      <div className="row">
        <label>
          {t.file}
          <input ref={input} type="file" required accept=".xlsx,.xls,.csv" />
        </label>
        <button disabled={busy}>{busy ? t.uploading : t.upload}</button>
        <button type="button" className="secondary" onClick={() => download(`/masters/${kind}/template`, `${kind}_template.xlsx`)}>
          {t.template}
        </button>
      </div>
      {result && (
        <div className={`msg ${result.kind}`} role="status">
          {result.text}
          {result.issues && <ul className="issues">{result.issues.slice(0, 15).map((i, n) => <li key={n}>{issueText(t, i)}</li>)}</ul>}
        </div>
      )}
    </form>
  );
}

export function Masters() {
  const t = useT();
  const [q, setQ] = useState("");
  const [skus, setSkus] = useState<{ total: number; items: Sku[] }>({ total: 0, items: [] });
  const [month, setMonth] = useState(new Date().toISOString().slice(0, 7));
  const [targets, setTargets] = useState<Target[]>([]);
  const [dsrTargets, setDsrTargets] = useState<{ branch_code: string; dsr: string; amount: string }[]>([]);
  const [parties, setParties] = useState<{ branch_code: string; name: string; credit_limit: string | null }[]>([]);

  const loadSkus = useCallback(() => {
    api<{ total: number; items: Sku[] }>(`/masters/skus?${new URLSearchParams({ q })}`).then(setSkus);
  }, [q]);
  const loadTargets = useCallback(() => {
    api<{ items: Target[] }>(`/masters/targets?${new URLSearchParams({ month })}`).then((r) => setTargets(r.items));
    api<{ items: typeof dsrTargets }>(`/masters/dsr_targets?${new URLSearchParams({ month })}`).then((r) => setDsrTargets(r.items));
  }, [month]);
  const loadParties = useCallback(() => { api<typeof parties>("/masters/parties").then(setParties); }, []);
  useEffect(loadParties, [loadParties]);
  useEffect(loadSkus, [loadSkus]);
  useEffect(loadTargets, [loadTargets]);

  return (
    <div className="stack">
      <section className="card">
        <h2>{t.skuTitle} <small className="muted">({skus.total})</small></h2>
        <p className="muted">{t.skuHelp}</p>
        <UploadBox kind="skus" onSaved={loadSkus} />
        <label>
          {t.search}
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <div className="table-wrap">
          <table>
            <thead><tr><th>{t.skuCode}</th><th>{t.name}</th><th>{t.category}</th><th>{t.unitPrice}</th><th>{t.reorderLevel}</th></tr></thead>
            <tbody>
              {skus.items.map((s) => (
                <tr key={s.code}><td><b>{s.code}</b></td><td>{s.name}</td><td>{s.category ?? "—"}</td><td>{money(s.unit_price)}</td><td>{money(s.reorder_level)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card">
        <h2>{t.targetTitle}</h2>
        <p className="muted">{t.targetHelp}</p>
        <UploadBox kind="targets" onSaved={loadTargets} />
        <label>
          {t.month}
          <input type="month" value={month} onChange={(e) => setMonth(e.target.value)} />
        </label>
        <div className="table-wrap">
          <table>
            <thead><tr><th>{t.colBranch}</th><th>{t.targetAmount}</th></tr></thead>
            <tbody>
              {targets.map((r) => (
                <tr key={r.branch_code} className={r.amount === null ? "missing" : ""}>
                  <td><b>{r.branch_code}</b> <span className="muted">{r.branch_name}</span></td>
                  <td>{r.amount === null ? <span className="badge missing">{t.noTarget}</span> : money(r.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="card">
        <h2>{t.dsrTargetTitle} <small className="muted">({month})</small></h2>
        <p className="muted">{t.dsrTargetHelp}</p>
        <UploadBox kind="dsr_targets" onSaved={loadTargets} />
        {dsrTargets.length > 0 && (
          <div className="table-wrap"><table>
            <thead><tr><th>{t.colBranch}</th><th>DSR</th><th className="num">{t.targetAmount}</th></tr></thead>
            <tbody>{dsrTargets.map((r) => (
              <tr key={`${r.branch_code}-${r.dsr}`}><td>{r.branch_code}</td><td>{r.dsr}</td><td className="num">{money(r.amount)}</td></tr>))}</tbody>
          </table></div>
        )}
      </section>
      <section className="card">
        <h2>{t.partyTitle} <small className="muted">({parties.length})</small></h2>
        <p className="muted">{t.partyHelp}</p>
        <UploadBox kind="parties" onSaved={loadParties} />
        {parties.length > 0 && (
          <div className="table-wrap"><table>
            <thead><tr><th>{t.colBranch}</th><th>{t.party}</th><th className="num">{t.creditLimit}</th></tr></thead>
            <tbody>{parties.map((r) => (
              <tr key={`${r.branch_code}-${r.name}`}><td>{r.branch_code}</td><td>{r.name}</td>
                <td className="num">{r.credit_limit === null ? "—" : money(r.credit_limit)}</td></tr>))}</tbody>
          </table></div>
        )}
      </section>
      <section className="card">
        <h2>{t.beatPlanTitle}</h2>
        <p className="muted">{t.beatPlanHelp}</p>
        <UploadBox kind="beat_plans" onSaved={() => {}} />
      </section>
      <section className="card">
        <h2>{t.schemeMasterTitle}</h2>
        <p className="muted">{t.schemeMasterHelp}</p>
        <UploadBox kind="schemes" onSaved={() => {}} />
      </section>
    </div>
  );
}
