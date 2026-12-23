/* use_presets.js - the starting factor weights for each use type, in hundredths. THE ONLY COPY: change them here.
   Each row must sum to 100 and cover every scorer.py dimension (test_scorer.py checks it).
   Read by: Find a Location (Projects/intake.js, as window.FL_USE_PRESETS), Describe your project on the map
   (EDO/api.php fit_presets()), EDO/tool/build_industry_fit.py, test_scorer.py, check_regional_balance.py and
   _indices/tool/ki_before_after.py. PHP and Python read the part between the two markers as JSON, so keep it plain
   JSON: double quotes, no comments, no trailing commas. After a change: bump ?v= on site_selection_intake.html,
   upload this file, and rebuild Industry Fit (its profiles start from these weights).

   Innovation: warehouse and flex barely move on it; R&D leans on it hardest, second only to workforce, because an
   R&D site still has to be staffable.
   Office is led by talent: workforce, education (demographics) and the knowledge economy (innovation) carry 48, with
   market size and livability for scale and staff attraction. Cost, real estate and safety carry 16; it was 30, which
   put affordable logistics counties (Wood OH, Platte MO) in the Office Top 5.
   R&D runs the lowest cost weight of any use type: these projects compete for scarce talent and proximity to
   research and rarely site on operating cost. They do care about land for a campus, so the points go to innovation
   and real estate. */
window.FL_USE_PRESETS = /*JSON*/{
  "manufacturing":          { "workforce": 26, "cost": 17, "real_estate": 10, "incentives": 11, "infrastructure": 8,  "logistics": 8,  "market_size": 5,  "livability": 4,  "safety": 4, "demographics": 4,  "innovation": 3 },
  "warehouse_distribution": { "workforce": 19, "cost": 14, "real_estate": 12, "incentives": 8,  "infrastructure": 6,  "logistics": 23, "market_size": 8,  "livability": 3,  "safety": 4, "demographics": 2,  "innovation": 1 },
  "data_center":            { "workforce": 14, "cost": 14, "real_estate": 10, "incentives": 11, "infrastructure": 23, "logistics": 6,  "market_size": 8,  "livability": 3,  "safety": 4, "demographics": 3,  "innovation": 4 },
  "office":                 { "workforce": 26, "cost": 8,  "real_estate": 4,  "incentives": 4,  "infrastructure": 2,  "logistics": 6,  "market_size": 14, "livability": 10, "safety": 4, "demographics": 12, "innovation": 10 },
  "r_and_d":                { "workforce": 24, "cost": 5,  "real_estate": 9,  "incentives": 8,  "infrastructure": 7,  "logistics": 3,  "market_size": 6,  "livability": 7,  "safety": 4, "demographics": 5,  "innovation": 22 },
  "flex":                   { "workforce": 23, "cost": 16, "real_estate": 13, "incentives": 10, "infrastructure": 8,  "logistics": 9,  "market_size": 6,  "livability": 5,  "safety": 5, "demographics": 3,  "innovation": 2 },
  "mixed":                  { "workforce": 23, "cost": 17, "real_estate": 13, "incentives": 9,  "infrastructure": 8,  "logistics": 8,  "market_size": 6,  "livability": 5,  "safety": 5, "demographics": 3,  "innovation": 3 }
}/*END*/;
