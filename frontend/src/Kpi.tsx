import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, Me, ReportType } from "./api";
import { serverText, today, useT } from "./i18n";

type Agg = "sum" | "count" | "avg" | "achievement" | "ratio" | "per" | "distinct" | "per_distinct" | "returns";
interface KpiValue {
  code: string; version: number; name: string; unit: string | null; agg: Agg; total: string | null;
  total_alert: "warn" | "critical" | null;
  pacing?: { projected: string | null; target: string | null; need_per_day: string | null; days_left: number } | null;
  branches: {
    branch_code: string; value: string | null; status: "accepted" | "missing" | "not_accepted"; alert: "warn" | "critical" | null;
    anomaly: { direction: "high" | "low"; z: string; usual: string; basis: "same_weekday" | "recent_days"; points: number } | null;
  }[];
}
interface Threshold {
  id: string; kpi_code: string; op: string; value: string; scope: "branch" | "total"; severity: "warn" | "critical";
  notify: string[]; active: boolean;
}
interface Alert {
  id: string; kpi: string; name: string; branch_code: string; value: string; op: string; limit_value: string;
  severity: "warn" | "critical"; unit: string | null; notified: boolean;
}

const fmt = (v: string | null, unit: string | null) =>
  v === null ? "—" : `${Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 })}${unit ? ` ${unit}` : ""}`;
const ALERT_TONE = { warn: "late", critical: "missing" } as const;

function KpiForm({ reportTypes, onSaved }: { reportTypes: ReportType[]; onSaved: () => void }) {
  const t = useT();
  const [f, setF] = useState({ code: "", name: "", report_type: reportTypes[0]?.code ?? "", agg: "sum" as Agg, field: "", denominator: "", unit: "" });
  const [msg, setMsg] = useState<{ kind: string; text: string } | null>(null);
  const allFields = reportTypes.find((r) => r.code === f.report_type)?.fields ?? [];
  const numeric = allFields.filter((x) => x.type === "number" || x.type === "integer");
  const fieldChoices = f.agg === "distinct" ? allFields : numeric;  // distinct counts any field, e.g. bill numbers
  const denomChoices = f.agg === "per_distinct" ? allFields : numeric;
  const needsDenom = f.agg === "ratio" || f.agg === "per" || f.agg === "per_distinct";
  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      const r = await api<{ version: number }>("/kpis", { method: "POST", body: JSON.stringify({
        ...f, field: f.agg === "count" ? null : f.field || fieldChoices[0]?.name, unit: f.unit || null,
        denominator: needsDenom ? f.denominator || denomChoices[1]?.name || denomChoices[0]?.name : null }) });
      setMsg({ kind: "ok", text: `${t.saved} (${t.version} ${r.version})` });
      onSaved();
    } catch (err) {
      setMsg({ kind: "error", text: serverText(t, err instanceof Error ? err.message : String(err)) });
    }
  }
  return (
    <form onSubmit={submit}>
      <p className="muted">{t.kpiVersionHelp}</p>
      <div className="row">
        <label>{t.skuCode}<input required pattern="[a-z0-9_]{1,40}" placeholder="daily_sales" value={f.code}
                                 onChange={(e) => setF({ ...f, code: e.target.value.toLowerCase() })} /></label>
        <label>{t.name}<input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label>{t.reportType}
          <select value={f.report_type} onChange={(e) => setF({ ...f, report_type: e.target.value, field: "", denominator: "" })}>
            {reportTypes.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
          </select>
        </label>
        <label>{t.calculation}
          <select value={f.agg} onChange={(e) => setF({ ...f, agg: e.target.value as Agg })}>
            {(["sum", "count", "avg", "achievement", "ratio", "per", "distinct", "per_distinct", "returns"] as Agg[]).map((a) => <option key={a} value={a}>{t[`agg_${a}`]}</option>)}
          </select>
        </label>
        {f.agg !== "count" && (
          <label>{t.fieldName}
            <select value={f.field || fieldChoices[0]?.name || ""} onChange={(e) => setF({ ...f, field: e.target.value })}>
              {fieldChoices.map((x) => <option key={x.name}>{x.name}</option>)}
            </select>
          </label>
        )}
        {needsDenom && (
          <label>{t.denominator}
            <select value={f.denominator || denomChoices[1]?.name || denomChoices[0]?.name || ""} onChange={(e) => setF({ ...f, denominator: e.target.value })}>
              {denomChoices.map((x) => <option key={x.name}>{x.name}</option>)}
            </select>
          </label>
        )}
        <label>{t.unitLabel}<input value={f.unit} maxLength={20} placeholder="Tk" onChange={(e) => setF({ ...f, unit: e.target.value })} /></label>
      </div>
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
      <button>{t.save}</button>
    </form>
  );
}

function Thresholds({ kpis, canEdit, onChanged }: { kpis: KpiValue[]; canEdit: boolean; onChanged: () => void }) {
  const t = useT();
  const [list, setList] = useState<Threshold[]>([]);
  const [f, setF] = useState({ kpi_code: kpis[0]?.code ?? "", op: "<", value: "", scope: "branch", severity: "warn", notify: "" });
  const [msg, setMsg] = useState<{ kind: string; text: string } | null>(null);
  const load = useCallback(() => { api<Threshold[]>("/kpis/thresholds").then(setList); }, []);
  useEffect(load, [load]);
  const name = (code: string) => kpis.find((k) => k.code === code)?.name ?? code;

  async function call(path: string, method: string, body: object) {
    setMsg(null);
    try {
      await api(path, { method, body: JSON.stringify(body) });
      load();
      onChanged();
      return true;
    } catch (err) {
      setMsg({ kind: "error", text: serverText(t, err instanceof Error ? err.message : String(err)) });
      return false;
    }
  }

  return (
    <section className="card">
      <h2>{t.thresholds}</h2>
      <div className="table-wrap">
        <table>
          <thead><tr><th>KPI</th><th>{t.condition}</th><th>{t.scopeLabel}</th><th>{t.severity}</th><th>{t.notifyLabel}</th><th /></tr></thead>
          <tbody>
            {list.map((th) => (
              <tr key={th.id} className={th.active ? "" : "inactive"}>
                <td>{name(th.kpi_code)}</td><td>{th.op} {Number(th.value).toLocaleString("en-IN")}</td>
                <td>{t[`scope_${th.scope}`]}</td>
                <td><span className={`badge ${ALERT_TONE[th.severity]}`}>{t[`sev_${th.severity}`]}</span></td>
                <td><small>{th.notify.join(", ") || "—"}</small></td>
                <td>{canEdit && <button type="button" className="link" onClick={() => call(`/kpis/thresholds/${th.id}`, "PATCH", { active: !th.active })}>
                  {th.active ? t.deactivate : t.activate}</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {canEdit && kpis.length > 0 && (
        <form className="row" onSubmit={async (e) => {
          e.preventDefault();
          if (await call("/kpis/thresholds", "POST", { ...f, notify: f.notify.split(/[\s,;]+/).filter(Boolean) })) setF({ ...f, value: "" });
        }}>
          <label>KPI<select value={f.kpi_code} onChange={(e) => setF({ ...f, kpi_code: e.target.value })}>
            {kpis.map((k) => <option key={k.code} value={k.code}>{k.name}</option>)}</select></label>
          <label>{t.condition}<select value={f.op} onChange={(e) => setF({ ...f, op: e.target.value })}>
            {["<", "<=", ">", ">="].map((o) => <option key={o}>{o}</option>)}</select></label>
          <label>{t.value}<input required type="number" step="any" value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} /></label>
          <label>{t.scopeLabel}<select value={f.scope} onChange={(e) => setF({ ...f, scope: e.target.value })}>
            <option value="branch">{t.scope_branch}</option><option value="total">{t.scope_total}</option></select></label>
          <label>{t.severity}<select value={f.severity} onChange={(e) => setF({ ...f, severity: e.target.value })}>
            <option value="warn">{t.sev_warn}</option><option value="critical">{t.sev_critical}</option></select></label>
          <label>{t.notifyLabel}<input placeholder="ops@company.com" value={f.notify} onChange={(e) => setF({ ...f, notify: e.target.value })} /></label>
          <button>{t.addThreshold}</button>
        </form>
      )}
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
    </section>
  );
}

export function Kpi({ me, reportTypes }: { me: Me; reportTypes: ReportType[] }) {
  const t = useT();
  const [date, setDate] = useState(today());
  const [values, setValues] = useState<KpiValue[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [msg, setMsg] = useState<{ kind: string; text: string } | null>(null);
  const isStaff = me.role === "admin" || me.role === "mis_officer";
  const load = useCallback(() => {
    api<KpiValue[]>(`/kpis/values?business_date=${date}`).then(setValues);
    api<Alert[]>(`/kpis/alerts?business_date=${date}`).then(setAlerts);
  }, [date]);
  useEffect(load, [load]);

  async function checkNow() {
    try {
      const r = await api<{ new_alerts: number }>("/kpis/check", { method: "POST", body: JSON.stringify({ business_date: date }) });
      setMsg({ kind: r.new_alerts ? "late" : "ok", text: `${t.newAlerts}: ${r.new_alerts}` });
      load();
    } catch (err) {
      setMsg({ kind: "error", text: serverText(t, err instanceof Error ? err.message : String(err)) });
    }
  }

  return (
    <div className="stack">
      <section className="card">
        <div className="row">
          <label>{t.date}<input type="date" value={date} max={today()} onChange={(e) => setDate(e.target.value)} /></label>
          {isStaff && <button type="button" onClick={checkNow}>{t.checkAlerts}</button>}
        </div>
        <p className="muted">{t.kpiHelp} {t.signalHelp}</p>
        {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
        {alerts.length > 0 && (
          <ul className="alerts">
            {alerts.map((a) => (
              <li key={a.id}>
                <span className={`badge ${ALERT_TONE[a.severity]}`}>{t[`sev_${a.severity}`]}</span>{" "}
                <b>{a.name}</b> · {a.branch_code === "TOTAL" ? t.scope_total : a.branch_code}: {fmt(a.value, a.unit)} ({a.op} {Number(a.limit_value).toLocaleString("en-IN")})
                {a.notified && <small className="muted"> · {t.emailed}</small>}
              </li>
            ))}
          </ul>
        )}
      </section>

      {values.length === 0 && <p className="card muted">{t.noKpis}</p>}
      <div className="kpi-grid">
        {values.map((k) => (
          <section key={k.code} className="card">
            <h2>{k.name} <small className="muted">v{k.version}</small></h2>
            <p className="big">
              {fmt(k.total, k.unit)}{" "}
              {k.total_alert && <span className={`badge ${ALERT_TONE[k.total_alert]}`}>{t[`sev_${k.total_alert}`]}</span>}
            </p>
            {k.pacing?.projected && (() => { const tk = (v: string | null) => fmt(v === null ? null : String(Math.round(Number(v))), "Tk"); return (
              <p className="muted">
                {t.paceProjected} <b>{tk(k.pacing.projected)}</b>
                {k.pacing.target && <> · {t.paceTarget} {tk(k.pacing.target)}</>}
                {k.pacing.need_per_day && k.pacing.days_left > 0 && <> · {t.paceNeed} <b>{tk(k.pacing.need_per_day)}</b> ({k.pacing.days_left} {t.paceDaysLeft})</>}
              </p>
            ); })()}
            <table>
              <tbody>
                {k.branches.map((b) => (
                  <tr key={b.branch_code} className={b.alert === "critical" ? "missing" : b.alert ? "late" : ""}>
                    <td><b>{b.branch_code}</b></td>
                    <td>{b.status === "accepted" ? fmt(b.value, k.unit)
                      : <span className="badge pending">{b.status === "missing" ? t.missing : t.notAccepted}</span>}</td>
                    <td>
                      {b.alert && <span className={`badge ${ALERT_TONE[b.alert]}`}>{t[`sev_${b.alert}`]}</span>}
                      {b.anomaly && (
                        <span className="badge signal"
                              title={`${t.usual} ${fmt(b.anomaly.usual, k.unit)} · ${t[`basis_${b.anomaly.basis}`]} (${b.anomaly.points})`}>
                          {b.anomaly.direction === "high" ? "↑" : "↓"} {t[`signal_${b.anomaly.direction}`]}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        ))}
      </div>

      <Thresholds kpis={values} canEdit={isStaff} onChanged={load} />
      {isStaff && (
        <section className="card">
          <details>
            <summary>{t.newKpi}</summary>
            <KpiForm reportTypes={reportTypes} onSaved={load} />
          </details>
        </section>
      )}
    </div>
  );
}
