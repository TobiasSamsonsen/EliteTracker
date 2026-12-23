/* ---------- answers: what a page says, in a sentence ------------------ */

/* Each main view opens on the one thing most readers came for, in words, with
   what the last round did to it. The functions build plain text from a report
   (and the report before the last round, `overviewBefore`), so the tests read
   them; `answerNode` draws it: `main` in full ink, `more` after it, muted. */

/* A chance this close to one is settled, to zero gone. */
const ANSWER_SETTLED = 0.9995;
/* A club's title chance leads its sentence from here up, before its closest race. */
const ANSWER_TITLE = 0.1;
/* Two sides closer than this in a match's odds are "even". */
const ANSWER_EVEN = 0.05;

function answerMove(now, before, short = false) {
  if (now == null || before == null) return '';
  const points = Math.round((now - before) * 100);
  if (!points) return '';
  return t(`answer.${points > 0 ? 'up' : 'down'}${short ? 'Short' : ''}`, { n: num(Math.abs(points)) });
}

/* The race that heads a division: the title in Eliteserien, promotion in OBOS-ligaen. */
function answerTopBand(report) {
  const tone = report.league.slug === 'obosligaen' ? 'top' : 'champion';
  return report.league.bands.find((band) => band.tone === tone) || null;
}
const answerDownBand = (report) => report.league.bands.find((band) => band.tone === 'relegation') || null;

/* What a band is called inside a sentence. */
function answerBandWord(band, slug) {
  if (band.tone === 'champion') return t('answer.band.title');
  if (band.tone === 'relegation') return t('answer.band.down');
  if (band.tone === 'top' && slug === 'obosligaen') return t('answer.band.up');
  return bandEdgeName(band);
}

/* The club likeliest to finish in a band, its chance, and its chance before the last round. */
function answerLeader(report, band, before = null, below = 2) {
  if (!band) return null;
  const slug = report.league.slug;
  const best = report.table
    .map((row) => ({ row, chance: bandChance(row, band, slug) }))
    .filter(({ chance }) => chance < below)
    .sort((a, b) => b.chance - a.chance)[0];
  if (!best) return null;
  const was = rowIn(before, best.row);
  return { ...best, was: was ? bandChance(was, band, slug) : null };
}

const answerNames = (names) => (names.length < 2 ? names.join('')
  : t('answer.and', { a: names.slice(0, -1).join(', '), b: names[names.length - 1] }));

/* How a finished division ended: who won it and by how much, and who went straight down (or up). */
function answerFinished(report) {
  const rows = [...report.table].sort((a, b) => a.position - b.position);
  const [first, second] = rows;
  if (!first || !second) return null;
  const obos = report.league.slug === 'obosligaen';
  const gap = first.points - second.points;
  const words = { team: first.team, second: second.team, league: report.league.name, season: report.league.season, points: num(first.points), n: num(gap) };
  const band = obos ? answerTopBand(report) : answerDownBand(report);
  const clubs = band ? rows.filter((row) => row.position >= band.first && row.position <= band.last).map((row) => row.team) : [];
  return {
    main: t(gap > 0 ? 'answer.finished' : 'answer.finishedLevel', words),
    more: clubs.length ? t(obos ? 'answer.wentUp' : 'answer.wentDown', { clubs: answerNames(clubs) }) : '',
  };
}

function overviewAnswer(report, before = null) {
  if (!report?.table?.length) return null;
  if (report.model.matches_remaining === 0) return answerFinished(report);
  const slug = report.league.slug;
  const band = answerTopBand(report);
  const top = answerLeader(report, band, before);
  if (!top) return null;
  const what = slug === 'obosligaen' ? 'up' : 'title';
  const race = t(`answer.favourite.${what}`);
  const down = answerLeader(report, answerDownBand(report), before, ANSWER_SETTLED);
  if (isPreseason(report)) {
    return {
      main: t('answer.overview.pre', { team: top.row.team, race, p: pct(top.chance, 0) }),
      more: down ? t('answer.overview.down', { team: down.row.team, p: pct(down.chance, 0), move: '' }) : '',
    };
  }
  return {
    main: top.chance > ANSWER_SETTLED ? t('answer.overview.won', { team: top.row.team, race: t(`answer.won.${what}`) })
      : t('answer.overview.top', { team: top.row.team, race, p: pct(top.chance, 0), move: answerMove(top.chance, top.was) }),
    more: down && down.chance > 0.05
      ? t('answer.overview.down', { team: down.row.team, p: pct(down.chance, 0), move: answerMove(down.chance, down.was, true) }) : '',
  };
}

/* The table: who leads by how much, and how far the first club under the line is from safety. */
function tableAnswer(report) {
  if (!report?.table?.length) return null;
  if (report.model.matches_remaining === 0) return answerFinished(report);
  if (isPreseason(report)) {
    const best = [...report.table].sort((a, b) => b.expected_points - a.expected_points || b.rating - a.rating)[0];
    return { main: t('answer.table.pre', { team: best.team, points: num(best.expected_points) }), more: '' };
  }
  const rows = [...report.table].sort((a, b) => a.position - b.position);
  const gap = rows[0].points - rows[1].points;
  const half = rows.length / 2;
  const under = Math.min(...report.league.bands
    .filter((band) => band.first > half && (band.tone === 'relegation' || band.tone === 'playoff')).map((band) => band.first));
  const first = rows.find((row) => row.position === under);
  const safe = rows.find((row) => row.position === under - 1);
  const short = first && safe ? safe.points - first.points : null;
  return {
    main: t(gap > 0 ? 'answer.table.lead' : 'answer.table.level', { team: rows[0].team, second: rows[1].team, n: num(gap) }),
    more: short == null ? '' : t(short > 0 ? 'answer.table.safe' : 'answer.table.safeLevel', { team: first.team, pos: num(under), n: num(short) }),
  };
}

/* One page of the matches (`items` from matchesTimeline): when its round starts, its closest call and its
   clearest favourite; once played, its goals and the match with the most. */
function matchesAnswer(items) {
  const counts = new Map();
  for (const { match } of items || []) if (match.round) counts.set(match.round, (counts.get(match.round) || 0) + 1);
  const round = [...counts].sort((a, b) => b[1] - a[1])[0]?.[0];
  if (!round) return null;
  const inRound = items.filter(({ match }) => match.round === round);
  const played = inRound.filter((item) => item.played && item.match.home_goals != null).map(({ match }) => match);
  const left = inRound.filter((item) => !item.played).map(({ match }) => match);
  if (!left.length) {
    if (!played.length) return null;
    const goals = (match) => match.home_goals + match.away_goals;
    const most = [...played].sort((a, b) => goals(b) - goals(a))[0];
    const alone = played.filter((match) => goals(match) === goals(most)).length === 1;
    return {
      main: t('answer.matches.played', { n: num(played.length), round: num(round), goals: num(played.reduce((sum, match) => sum + goals(match), 0)) }),
      more: alone && played.length > 1 ? t('answer.matches.wild', { home: most.home, away: most.away, score: `${most.home_goals}–${most.away_goals}` }) : '',
    };
  }
  const top = (match) => Math.max(match.home_win, match.draw, match.away_win);
  const side = (match) => Math.max(match.home_win, match.away_win);
  const even = [...left].sort((a, b) => top(a) - top(b))[0];
  const clear = [...left].sort((a, b) => side(b) - side(a))[0];
  return {
    main: played.length ? t(left.length === 1 ? 'answer.matches.leftOne' : 'answer.matches.left', { n: num(left.length), round: num(round) })
      : t('answer.matches.next', { n: num(round), date: predictLongDate(left.map((match) => match.date).sort()[0]) }),
    more: left.length < 2 ? '' : t('answer.matches.odds', {
      home: even.home, away: even.away, team: clear.home_win > clear.away_win ? clear.home : clear.away, p: pct(side(clear), 0),
    }),
  };
}

/* The places a club ends on in eight simulated seasons of ten: the first and last after a tenth off each end. */
function answerPlaces(row) {
  let sum = 0;
  let low = null;
  for (const [index, p] of row.position_probabilities.entries()) {
    sum += p;
    if (low == null && sum >= 0.1) low = index + 1;
    if (sum >= 0.9 - 1e-9) return [low, index + 1];
  }
  return [low ?? 1, row.position_probabilities.length];
}

function gridAnswer(report) {
  if (!report?.table?.length) return null;
  if (report.model.matches_remaining === 0) return null;
  const spans = report.table.map((row) => ({ row, places: answerPlaces(row) }));
  const width = ({ places: [low, high] }) => high - low;
  const range = ({ places: [low, high] }) => (low === high ? t('answer.place', { n: low }) : t('answer.places', { low, high }));
  const open = [...spans].sort((a, b) => width(b) - width(a) || a.row.position - b.row.position)[0];
  const sure = [...spans].sort((a, b) => width(a) - width(b) || a.row.position - b.row.position)[0];
  if (!width(open)) return null;
  return {
    main: t('answer.grid.open', { team: open.row.team, places: range(open) }),
    more: t('answer.grid.sure', { team: sure.row.team, places: range(sure) }),
  };
}

function ladderAnswer(reports) {
  const all = Object.values(reports || {}).flatMap((report) => (report.table || []).map((row) => ({ ...row, slug: report.league.slug })))
    .sort((a, b) => b.rating - a.rating);
  if (all.length < 2) return null;
  const lower = all.find((row) => row.slug === 'obosligaen');
  const above = lower ? all.filter((row) => row.slug === 'eliteserien' && row.rating > lower.rating).length : 0;
  return {
    main: t('answer.ladder.top', { team: all[0].team, rating: num(Math.round(all[0].rating)), n: num(Math.round(all[0].rating) - Math.round(all[1].rating)), second: all[1].team }),
    more: lower && all.some((row) => row.slug === 'eliteserien') ? t('answer.ladder.lower', { team: lower.team, n: num(above + 1) }) : '',
  };
}

/* The race a club's season is about: the title from ANSWER_TITLE up, else its most open race. */
function clubRace(row, report) {
  const slug = report.league.slug;
  const races = report.league.bands
    .filter((band) => band.tone !== 'playoff' && !(slug === 'obosligaen' && band.tone === 'champion'))
    .map((band) => ({ band, chance: bandChance(row, band, slug) }));
  const title = races.find(({ band }) => band.tone === 'champion');
  if (title && title.chance >= ANSWER_TITLE) return title;
  return races.filter(({ chance }) => chance >= 0.02).sort((a, b) => Math.abs(a.chance - 0.5) - Math.abs(b.chance - 0.5))[0] || null;
}

/* What a club has settled, by the race's tone. */
function clubSettled(band, slug) {
  if (band.tone === 'relegation') return t('answer.club.relegated');
  const won = band.tone === 'champion' ? 'title' : band.tone === 'top' && slug === 'obosligaen' ? 'up' : null;
  return t('answer.club.settled', { race: won ? t(`answer.won.${won}`) : bandEdgeName(band) });
}

/* A club's own answer. It stands under the club's name, so it does not say it. */
function clubAnswer(row, report, before = null) {
  if (!row?.position_probabilities) return null;
  const slug = report.league.slug;
  if (report.model.matches_remaining === 0) {
    const change = Math.round(row.rating_change || 0);
    const inBand = (band) => band && row.position >= band.first && row.position <= band.last;
    const fate = inBand(answerDownBand(report)) ? t('answer.fate.down')
      : slug === 'obosligaen' && inBand(answerTopBand(report)) ? t('answer.fate.up') : '';
    return {
      main: t(row.position === 1 ? 'answer.club.won' : 'answer.club.done', { pos: num(row.position), points: num(row.points), league: report.league.name, fate }),
      more: change ? t(change > 0 ? 'answer.club.rose' : 'answer.club.fell', { n: num(Math.abs(change)) }) : '',
    };
  }
  const race = clubRace(row, report);
  const was = race && !isPreseason(report) ? rowIn(before, row) : null;
  const [low, high] = row.points_range || [];
  const points = low != null && low !== high ? t('answer.club.range', { low: num(low), high: num(high) })
    : t('answer.club.points', { points: num(row.expected_points) });
  if (!race) {
    const place = row.position_probabilities.indexOf(Math.max(...row.position_probabilities)) + 1;
    return { main: t('answer.club.place', { pos: num(place) }), more: points };
  }
  return {
    main: race.chance > ANSWER_SETTLED ? clubSettled(race.band, slug)
      : t(race.band.tone === 'relegation' ? 'answer.club.risk' : 'answer.club.race', {
        p: pct(race.chance, 0), race: answerBandWord(race.band, slug),
        move: was ? answerMove(race.chance, bandChance(was, race.band, slug)) : '',
      }),
    more: points,
  };
}

/* A match: the favourite before it, and what the result was by those odds after. */
function matchAnswer(match, played, odds) {
  if (!odds || odds.home_win == null) return null;
  const { home, away } = match;
  if (!played) {
    if (Math.abs(odds.home_win - odds.away_win) < ANSWER_EVEN) {
      return { main: t('answer.match.even', { home, away, h: pct(odds.home_win, 0), a: pct(odds.away_win, 0) }), more: '' };
    }
    const first = odds.home_win > odds.away_win;
    return { main: t('answer.match.favourite', { team: first ? home : away, p: pct(first ? odds.home_win : odds.away_win, 0) }), more: '' };
  }
  const gap = match.home_goals - match.away_goals;
  if (!gap) return { main: t('answer.match.draw', { p: pct(odds.draw, 0) }), more: '' };
  const chance = gap > 0 ? odds.home_win : odds.away_win;
  const key = chance < 0.25 ? 'upset' : chance >= 0.5 ? 'expected' : 'won';
  return { main: t(`answer.match.${key}`, { team: gap > 0 ? home : away, p: pct(chance, 0) }), more: '' };
}

function answerNode(answer, className = '') {
  if (!answer) return null;
  const node = el('p', `answer ${className}`.trim());
  node.appendChild(el('b', 'answer__main', answer.main));
  if (answer.more) node.append(' ', el('span', 'answer__more', answer.more));
  return node;
}

/* The sentences whose place is in the page (`data-answer`), for the view on show; drawn again when the
   report before the last round lands (divisionOnDay) and when the matches turn to another round. */
function renderAnswers() {
  const report = state.reports?.[state.league];
  if (!report) return;
  const say = {
    table: () => tableAnswer(report),
    matches: () => {
      const { weeks, byWeek, index } = matchesTimeline(report);
      return state.matchesFavOnly ? null : matchesAnswer(byWeek.get(weeks[index]));
    },
    grid: () => gridAnswer(report),
    ladder: () => ladderAnswer(state.reports),
    team: () => clubAnswer(report.table.find((row) => String(row.team_id) === String(state.teamFocusId)), report, overviewBefore(report)),
  }[state.activeView];
  const slot = document.querySelector(`[data-answer="${state.activeView}"]`);
  if (!slot || !say) return;
  const node = answerNode(say());
  slot.hidden = !node;
  slot.replaceChildren(...(node ? node.childNodes : []));
}

if (typeof module !== 'undefined') {
  module.exports = { overviewAnswer, tableAnswer, matchesAnswer, gridAnswer, ladderAnswer, clubAnswer, matchAnswer, answerPlaces, clubRace };
}
