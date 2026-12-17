"""The office's list of licensed surveyors it accepts plans from, and the switch for the surveyor portal."""
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
import re

from pydantic import BaseModel, Field, field_validator

from ..audit import audit
from ..db import get_conn
from ..errors import Problem
from .. import identity
from ..geoestate_id import GeoEstateIDError
from ..identity import need
from .parcels import org_settings

router = APIRouter(tags=["surveyors"])

LIST = ("SELECT s.id, s.name, s.email, s.surcon_no, s.firm, s.valid_until, s.status, s.added_by_name, s.created_at, s.invited_at, "
        "  (SELECT count(*) FROM submissions x WHERE x.surveyor_id = s.id) AS submissions, "
        "  (SELECT max(x.created_at) FROM submissions x WHERE x.surveyor_id = s.id) AS last_submitted "
        "FROM surveyors s WHERE s.org_id = %s ORDER BY lower(s.name)")


class SurveyorIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    email: str = Field(max_length=200)
    surcon_no: str = Field("", max_length=60)
    firm: str = Field("", max_length=160)
    valid_until: date | None = None
    invite: bool = Field(True, description="Email them an invitation to the portal")

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("Enter an email address like name@firm.ng")
        return v


class SurveyorPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=160)
    surcon_no: str | None = Field(None, max_length=60)
    firm: str | None = Field(None, max_length=160)
    valid_until: date | None = None
    clear_valid_until: bool = False
    status: str | None = Field(None, pattern="^(active|suspended)$")


class PortalSwitch(BaseModel):
    enabled: bool


async def _all(conn, user) -> dict:
    s = await org_settings(conn, user)
    cur = await conn.execute(LIST, (user["org_id"],))
    return {"enabled": s["surveyor_portal"], "portal_url": f"{__import__('app.config', fromlist=['settings']).settings.app_url}/portal",
            "surveyors": await cur.fetchall()}


@router.get("/surveyors", summary="The surveyors this office accepts plans from, and whether the portal is open")
async def list_surveyors(user=Depends(need("registrar")), conn=Depends(get_conn)):
    return await _all(conn, user)


@router.put("/surveyors/portal", summary="Open or close the surveyor portal")
async def switch(body: PortalSwitch, user=Depends(need("registrar", write=True)), conn=Depends(get_conn)):
    await org_settings(conn, user)
    await conn.execute("UPDATE settings SET surveyor_portal = %s WHERE org_id = %s", (body.enabled, user["org_id"]))
    await audit(conn, user, "surveyors.portal", "settings", user["org_id"], enabled=body.enabled)
    return await _all(conn, user)


async def _invite(conn, user, row: dict) -> dict:
    """Have Geohub email the surveyor; remember when it went. Never fails the request: the office is told if it could not be sent."""
    import anyio
    try:
        got = await anyio.to_thread.run_sync(lambda: identity.client().invite(row["email"], row["name"], user["org_name"] or "the Lands office", user["name"]))
    except GeoEstateIDError as e:
        return {"sent": False, "why": str(e)}
    if got.get("sent"):
        await conn.execute("UPDATE surveyors SET invited_at = now() WHERE id = %s", (row["id"],))
        await audit(conn, user, "surveyor.invite", "surveyor", row["id"], name=row["name"])
    return {"sent": bool(got.get("sent")), "why": None if got.get("sent") else "Geohub has no email sending set up, so nothing was sent."}


@router.post("/surveyors/{sid}/invite", summary="Email the surveyor the invitation again")
async def reinvite(sid: UUID, user=Depends(need("registrar", write=True)), conn=Depends(get_conn)):
    cur = await conn.execute("SELECT id, name, email FROM surveyors WHERE id = %s AND org_id = %s", (sid, user["org_id"]))
    row = await cur.fetchone()
    if not row:
        raise Problem(404, "Surveyor not found.", code="not_found")
    return {**await _all(conn, user), "invitation": await _invite(conn, user, row)}


@router.post("/surveyors", status_code=201, summary="Accept a licensed surveyor")
async def add(body: SurveyorIn, user=Depends(need("registrar", write=True)), conn=Depends(get_conn)):
    s = await org_settings(conn, user)
    email = body.email.lower()
    cur = await conn.execute("SELECT 1 FROM surveyors WHERE org_id = %s AND email = %s", (user["org_id"], email))
    if await cur.fetchone():
        raise Problem(409, "That email is already on your list of surveyors.", code="exists", fields={"email": ["already listed"]})
    if body.valid_until and body.valid_until < date.today():
        raise Problem(422, "That date has passed.", code="validation", fields={"valid_until": ["in the past"]})
    cur = await conn.execute("INSERT INTO surveyors (org_id, name, email, surcon_no, firm, valid_until, added_by_name) "
                             "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                             (user["org_id"], body.name.strip(), email, body.surcon_no.strip(), body.firm.strip(), body.valid_until, user["name"]))
    sid = (await cur.fetchone())["id"]
    await audit(conn, user, "surveyor.add", "surveyor", sid, name=body.name.strip(), surcon_no=body.surcon_no.strip() or None)
    invitation = await _invite(conn, user, {"id": sid, "name": body.name.strip(), "email": email}) if body.invite else None
    return {**await _all(conn, user), "added": str(sid), "portal_was_off": not s["surveyor_portal"], "invitation": invitation}


@router.patch("/surveyors/{sid}", summary="Change a surveyor's details, or suspend or restore them")
async def change(sid: UUID, body: SurveyorPatch, user=Depends(need("registrar", write=True)), conn=Depends(get_conn)):
    sets, params = [], []
    for col in ("name", "surcon_no", "firm", "status"):
        v = getattr(body, col)
        if v is not None:
            sets.append(f"{col} = %s"); params.append(v.strip())
    if body.clear_valid_until:
        sets.append("valid_until = NULL")
    elif body.valid_until is not None:
        sets.append("valid_until = %s"); params.append(body.valid_until)
    if not sets:
        raise Problem(422, "Nothing to change.", code="validation")
    cur = await conn.execute(f"UPDATE surveyors SET {', '.join(sets)} WHERE id = %s AND org_id = %s RETURNING name", (*params, sid, user["org_id"]))
    row = await cur.fetchone()
    if not row:
        raise Problem(404, "Surveyor not found.", code="not_found")
    await audit(conn, user, "surveyor.change", "surveyor", sid, name=row["name"], status=body.status)
    return await _all(conn, user)


@router.delete("/surveyors/{sid}", summary="Take a surveyor off the list (their earlier submissions stay in the register)")
async def remove(sid: UUID, user=Depends(need("registrar", write=True)), conn=Depends(get_conn)):
    cur = await conn.execute("SELECT name, (SELECT count(*) FROM submissions WHERE surveyor_id = surveyors.id) AS n FROM surveyors "
                             "WHERE id = %s AND org_id = %s", (sid, user["org_id"]))
    row = await cur.fetchone()
    if not row:
        raise Problem(404, "Surveyor not found.", code="not_found")
    if row["n"]:
        raise Problem(409, f"{row['name']} has sent {row['n']} submission(s). Suspend them instead, so the record stays.", code="has_submissions")
    await conn.execute("DELETE FROM surveyors WHERE id = %s", (sid,))
    await audit(conn, user, "surveyor.remove", "surveyor", sid, name=row["name"])
    return await _all(conn, user)
