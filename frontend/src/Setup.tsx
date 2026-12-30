import { FormEvent, useCallback, useEffect, useState } from "react";
import { AiStatus, api, Branch, download, FieldSpec, getAiStatus, Issue, Me, ReportType, Role } from "./api";
import { issueText, serverText, today, useT } from "./i18n";
import { Layouts } from "./Layouts";

type Msg = { kind: string; text: string } | null;
interface BranchRow extends Branch { intake_token?: string; intake_address?: string }
interface UserRow {
  id: string; email: string; role: Role; branch_id: string | null; branch_code: string | null;
  is_active: boolean; mfa: boolean; branch_scope: string[] | null; scope_codes: string[] | null; whatsapp: string | null;
  whatsapp_verified: boolean; whatsapp_code: string | null;
}
interface Rule { type: "product" | "sum" | "lte" | "group_total" | "not_seen_before"; fields: string[]; equals: string; severity: "block" | "warn" }
const ruleText = (r: Rule) => (r.type === "lte" ? `${r.fields[0]} ≤ ${r.equals}`
  : r.type === "group_total" ? `Σ ${r.fields[0]} / ${r.fields[1]} = ${r.equals}`
  : r.type === "not_seen_before" ? `${r.fields[0]} ≠ earlier files`
  : `${r.fields.join(r.type === "sum" ? " + " : " × ")} = ${r.equals}`);
interface FullReportType extends ReportType { rules: Rule[]; expected_branches: string[] | null }

const ROLES: Role[] = ["admin", "mis_officer", "approver", "submitter", "viewer"];
const TYPES: FieldSpec["type"][] = ["text", "number", "integer", "date"];

function useAction(onDone: () => void) {
  const t = useT();
  const [msg, setMsg] = useState<Msg>(null);
  async function run(path: string, method: string, body: object, okText: string) {
    setMsg(null);
    try {
      await api(path, { method, body: JSON.stringify(body) });
      setMsg({ kind: "ok", text: okText });
      onDone();
      return true;
    } catch (e) {
      setMsg({ kind: "error", text: serverText(t, e instanceof Error ? e.message : String(e)) });
      return false;
    }
  }
  return { msg, run };
}

const randomPassword = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => "abcdefghjkmnpqrstuvwxyz23456789"[b % 31]).join("");

function Branches() {
  const t = useT();
  const [rows, setRows] = useState<BranchRow[]>([]);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null);
  const load = useCallback(() => { api<BranchRow[]>("/branches").then(setRows); }, []);
  const { msg, run } = useAction(load);
  useEffect(load, [load]);

  async function add(e: FormEvent) {
    e.preventDefault();
    if (await run("/branches", "POST", { code: code.trim(), name: name.trim() }, t.saved)) { setCode(""); setName(""); }
  }

  return (
    <section className="card">
      <h2>{t.branches} <small className="muted">({rows.length})</small></h2>
      <div className="table-wrap">
        <table>
          <thead><tr><th>{t.skuCode}</th><th>{t.name}</th><th>{t.emailIn}</th><th /></tr></thead>
          <tbody>
            {rows.map((b) => (
              <tr key={b.id}>
                <td><b>{b.code}</b></td>
                <td>
                  {editing?.id === b.id
                    ? <input aria-label={t.name} value={editing.name} onChange={(e) => setEditing({ id: b.id, name: e.target.value })} />
                    : b.name}
                </td>
                <td><small className="mono">{b.intake_address ?? (b.intake_token ? `inbox+${b.intake_token}@…` : "—")}</small></td>
                <td>
                  {editing?.id === b.id ? (
                    <button type="button" className="link" onClick={async () => {
                      if (await run(`/branches/${b.id}`, "PATCH", { name: editing.name }, t.saved)) setEditing(null);
                    }}>{t.save}</button>
                  ) : <button type="button" className="link" onClick={() => setEditing({ id: b.id, name: b.name })}>{t.edit}</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <form className="row" onSubmit={add}>
        <label>{t.skuCode}<input required maxLength={50} value={code} onChange={(e) => setCode(e.target.value)} /></label>
        <label>{t.name}<input required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} /></label>
        <button>{t.addBranch}</button>
      </form>
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
    </section>
  );
}

function ScopeEditor({ u, branches, run }: {
  u: UserRow; branches: Branch[]; run: (path: string, method: string, body: object, ok: string) => Promise<boolean>;
}) {
  const t = useT();
  const [all, setAll] = useState(!u.branch_scope);
  const [picked, setPicked] = useState<string[]>(u.branch_scope ?? []);
  return (
    <details>
      <summary>{u.scope_codes ? u.scope_codes.join(", ") : t.allBranches}</summary>
      <label className="inline"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> {t.allBranches}</label>
      {!all && branches.map((b) => (
        <label key={b.id} className="inline">
          <input type="checkbox" checked={picked.includes(b.id)}
                 onChange={(e) => setPicked(e.target.checked ? [...picked, b.id] : picked.filter((x) => x !== b.id))} />
          {b.code}
        </label>
      ))}
      <button type="button" className="secondary" disabled={!all && picked.length === 0}
              onClick={() => run(`/users/${u.id}`, "PATCH", { branch_scope: all ? null : picked }, t.saved)}>{t.save}</button>
    </details>
  );
}

function Users({ me }: { me: Me }) {
  const t = useT();
  const [rows, setRows] = useState<UserRow[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [form, setForm] = useState({ email: "", role: "submitter" as Role, branch_id: "", password: "" });
  const [shownPassword, setShownPassword] = useState<string | null>(null);
  const [emailMsg, setEmailMsg] = useState<{ kind: string; text: string } | null>(null);
  const load = useCallback(() => {
    api<UserRow[]>("/users").then(setRows);
    api<Branch[]>("/branches").then(setBranches);
  }, []);
  const { msg, run } = useAction(load);
  useEffect(load, [load]);

  async function add(e: FormEvent) {
    e.preventDefault();
    const body = { email: form.email.trim(), role: form.role, password: form.password,
                   branch_id: form.role === "submitter" ? form.branch_id : null };
    if (await run("/users", "POST", body, t.saved)) {
      setShownPassword(`${body.email}: ${form.password}`);
      setForm({ ...form, email: "", password: "" });
    }
  }

  async function resetPassword(u: UserRow) {
    const pw = randomPassword();
    if (await run(`/users/${u.id}`, "PATCH", { new_password: pw }, t.saved)) setShownPassword(`${u.email}: ${pw}`);
  }

  return (
    <section className="card">
      <h2>{t.users} <small className="muted">({rows.filter((u) => u.is_active).length} {t.active})</small></h2>
      <div className="table-wrap">
        <table>
          <thead><tr><th>{t.email}</th><th>{t.role}</th><th>{t.branch}</th><th>{t.twoStep}</th><th>{t.access}</th><th /></tr></thead>
          <tbody>
            {rows.map((u) => {
              const self = u.id === me.id;
              return (
                <tr key={u.id} className={u.is_active ? "" : "inactive"}>
                  <td>{u.email}{self && <small className="muted"> ({t.you})</small>}</td>
                  <td>
                    <select aria-label={t.role} value={u.role} disabled={self}
                            onChange={(e) => run(`/users/${u.id}`, "PATCH", e.target.value === "submitter" && !u.branch_id
                              ? { role: "submitter", branch_id: branches[0]?.id } : { role: e.target.value }, t.saved)}>
                      {ROLES.map((r) => <option key={r} value={r}>{t[`role_${r}`]}</option>)}
                    </select>
                  </td>
                  <td>
                    {u.role === "submitter" ? (
                      <select aria-label={t.branch} value={u.branch_id ?? ""}
                              onChange={(e) => run(`/users/${u.id}`, "PATCH", { branch_id: e.target.value }, t.saved)}>
                        {branches.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}
                      </select>
                    ) : null}
                    {u.role === "submitter" && (
                      <input className="phone" aria-label={t.whatsappNo} placeholder={t.whatsappNo} defaultValue={u.whatsapp ?? ""}
                             key={u.whatsapp ?? ""} onBlur={(e) => e.target.value.trim() !== (u.whatsapp ?? "")
                               && run(`/users/${u.id}`, "PATCH", { whatsapp: e.target.value.trim() }, t.saved)} />
                    )}
                    {u.role === "submitter" && u.whatsapp && (
                      <small className={u.whatsapp_verified ? "muted" : "warn-text"}>
                        {u.whatsapp_verified ? t.waVerified : u.whatsapp_code ? t.waCode(u.whatsapp_code) : t.waExpired}
                      </small>
                    )}
                    {u.role === "submitter" ? null : u.role === "viewer" ? <ScopeEditor key={(u.branch_scope ?? []).join()} u={u} branches={branches} run={run} />
                      : <span className="muted">—</span>}
                  </td>
                  <td>{u.mfa ? <span className="badge on_time">{t.on}</span> : <span className="badge pending">{t.off}</span>}</td>
                  <td>
                    <button type="button" className="link" disabled={self}
                            onClick={() => run(`/users/${u.id}`, "PATCH", { is_active: !u.is_active }, t.saved)}>
                      {u.is_active ? t.deactivate : t.activate}
                    </button>
                  </td>
                  <td className="actions-cell">
                    <button type="button" className="link" onClick={() => resetPassword(u)}>{t.resetPassword}</button>
                    {u.mfa && !self && (
                      <button type="button" className="link"
                              onClick={() => run(`/users/${u.id}`, "PATCH", { reset_mfa: true }, t.mfaReset)}>{t.resetTwoStep}</button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="muted">{t.scopeHelp}</p>
      {shownPassword && (
        <p className="msg late" role="status">{t.passwordOnce} <b className="mono">{shownPassword}</b>{" "}
          <button type="button" className="link" onClick={() => setShownPassword(null)}>{t.hide}</button></p>
      )}
      <form className="row" onSubmit={add}>
        <label>{t.email}<input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
        <label>{t.role}
          <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
            {ROLES.map((r) => <option key={r} value={r}>{t[`role_${r}`]}</option>)}
          </select>
        </label>
        {form.role === "submitter" && (
          <label>{t.branch}
            <select required value={form.branch_id} onChange={(e) => setForm({ ...form, branch_id: e.target.value })}>
              <option value="" disabled>—</option>
              {branches.map((b) => <option key={b.id} value={b.id}>{b.code} · {b.name}</option>)}
            </select>
          </label>
        )}
        <label>{t.tempPassword}
          <input required minLength={10} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </label>
        <button type="button" className="secondary" onClick={() => setForm({ ...form, password: randomPassword() })}>{t.generatePw}</button>
        <button>{t.addUser}</button>
      </form>
      <button type="button" className="secondary" onClick={async () => {
        try {
          const r = await api<{ mode: string; to: string }>("/admin/test-email", { method: "POST" });
          setShownPassword(null);
          setEmailMsg({ kind: "ok", text: `${t.testEmailDone} ${r.to} (${r.mode})` });
        } catch (e) {
          setEmailMsg({ kind: "error", text: serverText(t, e instanceof Error ? e.message : String(e)) });
        }
      }}>{t.testEmail}</button>
      {emailMsg && <p className={`msg ${emailMsg.kind}`} role="status">{emailMsg.text}</p>}
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
    </section>
  );
}

function ReportTypes({ onChanged }: { onChanged: () => void }) {
  const t = useT();
  const [types, setTypes] = useState<FullReportType[]>([]);
  const [code, setCode] = useState("");
  const [draft, setDraft] = useState<FullReportType | null>(null);
  const [fresh, setFresh] = useState({ code: "", name: "", cutoff: "10:00" });
  const [branches, setBranches] = useState<Branch[]>([]);
  const load = useCallback(() => {
    api<Branch[]>("/branches").then(setBranches);
    api<FullReportType[]>("/report-types").then((r) => {
      setTypes(r);
      setCode((c) => c || r[0]?.code || "");
    });
    onChanged();
  }, [onChanged]);
  const { msg, run } = useAction(load);
  useEffect(load, [load]);
  useEffect(() => {
    const rt = types.find((x) => x.code === code);
    setDraft(rt ? JSON.parse(JSON.stringify(rt)) : null);
  }, [code, types]);

  if (!draft) {
    return (
      <section className="card">
        <h2>{t.reportTypes}</h2>
        <NewReportType fresh={fresh} setFresh={setFresh} run={run} onCreated={(c) => setCode(c)} />
        {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
      </section>
    );
  }

  const names = draft.fields.map((f) => f.name);
  const setField = (i: number, patch: Partial<FieldSpec>) =>
    setDraft({ ...draft, fields: draft.fields.map((f, j) => (j === i ? { ...f, ...patch } : f)) });
  const rule = draft.rules.find((r) => r.type === "product");  // the editor handles one product check
  const others = draft.rules.filter((r) => r !== rule);
  const setRule = (r: Rule | null) => setDraft({ ...draft, rules: r ? [...others, r] : others });
  const num = (v: string) => (v === "" ? undefined : Number(v));

  async function save() {
    if (!draft) return;
    const ok = await run(`/report-types/${draft.code}`, "PATCH", { name: draft.name, cutoff: draft.cutoff.slice(0, 5),
                                                                   expected_branches: draft.expected_branches }, t.saved);
    if (ok) await run(`/report-types/${draft.code}/fields`, "PUT",
                      { fields: draft.fields, key_fields: draft.key_fields.filter((k) => names.includes(k)), rules: draft.rules }, t.saved);
  }

  return (
    <section className="card">
      <h2>{t.reportTypes}</h2>
      <div className="row">
        <label>{t.reportType}
          <select value={code} onChange={(e) => setCode(e.target.value)}>
            {types.map((rt) => <option key={rt.code} value={rt.code}>{rt.name} ({rt.code})</option>)}
          </select>
        </label>
        <label>{t.name}<input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></label>
        <label>{t.cutoff}<input type="time" value={draft.cutoff.slice(0, 5)} onChange={(e) => setDraft({ ...draft, cutoff: e.target.value })} /></label>
      </div>

      <fieldset className="who">
        <legend>{t.whoSends}</legend>
        <label className="inline">
          <input type="checkbox" checked={draft.expected_branches === null}
                 onChange={(e) => setDraft({ ...draft, expected_branches: e.target.checked ? null : branches.map((b) => b.id) })} />
          {t.allBranches}
        </label>
        {draft.expected_branches !== null && branches.map((b) => (
          <label key={b.id} className="inline">
            <input type="checkbox" checked={draft.expected_branches!.includes(b.id)}
                   onChange={(e) => setDraft({ ...draft, expected_branches: e.target.checked
                     ? [...draft.expected_branches!, b.id] : draft.expected_branches!.filter((x) => x !== b.id) })} />
            {b.code}
          </label>
        ))}
      </fieldset>

      <div className="table-wrap">
        <table className="fields">
          <thead>
            <tr><th>{t.fieldName}</th><th>{t.label}</th><th>{t.type}</th><th>{t.required}</th><th>Min</th><th>Max</th>
              <th>{t.onError}</th><th>{t.skuList}</th><th>{t.key}</th><th /></tr>
          </thead>
          <tbody>
            {draft.fields.map((f, i) => (
              <tr key={i}>
                <td><input aria-label={t.fieldName} value={f.name} pattern="[a-z0-9_]{1,40}"
                           onChange={(e) => setField(i, { name: e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, "_") })} /></td>
                <td><input aria-label={t.label} value={f.label ?? ""} onChange={(e) => setField(i, { label: e.target.value || undefined })} /></td>
                <td>
                  <select aria-label={t.type} value={f.type} onChange={(e) => setField(i, { type: e.target.value as FieldSpec["type"] })}>
                    {TYPES.map((x) => <option key={x} value={x}>{t[`type_${x}`]}</option>)}
                  </select>
                </td>
                <td><input type="checkbox" aria-label={t.required} checked={!!f.required} onChange={(e) => setField(i, { required: e.target.checked })} /></td>
                <td><input aria-label="min" type="number" className="small" disabled={f.type === "text" || f.type === "date"}
                           value={f.min ?? ""} onChange={(e) => setField(i, { min: num(e.target.value) })} /></td>
                <td><input aria-label="max" type="number" className="small" disabled={f.type === "text" || f.type === "date"}
                           value={f.max ?? ""} onChange={(e) => setField(i, { max: num(e.target.value) })} /></td>
                <td>
                  <select aria-label={t.onError} value={f.severity ?? "block"}
                          onChange={(e) => setField(i, { severity: e.target.value as "block" | "warn" })}>
                    <option value="block">{t.sevBlock}</option><option value="warn">{t.sevWarn}</option>
                  </select>
                </td>
                <td><input type="checkbox" aria-label={t.skuList} checked={f.lookup === "sku"} disabled={f.type !== "text"}
                           onChange={(e) => setField(i, { lookup: e.target.checked ? "sku" : undefined } as Partial<FieldSpec>)} /></td>
                <td><input type="checkbox" aria-label={t.key} checked={draft.key_fields.includes(f.name)}
                           onChange={(e) => setDraft({ ...draft, key_fields: e.target.checked
                             ? [...draft.key_fields, f.name] : draft.key_fields.filter((k) => k !== f.name) })} /></td>
                <td><button type="button" className="link" onClick={() => setDraft({ ...draft,
                  fields: draft.fields.filter((_, j) => j !== i), key_fields: draft.key_fields.filter((k) => k !== f.name) })}>{t.remove}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button type="button" className="secondary" onClick={() => setDraft({ ...draft,
        fields: [...draft.fields, { name: `field_${draft.fields.length + 1}`, type: "text" }] })}>{t.addField}</button>

      <h3>{t.ruleTitle}</h3>
      <div className="row">
        <label>
          <span><input type="checkbox" checked={!!rule}
                       onChange={(e) => setRule(e.target.checked ? { type: "product", fields: [names[0] ?? "", names[1] ?? ""],
                         equals: names[2] ?? "", severity: "warn" } : null)} /> {t.ruleOn}</span>
        </label>
        {rule && [0, 1].map((k) => (
          <label key={k}>{k === 0 ? t.factor : "×"}
            <select value={rule.fields[k]} onChange={(e) => setRule({ ...rule, fields: rule.fields.map((x, j) => (j === k ? e.target.value : x)) })}>
              {names.map((n) => <option key={n}>{n}</option>)}
            </select>
          </label>
        ))}
        {rule && (
          <label>=
            <select value={rule.equals} onChange={(e) => setRule({ ...rule, equals: e.target.value })}>
              {names.map((n) => <option key={n}>{n}</option>)}
            </select>
          </label>
        )}
      </div>
      {others.length > 0 && (
        <p className="muted">{t.ruleOthers}: {others.map((r) => <code key={ruleText(r)}>{ruleText(r)} </code>)}</p>
      )}
      <p className="muted">{t.fieldsHelp}</p>
      <button type="button" onClick={save}>{t.save}</button>
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
      <details>
        <summary>{t.newReportType}</summary>
        <NewReportType fresh={fresh} setFresh={setFresh} run={run} onCreated={(c) => setCode(c)} />
      </details>
    </section>
  );
}

function NewReportType({ fresh, setFresh, run, onCreated }: {
  fresh: { code: string; name: string; cutoff: string };
  setFresh: (f: { code: string; name: string; cutoff: string }) => void;
  run: (path: string, method: string, body: object, ok: string) => Promise<boolean>;
  onCreated: (code: string) => void;
}) {
  const t = useT();
  return (
    <form className="row" onSubmit={async (e) => {
      e.preventDefault();
      if (await run("/report-types", "POST", { ...fresh, fields: [], key_fields: [], rules: [] }, t.saved)) {
        onCreated(fresh.code);
        setFresh({ code: "", name: "", cutoff: "10:00" });
      }
    }}>
      <label>{t.skuCode}<input required pattern="[a-z0-9_]{1,40}" placeholder="daily_sales" value={fresh.code}
                               onChange={(e) => setFresh({ ...fresh, code: e.target.value.toLowerCase() })} /></label>
      <label>{t.name}<input required value={fresh.name} onChange={(e) => setFresh({ ...fresh, name: e.target.value })} /></label>
      <label>{t.cutoff}<input type="time" required value={fresh.cutoff} onChange={(e) => setFresh({ ...fresh, cutoff: e.target.value })} /></label>
      <button>{t.create}</button>
    </form>
  );
}

interface ApiKey {
  id: string; name: string; branch_code: string | null; report_types: string[]; created_at: string;
  last_used_at: string | null; revoked_at: string | null; created_by: string | null;
  agent_version: string | null; last_run_at: string | null; last_run_ok: boolean | null; last_error: string | null;
  silent: boolean; silent_hours: number;
}

function Connectors({ onTypesChanged }: { onTypesChanged: () => void }) {
  const t = useT();
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [types, setTypes] = useState<ReportType[]>([]);
  const [form, setForm] = useState({ name: "", branch_id: "", report_types: ["tally_sales", "tally_stock"] });
  const [newKey, setNewKey] = useState<string | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api<ApiKey[]>("/connector/keys").then(setKeys);
    api<Branch[]>("/branches").then((b) => { setBranches(b); setForm((f) => ({ ...f, branch_id: f.branch_id || b[0]?.id || "" })); });
    api<ReportType[]>("/report-types").then(setTypes);
  }, []);
  const { msg, run } = useAction(load);
  useEffect(load, [load]);
  const hasTally = types.some((x) => x.code === "tally_sales");

  async function create(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const body = { ...form, branch_id: form.branch_id || null,
                     report_types: form.report_types.filter((c) => types.some((x) => x.code === c)) };
      const r = await api<{ key: string }>("/connector/keys", { method: "POST", body: JSON.stringify(body) });
      setNewKey(r.key);
      setForm({ ...form, name: "" });
      load();
    } catch (err) {
      setError(serverText(t, err instanceof Error ? err.message : String(err)));  // never retried: a retry could make an unseen key
    }
  }

  return (
    <section className="card">
      <h2>{t.connectors}</h2>
      <p className="muted">{t.connectorsHelp}</p>
      {!hasTally && (
        <button type="button" className="secondary"
                onClick={async () => { if (await run("/connector/tally-setup", "POST", {}, t.tallyTypesMade)) onTypesChanged(); }}>
          {t.makeTallyTypes}
        </button>
      )}
      <div className="table-wrap">
        <table>
          <thead><tr><th>{t.name}</th><th>{t.branch}</th><th>{t.reportTypes}</th><th>{t.lastUsed}</th><th>{t.agentHealth}</th><th /></tr></thead>
          <tbody>
            {keys.map((k) => (
              <tr key={k.id} className={k.revoked_at ? "inactive" : ""}>
                <td>{k.name}</td><td>{k.branch_code ?? <small>{t.allBranches}</small>}</td><td><small>{k.report_types.join(", ")}</small></td>
                <td>{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "—"}</td>
                <td className="agent-health">
                  {k.silent && <span className="badge missing" title={t.agentSilentHelp(k.silent_hours)}>{t.agentSilent}</span>}{" "}
                  {k.last_run_at && (k.last_run_ok
                    ? <small>{t.agentRunOk} {new Date(k.last_run_at).toLocaleString()}</small>
                    : <span className="badge rejected" title={k.last_error ?? ""}>{t.agentRunFailed}</span>)}
                  {k.last_run_ok === false && k.last_error && <><br /><small className="muted">{k.last_error}</small></>}
                  {k.agent_version && <><br /><small className="muted">v{k.agent_version}</small></>}
                </td>
                <td>{k.revoked_at ? <span className="muted">{t.revoked}</span>
                  : <button type="button" className="link" onClick={() => run(`/connector/keys/${k.id}/revoke`, "POST", {}, t.saved)}>{t.revoke}</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {newKey && (
        <p className="msg late" role="status">{t.keyOnce} <b className="mono">{newKey}</b>{" "}
          <button type="button" className="link" onClick={() => setNewKey(null)}>{t.hide}</button></p>
      )}
      <form onSubmit={create}>
        <div className="row">
          <label>{t.name}<input required maxLength={100} placeholder="Gulshan Tally PC" value={form.name}
                                onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <label>{t.branch}
            <select value={form.branch_id} onChange={(e) => setForm({ ...form, branch_id: e.target.value })}>
              {branches.map((b) => <option key={b.id} value={b.id}>{b.code} · {b.name}</option>)}
              <option value="">{t.companyKey}</option>
            </select>
          </label>
        </div>
        {form.branch_id === "" && <p className="muted">{t.companyKeyHelp}</p>}
        <fieldset className="who">
          <legend>{t.mayUpload}</legend>
          {types.map((x) => (
            <label key={x.code} className="inline">
              <input type="checkbox" checked={form.report_types.includes(x.code)}
                     onChange={(e) => setForm({ ...form, report_types: e.target.checked
                       ? [...form.report_types, x.code] : form.report_types.filter((c) => c !== x.code) })} />
              {x.name}
            </label>
          ))}
        </fieldset>
        <button disabled={!form.report_types.some((c) => types.some((x) => x.code === c))}>{t.newKey}</button>
      </form>
      {error && <p className="msg error" role="alert">{error}</p>}
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
    </section>
  );
}

interface Step { key: string; have: number; need: number; done: boolean; missing?: string[] }
type Goto = (tab: "upload" | "masters" | "reports") => void;
// the order a new company is set up in; each step shows the setup section it needs
const WIZARD = ["report_types", "branches", "senders", "masters", "formats", "first_file", "approver", "recipients", "schedule"];

/** Step-by-step setup for a new company. Each step reuses the normal setup section and ticks itself off from
 * the progress check, so the guide never disagrees with the full settings page. */
function Wizard({ me, version, onTypesChanged, onChanged, onGoto }: {
  me: Me; version: number; onTypesChanged: () => void; onChanged: () => void; onGoto: Goto;
}) {
  const t = useT();
  const [steps, setSteps] = useState<Step[]>([]);
  const [at, setAt] = useState<number | null>(null);
  useEffect(() => {
    api<Step[]>("/setup/progress").then((all) => {
      const ordered = WIZARD.map((k) => all.find((x) => x.key === k)).filter((x): x is Step => !!x);
      setSteps(ordered);
      setAt((a) => a ?? Math.max(0, ordered.findIndex((x) => !x.done)));
    });
  }, [version]);
  if (!steps.length || at === null) return null;
  const step = steps[at];
  const done = steps.filter((x) => x.done).length;
  const label = (k: string) => t[`step_${k}` as keyof typeof t] as string;
  const go = (tab: "upload" | "masters" | "reports", text: string) =>
    <button type="button" onClick={() => onGoto(tab)}>{text}</button>;
  const adminOnly = <p className="msg late">{t.wizAdminOnly}</p>;
  const body: Record<string, JSX.Element> = {
    report_types: <BusinessModels onTypesChanged={onTypesChanged} />,
    branches: <><BulkImport me={me} only="branches" onDone={onChanged} /><Branches key={`b${version}`} /></>,
    senders: me.role === "admin" ? <><BulkImport me={me} only="users" onDone={onChanged} /><Users key={`u${version}`} me={me} /></> : adminOnly,
    masters: <p>{go("masters", t.wizGoMasters)}</p>,
    formats: <>
      {!!step.missing?.length && <><p>{t.wizMissing}</p><ul>{step.missing.map((m) => <li key={m}>{m}</li>)}</ul></>}
      <p>{go("upload", t.wizGoUpload)}</p></>,
    first_file: <p>{go("upload", t.wizGoUpload)}</p>,
    approver: me.role === "admin" ? <Users key={`a${version}`} me={me} /> : adminOnly,
    recipients: <p>{go("reports", t.wizGoReports)}</p>,
    schedule: <p>{go("reports", t.wizGoReports)}</p>,
  };
  return (
    <div className="stack">
      <section className="card">
        <h2>{t.wizTitle} <small className="muted">({done}/{steps.length})</small></h2>
        <ol className="wizard-steps">
          {steps.map((x, i) => (
            <li key={x.key} className={`${x.done ? "done" : ""}${i === at ? " current" : ""}`}>
              <button type="button" className="link" aria-current={i === at ? "step" : undefined} onClick={() => setAt(i)}>
                <span aria-hidden="true">{x.done ? "✓" : i + 1}</span> {label(x.key)}
              </button>
            </li>
          ))}
        </ol>
        {done === steps.length && <p className="msg ok" role="status">{t.wizAllDone}</p>}
      </section>
      <section className="card">
        <p className="muted">{t.wizStep.replace("{n}", String(at + 1)).replace("{total}", String(steps.length))}</p>
        <h2>{step.done ? "✓ " : ""}{label(step.key)}
          {step.key === "formats" && <small className="muted"> ({step.have}/{step.need})</small>}</h2>
        <p>{t[`stepHelp_${step.key}` as keyof typeof t] as string}</p>
        <p className="muted">{t[`wizHow_${step.key}` as keyof typeof t] as string}</p>
        <div className="row">
          <button type="button" className="secondary" disabled={at === 0} onClick={() => setAt(at - 1)}>{t.wizBack}</button>
          <button type="button" disabled={at === steps.length - 1} onClick={() => setAt(at + 1)}>{t.wizNext}</button>
        </div>
      </section>
      {body[step.key]}
    </div>
  );
}

interface ImportResult {
  saved: boolean; issues: Issue[]; created?: { code?: string; email?: string; role?: string; password?: string }[];
  updated?: number; skipped?: string[];
}

function BulkImport({ me, onDone, only }: { me: Me; onDone: () => void; only?: "branches" | "users" }) {
  const t = useT();
  const [kind, setKind] = useState<"branches" | "users">(only ?? "branches");
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState("");
  async function send(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setError("");
    setResult(null);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api<ImportResult>(`/setup/${kind}/import`, { method: "POST", body: fd });
      setResult(r);
      if (r.saved) onDone();
    } catch (err) {
      setError(serverText(t, err instanceof Error ? err.message : String(err)));
    }
  }
  function savePasswords() {
    const lines = ["email,role,password", ...(result?.created ?? []).map((u) => `${u.email},${u.role},${u.password}`)];
    const a = Object.assign(document.createElement("a"), {
      href: URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" })), download: "new_users.csv" });
    a.click();
    URL.revokeObjectURL(a.href);
  }
  const users = result?.created?.filter((c) => c.password) ?? [];
  return (
    <section className="card">
      <h2>{t.importTitle}</h2>
      <p className="muted">{t.importHelp}</p>
      <form className="row" onSubmit={send}>
        {!only && <label>{t.importWhat}
          <select value={kind} onChange={(e) => { setKind(e.target.value as "branches" | "users"); setResult(null); }}>
            <option value="branches">{t.branches}</option>
            {me.role === "admin" && <option value="users">{t.users}</option>}
          </select>
        </label>}
        <label>{t.file}<input type="file" accept=".xlsx,.xls,.csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
        <button disabled={!file}>{t.upload}</button>
        <button type="button" className="secondary" onClick={() => download(`/setup/${kind}/template`, `${kind}_template.xlsx`)}>
          {t.template}
        </button>
      </form>
      {error && <p className="msg error" role="alert">{error}</p>}
      {result && !result.saved && <p className="msg error" role="alert">{t.importNothing}</p>}
      {result?.saved && (
        <p className="msg ok" role="status">
          {t.importDone.replace("{created}", String(result.created?.length ?? 0)).replace("{updated}", String(result.updated ?? 0))}
          {result.skipped?.length ? ` ${t.importSkipped} ${result.skipped.join(", ")}` : ""}
        </p>
      )}
      {result && result.issues.length > 0 && <ul className="issues">{result.issues.map((i, n) => <li key={n}>{issueText(t, i)}</li>)}</ul>}
      {users.length > 0 && (
        <div className="msg late">
          <p>{t.importPasswords}</p>
          <button type="button" onClick={savePasswords}>{t.savePasswords}</button>
        </div>
      )}
    </section>
  );
}

interface Model {
  key: "retail" | "distributor" | "garments" | "restaurant"; name: string; applied: boolean;
  report_types: { code: string; name: string; cutoff: string; fields: string[]; head_office: boolean; optional: boolean }[];
  kpis: { code: string; name: string; unit: string | null }[]; masters: string[]; reports: string[]; recons: string[];
}

function BusinessModels({ onTypesChanged }: { onTypesChanged: () => void }) {
  const t = useT();
  const [list, setList] = useState<Model[]>([]);
  const [msg, setMsg] = useState<Msg>(null);
  const load = useCallback(() => { api<Model[]>("/models").then(setList); }, []);
  useEffect(load, [load]);
  async function add(key: string) {
    try {
      const r = await api<{ created: string[] }>(`/models/${key}`, { method: "POST", body: "{}" });
      setMsg({ kind: "ok", text: r.created.length ? t.modelDone.replace("{n}", String(r.created.length)) : t.modelNothing });
      load();
      onTypesChanged();
    } catch (err) {
      setMsg({ kind: "error", text: serverText(t, err instanceof Error ? err.message : String(err)) });
    }
  }
  return (
    <section className="card">
      <h2>{t.models}</h2>
      <p className="muted">{t.modelsHelp}</p>
      {list.map((m) => (
        <details key={m.key} className="model">
          <summary>
            <b>{t[`model_${m.key}`]}</b>{" "}
            {m.applied ? <span className="badge on_time">{t.modelApplied}</span> : <small className="muted">{t[`modelDesc_${m.key}`]}</small>}
          </summary>
          <ul className="plain">
            {m.report_types.map((rt) => (
              <li key={rt.code}>
                <b>{rt.name}</b> <small className="muted">({rt.head_office ? t.modelHeadOffice : rt.optional ? t.modelOptional : t.modelEachBranch}, {t.cutoff} {rt.cutoff})</small>
                <br /><small>{rt.fields.join(" · ")}</small>
              </li>
            ))}
          </ul>
          <p><small><b>KPI:</b> {m.kpis.map((k) => `${k.name}${k.unit ? ` (${k.unit})` : ""}`).join(" · ")}</small></p>
          <p><small><b>{t.modelReports}:</b> {m.reports.map((r) => t[`tpl_${r}` as keyof typeof t] as string).join(" · ")}
            {m.masters.length > 0 && <> · <b>{t.modelMasters}:</b> {m.masters.map((x) => (x === "skus" ? t.modelSkus : t.modelTargets)).join(", ")}</>}
            {m.recons.length > 0 && <> · <b>{t.tabRecon}:</b> {m.recons.join(", ")}</>}</small></p>
          {!m.applied && <button type="button" onClick={() => add(m.key)}>{t.modelAdd}</button>}
        </details>
      ))}
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
    </section>
  );
}

interface FeedKey { id: string; name: string; report_types: string[]; last_used_at: string | null; revoked_at: string | null }

function FeedKeys() {
  const t = useT();
  const [keys, setKeys] = useState<FeedKey[]>([]);
  const [types, setTypes] = useState<ReportType[]>([]);
  const [form, setForm] = useState({ name: "", report_types: [] as string[] });
  const [newKey, setNewKey] = useState<string | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api<FeedKey[]>("/feed/keys").then(setKeys);
    api<ReportType[]>("/report-types").then(setTypes);
  }, []);
  const { msg, run } = useAction(load);
  useEffect(load, [load]);

  async function create(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const r = await api<{ key: string }>("/feed/keys", { method: "POST", body: JSON.stringify(form) });
      setNewKey(r.key);
      setForm({ name: "", report_types: [] });
      load();
    } catch (err) {
      setError(serverText(t, err instanceof Error ? err.message : String(err)));  // never retried: a retry could make an unseen key
    }
  }

  return (
    <section className="card">
      <h2>{t.feedTitle}</h2>
      <p className="muted">{t.feedHelp}</p>
      <p className="muted">{t.feedUrls} <code>/api/feed/kpis.csv?date_from=2026-12-01&amp;date_to=2026-12-31</code>{" "}
        <code>/api/feed/rows.csv?report_type=…&amp;date_from=…&amp;date_to=…</code></p>
      <div className="table-wrap">
        <table>
          <thead><tr><th>{t.name}</th><th>{t.reportTypes}</th><th>{t.lastUsed}</th><th /></tr></thead>
          <tbody>
            {keys.map((k) => (
              <tr key={k.id} className={k.revoked_at ? "inactive" : ""}>
                <td>{k.name}</td><td><small>{k.report_types.join(", ")}</small></td>
                <td>{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "—"}</td>
                <td>{k.revoked_at ? <span className="muted">{t.revoked}</span>
                  : <button type="button" className="link" onClick={() => run(`/feed/keys/${k.id}/revoke`, "POST", {}, t.saved)}>{t.revoke}</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {newKey && (
        <p className="msg late" role="status">{t.feedKeyOnce} <b className="mono">{newKey}</b>{" "}
          <button type="button" className="link" onClick={() => setNewKey(null)}>{t.hide}</button></p>
      )}
      <form onSubmit={create}>
        <label>{t.name}<input required maxLength={100} placeholder="Power BI" value={form.name}
                              onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
        <fieldset className="who">
          <legend>{t.mayRead}</legend>
          {types.map((x) => (
            <label key={x.code} className="inline">
              <input type="checkbox" checked={form.report_types.includes(x.code)}
                     onChange={(e) => setForm({ ...form, report_types: e.target.checked
                       ? [...form.report_types, x.code] : form.report_types.filter((c) => c !== x.code) })} />
              {x.name}
            </label>
          ))}
        </fieldset>
        <button disabled={form.report_types.length === 0}>{t.newKey}</button>
      </form>
      {error && <p className="msg error" role="alert">{error}</p>}
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
    </section>
  );
}

function MorningSummary() {
  const t = useT();
  const [to, setTo] = useState("");
  const [preview, setPreview] = useState("");
  const load = useCallback(() => {
    api<{ summary_to: string[] }>("/setup/summary").then((r) => setTo(r.summary_to.join(", ")));
  }, []);
  const { msg, run } = useAction(load);
  useEffect(load, [load]);
  const emails = to.split(/[,\s]+/).filter(Boolean);
  return (
    <section className="card">
      <h2>{t.summaryTitle}</h2>
      <p className="muted">{t.summaryHelp}</p>
      <div className="row">
        <label className="grow">{t.summaryTo}<input value={to} onChange={(e) => setTo(e.target.value)} placeholder="owner@company.com" /></label>
        <button type="button" onClick={() => run("/setup/summary", "PUT", { summary_to: emails }, t.saved)}>{t.save}</button>
        <button type="button" className="secondary" onClick={() =>
          api<{ subject: string; body: string }>("/setup/summary/preview").then((r) => setPreview(`${r.subject}\n\n${r.body}`))}>
          {t.summaryPreview}
        </button>
      </div>
      {preview && <pre className="preview">{preview}</pre>}
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
    </section>
  );
}

function CompanyData() {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = () => {
    setBusy(true); setError("");
    download("/setup/export", "company-data.zip").catch((e) => setError(e instanceof Error ? e.message : String(e))).finally(() => setBusy(false));
  };
  return (
    <section className="card">
      <h2>{t.exportTitle}</h2>
      <p className="muted">{t.exportHelp}</p>
      <button type="button" className="secondary" disabled={busy} onClick={run}>{busy ? t.exportBusy : t.exportButton}</button>
      {error && <p className="msg error" role="alert">{error}</p>}
    </section>
  );
}

function Retention() {
  const t = useT();
  const [days, setDays] = useState(90);
  const [purged, setPurged] = useState(0);
  const load = useCallback(() => {
    api<{ retention_days: number; purged: number }>("/setup/retention").then((r) => { setDays(r.retention_days); setPurged(r.purged); });
  }, []);
  const { msg, run } = useAction(load);
  useEffect(load, [load]);
  return (
    <section className="card">
      <h2>{t.retentionTitle}</h2>
      <p className="muted">{t.retentionHelp}</p>
      <div className="row">
        <label>{t.retentionDays}<input type="number" min={30} max={3650} value={days} onChange={(e) => setDays(Number(e.target.value))} /></label>
        <button type="button" onClick={() => run("/setup/retention", "PUT", { retention_days: days }, t.saved)}>{t.save}</button>
      </div>
      <p className="muted">{t.retentionPurged.replace("{n}", String(purged))}</p>
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
    </section>
  );
}

function CalendarClose() {
  const t = useT();
  const [closed, setClosed] = useState<string | null>(null);
  const [closeDay, setCloseDay] = useState("");
  const [off, setOff] = useState<number[]>([]);
  const [lines, setLines] = useState("");
  const [lineError, setLineError] = useState("");
  const load = useCallback(() => {
    api<{ weekly_off: number[]; closed_through: string | null; holidays: { day: string; name: string }[] }>("/setup/calendar")
      .then((r) => {
        setClosed(r.closed_through); setCloseDay(r.closed_through ?? ""); setOff(r.weekly_off);
        setLines(r.holidays.map((h) => `${h.day} ${h.name}`.trim()).join("\n"));
      });
  }, []);
  const { msg, run } = useAction(load);
  useEffect(load, [load]);
  function saveDays() {
    setLineError("");
    const holidays: { day: string; name: string }[] = [];
    const rows = lines.split("\n");
    for (let i = 0; i < rows.length; i++) {
      const line = rows[i].trim();
      if (!line) continue;
      const m = /^(\d{4}-\d{2}-\d{2})\s*(.*)$/.exec(line);
      if (!m) { setLineError(t.badHolidayLine.replace("{n}", String(i + 1))); return; }
      holidays.push({ day: m[1], name: m[2].slice(0, 80) });
    }
    run("/setup/calendar", "PUT", { weekly_off: off, holidays }, t.saved);
  }
  return (
    <section className="card">
      <h2>{t.calTitle}</h2>
      <p className="muted">{t.calHelp}</p>
      <div className="row">
        <label>{t.closedThrough}<input type="date" max={today()} value={closeDay} onChange={(e) => setCloseDay(e.target.value)} /></label>
        <button type="button" disabled={!closeDay} onClick={() => run("/setup/period-close", "PUT", { closed_through: closeDay }, t.saved)}>{t.closeSave}</button>
        {closed && <button type="button" className="secondary" onClick={() => run("/setup/period-close", "PUT", { closed_through: null }, t.saved)}>{t.reopen}</button>}
      </div>
      {!closed && <p className="muted">{t.notClosed}</p>}
      <fieldset className="who">
        <legend>{t.weeklyOff}</legend>
        {[1, 2, 3, 4, 5, 6, 7].map((d) => (
          <label key={d} className="inline">
            <input type="checkbox" checked={off.includes(d)}
                   onChange={(e) => setOff(e.target.checked ? [...off, d].sort() : off.filter((x) => x !== d))} />
            {t[`wd${d}` as keyof typeof t] as string}
          </label>
        ))}
      </fieldset>
      <label>{t.holidaysLabel}<textarea rows={5} value={lines} onChange={(e) => setLines(e.target.value)} placeholder="2026-12-16 বিজয় দিবস" /></label>
      <div className="row"><button type="button" onClick={saveDays}>{t.calSave}</button></div>
      {lineError && <p className="msg error" role="alert">{lineError}</p>}
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
    </section>
  );
}

function AiSettings() {
  const t = useT();
  const [status, setStatus] = useState<AiStatus | null>(null);
  const load = useCallback(() => { getAiStatus(true).then(setStatus); }, []);
  const { msg, run } = useAction(load);
  useEffect(load, [load]);
  if (!status) return null;
  return (
    <section className="card">
      <h2>{t.aiTitle}</h2>
      <p className="muted">{t.aiHelp}</p>
      {!status.server_enabled ? <p className="msg late">{t.aiServerOff}</p> : (
        <div className="row">
          <label className="inline">
            <input type="radio" checked={status.mode === "off"} onChange={() => run("/ai/settings", "PUT", { ai_mode: "off" }, t.saved)} />
            {t.aiOff}
          </label>
          <label className="inline">
            <input type="radio" checked={status.mode === "aggregates"}
                   onChange={() => run("/ai/settings", "PUT", { ai_mode: "aggregates" }, t.saved)} />
            {t.aiAggregates}
          </label>
          <label className="inline">
            <input type="radio" checked={status.mode === "content"}
                   onChange={() => run("/ai/settings", "PUT", { ai_mode: "content" }, t.saved)} />
            {t.aiContent}
          </label>
          <small className="muted">{t.model}: {status.model} · {t.aiUse(status.used_today, status.daily_limit, status.used_month, status.monthly_limit)}</small>
        </div>
      )}
      {msg && <p className={`msg ${msg.kind}`} role="status">{msg.text}</p>}
    </section>
  );
}

export function Setup({ me, onReportTypesChanged, onGoto }: { me: Me; onReportTypesChanged: () => void; onGoto: Goto }) {
  const t = useT();
  const [typesVersion, setTypesVersion] = useState(0);  // remounts the sections that list report types
  const typesChanged = () => { setTypesVersion((v) => v + 1); onReportTypesChanged(); };
  const [guide, setGuide] = useState<boolean | null>(null);  // the guide first while a step is still open
  useEffect(() => { api<Step[]>("/setup/progress").then((all) => setGuide((g) => g ?? all.some((x) => !x.done))); }, []);
  if (guide === null) return null;
  const toggle = (
    <div className="row">
      <button type="button" className={guide ? "" : "secondary"} onClick={() => setGuide(true)}>{t.wizGuide}</button>
      <button type="button" className={guide ? "secondary" : ""} onClick={() => setGuide(false)}>{t.wizAll}</button>
    </div>
  );
  if (guide) return (
    <div className="stack">{toggle}
      <Wizard me={me} version={typesVersion} onTypesChanged={typesChanged} onChanged={() => setTypesVersion((v) => v + 1)}
              onGoto={onGoto} />
    </div>
  );
  return (
    <div className="stack">
      {toggle}
      <BulkImport me={me} onDone={() => setTypesVersion((v) => v + 1)} />
      <BusinessModels onTypesChanged={typesChanged} />
      <ReportTypes key={`rt${typesVersion}`} onChanged={onReportTypesChanged} />
      <Branches key={`b${typesVersion}`} />
      {me.role === "admin" && <Users key={`u${typesVersion}`} me={me} />}
      <Layouts key={`l${typesVersion}`} />
      {me.role === "admin" && <Connectors key={`c${typesVersion}`} onTypesChanged={typesChanged} />}
      {me.role === "admin" && <FeedKeys key={`f${typesVersion}`} />}
      {me.role === "admin" && <MorningSummary />}
      <CalendarClose />
      {me.role === "admin" && <Retention />}
      {me.role === "admin" && <CompanyData />}
      {me.role === "admin" && <AiSettings />}
    </div>
  );
}
