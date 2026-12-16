import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { CHARGE_STATE, day, naira } from "../lib/format";
import type { Me } from "../lib/types";
import { useLoad } from "../lib/useLoad";
import { Button, ErrorText, useAction } from "./ui";

/** A parcel's statement: what has been charged on it and paid, and raising another charge. */
export default function ParcelCharges({ id, me }: { id: string; me: Me }) {
  const s = useLoad(() => api.parcelCharges(id), [id]);
  const { busy, run } = useAction();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ kind: "survey_fee", amount: "", description: "", year: String(new Date().getFullYear()) });
  if (s.error) return null;                                        // a plan without fees shows nothing here
  if (!s.data) return null;
  const canRaise = me.role !== "viewer" && me.can_write;
  const raise = async () => {
    const got = await run("raise", () => api.raiseCharge(id, { kind: f.kind, amount_ngn: Number(f.amount), description: f.description,
      period_year: f.kind === "ground_rent" ? Number(f.year) : null }), "Charge raised");
    if (got) { setOpen(false); setF({ ...f, amount: "", description: "" }); await s.reload(); }
  };
  return (
    <section className="ge-card">
      <div className="head"><h2>Ground rent and fees</h2>{canRaise && !open && <Button small onClick={() => setOpen(true)}>Raise a charge</Button>}</div>
      <ErrorText error={s.error} />
      {s.data.items.length === 0 ? <p className="empty">Nothing has been charged on this parcel.</p> : <>
        <p>Billed {naira(s.data.billed_ngn)} · paid {naira(s.data.paid_ngn)} · <strong>owing {naira(s.data.owing_ngn)}</strong>{s.data.overdue_ngn > 0 && <span> ({naira(s.data.overdue_ngn)} overdue)</span>}</p>
        <div className="table-wrap"><table className="ge-table"><thead><tr><th>Charge</th><th>Due</th><th className="num">Amount</th><th className="num">Owing</th><th /></tr></thead>
          <tbody>{s.data.items.map((c) => <tr key={c.id}><td><Link to={`/charges/${c.id}`}>{c.number}</Link><div className="ge-muted ge-small">{c.description}</div></td>
            <td>{day(c.due_on)}</td><td className="num">{naira(c.amount_ngn)}</td><td className="num">{c.status === "open" ? naira(c.owing_ngn) : "—"}</td>
            <td><span className={`ge-badge ${CHARGE_STATE[c.state][1]}`}>{CHARGE_STATE[c.state][0]}</span></td></tr>)}</tbody></table></div></>}
      {open && (
        <form style={{ marginTop: 14 }} onSubmit={(e) => { e.preventDefault(); void raise(); }}>
          <div className="form-grid">
            <label className="ge-field">Kind<select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
              <option value="survey_fee">Survey fee</option><option value="ground_rent">Ground rent (a year)</option><option value="penalty">Penalty</option><option value="other">Other</option></select></label>
            {f.kind === "ground_rent" && <label className="ge-field">Year<input type="number" value={f.year} onChange={(e) => setF({ ...f, year: e.target.value })} /></label>}
            <label className="ge-field">Amount (₦)<input type="number" min="0.01" step="0.01" required value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></label>
            <label className="ge-field wide">What for<input value={f.description} maxLength={300} required={f.kind !== "ground_rent"} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
          </div>
          <div className="actions" style={{ marginTop: 12 }}><Button variant="primary" type="submit" busy={busy === "raise"}>Raise it</Button><Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button></div>
        </form>
      )}
    </section>
  );
}
