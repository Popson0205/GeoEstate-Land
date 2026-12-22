import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router-dom";
import { AtlasShell, Icon, Pill, Stat, TabbedTable, type NavSection } from "../components/Atlas";
import { LIVE_MS } from "../lib/useLoad";
import { ErrorText, useAction } from "../components/ui";
import { ApiError, BASE, api, portalSignInUrl } from "../lib/api";
import PlanDrawing from "../components/PlanDrawing";
import { area, day, joinBearing, metres, parseRows, splitBearing, when } from "../lib/format";
import { MAX_DXF, PLAN_FORMATS, readBase64 } from "../lib/readFile";
import type { DxfRead, Grid, PortalCheck, PortalMe, PortalPlan, PortalSubmission } from "../lib/types";

type Method = "traverse" | "coordinates";
type Row = string[];
const LEG = 5, POINT = 3;
const rows = (n: number, cols: number): Row[] => Array.from({ length: n }, () => Array(cols).fill(""));
const num = (v: string) => (v.trim() === "" ? NaN : Number(v.replace(/,/g, "")));
const blank = { survey_plan_no: "", client_name: "", locality: "", address: "", land_use: "", survey_date: "", notes: "" };

/** The surveyor portal: a licensed surveyor, outside any office, sends a survey plan and follows it. Nothing here reads the register. */
export default function PortalPage() {
  const loc = useLocation();
  const view = loc.pathname.startsWith("/portal/send") ? "send" : loc.pathname.startsWith("/portal/profile") ? "profile" : "dashboard";
  const [sealKey, setSealKey] = useState(0);
  const [me, setMe] = useState<PortalMe | null>(null);
  const [out, setOut] = useState(false);
  const [problem] = useState<string | null>(() => new URLSearchParams(window.location.search).get("problem"));
  const [subs, setSubs] = useState<PortalSubmission[]>([]);
  const [org, setOrg] = useState("");
  const [method, setMethod] = useState<Method>("coordinates");
  const [grids, setGrids] = useState<Grid[]>([]);
  const [epsg, setEpsg] = useState("");                               // "" is the office's own grid
  const [start, setStart] = useState<[string, string]>(["", ""]);
  const [planArea, setPlanArea] = useState("");
  const [legs, setLegs] = useState<Row[]>(rows(4, LEG));
  const [points, setPoints] = useState<Row[]>(rows(4, POINT));
  const [paste, setPaste] = useState("");
  const [file, setFile] = useState<DxfRead | null>(null);           // the plan file read, when there are several boundaries to choose from
  const [fileName, setFileName] = useState("");
  const [f, setF] = useState(blank);
  const [chk, setChk] = useState<{ c: PortalCheck; for: string } | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const { busy, run } = useAction();

  const load = useCallback(async () => {
    try { const m = await api.portalMe(); setMe(m); setOrg((o) => o || m.offices[0]?.org_id || ""); setSubs(await api.portalSubmissions()); }
    catch (e) { if (e instanceof ApiError && e.status === 401) setOut(true); else setErr(e); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {   // follow what the office does with the plans, without a refresh
    if (!me) return;
    const look = () => { if (document.visibilityState === "hidden") return;
      void api.portalSubmissions().then((s) => setSubs((old) => (JSON.stringify(old) === JSON.stringify(s) ? old : s)), () => undefined);
      void api.portalMe().then((m) => setMe((old) => (JSON.stringify(old) === JSON.stringify(m) ? old : m)), () => undefined); };
    const t = window.setInterval(look, LIVE_MS);
    document.addEventListener("visibilitychange", look);
    return () => { window.clearInterval(t); document.removeEventListener("visibilitychange", look); };
  }, [me?.id]);
  useEffect(() => { if (me?.offices.length) api.portalGrids().then(setGrids).catch(() => undefined); }, [me]);

  const grid = epsg ? Number(epsg) : undefined;
  const entry = method === "traverse" ? legs : points;
  const setEntry = method === "traverse" ? setLegs : setPoints;
  /** What will be sent, or why it cannot be yet. */
  const body = (): PortalPlan | string => {
    const filled = entry.filter((r) => r.some((x) => x.trim()));
    const common = { survey_plan_no: f.survey_plan_no.trim(), client_name: f.client_name.trim(), locality: f.locality.trim(), address: f.address.trim(),
      land_use: f.land_use.trim(), notes: f.notes.trim(), survey_date: f.survey_date || undefined, filename: fileName, epsg: grid };
    if (method === "traverse") {
      if (!Number.isFinite(num(start[0])) || !Number.isFinite(num(start[1]))) return "Give the starting point's easting and northing.";
      if (filled.length < 3) return "A traverse needs at least 3 legs.";
      for (const [i, r] of filled.entries()) {
        if (!joinBearing(r[1], r[2], r[3])) return `Leg ${i + 1}: degrees 0 to 359, minutes and seconds 0 to 59.`;
        if (!(num(r[4]) > 0)) return `Leg ${i + 1} needs a distance.`;
      }
      return { ...common, method, start: { beacon: "", easting: num(start[0]), northing: num(start[1]) }, plan_area_sqm: num(planArea) > 0 ? num(planArea) : undefined,
        legs: filled.map((r) => ({ beacon: r[0].trim(), bearing: joinBearing(r[1], r[2], r[3])!, distance_m: num(r[4]) })) };
    }
    if (filled.length < 3) return "A boundary needs at least 3 beacons.";
    for (const [i, r] of filled.entries()) if (!Number.isFinite(num(r[1])) || !Number.isFinite(num(r[2]))) return `Beacon ${i + 1} needs both coordinates.`;
    return { ...common, method, points: filled.map((r) => ({ beacon: r[0].trim(), x: num(r[1]), y: num(r[2]) })) };
  };
  const ready = body();
  const key = typeof ready === "string" ? "" : JSON.stringify(ready);
  const fresh = chk && chk.for === key ? chk.c : null;

  const take = (pts: { x: number; y: number; beacon: string }[], hint?: number | null) => {
    setMethod("coordinates");
    setPoints([...pts.map((p) => [p.beacon, String(p.x), String(p.y)]), ["", "", ""]]);
    if (hint) setEpsg(String(hint));
    setChk(null);
  };
  const openFile = async (picked: File | undefined) => {
    if (!picked) return;
    setErr(null); setChk(null); setFile(null);
    if (picked.size > MAX_DXF) { setErr(new Error("That file is too large (over 15 MB). Send only the parcel boundary.")); return; }
    const got = await run("file", async () => api.portalPlan(org, picked.name, await readBase64(picked)));
    if (!got) return;
    setFileName(picked.name);
    if (got.shapes.length === 1) { setFile(null); take(got.shapes[0].points, got.epsg); } else { setFile(got); if (got.epsg) setEpsg(String(got.epsg)); }
  };
  const usePaste = () => {
    const { rows: got, bad } = parseRows(paste, method);
    if (!got.length) { setErr(new Error("Nothing to use: put one row per line.")); return; }
    setEntry([...got.map((r) => (method === "traverse" ? [r[0], ...splitBearing(r[1]), r[2]] : r)), ...rows(1, method === "traverse" ? LEG : POINT)]);
    setPaste(""); setChk(null);
    setErr(bad.length ? new Error(`Lines ${bad.join(", ")} were left out: they did not have the values needed.`) : null);
  };
  const edit = (i: number, j: number, v: string) => setEntry((rs) => {
    const next = rs.map((r) => [...r]);
    next[i][j] = v;
    if (i === next.length - 1 && v.trim()) next.push(Array(next[i].length).fill(""));
    return next;
  });
  const remove = (i: number) => setEntry((rs) => (rs.length > 1 ? rs.filter((_, k) => k !== i) : rs));
  const check = async (e: FormEvent) => {
    e.preventDefault();
    if (typeof ready === "string") { setErr(new Error(ready)); return; }
    setErr(null);
    const got = await run("check", () => api.portalCheck(org, ready));
    if (got) setChk({ c: got, for: key });
  };
  const send = async () => {
    if (typeof ready === "string" || !fresh?.ok) return;
    const got = await run("send", () => api.portalSubmit(org, ready), "Sent to the office");
    if (got) { setFile(null); setChk(null); setF(blank); setFileName(""); setLegs(rows(4, LEG)); setPoints(rows(4, POINT)); setStart(["", ""]); setPlanArea(""); void load(); }
  };

  if (out) return (
    <div className="at-split">
      <section className="at-hero">
        <div className="at-brand"><span className="at-mark"><Icon name="pin" size={16} /></span><div><strong>GeoEstate</strong><small>Surveyor portal</small></div></div>
        <h2>Send survey plans to the Lands office. Carry your seal with them.</h2>
        <p>Licensed surveyors sign in once, upload their seal for the office to verify, and send plans straight into the approval chain.</p>
        <div className="at-feats">
          <div className="at-feat"><span className="at-ico"><Icon name="send" /></span><strong>Send a plan</strong><small>DWG, DXF, shapefile, GeoJSON, KML, CSV or typed beacons</small></div>
          <div className="at-feat"><span className="at-ico"><Icon name="seal" /></span><strong>Your seal</strong><small>Verified by the office, then printed on every extract</small></div>
          <div className="at-feat"><span className="at-ico"><Icon name="inbox" /></span><strong>Follow it through</strong><small>See who is examining it and why it was returned</small></div>
          <div className="at-feat"><span className="at-ico"><Icon name="grid" /></span><strong>Checked on the spot</strong><small>Closure, area and overlaps before you send</small></div>
        </div>
      </section>
      <section className="at-signin"><div>
        <h1>Sign in</h1>
        <p>Use your GeoEstate ID, with the email the Lands office has on its list of surveyors.</p>
        {problem && <p className="ge-notice ge-notice-warn" style={{ borderRadius: 8, padding: 10 }}>{problem}</p>}
        <a className="ge-btn ge-btn-primary" href={portalSignInUrl()}>Sign in with GeoEstate ID</a>
      </div></section>
    </div>);
  if (!me) return <div className="atlas"><main className="at-body"><ErrorText error={err} />{!err && <p className="ge-muted">Opening the surveyor portal…</p>}</main></div>;

  const waiting = subs.filter((s) => s.status === "pending").length;
  const nav: NavSection[] = [
    { label: "Workspace", items: [{ to: "/portal", label: "Dashboard", icon: "grid" }, { to: "/portal/send", label: "Send a plan", icon: "send" }] },
    { label: "Account", items: [{ to: "/portal/profile", label: "Profile and seal", icon: "seal" }] }];
  const title = view === "send" ? "Send a survey plan" : view === "profile" ? "Profile and seal" : "Dashboard";
  const sealStates = me.offices.map((o) => o.seal_state);
  const sealNote = !me.seal ? "Not uploaded" : sealStates.includes("verified") ? "Verified" : sealStates.includes("rejected") ? "Needs a new seal" : "Waiting for review";
  const upload = async (picked: File | undefined) => {
    if (!picked) return;
    if (picked.size > 600 * 1024) { setErr(new Error("That picture is too large. Use a PNG, JPEG or WebP under 600 KB.")); return; }
    setErr(null);
    const got = await run("seal", async () => api.portalSeal(picked.name, await readBase64(picked)), "Seal uploaded. The office will check it.");
    if (got) { setMe(got); setSealKey((k) => k + 1); }
  };

  return (
    <AtlasShell product="Surveyor portal" section="Surveyor portal" title={title} nav={nav} user={{ name: me.name, role: me.offices.length ? `Surveyor · ${me.offices.length} office${me.offices.length > 1 ? "s" : ""}` : "Surveyor" }}
      onSignOut={() => void api.portalSignOut().finally(() => window.location.assign("/portal"))}>
      {!me.offices.length && <p className="ge-notice ge-notice-info" style={{ borderRadius: 8, padding: 12 }}>No office has accepted {me.email} yet. Ask the Lands office you work with to add this email
        to its list of surveyors, then come back.</p>}
      <ErrorText error={err} />

      {view === "dashboard" && <>
        <div className="at-stats">
          <Stat label="Plans sent" value={subs.length} icon="send" />
          <Stat label="With the office" value={waiting} icon="inbox" note="waiting for a decision" />
          <Stat label="Registered" value={subs.filter((s) => s.status === "active").length} icon="pin" />
          <Stat label="Your seal" value={<span style={{ fontSize: 20 }}>{sealNote}</span>} icon="seal" />
        </div>
        {me.offices.length > 0 && me.seal && !sealStates.includes("verified") && <p className="ge-notice ge-notice-warn" style={{ borderRadius: 10, padding: 12 }}>Your seal is not verified by any office yet, so it will not appear on registered plans. <Link to="/portal/profile">See where it stands</Link>.</p>}
        {me.offices.length > 0 && !me.seal && <p className="ge-notice ge-notice-warn" style={{ borderRadius: 10, padding: 12 }}>Upload your seal so it can be printed with your plans. <Link to="/portal/profile">Upload it</Link>.</p>}
        <TabbedTable<PortalSubmission> rows={subs} per={8} empty="Nothing sent yet."
          tabs={[{ key: "all", label: "All", test: () => true }, { key: "pending", label: "With the office", test: (r) => r.status === "pending" },
            { key: "active", label: "Registered", test: (r) => r.status === "active" }, { key: "rejected", label: "Returned", test: (r) => r.status === "rejected" }]}
          match={(r, q) => `${r.plan_no} ${r.office} ${r.locality} ${r.client_name}`.toLowerCase().includes(q)}
          head={["Plan", "Office", "Sent", "Where it stands"]}
          row={(s) => <tr key={s.id}>
            <td><strong>{s.plan_no}</strong><small>{s.locality}{s.area_sqm ? ` · ${area(s.area_sqm)}` : ""}</small></td>
            <td>{s.office}</td><td>{when(s.sent_at)}</td>
            <td><Pill tone={s.status === "pending" ? "pending" : s.status}>{s.status_name}</Pill>
              {s.waiting_for && <small>Waiting for {s.waiting_for}</small>}{s.pin && <small>Parcel {s.pin}</small>}
              {s.reason && <small>Reason: {s.reason}{s.decided_by ? ` (${s.decided_by})` : ""}</small>}</td></tr>} />
      </>}

      {view === "profile" && <div className="at-grid2">
        <section className="at-card">
          <h2>Your seal</h2>
          <p className="ge-muted" style={{ marginTop: 0 }}>Upload a clear picture of your seal: PNG, JPEG or WebP, up to 600 KB, on a white or transparent background. The office checks it before it is printed on a plan.</p>
          <div className="at-row">
            {me.seal ? <div className="at-seal"><img key={sealKey} src={`${BASE}/portal/seal?v=${sealKey}`} alt="Your seal" /></div> : <div className="at-seal none">No seal uploaded yet</div>}
            <div>
              <label className="ge-btn ge-btn-primary" style={{ display: "inline-block" }}>{me.seal ? "Upload a new seal" : "Upload your seal"}
                <input type="file" accept="image/png,image/jpeg,image/webp" aria-label="Seal picture" className="sr-only" onChange={(e) => { void upload(e.target.files?.[0]); e.target.value = ""; }} /></label>
              {busy === "seal" && <p className="ge-muted">Uploading…</p>}
              {me.seal && <p className="ge-small ge-muted">A new picture is checked again. Until then, the seal an office has already verified stays in use.</p>}
            </div>
          </div>
        </section>
        <section className="at-card">
          <h2>Offices</h2>
          {!me.offices.length && <p className="ge-muted">None yet.</p>}
          {me.offices.map((o) => <div key={o.org_id} style={{ padding: "10px 0", borderTop: "1px solid var(--at-line)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 10 }}><strong>{o.name}</strong><Pill tone={o.seal_state}>{o.seal_state === "none" ? "No seal" : `Seal ${o.seal_state_name.toLowerCase()}`}</Pill></div>
            <small>{o.surcon_no || "No SURCON number"}{o.firm ? ` · ${o.firm}` : ""}{o.valid_until ? ` · accepted until ${day(o.valid_until)}` : ""}</small>
            {o.seal_reason && <small style={{ color: "var(--at-red)" }}>Returned: {o.seal_reason}</small>}</div>)}
        </section>
        <section className="at-card"><h2>Account</h2><p style={{ margin: 0 }}>{me.name}</p><small>{me.email}</small></section>
      </div>}

      {view === "send" && me.offices.length > 0 && <section className="at-card">
          {me.offices.length > 1 && <label className="ge-field">To which office<select value={org} onChange={(e) => { setOrg(e.target.value); setFile(null); setChk(null); }}>
            {me.offices.map((o) => <option key={o.org_id} value={o.org_id}>{o.name}</option>)}</select></label>}
          {me.offices.length === 1 && <p>To <strong>{me.offices[0].name}</strong>{me.offices[0].valid_until ? ` (accepted until ${day(me.offices[0].valid_until)})` : ""}</p>}
          <ErrorText error={err} />
          <div className="seg" role="group" aria-label="How the boundary is given" style={{ margin: "8px 0" }}>
            <button type="button" aria-pressed={method === "coordinates"} onClick={() => { setMethod("coordinates"); setChk(null); }}>Beacon coordinates</button>
            <button type="button" aria-pressed={method === "traverse"} onClick={() => { setMethod("traverse"); setChk(null); if (epsg === "4326") setEpsg(""); }}>Bearings and distances</button>
          </div>
          <label className="ge-field">Open the plan from a file: DWG, DXF, shapefile (.zip), GeoJSON, KML or a CSV list of beacons
            <input type="file" accept={PLAN_FORMATS} aria-label="Plan file" onChange={(e) => { void openFile(e.target.files?.[0]); e.target.value = ""; }} /></label>
          {busy === "file" && <p className="ge-muted">Reading the plan…</p>}
          {file && file.shapes.length > 1 && <fieldset className="ge-field"><legend>{fileName} has {file.shapes.length} boundaries. Which one is this plan?</legend>
            {file.shapes.slice(0, 60).map((s) => <label key={s.index} style={{ display: "flex", gap: 8 }}>
              <input type="radio" name="shape" onChange={() => take(s.points, file.epsg)} />
              {s.label || `Shape ${s.index + 1}`} · {s.points.length} beacons · {area(s.area_plan)}{s.layer ? ` · layer ${s.layer}` : ""}</label>)}</fieldset>}
          <label className="ge-field">Survey grid<select value={epsg} onChange={(e) => { setEpsg(e.target.value); setChk(null); }}>
            <option value="">The office's own grid</option>
            {grids.filter((g) => method === "coordinates" || g.epsg !== 4326).map((g) => <option key={g.epsg} value={g.epsg}>{g.name} · EPSG:{g.epsg}</option>)}</select></label>
          {method === "traverse" && <fieldset className="ge-field"><legend>Starting point</legend>
            <label className="ge-field">Easting (m)<input inputMode="decimal" value={start[0]} onChange={(e) => setStart([e.target.value, start[1]])} /></label>
            <label className="ge-field">Northing (m)<input inputMode="decimal" value={start[1]} onChange={(e) => setStart([start[0], e.target.value])} /></label>
            <label className="ge-field">Area on the plan (m², optional)<input inputMode="decimal" value={planArea} onChange={(e) => setPlanArea(e.target.value)} /></label></fieldset>}
          <p className="ge-small ge-muted" style={{ margin: "0 0 6px" }}>{method === "traverse"
            ? "One leg per row, in order round the parcel; the last leg returns to the starting point. Bearings are whole-circle from grid north."
            : "One beacon per row, in order round the parcel. Do not repeat the first beacon at the end."}</p>
          <div className="table-wrap"><table className="ge-table capture" aria-label={method === "traverse" ? "Traverse legs" : "Beacon coordinates"}>
            <thead><tr><th>#</th>{(method === "traverse" ? ["To beacon", "Degrees", "Minutes", "Seconds", "Distance (m)"] : ["Beacon", epsg === "4326" ? "Longitude" : "Easting", epsg === "4326" ? "Latitude" : "Northing"])
              .map((h) => <th key={h}>{h}</th>)}<th><span className="sr-only">Remove</span></th></tr></thead>
            <tbody>{entry.map((r, i) => <tr key={i}><td className="ge-muted">{i + 1}</td>
              {r.map((v, j) => <td key={j}><input aria-label={`${method === "traverse" ? ["To beacon", "Degrees", "Minutes", "Seconds", "Distance"][j] : ["Beacon", "Easting", "Northing"][j]} ${i + 1}`}
                value={v} inputMode={j ? "decimal" : undefined} className={j ? "mono" : undefined} onChange={(e) => edit(i, j, e.target.value)} /></td>)}
              <td><button type="button" className="ge-btn ge-btn-ghost ge-btn-sm" aria-label={`Remove row ${i + 1}`} onClick={() => remove(i)}>×</button></td></tr>)}</tbody>
          </table></div>
          <details className="paste"><summary>Paste rows from a spreadsheet or the survey plan</summary>
            <label className="sr-only" htmlFor="ppaste">Rows to paste</label>
            <textarea id="ppaste" rows={4} value={paste} onChange={(e) => setPaste(e.target.value)}
              placeholder={method === "traverse" ? "B2\t90°00'00\"\t30.000\nB3\t180 00 00\t20.000" : "B1\t512340.12\t998765.43\nB2\t512370.12\t998765.43"} />
            <button type="button" className="ge-btn ge-btn-sm" onClick={usePaste}>Use these rows</button></details>
          <form onSubmit={check} className="form-grid" style={{ marginTop: 14 }}>
            <label className="ge-field">Survey plan number<input required value={f.survey_plan_no} onChange={(e) => setF({ ...f, survey_plan_no: e.target.value })} /></label>
            <label className="ge-field">Prepared for<input value={f.client_name} onChange={(e) => setF({ ...f, client_name: e.target.value })} /></label>
            <label className="ge-field">Locality<input value={f.locality} onChange={(e) => setF({ ...f, locality: e.target.value })} /></label>
            <label className="ge-field">Address<input value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} /></label>
            <label className="ge-field">Land use<input value={f.land_use} onChange={(e) => setF({ ...f, land_use: e.target.value })} /></label>
            <label className="ge-field">Date of survey<input type="date" value={f.survey_date} onChange={(e) => setF({ ...f, survey_date: e.target.value })} /></label>
            <label className="ge-field wide">Notes for the examiner<textarea rows={3} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></label>
            <div className="wide">
              <button className="ge-btn" type="submit" disabled={busy === "check"}>Check and plot the boundary</button>
              {typeof ready === "string" && <span className="ge-muted ge-small" style={{ marginLeft: 8 }}>{ready}</span>}
            </div>
          </form>
          {chk && <>
            {!fresh && <p className="ge-small ge-muted">The plan has changed since this check. Check it again before sending.</p>}
            <div role="status" className={`ge-notice ${chk.c.ok ? "ge-notice-info" : "ge-notice-warn"}`} style={{ borderRadius: 8, marginTop: 10 }}>
              {chk.c.ok ? <p style={{ margin: 0 }}>The boundary is acceptable: {area(chk.c.area_sqm)}, perimeter {chk.c.perimeter_m.toFixed(1)} m.</p>
                : <ul style={{ margin: 0 }}>{chk.c.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
              {chk.c.closure && chk.c.closure.ratio != null && <p style={{ margin: "6px 0 0" }}>Misclosure {metres(chk.c.closure.misclosure_m)}, closure 1 in {chk.c.closure.ratio.toLocaleString("en-NG")}.</p>}
              {chk.c.warnings.map((w) => <p key={w} style={{ margin: "6px 0 0" }}>{w}</p>)}
            </div>
            <PlanDrawing beacons={chk.c.beacons} className="plot" />
          </>}
          {fresh?.ok && <button className="ge-btn ge-btn-primary" style={{ marginTop: 10 }} disabled={busy === "send"} onClick={() => void send()}>Send to the office</button>}
      </section>}
    </AtlasShell>
  );
}
