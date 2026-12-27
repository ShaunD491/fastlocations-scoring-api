#!/usr/bin/env python3
r"""
build_place_counties.py
-----------------------
Makes the scorer's city -> county answer exact (added 2026-12-27). Three outputs:

1. us_places.json: each U.S. entry gets its county FIPS as a 4th item, [lat, lon, "Name", "47037"], and the cities the
   Census files only under a long official name also get the name people type ("Nashville", not "Nashville-Davidson
   metropolitan government"). Coordinates and existing names are not changed (exceptions: Honolulu, see ALIASES, and San Francisco, see POINTS).
2. geo_outlines.json.gz: simplified outlines of every county and Canadian census division, so that
   scorer._nearest_geo can tell which one a point is INSIDE. It used to take the nearest center, which put Seattle in
   Kitsap County and Tucson in Santa Cruz County.

3. bare_places.json.gz: which place a name typed WITHOUT a state means: {"nashville": ["TN|nashville", 690130, null, 0]},
   the most populous U.S. and Canadian place of that name, so that scorer._bare_place can take the larger one (or the one
   in the project's own country). Used to be the first in the list: Nashville, Arkansas. Names whose places all have
   under 1,000 people are left out and still go by the first in the list.

HOW A PLACE GETS ITS COUNTY
    Incorporated place / CDP: the county where most of its residents live (ACS summary level 155, place within county).
        When the county at the city's map point has nearly as many (Amarillo: Potter 99,654, Randall 102,231), that one.
    Township / county subdivision: the county is part of its Census GEOID.
    Neither found (a name only in a newer Gazetteer): the outline that contains the point, within its own state.

    build_us_places.py calls carry_forward() so a Gazetteer refresh keeps these additions. Run this script again after
    such a refresh, and when county boundaries change:
        py -3 build_place_counties.py            all three files (about 45 s; reads local files only)
        py -3 build_place_counties.py --check    counts only, writes nothing

LOCAL SOURCES (all already downloaded by other builders; paths can be overridden with the variables shown)
    FL_ACS_FILE    ACS 2020-2024 5-year B01001 table-based file, all summary levels  (GIS/tool/radius build)
    FL_GAZ_DIR     2024_Gaz_place_national.zip and 2024_Gaz_cousubs_national.zip      (GIS/tool/cache/gazetteer)
    FL_COUNTY_SHP  cb_2023_us_county_5m.zip                                          (pipeline/labor/raw/census)
    CAN_CSD.json + Popwgt_DA_Cent.csv (this folder)   Canadian municipalities (land area) and 2021 population points
    FL_CD_SHAPES   2021 census-division shapes, Statistics Canada                    (profiles/tool/state/access_cache)
"""
import csv, gzip, io, json, math, os, re, sys, unicodedata, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PLACES = os.path.join(HERE, "us_places.json")
OUTLINES = os.path.join(HERE, "geo_outlines.json.gz")
ACS = os.environ.get("FL_ACS_FILE") or os.path.join(os.path.expanduser("~"), "FastLocations_radius_raw", "us",
                                                    "acsdt5y2024-b01001.dat")
GAZ = os.environ.get("FL_GAZ_DIR") or os.path.join(ROOT, "GIS", "tool", "cache", "gazetteer")
SHP = os.environ.get("FL_COUNTY_SHP") or os.path.join(HERE, "pipeline", "labor", "raw", "census", "cb_2023_us_county_5m.zip")
CDS = os.environ.get("FL_CD_SHAPES") or os.path.join(ROOT, "profiles", "tool", "state", "access_cache", "ca_cd_shapes.json")
TOL = 0.0015            # degrees, about 500 ft: simplification of the outlines
SPECK = 2e-5            # square degrees, about 0.1 square mile: smaller islands are left out (the nearest outline answers)
NEAR_TIE = 0.9          # see "How a place gets its county"
SAME = 0.05             # degrees: a Gazetteer row this close to an entry of the same name is the same place

# everyday key -> (official key, display name). Only added when the everyday key is missing, except Honolulu: that key
# was the "Honolulu CCD", whose map center is 1,200 miles away because it includes the outer Hawaiian Islands.
ALIASES = {
    "GA|macon": ("GA|maconbibbcounty", "Macon"),
    "HI|honolulu": ("HI|urbanhonolulu", "Honolulu"),
    "ID|boise": ("ID|boisecity", "Boise"),
    "IN|indianapolis": ("IN|indianapoliscity", "Indianapolis"),
    "KY|lexington": ("KY|lexingtonfayetteurbancounty", "Lexington"),
    "OK|pryor": ("OK|pryorcreek", "Pryor"),
    "TN|hartsville": ("TN|hartsvilletrousdalecounty", "Hartsville"),
    "TN|lynchburg": ("TN|lynchburgmoorecountymetropolitangovernment", "Lynchburg"),
    "TN|nashville": ("TN|nashvilledavidsonmetropolitangovernment", "Nashville"),
    "WV|ranson": ("WV|ransoncorporation", "Ranson"),
}
REPLACE = {"HI|honolulu"}
# The Census map point of San Francisco is in the ocean, 28 miles west, because the city includes the Farallon Islands.
# This is the city's population center (2020 block groups, CenPop2020_Mean_BG.txt), used for "within X miles of".
POINTS = {k: (37.76057, -122.43650) for k in ("CA|sanfrancisco", "CA|sanfranciscocity")}
BARE = os.path.join(HERE, "bare_places.json.gz")
BARE_MIN = 1000


def norm(x):
    """Must match scorer._norm."""
    x = unicodedata.normalize("NFKD", str(x)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", x)


def add_everyday_names(places):
    """Adds the ALIASES, and both halves of names such as "Raymer (New Raymer)". New keys go to the end, so a name typed
    without a state still finds the same place as before."""
    added = []
    for key, (lat, lon) in POINTS.items():
        if key in places:
            places[key][:2] = [lat, lon]
    for key, (official, name) in ALIASES.items():
        if official in places and (key not in places or key in REPLACE):
            places[key] = places[official][:2] + [name] + places[official][3:]
            added.append(key)
    for key, v in list(places.items()):
        m = re.match(r"^(.+?) \((.+)\)$", v[2])
        for name in (m.groups() if m else ()):
            k = key[:3] + norm(name)
            if k not in places:
                places[k] = v[:2] + [name] + v[3:]
                added.append(k)
    return added


def carry_forward(new, old):
    """For build_us_places.py: keep the counties already worked out for places that did not move."""
    n = 0
    for k, v in new.items():
        o = old.get(k)
        if o and len(o) > 3 and len(v) == 3 and abs(o[0] - v[0]) < SAME and abs(o[1] - v[1]) < SAME:
            v.append(o[3])
            n += 1
    return n


def place_counties():
    """{place GEOID: {county FIPS: residents}}, from ACS summary level 155 (state + place + county)."""
    out = {}
    with open(ACS, encoding="latin-1") as fh:
        for line in fh:
            if not line.startswith("1550000US"):
                continue
            geo, n = line.split("|", 2)[:2]
            g = geo[9:]
            n = int(n) if n.lstrip("-").isdigit() else 0
            if n > 0:                                 # a place with no residents is left to its map point
                out.setdefault(g[:7], {})[g[:2] + g[7:]] = n
    return out


def gazetteer(kind):
    z = zipfile.ZipFile(os.path.join(GAZ, "2024_Gaz_%s_national.zip" % kind))
    lines = z.read(z.namelist()[0]).decode("latin-1").splitlines()
    ix = {h.strip(): i for i, h in enumerate(lines[0].split("\t"))}
    for line in lines[1:]:
        c = [x.strip() for x in line.split("\t")]
        name = c[ix["NAME"]]
        try:
            name = name.encode("latin-1").decode("utf-8")
        except UnicodeError:
            pass
        yield c[ix["USPS"]], c[ix["GEOID"]], name, float(c[ix["INTPTLAT"]]), float(c[ix["INTPTLONG"]])


def shapes(canada=True):
    """[(county FIPS / CDUID, shapely geometry)]"""
    import shapefile
    from shapely import make_valid
    from shapely.geometry import shape
    whole = lambda g: g if g.is_valid else make_valid(g)
    z = zipfile.ZipFile(SHP)
    stem = next(n[:-4] for n in z.namelist() if n.endswith(".shp"))
    rd = shapefile.Reader(**{e: io.BytesIO(z.read(stem + "." + e)) for e in ("shp", "shx", "dbf")})
    out = [(s.record["GEOID"], whole(shape(s.shape.__geo_interface__))) for s in rd.iterShapeRecords()]
    if not canada:
        return out
    with open(CDS, encoding="utf-8") as fh:
        out += [(f["properties"]["CDUID"], whole(shape(f["geometry"]))) for f in json.load(fh)]
    return out


def add_counties(places, geos):
    from collections import Counter
    from shapely.geometry import Point
    from shapely.strtree import STRtree
    from build_us_places import clean_name
    by_place, rows, how = place_counties(), {}, Counter()
    for kind in ("place", "cousubs"):
        for st, geoid, raw, lat, lon in gazetteer(kind):
            fips = by_place.get(geoid) if kind == "place" else {geoid[:5]: 1}
            for k in {st + "|" + norm(raw), st + "|" + norm(clean_name(raw))}:
                rows.setdefault(k, []).append((lat, lon, fips, kind))
    fips_of = {k[:2]: next(iter(r[2]))[:2] for k, rs in rows.items() for r in rs if r[2]}
    by_state = {}
    for g, s in geos:
        by_state.setdefault(g[:2] if len(g) == 5 else "CA", []).append((g, s))
    trees = {}
    for k, v in places.items():
        near = [(abs(r[0] - v[0]) + abs(r[1] - v[1]), r) for r in rows.get(k, ())
                if abs(r[0] - v[0]) < SAME and abs(r[1] - v[1]) < SAME]
        r = min(near, key=lambda t: t[0])[1] if near else None      # same name twice in a state: the entry's own point
        fips = max(r[2], key=r[2].get) if r and r[2] else None
        how[r[3] if fips else "outline"] += 1
        if not fips or len(r[2]) > 1:
            st = fips_of[k[:2]]
            if st not in trees:
                trees[st] = STRtree([s for _, s in by_state[st]])
            here = by_state[st][int(trees[st].nearest(Point(v[1], v[0])))][0]
            if not fips or r[2].get(here, 0) >= NEAR_TIE * r[2][fips]:
                fips = here
        v[3:] = [fips]
    return how


def polygons(geom):
    """The simplified polygons of a geometry, however deeply make_valid() nested them."""
    if hasattr(geom, "geoms"):
        for part in geom.geoms:
            yield from polygons(part)
    elif geom.geom_type == "Polygon":
        t = geom.simplify(TOL)
        if t.geom_type == "Polygon" and not t.is_empty:
            yield t


def write_gz(path, data):
    raw = json.dumps(data, separators=(",", ":")).encode()
    with open(path, "wb") as fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=fh, compresslevel=9, mtime=0) as gz:
            gz.write(raw)
    print("Wrote %s: %d entries, %d KB" % (path, len(data), os.path.getsize(path) // 1024))


def us_people():
    """{"ST|name": residents}: places (ACS level 160) and townships (060), not the CCDs, which only Census uses."""
    from build_us_places import clean_name
    pop = {}
    with open(ACS, encoding="latin-1") as fh:
        for line in fh:
            if line.startswith(("1600000US", "0600000US")):
                geo, n = line.split("|", 2)[:2]
                pop[geo[9:]] = int(n) if n.isdigit() else 0
    out = {}
    for kind in ("place", "cousubs"):
        for st, geoid, raw, _, _ in gazetteer(kind):
            if st != "PR" and not raw.endswith(" CCD"):
                for k in {st + "|" + norm(raw), st + "|" + norm(clean_name(raw))}:
                    out[k] = max(out.get(k, 0), pop.get(geoid, 0))
    for key, (official, _) in ALIASES.items():
        out[key] = max(out.get(key, 0), out.get(official, 0))
    return out


def ca_people():
    """{"PR|name": residents, estimated}: people within a circle of the municipality's own land area around its map
    point (at most 15 miles). Good enough to rank places of the same name; never shown."""
    prov = {"10": "NL", "11": "PE", "12": "NS", "13": "NB", "24": "QC", "35": "ON", "46": "MB", "47": "SK", "48": "AB",
            "59": "BC", "60": "YT", "61": "NT", "62": "NU"}
    with open(os.path.join(HERE, "ca_places.json"), encoding="utf-8") as fh:
        places = json.load(fh)
    cells = {}
    with open(os.path.join(HERE, "Popwgt_DA_Cent.csv"), encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            y, x, n = float(r["y"]), float(r["x"]), int(float(r["Population"] or 0))
            cells.setdefault((math.floor(y * 5), math.floor(x * 5)), []).append((y, x, n))
    with open(os.path.join(HERE, "CAN_CSD.json"), encoding="utf-8") as fh:
        rows = [f["attributes"] for f in json.load(fh)["features"]]
    out = {}
    for a in rows:
        for name in a["CSDNAME"].split(" / "):
            k = prov[str(a["PRUID"])] + "|" + norm(name)
            if k not in places or a["CSDTYPE"] == "IRI":
                continue
            y, x = places[k][:2]
            km = min(24.0, math.sqrt((a["LANDAREA"] or 0) / math.pi))
            c, m = math.cos(math.radians(y)), int(km / 111.3 / math.cos(math.radians(y)) * 5) + 1
            n = sum(p for i in range(-m, m + 1) for j in range(-m, m + 1)
                    for b, d, p in cells.get((math.floor(y * 5) + i, math.floor(x * 5) + j), ())
                    if math.hypot(b - y, (d - x) * c) * 111.3 <= km)
            out[k] = max(out.get(k, 0), n)
    return out


def write_bare(places):
    best = {}
    for col, people in ((0, {k: n for k, n in us_people().items() if k in places}), (2, ca_people())):
        for k, n in people.items():
            e = best.setdefault(k[3:], [None, 0, None, 0])
            if n > e[col + 1]:
                e[col:col + 2] = [k, n]
    write_gz(BARE, {k: v for k, v in sorted(best.items()) if max(v[1], v[3]) >= BARE_MIN})


def write_outlines(geos, keep):
    """{geoid: [ring, ...]}, a ring = flat [lon, lat, dlon, dlat, ...] in 1/10,000 degree steps. Holes are rings too: the
    even-odd test in scorer._inside handles them. Independent cities inside a county (Virginia) rely on it."""
    out, pts = {}, 0
    for g, s in geos:
        if g not in keep:
            continue
        rings = []
        parts = list(polygons(s))
        big = max((p.area for p in parts), default=0)
        for p in parts:
            if p.area < SPECK and p.area < big:
                continue
            for r in [p.exterior] + list(p.interiors):
                q, last = [], None
                for x, y in r.coords:
                    c = (round(x * 1e4), round(y * 1e4))
                    if c != last:
                        q.append(c)
                        last = c
                if len(q) < 4:
                    continue
                flat = [q[0][0], q[0][1]]
                for a, b in zip(q, q[1:]):
                    flat += [b[0] - a[0], b[1] - a[1]]
                rings.append(flat)
                pts += len(q)
        out[g] = rings
    empty = [g for g in out if not out[g]] + sorted(set(keep) - set(out))
    if empty:
        raise SystemExit("no outline for %s" % empty[:10])
    write_gz(OUTLINES, out)


def main():
    with open(PLACES, encoding="utf-8") as fh:
        places = json.load(fh)
    keep = set()
    for fn in ("county_features.json", "ca_features.json"):
        with open(os.path.join(HERE, fn), encoding="utf-8") as fh:
            keep |= set(json.load(fh))
    before = {k: v[:3] for k, v in places.items()}
    geos = shapes(canada="--check" not in sys.argv)
    how = add_counties(places, geos)
    added = add_everyday_names(places)
    print("places:", len(before), "->", len(places), dict(how), "| names added:", added)
    print("coordinates changed:", [k for k in before if places[k][:2] != before[k][:2]])
    print("county not in the scorer's data:", sum(v[3] not in keep for k, v in places.items() if k[:2] != "PR"))
    if "--check" in sys.argv:
        return
    write_outlines(geos, keep)
    write_bare(places)
    with open(PLACES, "w", encoding="utf-8", newline="") as fh:
        json.dump(places, fh, separators=(",", ":"), ensure_ascii=False)
    print("Wrote", PLACES, os.path.getsize(PLACES) // 1024, "KB")


if __name__ == "__main__":
    main()
