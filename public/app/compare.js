/* ---------- compare clubs ----------------------------------------- */

function allTeams() {
  const seen = new Set();
  const teams = [];
  for (const report of Object.values(state.reports || {})) {
    for (const row of report.table || []) {
      const id = String(row.team_id);
      if (seen.has(id)) continue;
      seen.add(id);
      teams.push(row);
    }
  }
  teams.sort((a, b) => a.team.localeCompare(b.team, 'nb'));
  return teams;
}

function teamNameById(id) {
  return allTeams().find((team) => String(team.team_id) === String(id))?.team || careerById(id)?.team || id;
}

function careerById(id) {
  return (state.careers?.teams || []).find((team) => String(team.team_id) === String(id));
}

function ratingById(id) {
  return allTeams().find((team) => String(team.team_id) === String(id))?.rating ?? 0;
}

/* Three-way odds for a fictional match, ported from model/probabilities.py.
   Both divisions share one rating scale, so any two clubs can meet. Working it
   out here costs a few lines and saves shipping a 32x31 matrix of every
   possible pairing in every report file. */
/* Eliteserien only (report.model.surface): a home side whose visitor plays on
   the other surface gets `edge` rating points on the prediction, as
   normalize/surfaces.py does on the server. */
function surfaceEdge(model, homeId, awayId) {
  const surface = model.surface;
  if (!surface) return 0;
  const grass = new Set(surface.grass.map(String));
  return grass.has(String(homeId)) !== grass.has(String(awayId)) ? surface.edge : 0;
}

function matchOdds(model, homeRating, awayRating) {
  const gap = (homeRating - awayRating) / 400;
  const beta = model.home_advantage_beta || 0;
  const effective_ha = model.home_advantage * (1 + beta * gap);
  const effectiveGap = homeRating + effective_ha - awayRating;
  // The ELO expectation of that gap against an even 1500 baseline. Half the
  // draw mass comes off each side, so home_win + 0.5*draw reproduces it exactly.
  const expected = 1 / (1 + 10 ** (-effectiveGap / 400));
  const draw = Math.min(
    model.draw_base * Math.exp(-((effectiveGap / model.draw_scale) ** 2)),
    2 * Math.min(expected, 1 - expected)
  );
  return { gap: effectiveGap, home_win: expected - draw / 2, draw, away_win: 1 - expected - draw / 2 };
}

/* Most likely scorelines, ported from display/fixtures.py: each outcome's
   empirical frequencies for the gap's bin, weighted by that outcome's odds. */
/* Scoreline grid ported from model/attack_defence.py: Poisson goals at each
   side's expected rate with the Dixon-Coles low-score correction, 0-8 goals
   each way, renormalised. */
function scoreGrid(model, homeId, awayId, eloGap, forOdds = false) {
  const ad = model.attack_defence;
  // [attack, defence, finishing, keeping]; reports before elo-v14.0 carry no keeping.
  const [homeAttack, homeDefence, homeFinishing, homeKeeping] = ad.teams[homeId] || [0, 0, 0, 0];
  const [awayAttack, awayDefence, awayFinishing, awayKeeping] = ad.teams[awayId] || [0, 0, 0, 0];
  const gap = eloGap || 0;
  const effective_home = ad.home * (1 + (ad.home_beta || 0) * gap);
  const spread = ad.spread ?? 1;
  let lam = Math.exp(ad.base + effective_home + spread * (homeAttack - awayDefence + (homeFinishing || 0) - (awayKeeping || 0)));
  let mu = Math.exp(ad.base + spread * (awayAttack - homeDefence + (awayFinishing || 0) - (homeKeeping || 0)));
  // The scorelines' grid stretches the match's level by total_spread instead
  // (model/attack_defence.py scoreline_rates, elo-v19.1); the odds' grid
  // (`forOdds`) keeps spread. Reports before it carry no total_spread.
  const totalSpread = ad.total_spread ?? spread;
  if (!forOdds && totalSpread !== spread) {
    const level = (Math.log(lam) + Math.log(mu)) / 2 - ad.base - effective_home / 2;
    const shift = Math.exp((totalSpread / spread - 1) * level);
    lam *= shift;
    mu *= shift;
  }
  const fact = [1, 1, 2, 6, 24, 120, 720, 5040, 40320];
  const pois = (k, rate) => Math.exp(-rate) * rate ** k / fact[k];
  const tau = (i, j) => (i === 0 && j === 0 ? 1 - lam * mu * ad.rho
    : i === 0 && j === 1 ? 1 + lam * ad.rho
    : i === 1 && j === 0 ? 1 + mu * ad.rho
    : i === 1 && j === 1 ? 1 - ad.rho : 1);
  const grid = fact.map((_, i) => fact.map((__, j) => pois(i, lam) * pois(j, mu) * Math.max(tau(i, j), 0)));
  const total = grid.reduce((sum, row) => sum + row.reduce((s, v) => s + v, 0), 0);
  return grid.map((row) => row.map((v) => v / total));
}

/* The shipped outcome odds: a geometric blend of the Elo odds and the grid's
   own win/draw/loss sums, weight on Elo from the report. Ported from
   model/attack_defence.py blend_outcomes. */
function blendOdds(model, odds, homeId, awayId) {
  const grid = scoreGrid(model, homeId, awayId, odds.gap / 400, true);
  const own = { home_win: 0, draw: 0, away_win: 0 };
  grid.forEach((row, i) => row.forEach((p, j) => { own[i > j ? 'home_win' : i === j ? 'draw' : 'away_win'] += p; }));
  const gamma = model.attack_defence.blend_gamma || 0;
  const gap = Math.abs(odds.gap) / 400;
  const w = gamma ? Math.max(0.05, Math.min(0.50, model.attack_defence.outcome_blend - gamma * gap)) : model.attack_defence.outcome_blend;
  const raw = ['home_win', 'draw', 'away_win'].map((o) => odds[o] ** w * own[o] ** (1 - w));
  const total = raw[0] + raw[1] + raw[2];
  return { gap: odds.gap, home_win: raw[0] / total, draw: raw[1] / total, away_win: raw[2] / total };
}

/* Most likely scorelines: who wins comes from the blended odds, how many goals
   from the grid -- each outcome's cells are rescaled to that outcome's odds. */
function topScorelines(model, odds, homeId, awayId, n = 5) {
  const grid = scoreGrid(model, homeId, awayId, odds.gap / 400);
  const outcome = (i, j) => (i > j ? 'home_win' : i === j ? 'draw' : 'away_win');
  const own = { home_win: 0, draw: 0, away_win: 0 };
  grid.forEach((row, i) => row.forEach((p, j) => { own[outcome(i, j)] += p; }));
  const cells = [];
  grid.forEach((row, i) => row.forEach((p, j) => {
    const o = outcome(i, j);
    cells.push({ home_goals: i, away_goals: j, probability: own[o] > 0 ? p * (odds[o] / own[o]) : 0 });
  }));
  return cells.sort((a, b) => b.probability - a.probability).slice(0, n);
}

/* Price an imagined match between Club A (left) and Club B (right) at the
   chosen venue ('home' = A hosts, 'neutral' = neutral ground, 'away' = B hosts).
   Always returns odds, 9x9 rescaled Poisson grid, and expected goals oriented
   Left = A (rows, home_win), Right = B (cols, away_win). */
function priceCompare(model, aId, bId, aRating, bRating, venue = 'home') {
  const mode = venue === 'neutral' || venue === 'away' ? venue : 'home';
  let odds;
  let raw;
  let edge = 0;
  let surfaceTeamId = null;
  let hostId = null;

  if (mode === 'away') {
    edge = surfaceEdge(model, bId, aId);
    const elo = matchOdds(model, bRating + edge, aRating);
    const blended = blendOdds(model, elo, bId, aId);
    const rawBA = scoreGrid(model, bId, aId, blended.gap / 400);
    raw = rawBA.map((_, i) => rawBA.map((__, j) => rawBA[j][i]));
    odds = { gap: -blended.gap, home_win: blended.away_win, draw: blended.draw, away_win: blended.home_win };
    surfaceTeamId = edge > 0 ? String(bId) : null;
    hostId = String(bId);
  } else if (mode === 'neutral') {
    const neutralModel = {
      ...model,
      home_advantage: 0,
      attack_defence: model.attack_defence ? { ...model.attack_defence, home: 0 } : model.attack_defence,
    };
    const elo = matchOdds(neutralModel, aRating, bRating);
    const blended = blendOdds(neutralModel, elo, aId, bId);
    raw = scoreGrid(neutralModel, aId, bId, blended.gap / 400);
    odds = blended;
  } else {
    edge = surfaceEdge(model, aId, bId);
    const elo = matchOdds(model, aRating + edge, bRating);
    const blended = blendOdds(model, elo, aId, bId);
    raw = scoreGrid(model, aId, bId, blended.gap / 400);
    odds = blended;
    surfaceTeamId = edge > 0 ? String(aId) : null;
    hostId = String(aId);
  }

  const outcome = (i, j) => (i > j ? 'home_win' : i === j ? 'draw' : 'away_win');
  const own = { home_win: 0, draw: 0, away_win: 0 };
  raw.forEach((row, i) => row.forEach((p, j) => { own[outcome(i, j)] += p; }));
  const grid = raw.map((row, i) => row.map((p, j) => {
    const o = outcome(i, j);
    return own[o] > 0 ? p * (odds[o] / own[o]) : 0;
  }));
  const expected = [0, 0];
  grid.forEach((row, i) => row.forEach((p, j) => {
    expected[0] += i * p;
    expected[1] += j * p;
  }));
  return { odds, grid, expected, surfaceTeamId, surfaceEdge: edge, hostId, venue: mode };
}

function compareTeamBlock(id, name, rating, crest, side, isHome = null) {
  const block = el('div', `compare__team${isHome === true ? ' compare__team--home' : isHome === false ? ' compare__team--away' : ''}`);
  const main = el('div', 'compare__card-main');
  const text = el('div', 'compare__team-text');
  const sideEl = el('div', 'compare__team-side');
  if (isHome != null) sideEl.append(venueIcon(isHome, { badge: false }), el('span', '', side));
  else sideEl.textContent = side;
  text.appendChild(sideEl);
  text.appendChild(el('div', 'compare__team-name', name));
  text.appendChild(el('div', 'compare__team-rating', String(Math.round(rating))));
  const clubLink = setArrowLabel(el('button', 'compare__club-link'), t('compare.openClub'), 14);
  clubLink.type = 'button';
  clubLink.addEventListener('click', (event) => {
    event.stopPropagation();
    openTeamView(id, name);
  });
  text.appendChild(clubLink);
  // Symmetrical framing toward the center swap button: Home has text left + crest inner-right;
  // Away has crest inner-left + text right.
  if (isHome === true) {
    main.appendChild(text);
    if (crest) main.appendChild(crest);
  } else {
    if (crest) main.appendChild(crest);
    main.appendChild(text);
  }
  block.appendChild(main);
  return block;
}

function oddsBar(homeName, awayName, entry, { labels = true } = {}) {
  const odds = el('div', 'odds');
  odds.setAttribute('role', 'img');
  odds.setAttribute(
    'aria-label',
    t('aria.odds', { home: homeName, hw: pct(entry.home_win), d: pct(entry.draw), away: awayName, aw: pct(entry.away_win) })
  );
  for (const [outcome, value, who] of [
    ['home', entry.home_win, homeName],
    ['draw', entry.draw, t('next.draw')],
    ['away', entry.away_win, awayName],
  ]) {
    const segment = el('div', 'odds__seg');
    segment.dataset.outcome = outcome;
    segment.style.flex = `${Math.max(value, 0.001)}`;
    segment.textContent = labels && value >= 0.12 ? pct(value, 0) : '';
    attachTip(segment, `<b>${esc(who)}</b><br>${pct(value, 1)}`);
    odds.appendChild(segment);
  }
  return odds;
}

function populateCompare(report) {
  // The picker spans both divisions, so the team list is the same every season
  // regardless of which division the page is showing; key on the season alone.
  const key = String(report.league.season);
  if (state.compareKey === key && $('#compare-a').options.length) return;
  state.compareKey = key;
  const a = $('#compare-a');
  const b = $('#compare-b');
  a.replaceChildren();
  b.replaceChildren();
  for (const team of allTeams()) {
    a.appendChild(el('option', '', team.team)).value = team.team_id;
    b.appendChild(el('option', '', team.team)).value = team.team_id;
  }
  // Sensible defaults: the two highest-rated clubs overall.
  const byRating = [...allTeams()].sort((x, y) => y.rating - x.rating);
  a.value = byRating[0].team_id;
  b.value = byRating[1]?.team_id || byRating[0].team_id;
  // A shared link names the pair (?compare=<a id>:<b id>) and optional venue (?venue=neutral).
  const params = new URLSearchParams(window.location.search);
  const [homeId, awayId] = (params.get('compare') || '').split(':');
  const has = (select, id) => [...select.options].some((option) => option.value === id);
  if (homeId !== awayId && has(a, homeId) && has(b, awayId)) {
    a.value = homeId;
    b.value = awayId;
  }
  const venueParam = params.get('venue');
  if (venueParam === 'away') {
    const swap = a.value;
    a.value = b.value;
    b.value = swap;
    state.compareVenue = 'home';
  } else {
    state.compareVenue = venueParam === 'neutral' ? 'neutral' : 'home';
  }
}

/* Pick a club's closest neighbour in the table (1 place above, or 1 below if 1st),
   falling back to the nearest Elo rating across both divisions. */
function closestRivalFor(teamId, report) {
  const id = String(teamId);
  const table = [...(report?.table || [])].sort((a, b) => a.position - b.position);
  const idx = table.findIndex((r) => String(r.team_id) === id);
  if (idx >= 0 && table.length >= 2) {
    return table[idx > 0 ? idx - 1 : 1];
  }
  const clubs = allTeams();
  const me = clubs.find((c) => String(c.team_id) === id);
  const others = clubs.filter((c) => String(c.team_id) !== id);
  if (!others.length) return null;
  if (!me) return others[0];
  return others.reduce((best, cur) => (Math.abs(cur.rating - me.rating) < Math.abs(best.rating - me.rating) ? cur : best));
}

/* Open Compare pre-loaded with `teamId` vs `rivalId` (or its closest rival). */
function openCompareWith(teamId, rivalId) {
  const report = state.reports?.[state.league];
  if (!report) return;
  populateCompare(report);
  const a = $('#compare-a');
  const b = $('#compare-b');
  if (!a || !b) return;
  const targetA = String(teamId);
  const rival = rivalId ? { team_id: rivalId } : closestRivalFor(teamId, report);
  const targetB = rival ? String(rival.team_id) : b.value;
  if ([...a.options].some((o) => o.value === targetA)) a.value = targetA;
  if (targetB && targetB !== targetA && [...b.options].some((o) => o.value === targetB)) b.value = targetB;
  state.compareVenue = 'home';
  switchView('compare');
}

let compareMenuEl = null;
let compareMenuFocusCleanup = null;
let compareMenuActiveIndex = -1;

function closeCompareMenu() {
  if (compareMenuEl) {
    compareMenuEl.remove();
    compareMenuEl = null;
    hideMenuScrim();
  }
  if (compareMenuFocusCleanup) {
    compareMenuFocusCleanup();
    compareMenuFocusCleanup = null;
  }
  compareMenuActiveIndex = -1;
  document.removeEventListener('pointerdown', compareMenuOutside, true);
  document.removeEventListener('keydown', compareMenuKey);
  window.removeEventListener('scroll', compareMenuScroll, true);
}

function compareMenuOutside(event) {
  if (compareMenuEl && !compareMenuEl.contains(event.target)) closeCompareMenu();
}

function compareMenuKey(event) {
  if (event.key === 'Escape') {
    closeCompareMenu();
    return;
  }
  if (!compareMenuEl) return;
  const inSearch = event.target?.classList?.contains('compare__search');
  const options = [...compareMenuEl.querySelectorAll('[role="option"]:not([disabled])')];
  if (!options.length) return;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    compareMenuActiveIndex = Math.min(compareMenuActiveIndex + 1, options.length - 1);
    options[compareMenuActiveIndex].focus();
    compareMenuEl.setAttribute('aria-activedescendant', options[compareMenuActiveIndex].id);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    compareMenuActiveIndex = Math.max(compareMenuActiveIndex - 1, 0);
    options[compareMenuActiveIndex].focus();
    compareMenuEl.setAttribute('aria-activedescendant', options[compareMenuActiveIndex].id);
  } else if (!inSearch && event.key === 'Home') {
    event.preventDefault();
    compareMenuActiveIndex = 0;
    options[0].focus();
    compareMenuEl.setAttribute('aria-activedescendant', options[0].id);
  } else if (!inSearch && event.key === 'End') {
    event.preventDefault();
    compareMenuActiveIndex = options.length - 1;
    options[compareMenuActiveIndex].focus();
    compareMenuEl.setAttribute('aria-activedescendant', options[compareMenuActiveIndex].id);
  } else if (!inSearch && (event.key === 'Enter' || event.key === ' ')) {
    event.preventDefault();
    if (compareMenuActiveIndex >= 0) options[compareMenuActiveIndex].click();
  }
}

function compareMenuScroll(event) {
  if (!compareMenuEl) return;
  if (compareMenuEl.classList.contains('is-sheet') || compareMenuEl.contains(event.target)) return;
  closeCompareMenu();
}

function allTeamsWithLeague() {
  const seen = new Set();
  const teams = [];
  for (const [slug, report] of Object.entries(state.reports || {})) {
    for (const row of report.table || []) {
      const id = String(row.team_id);
      if (seen.has(id)) continue;
      seen.add(id);
      teams.push({ ...row, _league: slug });
    }
  }
  teams.sort((a, b) => a.team.localeCompare(b.team, 'nb'));
  return teams;
}

function openClubPickerSheet({ anchor, label, selectedId, disabledId = null, onPick }) {
  closeCompareMenu();
  const isPhone = typeof PHONE_SHEETS !== 'undefined' && PHONE_SHEETS.matches;
  const menu = el('div', 'compare__menu popover-menu');
  menu.setAttribute('role', 'listbox');
  menu.setAttribute('aria-label', label || t('compare.chooseClub'));

  const teams = allTeamsWithLeague();
  let filterLeague = 'all';
  let query = '';
  const optionsWrap = el('div', 'compare__options');

  const dismissAndClose = () => {
    if (menu.classList.contains('is-sheet') && typeof dismissOverlay === 'function') dismissOverlay(closeCompareMenu);
    else closeCompareMenu();
  };

  const renderOptions = () => {
    optionsWrap.replaceChildren();
    const q = query.trim().toLowerCase();
    const filtered = teams.filter((team) => {
      if (filterLeague !== 'all' && team._league !== filterLeague) return false;
      if (q && !team.team.toLowerCase().includes(q)) return false;
      return true;
    });
    if (!filtered.length) {
      optionsWrap.appendChild(el('p', 'compare__empty', t('clubPicker.empty')));
      return;
    }
    for (const team of filtered) {
      const option = el('button', 'compare__option');
      option.type = 'button';
      option.setAttribute('role', 'option');
      option.id = `club-picker-opt-${team.team_id}`;
      if (disabledId != null && String(team.team_id) === String(disabledId)) option.disabled = true;
      if (selectedId != null && String(team.team_id) === String(selectedId)) {
        option.setAttribute('aria-selected', 'true');
      }
      const crest = teamLogo(team.team_id, team.team, true);
      if (crest) option.appendChild(crest);
      option.appendChild(el('span', 'compare__option-name', team.team));
      if (filterLeague === 'all') {
        const divTag = el('span', `compare__option-div compare__option-div--${team._league === 'eliteserien' ? '1' : '2'}`,
          team._league === 'eliteserien' ? 'ES' : 'OBOS');
        option.appendChild(divTag);
      }
      option.addEventListener('click', () => {
        dismissAndClose();
        onPick(String(team.team_id), team.team);
      });
      optionsWrap.appendChild(option);
    }
  };

  const head = el('div', 'compare__menu-head');
  if (isPhone) {
    const grip = el('div', 'sheet__grip');
    grip.setAttribute('aria-hidden', 'true');
    head.appendChild(grip);
  }
  const search = el('input', 'compare__search');
  search.type = 'search';
  search.placeholder = t('clubPicker.search');
  search.setAttribute('aria-label', t('clubPicker.search'));
  search.autocomplete = 'off';
  search.addEventListener('input', () => { query = search.value; compareMenuActiveIndex = -1; renderOptions(); });

  const filters = el('div', 'compare__filters');
  filters.setAttribute('role', 'group');
  filters.setAttribute('aria-label', t('ladder.filter.label'));
  for (const [slug, text] of [['all', t('ladder.filter.all')], ['eliteserien', 'Eliteserien'], ['obosligaen', 'OBOS-ligaen']]) {
    const btn = el('button', 'compare__filter-btn', text);
    btn.type = 'button';
    btn.setAttribute('aria-pressed', String(slug === filterLeague));
    btn.addEventListener('click', () => {
      filterLeague = slug;
      compareMenuActiveIndex = -1;
      for (const other of filters.children) other.setAttribute('aria-pressed', String(other === btn));
      renderOptions();
    });
    filters.appendChild(btn);
  }
  head.append(search, filters);
  menu.appendChild(head);

  renderOptions();
  menu.appendChild(optionsWrap);

  if (anchor && !isPhone) {
    const rect = anchor.getBoundingClientRect();
    const width = Math.max(280, Math.min(360, rect.width));
    const maxLeft = Math.max(12, window.innerWidth - width - 12);
    const left = Math.max(12, Math.min(rect.left + (rect.width - width) / 2, maxLeft));
    const top = Math.min(rect.bottom + 6, Math.max(12, window.innerHeight - 320));
    menu.style.position = 'fixed';
    menu.style.top = `${top}px`;
    menu.style.left = `${left}px`;
    menu.style.width = `${width}px`;
    menu.style.setProperty('--menu-left', `${left}px`);
    menu.style.setProperty('--menu-width', `${width}px`);
  }
  document.body.appendChild(menu);
  phoneMenu(menu, closeCompareMenu, { handle: '.compare__menu-head' });
  compareMenuEl = menu;
  compareMenuFocusCleanup = trapFocus(menu);
  const selectedOption = menu.querySelector('[aria-selected="true"]');
  if (selectedOption) {
    menu.setAttribute('aria-activedescendant', selectedOption.id);
    selectedOption.scrollIntoView({ block: 'center' });
  }
  if (!isPhone) search.focus({ preventScroll: true });
  else if (selectedOption) selectedOption.focus({ preventScroll: true });
  setTimeout(() => {
    document.addEventListener('pointerdown', compareMenuOutside, true);
    document.addEventListener('keydown', compareMenuKey);
    window.addEventListener('scroll', compareMenuScroll, true);
  }, 0);
}

function openCompareMenu(box, side) {
  const select = side === 'home' ? $('#compare-a') : $('#compare-b');
  const otherId = side === 'home' ? $('#compare-b').value : $('#compare-a').value;
  openClubPickerSheet({
    anchor: box,
    label: t('compare.chooseClub'),
    selectedId: select.value,
    disabledId: otherId,
    onPick: (nextId) => {
      select.value = nextId;
      select.dispatchEvent(new Event('change'));
    },
  });
}

let lastCompareOdds = null;
let compareSwapped = false;

function teamMetaById(id) {
  for (const [slug, rep] of Object.entries(state.reports || {})) {
    const row = (rep.table || []).find((r) => String(r.team_id) === String(id));
    if (row) return { row, slug, report: rep };
  }
  return null;
}

function compareVenueNote(venue, aName, bName, priced, aId) {
  const parts = [];
  if (venue === 'neutral') parts.push(t('compare.noteNeutral'));
  else parts.push(t('compare.note', { team: venue === 'home' ? aName : bName }));
  if (priced.surfaceEdge > 0 && priced.surfaceTeamId) {
    const team = String(priced.surfaceTeamId) === String(aId) ? aName : bName;
    parts.push(t('fixture.surfaceTag', { team, elo: Math.round(priced.surfaceEdge) }));
  }
  return parts.join(' · ');
}

function compareHero(report, { aId, bId, aName, bName, aRating, bRating, aMeta, bMeta, venue, priced }) {
  const head = el('div', 'match-card match-head compare-head');
  const kits = typeof matchKits === 'function' ? matchKits(aId, bId) : {};
  if (kits.home) head.style.setProperty('--home-tint', kits.home);
  if (kits.away) head.style.setProperty('--away-tint', kits.away);

  const top = el('div', 'compare-head__top');
  const titleText = `${t('compare.title')} · ${t('share.season', { season: report.league.season })}`;
  const shareCells = [];
  priced.grid.forEach((row, i) => row.forEach((p, j) => {
    shareCells.push({ home_goals: i, away_goals: j, probability: p });
  }));
  shareCells.sort((x, y) => y.probability - x.probability);
  const shareTags = venue === 'neutral'
    ? [t('compare.venue.neutral'), t('compare.venue.neutral')]
    : [t('compare.home'), t('compare.away')];
  const shareLabel = venue === 'neutral'
    ? `${t('compare.match')} · ${t('compare.neutral')} · ${t('share.season', { season: report.league.season })}`
    : `${t('compare.match')} · ${t('share.season', { season: report.league.season })}`;
  const share = shareButton({
    title: `${aName} – ${bName}`,
    image: () => shareMatch({
      label: shareLabel,
      home: { id: aId, name: aName, rating: aRating },
      away: { id: bId, name: bName, rating: bRating },
      odds: priced.odds,
      cells: shareCells.slice(0, 49),
      tags: shareTags,
    }),
  });
  top.append(el('span', 'compare-head__spacer'), el('span', 'match-head__title', titleText), share);
  head.appendChild(top);

  const clubBtn = (id, name, rating, meta, side, isHost) => {
    const btn = el('button', `match-head__club compare-head__club compare-head__club--${side}`);
    btn.type = 'button';
    btn.setAttribute('aria-label', `${t('compare.chooseClub')}: ${name}`);
    btn.setAttribute('aria-haspopup', 'listbox');
    btn.title = t('compare.chooseClub');
    const badge = el('span', `compare-head__badge${isHost ? ' is-host' : ''}`);
    if (isHost) {
      badge.append(venueIcon(true, { badge: false }), el('span', '', t('compare.home')));
    } else if (venue === 'neutral') {
      badge.textContent = t('compare.venue.neutral');
    } else {
      badge.append(venueIcon(false, { badge: false }), el('span', '', t('compare.away')));
    }
    btn.appendChild(badge);
    const crest = teamLogo(id, name, true);
    if (crest) btn.appendChild(crest);
    btn.appendChild(el('span', 'match-head__name compare-head__name', name));
    const info = el('span', 'match-head__info');
    info.appendChild(el('span', '', String(Math.round(rating))));
    if (meta?.row) {
      const divShort = meta.slug === 'eliteserien' ? 'Eliteserien' : 'OBOS';
      info.appendChild(el('span', '', `· ${divShort} · ${meta.row.position}.`));
    }
    btn.appendChild(info);
    btn.addEventListener('click', () => {
      if (compareMenuEl && compareMenuEl.dataset.side === side) closeCompareMenu();
      else {
        openCompareMenu(btn, side);
        if (compareMenuEl) compareMenuEl.dataset.side = side;
      }
    });
    return btn;
  };

  const board = el('div', 'match-head__board compare-head__board');
  const mid = el('div', 'match-head__mid compare-head__mid');
  const xgLine = el('div', 'compare-head__xg');
  xgLine.append(
    el('span', 'compare-head__xg-tag', 'xG'),
    el('span', 'compare-head__xg-val', `${num(priced.expected[0], 1)}`),
    el('span', 'match-head__dash', '–'),
    el('span', 'compare-head__xg-val', `${num(priced.expected[1], 1)}`),
  );
  xgLine.title = t('compare.xg');
  mid.appendChild(xgLine);
  const subText = venue === 'neutral'
    ? t('compare.neutral')
    : t('compare.venue.home', { team: venue === 'home' ? shortName(aName) : shortName(bName) });
  mid.appendChild(el('div', 'match-head__sub compare-head__venue-note', subText));

  const swapBtn = el('button', 'compare__swap-center');
  swapBtn.appendChild(uiIcon('swap', 16));
  swapBtn.type = 'button';
  swapBtn.setAttribute('aria-label', t('compare.swap'));
  swapBtn.title = t('compare.swap');
  swapBtn.addEventListener('click', () => {
    const a = $('#compare-a');
    const b = $('#compare-b');
    const swap = a.value;
    a.value = b.value;
    b.value = swap;
    compareSwapped = true;
    if (typeof track === 'function') {
      track('compare_clubs', {
        club_a: (typeof teamNameById === 'function' && teamNameById(a.value)) || a.selectedOptions[0]?.text,
        club_b: (typeof teamNameById === 'function' && teamNameById(b.value)) || b.selectedOptions[0]?.text,
        venue: state.compareVenue || 'home',
        action: 'swap',
      });
    }
    renderCompare(report);
  });
  if (compareSwapped) {
    compareSwapped = false;
    const ico = swapBtn.querySelector('svg');
    if (ico) {
      ico.classList.add('is-spinning');
      ico.addEventListener('animationend', () => ico.classList.remove('is-spinning'), { once: true });
    }
  }
  mid.appendChild(swapBtn);

  board.append(
    clubBtn(aId, aName, aRating, aMeta, 'home', venue === 'home'),
    mid,
    clubBtn(bId, bName, bRating, bMeta, 'away', venue === 'away'),
  );
  head.appendChild(board);

  // 2-way venue switch: [Club A home] | [Neutral ground]
  // Home team is always on the left; use the center Swap button to flip who hosts.
  const venueRow = el('div', 'compare-venue');
  const sw = el('div', 'switch compare-venue__switch');
  sw.setAttribute('role', 'group');
  sw.setAttribute('aria-label', t('compare.venue.label'));
  for (const [mode, label] of [
    ['home', t('compare.venue.home', { team: shortName(aName) })],
    ['neutral', t('compare.neutral')],
  ]) {
    const b = el('button', 'compare-venue__btn', label);
    b.type = 'button';
    b.setAttribute('aria-pressed', String(venue === mode));
    b.addEventListener('click', () => {
      if (state.compareVenue === mode) return;
      state.compareVenue = mode;
      renderCompare(report);
    });
    sw.appendChild(b);
  }
  venueRow.appendChild(sw);
  head.appendChild(venueRow);
  return head;
}

function compareOddsCard(aName, bName, aId, venue, priced) {
  const card = matchCard(t('match.odds'), t('match.oddsModel'));
  const { odds } = priced;
  const bar = el('div', 'match-odds compare-odds');
  const segs = [];
  for (const [outcome, p] of [['home', odds.home_win], ['draw', odds.draw], ['away', odds.away_win]]) {
    const s = el('span', 'odds__seg');
    s.dataset.outcome = outcome;
    s.style.flex = String(Math.max(p, 0.02));
    s.title = pct(p, 1);
    bar.appendChild(s);
    segs.push(s);
  }
  const nextOdds = [odds.home_win, odds.draw, odds.away_win];
  const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  if (lastCompareOdds && !reducedMotion) {
    const prevOdds = lastCompareOdds;
    segs.forEach((seg, i) => { seg.style.flex = String(Math.max(prevOdds[i], 0.02)); });
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (!bar.isConnected) return;
      segs.forEach((seg, i) => { seg.style.flex = String(Math.max(nextOdds[i], 0.02)); });
    }));
  }
  lastCompareOdds = nextOdds;
  card.appendChild(bar);

  const legend = el('div', 'match-odds__legend');
  const fig = (outcome, p, label) => {
    const item = el('div', `match-odds__item match-odds__item--${outcome}`);
    item.append(el('b', 'match-odds__pct', pct(p, 1)), el('span', 'match-odds__label', label));
    return item;
  };
  legend.append(
    fig('home', odds.home_win, aName),
    fig('draw', odds.draw, t('hero.match.draw')),
    fig('away', odds.away_win, bName),
  );
  card.appendChild(legend);
  card.appendChild(el('p', 'match-card__foot', compareVenueNote(venue, aName, bName, priced, aId)));
  return card;
}

function compareGridCard(aName, bName, priced) {
  const card = matchCard(t('match.grid'));
  const N = 6;
  const colors = typeof matchGridColors === 'function' ? matchGridColors() : 'multi';
  const wrap = el('div', 'match-grid');
  wrap.dataset.colors = colors;
  if (typeof GRID_COLORS_ICONS !== 'undefined') {
    const pick = el('div', 'switch match-grid-colors');
    pick.setAttribute('role', 'group');
    pick.setAttribute('aria-label', t('match.gridColors'));
    for (const value of ['multi', 'single']) {
      const btn = el('button', '');
      btn.type = 'button';
      btn.title = t(`match.gridColors.${value}`);
      btn.setAttribute('aria-label', btn.title);
      btn.innerHTML = GRID_COLORS_ICONS[value];
      btn.setAttribute('aria-pressed', String(colors === value));
      btn.addEventListener('click', () => {
        if (wrap.dataset.colors === value) return;
        wrap.dataset.colors = value;
        for (const other of pick.children) if (other.tagName === 'BUTTON') other.setAttribute('aria-pressed', String(other === btn));
        try { localStorage.setItem(MATCH_GRID_COLORS_KEY, value); } catch { /* private window */ }
        if (typeof paintMatchGrid === 'function') paintMatchGrid(card);
      });
      pick.appendChild(btn);
    }
    card.querySelector('.match-card__head').appendChild(pick);
  }
  const max = Math.max(...priced.grid.slice(0, N).flatMap((row) => row.slice(0, N)));
  wrap.appendChild(setArrowLabel(el('span', 'match-grid__axis match-grid__axis--away'), `${bName} →`, 12));
  const table = el('div', 'match-grid__cells');
  table.style.setProperty('--n', String(N));
  table.appendChild(el('span', 'match-grid__corner', ''));
  for (let j = 0; j < N; j++) table.appendChild(el('span', 'match-grid__head', String(j)));
  for (let i = 0; i < N; i++) {
    table.appendChild(el('span', 'match-grid__head', String(i)));
    for (let j = 0; j < N; j++) {
      const p = priced.grid[i][j];
      const level = max > 0 ? p / max : 0;
      const outcome = i > j ? 'home' : i === j ? 'draw' : 'away';
      const cell = el('span', `match-grid__cell match-grid__cell--${outcome}`, p >= 0.005 ? String(Math.round(p * 100)) : '');
      cell.dataset.outcome = outcome;
      cell.dataset.p = level.toFixed(3);
      cell.style.setProperty('--level', `${Math.round(level * 85)}%`);
      cell.style.setProperty('--p', level.toFixed(3));
      if (level > 0.3) cell.classList.add('is-mid');
      if (level > 0.7) cell.classList.add('is-strong');
      cell.title = `${aName} ${i}–${j} ${bName}: ${pct(p, 1)}`;
      table.appendChild(cell);
    }
  }
  wrap.appendChild(setArrowLabel(el('span', 'match-grid__axis match-grid__axis--home'), `↓ ${aName}`, 12));
  wrap.appendChild(table);
  wrap.appendChild(el('span', 'match-grid__note', t('compare.gridNote')));

  const top = [];
  priced.grid.forEach((row, i) => row.forEach((p, j) => top.push({ i, j, p })));
  top.sort((x, y) => y.p - x.p);
  const list = el('ol', 'match-top');
  list.appendChild(el('li', 'match-top__title', t('compare.scorelines')));
  top.slice(0, 5).forEach(({ i, j, p }, idx) => {
    const item = el('li', 'match-top__item');
    item.style.setProperty('--i', String(idx));
    const bar = el('span', 'match-top__bar');
    const fill = el('b', `match-top__fill match-top__fill--${i > j ? 'home' : i === j ? 'draw' : 'away'}`);
    fill.style.width = `${(p / top[0].p) * 100}%`;
    bar.appendChild(fill);
    item.append(el('span', 'match-top__score', `${i}–${j}`), bar, el('span', 'match-top__pct', pct(p, 1)));
    list.appendChild(item);
  });
  const body = el('div', 'match-grid-wrap');
  body.append(wrap, list);
  card.appendChild(body);
  if (typeof paintMatchGrid === 'function') paintMatchGrid(card);
  return card;
}

function compareStatsCard(report, { aId, bId, aName, bName, aMeta, bMeta }) {
  if (!aMeta?.row || !bMeta?.row) return null;
  const sameDiv = aMeta.slug === bMeta.slug;
  const card = matchCard(t('match.compare'), sameDiv ? '' : t('compare.statsCrossNote'));
  const pctText = (v) => `${v > 0.5 ? '+' : v < -0.5 ? '−' : ''}${Math.abs(Math.round(v))} %`;
  const list = el('div', 'match-cmp');
  const line = (label, av, bv, scale, text) => {
    const row = el('div', 'match-cmp__row');
    row.appendChild(el('span', 'match-cmp__label', label));
    const bars = el('div', 'match-cmp__bars');
    for (const [v, side] of [[av, 'home'], [bv, 'away']]) {
      const track = el('i', `match-cmp__track match-cmp__track--${side}`);
      const fill = el('b', '');
      fill.style.width = `${Math.max(4, Math.min(100, scale(v)))}%`;
      track.appendChild(fill);
      bars.appendChild(track);
    }
    row.append(el('span', 'match-cmp__v', text(av)), bars, el('span', 'match-cmp__v match-cmp__v--away', text(bv)));
    if (av !== bv) row.classList.add(av > bv ? 'is-home-ahead' : 'is-away-ahead');
    return row;
  };

  const pool = sameDiv ? aMeta.report.table : allTeams();
  const lo = Math.min(...pool.map((r) => r.rating)) - 40;
  const hi = Math.max(...pool.map((r) => r.rating));
  list.appendChild(line(t('match.elo'), aMeta.row.rating, bMeta.row.rating, (v) => ((v - lo) / (hi - lo || 1)) * 100, (v) => String(Math.round(v))));

  let atkA; let atkB; let defA; let defB;
  if (sameDiv) {
    const rows = aMeta.report.table;
    const avg = (key) => rows.reduce((s, r) => s + (r[key] || 0), 0) / rows.length;
    const atkAvg = avg('attack');
    const defAvg = avg('defence');
    atkA = (aMeta.row.attack / atkAvg - 1) * 100;
    atkB = (bMeta.row.attack / atkAvg - 1) * 100;
    defA = (1 - aMeta.row.defence / defAvg) * 100;
    defB = (1 - bMeta.row.defence / defAvg) * 100;
  } else {
    const ad = report.model?.attack_defence;
    const teams = ad?.teams || {};
    const vals = Object.values(teams);
    const spread = ad?.spread ?? 1;
    const avgA = vals.length ? vals.reduce((s, v) => s + (v[0] || 0), 0) / vals.length : 0;
    const avgD = vals.length ? vals.reduce((s, v) => s + (v[1] || 0), 0) / vals.length : 0;
    const va = teams[String(aId)] || [0, 0];
    const vb = teams[String(bId)] || [0, 0];
    atkA = (Math.exp(spread * ((va[0] || 0) - avgA)) - 1) * 100;
    atkB = (Math.exp(spread * ((vb[0] || 0) - avgA)) - 1) * 100;
    defA = (1 - Math.exp(-spread * ((va[1] || 0) - avgD))) * 100;
    defB = (1 - Math.exp(-spread * ((vb[1] || 0) - avgD))) * 100;
  }
  const atkSpan = Math.max(50, Math.abs(atkA), Math.abs(atkB));
  const defSpan = Math.max(50, Math.abs(defA), Math.abs(defB));
  list.append(
    line(t('team.attack'), atkA, atkB, (v) => 50 + (v / atkSpan) * 50, pctText),
    line(t('team.defence'), defA, defB, (v) => 50 + (v / defSpan) * 50, pctText),
  );
  if (sameDiv) {
    const maxPts = Math.max(aMeta.row.points, bMeta.row.points, 1);
    list.appendChild(line(t('match.points'), aMeta.row.points, bMeta.row.points, (v) => (v / maxPts) * 100, (v) => String(v)));
  }

  const formsA = formByTeam(aMeta.report.results || []);
  const formsB = sameDiv ? formsA : formByTeam(bMeta.report.results || []);
  const formRow = el('div', 'match-cmp__row match-cmp__row--form');
  formRow.appendChild(el('span', 'match-cmp__label', t('match.form')));
  formRow.append(formChipsEl(formsA[aName]), el('span', ''), formChipsEl(formsB[bName]));
  list.appendChild(formRow);
  card.appendChild(list);
  return card;
}

function compareRefereeOptions(rows) {
  const stats = new Map();
  let latestSeason = 0;
  for (const r of rows || []) {
    if (r.league !== 'eliteserien' || !r.referee || r.referee === 'Unknown') continue;
    if (r.season > latestSeason) latestSeason = r.season;
    const cur = stats.get(r.referee) || { n: 0, last: 0 };
    cur.n += 1;
    if (r.season > cur.last) cur.last = r.season;
    stats.set(r.referee, cur);
  }
  const active = [];
  const earlier = [];
  for (const [name, s] of stats.entries()) {
    if (s.last === latestSeason) active.push(name);
    else if (s.n >= 10) earlier.push(name);
  }
  active.sort((x, y) => x.localeCompare(y, 'nb'));
  earlier.sort((x, y) => x.localeCompare(y, 'nb'));
  return [
    { value: '', text: t('compare.cardsAvgRef') },
    ...active.map((name) => ({ value: name, text: name })),
    ...earlier.map((name) => ({ value: name, text: name })),
  ];
}

function compareCardsCard(report, aId, bId, aName, bName, venue, priced) {
  const data = typeof matchReferees === 'function' ? matchReferees() : null;
  if (!data?.rows?.length || typeof expectedCards !== 'function') return null;
  const rows = data.rows;
  const hasEliteserien = (id) => rows.some((r) => r.league === 'eliteserien' && (String(r.home_id) === String(id) || String(r.away_id) === String(id)));
  if (!hasEliteserien(aId) || !hasEliteserien(bId)) return null;

  const refOptions = compareRefereeOptions(rows);
  const chosenRef = refOptions.some((o) => o.value === state.compareRef) ? state.compareRef : '';

  const xpA = 3 * priced.odds.home_win + priced.odds.draw;
  const xpB = 3 * priced.odds.away_win + priced.odds.draw;
  const model = expectedCards(rows, 'eliteserien', '9999-12-31', aId, bId, chosenRef || null, xpA - xpB, { neutral: venue === 'neutral' });
  const sideA = model?.home;
  const sideB = model?.away;
  if (!model || !sideA || !sideB) return null;

  const total = sideA.mu + sideB.mu;
  const card = matchCard(t('compare.cardsTitle'), '');
  card.classList.add('match-ref', 'compare-cards');

  const pickBtn = el('button', 'compare-ref-pick', chosenRef || t('compare.cardsAvgRef'));
  pickBtn.type = 'button';
  pickBtn.setAttribute('aria-haspopup', 'listbox');
  pickBtn.setAttribute('aria-expanded', 'false');
  pickBtn.setAttribute('aria-label', t('compare.cardsPickRef'));
  pickBtn.title = t('compare.cardsPickRef');
  pickBtn.addEventListener('click', () => {
    if (typeof openPickMenu === 'function') {
      openPickMenu(pickBtn, {
        label: t('compare.cardsPickRef'),
        options: refOptions,
        value: chosenRef,
        onPick: (val) => {
          state.compareRef = val;
          renderCompare(report);
        },
      });
    }
  });
  card.querySelector('.match-card__head').appendChild(pickBtn);

  const section = el('div', 'match-ref__x compare-cards__body');
  if (chosenRef) {
    const his = rows.filter((r) => r.league === 'eliteserien' && r.referee === chosenRef);
    const mine = his.length && typeof refereeOverview === 'function'
      ? refereeOverview(his, { half: typeof REF_DISPLAY_HALF !== 'undefined' ? REF_DISPLAY_HALF : 25 })[0]
      : null;
    const meta = el('div', 'compare-cards__refmeta');
    const link = typeof refereeLink === 'function'
      ? refereeLink(chosenRef, 'compare', 'compare-cards__reflink')
      : el('span', 'compare-cards__reflink', chosenRef);
    if (link.tagName === 'A') {
      const chevron = el('span', 'match-ref__chevron');
      chevron.setAttribute('aria-hidden', 'true');
      chevron.appendChild(uiIcon('chevron-right', 14));
      link.appendChild(chevron);
    }
    meta.appendChild(link);
    if (mine) {
      meta.appendChild(el('span', 'compare-cards__refrate', `${t('compare.cardsPerMatch', { v: num(mine.cardsPerMatch, 1) })} · ${t('match.ref.avg', { v: num(model.league, 1) })}`));
    }
    section.appendChild(meta);
  }

  const hero = el('div', 'match-ref__hero');
  const figure = el('div', 'match-ref__total');
  figure.append(el('b', 'match-ref__totalval', num(total, 1)), el('span', 'match-ref__totallabel', t('match.ref.xLabel')));
  hero.appendChild(figure);
  const diff = total - model.league;
  const vs = el('span', 'match-ref__vs' + (diff >= 0.05 ? ' is-up' : diff <= -0.05 ? ' is-down' : ''),
    Math.abs(diff) < 0.05 ? t('match.ref.level') : t(diff > 0 ? 'match.ref.above' : 'match.ref.below', { d: num(Math.abs(diff), 1) }));
  hero.appendChild(vs);
  section.appendChild(hero);
  section.appendChild(refGauge(total, model.league, null, expectedCardsReach(rows, 'eliteserien')));

  const shared = [];
  if (chosenRef && Math.abs(model.referee - 1) >= REF_REASON_MIN) shared.push(refReason('ref', model.referee));
  if (model.rivalry > 0) shared.push(refReason('derby', model.derby));
  if (shared.length) {
    const row = el('div', 'match-ref__chips match-ref__chips--shared');
    row.append(...shared);
    section.appendChild(row);
  }

  const sides = el('div', 'match-ref__sides');
  const sideBox = (key, id, clubName, s, venueKey) => {
    const box = el('div', `match-ref__side match-ref__side--${key}`);
    box.setAttribute('role', 'group');
    box.setAttribute('aria-label', t('match.ref.sideAria', { team: clubName, x: num(s.mu, 1) }));
    const top = el('div', 'match-ref__club');
    const crest = teamLogo(id, clubName);
    if (crest) top.appendChild(crest);
    top.appendChild(el('span', 'match-ref__clubname', clubName));
    const line = el('div', 'match-ref__sideline');
    line.append(el('b', 'match-ref__sideval', num(s.mu, 1)), refCardPips(s.mu));
    box.append(top, line);
    const strengthKey = s.strength >= 1.005 ? 'underdog' : s.strength <= 0.995 ? 'favourite' : 'even';
    const reasons = [['own', s.own], ['opp', s.opp]]
      .filter(([, f]) => Math.abs(f - 1) >= REF_REASON_MIN)
      .concat(venueKey ? [[venueKey, s.where]] : [])
      .concat([[strengthKey, s.strength]])
      .sort((x, y) => Math.abs(y[1] - 1) - Math.abs(x[1] - 1));
    if (reasons.length) {
      const chips = el('div', 'match-ref__chips');
      chips.append(...reasons.map(([k, f]) => refReason(k, f)));
      box.appendChild(chips);
    }
    return box;
  };
  sides.append(
    sideBox('home', aId, aName, sideA, venue === 'neutral' ? null : 'home'),
    sideBox('away', bId, bName, sideB, venue === 'neutral' ? null : 'away'),
  );
  section.appendChild(sides);
  card.appendChild(section);
  return card;
}

function compareH2hCard(aId, bId, aName, bName) {
  const h2hKey = [String(aId), String(bId)].sort().join('\t');
  requestH2h();
  const h2hAll = (state.h2h || {})[h2hKey] || [];
  const h2h = h2hAll.filter(
    (r) => (String(r.home_id) === String(aId) && String(r.away_id) === String(bId))
      || (String(r.home_id) === String(bId) && String(r.away_id) === String(aId)),
  );
  const card = matchCard(t('compare.h2h'), h2h.length ? t('match.h2hCount', { n: h2h.length }) : '');
  if (!h2h.length) {
    card.appendChild(el('p', 'match-card__empty', state.h2h ? t('compare.h2h.empty') : t('match.loading')));
    return card;
  }
  h2h.sort((a, b) => b.date.localeCompare(a.date));
  let aWins = 0; let bWins = 0; let draws = 0; let aGoals = 0; let bGoals = 0;
  for (const m of h2h) {
    const aIsHome = String(m.home_id) === String(aId);
    const aG = aIsHome ? m.home_goals : m.away_goals;
    const bG = aIsHome ? m.away_goals : m.home_goals;
    aGoals += aG;
    bGoals += bG;
    if (aG > bG) aWins++;
    else if (bG > aG) bWins++;
    else draws++;
  }

  const record = el('div', 'match-h2h__record');
  const bar = el('div', 'match-h2h__bar');
  for (const [n, cls] of [[aWins, 'home'], [draws, 'draw'], [bWins, 'away']]) {
    if (!n) continue;
    const seg = el('span', `match-h2h__seg match-h2h__seg--${cls}`);
    seg.style.flex = String(n);
    bar.appendChild(seg);
  }
  const legend = el('div', 'match-h2h__legend');
  const fig = (n, label, cls) => {
    const node = el('div', `match-h2h__fig match-h2h__fig--${cls}`);
    node.append(el('b', '', String(n)), el('span', '', label));
    return node;
  };
  legend.append(
    fig(aWins, t('compare.h2h.won', { team: aName }), 'home'),
    fig(draws, t('compare.h2h.drawn'), 'draw'),
    fig(bWins, t('compare.h2h.won', { team: bName }), 'away'),
  );
  const goals = el('div', 'match-h2h__goals');
  goals.append(
    el('span', 'match-h2h__goals-label', t('compare.h2h.goalsLabel')),
    el('b', 'match-h2h__goals-score', `${aGoals}–${bGoals}`),
  );
  record.append(bar, legend, goals);
  card.appendChild(record);

  const PAGE_SIZE = 5;
  const totalPages = Math.ceil(h2h.length / PAGE_SIZE);
  const navSlot = el('div', 'compare-h2h__nav');
  const list = el('div', 'match-h2h');
  card.append(navSlot, list);
  const renderH2hPage = (h2hPage) => {
    navSlot.replaceChildren();
    if (totalPages > 1) navSlot.appendChild(paginator(h2hPage, totalPages, renderH2hPage, true));
    list.replaceChildren();
    const start = h2hPage * PAGE_SIZE;
    for (const m of h2h.slice(start, start + PAGE_SIZE)) {
      const row = el('div', 'match-h2h__row is-match-link');
      row.tabIndex = 0;
      row.setAttribute('role', 'link');
      row.title = t('match.open');
      row.addEventListener('click', () => { if (typeof openMeeting === 'function') openMeeting(m); });
      row.addEventListener('keydown', (event) => {
        if (event.target === row && (event.key === 'Enter' || event.key === ' ')) {
          event.preventDefault();
          if (typeof openMeeting === 'function') openMeeting(m);
        }
      });
      const winner = m.home_goals > m.away_goals ? 'home' : m.home_goals < m.away_goals ? 'away' : '';
      const home = el('span', `match-h2h__team${winner === 'home' ? ' is-winner' : ''}`, m.home);
      const away = el('span', `match-h2h__team match-h2h__team--away${winner === 'away' ? ' is-winner' : ''}`, m.away);
      row.append(
        el('span', 'match-h2h__date', String(m.season)),
        home,
        el('b', 'match-h2h__score', `${m.home_goals}–${m.away_goals}`),
        away,
        el('span', 'match-h2h__spacer'),
      );
      list.appendChild(row);
    }
  };
  renderH2hPage(0);
  return card;
}

function compareLinksCard(aId, bId, aName, bName) {
  const card = matchCard(t('match.links'), '');
  card.classList.add('match-links-card');
  const list = el('nav', 'match-links compare-links');
  const crestThumb = (id, name) => {
    const well = el('div', 'match-links__crest');
    well.setAttribute('aria-hidden', 'true');
    const crest = teamLogo(id, name, true);
    if (crest) well.appendChild(crest);
    return well;
  };
  for (const [id, name] of [[aId, aName], [bId, bName]]) {
    const b = el('button', 'overview-tool');
    b.type = 'button';
    b.append(crestThumb(id, name));
    const text = el('span', 'overview-tool__text');
    text.appendChild(el('span', 'overview-tool__title', t('match.link.club', { team: name })));
    b.appendChild(text);
    b.addEventListener('click', () => openTeamView(id, name));
    list.appendChild(b);
  }
  card.appendChild(list);
  return card;
}

function renderCompare(report) {
  const holder = $('#compare-output');
  holder.replaceChildren();

  const aId = $('#compare-a').value;
  const bId = $('#compare-b').value;
  // A club cannot play itself.
  for (const option of $('#compare-a').options) option.disabled = option.value === bId;
  for (const option of $('#compare-b').options) option.disabled = option.value === aId;
  const venue = state.compareVenue === 'neutral' ? 'neutral' : 'home';

  // The pair (and non-default venue) in the address, so the page can be shared.
  const pair = new URLSearchParams(window.location.search);
  pair.set('compare', `${aId}:${bId}`);
  if (venue !== 'home') pair.set('venue', venue);
  else pair.delete('venue');
  window.history.replaceState(entryState(), '', `${window.location.pathname}?${pair.toString()}${window.location.hash}`);

  const aName = teamNameById(aId);
  const bName = teamNameById(bId);
  const aRating = ratingById(aId);
  const bRating = ratingById(bId);
  const aMeta = teamMetaById(aId);
  const bMeta = teamMetaById(bId);
  const priced = priceCompare(report.model, aId, bId, aRating, bRating, venue);

  const hero = compareHero(report, { aId, bId, aName, bName, aRating, bRating, aMeta, bMeta, venue, priced });

  const main = el('div', 'match-main');
  main.append(
    compareOddsCard(aName, bName, aId, venue, priced),
    compareGridCard(aName, bName, priced),
  );
  const stats = compareStatsCard(report, { aId, bId, aName, bName, aMeta, bMeta });
  if (stats) main.appendChild(stats);

  // Overlapping Play-Style comparison (Eliteserien 2025+, silently omitted when unavailable)
  const season = Number(report?.league?.season);
  if (season >= 2025 && typeof fetchMatchExtras === 'function') {
    const styleSlot = el('div', 'compare-style-slot');
    main.appendChild(styleSlot);
    fetchMatchExtras(season).then((doc) => {
      if (state.activeView !== 'compare') return;
      const sA = doc?.styles?.[String(aId)];
      const sB = doc?.styles?.[String(bId)];
      if (!sA || !sB || typeof renderPlayStyleRadar !== 'function') { styleSlot.remove(); return; }
      const kits = typeof matchKits === 'function' ? matchKits(aId, bId) : {};
      const card = renderPlayStyleRadar(sA, sB, doc.league_avg, doc.style_bounds, {
        aName, bName,
        aColor: kits.home || 'var(--home)',
        bColor: kits.away || 'var(--away)',
        title: t('style.matchTitle'),
        note: t('style.seasonNote', { season }),
      });
      if (card) styleSlot.replaceChildren(card);
      else styleSlot.remove();
    });
  }

  // Rating history card with All / 3 seasons / 1 season range toggle.
  const careerA = careerById(aId);
  const careerB = careerById(bId);
  let historySvg = null;
  if (careerA && careerB) {
    const histCard = matchCard(t('compare.ratingHistory'), '');
    const rangeSwitch = el('div', 'switch compare-history__range');
    rangeSwitch.setAttribute('role', 'group');
    rangeSwitch.setAttribute('aria-label', t('compare.range.label'));
    const currentRange = state.compareRange === '3y' || state.compareRange === '1y' ? state.compareRange : 'all';
    for (const [key, label] of [['all', t('compare.range.all')], ['3y', t('compare.range.3y')], ['1y', t('compare.range.1y')]]) {
      const btn = el('button', '', label);
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(currentRange === key));
      btn.addEventListener('click', () => {
        if (state.compareRange === key) return;
        state.compareRange = key;
        for (const other of rangeSwitch.children) other.setAttribute('aria-pressed', String(other === btn));
        drawCompareHistory(historySvg, careerA, careerB, aName, bName, key);
      });
      rangeSwitch.appendChild(btn);
    }
    histCard.querySelector('.match-card__head').appendChild(rangeSwitch);
    historySvg = svgEl('svg', { class: 'chart', role: 'img' });
    historySvg.setAttribute('aria-label', t('chart.ratingHistoryFor', { home: aName, away: bName }));
    histCard.appendChild(historySvg);
    const legend = el('div', 'legend');
    legend.appendChild(el('span', 'compare-legend__a', aName));
    legend.appendChild(el('span', 'compare-legend__b', bName));
    histCard.appendChild(legend);
    main.appendChild(histCard);
  }

  const side = el('aside', 'match-side');
  const cards = compareCardsCard(report, aId, bId, aName, bName, venue, priced);
  if (cards) side.appendChild(cards);
  side.append(
    compareH2hCard(aId, bId, aName, bName),
    compareLinksCard(aId, bId, aName, bName),
  );

  const split = el('div', 'match-split');
  split.append(main, side);
  holder.append(hero, split);

  // Drawn once on the page, so the chart can take its own width.
  if (historySvg && careerA && careerB) {
    drawCompareHistory(historySvg, careerA, careerB, aName, bName, state.compareRange || 'all');
  }
}

/* Like the club chart, a narrow container gets a viewBox of its own width:
   the 900-wide box read at a phone's ~0.36 scale left 4px text. The narrow
   box labels seasons as '16 and skips those that would crowd. */
let lastCompareChart = null;

function filterComparePoints(points, minYear) {
  if (!minYear) return points || [];
  return (points || []).filter((pt) => Number(String(pt[0]).slice(0, 4)) >= minYear);
}

/* Gentle centered Gaussian smoothing for the drawn rating curve, pinned at
   the first and last points so endpoints (including current Elo) stay exact. */
function smoothCompareRatings(points, radius) {
  const n = points.length;
  if (!radius || n < 3) return points;
  const sigma = Math.max(0.75, radius / 2);
  const twoSig2 = 2 * sigma * sigma;
  return points.map((pt, i) => {
    if (i === 0 || i === n - 1) return pt;
    const lo = Math.max(0, i - radius);
    const hi = Math.min(n - 1, i + radius);
    let sum = 0;
    let wSum = 0;
    for (let j = lo; j <= hi; j += 1) {
      const d = j - i;
      const w = Math.exp(-(d * d) / twoSig2);
      sum += points[j][1] * w;
      wSum += w;
    }
    return [pt[0], sum / wSum];
  });
}

/* Monotone cubic Hermite spline (Fritsch-Carlson) so the rating curve is
   smooth without ever overshooting peaks or troughs. */
function compareCurvePath(coords, tension = 0.7) {
  const n = coords.length;
  if (!n) return '';
  if (n === 1) return `M${coords[0][0].toFixed(1)},${coords[0][1].toFixed(1)}`;
  if (n === 2) return `M${coords[0][0].toFixed(1)},${coords[0][1].toFixed(1)} L${coords[1][0].toFixed(1)},${coords[1][1].toFixed(1)}`;
  const d = [];
  for (let i = 0; i < n - 1; i += 1) {
    const dx = coords[i + 1][0] - coords[i][0];
    d.push(dx ? (coords[i + 1][1] - coords[i][1]) / dx : 0);
  }
  const m = new Array(n).fill(0);
  m[0] = d[0];
  m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i += 1) {
    m[i] = d[i - 1] * d[i] <= 0 ? 0 : (2 * d[i - 1] * d[i]) / (d[i - 1] + d[i]);
  }
  for (let i = 0; i < n - 1; i += 1) {
    if (d[i] === 0) { m[i] = 0; m[i + 1] = 0; continue; }
    const a = m[i] / d[i];
    const b = m[i + 1] / d[i];
    const h = Math.hypot(a, b);
    if (h > 3) {
      const s = 3 / h;
      m[i] = s * a * d[i];
      m[i + 1] = s * b * d[i];
    }
  }
  let path = `M${coords[0][0].toFixed(1)},${coords[0][1].toFixed(1)}`;
  for (let i = 0; i < n - 1; i += 1) {
    const dx = coords[i + 1][0] - coords[i][0];
    const k = (dx / 3) * tension;
    const cp1x = coords[i][0] + dx / 3;
    const cp1y = coords[i][1] + m[i] * k;
    const cp2x = coords[i + 1][0] - dx / 3;
    const cp2y = coords[i + 1][1] - m[i + 1] * k;
    path += ` C${cp1x.toFixed(1)},${cp1y.toFixed(1)} ${cp2x.toFixed(1)},${cp2y.toFixed(1)} ${coords[i + 1][0].toFixed(1)},${coords[i + 1][1].toFixed(1)}`;
  }
  return path;
}

function drawCompareHistory(svg, careerA, careerB, labelA, labelB, range = 'all') {
  const box = svg.getBoundingClientRect().width || 900;
  const narrow = box < SHAPE_NARROW;
  lastCompareChart = { svg, careerA, careerB, labelA, labelB, range, narrow };
  const width = narrow ? Math.round(box) : 900;
  const height = narrow ? 240 : 320;
  const pad = narrow ? { top: 14, right: 10, bottom: 34, left: 40 } : { top: 14, right: 18, bottom: 34, left: 46 };
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  svg.replaceChildren();

  // SVG accessibility: title doubles as the accessible name
  const title = svgEl('title');
  title.textContent = t('chart.ratingHistoryFor', { home: labelA, away: labelB });
  svg.appendChild(title);

  const rawAll = [...(careerA.points || []), ...(careerB.points || [])];
  if (!rawAll.length) return;
  const maxYear = Math.max(...rawAll.map((pt) => Number(String(pt[0]).slice(0, 4))));
  const minYear = range === '1y' ? maxYear : range === '3y' ? maxYear - 2 : null;
  let series = [filterComparePoints(careerA.points, minYear), filterComparePoints(careerB.points, minYear)];
  let all = series.flat();
  if (!all.length) {
    series = [careerA.points || [], careerB.points || []];
    all = series.flat();
  }
  const times = all.map(pointTime);
  const ratings = all.map((point) => point[1]);
  const tMin = Math.min(...times);
  const tMax = Math.max(...times);
  let rMin = Math.min(...ratings);
  let rMax = Math.max(...ratings);
  const rPad = (rMax - rMin) * 0.08 || 20;
  rMin -= rPad;
  rMax += rPad;
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const x = (t) => pad.left + ((t - tMin) / (tMax - tMin || 1)) * plotW;
  const y = (r) => pad.top + (1 - (r - rMin) / (rMax - rMin || 1)) * plotH;

  // Ticks on round ratings (1, 2 or 5 x 10^n apart, four to six of them), not
  // the range cut into equal quarters, which gave 1456, 1559, 1662...
  const rough = (rMax - rMin) / 5;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const tickStep = [1, 2, 5, 10].map((m) => m * magnitude).find((v) => v >= rough);
  for (let value = Math.ceil(rMin / tickStep) * tickStep; value <= rMax; value += tickStep) {
    svg.appendChild(svgEl('line', { class: 'grid-line', x1: pad.left, x2: width - pad.right, y1: y(value), y2: y(value) }));
    const tick = svgEl('text', { class: 'tick', x: pad.left - 8, y: y(value) + 3.5, 'text-anchor': 'end' });
    tick.textContent = String(Math.round(value));
    svg.appendChild(tick);
  }

  svg.appendChild(svgEl('line', { class: 'axis-line', x1: pad.left, x2: width - pad.right, y1: height - pad.bottom, y2: height - pad.bottom }));
  svg.appendChild(svgEl('line', { class: 'axis-line', x1: pad.left, x2: pad.left, y1: pad.top, y2: height - pad.bottom }));

  // One vertical tick per season present, so the axis reads as years.
  const seen = new Set();
  let lastLabelX = -Infinity;
  for (const point of all) {
    const year = point[0].slice(0, 4);
    if (seen.has(year)) continue;
    seen.add(year);
    const px = x(Math.max(tMin, Math.min(tMax, Date.parse(`${year}-01-01T12:00:00Z`))));
    svg.appendChild(svgEl('line', { class: 'grid-line', x1: px, x2: px, y1: pad.top, y2: height - pad.bottom }));
    if (px - lastLabelX < (narrow ? 26 : 30)) continue;
    lastLabelX = px;
    const label = svgEl('text', { class: 'tick', x: px, y: height - pad.bottom + 15, 'text-anchor': 'middle' });
    label.textContent = narrow ? `’${year.slice(2)}` : year;
    svg.appendChild(label);
  }

  const colors = ['var(--home)', 'var(--away)'];
  const smoothRadius = range === '1y' ? 1 : range === '3y' ? 2 : 4;
  series.forEach((points, index) => {
    if (!points.length) return;
    const drawn = smoothCompareRatings(points, smoothRadius);
    const coords = drawn.map((point) => [x(pointTime(point)), y(point[1])]);
    svg.appendChild(svgEl('path', {
      class: `compare-line compare-line--${index === 0 ? 'a' : 'b'}`,
      d: compareCurvePath(coords),
      style: `stroke: ${colors[index]}`,
    }));
    const last = points[points.length - 1];
    svg.appendChild(svgEl('circle', { cx: x(pointTime(last)), cy: y(last[1]), r: 3, style: `fill: ${colors[index]}` }));
  });

  const xTitle = svgEl('text', { class: 'axis-title', x: pad.left + plotW / 2, y: height - 4, 'text-anchor': 'middle' });
  xTitle.textContent = t('compare.season');
  svg.appendChild(xTitle);
  // A narrow box has no room beside the tick labels; the heading above the
  // chart already names the rating.
  if (!narrow) {
    const yTitle = svgEl('text', { class: 'axis-title', x: -(pad.top + plotH / 2), y: 12, transform: 'rotate(-90)', 'text-anchor': 'middle' });
    yTitle.textContent = t('compare.rating');
    svg.appendChild(yTitle);
  }

  // Crosshair + tooltip reading out both clubs' rating at the hovered date.
  const line = svgEl('line', { class: 'crosshair', y1: pad.top, y2: height - pad.bottom, x1: -10, x2: -10 });
  line.style.opacity = '0';
  svg.appendChild(line);
  // Parsed once per series: this runs on every pointermove.
  const seriesTimes = series.map((points) => points.map(pointTime));
  const nearest = (index, localX) => {
    const times = seriesTimes[index];
    if (!times.length) return -1;
    let best = 0;
    for (let i = 1; i < times.length; i += 1) {
      if (Math.abs(x(times[i]) - localX) < Math.abs(x(times[best]) - localX)) best = i;
    }
    return best;
  };
  const surface = svgEl('rect', { x: pad.left, y: pad.top, width: plotW, height: plotH, fill: 'transparent' });
  surface.addEventListener('pointermove', (event) => {
    const rect = svg.getBoundingClientRect();
    const localX = (event.clientX - rect.left) * (width / rect.width);
    const ia = nearest(0, localX);
    const ib = nearest(1, localX);
    const pa = ia >= 0 ? series[0][ia] : null;
    const pb = ib >= 0 ? series[1][ib] : null;
    if (!pa && !pb) return;
    const px = pa && pb
      ? (x(seriesTimes[0][ia]) + x(seriesTimes[1][ib])) / 2
      : x(pa ? seriesTimes[0][ia] : seriesTimes[1][ib]);
    line.setAttribute('x1', px);
    line.setAttribute('x2', px);
    line.style.opacity = '1';
    const refPoint = pa || pb;
    const when = new Date(pointTime(refPoint)).toLocaleDateString(localeDate(), { month: 'short', year: 'numeric' });
    const parts = [];
    if (pa) parts.push(`<b>${esc(labelA)}</b> ${Math.round(pa[1])}`);
    if (pb) parts.push(`<b>${esc(labelB)}</b> ${Math.round(pb[1])}`);
    showTooltip(event, `${parts.join(' · ')}<br>${when}`);
  });
  surface.addEventListener('pointerleave', () => {
    line.style.opacity = '0';
    hideTooltip();
  });
  svg.appendChild(surface);
}

/* The all-time meetings between clubs (/data/h2h.json): the Compare page's
   alone, and most of what careers.json used to hold, so they are fetched when
   Compare first asks and it is drawn again when they land. Compact on the wire
   ([date, season, home_id, away_id, goals, goals, home_name, away_name], the
   names as indexes), expanded here to what the page reads. */
function expandH2h(data, shortener = shortName) {
  const names = (data.names || []).map(shortener);
  const meetings = {};
  for (const [key, rows] of Object.entries(data.matches || {})) {
    const normKey = key.split('\t').sort().join('\t');
    meetings[normKey] = rows.map(([date, season, homeId, awayId, homeGoals, awayGoals, home, away]) => ({
      date, season, home_id: homeId, away_id: awayId, home_goals: homeGoals, away_goals: awayGoals,
      home: names[home], away: names[away],
    }));
  }
  return meetings;
}

let h2hRequested = false;
function requestH2h() {
  if (state.h2h || h2hRequested) return;
  h2hRequested = true;
  fetch('/data/h2h.json')
    .then((response) => {
      if (!response.ok) throw new Error(`/data/h2h.json ${response.status}`);
      return response.json();
    })
    .then((data) => {
      state.h2h = expandH2h(data);
      if (state.activeView === 'compare' || state.activeView === 'match') render();
    })
    .catch((error) => {
      console.warn('[Boot] h2h.json unavailable', error);
      track('load_error', { file: 'h2h', message: error.message });
    });
}

if (typeof module !== 'undefined') {
  module.exports = { surfaceEdge, matchOdds, scoreGrid, blendOdds, topScorelines, priceCompare, expandH2h };
}
