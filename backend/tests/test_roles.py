import uuid

from test_register import AMAKA, parcel

ORG = str(uuid.uuid4())
FEATURES = ["parcels", "titles", "transactions", "workflows"]


def team(person, features=None):
    kw = {"org_id": str(uuid.uuid4()), "features": features or FEATURES}
    admin = person(role="owner", name="Ada Admin", **kw)
    people = {k: person(role="member", name=f"{k} person", **kw) for k in ("examiner", "director", "sg", "clerk")}
    for c in (admin, *people.values()):
        c.get("/me")
    return admin, people


def assign(admin, who, role):
    uid = who.get("/me").json()["id"]
    r = admin.put(f"/team/members/{uid}", json={"role": role})
    assert r.status_code == 200, r.text


def setup(person, kinds=("parcel", "transfer")):
    admin, p = team(person)
    assign(admin, p["examiner"], "examiner")
    assign(admin, p["director"], "director")
    assign(admin, p["sg"], "surveyor_general")
    r = admin.put("/settings/chains", json={"chains": {k: ["examiner", "director", "surveyor_general"] for k in kinds}})
    assert r.status_code == 200, r.text
    return admin, p


def test_roles_assignment_and_members(client, person):
    admin, p = team(person)
    assert len(admin.get("/team/roles").json()) == 11
    assert {m["name"] for m in admin.get("/team/members").json()} >= {"Ada Admin", "examiner person"}
    assert p["clerk"].put("/team/members/x", json={"role": "examiner"}).status_code == 403
    uid = p["examiner"].get("/me").json()["id"]
    assert admin.put(f"/team/members/{uid}", json={"role": "nonsense"}).status_code == 422
    assign(admin, p["examiner"], "examiner")
    me = p["examiner"].get("/me").json()
    assert me["app_role"] == "examiner" and me["chain_role"] == "examiner" and not me["can_manage_users"]


def test_parcel_goes_through_the_chain_in_order(client, person):
    admin, p = setup(person)
    pc = parcel(p["clerk"], 341000)
    got = admin.get(f"/parcels/{pc['id']}").json()
    assert got["status"] == "pending" and got["approval"]["waiting_for"] == "examiner"
    q = p["examiner"].get("/approvals").json()
    assert any(i["id"] == pc["id"] and i["can_act"] for i in q)
    # out of turn, wrong role
    assert p["director"].post(f"/parcels/{pc['id']}/approve", json={}).status_code == 403
    assert p["sg"].post(f"/parcels/{pc['id']}/approve", json={}).status_code == 403
    assert p["clerk"].post(f"/parcels/{pc['id']}/approve", json={}).status_code == 403
    assert p["examiner"].post(f"/parcels/{pc['id']}/approve", json={}).status_code == 200
    assert admin.get(f"/parcels/{pc['id']}").json()["status"] == "pending"
    assert p["examiner"].post(f"/parcels/{pc['id']}/approve", json={}).status_code in (403, 409)
    assert p["director"].post(f"/parcels/{pc['id']}/approve", json={}).status_code == 200
    assert admin.get(f"/parcels/{pc['id']}").json()["status"] == "pending"
    assert p["sg"].post(f"/parcels/{pc['id']}/approve", json={}).status_code == 200
    done = admin.get(f"/parcels/{pc['id']}").json()
    assert done["status"] != "pending" and [s["done"]["by_name"] for s in done["approval"]["steps"]] == ["examiner person", "director person", "sg person"]


def test_lodger_cannot_approve_own_and_reject_by_turn(client, person):
    admin, p = setup(person)
    pc = parcel(p["examiner"], 343000)  # the examiner lodges it
    r = p["examiner"].post(f"/parcels/{pc['id']}/approve", json={})
    assert r.status_code == 403
    assert p["director"].post(f"/parcels/{pc['id']}/reject", json={"note": "not yet"}).status_code == 403
    assert p["examiner"].post(f"/parcels/{pc['id']}/reject", json={"note": "bad plan"}).status_code == 403


def test_instrument_chain(client, person):
    admin, p = setup(person)
    pc = parcel(admin, 345000)
    for i in range(3):
        pass
    # registrar-less capture is fine for the admin only if no chain on parcel; here parcel chain exists
    for who in ("examiner", "director", "sg"):
        p[who].post(f"/parcels/{pc['id']}/approve", json={})
    admin.put("/settings/chains", json={"chains": {"grant": ["examiner", "director", "surveyor_general"]}})
    r = p["clerk"].post(f"/parcels/{pc['id']}/instruments", json={"kind": "grant", "title_kind": "statutory_ro", "starts_on": "2026-01-01",
                                                                  "term_years": 99, "ground_rent_ngn": 0, "holders": [{**AMAKA, "share": "1/1"}], "register_now": True})
    assert r.status_code == 201, r.text
    ins = r.json()
    assert ins["status"] == "lodged" and ins["approval"]["waiting_for"] == "examiner"
    base = f"/instruments/{ins['id']}"
    assert p["sg"].post(f"{base}/register", json={}).status_code == 403
    assert p["examiner"].post(f"{base}/register", json={}).status_code == 200
    assert p["director"].post(f"{base}/register", json={}).json()["status"] == "lodged"
    assert p["sg"].post(f"{base}/register", json={}).json()["status"] == "registered"


def test_chain_needs_workflows_and_admin(client, person):
    admin, p = team(person, features=["parcels", "titles", "transactions"])
    assert admin.put("/settings/chains", json={"chains": {"parcel": ["examiner"]}}).status_code in (402, 403)
    admin2, p2 = team(person)
    assert p2["clerk"].put("/settings/chains", json={"chains": {"parcel": ["examiner"]}}).status_code == 403
    assert admin2.put("/settings/chains", json={"chains": {"parcel": ["examiner", "examiner"]}}).status_code == 422


def test_no_chain_keeps_old_behaviour(client, person):
    admin, p = team(person)
    pc = parcel(admin, 347000)
    assert admin.get(f"/parcels/{pc['id']}").json()["status"] != "pending"
    assert p["clerk"].get("/approvals").status_code == 200
