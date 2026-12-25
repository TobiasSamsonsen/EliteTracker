/* ---------- match view --------------------------------------------- */

/* One match on a page of its own (?view=match&match=<id>): the header with
   both clubs, then the model's odds, the result against its chances once
   played, the scoreline grid and the two sides side by side; what the match
   decides and where to go next in a column beside them. Everything comes
   from the reports already loaded: a fixture's own odds, or for a result the
   odds rebuilt from both ratings going into it (as `scoreResult` does), and
   the stakes from the report of the evening before. */

/* The match and its division's report, looked up in every loaded division. */
function findMatch(id) {
  for (const [slug, report] of Object.entries(state.reports || {})) {
    const fixture = (report.fixtures || []).find((m) => String(m.match_id) === String(id));
    if (fixture) return { slug, report, match: fixture, played: false };
    const result = (report.results || []).find((m) => String(m.match_id) === String(id));
    if (result) return { slug, report, match: result, played: true };
  }
  return null;
}

/* `origin`: the card pressed, which the view grows out of (runMatchTransition). */
function openMatchView(id, origin = null, from = null) {
  const found = findMatch(id);
  if (!found) return;
  const source = from || state.activeView || 'unknown';
  if (typeof track === 'function') track('match_open', { from: source });
  state.matchId = String(id);
  state.matchTab = 'overview';
  if (found.slug !== state.league) state.league = found.slug;
  switchView('match', { origin });
}

/* Clicking a card (not a button or link inside it) opens its match. */
/* An earlier meeting (h2h.json carries no match id): the result with that
   date and those two clubs, in the loaded season or, for an older one, after
   loading its season -- the season picker then shows that season, as it
   would if the reader had picked it. */
function findMeeting(m) {
  for (const report of Object.values(state.reports || {})) {
    const hit = (report.results || []).find((r) => r.date === m.date
      && String(r.home_id) === String(m.home_id) && String(r.away_id) === String(m.away_id));
    if (hit) return hit;
  }
  return null;
}

async function openMeeting(m, from = null) {
  const source = from || state.activeView || 'h2h';
  const hit = findMeeting(m);
  if (hit) { openMatchView(hit.match_id, null, source); return; }
  if (Number(m.season) === Number(state.season) || typeof loadSeason !== 'function') return;
  // Find the match id in that season's report first (the fetch is cached, so
  // loadSeason reuses it), then load the season with the new match already
  // set: its draw then writes a new history entry instead of rewriting the
  // match the reader came from (Back must find that one in its own season).
  let id = null;
  try {
    const all = await fetchedReport(reportUrl(Number(m.season)));
    for (const report of Object.values(all || {})) {
      const r = (report.results || []).find((x) => x.date === m.date
        && String(x.home_id) === String(m.home_id) && String(x.away_id) === String(m.away_id));
      if (r) { id = String(r.match_id); break; }
    }
  } catch { /* the season load below reports a failure itself */ }
  if (!id) return;
  // The new entry is pushed here, before anything draws: a draw while the old
  // season is still up then only rewrites this entry (the season load's own
  // draw gives it its ?season=), never the match the reader came from.
  const params = new URLSearchParams(window.location.search);
  params.set('view', 'match');
  params.set('match', id);
  params.set('season', String(m.season));
  window.history.replaceState({ ...(window.history.state || {}), y: window.scrollY }, '');
  window.history.pushState({ n: historyDepth() + 1 }, '', `${window.location.pathname}?${params.toString()}`);
  lastPageKey = pageKeyOf(params);
  state.matchId = id;
  state.activeView = 'match';
  if (typeof track === 'function') track('match_open', { from: source });
  await loadSeason(Number(m.season));
  window.scrollTo({ top: 0, behavior: 'instant' });
  const found = findMatch(id);
  if (found && found.slug !== state.league) { state.league = found.slug; render(); }
}

function linkToMatch(node, id) {
  if (!id) return;
  node.classList.add('is-match-link');
  // The card the match view shrinks back into when it closes (matchCardOnPage).
  node.dataset.matchOpen = String(id);
  node.title = t('match.open');
  // A real link for a crawler, a screen reader and the keyboard; it takes no room, and the whole card
  // is the target for a pointer (a new tab with Ctrl, Cmd or the middle button, as on any link).
  const found = typeof findMatch === 'function' ? findMatch(id) : null;
  const a = el('a', 'visually-hidden match-link', found ? `${found.match.home}–${found.match.away}` : t('match.open'));
  a.href = `/kamp/${found?.report.league.season || state.season}/${id}/`;
  const newTab = (event) => event.metaKey || event.ctrlKey || event.shiftKey || event.button === 1;
  a.addEventListener('click', (event) => {
    if (newTab(event)) return;
    event.preventDefault();
    openMatchView(id, node);
  });
  node.appendChild(a);
  node.addEventListener('click', (event) => {
    if (event.target.closest('button, a, input, select')) return;
    if (newTab(event)) window.open(a.href, '_blank', 'noopener');
    else openMatchView(id, node);
  });
  node.addEventListener('auxclick', (event) => {
    if (event.button === 1 && !event.target.closest('button, a, input, select')) window.open(a.href, '_blank', 'noopener');
  });
}

/* A division's fixture list or one club's, and a round: pages of their own (pages.py), so plain links. */
function fixtureListPath(league, team = null) {
  if (team) return `/terminliste/${clubSlug(team)}/`;
  return league === 'obosligaen' ? '/terminliste/obos-ligaen/' : '/terminliste/';
}
const roundPath = (league, season, round) => `/${league === 'obosligaen' ? 'obos-ligaen' : 'eliteserien'}/${season}/runde-${round}/`;

/* The odds and the scoreline grid. A fixture carries its own odds; a result
   gets them again from both ratings as they stood before it. The grid is
   the model's Poisson grid with each outcome's cells scaled to those odds,
   so its sums match the bar above it (as `topScorelines` does). */
function priceMatch(report, match, played) {
  const model = report.model;
  let homeRating = match.home_rating;
  let awayRating = match.away_rating;
  if (played) {
    const changes = buildRatingChanges(state.careers);
    const before = (id) => {
      const entry = changes.get(`${id}|${match.date}`);
      return entry ? entry.rating - entry.change : null;
    };
    homeRating = before(match.home_id);
    awayRating = before(match.away_id);
  }
  if (homeRating == null || awayRating == null || !model?.attack_defence) return null;
  const elo = matchOdds(model, homeRating + surfaceEdge(model, match.home_id, match.away_id), awayRating);
  const odds = played ? blendOdds(model, elo, match.home_id, match.away_id)
    : { gap: elo.gap, home_win: match.home_win, draw: match.draw, away_win: match.away_win };
  const raw = scoreGrid(model, match.home_id, match.away_id, odds.gap / 400);
  const outcome = (i, j) => (i > j ? 'home_win' : i === j ? 'draw' : 'away_win');
  const own = { home_win: 0, draw: 0, away_win: 0 };
  raw.forEach((row, i) => row.forEach((p, j) => { own[outcome(i, j)] += p; }));
  const grid = raw.map((row, i) => row.map((p, j) => (own[outcome(i, j)] > 0 ? p * odds[outcome(i, j)] / own[outcome(i, j)] : 0)));
  // The goals each side was expected to score: the grid's own means.
  const expected = [0, 0];
  grid.forEach((row, i) => row.forEach((p, j) => { expected[0] += i * p; expected[1] += j * p; }));
  return { odds, grid, homeRating, awayRating, expected };
}

function matchCard(title, note) {
  const card = el('div', 'match-card');
  const head = el('div', 'match-card__head');
  head.appendChild(el('h2', 'match-card__title', title));
  if (note) head.appendChild(el('span', 'match-card__note', note));
  card.appendChild(head);
  return card;
}

function matchHeader(report, match, played, priced) {
  const head = el('div', 'match-card match-head');
  // Each side's wash is the shirt it plays this match in.
  const kits = typeof matchKits === 'function' ? matchKits(match.home_id, match.away_id) : {};
  if (kits.home) head.style.setProperty('--home-tint', kits.home);
  if (kits.away) head.style.setProperty('--away-tint', kits.away);

  const top = el('div', 'match-head__top');
  const back = el('button', 'team-back match-head__back');
  back.type = 'button';
  back.setAttribute('aria-label', t('team.back'));
  back.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M15 6l-6 6 6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  back.addEventListener('click', () => goBackOr(() => switchView('matches')));
  // As FotMob lays it out: back on the left, the competition and round in
  // the middle, and the date (with the kick-off before the match) centred on
  // a line of its own above the board.
  const title = [report.league.name, match.round ? t('played.round', { n: match.round }) : ''].filter(Boolean).join(' · ');
  const matchShare = shareButton({ title: `${match.home} – ${match.away}` });
  top.append(back, el('span', 'match-head__title', title), matchShare);
  head.appendChild(top);
  // The kick-off once: between the clubs before the match, beside the date after it (the score takes the middle).
  head.appendChild(el('div', 'match-head__date', longDate(match.date) + (played && match.time ? ` · ${match.time}` : '')));

  const changes = played ? buildRatingChanges(state.careers) : null;
  const row = (id) => report.table.find((r) => String(r.team_id) === String(id));
  const club = (id, name, rating) => {
    const side = el('button', 'match-head__club');
    side.type = 'button';
    side.addEventListener('click', () => openTeamView(id, name));
    const crest = teamLogo(id, name, true);
    if (crest) side.appendChild(crest);
    // A one-word name longer than ten letters gets a smaller size on phones rather than a break inside it.
    side.appendChild(el('span', `match-head__name${String(name).split(' ').some((w) => w.length > 10) ? ' is-long' : ''}`, name));
    const info = el('span', 'match-head__info');
    const change = changes?.get(`${id}|${match.date}`);
    const shown = change ? change.rating : rating;
    if (shown != null) info.appendChild(el('span', '', `${Math.round(shown)}`));
    if (change && change.change) {
      info.appendChild(el('b', `match-head__delta is-${change.change > 0 ? 'up' : 'down'}`, `${change.change > 0 ? '▲' : '▼'}${Math.abs(change.change)}`));
    }
    const r = row(id);
    if (r && !isPreseason(report)) info.appendChild(el('span', '', `· ${r.position}.`));
    side.appendChild(info);
    return side;
  };
  const board = el('div', 'match-head__board');
  const mid = el('div', 'match-head__mid');
  if (played) {
    // The dash in a span of its own, as on the match of the week: the tight tracking pressed it against the goals.
    const score = el('div', 'match-head__score', String(match.home_goals));
    score.append(el('span', 'match-head__dash', '–'), String(match.away_goals));
    mid.appendChild(score);
    mid.appendChild(el('div', 'match-head__sub', match.xg ? `${t('match.fulltime')} · xG ${num(match.xg[0], 1)}–${num(match.xg[1], 1)}` : t('match.fulltime')));
  } else {
    mid.appendChild(el('div', 'match-head__time', match.time || '–'));
    mid.appendChild(el('div', 'match-head__sub', t('match.kickoff')));
  }
  board.append(
    club(match.home_id, match.home, priced?.homeRating),
    mid,
    club(match.away_id, match.away, priced?.awayRating));
  head.appendChild(board);

  // Native mobile drill-in top bar: '< Back' | round (morphs to mini-score on scroll) | Share.
  if (typeof PHONE_SHEETS !== 'undefined' && PHONE_SHEETS.matches && typeof setMobileDrillBar === 'function') {
    const drillTitle = el('span', 'masthead__title', title);
    const compactScore = played ? `${match.home} ${match.home_goals}–${match.away_goals} ${match.away}` : `${match.home} – ${match.away}`;
    let io = null;
    if (typeof IntersectionObserver === 'function') {
      io = new IntersectionObserver((entries) => {
        const visible = entries[0]?.isIntersecting ?? true;
        drillTitle.textContent = visible ? title : compactScore;
      }, { rootMargin: '-56px 0px 0px 0px', threshold: 0 });
      io.observe(board);
    }
    setMobileDrillBar({
      back: () => goBackOr(() => switchView('matches')),
      mid: drillTitle,
      actions: [shareButton({ title: `${match.home} – ${match.away}` })],
      keepPickers: false,
      cleanup: () => io?.disconnect(),
    });
  }
  return head;
}

/* Predict's crowd for a match that has kicked off, from the static reveal file the game's hourly job
   deploys with the site (/data/predict/reveal/<season>_<league>_<round>.json): no Firestore read, so
   it costs the free plan nothing however many readers open the match. The game shows the crowd only
   after kick-off, so nobody can copy it; this follows the same rule. */
const CROWD_SHOWN_FROM = 5;     // fewer tips than this say more about the few than the crowd
const predictReveals = new Map(); // round key -> the reveal document, null when there is none, undefined while it loads
function predictCrowd(report, match) {
  if (!match.round || !report.league?.slug) return null;
  const key = `${report.league.season}_${report.league.slug}_${match.round}`;
  if (!predictReveals.has(key)) {
    predictReveals.set(key, undefined);
    fetch(`/data/predict/reveal/${key}.json`)
      .then((response) => (response.ok ? response.json() : null))
      .catch(() => null)
      .then((doc) => {
        predictReveals.set(key, doc || null);
        if (doc && state.activeView === 'match') renderMatchView();
      });
  }
  const doc = predictReveals.get(key);
  const entry = doc && Object.values(doc.matches || {}).find((m) => String(m.id) === String(match.match_id));
  return entry?.crowd && entry.crowd.n >= CROWD_SHOWN_FROM ? entry.crowd : null;
}

function matchOddsCard(match, played, priced, report) {
  const card = matchCard(t('match.odds'), played ? t('match.oddsBefore') : t('match.oddsModel'));
  if (!priced) { card.appendChild(el('p', 'match-card__empty', t('match.noOdds'))); return card; }
  const { odds } = priced;
  const bar = el('div', 'match-odds');
  // The figures once, under the bar: a thin bar shows the split, each
  // outcome's chance sits under its own end with what it is.
  const seg = (outcome, p) => {
    const s = el('span', 'odds__seg');
    s.dataset.outcome = outcome;
    s.style.flex = String(Math.max(p, 0.02));
    s.title = pct(p, 1);
    return s;
  };
  bar.append(seg('home', odds.home_win), seg('draw', odds.draw), seg('away', odds.away_win));
  card.appendChild(bar);
  const legend = el('div', 'match-odds__legend');
  const fig = (outcome, p, label) => {
    const item = el('div', `match-odds__item match-odds__item--${outcome}`);
    item.append(el('b', 'match-odds__pct', pct(p, 1)), el('span', 'match-odds__label', label));
    return item;
  };
  legend.append(
    fig('home', odds.home_win, match.home),
    fig('draw', odds.draw, t('hero.match.draw')),
    fig('away', odds.away_win, match.away));
  card.appendChild(legend);
  // After kick-off, one labelled line under the model's odds: what Predict's players thought, and the
  // way to one's own round there. The model's odds stay the headline.
  const crowd = played && report ? predictCrowd(report, match) : null;
  if (crowd) {
    const line = el('p', 'match-card__foot match-crowd');
    const pc = (v) => pct(v / 100);
    line.append(el('span', '', t('match.crowd', { h: pc(crowd.h), d: pc(crowd.d), a: pc(crowd.a), n: num(crowd.n) })));
    const go = setArrowLabel(el('button', 'match-crowd__go'), t('match.crowdGo'), 14);
    go.type = 'button';
    go.addEventListener('click', () => openPredict('match_crowd'));
    line.append(go);
    card.appendChild(line);
  }
  if (!played && typeof fixtureModifiers === 'function') {
    const tags = fixtureModifiers(match);
    if (tags.length) card.appendChild(el('p', 'match-card__foot', tags.join(' · ')));
  }
  return card;
}

function matchXgCard(match, priced) {
  if (!match.xg) return null;
  const card = matchCard(t('match.xgTitle'), '');
  // Three marks on one goals scale: the goals the model expected before kickoff (the grid's own mean, a
  // ring), the chances made (xG, the bar) and the goals scored (a line). The scale is numbered under the
  // two tracks, so the marks read as figures without a line of numbers beside each.
  const exp = priced?.expected || [null, null];
  const top = Math.max(2, Math.ceil(Math.max(match.xg[0], match.xg[1], match.home_goals, match.away_goals, exp[0] || 0, exp[1] || 0) + 0.25));
  const at = (v) => `${(v / top) * 100}%`;
  const lines = el('div', 'match-xg');
  const line = (name, goals, xg, expected, side) => {
    const row = el('div', 'match-xg__row');
    const track = el('div', 'match-xg__track');
    for (let k = 1; k < top; k += 1) {
      const grid = el('i', 'match-xg__grid');
      grid.style.left = at(k);
      track.appendChild(grid);
    }
    const fill = el('b', `match-xg__fill match-xg__fill--${side}`);
    fill.style.width = at(xg);
    const goalMark = el('i', 'match-xg__goals');
    goalMark.style.left = at(goals);
    track.append(fill, goalMark);
    if (expected != null) {
      const ring = el('i', 'match-xg__expected');
      ring.style.left = at(expected);
      track.appendChild(ring);
    }
    const tip = [
      expected != null ? `${t('match.expected')}: ${num(expected, 1)}` : null,
      `xG: ${num(xg, 1)}`,
      `${t('match.goals')}: ${goals}`,
    ].filter(Boolean).join('<br>');
    if (typeof attachTip === 'function') attachTip(track, `<b>${esc(name)}</b><br>${tip}`);
    track.setAttribute('aria-label', `${name}: ${tip.replace(/<br>/g, ', ')}`);
    track.setAttribute('role', 'img');
    row.append(el('span', 'match-xg__name', name), track);
    return row;
  };
  const hName = typeof shortName === 'function' ? shortName(match.home) : match.home;
  const aName = typeof shortName === 'function' ? shortName(match.away) : match.away;
  lines.append(line(hName, match.home_goals, match.xg[0], exp[0], 'home'), line(aName, match.away_goals, match.xg[1], exp[1], 'away'));
  // The goals scale, under the tracks' column.
  const axis = el('div', 'match-xg__row match-xg__row--axis');
  const ticks = el('div', 'match-xg__axis');
  ticks.setAttribute('aria-hidden', 'true');
  for (let k = 0; k <= top; k += 1) {
    const tick = el('span', 'match-xg__tick', String(k));
    tick.style.left = at(k);
    ticks.appendChild(tick);
  }
  axis.append(el('span', 'match-xg__name'), ticks);
  lines.appendChild(axis);
  card.appendChild(lines);
  // A key of the three marks, each drawn as it is on the tracks.
  const key = el('div', 'match-xg__key');
  const item = (cls, label) => {
    const node = el('span', 'match-xg__key-item');
    node.append(el('i', `match-xg__key-mark match-xg__key-mark--${cls}`), el('span', '', label));
    return node;
  };
  if (exp[0] != null) key.appendChild(item('expected', t('match.expected')));
  key.append(item('xg', 'xG'), item('goals', t('match.goals')));
  card.appendChild(key);
  return card;
}

/* The scoreline grid, 0-5 goals a side: the home side's goals down, the
   away side's across, each cell its chance; the final score outlined. */
function matchGridCard(match, played, priced) {
  if (!priced) return null;
  // A played match's grid is still the forecast: said in the head's note, as the odds card says it.
  const card = matchCard(t('match.grid'), played ? t('match.oddsBefore') : '');
  const head = card.querySelector('.match-card__head');
  head.classList.add('match-card__head--grid');
  const N = 6;
  const colors = matchGridColors();
  const wrap = el('div', 'match-grid');
  wrap.dataset.colors = colors;
  // The cells in the outcomes' colours or all in the accent; kept per browser.
  // Two small icons, each a 2x2 corner of the grid in its colours.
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
      paintMatchGrid(card);
    });
    pick.appendChild(btn);
  }
  head.appendChild(pick);
  const defaultNote = '';
  const gridNote = el('span', 'match-grid__note', defaultNote);
  let activeCell = null;
  const max = Math.max(...priced.grid.slice(0, N).flatMap((row) => row.slice(0, N)));
  wrap.appendChild(setArrowLabel(el('span', 'match-grid__axis match-grid__axis--away'), `${match.away} →`, 12));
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
      if (played && match.home_goals === i && match.away_goals === j) cell.classList.add('is-result');
      const label = `${match.home} ${i}–${j} ${match.away}: ${pct(p, 1)}`;
      cell.title = label;
      cell.tabIndex = 0;
      const inspect = () => {
        if (activeCell === cell) {
          cell.classList.remove('is-selected');
          activeCell = null;
          gridNote.textContent = defaultNote;
          gridNote.classList.remove('is-active');
          return;
        }
        activeCell?.classList.remove('is-selected');
        activeCell = cell;
        cell.classList.add('is-selected');
        gridNote.innerHTML = `<b>${esc(match.home)} ${i}–${j} ${esc(match.away)}</b> · ${pct(p, 1)}`;
        gridNote.classList.add('is-active');
      };
      cell.addEventListener('click', inspect);
      cell.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); inspect(); } });
      table.appendChild(cell);
    }
  }
  wrap.appendChild(setArrowLabel(el('span', 'match-grid__axis match-grid__axis--home'), `↓ ${match.home}`, 12));
  wrap.appendChild(table);
  // What the numbers are, centred under the cells.
  wrap.appendChild(gridNote);
  // Beside the grid (under it on a phone): the five likeliest scores as a
  // ranked list, each with a bar on the likeliest's scale.
  const top = [];
  priced.grid.forEach((row, i) => row.forEach((p, j) => top.push({ i, j, p })));
  top.sort((a, b) => b.p - a.p);
  const list = el('ol', 'match-top');
  list.appendChild(el('li', 'match-top__title', t('compare.scorelines')));
  top.slice(0, 5).forEach(({ i, j, p }, idx) => {
    const item = el('li', 'match-top__item');
    item.style.setProperty('--i', String(idx));
    if (played && match.home_goals === i && match.away_goals === j) item.classList.add('is-result');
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
  paintMatchGrid(card);
  return card;
}

const MATCH_GRID_COLORS_KEY = 'elitetracker-match-grid-colors';
// A corner of the scoreline grid: draws on the diagonal, an away win above
// it, a home win below; one colour fading off the likeliest for single.
const gridIcon = (fills) => `<svg class="ui-ico" viewBox="0 0 14 14" width="14" height="14" aria-hidden="true" focusable="false">${
  [[0, 0], [8, 0], [0, 8], [8, 8]].map(([x, y], k) => `<rect x="${x}" y="${y}" width="6" height="6" rx="1.5" style="${fills[k]}"/>`).join('')}</svg>`;
const GRID_COLORS_ICONS = {
  multi: gridIcon(['fill:var(--draw)', 'fill:var(--away)', 'fill:var(--home)', 'fill:var(--draw)']),
  single: gridIcon(['fill:var(--accent)', 'fill:var(--accent);opacity:.55', 'fill:var(--accent);opacity:.55', 'fill:var(--accent);opacity:.3']),
};
function matchGridColors() {
  try { return localStorage.getItem(MATCH_GRID_COLORS_KEY) === 'single' ? 'single' : 'multi'; } catch { return 'multi'; }
}

/* The grid's cells as the eye sees them. Strongly coloured red and blue look
   lighter than a grey of the same measured lightness (the Helmholtz-Kohlrausch
   effect), so each cell's CIELAB lightness L* is solved for so that its
   equivalent lightness after Fairchild & Pirrotta (1991),
     L** = L* + (2.5 - 0.025 L*) (0.116 |sin((h - 90) / 2)| + 0.085) C*,
   runs evenly with the chance: from the panel's at none to GRID_TOP at the
   likeliest, the same for a home win, a draw and an away win. The chroma
   grows with the chance (all of it by 40 % of the likeliest in light mode,
   only at the top in dark) and is cut to what sRGB can show at that L*.
   Painted again when the theme changes; the CSS colour stays the fallback. */
const GRID_TOP = { light: 42, dark: 62 };
/* How much of the model's lift each outcome gets, per theme, at 25, 60 and
   100 % of the likeliest (linear between, held flat outside). Measured by eye
   on 2026-12-05 on a matching grid, each ring of red and blue turned until it
   looked as bright as the grey draw cells in the same ring: the model's lift
   is off for this red and blue, and differently at each strength of colour
   (in dark mode the strongest cells even read darker than their measured
   lightness). Draws keep the full lift, the grey they were matched against. */
const HK_STRENGTH = {
  light: { home: [1.06, 0.11, 0.54], draw: 1, away: [1.5, 0.39, 0.39] },
  dark: { home: [-0.16, 0.23, 0.05], draw: 1, away: [0.41, 0.49, -0.15] },
};
const HK_RINGS = [0.25, 0.6, 1];
/* The grey's own top, in equivalent-lightness points above GRID_TOP at the
   likeliest, faded in from 60 % of it (by eye, 2026-12-05: the grey centre
   looked a touch dark, in dark mode clearly so). Strength can't do this: the grey has almost no
   chroma, so the model gives it next to no lift to take away. */
const DRAW_TOP_LIFT = { light: 2, dark: 6 };
function hkStrength(s, p) {
  if (!Array.isArray(s)) return s;
  if (p <= HK_RINGS[0]) return s[0];
  for (let k = 1; k < HK_RINGS.length; k++) {
    if (p <= HK_RINGS[k]) {
      const t = (p - HK_RINGS[k - 1]) / (HK_RINGS[k] - HK_RINGS[k - 1]);
      return s[k - 1] + (s[k] - s[k - 1]) * t;
    }
  }
  return s[s.length - 1];
}
const lab = (() => {
  const lin = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  const gam = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);
  const deg = Math.PI / 180;
  function hexLinear(hex) {
    const m = /^#([0-9a-f]{6})$/i.exec(hex.trim());
    return m ? [0, 2, 4].map((i) => lin(parseInt(m[1].slice(i, i + 2), 16) / 255)) : null;
  }
  // OKLCh (Björn Ottosson's OKLab) carries the colour: its hue holds steady
  // as the lightness moves, where CIELAB's blue turns purple.
  function oklch([r, g, b]) {
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787405 * b);
    const A = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s;
    const B = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s;
    return { L: 0.2104542553 * l + 0.7936177850 * m - 0.0040720329 * s, C: Math.hypot(A, B), h: Math.atan2(B, A) / deg };
  }
  function linear(L, C, h) {
    const A = C * Math.cos(h * deg), B = C * Math.sin(h * deg);
    const l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3;
    const m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3;
    const s = (L - 0.0894841775 * A - 1.2914855480 * B) ** 3;
    return [
      4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
      -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
      -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    ];
  }
  // CIELAB (D65) judges the lightness, since Fairchild & Pirrotta is fitted there.
  function cielab([r, g, b]) {
    const f = (t) => (t > 216 / 24389 ? Math.cbrt(t) : (24389 / 27 * t + 16) / 116);
    const fx = f((0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047);
    const fy = f(0.2126729 * r + 0.7151522 * g + 0.0721750 * b);
    const fz = f((0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883);
    const a = 500 * (fx - fy), bb = 200 * (fy - fz);
    return { L: 116 * fy - 16, C: Math.hypot(a, bb), h: Math.atan2(bb, a) / deg };
  }
  const equivalent = (rgb, strength = 1) => {
    const { L, C, h } = cielab(rgb);
    return L + strength * (2.5 - 0.025 * L) * (0.116 * Math.abs(Math.sin(((h - 90) / 2) * deg)) + 0.085) * C;
  };
  const fits = (rgb) => rgb.every((v) => v >= -1e-4 && v <= 1 + 1e-4);
  function maxChroma(L, h, want) {
    if (fits(linear(L, want, h))) return want;
    let lo = 0, hi = want;
    for (let k = 0; k < 20; k++) { const mid = (lo + hi) / 2; if (fits(linear(L, mid, h))) lo = mid; else hi = mid; }
    return lo;
  }
  // The colour of hue `h` and (at most) chroma `want` whose equivalent lightness is `target`.
  function solve(target, want, h, strength) {
    let lo = 0, hi = 1;
    for (let k = 0; k < 24; k++) {
      const mid = (lo + hi) / 2;
      if (equivalent(linear(mid, maxChroma(mid, h, want), h), strength) < target) lo = mid; else hi = mid;
    }
    const L = (lo + hi) / 2;
    return linear(L, maxChroma(L, h, want), h).map((v) => Math.min(1, Math.max(0, v)));
  }
  const css = (rgb) => `rgb(${rgb.map((v) => Math.round(255 * gam(v))).join(' ')})`;
  const luminance = ([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return { hexLinear, oklch, cielab, solve, css, luminance };
})();

function paintMatchGrid(scope = document) {
  const cells = scope.querySelectorAll('.match-grid__cell[data-p]');
  if (!cells.length) return;
  const style = getComputedStyle(document.documentElement);
  const dark = document.documentElement.dataset.resolvedTheme === 'dark';
  const panel = lab.hexLinear(style.getPropertyValue('--panel-sunk'));
  const tones = {};
  for (const name of ['home', 'draw', 'away', 'accent']) {
    const rgb = lab.hexLinear(style.getPropertyValue(`--${name}`));
    tones[name] = rgb && lab.oklch(rgb);
  }
  if (!panel || Object.values(tones).some((t) => !t)) return;
  const bottom = lab.cielab(panel).L;
  const top = GRID_TOP[dark ? 'dark' : 'light'];
  const contrast = (y1, y2) => (Math.max(y1, y2) + 0.05) / (Math.min(y1, y2) + 0.05);
  const inkY = lab.luminance(lab.hexLinear('#10171b'));
  for (const cell of cells) {
    const p = Number(cell.dataset.p);
    // Single colour: every cell in the accent, the model's full lift.
    const single = cell.closest('.match-grid')?.dataset.colors === 'single';
    const tone = tones[single ? 'accent' : cell.dataset.outcome];
    const lift = !single && cell.dataset.outcome === 'draw' ? DRAW_TOP_LIFT[dark ? 'dark' : 'light'] * Math.max(0, (p - 0.6) / 0.4) : 0;
    const rgb = lab.solve(bottom + (top - bottom) * p + lift, tone.C * Math.min(1, (dark ? 1 : 2.5) * p), tone.h, single ? 1 : hkStrength(HK_STRENGTH[dark ? 'dark' : 'light'][cell.dataset.outcome], p));
    cell.style.background = lab.css(rgb);
    // From a third of the likeliest up, white or near-black, whichever reads better.
    if (p >= 0.3) {
      const y = lab.luminance(rgb);
      cell.style.color = contrast(y, 1) >= contrast(y, inkY) ? '#fff' : '#10171b';
    } else cell.style.removeProperty('color');
  }
}
if (typeof MutationObserver !== 'undefined') {
  new MutationObserver(() => paintMatchGrid())
    .observe(document.documentElement, { attributes: true, attributeFilter: ['data-resolved-theme'] });
}

/* Rating, attack, defence and points as two bars from the middle, and each
   side's last five. Attack and defence as the table shows them: per cent
   better than the division's average. */
/* For a result, the two sides as they stood the evening before (that day's report, as the stakes card
   reads it) and their form from the results before it: not as they stand now. */
function matchCompareCard(report, match, played) {
  let source = report;
  if (played) {
    const day = (report.league.matchdays || []).findLast((d) => d.date < match.date)?.date || report.league.preseason;
    const eve = divisionOnDay(report, day);
    if (eve === undefined) {
      const card = matchCard(t('match.compare'), '');
      card.appendChild(el('p', 'match-card__empty', t('match.loading')));
      return card;
    }
    if (!eve?.table?.length) return null;
    source = eve;
  }
  const rows = source.table;
  const find = (id) => rows.find((r) => String(r.team_id) === String(id));
  const home = find(match.home_id);
  const away = find(match.away_id);
  if (!home || !away) return null;
  const card = matchCard(t('match.compare'), '');
  const avg = (key) => rows.reduce((s, r) => s + (r[key] || 0), 0) / rows.length;
  const attackAvg = avg('attack');
  const defenceAvg = avg('defence');
  const attack = (r) => (r.attack / attackAvg - 1) * 100;
  const defence = (r) => (1 - r.defence / defenceAvg) * 100;
  const pctText = (v) => `${v > 0.5 ? '+' : v < -0.5 ? '−' : ''}${Math.abs(Math.round(v))} %`;
  const list = el('div', 'match-cmp');
  const line = (label, hv, av, homeShareFn, text, { signed = false } = {}) => {
    const row = el('div', 'match-cmp__row');
    row.appendChild(el('span', 'match-cmp__label', label));
    const share = Math.max(12, Math.min(88, homeShareFn(hv, av) * 100));
    const bars = el('div', 'match-cmp__bars match-cmp__bars--converge');
    const homeFill = el('b', 'match-cmp__seg match-cmp__seg--home');
    homeFill.style.width = `calc(${share.toFixed(1)}% - 2px)`;
    const awayFill = el('b', 'match-cmp__seg match-cmp__seg--away');
    awayFill.style.width = `calc(${(100 - share).toFixed(1)}% - 2px)`;
    bars.append(homeFill, awayFill);
    const hvEl = el('span', `match-cmp__v${signed && hv < -0.5 ? ' is-neg' : ''}`, text(hv));
    const avEl = el('span', `match-cmp__v match-cmp__v--away${signed && av < -0.5 ? ' is-neg' : ''}`, text(av));
    row.append(hvEl, bars, avEl);
    if (hv !== av) row.classList.add(hv > av ? 'is-home-ahead' : 'is-away-ahead');
    return row;
  };
  const eloShare = (h, a) => 1 / (1 + 10 ** (-(h - a) / 400));
  const pctShare = (h, a) => 1 / (1 + Math.exp(-(h - a) / 22));
  const ptsShare = (h, a) => (h + a > 0 ? h / (h + a) : 0.5);
  list.append(
    line(t('match.elo'), home.rating, away.rating, eloShare, (v) => String(Math.round(v))),
    line(t('team.attack'), attack(home), attack(away), pctShare, pctText, { signed: true }),
    line(t('team.defence'), defence(home), defence(away), pctShare, pctText, { signed: true }));
  // Nothing to compare before either side has played.
  if (home.played || away.played) list.append(line(t('match.points'), home.points, away.points, ptsShare, (v) => String(v)));
  const forms = formByTeam(played ? (report.results || []).filter((r) => r.date < match.date) : report.results);
  if (forms[match.home]?.length || forms[match.away]?.length) {
    const formRow = el('div', 'match-cmp__row match-cmp__row--form');
    formRow.appendChild(el('span', 'match-cmp__label', t('match.form')));
    formRow.append(formChipsEl(forms[match.home]), el('span', ''), formChipsEl(forms[match.away]));
    list.appendChild(formRow);
  }
  card.appendChild(list);
  return card;
}

/* What is at stake in one match: each club's races, the biggest swing first, a race once per club,
   and the medals (Eliteserien's silver and bronze, `medal_stakes`) after the places. */
function matchStakeEntries(report, matchId) {
  const bySwing = (entries) => stakesForFixture(entries, matchId).sort((x, y) => y.swing - x.swing);
  const seen = new Set();
  return [...bySwing([...(report?.next_stakes || []), ...(report?.high_stakes || [])]), ...bySwing(report?.medal_stakes)]
    .filter((entry) => {
      const key = `${entry.team_id}|${entry.band_label}`;
      return !seen.has(key) && seen.add(key);
    });
}

/* What the match decides: for a fixture, each club's race and its chance
   after a win, a draw and a loss (the live report); for a result, the
   chance before and after, from the report of the evening before. */
function matchStakesCard(report, match, played) {
  const card = matchCard(t('match.stakes'), '');
  const body = el('div', 'match-stakes');
  let entries = [];
  if (played) {
    const day = (report.league.matchdays || []).findLast((d) => d.date < match.date)?.date || report.league.preseason;
    const eve = divisionOnDay(report, day);
    if (eve === undefined) { body.appendChild(el('p', 'match-card__empty', t('match.loading'))); card.appendChild(body); return card; }
    entries = matchStakeEntries(eve, match.match_id);
  } else {
    entries = matchStakeEntries(report, match.match_id);
  }
  const outcome = match.home_goals > match.away_goals ? 'home' : match.home_goals < match.away_goals ? 'away' : 'draw';
  const places = report.table.length;
  for (const entry of entries) {
    const bandObj = { label: entry.band_label, first: entry.band_first, last: entry.band_last, tone: entry.band_tone };
    const row = el('div', 'match-stakes__row');
    if (typeof bandColor === 'function') row.style.setProperty('--band', bandColor(bandObj, places));
    const head = el('div', 'match-stakes__head');
    const crest = teamLogo(entry.team_id, entry.team);
    if (crest) head.appendChild(crest);
    head.append(el('span', 'match-stakes__team', entry.team), el('span', 'match-stakes__band', shortBandLabel(bandObj, report)));
    row.appendChild(head);
    const relegation = entry.band_tone === 'relegation';
    const pWin = relegation ? entry.p_unfavourable : entry.p_favourable;
    const pLoss = relegation ? entry.p_favourable : entry.p_unfavourable;
    if (played) {
      const isHome = String(entry.team_id) === String(match.home_id);
      const result = outcome === 'draw' ? 'draw' : (outcome === 'home') === isHome ? 'win' : 'loss';
      const now = result === 'draw' ? entry.p_draw : result === 'win' ? pWin : pLoss;
      if (now == null) continue;
      row.classList.add((relegation ? now <= entry.p_baseline : now >= entry.p_baseline) ? 'is-up' : 'is-down');
      // One track, 0-100 %: the chance before as a tick, after as the fill.
      const track = el('div', 'match-stakes__track');
      const fill = el('b', 'match-stakes__fill');
      fill.style.width = `${now * 100}%`;
      const was = el('i', 'match-stakes__was');
      was.style.left = `${entry.p_baseline * 100}%`;
      track.append(fill, was);
      const figs = el('div', 'match-stakes__figs');
      const diff = (now - entry.p_baseline) * 100;
      figs.append(
        el('span', 'match-stakes__from', pct(entry.p_baseline, 1)),
        (() => { const a = el('span', 'match-stakes__arrow'); a.appendChild(uiIcon('arrow-right', 14)); return a; })(),
        el('b', 'match-stakes__to', pct(now, 1)),
        el('span', 'match-stakes__diff', `${diff >= 0 ? '+' : '−'}${num(Math.abs(diff), 1)} ${t('match.pp')}`));
      row.append(track, figs);
    } else {
      // Now, and after each of the club's own results, as tiles.
      const tiles = el('div', 'match-stakes__tiles');
      const tile = (label, p, cls) => {
        const node = el('div', `match-stakes__tile ${cls}`.trim());
        node.append(el('span', 'match-stakes__tile-label', label), el('b', '', pct(p, 1)));
        return node;
      };
      const tone = (p) => {
        const d = p - entry.p_baseline;
        if (Math.abs(d) <= 0.005) return '';
        return (relegation ? d < 0 : d > 0) ? 'is-up' : 'is-down';
      };
      tiles.appendChild(tile(t('match.now'), entry.p_baseline, 'is-now'));
      tiles.appendChild(tile(t('match.ifWin'), pWin, tone(pWin)));
      if (entry.p_draw != null) tiles.appendChild(tile(t('match.ifDraw'), entry.p_draw, tone(entry.p_draw)));
      tiles.appendChild(tile(t('match.ifLoss'), pLoss, tone(pLoss)));
      row.appendChild(tiles);
    }
    body.appendChild(row);
  }
  if (body.children.length) card.classList.add('match-stakes-card--active');
  else body.appendChild(el('p', 'match-card__empty', t('match.stakesNone')));
  card.appendChild(body);
  return card;
}

/* Earlier meetings: the record over all of them as a split bar (the home
   side's wins, draws, the away side's wins), then the last five, centred on
   their score. */
function matchH2hCard(match) {
  if (typeof requestH2h === 'function') requestH2h();
  const key = [String(match.home_id), String(match.away_id)].sort().join('\t');
  const all = ((state.h2h || {})[key] || []).filter((m) => m.date < match.date);
  if (!all.length) return null;
  const card = matchCard(t('compare.h2h'), t('match.h2hCount', { n: all.length }));
  const homeId = String(match.home_id);
  const from = (m) => {
    const [own, other] = String(m.home_id) === homeId ? [m.home_goals, m.away_goals] : [m.away_goals, m.home_goals];
    return own > other ? 'W' : own < other ? 'L' : 'D';
  };
  const count = { W: 0, D: 0, L: 0 };
  for (const m of all) count[from(m)]++;
  const record = el('div', 'match-h2h__record');
  const bar = el('div', 'match-h2h__bar');
  for (const [k, cls] of [['W', 'home'], ['D', 'draw'], ['L', 'away']]) {
    if (!count[k]) continue;
    const seg = el('span', `match-h2h__seg match-h2h__seg--${cls}`);
    seg.style.flex = String(count[k]);
    bar.appendChild(seg);
  }
  const legend = el('div', 'match-h2h__legend');
  const fig = (n, label, cls) => {
    const node = el('div', `match-h2h__fig match-h2h__fig--${cls}`);
    node.append(el('b', '', String(n)), el('span', '', label));
    return node;
  };
  legend.append(
    fig(count.W, t('compare.h2h.won', { team: match.home }), 'home'),
    fig(count.D, t('compare.h2h.drawn'), 'draw'),
    fig(count.L, t('compare.h2h.won', { team: match.away }), 'away'));
  // Goals over all the meetings, each club's own total.
  let goalsHome = 0;
  let goalsAway = 0;
  for (const m of all) {
    const homeHere = String(m.home_id) === homeId;
    goalsHome += homeHere ? m.home_goals : m.away_goals;
    goalsAway += homeHere ? m.away_goals : m.home_goals;
  }
  const goals = el('div', 'match-h2h__goals');
  goals.append(
    el('span', 'match-h2h__goals-label', t('compare.h2h.goalsLabel')),
    el('b', 'match-h2h__goals-score', `${goalsHome}–${goalsAway}`));
  record.append(bar, legend, goals);
  card.appendChild(record);

  const list = el('div', 'match-h2h');
  for (const m of [...all].sort((x, y) => y.date.localeCompare(x.date)).slice(0, 5)) {
    const row = el('div', 'match-h2h__row is-match-link');
    row.tabIndex = 0;
    row.setAttribute('role', 'link');
    row.title = t('match.open');
    row.addEventListener('click', () => openMeeting(m));
    row.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openMeeting(m); }
    });
    const winner = m.home_goals > m.away_goals ? 'home' : m.home_goals < m.away_goals ? 'away' : '';
    const home = el('span', `match-h2h__team${winner === 'home' ? ' is-winner' : ''}`, m.home);
    const away = el('span', `match-h2h__team match-h2h__team--away${winner === 'away' ? ' is-winner' : ''}`, m.away);
    row.append(el('span', 'match-h2h__date', String(m.season)),
      home, el('b', 'match-h2h__score', `${m.home_goals}–${m.away_goals}`), away, el('span', 'match-h2h__spacer'));
    list.appendChild(row);
  }
  card.appendChild(list);
  return card;
}

/* Where to go next, as the Matches sidebar does it: flat rows, each with
   the thumbnail the tool has everywhere else (the club's crest for its
   page, the two crests over the odds for Compare). */
function matchLinksCard(report, match, played) {
  const card = matchCard(t('match.links'), '');
  card.classList.add('match-links-card');
  const list = el('nav', 'match-links');
  const link = (thumb, title, short, onClick) => {
    const b = el('button', 'overview-tool');
    b.type = 'button';
    const text = el('span', 'overview-tool__text');
    text.appendChild(el('span', 'overview-tool__title', title));
    if (thumb) b.appendChild(thumb);
    b.appendChild(text);
    b.addEventListener('click', onClick);
    list.appendChild(b);
  };
  const thumb = (id) => (typeof exploreThumb === 'function' ? exploreThumb(id) : null);
  const crestThumb = (id, name) => {
    const well = el('div', 'match-links__crest');
    well.setAttribute('aria-hidden', 'true');
    const crest = teamLogo(id, name, true);
    if (crest) well.appendChild(crest);
    return well;
  };
  link(thumb('whatif'), t('match.link.whatif'), '', (event) => openTool('whatif', event.currentTarget));
  const homeRow = report.table.find((r) => String(r.team_id) === String(match.home_id));
  const compareThumb = typeof buildCompareThumb === 'function'
    ? buildCompareThumb(match.home_id, match.home, { team_id: match.away_id, team: match.away, rating: report.table.find((r) => String(r.team_id) === String(match.away_id))?.rating }, homeRow, report)
    : null;
  link(compareThumb, t('match.link.compare', { home: match.home, away: match.away }), '', () => openCompareWith(match.home_id, match.away_id));
  link(crestThumb(match.home_id, match.home), t('match.link.club', { team: match.home }), '', () => openTeamView(match.home_id, match.home));
  link(crestThumb(match.away_id, match.away), t('match.link.club', { team: match.away }), '', () => openTeamView(match.away_id, match.away));
  const { season, current_season: current, slug } = report.league;
  if (match.round && season >= current) {
    const a = el('a', 'team-next__list', t('match.link.round', { n: match.round }));
    a.href = roundPath(slug, season, match.round);
    card.firstElementChild.appendChild(a);
  }
  card.appendChild(list);
  return card;
}

/* "Uenig med modellen?": the question Predict asks (your chances against the model's), and one button
   that opens the game on the match's round with its card in view (the rest of the round right there),
   not a tip on this page: the stats pages load none of the game. Shown only while the match can be tipped: its round open (a week before
   the round's first kick-off) and its own kick-off ahead. */
function matchWhoCard(report, match, played) {
  if (played || !match.round || !report.league?.slug) return null;
  const kick = (f) => Date.parse(`${f.date}T${f.time || '12:00'}:00+01:00`);
  const roundMatches = (report.fixtures || []).filter((f) => f.round === match.round);
  if (!roundMatches.length) return null;
  const opens = Math.min(...roundMatches.map(kick)) - 7 * 86400000;
  const now = Date.now();
  if (kick(match) <= now) return null;
  const card = el('div', 'match-card match-who');
  // A small "Predict" over the question, as Overview's Predict card has it: this is the game, not more stats.
  card.appendChild(el('span', 'match-who__eyebrow', t('predict.title')));
  card.appendChild(el('h2', 'match-card__title match-who__title', t('match.who.title')));
  if (now < opens) {
    card.appendChild(el('p', 'match-card__empty', t('match.who.opens', { date: formatDate(new Date(opens).toISOString().slice(0, 10)) })));
    return card;
  }
  // What the reader is asked to disagree with: this match's model odds, crest to crest, on the site's
  // thin bar. The grey draw block is drawn as Predict's handle, a picture of the gesture, not a control.
  const line = el('div', 'match-who__line');
  const crest = (id, name) => teamLogo(id, name, true) || el('span', '');
  const bar = oddsBar(match.home, match.away, match);
  bar.classList.add('match-who__odds');
  const handle = bar.querySelector('.odds__seg[data-outcome="draw"]');
  if (handle) handle.classList.add('match-who__handle');
  line.append(crest(match.home_id, match.home), bar, crest(match.away_id, match.away));
  card.appendChild(line);
  const go = el('button', 'match-who__go');
  go.type = 'button';
  go.append(predictPill(t('match.who.go')));
  go.addEventListener('click', () => openPredict('match_who', { league: report.league.slug, round: match.round, match: match.match_id }));
  card.appendChild(go);
  return card;
}

/* ---- the referee ------------------------------------------------------------------- */

/* referees.json (about 190 KB: referee, cards and fouls per match since 2020) and its row helper,
   loaded once when a Match View first asks; the card is drawn again when they arrive, as the earlier
   meetings are. Nothing of the Dommere tool itself is loaded. */
let matchRefsPromise = null;
function matchReferees() {
  if (state.referees) return state.referees;
  if (!matchRefsPromise) {
    // Through loadScript, so the referee page's loader (renderRefereePage) knows it is in and does not load it twice.
    const helper = typeof expandReferees === 'function' ? Promise.resolve() : loadScript('/app/explore-referees-data.js');
    matchRefsPromise = Promise.all([helper, fetch('/data/referees.json').then((r) => (r.ok ? r.json() : null))])
      .then(([, data]) => {
        if (data && !state.referees) state.referees = { ...data, rows: expandReferees(data) };
      })
      .catch(() => { /* no card; nothing else on the page waits for it */ })
      .then(() => {
        if (state.activeView === 'match') renderMatchView();
        else if (state.activeView === 'compare' && state.reports?.[state.league]) renderCompare(state.reports[state.league]);
      });
  }
  return null;
}

/* Who refereed (played matches; an appointed referee before kick-off needs the scraper to fetch it),
   his style in the Dommere scatter's own words against his division's average, and the expected
   referee bias for this match: the card tilt every referee shares, from home advantage and strength. */
const REF_STYLE_FROM = 10;
/* The shared tilt, fitted on Eliteserien 2020-2026 (1,599 matches; a Poisson regression of a side's cards
   on being away and on the expected-points gap): base cards for an evenly matched home side, and the two
   effects in log cards (away x1.087, z 2.8; underdog x1.115 per expected point, z 7.9). */
const REF_BIAS = { base: 1.538, away: 0.0834, underdog: 0.1087 };      // the Dommere tool's "Alle (10+)": fewer matches say little about a style
/* A referee's name as a key: first and last name, lower case, æ ø å and accents folded. FotMob's match
   page and our data spell some names differently ("Mohammad Aslam" / "Mohammad Usman Aslam",
   "Joergen" / "Jørgen"). */
function refereeKey(name) {
  const folded = String(name).toLowerCase().replace(/ø/g, 'oe').replace(/æ/g, 'ae').replace(/å/g, 'aa')
    .normalize('NFD').replace(/[̀-ͯ]/g, '');
  const parts = folded.split(/[\s-]+/).filter(Boolean);
  return parts.length ? `${parts[0]} ${parts[parts.length - 1]}` : folded;
}

/* The referee card, built to be read at a glance: who and his style on top with his two rates against
   the division; then the match's expected cards as one big figure on a gauge against the league (and,
   once played, what it got); each side's share as card pips with its one or two biggest reasons.
   Neutral: amber marks more cards, never a club. */
const REF_PIPS_MAX = 6;

function signedPct(factor) {
  const d = Math.round((factor - 1) * 100);
  return `${d > 0 ? '+' : d < 0 ? '−' : '±'}${Math.abs(d)}${percentSign()}`;
}

/* Expected cards as card shapes: one per card, the last filled by its fraction (2.3: two and a third). */
function refCardPips(value) {
  const row = el('span', 'match-ref__pips');
  row.setAttribute('aria-hidden', 'true');
  const n = Math.min(REF_PIPS_MAX, Math.ceil(value - 1e-9));
  for (let i = 0; i < n; i += 1) {
    const pip = el('i', 'match-ref__pip');
    pip.style.setProperty('--fill', String(Math.max(0, Math.min(1, value - i))));
    row.appendChild(pip);
  }
  return row;
}

/* The cards a side got, as solid yellow and red cards (a 0 for none). */
function refGotCards(yellow, red) {
  const row = el('span', 'match-ref__got');
  row.appendChild(el('span', 'match-ref__gotlabel', t('match.ref.gotLabel')));
  const cards = el('span', 'match-ref__pips');
  for (let i = 0; i < yellow; i += 1) cards.appendChild(el('i', 'match-ref__pip match-ref__pip--yellow'));
  for (let i = 0; i < red; i += 1) cards.appendChild(el('i', 'match-ref__pip match-ref__pip--red'));
  if (!yellow && !red) cards.appendChild(el('span', 'match-ref__gotnone', '0'));
  row.appendChild(cards);
  return row;
}

/* The match total on a track centred on the league average (a tick, labelled under the track), its ends as
   far from the average as any match's expected cards have ever been (`reach`, expectedCardsReach; square-root
   spaced, cardScale), filled
   from the average out to the expected cards; once played, a marker at what the match got (labelled above;
   the track widens if that lies further out). With no league average, a 0-to-max track as before. */
function refGauge(total, league, got, reach = 0) {
  let pos;
  if (league != null) {
    const sc = cardScale(total, league, Math.max(reach, got != null ? Math.abs(got - league) : 0));
    pos = sc.at;
  } else {
    const top = Math.max(6, Math.ceil(Math.max(total, got ?? 0) + 0.5));
    pos = (v) => Math.max(0, Math.min(100, (v / top) * 100));
  }
  const at = (v) => `${pos(v)}%`;
  const labelAt = (v) => `${Math.max(9, Math.min(91, pos(v)))}%`;
  const gauge = el('div', 'match-ref__gauge' + (got != null ? ' has-got' : ''));
  gauge.setAttribute('role', 'img');
  gauge.setAttribute('aria-label', t(got != null ? 'match.ref.gaugeAriaGot' : 'match.ref.gaugeAria',
    { x: num(total, 1), l: num(league ?? 0, 1), n: got ?? 0 }));
  const track = el('div', 'match-ref__track');
  const fill = el('i', 'match-ref__fill' + (league != null && total < league ? ' is-below' : ''));
  const from = league != null ? pos(league) : 0;
  fill.style.left = `${Math.min(from, pos(total))}%`;
  fill.style.width = `${Math.abs(pos(total) - from)}%`;
  track.appendChild(fill);
  if (league != null) {
    const tick = el('i', 'match-ref__tick');
    tick.style.left = at(league);
    track.appendChild(tick);
  }
  if (got != null) {
    const mark = el('i', 'match-ref__mark');
    mark.style.left = at(got);
    track.appendChild(mark);
    const gotLabel = el('span', 'match-ref__gaugelabel match-ref__gaugelabel--got', t('match.ref.xGot', { n: got }));
    gotLabel.style.left = labelAt(got);
    gauge.appendChild(gotLabel);
  }
  gauge.appendChild(track);
  if (league != null) {
    const avgLabel = el('span', 'match-ref__gaugelabel match-ref__gaugelabel--avg', t('match.ref.avg', { v: num(league, 1) }));
    avgLabel.style.left = labelAt(league);
    gauge.appendChild(avgLabel);
  }
  return gauge;
}

/* Each side's points with this referee against what the model expected before each match (refereeClubResults,
   his earlier matches in this league), drawn as the team view's attack and defence bars: one bar per club
   from a centre at "as expected", both on one scale, over a shaded band chance alone allows at that many
   matches (1.96 sd / sqrt(n), as the referee page's funnel). Fewer than two matches says nothing: no bar. */
const REF_CLUB_MIN = 4;
function refClubPoints(his, league, match, name) {
  if (typeof refereeClubResults !== 'function' || !his.length) return null;
  const all = refereeClubResults(his, name);
  const sd = pointsResidualSd(league);
  const lines = [];
  for (const [id, team] of [[match.home_id, match.home], [match.away_id, match.away]]) {
    const c = all.find((x) => String(x.team_id) === String(id));
    if (!c || c.matches < REF_CLUB_MIN) continue;
    // Said only when it is more than chance alone gives at that many matches.
    if (Math.abs(c.perMatch) <= 1.96 * sd / Math.sqrt(c.matches)) continue;
    const line = el('p', `match-ref__clubline is-${c.perMatch >= 0 ? 'good' : 'bad'}`);
    const crest = teamLogo(id, team, true);
    if (crest) line.appendChild(crest);
    line.appendChild(document.createTextNode(t(c.perMatch >= 0 ? 'match.ref.clubGood' : 'match.ref.clubBad', {
      team: typeof shortName === 'function' ? shortName(team) : team,
      w: c.wins, d: c.draws, l: c.losses, n: c.matches,
    })));
    line.title = t('match.ref.clubsTip', { got: num(c.points / c.matches, 2), exp: num(c.expected / c.matches, 2) });
    lines.push(line);
  }
  if (!lines.length) return null;
  const box = el('div', 'match-ref__clubs');
  box.append(...lines);
  return box;
}

/* Over/under the card lines around the expected total, as split bars: over in card yellow from the left,
   under from the right; once played, the side that came in is marked. */
function refOverUnder(total, got) {
  const mid = Math.max(2, Math.round(total));
  // Once played, the side each line settled on stays solid and the other fades; the gauge above gives the count.
  const list = el('div', 'match-ref-ou' + (got != null ? ' is-settled' : ''));
  const legend = el('div', 'match-ref-ou__legend');
  legend.append(el('span', '', t('match.ref.overWord')), el('span', '', t('match.ref.underWord')));
  list.appendChild(legend);
  for (const k of [mid - 1, mid, mid + 1]) {
    const pUnder = poissonCdf(total, k);
    const pOver = 1 - pUnder;
    const hit = got == null ? null : got > k ? 'over' : 'under';
    const row = el('div', 'match-ref-ou__row');
    row.setAttribute('aria-label', `${k}.5: ${t('match.ref.overWord')} ${(pOver * 100).toFixed(0)} %, ${t('match.ref.underWord')} ${(pUnder * 100).toFixed(0)} %`);
    const bar = el('div', 'match-ref-ou__bar');
    const over = el('span', 'match-ref-ou__seg is-over' + (hit === 'over' ? ' is-hit' : ''), `${(pOver * 100).toFixed(0)} %`);
    const under = el('span', 'match-ref-ou__seg is-under' + (hit === 'under' ? ' is-hit' : ''), `${(pUnder * 100).toFixed(0)} %`);
    over.style.flexGrow = String(Math.max(pOver, 0.18));
    under.style.flexGrow = String(Math.max(pUnder, 0.18));
    bar.append(over, under);
    row.append(el('span', 'match-ref-ou__line', `${k}.5`), bar);
    list.appendChild(row);
  }
  return list;
}

function poissonCdf(lambda, k) {
  if (!(lambda > 0) || k < 0) return k < 0 ? 0 : 1;
  let term = Math.exp(-lambda);
  let sum = term;
  for (let i = 1; i <= k; i += 1) {
    term *= lambda / i;
    sum += term;
  }
  return Math.max(0, Math.min(1, sum));
}

function matchRefereeSummaryCard(report, match, played, priced, onOpenOdds) {
  const data = matchReferees();
  if (!data) return null;
  const rows = data.rows || [];
  const here = played ? rows.find((r) => String(r.match_id) === String(match.match_id)) : null;
  let name = here?.referee;
  if (!played) {
    const appointed = (data.upcoming || {})[String(match.match_id)];
    if (!appointed) return null;
    const key = refereeKey(appointed);
    name = (data.referees || []).find((known) => refereeKey(known) === key) || appointed;
  }
  if (!name || name === 'Unknown') return null;

  const leagueSlug = here?.league || report.league?.slug;
  const cutoff = here?.date || match.date;
  const day = String(cutoff).slice(0, 10);
  const league = rows.filter((r) => r.league === leagueSlug && r.date < day);
  const his = league.filter((r) => r.referee === name);
  const mine = his.length ? refereeOverview(his, { half: REF_DISPLAY_HALF })[0] : null;
  const me = mine ? { n: mine.matches, cards: mine.cardsPerMatch, fouls: mine.foulsPerMatch } : { n: 0, cards: 0, fouls: null };
  const withFouls = league.filter((r) => r.home_fouls != null && r.away_fouls != null);
  const avgCards = league.length ? league.reduce((s, r) => s + r.home_yellow + r.away_yellow + r.home_red + r.away_red, 0) / league.length : 0;
  const avgFouls = withFouls.length ? withFouls.reduce((s, r) => s + r.home_fouls + r.away_fouls, 0) / withFouls.length : null;

  const odds = priced?.odds || (match.home_win != null ? { home_win: match.home_win, draw: match.draw, away_win: match.away_win } : null);
  if (!odds) return null;
  const xpGap = (3 * odds.home_win + odds.draw) - (3 * odds.away_win + odds.draw);
  const model = typeof expectedCards === 'function'
    ? expectedCards(rows, leagueSlug, cutoff, match.home_id, match.away_id, name, xpGap) : null;
  const homeCards = model ? model.home.mu : REF_BIAS.base * Math.exp(REF_BIAS.underdog * -xpGap);
  const awayCards = model ? model.away.mu : REF_BIAS.base * Math.exp(REF_BIAS.away + REF_BIAS.underdog * xpGap);
  const total = homeCards + awayCards;
  const got = here ? here.home_yellow + here.away_yellow + here.home_red + here.away_red : null;

  const card = matchCard(t('match.ref.title'), '');
  card.classList.add('match-ref', 'match-ref-mini');
  // The figure, then the Odds tab's gauge (the league average, and once played what the match got), then
  // each side's share as card pips. Over/under lives on the Odds tab only.
  const body = el('div', 'match-ref-mini__body');
  const fig = el('div', 'match-ref__total match-ref-mini__total');
  fig.append(el('b', 'match-ref__totalval', num(total, 1)), el('span', 'match-ref__totallabel', t('match.ref.xLabel')));
  body.appendChild(fig);
  body.appendChild(refGauge(total, model ? model.league : null, got,
    model && typeof expectedCardsReach === 'function' ? expectedCardsReach(rows, leagueSlug) : 0));
  const hName = typeof shortName === 'function' ? shortName(match.home) : match.home;
  const aName = typeof shortName === 'function' ? shortName(match.away) : match.away;
  const split = el('div', 'match-ref-mini__split');
  for (const [side, nm, v] of [['home', hName, homeCards], ['away', aName, awayCards]]) {
    const s = el('div', `match-ref-mini__side match-ref__side--${side}`);
    s.setAttribute('aria-label', t('match.ref.sideAria', { team: nm, x: num(v, 1) }));
    const top = el('div', 'match-ref-mini__sidetop');
    top.append(el('b', 'match-ref-mini__sideval', num(v, 1)), refCardPips(v));
    s.append(top, el('span', 'match-ref-mini__sidename', nm));
    split.appendChild(s);
  }
  body.appendChild(split);

  const head = el('div', 'match-ref__head');
  const nameLink = refereeLink(name, 'match', 'match-ref__name');
  head.appendChild(nameLink);
  if (me.n >= REF_STYLE_FROM && me.fouls != null && avgFouls != null) {
    const key = me.cards >= avgCards ? (me.fouls >= avgFouls ? 'qTopRight' : 'qTopLeft') : (me.fouls >= avgFouls ? 'qBotRight' : 'qBotLeft');
    head.appendChild(el('span', 'match-ref__style', t('referees.style.' + key)));
  }
  card.append(head, body);

  if (typeof onOpenOdds === 'function') {
    const more = el('button', 'match-ref-mini__more', t('match.ref.moreOdds'));
    more.type = 'button';
    more.addEventListener('click', onOpenOdds);
    card.appendChild(more);
  }
  return card;
}

function matchRefereeCard(report, match, played, priced) {
  const data = matchReferees();
  if (!data) return null;
  const rows = data.rows || [];
  // Played: the match's own row. Before kick-off: the referee appointed (referees.json "upcoming", from
  // the refresh), matched to the name our data knows him by.
  const here = played ? rows.find((r) => String(r.match_id) === String(match.match_id)) : null;
  let name = here?.referee;
  if (!played) {
    const appointed = (data.upcoming || {})[String(match.match_id)];
    if (!appointed) return null;
    const key = refereeKey(appointed);
    name = (data.referees || []).find((known) => refereeKey(known) === key) || appointed;
  }
  if (!name || name === 'Unknown') return null;
  const leagueSlug = here?.league || report.league?.slug;
  const cutoff = here?.date || match.date;
  // Only matches before this one. His rates weigh recent matches up (half-life REF_DISPLAY_HALF of his
  // matches, unshrunk); the league's average is every earlier match.
  const day = String(cutoff).slice(0, 10);
  const league = rows.filter((r) => r.league === leagueSlug && r.date < day);
  const his = league.filter((r) => r.referee === name);
  const per = (list) => {
    const withFouls = list.filter((r) => r.home_fouls != null && r.away_fouls != null);
    const cards = list.reduce((s, r) => s + r.home_yellow + r.away_yellow + r.home_red + r.away_red, 0);
    const fouls = withFouls.reduce((s, r) => s + r.home_fouls + r.away_fouls, 0);
    return { n: list.length, cards: list.length ? cards / list.length : 0, fouls: withFouls.length ? fouls / withFouls.length : null };
  };
  const mine = his.length ? refereeOverview(his, { half: REF_DISPLAY_HALF })[0] : null;
  const me = mine ? { n: mine.matches, cards: mine.cardsPerMatch, fouls: mine.foulsPerMatch } : { n: 0, cards: 0, fouls: null };
  const avg = per(league);
  // The sample is the card's note, as the earlier meetings' count is: the name stays under the title.
  const card = matchCard(t('match.ref.title'), me.n
    ? t('match.ref.sample', { n: num(me.n), from: Math.min(...his.map((r) => r.season)) }) : t('match.ref.new'));
  card.classList.add('match-ref');

  // Who: name (opens his page, when he has one) and his style in a word.
  const head = el('div', 'match-ref__head');
  const nameLink = refereeLink(name, 'match', 'match-ref__name');
  // A chevron, as on the matches view's match of the week, says the name opens his page.
  if (nameLink.tagName === 'A') {
    const chevron = el('span', 'match-ref__chevron');
    chevron.setAttribute('aria-hidden', 'true');
    chevron.appendChild(uiIcon('chevron-right', 15));
    nameLink.appendChild(chevron);
  }
  head.appendChild(nameLink);
  if (me.n >= REF_STYLE_FROM && me.fouls != null && avg.fouls != null) {
    const key = me.cards >= avg.cards ? (me.fouls >= avg.fouls ? 'qTopRight' : 'qTopLeft') : (me.fouls >= avg.fouls ? 'qBotRight' : 'qBotLeft');
    head.appendChild(el('span', 'match-ref__style', t('referees.style.' + key)));
  }
  card.appendChild(head);

  // His two rates against the division, as small tiles.
  if (me.n) {
    const facts = el('dl', 'match-ref__facts');
    const fact = (label, value, avgValue, extra) => {
      const box = el('div', 'match-ref__fact');
      const line = el('dd', '');
      line.append(el('b', '', value), el('span', 'match-ref__avg', t('match.ref.avg', { v: avgValue })));
      box.append(el('dt', '', label), line);
      if (extra) box.appendChild(el('span', 'match-ref__here', extra));
      facts.appendChild(box);
    };
    fact(t('match.ref.cards'), num(me.cards, 1), num(avg.cards, 1));
    if (me.fouls != null && avg.fouls != null) {
      const foulsHere = here && here.home_fouls != null && here.away_fouls != null
        ? t('match.ref.foulsHere', { n: here.home_fouls + here.away_fouls }) : '';
      fact(t('match.ref.fouls'), num(me.fouls, 1), num(avg.fouls, 1), foulsHere);
    }
    card.appendChild(facts);
  }
  const clubs = refClubPoints(his, league, match, name);

  // Expected cards (expectedCards, explore-referees-data.js). A league with no referee rows (OBOS-ligaen)
  // falls back to the shared away/underdog tilt alone (REF_BIAS): no gauge average, no reasons.
  const odds = priced?.odds || (match.home_win != null ? { home_win: match.home_win, draw: match.draw, away_win: match.away_win } : null);
  if (!odds) { if (clubs) card.appendChild(clubs); return card; }
  const xpGap = (3 * odds.home_win + odds.draw) - (3 * odds.away_win + odds.draw);   // home minus away
  const model = typeof expectedCards === 'function'
    ? expectedCards(rows, leagueSlug, cutoff, match.home_id, match.away_id, name, xpGap) : null;
  const homeCards = model ? model.home.mu : REF_BIAS.base * Math.exp(REF_BIAS.underdog * -xpGap);
  const awayCards = model ? model.away.mu : REF_BIAS.base * Math.exp(REF_BIAS.away + REF_BIAS.underdog * xpGap);
  const total = homeCards + awayCards;
  const got = here ? here.home_yellow + here.away_yellow + here.home_red + here.away_red : null;

  const section = el('div', 'match-ref__x');
  const hero = el('div', 'match-ref__hero');
  const figure = el('div', 'match-ref__total');
  figure.append(el('b', 'match-ref__totalval', num(total, 1)), el('span', 'match-ref__totallabel', t('match.ref.xLabel')));
  hero.appendChild(figure);
  section.appendChild(hero);
  section.appendChild(refGauge(total, model ? model.league : null, got, model ? expectedCardsReach(rows, leagueSlug) : 0));

  // Each side: crest and name, its expected cards as a figure and as pips, what it got, its reasons.
  const sides = el('div', 'match-ref__sides');
  const side = (key, id, clubName, value) => {
    const box = el('div', `match-ref__side match-ref__side--${key}`);
    box.setAttribute('role', 'group');
    box.setAttribute('aria-label', t('match.ref.sideAria', { team: clubName, x: num(value, 1) }));
    const top = el('div', 'match-ref__club');
    const crest = teamLogo(id, clubName);
    if (crest) top.appendChild(crest);
    top.appendChild(el('span', 'match-ref__clubname', clubName));
    const line = el('div', 'match-ref__sideline');
    line.append(el('b', 'match-ref__sideval', num(value, 1)), refCardPips(value));
    box.append(top, line);
    if (here) box.appendChild(refGotCards(here[key + '_yellow'], here[key + '_red']));
    return box;
  };
  sides.append(side('home', match.home_id, match.home, homeCards), side('away', match.away_id, match.away, awayCards));
  section.appendChild(sides);
  section.appendChild(el('div', 'match-ref__subhead', t('match.ref.ouTitle')));
  section.appendChild(refOverUnder(total, got));

  card.appendChild(section);
  if (clubs) card.appendChild(clubs);
  return card;
}

/* Pre-match and post-match excitement scores (raw 0–1) for one match. */
function matchExcitementScores(report, match, played, priced, eve = null, excData = null) {
  if (!played) {
    const pre = typeof scoreFixtures === 'function' ? (scoreFixtures(report, [match])[0]?.score ?? null) : null;
    return { pre, post: null };
  }
  let post = null;
  if (excData?.matches?.length) {
    if (typeof excitingScoreFor === 'function') {
      post = excitingScoreFor(excData, match).score;
    } else {
      const id = match.match_id != null ? String(match.match_id) : null;
      const row = excData.matches.find((r) => (id != null && String(r[0]) === id)
        || (r[1] === match.date && String(r[5]) === String(match.home_id) && String(r[6]) === String(match.away_id)));
      if (row && row[9] != null) post = row[9];
    }
  }
  if (post == null && typeof scoreResult === 'function') {
    post = scoreResult(report, match, eve)?.score ?? null;
  }
  let pre = null;
  if (typeof scoreFixtures === 'function') {
    const eveFixture = (eve?.fixtures || []).find((f) => String(f.match_id) === String(match.match_id));
    if (eve && eveFixture) {
      pre = scoreFixtures(eve, [eveFixture])[0]?.score ?? null;
    } else if (priced) {
      const nClubs = (eve?.table || report?.table || []).length || 16;
      const rounds = Math.max(1, (nClubs - 1) * 2);
      const fallbackRemaining = match.round ? Math.max(0, (rounds - match.round + 1) * (nClubs / 2)) : 0;
      const preReport = eve || {
        ...report,
        model: { ...(report?.model || {}), matches_remaining: fallbackRemaining },
      };
      const hasAd = Boolean(preReport?.model?.attack_defence);
      const preFixture = {
        match_id: match.match_id,
        home_id: match.home_id,
        away_id: match.away_id,
        home_win: priced.odds.home_win,
        draw: priced.odds.draw,
        away_win: priced.odds.away_win,
        home_rating: hasAd ? priced.homeRating : null,
        away_rating: hasAd ? priced.awayRating : null,
      };
      pre = scoreFixtures(preReport, [preFixture])[0]?.score ?? null;
    }
  }
  return { pre, post };
}

function matchExcitementCard(report, match, played, priced) {
  let eve = null;
  if (played) {
    const day = (report.league.matchdays || []).findLast((d) => d.date < match.date)?.date || report.league.preseason;
    eve = typeof divisionOnDay === 'function' ? divisionOnDay(report, day) : null;
    if (eve === undefined) {
      const card = matchCard(t('match.excitement.title'), t('match.excitement.scale'));
      card.classList.add('match-exc');
      card.appendChild(el('p', 'match-card__empty', t('match.loading')));
      return card;
    }
  }
  const { pre, post } = matchExcitementScores(report, match, played, priced, eve, state.excitingMatches || null);
  if (pre == null && post == null) return null;

  const toRating = (v, kind) => (v == null ? null
    : typeof excitementRating === 'function' ? excitementRating(v, kind) : Math.round(v * 100) / 10);
  const toTier = (r) => (typeof excitementTier === 'function' ? excitementTier(r) : 'average');
  const preVal = toRating(pre, 'pre');
  const postVal = toRating(post, 'post');

  let isAllTimeRecord = false;
  let allTimeCount = 0;
  if (played && postVal != null && state.excitingMatches?.matches?.length) {
    allTimeCount = state.excitingMatches.matches.length;
    isAllTimeRecord = typeof excitingScoreFor === 'function'
      ? excitingScoreFor(state.excitingMatches, match).isRecord
      : String(state.excitingMatches.matches[0][0]) === String(match.match_id);
  }

  const card = matchCard(t('match.excitement.title'), t('match.excitement.scale'));
  card.classList.add('match-exc');
  const grid = el('dl', 'match-exc__grid');
  const tile = (label, rating, { primary = false, record = false } = {}) => {
    const tier = rating != null ? toTier(rating) : 'none';
    const cls = ['match-exc__tile', `match-exc__tile--${tier}`];
    if (primary) cls.push('is-primary');
    if (record) cls.push('is-record');
    if (rating == null) cls.push('is-pending');
    const box = el('div', cls.join(' '));
    box.appendChild(el('dt', '', label));
    const dd = el('dd', '');
    if (rating != null) {
      dd.appendChild(el('b', `match-exc__badge match-exc__badge--${tier}`, record ? `★ ${rating.toFixed(1)}` : rating.toFixed(1)));
    } else {
      dd.appendChild(el('b', 'match-exc__dash', '–'));
    }
    box.appendChild(dd);
    const track = el('div', 'match-exc__track');
    track.setAttribute('aria-hidden', 'true');
    const fill = el('i', 'match-exc__fill');
    fill.style.width = `${rating != null ? Math.max(0, Math.min(100, ((rating - 1) / 9) * 100)) : 0}%`;
    track.appendChild(fill);
    box.appendChild(track);
    return box;
  };

  grid.append(
    tile(t('match.excitement.pre'), preVal, { primary: !played && preVal != null }),
    // Before kick-off there is no second score to leave a gap for.
    ...(played ? [tile(t('match.excitement.post'), postVal, { primary: postVal != null, record: isAllTimeRecord })] : []),
  );
  card.appendChild(grid);
  // Where the match stands among every scored match, as a link into Best matches with it marked.
  const rankAt = allTimeCount > 0 ? excitingRankOf(state.excitingMatches, match) : -1;
  if (rankAt >= 0) {
    const fileId = state.excitingMatches.matches[rankAt][0];
    const text = isAllTimeRecord
      ? `★ ${t('match.excitement.record', { n: num(allTimeCount) })}`
      : t('best.matchRank', { rank: num(rankAt + 1), n: num(allTimeCount) });
    const link = el('button', 'match-exc__record');
    link.type = 'button';
    if (typeof openBest === 'function') {
      setArrowLabel(link, `${text} →`, 13);
      link.addEventListener('click', (event) => openBest(event.currentTarget, { focus: fileId }));
    } else {
      link.textContent = text;
    }
    card.appendChild(link);
  }
  return card;
}

/* A match's place in `exciting-matches.json` (best first), by id or by date and clubs; -1 if absent. */
function excitingRankOf(data, match) {
  if (!data?.matches || !match) return -1;
  const id = match.match_id != null ? String(match.match_id) : null;
  const key = `${match.date}|${match.home_id}|${match.away_id}`;
  return data.matches.findIndex((m) => (id != null && String(m[0]) === id) || `${m[1]}|${m[5]}|${m[6]}` === key);
}

/* The goals of a match without lineups, from the goal order in `exciting-matches.json`
   (signed minutes, home positive, 45+2 as 45.02), in the shape lineupMatchEvents gives:
   minute label, side, kind and the score after it. No names: the goal order has none. */
function goalOrderEvents(data, match) {
  const at = excitingRankOf(data, match);
  const goals = at >= 0 ? data.matches[at][22] : null;
  if (!Array.isArray(goals) || !goals.length) return [];
  const score = { home: 0, away: 0 };
  return goals.map((value) => {
    const side = value > 0 ? 'home' : 'away';
    const minute = Math.abs(value);
    const base = Math.floor(minute + 1e-9);
    const added = Math.round((minute - base) * 100);
    score[side] += 1;
    return { min: added ? `${base}+${added}` : String(base), side, kind: 'goal', name: '', score: `${score.home}–${score.away}` };
  });
}

/* Goal minutes under the scoreline, one line a side ("12', 45+2'"), for a match without scorers. */
function renderGoalTimes(events) {
  if (!events.length) return null;
  const wrap = el('div', 'match-scorers match-scorers--times');
  for (const side of ['home', 'away']) {
    const col = el('div', `match-scorers__side match-scorers__side--${side}`);
    const mins = events.filter((e) => e.side === side).map((e) => `${e.min}'`);
    if (mins.length) {
      const line = el('div', 'match-scorers__line');
      if (typeof _lineupIcon === 'function') line.appendChild(_lineupIcon('goal'));
      line.appendChild(el('span', '', mins.join(', ')));
      col.appendChild(line);
    }
    wrap.appendChild(col);
  }
  return wrap;
}

let matchExtrasToken = 0;

function renderMatchView() {
  const root = $('#match-content');
  if (!root) return;
  const found = state.matchId ? findMatch(state.matchId) : null;
  if (!found) {
    root.replaceChildren(el('p', 'match-card match-card__empty', t('match.notFound')));
    return;
  }
  const { report, match, played } = found;
  const priced = priceMatch(report, match, played);
  const season = Number(report.league?.season);
  const isEliteserien = report.league?.slug === 'eliteserien';
  const kits = typeof matchKits === 'function' ? matchKits(match.home_id, match.away_id) : {};
  // Shirts on the pitch wear the kits; every chart keeps the site's home and away colours, so a side is
  // one colour from the odds bar to the shot map.
  const homeColor = kits.home || 'var(--home)';
  const awayColor = kits.away || 'var(--away)';
  const sideColors = { homeColor: 'var(--home)', awayColor: 'var(--away)' };
  const homeName = typeof shortName === 'function' ? shortName(match.home) : match.home;
  const awayName = typeof shortName === 'function' ? shortName(match.away) : match.away;

  const buildOverview = (styleCard = null, momentumCard = null) => {
    const main = el('div', 'match-main');
    const side = el('aside', 'match-side');
    const lineupEvents = played && matchLin && typeof lineupMatchEvents === 'function' ? lineupMatchEvents(matchLin) : [];
    const events = lineupEvents.length ? lineupEvents : goalEvents;
    // A played match with its momentum or play style fills the main column, so the two sides'
    // comparison moves beside it, next to the head-to-head; otherwise it stays in the main column.
    const compareCard = matchCompareCard(report, match, played);
    const compareAside = played && Boolean(momentumCard || styleCard);
    main.append(...[
      matchOddsCard(match, played, priced, report),
      events.length && !momentumCard ? renderEventTimeline(events, { homeName, awayName, ...sideColors }) : null,
      played ? momentumCard : null,
      styleCard,
      compareAside ? null : compareCard,
      matchLinksCard(report, match, played),
    ].filter(Boolean));
    const stakesCard = matchStakesCard(report, match, played);
    const excitementCard = matchExcitementCard(report, match, played, priced);
    const whoCard = matchWhoCard(report, match, played);
    const hasStakes = stakesCard?.classList.contains('match-stakes-card--active');
    const openOddsTab = () => {
      state.matchTab = 'odds';
      for (const btn of tabsSlot.querySelectorAll('button')) {
        btn.setAttribute('aria-pressed', String(btn.textContent === t('match.tab.odds')));
      }
      drawBody();
    };
    side.append(...[
      excitementCard,
      hasStakes ? stakesCard : null,
      whoCard,
      compareAside ? compareCard : null,
      matchRefereeSummaryCard(report, match, played, priced, openOddsTab),
      matchH2hCard(match),
    ].filter(Boolean));
    const split = el('div', 'match-split');
    split.append(main, side);
    return split;
  };

  const buildOdds = () => {
    const main = el('div', 'match-main');
    const side = el('aside', 'match-side');
    main.append(...[
      matchOddsCard(match, played, priced, report),
      played ? matchXgCard(match, priced) : null,
      matchGridCard(match, played, priced),
    ].filter(Boolean));
    side.append(...[
      matchRefereeCard(report, match, played, priced),
      matchWhoCard(report, match, played),
    ].filter(Boolean));
    const split = el('div', 'match-split');
    split.append(main, side);
    return split;
  };

  let matchExt = null;
  let matchLin = null;
  let styleCard = null;
  let momentumCard = null;

  const header = matchHeader(report, match, played, priced);
  // Goal minutes and the timeline for a match without lineups come from the goal order of every
  // scored match; the file is asked once, and the view draws again when it lands.
  const goalEvents = played ? goalOrderEvents(state.excitingMatches, match) : [];
  const goalTimes = renderGoalTimes(goalEvents);
  if (goalTimes) header.appendChild(goalTimes);
  if (played && !state.excitingMatches && typeof loadExcitingMatches === 'function') {
    const asked = String(match.match_id);
    loadExcitingMatches().then((data) => {
      if (data?.matches?.length && state.activeView === 'match' && String(state.matchId) === asked) renderMatchView();
    });
  }
  const tabsSlot = el('div', 'match-tabs-slot');
  const bodySlot = el('div', 'match-body-slot');

  const drawTabsAndBody = (tabs) => {
    if (!tabs.some(([k]) => k === state.matchTab)) state.matchTab = 'overview';
    tabsSlot.replaceChildren();
    const bar = el('div', 'team-tabs match-tabs');
    bar.setAttribute('role', 'group');
    bar.setAttribute('aria-label', t('match.tabs'));
    for (const [key, label] of tabs) {
      const btn = el('button', '', label);
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(state.matchTab === key));
      btn.addEventListener('click', () => {
        if (state.matchTab === key) return;
        state.matchTab = key;
        for (const other of bar.children) other.setAttribute('aria-pressed', String(other === btn));
        drawBody();
      });
      bar.appendChild(btn);
    }
    tabsSlot.appendChild(bar);
    drawBody();
  };

  const drawBody = () => {
    bodySlot.replaceChildren();
    if (state.matchTab === 'odds') {
      bodySlot.appendChild(buildOdds());
    } else if (state.matchTab === 'lineups' && matchLin) {
      let eloSource = report;
      if (played) {
        const day = (report.league.matchdays || []).findLast((d) => d.date < match.date)?.date || report.league.preseason;
        const eve = divisionOnDay(report, day);
        if (eve?.table?.length) eloSource = eve;
      }
      const eloRows = eloSource?.table || [];
      const hRow = eloRows.find((r) => String(r.team_id) === String(match.home_id));
      const aRow = eloRows.find((r) => String(r.team_id) === String(match.away_id));
      const homeElo = hRow?.rating != null ? Math.round(hRow.rating) : null;
      const awayElo = aRow?.rating != null ? Math.round(aRow.rating) : null;
      const linPanel = typeof renderLineupsPanel === 'function'
        ? renderLineupsPanel(matchLin, {
          homeName, awayName, homeColor, awayColor,
          homeId: match.home_id, awayId: match.away_id,
          homeElo, awayElo, shots: matchExt?.shots || [],
        })
        : null;
      if (linPanel) bodySlot.appendChild(linPanel);
    } else if (state.matchTab === 'stats' && matchExt) {
      const flowWrap = el('div', 'match-flow-wrap');
      const smap = typeof renderShotMap === 'function'
        ? renderShotMap(matchExt.shots, { homeName, awayName, ...sideColors })
        : null;
      const mstats = typeof renderMatchStatsCard === 'function'
        ? renderMatchStatsCard(matchExt.stats, matchExt.advanced, { homeName, awayName, ...sideColors })
        : null;
      flowWrap.append(...[smap, mstats].filter(Boolean));
      bodySlot.appendChild(flowWrap);
    } else {
      bodySlot.appendChild(buildOverview(styleCard, momentumCard));
    }
  };

  const baseTabs = [
    ['overview', t('match.tab.overview')],
    ['odds', t('match.tab.odds')],
  ];
  // The tabs are the header card's foot, not a bar of their own.
  header.appendChild(tabsSlot);
  root.replaceChildren(header, bodySlot);
  drawTabsAndBody(baseTabs);

  if (!isEliteserien || season < 2025 || typeof fetchMatchExtras !== 'function') return;
  const token = ++matchExtrasToken;
  const reqs = [
    fetchMatchExtras(season),
    played && typeof fetchSeasonLineups === 'function' ? fetchSeasonLineups(season) : Promise.resolve(null),
  ];
  Promise.all(reqs).then(([extrasDoc, lineupsDoc]) => {
    if (token !== matchExtrasToken || state.activeView !== 'match' || String(state.matchId) !== String(match.match_id)) return;
    matchExt = extrasDoc?.matches?.[String(match.match_id)] || null;
    matchLin = lineupsDoc?.matches?.[String(match.match_id)] || null;
    const hStyle = extrasDoc?.styles?.[String(match.home_id)] || null;
    const aStyle = extrasDoc?.styles?.[String(match.away_id)] || null;
    styleCard = (hStyle && aStyle && typeof renderPlayStyleRadar === 'function')
      ? renderPlayStyleRadar(hStyle, aStyle, extrasDoc.league_avg, extrasDoc.style_bounds, {
        aName: homeName, bName: awayName, aColor: sideColors.homeColor, bColor: sideColors.awayColor, sd: extrasDoc.style_sd,
        title: t('style.matchTitle'), note: t('style.seasonNote', { season }),
      })
      : null;
    momentumCard = (played && matchExt?.momentum && typeof renderMomentumWave === 'function')
      ? renderMomentumWave(matchExt.momentum, {
        homeName, awayName, ...sideColors, shots: matchExt.shots,
        events: matchLin && typeof lineupMatchEvents === 'function' ? lineupMatchEvents(matchLin) : null,
      })
      : null;

    if (played && matchLin && typeof lineupMatchEvents === 'function') {
      header.querySelector('.match-scorers')?.remove();
      const scorers = renderScorerLines(lineupMatchEvents(matchLin));
      if (scorers) header.insertBefore(scorers, tabsSlot);
    }
    const tabs = [...baseTabs];
    if (played && matchLin) tabs.push(['lineups', t('match.tab.lineups')]);
    if (played && matchExt) tabs.push(['stats', t('match.tab.stats')]);
    drawTabsAndBody(tabs);
  });
}

if (typeof module !== 'undefined') {
  module.exports = { findMatch, priceMatch, matchExcitementScores, matchStakeEntries, goalOrderEvents };
}
