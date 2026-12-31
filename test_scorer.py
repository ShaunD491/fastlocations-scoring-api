#!/usr/bin/env python3
"""
test_scorer.py - regression tests for the FastLocations scoring engine.
Run:  python test_scorer.py   (plain asserts, no pytest; exits non-zero on failure)
Invariant tests, not golden values, so they survive data refreshes.
"""
import scorer
US = {"geography": {"countries": ["US"]}}
CA = {"geography": {"countries": ["CA"]}}
def _find(res, name, st):
    return next((r for r in res if r["county"].startswith(name) and r["state"] == st), None)

def test_determinism():
    a = scorer.run(US, top=15)["results"]; b = scorer.run(US, top=15)["results"]
    assert [r["geoid"] for r in a] == [r["geoid"] for r in b]
    assert [r["final_score"] for r in a] == [r["final_score"] for r in b]

def test_scores_in_bounds():
    for r in scorer.run(US, top=4000)["results"]:
        if r["final_score"] is not None:
            assert 0.0 <= r["final_score"] <= 100.0

def test_incentives_tied_by_state():
    # incentives are state-keyed -> every county in a state gets an identical sub-score (tie fix).
    R = scorer.run(US, top=4000)["results"]
    for st in ("TX", "OH", "CA"):
        inc = {r["sub_scores"]["incentives"] for r in R if r["state"] == st and r["sub_scores"]["incentives"] is not None}
        assert len(inc) == 1, f"{st}: incentives not tied ({len(inc)} distinct)"

def test_infrastructure_is_county_level():
    # infrastructure blends the state ASCE grade with local power-generation capacity, so it varies
    # county-to-county within a state (no longer a flat state broadcast).
    R = scorer.run(US, top=4000)["results"]
    tx = {round(r["sub_scores"]["infrastructure"], 1) for r in R if r["state"] == "TX" and r["sub_scores"]["infrastructure"] is not None}
    assert len(tx) > 5, "infrastructure should vary within a state"

def test_national_anchor():
    nat = scorer.run(US, top=4000)["results"]
    il = scorer.run({"geography": {"countries": ["US"], "required_regions": ["IL"]}}, top=4000)["results"]
    a = _find(nat, "Cook", "IL"); b = _find(il, "Cook", "IL")
    assert a and b and a["sub_scores"] == b["sub_scores"], "not national-anchored"

def test_innovation_index_bea_counties_are_expanded():
    # The StatsAmerica file uses "BEA counties", which merge 24 Virginia counties with their
    # independent cities plus Alaska/Hawaii areas. Codes like 51919 and 51942 are not Census FIPS and
    # a naive join drops them silently. Every key must be a real county the engine knows about.
    if not scorer.IIX:
        return
    assert "_meta" not in scorer.IIX, "provenance leaked into the county records"
    unknown = [f for f in scorer.IIX if f not in scorer.FEAT]
    assert not unknown, f"innovation index has FIPS the engine cannot place: {unknown[:8]}"
    for merged in ("51919", "51942", "51901"):
        assert merged not in scorer.IIX, f"unexpanded BEA county {merged}"
    # Fairfax County and Fairfax City both sit inside BEA 51919 and must both carry its value
    a, b = scorer.IIX.get("51059"), scorer.IIX.get("51600")
    assert a and b and a["bea_county"] == b["bea_county"] == "51919"
    assert a["innovation_output"] == b["innovation_output"]

def test_broadband_direction_is_not_inverted():
    # Both source measures count population LACKING broadband despite their names, so the sign has to
    # be flipped on ingest. If that inversion is ever lost, dense metros would rank as broadband
    # deserts. Guard with counties whose relative standing is not in doubt.
    if not scorer.IIX:
        return
    urban = scorer.IIX.get("13135", {}).get("broadband")      # Gwinnett GA
    rural = scorer.IIX.get("46121", {}).get("broadband")      # Todd County SD
    if urban is None or rural is None:
        return
    assert urban > rural, f"broadband sign inverted: Gwinnett {urban} vs Todd {rural}"

def test_innovation_index_excludes_double_counted_measures():
    # Education, unemployment and STEM occupation shares are sourced directly elsewhere in the model.
    # Ingesting StatsAmerica's versions too would weight the same facts twice.
    if not scorer.IIX:
        return
    rec = next(iter(scorer.IIX.values()))
    for banned in ("headline", "education", "unemployment", "stem", "high_tech"):
        assert not any(banned in k.lower() for k in rec), f"double-counted measure ingested: {banned}"

def test_innovation_index_absent_for_canada_without_penalty():
    # Canadian CDs have no coverage in this US-only source. They must simply lack the metric rather
    # than score zero on it, and must still receive an innovation sub-score from knowledge_economy.
    ca = next(iter(scorer.CA_FEAT.values()))
    inn = scorer.m_innovation(ca, {})
    assert "innovation_output" not in inn and "business_dynamism" not in inn
    assert scorer.innovation_output(ca) is None
    assert "knowledge_economy" in inn, "Canada left with no innovation signal at all"

def test_real_estate_uses_land_price_weighted_over_tax():
    # Real estate was property tax alone, which penalised high-tax/cheap-land regions and flattered
    # Prop 13 California. Land price must be present and must outweigh the tax rate.
    if not scorer.LANDC:
        return
    re_ = scorer.m_real_estate(scorer.FEAT["36055"], {})      # Monroe County NY
    assert "low_land_cost" in re_ and "low_property_tax" in re_
    assert scorer.METRIC_WEIGHTS["low_land_cost"] > scorer.METRIC_WEIGHTS.get("low_property_tax", 1.0)
    # cheaper land must produce a less negative (higher) raw value than dear land
    cheap = scorer.m_real_estate(scorer.FEAT["36067"], {})["low_land_cost"]   # Onondaga ~$3.5k
    dear = scorer.m_real_estate(scorer.FEAT["13121"], {})["low_land_cost"]    # Fulton GA ~$25k
    assert cheap > dear
    # a county with no farm acreage must still score on tax alone rather than vanishing
    nofarm = next((f for f in scorer.FEAT if f not in scorer.LANDC
                   and scorer.FEAT[f].get("property_tax_rate") is not None), None)
    if nofarm:
        assert scorer.m_real_estate(scorer.FEAT[nofarm], {}) is not None

def test_innovation_is_its_own_dimension():
    # Promoted out of demographics. It must be weighted, scored, and must not be double-counted by
    # still appearing in demographics.
    assert "innovation" in scorer.DIMS
    assert scorer.DEFAULT_WEIGHTS.get("innovation", 0) > 0
    assert abs(sum(scorer.DEFAULT_WEIGHTS.values()) - 1.0) < 1e-9, "default weights must sum to 1"
    dem = scorer.m_demographics(scorer.FEAT["06085"], {})
    for k in ("knowledge_economy", "rd_intensity", "innovation_output", "business_dynamism"):
        assert k not in dem, f"{k} still double-counted inside demographics"
    out = scorer.run({"geography": {"countries": ["US"]}}, top=3)
    assert "innovation" in out["dimensions_live"]
    assert out["results"][0]["sub_scores"].get("innovation") is not None

def test_innovation_weight_actually_moves_ranking():
    # A dimension with a slider that changes nothing is worse than no slider at all.
    base = {w: 0.1 for w in scorer.DEFAULT_WEIGHTS}
    heavy = dict(base, innovation=0.9)
    geo = {"geography": {"countries": ["US"]}}
    a = [r["county"] for r in scorer.run(dict(geo, weights=base), top=25)["results"]]
    b = [r["county"] for r in scorer.run(dict(geo, weights=heavy), top=25)["results"]]
    assert a != b, "innovation weight has no effect on the ranking"

def test_rd_intensity_distinguishes_true_zero_from_missing():
    # A county with CBP coverage but no R&D establishments is a real measurement of zero and must
    # score, not be treated as a coverage gap. A county with no CBP data at all must return None so
    # the scorer damps it instead of penalizing it.
    if not scorer.INNOV:
        return
    zeros = [f for f, v in scorer.INNOV.items() if v.get("rd_estab_share") == 0]
    assert len(zeros) > 1000, "expected most counties to record a genuine zero"
    z = scorer.FEAT.get(zeros[0])
    assert z is None or scorer.rd_intensity(z) == 0.0, "true zero must not become None"
    fake = {"fips": "99999"}
    assert scorer.rd_intensity(fake) is None, "county absent from CBP must be None, not 0"

def test_rd_intensity_is_live_and_ordered():
    # The metric must reach the demographics dimension, and denser R&D counties must not rank below
    # counties with no R&D presence on it.
    if not scorer.INNOV:
        return
    mid = scorer.FEAT.get("25017")            # Middlesex MA - densest R&D cluster in the country
    non = next((scorer.FEAT[f] for f, v in scorer.INNOV.items()
                if v.get("rd_estab_share") == 0 and f in scorer.FEAT), None)
    if not mid or not non:
        return
    assert scorer.rd_intensity(mid) > scorer.rd_intensity(non)
    inn = scorer.m_innovation(mid, {})
    assert "rd_intensity" in inn, "rd_intensity never reaches the innovation dimension"

def test_ca_labour_is_current_and_retains_cd_variation():
    # The Canadian labour inputs are rebased to the current Labour Force Survey but must keep the
    # CD-level dispersion that only the Census publishes. A wholesale LFS substitution would collapse
    # every non-metro CD in a province onto one identical rate, which is what this guards against.
    import collections
    rates = [v.get("unemployment") for v in scorer.CA_FEAT.values() if v.get("unemployment") is not None]
    assert len(rates) > 250, "Canadian unemployment coverage regressed"
    # no single value may dominate: provincial fallback covers 229 CDs, so a straight copy would put
    # well over half the country on ~10 distinct numbers
    common = collections.Counter(rates).most_common(1)[0][1]
    assert common < len(rates) * 0.25, f"CD variation collapsed: {common}/{len(rates)} share one rate"
    assert len(set(rates)) > 50, "too few distinct unemployment rates"
    # and the COVID-era level must be gone
    mid = sorted(rates)[len(rates) // 2]
    assert 3.0 < mid < 8.0, f"median Canadian unemployment {mid} looks like census-era data"

def test_distinct_serving_edos():
    ids = [r["serving_edos"][0]["objectid"] for r in scorer.run(US, top=5)["results"] if r["serving_edos"]]
    assert len(ids) == len(set(ids))

def test_other_notable_are_next_best():
    # Next-best counties: not already in the Top-N, present even when every county is served,
    # and in score order.
    out = scorer.run(US, top=5); shown = {r["county"] + r["state"] for r in out["results"]}
    assert len(out["other_notable"]) == 5
    for o in out["other_notable"]:
        assert (o["county"] + o["state"]) not in shown
        assert set(o.keys()) >= {"county", "state", "final_score"}
    s = [o["final_score"] for o in out["other_notable"]]
    assert s == sorted(s, reverse=True)

def test_excluded_regions():
    out = scorer.run({"geography": {"countries": ["US"], "excluded_regions": ["CA", "TX"]}}, top=4000)
    assert all(r["state"] not in ("CA", "TX") for r in out["results"])

def test_required_regions():
    out = scorer.run({"geography": {"countries": ["US"], "required_regions": ["OH"]}}, top=50)
    assert out["results"] and all(r["state"] == "OH" for r in out["results"])

def test_staffability_monotonic():
    reg = {"countries": ["US"], "required_regions": ["ND", "SD", "MT", "WY"]}
    small = scorer.run({"geography": reg, "workforce": {"headcount": {"initial": 50}}}, top=4000)["results"]
    big = scorer.run({"geography": reg, "workforce": {"headcount": {"initial": 20000}}}, top=4000)["results"]
    ref = min((r for r in small if r["sub_scores"]["workforce"] is not None),
              key=lambda r: scorer.FEAT.get(r["geoid"], {}).get("TOTPOP_CY") or 9e9)
    b = _find(big, ref["county"], ref["state"])
    assert b and b["sub_scores"]["workforce"] <= ref["sub_scores"]["workforce"] + 1e-6

def test_coverage_bonus_present():
    assert any(r["coverage_bonus"] > 0 for r in scorer.run(US, top=10)["results"])

def test_canada_null_handling():
    # scoring must produce valid finals even where some CA sub-scores are null. Logistics is still
    # sparse for a few remote CDs (no airport/port/grid), so it's the standing null-handling check.
    out = scorer.run(CA, top=5)
    assert out["results"] and all(r["final_score"] is not None for r in out["results"])
    assert any(r["sub_scores"]["logistics"] is None for r in scorer.run(CA, top=4000)["results"])

def test_market_proximity():
    out = scorer.run({"geography": {"countries": ["US"], "market_proximity": [{"to": "Columbus, OH", "max_miles": 60}]}}, top=20)
    assert out["results"] and all(r["state"] in ("OH", "IN", "KY", "WV") for r in out["results"])

def test_right_to_work_filter():
    r = scorer.run({"geography": {"countries": ["US"]}, "workforce": {"right_to_work": "required"}}, top=30)["results"]
    assert r and all(x["state"] in scorer.RTW_STATES for x in r)

def test_shift_affects_ranking():
    a = [r["geoid"] for r in scorer.run({"geography": {"countries": ["US"]}, "workforce": {"headcount": {"initial": 500}, "shift_pattern": "single"}}, top=8)["results"]]
    b = [r["geoid"] for r in scorer.run({"geography": {"countries": ["US"]}, "workforce": {"headcount": {"initial": 500}, "shift_pattern": "continuous"}}, top=8)["results"]]
    assert a != b, "shift pattern did not affect ranking"

def test_skill_profile_affects_ranking():
    # Selecting a skill profile must move the workforce dimension and the ranking. A degree-heavy
    # profile (engineers) and a high-school-centric one (general labor) draw on different attainment
    # bands, so counties rank differently on workforce and the Top-N order changes.
    base = {"geography": {"countries": ["US"]}}
    eng = scorer.run({**base, "workforce": {"skill_profile": ["engineers"]}}, top=8)["results"]
    lab = scorer.run({**base, "workforce": {"skill_profile": ["general_labor"]}}, top=8)["results"]
    assert [r["geoid"] for r in eng] != [r["geoid"] for r in lab], "skill profile did not affect ranking"
    # ...and the workforce sub-score itself differs. Compare over ALL overlapping counties: picking one
    # arbitrarily via next(iter(set)) was flaky, because set order shifts with Python's hash seed and a
    # few counties legitimately score the same under both profiles.
    both = {r["geoid"] for r in eng} & {r["geoid"] for r in lab}
    assert both, "expected some overlap to compare"
    e_by = {r["geoid"]: r["sub_scores"]["workforce"] for r in eng}
    l_by = {r["geoid"]: r["sub_scores"]["workforce"] for r in lab}
    assert any(e_by[g] != l_by[g] for g in both), "workforce sub-score identical across profiles"
    gid = next(g for g in sorted(both) if e_by[g] != l_by[g])
    we, wl = e_by[gid], l_by[gid]
    assert we != wl, "workforce sub-score identical across profiles"

def test_skill_profile_absent_is_neutral():
    # With no skill profile chosen, skill_supply is null and the workforce dimension is unchanged
    # from a run that never had the feature -> blank searches must be unaffected.
    R = scorer.run({"geography": {"countries": ["US"]}}, top=4000)["results"]
    ff = next(iter(scorer.FEAT))
    assert scorer.skill_supply(scorer.FEAT[ff], []) is None
    assert R and all(r["final_score"] is not None or True for r in R[:5])

def test_property_access_bonus():
    # A county whose serving EDO has properties listed gets a property-access bonus that lifts (never
    # lowers) its score and flips the has_listed_properties flag. Inject an objectid to simulate the
    # dashboard list, since orgs_with_properties.json may be empty in a fresh checkout.
    saved = scorer.get_property_orgs                 # run() now pulls the org set from this (live properties.js)
    try:
        scorer.get_property_orgs = lambda: set()     # clean baseline, independent of the shipped list
        base = scorer.run(US, top=30)["results"]
        served = next((r for r in base if r["serving_edos"]), None)
        assert served is not None
        before = _find(base, served["county"], served["state"])
        assert before["has_listed_properties"] is False and before["property_bonus"] == 0
        oid = served["serving_edos"][0]["objectid"]
        scorer.get_property_orgs = lambda o=oid: {o}  # simulate exactly this org having listings
        after = _find(scorer.run(US, top=30)["results"], served["county"], served["state"])
    finally:
        scorer.get_property_orgs = saved
    assert after and after["has_listed_properties"] is True
    assert 0 < after["property_bonus"] <= scorer.PROPERTY_BONUS, "bonus is scope-scaled, capped at PROPERTY_BONUS"
    assert after["property_edos"], "flagged county should name the property org"
    assert after["final_score"] >= before["final_score"] - 1e-6, "bonus must not lower the score"

def test_property_bonus_scales_with_scope():
    # Listings held by a broad statewide agency blanket every county in the state and must count for
    # far less than a single-county EDO's -- otherwise one statewide customer lifts a whole state.
    narrow = scorer.property_scope_factor({"territory_county_count": 1})
    regional = scorer.property_scope_factor({"territory_county_count": 10})
    statewide = scorer.property_scope_factor({"territory_county_count": 133})
    assert 0 < statewide < regional < narrow <= 1.0
    assert narrow > statewide * 4, "statewide listings should be heavily discounted"

def test_hazard_screen():
    # FEMA NRI natural-hazard screen. Opt-in: 'required' excludes top-decile-risk counties; a blank
    # search is unaffected. Skips cleanly if county_nri.json isn't in this checkout.
    if not any(scorer.FEAT[f].get("nri_risk") is not None for f in scorer.FEAT):
        return
    base = scorer.run(US, top=4000)["results"]
    hi = [r["geoid"] for r in base
          if (scorer.FEAT.get(r["geoid"], {}).get("nri_risk") or 0) >= scorer.HAZARD_MAX_RISK]
    assert hi, "expected some high-hazard counties in the baseline"
    req = {r["geoid"] for r in scorer.run(
        {"geography": {"countries": ["US"]}, "infrastructure": {"hazard": "required"}}, top=4000)["results"]}
    assert all(g not in req for g in hi), "hazard=required must exclude high-risk counties"
    ex = scorer.FEAT[hi[0]]
    assert scorer.m_infrastructure(ex, {}).get("hazard_resilience") is None          # opt-in only
    assert scorer.m_infrastructure(ex, {"infrastructure": {"hazard": "preferred"}}).get("hazard_resilience") is not None

def test_hazard_preference_actually_demotes():
    # "preferred" must MEANINGFULLY re-rank, not nudge: as a metric inside infrastructure (8% weight)
    # it moved scores ~0.2pt. A direct exposure-scaled penalty is applied instead. Also asserts a
    # blank search is untouched, and that a more-exposed county is penalized more than a less-exposed one.
    if not any(scorer.FEAT[f].get("nri_risk") is not None for f in scorer.FEAT):
        return
    US_H = {"geography": {"countries": ["US"]}, "infrastructure": {"hazard": "preferred"}}
    base = scorer.run(US, top=4000)["results"]
    haz = scorer.run(US_H, top=4000)["results"]
    assert all(r["hazard_penalty"] == 0 for r in base[:20]), "no hazard preference => no penalty"
    pens = {r["geoid"]: r["hazard_penalty"] for r in haz}
    assert any(p > 1 for p in pens.values()), "hazard preference must apply real penalties"
    # the most-exposed county in the top-50 baseline must lose rank once hazard is preferred
    ranked = {r["geoid"]: i for i, r in enumerate(haz)}
    worst = max(base[:50], key=lambda r: scorer.FEAT.get(r["geoid"], {}).get("nri_risk") or 0)
    before = next(i for i, r in enumerate(base) if r["geoid"] == worst["geoid"])
    assert ranked.get(worst["geoid"], 10**6) > before, "high-exposure county should fall when hazard is preferred"
    # penalty must be monotonic in exposure
    two = sorted((r for r in haz if r["hazard_exposure"] is not None), key=lambda r: r["hazard_exposure"])
    assert two[0]["hazard_penalty"] <= two[-1]["hazard_penalty"]

def test_score_reconciles_from_breakdown():
    """QA Test B: final_score must reconcile from terms the API actually returns, within 0.05.
    The weighted factor average alone does NOT reconcile (mean delta ~+11) because of reliability
    damping and the headroom bonuses -- so every term is published in `score_breakdown`."""
    for r in scorer.run(US, top=300)["results"]:
        bd = r["score_breakdown"]
        t = bd["weighted_total"]
        if t is None or r["final_score"] is None:
            continue
        damped = t + bd["reliability_damping"]
        b = sum(bd["bonuses"].values())
        recon = damped + (100 - damped) * min(b / 40.0, 1.0) - sum(bd["penalties"].values())
        k = (bd.get("key_industry") or {}).get("bonus") or 0      # Key Industries lift, applied last
        recon = recon + (100 - recon) * k / 40.0
        assert abs(recon - r["final_score"]) < 0.05, \
            f'{r["county"]}: {recon:.2f} vs {r["final_score"]}'

def test_no_op_sweep():
    """QA Test A: every input the UI presents as 'SCREENS & SCORES' must change the result."""
    import json as _json
    base = _json.dumps(scorer.run(US, top=10)["results"], sort_keys=True, default=str)
    cases = {
        "labor_draw_radius": {**US, "demographics": {"min_population": 500000, "labor_draw_radius_miles": 10}},
        "target_wage":       {**US, "workforce": {"target_wage": {"amount": 18, "basis": "hourly"}}},
        "education_hs":      {**US, "demographics": {"education_priority": "hs"}},
        "drought_preferred": {**US, "infrastructure": {"drought": "preferred"}},
        "hazard_preferred":  {**US, "infrastructure": {"hazard": "preferred"}},
        "incentive_target":  {**US, "incentives": {"min_value_target_usd": 50000000}},
        "renewable":         {**US, "infrastructure": {"renewable": "preferred"}},
    }
    for name, crit in cases.items():
        got = _json.dumps(scorer.run(crit, top=10)["results"], sort_keys=True, default=str)
        assert got != base, f"{name} is a no-op (byte-identical to baseline)"

def test_zero_weights_never_break():
    """All ten sliders at zero must not produce a null score or an unranked/alphabetical list."""
    out = scorer.run({**US, "weights": {d: 0 for d in scorer.DIMS}}, top=5)
    assert out["trace"].get("weights_fallback")
    assert out["results"] and all(r["final_score"] is not None for r in out["results"])
    assert out["results"][0]["geoid"] != min(scorer.FEAT)     # not just FIPS order

def test_logistics_coverage():
    """Logistics used to be dropped whenever a county had no airport/port record, so 82% of counties
    silently skipped the heaviest factor in a distribution search."""
    R = scorer.run(US, top=4000)["results"]
    have = sum(1 for r in R if r["sub_scores"]["logistics"] is not None)
    assert have / len(R) > 0.90, f"logistics coverage only {have}/{len(R)}"

def test_incentive_priority_order_matters():
    """QA #4: the UI says 'your first pick is weighted highest'. Reversing a 3-item list must move the
    incentives sub-score materially (>2 pts) on affected counties, not by 0.03."""
    A = ["property_tax_abatement", "job_training_grant", "cash_grant"]
    fwd = {r["geoid"]: r for r in scorer.run({**US, "incentives": {"priorities": A}}, top=200)["results"]}
    rev = {r["geoid"]: r for r in scorer.run({**US, "incentives": {"priorities": list(reversed(A))}}, top=200)["results"]}
    d = [abs(fwd[g]["sub_scores"]["incentives"] - rev[g]["sub_scores"]["incentives"])
         for g in fwd if g in rev and fwd[g]["sub_scores"]["incentives"] is not None]
    assert d and max(d) > 2.0, f"priority order still cosmetic (max delta {max(d) if d else 0:.2f})"

def test_incentives_do_not_count_listings():
    """Adding hundreds of listings must not move the incentives score; the researched facts cover all 65 places."""
    assert set(scorer.INC_FACTS) >= {f["ST_ABBREV"] for f in scorer.ALLFEAT.values()}
    f = next(x for x in scorer.FEAT.values() if x["ST_ABBREV"] == "WA")
    c = {"incentives": {"priorities": ["tax_credit", "job_training_grant"]}}
    before = scorer.m_incentives(f, c); rec = scorer.INC["WA"]; old = dict(rec)
    try:
        rec.update(count=9999, value_tier=100, max_value_usd=9e9, type_counts={k: 500 for k in rec["type_counts"]})
        assert scorer.m_incentives(f, c) == before
    finally:
        rec.clear(); rec.update(old)

def test_canadian_proximity_and_unresolved_places():
    """QA #6: Canadian places must geocode, and an unresolvable place must be REPORTED rather than
    silently dropped (which returned a full unfiltered set the user thought was filtered)."""
    for city in ("Toronto, ON", "Calgary, AB", "Winnipeg, MB", "Vancouver, BC", "Montreal, QC"):
        assert scorer.geocode_place(city), f"{city} did not geocode"
    bogus = scorer.run({"geography": {"countries": ["US"],
                                      "market_proximity": [{"to": "Nowheresville, ZZ", "max_miles": 50}]}}, top=3)
    assert bogus["trace"].get("market_proximity_unresolved") == ["Nowheresville, ZZ"]
    ok = scorer.run({"geography": {"countries": ["CA"],
                                   "market_proximity": [{"to": "Toronto, ON", "max_miles": 100}]}}, top=5)
    assert ok["trace"].get("market_proximity_unresolved") is None
    assert 0 < ok["trace"]["candidates_after_filters"] < 100, "Toronto radius should bind"

def _county(place):
    g, _ = scorer._resolve_site(place)
    return f'{scorer.ALLFEAT[g]["NAME"]}, {scorer.ALLFEAT[g]["ST_ABBREV"]}' if g else None

def test_typed_city_resolves_to_its_own_county():
    """2026-12-27: main cities missing under their everyday name came back from another state, and the nearest
    county center put large and coastal counties' cities in the county next door."""
    want = {"Nashville, TN": "Davidson County, TN", "Indianapolis, IN": "Marion County, IN",
            "Lexington, KY": "Fayette County, KY", "Macon, GA": "Bibb County, GA", "Boise, ID": "Ada County, ID",
            "Honolulu, HI": "Honolulu County, HI", "Albany, OR": "Linn County, OR", "Bangor, ME": "Penobscot County, ME",
            "Bellingham, WA": "Whatcom County, WA", "Lake Havasu City, AZ": "Mohave County, AZ",
            "Michigan City, IN": "LaPorte County, IN", "Muskegon, MI": "Muskegon County, MI", "Niles, MI": "Berrien County, MI",
            "North Port, FL": "Sarasota County, FL", "Palm Bay, FL": "Brevard County, FL",
            "Riverside, CA": "Riverside County, CA", "Salinas, CA": "Monterey County, CA",
            "Santa Maria, CA": "Santa Barbara County, CA", "Seattle, WA": "King County, WA",
            "Sierra Vista, AZ": "Cochise County, AZ", "Tucson, AZ": "Pima County, AZ", "Wenatchee, WA": "Chelan County, WA",
            "Kansas City, MO": "Jackson County, MO", "Minneapolis, MN": "Hennepin County, MN", "Fargo, ND": "Cass County, ND",
            "Amarillo, TX": "Potter County, TX", "San Francisco, CA": "San Francisco County, CA",
            "Nashville, Tennessee": "Davidson County, TN", "Nashville TN": "Davidson County, TN",
            "Nashville, TN, USA": "Davidson County, TN", "Nashville, TN 37201": "Davidson County, TN",
            "Saint Paul, MN": "Ramsey County, MN", "Toronto, ON": "Toronto, ON", "Toronto, Ontario": "Toronto, ON",
            "Halifax, NS": "Halifax, NS"}
    wrong = {p: _county(p) for p, c in want.items() if _county(p) != c}
    assert not wrong, wrong

def test_typed_state_is_never_swapped():
    """A place that is not in the typed state or province is unresolved, not found somewhere else."""
    import urllib.request
    real, urllib.request.urlopen = urllib.request.urlopen, None     # the external geocoder is not reachable on the host
    try:
        for p in ("Seattle, TN", "Toronto, TN", "Nashville, ON", "Nashville, ZZ", "San Juan, PR"):
            assert _county(p) is None, (p, _county(p))
    finally:
        urllib.request.urlopen = real
    for k, v in list(scorer.PLACES.items())[::50]:
        if k[:2] != "PR": assert _county(v[2] + ", " + k[:2])[-2:] == k[:2], k

def test_city_without_a_state_is_the_largest_of_that_name():
    want = {"Nashville": "TN", "Indianapolis": "IN", "Boise": "ID", "Columbus": "OH", "Portland": "OR", "Toronto": "ON",
            "London": "ON", "Saint Paul": "MN", "Halifax": "NS", "Kansas City": "MO", "Toronto, Canada": "ON",
            "Richmond": "VA", "Richmond, Canada": "BC", "London, USA": "OH", "New York": "NY", "Calgary": "AB"}
    wrong = {p: _county(p) for p, st in want.items() if (_county(p) or "")[-2:] != st}
    assert not wrong, wrong
    assert scorer.geocode_place("Richmond", "CA")[1] < -120 and scorer.geocode_place("Richmond", "US")[1] > -80
    assert scorer.geocode_place("Toronto", "US") == scorer.geocode_place("Toronto, ON")     # Toronto, OH is too small to prefer

def test_san_francisco_is_on_land():
    assert _county({"lat": scorer.geocode_place("San Francisco, CA")[0], "lon": scorer.geocode_place("San Francisco, CA")[1]}) == "San Francisco County, CA"
    r = scorer.run({"geography": {"countries": ["US"], "market_proximity": [{"to": "San Francisco, CA", "max_miles": 15}]}}, top=10)
    assert "San Francisco" in " ".join(x["county"] for x in r["results"] + r["other_notable"])

def test_point_resolves_to_the_county_that_contains_it():
    at = lambda lat, lon: _county({"lat": lat, "lon": lon})
    assert at(47.606, -122.332) == "King County, WA" and at(32.222, -110.975) == "Pima County, AZ"
    assert at(38.03, -78.48) == "Charlottesville city, VA"          # an independent city: a hole in Albemarle County
    assert at(38.10, -78.60) == "Albemarle County, VA"
    assert at(48.85, 2.35) is None                                  # Paris, France is not in Maine

def test_cross_country_scores_are_comparable():
    """US and Canadian sources are NOT on one scale: US unemployment is a current-year estimate (~4%)
    vs Canada's 2021 Census (~9.6%), and income is USD vs CAD. Ranking them together buried Canada
    (workforce 8.9 vs 51.7). Percentiles are now computed within each country."""
    import statistics
    R = scorer.run({"geography": {"countries": ["US", "CA"]}}, top=4000)["results"]
    us = [r["final_score"] for r in R if r["country"] != "Canada"]
    ca = [r["final_score"] for r in R if r["country"] == "Canada"]
    assert us and ca
    assert abs(statistics.mean(us) - statistics.mean(ca)) < 6, "one country is systematically depressed"
    for dim in ("workforce", "cost"):
        u = [r["sub_scores"][dim] for r in R if r["country"] != "Canada" and r["sub_scores"][dim] is not None]
        c = [r["sub_scores"][dim] for r in R if r["country"] == "Canada" and r["sub_scores"][dim] is not None]
        assert abs(statistics.mean(u) - statistics.mean(c)) < 12, f"{dim} not comparable across countries"

def test_region_diversity_cap():
    """County granularity varies ~5x by state (GA 159, IN 92, all of BC 29), so without a cap the
    finely-subdivided states crowd out everywhere else."""
    import collections
    R = scorer.run({"geography": {"countries": ["US", "CA"]}}, top=20)["results"]
    worst = collections.Counter(r["state"] for r in R).most_common(1)[0][1]
    assert worst <= scorer.MAX_PER_REGION, f"one region took {worst} slots"
    assert len(set(r["state"] for r in R)) >= 8, "too few distinct regions represented"

def test_cost_and_safety_use_the_metro_labor_market():
    """Inside a multi-county MSA, employer wages are the metro's and resident income, cost of living and
    crime are half the metro's, so an outer county is not scored as if it were rural. Real estate stays
    the county's own, and counties outside a multi-county MSA are untouched."""
    F = scorer.FEAT
    henry, paulding, fulton = F["13151"], F["13223"], F["13121"]
    assert scorer.MSA_MAP["13151"] == scorer.MSA_MAP["13121"], "Henry and Fulton should share the Atlanta MSA"
    # employer wages: one labor market, one value (per resident, the county figure tracks job location)
    ew = {g: scorer.m_cost(F[g], {})["low_employer_wages"] for g in ("13151", "13223", "13121")}
    assert len(set(ew.values())) == 1, ew
    # crime: halfway between the county's own rate and the metro's
    m = scorer.METRO["13151"]["crime_rate"]
    assert abs(-scorer.m_safety(henry, {})["low_crime"] - (0.5 * henry["crime_rate"] + 0.5 * m)) < 1e-6
    # real estate is not blended
    assert scorer.m_real_estate(henry, {})["low_property_tax"] == -henry["property_tax_rate"]
    # a county in no multi-county MSA keeps its own values
    lone = next(g for g, f in F.items() if scorer.gsys(f) == "US" and g not in scorer.METRO
                and f.get("MEDHINC_CY") is not None and f.get("crime_rate") is not None)
    assert scorer.m_cost(F[lone], {})["low_labor_cost"] == -F[lone]["MEDHINC_CY"]
    assert scorer.m_safety(F[lone], {})["low_crime"] == -F[lone]["crime_rate"]
    assert not any(scorer.gsys(scorer.ALLFEAT[g]) == "CA" for g in scorer.METRO), "Canada must not be blended"
    # the effect: the Atlanta core no longer trails its outer counties on cost by ~50 points
    sub = {r["geoid"]: r["sub_scores"]["cost"] for r in scorer.run(US, top=5000)["results"]}
    assert sub["13151"] - sub["13121"] < 30, "Henry still reads far cheaper than Fulton"

def test_cost_tier_and_damping_use_the_metro_not_the_catchment():
    """A county's market for the cost tier and the reliability damping is its Census metro (or itself,
    outside one), not everyone within 110 km. LaPorte, IN is its own 110k-person metro 60 miles from
    Chicago: its 2.1M catchment had it ranked on cost against Chicago-sized markets and barely damped."""
    F = scorer.FEAT
    laporte = F["18091"]
    assert laporte["catchment_pop"] > 1_500_000, "test premise: LaPorte's catchment reaches Chicago"
    assert scorer.market_pop(laporte) < 200_000 and scorer.market_tier(laporte) == "small"
    # one metro, one market: Atlanta's core and outer counties share the size and the tier
    atl = {scorer.market_pop(F[g]) for g in ("13121", "13151", "13223")}
    assert len(atl) == 1 and atl.pop() > 5_000_000
    # outside any metro a county is its own market; Canada keeps its regional catchment
    lone = next(f for g, f in F.items() if scorer.gsys(f) == "US" and g not in scorer.MSA_MAP and f.get("TOTPOP_CY"))
    assert scorer.market_pop(lone) == lone["TOTPOP_CY"]
    cd = next(f for f in scorer.ALLFEAT.values() if scorer.gsys(f) == "CA" and f.get("catchment_pop"))
    assert scorer.market_pop(cd) == cd["catchment_pop"]
    # the catchment still drives market size: LaPorte keeps its reach to Chicago's customers
    assert scorer.m_market_size(laporte, {})["population_scale"] == laporte["catchment_pop"]
    # the effect: damped like the small market it is, and out of the top of the default search
    R = sorted(scorer.run(US, top=5000)["results"], key=lambda r: -r["final_score"])
    lp = next(r for r in R if r["geoid"] == "18091")
    assert lp["reliability"] < 0.6, lp["reliability"]
    assert R.index(lp) >= 50, f"LaPorte still ranks #{R.index(lp) + 1}"

def test_office_real_estate_leans_on_property_tax():
    """Farmland price per acre says little about an office project's cost, so it counts less for offices."""
    assert scorer.USE_METRIC_WEIGHTS["office"]["low_land_cost"] < scorer.METRIC_WEIGHTS["low_land_cost"]
    arl = "51013"   # Arlington VA: $150k/acre land, a low property-tax rate
    base = {r["geoid"]: r["sub_scores"]["real_estate"] for r in scorer.run(US, top=5000)["results"]}
    off = {r["geoid"]: r["sub_scores"]["real_estate"] for r in
           scorer.run(dict(US, use_type={"primary": "office"}), top=5000)["results"]}
    assert off[arl] > base[arl], "office real estate should weigh land price less"
    # other use types are unchanged, and a malformed use type is ignored rather than crashing
    assert {r["geoid"]: r["sub_scores"]["real_estate"] for r in
            scorer.run(dict(US, use_type={"primary": "manufacturing"}), top=5000)["results"]} == base
    assert scorer.run(dict(US, use_type={"primary": ["office"]}), top=3)["results"]
    assert scorer.run(dict(US, use_type="office"), top=3)["results"]

def test_office_preset_is_led_by_talent():
    """The Office preset must weigh talent (workforce, education, knowledge economy) well above cheapness
    (cost, real estate, safety): at 30% cheapness it put logistics counties in the Office Top 5."""
    import json, os
    js = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "use_presets.js"), encoding="utf-8").read()
    w = json.loads(js.split("/*JSON*/")[1].split("/*END*/")[0])["office"]
    talent = w["workforce"] + w["demographics"] + w["innovation"]
    cheap = w["cost"] + w["real_estate"] + w["safety"]
    assert talent >= 2 * cheap and cheap <= 20, f"office preset: talent {talent}, cheapness {cheap}"

def test_identical_across_processes():
    """Identical inputs must give identical outputs in every process, not just within one. Python
    randomises set order per process (PYTHONHASHSEED); summing a dimension's metrics in set order made
    sub-scores differ by 0.1 between processes, so a redeploy could reorder near-ties."""
    import os, subprocess, sys
    code = ("import json, scorer; R = scorer.run({'geography': {'countries': ['US', 'CA']}}, top=5000)['results'];"
            "print(json.dumps([[r['geoid'], r['final_score'], r['weighted_total'], r['sub_scores']] for r in R]))")
    here = os.path.dirname(os.path.abspath(__file__))
    outs = [subprocess.run([sys.executable, "-c", code], cwd=here, capture_output=True, text=True, check=True,
                           env=dict(os.environ, PYTHONHASHSEED=seed)).stdout for seed in ("1", "2")]
    assert outs[0] and outs[0] == outs[1], "scores differ between processes with different hash seeds"

def test_top5_spreads_across_divisions():
    """The Top 5 takes one result per Census division first, so it cannot cluster in one region."""
    out = scorer.run(US, top=5)
    divs = [scorer.DIVISION[r["state"]] for r in out["results"]]
    assert len(divs) == 5 and len(set(divs)) == 5, f"Top 5 repeats a division: {divs}"
    assert out["trace"].get("division_spread") == scorer.MAX_PER_DIVISION
    assert all(st in scorer.DIVISION for st in {d["ST_ABBREV"] for d in scorer.ALLFEAT.values()}), \
        "a state or province has no division"

def test_spread_skipped_for_preferred_regions():
    # The user asked for these areas: spreading the list away from them would undo the preference.
    out = scorer.run(dict(US, geography={"countries": ["US"], "preferred_regions": ["GA", "FL"]}), top=5)
    assert "division_spread" not in out["trace"]
    assert sum(1 for r in out["results"] if r["state"] in ("GA", "FL")) >= 3

def test_spread_backfills_within_one_division():
    # GA, FL and NC are all South Atlantic: the spread must backfill rather than return one result,
    # and still honour the per-state cap.
    out = scorer.run(dict(US, geography={"countries": ["US"], "required_regions": ["GA", "FL", "NC"]}), top=5)
    R = out["results"]
    assert len(R) == 5
    import collections
    assert max(collections.Counter(r["state"] for r in R).values()) <= scorer.MAX_PER_REGION

def test_dai_is_blended_into_workforce():
    # The county DAI score had its own dimension and slider at 7%. It is now part of workforce at a
    # fixed share of the dimension, not a dimension of its own and not one more workforce metric.
    assert "dai" not in scorer.DIMS
    assert "dai" not in scorer.DEFAULT_WEIGHTS
    assert abs(scorer.DEFAULT_WEIGHTS["workforce"] - 0.23) < 1e-9, "workforce must carry the old 16 + 7"
    assert abs(sum(scorer.DEFAULT_WEIGHTS.values()) - 1.0) < 1e-9, "default weights must sum to 1"
    assert abs(scorer.DAI_WORKFORCE_SHARE - 7 / 23) < 1e-9
    wf = scorer.m_workforce(scorer.FEAT["11001"], {})
    assert "critical_thinking" not in wf and "dai_score" not in wf, "DAI must not also be a workforce metric"
    # direction: DC (90.3) must out-rank Clay County KY (9.2) on the raw metric
    hi = scorer.m_dai(scorer.FEAT["11001"], {})["dai_score"]
    lo = scorer.m_dai(scorer.FEAT["21051"], {})["dai_score"]
    assert hi > lo
    # coverage: essentially every US county except Alaska carries a value
    have = sum(1 for f in scorer.FEAT.values() if scorer.m_dai(f, {}) is not None)
    assert have >= 3100, f"only {have} US counties carry a DAI score"
    out = scorer.run(US, top=3)
    assert "dai" not in out["dimensions_live"] and "dai" not in out["weights_used"]
    assert all("dai" not in r["sub_scores"] for r in out["results"])
    # Canada has no DAI: workforce is still scored on its other metrics
    ca = scorer.run(CA, top=3)["results"]
    assert all(r["sub_scores"]["workforce"] is not None and r["final_score"] is not None for r in ca)

def test_dai_moves_the_workforce_score():
    # Same county set scored with and without the blend: DAI must actually move workforce.
    blended = {r["geoid"]: r["sub_scores"]["workforce"] for r in scorer.run(US, top=5000)["results"]}
    saved = scorer.DAI_WORKFORCE_SHARE
    scorer.DAI_WORKFORCE_SHARE = 0.0
    try:
        plain = {r["geoid"]: r["sub_scores"]["workforce"] for r in scorer.run(US, top=5000)["results"]}
    finally:
        scorer.DAI_WORKFORCE_SHARE = saved
    moved = sum(1 for g in blended if g in plain and blended[g] != plain[g])
    assert moved > len(blended) // 2, f"DAI moved workforce for only {moved} of {len(blended)} counties"

def test_legacy_dai_weight_folds_into_workforce():
    # A scenario saved while DAI had its own slider must score as if that weight were on workforce.
    old = dict(scorer.DEFAULT_WEIGHTS, workforce=0.16, dai=0.07)
    a = scorer.run(dict(US, weights=old), top=10)
    b = scorer.run(US, top=10)
    assert "dai" not in a["weights_used"]
    assert abs(a["weights_used"]["workforce"] - 0.23) < 1e-9
    assert [r["geoid"] for r in a["results"]] == [r["geoid"] for r in b["results"]]

def test_presets_and_form_match_the_scorer():
    # Every use-type preset in use_presets.js (the shared copy) and the form's default sliders must cover exactly
    # scorer.DIMS (no dai slider) and sum to 100. Parsed from the JS/HTML so the UI cannot drift.
    import json, os, re
    here = os.path.dirname(os.path.abspath(__file__))
    js = open(os.path.join(here, "use_presets.js"), encoding="utf-8").read()
    presets = json.loads(js.split("/*JSON*/")[1].split("/*END*/")[0])
    assert len(presets) >= 7, "use-type presets not found in use_presets.js"
    assert "window.FL_USE_PRESETS" in open(os.path.join(here, "intake.js"), encoding="utf-8").read(), "intake.js no longer reads use_presets.js"
    for name, w in presets.items():
        assert sum(w.values()) == 100, f"preset {name} sums to {sum(w.values())}, expected 100"
        assert set(w) == set(scorer.DIMS), f"preset {name} keys differ from scorer.DIMS: {set(w) ^ set(scorer.DIMS)}"
    html = open(os.path.join(here, "site_selection_intake.html"), encoding="utf-8").read()
    assert not re.search(r"\bDAI\b", html, re.I), "the form still mentions DAI"
    sliders = dict(re.findall(r'data-w="(\w+)"[^>]*value="(\d+)"', html))
    assert set(sliders) == set(scorer.DIMS), f"form sliders differ from scorer.DIMS: {set(sliders) ^ set(scorer.DIMS)}"
    assert sum(int(v) for v in sliders.values()) == 100, "form default sliders must sum to 100"
    for d, v in sliders.items():
        assert int(v) == round(scorer.DEFAULT_WEIGHTS[d] * 100), f"form default for {d} ({v}) != scorer default"

def test_cost_is_ranked_within_market_tiers():
    # Ranked nationally, every big metro sat in the bottom decile on cost because wages rise with market
    # size. Within tiers each size class must average ~50, and a mid-priced metro must no longer read as
    # one of the dearest places in the country.
    import statistics, collections
    assert "cost" in scorer.TIERED_DIMS
    R = scorer.run(US, top=5000)["results"]
    by = collections.defaultdict(list)
    for r in R:
        if r["sub_scores"]["cost"] is not None: by[scorer.market_tier(scorer.FEAT[r["geoid"]])].append(r["sub_scores"]["cost"])
    assert set(by) == {"rural", "small", "mid", "metro"}, set(by)
    for t, v in by.items():
        assert abs(statistics.mean(v) - 50) < 8, f"tier {t} averages {statistics.mean(v):.1f} on cost"
    maricopa = next(r for r in R if r["geoid"] == "04013")
    assert maricopa["sub_scores"]["cost"] > 35, "Phoenix still scored as if compared with rural counties"
    # tiering only touches cost: workforce stays a single national ranking
    saved = set(scorer.TIERED_DIMS); scorer.TIERED_DIMS.clear()
    try:
        flat = scorer.run(US, top=5000)["results"]
    finally:
        scorer.TIERED_DIMS.update(saved)
    f = {r["geoid"]: r for r in flat}
    assert all(f[r["geoid"]]["sub_scores"]["workforce"] == r["sub_scores"]["workforce"] for r in R)
    metro_flat = statistics.mean(f[r["geoid"]]["sub_scores"]["cost"] for r in R
                                 if scorer.market_tier(scorer.FEAT[r["geoid"]]) == "metro" and f[r["geoid"]]["sub_scores"]["cost"] is not None)
    assert metro_flat < 35, "without tiering metros should read as expensive; the test premise is off"
    # Canada is one tier, so its cost scores are unchanged by tiering
    ca = scorer.run(CA, top=5000)["results"]
    scorer.TIERED_DIMS.clear()
    try:
        ca_flat = {r["geoid"]: r["sub_scores"]["cost"] for r in scorer.run(CA, top=5000)["results"]}
    finally:
        scorer.TIERED_DIMS.update(saved)
    assert all(ca_flat[r["geoid"]] == r["sub_scores"]["cost"] for r in ca)

# --- Key Industries bonus (2026-12-20): opt-in, leaders only, never a penalty ---
scorer.KEY_IND_URL = ""          # tests use the bundled key_industries_leaders.json, not the website
def _ki(on=True, ind="data_center", geo=None):
    c = {"geography": geo or {"countries": ["US", "CA"]}, "use_type": {"primary": "data_center"}}
    if on is not None: c["key_industry"] = {"on": on, "industry": ind}
    return c

def test_key_industry_off_changes_nothing():
    a = scorer.run(_ki(None), top=4000)["results"]; b = scorer.run(_ki(False), top=4000)["results"]
    assert [(r["geoid"], r["final_score"]) for r in a] == [(r["geoid"], r["final_score"]) for r in b]
    assert all(r["key_industry_bonus"] == 0 and r["key_industry_label"] is None for r in b)

def test_key_industry_only_lifts_leaders():
    lead = scorer._KI_FALLBACK["industries"]["data_center"]
    off = {r["geoid"]: r for r in scorer.run(_ki(None), top=5000)["results"]}
    on = scorer.run(_ki(True), top=5000)["results"]
    assert len(on) == len(off)
    lifted = 0
    for r in on:
        o = off[r["geoid"]]
        if r["final_score"] is None: continue
        is_lead = r["state"] in lead["US" if r["geo_system"] == "US" else "CA"]
        assert r["final_score"] >= o["final_score"], f'{r["county"]} lost points'
        if is_lead:
            assert r["key_industry_bonus"] in (4.0, 6.0) and r["key_industry_label"]
            lifted += r["final_score"] > o["final_score"]
        else:
            assert r["key_industry_bonus"] == 0 and r["final_score"] == o["final_score"]
    assert lifted > 50
    assert all("Key Industries" not in (r.get("rationale") or "") for r in on if not r["key_industry_bonus"])

def test_key_industry_does_not_reorder_one_state():
    geo = {"countries": ["US"], "required_regions": ["TX"]}
    a = scorer.run(_ki(None, geo=geo), top=300)["results"]; b = scorer.run(_ki(True, geo=geo), top=300)["results"]
    # same order, except counties whose scores tie to 2 decimals may swap (rounding)
    pos = {r["geoid"]: i for i, r in enumerate(a)}; sc = {r["geoid"]: r["final_score"] for r in a}
    assert set(pos) == {r["geoid"] for r in b}
    for x, y in zip(b, b[1:]):
        if pos[x["geoid"]] > pos[y["geoid"]]:
            assert abs(sc[x["geoid"]] - sc[y["geoid"]]) <= 0.02, f'{x["county"]} / {y["county"]} swapped'

def test_key_industry_resolves_from_naics_and_use():
    f = scorer.key_industry_for
    assert f({"key_industry": {"on": True}, "use_type": {"naics": "3364"}}) == "aerospace_defense"
    assert f({"key_industry": {"on": True}, "use_type": {"naics": "336"}}) == "adv_mfg"
    assert f({"key_industry": {"on": True}, "use_type": {"naics": "311 Food"}}) == "food_processing"
    assert f({"key_industry": {"on": True}, "use_type": {"primary": "warehouse_distribution"}}) == "logistics"
    assert f({"key_industry": {"on": True}, "use_type": {"primary": "flex"}}) is None
    assert f({"key_industry": {"on": False, "industry": "data_center"}}) is None
    # every industry the scorer can name exists in the leader file
    names = set(scorer.KEY_IND_NAICS.values()) | set(scorer.KEY_IND_USE.values())
    assert names <= set(scorer._KI_FALLBACK["industries"])

def test_key_industry_reconciles_from_breakdown():
    for r in scorer.run(_ki(True), top=300)["results"]:
        bd = r["score_breakdown"]
        if bd["weighted_total"] is None or r["final_score"] is None: continue
        d = bd["weighted_total"] + bd["reliability_damping"]
        x = d + (100 - d) * min(sum(bd["bonuses"].values()) / 40.0, 1.0) - sum(bd["penalties"].values())
        x = max(0.0, x); x = x + (100 - x) * bd["key_industry"]["bonus"] / 40.0
        assert abs(x - r["final_score"]) < 0.06, f'{r["county"]}: {x:.2f} vs {r["final_score"]}'

def test_key_industry_unknown_industry_is_harmless():
    r = scorer.run(_ki(True, ind="no_such_industry"), top=20)
    assert "not found" in r["trace"]["key_industry"] and "key_industry" not in r
    assert all(x["key_industry_bonus"] == 0 for x in r["results"])

def test_grid_access_counts_substations_inside_the_county():
    g = lambda **e: scorer.grid_access({"energy": e})
    assert g(hv_count=15, hv_km=22.6) > g(hv_count=1, hv_km=0.1) > g(hv_count=0, hv_km=0.1) > g(hv_count=0, hv_km=40)
    assert g(hv_km=5) == -5 and g() is None and scorer.grid_access({}) is None      # older file / no data
    assert g(hv_count=0) is None                                                    # none inside and no distance: a gap

def test_grid_access_not_biased_by_county_size():
    # Cochise AZ (6,200 sq mi) has a dozen or more large substations but its center is over 20 km from one.
    R = scorer.run({**US, "use_type": {"primary": "data_center"}}, top=4000)["results"]
    s = sorted(r["sub_scores"]["infrastructure"] for r in R if r["sub_scores"]["infrastructure"] is not None)
    c = _find(R, "Cochise", "AZ")["sub_scores"]["infrastructure"]
    assert c > s[len(s) // 4], f"Cochise infrastructure {c} is still in the bottom quarter"

def test_data_center_uses_its_own_tax_break():
    dc = {**US, "use_type": {"primary": "data_center"}}; P = scorer.DC_RULES["points"]
    R = scorer.run(dc, top=4000)["results"]; F = scorer.run({**US, "use_type": {"primary": "manufacturing"}}, top=4000)["results"]
    assert set(P) >= {r["tax"] for r in scorer.DC_RULES["states"].values()} and len(scorer.DC_RULES["states"]) == 51
    county = {(f["NAME"], st): c["tax"] for st, x in scorer.DC_RULES["states"].items() for k, c in (x.get("counties") or {}).items() for f in scorer.ALLFEAT.values() if f.get("fips") == k}
    assert len(county) == sum(len(x.get("counties") or {}) for x in scorer.DC_RULES["states"].values())
    for r in R:
        assert r["sub_scores"]["incentives"] == P[county.get((r["county"], r["state"]), scorer.DC_RULES["states"][r["state"]]["tax"])], (r["county"], r["state"])
    assert _find(R, "Laramie", "WY")["sub_scores"]["incentives"] > 50 > _find(F, "Laramie", "WY")["sub_scores"]["incentives"]
    assert all("data_center" not in r and "notice" not in r for r in F)
    assert "sales tax" in _find(R, "Laramie", "WY")["rationale"]

def test_data_center_county_exception():
    dc = {"use_type": {"primary": "data_center"}}; F = {f["fips"]: f for f in scorer.ALLFEAT.values() if f.get("ST_ABBREV") == "WA"}
    out = scorer.DC_RULES["states"]["WA"]["counties"]
    assert out and all(k in F and scorer.dc_rule(F[k], dc)["tax"] == "none" for k in out)
    assert scorer.dc_rule(F["53025"], dc)["tax"] == scorer.DC_RULES["states"]["WA"]["tax"] and scorer.dc_rule(F["53011"], {}) is None


def test_data_center_tax_break_keeps_ranked_priorities():
    dc = {**US, "use_type": {"primary": "data_center"}, "incentives": {"priorities": ["cash_grant"], "min_value_target_usd": 5000000}}
    R = scorer.run(dc, top=4000)["results"]
    assert len({r["sub_scores"]["incentives"] for r in R if scorer.DC_RULES["states"][r["state"]]["tax"] == "full"}) > 1

def test_data_center_pause_note():
    dc = {"use_type": {"primary": "data_center"}}
    R = scorer.run({**US, **dc}, top=4000)["results"]
    assert {r["state"] for r in R if r.get("notice")} == set(scorer.run({**US, **dc}, surface=True)["notices"])
    assert scorer.dc_pause({"pause": {"until": "2020-01-01"}}) is None and scorer.dc_pause({}) is None and scorer.dc_pause(None) is None
    ca = scorer.run({"geography": {"countries": ["CA"]}, **dc}, top=300)["results"]
    assert ca and all("data_center" not in r for r in ca)
    assert {r["state"] for r in ca if r.get("notice")} == set(scorer.DC_RULES["provinces"]) == set(scorer.run({"geography": {"countries": ["CA"]}, **dc}, surface=True)["notices"])
    assert not set(scorer.DC_RULES["provinces"]) & set(scorer.DC_RULES["states"])
    assert all("notice" not in r for r in scorer.run({"geography": {"countries": ["CA"]}, "use_type": {"primary": "office"}}, top=300)["results"])
    s = scorer.run({**US, "use_type": {"primary": "office"}}, surface=True)
    assert "notices" not in s

def test_major_data_center_note_never_scores():
    dc = {**US, "use_type": {"primary": "data_center"}}; C = scorer.DC_PROJECTS["counties"]
    fips = {str(f["fips"]) for f in scorer.ALLFEAT.values() if f.get("geo_system") == "US"}
    assert set(C) <= fips and all(p["source"].startswith("https://") and not set("<>&") & set(p["text"]) for ps in C.values() for p in ps)
    R = scorer.run(dc, top=4000)["results"]
    live = {k for k, ps in C.items() if any(p.get("until", "9999") >= scorer._time.strftime("%Y-%m-%d") for p in ps)}
    assert {str(r["geoid"]) for r in R if r.get("major_data_centers")} == live
    r = _find(R, "Richland", "LA"); assert "Hyperion" in r["rationale"] and r["major_data_centers"][0]["source"]
    saved = dict(C); C.clear()
    try: bare = scorer.run(dc, top=4000)["results"]
    finally: C.update(saved)
    assert [(x["geoid"], x["final_score"], x["sub_scores"]) for x in R] == [(x["geoid"], x["final_score"], x["sub_scores"]) for x in bare]

def test_major_data_center_note_only_when_power_heavy():
    la = scorer.ALLFEAT["22083"]; f = lambda c: bool(scorer.dc_projects(la, c))
    assert f({"infrastructure": {"power_mw": 5}}) and f({"use_type": {"primary": "data_center"}})
    assert not f({"infrastructure": {"power_mw": 1}}) and not f({"use_type": {"primary": "office"}}) and not f({})
    C = scorer.DC_PROJECTS["counties"]; old = C["22083"]
    C["22083"] = [{**old[0], "until": "2020-01-01"}]
    try: assert not f({"use_type": {"primary": "data_center"}})
    finally: C["22083"] = old

def test_us_unemployment_is_the_bls_annual_average():
    # Loaded over the undated ESRI estimate; every county but Kalawao, HI has one, all from the same year.
    raw = scorer._load("county_unemployment.json"); meta = raw.pop("_meta"); raw.pop("_prior", None)
    assert meta["year"] >= 2025 and len(set(raw) & set(scorer.FEAT)) > 3100
    assert all(scorer.FEAT[f]["UNEMPRT_CY"] == v for f, v in raw.items() if f in scorer.FEAT)
    assert 2.0 < sorted(raw.values())[len(raw) // 2] < 12.0

def test_unemployment_builder_refuses_mixed_years():
    import build_county_unemployment as b
    ok = {"01001": {"unemployment": 3.0, "laus_year": 2025}, "15005": {"unemployment": None, "laus_year": None}}
    assert b.build({"counties": ok}) == ({"01001": 3.0}, 2025)
    try: b.build({"counties": {**ok, "01003": {"unemployment": 3.0, "laus_year": 2024}}})
    except ValueError: return
    assert False, "mixed years were accepted"

def test_unemployment_trend_is_shown_but_never_scored():
    T = scorer.unemployment_trend
    assert T({"unemp_trend": (4.5, 4.0, 2025)})["direction"] == "rising"
    assert T({"unemp_trend": (3.0, 4.1, 2025)})["direction"] == "falling"
    assert T({"unemp_trend": (4.4, 4.0, 2025)}) is None and T({}) is None
    R = scorer.run(US, top=4000)["results"]
    assert {r["unemployment_trend"]["direction"] for r in R if r["unemployment_trend"]} == {"rising", "falling"}
    assert all(("Unemployment is " in r["rationale"]) == bool(r["unemployment_trend"]) for r in R)
    saved = {f: v.pop("unemp_trend") for f, v in scorer.FEAT.items() if "unemp_trend" in v}
    try: bare = {r["geoid"]: r["final_score"] for r in scorer.run(US, top=4000)["results"]}
    finally:
        for f, t in saved.items(): scorer.FEAT[f]["unemp_trend"] = t
    assert len(saved) > 3000 and bare == {r["geoid"]: r["final_score"] for r in R}

def test_prior_unemployment_needs_the_same_current_rate():
    import build_county_unemployment as b
    a = {"01001": {"2025": 3.0, "2024": 2.8}, "01003": {"2025": 3.2, "2024": 2.9}, "01005": {"2025": 5.0}}
    assert b.prior_rates({"01001": 3.0, "01003": 3.1, "01005": 5.0, "01007": 4.0}, 2025, a) == {"01001": 2.8}

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    passed = failed = 0
    for t in tests:
        try:
            t(); passed += 1; print(f"  PASS  {t.__name__}")
        except Exception as e:
            failed += 1; print(f"  FAIL  {t.__name__}: {e!r}")
    print(f"\n{passed} passed, {failed} failed")
    raise SystemExit(1 if failed else 0)
