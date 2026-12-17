"""Approval chains: a kind of change (a new parcel, a transfer…) can be set to go through named roles in order, for
example the plan examiner, then the director, then the Surveyor-General. Each step is taken by someone holding that
role, never by whoever lodged the work, and a person holds one role so cannot take two steps."""
from .errors import Problem
from .roles import CHAIN_ORDER, ROLES, name_of


def chain_of(settings: dict, kind: str) -> list[str]:
    """The roles that approve this kind of change, in order; empty when it uses the plain count of registrars."""
    if not settings.get("workflows_allowed", True):
        return []
    wanted = (settings.get("chains") or {}).get(kind) or []
    return [r for r in CHAIN_ORDER if r in wanted]


def pending_new_parcel(settings: dict, user: dict, count: int) -> bool:
    """Whether a parcel this person captures waits for approval. A chain applies to everyone, a registrar included."""
    return bool(chain_of(settings, "parcel")) or (count >= 1 and user["role"] != "registrar")


async def done_steps(conn, target_type: str, target_id) -> list[dict]:
    cur = await conn.execute("SELECT step, role, by_id, by_name, at, note FROM approvals WHERE target_type = %s AND target_id = %s "
                             "AND step IS NOT NULL ORDER BY step", (target_type, target_id))
    return await cur.fetchall()


async def describe(conn, user: dict, target_type: str, target_id, chain: list[str], lodged_by: str | None, open_: bool = True) -> dict:
    """Where the work is in its chain: each step, who took it, and whether the person asking may take the next."""
    done = {d["step"]: d for d in await done_steps(conn, target_type, target_id)}
    nxt = next((i for i in range(len(chain)) if i + 1 not in done), None)
    steps = [{"step": i + 1, "role": r, "name": name_of(r), "current": open_ and i == nxt,
              "done": ({"by_name": done[i + 1]["by_name"], "at": done[i + 1]["at"], "note": done[i + 1]["note"]} if i + 1 in done else None)}
             for i, r in enumerate(chain)]
    waiting = chain[nxt] if open_ and nxt is not None else None
    return {"steps": steps, "waiting_for": waiting, "waiting_for_name": name_of(waiting),
            "can_act": bool(waiting) and user.get("chain_role") == waiting and user["id"] != lodged_by}


async def _next_role(conn, target_type, target_id, chain) -> tuple[int, str]:
    n = len(await done_steps(conn, target_type, target_id))
    if n >= len(chain):
        raise Problem(409, "Every step of its approval is already done.", code="decided")
    return n, chain[n]


def _check_turn(user: dict, want: str, lodged_by: str | None, verb: str) -> None:
    if user.get("chain_role") != want:
        mine = f" You are the {user['app_role_name']}." if user.get("app_role_name") else " You have no role in the office."
        raise Problem(403, f"It is waiting for the {name_of(want)} to {verb} it.{mine}", code="not_your_step")
    if lodged_by and user["id"] == lodged_by:
        raise Problem(403, "Whoever lodged it cannot also approve it: someone else holding this role must.", code="own_lodging")


async def take(conn, user: dict, target_type: str, target_id, chain: list[str], lodged_by: str | None, note: str) -> bool:
    """Record this person's approval as the next step of the chain. True when it was the last step."""
    n, want = await _next_role(conn, target_type, target_id, chain)
    _check_turn(user, want, lodged_by, "approve")
    await conn.execute("INSERT INTO approvals (target_type, target_id, by_id, by_name, note, step, role) VALUES (%s, %s, %s, %s, %s, %s, %s) "
                       "ON CONFLICT (target_type, target_id, by_id) DO NOTHING", (target_type, target_id, user["id"], user["name"], note.strip(), n + 1, want))
    return n + 1 == len(chain)


async def may_reject(conn, user: dict, target_type: str, target_id, chain: list[str], lodged_by: str | None) -> None:
    """Whoever holds the role whose turn it is may reject, with a reason."""
    _, want = await _next_role(conn, target_type, target_id, chain)
    _check_turn(user, want, lodged_by, "decide")


def valid_roles(role: str) -> bool:
    return role in ROLES
