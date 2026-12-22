import { useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";

/** The dark workspace style (navy, teal accent): a sidebar of grouped sections, a top bar and content. Used by the surveyor portal and the office Surveyors panel. */
const ICONS: Record<string, string> = {
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  send: "M22 2 11 13M22 2l-7 20-4-9-9-4z",
  user: "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  users: "M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8",
  seal: "M12 2l2.4 2.1 3.2-.3 1 3 2.8 1.6-.9 3.1 1.4 2.9-2.4 2.1-.3 3.2-3 1L12 22l-2.4-2.1-3.2.3-1-3-2.8-1.6.9-3.1L2.1 9.6l2.4-2.1.3-3.2 3-1zM9 12l2 2 4-4",
  inbox: "M22 12h-6l-2 3h-4l-2-3H2M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.7 4H7.3a2 2 0 0 0-1.8 1.1z",
  cog: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 0 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 0 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 0 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 0 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z",
  back: "M19 12H5M12 19l-7-7 7-7",
  bell: "M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0",
  search: "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3",
  out: "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9",
  pin: "M21 10c0 7-9 13-9 13S3 17 3 10a9 9 0 0 1 18 0zM12 13a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  menu: "M3 6h18M3 12h18M3 18h18",
  plus: "M12 5v14M5 12h14",
  doc: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h8",
  coin: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM15 9.5a3 3 0 0 0-3-1.5c-1.7 0-3 .9-3 2.2 0 3 6 1.6 6 4.600 0 1.300-1.300 2.200-3 2.200a3.200 3.200 0 0 1-3-1.600M12 6v2M12 16v2",
  check: "M22 11.1V12a10 10 0 1 1-5.900-9.100M22 4 12 14l-3-3",
  clock: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2",
  layers: "M12 2 2 7l10 5 10-5zM2 17l10 5 10-5M2 12l10 5 10-5",
  map: "M1 6v16l7-4 8 4 7-4V2l-7 4-8-4zM8 2v16M16 6v16",
};
export function Icon({ name, size = 18 }: { name: string; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[name] ?? ICONS.grid} /></svg>;
}

export interface NavItem { to: string; label: string; icon: string; count?: number; end?: boolean }
export interface NavSection { label: string; items: NavItem[] }

export function AtlasShell({ product, section, nav, foot, user, search, onSearch, onSignOut, title, children, topRight, banner, logo, wide }: {
  topRight?: ReactNode; banner?: ReactNode; logo?: string | null; wide?: boolean; product: string; section: string; nav: NavSection[]; foot?: NavItem[]; user: { name: string; role: string };
  search?: string; onSearch?: (v: string) => void; onSignOut?: () => void; title: string; children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const initials = user.name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
  return (
    <div className="atlas">
      <aside className={`at-side${open ? " is-open" : ""}`} aria-label="Sections">
        <div className="at-brand">{logo ? <img className="at-logo" src={logo} alt="" /> : <span className="at-mark"><Icon name="pin" size={16} /></span>}<div><strong>{logo ? product : "GeoEstate"}</strong><small>{logo ? section : product}</small></div></div>
        <nav>
          {nav.map((s) => <div key={s.label} className="at-group"><div className="at-label">{s.label}</div>
            {s.items.map((i) => <NavLink key={i.to} to={i.to} end={i.end ?? true} className={({ isActive }) => `at-item${isActive ? " is-on" : ""}`} onClick={() => setOpen(false)}>
              <Icon name={i.icon} /><span>{i.label}</span>{!!i.count && <em>{i.count}</em>}</NavLink>)}</div>)}
        </nav>
        <div className="at-foot">
          {foot?.map((i) => i.to.startsWith("http") || (i.to.startsWith("/") && i.end === false)
            ? <a key={i.to} className="at-item" href={i.to}><Icon name={i.icon} /><span>{i.label}</span></a>
            : <NavLink key={i.to} to={i.to} className="at-item"><Icon name={i.icon} /><span>{i.label}</span></NavLink>)}
          <div className="at-user"><span className="at-avatar">{initials}</span><div><strong>{user.name}</strong><small>{user.role}</small></div>
            {onSignOut && <button className="at-icon" onClick={onSignOut} aria-label="Sign out" title="Sign out"><Icon name="out" /></button>}</div>
        </div>
      </aside>
      <div className="at-main">
        <header className="at-top">
          <button className="at-icon at-burger" aria-label="Menu" onClick={() => setOpen(!open)}><Icon name="menu" /></button>
          <div className="at-crumb"><small>{section}</small><p className="at-title">{title}</p></div>
          {onSearch && <label className="at-search"><Icon name="search" size={16} /><span className="sr-only">Search</span>
            <input placeholder="Search" value={search ?? ""} onChange={(e) => onSearch(e.target.value)} /></label>}
          {topRight}
          <span className="at-icon" title="Notifications"><Icon name="bell" /></span>
        </header>
        {banner}
        <main className={`at-body${wide ? " is-wide" : ""}`} id="main">{children}</main>
      </div>
    </div>
  );
}

export const Stat = ({ label, value, icon, note }: { label: string; value: ReactNode; icon: string; note?: string }) => (
  <div className="at-stat"><div><small>{label}</small><strong>{value}</strong>{note && <span>{note}</span>}</div><span className="at-ico"><Icon name={icon} /></span></div>);

const PILL: Record<string, string> = { active: "ok", verified: "ok", accepted: "ok", pending: "wait", rejected: "bad", suspended: "bad", retired: "off", none: "off" };
export const Pill = ({ tone, children }: { tone: string; children: ReactNode }) => <span className={`at-pill is-${PILL[tone] ?? "off"}`}>{children}</span>;

/** Tabs over a filtered, paged table card. */
export function TabbedTable<T>({ tabs, rows, match, head, row, empty, per = 8 }: {
  tabs: { key: string; label: string; test: (r: T) => boolean }[]; rows: T[]; match: (r: T, q: string) => boolean;
  head: string[]; row: (r: T) => ReactNode; empty: string; per?: number;
}) {
  const [tab, setTab] = useState(tabs[0].key);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(0);
  const t = tabs.find((x) => x.key === tab) ?? tabs[0];
  const shown = rows.filter((r) => t.test(r) && (!q.trim() || match(r, q.trim().toLowerCase())));
  const pages = Math.max(1, Math.ceil(shown.length / per));
  const at = Math.min(page, pages - 1);
  return (
    <section className="at-card">
      <div className="at-tabs" role="tablist">{tabs.map((x) => <button key={x.key} role="tab" aria-selected={x.key === tab} onClick={() => { setTab(x.key); setPage(0); }}>
        {x.label}<em>{rows.filter(x.test).length}</em></button>)}
        <label className="at-filter"><span className="sr-only">Filter</span><input placeholder="Filter" value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} /></label></div>
      {!shown.length ? <p className="at-empty">{empty}</p> : <div className="at-scroll"><table className="at-table"><thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{shown.slice(at * per, at * per + per).map((r) => row(r))}</tbody></table></div>}
      <footer className="at-pager"><span>{shown.length ? `${at * per + 1}–${Math.min(shown.length, at * per + per)} of ${shown.length}` : "0 results"}</span>
        <div><button disabled={at === 0} onClick={() => setPage(at - 1)}>Previous</button><button disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>Next</button></div></footer>
    </section>);
}
