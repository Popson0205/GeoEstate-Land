"""The roles of a surveyor-general's office.

Each role is also one of the three access levels the rest of Land Registry already understands (viewer, officer,
registrar), so every existing screen and check keeps working; what a role adds is who may take which step of an
approval chain, and what the person is called. The person who checks a plan, the person who approves it and the person
who takes payment for it are different people with different roles."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Role:
    key: str
    name: str
    rank: str            # viewer, officer or registrar
    does: str


ROLES: dict[str, Role] = {r.key: r for r in (
    Role("surveyor_general", "Surveyor-General", "registrar", "Gives the final approval; sees everything"),
    Role("director", "Director", "registrar", "Reviews what examiners recommend; approves in their department; waives fees"),
    Role("examiner", "Plan examiner", "officer", "Checks submitted plans (closure, overlaps, beacons) and recommends approval"),
    Role("control_officer", "Control officer", "officer", "Maintains ground control points and verifies coordinates"),
    Role("cartographer", "Cartographer / GIS officer", "officer", "Maintains the parcel map; imports plans and enumeration data"),
    Role("records_officer", "Records officer", "officer", "Receives, numbers and archives plans; looks up the register"),
    Role("accounts_officer", "Accounts officer", "officer", "Raises charges, records payments and receipts, follows up arrears"),
    Role("legal_officer", "Legal / disputes officer", "officer", "Handles disputes, caveats and court orders"),
    Role("front_desk", "Front desk clerk", "officer", "Receives and lodges what the public and surveyors bring"),
    Role("auditor", "Auditor", "viewer", "Reads everything, including the activity log; changes nothing"),
    Role("administrator", "System administrator", "registrar", "Manages people, roles and settings; takes no step of an approval"),
)}

# The steps of an approval chain, lowest authority first. A chain keeps this order.
CHAIN_ORDER = ("examiner", "director", "surveyor_general")


def name_of(role: str | None) -> str | None:
    return ROLES[role].name if role in ROLES else None


async def apply(conn, user: dict) -> dict:
    """Give a signed-in person their role in the office (and remember them, so an administrator can find them to give
    one). A person with no role here keeps what Geohub gave them."""
    if user.get("_roles"):
        return user
    user["_roles"] = True
    org_admin = user.get("org_role") in ("owner", "admin")
    user.update(app_role=None, app_role_name=None, chain_role=None, can_manage_users=org_admin)
    if not user.get("org_id") or (user.get("staff_role") and not user.get("product")):
        return user                                       # GeoEstate staff helping a customer: read only, not on the team
    cur = await conn.execute("SELECT role, last_seen < now() - interval '1 hour' AS stale FROM members WHERE org_id = %s AND user_id = %s",
                             (user["org_id"], user["id"]))
    m = await cur.fetchone()
    if m is None or m["stale"]:
        await conn.execute(
            "INSERT INTO members (org_id, user_id, name, email, org_role) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (org_id, user_id) DO UPDATE SET name = EXCLUDED.name, email = EXCLUDED.email, org_role = EXCLUDED.org_role, last_seen = now()",
            (user["org_id"], user["id"], user["name"], user["email"], user.get("org_role") or ""))
    if m and m["role"] in ROLES:
        r = ROLES[m["role"]]
        user.update(app_role=r.key, app_role_name=r.name, role=r.rank, chain_role=r.key if r.key in CHAIN_ORDER else None)
        user["can_manage_users"] = org_admin or r.key in ("administrator", "surveyor_general")
    return user
