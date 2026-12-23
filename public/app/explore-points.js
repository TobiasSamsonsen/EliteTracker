/* ---------- explore: points needed (viz=points) ----------------------- */

/* What it takes in points to win, to go to Europe (or up) and to stay up. A
   season under way is read off its simulated runs (`model.place_points`: the
   share of runs each finishing place ended on each points total); a finished
   one, and every season before it, off the final tables in careers.json. */

/* "Usually enough" is the fewest points that got a club there in at least this share of its runs. */
const POINTS_ENOUGH = 0.75;
/* A points total seen in fewer runs than this says nothing about its chance. */
const POINTS_SEEN = 0.002;
/* The strip shows this many totals under the one that is usually enough, and this many over it. */
const POINTS_STRIP = [6, 2];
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

/* The totals a goal's strip shows, the same number for every goal: [{points, chance}]. A total the runs hardly
   saw is below or above all of them, and a chance never falls with a point more (at the top of the table
   it can by a hair: which club it is that ends there). */
function pointsWindow(curve, figure) {
  if (figure == null || !curve.length) return [];
  const seen = new Map(curve.map(({ points, chance }) => [points, chance]));
  const cells = [];
  let best = 0;
  for (let points = figure - POINTS_STRIP[0]; points <= figure + POINTS_STRIP[1]; points += 1) {
    best = Math.max(best, seen.get(points) ?? (points > curve[curve.length - 1].points ? 1 : 0));
    cells.push({ points, chance: best });
  }
  return cells;
}

function renderPoints(report, body) {
  const goals = pointsGoals(report);
  const live = report.model.matches_remaining > 0;
  const placePoints = report.model.place_points;
  if (live && !placePoints) {
    body.replaceChildren(el('p', 'explore-empty', t('points.missing')));
    return;
  }
  const wrap = el('div', 'points');
  const rows = [...report.table].sort((a, b) => a.position - b.position);
  const clubId = [state.pointsClub, getFavoriteClub()].find((id) => id && rows.some((row) => String(row.team_id) === String(id))) || rows[0].team_id;
  const club = rows.find((row) => String(row.team_id) === String(clubId));
  const matches = (report.fixtures || []).filter((match) => String(match.home_id) === String(clubId) || String(match.away_id) === String(clubId)).length;
  const curves = goals.map((goal) => (live ? pointsCurve(placePoints, goal.last) : []));
  const last = (goal) => rows.find((row) => row.position === goal.last);
  const figures = goals.map((goal, i) => (live ? pointsEnough(curves[i]) : last(goal)?.points));
  const history = pointsHistory(state.careers?.teams, report.league.slug, goals, rows.length, report.league.season).slice(0, POINTS_SEASONS);

  // The race the division is about: the title, or going up.
  const main = Math.max(0, goals.findIndex(({ band }) => band === answerTopBand(report)));
  if (figures[main] != null && figures[figures.length - 1] != null) {
    wrap.appendChild(answerNode({
      main: t(live ? 'points.answer' : 'points.answerDone', {
        title: num(figures[main]), race: answerBandWord(goals[main].band, report.league.slug), safe: num(figures[figures.length - 1]), season: report.league.season,
      }),
    }));
  }
  if (live) wrap.appendChild(pointsClubBar(report, body, rows, club, matches));

  const list = el('div', 'points__goals');
  list.dataset.count = goals.length;
  goals.forEach((goal, index) => {
    const figure = figures[index];
    const card = el('div', 'points__goal');
    card.style.setProperty('--goal', goal.band ? bandColor(goal.band, rows.length) : 'var(--ink-muted)');
    const head = el('div', 'points__head');
    head.append(el('h3', 'points__name', pointsGoalName(goal)), el('b', 'points__figure', figure == null ? '–' : num(figure)));
    card.appendChild(head);
    if (!live) {
      card.appendChild(el('p', 'points__need', t('points.took', { n: num(goal.last), team: last(goal)?.team })));
    } else if (figure != null) {
      const { need, pace, over } = pointsLeft(club, matches, figure);
      card.append(
        el('p', `points__need${need === 0 ? ' is-there' : ''}`, need === 0 ? t('points.there') : over ? t('points.over') : t('points.need', { need: num(need), pace: num(pace, 1) })),
        pointsStrip(pointsWindow(curves[index], figure), goal, figure));
    }
    const past = history.map(({ points }) => points[index]);
    if (past.length > 1) {
      card.appendChild(el('p', 'points__past', t('points.past', {
        from: history[history.length - 1].season, to: history[0].season, low: num(Math.min(...past)), high: num(Math.max(...past)),
        mean: num(past.reduce((sum, value) => sum + value, 0) / past.length, 0),
      })));
    }
    list.appendChild(card);
  });
  wrap.appendChild(list);
  if (history.length) wrap.appendChild(pointsHistoryTable(history, goals));
  wrap.appendChild(el('p', 'explore-note', t(live ? 'points.note' : 'points.noteDone', { enough: pct(POINTS_ENOUGH, 0), sims: num(report.model.simulations) })));
  body.replaceChildren(wrap);
}

/* Whose points the cards count: the club, a list to pick another from, and where it stands. */
function pointsClubBar(report, body, rows, club, matches) {
  const bar = el('div', 'points__club');
  const pick = el('button', 'points__pick');
  pick.type = 'button';
  pick.setAttribute('aria-haspopup', 'true');
  pick.setAttribute('aria-expanded', 'false');
  const crest = teamLogo(club.team_id, club.team, true);
  if (crest) { crest.alt = ''; pick.appendChild(crest); }
  pick.append(el('span', '', club.team), uiIcon('chevron-down', 14));
  pick.addEventListener('click', () => openPickMenu(pick, {
    label: t('overview.clubStripLabel'),
    value: String(club.team_id),
    options: [...rows].sort((a, b) => a.team.localeCompare(b.team, localeDate())).map((row) => ({ value: String(row.team_id), text: row.team })),
    onPick: (value) => { state.pointsClub = value; renderPoints(report, body); },
  }));
  const [low, high] = club.points_range || [club.expected_points, club.expected_points];
  bar.append(pick, el('span', 'points__standing', t('points.clubLine', { points: num(club.points), n: num(matches), low: num(low), high: num(high) })));
  return bar;
}

/* A bar per points total, as high as the chance it gives: faint until the total that is usually enough. */
function pointsStrip(cells, goal, figure) {
  const strip = el('ol', 'points__strip');
  for (const { points, chance } of cells) {
    const cell = el('li', `points__cell${points >= figure ? ' is-enough' : ''}`);
    cell.style.setProperty('--p', `${Math.round(chance * 100)}%`);
    cell.append(el('span', 'points__chance', num(Math.round(chance * 100))), el('span', 'points__bar'), el('span', 'points__total', num(points)));
    cell.setAttribute('aria-label', t('points.cell', { points: num(points), p: pct(chance, 0), goal: pointsGoalName(goal) }));
    strip.appendChild(cell);
  }
  return strip;
}

/* Every season behind the cards' averages, closed until asked for. */
function pointsHistoryTable(history, goals) {
  const table = el('table', 'points__table');
  const head = el('tr');
  head.append(el('th', '', t('points.season')), ...goals.map((goal) => el('th', '', pointsGoalName(goal))));
  const thead = el('thead');
  thead.appendChild(head);
  const tbody = el('tbody');
  for (const { season, points } of history) {
    const tr = el('tr');
    tr.append(el('th', '', String(season)), ...points.map((value) => el('td', '', num(value))));
    tbody.appendChild(tr);
  }
  table.append(thead, tbody);
  return moreFold('points', t('points.history'), `${history[history.length - 1].season}–${history[0].season}`, (body) => body.appendChild(table));
}

if (typeof module !== 'undefined') {
  module.exports = { pointsGoals, pointsWindow, pointsCurve, pointsEnough, pointsLeft, pointsHistory };
}
