import uuid

import httpx
import pytest

from app import identity
from app.config import settings
from app.geoestate_id import GeoEstateID
from app.routers import portal
from conftest import HUB, KEY, Person  # noqa: F401
from test_register import AMAKA  # noqa: F401
from test_roles import assign, team

SQUARE = lambda e, n, s=40: [{"x": e, "y": n}, {"x": e + s, "y": n}, {"x": e + s, "y": n + s}, {"x": e, "y": n + s}]


class Surveyor:
    """An outside surveyor signed in to the portal: no office, a portal token."""
    def __init__(self, client, email=None, name="Surv. Tunde Ojo"):
        self.c = client
        self.email = email or f"{uuid.uuid4().hex[:8]}@survey.example"
        claims = {"sub": str(uuid.uuid4()), "email": self.email, "name": name, "org": None, "product": None, "staff_role": None, "portal": True, "mfa": False}
        self.cookies = {portal.PAT: HUB.token(claims, aud="land-portal")}

    def _go(self, method, url, **kw):
        self.c.cookies.clear()
        for k, v in self.cookies.items():
            self.c.cookies.set(k, v)
        return self.c.request(method, url, headers={"X-GeoEstate": "1"}, **kw)

    def get(self, url, **kw): return self._go("GET", url, **kw)
    def post(self, url, **kw): return self._go("POST", url, **kw)


@pytest.fixture(autouse=True)
def portal_client():
    portal.portal_gid = GeoEstateID(geohub=settings.geohub_url, api=settings.geohub_api, client_id="land-portal", client_secret="x",
                                    transport=httpx.MockTransport(HUB.handle))
    yield
    portal.portal_gid = None


def plan(no="LA/2026/101", e=341000, n=993000, **kw):
    return {"points": SQUARE(e, n), "epsg": 26332, "survey_plan_no": no, "client_name": "Chief A. Bello", "locality": "Ikeja", "survey_date": "2026-11-20", **kw}


def test_surveyor_sends_a_plan_and_follows_it_through_the_chain(client, person):
    admin, p = team(person)
    org = admin.claims["org"]["id"]
    assert admin.put("/surveyors/portal", json={"enabled": True}).status_code == 200
    # the office lists the surveyor
    sv = Surveyor(client)
    r = admin.post("/surveyors", json={"name": "Tunde Ojo", "email": sv.email.upper(), "surcon_no": "SURCON 1234", "firm": "Ojo and Partners"})
    assert r.status_code == 201, r.text
    assert admin.post("/surveyors", json={"name": "Tunde Ojo", "email": sv.email}).status_code == 409
    # a chain of approval is set: the examiner first
    assign(admin, p["examiner"], "examiner"); assign(admin, p["director"], "director"); assign(admin, p["sg"], "surveyor_general")
    assert admin.put("/settings/chains", json={"chains": {"parcel": ["examiner", "director", "surveyor_general"]}}).status_code == 200

    me = sv.get("/portal/me").json()
    assert [o["name"] for o in me["offices"]] == [admin.claims["org"]["name"]] and me["offices"][0]["surcon_no"] == "SURCON 1234"

    base = f"/portal/offices/{org}"
    ck = sv.post(f"{base}/check", json=plan())
    assert ck.status_code == 200 and ck.json()["ok"], ck.json() and round(ck.json()["area_sqm"]) == 1600
    sub = sv.post(f"{base}/submissions", json=plan())
    assert sub.status_code == 201, sub.text
    s = sub.json()
    assert s["status"] == "pending" and s["waiting_for"] == "Plan examiner" and s["pin"] is None

    # it is in the office's approval queue, lodged by the surveyor, and the surveyor cannot take a step
    q = p["examiner"].get("/approvals").json()
    mine = next(i for i in q if i["can_act"] and "Ojo" in i["by_name"])
    assert p["examiner"].post(f"/parcels/{mine['id']}/approve", json={}).status_code == 200
    assert sv.get("/portal/submissions").json()[0]["waiting_for"] == "Director"
    assert p["director"].post(f"/parcels/{mine['id']}/reject", json={"note": "Beacon PB 3 does not match the control"}).status_code == 200
    done = sv.get("/portal/submissions").json()[0]
    assert done["status"] == "rejected" and "Beacon PB 3" in done["reason"] and done["decided_by"]


def test_only_listed_active_in_date_surveyors_of_an_open_portal(client, person):
    admin, p = team(person)
    org = admin.claims["org"]["id"]
    sv, other = Surveyor(client), Surveyor(client)
    path = f"/portal/offices/{org}/submissions"
    assert sv.post(path, json=plan()).status_code == 403                                   # not listed, portal closed
    admin.post("/surveyors", json={"name": "Tunde Ojo", "email": sv.email})
    assert sv.post(path, json=plan(e=343000)).status_code == 403                           # listed but the portal is closed
    admin.put("/surveyors/portal", json={"enabled": True})
    assert other.post(path, json=plan(e=343000)).status_code == 403                        # not listed
    assert sv.post(path, json=plan(e=343000)).status_code == 201
    sid = admin.get("/surveyors").json()["surveyors"][0]["id"]
    admin.patch(f"/surveyors/{sid}", json={"status": "suspended"})
    assert sv.post(path, json=plan(e=345000)).status_code == 403                           # suspended
    assert sv.get("/portal/me").json()["offices"] == []
    admin.patch(f"/surveyors/{sid}", json={"status": "active"})
    assert sv.post(path, json=plan(e=345000)).status_code == 201
    assert admin.delete(f"/surveyors/{sid}").status_code == 409                            # has submissions: suspend instead
    # staff of the office who are not registrars cannot manage the list; a surveyor sees none of the register
    assert p["clerk"].get("/surveyors").status_code == 403
    assert sv.get("/parcels").status_code == 401


def test_bad_plans_are_refused_with_reasons_and_tokens_do_not_cross(client, person):
    admin, p = team(person)
    org = admin.claims["org"]["id"]
    sv = Surveyor(client)
    admin.put("/surveyors/portal", json={"enabled": True}); admin.post("/surveyors", json={"name": "Tunde Ojo", "email": sv.email})
    path = f"/portal/offices/{org}/submissions"
    assert sv.post(path, json=plan(e=347000)).status_code == 201
    clash = sv.post(path, json=plan(no="LA/2026/102", e=347010))                           # overlaps the plan already sent
    assert clash.status_code == 422 and clash.json()["code"] == "not_registrable"
    # a portal token opens nothing in the office app; an office token opens nothing in the portal
    c = Person(client, role="owner")
    assert sv.get("/me").status_code == 401
    client.cookies.clear(); client.cookies.set(portal.PAT, c.cookies[identity.AT])
    assert client.get("/portal/me").status_code == 401


def test_a_bad_email_is_refused(client, person):
    admin, _ = team(person)
    r = admin.post("/surveyors", json={"name": "Tunde Ojo", "email": "not-an-email"})
    assert r.status_code == 422


def test_adding_a_surveyor_emails_an_invitation_and_it_can_be_resent(client, person):
    admin, _ = team(person)
    HUB.invites.clear()
    sv = Surveyor(client)
    r = admin.post("/surveyors", json={"name": "Tunde Ojo", "email": sv.email})
    assert r.status_code == 201 and r.json()["invitation"] == {"sent": True, "why": None}
    sent = HUB.invites[0]
    assert sent["to"] == sv.email and sent["office"] == admin.claims["org"]["name"] and sent["invited_by"] == admin.claims["name"]
    row = r.json()["surveyors"][0]
    assert row["invited_at"]
    other = Surveyor(client)
    HUB.invites.clear()
    assert admin.post("/surveyors", json={"name": "Ngozi Eze", "email": other.email, "invite": False}).json()["invitation"] is None and not HUB.invites
    HUB.mail_off = True
    try:
        again = admin.post(f"/surveyors/{row['id']}/invite")
        assert again.status_code == 200 and again.json()["invitation"]["sent"] is False and "no email" in again.json()["invitation"]["why"]
    finally:
        HUB.mail_off = False
    assert admin.post(f"/surveyors/{row['id']}/invite").json()["invitation"]["sent"] is True
    assert team(person)[1]["clerk"].post(f"/surveyors/{row['id']}/invite").status_code == 403
