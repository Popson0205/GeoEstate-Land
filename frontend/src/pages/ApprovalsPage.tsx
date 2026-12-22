import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { LIVE_MS, useLoad } from "../lib/useLoad";
import { ErrorText } from "../components/ui";
import { when } from "../lib/format";

/** Work waiting for approval: what you may act on first, then the rest. */
export default function ApprovalsPage() {
  const q = useLoad(() => api.approvals(), [], LIVE_MS);
  const items = q.data ?? [];
  return (
    <>
      <h1>Approvals</h1>
      <ErrorText error={q.error} />
      <section className="ge-card">
        {q.data && !items.length && <p>Nothing is waiting for approval.</p>}
        {items.length > 0 && <div className="table-wrap"><table className="ge-table">
          <thead><tr><th>Work</th><th>Lodged by</th><th>Waiting for</th><th>Progress</th><th /></tr></thead>
          <tbody>{items.map((i) => (
            <tr key={`${i.type}-${i.id}`}>
              <td><Link to={i.type === "parcel" ? `/parcels/${i.id}` : `/instruments/${i.id}`}>{i.ref}</Link><div className="ge-muted ge-small">{i.kind_name}{i.parcel_pin ? ` on ${i.parcel_pin}` : ""}</div></td>
              <td>{i.by_name}<div className="ge-muted ge-small">{when(i.at)}</div></td>
              <td>{i.waiting_for_name}</td>
              <td>{i.steps_total ? `${i.steps_done ?? 0} of ${i.steps_total}` : "\u2014"}</td>
              <td>{i.can_act && <strong>Your turn</strong>}</td></tr>))}</tbody>
        </table></div>}
      </section>
    </>
  );
}
