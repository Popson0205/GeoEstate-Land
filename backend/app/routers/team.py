"""The office's people and their roles, the approval chains, and the queue of work waiting for someone."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from ..audit import audit
from ..chain import CHAIN_ORDER, chain_of
from ..db import get_conn
from ..errors import Problem
from ..identity import need
from ..roles import ROLES, name_of
from .parcels import has, org_settings
from .register import KIND_NAME

router = APIRouter(tags=["people and approvals"])
KINDS = ("parcel", "grant", "transfer", "mortgage", "caveat", "lease", "discharge", "revocation", "subdivision", "amalgamation")
KIND_LABEL = {"parcel": "A new parcel (survey plan)", **KIND_NAME}


@router.get("/team/roles", summary="The roles of the office and what each does")
async def role_list(user=Depends(need())):
    return [{"key": r.key, "name": r.name, "does": r.does, "access": r.rank, "chain": r.key in CHAIN_ORDER} for r in ROLES.values()]


@router.get("/team/members", summary="Everyone who has signed in to this office, and the role each holds")
async def members(user=Depends(need()), conn=Depends(get_conn)):
    cur = await conn.execute("SELECT user_id, name, email, org_role, role, assigned_by_name, assigned_at, last_seen FROM members "
                             "WHERE org_id = %s ORDER BY lower(name)", (user["org_id"],))
    return [{**m, "role_name": name_of(m["role"]), "is_me": m["user_id"] == user["id"]} for m in await cur.fetchall()]


class RoleIn(BaseModel):
    role: Literal[tuple(ROLES)] | None = Field(None, description="The role in the office; null takes the role away")  # type: ignore[valid-type]


@router.put("/team/members/{user_id}", summary="Give a person a role in the office, or take it away (administrators and the Surveyor-General)")
async def set_role(user_id: str, body: RoleIn, user=Depends(need("viewer", write=True)), conn=Depends(get_conn)):
    if not user["can_manage_users"]:
        raise Problem(403, "Only an administrator or the Surveyor-General can give roles.", code="forbidden")
    cur = await conn.execute("UPDATE members SET role = %s, assigned_by_name = %s, assigned_at = now() WHERE org_id = %s AND user_id = %s "
                             "RETURNING name", (body.role, user["name"], user["org_id"], user_id))
    row = await cur.fetchone()
    if not row:
        raise Problem(404, "That person has not signed in to this office yet: they appear here once they have.", code="not_found")
    await audit(conn, user, "team.role", "member", user_id, person=row["name"], role=body.role)
    return {"user_id": user_id, "name": row["name"], "role": body.role, "role_name": name_of(body.role)}


# ---------- approval chains ----------
class ChainsIn(BaseModel):
    chains: dict[Literal["parcel", "grant", "transfer", "mortgage", "caveat", "lease", "discharge", "revocation", "subdivision", "amalgamation"],
                 list[Literal["examiner", "director", "surveyor_general"]]] = Field(description="Per kind of change, the roles that approve it, in order; empty for none")


async def _chains(conn, user) -> dict:
    s = await org_settings(conn, user)
    cur = await conn.execute("SELECT role, name FROM members WHERE org_id = %s AND role = ANY(%s) ORDER BY lower(name)", (user["org_id"], list(CHAIN_ORDER)))
    holders: dict[str, list[str]] = {r: [] for r in CHAIN_ORDER}
    for m in await cur.fetchall():
        holders[m["role"]].append(m["name"])
    return {"allowed": has(user, "workflows"),
            "kinds": [{"kind": k, "name": KIND_LABEL[k], "chain": chain_of({**s, "workflows_allowed": True}, k), "legacy_steps": int((s.get("workflow") or {}).get(k, 0 if k == "parcel" else 1))}
                      for k in KINDS],
            "roles": [{"key": r, "name": name_of(r)} for r in CHAIN_ORDER], "holders": holders}


@router.get("/settings/chains", summary="Who approves each kind of change, in order")
async def get_chains(user=Depends(need()), conn=Depends(get_conn)):
    return await _chains(conn, user)


@router.put("/settings/chains", summary="Set who approves each kind of change (administrators and the Surveyor-General)")
async def put_chains(body: ChainsIn, user=Depends(need("registrar", write=True)), conn=Depends(get_conn)):
    if not has(user, "workflows"):
        raise Problem(403, "Your organization's Land Registry plan does not include approval workflows.", code="no_feature")
    if not user["can_manage_users"]:
        raise Problem(403, "Only an administrator or the Surveyor-General can set the chains.", code="forbidden")
    for k, c in body.chains.items():
        if len(set(c)) != len(c):
            raise Problem(422, f"{KIND_LABEL[k]}: each role can be a step only once.", code="validation", fields={k: ["duplicate"]})
    s = await org_settings(conn, user)
    merged = {**(s.get("chains") or {}), **{k: [r for r in CHAIN_ORDER if r in c] for k, c in body.chains.items()}}
    merged = {k: c for k, c in merged.items() if c}
    await conn.execute("UPDATE settings SET chains = %s, updated_at = now() WHERE org_id = %s", (Jsonb(merged), user["org_id"]))
    await audit(conn, user, "settings.chains", **{k: ",".join(c) or "none" for k, c in body.chains.items()})
    return await _chains(conn, user)


# ---------- the queue ----------
@router.get("/approvals", summary="Work waiting for approval: what the person asking may act on first")
async def queue(user=Depends(need()), conn=Depends(get_conn)):
    s = await org_settings(conn, user)
    cur = await conn.execute("SELECT id, pin AS ref, created_by AS by_id, created_by_name AS by_name, created_at AS at, locality, survey_plan_no, area_sqm "
                             "FROM parcels WHERE org_id = %s AND status = 'pending' ORDER BY created_at LIMIT 300", (user["org_id"],))
    parcels = [{**p, "type": "parcel", "kind": "parcel"} for p in await cur.fetchall()]
    cur = await conn.execute("SELECT i.id, i.number AS ref, i.kind, i.lodged_by AS by_id, i.lodged_by_name AS by_name, i.lodged_at AS at, "
                             "       p.pin AS parcel_pin, p.id AS parcel_id FROM instruments i JOIN parcels p ON p.id = i.parcel_id "
                             "WHERE i.org_id = %s AND i.status = 'lodged' ORDER BY i.lodged_at LIMIT 300", (user["org_id"],))
    ins = [{**i, "type": "instrument"} for i in await cur.fetchall()]
    items = parcels + ins
    done: dict = {}
    if items:
        cur = await conn.execute("SELECT target_type, target_id, count(*) AS n FROM approvals WHERE step IS NOT NULL AND target_id = ANY(%s) "
                                 "GROUP BY 1, 2", ([i["id"] for i in items],))
        done = {(r["target_type"], r["target_id"]): r["n"] for r in await cur.fetchall()}
    out = []
    for it in items:
        chain = chain_of(s, it["kind"])
        n = done.get((it["type"], it["id"]), 0)
        want = chain[n] if n < len(chain) else None
        if chain:
            can = user.get("chain_role") == want and user["id"] != it["by_id"]
        else:
            can = user["role"] == "registrar"
        out.append({k: v for k, v in it.items() if k != "by_id"} | {
            "kind_name": KIND_LABEL.get(it["kind"], it["kind"]), "steps_total": len(chain), "steps_done": n if chain else None,
            "waiting_for": want, "waiting_for_name": name_of(want) if chain else "A registrar", "can_act": can})
    out.sort(key=lambda x: (not x["can_act"], x["at"]))
    return out
