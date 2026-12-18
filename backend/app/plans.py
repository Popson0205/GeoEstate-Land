"""Reading a surveyor's plan in whatever form they have it: DXF, DWG, a zipped shapefile, GeoJSON, KML, or a list of
beacon coordinates (CSV). Every reader gives the same thing as dxf.read: the closed boundaries found, each with its
beacons, so the screens that pick one boundary work for every format. Nothing is saved here.

DWG is a closed format. It is converted to DXF by LibreDWG's dwg2dxf when that program is installed (the Docker image
builds it); where it is not, the surveyor is told to save the plan as DXF."""
import csv
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from pyproj import CRS, Geod
from shapely.geometry import Polygon

from . import dxf
from .errors import Problem

GEOD = Geod(ellps="WGS84")
MAX_SHAPES = dxf.MAX_SHAPES
MAX_UNZIPPED = 40_000_000
FORMATS = "DXF, DWG, a zipped shapefile (.zip), GeoJSON, KML, or a CSV list of beacon coordinates"
LABELS = ("plot", "plot_no", "plotno", "plot_number", "name", "label", "id", "parcel", "parcel_no")


def _bad(msg: str, code: str = "bad_plan") -> Problem:
    return Problem(422, msg, code=code)


def _shape(i: int, layer: str, label: str, pts: list[tuple[float, float]], names: list[str] | None, geographic: bool) -> dict | None:
    """One boundary in the common shape. pts has no repeated closing point."""
    if len(pts) > 1 and math.dist(pts[0], pts[-1]) < 1e-9:
        pts = pts[:-1]
        names = names[:-1] if names else names
    if len(pts) < 3:
        return None
    if geographic:
        lon, lat = zip(*pts)
        area = abs(GEOD.polygon_area_perimeter(lon, lat)[0])
    else:
        area = Polygon(pts).area
    if area < 1:
        return None
    names = names or [""] * len(pts)
    nd = 7 if geographic else 3
    return {"index": i, "layer": layer, "label": label, "area_plan": round(area, 2),
            "points": [{"x": round(x, nd), "y": round(y, nd), "beacon": b} for (x, y), b in zip(pts, names)]}


def _done(shapes: list[dict], epsg: int | None, texts: int = 0) -> dict:
    shapes = [s for s in shapes if s]
    for i, s in enumerate(shapes):
        s["index"] = i
    return {"shapes": shapes, "layers": sorted({s["layer"] for s in shapes if s["layer"]}), "texts": texts, "epsg": epsg}


def _label(props: dict | None) -> str:
    low = {str(k).lower(): v for k, v in (props or {}).items()}
    for k in LABELS:
        if low.get(k) not in (None, ""):
            return str(low[k])[:80]
    return ""


# ---- DXF and DWG ----
def from_dxf(raw: bytes) -> dict:
    out = dxf.read(raw)
    return {**out, "epsg": None}


def from_dwg(raw: bytes) -> dict:
    if not raw.startswith(b"AC10"):
        raise _bad("This does not look like a DWG file. Save the plan from the CAD program as DWG or DXF and try again.")
    exe = shutil.which("dwg2dxf")
    if not exe:
        raise Problem(422, "This server cannot open DWG files yet. In AutoCAD or your CAD program, use Save As and choose DXF (R2010 or later), then send that.",
                      code="no_dwg")
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, "plan.dwg"), os.path.join(d, "plan.dxf")
        with open(src, "wb") as f:
            f.write(raw)
        try:
            subprocess.run([exe, "-y", "-o", dst, src], capture_output=True, timeout=90, check=False, cwd=d)
        except subprocess.TimeoutExpired:
            raise _bad("This DWG took too long to read. Save it as DXF, or send only the parcel boundaries.", "dwg_slow") from None
        if not os.path.exists(dst) or os.path.getsize(dst) < 100:
            raise _bad("This DWG could not be read (it may be a newer version). Save it as DXF (R2010 or later) from your CAD program and send that.", "bad_dwg")
        with open(dst, "rb") as f:
            return from_dxf(f.read())


# ---- GeoJSON and KML (longitude and latitude) ----
def _rings(geom: dict | None):
    """The outer ring of every polygon in a GeoJSON geometry."""
    t = (geom or {}).get("type")
    c = (geom or {}).get("coordinates")
    if t == "Polygon" and c:
        yield c[0]
    elif t == "MultiPolygon":
        for p in c or []:
            if p:
                yield p[0]
    elif t == "GeometryCollection":
        for g in geom.get("geometries", []):
            yield from _rings(g)


def from_geojson(raw: bytes) -> dict:
    try:
        doc = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeError):
        raise _bad("This is not a GeoJSON file.") from None
    feats = doc.get("features") if doc.get("type") == "FeatureCollection" else [doc] if doc.get("type") == "Feature" else [{"geometry": doc, "properties": {}}]
    crs = (((doc.get("crs") or {}).get("properties") or {}).get("name") or "")
    m = re.search(r"(\d{4,6})\s*$", crs)
    epsg = int(m.group(1)) if m else 4326
    shapes = []
    for f in feats or []:
        for ring in _rings((f or {}).get("geometry")):
            try:
                pts = [(float(p[0]), float(p[1])) for p in ring]
            except (TypeError, ValueError, IndexError):
                continue
            shapes.append(_shape(0, "", _label(f.get("properties")), pts, None, epsg == 4326))
            if len(shapes) > MAX_SHAPES:
                raise _bad(f"The file has more than {MAX_SHAPES:,} boundaries. Send only the plan's own boundary.")
    return _done(shapes, epsg)


def from_kml(raw: bytes) -> dict:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise _bad("This is not a KML file.") from None
    shapes = []
    for pm in root.iter():
        if not pm.tag.endswith("Placemark"):
            continue
        name = next((c.text or "" for c in pm if c.tag.endswith("name")), "").strip()
        for ob in pm.iter():
            if not ob.tag.endswith("outerBoundaryIs"):
                continue
            co = next((c for c in ob.iter() if c.tag.endswith("coordinates")), None)
            if co is None or not co.text:
                continue
            pts = []
            for tok in co.text.split():
                v = tok.split(",")
                try:
                    pts.append((float(v[0]), float(v[1])))
                except (ValueError, IndexError):
                    pass
            shapes.append(_shape(0, "", name[:80], pts, None, True))
    return _done(shapes, 4326)


# ---- shapefile ----
def from_shapefile(files: dict[str, bytes]) -> dict:
    import shapefile
    try:
        rd = shapefile.Reader(shp=io.BytesIO(files["shp"]), shx=io.BytesIO(files["shx"]) if "shx" in files else None,
                              dbf=io.BytesIO(files["dbf"]) if "dbf" in files else None)
    except Exception as e:  # noqa: BLE001 - pyshp raises several kinds for a broken file
        raise _bad(f"This shapefile could not be read ({str(e)[:100]}).") from None
    epsg = None
    if "prj" in files:
        try:
            epsg = CRS.from_wkt(files["prj"].decode("utf-8", "replace")).to_epsg()
        except Exception:  # noqa: BLE001
            epsg = None
    shapes = []
    names = [f[0] for f in rd.fields[1:]]
    for sr in rd.iterShapeRecords():
        sh = sr.shape
        if sh.shapeType not in (5, 15, 25) or not sh.points:
            continue
        props = dict(zip(names, list(sr.record))) if names else {}
        parts = list(sh.parts) + [len(sh.points)]
        rings = [sh.points[i:j] for i, j in zip(parts, parts[1:]) if j - i >= 4]
        # in a shapefile an outer ring runs clockwise and a hole runs the other way: a hole is not a parcel
        outer = [r for r in rings if shapefile.signed_area(r) < 0] or rings[:1]
        for ring in outer:
            shapes.append(_shape(0, "", _label(props), [(float(x), float(y)) for x, y in ring], None, epsg == 4326))
        if len(shapes) > MAX_SHAPES:
            raise _bad(f"The shapefile has more than {MAX_SHAPES:,} shapes. Send only the plan's own boundary.")
    return _done(shapes, epsg)


def from_zip(raw: bytes) -> dict:
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise _bad("This is not a valid .zip file. Zip the shapefile's .shp, .shx, .dbf and .prj together.") from None
    if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
        raise _bad("The zip file is too large once opened.")
    stems: dict[str, dict[str, bytes]] = {}
    for i in z.infolist():
        base, ext = os.path.splitext(os.path.basename(i.filename))
        if ext.lower() in (".shp", ".shx", ".dbf", ".prj") and not i.is_dir():
            stems.setdefault(os.path.join(os.path.dirname(i.filename), base), {})[ext.lower()[1:]] = z.read(i)
    shp = [f for f in stems.values() if "shp" in f]
    if not shp:
        inner = [n for n in z.namelist() if n.lower().endswith((".dxf", ".dwg", ".geojson", ".json", ".kml", ".csv"))]
        if inner:
            return read(os.path.basename(inner[0]), z.read(inner[0]))
        raise _bad("No shapefile (.shp) was found in the zip file.")
    return from_shapefile(shp[0])


# ---- a list of beacon coordinates ----
EAST = ("e", "x", "east", "easting", "eastings", "lon", "long", "longitude")
NORTH = ("n", "y", "north", "northing", "northings", "lat", "latitude")


def from_csv(raw: bytes) -> dict:
    text = raw.decode("utf-8-sig", "replace")
    try:
        dialect = csv.Sniffer().sniff(text[:2000], delimiters=",;\t ")
    except csv.Error:
        dialect = csv.excel
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    num = lambda s: bool(re.fullmatch(r"-?\d+(\.\d+)?", s.replace(",", "")))  # noqa: E731
    ie = inn = None
    if rows and not all(num(c) for c in rows[0][-2:]):
        head = [c.lower().strip(" ()") for c in rows[0]]
        hit = lambda h, keys: any(h == k or (len(k) > 2 and h.startswith(k)) for k in keys)  # noqa: E731 - "n" must not match "name"
        ie = next((i for i, h in enumerate(head) if hit(h, EAST)), None)
        inn = next((i for i, h in enumerate(head) if hit(h, NORTH)), None)
        rows = rows[1:]
    pts, names = [], []
    for n, r in enumerate(rows, 1):
        try:
            if ie is not None and inn is not None:
                x, y = float(r[ie].replace(",", "")), float(r[inn].replace(",", ""))
                name = next((c for i, c in enumerate(r) if i not in (ie, inn)), "")
            else:
                x, y = float(r[-2].replace(",", "")), float(r[-1].replace(",", ""))
                name = r[0] if len(r) > 2 else ""
        except (ValueError, IndexError):
            raise _bad(f"Row {n} of the list does not have an easting and a northing. Use one beacon per row: name, easting, northing.") from None
        pts.append((x, y)); names.append(name[:40])
    geographic = bool(pts) and all(abs(x) <= 180 and abs(y) <= 90 for x, y in pts)
    if len(pts) < 3:
        raise _bad("A boundary needs at least 3 beacons. Use one beacon per row: name, easting, northing.")
    return _done([_shape(0, "", "", pts, names, geographic)], 4326 if geographic else None)


def read(filename: str, raw: bytes) -> dict:
    """Read a plan by its file name's extension."""
    ext = os.path.splitext(filename.lower())[1]
    if ext == ".dxf":
        return from_dxf(raw)
    if ext == ".dwg":
        return from_dwg(raw)
    if ext == ".zip":
        return from_zip(raw)
    if ext in (".geojson", ".json"):
        return from_geojson(raw)
    if ext == ".kml":
        return from_kml(raw)
    if ext in (".csv", ".txt"):
        return from_csv(raw)
    if ext == ".shp":
        return from_shapefile({"shp": raw})
    raise _bad(f"Land Registry cannot read a {ext or 'file without an extension'} plan. Send {FORMATS}.", "bad_format")
