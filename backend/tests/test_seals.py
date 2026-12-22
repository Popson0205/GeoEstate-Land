import base64
import struct
import zlib

from test_register import LEGS
from test_roles import assign, team
from test_surveyors import Surveyor, plan, portal_client  # noqa: F401


def png(w=4, h=4):
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def up(sv, data, name="seal.png"):
    return sv.post("/portal/seal", json={"filename": name, "content_b64": base64.b64encode(data).decode()})


def setup(client, person):
    admin, p = team(person)
    org = admin.claims["org"]["id"]
    admin.put("/surveyors/portal", json={"enabled": True})
    sv = Surveyor(client)
    admin.post("/surveyors", json={"name": "Tunde Ojo", "email": sv.email, "surcon_no": "SURCON 1234"})
    assign(admin, p["examiner"], "examiner")
    admin.put("/settings/chains", json={"chains": {"parcel": ["examiner"]}})
    sid = admin.get("/surveyors").json()["surveyors"][0]["id"]
    return admin, p, sv, org, sid


def test_bad_seals_are_refused(client, person):
    admin, p, sv, org, sid = setup(client, person)
    assert up(sv, b"not a picture").status_code == 422
    assert up(sv, b"<svg xmlns='http://www.w3.org/2000/svg'/>", "s.svg").status_code == 422
    assert up(sv, png() + b"0" * 700_000).status_code == 422
    assert sv.get("/portal/seal").status_code == 404


def test_seal_is_reviewed_by_the_office_and_reaches_the_extract(client, person):
    admin, p, sv, org, sid = setup(client, person)
    assert up(sv, png()).status_code in (200, 201)
    row = admin.get("/surveyors").json()["surveyors"][0]
    assert row["seal_state"] == "pending" and row["has_seal"]
    assert admin.get(f"/surveyors/{sid}/seal").status_code == 200
    assert p["clerk"].get(f"/surveyors/{sid}/seal").status_code == 403

    # a plan sent before verification carries no seal
    s1 = sv.post(f"/portal/offices/{org}/submissions", json=plan()).json()
    # reject needs a reason
    assert admin.post(f"/surveyors/{sid}/seal/reject", json={}).status_code == 422
    assert admin.post(f"/surveyors/{sid}/seal/reject", json={"note": "Too blurry"}).status_code == 200
    me = sv.get("/portal/me").json()
    assert me["offices"][0]["seal_state"] == "rejected" and "blurry" in me["offices"][0]["seal_reason"]

    assert up(sv, png(6, 6)).status_code in (200, 201)
    assert admin.post(f"/surveyors/{sid}/seal/verify", json={}).status_code == 200
    assert admin.get("/surveyors").json()["surveyors"][0]["seal_state"] == "verified"

    # approve the first plan: it now carries the verified seal
    q = p["examiner"].get("/approvals").json()
    pid = next(i["id"] for i in q if i["can_act"])
    assert p["examiner"].post(f"/parcels/{pid}/approve", json={}).status_code == 200
    got = p["clerk"].get(f"/parcels/{pid}").json()
    assert got["has_seal"] is True
    img = p["clerk"].get(f"/parcels/{pid}/seal")
    assert img.status_code == 200 and img.content.startswith(b"\x89PNG")

    # a newer upload is pending but the verified seal stays in use
    assert up(sv, png(8, 8)).status_code in (200, 201)
    assert admin.get("/surveyors").json()["surveyors"][0]["seal_state"] == "pending"
    assert admin.get(f"/surveyors/{sid}/seal?in_use=1").status_code == 200

    # an office-entered parcel naming the surveyor
    listed = p["clerk"].get("/surveyors-listed").json()
    assert listed and listed[0]["has_verified_seal"] is True
    r = p["clerk"].post("/parcels", json={"method": "traverse", "epsg": 26332, "start": {"easting": 351000, "northing": 993000},
                                           "legs": LEGS,
                                           "address": "Plot 9", "locality": "Ikeja", "surveyor_id": sid})
    assert r.status_code == 201, r.text
    assert p["clerk"].get(f"/parcels/{r.json()['id']}").json()["surveyor_id"] == sid
    assert admin.get("/surveyors-inbox").status_code == 200


def test_unverified_seal_is_not_on_the_extract(client, person):
    admin, p, sv, org, sid = setup(client, person)
    up(sv, png())
    sv.post(f"/portal/offices/{org}/submissions", json=plan(e=355000))
    pid = next(i["id"] for i in p["examiner"].get("/approvals").json() if i["can_act"])
    p["examiner"].post(f"/parcels/{pid}/approve", json={})
    assert p["clerk"].get(f"/parcels/{pid}").json()["has_seal"] is False
    assert p["clerk"].get(f"/parcels/{pid}/seal").status_code == 404
