import { FormEvent, useState } from "react";
import { api } from "./api";
import { serverText, useT } from "./i18n";

interface Answer {
  understood: boolean; kpis?: string[]; kpi_name?: string; kpi_version?: number; unit?: string | null; date?: string;
  scope?: string; status?: "accepted" | "missing" | "not_accepted" | null; value?: string | null; label?: string; source?: string;
}

export function Ask() {
  const t = useT();
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<{ q: string; a?: Answer; error?: string }[]>([]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const question = q.trim();
    if (question.length < 3) return;
    setBusy(true);
    try {
      const a = await api<Answer>("/ai/ask", { method: "POST", body: JSON.stringify({ question }) });
      setHistory([{ q: question, a }, ...history]);
      setQ("");
    } catch (err) {
      setHistory([{ q: question, error: serverText(t, err instanceof Error ? err.message : String(err)) }, ...history]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <section className="card">
        <h2>{t.askTitle}</h2>
        <p className="muted">{t.askHelp}</p>
        <form className="row" onSubmit={submit}>
          <label className="grow">{t.question}
            <input value={q} maxLength={500} placeholder={t.askPlaceholder} onChange={(e) => setQ(e.target.value)} />
          </label>
          <button disabled={busy}>{busy ? t.loading : t.ask}</button>
        </form>
      </section>
      {history.map((h, i) => (
        <section key={i} className="card">
          <p className="muted">“{h.q}”</p>
          {h.error && <p className="msg error">{h.error}</p>}
          {h.a && !h.a.understood && <p>{t.askNotUnderstood} {h.a.kpis?.join(", ")}</p>}
          {h.a?.understood && (
            <>
              <p className="big">
                {h.a.value === null ? <span className="badge missing">{h.a.status === "not_accepted" ? t.notAccepted : t.noData}</span>
                  : `${Number(h.a.value).toLocaleString("en-IN", { maximumFractionDigits: 2 })}${h.a.unit ? ` ${h.a.unit}` : ""}`}
                {" "}<span className="badge on_time">{t.verified}</span>
              </p>
              <p>{h.a.kpi_name} · {h.a.scope === "TOTAL" ? t.scope_total : h.a.scope} · {h.a.date}</p>
              <small className="muted">{t.howFound}: {h.a.source}. {t.askNote}</small>
            </>
          )}
        </section>
      ))}
    </div>
  );
}
