(function () {
  "use strict";

  // ===== Scoring API endpoint =====
  // '' (empty) = same origin: use this when the form is served BY the API
  //   (local: open http://127.0.0.1:8000 ; Render: open the onrender.com URL).
  // If you host this form on a DIFFERENT domain than the API (e.g. embed it on
  //   fastlocations.ai), set this to your full API URL, e.g.
  //   'https://fastlocations-scoring-api.onrender.com'
  const API_BASE = 'https://fastlocations-scoring-api-production.up.railway.app';

  const form = document.getElementById('intakeForm');

  // ---- Save to My Projects (/js/fl-projects.js) beside each best-match organization ----
  // Only Ai+Plus organizations (they have a dashboard id), which is what My Projects saves
  // from the map and the dashboards, so the same organization is never saved twice.
  let saveOrgs = {};
  const canSave = function () { return !!window.FLProjects && window.FLProjects.canSave(); };
  function orgSaveBtn(e) {
    if (!e || !e.objectid || !/^\d+$/.test(String(e.objectid)) || !canSave()) return '';
    saveOrgs[e.objectid] = e;
    return ' ' + window.FLProjects.saveButton('edo:plus:' + e.objectid, 'data-fl-oid="' + e.objectid + '"');
  }
  document.addEventListener('click', function (ev) {
    const b = ev.target.closest && ev.target.closest('.flp-save[data-fl-oid]');
    if (!b || !canSave()) return;
    const oid = b.getAttribute('data-fl-oid'), e = saveOrgs[oid] || {};
    const S = window.FLProjects;
    // The map layer has the address and coordinates the project map needs; fall back to
    // what the match itself carries if the lookup fails.
    b.disabled = true;
    S.lookup('plus', oid).catch(function () { return null; }).then(function (a) {
      b.disabled = false;
      const item = S.edoItem('plus', a || { OBJECTID: +oid, Organization: e.organization, Category: e.category, Embed: e.embed_url });
      S.toggle(item, b);
    });
  });
  let lastResults = null;   // the most recent /match response, for the plan and for saved scenarios
  const $ = (n) => form.querySelector('[name="' + n + '"]');
  const num = (n) => { const v = $(n).value.trim(); return v === '' ? null : Number(v); };
  const str = (n) => { const v = $(n).value.trim(); return v === '' ? null : v; };
  const range = (a, b) => ({ min: num(a), max: num(b) });
  const regions = (n) => $(n).value.split(',').map(s => s.trim().toUpperCase()).filter(Boolean);
  const checkedVals = (group) =>
    [...form.querySelectorAll('[data-group="' + group + '"] input:checked')].map(i => i.value);
  const mselSelected = (name) => [...document.querySelectorAll('.msel[data-name="' + name + '"] .msel-pop input:checked')].map(i => i.value);
  function closeAllMsel() { document.querySelectorAll('.msel-pop').forEach(function (p) { p.hidden = true; }); }
  document.addEventListener('click', function (e) { if (!e.target.closest('.msel')) closeAllMsel(); });
  function buildMsel(name, list) {
    const root = document.querySelector('.msel[data-name="' + name + '"]');
    const box = root.querySelector('.msel-box'); const pop = root.querySelector('.msel-pop');
    pop.innerHTML = list.map(function (s) { return '<label><input type="checkbox" value="' + s[0] + '">' + s[1] + '</label>'; }).join('');
    function summarize() {
      const sel = [...pop.querySelectorAll('input:checked')];
      if (!sel.length) { box.textContent = 'Select states...'; box.classList.add('placeholder'); }
      else if (sel.length <= 2) { box.textContent = sel.map(function (i) { return i.parentElement.textContent; }).join(', '); box.classList.remove('placeholder'); }
      else { box.textContent = sel.length + ' selected'; box.classList.remove('placeholder'); }
    }
    pop.addEventListener('change', summarize);
    box.onclick = function (e) { e.stopPropagation(); const willOpen = pop.hidden; closeAllMsel(); pop.hidden = !willOpen; };
    summarize();
  }

  // ---- State / Province dropdowns, filtered by the selected country ----
  const US_STATES = [["AL","Alabama"],["AK","Alaska"],["AZ","Arizona"],["AR","Arkansas"],["CA","California"],["CO","Colorado"],["CT","Connecticut"],["DE","Delaware"],["DC","District of Columbia"],["FL","Florida"],["GA","Georgia"],["HI","Hawaii"],["ID","Idaho"],["IL","Illinois"],["IN","Indiana"],["IA","Iowa"],["KS","Kansas"],["KY","Kentucky"],["LA","Louisiana"],["ME","Maine"],["MD","Maryland"],["MA","Massachusetts"],["MI","Michigan"],["MN","Minnesota"],["MS","Mississippi"],["MO","Missouri"],["MT","Montana"],["NE","Nebraska"],["NV","Nevada"],["NH","New Hampshire"],["NJ","New Jersey"],["NM","New Mexico"],["NY","New York"],["NC","North Carolina"],["ND","North Dakota"],["OH","Ohio"],["OK","Oklahoma"],["OR","Oregon"],["PA","Pennsylvania"],["RI","Rhode Island"],["SC","South Carolina"],["SD","South Dakota"],["TN","Tennessee"],["TX","Texas"],["UT","Utah"],["VT","Vermont"],["VA","Virginia"],["WA","Washington"],["WV","West Virginia"],["WI","Wisconsin"],["WY","Wyoming"]];
  const CA_PROVINCES = [["AB","Alberta"],["BC","British Columbia"],["MB","Manitoba"],["NB","New Brunswick"],["NL","Newfoundland and Labrador"],["NS","Nova Scotia"],["NT","Northwest Territories"],["NU","Nunavut"],["ON","Ontario"],["PE","Prince Edward Island"],["QC","Quebec"],["SK","Saskatchewan"],["YT","Yukon"]];
  function currentCountry() {
    const r = form.querySelector('[name="country"]:checked');
    return r ? r.value : 'US';
  }
  function populateRegions() {
    const list = currentCountry() === 'CA' ? CA_PROVINCES : US_STATES;
    ['req_regions','pref_regions','excl_regions'].forEach(function (n) { buildMsel(n, list); });
  }
  function updateUnits() {
    const u = currentCountry() === 'CA' ? 'km' : 'miles';
    document.querySelectorAll('.unit').forEach(function (el) { el.textContent = u; });
    const prox = $('prox_miles'); if (prox) prox.placeholder = u;
  }
  form.querySelectorAll('[name="country"]').forEach(function (r) { r.addEventListener('change', function () { populateRegions(); updateUnits(); }); });
  populateRegions(); updateUnits();

  // ---- Incentive priority ordering: tag chips with click order ----
  const incOrder = [];
  document.querySelectorAll('#incChips input').forEach(inp => {
    inp.addEventListener('change', () => {
      if (inp.checked) incOrder.push(inp.value);
      else { const i = incOrder.indexOf(inp.value); if (i > -1) incOrder.splice(i, 1); }
      renumberIncentives();
    });
  });
  function renumberIncentives() {
    document.querySelectorAll('#incChips input').forEach(inp => {
      const ord = inp.parentElement.querySelector('.ord');
      const pos = incOrder.indexOf(inp.value);
      ord.textContent = pos > -1 ? (pos + 1) : '';
    });
  }

  // ---- Weights: live normalize to 100% ----
  const sliders = [...document.querySelectorAll('#weights input[type=range]')];
  function weightSum() { return sliders.map(s => Number(s.value)).reduce((a, b) => a + b, 0); }
  function refreshWeights() {
    const raw = sliders.map(s => Number(s.value));
    const total = raw.reduce((a, b) => a + b, 0);
    const sum = total || 1;
    sliders.forEach((s, i) => {
      const pct = total ? Math.round((raw[i] / sum) * 100) : 0;
      s.closest('.weight-row').querySelector('.wval').textContent = pct + '%';
    });
    // Was hardcoded to '100%' -- it read "Normalized total: 100%" even with every slider at zero.
    const el = document.getElementById('wtotal');
    el.textContent = total ? '100%' : '0% — set at least one factor above zero';
    el.style.color = total ? '' : 'var(--fl-red)';
  }
  sliders.forEach(s => s.addEventListener('input', refreshWeights));
  refreshWeights();

  // ---- Use-type presets: picking a use type re-sets the weight sliders to a sensible default ----
  // The weights live in use_presets.js (loaded before this file), shared with Describe your project on the map.
  const USE_PRESETS = window.FL_USE_PRESETS || {};
  const useSel = $('use_primary');
  if (useSel) useSel.addEventListener('change', function () {
    const p = USE_PRESETS[useSel.value]; if (!p) return;
    sliders.forEach(function (s) { if (p[s.dataset.w] != null) s.value = p[s.dataset.w]; });
    refreshWeights();
  });

  // ---- Industry (NAICS): picker, industry profile, Industry Fit on the matches ----
  // The profiles and per-county scores are the EDO Portal's Industry Fit data (js/naics_picker.js).
  const optText = (sel) => { const o = {}; [...$(sel).options].forEach(function (x) { o[x.value] = x.textContent.trim(); }); return o; };
  const chipText = (group) => { const o = {}; form.querySelectorAll('[data-group="' + group + '"] input').forEach(function (i) { o[i.value] = i.parentElement.textContent.trim(); }); return o; };
  const DIM_LABEL = { workforce: 'workforce', cost: 'cost', real_estate: 'real estate', incentives: 'incentives', infrastructure: 'infrastructure',
                      logistics: 'logistics', market_size: 'market size', livability: 'livability', safety: 'safety', demographics: 'demographics', innovation: 'innovation' };
  let naicsPicker = null, naicsCode = null;
  const naicsSize = (code3) => window.FLNaics.sizeFor(code3, num('hc_initial'));
  function listText(a) { return a.length <= 1 ? a.join('') : a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1]; }
  function showNaicsProfile() {
    const box = document.getElementById('naicsProfile');
    const m = naicsCode && window.FLNaics.meta(naicsCode);
    if (!m) { box.hidden = true; return; }
    const size = naicsSize(naicsCode), sp = m.sizes[size], E = window.FLNaics.esc;
    const skills = chipText('skills'), incs = chipText('incentives'), uses = optText('use_primary'), edus = optText('education');
    const top = Object.keys(sp.weights).sort(function (a, b) { return sp.weights[b] - sp.weights[a]; }).slice(0, 4)
      .map(function (k) { return DIM_LABEL[k] + ' ' + Math.round(sp.weights[k] * 100) + '%'; });
    document.getElementById('npTitle').textContent = naicsCode + ' ' + m.title;
    document.getElementById('npBody').innerHTML =
      'FastLocations models a ' + window.FLNaics.sizeLabel(size) + ' project in this industry (about ' + sp.spec.headcount.toLocaleString() + ' jobs' +
      (num('hc_initial') ? ', the closest size to your headcount' : '') + ') as <b>' + E(uses[m.use] || m.use) + '</b>, hiring ' +
      E(listText(m.skills.map(function (k) { return (skills[k] || k).toLowerCase(); }))) + ', with an education priority of <b>' + E(edus[m.edu] || m.edu) +
      '</b>, valuing ' + E(listText(sp.incentives.map(function (k) { return (incs[k] || k).toLowerCase(); }))) +
      ', and weighted toward ' + E(listText(top)) + '. Applying the profile sets those fields; you can change any of them afterwards. ' +
      'Whether or not you apply it, each match will show its Industry Fit score for this industry.';
    document.getElementById('npMsg').textContent = '';
    box.hidden = false;
  }
  function applyNaicsProfile() {
    const m = naicsCode && window.FLNaics.meta(naicsCode);
    if (!m) return;
    const sp = m.sizes[naicsSize(naicsCode)];
    // The industry's weights replace the use-type preset, so set the use type without its change handler.
    setSelect('use_primary', m.use);
    setGroup('skills', m.skills);
    setSelect('education', m.edu);
    setIncentives(sp.incentives);
    setWeights(sp.weights);
    document.getElementById('npMsg').textContent = 'Applied: use type, skills, education, incentive priorities and factor weights.';
    form.dispatchEvent(new Event('change', { bubbles: true }));   // saves the draft
  }
  if (window.FLNaics) {
    naicsPicker = window.FLNaics.attach($('naics'), {
      onPick: function (code3) { naicsCode = code3; showNaicsProfile(); setTimeout(syncKeyIndustry, 0); }
    });
    document.getElementById('npApply').addEventListener('click', applyNaicsProfile);
    $('hc_initial').addEventListener('input', function () { if (naicsCode) showNaicsProfile(); });
  }

  // ---- Key Industries lift (2026-12-20): opt-in; scorer.py key_industry, same table as KEY_IND_NAICS ----
  const KI_NAICS = { '311': 'food_processing', '3121': 'food_processing', '321': 'wood_products', '325': 'chemicals',
    '3254': 'life_sciences', '3391': 'life_sciences', '5417': 'life_sciences', '331': 'metals_processing',
    '332': 'adv_mfg', '333': 'adv_mfg', '334': 'adv_mfg', '3344': 'semiconductors', '335': 'adv_mfg', '336': 'adv_mfg',
    '3361': 'ev_battery', '3362': 'ev_battery', '3363': 'ev_battery', '335910': 'ev_battery', '3364': 'aerospace_defense',
    '484': 'logistics', '493': 'logistics', '488': 'logistics', '518': 'data_center', '551': 'back_office',
    '561': 'back_office', '5611': 'back_office', '5614': 'back_office', '524': 'back_office', '5242': 'back_office' };
  const KI_USE = { data_center: 'data_center', warehouse_distribution: 'logistics', office: 'back_office', manufacturing: 'adv_mfg' };
  let kiManual = false;
  function keyIndustryFor() {
    const code = ((str('naics') || '').match(/^\s*(\d{2,6})/) || [])[1] || '';
    for (let n = code.length; n >= 3; n--) { if (KI_NAICS[code.slice(0, n)]) return KI_NAICS[code.slice(0, n)]; }
    return KI_USE[$('use_primary').value] || '';
  }
  function syncKeyIndustry() {
    const sel = $('ki_industry'), on = $('ki_on'), box = document.getElementById('kiOpt');
    if (!sel || !on) return;
    if (!kiManual) sel.value = keyIndustryFor();
    on.disabled = !sel.value;
    if (!sel.value) on.checked = false;
    if (box) box.classList.toggle('ki-off', !sel.value);
  }
  if ($('ki_industry')) {
    $('ki_industry').addEventListener('change', function () { kiManual = true; syncKeyIndustry(); });
    $('use_primary').addEventListener('change', syncKeyIndustry);
    $('naics').addEventListener('change', syncKeyIndustry);
    $('naics').addEventListener('input', function () { setTimeout(syncKeyIndustry, 0); });
    syncKeyIndustry();
  }

  // Adds each match's Industry Fit score for the chosen industry, at the size its headcount implies,
  // with the industry already in that county. Runs after the cards are drawn; nothing waits on it.
  async function addIndustryFit(data) {
    const F = window.FLNaics;
    if (!F) return;
    let code3, geo, names;
    try {
      await F.load();
      code3 = F.resolve(str('naics'));
      if (!code3) return;
      [geo, names] = await Promise.all([F.geo(code3), F.names()]);
    } catch (_) {
      // Say so rather than leave the matches looking as if the industry was ignored.
      const cap0 = document.querySelector('#results .cap');
      if (code3 && cap0 && lastResults === data && !document.getElementById('indfitCap'))
        cap0.insertAdjacentHTML('afterend', '<p class="cap" id="indfitCap">Industry Fit scores for NAICS ' + code3 +
          ' could not be loaded just now, so these matches show without them. Generate again in a moment.</p>');
      return;
    }
    if (lastResults !== data) return;            // a newer search has replaced these cards
    const m = F.meta(code3), size = naicsSize(code3), si = ['small', 'medium', 'large'].indexOf(size);
    const what = F.sizeLabel(size) + ' ' + F.esc(m.title.toLowerCase()) + ' project';
    const cards = document.querySelectorAll('#results .result');
    data.results.forEach(function (r, i) {
      const card = cards[i], row = geo.g[r.geoid];
      if (!card || card.querySelector('.indfit')) return;
      const s = row ? row[si] : null, ct = F.clusterText(row, { lq: false });
      const html = '<div class="indfit">' + F.pill(s) + '<div><b>Industry Fit: ' + (s == null ? 'not scored' : F.bandName(s).toLowerCase()) + '</b> for a ' + what +
        (ct ? '<br><span class="indfit-note">Industry already here: ' + ct + '</span>' : '') + '</div></div>';
      (card.querySelector('.rationale') || card.querySelector('.edo')).insertAdjacentHTML('beforebegin', html);
    });
    const byName = {};
    Object.keys(names).forEach(function (g) { byName[names[g]] = g; });
    document.querySelectorAll('#results .otherrow').forEach(function (el, i) {
      const o = (data.other_notable || [])[i], row = o && geo.g[byName[o.county + ', ' + o.state]];
      if (!row || el.querySelector('.fln-pill')) return;
      el.querySelector('.score').insertAdjacentHTML('beforebegin', F.pill(row[si]).replace('title="', 'title="Industry Fit: '));
    });
    const cap = document.querySelector('#results .cap');
    if (cap && !document.getElementById('indfitCap')) {
      cap.insertAdjacentHTML('afterend', '<p class="cap" id="indfitCap"><b>Industry Fit</b> (NAICS ' + code3 + ', ' + F.esc(m.title) + ', ' + size +
        ' project) scores each location for this industry the way the EDO Portal does, including the industry base already there. ' +
        '50 is the typical county for this project; 70+ is a strong fit, under 40 a weak one. ' +
        F.esc(F.sourceNote()) + '</p>');
    }
  }

  function normalizedWeights() {
    const raw = sliders.map(s => Number(s.value));
    const sum = raw.reduce((a, b) => a + b, 0) || 1;
    const out = {};
    sliders.forEach((s, i) => { out[s.dataset.w] = +(raw[i] / sum).toFixed(3); });
    return out;
  }

  // ---- Build the schema-compliant object ----
  function buildCriteria() {
    const prox_to = str('prox_to'), prox_miles = num('prox_miles');
    return {
      schema_version: "1.0",
      project: {
        project_id: "auto",
        project_name: str('project_name'),
        submitted_by: {
          name: str('submit_name'), firm: str('submit_firm'),
          email: str('submit_email'), phone: str('submit_phone') || ""
        },
        confidentiality: ($('submit_confidentiality') ? $('submit_confidentiality').value : 'blind'),
        timeline: { decision_by: str('decision_by'), operational_by: str('operational_by') },
        notes: str('notes') || ""
      },
      use_type: { primary: $('use_primary').value, naics: str('naics'), description: "" },
      key_industry: { on: !!($('ki_on') && $('ki_on').checked && $('ki_industry').value), industry: ($('ki_industry') && $('ki_industry').value) || null },
      facility: {
        type: $('facility_type').value,
        building_sqft: range('bldg_min', 'bldg_max'),
        site_acres: range('acre_min', 'acre_max'),
        ceiling_clear_height_ft: num('ceiling_ft'),
        expandability_required: $('expandability').checked
      },
      workforce: {
        headcount: { initial: num('hc_initial'), year_5: num('hc_year5') },
        skill_profile: checkedVals('skills'),
        shift_pattern: $('shift').value,
        right_to_work: str('right_to_work'),
        target_wage: {
          value: num('wage_value'), basis: $('wage_basis').value, relation: "at_or_below_market"
        }
      },
      infrastructure: {
        power_mw: num('power_mw'), power_reliability: $('power_reliability').value,
        natural_gas_required: $('gas').checked,
        water_gpd: num('water_gpd'), sewer_gpd: num('sewer_gpd'),
        rail: $('rail').value, broadband_min_gbps: num('broadband_gbps'),
        highway_access_max_miles: num('hwy_miles'),
        commercial_airport_max_miles: num('air_miles'),
        port_required: $('port').checked,
        renewable: str('renewable'),
        drought: str('drought'),
        hazard: str('hazard')
      },
      demographics: {
        labor_draw_radius_miles: num('draw_radius'),
        min_population: num('min_pop'), min_labor_force: num('min_lf'),
        education_priority: $('education').value
      },
      incentives: {
        priorities: incOrder.slice(),
        min_value_target_usd: num('inc_target')
      },
      geography: {
        countries: checkedVals('countries'),
        required_regions: mselSelected('req_regions'),
        preferred_regions: mselSelected('pref_regions'),
        excluded_regions: mselSelected('excl_regions'),
        market_proximity: (prox_to && prox_miles != null) ? [{ to: prox_to, max_miles: (currentCountry() === 'CA' ? prox_miles / 1.609 : prox_miles) }] : []
      },
      budget: { capex_usd: num('capex'), annual_opex_target_usd: num('opex') },
      weights: normalizedWeights()
    };
  }

  // ---- Light validation (non-blocking guidance) ----
  function validate(c) {
    const errs = [];
    if (!c.project.project_name) errs.push("Add a project name.");
    const conflict = c.geography.required_regions.filter(r => c.geography.excluded_regions.includes(r));
    if (conflict.length) errs.push("A region is in both Required and Excluded: " + conflict.join(", "));
    if (weightSum() <= 0) errs.push("Set at least one factor weight above zero before generating matches.");
    return errs;
  }

  function showJSON(c) {
    document.getElementById('jsonOut').textContent = JSON.stringify(c, null, 2);
    document.getElementById('preview').classList.add('show');
  }

  // ---- Backend hand-off (local scoring API) ----
  async function submitToBackend(criteria) {
    const res = await fetch(API_BASE + '/match?top=5', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(criteria)
    });
    if (!res.ok) throw new Error('Scoring failed (HTTP ' + res.status + ')');
    return res.json();
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const c = buildCriteria();
    const errs = validate(c);
    const box = document.getElementById('errbox');
    if (errs.length) {
      box.innerHTML = "Before generating matches:<ul>" + errs.map(x => "<li>" + x + "</li>").join('') + "</ul>";
      box.classList.add('show');
      box.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    box.classList.remove('show');
    const results = document.getElementById('results');
    results.innerHTML = '<p class="cap">Scoring locations...</p>';
    results.classList.add('show');
    results.scrollIntoView({ behavior: 'smooth', block: 'start' });
    try {
      const data = await submitToBackend(c);
      lastResults = data;
      renderResults(data);
      trackSearch(c, data);
      const panel = document.getElementById('flSubmitPanel');
      if (panel) {
        panel.style.display = '';
        const sp = $('submit_project'); if (sp) sp.value = c.project.project_name || '';
      }
    } catch (err) {
      results.innerHTML = '<h3>Could not score</h3><p class="cap" style="color:#9a2017">' +
        err.message + '. Please try again in a moment.</p>';
    }
  });

  // ---- Submit to FastLocations (optional lead capture) ----
  const flBtn = document.getElementById('flSubmitBtn');
  if (flBtn) flBtn.addEventListener('click', async function () {
    const c = buildCriteria();
    const msg = document.getElementById('flSubmitMsg');
    if (!c.project.submitted_by.email) { msg.style.color = '#9a2017'; msg.textContent = 'Please add your email so we can follow up.'; return; }
    msg.style.color = ''; msg.textContent = 'Submitting...';
    try {
      const res = await fetch(API_BASE + '/submit', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(c)
      });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      msg.style.color = '#1a7a3a';
      msg.textContent = 'Thank you - your project has been submitted to FastLocations. We will be in touch.';
      flBtn.disabled = true;
    } catch (err) {
      msg.style.color = '#9a2017'; msg.textContent = 'Could not submit: ' + err.message;
    }
  });

  // ---- Market proximity autocomplete ----
  const proxInput = form.querySelector('[name="prox_to"]');
  const placeList = document.getElementById('placeList');
  if (proxInput && placeList) {
    let proxTimer;
    proxInput.addEventListener('input', function () {
      const q = proxInput.value.trim();
      clearTimeout(proxTimer);
      if (q.length < 2) { placeList.innerHTML = ''; return; }
      proxTimer = setTimeout(async function () {
        try {
          const r = await fetch(API_BASE + '/places?q=' + encodeURIComponent(q));
          const list = await r.json();
          placeList.innerHTML = list.map(function (x) { return '<option value="' + x.replace(/"/g, '&quot;') + '"></option>'; }).join('');
        } catch (_) {}
      }, 220);
    });
  }

  // Bonuses are shares of the room left up to 100 (scorer.py: each /40, together at most 1), so the points a bonus really
  // adds are fewer than its size at high scores. Returns the points added, so the line under a match adds up.
  function bonusPoints(bd) {
    var bo = bd.bonuses || {}, keys = Object.keys(bo), sum = 0, out = {};
    keys.forEach(function (k) { sum += bo[k] || 0; });
    if (bd.weighted_total == null || !(sum > 0)) return out;
    var room = 100 - (bd.weighted_total + (bd.reliability_damping || 0));
    keys.forEach(function (k) { if (bo[k]) out[k] = room * Math.min(sum / 40, 1) * bo[k] / sum; });
    return out;
  }
  function escHtml(v) {
    return (v == null ? '' : String(v)).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  // Tell the EDO Portal which organizations' territories showed up (its monthly "Your results").
  // Only names, places and ranks are sent; nothing the user typed about the project except its use type.
  function trackSearch(c, data) {
    if (!data || !data.results || !navigator.sendBeacon) return;
    const hits = [];
    data.results.forEach(function (r, i) {
      (r.serving_edos || []).forEach(function (e) {
        if (e && e.objectid != null) hits.push({ org: String(e.objectid), place: r.county + ', ' + r.state, rank: i + 1 });
      });
    });
    if (!hits.length) return;
    const sel = $('use_primary');
    const use = sel && sel.selectedIndex >= 0 && sel.value ? sel.options[sel.selectedIndex].text : '';
    const url = /(^|\.)fastlocations\.ai$/i.test(location.hostname) ? '/EDO/api.php?action=track' : 'https://www.fastlocations.ai/EDO/api.php?action=track';
    if (/^(localhost|127\.0\.0\.1)$/.test(location.hostname)) return;
    try { navigator.sendBeacon(url, JSON.stringify({ kind: 'search', use: use, hits: hits })); } catch (e) {}
  }

  // Power facts from the Energy Availability data (scorer energy_facts): price, nearest high-voltage
  // substation, and any published spare capacity. Omitted when the county has none of them.
  function powerLine(r) {
    const e = r.energy;
    if (!e) return '';
    const bits = [];
    if (e.ind_ckwh != null) {
      const basis = e.price_basis === 'state_average' ? ' (state average)' : e.price_basis === 'all_classes' ? ' (all customers)'
                  : e.price_basis === 'city_benchmark' ? ' CAD' : '';
      bits.push('Industrial power <b>' + e.ind_ckwh.toFixed(2) + '&cent;/kWh</b>' + basis +
        (e.ind_utility ? ' from ' + escHtml(e.ind_utility) : '') +
        (e.state_avg_ind_ckwh != null && e.price_basis !== 'state_average' ? ' &middot; state avg ' + e.state_avg_ind_ckwh.toFixed(2) + '&cent;' : ''));
    }
    if (e.hv_km != null) bits.push('Nearest ' + (e.hv_kv ? Math.round(e.hv_kv) + ' kV ' : '') + 'substation <b>' + e.hv_km + ' km</b>' + (e.hv_name ? ' (' + escHtml(e.hv_name) + ')' : ''));
    (e.capacity || []).forEach(function (c) {
      bits.push((c.edo_verified ? '<span class="pwr-edo">EDO-verified</span> ' : 'Published: ') + '<b>' + c.mw + ' MW</b> available at ' + escHtml(c.name || 'a site'));
    });
    if (!bits.length) return '';
    return '<div class="pwrline"><span class="edolabel">Power:</span> ' + bits.join(' &middot; ') +
      ' <a href="https://www.fastlocations.ai/energy/energy_availability.html" target="_blank" rel="noopener">Energy data &#8599;</a></div>';
  }

  // "Load these results into the FastLocations map" (2026-12-24): the map's address with the matches in it, in rank
  // order: <area id>~<score>~<Dash IDs of the organizations named under that match>. Read by GIS/gis-app.js matchFromHash.
  // Only ids and scores go in the link, nothing typed on this form.
  function mapLink(data) {
    const parts = [];
    data.results.forEach(function (r) {
      const g = String(r.geoid || '');
      if (!/^\d{4,5}$/.test(g)) return;           // a scenario file saved before the scorer returned area ids
      const edos = r.serving_edos || [], ids = [];
      ORG_TIERS.forEach(function (t) {
        const e = edos.find(function (x) { return t.indexOf(x.category) >= 0; });
        if (e) ids.push(e.objectid);
      });
      if (!ids.length && edos[0]) ids.push(edos[0].objectid);
      parts.push((r.geo_system === 'US' ? 'us-' : 'ca-') + g + '~' + (+(+r.final_score).toFixed(2)) + '~' +
        ids.filter(function (x) { return /^\d+$/.test(String(x || '')); }).join('.'));
    });
    return parts.length ? '/#match=' + parts.join(',') : '';
  }

  // Reuses the map tab that is already open (it is named flMap, see GIS/gis-maptab.js); the map is not reloaded, so its
  // chat and layers stay. With no such tab, or one the browser will not hand over, a new tab opens.
  if (window.name === 'flMap') window.name = '';  // this form took over a map tab: it must not load the map over itself
  function openMapTab(href) {
    const url = href + '&n=' + Date.now();        // always a new address, so loading the same matches again works
    const w = window.open('', 'flMap');
    if (!w) return false;                         // blocked: the link opens a tab as usual
    let path = '';
    try { path = w.location.href === 'about:blank' ? 'new' : w.location.pathname; } catch (e) { /* on another site now */ }
    if (path === 'new') w.location.href = url;
    else if (/^\/(index\.html|GIS\/(index\.html)?)?$/i.test(path)) {
      if (w.flMap) w.location.hash = url.split('#')[1]; else w.location.href = url;
    } else {                                      // a tab keeps its name when it leaves the map: leave that page alone
      try { w.name = ''; } catch (e) { /* not ours to rename */ }
      return !!window.open(url, '_blank');
    }
    w.focus();
    return true;
  }
  document.getElementById('results').addEventListener('click', function (e) {
    const a = e.target.closest && e.target.closest('#toMapBtn');
    if (!a || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    if (openMapTab(a.getAttribute('href'))) e.preventDefault();
  });

  function renderResults(data) {
    const wrap = document.getElementById('results');
    if (!data || !data.results || !data.results.length) {
      wrap.innerHTML = '<h3>No matches</h3><p class="cap">No counties passed the filters. Loosen the required regions or lower the population / labor-force thresholds.</p>';
      return;
    }
    // Every dimension the scorer returns in sub_scores (scorer.DIMS). innovation was missing from this
    // list, so its chip never rendered even though it was scored.
    const allDims = ['workforce','cost','real_estate','incentives','infrastructure','logistics','market_size','safety','demographics','livability','innovation'];
    const dimLabel = function (d) { return d.replace(/_/g, ' '); };
    saveOrgs = {};
    // Only show dimensions that have data for at least one result, so we never imply data that isn't
    // there. (The old note here claimed infrastructure/safety/livability were missing for Canada --
    // that is stale: Canadian results now return every factor.)
    const dimOrder = allDims.filter(function (d) { return data.results.some(function (r) { return r.sub_scores[d] != null; }); });
    let html = '<h3>Your Top ' + data.results.length + ' Matches</h3>' +
      '<p class="cap">Ranked by <b>FastLocations Score</b>. ' + data.trace.candidates_after_filters + ' of ' + data.trace.candidates_start +
      ' candidates passed the filters. Scored on the factors with data for the selected region.' +
      // The scorer takes the best match per region first so the list is not clustered in one area.
      (data.trace.division_spread ? ' The list takes the strongest match from each region first, so it covers more of the map.' : '') +
      '</p>' +
      (data.key_industry ? '<p class="cap"><b>Key Industries</b> is on for <b>' + escHtml(data.key_industry.name) + '</b>: locations in the leading states and provinces ' +
        '(U.S. top 10: ' + escHtml((data.key_industry.leaders.US || []).join(', ')) + '; Canada top 5: ' + escHtml((data.key_industry.leaders.CA || []).join(', ')) +
        ') get a small lift. Other locations keep their score.</p>' : '') +
      // Warn when a proximity place couldn't be geocoded -- otherwise the user sees an unfiltered
      // result set and believes the distance constraint was applied.
      ((data.trace.market_proximity_unresolved || []).length
        ? '<div class="warnbox">&#9888; ' +
          data.trace.market_proximity_unresolved.map(function (n) { return '"' + escHtml(n) + '"'; }).join(', ') +
          ' could not be located, so the proximity limit was <b>not applied</b>. Try "City, ST" (e.g. Columbus, OH) or "City, PROV" (e.g. Toronto, ON).</div>'
        : '') +
      '<div class="recalibrate">Not seeing the right fit? Change any input above - your factor weightings, filters, or priorities - then choose <b>Generate matches</b> again to refine these results.</div>' +
      '<div id="flMap" class="flmap"></div>';
    const toMap = mapLink(data);
    if (toMap) html += '<div class="tomap no-print"><a class="btn btn-primary" id="toMapBtn" href="' + toMap + '" target="_blank" rel="noopener">Load these results into the FastLocations map &#8599;</a>' +
      '<p class="cap">Shows your matches on the full map, numbered, with their organizations highlighted. Your project details are not sent.</p></div>';
    data.results.forEach((r, i) => {
      const edo = r.serving_edos && r.serving_edos[0];
      // Rank this location's factors by strength (strongest first) and show a relative rank number
      // instead of the absolute percentile. Factors with no data go last, unranked.
      const scored = dimOrder.filter(function (d) { return r.sub_scores[d] != null; })
                             .sort(function (a, b) { return r.sub_scores[b] - r.sub_scores[a]; });
      const unscored = dimOrder.filter(function (d) { return r.sub_scores[d] == null; });
      const chips = scored.map(function (d, k) {
        return '<span class="sub" title="Relative strength on this location (1 = strongest factor)">' +
               dimLabel(d) + ' <b class="rank">#' + (k + 1) + '</b></span>';
      }).concat(unscored.map(function (d) {
        return '<span class="sub na">' + dimLabel(d) + ' –</span>';
      })).join('');
      // Best serving EDO per tier (list is pre-sorted smallest-territory first, so the first match
      // in each tier is the most specific / best for that tier).
      const edos = r.serving_edos || [];
      const LOCAL = ['Local Development Agency', 'Chamber of Commerce', 'Port/Airport Authority', 'Megasite', 'Industrial Park'];
      const REGIONAL = ['Regional Development Agency'];
      const UTILITY = ['Utility'];
      const STATE = ['State Agency'];
      const pick = function (cats) { for (var j = 0; j < edos.length; j++) { if (cats.indexOf(edos[j].category) >= 0) return edos[j]; } return null; };
      const propEdos = r.property_edos || [];   // org names whose territory has listings on the dashboard
      const edoLine = function (label, e) {
        if (!e) return '';
        var name = e.embed_url
          ? '<a href="' + e.embed_url + '" target="_blank" rel="noopener"><b>' + e.organization + '</b></a>'
          : '<b>' + e.organization + '</b>';
        var dash = e.objectid
          ? ' &middot; <a href="https://www.fastlocations.ai/dash/dashboard.html?id=' + encodeURIComponent(e.objectid) + '" target="_blank" rel="noopener">AI+Plus Dashboard &#8599;</a>'
          : '';
        var propTag = propEdos.indexOf(e.organization) >= 0
          ? ' <span class="proptag">(&#9733; Properties Available)</span>'
          : '';
        return '<div class="edoline"><span class="edolabel">' + label + ':</span> ' + name + ' <span class="cat">(' + e.category + ')</span>' + dash + propTag + orgSaveBtn(e) + '</div>';
      };
      const local = pick(LOCAL), regional = pick(REGIONAL), utility = pick(UTILITY), state = pick(STATE);
      let edoHtml;
      if (local || regional || utility || state) {
        edoHtml = edoLine('Best Local EDO match', local) + edoLine('Best Regional EDO match', regional) +
                  edoLine('Best Utility EDO match', utility) + edoLine('Best State EDO match', state);
      } else if (edos[0]) {
        edoHtml = edoLine('Best EDO match', edos[0]);
      } else {
        edoHtml = '<span class="cat">No EDO customer currently serves this county</span>';
      }
      // Score transparency: the headline number is the weighted factor average PLUS damping, bonuses
      // and penalties. Show those terms so the score reconciles from what's on screen.
      var bd = r.score_breakdown || null;
      var bdHtml = '';
      if (bd) {
        var parts = [];
        parts.push('<span class="bdterm">Weighted factors <b>' + (bd.weighted_total != null ? bd.weighted_total.toFixed(1) : '—') + '</b></span>');
        if (Math.abs(bd.reliability_damping || 0) >= 0.05)
          parts.push('<span class="bdterm" title="Small, isolated labour markets are pulled toward the national average">Market-depth adj. <b>' + (bd.reliability_damping > 0 ? '+' : '') + bd.reliability_damping.toFixed(1) + '</b></span>');
        var bo = bonusPoints(bd);   // points really added, not the raw bonus sizes
        if (bo.preferred_region) parts.push('<span class="bdterm pos">Preferred region <b>+' + bo.preferred_region.toFixed(1) + '</b></span>');
        if (bo.edo_coverage) parts.push('<span class="bdterm pos" title="A local or regional economic development organization listed on FastLocations serves this area. Organizations pay to be listed.">Local EDO coverage <b>+' + bo.edo_coverage.toFixed(1) + '</b></span>');
        if (bo.property_access) parts.push('<span class="bdterm pos" title="An organization serving this area has available properties listed on FastLocations">Property availability <b>+' + bo.property_access.toFixed(1) + '</b></span>');
        if (bo.verified_power) parts.push('<span class="bdterm pos" title="The local EDO reports enough available power, reviewed by FastLocations">EDO-verified power <b>+' + bo.verified_power.toFixed(1) + '</b></span>');
        var kl = bd.key_industry || {};
        if (kl.lift) parts.push('<span class="bdterm pos" title="FastLocations Key Industries index: ' + escHtml(r.key_industry_label || '') + '">Key Industries: ' + escHtml((r.key_industry_label || '').replace(/ for .*$/, '')) + ' <b>+' + kl.lift.toFixed(1) + '</b></span>');
        var pe = bd.penalties || {};
        if (pe.hazard) parts.push('<span class="bdterm neg">Hazard exposure <b>&minus;' + pe.hazard.toFixed(1) + '</b></span>');
        if (pe.water) parts.push('<span class="bdterm neg">Water risk <b>&minus;' + pe.water.toFixed(1) + '</b></span>');
        if (bd.factors_scored < bd.factors_total)
          parts.push('<span class="bdterm warn" title="Factors with no data for this location are omitted rather than penalised">Scored on ' + bd.factors_scored + ' of ' + bd.factors_total + ' factors</span>');
        bdHtml = '<div class="breakdown">' + parts.join('') + '</div>';
      }
      html += '<div class="result">' +
        '<div class="rhead"><span class="rank">' + (i + 1) + '</span>' +
        '<span class="place">' + r.county + ', ' + r.state + (r.msa ? ' <span class="msa">(' + r.msa + (r.country === 'Canada' ? ' CMA' : ' MSA') + ')</span>' : '') + '</span>' +
        '<span class="score"><span class="flscore-cap">FastLocations Score</span><span class="flscore-val">' + r.final_score + '</span></span></div>' +
        '<div class="subs">' + chips + '</div>' + bdHtml + powerLine(r) +
        (r.notice && r.notice.text ? '<p class="rulenote"><b>Check first:</b> ' + escHtml(r.notice.text) + (/^https:\/\//.test(r.notice.source || '') ? ' <a href="' + escHtml(r.notice.source) + '" target="_blank" rel="noopener">Source</a>' : '') + '</p>' : '') +
        (r.rationale ? '<p class="rationale">' + r.rationale + '</p>' : '') +
        '<div class="edo">' + edoHtml + '</div></div>';
    });
    // Other notable matches: the next-best counties (scorer.py, 2026-12-17). Hidden on 2026-12-17 at
    // the owner's request; the scorer still returns them, so set SHOW_OTHER_NOTABLE to true to bring
    // the section back with no other change.
    var SHOW_OTHER_NOTABLE = false;
    var other = SHOW_OTHER_NOTABLE ? (data.other_notable || []) : [];
    if (other.length) {
      html += '<div class="othersec"><h3>Other Notable Matches</h3>' +
        '<p class="cap">More high-scoring locations for this project. Some score above the matches shown, which are chosen to cover different organizations and regions.</p>';
      other.forEach(function (o) {
        html += '<div class="otherrow"><span class="place">' + o.county + ', ' + o.state + (o.msa ? ' <span class="msa">(' + o.msa + (o.country === 'Canada' ? ' CMA' : ' MSA') + ')</span>' : '') + '</span>' +
          '<span class="score"><span class="flscore-cap">FastLocations Score</span>' +
          '<span class="flscore-val">' + o.final_score + '</span></span></div>';
      });
      html += '</div>';
    }
    wrap.innerHTML = html;
    initResultsMap(data.results);
    addIndustryFit(data);
  }

  function initResultsMap(results) {
    const el = document.getElementById('flMap');
    if (!el) return;
    const plottable = (results || []).filter(function (r) { return r.lat != null && r.lon != null; });
    if (typeof L === 'undefined' || !plottable.length) {
      // Nothing to plot (Leaflet missing, or Canadian Census Divisions which have no centroids).
      el.style.display = 'none';
      if (results && results.length) {
        const note = document.createElement('p');
        note.className = 'cap';
        note.style.margin = '0 0 14px';
        note.textContent = 'Map view is available for U.S. county results only; Canadian Census Divisions are not yet geocoded.';
        el.parentNode.insertBefore(note, el);
      }
      return;
    }
    el.style.display = '';
    if (el._map) { try { el._map.remove(); } catch (e) {} }
    const map = L.map(el, { scrollWheelZoom: false });
    el._map = map;
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
      { maxZoom: 18, attribution: '&copy; OpenStreetMap contributors' }).addTo(map);
    const markers = [];
    results.forEach(function (r, i) {
      if (r.lat == null || r.lon == null) return;
      const edo = r.serving_edos && r.serving_edos[0];
      const dash = (edo && edo.objectid)
        ? 'https://www.fastlocations.ai/dash/dashboard.html?id=' + encodeURIComponent(edo.objectid) : null;
      let pop = '<div style="font-size:13px;line-height:1.5">' +
        '<b>' + (i + 1) + '. ' + r.county + ', ' + r.state + '</b><br>' +
        'FastLocations Score: <b style="color:#d32323">' + r.final_score + '</b>';
      if (edo) pop += '<br>' + edo.organization;
      if (dash) pop += '<br><a href="' + dash + '" target="_blank" rel="noopener">AI+Plus Dashboard &#8599;</a>';
      pop += '</div>';
      const icon = L.divIcon({ className: 'flpin', html: '<span>' + (i + 1) + '</span>', iconSize: [28, 28], iconAnchor: [14, 14] });
      markers.push(L.marker([r.lat, r.lon], { icon: icon }).addTo(map).bindPopup(pop));
    });
    if (markers.length) {
      const grp = L.featureGroup(markers);
      map.fitBounds(grp.getBounds().pad(0.35));
      if (markers.length === 1) map.setZoom(8);
    } else {
      map.setView([39.5, -98.35], 4);
    }
    setTimeout(function () { map.invalidateSize(); }, 250);
  }

  // ---- Print / Save as PDF ----
  document.getElementById('printBtn').addEventListener('click', function () { window.print(); });

  // ---- Strategic plan (Word) ----
  // One generator for both tools, in /js/strategicPlan.js. Here it gets the
  // criteria as edited on the form, the last matches if any were generated,
  // and the Stay or Grow seed if the reader arrived from that report (or
  // opened a scenario file that carried one).
  const planMsg = document.getElementById('planMsg');
  const planMsgDefault = planMsg ? planMsg.textContent : '';
  // The scenario picker can be opened from the hero or from the row under the
  // matches, so what it has to say goes to both ends of the page. The hero
  // copy starts empty and clears again on reset: the standing explanation
  // belongs under the buttons it explains, not in the hero.
  const heroMsg = document.getElementById('scenarioMsgTop');
  function say(t, bad) {
    if (heroMsg) {
      heroMsg.textContent = t || '';
      heroMsg.classList.toggle('is-bad', !!bad);
    }
    if (!planMsg) return;
    planMsg.textContent = t || planMsgDefault;
    planMsg.style.color = bad ? '#9a2017' : '';
  }
  const planBtn = document.getElementById('wordBtn');
  if (planBtn) planBtn.addEventListener('click', async function () {
    if (!window.FLStrategicPlan) { say('The plan builder did not load. Refresh the page and try again.', true); return; }
    planBtn.disabled = true; say('Building the Word document\u2026');
    try {
      const name = await FLStrategicPlan.download({ seed: window.__flProjectSeed || null, criteria: buildCriteria(), results: lastResults });
      say('Saved as ' + name + ' \u2014 look in your downloads folder. It is a draft: text in [brackets] is for you to complete.' +
        (lastResults ? '' : ' The candidate locations in it were scored from the form as it stands; generate matches here to refine them.'));
    } catch (err) {
      say('Could not build the document: ' + ((err && err.message) || 'unknown error'), true);
    }
    planBtn.disabled = false;
  });

  // ---- Apply a ProjectCriteria object to the form ----
  // The inverse of buildCriteria(). Used by scenario files, the unsaved-draft
  // restore, and the Stay or Grow prefill (which passes partial:true so the
  // untouched fields keep their defaults and the use-type preset still runs).
  function setText(name, v) {
    const el = $(name);
    if (!el || v == null || v === '') return false;
    el.value = String(v);
    return true;
  }
  function setSelect(name, v) {
    const el = $(name);
    if (!el || v == null) return false;
    const ok = [...el.options].some(function (o) { return o.value === v; });
    if (!ok) return false;
    el.value = v;
    return true;
  }
  function setCheck(name, v) {
    const el = $(name);
    if (!el || typeof v !== 'boolean') return false;
    el.checked = v;
    return true;
  }
  function setRadio(name, v) {
    const r = form.querySelector('[name="' + name + '"][value="' + v + '"]');
    if (!r) return false;
    const changed = !r.checked;
    r.checked = true;
    return changed;
  }
  function setGroup(group, values) {
    if (!Array.isArray(values)) return false;
    let hit = false;
    form.querySelectorAll('[data-group="' + group + '"] input').forEach(function (i) {
      i.checked = values.indexOf(i.value) >= 0;
      if (i.checked) hit = true;
    });
    return hit;
  }
  function setMsel(name, values) {
    const pop = document.querySelector('.msel[data-name="' + name + '"] .msel-pop');
    if (!pop) return;
    const want = Array.isArray(values) ? values : [];
    pop.querySelectorAll('input').forEach(function (i) { i.checked = want.indexOf(i.value) >= 0; });
    pop.dispatchEvent(new Event('change'));
  }
  function setIncentives(order) {
    incOrder.length = 0;
    const chips = [...document.querySelectorAll('#incChips input')];
    chips.forEach(function (i) { i.checked = false; });
    (Array.isArray(order) ? order : []).forEach(function (v) {
      const inp = chips.filter(function (i) { return i.value === v; })[0];
      if (inp) { inp.checked = true; incOrder.push(v); }
    });
    renumberIncentives();
  }
  function setWeights(w) {
    if (!w || typeof w !== 'object') return;
    // Scenarios saved before the dai slider was folded into workforce carry it separately.
    if (typeof w.dai === 'number' && typeof w.workforce === 'number') {
      w = Object.assign({}, w, { workforce: w.workforce + w.dai });
    }
    let any = false;
    sliders.forEach(function (s) {
      const v = w[s.dataset.w];
      if (typeof v === 'number' && isFinite(v)) { s.value = Math.round(v <= 1 ? v * 100 : v); any = true; }
    });
    if (any) refreshWeights();
  }
  function resetForm() {
    form.reset();
    populateRegions(); updateUnits();
    incOrder.length = 0; renumberIncentives();
    refreshWeights();
    if (naicsPicker) naicsPicker.refresh();
    kiManual = false; syncKeyIndustry();
  }

  function applyCriteria(c, opts) {
    opts = opts || {}; c = c || {};
    const p = c.project || {}, sb = p.submitted_by || {}, tl = p.timeline || {};
    const u = c.use_type || {}, f = c.facility || {}, w = c.workforce || {}, hc = w.headcount || {}, tw = w.target_wage || {};
    const inf = c.infrastructure || {}, dem = c.demographics || {}, inc = c.incentives || {}, geo = c.geography || {}, bud = c.budget || {};
    if (!opts.partial) resetForm();

    // Country first: changing it rebuilds the region lists the next lines fill.
    if (Array.isArray(geo.countries) && geo.countries.length === 1 && setRadio('country', geo.countries[0])) { populateRegions(); updateUnits(); }

    setText('project_name', p.project_name);
    setText('submit_name', sb.name); setText('submit_firm', sb.firm); setText('submit_email', sb.email); setText('submit_phone', sb.phone);
    setSelect('submit_confidentiality', p.confidentiality);
    setText('decision_by', tl.decision_by); setText('operational_by', tl.operational_by);
    setText('notes', p.notes);

    // A partial prefill lets the use-type change handler set the weight preset;
    // a full scenario carries its own weights, applied below, so no preset.
    if (setSelect('use_primary', u.primary) && useSel && opts.partial) useSel.dispatchEvent(new Event('change'));
    setText('naics', u.naics);
    if (naicsPicker) naicsPicker.refresh();
    const ki = c.key_industry || {};
    kiManual = !!(ki.industry && setSelect('ki_industry', ki.industry));
    syncKeyIndustry();
    if ($('ki_on') && !$('ki_on').disabled) $('ki_on').checked = !!ki.on;

    setSelect('facility_type', f.type);
    if (f.building_sqft) { setText('bldg_min', f.building_sqft.min); setText('bldg_max', f.building_sqft.max); }
    if (f.site_acres) { setText('acre_min', f.site_acres.min); setText('acre_max', f.site_acres.max); }
    setText('ceiling_ft', f.ceiling_clear_height_ft);
    setCheck('expandability', f.expandability_required);

    setText('hc_initial', hc.initial); setText('hc_year5', hc.year_5);
    setGroup('skills', w.skill_profile);
    setSelect('shift', w.shift_pattern);
    setSelect('right_to_work', w.right_to_work);
    setText('wage_value', tw.value); setSelect('wage_basis', tw.basis);

    setText('power_mw', inf.power_mw); setSelect('power_reliability', inf.power_reliability);
    setCheck('gas', inf.natural_gas_required);
    setText('water_gpd', inf.water_gpd); setText('sewer_gpd', inf.sewer_gpd);
    setSelect('rail', inf.rail); setText('broadband_gbps', inf.broadband_min_gbps);
    setText('hwy_miles', inf.highway_access_max_miles); setText('air_miles', inf.commercial_airport_max_miles);
    setCheck('port', inf.port_required);
    setSelect('renewable', inf.renewable); setSelect('drought', inf.drought); setSelect('hazard', inf.hazard);

    setText('draw_radius', dem.labor_draw_radius_miles); setText('min_pop', dem.min_population); setText('min_lf', dem.min_labor_force);
    setSelect('education', dem.education_priority);

    if (Array.isArray(inc.priorities)) setIncentives(inc.priorities);
    setText('inc_target', inc.min_value_target_usd);

    if (!opts.partial || geo.required_regions) setMsel('req_regions', geo.required_regions);
    if (!opts.partial || geo.preferred_regions) setMsel('pref_regions', geo.preferred_regions);
    if (!opts.partial || geo.excluded_regions) setMsel('excl_regions', geo.excluded_regions);
    const mp = Array.isArray(geo.market_proximity) && geo.market_proximity[0];
    if (mp && mp.to) {
      setText('prox_to', mp.to);
      if (typeof mp.max_miles === 'number') setText('prox_miles', currentCountry() === 'CA' ? Math.round(mp.max_miles * 1.609) : mp.max_miles);
    }

    setText('capex', bud.capex_usd); setText('opex', bud.annual_opex_target_usd);
    setWeights(c.weights);
  }

  // ---- Scenarios: save to / open from a file ----
  // A scenario is the criteria plus the matches they produced, so a saved file
  // reopens with its results on screen and the reader can change one input,
  // generate again, and compare. The Stay or Grow seed travels too, so the
  // strategic plan built from a reopened scenario still has the report in it.
  const SCENARIO_FORMAT = 'fastlocations-project-scenario';
  function scenarioFilename(c) {
    return ((c.project.project_name || 'project').replace(/[^a-z0-9]+/gi, '_').replace(/^_+|_+$/g, '').toLowerCase() || 'project') +
      '_scenario_' + new Date().toISOString().slice(0, 10) + '.json';
  }
  function saveScenario() {
    const c = buildCriteria();
    const doc = {
      format: SCENARIO_FORMAT, version: 1, savedAt: new Date().toISOString(),
      project: c.project.project_name || null,
      criteria: c,
      results: lastResults,
      seed: window.__flProjectSeed || null
    };
    try {
      const blob = new Blob([JSON.stringify(doc, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob); a.download = scenarioFilename(c);
      document.body.appendChild(a); a.click(); document.body.removeChild(a);
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 1500);
      say('Saved as ' + a.download + ' \u2014 look in your downloads folder.' + (lastResults ? ' The matches on screen are in the file.' : ''));
    } catch (err) {
      say('This browser would not let the page write a file.', true);
    }
  }
  function openScenario(file) {
    const reader = new FileReader();
    reader.onerror = function () { say('Your browser could not open that file. If it is in OneDrive or another synced folder, wait a moment for it to finish syncing and try again, or copy it to your Downloads folder and open it from there. Nothing on screen has changed.', true); };
    reader.onload = function () {
      let doc;
      try { doc = JSON.parse(String(reader.result)); } catch (_) { say('That file is not a saved scenario. Nothing on screen has changed.', true); return; }
      if (!doc || doc.format !== SCENARIO_FORMAT || !doc.criteria || typeof doc.criteria !== 'object') {
        say('That is not a FastLocations scenario file. Nothing on screen has changed.', true); return;
      }
      try {
        applyCriteria(doc.criteria);
      } catch (err) {
        say('The scenario could not be applied: ' + ((err && err.message) || 'unknown error'), true); return;
      }
      window.__flProjectSeed = (doc.seed && doc.seed.source === 'stay_or_grow') ? doc.seed : null;
      const results = document.getElementById('results');
      if (doc.results && Array.isArray(doc.results.results)) {
        lastResults = doc.results;
        renderResults(doc.results);
        results.classList.add('show');
      } else {
        lastResults = null;
        results.classList.remove('show'); results.innerHTML = '';
      }
      document.getElementById('errbox').classList.remove('show');
      saveDraft();
      say('Opened ' + (doc.project || 'scenario') + (doc.savedAt ? ', saved ' + new Date(doc.savedAt).toLocaleString() : '') +
        '. Change any input and choose Generate matches to compare.');
      results.scrollIntoView({ behavior: 'smooth', block: 'start' });
    };
    reader.readAsText(file);
  }
  const saveBtn = document.getElementById('saveScenarioBtn');
  const fileInput = document.getElementById('scenarioFile');
  if (saveBtn) saveBtn.addEventListener('click', saveScenario);
  if (fileInput) {
    // Two buttons, one picker: the hero copy for anyone arriving with a file,
    // the one under the matches for anyone finishing a run. Clearing the value
    // first lets the same file be picked twice in a row — otherwise the second
    // pick fires no change event at all.
    function pickScenario() { say(''); fileInput.value = ''; fileInput.click(); }
    ['openScenarioBtn', 'openScenarioTop'].forEach(function (id) {
      const b = document.getElementById(id);
      if (b) b.addEventListener('click', pickScenario);
    });
    fileInput.addEventListener('change', function () { if (fileInput.files && fileInput.files[0]) openScenario(fileInput.files[0]); });
  }

  // ---- Unsaved draft ----
  // Kept in this browser so a closed tab does not cost the reader the form.
  // The Stay or Grow seed, when present, takes precedence over a draft.
  const DRAFT_KEY = 'fl_project_draft_v1';
  let draftTimer = null;
  function saveDraft() {
    try {
      const c = buildCriteria();
      localStorage.setItem(DRAFT_KEY, JSON.stringify({ savedAt: new Date().toISOString(), criteria: c }));
    } catch (_) {}
  }
  document.addEventListener('input', function () { clearTimeout(draftTimer); draftTimer = setTimeout(saveDraft, 700); });
  document.addEventListener('change', function () { clearTimeout(draftTimer); draftTimer = setTimeout(saveDraft, 700); });
  function dropDraft() { try { localStorage.removeItem(DRAFT_KEY); } catch (_) {} }
  function restoreDraft() {
    let doc = null;
    try { doc = JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null'); } catch (_) { return false; }
    if (!doc || !doc.criteria) return false;
    const c = doc.criteria;
    // Only a draft with something in it is worth announcing.
    const touched = (c.project && c.project.project_name) || (c.use_type && c.use_type.primary) ||
      (c.workforce && c.workforce.headcount && c.workforce.headcount.initial != null) ||
      (c.geography && ((c.geography.preferred_regions || []).length || (c.geography.required_regions || []).length));
    if (!touched) return false;
    try { applyCriteria(c); } catch (_) { dropDraft(); return false; }
    const box = document.createElement('div');
    box.className = 'seedbox'; box.id = 'draftbox';
    box.innerHTML = '<div class="seed-head"><div><b>Unsaved draft restored</b>' +
      (doc.savedAt ? ' from ' + escHtml(new Date(doc.savedAt).toLocaleString()) : '') +
      '. Your answers were kept in this browser. Save a scenario to keep them as a file.</div>' +
      '<button type="button" class="seed-clear" id="draftClear">Start over</button></div>';
    form.insertBefore(box, form.firstElementChild);
    box.classList.add('show');
    document.getElementById('draftClear').addEventListener('click', function () { dropDraft(); location.replace(location.pathname); });
    return true;
  }

  // ---- Prefill from Stay or Grow ----
  // /StayOrGrow/intake.html writes a partial ProjectCriteria (plus a list of
  // which fields it filled and why) to localStorage, then opens this page.
  // Everything it touches is listed in a banner at the top of the form so the
  // reader knows what to check. Nothing here submits anything — Generate
  // matches is still the reader's own click.
  const SEED_KEY = 'fl_project_seed_v1';
  const SEED_SESSION_KEY = 'fl_project_seed_active';
  const SEED_MAX_AGE_MS = 7 * 24 * 3600 * 1000;

  function takeSeed() {
    // The localStorage copy is consumed on first read and parked in
    // sessionStorage, so a refresh of this tab re-applies it but a later,
    // unrelated visit to the form does not open prefilled with stale figures.
    let raw = null;
    try {
      raw = localStorage.getItem(SEED_KEY);
      if (raw) { localStorage.removeItem(SEED_KEY); sessionStorage.setItem(SEED_SESSION_KEY, raw); }
      else raw = sessionStorage.getItem(SEED_SESSION_KEY);
    } catch (_) { return null; }
    if (!raw) return null;
    let seed;
    try { seed = JSON.parse(raw); } catch (_) { return null; }
    if (!seed || seed.version !== 1 || seed.source !== 'stay_or_grow' || !seed.criteria) return null;
    const age = Date.now() - Date.parse(seed.createdAt || 0);
    if (!(age >= 0 && age < SEED_MAX_AGE_MS)) return null;
    return seed;
  }

  function dropSeed() {
    try { localStorage.removeItem(SEED_KEY); sessionStorage.removeItem(SEED_SESSION_KEY); } catch (_) {}
  }

  function applySeed(seed) {
    applyCriteria(seed.criteria, { partial: true });
    const nudges = seed.weightNudges || {};
    let nudged = false;
    sliders.forEach(function (s) {
      const d = nudges[s.dataset.w];
      if (typeof d === 'number' && d) { s.value = Math.max(0, Math.min(Number(s.max) || 100, Number(s.value) + d)); nudged = true; }
    });
    if (nudged) refreshWeights();
  }

  function showSeedBanner(seed) {
    const rep = seed.report || {};
    const box = document.createElement('div');
    box.className = 'seedbox';
    box.id = 'seedbox';
    const when = rep.reportDate ? ' run on ' + escHtml(rep.reportDate) : '';
    const verdict = rep.verdictLabel ? ' Its verdict was <b>' + escHtml(rep.verdictLabel) + '</b>' +
      (rep.endStateLabel ? ', with <b>' + escHtml(rep.endStateLabel.toLowerCase()) + '</b> as the long-term fix' : '') + '.' : '';
    const chips = (seed.seeded || []).map(function (s) {
      return '<span title="' + escHtml((s.value != null ? s.value + ' \u2014 ' : '') + (s.basis || '')) + '">' + escHtml(s.label) + '</span>';
    }).join('');
    box.innerHTML =
      '<div class="seed-head"><div><b>Prefilled from your Stay or Grow report</b>' + when + '.' + verdict +
      ' The fields below were filled from that report and are yours to change; everything about <b>where</b> is still blank, because that is the question this page asks.</div>' +
      '<button type="button" class="seed-clear" id="seedClear">Start blank instead</button></div>' +
      (chips ? '<div class="seed-fields">Filled: ' + chips + '</div>' : '');
    form.insertBefore(box, form.firstElementChild);
    box.classList.add('show');
    document.getElementById('seedClear').addEventListener('click', function () {
      dropSeed(); dropDraft();
      location.replace(location.pathname);
    });
  }

  // ---- My Projects (/js/fl-projects.js) ----
  // "Save to My Projects" turns these answers into a project's requirements (FLProjects.saveIntake),
  // and My Projects' "Open in Find a Location" comes back here as ?myproject=<id>: the form is filled
  // from the intake saved on that project, with any requirement changed in My Projects laid over it.
  const projBtn = document.getElementById('saveProjectBtn');
  // The organization saved for each match: the first Ai+Plus one (it has a dashboard id) in the order the
  // match shows them (local, regional, utility, state, then any other), the same one its Save button saves.
  const ORG_TIERS = [['Local Development Agency', 'Chamber of Commerce', 'Port/Airport Authority', 'Megasite', 'Industrial Park'],
    ['Regional Development Agency'], ['Utility'], ['State Agency']];
  function matchOrg(r) {
    const edos = (r.serving_edos || []).filter(function (e) { return e && /^\d+$/.test(String(e.objectid || '')); });
    for (let t = 0; t < ORG_TIERS.length; t++) {
      for (let j = 0; j < edos.length; j++) if (ORG_TIERS[t].indexOf(edos[j].category) >= 0) return edos[j];
    }
    return edos[0] || null;
  }
  // One project item per match, with the map layer's address and coordinates where the lookup answers in time.
  function matchItems() {
    const S = window.FLProjects, list = (lastResults && lastResults.results) || [], seen = {};
    const picks = [];
    list.forEach(function (r, i) {
      const e = matchOrg(r);
      if (e && !seen[e.objectid]) { seen[e.objectid] = true; picks.push({ r: r, e: e, rank: i + 1 }); }
    });
    const timeout = new Promise(function (res) { setTimeout(res, 5000, null); });
    return Promise.all(picks.map(function (x) {
      const look = S.lookup('plus', x.e.objectid).catch(function () { return null; });
      return Promise.race([look, timeout]).then(function (a) {
        const item = S.edoItem('plus', a || { OBJECTID: +x.e.objectid, Organization: x.e.organization, Category: x.e.category, Embed: x.e.embed_url });
        if (!a) { item.locName = S.place(x.r.county, x.r.state); item.lat = +x.r.lat; item.lng = +x.r.lon; }
        item.figs = [['Find a Location match', '#' + x.rank], ['FastLocations Score', String(x.r.final_score)]];
        item.note = 'Find a Location match #' + x.rank + ': ' + x.r.county + ', ' + x.r.state + ', FastLocations Score ' + x.r.final_score + '.';
        return item;
      });
    }));
  }
  if (projBtn && canSave()) {
    projBtn.hidden = false;
    projBtn.addEventListener('click', function () {
      const label = projBtn.textContent;
      projBtn.disabled = true; projBtn.textContent = 'Getting the matches…';
      matchItems().catch(function () { return []; }).then(function (items) {
        projBtn.disabled = false; projBtn.textContent = label;
        window.FLProjects.saveIntake({ src: 'find', criteria: buildCriteria(), seed: window.__flProjectSeed || null, items: items }, projBtn, function (p, res) {
          const a = (res && res.added) || 0;
          say('Saved to My Projects as “' + p.name + '”. Its requirements now match this form' +
            (items.length ? (a ? ' and ' + a + ' matched organization' + (a === 1 ? ' was' : 's were') + ' added' : '; the matched organizations were already in it') : '; generate matches first to save the matched organizations too') +
            '. Open the project to compare them.');
          // The per-match Save buttons now read Saved.
          document.querySelectorAll('.flp-save[data-fl-oid]').forEach(function (b) {
            if (window.FLProjects.isSaved(b.getAttribute('data-flp-key'))) { b.classList.add('is-saved'); const sp = b.querySelector('span'); if (sp) sp.textContent = 'Saved'; }
          });
        });
      });
    });
  }
  function overlayReq(c, r) {
    if (!r) return c;
    const km = (c.geography && Array.isArray(c.geography.countries) && c.geography.countries.length === 1 && c.geography.countries[0] === 'CA');
    const dist = function (v) { return km ? Math.round(v * 1.609) : v; };
    c.project = c.project || {}; c.project.timeline = c.project.timeline || {};
    c.use_type = c.use_type || {}; c.facility = c.facility || {}; c.infrastructure = c.infrastructure || {};
    c.workforce = c.workforce || {}; c.workforce.headcount = c.workforce.headcount || {};
    if (r.naics) c.use_type.naics = r.naics;
    if (r.jobs) c.workforce.headcount.initial = r.jobs;
    if (r.jobs5) c.workforce.headcount.year_5 = r.jobs5;
    if (r.wage) c.workforce.target_wage = Object.assign({}, c.workforce.target_wage, { value: r.wage, basis: r.wageBasis === 'year' ? 'annual' : 'hourly' });
    if (r.acres) c.facility.site_acres = Object.assign({}, c.facility.site_acres, { min: r.acres });
    if (r.sqft) c.facility.building_sqft = Object.assign({}, c.facility.building_sqft, { min: r.sqft });
    if (r.bldg) c.facility.type = { existing: 'existing_building', build: 'build_to_suit', greenfield: 'greenfield', any: 'any' }[r.bldg];
    if (r.mw) c.infrastructure.power_mw = r.mw;
    if (r.reliability) c.infrastructure.power_reliability = r.reliability;
    if (r.rail) c.infrastructure.rail = r.rail;
    if (r.gas) c.infrastructure.natural_gas_required = true;
    if (r.water) c.infrastructure.water_gpd = r.water;
    if (r.air) c.infrastructure.commercial_airport_max_miles = dist(r.air);
    if (r.hwy) c.infrastructure.highway_access_max_miles = dist(r.hwy);
    if (r.by && String(c.project.timeline.operational_by || '').slice(0, 7) !== r.by) c.project.timeline.operational_by = r.by + '-01';
    return c;
  }
  function openFromProject() {
    const id = new URLSearchParams(location.search).get('myproject');
    const S = window.FLProjects;
    if (!id || !S) return false;
    const box = document.createElement('div');
    box.className = 'seedbox'; box.id = 'projbox';
    form.insertBefore(box, form.firstElementChild);
    box.classList.add('show');
    if (S.lock && S.lock.state() === 'locked') {
      box.innerHTML = '<div class="seed-head"><div><b>Your projects are locked.</b> Unlock them in <a href="/myprojects/index.html">My Projects</a>, then choose Open in Find a Location again.</div></div>';
      return true;
    }
    const p = S.get(id);
    if (!p) {
      box.innerHTML = '<div class="seed-head"><div><b>That project is not in this browser.</b> My Projects keeps projects in the browser they were made in.</div></div>';
      return true;
    }
    const ik = p.intakes || {}, base = ik.find || ik.sog;
    const c = overlayReq(JSON.parse(JSON.stringify((base && base.criteria) || {})), S.cleanReq(p.req));
    if (!c.project.project_name) c.project.project_name = p.name;
    applyCriteria(c, { partial: !ik.find });
    box.innerHTML = '<div class="seed-head"><div><b>Opened from My Projects: ' + escHtml(p.name) + '.</b> ' +
      (base ? 'The form is filled from the answers saved with the project' + (p.req ? ', with its current requirements' : '') + '.'
            : 'The form is filled from the project’s requirements; the rest is yours to add.') +
      ' Save to My Projects again after changing anything to update the project.</div>' +
      '<button type="button" class="seed-clear" id="projClear">Start blank instead</button></div>';
    document.getElementById('projClear').addEventListener('click', function () { dropDraft(); location.replace(location.pathname); });
    saveDraft();
    return true;
  }

  (function initSeed() {
    try { if (openFromProject()) return; } catch (err) { if (window.console) console.warn('My Projects prefill skipped:', err); }
    const seed = takeSeed();
    if (!seed) { try { restoreDraft(); } catch (_) {} return; }
    try {
      applySeed(seed);
      showSeedBanner(seed);
      window.__flProjectSeed = seed;   // inspectable in the console while testing
      saveDraft();
    } catch (err) {
      // A bad seed must never take the form down with it: drop it and carry on blank.
      dropSeed();
      if (window.console) console.warn('Stay or Grow prefill skipped:', err);
    }
  })();
})();
