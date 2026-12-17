import { api } from "../lib/api";
import type { Me } from "../lib/types";
import { useLoad } from "../lib/useLoad";
import { ErrorText, useAction } from "../components/ui";

/** The people of the office and the role each holds (administrators and the Surveyor-General assign them). */
export default function TeamPage({ me }: { me: Me }) {
  const roles = useLoad(() => api.teamRoles());
  const people = useLoad(() => api.members());
  const { busy, run } = useAction();
  const can = !!me.can_manage_users && me.can_write;
  const change = async (id: string, role: string) => {
    const ok = await run(id, () => api.setRole(id, role || null), "Role saved");
    if (ok !== undefined) people.reload();
  };
  return (
    <>
      <h1>Team</h1>
      <section className="ge-card">
        <h2>People</h2>
        <p className="ge-small ge-muted" style={{ marginTop: 0 }}>Everyone appears here the first time they sign in. {can ? "Give each person the role they hold in the office."
          : "Only an administrator or the Surveyor-General can change roles."} Someone with no role keeps the access they have from GeoEstate ID.</p>
        <ErrorText error={people.error} />
        <div className="table-wrap"><table className="ge-table">
          <thead><tr><th>Name</th><th>Email</th><th>Role</th></tr></thead>
          <tbody>{(people.data ?? []).map((m) => (
            <tr key={m.user_id}><td>{m.name}{m.is_me && <span className="ge-muted ge-small"> (you)</span>}</td><td>{m.email}</td>
              <td>{can ? <select aria-label={`Role of ${m.name}`} disabled={busy === m.user_id} value={m.role ?? ""} onChange={(e) => void change(m.user_id, e.target.value)}
                style={{ font: "inherit", minHeight: 36, padding: "4px 8px", border: "1px solid #c9d1de", borderRadius: 8 }}>
                <option value="">No role</option>{(roles.data ?? []).map((r) => <option key={r.key} value={r.key}>{r.name}</option>)}</select>
                : m.role_name ?? <span className="ge-muted">No role</span>}</td></tr>))}</tbody>
        </table></div>
      </section>
      <section className="ge-card">
        <h2>The roles</h2>
        <dl className="ge-dl">{(roles.data ?? []).map((r) => <div key={r.key}><dt>{r.name}{r.chain && <span className="ge-muted ge-small"> (approval step)</span>}</dt><dd>{r.does}</dd></div>)}</dl>
      </section>
    </>
  );
}
