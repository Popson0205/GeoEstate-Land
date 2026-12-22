import type { App, Control, DxfRead, EnumFeature, EnumResult, EnumSource, GeohubProject, Workflow, AuditEntry, Check, Grid, HolderData, Home, Instrument, InstrumentKind, Kinds, Me, OrgSettings, Parcel, ParcelRow, PartyDetail, PartyIn, PartyRow, PublicResult, Register, ArrearsRow, Charge, FeeSummary, Notice, Rates, Receipt, RentRun, Statement, RoleInfo, Member, Chains, QueueItem, SurveyorList, PortalMe, PortalPlan, PortalCheck, PortalSubmission, SurveyorListed, InboxItem } from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string, public body?: Record<string, unknown>) { super(message); }
}
export const BASE = import.meta.env.VITE_API_URL ?? "/api";

/** Signed in by cookie; every change carries X-GeoEstate so another site's form cannot make one. */
export async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(BASE + path, { method, credentials: "same-origin",
      headers: { "X-GeoEstate": "1", ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "Can't reach Land Registry. Check your connection.");
  }
  if (!res.ok) {
    let p: Record<string, unknown> = {};
    try { p = await res.json(); } catch { /* not JSON */ }
    if (res.status === 401 && path !== "/me" && !path.startsWith("/portal")) window.dispatchEvent(new CustomEvent("land:signed-out", { detail: p.detail }));
    throw new ApiError(res.status, String(p.detail ?? p.title ?? res.statusText), p.code as string | undefined, p);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

export const portalSignInUrl = () => `${BASE}/portal/auth/sign-in`;
export const signInUrl = (next = window.location.pathname + window.location.search) => `${BASE}/auth/sign-in?next=${encodeURIComponent(next)}`;
const q = (o: Record<string, string | undefined>) => {
  const s = new URLSearchParams(Object.entries(o).filter(([, v]) => v) as [string, string][]);
  return s.size ? `?${s}` : "";
};

export interface CaptureBody {
  method: "traverse" | "coordinates"; epsg?: number;
  start?: { easting: number; northing: number; beacon: string };
  legs?: { bearing: string; distance_m: number; beacon: string }[];
  points?: { x: number; y: number; beacon: string }[];
  plan_area_sqm?: number;
  close_to_start?: boolean; close_reason?: string;
}
export type ParcelDetails = { land_use?: string; address?: string; locality?: string; notes?: string; survey_plan_no?: string; surveyor?: string; surveyor_id?: string | null; survey_date?: string | null };

export const api = {
  me: () => req<Me>("GET", "/me"),
  apps: () => req<App[]>("GET", "/apps"),
  signOut: () => req<void>("POST", "/auth/sign-out"),
  grids: () => req<Grid[]>("GET", "/grids"),
  settings: () => req<OrgSettings>("GET", "/settings"),
  saveSettings: (b: { default_epsg: number; pin_prefix: string; closure_ratio: number; overlap_tolerance_sqm: number; title_prefix?: string; public_lookup?: string }) => req<OrgSettings>("PUT", "/settings", b),
  home: () => req<Home>("GET", "/home"),
  check: (b: CaptureBody) => req<Check>("POST", "/parcels/check", b),
  registerParcel: (b: CaptureBody & ParcelDetails) => req<Parcel>("POST", "/parcels", b),
  parcels: (f: { q?: string; status?: string } = {}) => req<ParcelRow[]>("GET", `/parcels${q(f)}`),
  fabric: () => req<GeoJSON.FeatureCollection & { bbox: [number, number, number, number] | null }>("GET", "/parcels.geojson"),
  parcel: (id: string) => req<Parcel>("GET", `/parcels/${id}`),
  update: (id: string, b: ParcelDetails) => req<Parcel>("PATCH", `/parcels/${id}`, b),
  retire: (id: string, reason: string) => req<Parcel>("POST", `/parcels/${id}/retire`, { reason }),
  register: (id: string) => req<Register>("GET", `/parcels/${id}/register`),
  kinds: () => req<Kinds>("GET", "/register/kinds"),
  lodge: (id: string, b: LodgeBody) => req<Instrument & { warnings?: string[] }>("POST", `/parcels/${id}/instruments`, b),
  equalParts: (id: string, n: number, bearing: number) => req<EqualPartsPreview>("POST", `/parcels/${id}/subdivision/equal-parts`, { n, bearing }),
  instruments: (status = "lodged") => req<Instrument[]>("GET", `/instruments?status=${status}`),
  instrument: (id: string) => req<Instrument>("GET", `/instruments/${id}`),
  registerInstrument: (id: string, note = "") => req<Instrument>("POST", `/instruments/${id}/register`, { note }),
  rejectInstrument: (id: string, note: string) => req<Instrument>("POST", `/instruments/${id}/reject`, { note }),
  withdrawInstrument: (id: string) => req<Instrument>("POST", `/instruments/${id}/withdraw`),
  parties: (q: string) => req<PartyRow[]>("GET", `/parties${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  party: (id: string) => req<PartyDetail>("GET", `/parties/${id}`),
  publicRegistry: (slug: string) => req<{ name: string; shows_holders: boolean }>("GET", `/public/${encodeURIComponent(slug)}`),
  publicLookup: (slug: string, q: string) => req<PublicResult>("GET", `/public/${encodeURIComponent(slug)}/lookup?q=${encodeURIComponent(q)}`),
  approveParcel: (id: string, note = "") => req<Parcel>("POST", `/parcels/${id}/approve`, { note }),
  rejectParcel: (id: string, note: string) => req<Parcel>("POST", `/parcels/${id}/reject`, { note }),
  teamRoles: () => req<RoleInfo[]>("GET", "/team/roles"),
  members: () => req<Member[]>("GET", "/team/members"),
  setRole: (userId: string, role: string | null) => req<unknown>("PUT", `/team/members/${userId}`, { role }),
  chains: () => req<Chains>("GET", "/settings/chains"),
  saveChains: (chains: Record<string, string[]>) => req<Chains>("PUT", "/settings/chains", { chains }),
  surveyors: () => req<SurveyorList>("GET", "/surveyors"),
  portalSwitch: (enabled: boolean) => req<SurveyorList>("PUT", "/surveyors/portal", { enabled }),
  addSurveyor: (b: { name: string; email: string; surcon_no: string; firm: string; valid_until?: string; invite?: boolean }) => req<SurveyorList>("POST", "/surveyors", b),
  reinviteSurveyor: (id: string) => req<SurveyorList>("POST", `/surveyors/${id}/invite`),
  changeSurveyor: (id: string, b: Record<string, unknown>) => req<SurveyorList>("PATCH", `/surveyors/${id}`, b),
  removeSurveyor: (id: string) => req<SurveyorList>("DELETE", `/surveyors/${id}`),
  surveyorsListed: () => req<SurveyorListed[]>("GET", "/surveyors-listed"),
  surveyorsInbox: () => req<InboxItem[]>("GET", "/surveyors-inbox"),
  verifySeal: (id: string) => req<SurveyorList>("POST", `/surveyors/${id}/seal/verify`, {}),
  rejectSeal: (id: string, note: string) => req<SurveyorList>("POST", `/surveyors/${id}/seal/reject`, { note }),
  portalSeal: (filename: string, content_b64: string) => req<PortalMe>("POST", "/portal/seal", { filename, content_b64 }),
  portalMe: () => req<PortalMe>("GET", "/portal/me"),
  portalPlan: (org: string, filename: string, content_b64: string) => req<DxfRead>("POST", `/portal/offices/${org}/plan`, { filename, content_b64 }),
  portalGrids: () => req<Grid[]>("GET", "/portal/grids"),
  portalCheck: (org: string, b: PortalPlan) => req<PortalCheck>("POST", `/portal/offices/${org}/check`, b),
  portalSubmit: (org: string, b: PortalPlan) => req<PortalSubmission>("POST", `/portal/offices/${org}/submissions`, b),
  portalSubmissions: () => req<PortalSubmission[]>("GET", "/portal/submissions"),
  portalSignOut: () => req<void>("POST", "/portal/auth/sign-out"),
  approvals: () => req<QueueItem[]>("GET", "/approvals"),
  workflow: () => req<Workflow>("GET", "/settings/workflow"),
  saveWorkflow: (steps: Partial<Workflow>) => req<Workflow>("PUT", "/settings/workflow", { steps }),
  control: (epsg: number) => req<Control>("GET", `/control?epsg=${epsg}`),
  addControl: (b: { epsg: number; name: string; plan_e: number; plan_n: number; true_e: number; true_n: number; notes?: string }) => req<Control>("POST", "/control", b),
  removeControl: (id: string) => req<Control>("DELETE", `/control/${id}`),
  setCorrection: (epsg: number, method: string) => req<Control>("PUT", "/settings/corrections", { epsg, method }),
  importDxf: (filename: string, content: string) => req<DxfRead>("POST", "/parcels/import/dxf", { filename, content }),
  geohubForms: () => req<GeohubProject[]>("GET", "/enumeration/geohub"),
  sources: () => req<EnumSource[]>("GET", "/enumeration/sources"),
  source: (id: string) => req<EnumSource>("GET", `/enumeration/sources/${id}`),
  addSource: (b: { project_id: string; form_id: string; field_map: Record<string, string>; defaults: Record<string, string> }) => req<EnumSource>("POST", "/enumeration/sources", b),
  patchSource: (id: string, b: { field_map?: Record<string, string>; defaults?: Record<string, string> }) => req<EnumSource>("PATCH", `/enumeration/sources/${id}`, b),
  removeSource: (id: string) => req<void>("DELETE", `/enumeration/sources/${id}`),
  enumFeatures: (id: string, status: string, after = 0) => req<{ features: EnumFeature[]; next: number | null }>("GET", `/enumeration/sources/${id}/features?status=${status}&after=${after}`),
  enumCheck: (id: string, feature_ids: string[]) => req<EnumResult[]>("POST", `/enumeration/sources/${id}/check`, { feature_ids }),
  enumImport: (id: string, feature_ids: string[], lodge_claims: boolean, close?: Record<string, string>) =>
    req<EnumResult[]>("POST", `/enumeration/sources/${id}/import`, { feature_ids, lodge_claims, ...(close ? { close } : {}) }),
  enumClaims: (id: string) => req<{ pin: string; ok: boolean; number?: string; problems?: string[] }[]>("POST", `/enumeration/sources/${id}/claims`),
  charges: (f: { state?: string; kind?: string; year?: string; q?: string; party_id?: string; offset?: string } = {}) => req<{ total: number; items: Charge[] }>("GET", `/charges${q(f)}`),
  feeSummary: (year?: string) => req<FeeSummary>("GET", `/fees/summary${q({ year })}`),
  arrears: () => req<ArrearsRow[]>("GET", "/fees/arrears"),
  parcelCharges: (id: string) => req<Statement>("GET", `/parcels/${id}/charges`),
  charge: (id: string) => req<Charge>("GET", `/charges/${id}`),
  notice: (id: string) => req<Notice>("GET", `/charges/${id}/notice`),
  receipt: (id: string) => req<Receipt>("GET", `/payments/${id}/receipt`),
  raiseCharge: (parcel: string, b: { kind: string; amount_ngn: number; description?: string; due_on?: string | null; period_year?: number | null }) => req<Charge>("POST", `/parcels/${parcel}/charges`, b),
  instrumentFee: (id: string, amount_ngn?: number) => req<Charge>("POST", `/instruments/${id}/fee`, amount_ngn ? { amount_ngn } : {}),
  runRent: (year: number, dry_run: boolean) => req<RentRun>("POST", "/fees/ground-rent/run", { year, dry_run }),
  pay: (id: string, b: { amount_ngn: number; paid_on?: string | null; method: string; reference?: string; note?: string }) => req<{ payment_id: string; receipt_no: string; charge: Charge }>("POST", `/charges/${id}/payments`, b),
  voidPayment: (id: string, reason: string) => req<Charge>("POST", `/payments/${id}/void`, { reason }),
  waive: (id: string, reason: string) => req<Charge>("POST", `/charges/${id}/waive`, { reason }),
  cancelCharge: (id: string, reason: string) => req<Charge>("POST", `/charges/${id}/cancel`, { reason }),
  rates: () => req<Rates>("GET", "/settings/fees"),
  saveRates: (b: Omit<Rates, "instrument_kinds">) => req<Rates>("PUT", "/settings/fees", b),
  audit: (before?: number) => req<AuditEntry[]>("GET", `/audit${before ? `?before=${before}` : ""}`),
};

export interface LodgeBody {
  kind: InstrumentKind; instrument_date?: string | null; reference?: string; consideration_ngn?: number | null; details?: string;
  title_kind?: string; title_no?: string; purpose?: string; term_years?: number | null; starts_on?: string | null; ground_rent_ngn?: number | null;
  holders?: HolderData[]; party?: PartyIn; amount_ngn?: number | null; encumbrance_id?: string; register_now?: boolean;
  cut?: [number, number][]; cut_epsg?: number | null; parcels?: string[];
  equal_n?: number; equal_bearing?: number;
}
export interface EqualPartsPreview { cuts: [number, number][][]; pieces: { area_sqm: number; perimeter_m: number; geometry: GeoJSON.Polygon }[] }
