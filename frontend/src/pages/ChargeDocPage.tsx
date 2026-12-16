import { Link, useParams } from "react-router-dom";
import { ErrorText } from "../components/ui";
import { api } from "../lib/api";
import { METHOD_NAME, day, naira, when } from "../lib/format";
import type { Me } from "../lib/types";
import { useLoad } from "../lib/useLoad";

const Head = ({ me, title, org }: { me: Me; title: string; org: string }) => (
  <header><img src={me.org_brand?.seal_url || me.org_brand?.logo_url || "/logo.png"} alt="" /><div><h1>{title}</h1><div className="ge-muted">{org}</div></div></header>
);

/** A demand notice for a charge that is owing, to print or save as PDF. */
export function NoticePage({ me }: { me: Me }) {
  const { id = "" } = useParams();
  const n = useLoad(() => api.notice(id), [id]);
  if (n.error) return <ErrorText error={n.error} />;
  if (!n.data) return <p className="loading">Loading…</p>;
  const { charge: c, party: p } = n.data;
  return (
    <>
      <div className="head no-print"><Link to={`/charges/${id}`}>Back to the charge</Link><button className="ge-btn ge-btn-primary" onClick={() => window.print()}>Print or save as PDF</button></div>
      <article className="extract">
        <Head me={me} title="Demand notice" org={n.data.organization} />
        <dl className="facts">
          <dt>Notice</dt><dd>{c.number} · issued {day(n.data.issued_on)}</dd>
          <dt>To</dt><dd>{p ? <>{p.name}{p.address && <div>{p.address}</div>}{p.id_no && <div className="ge-muted">{p.id_type || "ID"} {p.id_no}</div>}</> : "The holder of the land below"}</dd>
          <dt>Land</dt><dd>{c.pin}{c.title_no && <>, title {c.title_no}</>}<div>{[c.parcel_address, c.locality].filter(Boolean).join(", ")}</div></dd>
          <dt>For</dt><dd>{c.kind_name}: {c.description}</dd>
          <dt>Charged</dt><dd>{naira(c.amount_ngn)}, due {day(c.due_on)}</dd>
          {c.paid_ngn > 0 && <><dt>Paid</dt><dd>{naira(c.paid_ngn)}</dd></>}
          <dt>Now owing</dt><dd><strong>{naira(c.balance_ngn)}</strong></dd>
          {c.penalty_ngn > 0 && <><dt>Interest</dt><dd>{naira(c.penalty_ngn)} ({n.data.late_penalty_pct}% a year on {c.days_overdue} days overdue)</dd>
            <dt>Total to pay</dt><dd><strong>{naira(c.owing_ngn)}</strong></dd></>}
        </dl>
        {n.data.payments.length > 0 && <><h2>Payments received</h2><ul>{n.data.payments.map((x) => <li key={x.id}>{x.receipt_no}: {naira(x.amount_ngn)} on {day(x.paid_on)}</li>)}</ul></>}
        <p>{c.days_overdue > 0 ? "This amount is overdue. " : ""}Please pay {naira(c.owing_ngn)} to {n.data.organization} and quote {c.number}. Interest continues to run on what is
          overdue until it is paid.</p>
        <p className="foot">Issued {when(new Date().toISOString())} by {me.name}, {n.data.organization}.</p>
      </article>
    </>
  );
}

/** A receipt for one payment. */
export function ReceiptPage({ me }: { me: Me }) {
  const { id = "" } = useParams();
  const r = useLoad(() => api.receipt(id), [id]);
  if (r.error) return <ErrorText error={r.error} />;
  if (!r.data) return <p className="loading">Loading…</p>;
  const { payment: p, charge: c } = r.data;
  return (
    <>
      <div className="head no-print"><Link to={`/charges/${c.id}`}>Back to the charge</Link><button className="ge-btn ge-btn-primary" onClick={() => window.print()}>Print or save as PDF</button></div>
      <article className="extract">
        <Head me={me} title="Receipt" org={r.data.organization} />
        {p.voided_at && <p className="ge-notice ge-notice-bad">VOID: {p.void_reason}</p>}
        <dl className="facts">
          <dt>Receipt</dt><dd>{p.receipt_no}</dd>
          <dt>Received from</dt><dd>{c.party_name ?? "—"}</dd>
          <dt>Amount</dt><dd><strong>{naira(p.amount_ngn)}</strong> · {METHOD_NAME[p.method]}{p.reference && `, ${p.reference}`}</dd>
          <dt>Paid on</dt><dd>{day(p.paid_on)}</dd>
          <dt>For</dt><dd>{c.number}: {c.kind_name}, {c.description}</dd>
          <dt>Land</dt><dd>{c.pin}{c.title_no && <>, title {c.title_no}</>}</dd>
          <dt>Still owing</dt><dd>{c.status === "open" ? naira(c.balance_ngn) : "Nothing"} on this charge</dd>
        </dl>
        <p className="foot">Received by {p.received_by_name}, {r.data.organization}, {when(p.received_at)}.</p>
      </article>
    </>
  );
}
