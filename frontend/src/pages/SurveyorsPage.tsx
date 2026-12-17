import { useState, type FormEvent } from "react";
import { api } from "../lib/api";
import { day, when } from "../lib/format";
import type { Me, SurveyorList } from "../lib/types";
import { useLoad } from "../lib/useLoad";
import { ErrorText, useAction, useToast } from "../components/ui";

/** The licensed surveyors this office accepts plans from, and the switch for the surveyor portal. */
export default function SurveyorsPage({ me }: { me: Me }) {
  const l = useLoad(() => api.surveyors());
  const { busy, run } = useAction();
  const toast = useToast();
  const [f, setF] = useState({ name: "", email: "", surcon_no: "", firm: "", valid_until: "" });
  const [invite, setInvite] = useState(true);
  const can = me.role === "registrar" && me.can_write;
  const apply = (x: SurveyorList | undefined) => {
    if (!x) return;
    l.setData(x);
    if (x.invitation) toast(x.invitation.sent ? "Invitation emailed" : `Not emailed: ${x.invitation.why ?? "try again"}. Give them the portal address yourself.`, x.invitation.sent ? undefined : "bad");
  };
  const add = async (e: FormEvent) => {
    e.preventDefault();
    const got = await run("add", () => api.addSurveyor({ ...f, valid_until: f.valid_until || undefined, invite }), "Surveyor added");
    if (got) { apply(got); setF({ name: "", email: "", surcon_no: "", firm: "", valid_until: "" }); }
  };
  const d = l.data;
  return (
    <>
      <h1>Surveyors</h1>
      <ErrorText error={l.error} />
      {d && <section className="ge-card">
        <h2>Surveyor portal</h2>
        <p className="ge-small ge-muted" style={{ marginTop: 0 }}>Licensed surveyors sign in with their own GeoEstate ID and send you survey plans. Each plan arrives as a pending parcel
          and goes through your approval, starting with the plan examiner when you have set a chain. They only see their own submissions, never your register.</p>
        <label className="ge-field" style={{ flexDirection: "row", gap: 8, alignItems: "center" }}>
          <input type="checkbox" disabled={!can || busy === "sw"} checked={d.enabled} onChange={(e) => void run("sw", () => api.portalSwitch(e.target.checked), e.target.checked ? "Portal opened" : "Portal closed").then(apply)} />
          <span>Accept plans from surveyors on the list below</span>
        </label>
        {d.enabled && <p className="ge-small">Give surveyors this address: <strong>{d.portal_url}</strong></p>}
      </section>}
      {can && <section className="ge-card">
        <h2>Accept a surveyor</h2>
        <form onSubmit={add}>
          <label className="ge-field">Name<input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="ge-field">Email they sign in with<input required type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
          <label className="ge-field">Registration number (SURCON)<input value={f.surcon_no} onChange={(e) => setF({ ...f, surcon_no: e.target.value })} /></label>
          <label className="ge-field">Firm<input value={f.firm} onChange={(e) => setF({ ...f, firm: e.target.value })} /></label>
          <label className="ge-field">Accepted until (optional)<input type="date" value={f.valid_until} onChange={(e) => setF({ ...f, valid_until: e.target.value })} /></label>
          <label className="ge-field" style={{ flexDirection: "row", gap: 8, alignItems: "center" }}><input type="checkbox" checked={invite} onChange={(e) => setInvite(e.target.checked)} />
            <span>Email them an invitation to the portal</span></label>
          <button className="ge-btn ge-btn-primary" type="submit" disabled={busy === "add"}>Add surveyor</button>
        </form>
      </section>}
      <section className="ge-card">
        <h2>On the list</h2>
        {d && !d.surveyors.length && <p>No surveyors yet.</p>}
        {d && d.surveyors.length > 0 && <div className="table-wrap"><table className="ge-table">
          <thead><tr><th>Surveyor</th><th>SURCON</th><th>Accepted until</th><th>Plans sent</th><th>Invitation</th><th>Status</th><th /></tr></thead>
          <tbody>{d.surveyors.map((s) => (
            <tr key={s.id}>
              <td>{s.name}<div className="ge-muted ge-small">{s.firm ? `${s.firm} · ` : ""}{s.email}</div></td>
              <td>{s.surcon_no || "\u2014"}</td>
              <td>{s.valid_until ? day(s.valid_until) : "Until suspended"}</td>
              <td>{s.submissions}{s.last_submitted && <div className="ge-muted ge-small">last {when(s.last_submitted)}</div>}</td>
              <td>{s.invited_at ? <>Sent {day(s.invited_at.slice(0, 10))}</> : <span className="ge-muted">Not sent</span>}
                {can && <div><button className="ge-btn" disabled={busy === `i${s.id}`} onClick={() => void run(`i${s.id}`, () => api.reinviteSurveyor(s.id)).then(apply)}>{s.invited_at ? "Send again" : "Send invitation"}</button></div>}</td>
              <td>{s.status === "active" ? "Active" : <strong>Suspended</strong>}</td>
              <td>{can && <>
                <button className="ge-btn" disabled={busy === s.id} onClick={() => void run(s.id, () => api.changeSurveyor(s.id, { status: s.status === "active" ? "suspended" : "active" }),
                  s.status === "active" ? "Suspended" : "Restored").then(apply)}>{s.status === "active" ? "Suspend" : "Restore"}</button>{" "}
                {!s.submissions && <button className="ge-btn" disabled={busy === s.id} onClick={() => void run(s.id, () => api.removeSurveyor(s.id), "Removed").then(apply)}>Remove</button>}
              </>}</td>
            </tr>))}</tbody>
        </table></div>}
      </section>
    </>
  );
}
