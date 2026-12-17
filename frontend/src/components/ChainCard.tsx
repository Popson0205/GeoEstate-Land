import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useLoad } from "../lib/useLoad";
import { Button, ErrorText, useAction } from "./ui";

/** Who approves each kind of change, in order: the plan examiner, then the director, then the Surveyor-General. */
export default function ChainCard({ readOnly }: { readOnly: boolean }) {
  const c = useLoad(() => api.chains());
  const [f, setF] = useState<Record<string, string[]>>({});
  const { busy, run } = useAction();
  useEffect(() => { if (c.data) setF(Object.fromEntries(c.data.kinds.map((k) => [k.kind, k.chain]))); }, [c.data]);
  if (!c.data) return <section className="ge-card"><h2>Approval chain</h2><ErrorText error={c.error} /></section>;
  const off = readOnly || !c.data.allowed;
  const toggle = (kind: string, role: string) => setF((p) => ({ ...p, [kind]: p[kind]?.includes(role) ? p[kind].filter((r) => r !== role) : [...(p[kind] ?? []), role] }));
  const empty = c.data.roles.filter((r) => !c.data!.holders[r.key]?.length);
  const used = new Set(Object.values(f).flat());
  const save = async () => { const got = await run("c", () => api.saveChains(f), "Approval chain saved"); if (got) c.setData(got); };
  return (
    <section className="ge-card">
      <h2>Approval chain</h2>
      <p className="ge-small ge-muted" style={{ marginTop: 0 }}>For each kind of change, tick the roles that approve it. They always go in this order, one after the other, and
        never the person who lodged it. Leave all unticked to keep the plain count of registrars above.</p>
      {!c.data.allowed && <p className="ge-notice ge-notice-info" style={{ borderRadius: 8 }}>Approval chains are part of Land Registry Advanced.</p>}
      {c.data.allowed && empty.some((r) => used.has(r.key)) && <p className="ge-notice ge-notice-warn" style={{ borderRadius: 8 }}>
        No one holds the role of {empty.filter((r) => used.has(r.key)).map((r) => r.name).join(", ")}. Give it to someone in Team first, or work will wait with no one to approve it.</p>}
      <div className="table-wrap"><table className="ge-table">
        <thead><tr><th>Change</th>{c.data.roles.map((r) => <th key={r.key}>{r.name}<div className="ge-muted ge-small" style={{ fontWeight: 400 }}>{c.data!.holders[r.key]?.length ?? 0} in the office</div></th>)}</tr></thead>
        <tbody>{c.data.kinds.map((k) => (
          <tr key={k.kind}><td>{k.name}</td>{c.data!.roles.map((r) => (
            <td key={r.key}><input type="checkbox" aria-label={`${k.name}: ${r.name}`} disabled={off} checked={f[k.kind]?.includes(r.key) ?? false} onChange={() => toggle(k.kind, r.key)} /></td>))}</tr>))}</tbody>
      </table></div>
      {!off && <div className="actions" style={{ marginTop: 10 }}><Button variant="primary" busy={busy === "c"} onClick={save}>Save the chain</Button></div>}
    </section>
  );
}
