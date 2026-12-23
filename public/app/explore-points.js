/* ---------- explore: points needed (viz=points) ----------------------- */

/* What it takes in points to win, to go to Europe (or up) and to stay up. A
   season under way is read off its simulated runs (`model.place_points`: the
   share of runs each finishing place ended on each points total); a finished
   one, and every season before it, off the final tables in careers.json. */

/* "Usually enough" is the fewest points that got a club there in at least this share of its runs. */
const POINTS_ENOUGH = 0.75;
/* A points total seen in fewer runs than this says nothing about its chance. */
const POINTS_SEEN = 0.002;
/* The strip shows the totals between these chances. */
const POINTS_STRIP = [0.03, 0.97];
const POINTS_SEASONS = 12;

/* The goals a season has, each with the last place that reaches it: the title, the places the division
   plays for, and staying clear of the play-off and the drop. */
function pointsGoals(report) {
  const half = report.table.length / 2;
  const bands = report.league.bands;
  const under = Math.min(...bands.filter((band) => band.first > half).map((band) => band.first));
  const goals = bands
    .filter((band) => band.first <= half && band.tone !== 'playoff')
    .map((band) => ({ key: band.label, band, last: band.last }));
  if (Number.isFinite(under)) goals.push({ key: 'safe', band: null, last: under - 1 });
  return goals;
}

/* The chance that a club ending on each points total reached place `last` or better: [{points, chance}],
   lowest total first, over the totals the runs saw often enough. */
function pointsCurve(placePoints, last) {
  if (!placePoints?.rows?.length) return [];
  const curve = [];
  for (let i = 0; i < placePoints.rows[0].length; i += 1) {
    let all = 0;
    let reached = 0;
    placePoints.rows.forEach((row, place) => { all += row[i]; if (place < last) reached += row[i]; });
    if (all >= POINTS_SEEN) curve.push({ points: placePoints.from + i, chance: reached / all });
  }
  return curve;
}

/* The fewest points from which the chance never falls under `share` again. */
function pointsEnough(curve, share = POINTS_ENOUGH) {
  let best = null;
  for (let i = curve.length - 1; i >= 0 && curve[i].chance >= share; i -= 1) best = curve[i].points;
  return best;
}

/* What a club still has to take for a total: points, from how many matches; `over` when it cannot any more. */
function pointsLeft(row, matches, target) {
  const need = Math.max(0, target - row.points);
  return { need, matches, pace: matches ? need / matches : 0, over: need > 3 * matches };
}

/* What each place took, season by season from careers.json, newest first: [{season, points: [per goal]}].
   A season whose table is not whole (a club outside the data) is left out. */
function pointsHistory(teams, slug, goals, size, before = Infinity) {
  const seasons = new Map();
  for (const team of teams || []) {
    for (const season of team.seasons || []) {
      if (season.league !== slug || !season.played || season.season >= before) continue;
      if (!seasons.has(season.season)) seasons.set(season.season, new Map());
      seasons.get(season.season).set(season.position, season.points);
    }
  }
  return [...seasons.entries()]
    .filter(([, places]) => places.size === size)
    .sort((a, b) => b[0] - a[0])
    .map(([season, places]) => ({ season, points: goals.map(({ last }) => places.get(last)) }));
}

const pointsGoalName = (goal) => (goal.key === 'safe' ? t('points.goal.safe') : bandEdgeName(goal.band));

function renderPoints(report, body) {
  const goals = pointsGoals(report);
  const live = report.model.matches_remaining > 0;
  const placePoints = report.model.place_points;
  const wrap = el('div', 'points');
  const rows = [...report.table].sort((a, b) => a.position - b.position);
  const clubId = [state.pointsClub, getFavoriteClub()].find((id) => id && rows.some((row) => String(row.team_id) === String(id))) || rows[0].team_id;
  const club = rows.find((row) => String(row.team_id) === String(clubId));

  if (live && !placePoints) {
    body.replaceChildren(el('p', 'explore-empty', t('points.missing')));
    return;
  }
  const matches = (report.fixtures || []).filter((match) => String(match.home_id) === String(clubId) || String(match.away_id) === String(clubId)).length;
  const curves = goals.map((goal) => ({ goal, curve: live ? pointsCurve(placePoints, goal.last) : [] }));
  const took = (goal) => rows.find((row) => row.position === goal.last)?.points;
  const figures = curves.map(({ goal, curve }) => (live ? pointsEnough(curve) : took(goal)));
  const title = figures[0];
  const safe = figures[figures.length - 1];
  wrap.appendChild(answerNode({
    main: t(live ? 'points.answer' : 'points.answerDone', { title: num(title), safe: num(safe), season: report.league.season, league: report.league.name }),
    more: live ? t('points.answerHow', { sims: num(report.model.simulations) }) : '',
  }));

  if (live) {
    const pick = el('label', 'points__pick');
    const select = el('select');
    for (const row of [...rows].sort((a, b) => a.team.localeCompare(b.team, localeDate()))) {
      const option = el('option', '', row.team);
      option.value = String(row.team_id);
      select.appendChild(option);
    }
    select.value = String(clubId);
    select.addEventListener('change', () => { state.pointsClub = select.value; renderPoints(report, body); });
    pick.append(el('span', '', t('points.club')), select);
    wrap.appendChild(pick);
    const [low, high] = club.points_range || [];
    wrap.appendChild(el('p', 'points__club', t('points.clubLine', {
      team: club.team, points: num(club.points), n: num(matches), low: num(low ?? club.expected_points), high: num(high ?? club.expected_points),
    })));
  }

  const list = el('div', 'points__goals');
  curves.forEach(({ goal, curve }, index) => {
    const card = el('div', 'points__goal');
    card.style.setProperty('--goal', goal.band ? bandColor(goal.band, rows.length) : 'var(--ink-muted)');
    const head = el('div', 'points__head');
    head.append(el('h3', 'points__name', pointsGoalName(goal)), el('b', 'points__figure', figures[index] == null ? '–' : num(figures[index])));
    card.appendChild(head);
    if (live) {
      if (figures[index] != null) {
        const { need, pace, over } = pointsLeft(club, matches, figures[index]);
        card.appendChild(el('p', 'points__need', need === 0 ? t('points.there', { team: club.team })
          : over ? t('points.over', { team: club.team }) : t('points.need', { team: club.team, need: num(need), n: num(matches), pace: num(pace, 1) })));
      }
      const inside = curve.filter(({ chance }) => chance > POINTS_STRIP[0] && chance < POINTS_STRIP[1]);
      if (inside.length) card.appendChild(pointsStrip(inside, goal, club));
    } else {
      card.appendChild(el('p', 'points__need', t('points.took', { n: num(goal.last), team: rows.find((row) => row.position === goal.last)?.team })));
    }
    list.appendChild(card);
  });
  wrap.appendChild(list);

  const history = pointsHistory(state.careers?.teams, report.league.slug, goals, rows.length, live ? report.league.season : report.league.season + 1);
  if (history.length) wrap.appendChild(pointsHistoryTable(history, goals));
  wrap.appendChild(el('p', 'explore-note', t(live ? 'points.note' : 'points.noteDone', { enough: pct(POINTS_ENOUGH, 0) })));
  body.replaceChildren(wrap);
}

/* A cell per points total, filled as high as the chance it gives; the club's own range underlined. */
function pointsStrip(curve, goal, club) {
  // A strip too long for a phone keeps every other total.
  const step = Math.ceil(curve.length / 14);
  const cells = curve.filter((_, index) => index % step === 0);
  const strip = el('ol', 'points__strip');
  const [low, high] = club.points_range || [Infinity, -Infinity];
  for (const { points, chance } of cells) {
    const cell = el('li', `points__cell${points >= low && points <= high ? ' is-club' : ''}`);
    cell.style.setProperty('--p', `${Math.round(chance * 100)}%`);
    cell.append(el('span', 'points__chance', num(Math.round(chance * 100))), el('span', 'points__bar'), el('span', 'points__total', num(points)));
    cell.setAttribute('aria-label', t('points.cell', { points: num(points), p: pct(chance, 0), goal: pointsGoalName(goal) }));
    strip.appendChild(cell);
  }
  return strip;
}

function pointsHistoryTable(history, goals) {
  const shown = history.slice(0, POINTS_SEASONS);
  const box = el('div', 'points__history');
  box.appendChild(el('h3', 'points__name', t('points.history')));
  const table = el('table', 'points__table');
  const head = el('tr');
  head.append(el('th', '', t('points.season')), ...goals.map((goal) => el('th', '', pointsGoalName(goal))));
  const thead = el('thead');
  thead.appendChild(head);
  const tbody = el('tbody');
  for (const { season, points } of shown) {
    const tr = el('tr');
    tr.append(el('th', '', String(season)), ...points.map((value) => el('td', '', num(value))));
    tbody.appendChild(tr);
  }
  const foot = el('tr', 'points__mean');
  foot.append(el('th', '', t('points.mean')), ...goals.map((_, i) => el('td', '', num(shown.reduce((sum, { points }) => sum + points[i], 0) / shown.length, 1))));
  tbody.appendChild(foot);
  table.append(thead, tbody);
  box.appendChild(table);
  return box;
}

if (typeof module !== 'undefined') {
  module.exports = { pointsGoals, pointsCurve, pointsEnough, pointsLeft, pointsHistory };
}
