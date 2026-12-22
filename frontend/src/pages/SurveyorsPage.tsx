import { useState, type FormEvent } from "react";
import { useLocation } from "react-router-dom";
import { AtlasShell, Pill, Stat, TabbedTable, type NavSection } from "../components/Atlas";
import { BASE, api } from "../lib/api";
import { ROLE_NAME, area, day, when } from "../lib/format";
import type { Me, Surveyor, SurveyorList } from "../lib/types";
import { LIVE_MS, useLoad } from "../lib/useLoad";
import { ErrorText, useAction, useToast } from "../components/ui";

const SEAL_TONE: Record<string, string> = { none: "none", pending: "pending", verified: "verified", rejected: "rejected" };

/** The office's surveyor panel: who may send plans, whose seal is verified, and the plans that have arrived. */
export default function SurveyorsPage({ me }: { me: Me }) {
  const loc = useLocation();
  const view = (loc.pathname.split("/")[2] ?? "") as "" | "people" | "seals" | "plans" | "settings";
  const l = useLoad(() => api.surveyors(), [], LIVE_MS);
  const inbox = useLoad(() => api.surveyorsInbox(), [], LIVE_MS);
  const { busy, run } = useAction();
  const toast = useToast();
  const [f, setF] = useState({ name: "", email: "", surcon_no: "", firm: "", valid_until: "" });
  const [invite, setInvite] = useState(true);
  const [why, setWhy] = useState<Record<string, string>>({});
  const [bump, setBump] = useState(0);                          // makes the seal pictures reload after a new decision
  const can = me.role === "registrar" && me.can_write;
  const d = l.data;
  const list = d?.surveyors ?? [];
  const toReview = list.filter((s) => s.seal_state === "pending");
  const apply = (x: SurveyorList | undefined) => {
    if (!x) return;
    l.setData(x); setBump((b) => b + 1);
    if (x.invitation) toast(x.invitation.sent ? "Invitation emailed" : `Not emailed: ${x.invitation.why ?? "try again"}. Give them the portal address yourself.`, x.invitation.sent ? undefined : "bad");
  };
  const add = async (e: FormEvent) => {
    e.preventDefault();
    const got = await run("add", () => api.addSurveyor({ ...f, valid_until: f.valid_until || undefined, invite }), "Surveyor added");
    if (got) { apply(got); setF({ name: "", email: "", surcon_no: "", firm: "", valid_until: "" }); }
  };
  const waiting = (inbox.data ?? []).filter((x) => x.status === "pending").length;

  const nav: NavSection[] = [
    { label: "Surveyors", items: [{ to: "/surveyors", label: "Overview", icon: "grid" }, { to: "/surveyors/people", label: "Surveyors", icon: "users" },
      { to: "/surveyors/seals", label: "Seal review", icon: "seal", count: toReview.length }] },
    { label: "Plans", items: [{ to: "/surveyors/plans", label: "Plans received", icon: "inbox", count: waiting }] },
    { label: "Portal", items: [{ to: "/surveyors/settings", label: "Portal settings", icon: "cog" }] }];
  const title = { "": "Overview", people: "Surveyors", seals: "Seal review", plans: "Plans received", settings: "Portal settings" }[view] ?? "Surveyors";

  const people = (
    <>
      {can && <section className="at-card">
        <h2>Accept a surveyor</h2>
        <form onSubmit={add} className="form-grid" style={{ marginTop: 8 }}>
          <label className="ge-field">Name<input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="ge-field">Email they sign in with<input required type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
          <label className="ge-field">Registration number (SURCON)<input value={f.surcon_no} onChange={(e) => setF({ ...f, surcon_no: e.target.value })} /></label>
          <label className="ge-field">Firm<input value={f.firm} onChange={(e) => setF({ ...f, firm: e.target.value })} /></label>
          <label className="ge-field">Accepted until (optional)<input type="date" value={f.valid_until} onChange={(e) => setF({ ...f, valid_until: e.target.value })} /></label>
          <label className="ge-field" style={{ flexDirection: "row", gap: 8, alignItems: "center" }}><input type="checkbox" checked={invite} onChange={(e) => setInvite(e.target.checked)} />
            <span>Email them an invitation to the portal</span></label>
          <div className="wide"><button className="ge-btn ge-btn-primary" type="submit" disabled={busy === "add"}>Add surveyor</button></div>
        </form>
      </section>}
      <TabbedTable<Surveyor> rows={list} per={8} empty="No surveyors yet."
        tabs={[{ key: "all", label: "All", test: () => true }, { key: "active", label: "Active", test: (s) => s.status === "active" }, { key: "suspended", label: "Suspended", test: (s) => s.status !== "active" }]}
        match={(s, q) => `${s.name} ${s.email} ${s.surcon_no} ${s.firm}`.toLowerCase().includes(q)}
        head={["Surveyor", "SURCON", "Seal", "Plans sent", "Invitation", "Status", ""]}
        row={(s) => <tr key={s.id}>
          <td><strong>{s.name}</strong><small>{s.firm ? `${s.firm} · ` : ""}{s.email}</small></td>
          <td>{s.surcon_no || "—"}<small>{s.valid_until ? `until ${day(s.valid_until)}` : "until suspended"}</small></td>
          <td><Pill tone={SEAL_TONE[s.seal_state]}>{s.seal_state === "none" ? "No seal" : s.seal_state_name}</Pill></td>
          <td>{s.submissions}{s.last_submitted && <small>last {when(s.last_submitted)}</small>}</td>
          <td>{s.invited_at ? <>Sent {day(s.invited_at.slice(0, 10))}</> : <span className="ge-muted">Not sent</span>}
            {can && <small><button className="ge-btn" disabled={busy === `i${s.id}`} onClick={() => void run(`i${s.id}`, () => api.reinviteSurveyor(s.id)).then(apply)}>{s.invited_at ? "Send again" : "Send invitation"}</button></small>}</td>
          <td><Pill tone={s.status}>{s.status === "active" ? "Active" : "Suspended"}</Pill></td>
          <td>{can && <>
            <button className="ge-btn" disabled={busy === s.id} onClick={() => void run(s.id, () => api.changeSurveyor(s.id, { status: s.status === "active" ? "suspended" : "active" }), s.status === "active" ? "Suspended" : "Restored").then(apply)}>{s.status === "active" ? "Suspend" : "Restore"}</button>{" "}
            {!s.submissions && <button className="ge-btn at-bad" disabled={busy === s.id} onClick={() => void run(s.id, () => api.removeSurveyor(s.id), "Removed").then(apply)}>Remove</button>}</>}</td></tr>} />
    </>);

  const seals = (
    <>
      <p className="ge-muted" style={{ marginTop: 0 }}>A surveyor's seal is printed on the survey plan of an extract only after you verify it. A newer picture waits here while the verified one stays in use.</p>
      {!list.length && <p className="at-empty">No surveyors yet.</p>}
      {list.map((s) => <section className="at-card" key={s.id}>
        <div className="at-row">
          <div>
            <div className="at-seal">{s.has_seal ? <img src={`${BASE}/surveyors/${s.id}/seal?v=${bump}`} alt={`Seal uploaded by ${s.name}`} /> : <span className="at-seal none" style={{ border: 0 }}>No seal uploaded</span>}</div>
            <small style={{ display: "block", textAlign: "center", marginTop: 4 }}>{s.has_seal ? "Latest upload" : ""}</small>
          </div>
          {s.seal_in_use && s.seal_state !== "verified" && <div><div className="at-seal">
            <img src={`${BASE}/surveyors/${s.id}/seal?in_use=1&v=${bump}`} alt={`Verified seal of ${s.name}`} /></div><small style={{ display: "block", textAlign: "center", marginTop: 4 }}>In use (verified)</small></div>}
          <div style={{ flex: 1, minWidth: 220 }}>
            <h2 style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>{s.name} <Pill tone={SEAL_TONE[s.seal_state]}>{s.seal_state === "none" ? "No seal" : s.seal_state_name}</Pill></h2>
            <small>{s.surcon_no || "No SURCON number"}{s.firm ? ` · ${s.firm}` : ""}</small>
            {s.seal_state === "verified" && <p className="ge-small">Verified{s.seal_verified_by_name ? ` by ${s.seal_verified_by_name}` : ""}{s.seal_verified_at ? ` on ${day(s.seal_verified_at.slice(0, 10))}` : ""}.</p>}
            {s.seal_state === "rejected" && <p className="ge-small" style={{ color: "var(--at-red)" }}>Returned: {s.seal_reason}</p>}
            {can && s.seal_state === "pending" && <div style={{ marginTop: 8 }}>
              <label className="ge-field">Reason, if you send it back<input value={why[s.id] ?? ""} onChange={(e) => setWhy({ ...why, [s.id]: e.target.value })} placeholder="e.g. Too blurry; the SURCON number cannot be read" /></label>
              <button className="ge-btn ge-btn-primary" disabled={busy === `v${s.id}`} onClick={() => void run(`v${s.id}`, () => api.verifySeal(s.id), "Seal verified").then(apply)}>Verify seal</button>{" "}
              <button className="ge-btn at-bad" disabled={busy === `r${s.id}` || (why[s.id] ?? "").trim().length < 3}
                onClick={() => void run(`r${s.id}`, () => api.rejectSeal(s.id, (why[s.id] ?? "").trim()), "Sent back to the surveyor").then(apply)}>Send back</button></div>}
          </div>
        </div>
      </section>)}
    </>);

  const plans = <TabbedTable
    rows={inbox.data ?? []} per={10} empty="No plans have been sent yet."
    tabs={[{ key: "all", label: "All", test: () => true }, { key: "pending", label: "Waiting", test: (r) => r.status === "pending" }, { key: "active", label: "Registered", test: (r) => r.status === "active" }, { key: "rejected", label: "Returned", test: (r) => r.status === "rejected" }]}
    match={(r, q) => `${r.plan_no} ${r.surveyor} ${r.locality} ${r.client_name} ${r.pin ?? ""}`.toLowerCase().includes(q)}
    head={["Plan", "Surveyor", "Sent", "Where it stands"]}
    row={(r) => <tr key={r.id}><td><strong>{r.plan_no}</strong><small>{r.locality}{r.area_sqm ? ` · ${area(r.area_sqm)}` : ""}</small></td>
      <td>{r.surveyor}<small>{r.surcon_no}</small></td><td>{when(r.created_at)}</td>
      <td><Pill tone={r.status}>{{ pending: "Waiting", active: "Registered", rejected: "Returned", retired: "Retired" }[r.status]}</Pill>
        {r.pin && <small>Parcel <a href={`/parcels/${r.parcel_id}`}>{r.pin}</a></small>}{r.decision_note && <small>{r.decision_note}{r.decided_by_name ? ` (${r.decided_by_name})` : ""}</small>}</td></tr>} />;

  const settings = d && <section className="at-card">
    <h2>Surveyor portal</h2>
    <p className="ge-small ge-muted" style={{ marginTop: 0 }}>Licensed surveyors sign in with their own GeoEstate ID and send you survey plans. Each plan arrives as a pending parcel
      and goes through your approval, starting with the plan examiner when you have set a chain. They only see their own submissions, never your register.</p>
    <label className="ge-field" style={{ flexDirection: "row", gap: 8, alignItems: "center" }}>
      <input type="checkbox" disabled={!can || busy === "sw"} checked={d.enabled} onChange={(e) => void run("sw", () => api.portalSwitch(e.target.checked), e.target.checked ? "Portal opened" : "Portal closed").then(apply)} />
      <span>Accept plans from surveyors on the list</span>
    </label>
    {d.enabled && <p className="ge-small">Give surveyors this address: <strong>{d.portal_url}</strong></p>}
    {!can && <p className="ge-small ge-muted">Only a registrar can change this.</p>}
  </section>;

  const overview = d && <>
    <div className="at-stats">
      <Stat label="Surveyors listed" value={list.length} icon="users" note={`${list.filter((s) => s.status === "active").length} active`} />
      <Stat label="Seals to review" value={toReview.length} icon="seal" note={`${list.filter((s) => s.seal_state === "verified").length} verified`} />
      <Stat label="Plans waiting" value={waiting} icon="inbox" note="in the approval chain" />
      <Stat label="Registered" value={(inbox.data ?? []).filter((x) => x.status === "active").length} icon="pin" note="from surveyors" />
    </div>
    {!d.enabled && <p className="ge-notice ge-notice-warn" style={{ borderRadius: 10, padding: 12 }}>The portal is closed, so surveyors cannot send plans. Open it in Portal settings.</p>}
    {toReview.length > 0 && <p className="ge-notice ge-notice-info" style={{ borderRadius: 10, padding: 12 }}>{toReview.length} seal{toReview.length > 1 ? "s are" : " is"} waiting for you in Seal review.</p>}
    <h2 style={{ margin: "16px 0 8px" }}>Latest plans</h2>
    {plans}
  </>;

  return (
    <AtlasShell product="Land Registry" section={me.org_name ?? "Land Registry"} title={title} nav={nav} foot={[{ to: "/", label: "Back to Land Registry", icon: "back", end: false }]}
      user={{ name: me.name, role: ROLE_NAME[me.role] ?? me.role }}>
      <ErrorText error={l.error ?? inbox.error} />
      {!d && !l.error && <p className="ge-muted">Loading…</p>}
      {view === "" && overview}{view === "people" && d && people}{view === "seals" && d && seals}{view === "plans" && plans}{view === "settings" && settings}
    </AtlasShell>
  );
}
