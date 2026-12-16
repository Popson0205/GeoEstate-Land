"""Ground rent and fees: what is owed on each parcel, what has been paid, and who is behind.

A charge is money owed: a year's ground rent on a title (raised for every title at once by the yearly run), a fee for an
instrument (from the registry's fee schedule), a survey fee, a penalty or anything else. A payment is money received
against one charge, and gets a receipt number. Nothing is deleted: a charge is cancelled or waived with the reason, a
payment is voided with the reason, and what is owed is always the charge less the payments that stand. An overdue charge
can carry simple interest (the registry's late-payment rate), worked out when it is read, never stored.

  officers    raise charges, record payments, print demand notices and receipts
  registrars  also run the yearly ground rent, waive or cancel a charge, void a payment, and set the rates
"""
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from ..audit import audit
from ..db import get_conn
from ..errors import Problem
from ..identity import need
from .parcels import org_settings
from .register import KIND_NAME, KINDS

router = APIRouter(tags=["ground rent and fees"])

CHARGE_KINDS = {"ground_rent": "Ground rent", "instrument_fee": "Instrument fee", "survey_fee": "Survey fee", "penalty": "Penalty", "other": "Other"}
METHODS = ("cash", "transfer", "bank", "pos", "cheque", "online", "other")
STATES = ("all", "unpaid", "open", "overdue", "part_paid", "paid", "waived", "cancelled")
DEFAULT_DAYS = 14
TWO = Decimal("0.01")


def fees(role: str = "viewer", write: bool = False):
    """A signed-in person with this role, in an organization whose plan includes ground rent and fees."""
    base = need(role, write=write)

    async def dep(user=Depends(base)) -> dict:
        if user["features"] and "fees" not in user["features"]:
            raise Problem(403, "Your organization's Land Registry plan does not include ground rent and fees.", code="no_feature")
        return user
    return dep


def _money(d) -> str:
    return f"₦{Decimal(d):,.2f}"


# ---------- reading charges: one view of them, with what is paid, owed and overdue worked out ----------
BASE = """
SELECT c.id, c.number, c.parcel_id, p.pin, p.address AS parcel_address, p.locality, p.area_sqm, c.title_id, t.title_no, c.instrument_id,
       c.party_id, pa.name AS party_name, c.kind, c.description, c.period_year, c.amount_ngn, c.due_on, c.status,
       c.closed_by_name, c.closed_at, c.closed_note, c.raised_by_name, c.raised_at,
       coalesce(pay.paid, 0) AS paid_ngn,
       CASE WHEN c.status = 'open' THEN c.amount_ngn - coalesce(pay.paid, 0) ELSE 0 END AS balance_ngn,
       CASE WHEN c.status = 'waived' THEN c.amount_ngn - coalesce(pay.paid, 0) ELSE 0 END AS waived_ngn,
       CASE WHEN c.status = 'open' AND c.due_on < current_date AND c.amount_ngn > coalesce(pay.paid, 0)
            THEN current_date - c.due_on ELSE 0 END AS days_overdue,
       s.late_penalty_pct
FROM charges c
JOIN parcels p ON p.id = c.parcel_id
JOIN settings s ON s.org_id = c.org_id
LEFT JOIN titles t ON t.id = c.title_id
LEFT JOIN parties pa ON pa.id = c.party_id
LEFT JOIN LATERAL (SELECT sum(amount_ngn) AS paid FROM payments WHERE charge_id = c.id AND voided_at IS NULL) pay ON true
WHERE c.org_id = %s
"""

VIEW = f"""
SELECT b.*,
       round(b.balance_ngn * b.late_penalty_pct / 100 * b.days_overdue / 365.0, 2) AS penalty_ngn,
       CASE WHEN b.status <> 'open' THEN b.status
            WHEN b.balance_ngn = 0 THEN 'paid'
            WHEN b.days_overdue > 0 THEN 'overdue'
            WHEN b.paid_ngn > 0 THEN 'part_paid'
            ELSE 'open' END AS state
FROM ({BASE}) b
"""


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


async def _rows(conn, user, where: str = "true", args: tuple = (), order: str = "due_on, number", limit: int | None = None, offset: int = 0) -> list[dict]:
    sql = f"SELECT v.*, count(*) OVER() AS _total FROM ({VIEW}) v WHERE {where} ORDER BY {order}"
    params: list = [user["org_id"], *args]
    if limit is not None:
        sql += " LIMIT %s OFFSET %s"
        params += [limit, offset]
    cur = await conn.execute(sql, params)
    return await cur.fetchall()


def _out(r: dict) -> dict:
    r = dict(r)
    r.pop("late_penalty_pct", None)
    r["kind_name"] = CHARGE_KINDS[r["kind"]]
    r["owing_ngn"] = Decimal(r["balance_ngn"]) + Decimal(r["penalty_ngn"])
    return r


async def _charge(conn, user, cid) -> dict:
    rows = await _rows(conn, user, "id = %s", (cid,))
    if not rows:
        raise Problem(404, "Charge not found.", code="not_found")
    return rows[0]


async def _payments(conn, charge_ids: list) -> dict:
    if not charge_ids:
        return {}
    cur = await conn.execute("SELECT id, charge_id, receipt_no, amount_ngn, paid_on, method, reference, note, received_by_name, received_at, "
                             "  voided_at, voided_by_name, void_reason FROM payments WHERE charge_id = ANY(%s) ORDER BY received_at", (charge_ids,))
    out: dict = {}
    for p in await cur.fetchall():
        out.setdefault(p["charge_id"], []).append(p)
    return out


async def _number(conn, user, what: str, count: int = 1) -> list[str]:
    """The next `count` numbers of the registry's series: DN/2026/000001 for charges, RCT/2026/000001 for receipts."""
    col, prefix = ("charge_next", "DN") if what == "charge" else ("receipt_next", "RCT")
    cur = await conn.execute(f"UPDATE settings SET {col} = {col} + %s WHERE org_id = %s RETURNING {col} - %s AS first", (count, user["org_id"], count))
    first = (await cur.fetchone())["first"]
    return [f"{prefix}/{date.today().year}/{first + i:06d}" for i in range(count)]


async def _party(conn, user, party_id) -> UUID | None:
    if not party_id:
        return None
    cur = await conn.execute("SELECT id FROM parties WHERE id = %s AND org_id = %s", (party_id, user["org_id"]))
    if not await cur.fetchone():
        raise Problem(422, "That party is not in this registry.", code="validation", fields={"party_id": ["not found"]})
    return party_id


async def _holder(conn, title_id) -> UUID | None:
    """Who a title's charges go to unless told otherwise: its first proprietor."""
    cur = await conn.execute("SELECT party_id FROM holdings WHERE title_id = %s AND to_instrument IS NULL ORDER BY id LIMIT 1", (title_id,))
    row = await cur.fetchone()
    return row["party_id"] if row else None


# ---------- the registry's rates ----------
class Schedule(BaseModel):
    flat: dict[str, Decimal] = Field(default_factory=dict, description="Naira fee per kind of instrument")
    pct: dict[str, Decimal] = Field(default_factory=dict, description="Percentage of the consideration per kind of instrument")


class RatesIn(BaseModel):
    late_penalty_pct: Decimal = Field(Decimal("0"), ge=0, le=100, max_digits=5, decimal_places=2, description="Simple interest a year on what is overdue")
    rent_due_month: int = Field(1, ge=1, le=12)
    rent_due_day: int = Field(1, ge=1, le=28)
    block_on_arrears: bool = False
    fee_schedule: Schedule = Field(default_factory=Schedule)


def _rates(s: dict) -> dict:
    return {"late_penalty_pct": s["late_penalty_pct"], "rent_due_month": s["rent_due_month"], "rent_due_day": s["rent_due_day"],
            "block_on_arrears": s["block_on_arrears"], "fee_schedule": {"flat": {}, "pct": {}, **(s["fee_schedule"] or {})},
            "instrument_kinds": [{"kind": k, "name": KIND_NAME[k]} for k in KINDS]}


@router.get("/settings/fees", summary="The registry's rates: late-payment interest, when ground rent falls due, fees for instruments")
async def get_rates(user=Depends(fees()), conn=Depends(get_conn)):
    return _rates(await org_settings(conn, user))


@router.put("/settings/fees", summary="Change them (registrars)")
async def put_rates(body: RatesIn, user=Depends(fees("registrar", write=True)), conn=Depends(get_conn)):
    for part in (body.fee_schedule.flat, body.fee_schedule.pct):
        for k, v in part.items():
            if k not in KINDS:
                raise Problem(422, f"\"{k}\" is not a kind of instrument.", code="validation", fields={"fee_schedule": [f"unknown kind {k}"]})
            if v < 0 or v > Decimal("1e12"):
                raise Problem(422, "A fee must be between 0 and a trillion naira.", code="validation", fields={"fee_schedule": ["out of range"]})
    if any(v > 100 for v in body.fee_schedule.pct.values()):
        raise Problem(422, "A percentage of the consideration cannot be more than 100.", code="validation", fields={"fee_schedule": ["pct over 100"]})
    await org_settings(conn, user)
    sched = {"flat": {k: float(v) for k, v in body.fee_schedule.flat.items() if v},
             "pct": {k: float(v) for k, v in body.fee_schedule.pct.items() if v}}
    await conn.execute("UPDATE settings SET late_penalty_pct = %s, rent_due_month = %s, rent_due_day = %s, block_on_arrears = %s, "
                       "fee_schedule = %s, updated_at = now() WHERE org_id = %s",
                       (body.late_penalty_pct, body.rent_due_month, body.rent_due_day, body.block_on_arrears, Jsonb(sched), user["org_id"]))
    await audit(conn, user, "fees.rates", late_penalty_pct=float(body.late_penalty_pct), rent_due=f"{body.rent_due_day}/{body.rent_due_month}",
                block_on_arrears=body.block_on_arrears, fee_schedule=sched)
    return _rates(await org_settings(conn, user))


# ---------- reading ----------
@router.get("/charges", summary="Charges: filter by state, kind, year, party, or search by PIN, title, number or name")
async def list_charges(state: str = Query("unpaid", pattern="^(" + "|".join(STATES) + ")$"), kind: str | None = Query(None, pattern="^(" + "|".join(CHARGE_KINDS) + ")$"),
                       year: int | None = Query(None, ge=1900, le=2200, description="The year the charge falls due"), party_id: UUID | None = None,
                       q: str = Query("", max_length=100), limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                       user=Depends(fees()), conn=Depends(get_conn)):
    await org_settings(conn, user)
    where, args = ["true"], []
    if state == "unpaid":
        where.append("state IN ('open', 'part_paid', 'overdue')")
    elif state != "all":
        where.append("state = %s"); args.append(state)
    if kind:
        where.append("kind = %s"); args.append(kind)
    if year:
        where.append("extract(year FROM due_on) = %s"); args.append(year)
    if party_id:
        where.append("party_id = %s"); args.append(party_id)
    if q.strip():
        like = _like(q.strip())
        where.append("(number ILIKE %s OR pin ILIKE %s OR title_no ILIKE %s OR party_name ILIKE %s OR parcel_address ILIKE %s)")
        args += [like] * 5
    rows = await _rows(conn, user, " AND ".join(where), tuple(args), "due_on, number", limit, offset)
    return {"total": rows[0]["_total"] if rows else 0, "items": [{k: v for k, v in _out(r).items() if k != "_total"} for r in rows]}


@router.get("/fees/summary", summary="Billed, collected, written off, outstanding and overdue, by kind of charge")
async def summary(year: int | None = Query(None, ge=1900, le=2200, description="Only charges falling due in this year"),
                  user=Depends(fees()), conn=Depends(get_conn)):
    await org_settings(conn, user)
    where, args = "status <> 'cancelled'", ()
    if year:
        where += " AND extract(year FROM due_on) = %s"; args = (year,)
    cur = await conn.execute(
        f"SELECT kind, count(*) AS charges, sum(amount_ngn) AS billed_ngn, sum(paid_ngn) AS collected_ngn, sum(waived_ngn) AS waived_ngn, "
        f"       sum(balance_ngn) AS outstanding_ngn, coalesce(sum(balance_ngn) FILTER (WHERE state = 'overdue'), 0) AS overdue_ngn, "
        f"       count(*) FILTER (WHERE state = 'overdue') AS overdue_charges, sum(penalty_ngn) AS penalty_ngn "
        f"FROM ({VIEW}) v WHERE {where} GROUP BY kind ORDER BY kind", [user["org_id"], *args])
    by_kind = [{**r, "kind_name": CHARGE_KINDS[r["kind"]]} for r in await cur.fetchall()]
    keys = ("charges", "billed_ngn", "collected_ngn", "waived_ngn", "outstanding_ngn", "overdue_ngn", "overdue_charges", "penalty_ngn")
    return {"year": year, "total": {k: sum((r[k] for r in by_kind), Decimal(0)) for k in keys}, "by_kind": by_kind}


@router.get("/fees/arrears", summary="Who owes what that is overdue, largest first")
async def arrears(user=Depends(fees()), conn=Depends(get_conn)):
    await org_settings(conn, user)
    cur = await conn.execute(
        f"SELECT party_id, coalesce(max(party_name), '(no one named)') AS party_name, count(*) AS charges, count(DISTINCT parcel_id) AS parcels, "
        f"       sum(balance_ngn) AS balance_ngn, sum(penalty_ngn) AS penalty_ngn, sum(balance_ngn + penalty_ngn) AS owing_ngn, "
        f"       min(due_on) AS oldest_due, max(days_overdue) AS days_overdue "
        f"FROM ({VIEW}) v WHERE state = 'overdue' GROUP BY party_id ORDER BY sum(balance_ngn) DESC, party_id LIMIT 500", [user["org_id"]])
    return await cur.fetchall()


@router.get("/parcels/{parcel_id}/charges", summary="A parcel's statement: every charge with its payments")
async def parcel_charges(parcel_id: UUID, user=Depends(fees()), conn=Depends(get_conn)):
    await org_settings(conn, user)
    cur = await conn.execute("SELECT id FROM parcels WHERE id = %s AND org_id = %s", (parcel_id, user["org_id"]))
    if not await cur.fetchone():
        raise Problem(404, "Parcel not found.", code="not_found")
    rows = await _rows(conn, user, "parcel_id = %s", (parcel_id,), "due_on DESC, number DESC")
    pays = await _payments(conn, [r["id"] for r in rows])
    items = [{**{k: v for k, v in _out(r).items() if k != "_total"}, "payments": pays.get(r["id"], [])} for r in rows]
    live = [i for i in items if i["status"] != "cancelled"]
    return {"items": items, "billed_ngn": sum((i["amount_ngn"] for i in live), Decimal(0)), "paid_ngn": sum((i["paid_ngn"] for i in live), Decimal(0)),
            "owing_ngn": sum((i["owing_ngn"] for i in live), Decimal(0)), "overdue_ngn": sum((i["balance_ngn"] for i in live if i["state"] == "overdue"), Decimal(0))}


@router.get("/charges/{charge_id}", summary="A charge and its payments")
async def get_charge(charge_id: UUID, user=Depends(fees()), conn=Depends(get_conn)):
    await org_settings(conn, user)
    r = await _charge(conn, user, charge_id)
    return {**{k: v for k, v in _out(r).items() if k != "_total"}, "payments": (await _payments(conn, [charge_id])).get(charge_id, [])}


@router.get("/charges/{charge_id}/notice", summary="What a demand notice says: who owes what, for which land, by when")
async def notice(charge_id: UUID, user=Depends(fees()), conn=Depends(get_conn)):
    s = await org_settings(conn, user)
    r = _out(await _charge(conn, user, charge_id))
    r.pop("_total", None)
    party = None
    if r["party_id"]:
        cur = await conn.execute("SELECT id, kind, name, id_type, id_no, phone, email, address FROM parties WHERE id = %s", (r["party_id"],))
        party = await cur.fetchone()
    return {"organization": s["org_name"], "issued_on": date.today(), "charge": r, "party": party,
            "payments": [p for p in (await _payments(conn, [charge_id])).get(charge_id, []) if not p["voided_at"]],
            "late_penalty_pct": s["late_penalty_pct"]}


@router.get("/payments/{payment_id}/receipt", summary="What a receipt says")
async def receipt(payment_id: UUID, user=Depends(fees()), conn=Depends(get_conn)):
    s = await org_settings(conn, user)
    cur = await conn.execute("SELECT id, charge_id, receipt_no, amount_ngn, paid_on, method, reference, note, received_by_name, received_at, "
                             "  voided_at, void_reason FROM payments WHERE id = %s AND org_id = %s", (payment_id, user["org_id"]))
    p = await cur.fetchone()
    if not p:
        raise Problem(404, "Payment not found.", code="not_found")
    c = _out(await _charge(conn, user, p["charge_id"]))
    c.pop("_total", None)
    return {"organization": s["org_name"], "payment": p, "charge": c}


# ---------- raising charges ----------
class ChargeIn(BaseModel):
    kind: Literal["ground_rent", "survey_fee", "penalty", "other"]
    amount_ngn: Decimal = Field(..., gt=0, le=Decimal("1e12"), max_digits=14, decimal_places=2)
    due_on: date | None = Field(None, description=f"Default: {DEFAULT_DAYS} days from today")
    description: str = Field("", max_length=300)
    period_year: int | None = Field(None, ge=1900, le=2200, description="The year a ground rent is for")
    party_id: UUID | None = Field(None, description="Who is asked to pay; default the title's first proprietor")


@router.post("/parcels/{parcel_id}/charges", status_code=201, summary="Raise a charge on a parcel")
async def raise_charge(parcel_id: UUID, body: ChargeIn, user=Depends(fees("officer", write=True)), conn=Depends(get_conn)):
    await org_settings(conn, user)
    cur = await conn.execute("SELECT id, pin, status FROM parcels WHERE id = %s AND org_id = %s", (parcel_id, user["org_id"]))
    parcel = await cur.fetchone()
    if not parcel:
        raise Problem(404, "Parcel not found.", code="not_found")
    cur = await conn.execute("SELECT id FROM titles WHERE parcel_id = %s AND status = 'current'", (parcel_id,))
    title = await cur.fetchone()
    if body.kind != "ground_rent" and len(body.description.strip()) < 3:
        raise Problem(422, "Say what the charge is for.", code="validation", fields={"description": ["missing"]})
    if body.kind == "ground_rent":
        if not title:
            raise Problem(422, f"{parcel['pin']} has no title, so there is no ground rent to charge.", code="validation", fields={"kind": ["no title"]})
        if not body.period_year:
            raise Problem(422, "Say which year the ground rent is for.", code="validation", fields={"period_year": ["missing"]})
        cur = await conn.execute("SELECT number FROM charges WHERE title_id = %s AND kind = 'ground_rent' AND period_year = %s AND status <> 'cancelled'",
                                 (title["id"], body.period_year))
        dup = await cur.fetchone()
        if dup:
            raise Problem(409, f"Ground rent for {body.period_year} is already charged on this title ({dup['number']}).", code="conflict")
    party = await _party(conn, user, body.party_id) or (await _holder(conn, title["id"]) if title else None)
    number = (await _number(conn, user, "charge"))[0]
    desc = body.description.strip() or f"Ground rent {body.period_year}"
    cur = await conn.execute(
        "INSERT INTO charges (org_id, number, parcel_id, title_id, party_id, kind, description, period_year, amount_ngn, due_on, raised_by, raised_by_name) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (user["org_id"], number, parcel_id, title["id"] if title else None, party, body.kind, desc,
         body.period_year if body.kind == "ground_rent" else None, body.amount_ngn, body.due_on or date.today() + timedelta(days=DEFAULT_DAYS),
         user["id"], user["name"]))
    cid = (await cur.fetchone())["id"]
    await audit(conn, user, "charge.raise", "charge", cid, number=number, kind=body.kind, amount_ngn=float(body.amount_ngn), pin=parcel["pin"])
    return await get_charge(cid, user, conn)


class FeeIn(BaseModel):
    amount_ngn: Decimal | None = Field(None, gt=0, le=Decimal("1e12"), max_digits=14, decimal_places=2, description="Leave out to use the fee schedule")
    due_on: date | None = None


@router.post("/instruments/{instrument_id}/fee", status_code=201, summary="Charge the fee for an instrument, from the fee schedule or an amount given")
async def instrument_fee(instrument_id: UUID, body: FeeIn, user=Depends(fees("officer", write=True)), conn=Depends(get_conn)):
    s = await org_settings(conn, user)
    cur = await conn.execute("SELECT id, number, parcel_id, kind, status, data, consideration_ngn FROM instruments WHERE id = %s AND org_id = %s",
                             (instrument_id, user["org_id"]))
    ins = await cur.fetchone()
    if not ins:
        raise Problem(404, "Instrument not found.", code="not_found")
    if ins["status"] not in ("lodged", "registered"):
        raise Problem(409, f"{ins['number']} is {ins['status']}: there is no fee to charge.", code="conflict")
    cur = await conn.execute("SELECT number FROM charges WHERE instrument_id = %s AND kind = 'instrument_fee' AND status <> 'cancelled'", (instrument_id,))
    dup = await cur.fetchone()
    if dup:
        raise Problem(409, f"The fee for {ins['number']} is already charged ({dup['number']}).", code="conflict")
    amount = body.amount_ngn
    if amount is None:
        sched = s["fee_schedule"] or {}
        flat = Decimal(str((sched.get("flat") or {}).get(ins["kind"], 0)))
        pct = Decimal(str((sched.get("pct") or {}).get(ins["kind"], 0)))
        amount = (flat + (ins["consideration_ngn"] or Decimal(0)) * pct / 100).quantize(TWO)
        if amount <= 0:
            raise Problem(422, f"No fee is set for a {KIND_NAME[ins['kind']].lower()}: enter an amount, or set it in the fee schedule.", code="validation",
                          fields={"amount_ngn": ["no fee set"]})
    # who pays: the party the instrument gives the land or the charge to, when it is already a party of the registry
    cur = await conn.execute("SELECT party_id FROM holdings WHERE from_instrument = %s ORDER BY id LIMIT 1", (instrument_id,))
    row = await cur.fetchone()
    party = row["party_id"] if row else None
    if not party:
        cur = await conn.execute("SELECT party_id FROM encumbrances WHERE from_instrument = %s LIMIT 1", (instrument_id,))
        row = await cur.fetchone()
        party = row["party_id"] if row else None
    if not party:
        d = ins["data"] or {}
        first = ((d.get("holders") or [{}])[0].get("party") or {}) if d.get("holders") else (d.get("party") or {})
        party = await _party(conn, user, UUID(first["id"])) if first.get("id") else None
    number = (await _number(conn, user, "charge"))[0]
    cur = await conn.execute(
        "INSERT INTO charges (org_id, number, parcel_id, instrument_id, party_id, kind, description, amount_ngn, due_on, raised_by, raised_by_name) "
        "VALUES (%s, %s, %s, %s, %s, 'instrument_fee', %s, %s, %s, %s, %s) RETURNING id",
        (user["org_id"], number, ins["parcel_id"], instrument_id, party, f"{KIND_NAME[ins['kind']]} fee ({ins['number']})", amount,
         body.due_on or date.today() + timedelta(days=DEFAULT_DAYS), user["id"], user["name"]))
    cid = (await cur.fetchone())["id"]
    await audit(conn, user, "charge.raise", "charge", cid, number=number, kind="instrument_fee", amount_ngn=float(amount), instrument=ins["number"])
    return await get_charge(cid, user, conn)


class RunIn(BaseModel):
    year: int = Field(..., ge=2000, le=2200, description="The year the ground rent is for")
    dry_run: bool = Field(False, description="Count and total what would be raised, without raising it")


@router.post("/fees/ground-rent/run", summary="Raise a year's ground rent on every current title that carries one (registrars; safe to repeat)")
async def ground_rent_run(body: RunIn, user=Depends(fees("registrar", write=True)), conn=Depends(get_conn)):
    s = await org_settings(conn, user)
    if body.year > date.today().year + 1:
        raise Problem(422, "That is too far ahead to charge ground rent.", code="validation", fields={"year": ["too far ahead"]})
    due = date(body.year, s["rent_due_month"], s["rent_due_day"])
    cur = await conn.execute(
        "SELECT t.id AS title_id, t.parcel_id, t.title_no, t.ground_rent_ngn, p.pin, "
        "  (SELECT h.party_id FROM holdings h WHERE h.title_id = t.id AND h.to_instrument IS NULL ORDER BY h.id LIMIT 1) AS party_id "
        "FROM titles t JOIN parcels p ON p.id = t.parcel_id "
        "WHERE t.org_id = %s AND t.status = 'current' AND p.status = 'active' AND t.ground_rent_ngn > 0 "
        "  AND (t.starts_on IS NULL OR t.starts_on <= make_date(%s, 12, 31)) AND (t.ends_on IS NULL OR t.ends_on >= make_date(%s, 1, 1)) "
        "  AND NOT EXISTS (SELECT 1 FROM charges c WHERE c.title_id = t.id AND c.kind = 'ground_rent' AND c.period_year = %s AND c.status <> 'cancelled') "
        "ORDER BY t.title_no", (user["org_id"], body.year, body.year, body.year))
    todo = await cur.fetchall()
    total = sum((r["ground_rent_ngn"] for r in todo), Decimal(0))
    out = {"year": body.year, "due_on": due, "dry_run": body.dry_run, "count": len(todo), "total_ngn": total,
           "without_party": sum(1 for r in todo if not r["party_id"]),
           "sample": [{"pin": r["pin"], "title_no": r["title_no"], "amount_ngn": r["ground_rent_ngn"]} for r in todo[:10]]}
    if body.dry_run or not todo:
        return out
    numbers = await _number(conn, user, "charge", len(todo))
    async with conn.cursor() as c:
        await c.executemany(
            "INSERT INTO charges (org_id, number, parcel_id, title_id, party_id, kind, description, period_year, amount_ngn, due_on, raised_by, raised_by_name) "
            "VALUES (%s, %s, %s, %s, %s, 'ground_rent', %s, %s, %s, %s, %s, %s)",
            [(user["org_id"], n, r["parcel_id"], r["title_id"], r["party_id"], f"Ground rent {body.year}", body.year, r["ground_rent_ngn"], due,
              user["id"], user["name"]) for n, r in zip(numbers, todo)])
    await audit(conn, user, "fees.ground_rent_run", year=body.year, count=len(todo), total_ngn=float(total))
    return out


# ---------- payments ----------
class PaymentIn(BaseModel):
    amount_ngn: Decimal = Field(..., gt=0, le=Decimal("1e12"), max_digits=14, decimal_places=2)
    paid_on: date | None = Field(None, description="The day the money was paid; default today")
    method: Literal["cash", "transfer", "bank", "pos", "cheque", "online", "other"] = "transfer"
    reference: str = Field("", max_length=120, description="Teller, Remita RRR, cheque number…")
    note: str = Field("", max_length=300)


@router.post("/charges/{charge_id}/payments", status_code=201, summary="Record a payment against a charge: it gets a receipt number")
async def pay(charge_id: UUID, body: PaymentIn, user=Depends(fees("officer", write=True)), conn=Depends(get_conn)):
    await org_settings(conn, user)
    await conn.execute("SELECT 1 FROM charges WHERE id = %s AND org_id = %s FOR UPDATE", (charge_id, user["org_id"]))   # two payments at once cannot both fit
    c = await _charge(conn, user, charge_id)
    if c["status"] != "open":
        raise Problem(409, f"{c['number']} is {c['status']}: it takes no payment.", code="conflict")
    if c["balance_ngn"] <= 0:
        raise Problem(409, f"{c['number']} is already paid in full.", code="conflict")
    if body.amount_ngn > c["balance_ngn"]:
        raise Problem(422, f"That is more than the {_money(c['balance_ngn'])} still owed on {c['number']}.", code="validation", fields={"amount_ngn": ["more than owed"]})
    paid_on = body.paid_on or date.today()
    if paid_on > date.today():
        raise Problem(422, "A payment cannot be dated in the future.", code="validation", fields={"paid_on": ["in the future"]})
    receipt_no = (await _number(conn, user, "receipt"))[0]
    cur = await conn.execute(
        "INSERT INTO payments (org_id, charge_id, receipt_no, amount_ngn, paid_on, method, reference, note, received_by, received_by_name) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (user["org_id"], charge_id, receipt_no, body.amount_ngn, paid_on, body.method, body.reference.strip(), body.note.strip(), user["id"], user["name"]))
    pid = (await cur.fetchone())["id"]
    await audit(conn, user, "payment.record", "payment", pid, receipt_no=receipt_no, charge=c["number"], amount_ngn=float(body.amount_ngn), method=body.method)
    return {"payment_id": pid, "receipt_no": receipt_no, "charge": {k: v for k, v in _out(await _charge(conn, user, charge_id)).items() if k != "_total"}}


class Reason(BaseModel):
    reason: str = Field(..., min_length=3, max_length=300)


@router.post("/payments/{payment_id}/void", summary="Void a payment, with the reason (registrars): the charge owes it again")
async def void_payment(payment_id: UUID, body: Reason, user=Depends(fees("registrar", write=True)), conn=Depends(get_conn)):
    cur = await conn.execute("SELECT id, charge_id, receipt_no, amount_ngn, voided_at FROM payments WHERE id = %s AND org_id = %s FOR UPDATE", (payment_id, user["org_id"]))
    p = await cur.fetchone()
    if not p:
        raise Problem(404, "Payment not found.", code="not_found")
    if p["voided_at"]:
        raise Problem(409, f"{p['receipt_no']} is already void.", code="conflict")
    await conn.execute("UPDATE payments SET voided_at = now(), voided_by_name = %s, void_reason = %s WHERE id = %s", (user["name"], body.reason.strip(), payment_id))
    await audit(conn, user, "payment.void", "payment", payment_id, receipt_no=p["receipt_no"], amount_ngn=float(p["amount_ngn"]), reason=body.reason.strip())
    await org_settings(conn, user)
    return {k: v for k, v in _out(await _charge(conn, user, p["charge_id"])).items() if k != "_total"}


async def _close(conn, user, charge_id, status: str, reason: str):
    await org_settings(conn, user)
    await conn.execute("SELECT 1 FROM charges WHERE id = %s AND org_id = %s FOR UPDATE", (charge_id, user["org_id"]))
    c = await _charge(conn, user, charge_id)
    if c["status"] != "open":
        raise Problem(409, f"{c['number']} is already {c['status']}.", code="conflict")
    if status == "cancelled" and c["paid_ngn"] > 0:
        raise Problem(409, f"{c['number']} has payments: void them first, or waive what is left.", code="conflict")
    if status == "waived" and c["balance_ngn"] <= 0:
        raise Problem(409, f"{c['number']} is paid in full: nothing to waive.", code="conflict")
    await conn.execute("UPDATE charges SET status = %s, closed_by_name = %s, closed_at = now(), closed_note = %s WHERE id = %s",
                       (status, user["name"], reason.strip(), charge_id))
    await audit(conn, user, f"charge.{'waive' if status == 'waived' else 'cancel'}", "charge", charge_id, number=c["number"],
                amount_ngn=float(c["balance_ngn"]), reason=reason.strip())
    return {k: v for k, v in _out(await _charge(conn, user, charge_id)).items() if k != "_total"}


@router.post("/charges/{charge_id}/waive", summary="Write off what is still owed, with the reason (registrars)")
async def waive(charge_id: UUID, body: Reason, user=Depends(fees("registrar", write=True)), conn=Depends(get_conn)):
    return await _close(conn, user, charge_id, "waived", body.reason)


@router.post("/charges/{charge_id}/cancel", summary="Cancel a charge raised in error, with the reason (registrars; no payments on it)")
async def cancel(charge_id: UUID, body: Reason, user=Depends(fees("registrar", write=True)), conn=Depends(get_conn)):
    return await _close(conn, user, charge_id, "cancelled", body.reason)
