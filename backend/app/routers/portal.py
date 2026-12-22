"""The surveyor portal: an outside licensed surveyor sends a survey plan to an office that has accepted them.

They sign in with their own GeoEstate ID (a portal client in Geohub), which needs no office, licence or seat. What they may
do is decided here, from the office's list of surveyors: they send plans to offices that listed their email, see only their
own submissions, and never read the register. A submission arrives as a pending parcel, lodged by the surveyor, and goes
through the office's approval (the plan examiner first, when a chain is set)."""
import base64
import binascii
import secrets
from datetime import date
from typing import Literal
from urllib.parse import quote
from uuid import UUID

import anyio
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, model_validator

from .. import chain as chains
from .. import geodesy, plans, seals
from ..audit import audit
from ..config import settings
from ..db import get_conn
from ..errors import Problem
from ..geoestate_id import GeoEstateID, GeoEstateIDError
from . import parcels
from .parcels import CaptureIn, Leg, Point, Start, check, insert_parcel, org_settings

router = APIRouter(tags=["surveyor portal"])

PAT, PRT = "landp_at", "landp_rt"
MAX_WAITING = 25                                    # plans one surveyor may have waiting in one office
portal_gid: GeoEstateID | None = None               # tests swap this


def pclient() -> GeoEstateID:
    global portal_gid
    if portal_gid is None:
        portal_gid = GeoEstateID(geohub=settings.geohub_url, api=settings.geohub_api, client_id=settings.id_portal_client,
                                 client_secret=settings.id_portal_secret or None)
    return portal_gid


def _cb() -> str:
    return f"{settings.app_url}{settings.api_prefix}/portal/auth/callback"


def _opts(**kw) -> dict:
    return {"httponly": True, "secure": settings.cookie_secure, "samesite": "lax", "path": "/", **kw}


async def surveyor_login(request: Request, response: Response) -> dict:
    """The person signed in to the portal (not yet checked against any office's list)."""
    g = pclient()
    at, rt = request.cookies.get(PAT), request.cookies.get(PRT)
    claims = None
    if at:
        try:
            claims = g.verify(at)
        except GeoEstateIDError:
            claims = None
    if claims is None and rt:
        try:
            t = g.refresh(rt)
        except GeoEstateIDError:
            response.delete_cookie(PAT, path="/"); response.delete_cookie(PRT, path="/")
            raise Problem(401, "Your sign-in has ended. Sign in again.", code="unauthenticated")
        response.set_cookie(PAT, t["access_token"], max_age=t["expires_in"], **_opts())
        response.set_cookie(PRT, t["refresh_token"], max_age=30 * 86400, **_opts())
        claims = g.verify(t["access_token"])
    if claims is None or not claims.get("portal"):
        raise Problem(401, "Sign in to continue.", code="unauthenticated")
    return {"id": claims["sub"], "name": claims["name"], "email": claims["email"].lower()}


async def offices_of(conn, who: dict) -> list[dict]:
    """The offices that accept this person right now: listed by email, active, in date, and with the portal open."""
    cur = await conn.execute(
        "SELECT s.id AS surveyor_id, s.org_id, st.org_name, s.surcon_no, s.firm, s.valid_until, s.seal_id, s.seal_rejected_id, s.seal_note, "
        "  (SELECT e.id FROM seals e WHERE e.email = s.email ORDER BY e.uploaded_at DESC LIMIT 1) AS latest_seal "
        "FROM surveyors s JOIN settings st ON st.org_id = s.org_id "
        "WHERE s.email = %s AND s.status = 'active' AND st.surveyor_portal AND (s.valid_until IS NULL OR s.valid_until >= current_date) "
        "ORDER BY st.org_name", (who["email"],))
    return await cur.fetchall()


async def office(conn, who: dict, org_id: UUID) -> dict:
    found = next((o for o in await offices_of(conn, who) if o["org_id"] == org_id), None)
    if not found:
        raise Problem(403, "This office does not accept your plans. Ask it to add your email to its list of surveyors.", code="not_accepted")
    return found


def office_user(who: dict, o: dict, st: dict) -> dict:
    """The surveyor, as the register's own checks and audit trail expect a person: an officer of that office who can only lodge."""
    return {"id": who["id"], "name": who["name"], "email": who["email"], "org_id": o["org_id"], "org_name": st["org_name"], "org_slug": st["org_slug"],
            "org_role": "surveyor", "role": "officer", "staff_role": None, "features": [], "limits": {}, "can_write": True, "licence": "active",
            "app_role": None, "app_role_name": "Surveyor", "chain_role": None, "can_manage_users": False, "_roles": True}


# ---- signing in ----
@router.get("/portal/auth/sign-in", summary="Off to Geohub to sign in to the surveyor portal")
async def sign_in():
    verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
    r = RedirectResponse(pclient().authorize_url(_cb(), state, verifier), status_code=303)
    r.set_cookie("landp_pkce", verifier, **_opts(max_age=600))
    r.set_cookie("landp_state", state, **_opts(max_age=600))
    return r


@router.get("/portal/auth/callback", summary="Back from Geohub with a one-time code")
async def callback(request: Request, code: str = "", state: str = ""):
    back = f"{settings.app_url}/portal"
    if not code or not state or state != request.cookies.get("landp_state"):
        return RedirectResponse(f"{back}?problem={quote('This sign-in did not start here. Sign in again.')}", 303)
    try:
        t = pclient().exchange(code, _cb(), request.cookies.get("landp_pkce", ""))
    except GeoEstateIDError as e:
        return RedirectResponse(f"{back}?problem={quote(str(e))}", 303)
    r = RedirectResponse(back, 303)
    r.set_cookie(PAT, t["access_token"], max_age=t["expires_in"], **_opts())
    r.set_cookie(PRT, t["refresh_token"], max_age=30 * 86400, **_opts())
    r.delete_cookie("landp_pkce", path="/"); r.delete_cookie("landp_state", path="/")
    return r


@router.post("/portal/auth/sign-out", status_code=204, summary="Sign out of the surveyor portal")
async def sign_out(request: Request):
    r = Response(status_code=204)
    if rt := request.cookies.get(PRT):
        try:
            pclient().sign_out(rt)
        except GeoEstateIDError:
            pass
    r.delete_cookie(PAT, path="/"); r.delete_cookie(PRT, path="/")
    return r


@router.get("/portal/me", summary="Who is signed in, and the offices that accept their plans")
async def me(who=Depends(surveyor_login), conn=Depends(get_conn)):
    offices = await offices_of(conn, who)
    mine = await seals.latest_of(conn, who["email"])
    return {**who, "seal": {"uploaded_at": mine["uploaded_at"], "mime": mine["mime"]} if mine else None,
            "offices": [{"org_id": str(o["org_id"]), "name": o["org_name"], "surcon_no": o["surcon_no"], "firm": o["firm"], "valid_until": o["valid_until"],
                         "seal_state": seals.state(o), "seal_state_name": seals.STATES[seals.state(o)],
                         "seal_reason": o["seal_note"] if seals.state(o) == "rejected" else None} for o in offices]}


# ---- the surveyor's seal ----
class SealIn(BaseModel):
    filename: str = Field("", max_length=200)
    content_b64: str = Field(max_length=900_000)


@router.post("/portal/seal", summary="Upload your seal (PNG, JPEG or WebP). Each office that accepts you checks it before it is printed on a plan")
async def upload_seal(body: SealIn, who=Depends(surveyor_login), conn=Depends(get_conn)):
    raw, mime = seals.decode(body.content_b64)
    await seals.store(conn, who["email"], raw, mime)
    return await me(who, conn)


@router.get("/portal/seal", summary="Your seal, as uploaded")
async def my_seal(who=Depends(surveyor_login), conn=Depends(get_conn)):
    cur = await conn.execute("SELECT mime, data FROM seals WHERE email = %s ORDER BY uploaded_at DESC LIMIT 1", (who["email"],))
    img = await cur.fetchone()
    if not img:
        raise Problem(404, "You have not uploaded a seal.", code="not_found")
    return Response(bytes(img["data"]), media_type=img["mime"], headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                                                                      "Content-Security-Policy": "default-src 'none'; sandbox"})


# ---- sending a plan ----
class PlanFileIn(BaseModel):
    filename: str = Field("", max_length=200)
    content: str = Field("", max_length=15_000_000, description="A text file (DXF, GeoJSON, KML, CSV) as text")
    content_b64: str = Field("", max_length=21_000_000, description="Any plan file, base64 (DWG and zipped shapefiles must come this way)")


MAX_PLAN = 15_000_000


async def _read_plan(org_id: UUID, body: PlanFileIn, who: dict, conn) -> dict:
    await office(conn, who, org_id)
    try:
        raw = base64.b64decode(body.content_b64, validate=False) if body.content_b64 else body.content.encode("utf-8")
    except (binascii.Error, ValueError):
        raise Problem(422, "The file could not be read. Choose it again.", code="bad_plan") from None
    if len(raw) > MAX_PLAN:
        raise Problem(422, "That file is too large (over 15 MB). Send only the parcel boundary.", code="bad_plan")
    out = await anyio.to_thread.run_sync(plans.read, body.filename or "plan.dxf", raw)
    if not out["shapes"]:
        raise Problem(422, "No closed boundary was found in this file. A parcel must be a closed polyline or a polygon, "
                           "or send a list of beacon coordinates.", code="no_shapes")
    return {"filename": body.filename, **out}


@router.post("/portal/offices/{org_id}/plan", summary="Read the boundaries out of a plan file: DXF, DWG, shapefile, GeoJSON, KML or CSV (nothing is saved)")
async def read_plan(org_id: UUID, body: PlanFileIn, who=Depends(surveyor_login), conn=Depends(get_conn)):
    return await _read_plan(org_id, body, who, conn)


@router.post("/portal/offices/{org_id}/dxf", summary="Same as /plan (kept for the first portal screen)")
async def read_dxf(org_id: UUID, body: PlanFileIn, who=Depends(surveyor_login), conn=Depends(get_conn)):
    return await _read_plan(org_id, body, who, conn)


@router.get("/portal/grids", summary="The survey grids a plan can be on")
async def grids(who=Depends(surveyor_login)):
    return [{"epsg": k, "name": v} for k, v in geodesy.GRIDS.items()]


class SubmitIn(BaseModel):
    method: Literal["traverse", "coordinates"] = "coordinates"
    points: list[Point] = Field(default_factory=list, max_length=500)
    start: Start | None = None
    legs: list[Leg] = Field(default_factory=list, max_length=200)
    epsg: int | None = None
    plan_area_sqm: float | None = Field(None, gt=0, lt=1e9)
    survey_plan_no: str = Field(min_length=1, max_length=80)
    survey_date: date | None = None
    client_name: str = Field("", max_length=160)
    locality: str = Field("", max_length=120)
    address: str = Field("", max_length=300)
    land_use: str = Field("", max_length=60)
    notes: str = Field("", max_length=4000)
    filename: str = Field("", max_length=200)

    @model_validator(mode="after")
    def _enough(self):
        if self.method == "coordinates" and len(self.points) < 3:
            raise ValueError("A boundary needs at least 3 beacons.")
        if self.method == "traverse" and (self.start is None or len(self.legs) < 3):
            raise ValueError("A traverse needs a starting point and at least 3 legs.")
        return self


def _capture(b: SubmitIn) -> CaptureIn:
    return CaptureIn(method=b.method, epsg=b.epsg, points=b.points, start=b.start, legs=b.legs, plan_area_sqm=b.plan_area_sqm)


@router.post("/portal/offices/{org_id}/check", summary="Check a boundary against the office's rules before sending (nothing is saved)")
async def check_plan(org_id: UUID, body: SubmitIn, who=Depends(surveyor_login), conn=Depends(get_conn)):
    o = await office(conn, who, org_id)
    cur = await conn.execute("SELECT org_name, org_slug FROM settings WHERE org_id = %s", (org_id,))
    c = await check(conn, office_user(who, o, await cur.fetchone()), _capture(body))
    # what the surveyor needs: does it close, what area, does it clash with registered land. Not the neighbours' details.
    return {"ok": c["ok"], "problems": c["problems"], "warnings": c["warnings"], "area_sqm": c["area_sqm"], "perimeter_m": c["perimeter_m"],
            "closure": c["closure"], "epsg": c["epsg"], "geometry": c["geometry"], "beacons": c["beacons"]}


@router.post("/portal/offices/{org_id}/submissions", status_code=201, summary="Send a survey plan to the office for examination")
async def submit(org_id: UUID, body: SubmitIn, who=Depends(surveyor_login), conn=Depends(get_conn)):
    o = await office(conn, who, org_id)
    cur = await conn.execute("SELECT count(*) AS n FROM submissions x JOIN parcels p ON p.id = x.parcel_id "
                             "WHERE x.surveyor_id = %s AND p.status = 'pending'", (o["surveyor_id"],))
    if (await cur.fetchone())["n"] >= MAX_WAITING:
        raise Problem(429, f"You already have {MAX_WAITING} plans waiting at {o['org_name']}. Wait for some to be decided.", code="too_many")
    cur = await conn.execute("SELECT org_name, org_slug FROM settings WHERE org_id = %s", (org_id,))
    user = office_user(who, o, await cur.fetchone())
    c = await check(conn, user, _capture(body))
    if not c["ok"]:
        raise Problem(422, " ".join(c["problems"]), code="not_registrable", check={"problems": c["problems"], "warnings": c["warnings"]})
    surveyor = f"{who['name']}" + (f" (SURCON {o['surcon_no']})" if o["surcon_no"] else "")
    notes = body.notes.strip() + (f"\nPrepared for: {body.client_name.strip()}" if body.client_name.strip() else "")
    pid, pin = await insert_parcel(conn, user, c["geometry"]["coordinates"][0], c["area_sqm"], c["perimeter_m"], c["beacons"], status="pending",
                                   method=c["method"], source_epsg=c["epsg"], closure_error_m=(c["closure"] or {}).get("misclosure_m"),
                                   closure_ratio=(c["closure"] or {}).get("ratio"), correction=c["correction"], closed_to_start=None,
                                   land_use=body.land_use.strip(), address=body.address.strip(), locality=body.locality.strip(), notes=notes.strip(),
                                   survey_plan_no=body.survey_plan_no.strip(), surveyor=surveyor, survey_date=body.survey_date,
                                   surveyor_id=o["surveyor_id"])
    cur = await conn.execute("INSERT INTO submissions (org_id, surveyor_id, parcel_id, plan_no, client_name, filename) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                             (org_id, o["surveyor_id"], pid, body.survey_plan_no.strip(), body.client_name.strip(), body.filename.strip()))
    sid = (await cur.fetchone())["id"]
    await audit(conn, user, "parcel.submit", "parcel", pid, pin=pin, area_sqm=c["area_sqm"], plan_no=body.survey_plan_no.strip(), by_surveyor=True)
    return await _view(conn, sid, who)


# ---- following it ----
STATUS = {"pending": "Waiting for the office", "active": "Accepted", "rejected": "Returned to you", "retired": "Withdrawn"}


async def _view(conn, sid, who: dict) -> dict:
    cur = await conn.execute(
        "SELECT x.id, x.org_id, x.plan_no, x.client_name, x.created_at, st.org_name, p.id AS parcel_id, p.pin, p.status, p.area_sqm, p.locality, "
        "       p.decision_note, p.decided_by_name, p.decided_at, p.created_by "
        "FROM submissions x JOIN surveyors s ON s.id = x.surveyor_id JOIN parcels p ON p.id = x.parcel_id JOIN settings st ON st.org_id = x.org_id "
        "WHERE x.id = %s AND s.email = %s", (sid, who["email"]))
    r = await cur.fetchone()
    if not r:
        raise Problem(404, "Submission not found.", code="not_found")
    waiting = None
    if r["status"] == "pending":
        s = await org_settings(conn, {"org_id": r["org_id"], "org_name": r["org_name"], "org_slug": "", "features": []})
        chain = chains.chain_of(s, "parcel")
        if chain:
            d = await chains.describe(conn, {"id": who["id"], "chain_role": None}, "parcel", r["parcel_id"], chain, r["created_by"])
            waiting = d["waiting_for_name"]
        else:
            waiting = "a registrar"
    return {"id": str(r["id"]), "office": r["org_name"], "org_id": str(r["org_id"]), "plan_no": r["plan_no"], "client_name": r["client_name"],
            "sent_at": r["created_at"], "status": r["status"], "status_name": STATUS.get(r["status"], r["status"]), "waiting_for": waiting,
            "area_sqm": float(r["area_sqm"]) if r["area_sqm"] is not None else None, "locality": r["locality"],
            "pin": r["pin"] if r["status"] == "active" else None, "reason": r["decision_note"] if r["status"] == "rejected" else None,
            "decided_by": r["decided_by_name"], "decided_at": r["decided_at"]}


@router.get("/portal/submissions", summary="Your submissions and where each one stands")
async def mine(who=Depends(surveyor_login), conn=Depends(get_conn)):
    cur = await conn.execute("SELECT x.id FROM submissions x JOIN surveyors s ON s.id = x.surveyor_id WHERE s.email = %s "
                             "ORDER BY x.created_at DESC LIMIT 200", (who["email"],))
    return [await _view(conn, r["id"], who) for r in await cur.fetchall()]
