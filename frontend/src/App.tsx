import { Fragment, useCallback, useEffect, useState } from "react";
import { api, ApiError, clearToken, getAiStatus, getToken, Me, ReportType } from "./api";
import { ChangePassword, Login, MfaSetup } from "./Auth";
import { Audit } from "./Audit";
import { Dashboard } from "./Dashboard";
import { Ask } from "./Ask";
import { Dues } from "./Dues";
import { Field } from "./Field";
import { Kpi } from "./Kpi";
import { Masters } from "./Masters";
import { Recon } from "./Recon";
import { Reports } from "./Reports";
import { Setup } from "./Setup";
import { Lang, LangContext, STRINGS } from "./i18n";
import { StatusBoard } from "./StatusBoard";
import { Upload } from "./Upload";

const MFA_ROLES = ["admin", "approver"];

export default function App() {
  const [lang, setLang] = useState<Lang>((localStorage.getItem("mis_lang") as Lang) ?? "bn");
  const [me, setMe] = useState<Me | null>(null);
  const [reportTypes, setReportTypes] = useState<ReportType[]>([]);
  const [tab, setTab] = useState<"board" | "upload" | "masters" | "reports" | "recon" | "dash" | "kpi" | "dues" | "field" | "ask" | "setup" | "audit">("board");
  const [checked, setChecked] = useState(false);
  const [offline, setOffline] = useState(false);
  const t = STRINGS[lang];

  const [aiOn, setAiOn] = useState(false);
  useEffect(() => {
    if (me && me.role !== "submitter" && !me.must_change_password) getAiStatus(true).then((s) => setAiOn(!!s?.server_enabled && s.mode !== "off"));
  }, [me]);
  const reloadTypes = useCallback(() => { api<ReportType[]>("/report-types").then(setReportTypes); }, []);

  const loadMe = useCallback(async () => {
    if (!getToken()) {
      setMe(null);
      setChecked(true);
      return;
    }
    try {
      // Load both before rendering pages: they pick their default report type on mount.
      const user = await api<Me>("/me");
      // a temporary password blocks everything else until it is changed
      if (!user.must_change_password) setReportTypes(await api<ReportType[]>("/report-types"));
      setMe(user);
      if (user.role === "submitter") setTab("upload");
      setOffline(false);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setMe(null);
      else {  // server down or restarting: keep the session and try again, never show the sign-in page for this
        setOffline(true);
        setTimeout(() => loadMe(), 5000);
        return;
      }
    } finally {
      setChecked(true);
    }
  }, []);

  useEffect(() => {
    loadMe();
    const onLogout = () => setMe(null);
    window.addEventListener("mis-logout", onLogout);
    return () => window.removeEventListener("mis-logout", onLogout);
  }, [loadMe]);

  useEffect(() => {
    localStorage.setItem("mis_lang", lang);
    document.documentElement.lang = lang;
  }, [lang]);

  const signOut = () => {
    clearToken();
    setMe(null);
    setTab("board"); // the next person starts on their own default page
  };

  let body;
  if (offline && !me) body = <p className="card narrow msg late" role="status">{t.serverDown}</p>;
  else if (!checked) body = <p className="card narrow">{t.loading}</p>;
  else if (!me) body = <Login onDone={loadMe} />;
  else if (me.must_change_password) body = <ChangePassword onDone={loadMe} />;
  else if (MFA_ROLES.includes(me.role) && !me.mfa) body = <MfaSetup onDone={loadMe} />;
  else if (me.role === "submitter") body = <Upload me={me} reportTypes={reportTypes} />;
  else {
    const canUpload = me.role === "admin" || me.role === "mis_officer";
    const canReports = canUpload || me.role === "approver";
    const hasDues = reportTypes.some((rt) => rt.code === "party_dues");
    const hasMemo = reportTypes.some((rt) => rt.code === "order_memo");
    const tabs = [["board", t.tabBoard, true, t.grpDaily], ["upload", t.tabUpload, canUpload, t.grpDaily], ["masters", t.tabMasters, canUpload, t.grpDaily],
                  ["dash", t.tabDash, true, t.grpAnalysis], ["kpi", t.tabKpi, true, t.grpAnalysis], ["dues", t.tabDues, hasDues, t.grpAnalysis], ["field", t.tabField, hasMemo, t.grpAnalysis], ["ask", t.tabAsk, aiOn, t.grpAnalysis],
                  ["reports", t.tabReports, canReports, t.grpAnalysis], ["recon", t.tabRecon, canReports, t.grpAnalysis],
                  ["setup", t.tabSetup, canUpload, t.grpAdmin], ["audit", t.tabAudit, me.role === "admin", t.grpAdmin]] as const;
    const shown = tabs.filter(([, , ok]) => ok);
    const title = shown.find(([key]) => key === tab)?.[1] ?? t.tabBoard;
    const page = (
      <>
        {tab === "upload" && canUpload ? <Upload me={me} reportTypes={reportTypes} />
          : tab === "masters" && canUpload ? <Masters />
          : tab === "reports" && canReports ? <Reports me={me} reportTypes={reportTypes} />
          : tab === "recon" && canReports ? <Recon me={me} reportTypes={reportTypes} />
          : tab === "dash" ? <Dashboard />
          : tab === "kpi" ? <Kpi me={me} reportTypes={reportTypes} />
          : tab === "dues" && hasDues ? <Dues />
          : tab === "field" && hasMemo ? <Field />
          : tab === "ask" && aiOn ? <Ask />
          : tab === "audit" && me.role === "admin" ? <Audit />
          : tab === "setup" && canUpload ? <Setup me={me} onReportTypesChanged={reloadTypes} onGoto={setTab} />
          : <StatusBoard me={me} reportTypes={reportTypes} />}
      </>
    );
    const roleName = t[`role_${me.role}` as keyof typeof t] as string;
    return (
      <LangContext.Provider value={t}>
        <div className="shell">
          <aside className="sidebar">
            <span className="brand">{t.appName}</span>
            <p className="welcome">{t.welcome}<b>{me.email.split("@")[0]}</b><small>{roleName}</small></p>
            <nav aria-label="sections">
              {shown.map(([key, label, , group], i) => (
                <Fragment key={key}>
                  {group !== shown[i - 1]?.[3] && <span className="nav-group">{group}</span>}
                  <button className={tab === key ? "active" : ""} aria-current={tab === key ? "page" : undefined}
                          onClick={() => setTab(key)}>{label}</button>
                </Fragment>
              ))}
            </nav>
            <div className="side-user">
              <span className="avatar" aria-hidden="true">{me.email.slice(0, 2).toUpperCase()}</span>
              <span className="who"><b title={me.email}>{me.email}</b><small>{roleName}</small></span>
              <div className="side-actions">
                <button className="secondary" lang={lang === "bn" ? "en" : "bn"} onClick={() => setLang(lang === "bn" ? "en" : "bn")}>{t.language}</button>
                <button className="secondary" onClick={signOut}>{t.signOut}</button>
              </div>
            </div>
          </aside>
          <main className="content">
            <header className="page-head">
              <h1>{title}</h1>
              <small>{new Date().toLocaleDateString(lang === "bn" ? "bn-BD" : "en-GB", { day: "numeric", month: "long", year: "numeric" })}</small>
            </header>
            {page}
          </main>
        </div>
      </LangContext.Provider>
    );
  }

  return (
    <LangContext.Provider value={t}>
      <header className="top">
        <span className="brand">{t.appName}</span>
        <div className="top-actions">
          {me && <span className="muted who">{me.email}</span>}
          <button className="secondary" onClick={() => setLang(lang === "bn" ? "en" : "bn")}>{t.language}</button>
          {me && <button className="secondary" onClick={signOut}>{t.signOut}</button>}
        </div>
      </header>
      <main>{body}</main>
    </LangContext.Provider>
  );
}
