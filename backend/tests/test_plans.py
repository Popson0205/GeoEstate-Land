"""Reading a surveyor's plan in the formats they actually have."""
import base64
import io
import json
import zipfile

import pytest
import shapefile

from app import plans
from app.errors import Problem
from conftest import HUB  # noqa: F401
from test_roles import assign, team  # noqa: F401
from test_surveyors import Surveyor, portal_client  # noqa: F401

SQ = [(341000, 993000), (341040, 993000), (341040, 993040), (341000, 993040)]
LL = [(3.35, 6.60), (3.3504, 6.60), (3.3504, 6.6004), (3.35, 6.6004)]


def gj(coords, **props):
    return json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": props,
                       "geometry": {"type": "Polygon", "coordinates": [coords + [coords[0]]]}}]}).encode()


def test_geojson_and_kml_are_longitude_latitude():
    out = plans.read("plan.geojson", gj([list(p) for p in LL], Plot="12"))
    assert out["epsg"] == 4326 and len(out["shapes"]) == 1 and out["shapes"][0]["label"] == "12"
    assert 1500 < out["shapes"][0]["area_plan"] < 2200                     # about 44 m x 44 m, in square metres not degrees
    assert len(out["shapes"][0]["points"]) == 4                           # the closing point is dropped
    kml = ("<kml xmlns='http://www.opengis.net/kml/2.2'><Document><Placemark><name>Plot 7</name><Polygon><outerBoundaryIs><LinearRing><coordinates>"
           + " ".join(f"{x},{y},0" for x, y in LL + LL[:1]) + "</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark></Document></kml>").encode()
    k = plans.read("plan.kml", kml)
    assert k["epsg"] == 4326 and k["shapes"][0]["label"] == "Plot 7"


def test_csv_with_and_without_headers():
    a = plans.read("c.csv", b"Beacon,Easting,Northing\nPB1,341000,993000\nPB2,341040,993000\nPB3,341040,993040\nPB4,341000,993040\n")
    p = a["shapes"][0]["points"]
    assert [x["beacon"] for x in p] == ["PB1", "PB2", "PB3", "PB4"] and p[1]["x"] == 341040 and a["epsg"] is None
    b = plans.read("c.txt", b"341000 993000\n341040 993000\n341040 993040\n")
    assert len(b["shapes"][0]["points"]) == 3
    swapped = plans.read("c.csv", b"Name,Northing,Easting\nA,993000,341000\nB,993000,341040\nC,993040,341040\n")
    assert swapped["shapes"][0]["points"][1]["x"] == 341040                # columns found by their headings
    with pytest.raises(Problem):
        plans.read("c.csv", b"A,341000\nB,341040\n")


def shp_zip(with_hole=False):
    shp, shx, dbf = io.BytesIO(), io.BytesIO(), io.BytesIO()
    w = shapefile.Writer(shp=shp, shx=shx, dbf=dbf, shapeType=shapefile.POLYGON)
    w.field("PLOT", "C", 20)
    ring = [SQ[0], SQ[3], SQ[2], SQ[1], SQ[0]]      # clockwise
    parts = [ring]
    if with_hole:
        parts.append([(341010, 993010), (341020, 993010), (341020, 993020), (341010, 993020), (341010, 993010)])  # counter-clockwise
    w.poly(parts)
    w.record("P-9")
    w.close()
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("plan/parcel.shp", shp.getvalue()); f.writestr("plan/parcel.shx", shx.getvalue()); f.writestr("plan/parcel.dbf", dbf.getvalue())
        f.writestr("plan/parcel.prj", 'PROJCS["Minna / UTM zone 32N",GEOGCS["Minna",DATUM["Minna",SPHEROID["Clarke 1880 (RGS)",6378249.145,293.465]],'
                   'PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],PARAMETER["latitude_of_origin",0],'
                   'PARAMETER["central_meridian",9],PARAMETER["scale_factor",0.9996],PARAMETER["false_easting",500000],PARAMETER["false_northing",0],'
                   'UNIT["metre",1]]')
    return z.getvalue()


def test_zipped_shapefile_reads_the_boundary_and_skips_holes():
    out = plans.read("p.zip", shp_zip(with_hole=True))
    assert len(out["shapes"]) == 1 and out["shapes"][0]["label"] == "P-9" and abs(out["shapes"][0]["area_plan"] - 1600) < 1
    with pytest.raises(Problem):
        plans.read("p.zip", b"not a zip")
    empty = io.BytesIO()
    zipfile.ZipFile(empty, "w").writestr("readme.txt", "hi")
    with pytest.raises(Problem):
        plans.read("p.zip", empty.getvalue())


def test_dwg_is_converted_when_the_converter_exists_and_explained_when_not(monkeypatch):
    with pytest.raises(Problem) as e:
        plans.read("p.dwg", b"not a dwg at all")
    assert e.value.code == "bad_plan"
    monkeypatch.setattr(plans.shutil, "which", lambda n: None)
    with pytest.raises(Problem) as e:
        plans.read("p.dwg", b"AC1032" + b"\0" * 200)
    assert e.value.code == "no_dwg"
    # with a converter present (here a stand-in that writes a DXF), the plan is read like any DXF
    import os, stat, tempfile
    d = tempfile.mkdtemp()
    fake = os.path.join(d, "dwg2dxf")
    dxf_text = open(os.path.join(os.path.dirname(__file__), "plan.dxf.txt")).read() if os.path.exists(os.path.join(os.path.dirname(__file__), "plan.dxf.txt")) else None
    if dxf_text is None:
        import ezdxf
        doc = ezdxf.new("R2010"); doc.modelspace().add_lwpolyline(SQ, close=True)
        buf = io.StringIO(); doc.write(buf); dxf_text = buf.getvalue()
    open(os.path.join(d, "out.dxf"), "w").write(dxf_text)
    open(fake, "w").write('#!/bin/sh\nwhile [ "$1" != "-o" ]; do shift; done\ncp "%s/out.dxf" "$2"\n' % d)
    os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
    monkeypatch.setattr(plans.shutil, "which", lambda n: fake)
    out = plans.read("p.dwg", b"AC1032" + b"\0" * 200)
    assert len(out["shapes"]) == 1 and abs(out["shapes"][0]["area_plan"] - 1600) < 1
    # a converter that makes nothing: a clear message, not a crash
    open(fake, "w").write("#!/bin/sh\nexit 1\n")
    with pytest.raises(Problem) as e:
        plans.read("p.dwg", b"AC1032" + b"\0" * 200)
    assert e.value.code == "bad_dwg"


def test_unknown_formats_are_named():
    with pytest.raises(Problem) as e:
        plans.read("p.pdf", b"%PDF")
    assert e.value.code == "bad_format" and "DWG" in e.value.args[1]


def test_portal_reads_any_plan_and_takes_typed_traverse_and_coordinates(client, person):
    admin, p = team(person)
    assert admin.put("/surveyors/portal", json={"enabled": True}).status_code == 200
    sv = Surveyor(client)
    assert admin.post("/surveyors", json={"name": "Tunde Ojo", "email": sv.email, "invite": False}).status_code == 201
    org = admin.claims["org"]["id"]
    # a shapefile sent as base64, a CSV as text
    r = sv.post(f"/portal/offices/{org}/plan", json={"filename": "p.zip", "content_b64": base64.b64encode(shp_zip()).decode()})
    assert r.status_code == 200 and r.json()["shapes"][0]["label"] == "P-9", r.text
    r = sv.post(f"/portal/offices/{org}/plan", json={"filename": "c.csv", "content": "A,341000,993000\nB,341040,993000\nC,341040,993040\nD,341000,993040\n"})
    assert r.status_code == 200 and len(r.json()["shapes"][0]["points"]) == 4
    assert sv.post(f"/portal/offices/{org}/plan", json={"filename": "x.exe", "content": "x"}).status_code == 422
    assert sv.post(f"/portal/offices/{org}/plan", json={"filename": "e.csv", "content": ""}).status_code == 422
    assert {g["epsg"] for g in sv.get("/portal/grids").json()} >= {26331, 26332, 4326}
    # typed bearings and distances: a 40 m square walked from its start; the check plots it
    legs = [{"beacon": "B2", "bearing": "90°00'00\"", "distance_m": 40}, {"beacon": "B3", "bearing": "180°00'00\"", "distance_m": 40},
            {"beacon": "B4", "bearing": "270°00'00\"", "distance_m": 40}, {"beacon": "B1", "bearing": "0°00'00\"", "distance_m": 40}]
    trav = {"method": "traverse", "epsg": 26332, "start": {"beacon": "B1", "easting": 341100, "northing": 993100}, "legs": legs,
            "survey_plan_no": "LA/2026/777", "survey_date": "2026-11-20"}
    c = sv.post(f"/portal/offices/{org}/check", json=trav)
    assert c.status_code == 200, c.text
    body = c.json()
    assert body["ok"] and abs(body["area_sqm"] - 1600) < 1 and len(body["beacons"]) == 4
    s = sv.post(f"/portal/offices/{org}/submissions", json=trav)
    assert s.status_code == 201 and s.json()["status"] == "pending", s.text
    # too few legs or beacons is refused plainly
    assert sv.post(f"/portal/offices/{org}/check", json={**trav, "legs": legs[:2]}).status_code == 422
    assert sv.post(f"/portal/offices/{org}/check", json={"method": "coordinates", "points": [], "epsg": 26332, "survey_plan_no": "x"}).status_code == 422


def test_a_dxf_with_a_line_break_inside_a_label_is_repaired():
    """LibreDWG writes multi-line labels (road names on a plan) with a raw line break, which shifts every line after it."""
    import ezdxf
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    m.add_lwpolyline(SQ, close=True)
    m.add_mtext("URE / ILESHA EXPRESS WAY").set_location((341005, 993005))
    buf = io.StringIO(); doc.write(buf)
    bad = buf.getvalue().replace("URE / ILESHA EXPRESS WAY", "URE / ILESHA EXPRESS WAY,\\fTimes New Roman|b0|i0|c186|p18;\n\\fTimes New Roman|b0|i0|c0|p18;ILARA-MOKI")
    with pytest.raises(Exception):
        ezdxf.read(io.StringIO(bad))                      # the file really is unreadable as it stands
    out = plans.read("p.dxf", bad.encode())
    assert len(out["shapes"]) == 1 and abs(out["shapes"][0]["area_plan"] - 1600) < 1
    good = buf.getvalue()
    assert plans.read("p.dxf", good.encode())["shapes"][0]["area_plan"] == out["shapes"][0]["area_plan"]   # a clean file is not touched
