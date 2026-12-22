import { useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { AtlasShell, type NavSection } from "./Atlas";
import { Apps, licenceNotice } from "./Bar";
import { api } from "../lib/api";
import { ROLE_NAME } from "../lib/format";
import { brandLockup } from "../lib/identity";
import type { App, Me } from "../lib/types";

/** The office workspace: a sidebar of grouped sections, a top bar with the app switcher, and the licence notice. */
export default function OfficeShell({ me, onSignOut, children }: { me: Me; onSignOut: () => void; children: ReactNode }) {
  const [apps, setApps] = useState<App[]>([]);
  useEffect(() => { void api.apps().then(setApps, () => setApps([])); }, []);
  const loc = useLocation();
  const notice = licenceNotice(me.product);
  const lk = brandLockup(me);
  const write = me.role !== "viewer", boss = me.role === "registrar";
  const fees = !me.features.length || me.features.includes("fees");
  const nav: NavSection[] = [
    { label: "Register", items: [{ to: "/", label: "Register", icon: "grid" }, { to: "/map", label: "Map", icon: "map" },
      ...(write ? [{ to: "/parcels/new", label: "New parcel", icon: "plus" }, { to: "/approvals", label: "Approvals", icon: "check" }] : [])] },
    { label: "Land", items: [{ to: "/instruments", label: "Instruments", icon: "doc", end: false }, { to: "/enumeration", label: "Enumeration", icon: "layers", end: false },
      ...(fees ? [{ to: "/fees", label: "Fees", icon: "coin", end: false }] : [])] },
    { label: "Office", items: [{ to: "/team", label: "Team", icon: "users" }, ...(boss ? [{ to: "/surveyors", label: "Surveyors", icon: "seal", end: false }, { to: "/settings", label: "Settings", icon: "cog", end: false },
      { to: "/activity", label: "Activity", icon: "clock" }] : [])] }];
  const all = nav.flatMap((s) => s.items);
  const here = all.filter((i) => (i.to === "/" ? loc.pathname === "/" : loc.pathname === i.to || loc.pathname.startsWith(`${i.to}/`))).sort((a, b) => b.to.length - a.to.length)[0];
  return (
    <AtlasShell product={lk.branded ? lk.name : "Land Registry"} section={me.org_name ?? "GeoEstate staff"} logo={lk.logo_url} nav={nav} title={here?.label ?? "Land Registry"} wide
      user={{ name: me.name, role: `${ROLE_NAME[me.role]}${me.org_name ? ` · ${me.org_name}` : ""}` }} onSignOut={onSignOut}
      topRight={<Apps apps={apps} />}
      banner={notice ? <div className={`ge-notice ge-notice-${notice.tone}`} role="status">{notice.text}</div> : undefined}>
      {children}
    </AtlasShell>
  );
}
