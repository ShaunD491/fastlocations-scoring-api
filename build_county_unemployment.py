#!/usr/bin/env python3
r"""
build_county_unemployment.py
----------------------------
Writes county_unemployment.json: each U.S. county's unemployment rate, averaged over
the latest full calendar year, from the Bureau of Labor Statistics' Local Area
Unemployment Statistics (LAUS).

WHAT THE SCORER DOES WITH IT (scorer.m_workforce)
    labor_availability = -(unemployment rate). The scorer loads this file over
    UNEMPRT_CY in county_features.json, an undated ESRI estimate that nothing refreshes.
    Canada already works this way (build_ca_labour.py).

WHERE THE FIGURES COME FROM
    The website's county profiles already download them from the BLS API:
    profiles/data/us_areas.json (profiles/tool/build_profiles_data.py). This script
    only copies the rate, so the scores, profiles and dashboards agree and nothing is
    downloaded twice. Refresh the county profiles first, then run this.

    An annual average, because monthly county rates are not seasonally adjusted: one
    month would favor beach towns in July and ski towns in January.

    A county BLS does not cover (Kalawao, HI) is left out and keeps its old value.

USAGE
    python build_county_unemployment.py                  # ../profiles/data/us_areas.json
    python build_county_unemployment.py path/to/us_areas.json
Writes { "<fips5>": <percent>, ..., "_meta": {...} }
"""
import collections, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "county_unemployment.json")
SRC = os.path.join(HERE, "..", "profiles", "data", "us_areas.json")


def build(doc):
    """-> (rates by FIPS, year). Every rate must be from ONE year: counties are ranked against each other."""
    rows = {f: c for f, c in doc["counties"].items() if c.get("unemployment") is not None}
    years = collections.Counter(c.get("laus_year") for c in rows.values())
    if len(years) != 1 or None in years:
        raise ValueError("counties are not all from one year: %s" % dict(years))
    bad = [f for f, c in rows.items() if not 0 <= c["unemployment"] <= 40]
    if bad:
        raise ValueError("implausible rates for %s" % bad[:10])
    return {f: rows[f]["unemployment"] for f in sorted(rows)}, next(iter(years))


def main():
    src = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(SRC)
    if not os.path.exists(src):
        sys.exit("not found: %s\nRefresh the county profiles first (Client Tools hub)." % src)
    with open(src, encoding="utf-8") as fh:
        doc = json.load(fh)
    try:
        rates, year = build(doc)
    except ValueError as e:
        sys.exit("Nothing written: %s" % e)
    if len(rates) < 3000:
        sys.exit("Nothing written: only %d counties have a rate." % len(rates))
    out = dict(rates)
    out["_meta"] = {"source": "BLS Local Area Unemployment Statistics, %d annual average" % year,
                    "year": year, "copied_from": "profiles/data/us_areas.json, built %s" % doc.get("built"),
                    "counties": len(rates)}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    v = sorted(rates.values())
    print("Wrote %s: %d counties, %d, median %.1f%%" % (OUT, len(v), year, v[len(v) // 2]))


if __name__ == "__main__":
    main()
