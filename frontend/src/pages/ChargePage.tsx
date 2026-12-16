import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Button, ErrorText, useAction } from "../components/ui";
import { api } from "../lib/api";
import { CHARGE_STATE, METHOD_NAME, day, naira, when } from "../lib/format";
import type { Me } from "../lib/types";
import { useLoad } from "../lib/useLoad";

/** One charge: what it is for, what has been paid, and recording a payment, waiving or cancelling it. */
export default function ChargePage({ me }: { me: Me }) {
  const { id = "" } = useParams();
  const c = useLoad(() => api.charge(id), [id]);
  const { busy, run } = useAction();
  const [pay, setPay] = useState({ amount: "", method: "transfer", reference: "", paid_on: "" });
  const [why, setWhy] = useState("");
  if (c.error) return <><h1>Charge</h1><ErrorText error={c.error} /><p><Link to="/fees">Back to ground rent and fees</Link></p></>;
  if (!c.data) return <p className="loading">Loading…</p>;
  const x = c.data;
  const open = x.status === "open", canPay = open && x.balance_ngn > 0 && me.role !== "viewer" && me.can_write, reg = me.role === "registrar" && me.can_write;
  const record = async () => {
    const got = await run("pay", () => api.pay(id, { amount_ngn: Number(pay.amount), method: pay.method, reference: pay.reference, paid_on: pay.paid_on || null }), "Payment recorded");
    if (got) { setPay({ ...pay, amount: "", reference: "" }); await c.reload(); }
  };
  const close = async (what: "waive" | "cancel" | string) => {
    const got = await run(what, () => (what === "waive" ? api.waive(id, why) : what === "cancel" ? api.cancelCharge(id, why) : api.voidPayment(what, why)),
      what === "waive" ? "Written off" : what === "cancel" ? "Cancelled" : "Payment voided");
    if (got) { setWhy(""); await c.reload(); }
  };
  return (
    <>
      <div className="head">
        <h1>{x.number} <span className={`ge-badge ${CHARGE_STATE[x.state][1]}`}>{CHARGE_STATE[x.state][0]}</span></h1>
        <div className="actions">{open && <Link className="ge-btn ge-btn-sm" to={`/charges/${id}/notice`}>Demand notice</Link>}</div>
      </div>
      <section className="ge-card">
        <dl className="facts">
          <dt>For</dt><dd>{x.kind_name}: {x.description}</dd>
          <dt>Parcel</dt><dd><Link className="pin" to={`/parcels/${x.parcel_id}`}>{x.pin}</Link>{x.title_no && <> · title {x.title_no}</>}<div className="ge-muted ge-small">{[x.parcel_address, x.locality].filter(Boolean).join(", ")}</div></dd>
          <dt>Charged to</dt><dd>{x.party_id ? <Link to={`/parties/${x.party_id}`}>{x.party_name}</Link> : "No one named"}</dd>
          <dt>Due</dt><dd>{day(x.due_on)}{x.days_overdue > 0 && <span className="ge-muted"> · {x.days_overdue} days overdue</span>}</dd>
          <dt>Amount</dt><dd>{naira(x.amount_ngn)}</dd>
          <dt>Paid</dt><dd>{naira(x.paid_ngn)}</dd>
          {open && <><dt>Owing</dt><dd><strong>{naira(x.balance_ngn)}</strong>{x.penalty_ngn > 0 && <> + {naira(x.penalty_ngn)} interest = <strong>{naira(x.owing_ngn)}</strong></>}</dd></>}
          {x.status === "waived" && <><dt>Written off</dt><dd>{naira(x.waived_ngn)} by {x.closed_by_name}: {x.closed_note}</dd></>}
          {x.status === "cancelled" && <><dt>Cancelled</dt><dd>by {x.closed_by_name}: {x.closed_note}</dd></>}
          <dt>Raised</dt><dd>{when(x.raised_at)} by {x.raised_by_name}</dd>
        </dl>
      </section>
      {canPay && (
        <form className="ge-card" onSubmit={(e) => { e.preventDefault(); void record(); }}>
          <h2>Record a payment</h2>
          <div className="form-grid">
            <label className="ge-field">Amount (₦)<input type="number" min="0.01" step="0.01" max={x.balance_ngn} required value={pay.amount} onChange={(e) => setPay({ ...pay, amount: e.target.value })} /></label>
            <label className="ge-field">How<select value={pay.method} onChange={(e) => setPay({ ...pay, method: e.target.value })}>{Object.entries(METHOD_NAME).map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select></label>
            <label className="ge-field">Teller, RRR or cheque no.<input value={pay.reference} maxLength={120} onChange={(e) => setPay({ ...pay, reference: e.target.value })} /></label>
            <label className="ge-field">Paid on<input type="date" value={pay.paid_on} max={new Date().toISOString().slice(0, 10)} onChange={(e) => setPay({ ...pay, paid_on: e.target.value })} /></label>
          </div>
          <div className="actions" style={{ marginTop: 12 }}>
            <Button variant="primary" type="submit" busy={busy === "pay"}>Record payment</Button>
            <Button small onClick={() => setPay({ ...pay, amount: String(x.balance_ngn) })}>Pay all {naira(x.balance_ngn)}</Button>
          </div>
        </form>
      )}
      <section className="ge-card">
        <h2>Payments</h2>
        {!x.payments?.length ? <p className="empty">None yet.</p> : (
          <div className="table-wrap"><table className="ge-table"><thead><tr><th>Receipt</th><th>Paid</th><th>How</th><th className="num">Amount</th><th /></tr></thead>
            <tbody>{x.payments.map((p) => <tr key={p.id} style={p.voided_at ? { opacity: 0.6 } : undefined}>
              <td><Link to={`/receipts/${p.id}`}>{p.receipt_no}</Link>{p.voided_at && <div className="ge-small" style={{ color: "var(--ge-bad, #b3261e)" }}>Void: {p.void_reason} ({p.voided_by_name})</div>}</td>
              <td>{day(p.paid_on)}<div className="ge-muted ge-small">received by {p.received_by_name}</div></td>
              <td>{METHOD_NAME[p.method]}{p.reference && <div className="ge-muted ge-small">{p.reference}</div>}</td>
              <td className="num" style={p.voided_at ? { textDecoration: "line-through" } : undefined}>{naira(p.amount_ngn)}</td>
              <td>{reg && !p.voided_at && <Button small variant="ghost" busy={busy === p.id} disabled={why.trim().length < 3} onClick={() => close(p.id)}>Void</Button>}</td></tr>)}</tbody></table></div>
        )}
      </section>
      {reg && open && (
        <section className="ge-card">
          <h2>Registrars</h2>
          <label className="ge-field">Reason (needed to void a payment, write off what is left, or cancel the charge)
            <input value={why} maxLength={300} onChange={(e) => setWhy(e.target.value)} /></label>
          <div className="actions" style={{ marginTop: 12 }}>
            <Button busy={busy === "waive"} disabled={why.trim().length < 3 || x.balance_ngn <= 0} onClick={() => close("waive")}>Write off {naira(x.balance_ngn)}</Button>
            <Button variant="danger" busy={busy === "cancel"} disabled={why.trim().length < 3 || x.paid_ngn > 0} onClick={() => close("cancel")}>Cancel the charge</Button>
          </div>
          {x.paid_ngn > 0 && <p className="ge-muted ge-small">A charge with payments cannot be cancelled: void them first, or write off what is left.</p>}
        </section>
      )}
    </>
  );
}
