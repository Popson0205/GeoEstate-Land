import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ErrorText, useAction } from "../components/ui";
import { ApiError, api, portalSignInUrl } from "../lib/api";
import { area, day, when } from "../lib/format";
import { MAX_DXF, readText } from "../lib/readFile";
import type { DxfRead, PortalCheck, PortalMe, PortalSubmission } from "../lib/types";

const blank = { survey_plan_no: "", client_name: "", locality: "", address: "", land_use: "", survey_date: "", notes: "" };

/** The surveyor portal: a licensed surveyor, outside any office, sends a survey plan and follows it. Nothing here reads the register. */
export default function PortalPage() {
  const [me, setMe] = useState<PortalMe | null>(null);
  const [out, setOut] = useState(false);
  const [problem] = useState<string | null>(() => new URLSearchParams(window.location.search).get("problem"));
  const [subs, setSubs] = useState<PortalSubmission[]>([]);
  const [org, setOrg] = useState("");
  const [dxf, setDxf] = useState<DxfRead | null>(null);
  const [pick, setPick] = useState<number | null>(null);
  const [fileName, setFileName] = useState("");
  const [f, setF] = useState(blank);
  const [chk, setChk] = useState<PortalCheck | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const { busy, run } = useAction();

  const load = useCallback(async () => {
    try { const m = await api.portalMe(); setMe(m); setOrg((o) => o || m.offices[0]?.org_id || ""); setSubs(await api.portalSubmissions()); }
    catch (e) { if (e instanceof ApiError && e.status === 401) setOut(true); else setErr(e); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const body = () => {
    const s = dxf!.shapes.find((x) => x.index === pick)!;
    return { points: s.points, plan_area_sqm: s.area_plan || undefined, survey_plan_no: f.survey_plan_no.trim(), client_name: f.client_name.trim(), locality: f.locality.trim(),
      address: f.address.trim(), land_use: f.land_use.trim(), notes: f.notes.trim(), survey_date: f.survey_date || undefined, filename: fileName };
  };
  const readFile = async (file: File | undefined) => {
    if (!file) return;
    setErr(null); setChk(null); setDxf(null); setPick(null);
    if (file.size > MAX_DXF) { setErr(new Error("That drawing is too large. Export only the parcel boundaries layer.")); return; }
    const got = await run("dxf", async () => api.portalDxf(org, file.name, await readText(file)));
    if (got) { setDxf(got); setFileName(file.name); if (got.shapes.length === 1) setPick(got.shapes[0].index); }
  };
  const check = async (e: FormEvent) => {
    e.preventDefault();
    const got = await run("check", () => api.portalCheck(org, body() as never));
    if (got) setChk(got);
  };
  const send = async () => {
    const got = await run("send", () => api.portalSubmit(org, body() as never), "Sent to the office");
    if (got) { setDxf(null); setPick(null); setChk(null); setF(blank); void load(); }
  };

  if (out) return (
    <main className="ge-main"><div className="lookup"><section className="ge-card">
      <h1>Surveyor portal</h1>
      <p>Licensed surveyors send survey plans to a Lands office here. Sign in with your GeoEstate ID, using the email the office has on its list of surveyors.</p>
      {problem && <p className="ge-notice ge-notice-warn" style={{ borderRadius: 8 }}>{problem}</p>}
      <a className="ge-btn ge-btn-primary" href={portalSignInUrl()}>Sign in with GeoEstate ID</a>
    </section></div></main>);
  if (!me) return <main className="ge-main"><ErrorText error={err} />{!err && <p className="loading">Opening the surveyor portal…</p>}</main>;

  return (
    <main className="ge-main">
      <div className="lookup">
        <section className="ge-card">
          <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "baseline" }}>
            <h1 style={{ margin: 0 }}>Surveyor portal</h1>
            <button className="ge-btn" onClick={() => void api.portalSignOut().finally(() => window.location.assign("/portal"))}>Sign out</button>
          </div>
          <p className="ge-muted">{me.name} · {me.email}</p>
          {!me.offices.length && <p className="ge-notice ge-notice-info" style={{ borderRadius: 8 }}>No office has accepted {me.email} yet. Ask the Lands office you work with to add this email
            to its list of surveyors, then come back.</p>}
        </section>

        {me.offices.length > 0 && <section className="ge-card">
          <h2>Send a survey plan</h2>
          {me.offices.length > 1 && <label className="ge-field">To which office<select value={org} onChange={(e) => { setOrg(e.target.value); setDxf(null); setPick(null); setChk(null); }}>
            {me.offices.map((o) => <option key={o.org_id} value={o.org_id}>{o.name}</option>)}</select></label>}
          {me.offices.length === 1 && <p>To <strong>{me.offices[0].name}</strong>{me.offices[0].valid_until ? ` (accepted until ${day(me.offices[0].valid_until)})` : ""}</p>}
          <ErrorText error={err} />
          <label className="ge-field">The plan as a DXF drawing (closed boundary)<input type="file" accept=".dxf" onChange={(e) => void readFile(e.target.files?.[0])} /></label>
          {dxf && dxf.shapes.length > 1 && <fieldset className="ge-field"><legend>Which boundary is this plan?</legend>
            {dxf.shapes.map((s) => <label key={s.index} style={{ display: "flex", gap: 8 }}><input type="radio" name="shape" checked={pick === s.index} onChange={() => { setPick(s.index); setChk(null); }} />
              {s.label || `Shape ${s.index + 1}`} · {s.points.length} beacons · {area(s.area_plan)}{s.layer ? ` · layer ${s.layer}` : ""}</label>)}</fieldset>}
          {dxf && pick !== null && <form onSubmit={check}>
            <label className="ge-field">Survey plan number<input required value={f.survey_plan_no} onChange={(e) => setF({ ...f, survey_plan_no: e.target.value })} /></label>
            <label className="ge-field">Prepared for<input value={f.client_name} onChange={(e) => setF({ ...f, client_name: e.target.value })} /></label>
            <label className="ge-field">Locality<input value={f.locality} onChange={(e) => setF({ ...f, locality: e.target.value })} /></label>
            <label className="ge-field">Address<input value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} /></label>
            <label className="ge-field">Land use<input value={f.land_use} onChange={(e) => setF({ ...f, land_use: e.target.value })} /></label>
            <label className="ge-field">Date of survey<input type="date" value={f.survey_date} onChange={(e) => setF({ ...f, survey_date: e.target.value })} /></label>
            <label className="ge-field">Notes for the examiner<textarea rows={3} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></label>
            <button className="ge-btn" type="submit" disabled={busy === "check"}>Check the boundary</button>
          </form>}
          {chk && <div role="status" className={`ge-notice ${chk.ok ? "ge-notice-info" : "ge-notice-warn"}`} style={{ borderRadius: 8, marginTop: 10 }}>
            {chk.ok ? <p style={{ margin: 0 }}>The boundary is acceptable: {area(chk.area_sqm)}, perimeter {chk.perimeter_m.toFixed(1)} m.</p>
              : <ul style={{ margin: 0 }}>{chk.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
            {chk.warnings.map((w) => <p key={w} style={{ margin: "6px 0 0" }}>{w}</p>)}
          </div>}
          {chk?.ok && <button className="ge-btn ge-btn-primary" style={{ marginTop: 10 }} disabled={busy === "send"} onClick={() => void send()}>Send to the office</button>}
        </section>}

        <section className="ge-card">
          <h2>Your submissions</h2>
          {!subs.length && <p className="ge-muted">Nothing sent yet.</p>}
          {subs.length > 0 && <div className="table-wrap"><table className="ge-table">
            <thead><tr><th>Plan</th><th>Office</th><th>Sent</th><th>Where it stands</th></tr></thead>
            <tbody>{subs.map((s) => (
              <tr key={s.id}>
                <td>{s.plan_no}<div className="ge-muted ge-small">{s.locality}{s.area_sqm ? ` · ${area(s.area_sqm)}` : ""}</div></td>
                <td>{s.office}</td><td>{when(s.sent_at)}</td>
                <td><strong>{s.status_name}</strong>
                  {s.waiting_for && <div className="ge-small">Waiting for {s.waiting_for}</div>}
                  {s.pin && <div className="ge-small">Parcel {s.pin}</div>}
                  {s.reason && <div className="ge-small">Reason: {s.reason}{s.decided_by ? ` (${s.decided_by})` : ""}</div>}</td>
              </tr>))}</tbody>
          </table></div>}
        </section>
      </div>
    </main>
  );
}
