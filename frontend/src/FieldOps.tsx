import { useEffect, useState } from "react";
import { api, download } from "./api";
import { serverText, today, useT } from "./i18n";
import { isNetworkError } from "./offline";

const tk = (v: string | null) => (v === null ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 }));
const month = () => today().slice(0, 7);
const CHECKINS = "mis_checkins";  // check-ins made without a network, sent when it is back

interface Beat { branch: string; dsr: string; planned: number; visited: number; ordered: number; not_visited: string[];
  visited_no_order: string[]; outside_plan: string[]; not_located: number }
interface Cash { branch: string; dsr: string; collected: string; deposited: string; in_hand: string; oldest_day: string | null;
  days_held: number; deposited_more: string | null }
interface Exc { kind: "sales_drop" | "returns_high" | "shop_risk"; branch: string; who: string; [k: string]: unknown }
interface Scheme { code: string; name: string; sku: string; rule: string; sold: string; allowed: string; given: string;
  over_given: string; not_given: string; claim_rate: string | null; claim: string | null }

function useGet<T>(path: string): [T | null, string] {
  const t = useT();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setError("");
    api<T>(path).then(setData).catch((e) => { setData(null); setError(serverText(t, e instanceof Error ? e.message : String(e))); });
  }, [path, t]);
  return [data, error];
}

/** Rule-based field checks for MIS and the owner, on the Shops & stock tab. */
export function FieldOps() {
  const t = useT();
  const [day, setDay] = useState(today());
  const [m, setM] = useState(month());
  const [missing] = useGet<{ missing: { branch: string; dsr: string }[] }>(`/field/missing-dsrs?day=${day}`);
  const [beat] = useGet<{ dsrs: Beat[] }>(`/field/beat?day=${day}`);
  const [cash] = useGet<{ window_days: number; dsrs: Cash[] }>("/field/cash");
  const [exc] = useGet<{ items: Exc[] }>(`/field/exceptions?day=${day}`);
  const [claim, claimError] = useGet<{ schemes: Scheme[] }>(`/field/scheme-claim?month=${m}`);
  const [expiry] = useGet<{ within_days: number; items: { branch: string; sku: string; batch: string; expiry: string; days_left: number; qty: string }[] }>("/field/expiry");
  const [returns] = useGet<{ items: { branch: string; sku: string; name: string; batch: string; reason: string; qty: string; shops: number }[] }>(`/field/returns?month=${m}`);
  const excText = (e: Exc) => e.kind === "sales_drop" ? t.excDrop(String(e.today), String(e.usual), Number(e.change_pct))
    : e.kind === "returns_high" ? t.excReturns(Number(e.today_pct), Number(e.usual_pct))
    : t.excShop(String(e.due_30_days_ago), String(e.due_now), String(e.orders_prev_30d), String(e.orders_30d));
  return (
    <div className="stack">
      <section className="card">
        <div className="row">
          <label>{t.date}<input type="date" max={today()} value={day} onChange={(e) => setDay(e.target.value)} /></label>
          <label>{t.month}<input type="month" value={m} onChange={(e) => setM(e.target.value)} /></label>
        </div>
      </section>

      <section className="card">
        <h2>{t.missTitle}</h2>
        {missing && !missing.missing.length && <p className="msg ok">{t.missNone}</p>}
        {missing && missing.missing.length > 0 && (
          <p>{missing.missing.map((x) => `${x.dsr} (${x.branch})`).join(", ")}</p>
        )}
      </section>

      <section className="card">
        <h2>{t.excTitle}</h2>
        {exc && !exc.items.length && <p className="msg ok">{t.excNone}</p>}
        {exc && exc.items.length > 0 && (
          <ul className="issues">{exc.items.map((e, i) => <li key={i}><b>{e.who}</b> ({e.branch}): {excText(e)}</li>)}</ul>
        )}
      </section>

      <section className="card">
        <h2>{t.beatTitle}</h2>
        {beat && !beat.dsrs.length && <p className="muted">{t.beatNone}</p>}
        {beat && beat.dsrs.length > 0 && (
          <div className="table-wrap"><table>
            <thead><tr><th>DSR</th><th>{t.branch}</th><th className="num">{t.beatPlanned}</th><th className="num">{t.beatVisited}</th>
              <th className="num">{t.beatOrdered}</th><th>{t.beatNotVisited}</th><th>{t.beatNoOrder}</th></tr></thead>
            <tbody>{beat.dsrs.map((b) => (
              <tr key={`${b.branch}-${b.dsr}`}><td>{b.dsr}</td><td>{b.branch}</td><td className="num">{b.planned}</td>
                <td className="num">{b.visited}</td><td className="num">{b.ordered}</td>
                <td>{b.not_visited.join(", ")}</td><td>{b.visited_no_order.join(", ")}</td></tr>))}</tbody>
          </table></div>
        )}
      </section>

      <section className="card">
        <h2>{t.cashTitle}</h2>
        {cash && <p className="muted">{t.cashHelp(cash.window_days)}</p>}
        {cash && cash.dsrs.length > 0 && (
          <div className="table-wrap"><table>
            <thead><tr><th>DSR</th><th>{t.branch}</th><th className="num">{t.cashCollected}</th><th className="num">{t.cashDeposited}</th>
              <th className="num">{t.cashInHand}</th><th className="num">{t.cashDays}</th></tr></thead>
            <tbody>{cash.dsrs.map((c) => (
              <tr key={`${c.branch}-${c.dsr}`} className={c.days_held >= 3 ? "missing" : ""}><td>{c.dsr}</td><td>{c.branch}</td>
                <td className="num">{tk(c.collected)}</td><td className="num">{tk(c.deposited)}</td>
                <td className="num"><b>{tk(c.in_hand)}</b>{c.deposited_more && <small> ({t.cashMore(tk(c.deposited_more))})</small>}</td>
                <td className="num">{c.days_held}</td></tr>))}</tbody>
          </table></div>
        )}
      </section>

      <section className="card">
        <h2>{t.schemeTitle}</h2>
        {claimError && <p className="msg error">{claimError}</p>}
        {claim && !claim.schemes.length && <p className="muted">{t.schemeNone}</p>}
        {claim && claim.schemes.length > 0 && (
          <>
            <div className="table-wrap"><table>
              <thead><tr><th>{t.schemeCol}</th><th>SKU</th><th className="num">{t.schemeSold}</th><th className="num">{t.schemeAllowed}</th>
                <th className="num">{t.schemeGiven}</th><th className="num">{t.schemeOver}</th><th className="num">{t.schemeClaim}</th></tr></thead>
              <tbody>{claim.schemes.map((s) => (
                <tr key={s.code}><td><b>{s.code}</b> <small className="muted">{s.name} ({s.rule})</small></td><td>{s.sku}</td>
                  <td className="num">{s.sold}</td><td className="num">{s.allowed}</td><td className="num">{s.given}</td>
                  <td className="num">{Number(s.over_given) ? <b>{s.over_given}</b> : "0"}</td><td className="num"><b>{tk(s.claim)}</b></td></tr>))}</tbody>
            </table></div>
            <button type="button" className="secondary" onClick={() => download(`/field/scheme-claim.xlsx?month=${m}`, `scheme_claim_${m}.xlsx`)}>{t.schemeExcel}</button>
          </>
        )}
      </section>

      <section className="card">
        <h2>{t.expiryTitle}</h2>
        {expiry && !expiry.items.length && <p className="msg ok">{t.expiryNone(expiry.within_days)}</p>}
        {expiry && expiry.items.length > 0 && (
          <div className="table-wrap"><table>
            <thead><tr><th>SKU</th><th>{t.batch}</th><th>{t.branch}</th><th>{t.expiryDate}</th><th className="num">{t.daysLeft}</th><th className="num">{t.qty}</th></tr></thead>
            <tbody>{expiry.items.map((x) => (
              <tr key={`${x.branch}-${x.sku}-${x.batch}`} className={x.days_left < 0 ? "missing" : ""}><td>{x.sku}</td><td>{x.batch}</td><td>{x.branch}</td>
                <td>{x.expiry}</td><td className="num"><b>{x.days_left}</b></td><td className="num">{x.qty}</td></tr>))}</tbody>
          </table></div>
        )}
        <h3>{t.returnsTitle}</h3>
        {returns && !returns.items.length && <p className="muted">{t.returnsNone}</p>}
        {returns && returns.items.length > 0 && (
          <>
            <div className="table-wrap"><table>
              <thead><tr><th>SKU</th><th>{t.batch}</th><th>{t.branch}</th><th>{t.reason}</th><th className="num">{t.qty}</th><th className="num">{t.shopsCount}</th></tr></thead>
              <tbody>{returns.items.map((x) => (
                <tr key={`${x.branch}-${x.sku}-${x.batch}-${x.reason}`}><td>{x.sku} <small className="muted">{x.name}</small></td><td>{x.batch}</td>
                  <td>{x.branch}</td><td>{x.reason}</td><td className="num">{x.qty}</td><td className="num">{x.shops}</td></tr>))}</tbody>
            </table></div>
            <button type="button" className="secondary" onClick={() => download(`/field/returns.xlsx?month=${m}`, `returns_${m}.xlsx`)}>{t.returnsExcel}</button>
          </>
        )}
      </section>
    </div>
  );
}

/** On the DSR's phone: today's planned shops, and a check-in button per shop (time, and location if allowed). */
export function CheckIn({ dsr }: { dsr: string }) {
  const t = useT();
  const [shops, setShops] = useState<{ party: string; visited: boolean }[]>([]);
  const [other, setOther] = useState("");
  const [msg, setMsg] = useState("");
  const load = () => api<{ shops: typeof shops }>(`/field/beat/today?dsr=${encodeURIComponent(dsr)}`).then((r) => setShops(r.shops)).catch(() => {});
  async function flush() {
    const left = [];
    for (const body of JSON.parse(localStorage.getItem(CHECKINS) ?? "[]")) {
      try { await api("/field/checkin", { method: "POST", body: JSON.stringify(body) }); }
      catch (e) { if (isNetworkError(e)) left.push(body); }
    }
    localStorage.setItem(CHECKINS, JSON.stringify(left));
  }
  useEffect(() => { if (dsr) { flush().then(load); } window.addEventListener("online", flush); return () => window.removeEventListener("online", flush); }, [dsr]);
  function checkIn(party: string) {
    const send = async (pos?: GeolocationPosition) => {
      const body = { dsr, party, ...(pos ? { lat: pos.coords.latitude, lon: pos.coords.longitude, accuracy_m: Math.round(pos.coords.accuracy) } : {}) };
      try {
        await api("/field/checkin", { method: "POST", body: JSON.stringify(body) });
        setMsg(t.checkedIn(party)); setOther(""); load();
      } catch (e) {
        if (isNetworkError(e)) {
          localStorage.setItem(CHECKINS, JSON.stringify([...JSON.parse(localStorage.getItem(CHECKINS) ?? "[]"), body]));
          setMsg(t.checkInSaved(party));
        } else setMsg(serverText(t, e instanceof Error ? e.message : String(e)));
      }
    };
    if (!navigator.geolocation) return send();
    navigator.geolocation.getCurrentPosition((p) => send(p), () => send(), { timeout: 8000, maximumAge: 60000 });
  }
  if (!dsr) return null;
  return (
    <div className="stack">
      <h3>{t.checkInTitle}</h3>
      <p className="muted">{t.checkInHelp}</p>
      {shops.length > 0 && (
        <ul className="checkins">{shops.map((s) => (
          <li key={s.party}>{s.party} {s.visited ? <span className="badge on_time">✓</span>
            : <button type="button" className="secondary" onClick={() => checkIn(s.party)}>{t.checkIn}</button>}</li>))}</ul>
      )}
      <div className="row">
        <input value={other} placeholder={t.checkInOther} onChange={(e) => setOther(e.target.value)} />
        <button type="button" className="secondary" disabled={!other.trim()} onClick={() => checkIn(other.trim())}>{t.checkIn}</button>
      </div>
      {msg && <p className="msg ok" role="status">{msg}</p>}
    </div>
  );
}
