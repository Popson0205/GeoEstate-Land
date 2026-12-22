import { useEffect, useRef, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { ROLE_NAME } from "../lib/format";
import { brandLockup } from "../lib/identity";
import type { App, Me } from "../lib/types";

const WHAT: Record<string, string> = { hub: "Field data, maps and dashboards", land: "Parcels, titles and transfers",
  check: "Location and due-diligence reports", farm: "Crop monitoring from satellite and drone" };
const NOTE: Record<string, [string, string]> = { demo: ["Demo", "ge-badge-info"], grace: ["Renewal due", "ge-badge-warn"],
  expired: ["Read-only", "ge-badge-bad"], suspended: ["Suspended", "ge-badge-bad"] };
const longDay = (d: string | null) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : "");

/** What the licence means today, in Geohub's words (the GeoEstate UI kit's licenceNotice). */
export function licenceNotice(p: Me["product"]): { tone: string; text: string } | null {
  if (!p) return null;
  if (p.status === "expired") return { tone: "bad", text: "Your organization's Land Registry subscription has ended, so it is read-only: you can view and export your work but not add or change anything. Renew with GeoEstate NIG Limited to carry on." };
  if (p.status === "grace") return { tone: "warn", text: `Your organization's Land Registry subscription ended on ${longDay(p.subscription_ends)}. Everything works until ${longDay(p.grace_ends)}; after that it is read-only. Renew with GeoEstate NIG Limited.` };
  if (p.status === "demo") return { tone: "info", text: `You are on a Land Registry demo until ${longDay(p.subscription_ends)}. Ask GeoEstate NIG Limited for an invoice to keep using it.` };
  return null;
}

export function Apps({ apps }: { apps: App[] }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("mousedown", away); window.addEventListener("keydown", esc);
    return () => { window.removeEventListener("mousedown", away); window.removeEventListener("keydown", esc); };
  }, [open]);
  if (apps.length < 2) return null;
  return (
    <div className="ge-apps" ref={ref}>
      <button type="button" className="ge-apps-btn" aria-label="GeoEstate apps" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">{[5.5, 12, 18.5].flatMap((y) => [5.5, 12, 18.5].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.8" fill="currentColor" />))}</svg>
      </button>
      {open && (
        <div className="ge-apps-pop" role="menu" aria-label="GeoEstate apps">
          <div className="ge-apps-head"><strong>GeoEstate apps</strong><span>One sign-in for all of them</span></div>
          {apps.map((a) => {
            const body = <>
              <span className="ge-app-tile" aria-hidden="true">{a.name.slice(0, 1)}</span>
              <span className="ge-app-text"><strong>{a.name}</strong><span>{a.current ? "You are here" : WHAT[a.product] ?? ""}</span></span>
              {NOTE[a.status] && <span className={`ge-badge ${NOTE[a.status][1]}`}>{NOTE[a.status][0]}</span>}
            </>;
            const cls = `ge-app ge-app-${a.product}`;
            if (a.current) return <div key={a.product} className={`${cls} is-here`} role="menuitem" aria-current="page">{body}</div>;
            if (!a.url) return <div key={a.product} className={`${cls} is-off`} role="menuitem" aria-disabled="true">{body}</div>;
            return <a key={a.product} className={cls} role="menuitem" href={a.url} target="_blank" rel="noopener">{body}</a>;   // each app in its own tab
          })}
        </div>
      )}
    </div>
  );
}

/** GeoEstate's top bar (from the UI kit), with Land Registry's sections. */
export default function Bar({ me, onSignOut }: { me: Me; onSignOut: () => void }) {
  const [apps, setApps] = useState<App[]>([]);
  const [open, setOpen] = useState(false);
  useEffect(() => { void api.apps().then(setApps, () => setApps([])); }, []);
  const notice = licenceNotice(me.product);
  const loc = useLocation();
  const [more, setMore] = useState(false);
  const moreRef = useRef<HTMLDivElement>(null);
  useEffect(() => { setMore(false); }, [loc.pathname]);
  useEffect(() => {
    if (!more) return;
    const away = (e: MouseEvent) => { if (moreRef.current && !moreRef.current.contains(e.target as Node)) setMore(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setMore(false); };
    window.addEventListener("mousedown", away); window.addEventListener("keydown", esc);
    return () => { window.removeEventListener("mousedown", away); window.removeEventListener("keydown", esc); };
  }, [more]);
  // what people use every day stays on the bar; running the office goes under one menu, so the bar fits
  const links: [string, string, boolean][] = [["/", "Register", true], ["/map", "Map", true], ["/instruments", "Instruments", true], ["/enumeration", "Enumeration", true],
    ["/fees", "Fees", !me.features.length || me.features.includes("fees")], ["/parcels/new", "New parcel", me.role !== "viewer"], ["/approvals", "Approvals", me.role !== "viewer"]];
  const office: [string, string, boolean][] = [["/team", "Team", true], ["/surveyors", "Surveyors", me.role === "registrar"], ["/settings", "Settings", me.role === "registrar"], ["/activity", "Activity", me.role === "registrar"]];
  const shown = office.filter((l) => l[2]);
  const inOffice = shown.some(([to]) => loc.pathname === to || loc.pathname.startsWith(`${to}/`));
  return (
    <>
      <header className="ge-bar">
        {(() => { const lk = brandLockup(me); return (
          <a className="ge-brand" href="/">
            <img src={lk.logo_url ?? "/logo.png"} alt="" />
            {lk.branded ? <span>{lk.name}</span> : <span>GeoEstate <strong>Land Registry</strong></span>}
          </a>
        ); })()}
        <nav className={`land-nav${open ? " is-open" : ""}`} aria-label="Sections" onClick={() => setOpen(false)}>
          {links.filter((l) => l[2]).map(([to, label]) => <NavLink key={to} to={to} end={to === "/" || to === "/parcels/new"}>{label}</NavLink>)}
          <div className={`land-more${more ? " is-open" : ""}`} ref={moreRef} onClick={(e) => e.stopPropagation()}>
            <button type="button" className={`land-more-btn${inOffice ? " active" : ""}`} aria-haspopup="menu" aria-expanded={more} onClick={() => setMore((v) => !v)}>Office ▾</button>
            <div className="land-more-pop" role="menu" aria-label="Office" onClick={() => setOpen(false)}>
              {shown.map(([to, label]) => <NavLink key={to} to={to} role="menuitem">{label}</NavLink>)}
            </div>
          </div>
        </nav>
        <span className="ge-spacer" />
        <Apps apps={apps} />
        <div className="ge-who" title={`${me.name} · ${me.org_name ?? "GeoEstate staff"} · ${ROLE_NAME[me.role]}`}>{me.name}<span>{me.org_name ?? "GeoEstate staff"} · {ROLE_NAME[me.role]}</span></div>
        <button type="button" className="ge-btn ge-btn-ghost ge-btn-sm" onClick={onSignOut}>Sign out</button>
        <button type="button" className="ge-btn ge-btn-sm land-menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}>Menu</button>
      </header>
      {notice && <div className={`ge-notice ge-notice-${notice.tone}`} role="status">{notice.text}</div>}
    </>
  );
}
