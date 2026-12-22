import { useCallback, useEffect, useState } from "react";
import { api, clearToken, getToken, Me, ReportType } from "./api";
import { Login, MfaSetup } from "./Auth";
import { Masters } from "./Masters";
import { Lang, LangContext, STRINGS } from "./i18n";
import { StatusBoard } from "./StatusBoard";
import { Upload } from "./Upload";

const MFA_ROLES = ["admin", "approver"];

export default function App() {
  const [lang, setLang] = useState<Lang>((localStorage.getItem("mis_lang") as Lang) ?? "bn");
  const [me, setMe] = useState<Me | null>(null);
  const [reportTypes, setReportTypes] = useState<ReportType[]>([]);
  const [tab, setTab] = useState<"board" | "upload" | "masters">("board");
  const [checked, setChecked] = useState(false);
  const t = STRINGS[lang];

  const loadMe = useCallback(async () => {
    if (!getToken()) {
      setMe(null);
      setChecked(true);
      return;
    }
    try {
      // Load both before rendering pages: they pick their default report type on mount.
      const [user, types] = await Promise.all([api<Me>("/me"), api<ReportType[]>("/report-types")]);
      setReportTypes(types);
      setMe(user);
      if (user.role === "submitter") setTab("upload");
    } catch {
      setMe(null);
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
  };

  let body;
  if (!checked) body = <p className="card narrow">{t.loading}</p>;
  else if (!me) body = <Login onDone={loadMe} />;
  else if (MFA_ROLES.includes(me.role) && !me.mfa) body = <MfaSetup onDone={loadMe} />;
  else if (me.role === "submitter") body = <Upload me={me} reportTypes={reportTypes} />;
  else {
    const canUpload = me.role === "admin" || me.role === "mis_officer";
    body = (
      <>
        {canUpload && (
          <nav className="tabs" aria-label="sections">
            <button className={tab === "board" ? "active" : ""} onClick={() => setTab("board")}>{t.tabBoard}</button>
            <button className={tab === "upload" ? "active" : ""} onClick={() => setTab("upload")}>{t.tabUpload}</button>
            <button className={tab === "masters" ? "active" : ""} onClick={() => setTab("masters")}>{t.tabMasters}</button>
          </nav>
        )}
        {tab === "upload" && canUpload ? <Upload me={me} reportTypes={reportTypes} />
          : tab === "masters" && canUpload ? <Masters />
          : <StatusBoard me={me} reportTypes={reportTypes} />}
      </>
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
