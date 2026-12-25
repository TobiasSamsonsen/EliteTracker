/* ---------- hero & model card ------------------------------------- */

/* The hero's race: the clubs still contending for one band, side by side. A
   band is open while some club's chance of it lies between 10 % and 95 %. A
   club from 95 % up is through (the site's one threshold for "as good as
   certain"): shown first and muted, so a band of several places shows how
   many are left. One from 5 % up is shown as a contender, so an open race
   has its outsiders too. The first open band down the table is shown, so a
   settled title hands over to the places below it. Null once every band is
   settled or the season is over. */
const RACE_OPEN = 0.1;
const RACE_SHOWN = 0.05;
const RACE_SETTLED = 0.95;

function heroRace(report) {
  // A finished season is told by its champion, even while a relegation
  // play-off against the division below is still simulated.
  if (report.model.matches_remaining === 0) return null;
  const slug = report.league.slug;
  const open = (row, band) => {
    const chance = bandChance(row, band, slug);
    return chance > RACE_OPEN && chance < RACE_SETTLED;
  };
  const bands = report.league.bands;
  const band = bands.find((b) => report.table.some((row) => open(row, b)));
  if (!band) return null;
  const ranked = report.table
    .map((row) => ({ row, chance: bandChance(row, band, slug) }))
    .filter(({ chance }) => chance > RACE_SHOWN)
    .sort((a, b) => b.chance - a.chance);
  // Clubs through first: in a band of several places they show how many are
  // still to play for. Then the contenders, fewer the more are through.
  const through = ranked.filter(({ chance }) => chance >= RACE_SETTLED);
  const room = Math.max(2, 6 - through.length);
  const contenders = ranked.filter(({ chance }) => chance < RACE_SETTLED).slice(0, room);
  return { band, through, contenders };
}

/* The movers, for the table: the clubs whose rating rose and fell most over
   their last five matches, the rating trend's own window
   (computeRatingTrend), so the hero and the table's arrows agree; in a young
   season, over the matches a club has. Each is shown while its move is at
   least a point, the climber in the good tone and the faller in the bad.
   Null until the history has loaded, or when no one has moved. */
function heroMovers(report) {
  if (!state.careers?.teams) return null;
  const moves = report.table.map((row) => {
    const entries = teamMatchSeries(row.team, report).changes.slice(-TREND_MATCHES);
    if (!entries.length) return null;
    const change = entries.reduce((sum, entry) => sum + entry.value, 0);
    // From the rating as shown, so the sum adds up.
    const now = Math.round(row.rating);
    return { row, before: now - change, now, change };
  }).filter(Boolean).sort((a, b) => b.change - a.change);
  const up = moves[0];
  const down = moves[moves.length - 1];
  const item = (move, tone) => ({
    row: move.row,
    tone,
    figure: signed(move.change),
    change: move.change,
    unit: t('hero.movers.unit'),
    sub: t('hero.movers.from', { from: num(move.before), to: num(move.now) }),
  });
  const items = [];
  if (up && Math.round(up.change) > 0) items.push(item(up, 'up'));
  if (down && Math.round(down.change) < 0) items.push(item(down, 'down'));
  return items.length ? { label: t('hero.movers.title'), items } : null;
}

/* The match of the week, for the matches view, following the week on show.
   It is chosen on the week's eve and kept while the week is played, so a
   result coming in neither drops it nor swaps it for another: chosen from
   the report as it stood the evening before the week's first match
   (`weekEve`), which the rest of the week cannot change (`pickFixture`).
   Shown as a fixture until it is played, then as its result. A week played
   in full turns to its best result (`scoreResult`). Undefined while the
   eve's report loads: the hero stays as it is until it is in. */
function heroMatch(report) {
  const pick = weekMatch(report);
  if (!pick) return pick;
  return pick.result ? resultHero(report, pick.result) : fixtureHero(report, pick.fixture);
}

/* The match of the week as data, for the matches view's hero and the
   overview: `{ fixture }` before it is played, `{ result }` (`scoreResult`)
   after. `week` is the matches view's week index; null for the week the view
   opens on. Null with no matches, undefined while the week's eve loads. */
function weekMatch(report, week = state.matchesWeek) {
  const { timeline, weeks, byWeek, index } = matchesTimeline(report, week);
  if (!timeline.length) return null;
  const items = byWeek.get(weeks[index]);
  const fixtures = items.filter((item) => !item.played).map((item) => item.match);
  const results = items.filter((item) => item.played).map((item) => item.match);
  const eve = weekEve(report, items);
  if (eve === undefined) return undefined;
  if (!fixtures.length) {
    return { result: results.map((match) => scoreResult(report, match, eve)).reduce((a, b) => (b.score > a.score ? b : a)) };
  }
  const ids = new Set(items.map((item) => item.match.match_id));
  const onEve = (eve?.fixtures || []).filter((match) => ids.has(match.match_id));
  const pick = onEve.length ? pickFixture(eve, onEve) : null;
  const played = pick && results.find((match) => match.match_id === pick.match_id);
  if (played) return { result: scoreResult(report, played, eve) };
  // The live fixture, for today's odds; without an eve, or with its pick
  // moved out of the week, the live report chooses.
  return { fixture: (pick && fixtures.find((match) => match.match_id === pick.match_id)) || pickFixture(report, fixtures) };
}

/* The report as it stood the evening before a week's first match: the
   rewind's report for the last matchday before it, else the pre-season one.
   Undefined while it loads (the hero is drawn again when it is in), null
   where there is none. */
function weekEve(report, items) {
  const first = items.reduce((min, item) => (item.match.date < min ? item.match.date : min), items[0].match.date);
  return divisionOnDay(report, (report.league.matchdays || []).findLast((matchday) => matchday.date < first)?.date || report.league.preseason);
}

/* A division's report as of an earlier day of its season, fetched once and
   kept: undefined while it loads (the matches hero and the overview are drawn
   again when it is in), null where there is none. */
const weekEves = new Map(); // url -> every division's report, or null
const EVES_KEPT = 30;
function divisionOnDay(report, day) {
  if (!day) return null;
  const url = reportUrl(report.league.season, day);
  if (!weekEves.has(url)) {
    cacheSet(weekEves, url, undefined, EVES_KEPT);
    fetchedReport(url)
      .then((all) => { cacheSet(weekEves, url, applyShortNames(all), EVES_KEPT); })
      .catch(() => { cacheSet(weekEves, url, null, EVES_KEPT); })
      .then(() => {
        if (state.activeView === 'matches') {
          const rep = state.reports[state.league];
          renderRace(rep);
          if (rep && typeof renderMatches === 'function') {
            renderMatches(rep);
          } else if (rep && typeof renderMatchesSidebar === 'function') {
            renderMatchesSidebar(rep, Boolean(rep.fixtures?.length), state.matchesWeek);
          }
        }
        if (state.activeView === 'overview' && codeReady('overview')) renderOverview();
        if (state.activeView === 'match' && typeof renderMatchView === 'function') renderMatchView();
      });
  }
  const all = weekEves.get(url);
  return all === undefined ? undefined : all?.[report.league.slug] ?? null;
}

/* The current week's eve, asked for ahead, so the matches view has it when
   it opens. */
function prefetchWeekEve(report) {
  const { timeline, weeks, byWeek, current } = matchesTimeline(report);
  if (timeline.length) weekEve(report, byWeek.get(weeks[current]));
}

/* Match of the Week V2 helpers: tone-weighted stakes (with six-pointer bonus
   and non-redundant rival_watch), division-normalised Elo quality, mutual
   scoring threat, card drama, WPA shot moment, and low-xG screamers. */
const STAKE_TONE_WEIGHT = { champion: 1.0, top: 0.85, relegation: 0.70, europe: 0.70, playoff: 0.65, silver: 0.55, bronze: 0.20 };
const SIX_POINTER_BONUS = 1.15;
/* Mirrors model/excitement.py: a promotion race counts 0.8 of a top-flight one, and club quality
   reads one Elo range for both divisions. */
const LEAGUE_STAKES_WEIGHT = { obosligaen: 0.80 };
const QUALITY_FLOOR = 1320;
const LEAGUE_QUALITY_WEIGHT = { obosligaen: 0.90 };
/* Tension, mirrored from model/excitement.py: the expected swing in both clubs' band chances times
   how little season is left to put it right, 1 / sqrt(matches left) over a floor. It weighs
   TENSION_WEIGHT after the match and PRE_TENSION_WEIGHT before it, when there is no football to
   judge yet. */
const TENSION_SWING = 0.30;
const TENSION_FLOOR = 0.15;
const TENSION_WEIGHT = 0.20;
const PRE_TENSION_WEIGHT = 0.50;
const DEAD_MATCH_CUT = 0.40;
const IMPACT_SWING = 0.25;
const IMPACT_WEIGHT = 0.09;
const DERBY_WEIGHT = 0.05;
/* From GOAL_FEST_FROM goals up a match earns closeness by its goals, in full at GOAL_FEST_FULL. */
const GOAL_FEST_FROM = 6;
const GOAL_FEST_FULL = 9;
/* The crowd part (model/excitement.py, from NIFS attendance) comes with the result (`crowd`); a
   match without one takes the typical crowd. */
const CROWD_WEIGHT = 0.03;
const QUALITY_WEIGHT = 0.03;
const PITCH_SCALE = 0.72 / 0.69;
const MATCH_PARTS = IMPACT_WEIGHT + QUALITY_WEIGHT + DERBY_WEIGHT + 0.72;
const MISSING_CROWD_BASELINE = 0.37;
const MISSING_CARDS_BASELINE = 0.20;
const MISSING_MOMENT_BASELINE = 0.15;
const MISSING_COMEBACK_BASELINE = 0.08;
const MISSING_SCREAMER_BASELINE = 0.05;

function missingMomentumBaseline(homeGoals, awayGoals) {
  const tot = homeGoals + awayGoals;
  if (tot === 0) return 0.45;
  const margin = Math.abs(homeGoals - awayGoals);
  if (margin <= 1) return 0.55;
  if (margin === 2) return 0.36;
  return 0.20;
}

/* FotMob-style 1.0-10.0 calibration (experiments/improvements/excitement_scale.py, refit 2026-12-24 on
   all 5,759 scored matches). The top is set by a fictional match, the best that could realistically be
   played (post 0.911, pre 0.958), never by the best one so far (0.726 and 0.889, both 9.9): t10 is 85 %
   (pre 95 %) of the way there from the median. The median maps to 6.0 (pre: its 41st percentile), the
   lowest match to 2.4, and `a`, the curve above the median, keeps the number of matches at 9+ (135 post,
   159 pre). `b`, the curve below it, leaves the median as steep as `a` does, so the scale has no kink. */
const EXCITEMENT_CALIBRATION = {
  post: { med: 0.246, floor: 0.079, t10: 0.811, a: 3.9, b: 0.53 },
  pre: { med: 0.269, floor: 0.099, t10: 0.924, a: 5.6, b: 1.03 },
};

function excitementRating(raw, kind = 'post') {
  if (raw == null || Number.isNaN(raw)) return null;
  const { med, floor, t10, a, b } = EXCITEMENT_CALIBRATION[kind] || EXCITEMENT_CALIBRATION.post;
  let val;
  if (raw >= med) {
    const u = (raw - med) / (t10 - med);
    val = 6.0 + 3.95 * (1 - Math.exp(-a * u)) / (1 - Math.exp(-a));
  } else {
    const u = (med - raw) / (med - floor);
    val = 6.0 - 3.60 * (1 - Math.exp(-b * u)) / (1 - Math.exp(-b));
  }
  return Math.max(1.0, Math.min(10.0, Math.round(val * 10) / 10));
}

function excitementTier(rating) {
  if (rating == null || Number.isNaN(rating)) return 'none';
  if (rating >= 9.0) return 'elite';
  if (rating >= 8.0) return 'great';
  if (rating >= 7.0) return 'good';
  if (rating >= 5.5) return 'average';
  return 'low';
}

/* One season's match ratings, a slice of the file below in its shape: `n` and `ranks` say how many matches
   there are in all and where each row stands among them (a whole file's rows are in that order). */
const excitingSeasons = new Map();
function loadExcitingSeason(season) {
  if (!excitingSeasons.has(season)) {
    excitingSeasons.set(season, null);
    return fetch(`/data/exciting-${season}.json`)
      .then((response) => (response.ok ? response.json() : null))
      .catch(() => null)
      .then((data) => { excitingSeasons.set(season, data); return data; });
  }
  return Promise.resolve(excitingSeasons.get(season));
}
const excitingOf = (report) => state.excitingMatches || excitingSeasons.get(Number(report?.league?.season)) || null;
/* Whether the ratings a report's results show have yet to be asked for. */
const excitingMissing = (report) => !state.excitingMatches && !excitingSeasons.has(Number(report?.league?.season));

let excitingMatchesReq = null;
function loadExcitingMatches() {
  if (typeof state !== 'undefined' && state.excitingMatches?.matches) {
    return Promise.resolve(state.excitingMatches);
  }
  if (!excitingMatchesReq) {
    excitingMatchesReq = fetch('/data/exciting-matches.json')
      .then((response) => {
        if (!response.ok) throw new Error(`/data/exciting-matches.json ${response.status}`);
        return response.json();
      })
      .then((data) => {
        if (typeof state !== 'undefined') state.excitingMatches = data;
        return data;
      })
      .catch((error) => {
        console.warn('[Exciting] exciting-matches.json unavailable', error);
        excitingMatchesReq = null;
        return { leagues: [], teams: {}, matches: [] };
      });
  }
  return excitingMatchesReq;
}

/* Matches left before a fixture, itself included, for whichever of its clubs has fewest; null when
   the report does not list it. */
function matchesLeft(report, fixture) {
  const fixtures = report?.fixtures || [];
  if (!fixture || !fixtures.some((f) => String(f.match_id) === String(fixture.match_id))) return null;
  const date = fixture.date || '';
  const left = (id) => fixtures.filter((f) => (String(f.home_id) === String(id) || String(f.away_id) === String(id))
    && (!f.date || f.date >= date)).length;
  return Math.min(left(fixture.home_id), left(fixture.away_id));
}

/* How late it is with `left` matches to go: 0.30 in the first round, 1 in the last. */
const seasonFactor = (left) => TENSION_FLOOR + (1 - TENSION_FLOOR) / Math.sqrt(Math.max(1, left));

function tensionScore(swing, left) {
  return left ? clamp01(swing / TENSION_SWING) * seasonFactor(left) : 0;
}

/* How decisive a match is on its eve: per club, the expected band-chance
   movement E[|P_after - P_0|] weighted by band tone (scaling stakes down
   naturally for lopsided mismatches), combined as max + 0.5 * second with a
   1.15x six-pointer bonus when both clubs contend for the same band, plus
   non-redundant rival_watch; `tension` is that movement by the matches left.
   When `outcome` is passed, also computes the realized band-chance impact
   |P_actual - P_0|. */
function matchStakes(eve, matchId, { outcome = null, homeId = null, fixture = null } = {}) {
  const entries = eve ? stakesForFixture([...(eve.next_stakes || []), ...(eve.high_stakes || [])], matchId) : [];
  // Each club's weightiest race and its medal race: scored here, while `entries` tell the story.
  const races = stakesForFixture([...(eve?.race_stakes || []), ...(eve?.medal_stakes || [])], matchId);
  const fix = fixture || (eve?.fixtures || []).find((f) => String(f.match_id) === String(matchId)) || null;
  const hasOdds = fix && fix.home_win != null && fix.draw != null && fix.away_win != null;
  const perClub = new Map();
  const bandsByClub = new Map();
  const realizedPerClub = new Map();
  const coveredBands = new Set();
  for (const entry of [...entries, ...races]) {
    const tw = STAKE_TONE_WEIGHT[entry.band_tone] ?? 0.70;
    const tid = String(entry.team_id);
    const relegation = entry.band_tone === 'relegation';
    const base = entry.p_baseline;
    const pAfterWin = relegation ? entry.p_unfavourable : entry.p_favourable;
    const pAfterLoss = relegation ? entry.p_favourable : entry.p_unfavourable;
    const pAfterDraw = entry.p_draw != null ? entry.p_draw : base;
    let expDelta;
    if (hasOdds) {
      const isHome = String(fix.home_id) === tid;
      const pWin = isHome ? fix.home_win : fix.away_win;
      const pLoss = isHome ? fix.away_win : fix.home_win;
      expDelta = (pWin * Math.abs(pAfterWin - base) + fix.draw * Math.abs(pAfterDraw - base) + pLoss * Math.abs(pAfterLoss - base)) * tw;
    } else {
      expDelta = 0.40 * entry.swing * tw;
    }
    coveredBands.add(entry.band_label);
    if (expDelta > (perClub.get(tid) || 0)) perClub.set(tid, expDelta);
    if (!bandsByClub.has(tid)) bandsByClub.set(tid, new Set());
    bandsByClub.get(tid).add(entry.band_label);
    if (outcome != null) {
      const won = outcome === 'draw' ? null : (outcome === 'home_win') === (tid === String(homeId));
      const after = won == null ? pAfterDraw : (won ? pAfterWin : pAfterLoss);
      if (after != null) {
        realizedPerClub.set(tid, Math.max(realizedPerClub.get(tid) || 0, Math.abs(after - base) * tw));
      }
    }
  }
  const rwEntries = eve
    ? stakesForFixture(eve.rival_watch || [], matchId).filter((e) => !coveredBands.has(e.band_label))
    : [];
  const rwPre = new Map();
  const rwReal = new Map();
  const outKey = outcome === 'home_win' ? 'p_home_win' : outcome === 'away_win' ? 'p_away_win' : outcome === 'draw' ? 'p_draw' : null;
  for (const entry of rwEntries) {
    const tw = STAKE_TONE_WEIGHT[entry.band_tone] ?? 0.70;
    const tid = String(entry.team_id);
    const base = entry.p_baseline;
    const rwExp = hasOdds
      ? (fix.home_win * Math.abs((entry.p_home_win ?? base) - base)
        + fix.draw * Math.abs((entry.p_draw ?? base) - base)
        + fix.away_win * Math.abs((entry.p_away_win ?? base) - base)) * tw
      : 0.40 * entry.swing * tw;
    rwPre.set(tid, Math.max(rwPre.get(tid) || 0, rwExp));
    if (outKey && entry[outKey] != null) {
      rwReal.set(tid, Math.max(rwReal.get(tid) || 0, Math.abs(entry[outKey] - base) * tw));
    }
  }
  const directVals = [...perClub.values()].sort((a, b) => b - a);
  let total = (directVals[0] || 0) + 0.5 * (directVals[1] || 0);
  // A six-pointer when both race for one band, even if it is not either's biggest.
  const [bandsA, bandsB] = [...bandsByClub.values()];
  if (bandsB && [...bandsA].some((label) => bandsB.has(label))) total *= SIX_POINTER_BONUS;
  const rwPreSum = [...rwPre.values()].reduce((a, b) => a + b, 0);
  total += Math.min(0.08, 0.5 * rwPreSum);

  const realVals = [...realizedPerClub.values()].sort((a, b) => b - a);
  const rwRealSum = [...rwReal.values()].reduce((a, b) => a + b, 0);
  const realTotal = (realVals[0] || 0) + 0.5 * (realVals[1] || 0) + Math.min(0.08, 0.5 * rwRealSum);
  const leagueW = LEAGUE_STAKES_WEIGHT[eve?.league?.slug] ?? 1;
  // The report's own figure for the match, over every race (pipeline._add_swings); a report built
  // before it had one is read from its entries, which know little beyond each club's next match.
  const swing = fix?.swing ?? total;
  return {
    swing,
    realized: leagueW * Math.min(1, realTotal / IMPACT_SWING),
    tension: leagueW * tensionScore(swing, matchesLeft(eve, fix)),
    entries,
  };
}

/* The two clubs' mean rating, from QUALITY_FLOOR (0) to the mean of the league's two best on the
   report's day (1), as club_quality in model/excitement.py. */
function clubQuality(report, homeRating, awayRating) {
  const best = (report?.table || []).map((row) => row.rating).filter((r) => r != null).sort((a, b) => b - a);
  if (homeRating == null || awayRating == null || best.length < 2) return 0.5;
  const top = (best[0] + best[1]) / 2;
  return (LEAGUE_QUALITY_WEIGHT[report.league?.slug] ?? 1)
    * clamp01(((homeRating + awayRating) / 2 - QUALITY_FLOOR) / Math.max(1, top - QUALITY_FLOOR));
}

/* Expected [homeGoals, awayGoals] from the scoreline grid, including surface, stakes and confirmed lineups. */
function fixtureExpectedGoals(report, fixture) {
  const extra = (fixture.surface_elo ?? surfaceEdge(report.model, fixture.home_id, fixture.away_id)) + (fixture.stakes_elo || 0) + (fixture.lineup_elo || 0);
  const odds = matchOdds(report.model, fixture.home_rating + extra, fixture.away_rating);
  let homeGoals = 0;
  let awayGoals = 0;
  scoreGrid(report.model, fixture.home_id, fixture.away_id, odds.gap / 400).forEach((row, i) => row.forEach((p, j) => {
    homeGoals += i * p;
    awayGoals += j * p;
  }));
  return [homeGoals, awayGoals];
}

function fixtureGoals(report, fixture) {
  const [h, a] = fixtureExpectedGoals(report, fixture);
  return h + a;
}

/* Mutual scoring threat: geometric mean sqrt(egH * egA) rewards both sides
   threatening to score rather than one-sided leaky-defence blowouts. */
function fixtureThreat(report, fixture) {
  const [h, a] = fixtureExpectedGoals(report, fixture);
  return clamp01((Math.sqrt(Math.max(0, h * a)) - 0.9) / 1.0);
}

const clamp01 = (x) => Math.max(0, Math.min(1, x));

function cardDramaScore(cards) {
  if (!Array.isArray(cards) || cards.length < 4) return 0;
  const [hy, ay, hr, ar] = cards;
  return clamp01((hy + ay + 3 * (hr + ar) - 2) / 6);
}

function momentScore(shotSwing) {
  return clamp01((shotSwing - 0.45) / 1.2);
}

/* Mirrors model/excitement.py: goals under SCREAMER_XG (0.05) count, rising to full credit at 0.015. */
function screamerScore(lowXgGoals) {
  if (!Array.isArray(lowXgGoals) || !lowXgGoals.length) return 0;
  return Math.min(1, lowXgGoals.reduce((sum, xg) => sum + clamp01((0.05 - xg) / 0.035), 0));
}

/* Of a week's fixtures, the most worth watching (V3): tension is half of it; the other half is
   closeness (36%), mutual scoring threat (24%), Elo quality (24%), and derby rivalry (16%).
   That half counts for up to DEAD_MATCH_CUT less the later it is and the less is on the match: a
   dead one in the last round is a duller prospect than the same two clubs in spring. How late is
   the match's own place in the season, or the report's day in a report without `swing`, where a
   match far ahead has no known stakes. */
function scoreFixtures(report, fixtures) {
  const nClubs = report?.table?.length || 16;
  const remaining = report?.model?.matches_remaining ?? (report?.fixtures?.length || 0);
  const today = (2 * remaining) / nClubs;
  return fixtures.map((fixture) => {
    const { swing, tension } = matchStakes(report, fixture.match_id, { fixture });
    const even = 1 - Math.abs(fixture.home_win - fixture.away_win);
    const threat = fixture.home_rating != null ? fixtureThreat(report, fixture) : 0;
    const quality = clubQuality(report, fixture.home_rating, fixture.away_rating);
    const derby = typeof rivalry === 'function' ? rivalry(fixture.home_id, fixture.away_id) : 0;
    const football = 0.36 * even + 0.24 * threat + 0.24 * quality + 0.16 * derby;
    const late = seasonFactor(fixture.swing != null ? (matchesLeft(report, fixture) ?? today) : today);
    const alive = 1 - DEAD_MATCH_CUT * late * (1 - clamp01(swing / TENSION_SWING));
    return { fixture, score: PRE_TENSION_WEIGHT * tension + (1 - PRE_TENSION_WEIGHT) * football * alive };
  });
}

function pickFixture(report, fixtures) {
  return scoreFixtures(report, fixtures).reduce((a, b) => (b.score > a.score ? b : a)).fixture;
}

function heroWhen(match) {
  return `${t('hero.match.title')} · ${formatDate(match.date)}${match.time ? ` ${match.time}` : ''}`;
}

/* A fixture as the hero shows it: the three chances, and what its biggest
   stake (from the live report) does for a club. */
function fixtureHero(report, fixture) {
  const bare = (chance) => pct(chance).replace(percentSign(), '');
  const stakes = [...(report.next_stakes || []), ...(report.high_stakes || [])];
  const stake = stakesForFixture(stakes, fixture.match_id).sort((a, b) => b.swing - a.swing)[0];
  let note = '';
  if (stake) {
    const band = { label: stake.band_label, first: stake.band_first, last: stake.band_last, tone: stake.band_tone };
    const relegation = stake.band_tone === 'relegation';
    note = t('hero.match.stake', {
      team: stake.team,
      band: shortBandLabel(band, report),
      win: pct(relegation ? stake.p_unfavourable : stake.p_favourable),
      loss: pct(relegation ? stake.p_favourable : stake.p_unfavourable),
    });
  }
  return {
    label: heroWhen(fixture),
    items: [
      { row: { team_id: fixture.home_id, team: fixture.home }, figure: bare(fixture.home_win), unit: '%' },
      { name: t('hero.match.draw'), figure: bare(fixture.draw), unit: '%', draw: true },
      { row: { team_id: fixture.away_id, team: fixture.away }, figure: bare(fixture.away_win), unit: '%' },
    ],
    note,
  };
}

/* How good a result was to watch (V3): uses the eve's exact pre-match odds and
   model (eliminating lookahead), draw-neutral upset shock + damped thrashing +
   7+ goal freak tail, pre + realized stakes (including non-redundant
   rival_watch), closeness, mutual/total goal drama, 50/50 total + mutual xG
   chances, Elo quality, derby rivalry, card drama, WPA shot moment, comeback,
   low-xG screamers, and live-weighted momentum/volatility drama. */
function scoreResult(report, match, eve) {
  const model = eve?.model || report.model;
  const eveFixture = (eve?.fixtures || []).find((f) => String(f.match_id) === String(match.match_id));
  let hr = null;
  let ar = null;
  let odds = null;
  let gap = null;
  if (eveFixture) {
    hr = eveFixture.home_rating;
    ar = eveFixture.away_rating;
    odds = { home_win: eveFixture.home_win, draw: eveFixture.draw, away_win: eveFixture.away_win };
    const extra = (eveFixture.surface_elo ?? surfaceEdge(model, match.home_id, match.away_id)) + (eveFixture.stakes_elo || 0) + (eveFixture.lineup_elo || 0);
    gap = matchOdds(model, hr + extra, ar).gap;
  } else {
    const careers = typeof state !== 'undefined' ? state.careers : null;
    const changes = typeof buildRatingChanges === 'function' ? buildRatingChanges(careers) : new Map();
    const ratingBefore = (id, date) => {
      const entry = changes.get(`${id}|${date}`);
      return entry ? entry.rating - entry.change : null;
    };
    hr = ratingBefore(match.home_id, match.date);
    ar = ratingBefore(match.away_id, match.date);
    if (hr != null && ar != null) {
      const bo = blendOdds(model, matchOdds(model, hr + surfaceEdge(model, match.home_id, match.away_id), ar), match.home_id, match.away_id);
      odds = bo;
      gap = bo.gap;
    }
  }
  // An awarded match is scored as it was played; a walkover (`played_score` null) was not.
  const walkover = match.played_score === null;
  const [homeGoals, awayGoals] = match.played_score || [match.home_goals, match.away_goals];
  const outcome = homeGoals > awayGoals ? 'home_win' : homeGoals < awayGoals ? 'away_win' : 'draw';
  const diff = homeGoals - awayGoals;
  const margin = Math.abs(diff);
  const totGoals = homeGoals + awayGoals;
  const goalsTight = clamp01(1 - margin / 3);
  // A part this match lacks: its expected value from the parts it has (the
  // report's `fill`, excitement.missing_fill), else the fixed baseline.
  const fill = match.fill || {};
  const xgTight = match.xg ? clamp01(1 - Math.abs(match.xg[0] - match.xg[1]) / 1.5) : (fill.xg_tight ?? goalsTight);
  const tight = Math.max(((goalsTight + xgTight) / 2) * (totGoals === 0 ? 0.45 : 1),
    clamp01((totGoals - GOAL_FEST_FROM) / (GOAL_FEST_FULL - GOAL_FEST_FROM)));

  let tail = null;
  let goalTail = null;
  if (odds && gap != null) {
    tail = 0;
    goalTail = 0;
    const capGoals = Math.min(totGoals, 16);
    scoreGrid(model, match.home_id, match.away_id, gap / 400).forEach((row, i) => row.forEach((p, j) => {
      const d = i - j;
      if (diff > 0 ? d >= diff : diff < 0 ? d <= diff : d === 0) tail += p;
      if (i + j >= capGoals) goalTail += p;
    }));
  }

  let upset = 0;
  let winP = 0.5;
  if (odds) {
    const favWin = Math.max(odds.home_win, odds.away_win);
    if (outcome === 'draw') {
      upset = clamp01((favWin - 0.5) / 0.35);
    } else {
      winP = odds[outcome];
      if (winP < favWin) upset = clamp01((0.4 - winP) / 0.3);
    }
  }
  const thrashing = margin >= 2 && tail != null ? clamp01(-Math.log10(Math.max(tail, 1e-6)) / 2.5) * (1 - 0.6 * winP) : 0;
  const freak = totGoals >= 7 && goalTail != null ? clamp01(-Math.log10(Math.max(goalTail, 1e-6)) / 3.0) : 0;
  const shock = Math.max(upset, thrashing, freak);

  const { realized, tension, entries } = matchStakes(eve, match.match_id, {
    outcome,
    homeId: match.home_id,
    fixture: eveFixture || (odds ? { home_id: match.home_id, ...odds } : null),
  });
  const quality = clubQuality(eve || report, hr, ar);
  const derby = typeof rivalry === 'function' ? rivalry(match.home_id, match.away_id) : 0;
  let chances = fill.chances ?? 0;
  if (match.xg) {
    const totXg = clamp01((match.xg[0] + match.xg[1] - 2) / 3);
    const mutXg = clamp01((Math.sqrt(Math.max(0, match.xg[0] * match.xg[1])) - 0.90) / 1.25);
    chances = 0.5 * totXg + 0.5 * mutXg;
  }
  const drama = 0.5 * (Math.min(totGoals, 6) / 6) + 0.5 * (Math.min(homeGoals, awayGoals, 3) / 3);

  const cVal = Array.isArray(match.cards) ? cardDramaScore(match.cards) : (fill.cards ?? MISSING_CARDS_BASELINE);
  const mVal = match.shot_swing != null ? momentScore(match.shot_swing)
    : (fill.moment ?? (totGoals === 0 ? 0.05 : MISSING_MOMENT_BASELINE));
  const sVal = match.shot_swing != null ? screamerScore(match.low_xg_goals || [])
    : (fill.screamer ?? (totGoals === 0 ? 0.0 : MISSING_SCREAMER_BASELINE));
  const cbDefault = fill.comeback ?? (Math.min(homeGoals, awayGoals) === 0 ? 0.0 : MISSING_COMEBACK_BASELINE);
  const cbVal = match.comeback != null ? clamp01(match.comeback) : cbDefault;
  const momVal = match.momentum_drama != null
    ? clamp01(match.momentum_drama)
    : (fill.momentum ?? missingMomentumBaseline(homeGoals, awayGoals));
  // Mirrors model/excitement.py: quality and the crowd set the divisions apart, so they weigh less
  // and the on-pitch parts carry quality's former share.
  const offPitch = IMPACT_WEIGHT * realized + QUALITY_WEIGHT * quality + DERBY_WEIGHT * derby;
  const onPitch = 0.10 * tight + 0.10 * drama + 0.05 * chances + 0.11 * shock
    + 0.05 * cVal + 0.08 * mVal + 0.10 * cbVal + 0.02 * sVal + 0.08 * momVal;
  const matchVal = (1 - CROWD_WEIGHT) * ((offPitch + PITCH_SCALE * onPitch) / MATCH_PARTS) + CROWD_WEIGHT * (match.crowd ?? MISSING_CROWD_BASELINE);
  const score = walkover ? null : (1 - TENSION_WEIGHT) * matchVal + TENSION_WEIGHT * tension;

  // What the result did to a club's band, as the eve's report conditioned
  // it: the stake that moved furthest.
  let shift = null;
  for (const entry of entries) {
    const won = outcome === 'draw' ? null : (outcome === 'home_win') === (String(entry.team_id) === String(match.home_id));
    const relegation = entry.band_tone === 'relegation';
    const is = won == null ? entry.p_draw : (won !== relegation) ? entry.p_favourable : entry.p_unfavourable;
    if (is == null) continue;
    const move = Math.abs(is - entry.p_baseline);
    if (!shift || move > shift.move) {
      const band = { label: entry.band_label, first: entry.band_first, last: entry.band_last, tone: entry.band_tone };
      shift = { move, band, was: entry.p_baseline, is, team: entry.team };
    }
  }
  return { match, odds, shift, tail: margin >= 2 ? tail : null, score };
}

/* A result as the hero shows it: the score, each side's chance before it,
   and a shock or a band it moved. */
function resultHero(report, { match, odds, shift, tail }) {
  const notes = [];
  if (tail != null && tail < 0.02) notes.push(t('hero.match.shock', { p: pct(tail) }));
  if (shift && shift.move >= 0.02) {
    notes.push(t('hero.match.shift', { team: shift.team, band: shortBandLabel(shift.band, report), from: pct(shift.was), to: pct(shift.is) }));
  }
  const before = (chance) => (odds ? t('hero.match.before', { p: pct(chance) }) : '');
  return {
    label: heroWhen(match),
    items: [
      { row: { team_id: match.home_id, team: match.home }, figure: String(match.home_goals), unit: '', sub: before(odds?.home_win) },
      { name: '', figure: '–', unit: '', draw: true, separator: true },
      { row: { team_id: match.away_id, team: match.away }, figure: String(match.away_goals), unit: '', sub: before(odds?.away_win) },
    ],
    note: notes.join(' · '),
  };
}

/* The race, as the hero draws it: its band, or the champion once every band
   is settled. */
function heroRaceModel(report) {
  const race = heroRace(report);
  const bare = (chance) => pct(chance).replace(percentSign(), '');
  if (race) {
    return {
      label: race.band.tone === 'champion' ? t('hero.race.title') : bandName(race.band),
      items: [
        ...race.through.map(({ row, chance }) => ({ row, figure: bare(chance), unit: '%', through: true })),
        ...race.contenders.map(({ row, chance }) => ({ row, figure: bare(chance), unit: '%' })),
      ],
    };
  }
  // Every band settled: the champion, on points once the season is over.
  const champion = report.table.reduce((best, row) =>
    row.position_probabilities[0] > best.position_probabilities[0] ? row : best);
  const done = report.model.matches_remaining === 0;
  return {
    label: t('band.Champions'),
    items: [{
      row: champion,
      figure: done ? num(champion.points) : bare(champion.position_probabilities[0]),
      unit: done ? t('hero.race.points') : '%',
    }],
  };
}

/* The hero follows the view: the table shows the month's movers, the
   matches the match of the week, the rest the race. Each falls back to the
   race when it has nothing to show. */
/* The figures of a hero, side by side: each club's figure large, its crest and
   name under it. The page's hero and the overview's blocks draw them alike. */
function raceList(hero) {
  const list = el('ol', 'race__clubs');
  for (const item of hero.items) {
    const li = el('li', ['race__club', item.through && 'is-through', item.draw && 'is-draw', item.separator && 'is-separator', item.tone && `is-${item.tone}`].filter(Boolean).join(' '));
    const value = el('b', 'race__value', item.figure);
    value.appendChild(el('small', '', item.unit));
    if (item.through) value.appendChild(el('span', 'visually-hidden', ` (${t('hero.race.through')})`));
    const name = item.row ? el('button', 'race__name race__name--btn') : el('span', 'race__name');
    if (item.row) {
      name.type = 'button';
      name.addEventListener('click', () => openTeamView(item.row.team_id, item.row.team));
    }
    const crest = item.row && teamLogo(item.row.team_id, item.row.team, true);
    if (crest) name.appendChild(crest);
    name.appendChild(document.createTextNode(item.row ? item.row.team : item.name));
    li.append(name, value);
    if (item.sub) li.appendChild(el('span', 'race__sub', item.sub));
    list.appendChild(li);
  }
  return list;
}

function renderRace(report) {
  prefetchWeekEve(report);
  const box = $('#hero-race');
  if (state.activeView === 'matches') {
    box.replaceChildren();
    box.onclick = null;
    box.className = 'race';
    return;
  }
  const match = null;
  const movers = state.activeView === 'table' ? heroMovers(report) : null;
  if (state.activeView === 'table') {
    // Three scannable interactive summary cards above the table: Leader (with
    // points, lead, and matches left) + Climber and Faller (last 5 Elo moves).
    box.className = 'race race--summary';
    box.onclick = null;
    const table = [...report.table].sort((a, b) => a.position - b.position);
    const [first, second] = table;
    const left = report.model?.matches_remaining ?? 0;
    const cards = [];

    const makeCard = ({ cls, eyebrow, dot = false, meta = '', row, sub = '', valueEl }) => {
      const card = el('button', `summary-card ${cls}`.trim());
      card.type = 'button';
      card.addEventListener('click', () => openTeamView(row.team_id, row.team));

      const head = el('div', 'summary-card__head');
      const eye = el('span', 'summary-card__eyebrow');
      if (dot) {
        const d = el('span', 'summary-card__dot');
        d.setAttribute('aria-hidden', 'true');
        eye.appendChild(d);
      }
      eye.appendChild(document.createTextNode(eyebrow));
      head.appendChild(eye);
      if (meta) head.appendChild(el('span', 'summary-card__meta', meta));

      const body = el('div', 'summary-card__body');
      const club = el('div', 'summary-card__club');
      const crest = teamLogo(row.team_id, row.team);
      if (crest) club.appendChild(crest);
      const info = el('div', 'summary-card__info');
      info.appendChild(el('span', 'summary-card__name', row.team));
      if (sub) info.appendChild(el('span', 'summary-card__sub', sub));
      club.appendChild(info);
      body.append(club, valueEl);

      card.append(head, body);
      return card;
    };

    if (first) {
      const preseason = table.every((r) => r.played === 0);
      if (preseason) {
        const fav = [...table].sort((a, b) => (b.position_probabilities?.[0] ?? 0) - (a.position_probabilities?.[0] ?? 0) || b.rating - a.rating)[0];
        const titleChance = fav.position_probabilities?.[0] ?? 0;
        const own = Math.max(0, (table.length - 1) * 2);
        const subParts = [];
        if (fav.rating != null) subParts.push(`${t('table.col.ratingShort')} ${num(Math.round(fav.rating))}`);
        if (fav.expected_points != null) subParts.push(`${num(fav.expected_points, 0)} ${t('th.expected_pointsShort')}`);
        const val = el('div', 'summary-card__value');
        val.append(el('b', 'summary-card__num', pct(titleChance, 1)));
        cards.push(makeCard({
          cls: 'summary-card--leader',
          eyebrow: t('hero.summary.favourite'),
          dot: true,
          meta: own > 0 ? t('share.matchesLeft', { n: own }) : '',
          row: fav,
          sub: subParts.join(' · '),
          valueEl: val,
        }));
      } else {
        // The leader's own matches left, not the league's.
        const own = Math.max(0, (table.length - 1) * 2 - first.played);
        let sub = '';
        if (first.played > 0 && second) {
          const gap = first.points - second.points;
          sub = gap > 0
            ? t('hero.summary.aheadOf', { n: gap, team: second.team })
            : t('hero.summary.levelWith', { team: second.team });
        } else if (first.rating != null) {
          sub = `${t('table.col.ratingShort')} ${num(Math.round(first.rating))}`;
        }
        const val = el('div', 'summary-card__value');
        val.append(
          el('b', 'summary-card__num', num(first.points)),
          el('span', 'summary-card__unit', t('th.points')),
        );
        cards.push(makeCard({
          cls: 'summary-card--leader',
          eyebrow: t(left ? 'hero.summary.leader' : 'hero.summary.champion'),
          dot: true,
          meta: left > 0 && own > 0 ? t(own === 1 ? 'share.matchLeft' : 'share.matchesLeft', { n: own }) : '',
          row: first,
          sub,
          valueEl: val,
        }));
      }
    }

    for (const m of movers?.items || []) {
      const { direction } = trendDegree(m.change, TREND_CUTS);
      const val = el('div', `summary-card__value summary-card__value--${m.tone}`);
      val.setAttribute('aria-label', signed(m.change));
      const arrow = el('span', 'summary-card__arrow');
      arrow.innerHTML = trendArrowSVG(direction);
      arrow.setAttribute('aria-hidden', 'true');
      val.append(arrow, el('b', 'summary-card__num', num(Math.abs(Math.round(m.change)))));
      cards.push(makeCard({
        cls: `summary-card--mover is-${m.tone}`,
        eyebrow: t(m.tone === 'up' ? 'overview.climber' : 'overview.faller'),
        meta: t('hero.summary.lastFive'),
        row: m.row,
        sub: m.sub,
        valueEl: val,
      }));
    }

    box.dataset.count = String(cards.length);
    box.replaceChildren(...cards);
    return;
  }
  box.className = 'race';
  // On Matches the hero is the match of the week: the whole card opens it.
  const pick = match && typeof openMatchView === 'function' ? weekMatch(report) : null;
  const pickId = pick?.result?.match?.match_id || pick?.fixture?.match_id || null;
  box.classList.toggle('is-match-link', Boolean(pickId));
  if (pickId) box.dataset.matchOpen = String(pickId);
  else delete box.dataset.matchOpen;
  box.onclick = pickId ? (event) => { if (!event.target.closest('button, a')) openMatchView(pickId, box); } : null;
  const hero = match || heroRaceModel(report);
  const list = raceList(hero);
  box.dataset.count = String(hero.items.length);
  box.replaceChildren(el('div', 'race__label label', hero.label), list);
  if (hero.note) box.appendChild(el('p', 'race__note', hero.note));
}

function holdRace(report) {
  const race = $('#hero-race');
  if (!race.offsetHeight) return;
  const hold = `${state.league}|${report.league.season}|${state.activeView}|${currentLang}|${window.innerWidth}`;
  if (race.dataset.hold !== hold) {
    race.dataset.hold = hold;
    race.style.minHeight = '';
  }
  race.style.minHeight = `${race.offsetHeight}px`;
}

function renderHero(report) {
  const model = report.model;

  // The page's heading names the division and season; the two pickers that
  // change them sit in the masthead.
  $('#hero-title').textContent = `${report.league.name} ${report.league.season}`;
  const title = $('#league-picker');
  title.replaceChildren();
  // Each half of the heading is a button that opens a picker. The visible
  // text stays the accessible name -- an aria-label here would replace it, and
  // the page heading would read "Change division Change season" -- and a
  // hidden hint says what pressing it does.
  const titlePart = (text, role, menuId, hintKey) => {
    const part = el('span', 'hero-title-part', text);
    part.dataset.role = role;
    part.setAttribute('tabindex', '0');
    part.setAttribute('role', 'button');
    part.setAttribute('aria-expanded', 'false');
    part.setAttribute('aria-controls', menuId);
    part.appendChild(el('span', 'visually-hidden', `, ${t(hintKey)}`));
    return part;
  };
  const divSpan = titlePart(report.league.name, 'division', 'hero-league-menu', 'hero.changeDivision');
  const space = document.createTextNode(' ');
  const seasonSpan = titlePart(String(report.league.season), 'season', 'hero-season-menu', 'hero.changeSeason');
  title.appendChild(divSpan);
  title.appendChild(space);
  title.appendChild(seasonSpan);

  // The pickers live on freshly built title parts, so their listeners are
  // bound here, not once at boot: a rebuilt heading would be silent.
  const leagueMenu = $('#hero-league-menu');
  divSpan.addEventListener('click', (event) => {
    event.stopPropagation();
    const open = !leagueMenu.hidden;
    closeAllMenus();
    if (open) return;
    for (const btn of leagueMenu.querySelectorAll('[data-league]')) {
      btn.setAttribute('aria-pressed', String(btn.dataset.league === state.league));
    }
    leagueMenu.hidden = false;
    divSpan.setAttribute('aria-expanded', 'true');
    const rect = divSpan.getBoundingClientRect();
    leagueMenu.style.position = 'fixed';
    leagueMenu.style.top = `${rect.bottom + 6}px`;
    leagueMenu.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - Math.max(rect.width, 150) - 8))}px`;
    leagueMenu.style.minWidth = `${rect.width}px`;
    leagueMenu.style.width = '';
    menuFocusCleanup = trapFocus(leagueMenu);
  });
  divSpan.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); divSpan.click(); }
  });

  const seasonMenu = $('#hero-season-menu');
  seasonSpan.addEventListener('click', (event) => {
    event.stopPropagation();
    const open = !seasonMenu.hidden;
    closeAllMenus();
    if (open) return;
    const seasons = report.league.seasons || [report.league.season];
    seasonMenu.replaceChildren();
    for (const s of [...seasons].reverse()) {
      const btn = el('button', 'popover-menu__btn', String(s));
      btn.type = 'button';
      btn.dataset.role = 'season-option';
      btn.setAttribute('aria-pressed', String(s === report.league.season));
      if (s === report.league.season) btn.setAttribute('aria-current', 'true');
      btn.addEventListener('click', () => {
        closeAllMenus();
        if (s !== state.season) loadSeason(s);
      });
      seasonMenu.appendChild(btn);
    }
    seasonMenu.hidden = false;
    seasonSpan.setAttribute('aria-expanded', 'true');
    const rect = seasonSpan.getBoundingClientRect();
    seasonMenu.style.position = 'fixed';
    seasonMenu.style.top = `${rect.bottom + 6}px`;
    seasonMenu.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - Math.max(rect.width, 110) - 8))}px`;
    seasonMenu.style.minWidth = `${rect.width}px`;
    seasonMenu.style.width = '';
    seasonMenu.style.maxHeight = `${Math.round(Math.min(window.innerHeight * 0.55, Math.max(140, window.innerHeight - rect.bottom - 16)))}px`;
    menuFocusCleanup = trapFocus(seasonMenu);
  });
  seasonSpan.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); seasonSpan.click(); }
  });

  // Mark current league in division menu
  for (const btn of leagueMenu.querySelectorAll('[data-league]')) {
    btn.setAttribute('aria-pressed', String(btn.dataset.league === state.league));
  }

  $('#model-badge').textContent = versionTag(model.version);

  renderRace(report);

  // Scrubbing the rewind slider redraws the race for every date. More clubs
  // may take more room, but fewer never give it back, so the slider below
  // does not bob up and down under the thumb. The hold starts over with the
  // league, season, view, language or width. Measuring lays the page out, so a page that is not rewound does it with the frame's own layout.
  if (state.asof) holdRace(report);
  else requestAnimationFrame(() => holdRace(report));

}

function modelSpecGroup(title, rows) {
  const group = el('section', 'model-spec__group');
  group.appendChild(el('h3', 'model-spec__title', title));
  const list = el('dl', 'model-spec__list');
  for (const [name, value] of rows) {
    const row = el('div', 'model-spec__row');
    row.appendChild(el('dt', '', name));
    row.appendChild(el('dd', '', String(value)));
    list.appendChild(row);
  }
  group.appendChild(list);
  return group;
}

function renderModelKpis(container, data) {
  if (!container) return;
  const items = [];
  const market = data?.market;
  const history = data?.versions;
  if (market?.model && market?.power && market?.base_rate_log_loss) {
    const modelSkill = versionSkill(market.model.log_loss, market.base_rate_log_loss);
    const marketSkill = versionSkill(market.power.log_loss, market.base_rate_log_loss);
    items.push({
      value: `${num(modelSkill, 1)}${percentSign()}`,
      label: t('model.kpi.skill'),
      sub: t('model.kpi.skillSub', { market: num(marketSkill, 1), n: num(market.model.n) }),
    });
    items.push({
      value: signed(market.model.log_loss - market.power.log_loss, 3),
      label: t('model.kpi.gap'),
      sub: t('model.kpi.gapSub', { t: num(market.power.paired_t, 1), from: market.first_season }),
    });
  }
  if (data?.scores?.all) {
    const all = data.scores.all;
    items.push({
      value: pct(all.calibration, 1),
      label: t('model.kpi.calib'),
      sub: t('model.kpi.calibSub', { n: num(all.n), from: data.first_season, to: data.last_season }),
    });
  }
  if (history?.versions?.length >= 2 && history.market_log_loss_eliteserien_xg != null) {
    const first = history.versions[0];
    const last = history.versions[history.versions.length - 1];
    const closed = (first.log_loss_eliteserien_xg - last.log_loss_eliteserien_xg)
      / (first.log_loss_eliteserien_xg - history.market_log_loss_eliteserien_xg);
    items.push({
      value: pct(closed, 0),
      label: t('model.kpi.closed'),
      sub: t('model.kpi.closedSub', { first: first.version, last: last.version, n: num(history.n_eliteserien_xg) }),
    });
  }
  if (!items.length) return;
  container.replaceChildren(...items.map((item) => {
    const card = el('div', 'model-kpi');
    card.appendChild(el('div', 'model-kpi__value', item.value));
    card.appendChild(el('div', 'model-kpi__label', item.label));
    card.appendChild(el('p', 'model-kpi__sub', item.sub));
    return card;
  }));
}

/* The version where room is short: "v8.1" -> "MOD-v8.1" (archived reports
   carry the old "elo-v20.0", shown as it is). */
function versionTag(version) {
  return /^v\d/.test(version) ? `MOD-${version}` : version;
}

function renderModelCard(report) {
  const model = report.model;
  const pill = $('#model-version-pill');
  if (pill) pill.textContent = versionTag(model.version);
  const s1 = $('#model-step1-spec');
  if (s1) s1.textContent = `K = ${model.k_factor} · ${pct(model.xg_alpha, 0)} xG`;
  const s2 = $('#model-step2-spec');
  if (s2) s2.textContent = t('model.step2.spec');
  const s3 = $('#model-step3-spec');
  if (s3) s3.textContent = model.strength_sd ? `${num(model.simulations)} · ±${model.strength_sd}` : num(model.simulations);

  const eloRows = [
    [t('model.version'), model.version],
    [t('model.kfactor'), model.k_factor],
    [t('model.homeAdvantage'), `${model.home_advantage} ${t('model.pts')}`],
  ];
  if (model.home_advantage_beta) eloRows.push([t('model.homeAdvantageBeta'), model.home_advantage_beta]);
  if (model.surface) eloRows.push([t('model.surfaceEdge'), `${model.surface.edge} ${t('model.pts')}`]);
  eloRows.push(
    [t('model.xgAlpha'), pct(model.xg_alpha, 0)],
    [t('model.crossRegression'), `${pct(1 - model.season_regression, 0)} ${t('model.towardMean')}`],
  );

  const goalsRows = [
    [t('model.outcomeOdds'), t('model.outcomeOddsValue')],
    [t('model.scorelines'), t('model.scorelinesValue')],
    [t('model.peakDraw'), pct(model.draw_base, 0)],
  ];
  if (model.attack_defence.keeping_window) {
    goalsRows.push([t('model.keeping'), t('model.keepingValue', { n: model.attack_defence.keeping_window })]);
  }
  if (model.attack_defence.blend_gamma) {
    goalsRows.push([t('model.blendGamma'), model.attack_defence.blend_gamma]);
  }
  if (model.stakes) {
    goalsRows.push([t('model.stakes'), t('model.stakesValue', { elo: model.stakes.elo, from: model.stakes.from })]);
    goalsRows.push([t('model.stakesScope'), t('model.stakesScopeValue')]);
  }
  if (model.lineup) {
    goalsRows.push([t('model.lineup'), t('model.lineupValue', { elo: model.lineup.per_regular })]);
    goalsRows.push([t('model.lineupScope'), t('model.lineupScopeValue')]);
  }

  const simRows = [
    [t('model.simulations'), num(model.simulations)],
  ];
  if (model.strength_sd) simRows.push([t('model.strengthSd'), `±${model.strength_sd}`]);
  simRows.push(
    [t('model.expectedPoints'), t('model.expectedPointsValue')],
    [t('model.tiebreak'), t('model.tiebreakValue')],
    [t('model.seed'), model.seed],
  );

  const grid = $('#model-grid');
  grid.replaceChildren(
    modelSpecGroup(t('model.group.elo'), eloRows),
    modelSpecGroup(t('model.group.goals'), goalsRows),
    modelSpecGroup(t('model.group.sim'), simRows),
  );

  const kpis = $('#model-kpis');
  const accuracy = $('#model-accuracy');
  const drawAccuracy = () => {
    if (state.activeView !== 'model') return;
    if (kpis) {
      loadCalibration().then(
        (data) => { if (state.activeView === 'model') renderModelKpis(kpis, data); },
        () => { kpis.hidden = true; },
      );
    }
    if (accuracy) renderAccuracy(report, accuracy);
  };
  if (typeof renderAccuracy === 'function') drawAccuracy();
  else {
    if (accuracy) accuracy.replaceChildren(el('p', 'explore-empty', t('status.loading')));
    needCode('model').then(drawAccuracy, (error) => {
      console.warn('[Model] accuracy module could not load', error);
      track('load_error', { file: 'model-accuracy', message: error.message });
    });
  }
}

if (typeof module !== 'undefined') {
  module.exports = {
    STAKE_TONE_WEIGHT, SIX_POINTER_BONUS, LEAGUE_STAKES_WEIGHT, QUALITY_FLOOR,
    EXCITEMENT_CALIBRATION, excitementRating, excitementTier, loadExcitingMatches,
    matchStakes, matchesLeft, tensionScore, clubQuality,
    fixtureExpectedGoals, fixtureGoals, fixtureThreat,
    cardDramaScore, momentScore, screamerScore,
    scoreFixtures, pickFixture, scoreResult,
  };
}
