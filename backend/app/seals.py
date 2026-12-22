"""Surveyors' seals. A seal is uploaded by the surveyor and verified by each office for itself; only a verified seal is ever
printed, and a parcel keeps the seal that was in force when it was registered."""
import base64
import binascii
import hashlib

from .errors import Problem

MAX_SEAL = 600_000                                   # bytes: a seal is a small picture
KEEP = 20                                            # older uploads kept per person
STATES = {"none": "No seal uploaded", "pending": "Waiting for the office to check it", "verified": "Verified", "rejected": "Turned down"}


def sniff(raw: bytes) -> str | None:
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def decode(content_b64: str) -> tuple[bytes, str]:
    """The picture and its type, or a plain message. Only PNG, JPEG and WebP: never SVG, which can carry scripts."""
    try:
        raw = base64.b64decode(content_b64, validate=False)
    except (binascii.Error, ValueError):
        raise Problem(422, "The picture could not be read. Choose it again.", code="bad_seal") from None
    if not raw:
        raise Problem(422, "Choose a picture of your seal.", code="bad_seal")
    if len(raw) > MAX_SEAL:
        raise Problem(422, f"That picture is too large ({len(raw) // 1000} KB). Use one under {MAX_SEAL // 1000} KB.", code="bad_seal")
    mime = sniff(raw)
    if not mime:
        raise Problem(422, "Your seal must be a PNG, JPEG or WebP picture.", code="bad_seal")
    return raw, mime


async def store(conn, email: str, raw: bytes, mime: str) -> dict:
    """Keep a new seal for this person. The same picture again changes nothing."""
    digest = hashlib.sha256(raw).hexdigest()
    cur = await conn.execute("SELECT id, uploaded_at FROM seals WHERE email = %s AND sha256 = %s ORDER BY uploaded_at DESC LIMIT 1", (email, digest))
    same = await cur.fetchone()
    latest = await latest_of(conn, email)
    if same and latest and same["id"] == latest["id"]:
        return latest
    cur = await conn.execute("INSERT INTO seals (email, mime, data, sha256) VALUES (%s, %s, %s, %s) RETURNING id, mime, uploaded_at", (email, mime, raw, digest))
    row = await cur.fetchone()
    # tidy: old uploads nobody uses any more
    await conn.execute("DELETE FROM seals WHERE email = %s AND id NOT IN (SELECT id FROM seals WHERE email = %s ORDER BY uploaded_at DESC LIMIT %s) "
                       "AND id NOT IN (SELECT seal_id FROM surveyors WHERE seal_id IS NOT NULL) AND id NOT IN (SELECT seal_rejected_id FROM surveyors WHERE seal_rejected_id IS NOT NULL) "
                       "AND id NOT IN (SELECT seal_id FROM parcels WHERE seal_id IS NOT NULL)", (email, email, KEEP))
    return row


async def latest_of(conn, email: str) -> dict | None:
    cur = await conn.execute("SELECT id, mime, uploaded_at FROM seals WHERE email = %s ORDER BY uploaded_at DESC LIMIT 1", (email,))
    return await cur.fetchone()


def state(row: dict) -> str:
    """Where this surveyor's seal stands in this office. `row` has latest_seal, seal_id and seal_rejected_id."""
    latest = row.get("latest_seal")
    if not latest:
        return "none"
    if row.get("seal_id") == latest:
        return "verified"
    if row.get("seal_rejected_id") == latest:
        return "rejected"
    return "pending"


async def snapshot(conn, parcel_id) -> None:
    """When a parcel is registered, keep the seal the office has verified for its surveyor (if any) with it."""
    await conn.execute("UPDATE parcels p SET seal_id = s.seal_id FROM surveyors s WHERE p.id = %s AND s.id = p.surveyor_id "
                       "AND s.seal_id IS NOT NULL AND p.seal_id IS NULL", (parcel_id,))


async def for_parcel(conn, parcel_id, org_id) -> dict | None:
    """The seal to print on a parcel's plan: the one kept at registration, else the one its surveyor has verified now."""
    cur = await conn.execute("SELECT se.id, se.mime, se.data FROM parcels p LEFT JOIN surveyors sv ON sv.id = p.surveyor_id "
                             "JOIN seals se ON se.id = COALESCE(p.seal_id, sv.seal_id) WHERE p.id = %s AND p.org_id = %s", (parcel_id, org_id))
    return await cur.fetchone()
