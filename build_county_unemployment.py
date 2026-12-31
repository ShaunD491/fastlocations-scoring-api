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

THE YEAR BEFORE ("_prior")
    Match cards say when a county's rate is rising or falling (scorer.unemployment_trend).
    That is NEVER scored: rising unemployment can mean more people to hire or a weakening
    economy. The county profiles keep only the newest year, so the year before is read from
    the dashboards' BLS downloads (dash/tool/trends_engine.py), which holds every year since
    2019. Counties it lacks are downloaded with the BLS key in orgs_config.json (free,
    50 counties a request) and stay cached.
    A county whose newest rate differs between the two sources is left out of _prior.

USAGE
    python build_county_unemployment.py                  # ../profiles/data/us_areas.json
    python build_county_unemployment.py path/to/us_areas.json [path/to/dash/tool]
Writes { "<fips5>": <percent>, ..., "_prior": {"<fips5>": <percent>, ...}, "_meta": {...} }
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


def prior_rates(rates, year, annual):
    """annual: FIPS -> {"2025": rate, "2024": rate}. The year before `year`, only where `year` itself agrees."""
    out = {}
    for f, now in rates.items():
        a = annual.get(f) or {}
        if a.get(str(year)) == now and a.get(str(year - 1)) is not None:
            out[f] = a[str(year - 1)]
    return out


def bls_history(fips, dash_tool):
    """Every county's annual averages, through the dashboards' own BLS download and cache."""
    sys.path.insert(0, dash_tool)
    import trends_engine as te
    cfg = te.eng.load_config()
    key = (cfg.get("bls_api_key") or os.environ.get("BLS_API_KEY") or "").strip()
    ids = {f: "LAUCN%s0000000003" % f for f in fips}
    if key:
        te.laus_fetch(te.eng.new_session(cfg), list(ids.values()), bls_key=key)
    return {f: (te.cache_get("laus", s) or {}).get("annual") or {} for f, s in ids.items()}


def main():
    src = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(SRC)
    dash_tool = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.join(
        os.path.dirname(src), "..", "..", "dash", "tool")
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
    if not os.path.exists(os.path.join(dash_tool, "trends_engine.py")):
        sys.exit("Nothing written: trends_engine.py not found in %s" % dash_tool)
    prior = prior_rates(rates, year, bls_history(list(rates), dash_tool))
    if len(prior) < 3000:
        sys.exit("Nothing written: only %d counties have a %d rate. If BLS's daily limit was "
                 "reached, run this again tomorrow." % (len(prior), year - 1))
    out = dict(rates)
    out["_prior"] = prior
    out["_meta"] = {"source": "BLS Local Area Unemployment Statistics, %d annual average" % year,
                    "year": year, "copied_from": "profiles/data/us_areas.json, built %s" % doc.get("built"),
                    "counties": len(rates), "prior_year": year - 1, "prior_counties": len(prior)}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    v = sorted(rates.values())
    print("Wrote %s: %d counties, %d, median %.1f%%; %d with %d"
          % (OUT, len(v), year, v[len(v) // 2], len(prior), year - 1))


if __name__ == "__main__":
    main()
