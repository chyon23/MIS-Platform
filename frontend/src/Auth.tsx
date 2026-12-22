import qrcode from "qrcode-generator";
import { FormEvent, useEffect, useState } from "react";
import { api, ApiError, setToken } from "./api";
import { serverText, useT } from "./i18n";

export function Login({ onDone }: { onDone: () => void }) {
  const t = useT();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [needCode, setNeedCode] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await api<{ token: string }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password, totp: needCode ? code : null }),
      });
      setToken(r.token);
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.message === "TOTP code required") setNeedCode(true);
      else setError(serverText(t, err instanceof Error ? err.message : String(err)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card narrow" onSubmit={submit}>
      <h1>{t.signIn}</h1>
      <label>
        {t.email}
        <input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
      </label>
      <label>
        {t.password}
        <input type="password" autoComplete="current-password" required value={password}
               onChange={(e) => setPassword(e.target.value)} />
      </label>
      {needCode && (
        <label>
          {t.code}
          <input inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" required autoFocus value={code}
                 onChange={(e) => setCode(e.target.value.trim())} />
        </label>
      )}
      {error && <p className="msg error" role="alert">{error}</p>}
      <button disabled={busy}>{t.signIn}</button>
    </form>
  );
}

export function MfaSetup({ onDone }: { onDone: () => void }) {
  const t = useT();
  const [secret, setSecret] = useState("");
  const [qr, setQr] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ secret: string; otpauth_uri: string }>("/auth/totp/setup", { method: "POST" })
      .then((r) => {
        setSecret(r.secret);
        const code = qrcode(0, "M");
        code.addData(r.otpauth_uri);
        code.make();
        setQr(code.createSvgTag({ cellSize: 4, margin: 2 }));  // SVG made by the library from our own URI
      })
      .catch((e) => setError(e.message));
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const r = await api<{ token: string }>("/auth/totp/enable", { method: "POST", body: JSON.stringify({ code }) });
      setToken(r.token);
      onDone();
    } catch (err) {
      setError(serverText(t, err instanceof Error ? err.message : String(err)));
    }
  }

  return (
    <form className="card narrow" onSubmit={submit}>
      <h1>{t.mfaTitle}</h1>
      <p>{t.mfaHelp}</p>
      {qr && <div className="qr" aria-label={t.scanQr} dangerouslySetInnerHTML={{ __html: qr }} />}
      {qr && <p className="muted">{t.scanQr}</p>}
      <p className="secret" aria-label="setup key">{secret ? secret.match(/.{1,4}/g)!.join(" ") : t.loading}</p>
      <label>
        {t.code}
        <input inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" required value={code}
               onChange={(e) => setCode(e.target.value.trim())} />
      </label>
      {error && <p className="msg error" role="alert">{error}</p>}
      <button disabled={!secret}>{t.mfaConfirm}</button>
    </form>
  );
}


export function ChangePassword({ onDone }: { onDone: () => void }) {
  const t = useT();
  const [f, setF] = useState({ current: "", next: "", again: "" });
  const [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (f.next !== f.again) return setError(t.passwordsDiffer);
    try {
      await api("/auth/password", { method: "POST", body: JSON.stringify({ current_password: f.current, new_password: f.next }) });
      onDone();
    } catch (err) {
      setError(serverText(t, err instanceof Error ? err.message : String(err)));
    }
  }
  return (
    <form className="card narrow" onSubmit={submit}>
      <h1>{t.newPasswordTitle}</h1>
      <p className="muted">{t.newPasswordHelp}</p>
      <label>{t.currentPassword}<input type="password" required autoComplete="current-password" value={f.current}
                                       onChange={(e) => setF({ ...f, current: e.target.value })} /></label>
      <label>{t.newPassword}<input type="password" required minLength={10} autoComplete="new-password" value={f.next}
                                   onChange={(e) => setF({ ...f, next: e.target.value })} /></label>
      <label>{t.newPasswordAgain}<input type="password" required minLength={10} autoComplete="new-password" value={f.again}
                                        onChange={(e) => setF({ ...f, again: e.target.value })} /></label>
      {error && <p className="msg error" role="alert">{error}</p>}
      <button>{t.save}</button>
    </form>
  );
}
