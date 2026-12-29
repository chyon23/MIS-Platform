import { useEffect, useState } from "react";
import { api } from "./api";
import { serverText, today, useT } from "./i18n";

type Buckets = { d0_30: string; d31_60: string; d61_90: string; d90_plus: string };
interface Ageing {
  as_of: string; overdue_after_days: number; branches: { branch: string; as_of: string }[];
  stale: { branch: string; as_of: string }[]; total: Buckets & { total: string };
  parties: (Buckets & { branch: string; party: string; total: string; oldest_days: number; invoices: number; dsr: string[] })[];
  dsrs: { dsr: string; overdue: string; invoices: number; oldest_days: number;
          items: { branch: string; party: string; invoice_no: string; invoice_date: string; days: number; due: string }[] }[];
}

const KEYS = ["d0_30", "d31_60", "d61_90", "d90_plus"] as const;
const tk = (v: string) => Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 });

export function Dues() {
  const t = useT();
  const [day, setDay] = useState(today());
  const [data, setData] = useState<Ageing | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setError("");
    api<Ageing>(`/dues/ageing?as_of=${day}`).then(setData)
      .catch((e) => { setData(null); setError(serverText(t, e instanceof Error ? e.message : String(e))); });
  }, [day, t]);
  const labels = [t.b0, t.b1, t.b2, t.b3];
  return (
    <div className="stack">
      <section className="card">
        <h2>{t.duesTitle}</h2>
        <p className="muted">{t.duesHelp.replace("{d}", String(data?.overdue_after_days ?? 30))}</p>
        <label>{t.asOf}<input type="date" max={today()} value={day} onChange={(e) => setDay(e.target.value)} /></label>
        {error && <p className="msg error" role="alert">{error}</p>}
        {data && !data.branches.length && <p className="muted">{t.duesNone}</p>}
        {data && data.stale.length > 0 && (
          <p className="msg error">{t.staleDues.replace("{list}", data.stale.map((s) => `${s.branch} (${s.as_of})`).join(", "))}</p>
        )}
      </section>
      {data && data.branches.length > 0 && (
        <div className="stat-row">
          {KEYS.map((k, i) => (
            <div key={k} className="card stat money"><span>{labels[i]}</span>
              <p><b>{tk(data.total[k])}</b><small>{k === "d90_plus" && Number(data.total[k]) > 0 && <i className="dot missing" />}Tk</small></p></div>
          ))}
          <div className="card stat money"><span>{t.totalLabel}</span><p><b>{tk(data.total.total)}</b><small>Tk</small></p></div>
        </div>
      )}
      {data && data.parties.length > 0 && (
        <section className="card">
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t.party}</th><th>{t.branch}</th>{labels.map((l) => <th key={l} className="num">{l}</th>)}
                <th className="num">{t.totalLabel}</th><th className="num">{t.oldest}</th><th>DSR</th></tr></thead>
              <tbody>
                {data.parties.map((p) => (
                  <tr key={`${p.branch}-${p.party}`}>
                    <td>{p.party}</td><td>{p.branch}</td>
                    {KEYS.map((k) => <td key={k} className="num">{Number(p[k]) ? tk(p[k]) : "—"}</td>)}
                    <td className="num"><b>{tk(p.total)}</b></td><td className="num">{p.oldest_days}</td><td>{p.dsr.join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {data && data.dsrs.length > 0 && (
        <section className="card">
          <h2>{t.dsrOverdue}</h2>
          {data.dsrs.map((d) => (
            <details key={d.dsr}>
              <summary><b>{d.dsr}</b>: {tk(d.overdue)} Tk · {d.invoices} {t.invoices} · {t.oldest} {d.oldest_days}</summary>
              <div className="table-wrap">
                <table>
                  <tbody>
                    {d.items.map((i) => (
                      <tr key={`${i.branch}-${i.invoice_no}`}>
                        <td>{i.party}</td><td>{i.invoice_no}</td><td>{i.invoice_date}</td>
                        <td className="num">{i.days}</td><td className="num">{tk(i.due)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          ))}
        </section>
      )}
    </div>
  );
}
