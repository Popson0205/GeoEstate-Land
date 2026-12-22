import TeamPage from "./pages/TeamPage";
import ApprovalsPage from "./pages/ApprovalsPage";
import { useCallback, useEffect, useState } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import OfficeShell from "./components/OfficeShell";
import { ApiError, api, signInUrl } from "./lib/api";
import { applyOrgBrand } from "./lib/identity";
import type { Me } from "./lib/types";
import ActivityPage from "./pages/ActivityPage";
import HomePage from "./pages/HomePage";
import MapPage from "./pages/MapPage";
import NewParcelPage from "./pages/NewParcelPage";
import ParcelPage from "./pages/ParcelPage";
import SettingsPage from "./pages/SettingsPage";
import SignedOutPage from "./pages/SignedOutPage";
import ExtractPage from "./pages/ExtractPage";
import InstrumentPage from "./pages/InstrumentPage";
import InstrumentsPage from "./pages/InstrumentsPage";
import LodgePage from "./pages/LodgePage";
import PartyPage from "./pages/PartyPage";
import PublicLookupPage from "./pages/PublicLookupPage";
import ControlPage from "./pages/ControlPage";
import LayoutImportPage from "./pages/LayoutImportPage";
import EnumerationPage from "./pages/EnumerationPage";
import EnumSourcePage from "./pages/EnumSourcePage";
import ChargePage from "./pages/ChargePage";
import { NoticePage, ReceiptPage } from "./pages/ChargeDocPage";
import FeesPage from "./pages/FeesPage";
import PortalPage from "./pages/PortalPage";
import SurveyorsPage from "./pages/SurveyorsPage";

/** Land Registry has no sign-in page of its own: someone not signed in goes to Geohub and comes straight back. */
/** The shared GeoEstate launch screen (public/geoestate-splash.js): say what is happening while the app starts, and when it is ready. */
const splash = (window as unknown as { GeoEstateSplash?: { step: (t: string, p?: number) => void; done: () => void } }).GeoEstateSplash;

export default function App() {
  const loc = useLocation();
  const [me, setMe] = useState<Me | null>(null);
  const [stop, setStop] = useState<string | null>(null);
  const out = loc.pathname === "/signed-out";
  const open = loc.pathname.startsWith("/lookup/");          // the public lookup: no sign-in
  const portal = loc.pathname === "/portal" || loc.pathname.startsWith("/portal/");                 // the surveyor portal: its own sign-in, no office

  const load = useCallback(async () => {
    splash?.step("Checking your GeoEstate ID", 40);
    try { const m = await api.me(); splash?.step("Opening the register", 80); applyOrgBrand(m.org_brand); setMe(m); }
    catch (e) {
      if (e instanceof ApiError && e.status === 401 && e.code !== "no_product") { splash?.step("Taking you to sign in", 90); window.location.assign(signInUrl()); return; }
      setStop(e instanceof Error ? e.message : "Land Registry could not open.");
    }
  }, []);
  useEffect(() => { if (!out && !open && !portal) void load(); }, [load, out, open, portal]);
  useEffect(() => { if (me || stop || out || open || portal) splash?.done(); }, [me, stop, out, open, portal]);
  useEffect(() => {
    const gone = (e: Event) => {
      const why = (e as CustomEvent).detail;
      window.location.assign(`/signed-out?reason=${encodeURIComponent(typeof why === "string" ? why : "Your sign-in has ended. Sign in again.")}`);
    };
    window.addEventListener("land:signed-out", gone);
    return () => window.removeEventListener("land:signed-out", gone);
  }, []);

  if (portal) return <PortalPage />;
  if (me && loc.pathname.startsWith("/surveyors")) return <SurveyorsPage me={me} />;
  if (open) return <Routes><Route path="/lookup/:slug" element={<PublicLookupPage />} /></Routes>;
  if (out) return <SignedOutPage />;
  if (stop) return <SignedOutPage reason={stop} />;
  if (!me) return <p className="loading">Opening Land Registry…</p>;
  const signOut = async () => {
    try { await api.signOut(); } finally { window.location.assign("/signed-out?bye=1"); }
  };
  return (
    <OfficeShell me={me} onSignOut={signOut}>
      <div className="office-page">
        <Routes>
          <Route path="/" element={<HomePage me={me} />} />
          <Route path="/map" element={<MapPage />} />
          <Route path="/parcels/new" element={<NewParcelPage me={me} />} />
          <Route path="/parcels/import" element={<LayoutImportPage me={me} />} />
          <Route path="/parcels/:id" element={<ParcelPage me={me} />} />
          <Route path="/parcels/:id/lodge" element={<LodgePage me={me} />} />
          <Route path="/parcels/:id/extract" element={<ExtractPage me={me} />} />
          <Route path="/enumeration" element={<EnumerationPage me={me} />} />
          <Route path="/enumeration/:id" element={<EnumSourcePage me={me} />} />
          <Route path="/instruments" element={<InstrumentsPage />} />
          <Route path="/instruments/:id" element={<InstrumentPage me={me} />} />
          <Route path="/fees" element={<FeesPage me={me} />} />
          <Route path="/charges/:id" element={<ChargePage me={me} />} />
          <Route path="/charges/:id/notice" element={<NoticePage me={me} />} />
          <Route path="/receipts/:id" element={<ReceiptPage me={me} />} />
          <Route path="/parties/:id" element={<PartyPage />} />
          <Route path="/settings" element={<SettingsPage me={me} />} />
          <Route path="/settings/control" element={<ControlPage me={me} />} />
          <Route path="/team" element={<TeamPage me={me} />} />
          <Route path="/approvals" element={<ApprovalsPage />} />
          <Route path="/activity" element={<ActivityPage />} />
          <Route path="*" element={<div className="ge-card"><h1>Not found</h1><p><a href="/">Back to the register</a></p></div>} />
        </Routes>
      </div>
    </OfficeShell>
  );
}
