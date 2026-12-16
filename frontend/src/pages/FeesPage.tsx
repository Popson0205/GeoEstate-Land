import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, ErrorText, useAction } from "../components/ui";
import { api } from "../lib/api";
import { CHARGE_STATE, day, naira } from "../lib/format";
import type { Me, RentRun } from "../lib/types";
import { useLoad } from "../lib/useLoad";

const TABS: [string, string][] = [["unpaid", "Owing"], ["overdue", "Overdue"], ["arrears", "Who owes"], ["paid", "Paid"], ["waived", "Waived"], ["all", "All"]];

/** Ground rent and fees: what is billed, collected and owing, who is behind, and the yearly ground rent run. */
export default function FeesPage({ me }: { me: Me }) {
  const [tab, setTab] = useState("unpaid");
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const sum = useLoad(() => api.feeSummary());
  const list = useLoad(() => (tab === "arrears" ? Promise.resolve(null) : api.charges({ state: tab, q: term })), [tab, term]);
  const arrears = useLoad(() => (tab === "arrears" ? api.arrears() : Promise.resolve(null)), [tab]);
  const t = sum.data?.total;
  const err = sum.error ?? list.error ?? arrears.error;
  return (
    <>
      <div className="head"><h1>Ground rent and fees</h1>{me.role === "registrar" && <Link className="ge-btn ge-btn-sm" to="/settings">Rates and fee schedule</Link>}</div>
      <ErrorText error={err} />
      {t && <div className="stats">
        <div className="stat"><span>Billed</span><strong>{naira(t.billed_ngn)}</strong></div>
        <div className="stat"><span>Collected</span><strong>{naira(t.collected_ngn)}</strong></div>
        <div className="stat"><span>Owing</span><strong>{naira(t.outstanding_ngn)}</strong></div>
        <div className="stat"><span>Overdue ({t.overdue_charges})</span><strong>{naira(t.overdue_ngn)}</strong></div>
      </div>}
      {me.role === "registrar" && me.can_write && <RentRunCard onDone={() => { void sum.reload(); void list.reload(); }} />}
      <div className="tabs" role="tablist" aria-label="Which charges">
        {TABS.map(([v, n]) => <button key={v} role="tab" aria-selected={tab === v} onClick={() => setTab(v)}>{n}</button>)}
      </div>
      {tab !== "arrears" && (
        <form className="actions" style={{ marginBottom: 12 }} onSubmit={(e) => { e.preventDefault(); setTerm(q.trim()); }}>
          <span className="ge-field" style={{ width: 340, maxWidth: "100%" }}><input type="search" aria-label="Search charges" placeholder="PIN, title, number, name or address" value={q} onChange={(e) => setQ(e.target.value)} /></span>
          <Button small onClick={() => setTerm(q.trim())}>Search</Button>
        </form>
      )}
      <section className="ge-card">
        {tab === "arrears" ? (!arrears.data ? <p className="loading">Loading…</p> : arrears.data.length === 0 ? <p className="empty">No one is behind.</p> : (
          <div className="table-wrap"><table className="ge-table"><thead><tr><th>Who</th><th className="num">Charges</th><th className="num">Parcels</th><th>Oldest due</th><th className="num">Owed</th><th className="num">Interest</th><th className="num">Total</th></tr></thead>
            <tbody>{arrears.data.map((a) => <tr key={a.party_id ?? "none"}>
              <td>{a.party_id ? <Link to={`/parties/${a.party_id}`}>{a.party_name}</Link> : a.party_name}</td><td className="num">{a.charges}</td><td className="num">{a.parcels}</td>
              <td>{day(a.oldest_due)} <span className="ge-muted ge-small">({a.days_overdue} days)</span></td>
              <td className="num">{naira(a.balance_ngn)}</td><td className="num">{naira(a.penalty_ngn)}</td><td className="num"><strong>{naira(a.owing_ngn)}</strong></td></tr>)}</tbody></table></div>
        )) : !list.data ? <p className="loading">Loading…</p> : list.data.items.length === 0 ? <p className="empty">None.</p> : (
          <>
            <div className="table-wrap"><table className="ge-table"><thead><tr><th>Charge</th><th>Parcel</th><th>Who</th><th>Due</th><th className="num">Amount</th><th className="num">Owing</th><th /></tr></thead>
              <tbody>{list.data.items.map((c) => <tr key={c.id}>
                <td><Link to={`/charges/${c.id}`}>{c.number}</Link><div className="ge-muted ge-small">{c.description}</div></td>
                <td><Link className="pin" to={`/parcels/${c.parcel_id}`}>{c.pin}</Link></td><td>{c.party_name ?? "—"}</td><td>{day(c.due_on)}</td>
                <td className="num">{naira(c.amount_ngn)}</td><td className="num">{c.state === "waived" || c.state === "cancelled" ? "—" : naira(c.owing_ngn)}</td>
                <td><span className={`ge-badge ${CHARGE_STATE[c.state][1]}`}>{CHARGE_STATE[c.state][0]}</span></td></tr>)}</tbody></table></div>
            {list.data.total > list.data.items.length && <p className="ge-muted ge-small">Showing the first {list.data.items.length} of {list.data.total}. Search to narrow them.</p>}
          </>
        )}
      </section>
    </>
  );
}

/** A year's ground rent on every current title that carries one: look first, then raise. Safe to repeat. */
function RentRunCard({ onDone }: { onDone: () => void }) {
  const [year, setYear] = useState(new Date().getFullYear());
  const [pre, setPre] = useState<RentRun | null>(null);
  const { busy, run } = useAction();
  const look = async () => setPre((await run("look", () => api.runRent(year, true))) ?? null);
  const raise = async () => {
    const got = await run("raise", () => api.runRent(year, false), `Ground rent for ${year} raised`);
    if (got) { setPre(null); onDone(); }
  };
  return (
    <section className="ge-card">
      <h2>Yearly ground rent</h2>
      <div className="actions" style={{ alignItems: "flex-end" }}>
        <label className="ge-field">Year <input type="number" min={2000} max={2200} value={year} onChange={(e) => { setYear(Number(e.target.value)); setPre(null); }} style={{ width: 100 }} /></label>
        <Button small busy={busy === "look"} onClick={look}>Preview</Button>
        {pre && pre.count > 0 && <Button small variant="primary" busy={busy === "raise"} onClick={raise}>Raise {pre.count} charges</Button>}
      </div>
      {pre && (pre.count === 0 ? <p className="ge-muted">Every title that carries ground rent has already been charged for {pre.year}.</p> :
        <p>{pre.count} title{pre.count === 1 ? "" : "s"} to charge, {naira(pre.total_ngn)} in all, falling due {day(pre.due_on)}.
          {pre.without_party > 0 && <> {pre.without_party} have no proprietor named, so no one is billed.</>}</p>)}
    </section>
  );
}
