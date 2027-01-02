/* What more than one view draws with, loaded on every page: opening a club or a match, the pricing of
   a fixture, the table's columns and sorting, the rating trend, the share button, the links into the
   tools. A view's own file comes when the view opens (VIEW_CODE, index.html), so whatever is called
   from outside that view lives here instead. */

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
  if (state.careers?.recent) return undefined;          // only this season's ratings are in yet (loadCareers)
  return (state.careers?.teams || []).find((team) => String(team.team_id) === String(id));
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
  return oddsAtGap(model, homeRating + effective_ha - awayRating);
}

function oddsAtGap(model, effectiveGap) {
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
function scoreGrid(model, homeId, awayId, eloGap, forOdds = false, lift = 0) {
  let [lam, mu] = goalRates(model, homeId, awayId, eloGap, forOdds);
  lam *= Math.exp(lift);
  mu *= Math.exp(-lift);
  const { rho } = model.attack_defence;
  const fact = [1, 1, 2, 6, 24, 120, 720, 5040, 40320];
  const pois = (k, rate) => Math.exp(-rate) * rate ** k / fact[k];
  const tau = (i, j) => (i === 0 && j === 0 ? 1 - lam * mu * rho
    : i === 0 && j === 1 ? 1 + lam * rho
    : i === 1 && j === 0 ? 1 + mu * rho
    : i === 1 && j === 1 ? 1 - rho : 1);
  const grid = fact.map((_, i) => fact.map((__, j) => pois(i, lam) * pois(j, mu) * Math.max(tau(i, j), 0)));
  const total = grid.reduce((sum, row) => sum + row.reduce((s, v) => s + v, 0), 0);
  return grid.map((row) => row.map((v) => v / total));
}

/* Each side's expected goals (AttackDefence.rates_at). */
function goalRates(model, homeId, awayId, eloGap, forOdds = false) {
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
  return [lam, mu];
}

/* Rating points the clubs' share of the play lately moves the odds by, the home side's way: the touches in
   the box in Eliteserien, the shots in OBOS-ligaen (report.model.box_share, v10.0), ported from model/pricing.py with_box_share. */
function boxSharePoints(model, odds, homeId, awayId) {
  const box = model.box_share;
  const home = box?.teams[homeId];
  const away = box?.teams[awayId];
  if (home == null || away == null) return 0;
  const [lam, mu] = goalRates(model, homeId, awayId, odds.gap / 400, true);
  const w = model.attack_defence.outcome_blend;
  const expected = (1 - w) * (lam - mu) + w * odds.gap / box.points_per_goal;
  return box.points * (home - away - box.usual - box.per_goal * expected);
}

/* The shipped outcome odds: a geometric blend of the Elo odds and the grid's
   own win/draw/loss sums, weight on Elo from the report, both moved by the clubs'
   box share first. Ported from model/attack_defence.py blend_outcomes. */
function blendOdds(model, elo, homeId, awayId) {
  const points = boxSharePoints(model, elo, homeId, awayId);
  const odds = points ? oddsAtGap(model, elo.gap + points) : elo;
  const grid = scoreGrid(model, homeId, awayId, odds.gap / 400, true, points ? points * model.box_share.goals_per_point : 0);
  const own = { home_win: 0, draw: 0, away_win: 0 };
  grid.forEach((row, i) => row.forEach((p, j) => { own[i > j ? 'home_win' : i === j ? 'draw' : 'away_win'] += p; }));
  const gamma = model.attack_defence.blend_gamma || 0;
  const gap = Math.abs(odds.gap) / 400;
  const w = gamma ? Math.max(0.05, Math.min(0.50, model.attack_defence.outcome_blend - gamma * gap)) : model.attack_defence.outcome_blend;
  const raw = ['home_win', 'draw', 'away_win'].map((o) => odds[o] ** w * own[o] ** (1 - w));
  const total = raw[0] + raw[1] + raw[2];
  return { gap: odds.gap, home_win: raw[0] / total, draw: raw[1] / total, away_win: raw[2] / total };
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

/* Like the club chart, a narrow container gets a viewBox of its own width:
   the 900-wide box read at a phone's ~0.36 scale left 4px text. The narrow
   box labels seasons as '16 and skips those that would crowd. */
let lastCompareChart = null;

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

/* `season`: the match's own, where it may not be the one on show (next season's fixtures on a club's page). */
function linkToMatch(node, id, season = null) {
  if (!id) return;
  const open = () => (season && !findMatch(id) ? openMatchInSeason(id, season, state.activeView || 'unknown') : openMatchView(id, node));
  node.classList.add('is-match-link');
  // The card the match view shrinks back into when it closes (matchCardOnPage).
  node.dataset.matchOpen = String(id);
  node.title = t('match.open');
  // A real link for a crawler, a screen reader and the keyboard; it takes no room, and the whole card
  // is the target for a pointer (a new tab with Ctrl, Cmd or the middle button, as on any link).
  const found = typeof findMatch === 'function' ? findMatch(id) : null;
  const a = el('a', 'visually-hidden match-link', found ? `${found.match.home}–${found.match.away}` : t('match.open'));
  a.href = `/kamp/${found?.report.league.season || season || state.season}/${id}/`;
  const newTab = (event) => event.metaKey || event.ctrlKey || event.shiftKey || event.button === 1;
  a.addEventListener('click', (event) => {
    if (newTab(event)) return;
    event.preventDefault();
    open();
  });
  node.appendChild(a);
  node.addEventListener('click', (event) => {
    if (event.target.closest('button, a, input, select')) return;
    if (newTab(event)) window.open(a.href, '_blank', 'noopener');
    else open();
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

/* The season the fixture lists hold (pages.py): the current one while it has matches left, then the next.
   Null where the report on show cannot tell: another season's, or a rewound one. */
function fixtureListSeason(report) {
  const { season, current_season: current, seasons } = report.league;
  if (season !== current || state.asof) return null;
  return !(report.fixtures || []).length && (seasons || []).map(Number).includes(current + 1) ? current + 1 : current;
}

const roundPath = (league, season, round) => `/${league === 'obosligaen' ? 'obos-ligaen' : 'eliteserien'}/${season}/runde-${round}/`;

/* Show the division the club plays in this season. Clubs move between the
   two, so this runs on opening a club and again whenever a season loads. */
function followTeamLeague(teamId) {
  const currentReport = state.reports?.[state.league];
  if (!currentReport || currentReport.table.some((t) => String(t.team_id) === String(teamId))) return;
  for (const [league, report] of Object.entries(state.reports)) {
    if (report.table.some((t) => String(t.team_id) === String(teamId))) {
      state.league = league;
      for (const button of document.querySelectorAll('[data-league]')) {
        button.setAttribute('aria-pressed', String(button.dataset.league === league));
      }
      return;
    }
  }
}

function openTeamView(teamId, fallbackName) {
  if (anim.playing) animStop();
  const alreadyTeam = state.activeView === 'team';
  const update = () => {
    followTeamLeague(teamId);
    state.teamFocusId = teamId;
    state.teamFixturesPage = 0;
    state.teamResultsPage = 0;
    state.teamResultsOpen = false;
    state.teamSeasonsPage = 0;
    state.activeView = 'team';
    markActiveView();
    render();
    if (!alreadyTeam) window.scrollTo({ top: 0, behavior: 'instant' });
  };
  if (alreadyTeam || typeof runTeamTransition !== 'function') {
    update();
    return;
  }
  runTeamTransition('team-in', update);
}

/* Numbered pages in the shared control. `reversed` lists run newest first,
   so going back in time (Prev) is the next page up. */
function paginator(page, totalPages, go, reversed = false) {
  const earlier = reversed ? page + 1 : page - 1;
  const later = reversed ? page - 1 : page + 1;
  const valid = (p) => p >= 0 && p < totalPages;
  // Named for time rather than page order: on a newest-first list, page 1
  // with "Prev" live and "Next" dead read as the last page.
  return pageNav(
    t('page.of', { n: page + 1, total: totalPages }),
    valid(earlier) ? () => go(earlier) : null,
    valid(later) ? () => go(later) : null,
    reversed ? [t('page.older'), t('page.newer')] : [t('page.earlier'), t('page.later')],
  );
}

/* The arrow beside a rating: how far the rating moved over the club's last
   five matches -- the five the table's form column shows, which it tracks
   best (r 0.85 against the points in them; 3 matches 0.65, 8 matches 0.73).
   A plain total reads at once ("+12 over the last 5") and swings between
   rising and falling from one match to the next only 2.5 % of the time.
   Cut-offs from every club-season since 2015: steady within ±8 (about 30 %
   of matches), fast beyond ±20 (about 30 %). */
const TREND_MATCHES = 5;

const TREND_CUTS = { mild: 8, strong: 20 };

function teamMatchSeries(teamName, report) {
  const results = [...(report.results || [])].sort((a, b) => a.date.localeCompare(b.date));
  const ratingChanges = buildRatingChanges(state.careers);
  const xgForm = [];
  const changes = [];
  for (const r of results) {
    if (r.home_goals == null) continue;
    const isHome = r.home === teamName;
    if (!isHome && r.away !== teamName) continue;
    // Each value with its match, so a tooltip can say which match it was.
    const match = {
      date: r.date,
      opponent: isHome ? r.away : r.home,
      home: isHome,
      goals: isHome ? [r.home_goals, r.away_goals] : [r.away_goals, r.home_goals],
    };
    if (r.xg_form) xgForm.push({ ...match, value: r.xg_form[isHome ? 0 : 1] });
    const info = ratingChanges.get(`${isHome ? r.home_id : r.away_id}|${r.date}`);
    if (info) changes.push({ ...match, value: info.change });
  }
  return { xgForm, changes };
}

/* The matches behind a trend or form figure, newest first: date, opponent,
   home or away, and the score from the club's side. */
function matchesTip(entries, digits) {
  const day = (iso) => dateText(new Date(`${iso}T12:00:00Z`), { day: 'numeric', month: 'short' });
  const rows = [...entries].reverse().map((entry) => `<tr><td>${day(entry.date)}</td>`
    + `<td>${entry.opponent} (${t(entry.home ? 'trend.home' : 'trend.away')})</td>`
    + `<td>${entry.goals[0]}–${entry.goals[1]}</td><td>${signed(entry.value, digits)}</td></tr>`).join('');
  return `<br><span class="tooltip__muted">${t('trend.tipLast', { count: entries.length })}</span>`
    + `<table class="tooltip__matches">${rows}</table>`;
}

/* Five degrees: strong rise, rise, steady, fall, strong fall. */
function trendDegree(value, { mild, strong }) {
  const key = value > strong ? 'strongRise' : value > mild ? 'rise' : value >= -mild ? 'steady' : value >= -strong ? 'fall' : 'strongFall';
  return { key, direction: key.replace('strongR', 'strong-r').replace('strongF', 'strong-f') };
}

function computeRatingTrend(teamName, report) {
  if (!teamName) return null;
  const entries = teamMatchSeries(teamName, report).changes.slice(-TREND_MATCHES);
  if (entries.length < TREND_MATCHES) return null;
  const diff = entries.reduce((sum, entry) => sum + entry.value, 0);
  const { key, direction } = trendDegree(diff, TREND_CUTS);
  const label = t(`trend.${key}`);
  const total = signed(diff, 0);
  // One line for the table's arrow and for screen readers; the team view
  // shows `tip`, which adds the matches behind the number.
  const detail = t('trend.detail', { label, n: total });
  const tip = `<b>${label}</b> ${total}${matchesTip(entries, 0)}`;
  return { direction, svg: trendArrowSVG(direction), detail, tip, diff };
}

function trendArrowSVG(direction) {
  const rotation = {
    'strong-rise': '0',
    'rise': '45',
    'steady': '90',
    'fall': '135',
    'strong-fall': '180',
  }[direction];

  return `<svg width="1em" height="1em" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" style="transform:rotate(${rotation}deg)"><path d="M12 19V5"/><polyline points="5 12 12 5 19 12"/></svg>`;
}

/* Like the season shape, a narrow container gets a viewBox of its own width:
   the 940-wide desktop box read at a phone's ~0.35 scale left 4px text. The
   narrow box ticks every 100 points and labels seasons as '16, skipping one
   that would crowd the last. */
/* The team view's fixtures and results, one compact row each from the club's
   side: date, home or away, the opponent, then the three-way odds as win /
   draw / loss, or the result with its score the club's way round, the xG and
   what it did to the rating. The league-wide cards, centred on both clubs,
   repeated this club's own name and rating in every row. The likeliest scores
   and the match's value are a tap away, on the match page. */
function teamMatchRow(match, teamId, report, ratingChanges) {
  const home = String(match.home_id) === String(teamId);
  const row = el('div', 'team-match');
  row.appendChild(el('span', 'team-match__date', formatDate(match.date)));
  row.appendChild(venueIcon(home, { className: 'team-match__venue' }));
  const opponent = sideBlock(home ? match.away : match.home, home ? match.away_id : match.home_id, true, 'team-match__name', { toTeam: !match.match_id });
  opponent.classList.add('team-match__opponent');
  // The name and any stake dot share a box, so a narrow screen can stand the
  // crest beside both lines while the dot stays with the name.
  const label = el('span', 'team-match__label');
  const name = opponent.querySelector('.team-match__name');
  name.replaceWith(label);
  label.appendChild(name);
  row.appendChild(opponent);

  if (match.home_goals != null) {
    const [scored, conceded] = home ? [match.home_goals, match.away_goals] : [match.away_goals, match.home_goals];
    const letter = scored > conceded ? 'W' : scored < conceded ? 'L' : 'D';
    const result = el('span', 'team-match__result');
    result.appendChild(el('span', `form__chip form__chip--${letter.toLowerCase()}`, t(`form.${letter}`)));
    result.appendChild(el('span', 'team-match__score', `${scored}–${conceded}`));
    if (match.xg) {
      const [xgFor, xgAgainst] = home ? match.xg : [match.xg[1], match.xg[0]];
      const xg = el('span', 'team-match__xg', `xG ${num(xgFor, 1)}–${num(xgAgainst, 1)}`);
      xg.title = t('played.xgHint');
      result.appendChild(xg);
    }
    const info = ratingChanges.get(`${teamId}|${match.date}`);
    if (info) {
      const delta = el('span', `team-match__delta${info.change > 0 ? ' up' : info.change < 0 ? ' down' : ''}`, info.change ? changeText(info.change) : '0');
      delta.title = t('team.ratingAfter', { n: info.rating });
      result.appendChild(delta);
    }
    if (match.match_id) {
      const chev = el('span', 'team-match__chev');
      chev.setAttribute('aria-hidden', 'true');
      chev.innerHTML = '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3.5 10.5 8 6 12.5"/></svg>';
      result.appendChild(chev);
    }
    row.appendChild(result);
  } else {
    const [win, loss] = home ? [match.home_win, match.away_win] : [match.away_win, match.home_win];
    // The three chances in figures above a slim bar of the same, each figure in
    // its outcome's colour, so no segment has to be wide enough to hold one.
    const odds = el('div', 'team-match__odds');
    odds.setAttribute('role', 'img');
    odds.setAttribute('aria-label', t('aria.teamOdds', { w: pct(win), d: pct(match.draw), l: pct(loss) }));
    const figures = el('div', 'team-match__pcts');
    // Columns in the bar's own proportions, so each figure stands over its
    // segment; a narrow one keeps room for its text rather than overlapping.
    // Percent, not fractions: fr factors that sum below 1 leave part of the
    // row unused once a column holds at its minimum, and the last figure
    // would stop short of the bar's end.
    figures.style.gridTemplateColumns = [win, match.draw, loss]
      .map((value) => `minmax(min-content, ${Math.max(value, 0.001) * 100}fr)`).join(' ');
    const bar = el('div', 'odds');
    for (const [outcome, value, key, tone] of [['home', win, 'team.oddsWin', 'win'], ['draw', match.draw, 'next.draw', 'draw'], ['away', loss, 'team.oddsLoss', 'loss']]) {
      figures.appendChild(el('span', `team-match__pct team-match__pct--${tone}`, pct(value, 0)));
      const segment = el('div', 'odds__seg');
      segment.dataset.outcome = outcome;
      segment.style.flex = `${Math.max(value, 0.001)}`;
      attachTip(segment, `<b>${t(key)}</b><br>${pct(value, 1)}`);
      bar.appendChild(segment);
    }
    odds.append(figures, bar);
    row.appendChild(odds);
    const stake = (report.high_stakes || []).find((entry) =>
      String(entry.match_id) === String(match.match_id) && String(entry.team_id) === String(teamId));
    if (stake) label.appendChild(stakeDot(stake, report.table.length));
    if (match.match_id) {
      const chev = el('span', 'team-match__chev');
      chev.setAttribute('aria-hidden', 'true');
      chev.innerHTML = '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3.5 10.5 8 6 12.5"/></svg>';
      label.appendChild(chev);
    }
  }
  if (typeof linkToMatch === 'function') linkToMatch(row, match.match_id, report.league.season);
  return row;
}

let lastTeamChart = null;

const SHAPE_NARROW = 640;

/* Below this the chart is a phone's: a shorter plot and larger position numbers. */
const SHAPE_COMPACT = 460;

let lastShape = null;

/* A click (or Enter) on a grid cell opens how that finish happens. The
   evidence is the browser's own simulation, the one the What if page runs
   (`season-sim.js`, in its worker): the season is played 50,000 times with
   every score kept, and `scenarioAnalysis` reads them. It shows the likeliest
   of the seasons that end this way, table and all: the club's own matches, the
   other clubs' results in it that are clearly more common here than usually,
   and every result behind a fold. The key matches can be locked into What if in
   one click.
   Pointing at any cell starts the worker's season (`scenarioWarm`), so the
   click finds it played; with no run-in stakes and no play-offs, as What if
   states, its figures sit a little off the grid's. */
const scenarioState = { token: 0, root: null, trigger: null, untrap: null, onKey: null };

/* The what-if page's own condition: the report carries the goals model, and
   there is a season left to play. */
function scenarioAvailable(report) {
  return !!report.model?.attack_defence?.teams && (report.fixtures || []).length > 0
    && report.fixtures.every((game) => game.home_rating != null);
}

function scenarioUrl(value) {
  const params = new URLSearchParams(window.location.search);
  if (value) params.set('scenario', value);
  else params.delete('scenario');
  window.history.replaceState(entryState(), '', addressWith(params));
}

function closeScenario({ restore = true } = {}) {
  const { root, trigger, untrap, onKey } = scenarioState;
  if (!root) return;
  scenarioState.token += 1;
  document.removeEventListener('keydown', onKey);
  untrap?.();
  Object.assign(scenarioState, { root: null, trigger: null, untrap: null, onKey: null });
  scenarioUrl(null);
  const finish = () => {
    root.remove();
    if (!scenarioState.root) document.body.classList.remove('has-scenario');
    if (restore && trigger?.isConnected) trigger.focus({ preventScroll: true });
  };
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  if (!restore || reduced || root.querySelector('.scenario__panel.is-dismissed')) {
    finish();
    return;
  }
  root.classList.add('is-closing');
  setTimeout(finish, 160);
}

/* ?lock= carries the scores as match_id:home-away, comma separated. */
function parseLocks(text) {
  const locks = new Map();
  for (const part of String(text || '').split(',')) {
    const found = /^(\w+):(\d{1,2})-(\d{1,2})$/.exec(part);
    if (found) locks.set(found[1], [Number(found[2]), Number(found[3])]);
  }
  return locks;
}

/* The locks that belong to this report's matches, as the ?lock= text. */
function lockParam(locks, report) {
  const present = new Set([...(report.results || []), ...(report.fixtures || [])].map((match) => String(match.match_id)));
  return [...locks].filter(([id]) => present.has(id)).map(([id, [home, away]]) => `${id}:${home}-${away}`).join(',');
}

/* The share icon: three circles joined by two lines, an angle. Its box is
   centred, but two of its three circles sit right of centre, so it looked
   shifted right in its round button: the drawing moves 1.25 units left
   (the viewBox), where its weight is centred. */
const SHARE_ICON = '<svg viewBox="1.25 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.6 13.5 6.8 4"/><path d="m15.4 6.5-6.8 4"/></svg>';

/* A share button: the share icon, its name for screen readers and as a tip.
   `image` (optional) draws the view as a picture and resolves to a PNG blob;
   `title` names what is shared. Without a picture the browser's share sheet
   opens straight away (the link), and our own sheet where it has none; with
   one, our sheet opens first, with the picture, to choose between the two.
   `url` shares another address than the page's own (a mini-league's invite). */
/* The 'share' event, with how the reader shared. */
function shareTrack(method) {
  if (typeof track === 'function') track('share', { method });
}

function shareButton({ title, image = null, className = '', url = null, label = null } = {}) {
  const button = el('button', `share-btn ${className}`.trim());
  button.type = 'button';
  button.innerHTML = SHARE_ICON;
  button.title = label || t('share.button');
  button.setAttribute('aria-label', label || t('share.button'));
  button.addEventListener('click', (event) => {
    event.stopPropagation();
    const what = { url: url || window.location.href, title: (typeof title === 'function' ? title() : title) || document.title };
    shareTrack(image ? 'image_sheet' : (navigator.share ? 'native' : 'sheet'));
    if (!image && navigator.share) {
      navigator.share({ title: what.title, url: what.url }).catch(() => {});
      return;
    }
    withCode('share', () => openShareSheet({ ...what, image }, button));
  });
  return button;
}

let shareClose = null;

/* One club's chance of a band. Promotion (OBOS-ligaen's top band) and
   relegation count the play-offs where the report has them: the places that
   go straight up or down, plus the runs in which the club goes through the
   final or out through the survival tie (pipeline._table_payload). Older
   reports fall back to the places alone. */
function bandChance(row, band, slug) {
  if (band.tone === 'relegation' && row.relegation_probability != null) return row.relegation_probability;
  if (band.tone === 'top' && slug === 'obosligaen' && row.promotion_probability != null) return row.promotion_probability;
  return row.position_probabilities.slice(band.first - 1, band.last).reduce((a, b) => a + b, 0);
}

/* Whether bandChance counted the play-offs for this band. */
function bandWithPlayoff(row, band, slug) {
  return (band.tone === 'relegation' && row.relegation_probability != null)
    || (band.tone === 'top' && slug === 'obosligaen' && row.promotion_probability != null);
}

/* How one club's season can end, as consecutive segments from the top of the
   table to the bottom that sum to 1: each place's chance goes to the tightest
   band holding it (so the title, then the rest of the Champions League
   places), places in no band are mid-table, and a play-off band is split by
   what the table's own columns say. Where the report has the play-offs'
   outcomes (`bandChance`), the part of the play-off place that ends in
   promotion or relegation becomes its own segment and the rest joins
   mid-table, so the bar's ends are the figures in the Title / Promotion and
   Relegation columns of the same row. Each segment is {key, band, p, hatch}:
   `band` is null for mid-table, `hatch` marks a result won or lost through a
   play-off. */
function seasonOutcomes(row, bands, slug) {
  const probs = row.position_probabilities;
  const count = probs.length;
  const segments = [];
  for (let place = 1; place <= count; place += 1) {
    const band = bandFor(bands, place);
    const key = band ? band.label : 'mid';
    const prev = segments[segments.length - 1];
    if (prev && prev.key === key) prev.p += probs[place - 1];
    else segments.push({ key, band, p: probs[place - 1], hatch: false });
  }
  const places = (band) => probs.slice(band.first - 1, band.last).reduce((a, b) => a + b, 0);
  const out = [];
  for (const segment of segments) {
    const { band } = segment;
    const top = band && band.first < (count + 1) / 2;
    const promotionKnown = band && band.tone === 'playoff' && top && slug === 'obosligaen' && row.promotion_probability != null;
    const relegationKnown = band && band.tone === 'playoff' && !top && row.relegation_probability != null;
    if (!promotionKnown && !relegationKnown) {
      out.push(segment);
      continue;
    }
    // The chance the play-off place's runs end in promotion (or relegation):
    // the report's total less the places that go straight there.
    const direct = bands.filter((b) => (promotionKnown ? b.tone === 'top' : b.tone === 'relegation'))
      .reduce((sum, b) => sum + places(b), 0);
    const total = promotionKnown ? row.promotion_probability : row.relegation_probability;
    const through = Math.max(0, Math.min(total - direct, segment.p));
    const stay = { key: 'mid', band: null, p: segment.p - through, hatch: false };
    const won = { key: `${segment.key}:through`, band, p: through, hatch: true };
    out.push(...(promotionKnown ? [won, stay] : [stay, won]));
  }
  // Mid-table runs that now touch are one stretch.
  return out.reduce((merged, segment) => {
    const prev = merged[merged.length - 1];
    if (prev && prev.key === 'mid' && segment.key === 'mid') prev.p += segment.p;
    else merged.push({ ...segment });
    return merged;
  }, []).filter((segment) => segment.p > 0);
}

/* Position and club read naturally smallest-first; every other column is a
   "more is notable" number, so it opens on the largest. */
const SORT_ASCENDING_FIRST = new Set(['position', 'team']);

function toggleSort(key) {
  if (!state.reports) return; // headers are bound at boot, before the first fetch lands
  const opening = SORT_ASCENDING_FIRST.has(key) ? 1 : -1;
  state.sort =
    state.sort.key === key ? { key, dir: -state.sort.dir } : { key, dir: opening };
  renderStandings(state.reports[state.league]);
}

/* Each view opens on its natural order: the table as it stands, or the
   projection by expected points. A sort picked within a view is kept for it. */
const DEFAULT_SORT = {
  current: { key: 'position', dir: 1 },
  prediction: { key: 'expected_points', dir: -1 },
  strength: { key: 'rating', dir: -1 },
};

/* The phone has a third view, Strength (rating, attack, defence), which a
   wider screen shows within Current; a Strength kept from a phone opens as
   Current there. */
function effectiveTableView() {
  // Strength is a tab of its own at every width now that Current keeps to
  // the plain counts (rating, attack and defence moved there).
  return state.tableView;
}

function setTableView(view) {
  state.sortByView[state.tableView] = state.sort;
  state.tableView = view;
  state.sort = state.sortByView[view] || DEFAULT_SORT[view];
  if (typeof localStorage !== 'undefined') {
    localStorage.setItem('elitetracker-table-view', view);
  }
}

function toggleTableView(view) {
  setTableView(view);
  state.activeView = 'table';
  if (state.reports) renderStandings(state.reports[state.league]);
  else applyTableView();
  const tbody = $('#standings tbody');
  if (tbody) {
    tbody.classList.remove('is-mode-swap');
    void tbody.offsetWidth;
    tbody.classList.add('is-mode-swap');
    clearTimeout(tbody._modeTimer);
    tbody._modeTimer = setTimeout(() => tbody.classList.remove('is-mode-swap'), 190);
  }
}

/* Visibility only: renderStandings calls this after building the rows. */
function applyTableView() {
  const view = effectiveTableView();
  // Lets the phone layout drop columns per view (see the CSS).
  $('#standings').dataset.view = view;
  markTableTabs();
  // Update column visibility based on table view mode.
  // Show fixture difficulty column only in prediction mode.
  for (const header of document.querySelectorAll('#standings th[data-table-view]')) {
    const views = header.dataset.tableView.split(' ');
    header.hidden = !views.includes(view);
  }
  for (const cell of document.querySelectorAll('#standings td[data-table-view]')) {
    const views = cell.dataset.tableView.split(' ');
    cell.hidden = !views.includes(view);
  }
  // Update section visibility to ensure table is shown.
  for (const section of document.querySelectorAll('[data-section]')) {
    const views = section.dataset.section.split(' ');
    section.hidden = !views.includes(state.activeView);
  }
  renderSortHeaders();
}

function renderSortHeaders() {
  for (const header of document.querySelectorAll('#standings th[data-sort-col]')) {
    const active = header.dataset.sortCol === state.sort.key;
    header.setAttribute('aria-sort', active ? (state.sort.dir === 1 ? 'ascending' : 'descending') : 'none');
    header.classList.toggle('is-sorted', active);
    const caret = header.querySelector('.sort-btn__caret');
    if (caret) caret.textContent = active ? (state.sort.dir === 1 ? '\u25b2' : '\u25bc') : '';
  }
}

/* The match of the round most worth watching by the live report alone: the
   fallback while the match of the week's eve loads (`weekMatch`), aligned to
   `matchesTimeline` so the settled card does not swap on load. */
function overviewKeyMatch(report) {
  if (typeof matchesTimeline === 'function') {
    const { timeline, weeks, byWeek, index } = matchesTimeline(report, null);
    if (timeline.length) {
      const items = byWeek.get(weeks[index]) || [];
      const upcoming = items.filter((item) => !item.played).map((item) => item.match);
      if (upcoming.length) return pickFixture(report, upcoming);
    }
  }
  const upcoming = [...(report.fixtures || [])]
    .sort((a, b) => `${a.date} ${a.time || ''}`.localeCompare(`${b.date} ${b.time || ''}`));
  if (!upcoming.length) return null;
  const week = isoWeek(upcoming[0].date);
  const round = upcoming.filter((fixture) => isoWeek(fixture.date) === week);
  return pickFixture(report, round);
}

/* A club's row in an earlier report of its division, or null. */
function rowIn(before, row) {
  return before?.table?.find((other) => String(other.team_id) === String(row.team_id)) || null;
}

/* Show a view of the division a link or card sits under. */
/* The season the review tells, whatever season is on show; REVIEW_SEASON in pages.py. */
const REVIEW_SEASON = 2026;

function showDivision(slug) {
  if (state.league === slug) return;
  state.league = slug;
  for (const button of document.querySelectorAll('[data-league]')) {
    button.setAttribute('aria-pressed', String(button.dataset.league === slug));
  }
}

function openDivisionView(slug, view, tableView) {
  showDivision(slug);
  if (tableView) toggleTableView(tableView);
  switchView(view);
}

/* The head of a block that opens a page: its name as the button (stretched
   over the whole block in CSS, so a click anywhere on it that is not a club
   opens the page) and a caption saying what the figures are, as one line of
   text that may wrap. No arrow: the whole card lifts on hover. */
function overviewCardHead(title, caption, go) {
  const head = el('div', 'overview-card__head');
  const button = el('button', 'overview-card__open', title);
  button.type = 'button';
  button.addEventListener('click', go);
  const label = el('span', 'overview-card__label');
  label.append(button);
  if (caption) label.append(el('span', 'overview-card__caption', caption));
  head.append(label);
  return head;
}

/* The Norwegian clubs' European matches (europe.json; their odds are on the competitions' own pages), read once. */
let europeMatches = null;
function fetchEurope() {
  europeMatches ||= fetch('/data/europe.json').then((response) => (response.ok ? response.json() : null))
    .then((data) => { for (const match of data?.matches || []) if (match.id) europePaged.add(match.id); return data; })
    .catch(() => { europeMatches = null; return null; });
  return europeMatches;
}

/* One club's matches, or all of them: those to come, the soonest first, and those played, the latest first.
   One without a result two days after its date was called off. */
function europeSplit(data, clubId = null, today = new Date().toISOString().slice(0, 10)) {
  const mine = (data?.matches || []).filter((m) => clubId == null || String(m.home_id) === String(clubId) || String(m.away_id) === String(clubId));
  const oldest = new Date(Date.parse(`${today}T12:00:00Z`) - 2 * 864e5).toISOString().slice(0, 10);
  const when = (m) => `${m.date} ${m.time}`;
  return {
    next: mine.filter((m) => m.home_goals == null && m.date >= oldest).sort((a, b) => when(a).localeCompare(when(b))),
    played: mine.filter((m) => m.home_goals != null).sort((a, b) => when(b).localeCompare(when(a))),
  };
}

/* A European season runs over the turn of the year: its matches stand on both seasons it touches. */
function europeShown(data, report) {
  const season = Number(report.league.season);
  return !!data && !state.asof && (season === data.season || season === data.season + 1);
}

/* A day where only a few letters fit: 19.1. or 19/1. */
const europeDay = (date) => { const [, month, day] = date.split('-').map(Number); return currentLang === 'no' ? `${day}.${month}.` : `${day}/${month}`; };
/* A competition's own page: a club's, or the one the page picks. `from` is the door it was opened by, as Predict's is. */
function openEurope(from, comp = null) {
  track('europe_open', { from });
  Object.assign(state, { europeComp: comp?.replace(/q$/, '') || null, europeTab: null, europeRound: null });
  switchView('europe');
}
function europeLink(comp = null) {
  const link = setArrowLabel(el('button', 'team-mini__full'), t(comp?.endsWith('q') ? 'europe.toQualifying' : 'europe.toPage'), 14);
  link.type = 'button';
  link.addEventListener('click', () => openEurope('club', comp));
  return link;
}

/* What the Europe view's address says: the competition, its tab and the round picked there, or one match. */
let europeTitle = null;   // the open match's, once it is read
/* A competition has a page of its own, and so has a match of a Norwegian club (`europePaged`, from europe.json); any other
   match is its competition's page with the match in the query. Mirrors pages.py (a test compares the slugs). */
const EUROPE_SLUGS = { cl: 'champions-league', el: 'europaligaen', ecl: 'conference-league' };
const europePaged = new Set();
function europeRoute(comp, match = null) {
  if (match && (europePaged.has(match) || window.location.pathname === `/europa/kamp/${match}/`)) return `/europa/kamp/${match}/`;
  return EUROPE_SLUGS[comp] ? `/europa/${EUROPE_SLUGS[comp]}/` : '/europa/';
}
function europeAddress(params) {
  const on = state.activeView === 'europe';
  const own = { comp: state.europeComp,
    tab: state.europeMatch ? null : state.europeTab, round: !state.europeMatch && state.europeTab === 'matches' ? state.europeRound : null };
  for (const [key, value] of Object.entries(own)) {
    if (on && value) params.set(key, value);
    else params.delete(key);
  }
  if (on && state.europeMatch) params.set('match', state.europeMatch);
}

/* What a club outside the league phase's table waits for, or how it ended. */
function europeWaits(club) {
  if (club.now === 'down') return t('europe.now.down', { comp: t(`europe.${club.from}`) });
  const stage = club.stage ? t(`europe.in.${club.stage}`) : '';
  return t(club.now === 'out' && /^q/.test(club.stage || '') ? 'europe.now.outIn' : `europe.now.${club.now}`, { stage });
}

/* What the page of Europe's clubs and leagues shows (explore-ratings.js), and how its address says it. */
const RATINGS_SORTS = ['mean', 'top', 'best'];
const RATINGS_WORDS = { leagues: 'ligaer', top: 'topp5', best: 'beste' };
const ratingsFromParams = (params) => ({
  view: params.get('rv') === RATINGS_WORDS.leagues ? 'leagues' : 'clubs',
  sort: RATINGS_SORTS.find((sort) => RATINGS_WORDS[sort] && RATINGS_WORDS[sort] === params.get('rs')) || 'mean',
  land: /^[A-Z]{3}$/.test(params.get('rl')) ? params.get('rl') : '',
});
function ratingsAddress(params) {
  const on = state.activeView === 'explore' && state.exploreItem === 'ratings';
  state.ratings ||= ratingsFromParams(new URLSearchParams());
  const { view, sort, land } = state.ratings;
  const own = { rv: RATINGS_WORDS[view], rs: view === 'leagues' && RATINGS_WORDS[sort], rl: view === 'clubs' && land };
  for (const [key, value] of Object.entries(own)) {
    if (on && value) params.set(key, value);
    else params.delete(key);
  }
}

/* A row or a tile that opens one European match's page; a match without one leads nowhere. A qualifying match's competition
   (`clq`) is read on the page of the one it leads to. */
function europeMatchLink(named, id, className, from = state.activeView) {
  const comp = named.replace(/q$/, '');
  const node = el(id ? 'a' : 'div', className);
  if (!id) return node;
  const path = europeRoute(comp, id);
  node.href = path.startsWith('/europa/kamp/') ? path : `${path}?match=${id}`;
  node.addEventListener('click', (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button) return;   // a new tab, as the reader asked
    event.preventDefault();
    track('europe_match_open', { from });
    state.europeComp = comp;
    europeTitle = null;
    switchView('europe', { match: id });
  });
  return node;
}

/* A match in the order it is played, both clubs with their crests; the row opens the match. On a club's own page
   (`clubId`) a result carries that club's W, D or L. */
function europeRow(match, clubId = null) {
  const row = europeMatchLink(match.comp, match.id, 'europe-match');
  const teams = el('span', 'europe-match__teams');
  for (const side of ['home', 'away']) {
    const id = match[`${side}_id`];
    if (side === 'away') teams.append(el('span', 'europe-match__dash', '–'));
    const name = el('span', `europe-match__name${id ? ' is-ours' : ''}`);
    const crest = teamLogo(id || match.crest, match[side], true);
    if (crest) { crest.setAttribute('aria-hidden', 'true'); name.append(crest); }
    name.append(match[side]);
    teams.append(name);
  }
  const end = el('span', 'europe-match__end');
  if (match.home_goals != null) {
    if (clubId != null) {
      const gap = (match.home_goals - match.away_goals) * (String(match.home_id) === String(clubId) ? 1 : -1);
      const letter = gap > 0 ? 'W' : gap < 0 ? 'L' : 'D';
      end.append(el('span', `form__chip form__chip--${letter.toLowerCase()}`, t(`form.${letter}`)));
    }
    end.append(el('b', '', `${match.home_goals}–${match.away_goals}`));
  } else end.append(el('b', '', match.time));
  row.append(el('span', 'europe-match__date', formatDate(match.date)), teams, el('span', 'europe-match__comp', t(`europe.${match.comp}`)), end);
  return row;
}

/* What a fixture decides, one line per club with a stake in it: its biggest
   band, and its chance of that with a win and with a defeat; the home side
   first. */
function stakeSentences(report, fixture) {
  const best = new Map();
  for (const stake of stakesForFixture([...(report.next_stakes || []), ...(report.high_stakes || [])], fixture.match_id)) {
    const id = String(stake.team_id);
    if (!best.has(id) || stake.swing > best.get(id).swing) best.set(id, stake);
  }
  return [fixture.home_id, fixture.away_id].map((id) => best.get(String(id))).filter(Boolean).map((stake) => {
    const band = { label: stake.band_label, first: stake.band_first, last: stake.band_last, tone: stake.band_tone };
    const relegation = stake.band_tone === 'relegation';
    return {
      band,
      teamId: String(stake.team_id),
      team: stake.team,
      win: pct(relegation ? stake.p_unfavourable : stake.p_favourable, 0),
      loss: pct(relegation ? stake.p_favourable : stake.p_unfavourable, 0),
      text: t('overview.stake', {
        band: bandEdgeName(band),
        win: pct(relegation ? stake.p_unfavourable : stake.p_favourable, 0),
        loss: pct(relegation ? stake.p_favourable : stake.p_unfavourable, 0),
      }),
    };
  });
}

/* One side of the match of the week's board: the club's crest large over its
   name (one button, opening the club), and a line under it. */
function matchSide(row, sub, className) {
  const side = el('div', `overview-match__side ${className}`);
  const button = el('button', 'overview-match__club');
  button.type = 'button';
  const crest = teamLogo(row.team_id, row.team, true);
  if (crest) button.appendChild(crest);
  button.appendChild(el('span', 'overview-match__name', row.team));
  button.addEventListener('click', () => openTeamView(row.team_id, row.team));
  side.appendChild(button);
  if (sub) side.appendChild(el('span', 'overview-match__sub', sub));
  return side;
}

/* The match of the week, the one Kamper's hero shows (`weekMatch`, the week
   the matches view opens on), as a scoreboard: each club's crest large over
   its name, the kick-off time between them before the match and the score
   after (the loser then steps back), the odds bar under the board before it
   and each side's chance as it stood before the match under it after; then what the match decides, a line per club beside its
   crest, or what it did, marked in the band's colour. While the week's eve loads, the live report's pick. */
function overviewMatch(report, week = null, { onOpen } = {}) {
  let pick = weekMatch(report, week);
  if (week != null && pick === undefined) {
    // While the selected week's eve snapshot loads, pick synchronously from
    // that week's own matches so switching weeks updates immediately.
    const { timeline, weeks, byWeek, index } = matchesTimeline(report, week);
    if (timeline.length) {
      const items = byWeek.get(weeks[index]) || [];
      const wFixtures = items.filter((item) => !item.played).map((item) => item.match);
      const wResults = items.filter((item) => item.played).map((item) => item.match);
      if (wFixtures.length) pick = { fixture: pickFixture(report, wFixtures) };
      else if (wResults.length) pick = { result: wResults.map((m) => scoreResult(report, m, null)).reduce((a, b) => (b.score > a.score ? b : a)) };
    }
  }
  const fixture = pick?.fixture || (pick === undefined ? overviewKeyMatch(report) : null);
  const result = pick?.result || null;
  const match = fixture || result?.match;
  if (!match) return null;
  const block = el('div', `overview-card overview-match${result ? ' is-played' : ''}`);
  if (typeof matchKits === 'function') {
    const kits = matchKits(match.home_id, match.away_id);
    if (kits.home) block.style.setProperty('--home-tint', kits.home);
    if (kits.away) block.style.setProperty('--away-tint', kits.away);
  }
  const openAction = onOpen === undefined
    ? () => (typeof openMatchView === 'function' && match.match_id ? openMatchView(match.match_id, block) : openDivisionView(report.league.slug, 'matches'))
    : onOpen;
  if (typeof linkToMatch === 'function') linkToMatch(block, match.match_id);
  const head = overviewCardHead(t('hero.match.title'), formatDate(match.date), openAction);
  const chevron = el('span', 'overview-match__chevron');
  chevron.appendChild(uiIcon('chevron-right', 15));
  chevron.setAttribute('aria-hidden', 'true');
  head.appendChild(chevron);
  block.appendChild(head);
  const home = { team_id: match.home_id, team: match.home };
  const away = { team_id: match.away_id, team: match.away };
  const body = el('div', 'overview-match__body');
  const board = el('div', 'overview-match__board');
  const notes = [];
  if (fixture) {
    board.append(
      matchSide(home, null, 'is-home'),
      el('b', 'overview-match__time', fixture.time || '–'),
      matchSide(away, null, 'is-away'));
    body.append(board, oddsBar(fixture.home, fixture.away, fixture));
    notes.push(...stakeSentences(report, fixture));
  } else {
    const hero = resultHero(report, result);
    const diff = match.home_goals - match.away_goals;
    if (diff > 0) block.classList.add('is-home-win');
    else if (diff < 0) block.classList.add('is-away-win');
    // The dash in a span of its own: the figure type's tight tracking pressed it against the goals.
    const center = el('div', 'overview-match__center');
    const score = el('b', 'overview-match__score', String(match.home_goals));
    score.append(el('span', 'overview-match__dash', '–'), String(match.away_goals));
    center.appendChild(score);
    if (match.xg) {
      const xg = el('span', 'overview-match__xg', `xG ${num(match.xg[0], 1)}–${num(match.xg[1], 1)}`);
      xg.title = t('played.xgHint');
      center.appendChild(xg);
    }
    board.append(
      matchSide(home, hero.items[0].sub, `is-home${diff < 0 ? ' is-lost' : ''}`),
      center,
      matchSide(away, hero.items[2].sub, `is-away${diff > 0 ? ' is-lost' : ''}`));
    body.append(board);
    if (hero.note) notes.push({ band: result.shift?.move >= 0.02 ? result.shift.band : null, text: hero.note });
  }
  block.appendChild(body);
  if (notes.length) {
    const list = el('ul', 'overview-match__notes');
    for (const { band, text, team, teamId } of notes) {
      const item = el('li', 'overview-match__note', text);
      // What is at stake for a club stands beside its crest, which names it.
      const crest = teamId ? teamLogo(teamId, team, true) : null;
      if (crest) {
        crest.alt = team;
        item.classList.add('has-crest');
        item.prepend(crest);
      } else if (band) item.style.setProperty('--mark', bandColor(band, report.table.length));
      list.appendChild(item);
    }
    block.appendChild(list);
  }
  return block;
}

/* The division's clubs as a strip of crests, alphabetical, at the top of the
   Overview and of a club page: one press to any club's. */
function overviewClubStrip(report, { activeTeamId = null } = {}) {
  if (!report?.table?.length) return null;
  const nav = el('nav', 'overview-clubs');
  nav.setAttribute('aria-label', t('overview.clubStripLabel'));
  const activeId = activeTeamId != null ? String(activeTeamId) : null;
  const clubs = [...report.table].sort((a, b) => a.team.localeCompare(b.team, localeDate()));
  for (const row of clubs) {
    const isCurrent = activeId && String(row.team_id) === activeId;
    const isFav = typeof isFavoriteClub === 'function' && isFavoriteClub(row.team_id);
    const btn = el('button', `overview-clubs__btn${isCurrent ? ' is-current' : ''}${isFav ? ' is-fav' : ''}`);
    btn.type = 'button';
    btn.setAttribute('aria-label', row.team);
    btn.setAttribute('aria-pressed', String(Boolean(isCurrent)));
    if (isCurrent) btn.setAttribute('aria-current', 'page');
    const crest = teamLogo(row.team_id, row.team, true);
    if (crest) {
      crest.alt = '';
      crest.setAttribute('aria-hidden', 'true');
      btn.appendChild(crest);
    }
    attachTip(btn, row.played > 0
      ? `<b>${esc(row.team)}</b> · ${rankText(row.position)} · ${num(Math.round(row.rating))}`
      : `<b>${esc(row.team)}</b> · ${t('table.col.ratingShort')} ${num(Math.round(row.rating))}`);
    btn.addEventListener('click', () => openTeamView(row.team_id, row.team));
    nav.appendChild(btn);
  }
  // On a phone the strip scrolls: bring the club whose page this is into the middle
  // of it once it is on the page, or Viking's crest is marked out of sight.
  if (activeId) {
    requestAnimationFrame(() => {
      const current = nav.querySelector('.is-current');
      // A strip already scrolled was put back where the reader had it (render, holdRows).
      if (!current || nav.scrollWidth <= nav.clientWidth || nav.scrollLeft > 0) return;
      const box = current.getBoundingClientRect();
      const strip = nav.getBoundingClientRect();
      nav.scrollLeft += box.left - strip.left - (strip.width - box.width) / 2;
    });
  }
  return nav;
}

/* The round a newcomer would tip next, from a division's unplayed fixtures: the earliest round with a
   kick-off still ahead (a lone match or two put off from an earlier round gives way to a full round
   after it), how many of its matches are ahead, when the first is and the round opens (a week before),
   and the closest call among them (the smallest top chance). Kick-offs are Norwegian time, read as
   CET: an hour out in summer, which no line here shows. */
function predictInviteRound(fixtures, nowMs) {
  const kick = (f) => Date.parse(`${f.date}T${f.time || '12:00'}:00+01:00`);
  const ahead = (fixtures || []).filter((f) => Number.isFinite(f.round) && kick(f) > nowMs);
  if (!ahead.length) return null;
  const rounds = new Map();
  for (const f of ahead) rounds.set(f.round, [...(rounds.get(f.round) || []), f]);
  const first = (list) => Math.min(...list.map(kick));
  const ordered = [...rounds.values()].sort((a, b) => first(a) - first(b));
  const matches = ordered.find((list) => list.length >= 3) || ordered[0];
  const top = (f) => Math.max(f.home_win, f.draw, f.away_win);
  const pick = [...matches].sort((a, b) => top(a) - top(b) || kick(a) - kick(b))[0];
  const start = first(matches);
  const date = matches.map((f) => f.date).sort()[0];
  return { round: matches[0].round, n: matches.length, date, start, opens: start - 7 * 86400000, pick };
}

/* spanParts' rule (predict-util.js), for the pages that have not loaded the game. */
function predictSpanParts(ms) {
  const minutes = Math.floor(Math.abs(ms) / 60000);
  if (minutes < 1) return { unit: 'now', n: 0 };
  if (minutes < 60) return { unit: 'minute', n: minutes };
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return { unit: 'hour', n: hours };
  const days = Math.floor(hours / 24);
  if (days < 14) return { unit: 'day', n: days };
  return { unit: 'week', n: Math.floor(days / 7) };
}

/* A span in full words, never "2 d": "2 dager og 4 timer" under three days, else one unit. */
function predictSpanLong(ms) {
  // predict-util.js (spanParts) loads with the game; the invite and the Matches sidebar run without it.
  const { unit, n } = typeof spanParts === 'function' ? spanParts(ms) : predictSpanParts(ms);
  if (unit === 'now') return t('overview.predict.span.now');
  const words = (u, k) => t(`overview.predict.span.${u}${k === 1 ? '1' : ''}`, { n: k });
  const hours = Math.floor(Math.abs(ms) / 3600000) - n * 24;
  return unit === 'day' && n < 3 && hours > 0 ? t('overview.predict.span.and', { a: words('day', n), b: words('hour', hours) }) : words(unit, n);
}

/* A date written out: "lørdag 28. november". */
function predictLongDate(iso) {
  return dateText(new Date(`${iso}T12:00:00Z`), { weekday: 'long', day: 'numeric', month: 'long' });
}

/* The card's pill: its words and an arrow drawn as an icon (a text arrow sits off the line in Archivo). */
function predictPill(text) {
  const pill = el('span', 'overview-predict__cta');
  const icon = svgEl('svg', { viewBox: '0 0 16 16', 'aria-hidden': 'true', fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
  icon.append(svgEl('path', { d: 'M3 8h10M9 4l4 4-4 4' }));
  pill.append(el('span', '', text), icon);
  return pill;
}

/* Where a view's Explore tools stand (placeToolLinks): where the markup has
   them on a desktop or a tablet (beside the panel, or under it), and at the
   panel's foot on a phone, under its legend, so the view's own content comes
   first. data-place-wide="foot" keeps them at the foot on every width (the
   ladder). A marker keeps each one's place, and crossing 760px moves them
   back and forth. */
function placeToolLinks() {
  const phone = PHONE_SHEETS.matches;
  for (const nav of document.querySelectorAll('.tool-links[data-tools]')) {
    if (!nav.toolHome) {
      nav.toolHome = document.createComment(' tool links ');
      nav.before(nav.toolHome);
    }
    const panel = nav.toolHome.parentElement.closest('.panel')
      || nav.toolHome.parentElement.closest('section')?.querySelector('.panel');
    if (!panel) continue;
    const foot = phone || nav.dataset.placeWide === 'foot';
    if (foot) {
      if (nav.parentElement !== panel || nav !== panel.lastElementChild) panel.appendChild(nav);
    } else if (nav.previousSibling !== nav.toolHome) nav.toolHome.after(nav);
    nav.classList.toggle('tool-links--foot', foot);
  }
}

/* The Explore tools (and the ladder) a view leads on to (data-tools), each
   its thumbnail, name and what it shows, as on the overview; placed by
   placeToolLinks. Rebuilt only when the language changes. What if goes once
   the season is played, and a strip with nothing left in it goes with it. */
function renderToolLinks(report) {
  placeToolLinks();
  const open = report.model?.matches_remaining > 0;
  for (const foot of document.querySelectorAll('.tool-links[data-tools]')) {
    if (foot.dataset.lang !== currentLang) {
      foot.dataset.lang = currentLang;
      const list = el('div', 'tool-links__list');
      for (const id of foot.dataset.tools.split(' ')) {
        // A view of its own (the ladder) opens as that view.
        const view = !EXPLORE_ITEMS.includes(id);
        const copy = view ? id : `explore.${id}`;
        const tool = el('button', 'overview-tool');
        tool.type = 'button';
        if (view) tool.addEventListener('click', (event) => openCardView(id, event.currentTarget));
        else tool.dataset.openTool = id;
        const text = el('span', 'overview-tool__text');
        // The rows show the short line in place of the description.
        text.append(el('span', 'overview-tool__title', t(`${copy}.title`)), el('span', 'overview-tool__desc', t(`${copy}.desc`)),
          el('span', 'overview-tool__short', t(`${copy}.short`)));
        tool.append(exploreThumb(id), text);
        list.appendChild(tool);
      }
      foot.replaceChildren(el('div', 'label', t('toollink.heading')), list);
    }
    const whatIf = foot.querySelector('[data-open-tool="whatif"]');
    if (whatIf) whatIf.hidden = !open;
    const shown = [...foot.querySelectorAll('.overview-tool')].filter((tool) => !tool.hidden).length;
    foot.dataset.count = String(shown);
    foot.hidden = !shown;
  }
}
/* Clicking a card (not a button or link inside it) opens its match. */
/* An earlier meeting: the result with that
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
  if (id) await openMatchInSeason(id, m.season, source);
}

/* A match of a season that is not on show: its season is loaded with the match already set. */
async function openMatchInSeason(id, season, source) {
  // The new entry is pushed here, before anything draws: a draw while the old
  // season is still up then only rewrites this entry (the season load's own
  // draw gives it its ?season=), never the match the reader came from.
  const params = new URLSearchParams(window.location.search);
  params.set('view', 'match');
  params.set('match', id);
  params.set('season', String(season));
  window.history.replaceState({ ...(window.history.state || {}), y: window.scrollY }, '');
  window.history.pushState({ n: historyDepth() + 1 }, '', `${window.location.pathname}?${params.toString()}`);
  lastPageKey = pageKeyOf(params);
  state.matchId = String(id);
  state.activeView = 'match';
  if (typeof track === 'function') track('match_open', { from: source });
  await loadSeason(Number(season));
  window.scrollTo({ top: 0, behavior: 'instant' });
  const found = findMatch(id);
  if (found && found.slug !== state.league) { state.league = found.slug; render(); }
}

function matchCard(title, note) {
  const card = el('div', 'match-card');
  const head = el('div', 'match-card__head');
  head.appendChild(el('h2', 'match-card__title', title));
  if (note) head.appendChild(el('span', 'match-card__note', note));
  card.appendChild(head);
  return card;
}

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
        if (!codeReady(state.activeView)) return;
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

/* A referee's name as a key: first and last name, lower case, æ ø å and accents folded. FotMob's match
   page and our data spell some names differently ("Mohammad Aslam" / "Mohammad Usman Aslam",
   "Joergen" / "Jørgen"). */
function refereeKey(name) {
  const folded = String(name).toLowerCase().replace(/ø/g, 'oe').replace(/æ/g, 'ae').replace(/å/g, 'aa')
    .normalize('NFD').replace(/[̀-ͯ]/g, '');
  const parts = folded.split(/[\s-]+/).filter(Boolean);
  return parts.length ? `${parts[0]} ${parts[parts.length - 1]}` : folded;
}

function ratingById(id) {
  return allTeams().find((team) => String(team.team_id) === String(id))?.rating ?? 0;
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
  if (!codeReady('compare')) { withCode('compare', () => openCompareWith(teamId, rivalId)); return; }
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

/* Two clubs' meetings, from the first one's file (slices.py): null while it is on its way, when the page is
   drawn again as it lands. */
const clubMeetings = new Map();
function meetingsOf(homeId, awayId) {
  const key = [String(homeId), String(awayId)].sort().join('\t');
  if (state.h2h) return state.h2h[key] || [];
  const club = key.split('\t')[0];
  if (!clubMeetings.has(club)) {
    clubMeetings.set(club, null);
    fetch(`/data/h2h/${club}.json`)
      .then((response) => (response.ok ? response.json() : {}))
      .catch(() => ({}))
      .then((data) => {
        clubMeetings.set(club, expandH2h(data));
        if (state.activeView === 'compare' || state.activeView === 'match') render();
      });
  }
  const own = clubMeetings.get(club);
  return own && (own[key] || []);
}

let h2hRequest = null;

/* Every club's meetings, for the search. */
function requestH2h() {
  h2hRequest ??= fetch('/data/h2h.json')
    .then((response) => {
      if (!response.ok) throw new Error(`/data/h2h.json ${response.status}`);
      return response.json();
    })
    .then((data) => {
      state.h2h = expandH2h(data);
    })
    .catch((error) => {
      console.warn('[Boot] h2h.json unavailable', error);
      track('load_error', { file: 'h2h', message: error.message });
    });
  return h2hRequest;
}

function buildCompareThumb(teamId, teamName, rival, row, report) {
  const thumb = el('div', 'team-hub__compare-thumb');
  thumb.setAttribute('aria-hidden', 'true');
  const crests = el('div', 'team-hub__compare-crests');
  const c1 = teamLogo(teamId, teamName, true);
  const c2 = teamLogo(rival.team_id, rival.team, true);
  if (c1) crests.appendChild(c1);
  crests.appendChild(el('span', 'team-hub__compare-vs', 'vs'));
  if (c2) crests.appendChild(c2);
  thumb.appendChild(crests);

  let hw = 0.4;
  let dr = 0.25;
  let aw = 0.35;
  if (row && report?.model && typeof matchOdds === 'function' && typeof blendOdds === 'function') {
    try {
      const base = matchOdds(report.model, row.rating + (typeof surfaceEdge === 'function' ? surfaceEdge(report.model, teamId, rival.team_id) : 0), rival.rating);
      const blended = blendOdds(report.model, base, teamId, rival.team_id);
      if (blended && Number.isFinite(blended.home_win)) {
        hw = blended.home_win;
        dr = blended.draw;
        aw = blended.away_win;
      }
    } catch { /* fallback to neutral preview bar */ }
  }
  const bar = el('div', 'team-hub__compare-bar');
  const seg = (cls, flex) => {
    const s = el('span', `team-hub__compare-seg team-hub__compare-seg--${cls}`);
    s.style.flexGrow = String(Math.max(0.08, flex));
    return s;
  };
  bar.append(seg('home', hw), seg('draw', dr), seg('away', aw));
  thumb.appendChild(bar);
  return thumb;
}

/* Where the model expects a club to finish: the mean of its distribution.

   The grid is ordered by this rather than by the current table, so the heavy
   cells lie on the diagonal. Ordering by the live standings falls apart as
   soon as you rewind -- on 11 April 2026 it leaves only 2.00 of the 16.0
   probability mass on the diagonal against 3.86 for this ordering, which is
   what made the grid look like noise.

   The obvious alternative, walking the columns and taking whichever club is
   likeliest to land in each place, actually scores worse (3.26): it spends the
   strong clubs early and strands the rest. This is within 0.4% of the best
   ordering an exhaustive pairwise search can find. */
function expectedFinish(row) {
  return row.position_probabilities.reduce(
    (total, probability, index) => total + probability * (index + 1),
    0,
  );
}

/* One file per season holds every matchday's club rows (bundles.py), in place
   of a full report per day. A season published before that file existed has
   none; its callers then fall back to the per-day reports. */
const timelines = new Map();

function fetchTimeline(season) {
  if (!timelines.has(season)) {
    timelines.set(season, fetch(`/data/timeline-${season}.json`)
      .then((response) => (response.ok ? response.json() : null))
      .catch(() => null));
  }
  return timelines.get(season);
}

/* One timeline date as report-shaped tables: just the fields the animation and
   the mountain read. Names come from `names` (team id to name, as the loaded
   report spells them), since the file holds ids only. Null for a date it lacks. */
function timelineReports(timeline, date, names) {
  const day = timeline?.dates?.[date];
  if (!day) return null;
  const reports = {};
  for (const [slug, rows] of Object.entries(day)) {
    reports[slug] = {
      table: rows.map(([teamId, position, rating, probabilities]) => ({
        team_id: teamId, team: names.get(String(teamId)), position, rating, position_probabilities: probabilities,
      })),
    };
  }
  return reports;
}

/* Gentle centered Gaussian smoothing for the drawn rating curve, pinned at
   the first and last points so endpoints (including current Elo) stay exact. */
function smoothRatings(points, radius) {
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
function curvePath(coords, tension = 0.7) {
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

/* The parts of a report few views read (`rerate`, `history`: slices.py keeps them in a file of their own,
   two thirds of the report), put on it. A season's file from before the split has them in it. `asof` is the
   date the report is rewound to: null for one fetched live while the page itself is rewound. */
function reportMore(report, asof = state.asof) {
  if (report.rerate !== undefined) return Promise.resolve(report);
  const { slug, season, current_season: current } = report.league;
  const url = reportUrl(season === current && !asof ? null : season, asof).replace('/data/', '/data/more/');
  return fetchedReport(url).then(applyShortNames).then((all) => Object.assign(report, { rerate: null }, all[slug]), (error) => {
    console.warn('[Report] its further parts are unavailable', error);
    return Object.assign(report, { rerate: null });     // What if says it cannot re-rate
  });
}

/* The Luck table and the scorecard read the same few fields from every
   season's report; seasons-summary.json (bundles.py) holds just those, shaped
   like the reports, so one fetch replaces one per season. Null where the file
   is missing, and each season then falls back to its own report. */
let seasonsSummary = null;

function fetchSummary() {
  seasonsSummary = seasonsSummary || fetch('/data/seasons-summary.json')
    .then((response) => (response.ok ? response.json() : null))
    .then((data) => {
      for (const season of Object.values(data?.seasons || {})) applyShortNames(season);
      return data;
    })
    .catch(() => null);
  return seasonsSummary;
}
/* The all-time meetings between clubs (/data/h2h.json, and a club's own in /data/h2h/): read by Compare, a
   match page and the search, and fetched when one of them first asks. Compact on the wire
   ([date, season, home_id, away_id, goals, goals, home_name, away_name, match_id, round],
   the names as indexes), expanded here to what the page reads. */
function expandH2h(data, shortener = shortName) {
  const names = (data.names || []).map(shortener);
  const meetings = {};
  for (const [key, rows] of Object.entries(data.matches || {})) {
    const normKey = key.split('\t').sort().join('\t');
    meetings[normKey] = rows.map(([date, season, homeId, awayId, homeGoals, awayGoals, home, away, matchId, round]) => ({
      date, season, home_id: homeId, away_id: awayId, home_goals: homeGoals, away_goals: awayGoals,
      home: names[home], away: names[away], match_id: matchId, round,
    }));
  }
  return meetings;
}

/* A player's match rating as a colour step. */
function lineupRatingClass(r) {
  if (r == null) return '';
  if (r >= 9.0) return 'is-elite';
  if (r >= 8.0) return 'is-great';
  if (r >= 7.0) return 'is-good';
  if (r >= 6.0) return 'is-mid';
  return 'is-low';
}

if (typeof module !== 'undefined') {
  module.exports = {
    surfaceEdge, matchOdds, scoreGrid, boxSharePoints, blendOdds, topScorelines, priceCompare, expandH2h, findMatch, trendDegree,
    bandChance, bandWithPlayoff, seasonOutcomes, parseLocks, lockParam, predictInviteRound, rowIn, expectedFinish, timelineReports, ratingsFromParams, lineupRatingClass, europeSplit,
  };
}
