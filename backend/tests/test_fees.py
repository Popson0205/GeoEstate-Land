import uuid

from test_register import AMAKA, EMEKA, parcel

ORG = str(uuid.uuid4())
FEATURES = ["parcels", "titles", "transactions", "fees"]


def staff(person, features=None):
    kw = {"org_id": ORG, "org": "Rent Registry", "features": features or FEATURES}
    return person(role="owner", name="Rita Registrar", **kw), person(role="member", name="Obi Officer", **kw), person(role="viewer", name="Vera Viewer", **kw)


def titled(reg, p, rent=25000, holder=None):
    r = reg.post(f"/parcels/{p['id']}/instruments", json={"kind": "grant", "title_kind": "statutory_ro", "starts_on": "2026-01-01", "term_years": 99,
                                                          "ground_rent_ngn": rent, "holders": [holder or {**AMAKA, "share": "1/1"}], "register_now": True})
    assert r.status_code == 201 and r.json()["status"] == "registered", r.text
    return r.json()


def test_ground_rent_run_payments_and_arrears(client, person):
    reg, off, view = staff(person)
    p = parcel(off, 341000)
    titled(reg, p)

    # the rates, then the yearly run: preview, raise, and safe to repeat
    rr = reg.put("/settings/fees", json={"late_penalty_pct": 10, "rent_due_month": 3, "rent_due_day": 28,
                                           "fee_schedule": {"flat": {"grant": 5000}, "pct": {"transfer": 2}}})
    assert rr.status_code == 200, rr.text
    assert off.put("/settings/fees", json={}).status_code == 403
    assert off.post("/fees/ground-rent/run", json={"year": 2026}).status_code == 403
    pre = reg.post("/fees/ground-rent/run", json={"year": 2026, "dry_run": True}).json()
    assert pre["count"] == 1 and pre["total_ngn"] == 25000 and pre["sample"][0]["title_no"] and pre["due_on"] == "2026-03-28"
    assert reg.get("/charges?state=all").json()["total"] == 0
    run = reg.post("/fees/ground-rent/run", json={"year": 2026}).json()
    assert run["count"] == 1 and reg.post("/fees/ground-rent/run", json={"year": 2026}).json()["count"] == 0

    items = off.get("/charges").json()["items"]
    assert len(items) == 1
    c = items[0]
    assert c["number"].startswith("DN/") and c["kind"] == "ground_rent" and c["state"] == "overdue" and c["party_name"] == "Amaka Obi"
    assert c["balance_ngn"] == 25000 and c["penalty_ngn"] > 0 and c["owing_ngn"] > 25000 and c["period_year"] == 2026

    # a payment: partly, never more than owed, officers only
    assert view.post(f"/charges/{c['id']}/payments", json={"amount_ngn": 100}).status_code == 403
    assert off.post(f"/charges/{c['id']}/payments", json={"amount_ngn": 30000}).status_code == 422
    assert off.post(f"/charges/{c['id']}/payments", json={"amount_ngn": 100, "paid_on": "2999-01-01"}).status_code == 422
    r = off.post(f"/charges/{c['id']}/payments", json={"amount_ngn": 10000, "method": "bank", "reference": "TLR 889"})
    assert r.status_code == 201 and r.json()["receipt_no"].startswith("RCT/") and r.json()["charge"]["balance_ngn"] == 15000
    pay1 = r.json()
    rc = off.get(f"/payments/{pay1['payment_id']}/receipt").json()
    assert rc["payment"]["amount_ngn"] == 10000 and rc["charge"]["pin"] == p["pin"] and rc["organization"] == "Rent Registry"

    s = view.get("/fees/summary").json()["total"]
    assert s["billed_ngn"] == 25000 and s["collected_ngn"] == 10000 and s["outstanding_ngn"] == 15000 and s["overdue_ngn"] == 15000
    a = view.get("/fees/arrears").json()
    assert a[0]["party_name"] == "Amaka Obi" and a[0]["balance_ngn"] == 15000 and a[0]["owing_ngn"] > 15000

    # void it (registrars, with a reason): the charge owes it again
    assert off.post(f"/payments/{pay1['payment_id']}/void", json={"reason": "bounced"}).status_code == 403
    v = reg.post(f"/payments/{pay1['payment_id']}/void", json={"reason": "Cheque bounced"}).json()
    assert v["balance_ngn"] == 25000 and reg.post(f"/payments/{pay1['payment_id']}/void", json={"reason": "again"}).status_code == 409

    # pay in full, and nothing more is taken
    assert off.post(f"/charges/{c['id']}/payments", json={"amount_ngn": 25000}).json()["charge"]["state"] == "paid"
    assert off.post(f"/charges/{c['id']}/payments", json={"amount_ngn": 1}).status_code == 409
    assert reg.post(f"/charges/{c['id']}/cancel", json={"reason": "raised in error"}).status_code == 409      # it has payments
    assert reg.get("/fees/arrears").json() == [] and reg.get("/charges").json()["total"] == 0
    st = view.get(f"/parcels/{p['id']}/charges").json()
    assert st["billed_ngn"] == 25000 and st["owing_ngn"] == 0 and len(st["items"][0]["payments"]) == 2
    assert view.get(f"/charges/{c['id']}/notice").json()["party"]["name"] == "Amaka Obi"


def test_manual_charges_waive_cancel_and_instrument_fees(client, person):
    reg, off, view = staff(person)
    p = parcel(off, 342000)
    g = titled(reg, p, rent=0)
    pid = p["id"]
    r = off.post(f"/parcels/{pid}/charges", json={"kind": "survey_fee", "amount_ngn": 15000})
    assert r.status_code == 422                                              # says nothing about what it is for
    r = off.post(f"/parcels/{pid}/charges", json={"kind": "survey_fee", "amount_ngn": 15000, "description": "Re-survey of beacons", "due_on": "2099-01-01"})
    assert r.status_code == 201 and r.json()["state"] == "open" and r.json()["party_name"] == "Amaka Obi"
    sf = r.json()
    r = off.post(f"/parcels/{pid}/charges", json={"kind": "ground_rent", "amount_ngn": 1000, "period_year": 2025})
    assert r.status_code == 201
    assert off.post(f"/parcels/{pid}/charges", json={"kind": "ground_rent", "amount_ngn": 1000, "period_year": 2025}).status_code == 409
    assert off.post(f"/parcels/{pid}/charges", json={"kind": "ground_rent", "amount_ngn": 1000}).status_code == 422

    # waive what is left (registrars), cancel one raised in error
    assert off.post(f"/charges/{sf['id']}/waive", json={"reason": "Agency error"}).status_code == 403
    off.post(f"/charges/{sf['id']}/payments", json={"amount_ngn": 5000})
    w = reg.post(f"/charges/{sf['id']}/waive", json={"reason": "Agency error"}).json()
    assert w["state"] == "waived" and w["waived_ngn"] == 10000 and w["balance_ngn"] == 0
    assert reg.post(f"/charges/{sf['id']}/waive", json={"reason": "twice"}).status_code == 409
    assert reg.post(f"/charges/{r.json()['id']}/cancel", json={"reason": "Wrong year"}).json()["state"] == "cancelled"
    assert reg.get("/charges?state=cancelled").json()["total"] >= 1

    # the fee for an instrument: from the schedule, once
    reg.put("/settings/fees", json={"fee_schedule": {"flat": {"grant": 5000}}})
    f = off.post(f"/instruments/{g['id']}/fee", json={})
    assert f.status_code == 201 and f.json()["amount_ngn"] == 5000 and f.json()["party_name"] == "Amaka Obi" and "Grant of title fee" in f.json()["description"]
    assert off.post(f"/instruments/{g['id']}/fee", json={}).status_code == 409
    reg.put("/settings/fees", json={})
    h = off.post(f"/parcels/{pid}/instruments", json={"kind": "mortgage", "party": {"name": "Bank PLC"}, "amount_ngn": 1000000})
    assert off.post(f"/instruments/{h.json()['id']}/fee", json={}).status_code == 422          # no fee set for a mortgage
    assert off.post(f"/instruments/{h.json()['id']}/fee", json={"amount_ngn": 2500}).status_code == 201
    assert off.get("/charges?q=Bank").json()["total"] == 0 and off.get(f"/charges?q={p['pin']}&state=all").json()["total"] >= 4
    assert off.get("/charges?q=%25").json()["total"] == 0                                      # search characters are not wildcards


def test_overdue_ground_rent_and_dealings(client, person):
    reg, off, _ = staff(person)
    p = parcel(off, 343000)
    titled(reg, p, rent=40000)
    reg.post("/fees/ground-rent/run", json={"year": 2026})
    ins = off.post(f"/parcels/{p['id']}/instruments", json={"kind": "transfer", "holders": [{**EMEKA, "share": "1/1"}]})
    assert ins.status_code == 201, ins.text
    ins = ins.json()
    a = reg.get(f"/instruments/{ins['id']}").json()
    assert any("Ground rent of ₦40,000.00 is overdue" in w for w in a["warnings"]) and not a["problems"]
    reg.put("/settings/fees", json={"block_on_arrears": True})
    assert any("pay it before" in x for x in reg.get(f"/instruments/{ins['id']}").json()["problems"])
    assert reg.post(f"/instruments/{ins['id']}/register", json={}).status_code == 422
    assert off.post(f"/parcels/{p['id']}/instruments", json={"kind": "mortgage", "party": {"name": "Bank PLC"}}).status_code == 422   # nor can one be lodged
    c = reg.get(f"/charges?q={p['pin']}").json()["items"][0]
    off.post(f"/charges/{c['id']}/payments", json={"amount_ngn": 40000})
    assert reg.post(f"/instruments/{ins['id']}/register", json={}).json()["status"] == "registered"


def test_a_plan_without_fees_has_none(client, person):
    reg = person(role="owner", org_id=str(uuid.uuid4()), org="Plain Registry", features=["parcels", "titles"])
    assert reg.get("/charges").status_code == 403 and reg.get("/charges").json()["code"] == "no_feature"
    assert reg.get("/settings/fees").status_code == 403
