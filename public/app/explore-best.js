/* ---------- explore: best and worst matches of all time (viz=best) ----- */

/* Every scored league match since 2015 (`exciting-matches.json`, best first),
   ranked by match value: the best one large, the rest as a list, and beside it
   how the values spread, which seasons and which clubs gave the most great
   matches. The order turns the page round: worst first, and the summaries
   count the poor matches instead. Filters for league, season, club (neutral or that club's own view)
   and three marks; each summary leaves its own filter out, so it shows what
   picking another value would give. The helpers above the drawing are DOM-free
   for the node suite. */

const BEST_PAGE = 50;
/* Rows a page: fewer on a phone, where the summaries come after the list. */
const bestPage = () => (typeof window !== 'undefined' && window.matchMedia?.('(max-width: 760px)').matches ? 20 : BEST_PAGE);
const BEST_GREAT = 8; // a great match on the 1-10 scale
const BEST_TOP = 9;
const BEST_POOR = 4; // the other end: a poor match is under this
const BEST_BOTTOM = 3;
const BEST_FLAGS = ['comeback', 'red', 'derby'];
const BEST_LEAGUE_NAMES = { eliteserien: 'Eliteserien', obosligaen: 'OBOS-ligaen' };
const BEST_URL = { league: 'bl', season: 'bs', club: 'bc', view: 'bv', flags: 'bf', order: 'bo' };
const BEST_LEAGUE_PARAM = { eliteserien: 'es', obosligaen: 'obos' };

const bestRate = (raw) => (typeof excitementRating === 'function' ? excitementRating(raw, 'post') : Math.round(raw * 100) / 10);
// A derby is geography (helpers.js DERBIES); a rivalry alone does not get the tag.
const bestIsDerby = typeof isDerby === 'function'
  ? isDerby
  : (typeof require === 'function' ? require('./helpers.js').isDerby : () => false);
const bestTier = (rating) => (typeof excitementTier === 'function' ? excitementTier(rating) : 'average');

/* Whether a rating is one the summaries count: great, or poor when the worst come first. */
const bestCounts = (rating, order) => (order === 'worst' ? rating < BEST_POOR : rating >= BEST_GREAT);

function bestDefaults() {
  return { order: 'best', league: 'all', season: null, club: null, view: 'neutral', flags: [], shown: bestPage(), focus: null };
}

/* The file's compact rows as objects, in its order (best first); kept per payload. */
const bestRowsCache = new WeakMap();
function bestMatchesAll(data) {
  if (bestRowsCache.has(data)) return bestRowsCache.get(data);
  const rows = (data?.matches || []).map((m) => {
    const [
      matchId, date, season, leagueIdx, round, homeId, awayId, hg, ag,
      neutral, homeRaw, awayRaw, homeXg, awayXg, yellows, reds, swing, lowXg, derby,
      comeback, homeCb, awayCb, goals,
    ] = m;
    return {
      match_id: String(matchId), date, season: Number(season), league: data.leagues?.[leagueIdx] || 'eliteserien', round,
      home_id: String(homeId), away_id: String(awayId), hg, ag, raw: neutral, homeRaw, awayRaw,
      xg: homeXg != null && awayXg != null ? [homeXg, awayXg] : null,
      yellows: yellows ?? null, reds: reds ?? 0, swing: swing ?? null, lowXg: lowXg ?? null, derby: derby || 0,
      isDerby: Boolean(derby) && bestIsDerby(String(homeId), String(awayId)),
      comeback: comeback ?? 0, homeCb: homeCb ?? 0, awayCb: awayCb ?? 0,
      goals: Array.isArray(goals) ? goals : null,
    };
  });
  bestRowsCache.set(data, rows);
  return rows;
}

/* The matches a filter keeps, best first (or worst first, `order`), each with the score it ranks by
   (`score`, raw) and its rating. `skip` leaves one filter out (league, season
   or club) for the summary that picks it. The club's own view ranks by that
   club's score and reads the comeback from its side. */
function bestFilter(data, filter, { skip = null } = {}) {
  const f = { ...bestDefaults(), ...filter };
  const club = f.club != null && skip !== 'club' ? String(f.club) : null;
  const own = club && f.view === 'club';
  const out = [];
  for (const m of bestMatchesAll(data)) {
    if (skip !== 'league' && f.league !== 'all' && m.league !== f.league) continue;
    if (skip !== 'season' && f.season != null && m.season !== Number(f.season)) continue;
    if (club && m.home_id !== club && m.away_id !== club) continue;
    const home = own && m.home_id === club;
    const score = own ? (home ? m.homeRaw : m.awayRaw) : m.raw;
    if (score == null) continue;
    const comeback = own ? (home ? m.homeCb : m.awayCb) : m.comeback;
    if (f.flags.includes('comeback') && !(comeback >= 0.5)) continue;
    if (f.flags.includes('red') && !(m.reds > 0)) continue;
    if (f.flags.includes('derby') && !m.isDerby) continue;
    out.push({ ...m, score, comeback, rating: bestRate(score) });
  }
  const dir = f.order === 'worst' ? -1 : 1;
  out.sort((a, b) => dir * (b.score - a.score) || String(b.date).localeCompare(String(a.date)));
  return out;
}

/* Half-point bins from the lowest rating in the file to 9.5 (10.0 joins it). */
function bestBins(rows, lowest) {
  const start = Math.floor(Math.min(lowest, BEST_TOP) * 2) / 2;
  const bins = [];
  for (let v = start; v <= 9.5 + 1e-9; v += 0.5) bins.push({ from: Math.round(v * 10) / 10, n: 0 });
  for (const row of rows) {
    const at = Math.min(bins.length - 1, Math.max(0, Math.floor((row.rating - start) * 2 + 1e-9)));
    bins[at].n += 1;
  }
  return bins;
}

/* Per season and league: matches, and how many of them count (bestCounts). */
function bestSeasons(rows, order = 'best') {
  const out = new Map();
  for (const row of rows) {
    if (!out.has(row.season)) out.set(row.season, {});
    const cell = out.get(row.season);
    cell[row.league] ||= { n: 0, hits: 0 };
    cell[row.league].n += 1;
    if (bestCounts(row.rating, order)) cell[row.league].hits += 1;
  }
  return out;
}

/* Clubs by their count of great matches (or poor ones, `order`), then by share of them. */
function bestClubs(rows, order = 'best') {
  const out = new Map();
  for (const row of rows) {
    for (const id of [row.home_id, row.away_id]) {
      const club = out.get(id) || { id, n: 0, total: 0 };
      club.total += 1;
      if (bestCounts(row.rating, order)) club.n += 1;
      out.set(id, club);
    }
  }
  return [...out.values()].filter((c) => c.n > 0).sort((a, b) => (b.n - a.n) || (b.n / b.total - a.n / a.total));
}

/* The marks a match earns, strongest first: what made it. */
function bestTags(m) {
  const tags = [];
  if (m.comeback >= 0.5) tags.push({ kind: 'comeback', key: 'team.exciting.tagComeback' });
  if (m.swing != null && m.swing >= 1.1) tags.push({ kind: 'moment', key: 'team.exciting.tagMoment' });
  if (m.lowXg > 0) tags.push({ kind: 'screamer', key: 'team.exciting.tagScreamer' });
  if (m.isDerby) tags.push({ kind: 'derby', key: 'match.ref.chip.derby' });
  if (m.reds > 0) tags.push({ kind: 'red', key: m.reds === 1 ? 'team.exciting.tagRedOne' : 'team.exciting.tagRedMany', n: m.reds });
  if (m.hg + m.ag >= 6) tags.push({ kind: 'goals', key: 'best.goals', n: m.hg + m.ag });
  return tags;
}

/* The goals in order for the timeline: each its minute's label, where it sits
   on a 0-94 axis (added time just past 45 or 90, at most four minutes on), the
   side that scored and the score after it. `goals` is the payload's signed
   minutes, home positive (45+2 is 45.02). */
const BEST_AXIS = 94;
function bestGoals(goals) {
  let home = 0;
  let away = 0;
  return (goals || []).map((value) => {
    const side = value > 0 ? 'home' : 'away';
    const minute = Math.abs(value);
    const base = Math.floor(minute + 1e-9);
    const added = Math.round((minute - base) * 100);
    if (side === 'home') home += 1; else away += 1;
    return {
      side, label: added ? `${base}+${added}'` : `${base}'`, score: `${home}–${away}`,
      at: Math.min(BEST_AXIS, base + Math.min(added, 8) * 0.5) / BEST_AXIS,
    };
  });
}

/* The filter from the address (?bo=worst&bl=es&bs=2024&bc=viking&bv=club&bf=comeback,red), and back. */
function bestFromParams(params) {
  const f = bestDefaults();
  if (params.get(BEST_URL.order) === 'worst') f.order = 'worst';
  const league = Object.keys(BEST_LEAGUE_PARAM).find((k) => BEST_LEAGUE_PARAM[k] === params.get(BEST_URL.league));
  if (league) f.league = league;
  const season = Number(params.get(BEST_URL.season));
  if (Number.isInteger(season) && season > 2000) f.season = season;
  if (params.get(BEST_URL.club)) f.club = params.get(BEST_URL.club);
  if (f.club && params.get(BEST_URL.view) === 'club') f.view = 'club';
  f.flags = (params.get(BEST_URL.flags) || '').split(',').filter((x) => BEST_FLAGS.includes(x));
  return f;
}
function bestToParams(f, params) {
  const put = (key, value) => (value ? params.set(key, value) : params.delete(key));
  put(BEST_URL.order, f.order === 'worst' ? 'worst' : '');
  put(BEST_URL.league, BEST_LEAGUE_PARAM[f.league] || '');
  put(BEST_URL.season, f.season != null ? String(f.season) : '');
  put(BEST_URL.club, f.club || '');
  put(BEST_URL.view, f.club && f.view === 'club' ? 'club' : '');
  put(BEST_URL.flags, f.flags.join(','));
  return params;
}

/* ---------- drawing ---------------------------------------------------- */

let bestToken = 0;
async function renderBest(report, body) {
  const token = ++bestToken;
  if (!body.querySelector('.best')) body.replaceChildren(el('p', 'explore-empty', t('best.loading')));
  const data = await loadExcitingMatches();
  if (token !== bestToken || state.activeView !== 'explore' || state.exploreItem !== 'best') return;
  if (!data?.matches?.length) {
    body.replaceChildren(el('p', 'explore-empty', t('best.unavailable')));
    return;
  }
  if (!state.best) state.best = bestFromParams(new URLSearchParams(window.location.search));
  drawBest(body, data);
}

const bestName = (data, id) => {
  const raw = data.teams?.[id] || String(id);
  return typeof shortName === 'function' ? shortName(raw) : raw;
};
/* A text with its own wording when the worst come first (`<key>.worst`). */
const bestText = (f, key, vars) => t(f.order === 'worst' ? `${key}.worst` : key, vars);
const bestDate = (iso) => new Date(`${iso}T12:00:00Z`).toLocaleDateString(localeDate(), { day: 'numeric', month: 'short', year: 'numeric' });
const BEST_CHEVRON = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>';

function bestPill(m, size = '') {
  const pill = el('span', `team-match__exc-pill team-match__exc-pill--${bestTier(m.rating)} best-pill${size ? ` best-pill--${size}` : ''}`, m.rating.toFixed(1));
  pill.title = t('team.exciting.scoreTip', { n: m.rating.toFixed(1) });
  return pill;
}

function openBestMatch(m, node) {
  if (typeof findMatch === 'function' && findMatch(m.match_id)) openMatchView(m.match_id, node, 'best');
  else if (typeof openMeeting === 'function') {
    // Another season's match loads that season first: say so on the row until it opens.
    node.classList.add('is-loading');
    node.setAttribute('aria-busy', 'true');
    Promise.resolve(openMeeting({ date: m.date, season: m.season, home_id: m.home_id, away_id: m.away_id }, 'best'))
      .finally(() => { node.classList.remove('is-loading'); node.removeAttribute('aria-busy'); });
  }
}

function drawBest(body, data) {
  const f = state.best;
  const params = bestToParams(f, new URLSearchParams(window.location.search));
  const query = params.toString();
  window.history.replaceState(typeof entryState === 'function' ? entryState() : window.history.state, '',
    `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`);

  const keep = document.activeElement?.dataset?.bestKey || null;
  const rows = bestFilter(data, f);
  // `from` is the button pressed, for the ones under the list, which gets longer or shorter above them.
  const set = (patch, from = null) => {
    Object.assign(state.best, { shown: bestPage(), focus: null }, patch);
    const draw = () => drawBest(body, data);
    if (from) holdSpot(from, draw, () => body.querySelector(`[data-best-key="${CSS.escape(from.dataset.bestKey)}"]`));
    else draw();
  };

  const wrap = el('div', 'best');
  wrap.appendChild(bestBar(data, f, set));
  const layout = el('div', 'best__layout');
  const main = el('div', 'best__main');
  if (rows.length) {
    if (f.focus) {
      const at = rows.findIndex((m) => m.match_id === String(f.focus));
      if (at >= f.shown) f.shown = Math.ceil((at + 1) / bestPage()) * bestPage();
    }
    main.append(bestHero(rows[0], data, f), bestList(rows, data, f, () => drawBest(body, data)));
  } else {
    const empty = el('div', 'best-empty');
    empty.appendChild(el('p', '', t('best.empty')));
    const reset = el('button', 'best-more', t('best.reset'));
    reset.type = 'button';
    reset.dataset.bestKey = 'reset';
    reset.addEventListener('click', () => set({ ...bestDefaults(), order: f.order }));
    empty.appendChild(reset);
    main.appendChild(empty);
  }
  const side = el('aside', 'best__side');
  side.setAttribute('aria-label', t('best.side'));
  side.append(bestDistSection(data, rows, f), bestSeasonsSection(data, f, set), bestClubsSection(data, f, set));
  layout.append(main, side);
  wrap.appendChild(layout);
  const putBack = holdPlace(body);         // the filter bar scrolls sideways on a phone
  body.replaceChildren(wrap);
  putBack();

  if (keep) body.querySelector(`[data-best-key="${keep}"]`)?.focus({ preventScroll: true });
  if (f.focus) {
    const row = body.querySelector(`[data-match="${CSS.escape(String(f.focus))}"]`);
    if (row) {
      row.classList.add('is-focus');
      requestAnimationFrame(() => row.scrollIntoView({ block: 'center', behavior: 'instant' }));
    }
  }
}

function bestBar(data, f, set) {
  const bar = el('div', 'best__bar');

  const order = el('div', 'switch best__order');
  order.setAttribute('role', 'group');
  order.setAttribute('aria-label', t('best.order.label'));
  for (const value of ['best', 'worst']) {
    const btn = el('button', '', t(`best.order.${value}`));
    btn.type = 'button';
    btn.dataset.bestKey = `order-${value}`;
    btn.setAttribute('aria-pressed', String(f.order === value));
    btn.addEventListener('click', () => { if (f.order !== value) set({ order: value }); });
    order.appendChild(btn);
  }
  bar.appendChild(order);

  const league = el('div', 'switch best__league');
  league.setAttribute('role', 'group');
  league.setAttribute('aria-label', t('best.league.label'));
  for (const [value, label] of [['all', t('best.league.all')], ['eliteserien', 'Eliteserien'], ['obosligaen', 'OBOS-ligaen']]) {
    const btn = el('button', '', label);
    btn.type = 'button';
    btn.dataset.bestKey = `league-${value}`;
    btn.setAttribute('aria-pressed', String(f.league === value));
    btn.addEventListener('click', () => { if (f.league !== value) set({ league: value }); });
    league.appendChild(btn);
  }
  bar.appendChild(league);

  const pick = (key, label, text, options, value, onPick) => {
    const btn = el('button', `best__pick${value ? ' is-set' : ''}`);
    btn.type = 'button';
    btn.dataset.bestKey = key;
    btn.setAttribute('aria-haspopup', 'listbox');
    btn.setAttribute('aria-expanded', 'false');
    btn.setAttribute('aria-label', `${label}: ${text}`);
    btn.append(el('span', '', text));
    btn.insertAdjacentHTML('beforeend', BEST_CHEVRON);
    btn.addEventListener('click', () => {
      if (typeof openPickMenu === 'function') openPickMenu(btn, { label, options, value, onPick });
    });
    return btn;
  };
  const seasons = [...new Set(data.matches.map((m) => Number(m[2])))].sort((a, b) => b - a);
  bar.appendChild(pick('season', t('best.season.label'), f.season != null ? String(f.season) : t('best.season.all'),
    [{ value: '', text: t('best.season.all') }, ...seasons.map((s) => ({ value: String(s), text: String(s) }))],
    f.season != null ? String(f.season) : '', (v) => set({ season: v ? Number(v) : null })));

  const inLeague = new Set();
  for (const m of bestMatchesAll(data)) {
    if (f.league === 'all' || m.league === f.league) { inLeague.add(m.home_id); inLeague.add(m.away_id); }
  }
  if (f.club) inLeague.add(String(f.club));
  const clubs = [...inLeague].map((id) => ({ value: id, text: bestName(data, id) }))
    .sort((a, b) => a.text.localeCompare(b.text, 'nb'));
  bar.appendChild(pick('club', t('best.club.label'), f.club ? bestName(data, f.club) : t('best.club.all'),
    [{ value: '', text: t('best.club.all') }, ...clubs], f.club || '', (v) => set({ club: v || null, view: 'neutral' })));

  if (f.club) {
    const view = el('div', 'switch switch--compact best__view');
    view.setAttribute('role', 'group');
    view.setAttribute('aria-label', t('team.exciting.modeLabel'));
    for (const [value, label] of [['neutral', t('team.exciting.neutral')], ['club', t('team.exciting.positive', { team: bestName(data, f.club) })]]) {
      const btn = el('button', '', label);
      btn.type = 'button';
      btn.dataset.bestKey = `view-${value}`;
      btn.setAttribute('aria-pressed', String(f.view === value));
      btn.addEventListener('click', () => { if (f.view !== value) set({ view: value }); });
      view.appendChild(btn);
    }
    bar.appendChild(view);
  }

  const chips = el('div', 'best__chips');
  chips.setAttribute('role', 'group');
  chips.setAttribute('aria-label', t('best.flags.label'));
  for (const flag of BEST_FLAGS) {
    const on = f.flags.includes(flag);
    const btn = el('button', 'best__chip');
    btn.type = 'button';
    btn.dataset.bestKey = `flag-${flag}`;
    btn.setAttribute('aria-pressed', String(on));
    if (flag === 'red') btn.appendChild(el('span', 'best__card'));
    btn.appendChild(document.createTextNode(t(`best.flag.${flag}`)));
    btn.addEventListener('click', () => set({ flags: on ? f.flags.filter((x) => x !== flag) : [...f.flags, flag] }));
    chips.appendChild(btn);
  }
  bar.appendChild(chips);
  return bar;
}

function bestTeam(data, id, away, cls) {
  const name = bestName(data, id);
  const side = el('span', `${cls} ${cls}--${away ? 'away' : 'home'}`);
  const crest = teamLogo(id, name, true);
  const label = el('span', `${cls}-name`, name);
  side.append(...(away ? [crest, label] : [label, crest]).filter(Boolean));
  return side;
}

function bestHero(m, data, f) {
  const hero = el('button', 'best-hero');
  hero.type = 'button';
  hero.dataset.bestKey = 'hero';
  hero.dataset.match = m.match_id;
  hero.setAttribute('aria-label', bestText(f, 'best.heroAria', {
    home: bestName(data, m.home_id), away: bestName(data, m.away_id), score: `${m.hg}–${m.ag}`, n: m.rating.toFixed(1),
  }));

  const head = el('span', 'best-hero__head');
  const meta = el('span', 'best-hero__meta');
  meta.append(el('b', '', '#1'), document.createTextNode(` · ${BEST_LEAGUE_NAMES[m.league]} · ${t('best.round', { n: m.round })} · ${bestDate(m.date)}`));
  head.append(meta, bestPill(m, 'lg'));
  hero.appendChild(head);

  const teams = el('span', 'best-hero__teams');
  const score = el('span', 'best-hero__score');
  score.appendChild(el('span', 'best-hero__goals', `${m.hg}–${m.ag}`));
  if (m.xg) score.appendChild(el('span', 'best-hero__xg', `xG ${num(m.xg[0], 2)}–${num(m.xg[1], 2)}`));
  teams.append(bestTeam(data, m.home_id, false, 'best-hero__side'), score, bestTeam(data, m.away_id, true, 'best-hero__side'));
  hero.appendChild(teams);
  const timeline = bestTimeline(m);
  if (timeline) hero.appendChild(timeline);

  const tags = bestTags(m);
  if (tags.length) hero.appendChild(el('span', 'best-hero__why', tags.map((tag) => t(tag.key, { n: tag.n })).join(' · ')));
  hero.addEventListener('click', () => openBestMatch(m, hero));
  return hero;
}

/* The goals along the match, home above the line and away below, each with its
   minute; labels that would touch move out a row. Half-time is the tick. */
function bestTimeline(m) {
  const goals = bestGoals(m.goals);
  if (!goals.length) return null;
  const line = el('span', 'best-tl');
  line.setAttribute('role', 'img');
  line.setAttribute('aria-label', t('best.timeline', { goals: goals.map((g) => `${g.label} ${g.score}`).join(', ') }));
  const track = el('span', 'best-tl__track');
  const half = el('span', 'best-tl__half');
  half.style.left = `${(45 / BEST_AXIS) * 100}%`;
  track.appendChild(half);
  line.appendChild(track);
  const last = { home: [-1, -1], away: [-1, -1] };
  for (const goal of goals) {
    const rows = last[goal.side];
    let row = rows.findIndex((x) => goal.at - x >= 0.075);
    if (row < 0) row = rows[0] <= rows[1] ? 0 : 1;
    rows[row] = goal.at;
    const mark = el('span', `best-tl__goal best-tl__goal--${goal.side}`);
    mark.style.left = `${goal.at * 100}%`;
    mark.style.setProperty('--i', String(goals.indexOf(goal)));
    mark.title = `${goal.label} ${goal.score}`;
    const label = el('span', `best-tl__min${goal.at < 0.04 ? ' is-start' : goal.at > 0.96 ? ' is-end' : ''}`, goal.label);
    label.style.setProperty('--row', String(row));
    mark.appendChild(label);
    line.appendChild(mark);
  }
  const ends = el('span', 'best-tl__ends');
  ends.setAttribute('aria-hidden', 'true');
  ends.append(el('span', '', "0'"), el('span', '', t('best.halfTime')), el('span', '', "90'"));
  line.appendChild(ends);
  return line;
}

function bestRow(m, rank, data) {
  const li = el('li', '');
  const row = el('button', 'best-row');
  row.type = 'button';
  row.dataset.match = m.match_id;
  row.dataset.bestKey = `m-${m.match_id}`;
  row.appendChild(el('span', 'best-row__rank', String(rank)));

  const middle = el('span', 'best-row__body');
  const meta = el('span', 'best-row__meta');
  meta.appendChild(el('span', '', `${bestDate(m.date)} · ${BEST_LEAGUE_NAMES[m.league]}`));
  // The red card first: it is a glyph, so it stays when a narrow row cuts the words after it.
  const marks = bestTags(m).sort((a, b) => (b.kind === 'red') - (a.kind === 'red'));
  for (const tag of marks) {
    if (tag.kind === 'moment' || tag.kind === 'screamer' || tag.kind === 'goals') continue;
    if (tag.kind === 'red') {
      const card = el('span', 'best__card');
      card.setAttribute('role', 'img');
      card.setAttribute('aria-label', t(tag.key, { n: tag.n }));
      card.title = t(tag.key, { n: tag.n });
      meta.appendChild(card);
    } else {
      meta.appendChild(el('span', 'best-row__tag', t(tag.key)));
    }
  }
  const teams = el('span', 'best-row__teams');
  teams.append(bestTeam(data, m.home_id, false, 'best-row__team'), el('span', 'best-row__score', `${m.hg}–${m.ag}`), bestTeam(data, m.away_id, true, 'best-row__team'));
  middle.append(meta, teams);
  row.appendChild(middle);
  row.appendChild(bestPill(m));
  row.addEventListener('click', () => openBestMatch(m, row));
  li.appendChild(row);
  return li;
}

function bestList(rows, data, f, redraw) {
  const section = el('section', 'best-list');
  const head = el('div', 'best-list__head');
  head.appendChild(el('h3', 'best-list__title', t('best.list.title')));
  head.appendChild(el('span', 'best-list__count', t('best.count', { n: num(rows.length) })));
  section.appendChild(head);
  if (rows.length > 1) {
    const list = el('ol', 'best-list__rows');
    list.start = 2;
    rows.slice(1, f.shown).forEach((m, i) => list.appendChild(bestRow(m, i + 2, data)));
    section.appendChild(list);
  }
  if (rows.length > f.shown) {
    const foot = el('div', 'best-list__foot');
    const more = el('button', 'best-more', t('best.more', { n: Math.min(bestPage(), rows.length - f.shown) }));
    more.type = 'button';
    more.dataset.bestKey = 'more';
    more.addEventListener('click', () => { f.shown += bestPage(); redraw(); });
    foot.append(el('span', 'best-list__shown', t('best.shown', { a: num(f.shown), n: num(rows.length) })), more);
    section.appendChild(foot);
  }
  return section;
}

function bestSection(title, lead) {
  const section = el('section', 'best-sec');
  section.appendChild(el('h3', 'best-sec__title', title));
  if (lead) section.appendChild(el('p', 'best-sec__lead', lead));
  return section;
}

function bestDistSection(data, rows, f) {
  const worst = f.order === 'worst';
  const top = rows.filter((m) => (worst ? m.rating < BEST_BOTTOM : m.rating >= BEST_TOP)).length;
  const section = bestSection(t('best.dist.title'), bestText(f, 'best.dist.lead', { n: num(top) }));
  const lowest = Math.min(...bestMatchesAll(data).map((m) => bestRate(m.raw)));
  const bins = bestBins(rows, lowest);
  const max = Math.max(1, ...bins.map((b) => b.n));
  const chart = el('div', 'best-dist');
  chart.setAttribute('role', 'img');
  chart.setAttribute('aria-label', bestText(f, 'best.dist.aria', { n: num(rows.length), top: num(top) }));
  const axis = el('div', 'best-axis');
  axis.setAttribute('aria-hidden', 'true');
  for (const bin of bins) {
    const bar = el('span', `best-dist__bar best-dist__bar--${bestTier(bin.from)}${bestCounts(bin.from, f.order) ? ' is-counted' : ''}`);
    bar.style.height = `${bin.n ? Math.max(2, (bin.n / max) * 100) : 0}%`;
    const upper = bin.from >= 9.5 ? '10.0' : (bin.from + 0.4).toFixed(1);
    bar.title = t('best.dist.tip', { a: bin.from.toFixed(1), b: upper, n: num(bin.n) });
    chart.appendChild(bar);
    axis.appendChild(el('span', '', Number.isInteger(bin.from) ? String(bin.from) : ''));
  }
  section.append(chart, axis);
  return section;
}

function bestSeasonsSection(data, f, set) {
  const section = bestSection(t('best.seasons.title'), bestText(f, 'best.seasons.lead'));
  const rows = bestFilter(data, f, { skip: 'season' });
  const bySeason = bestSeasons(rows, f.order);
  const seasons = [...new Set(data.matches.map((m) => Number(m[2])))].sort((a, b) => a - b);
  const leagues = f.league === 'all' ? ['eliteserien', 'obosligaen'] : [f.league];
  const share = (cell) => (cell && cell.n ? cell.hits / cell.n : null);
  const max = Math.max(0.05, ...seasons.flatMap((s) => leagues.map((l) => share(bySeason.get(s)?.[l]) || 0)));

  if (leagues.length > 1) {
    const legend = el('div', 'best-legend');
    for (const l of leagues) {
      const item = el('span', 'best-legend__item');
      item.append(el('i', `best-legend__key best-seasons__bar--${l}`), document.createTextNode(BEST_LEAGUE_NAMES[l]));
      legend.appendChild(item);
    }
    section.appendChild(legend);
  }
  const chart = el('div', `best-seasons${f.season != null ? ' has-pick' : ''}`);
  chart.setAttribute('role', 'group');
  chart.setAttribute('aria-label', t('best.seasons.title'));
  const axis = el('div', 'best-axis');
  axis.setAttribute('aria-hidden', 'true');
  for (const season of seasons) {
    const col = el('button', 'best-seasons__col');
    col.type = 'button';
    col.dataset.bestKey = `season-${season}`;
    col.setAttribute('aria-pressed', String(f.season === season));
    const parts = [];
    for (const l of leagues) {
      const cell = bySeason.get(season)?.[l];
      const s = share(cell);
      const bar = el('span', `best-seasons__bar best-seasons__bar--${l}`);
      bar.style.height = `${s ? (s / max) * 100 : 0}%`;
      col.appendChild(bar);
      parts.push(`${BEST_LEAGUE_NAMES[l]} ${s != null ? `${num(s * 100, 1)} %` : '–'}${cell ? ` (${num(cell.hits)}/${num(cell.n)})` : ''}`);
    }
    const label = t('best.seasons.tip', { season, parts: parts.join(', ') });
    col.setAttribute('aria-label', label);
    col.title = label;
    col.addEventListener('click', () => set({ season: f.season === season ? null : season }, col));
    chart.appendChild(col);
    axis.appendChild(el('span', '', String(season).slice(2)));
  }
  section.append(chart, axis);
  return section;
}

function bestClubsSection(data, f, set) {
  const section = bestSection(t('best.clubs.title'), bestText(f, 'best.clubs.lead'));
  const clubs = bestClubs(bestFilter(data, f, { skip: 'club' }), f.order).slice(0, 8);
  if (!clubs.length) {
    section.appendChild(el('p', 'best-sec__lead', bestText(f, 'best.clubs.none')));
    return section;
  }
  const list = el('ol', `best-clubs${f.order === 'worst' ? ' best-clubs--worst' : ''}`);
  const top = clubs[0].n;
  clubs.forEach((club, i) => {
    const li = el('li', '');
    const btn = el('button', 'best-club');
    btn.type = 'button';
    btn.dataset.bestKey = `club-${club.id}`;
    btn.setAttribute('aria-pressed', String(String(f.club) === club.id));
    const name = bestName(data, club.id);
    btn.title = bestText(f, 'best.clubs.tip', { n: num(club.n), total: num(club.total) });
    btn.setAttribute('aria-label', `${name}: ${btn.title}`);
    const track = el('span', 'best-club__track');
    const fill = el('i', 'best-club__fill');
    fill.style.width = `${(club.n / top) * 100}%`;
    track.appendChild(fill);
    btn.append(el('span', 'best-club__rank', String(i + 1)), teamLogo(club.id, name, true) || el('span', ''),
      el('span', 'best-club__name', name), track, el('span', 'best-club__n', num(club.n)));
    btn.addEventListener('click', () => set(String(f.club) === club.id ? { club: null, view: 'neutral' } : { club: club.id, view: 'neutral' }, btn));
    li.appendChild(btn);
    list.appendChild(li);
  });
  section.appendChild(list);
  return section;
}

if (typeof module !== 'undefined') {
  module.exports = { BEST_PAGE, bestGoals, bestDefaults, bestMatchesAll, bestFilter, bestBins, bestSeasons, bestClubs, bestTags, bestFromParams, bestToParams };
}
