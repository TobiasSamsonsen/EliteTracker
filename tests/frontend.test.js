/* Guards the pure logic in public/app/*.js and public/model.js, plus i18n
   parity and HTML script/stylesheet integrity.
   Run with `node --test tests/frontend.test.js`. */
const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

globalThis.localStorage = globalThis.localStorage || { getItem: () => 'en', setItem: () => {} };
globalThis.document = globalThis.document || { querySelectorAll: () => [], getElementById: () => null, addEventListener: () => {}, documentElement: {} };

const PUBLIC_DIR = path.join(__dirname, '..', 'public');
const indexHtml = fs.readFileSync(path.join(PUBLIC_DIR, 'index.html'), 'utf8');
// The inline script in the head that names what each view brings (VIEW_CODE) and the word sets (WORDS).
const headData = vm.runInNewContext(`${indexHtml.slice(indexHtml.indexOf('  var WORDS = {'), indexHtml.indexOf('  var OPENING_VIEW'))}; ({ WORDS, VIEW_CODE })`);
const viewFiles = (key) => headData.VIEW_CODE[key].flatMap((name) => (name.startsWith('words:') ? Object.values(headData.WORDS).map((sets) => sets[name.slice(6)]) : [name])).map((name) => name.slice(1));
const indexScripts = [...indexHtml.matchAll(/<script\s+src="\/([^"]+)"\s+defer><\/script>/g)].map((m) => m[1]);

const i18n = require('../public/i18n.js');
Object.assign(globalThis, i18n);
const helpers = require('../public/app/helpers.js');
Object.assign(globalThis, helpers);
const sim = require('../public/season-sim.js');
Object.assign(globalThis, sim);
const sharedMod = require('../public/app/shared.js');
Object.assign(globalThis, sharedMod);

const {
  stakePct, teamStakes, nextStake, stakesForFixture, stakeLegs, stakeCopy, stakeTip, fixtureModifiers,
  formByTeam, formPoints, weekStart, whatIfStages, excitingScoreLookup, excitingScoreFor,
  timelineRoundLabel,
} = require('../public/app/matches.js');
globalThis.excitingScoreLookup = excitingScoreLookup;
globalThis.excitingScoreFor = excitingScoreFor;
const {
  matchOdds, scoreGrid, topScorelines, boxSharePoints, blendOdds, priceCompare, expandH2h, expectedFinish, timelineReports, trendDegree,
  bandChance, bandWithPlayoff, seasonOutcomes, predictInviteRound, rowIn, parseLocks, lockParam,
} = sharedMod;
const { favMatchesPage } = require('../public/app/matches-view.js');
const { matchdayIndex } = require('../public/app/rewind-backdrop.js');
const { isUmamiDisabled, handleInternalFlag } = require('../public/app/gestures-analytics.js');
const {
  rivalCopy, rivalResults, teamFixtures, teamUsualEleven, teamStandIns, depthCurve, teamTopPlayers, teamCurrentSquad, roleOfPos, assignMin, teamDepth,
} = require('../public/app/team.js');
const { PERF_WINDOW, teamPerformanceRows, teamExcitingRows } = require('../public/app/team-charts.js');
globalThis.stakesForFixture = stakesForFixture;
const heroModelMod = require('../public/app/hero-model.js');
Object.assign(globalThis, heroModelMod);
const {
  matchStakes, matchesLeft, tensionScore, clubQuality, cardDramaScore, momentScore, screamerScore,
  scoreFixtures, scoreResult,
} = heroModelMod;
const { sortedStandings } = require('../public/app/standings.js');
const { RUN_IN_ROUNDS, runInStart } = require('../public/app/explore.js');
const { overviewOutcomes } = require('../public/app/overview.js');
const answersMod = require('../public/app/answers.js');
const pointsMod = require('../public/app/explore-points.js');
const {
  xgPoints, luckChances, luckRows, luckSeasons, luckSummary, seasonSpan, luckTrend, withTrend,
  sortLuckRows, clubMatchSwings, clubShotSwings, seasonTopSwings,
} = require('../public/app/explore-luck.js');
const {
  scorecardRows, scorecardLastSeason, scorecardHits, calibrationPool, calibrationInterval, calibrationRange,
  versionSkill, versionShort,
} = require('../public/app/model-accuracy.js');
const { whatIfPrice, whatIfRows, whatIfSwing, whatIfShown } = require('../public/app/explore-whatif.js');
const {
  PLAYOFF_MIN_SHARE, playoffGrid, playoffOf100, playoffCards, playoffWinners, playoffLikely,
  playoffFixtures, playoffNextMatch, playoffLeg2State, playoffBracketWinner, playoffSpotOdds,
  playoffIsFinished, playoffAggregate,
} = require('../public/app/explore-playoff.js');
const {
  refereeMinFilter, expandReferees, refereeFilter, refereeOverview, refereePairings,
  clubDisciplineRows, clubDisciplineBenchmarks, seasonDisciplineRows, refereeTeamRows, teamRefereeRows,
  refereePairingMatches, redCardImpact, varEraComparison, feistiestMatches,
  refereeScatterLabels, refereeChanceSd, refereeChanceBand, refereeClubBaseline, expectedCards, rivalry,
  expectedCardsSeries, refereePageNames, refereeClubResiduals, cardMinuteShares, REF_PAGE_FROM,
  refereeBenchmark, cardDispersion, refereeClubResults, expectedCardsReach, cardScale, pointsResidualSd, refereeStrictness, strictnessVerdict,
} = require('../public/app/explore-referees-data.js');

const match = (date, home, away, hg, ag) =>
  ({ date, home, away, home_goals: hg, away_goals: ag });

test('the away side gets the mirror of the home result', () => {
  const form = formByTeam([
    match('2026-03-01', 'A', 'B', 2, 0),
    match('2026-03-08', 'B', 'A', 1, 1),
    match('2026-03-15', 'A', 'B', 0, 3),
  ]);
  assert.deepEqual(form.A, ['W', 'D', 'L']);
  assert.deepEqual(form.B, ['L', 'D', 'W']);
});

/* The compare tool's odds moved from Python into the browser; these pin the
   port to the model it was ported from (model/pricing.py). The numbers are the
   Python model's own, written by tests/test_pricing.py, which fails first when
   the model moves. */

const GOLDEN = JSON.parse(fs.readFileSync(`${__dirname}/fixtures/match_odds.json`, 'utf8'));
const MODEL = GOLDEN.app.model;
const triple = (odds) => [odds.home_win, odds.draw, odds.away_win];

test('odds match model/probabilities.py exactly', () => {
  assert.deepEqual(triple(matchOdds(MODEL, ...GOLDEN.app.ratings)), GOLDEN.app.elo);
});

test('the compare tool prices a match the way model/pricing.py does', () => {
  const odds = blendOdds(MODEL, matchOdds(MODEL, ...GOLDEN.app.ratings), 'A', 'B');
  triple(odds).forEach((p, i) => assert.ok(Math.abs(p - GOLDEN.app.odds[i]) < 1e-12));
});

test('the compare tool moves the odds by the box share as model/pricing.py does', () => {
  const b = GOLDEN.app.box_share;
  const model = { ...MODEL, box_share: b.model };
  const elo = matchOdds(model, ...GOLDEN.app.ratings);
  assert.ok(Math.abs(boxSharePoints(model, elo, 'A', 'B') - b.points) < 1e-9);
  triple(blendOdds(model, elo, 'A', 'B')).forEach((p, i) => assert.ok(Math.abs(p - b.odds[i]) < 1e-12));
  // A club without a form yet (just promoted): the odds as before.
  assert.equal(boxSharePoints({ ...MODEL, box_share: { ...b.model, teams: { A: 0.06 } } }, elo, 'A', 'B'), 0);
});

test('home_win + half the draw reproduces the ELO expectation', () => {
  for (const [home, away] of [[1500, 1500], [1800, 1200], [1300, 1690], [1600, 1580]]) {
    const odds = matchOdds(MODEL, home, away);
    const expected = 1 / (1 + 10 ** (-(home + 60 - away) / 400));
    assert.ok(Math.abs(odds.home_win + odds.draw / 2 - expected) < 1e-12);
    assert.ok(Math.abs(odds.home_win + odds.draw + odds.away_win - 1) < 1e-12);
  }
});

/* Golden values from model/attack_defence.py: score_grid(lam, mu, -0.05) with
   A at home (attack 0.3, defence 0.15) against B (-0.2, -0.1), then
   top_scorelines(grid, MatchProbabilities(0.6, 0.25, 0.15), 5). */
test('scoreline grid matches model/attack_defence.py', () => {
  const grid = scoreGrid(MODEL, 'A', 'B');
  assert.ok(Math.abs(grid[1][1] - GOLDEN.app.grid['1-1']) < 1e-9);
  assert.ok(Math.abs(grid[0][0] - GOLDEN.app.grid['0-0']) < 1e-9);
  assert.ok(Math.abs(grid.flat().reduce((sum, p) => sum + p, 0) - 1) < 1e-12);
});

test('scorelines take who-wins from the odds and how-many from the grid', () => {
  const [home_win, draw, away_win] = GOLDEN.app.given;
  const odds = { home_win, draw, away_win };
  const expected = GOLDEN.app.scorelines;
  const lines = topScorelines(MODEL, odds, 'A', 'B');
  assert.equal(lines.length, 5);
  lines.forEach((line, index) => {
    assert.equal(line.home_goals, expected[index][0]);
    assert.equal(line.away_goals, expected[index][1]);
    assert.ok(Math.abs(line.probability - expected[index][2]) < 1e-9);
  });
  const all = topScorelines(MODEL, odds, 'A', 'B', 81);
  const homeWins = all.filter((line) => line.home_goals > line.away_goals);
  assert.ok(Math.abs(homeWins.reduce((sum, line) => sum + line.probability, 0) - 0.6) < 1e-12);
  // An unknown club is an average one.
  assert.equal(topScorelines(MODEL, odds, 'A', 'nobody').length, 5);
});


test('blended odds sit between the Elo odds and the grid, and reduce to each at the ends', () => {
  const elo = matchOdds(MODEL, 1700, 1300);
  const grid = scoreGrid(MODEL, 'A', 'B');
  const own = { home_win: 0, draw: 0, away_win: 0 };
  grid.forEach((row, i) => row.forEach((p, j) => { own[i > j ? 'home_win' : i === j ? 'draw' : 'away_win'] += p; }));
  const mid = blendOdds(MODEL, elo, 'A', 'B');
  assert.ok(Math.abs(mid.home_win + mid.draw + mid.away_win - 1) < 1e-12);
  assert.ok(mid.home_win > Math.min(elo.home_win, own.home_win) && mid.home_win < Math.max(elo.home_win, own.home_win));
  const pure = { ...MODEL, attack_defence: { ...MODEL.attack_defence, outcome_blend: 1 } };
  assert.ok(Math.abs(blendOdds(pure, elo, 'A', 'B').draw - elo.draw) < 1e-12);
  const goals = { ...MODEL, attack_defence: { ...MODEL.attack_defence, outcome_blend: 0 } };
  assert.ok(Math.abs(blendOdds(goals, elo, 'A', 'B').home_win - own.home_win) < 1e-12);
});

/* --- Feature 1: gap-dependent home advantage --- */
test('beta=0 reproduces constant home advantage', () => {
  const odds = matchOdds(MODEL, 1500, 1500);
  const expected = 1 / (1 + 10 ** (-60 / 400));
  assert.ok(Math.abs(odds.home_win - (expected - odds.draw / 2)) < 1e-12);
});

test('positive beta increases home advantage when home is favoured', () => {
  const modelBeta = { ...MODEL, home_advantage_beta: 0.5 };
  const oddsBase = matchOdds(MODEL, 1600, 1400);
  const oddsBeta = matchOdds(modelBeta, 1600, 1400);
  // Home is favoured (gap=200/400=0.5), so beta should increase home_win.
  assert.ok(oddsBeta.home_win > oddsBase.home_win);
});

test('positive beta decreases home advantage when away is favoured', () => {
  const modelBeta = { ...MODEL, home_advantage_beta: 0.5 };
  const oddsBase = matchOdds(MODEL, 1400, 1600);
  const oddsBeta = matchOdds(modelBeta, 1400, 1600);
  // Away is favoured (gap=-200/400=-0.5), so beta should decrease home_win.
  assert.ok(oddsBeta.home_win < oddsBase.home_win);
});

test('beta affects scoreGrid via eloGap parameter', () => {
  const modelBeta = { ...MODEL, attack_defence: { ...MODEL.attack_defence, home_beta: 0.5 } };
  const gridBase = scoreGrid(MODEL, 'A', 'B', 0);
  const gridGap = scoreGrid(modelBeta, 'A', 'B', 0.5);
  // Positive gap + positive home_beta should shift lam up, changing the grid.
  assert.ok(gridBase[1][1] !== gridGap[1][1]);
});

/* --- Feature 2: gap-dependent blend weight --- */
test('blendOdds with gamma=0 reproduces constant blend weight', () => {
  const elo = matchOdds(MODEL, 1700, 1300);
  const mid = blendOdds(MODEL, elo, 'A', 'B');
  const gammaZero = { ...MODEL, attack_defence: { ...MODEL.attack_defence, blend_gamma: 0 } };
  const midGamma = blendOdds(gammaZero, elo, 'A', 'B');
  assert.ok(Math.abs(mid.home_win - midGamma.home_win) < 1e-12);
});

test('blendOdds with gamma shifts weight toward grid for large gaps', () => {
  const elo = matchOdds(MODEL, 1800, 1200);
  const midBase = blendOdds(MODEL, elo, 'A', 'B');
  const modelGamma = { ...MODEL, attack_defence: { ...MODEL.attack_defence, blend_gamma: 1.0 } };
  const midGamma = blendOdds(modelGamma, elo, 'A', 'B');
  // Large gap + gamma should shift odds toward the grid's odds.
  const grid = scoreGrid(MODEL, 'A', 'B');
  const own = { home_win: 0, draw: 0, away_win: 0 };
  grid.forEach((row, i) => row.forEach((p, j) => { own[i > j ? 'home_win' : i === j ? 'draw' : 'away_win'] += p; }));
  // midGamma should be closer to own than midBase is.
  const distBase = Math.abs(midBase.home_win - own.home_win);
  const distGamma = Math.abs(midGamma.home_win - own.home_win);
  assert.ok(distGamma < distBase);
});

test('spread stretches attack - defence the way model/attack_defence.py does', () => {
  const wide = { ...MODEL, attack_defence: { ...MODEL.attack_defence, spread: 1.1 } };
  const home = grid => grid.reduce((sum, row, i) => sum + row.slice(0, i).reduce((a, b) => a + b, 0), 0);
  assert.ok(home(scoreGrid(wide, 'A', 'B')) > home(scoreGrid(MODEL, 'A', 'B')));
  // No spread in the payload (older reports) is the unstretched grid.
  assert.deepEqual(scoreGrid({ ...MODEL, attack_defence: { ...MODEL.attack_defence, spread: 1 } }, 'A', 'B'), scoreGrid(MODEL, 'A', 'B'));
});

test('the scorelines stretch the match level by total_spread, as model/attack_defence.py scoreline_rates does', () => {
  const s = GOLDEN.app.scoreline_grid;
  const model = { ...MODEL, attack_defence: { ...MODEL.attack_defence, total_spread: s.total_spread } };
  const elo = matchOdds(model, GOLDEN.app.ratings[0], GOLDEN.app.ratings[1]);
  const grid = scoreGrid(model, 'A', 'B', elo.gap / 400);
  for (const key of ['0-0', '1-1', '2-1']) {
    const [i, j] = key.split('-').map(Number);
    assert.ok(Math.abs(grid[i][j] - s[key]) < 1e-12, key);
  }
  // The odds keep spread: total_spread never reaches them.
  const odds = blendOdds(model, elo, 'A', 'B');
  assert.ok(Math.abs(odds.home_win - s.odds[0]) < 1e-12 && Math.abs(odds.draw - s.odds[1]) < 1e-12);
  assert.deepEqual(scoreGrid(model, 'A', 'B', elo.gap / 400, true), scoreGrid(MODEL, 'A', 'B', elo.gap / 400));
});

test("the other side's keeping lowers a side's expected goals, as model/attack_defence.py does", () => {
  const home = (grid) => grid.reduce((sum, row, i) => sum + row.slice(0, i).reduce((a, b) => a + b, 0), 0);
  const teams = { ...MODEL.attack_defence.teams, B: [...MODEL.attack_defence.teams.B, 0, 0.2] };
  const kept = { ...MODEL, attack_defence: { ...MODEL.attack_defence, teams } };
  assert.ok(home(scoreGrid(kept, 'A', 'B')) < home(scoreGrid(MODEL, 'A', 'B')));
  // A keeping of 0 (or none: reports before elo-v14.0) is the grid without it.
  const zero = { ...MODEL, attack_defence: { ...MODEL.attack_defence, teams: { ...teams, B: [...MODEL.attack_defence.teams.B, 0, 0] } } };
  assert.deepEqual(scoreGrid(zero, 'A', 'B'), scoreGrid(MODEL, 'A', 'B'));
});

test('priceCompare handles home, away (transposed), and symmetric neutral venues', () => {
  const modelWithSurface = { ...MODEL, surface: { grass: ['A'], edge: 20 } };
  const homeAB = priceCompare(modelWithSurface, 'A', 'B', 1700, 1500, 'home');
  const awayBA = priceCompare(modelWithSurface, 'B', 'A', 1500, 1700, 'away');
  // A hosting on the left == A hosting on the right, with odds swapped and grid transposed.
  assert.ok(Math.abs(homeAB.odds.home_win - awayBA.odds.away_win) < 1e-12);
  assert.ok(Math.abs(homeAB.odds.draw - awayBA.odds.draw) < 1e-12);
  assert.ok(Math.abs(homeAB.odds.away_win - awayBA.odds.home_win) < 1e-12);
  assert.ok(Math.abs(homeAB.expected[0] - awayBA.expected[1]) < 1e-12);
  assert.ok(Math.abs(homeAB.expected[1] - awayBA.expected[0]) < 1e-12);
  assert.equal(homeAB.surfaceTeamId, 'A');
  assert.equal(awayBA.surfaceTeamId, 'A');
  for (let i = 0; i < 6; i++) {
    for (let j = 0; j < 6; j++) {
      assert.ok(Math.abs(homeAB.grid[i][j] - awayBA.grid[j][i]) < 1e-12);
    }
  }
  // Neutral ground is strictly symmetric and applies no surface edge.
  const neutAB = priceCompare(modelWithSurface, 'A', 'B', 1700, 1500, 'neutral');
  const neutBA = priceCompare(modelWithSurface, 'B', 'A', 1500, 1700, 'neutral');
  assert.equal(neutAB.surfaceEdge, 0);
  assert.equal(neutAB.surfaceTeamId, null);
  assert.equal(neutAB.hostId, null);
  assert.ok(Math.abs(neutAB.odds.home_win - neutBA.odds.away_win) < 1e-12);
  assert.ok(Math.abs(neutAB.odds.draw - neutBA.odds.draw) < 1e-12);
  assert.ok(Math.abs(neutAB.expected[0] - neutBA.expected[1]) < 1e-12);
  // Identical teams on neutral ground have identical win chances.
  const evenModel = { ...MODEL, attack_defence: { ...MODEL.attack_defence, teams: { X: [0, 0, 0, 0], Y: [0, 0, 0, 0] } } };
  const even = priceCompare(evenModel, 'X', 'Y', 1500, 1500, 'neutral');
  assert.ok(Math.abs(even.odds.home_win - even.odds.away_win) < 1e-12);
  assert.ok(Math.abs(even.expected[0] - even.expected[1]) < 1e-12);
});

test('expectedCards neutral option removes home/away tilt symmetrically', () => {
  const { expectedCards } = require('../public/app/explore-referees-data.js');
  const rows = [
    { league: 'eliteserien', date: '2026-04-01', match_id: '1', home_id: 'a', away_id: 'b', referee: 'Ref', home_yellow: 2, away_yellow: 2, home_red: 0, away_red: 0 },
    { league: 'eliteserien', date: '2026-04-08', match_id: '2', home_id: 'b', away_id: 'a', referee: 'Ref', home_yellow: 2, away_yellow: 2, home_red: 0, away_red: 0 },
  ];
  const neutral = expectedCards(rows, 'eliteserien', '2026-05-01', 'a', 'b', null, 0, { neutral: true });
  assert.ok(Math.abs(neutral.home.where - 1) < 1e-12);
  assert.ok(Math.abs(neutral.away.where - 1) < 1e-12);
  assert.ok(Math.abs(neutral.home.mu - neutral.away.mu) < 1e-12);
  const hosted = expectedCards(rows, 'eliteserien', '2026-05-01', 'a', 'b', null, 0);
  assert.ok(hosted.away.mu > hosted.home.mu);
});

/* --- season rewind: where the slider sits in the live matchdays.
    The range comes from the live report, which spans the whole
    season even when the displayed view is rewound. */

const DAYS = [
  { date: '2026-03-01', matches_played: 2 },
  { date: '2026-03-08', matches_played: 4 },
  { date: '2026-03-15', matches_played: 6 },
];

test('at live the slider sits on the last matchday', () => {
  assert.equal(matchdayIndex(DAYS, null), DAYS.length - 1);
});

test('a rewound date that is a matchday picks that one', () => {
  assert.equal(matchdayIndex(DAYS, '2026-03-08'), 1);
});

test('a rewound date between matchdays picks the last one on or before it', () => {
  // The divisions play on different days, so the rewound date can
  // fall between this league's matchdays.
  assert.equal(matchdayIndex(DAYS, '2026-03-10'), 1);
});

test('a date before the first matchday clamps to the first', () => {
  assert.equal(matchdayIndex(DAYS, '2025-11-01'), 0);
});

test('an empty range has no index, so the slider stays hidden', () => {
  assert.equal(matchdayIndex([], null), null);
  assert.equal(matchdayIndex([], '2026-03-08'), null);
});

/* --- high stakes: the decisive-match feature. */

const NBSP = String.fromCharCode(160);
const titleStake = {
  team_id: '1', team: 'Bodø/Glimt',
  band_label: 'Champions', band_tone: 'champion', band_first: 1, band_last: 1,
  match_id: 'm1', leg_match_ids: ['m1', 'm2'], date: '2026-10-19',
  opponent_id: '2', opponent: 'Brann', home_id: '2', away_id: '1',
  p_favourable: 0.92, p_unfavourable: 0.31, p_baseline: 0.6, swing: 0.61,
};
const relegationStake = {
  team_id: '3', team: 'Haugesund',
  band_label: 'Relegation', band_tone: 'relegation', band_first: 15, band_last: 16,
  match_id: 'm3', leg_match_ids: ['m3', 'm4'], date: '2026-10-19',
  opponent_id: '4', opponent: 'Bryne', home_id: '3', away_id: '4',
  p_favourable: 0.78, p_unfavourable: 0.22, p_baseline: 0.5, swing: 0.56,
};
const smallSwingStake = { ...titleStake, p_favourable: 0.34, p_unfavourable: 0.3, swing: 0.04 };

test('stake chances print honestly in both languages, small and large', () => {
  assert.equal(stakePct(0.92, 'en'), '92.0%');
  assert.equal(stakePct(0.04, 'en'), '4.0%');
  // A decimal point in Norwegian too (AGENTS.md); the space before % stays.
  assert.equal(stakePct(0.92, 'no'), '92.0' + NBSP + '%');
  assert.equal(stakePct(0.04, 'no'), '4.0' + NBSP + '%');
  // A 0.04 swing stays visibly small and never collapses to a dash.
  assert.ok(stakePct(smallSwingStake.swing, 'en').startsWith('4.'));
  assert.equal(stakePct(NaN, 'en'), '—');
});

test('title copy is win-oriented: the race, its chance now, then each result', () => {
  setLang('en');
  const copy = stakeCopy(titleStake, 'en');
  assert.equal(copy.main, 'Title 60.0% → 92.0% with a win vs Brann');
  assert.equal(copy.sub, '31.0% with a loss');
});

test('relegation copy is loss-oriented, never win-oriented', () => {
  setLang('en');
  const copy = stakeCopy(relegationStake, 'en');
  assert.equal(copy.main, 'Relegation 50.0% → 78.0% with a loss vs Bryne');
  assert.equal(copy.sub, '22.0% with a win');
  setLang('no');
  const no = stakeCopy(relegationStake, 'no');
  assert.ok(no.main.startsWith('Nedrykk'));
  assert.ok(no.main.endsWith('med tap mot Bryne'));
  assert.ok(no.sub.endsWith('med seier'));
  const noTitle = stakeCopy(titleStake, 'no');
  assert.ok(noTitle.main.startsWith('Gull'));
  assert.ok(noTitle.main.endsWith('med seier mot Brann'));
  setLang('en');
});

test('the decisive-match tooltip is the race and the club W/D/L, relegation included', () => {
  setLang('en');
  assert.equal(stakeTip({ ...titleStake, p_draw: 0.6 }, 'en'), '<b>Title</b> W 92% · D 60% · L 31%');
  // Relegation's favourable side is the loss: turned back to the club's results.
  assert.equal(stakeTip({ ...relegationStake, p_draw: 0.5 }, 'en'), '<b>Relegation</b> W 22% · D 50% · L 78%');
  // Reports built before the draw was kept show the win and the loss.
  assert.equal(stakeTip(titleStake, 'en'), '<b>Title</b> W 92% · L 31%');
  setLang('no');
  assert.equal(stakeTip({ ...titleStake, p_draw: 0.6 }, 'no'), `<b>Gull</b> S 92${NBSP}% · U 60${NBSP}% · T 31${NBSP}%`);
  setLang('en');
});

test('two clubs stakes on one fixture merge instead of dropping or doubling', () => {
  const other = { ...titleStake, team_id: '2', team: 'Brann', band_label: 'Conference League qualification', band_tone: 'europe' };
  const entries = [titleStake, other, relegationStake];
  const merged = stakesForFixture(entries, 'm1');
  assert.equal(merged.length, 2);
  assert.deepEqual(merged.map((e) => e.team).sort(), ['Bodø/Glimt', 'Brann']);
  assert.equal(stakesForFixture(entries, 'm3').length, 1);
  assert.deepEqual(stakesForFixture([], 'm1'), []);
});

test('team stakes follow high_stakes_match_ids and degrade without the keys', () => {
  assert.deepEqual(teamStakes({ table: [] }, '1'), []);
  assert.deepEqual(teamStakes({ table: [{ team_id: '1' }], high_stakes: [] }, '1'), []);
  assert.deepEqual(teamStakes({}, '1'), []);
  // Without high_stakes_match_ids (older reports) fall back to the club's own entries.
  const legacy = { table: [{ team_id: '1' }], high_stakes: [titleStake, relegationStake] };
  assert.deepEqual(teamStakes(legacy, '1').map((e) => e.match_id), ['m1']);
  // With the key, only the club's own listed entries count — another club's
  // entry on the same fixture must not leak into this club's view.
  const otherClub = { ...titleStake, team_id: '2', team: 'Brann' };
  const modern = {
    table: [{ team_id: '1', high_stakes_match_ids: ['m1'] }],
    high_stakes: [titleStake, otherClub, relegationStake],
  };
  assert.deepEqual(teamStakes(modern, '1').map((e) => e.team), ['Bodø/Glimt']);
  assert.deepEqual(teamStakes(modern, '2').map((e) => e.team), ['Brann']);
});

test('legs resolve to the pairing oldest-first, or nothing when unknown', () => {
  const fixtures = [
    { match_id: 'm2', date: '2026-11-08' },
    { match_id: 'm1', date: '2026-09-13' },
    { match_id: 'zz', date: '2026-09-01' },
  ];
  assert.deepEqual(stakeLegs(titleStake, fixtures).map((f) => f.match_id), ['m1', 'm2']);
  assert.deepEqual(stakeLegs({ ...titleStake, leg_match_ids: undefined }, fixtures), []);
});

test('the next-match stake is found per club and degrades without the key', () => {
  const report = { next_stakes: [titleStake, relegationStake] };
  assert.equal(nextStake(report, '3'), relegationStake);
  assert.equal(nextStake(report, '9'), null);
  // Reports built before next_stakes existed have none to show.
  assert.equal(nextStake({ high_stakes: [titleStake] }, '1'), null);
  assert.equal(nextStake(null, '1'), null);
});

/* --- rating trend: total over the last five matches, five degrees. */

test('rating trend: steady within ±8 over five matches, fast beyond ±20', () => {
  const cuts = { mild: 8, strong: 20 };
  const key = (v) => trendDegree(v, cuts).key;
  assert.equal(key(8), 'steady');
  assert.equal(key(-8), 'steady');
  assert.equal(key(9), 'rise');
  assert.equal(key(20), 'rise');
  assert.equal(key(21), 'strongRise');
  assert.equal(key(-21), 'strongFall');
  assert.equal(trendDegree(-12, cuts).direction, 'fall');
  assert.equal(trendDegree(30, cuts).direction, 'strong-rise');
});

test('every stake string exists in both languages', () => {
  const keys = ['stake.title', 'stake.win.main', 'stake.win.sub', 'stake.lose.main', 'stake.lose.sub', 'stake.legs', 'stake.badge', 'next.decisive', 'team.xPts', 'team.preSeason', 'team.xgForm', 'team.now', 'trend.tipLast', 'trend.away', 'page.older', 'page.newer', 'page.earlier', 'page.later', 'model.step1.text', 'model.step2.title', 'model.step2.text', 'model.step3.title', 'model.step3.text', 'model.howLink', 'tab.explore', 'explore.desc', 'explore.back', 'explore.mountain.title', 'explore.mountain.desc', 'explore.attack.title', 'explore.attack.desc', 'attack.x', 'attack.y', 'attack.betterAttack', 'attack.betterDefence', 'attack.even', 'attack.band', 'attack.trend', 'attack.side.defence', 'attack.side.attack', 'attack.balanceDefence', 'attack.balanceAttack', 'attack.balanced', 'attack.tip', 'mountain.preseason', 'timeline.preseason', 'mountain.round', 'mountain.order', 'mountain.byFinish', 'mountain.byFinal', 'mountain.byPrediction', 'mountain.builtUp', 'mountain.play', 'mountain.cutoff', 'explore.facts', 'attack.fact.slope', 'attack.fact.slopeText', 'attack.fact.slopePooledText', 'attack.fact.r', 'attack.fact.rText', 'attack.fact.attack', 'attack.fact.defence', 'mountain.fact.places', 'mountain.fact.placesText', 'mountain.fact.favourite', 'mountain.fact.favouriteText', 'mountain.fact.climber', 'mountain.fact.faller', 'mountain.fact.moveText', 'mountain.fact.surest', 'mountain.fact.surestText', 'mountain.fact.hits', 'mountain.fact.hitsValue', 'mountain.fact.hitsText', 'mountain.fact.favouriteFinalText', 'mountain.fact.endedText', 'mountain.fact.surprise', 'mountain.fact.surpriseText', 'explore.close', 'mountain.cut', 'mountain.where', 'mountain.league', 'mountain.season', 'mountain.allTeams', 'mountain.allPlaces', 'mountain.place', 'mountain.cutTeam', 'mountain.cutPlace', 'mountain.hint', 'mountain.settings', 'mountain.loading', 'mountain.failed'];
  for (const key of keys) {
    setLang('en');
    const en = t(key);
    setLang('no');
    const no = t(key);
    assert.notEqual(en, key);
    assert.notEqual(no, key);
    assert.notEqual(en, no);
  }
  setLang('en');
});

/* Every key has a text of its own in both languages. */
function assertBothLanguages(keys) {
  for (const key of keys) {
    setLang('en');
    const en = t(key);
    setLang('no');
    const no = t(key);
    assert.notEqual(en, key);
    assert.notEqual(no, key);
    assert.notEqual(en, no, key);
  }
  setLang('en');
}

test('promotion and relegation count the play-offs where the report has them', () => {
  const top = { tone: 'top', first: 1, last: 2 };
  const down = { tone: 'relegation', first: 15, last: 16 };
  const playoff = { tone: 'playoff', first: 3, last: 6 };
  const probs = Array.from({ length: 16 }, () => 1 / 16);
  const row = { position_probabilities: probs, promotion_probability: 0.3, relegation_probability: 0.2 };
  assert.equal(bandChance(row, top, 'obosligaen'), 0.3);
  assert.equal(bandChance(row, down, 'eliteserien'), 0.2);
  assert.ok(Math.abs(bandChance(row, playoff, 'obosligaen') - 4 / 16) < 1e-12);
  // Eliteserien's top band is a European place, not promotion; an old report has no play-off fields.
  assert.ok(Math.abs(bandChance(row, top, 'eliteserien') - 2 / 16) < 1e-12);
  assert.ok(Math.abs(bandChance({ position_probabilities: probs }, down, 'eliteserien') - 2 / 16) < 1e-12);
  assert.ok(bandWithPlayoff(row, down, 'eliteserien') && !bandWithPlayoff(row, playoff, 'obosligaen'));
});

test('the play-off and surface strings exist in both languages', () => {
  assertBothLanguages([
    'team.playoffIncluded', 'model.surfaceEdge', 'model.stakes', 'model.stakesValue',
  ]);
});

test('a finished season runs in from the first day with ten rounds left', () => {
  // 16 clubs, 240 matches: ten rounds are 80, so the run-in starts at 160 played.
  const report = {
    model: { matches_played: 240, matches_remaining: 0 },
    table: Array.from({ length: 16 }, () => ({})),
    league: { matchdays: [
      { date: '2019-03-30', matches_played: 0, preseason: true },
      { date: '2019-08-31', matches_played: 152 },
      { date: '2019-09-14', matches_played: 160 },
      { date: '2019-09-15', matches_played: 161 },
    ] },
  };
  assert.equal(runInStart(report), '2019-09-14');
  report.league.matchdays = report.league.matchdays.slice(0, 2);
  assert.equal(runInStart(report), null);
});

test('the time-axis note exists in both languages', () => {
  assertBothLanguages([
    'explore.runInFrom',
  ]);
});

/* The luck table's xG points are model.elo.xg_implied_score's Poisson sum
   (12 goals, normalised), as points; golden values from Python. */
const LUCK_CARRY = 3;  // the app has 5; these seasons are three matches a club

test('xG points match the Python recurrence', () => {
  const close = (a, b) => assert.ok(Math.abs(a - b) < 1e-12, `${a} vs ${b}`);
  const [home, away] = xgPoints(1.8, 0.9);
  close(home, 1.9871806765821036);
  close(away, 0.7838523908999595);
  close(xgPoints(0.4, 2.6)[1], 2.650998624587426);
  const [even1, even2] = xgPoints(1.2, 1.2);
  close(even1, even2);
});

/* A division's seasons: A has the chances and beats them, B is level, C and
   D fall short. Each season is one double round, with fixed xG per pairing. */
const luckSeason = (season, results, { remaining = 0, table } = {}) => ({
  league: { season },
  model: { matches_remaining: remaining },
  table: (table || ['A', 'B', 'C', 'D']).map((id, i) => ({ team_id: id, position: i + 1 })),
  results: results.map(([home_id, away_id, hg, ag, xg], i) => ({
    match_id: `${season}-${i}`, home_id, away_id, home: home_id, away: away_id, home_goals: hg, away_goals: ag, xg,
  })),
});
const strongSeason = (season, extra = []) => luckSeason(season, [
  ['A', 'B', 2, 0, [1.4, 1.2]], ['A', 'C', 2, 0, [1.5, 1.0]], ['A', 'D', 1, 0, [1.6, 0.9]],
  ['B', 'C', 1, 1, [1.2, 1.2]], ['B', 'D', 1, 0, [1.3, 1.1]], ['C', 'D', 0, 1, [1.2, 1.0]],
  ...extra,
]);
const closePair = (a, b) => assert.ok(Math.abs(a[0] - b[0]) < 1e-12 && Math.abs(a[1] - b[1]) < 1e-12, `${a} vs ${b}`);

test('the chances take each side\'s finishing last season, against the division, at half strength', () => {
  // 2024: A scores 2 from 1.0 xG, the rest score their xG; the division 5 from 4.0.
  const last = luckSeason(2024, [['A', 'B', 2, 1, [1.0, 1.0]], ['C', 'D', 1, 1, [1.0, 1.0]]]);
  const chances = luckChances([last, luckSeason(2025, [['A', 'B', 0, 0, [1.0, 1.0]], ['E', 'C', 0, 0, [1.0, 1.0]]])]);
  // A finished at 2 / 1.25 of the division, B and C at 1 / 1.25; each counts at half (a square root).
  closePair(chances.get('2025-0'), xgPoints(Math.sqrt(2 / 1.25), Math.sqrt(1 / 1.25)));
  // E was not in the division, and 2024 has no season before it: nothing to scale.
  closePair(chances.get('2025-1'), xgPoints(1.0, Math.sqrt(1 / 1.25)));
  closePair(chances.get('2024-0'), xgPoints(1.0, 1.0));
});

test('a season\'s own goals do not move its chances', () => {
  const last = luckSeason(2024, [['A', 'B', 2, 1, [1.0, 1.0]], ['C', 'D', 1, 1, [1.0, 1.0]]]);
  const [lucky, unlucky] = [5, 0].map((goals) => luckChances([last, luckSeason(2025, [
    ['A', 'B', goals, 0, [1.2, 0.8]], ['B', 'A', 0, goals, [0.9, 1.1]],
  ])]));
  assert.deepEqual([...lucky], [...unlucky]);
});

test('finishing at the division\'s own rate scales nothing, and matches without xG are skipped', () => {
  // A and B each score 3 from 3.0 xG in 2024; the 5-0 without xG does not count.
  const last = luckSeason(2024, [['A', 'B', 2, 1, [2.0, 1.0]], ['B', 'A', 2, 1, [2.0, 1.0]], ['A', 'B', 5, 0, null]]);
  const chances = luckChances([last, luckSeason(2025, [['A', 'B', 1, 1, [1.5, 0.7]], ['A', 'B', 1, 1, null]])]);
  closePair(chances.get('2025-0'), xgPoints(1.5, 0.7));
  assert.ok(!chances.has('2025-1') && !chances.has('2024-2'));
});

test('luck rows sum points, xG points and the scaled chances per club', () => {
  const r = (id, home_id, away_id, hg, ag, xg) => ({ match_id: id, home_id, away_id, home: home_id, away: away_id, home_goals: hg, away_goals: ag, xg });
  const results = [
    r('1', 'A', 'B', 1, 0, [0.3, 2.4]),   // A steals it
    r('2', 'B', 'A', 0, 0, [1.9, 0.2]),
    r('3', 'A', 'B', 2, 2, null),          // no xG: left out on both sides
    r('4', 'A', 'B', null, null, null),
  ];
  const plain = luckRows(results);
  assert.deepEqual(plain.map((row) => row.team_id), ['A', 'B']);
  assert.equal(plain[0].matches, 2);
  assert.equal(plain[0].points, 4);
  // Without scaled chances they are the xG points.
  for (const row of plain) assert.ok(row.chances === row.xpts && row.form === 0 && row.gap === row.above);
  assert.ok(plain[0].gap > 3 && plain[1].gap < -2);
  // With them: form is the difference, the gap is to the scaled chances.
  const scaled = luckRows(results, new Map([['1', [1.0, 1.0]], ['2', [1.5, 0.5]]]));
  const a = scaled.find((row) => row.team_id === 'A');
  assert.ok(Math.abs(a.chances - 1.5) < 1e-12);
  assert.ok(Math.abs(a.form - (1.5 - a.xpts)) < 1e-12);
  assert.ok(Math.abs(a.gap - (4 - 1.5)) < 1e-12 && Math.abs(a.above - (4 - a.xpts)) < 1e-12);
  // With shot-by-shot map: plain and scaled both come from shotMap, falling back when missing.
  const shotMap = new Map([['1', [0.8, 1.9, 0.9, 1.8]]]);
  const withShots = luckRows(results, new Map([['2', [1.5, 0.5]]]), shotMap);
  const aShot = withShots.find((row) => row.team_id === 'A');
  const m2Plain = xgPoints(1.9, 0.2);
  assert.ok(Math.abs(aShot.xpts - (0.8 + m2Plain[1])) < 1e-12);
  assert.ok(Math.abs(aShot.chances - (0.9 + 0.5)) < 1e-12);
  assert.ok(Math.abs(aShot.form - ((0.9 + 0.5) - (0.8 + m2Plain[1]))) < 1e-12);
});

test('luck seasons count finished seasons with xG for most matches', () => {
  const noXg = luckSeason(2019, [['A', 'B', 1, 0, null], ['C', 'D', 1, 0, null]]);
  const running = luckSeason(2026, [['A', 'B', 1, 0, [1, 1]]], { remaining: 5 });
  const partial = strongSeason(2023, [['A', 'B', 0, 0, null]]);           // 6 of 7 with xG: under 90 %
  const { counted, rows } = luckSeasons([noXg, partial, strongSeason(2024), running]);
  assert.deepEqual(counted, [{ season: 2024, matches: 6, of: 6 }]);
  assert.equal(rows.length, 4);
  assert.deepEqual(rows.map((row) => [row.team_id, row.season, row.place]).sort(), [['A', 2024, 1], ['B', 2024, 2], ['C', 2024, 3], ['D', 2024, 4]]);
});

test('luck summary: champions, quarters by xG points, extremes and what lasts', () => {
  const { rows } = luckSeasons([strongSeason(2024), strongSeason(2025), luckSeason(2026, [
    ['A', 'B', 0, 1, [2.0, 0.5]], ['C', 'D', 2, 0, [0.6, 1.8]],
  ], { table: ['C', 'B', 'A', 'D'] })]);
  const lucky = rows.map((row) => withTrend(row, luckTrend(rows)));
  const summary = luckSummary(lucky, LUCK_CARRY);
  assert.equal(summary.quarter, 1);
  assert.deepEqual(summary.champions.map((c) => [c.team_id, c.season, c.mostChances]), [['A', 2024, true], ['A', 2025, true], ['C', 2026, false]]);
  assert.ok(summary.top > 0 && summary.bottom < summary.top);
  // Points above xG points = last season's finishing + the trend + luck.
  const { form, trendPoints, luck } = summary.topSplit;
  assert.ok(Math.abs(form + trendPoints + luck - summary.top) < 1e-12);
  assert.equal(summary.luckiest.luck, Math.max(...lucky.map((row) => row.luck)));
  assert.equal(summary.unluckiest.luck, Math.min(...lucky.map((row) => row.luck)));
});

test('luck is measured against the scaled chances plus the trend of the gap on xG points', () => {
  const row = (xpts, gap, matches = 10) => ({ xpts, chances: xpts, gap, matches, points: xpts + gap });
  // Gap a match = -0.5 + 0.4 * xG points a match, exactly.
  const rows = [row(10, -1), row(15, 1), row(20, 3)];
  const trend = luckTrend(rows);
  assert.ok(Math.abs(trend.a + 0.5) < 1e-12 && Math.abs(trend.b - 0.4) < 1e-12);
  for (const r of rows.map((x) => withTrend(x, trend))) assert.ok(Math.abs(r.luck) < 1e-12);
  // Over 5 matches with 10 xG points, such chances usually earn 10 - 2.5 + 4.
  const half = withTrend(row(10, 3, 5), trend);
  assert.ok(Math.abs(half.usual - 11.5) < 1e-12 && Math.abs(half.luck - 1.5) < 1e-12);
  assert.ok(Math.abs(half.trendPoints - 1.5) < 1e-12);
  // The trend sits on the scaled chances, not the plain xG points.
  const scaled = withTrend({ ...row(10, 3, 5), chances: 12, points: 13 }, trend);
  assert.ok(Math.abs(scaled.usual - 13.5) < 1e-12 && Math.abs(scaled.luck + 0.5) < 1e-12);
  // Without a trend, luck is the gap to the scaled chances.
  assert.equal(withTrend(row(10, 3), null).luck, 3);
  assert.equal(luckTrend(rows.slice(0, 2)), null);
});

test('seasons read as spans', () => {
  assert.equal(seasonSpan([2020, 2021, 2022]), '2020–2022');
  assert.equal(seasonSpan([2018, 2020, 2021]), '2018, 2020–2021');
  assert.equal(seasonSpan([2023]), '2023');
});

test('luck sorting, club match swings, club shot swings and season top swings', () => {
  const rows = [
    { team_id: 'A', team: 'Alpha', luck: 2.0, usual: 10.0 },
    { team_id: 'B', team: 'Beta', luck: -1.5, usual: 14.0 },
    { team_id: 'C', team: 'Gamma', luck: 4.0, usual: 8.0 },
  ];
  const places = new Map([['B', 1], ['A', 2], ['C', 3]]);
  assert.deepEqual(sortLuckRows(rows, 'luck', places).map((x) => x.team_id), ['C', 'A', 'B']);
  assert.deepEqual(sortLuckRows(rows, 'table', places).map((x) => x.team_id), ['B', 'A', 'C']);
  assert.deepEqual(sortLuckRows(rows, 'usual', places).map((x) => x.team_id), ['B', 'A', 'C']);

  const results = [
    { match_id: 'm1', date: '2026-05-01', home_id: 'A', away_id: 'B', home: 'Alpha', away: 'Beta', home_goals: 1, away_goals: 0, xg: [0.4, 1.8] },
    { match_id: 'm2', date: '2026-05-08', home_id: 'B', away_id: 'A', home: 'Beta', away: 'Alpha', home_goals: 1, away_goals: 0, xg: [0.3, 2.1] },
  ];
  const ms = clubMatchSwings(results, 'A', new Map(), null, null, 2);
  assert.equal(ms.lucky.length, 1);
  assert.equal(ms.lucky[0].match_id, 'm1');
  assert.equal(ms.unlucky.length, 1);
  assert.equal(ms.unlucky[0].match_id, 'm2');

  const swingsMap = new Map([
    ['m1', [[90, 0, 0.08, 1, 0, 1.72], [85, 1, 0.79, 0, 0, -0.95]]],
    ['m2', [[88, 1, 0.65, 0, 0, -1.10]]],
  ]);
  const cs = clubShotSwings(results, 'A', swingsMap, 2);
  assert.equal(cs.lucky.length, 1);
  assert.equal(cs.lucky[0].minute, 90);
  assert.equal(cs.unlucky.length, 1);
  assert.equal(cs.unlucky[0].minute, 88);

  const top = seasonTopSwings(results, swingsMap, 2);
  assert.equal(top.lucky[0].club_id, 'A');
  assert.equal(top.unlucky[0].swing, -1.10);
});

test('every luck-table string exists in both languages', () => {
  assertBothLanguages([
    'explore.luck.title', 'explore.luck.desc', 'luck.empty', 'luck.aria', 'luck.x', 'luck.xShort',
    'luck.mode.shots', 'luck.mode.xg', 'luck.hint', 'luck.sort.luck', 'luck.sort.table', 'luck.sort.usual',
    'luck.col.club', 'luck.col.m', 'luck.col.pts', 'luck.col.exp', 'luck.col.luck',
    'luck.hero.detail', 'luck.drawer.clubPage', 'luck.drawer.finishing',
    'luck.drawer.expected', 'luck.drawer.luck', 'luck.drawer.matchesTitle', 'luck.drawer.shotsTitle',
    'luck.drawer.noMatches', 'luck.drawer.noShots', 'luck.moments.title', 'luck.moments.lucky', 'luck.moments.unlucky',
    'luck.shot.goal', 'luck.shot.miss', 'luck.shot.og', 'luck.how.chancesShots',
    'luck.legend.earlier', 'luck.legend.champion', 'luck.legend.fav',
    'luck.lucky', 'luck.unlucky', 'luck.luckyShort', 'luck.unluckyShort', 'luck.place', 'luck.tip', 'luck.tipUsual',
    'luck.fact.lucky', 'luck.fact.unlucky', 'luck.fact.luckyText', 'luck.fact.unluckyText',
    'luck.fact.chances', 'luck.fact.chancesLead', 'luck.fact.chancesBehind',
    'luck.fact.coverage', 'luck.fact.coverageValue', 'luck.fact.coverageText',
    'luck.how.title', 'luck.how.chances', 'luck.how.form', 'luck.how.trend',
    'luck.how.noTrend', 'luck.how.luck',
    'luck.all.title', 'luck.all.loading', 'luck.all.seasons', 'luck.all.partial', 'luck.all.partialSeason', 'luck.all.why.eliteserien',
    'luck.all.why.obosligaen', 'luck.all.whyAny', 'luck.all.running', 'luck.all.empty', 'luck.all.aria',
    'luck.all.x', 'luck.all.y', 'luck.all.tip', 'luck.all.champion', 'luck.all.finished',
    'luck.all.legend', 'luck.all.legendShown', 'luck.all.facts', 'luck.all.fact.champions',
    'luck.all.fact.championsValue', 'luck.all.fact.championsText', 'luck.all.fact.behind', 'luck.all.fact.allAhead',
    'luck.all.fact.top', 'luck.all.fact.topText', 'luck.all.fact.luckiest', 'luck.all.fact.unluckiest',
    'luck.all.fact.seasonText', 'luck.all.fact.next', 'luck.all.fact.nextText',
  ]);
});

test('scorecard rows put the pre-season call against the final place', () => {
  const pre = [
    { team_id: 'A', position_probabilities: [0.7, 0.3, 0] },
    { team_id: 'B', position_probabilities: [0.3, 0.6, 0.1] },
    { team_id: 'C', position_probabilities: [0, 0.1, 0.9] },
    { team_id: 'X', position_probabilities: [0, 0, 1] },   // not in the final table: dropped
  ];
  const final = [{ team_id: 'C', team: 'C', position: 1 }, { team_id: 'A', team: 'A', position: 2 }, { team_id: 'B', team: 'B', position: 3 }];
  const rows = scorecardRows(2019, pre, final);
  assert.deepEqual(rows.map((row) => [row.team_id, row.finished]), [['A', 2], ['B', 3], ['C', 1]]);
  assert.ok(Math.abs(rows[0].expected - 1.3) < 1e-12);
  // The call is the order the expected finishes put the clubs in.
  assert.deepEqual(rows.map((row) => [row.called, row.miss]), [[1, 1], [2, 1], [3, -2]]);
  assert.equal(scorecardHits(rows), 3);
  assert.equal(scorecardHits([{ miss: 2.5 }, { miss: -2 }]), 1);
  assert.equal(scorecardHits([{ lastMiss: 3 }, { lastMiss: 0 }], 'lastMiss'), 1);
});

test('last season’s table calls the clubs coming down first and those coming up last', () => {
  const previous = {
    eliteserien: { table: [{ team_id: 'TOP', position: 1 }, { team_id: 'DOWN', position: 16 }] },
    obosligaen: { table: [{ team_id: 'UP', position: 1 }, { team_id: 'MID', position: 8 }] },
  };
  // OBOS-ligaen: DOWN from above first, then UP and MID by last season's
  // places; the two clubs from neither table share the 4th and 5th place.
  const rows = ['MID', 'NEW1', 'DOWN', 'NEW2', 'UP'].map((team_id, i) => ({ team_id, finished: i + 1 }));
  assert.deepEqual(scorecardLastSeason(rows, previous).map((row) => row.lastMiss), [1 - 3, 2 - 4.5, 3 - 1, 4 - 4.5, 5 - 2]);
  // Eliteserien: the club up from OBOS-ligaen goes after every club that stayed.
  const top = scorecardLastSeason([{ team_id: 'UP', finished: 1 }, { team_id: 'TOP', finished: 2 }], previous);
  assert.deepEqual(top.map((row) => row.lastMiss), [1 - 2, 2 - 1]);
});

test('every scorecard string exists in both languages', () => {
  assertBothLanguages([
    'model.accuracy.title', 'model.accuracy.desc', 'accuracy.division', 'accuracy.table', 'accuracy.tableLead', 'accuracy.matches',
    'accuracy.matchesLead', 'scorecard.loading', 'scorecard.empty', 'scorecard.aria',
    'scorecard.x', 'scorecard.y', 'scorecard.tip', 'scorecard.fact.hits', 'scorecard.fact.hitsText',
    'scorecard.fact.miss', 'scorecard.fact.missText', 'scorecard.fact.best', 'scorecard.fact.bestText', 'scorecard.fact.over',
    'scorecard.fact.under', 'scorecard.fact.movedText', 'scorecard.cellTip', 'scorecard.pick', 'scorecard.season',
    'scorecard.seasonFirst', 'scorecard.fact.last', 'scorecard.fact.lastText', 'scorecard.fact.missLast',
  ]);
});

test('calibration pools the bins at the top of the range', () => {
  const bins = [
    { lo: 0.6, hi: 0.7, n: 10, predicted: 0.65, observed: 0.6 },
    { lo: 0.7, hi: 0.8, n: 30, predicted: 0.74, observed: 0.8 },
    { lo: 0.8, hi: 0.9, n: 10, predicted: 0.84, observed: 0.9 },
  ];
  const top = calibrationPool(bins, 0.7);
  assert.equal(top.n, 40);
  assert.ok(Math.abs(top.predicted - 0.765) < 1e-12 && Math.abs(top.observed - 0.825) < 1e-12);
  assert.equal(calibrationPool(bins, 0.95), null);
});

test('the calibration band is the 95 % Wilson interval, inside 0-1', () => {
  const [low, high] = calibrationInterval(0.5, 100);
  assert.ok(Math.abs(low - 0.4038) < 1e-4 && Math.abs(high - 0.5962) < 1e-4);
  const [zeroLow, zeroHigh] = calibrationInterval(0, 18);
  assert.equal(zeroLow, 0);
  assert.ok(zeroHigh > 0.15 && zeroHigh < 0.2);
  assert.equal(calibrationInterval(1, 5)[1], 1);
});

test('every calibration string exists in both languages', () => {
  assertBothLanguages(['playoff.fixture.kickoff']);
  assertBothLanguages(['table.xpMean']);
  assertBothLanguages([
    'calib.loading', 'calib.empty', 'calib.aria',
    'calib.x', 'calib.y', 'calib.tip', 'calib.model', 'calib.elo',
    'calib.tableCaption', 'calib.fact.error',
    'calib.fact.errorText', 'calib.fact.favourites', 'calib.fact.favouritesText',
    'calib.note',
  ]);
});

test('each calibration panel takes the same range on both axes, out to the next 10 %', () => {
  // Draws: chances 17-33 %, the band a little wider; the range snaps to tenths.
  const draws = [{ predicted: 0.17, observed: 0.18, n: 400 }, { predicted: 0.33, observed: 0.31, n: 200 }];
  assert.deepEqual(calibrationRange(draws), [0.1, 0.4]);
  // An exact tenth stays put, and the range never leaves 0-1.
  assert.deepEqual(calibrationRange([{ predicted: 0.2, observed: 0.25, n: 1e9 }, { predicted: 0.95, observed: 0.99, n: 60 }]), [0.2, 1]);
});

test('the version history measures each version against base rates and labels it short', () => {
  assert.ok(Math.abs(versionSkill(1.0, 1.0620) - (100 * (1 - 1 / 1.062))) < 1e-12);
  assert.equal(versionSkill(1.062, 1.062), 0);
  assert.deepEqual(['v1.0', 'v3.1', 'v8.0', 'v8.1', 'elo-v12.0'].map(versionShort), ['v1', 'v3.1', 'v8', 'v8.1', 'v12']);
});

test('every version-history string exists in both languages', () => {
  assertBothLanguages([
    // versions.es is 'Eliteserien' in both languages, so it is left out here.
    'accuracy.versions', 'accuracy.versionsLead', 'accuracy.scope', 'accuracy.jumpAria',
    'accuracy.jump.versions', 'accuracy.jump.matches', 'accuracy.jump.record', 'accuracy.jump.table',
    'accuracy.record', 'accuracy.recordLead', 'record.tally', 'record.verdict.behind', 'record.verdict.ahead', 'record.verdict.open', 'record.gap', 'record.season', 'record.matches', 'record.model', 'record.close', 'record.all', 'record.how', 'record.betTitle', 'record.betText', 'record.published', 'record.publishedText', 'record.few', 'record.better', 'record.worse', 'record.misses', 'record.examples', 'record.odds', 'record.advice',
    'model.kpi.gap', 'model.kpi.gapSub', 'model.kpi.nt', // ntSub is the same in both
    'model.step2.spec', 'model.kpi.skill', 'model.kpi.skillSub',
    'model.kpi.calib', 'model.kpi.calibSub',
    'model.group.elo', 'model.group.goals', 'model.group.sim',
    'calib.guide', 'calib.skill', 'calib.glossary',
    'scorecard.legend.band', 'scorecard.legend.exact', 'scorecard.legend.last',
    'versions.empty', 'versions.all', 'versions.xgAll', 'versions.xgAllShort',
    'versions.aria', 'versions.y', 'versions.x',
    'versions.tipAll', 'versions.tipXgAll', 'versions.tipEs', 'versions.xg', 'versions.tipXg',
    'versions.fact.xg', 'versions.fact.xgText',
    'versions.tipStep', 'versions.tipStepNoT', 'versions.note', 'versions.fact.skill', 'versions.fact.skillText',
    'versions.fact.step', 'versions.fact.stepText', 'versions.fact.stepTextNoT',
    ...['v1.0', 'v1.1', 'v1.2', 'v1.3', 'v1.4', 'v2.0', 'v2.1', 'v2.2', 'v2.3', 'v3.0', 'v3.1', 'v3.2',
      'v4.0', 'v5.0', 'v5.1', 'v5.2', 'v5.3', 'v5.4', 'v6.0', 'v7.0', 'v8.0', 'v8.1', 'v9.0'].map((v) => `versions.v.${v}`),
  ]);
});

/* The model page (public/model.html) repeats the model's arithmetic in
   public/model.js for its figures. These pin it to the Python model's own
   numbers (src/elitetracker/model), so the page can't drift from the code. */
const pageSrc = fs.readFileSync(`${__dirname}/../public/model.js`, 'utf8');
const pagePick = (name) => {
  const start = pageSrc.indexOf(`function ${name}(`);
  return pageSrc.slice(start, pageSrc.indexOf('\n}', start) + 2);
};
const curve = require('../public/elo-curve.js');
const pageMath = new Function('expectedScore', 'eloOdds', `
  ${pageSrc.match(/^const (FILTER|GOAL_CAP) = .*;$/gm).join('\n')}
  ${['ratingChange', 'poisson', 'lowScore', 'scoreGrid', 'outcomeOf',
    'gridOdds', 'blendOdds', 'scorelines', 'pressure', 'tiltForStakes'].map(pagePick).join('\n')}
  return { eloOdds, ratingChange, scoreGrid, gridOdds, blendOdds, scorelines, pressure, tiltForStakes };
`)(curve.expectedScore, curve.eloOdds);
const RATING = { xg: 0.75, points: 257 };
const near = (actual, expected) => {
  for (const [i, value] of [expected].flat().entries()) {
    assert.ok(Math.abs([actual].flat()[i] - value) < 1e-6, `${[actual].flat()[i]} != ${value}`);
  }
};

test('the model page prices a match the way model.probabilities does', () => {
  for (const [gap, odds] of GOLDEN.page.elo) near(pageMath.eloOdds(gap, GOLDEN.page.config), odds);
});

test('the model page moves a rating the way model.europe_rating does', () => {
  // Divisions.play for two clubs each with half of the page's doubt, with its goals and home edge.
  const change = (...match) => pageMath.ratingChange(...match, RATING).total;
  near(change(1600, 1600, 1, 0, 0.5, 1.9), -9.360000);          // lucky: outplayed at home
  near(change(1600, 1600, 1, 0, null, null), 1.787308);
  near(change(1700, 1550, 3, 0, 2.8, 0.4), 7.954788);
  near(change(1500, 1750, 2, 1, 1.6, 1.2), 12.295463);
  near(change(1600, 1600, 9, 0, 7, 0.2), 30.128803);            // the surprise is cut off
  const { parts, total } = pageMath.ratingChange(1600, 1600, 1, 0, 0.5, 1.9, RATING);
  near(parts[0] + parts[1], total);
});

test('the model page builds the score grid and the blend the way model.attack_defence does', () => {
  const { grid: g, blend: b } = GOLDEN.page;
  const grid = pageMath.scoreGrid(...g.rates);
  near(pageMath.gridOdds(grid), g.odds);
  near([grid[0][0], grid[1][1]], [g['0-0'], g['1-1']]);
  const blended = pageMath.blendOdds(pageMath.eloOdds(b.gap, GOLDEN.page.config), pageMath.gridOdds(grid), b.weight);
  near(blended, b.odds);
  const cells = pageMath.scorelines(grid, blended);
  near([cells[1][1], cells[1][0], cells[2][1]], [b['1-1'], b['1-0'], b['2-1']]);
});

test('the model page prices a match carrying table stakes the way pricing does', () => {
  const s = GOLDEN.page.stakes;
  const [lam, mu] = pageMath.tiltForStakes(s.rates, s.stakes_elo, s.model);
  const elo = pageMath.eloOdds(s.gap + s.stakes_elo, GOLDEN.page.config);
  near(pageMath.blendOdds(elo, pageMath.gridOdds(pageMath.scoreGrid(lam, mu, s.rho)), s.weight), s.odds);
  // No stakes: the rates stand.
  assert.deepEqual(pageMath.tiltForStakes(s.rates, 0, s.model), s.rates);
  assert.deepEqual(pageMath.tiltForStakes(s.rates, 12, undefined), s.rates);
});

test('the model page weighs table stakes the way model.stakes does', () => {
  for (const [d, left, tau, power, p] of GOLDEN.page.pressure) near(pageMath.pressure(d, left, tau, power), p);
});

const ELITE_BANDS = [
  { label: 'Champions', first: 1, last: 1, tone: 'champion' },
  { label: 'Champions League qualification', first: 1, last: 2, tone: 'top' },
  { label: 'Conference League qualification', first: 3, last: 4, tone: 'europe' },
  { label: 'Relegation play-off', first: 14, last: 14, tone: 'playoff' },
  { label: 'Relegation', first: 15, last: 16, tone: 'relegation' },
];
const OBOS_BANDS = [
  { label: 'Champions', first: 1, last: 1, tone: 'champion' },
  { label: 'Promotion', first: 1, last: 2, tone: 'top' },
  { label: 'Promotion play-off', first: 3, last: 6, tone: 'playoff' },
  { label: 'Relegation play-off', first: 14, last: 14, tone: 'playoff' },
  { label: 'Relegation', first: 15, last: 16, tone: 'relegation' },
];
const evenRow = (extra = {}) => ({ position_probabilities: Array.from({ length: 16 }, () => 1 / 16), ...extra });
const sumOf = (segments) => segments.reduce((total, segment) => total + segment.p, 0);

test('a season bar splits the places by their tightest band and sums to one', () => {
  const segments = seasonOutcomes(evenRow(), ELITE_BANDS, 'eliteserien');
  assert.deepEqual(segments.map((s) => s.key), [
    'Champions', 'Champions League qualification', 'Conference League qualification', 'mid', 'Relegation play-off', 'Relegation',
  ]);
  assert.ok(Math.abs(sumOf(segments) - 1) < 1e-12);
  assert.ok(Math.abs(segments[0].p - 1 / 16) < 1e-12);
});

test('the bar ends on the figures in the same row once the play-offs are known', () => {
  // Eliteserien: the 14th place's runs that end in relegation join the drop.
  const elite = evenRow({ relegation_probability: 0.15 });
  const eliteSegments = seasonOutcomes(elite, ELITE_BANDS, 'eliteserien');
  assert.ok(Math.abs(sumOf(eliteSegments) - 1) < 1e-12);
  const down = eliteSegments.filter((s) => s.band && s.band.tone === 'relegation' || (s.hatch && s.band.tone === 'playoff'));
  assert.ok(Math.abs(sumOf(down) - 0.15) < 1e-12);
  assert.ok(eliteSegments[eliteSegments.length - 1].key === 'Relegation' && eliteSegments.some((s) => s.hatch));
  // OBOS-ligaen: the promotion play-off adds to the places that go straight up.
  const obos = evenRow({ promotion_probability: 0.3, relegation_probability: 0.15 });
  const obosSegments = seasonOutcomes(obos, OBOS_BANDS, 'obosligaen');
  assert.ok(Math.abs(sumOf(obosSegments) - 1) < 1e-12);
  const up = obosSegments.filter((s) => s.key === 'Champions' || s.key === 'Promotion' || (s.hatch && s.band.first === 3));
  assert.ok(Math.abs(sumOf(up) - 0.3) < 1e-12);
});

test('a play-off result cannot take more than its own place offers', () => {
  const row = evenRow({ relegation_probability: 0.9 });
  const segments = seasonOutcomes(row, ELITE_BANDS, 'eliteserien');
  assert.ok(segments.every((s) => s.p > 0));
  assert.ok(Math.abs(sumOf(segments) - 1) < 1e-12);
  // An older report without the play-off fields keeps the play-off place whole.
  assert.ok(seasonOutcomes(evenRow(), ELITE_BANDS, 'eliteserien').some((s) => s.key === 'Relegation play-off' && !s.hatch));
});

const {
  RACE_MAX_FEATURED, spreadLabels, raceSeries, raceSwing, raceWeek, raceRounds,
  raceYMax, raceGroups, raceMatchesInWindow, raceCurvePath, raceSwingMatches,
  raceStatus, raceHighlights,
} = require('../public/app/explore-races.js');

const raceLayers = [
  { kind: 'pre', date: '2026-03-13', p: new Map([['A', [0.5, 0.3, 0.2]], ['B', [0.1, 0.2, 0.7]]]) },
  { kind: 'round', k: 1, date: '2026-03-20', p: new Map([['A', [0.6, 0.3, 0.1]], ['B', [0.1, 0.1, 0.8]]]) },
  { kind: 'round', k: 2, date: '2026-03-30', p: new Map([['A', [0.9, 0.1, 0]], ['B', [0, 0.1, 0.9]]]) },
  { kind: 'now', date: '2026-04-02', p: new Map([['A', [0.95, 0.05, 0]], ['B', [0, 0.05, 0.95]]]) },
];
const raceTable = [{ team_id: 'A', team: 'A' }, { team_id: 'B', team: 'B' }];

test('race series sum a band at every layer', () => {
  const [a, b] = raceSeries(raceLayers, { first: 1, last: 2 }, raceTable);
  assert.deepEqual(a.values.map((v) => Math.round(v * 100) / 100), [0.8, 0.9, 1, 1]);
  assert.deepEqual(b.values.map((v) => Math.round(v * 100) / 100), [0.3, 0.2, 0.1, 0.05]);
});

test('the biggest swing is the largest move between neighbouring layers', () => {
  const series = raceSeries(raceLayers, { first: 1, last: 1 }, raceTable);
  const swing = raceSwing(series, raceLayers);
  assert.equal(swing.series.team, 'A');
  assert.equal(swing.index, 2);
  assert.ok(Math.abs(swing.change - 0.3) < 1e-12);
  assert.equal(swing.from.k, 1);
});

test('the week is measured from the last layer a week or more before the latest', () => {
  const series = raceSeries(raceLayers, { first: 1, last: 1 }, raceTable);
  // 2 April less seven days is 26 March: the round 1 layer (20 March) is the last on or before it.
  const week = raceWeek(series, raceLayers);
  assert.equal(week.since, '2026-03-20');
  assert.ok(Math.abs(week.changes[0].change - 0.35) < 1e-12);
  assert.equal(raceWeek(series, raceLayers.slice(0, 1)), null);
});

test('layers sit on a round axis: the pre-season at 0, a round at k, now after the last', () => {
  const report = { table: [{}, {}, {}, {}], model: { matches_played: 5 } };
  assert.deepEqual(raceRounds(raceLayers, report), [0, 1, 2, 2.5]);
  const early = { table: [{}, {}], model: { matches_played: 2 } };
  assert.deepEqual(raceRounds(raceLayers, early), [0, 1, 2, 2.25]);
});

test('end labels are spread at least a gap apart and kept inside the chart', () => {
  const out = spreadLabels([{ y: 50 }, { y: 51 }, { y: 52 }, { y: 200 }], 12, 10, 205);
  const ys = out.map((label) => label.y).sort((a, b) => a - b);
  for (let i = 1; i < ys.length; i += 1) assert.ok(ys[i] - ys[i - 1] >= 12 - 1e-9);
  assert.ok(ys[0] >= 10 && ys[ys.length - 1] <= 205);
});

test('the season bar and race-lines strings exist in both languages', () => {
  assertBothLanguages([
    'table.col.seasonEnd', 'seasonbar.mid', 'seasonbar.promotedPlayoff', 'seasonbar.relegatedPlayoff',
    'explore.races.title', 'explore.races.desc', 'races.empty', 'races.pre', 'races.pick', 'races.aria', 'races.none',
    'races.tip', 'races.week', 'races.fact.leader', 'races.fact.leaderText', 'races.fact.swing',
    'races.fact.swingText', 'races.fact.swingMatch', 'races.fact.swingMatches', 'races.fact.alive', 'races.fact.aliveText',
    'races.fact.riser', 'races.fact.riserText', 'races.fact.preFav', 'races.fact.preFavText',
    'races.fact.fade', 'races.fact.fadeText', 'races.showFallen', 'races.hideFallen',
    'races.status.open', 'races.status.likely', 'races.status.settled',
    'races.col.club', 'races.col.pre', 'races.col.peak', 'races.col.now', 'races.col.moveShort', 'races.col.season',
    'races.fallenGroup', 'races.openClub', 'races.focusHint', 'races.final', 'races.afterRound',
    'races.preFull', 'races.playoffNote', 'races.methodTitle', 'races.note',
  ]);
});

test('raceYMax scales the axis to the peak value', () => {
  assert.deepEqual(raceYMax([{ values: [0.1, 0.42] }]), { max: 0.5, ticks: [0, 0.1, 0.2, 0.3, 0.4, 0.5] });
  assert.deepEqual(raceYMax([{ values: [0.2, 0.68] }]), { max: 0.75, ticks: [0, 0.25, 0.5, 0.75] });
  assert.deepEqual(raceYMax([{ values: [0.2, 0.94] }]), { max: 1, ticks: [0, 0.25, 0.5, 0.75, 1] });
});

test('raceGroups splits active and fallen clubs and promotes challengers when settled', () => {
  const s = [
    { team_id: '1', team: 'A', values: [0.5, 1.0] },
    { team_id: '2', team: 'B', values: [0.4, 0.0] },
    { team_id: '3', team: 'C', values: [0.2, 0.0] },
    { team_id: '4', team: 'D', values: [0.08, 0.0] },
  ];
  const g = raceGroups(s, true);
  assert.equal(g.featured[0].series.team, 'A');
  assert.equal(g.featured[0].challenger, false);
  assert.ok(g.featured.some((f) => f.series.team === 'B' && f.challenger));
  assert.ok(g.featured.some((f) => f.series.team === 'C' && f.challenger));
  assert.deepEqual(g.fallen.map((x) => x.team), ['D']);
});

test('raceMatchesInWindow returns chronological matches in (from, to]', () => {
  const res = [
    { date: '2026-04-01', home_id: '1', away_id: '2', home: 'A', away: 'B', home_goals: 1, away_goals: 0 },
    { date: '2026-04-05', home_id: '3', away_id: '1', home: 'C', away: 'A', home_goals: 2, away_goals: 2 },
    { date: '2026-04-03', home_id: '1', away_id: '4', home: 'A', away: 'D', home_goals: 3, away_goals: 1 },
  ];
  const found = raceMatchesInWindow(res, '1', '2026-04-01', '2026-04-05');
  assert.deepEqual(found.map((m) => m.date), ['2026-04-03', '2026-04-05']);
});

test('raceStatus distinguishes open, likely, and settled races', () => {
  const band1 = { first: 1, last: 1 };
  assert.equal(raceStatus([{ values: [0.5, 0.96] }], band1, false), 'settled');
  assert.equal(raceStatus([{ values: [0.5, 0.85] }], band1, false), 'likely');
  assert.equal(raceStatus([{ values: [0.5, 0.60] }], band1, false), 'open');
  assert.equal(raceStatus([{ values: [0.5, 0.60] }], band1, true), 'settled');
});

test('raceHighlights finds swing with match, riser, and fade', () => {
  const series = [
    { team_id: 'A', team: 'A', values: [0.2, 0.3, 0.8, 0.85] },
    { team_id: 'B', team: 'B', values: [0.6, 0.7, 0.2, 0.1] },
  ];
  const results = [{ date: '2026-03-28', home_id: 'A', away_id: 'B', home: 'A', away: 'B', home_goals: 3, away_goals: 0 }];
  const items = raceHighlights(series, raceLayers, results, { first: 1, last: 1 });
  assert.equal(items.length, 3);
  assert.equal(items[0].kind, 'swing');
  assert.equal(items[0].matches.length, 1);
  assert.equal(items[1].kind, 'riser');
  assert.equal(items[1].team, 'A');
  assert.equal(items[2].kind, 'fade');
  assert.equal(items[2].team, 'B');
});

test('raceCurvePath smooths without overshooting segment bounds', () => {
  assert.equal(raceCurvePath([]), '');
  const pts = [[0, 100], [40, 0], [80, 0], [120, 80]];
  const d = raceCurvePath(pts);
  assert.ok(d.startsWith('M0.0,100.0 C'));
  assert.ok(d.endsWith('120.0,80.0'));
  const cubics = [...d.matchAll(/C([\d.-]+),([\d.-]+) ([\d.-]+),([\d.-]+) ([\d.-]+),([\d.-]+)/g)];
  assert.equal(cubics.length, 3);
  cubics.forEach((m, i) => {
    const lo = Math.min(pts[i][1], pts[i + 1][1]);
    const hi = Math.max(pts[i][1], pts[i + 1][1]);
    const cp1y = Number(m[2]);
    const cp2y = Number(m[4]);
    assert.ok(cp1y >= lo - 0.15 && cp1y <= hi + 0.15, `seg ${i} cp1y=${cp1y} outside [${lo},${hi}]`);
    assert.ok(cp2y >= lo - 0.15 && cp2y <= hi + 0.15, `seg ${i} cp2y=${cp2y} outside [${lo},${hi}]`);
  });
});

test('raceSwingMatches includes major counter-moving rivals and deduplicates clashes', () => {
  const series = [
    { team_id: '1', team: 'A', values: [0.3, 0.53] },
    { team_id: '2', team: 'B', values: [0.4, 0.22] },
    { team_id: '3', team: 'C', values: [0.25, 0.23] },
  ];
  const swing = { series: series[0], index: 1, change: 0.23, from: { date: '2026-10-25' }, to: { date: '2026-11-01' } };
  const results = [
    { match_id: '10', date: '2026-11-01', home_id: '4', away_id: '1', home: 'D', away: 'A', home_goals: 0, away_goals: 1 },
    { match_id: '11', date: '2026-11-01', home_id: '5', away_id: '2', home: 'E', away: 'B', home_goals: 3, away_goals: 2 },
    { match_id: '12', date: '2026-11-01', home_id: '3', away_id: '6', home: 'C', away: 'F', home_goals: 1, away_goals: 1 },
  ];
  const ms = raceSwingMatches(series, swing, results);
  assert.deepEqual(ms.map((m) => m.match_id), ['10', '11']);
});

test('the goals column sorts by goals for, then goals against, then position', () => {
  const rows = [
    { team: 'A', position: 1, goals_for: 30, goals_against: 20 },
    { team: 'B', position: 2, goals_for: 40, goals_against: 25 },
    { team: 'C', position: 3, goals_for: 40, goals_against: 15 },
    { team: 'D', position: 4, goals_for: 40, goals_against: 15 },
  ];
  // Best first: most scored, then fewest conceded, then table order.
  assert.deepEqual(sortedStandings(rows, { key: 'goals_for', dir: -1 }).map((r) => r.team), ['C', 'D', 'B', 'A']);
  // Worst first is the exact reverse for the figures (and position keeps equal clubs in table order).
  assert.deepEqual(sortedStandings(rows, { key: 'goals_for', dir: 1 }).map((r) => r.team), ['A', 'B', 'C', 'D']);
  // The projected goals work the same way.
  const projected = rows.map((r) => ({ ...r, expected_goals_for: r.goals_for, expected_goals_against: r.goals_against }));
  assert.deepEqual(sortedStandings(projected, { key: 'expected_goals_for', dir: -1 }).map((r) => r.team), ['C', 'D', 'B', 'A']);
});

/* The what-if page: the season simulation in public/season-sim.js (which the
   page runs in a worker) and the pure helpers around it in explore-whatif.js. */
const shiftedChances = sim.shiftedChances;

// Three clubs, one fixture between A and B; C is far clear of both.
const flat = (n) => Array.from({ length: 9 }, () => Array(9).fill(1 / 81));
const league = (fixed, replacements) => ({
  count: 3, sims: 4000, seed: 11, sd: 0.2,
  points: [10, 10, 100], gf: [10, 10, 50], ga: [10, 10, 5],
  fixtures: [{ home: 0, away: 1, win: 0.4, draw: 0.3, grid: flat() }],
  fixed: [fixed], replacements,
});

test('the same seed gives the same runs', () => {
  const a = sim.simulateSeason(league(null));
  const b = sim.simulateSeason(league(null));
  assert.deepEqual(Array.from(a.counts), Array.from(b.counts));
});

test('a locked fixture always takes its score', () => {
  const run = sim.simulateSeason(league([3, 0]));
  // A wins 3-0 in every run: A is 2nd, B 3rd, 4000 times.
  assert.equal(run.counts[0 * 3 + 1], 4000);
  assert.equal(run.counts[1 * 3 + 2], 4000);
  assert.equal(run.totals[0] / 4000, 13);
});

test('a club the lock cannot touch moves by exactly zero', () => {
  const base = sim.simulateSeason(league(null));
  const locked = sim.simulateSeason(league([0, 2]));
  assert.equal(base.counts[2 * 3 + 0], 4000);
  assert.equal(locked.counts[2 * 3 + 0], 4000);
  const moved = shiftedChances([[0, 0.5, 0.5], [0, 0.5, 0.5], [1, 0, 0]], base, locked, 4000, 3);
  assert.deepEqual(moved[2], [1, 0, 0]);
  moved.forEach((row) => assert.ok(Math.abs(row.reduce((a, b) => a + b, 0) - 1) < 1e-12));
});

test('a lock that settles a club\'s finish shows it as exactly certain, whatever was published', () => {
  // A wins 3-0 in every run: A is 2nd in all 4000, whatever the published chances (a
  // run of its own, so a few tenths of a point sit in places the lock rules out).
  const base = sim.simulateSeason(league(null));
  const locked = sim.simulateSeason(league([3, 0]));
  assert.equal(locked.counts[0 * 3 + 1], 4000);
  const published = [[0.002, 0.97, 0.028], [0.1, 0.05, 0.85], [0.898, 0, 0.102]];
  const moved = shiftedChances(published, base, locked, 4000, 3);
  assert.deepEqual(moved[0], [0, 1, 0]);
  moved.forEach((row) => assert.ok(Math.abs(row.reduce((a, b) => a + b, 0) - 1) < 1e-12));
});

test('a place only the as-played run gave a club is out once a lock rules it out', () => {
  const base = sim.simulateSeason(league(null));
  const locked = sim.simulateSeason(league([3, 0]));
  // B finishes 3rd in every locked run; the as-played run had it 2nd and 3rd.
  const moved = shiftedChances([[0.1, 0.8, 0.1], [0.05, 0.1, 0.85], [0.85, 0.1, 0.05]], base, locked, 4000, 3);
  assert.equal(moved[1][0] + moved[1][1], 0);
  assert.equal(moved[1][2], 1);
});

test('nothing locked returns the published chances untouched', () => {
  const run = sim.simulateSeason(league(null));
  const published = [[0.1, 0.4, 0.5], [0.2, 0.3, 0.5], [0.6, 0.3, 0.1]];
  const same = shiftedChances(published, run, run, 4000, 3);
  published.forEach((row, i) => row.forEach((p, j) => assert.ok(Math.abs(p - same[i][j]) < 1e-12)));
});

test('a locked past result swaps the real score for the new one', () => {
  const table = { points: [3, 0, 7], gf: [2, 1, 4], ga: [1, 2, 3] };
  // A beat B 2-1; make it 0-1.
  const now = sim.replaceResults(table, [{ home: 0, away: 1, was: [2, 1], now: [0, 1] }]);
  assert.deepEqual(now.points, [0, 3, 7]);
  assert.deepEqual(now.gf, [0, 1, 4]);
  assert.deepEqual(now.ga, [1, 0, 3]);
  // Through the simulation the swap shows up in the final points.
  const run = sim.simulateSeason({ ...league([0, 0]), points: [3, 0, 100], replacements: [{ home: 0, away: 1, was: [2, 1], now: [0, 1] }] });
  assert.equal(run.totals[0] / 4000, 1);
  assert.equal(run.totals[1] / 4000, 4);
});

test('the outcome tables hold each outcome\'s own cells and end on 1', () => {
  const { cells, cum } = sim.outcomeTables(flat());
  assert.ok(cells[0].every((_, i) => i % 2 || cells[0][i] > cells[0][i + 1]));
  assert.ok(cells[1].every((_, i) => i % 2 || cells[1][i] === cells[1][i + 1]));
  cum.forEach((row) => assert.equal(row[row.length - 1], 1));
});

/* The finish grid's "how it happens" popup: the recorded runs and what
   `scenarioAnalysis` reads from them. */
test('recording the runs does not change them', () => {
  const plain = sim.simulateSeason(league(null));
  const kept = sim.simulateSeason({ ...league(null), record: true });
  assert.deepEqual(Array.from(kept.counts), Array.from(plain.counts));
  assert.equal(plain.runs, null);
  const { runs } = kept;
  assert.equal(runs.scores.length, 4000 * 1);
  // A club's finishing places over the runs are its counts.
  for (let club = 0; club < 3; club += 1) {
    for (let place = 0; place < 3; place += 1) {
      let seen = 0;
      for (let r = 0; r < 4000; r += 1) if (runs.places[r * 3 + club] === place) seen += 1;
      assert.equal(seen, kept.counts[club * 3 + place]);
    }
  }
});

test('the analysis finds the result a finish hangs on, and the typical season shows it', () => {
  // C is clear; A is 2nd unless it loses to B, so that fixture is the whole story.
  const spec = league(null);
  const { runs } = sim.simulateSeason({ ...spec, record: true });
  const found = sim.scenarioAnalysis(spec, 0, 1, runs);
  assert.ok(found.enough);
  assert.deepEqual(found.own, [0]);
  assert.equal(found.hits, runs.sims * found.chance);
  // Without a loss: no run that ends this way has B winning, and the shares add up to 1.
  assert.equal(found.cond[2], 0);
  assert.ok(found.cond[2] < found.prior[2]);
  assert.ok(found.cond[0] > found.prior[0]);
  assert.ok(Math.abs(found.cond.reduce((a, b) => a + b, 0) - 1) < 1e-9);
  assert.ok(Math.abs(found.prior.reduce((a, b) => a + b, 0) - 1) < 1e-9);
  // The typical season is a real run of this finish: C first, A second, and A did not lose.
  assert.equal(found.typical.table[1].club, 0);
  assert.equal(found.typical.table[0].club, 2);
  assert.ok(found.typical.scores[0][0] >= found.typical.scores[0][1]);
});

test('the typical season has the highest odds among those that end this way', () => {
  // A is 2nd on a win or a draw against B; the season shown takes the likelier of the two.
  const spec = league(null);
  const { runs } = sim.simulateSeason({ ...spec, record: true });
  const found = sim.scenarioAnalysis(spec, 0, 1, runs);
  const [h, a] = found.typical.scores[0];
  const shown = h > a ? 0 : h === a ? 1 : 2;
  const possible = [0, 1, 2].filter((o) => found.cond[o] > 0);
  const likeliest = possible.reduce((best, o) => (found.prior[o] > found.prior[best] ? o : best), possible[0]);
  assert.equal(shown, likeliest);
});

test('the typical season is at least as likely as every recorded run that ends the same way', () => {
  // Three matches between the same pair: the season built keeps the finish and is no less likely than any recorded one.
  const spec = { ...league(null), fixtures: [0, 1, 2].map(() => ({ home: 0, away: 1, win: 0.5, draw: 0.3, grid: flat() })), fixed: [null, null, null] };
  const { runs } = sim.simulateSeason({ ...spec, record: true });
  const found = sim.scenarioAnalysis(spec, 0, 1, runs);
  assert.ok(found.enough);
  assert.equal(found.typical.table[1].club, 0);
  const odds = (outcomes) => outcomes.reduce((sum, o, f) => sum + Math.log(found.prior[f * 3 + o]), 0);
  const outcome = (s) => ((s >> 4) > (s & 15) ? 0 : (s >> 4) === (s & 15) ? 1 : 2);
  let best = -Infinity;
  for (let r = 0; r < runs.sims; r += 1) {
    if (runs.places[r * runs.count + 0] !== 1) continue;
    best = Math.max(best, odds([0, 1, 2].map((f) => outcome(runs.scores[r * runs.F + f]))));
  }
  const shown = odds(found.typical.scores.map(([h, a]) => (h > a ? 0 : h === a ? 1 : 2)));
  assert.ok(shown >= best - 1e-9);
});

test('a finish level on points is avoided by default, and taken when its penalty is off', () => {
  // B (index 0) and A (index 1) are level on points and goal difference, and both play C, far clear.
  // A is 2nd if it wins and B loses (23 %), or if both lose (34 %), but then they stay level on
  // points and the margins of the two defeats decide, which is a toss-up. Counting that chance, the
  // win is the likelier season; ignoring it, the double defeat is.
  const match = (home) => ({ home, away: 2, win: 0.4, draw: 0.02, grid: flat() });
  const spec = {
    ...league(null), points: [10, 10, 100], gf: [10, 10, 50], ga: [10, 10, 5],
    fixtures: [match(1), match(0)], fixed: [null, null],
  };
  const { runs } = sim.simulateSeason({ ...spec, record: true });
  const outcome = ([h, a]) => (h > a ? 0 : h === a ? 1 : 2);
  const counted = sim.scenarioAnalysis(spec, 1, 1, runs).typical;
  const ignored = sim.scenarioAnalysis(spec, 1, 1, runs, { tiePenalty: 0 }).typical;
  assert.deepEqual(counted.scores.map(outcome), [0, 2]);
  assert.deepEqual(ignored.scores.map(outcome), [2, 2]);
  // The chance it counts is the chance of the margins going A's way, about a half.
  assert.ok(ignored.finish > 0.3 && ignored.finish < 0.6, String(ignored.finish));
  assert.equal(counted.finish, 1);
});

test('the typical season asks only the goal difference the finish needs, spread over cheap scores', () => {
  // B (index 0) and A (index 1) are level on points, B two goals better off, and both play the same weak
  // club at home. A is 2nd only if its win beats B's by more than that. Big wins are rarer than small ones,
  // so the season shown has A ahead by one goal of difference and no more, and no 1–5-style score.
  const decay = Array.from({ length: 9 }, (_, i) => Array.from({ length: 9 }, (__, j) => 0.4 ** (i + j)));
  const total = decay.flat().reduce((a, b) => a + b, 0);
  const grid = decay.map((row) => row.map((v) => v / total));
  const spec = {
    count: 3, sims: 20000, seed: 5, sd: 0.2,
    points: [10, 10, 100], gf: [10, 10, 50], ga: [8, 10, 5],
    fixtures: [{ home: 1, away: 2, win: 0.9, draw: 0.05, grid }, { home: 0, away: 2, win: 0.9, draw: 0.05, grid }],
    fixed: [null, null],
  };
  const { runs } = sim.simulateSeason({ ...spec, record: true });
  const found = sim.scenarioAnalysis(spec, 1, 1, runs);
  assert.ok(found.enough);
  const [first, second] = found.typical.table;
  assert.equal(second.club, 1);
  assert.equal(first.club, 2);
  const third = found.typical.table[2];
  // At most one goal of difference to spare (level on difference is enough when A has scored more).
  const lead = second.goalDifference - third.goalDifference;
  assert.ok(lead >= 0 && lead <= 1, String(lead));
  // A's score is the cheapest way to get there: the biggest margin shown is not a blow-out.
  const margins = found.typical.scores.map(([h, a]) => Math.abs(h - a));
  assert.ok(Math.max(...margins) <= 3, margins.join());
});

test('the typical season is the likeliest way the results can go, checked against every season of small leagues', () => {
  // Four clubs, three matches, no strength shock, so every season's chance can be counted exactly.
  // For each club and place, the results of the season shown must be (nearly) as likely, with the
  // finish, as the likeliest any season could give.
  const fact = [1, 1, 2, 6, 24, 120, 720, 5040, 40320];
  const poisson = (lam, mu) => {
    const g = fact.map((_, i) => fact.map((__, j) => Math.exp(-lam) * lam ** i / fact[i] * Math.exp(-mu) * mu ** j / fact[j]));
    const total = g.flat().reduce((a, b) => a + b, 0);
    return g.map((row) => row.map((v) => v / total));
  };
  const result = (h, a) => (h > a ? 0 : h === a ? 1 : 2);
  let seed = 4242;
  const rnd = () => { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; return seed / 4294967296; };
  const pairs = [[0, 1], [2, 3], [0, 2]];
  let checked = 0;
  for (let trial = 0; trial < 24; trial += 1) {
    const fixtures = pairs.map(([home, away]) => {
      const grid = poisson(0.8 + rnd() * 1.2, 0.6 + rnd());
      let win = 0;
      let draw = 0;
      grid.forEach((row, i) => row.forEach((p, j) => { if (i > j) win += p; else if (i === j) draw += p; }));
      return { home, away, win, draw, grid };
    });
    const spec = {
      count: 4, sims: 40000, seed: 1 + trial, sd: 0,
      points: Array.from({ length: 4 }, () => 10 + Math.floor(rnd() * 4)),
      gf: Array.from({ length: 4 }, () => 20 + Math.floor(rnd() * 4)),
      ga: Array.from({ length: 4 }, () => 20 + Math.floor(rnd() * 4)),
      fixtures, fixed: [null, null, null],
    };
    const club = Math.floor(rnd() * 4);
    const place = Math.floor(rnd() * 4);
    const cells = fixtures.map((fixture) => {
      const list = [];
      fixture.grid.forEach((row, i) => row.forEach((p, j) => { if (p > 2e-4) list.push([i, j, p]); }));
      return list;
    });
    const standing = (picked) => {
      const pt = spec.points.slice();
      const g = spec.gf.slice();
      const a = spec.ga.slice();
      picked.forEach(([h, x], f) => {
        const [H, A] = pairs[f];
        pt[H] += h > x ? 3 : h === x ? 1 : 0; pt[A] += x > h ? 3 : h === x ? 1 : 0;
        g[H] += h; a[H] += x; g[A] += x; a[A] += h;
      });
      return [0, 1, 2, 3].sort((x, y) => pt[y] - pt[x] || (g[y] - a[y]) - (g[x] - a[x]) || g[y] - g[x] || x - y);
    };
    const byResults = new Map();
    for (const c0 of cells[0]) for (const c1 of cells[1]) for (const c2 of cells[2]) {
      if (standing([c0, c1, c2])[place] !== club) continue;
      const key = [c0, c1, c2].map(([h, a]) => result(h, a)).join('');
      byResults.set(key, (byResults.get(key) || 0) + c0[2] * c1[2] * c2[2]);
    }
    const best = Math.max(0, ...byResults.values());
    if (best < 0.01) continue;
    const { runs } = sim.simulateSeason({ ...spec, record: true });
    const found = sim.scenarioAnalysis(spec, club, place, runs);
    if (!found.enough) continue;
    checked += 1;
    const shown = found.typical.scores.map(([h, a]) => result(h, a)).join('');
    assert.equal(standing(found.typical.scores)[place], club);
    assert.ok((byResults.get(shown) || 0) >= 0.98 * best, `trial ${trial}: ${shown} is ${(byResults.get(shown) || 0) / best} of the best`);
  }
  assert.ok(checked >= 12, String(checked));
});

test('a season with many matches left still answers quickly, with the finish held', () => {
  // Eight clubs, every pair to play (28 matches), so the search cannot be run to the end in time:
  // it answers by the deadline with the best season found, flagged as not proven, and the club
  // still finishes where asked.
  const decay = Array.from({ length: 9 }, (_, i) => Array.from({ length: 9 }, (__, j) => 0.45 ** (i + j)));
  const total = decay.flat().reduce((a, b) => a + b, 0);
  const grid = decay.map((row) => row.map((v) => v / total));
  const fixtures = [];
  for (let home = 0; home < 8; home += 1) for (let away = home + 1; away < 8; away += 1) fixtures.push({ home, away, win: 0.42 + 0.01 * ((home + away) % 3), draw: 0.26, grid });
  const spec = {
    count: 8, sims: 3000, seed: 3, sd: 0.2,
    points: [20, 20, 19, 19, 18, 18, 17, 17], gf: Array(8).fill(30), ga: Array(8).fill(30),
    fixtures, fixed: fixtures.map(() => null),
  };
  const { runs } = sim.simulateSeason({ ...spec, record: true });
  const started = Date.now();
  const found = sim.scenarioAnalysis(spec, 3, 4, runs, { deadline: 300 });
  assert.ok(Date.now() - started < 4000, String(Date.now() - started));
  assert.ok(found.enough);
  assert.equal(found.typical.table[4].club, 3);
  assert.equal(found.typical.scores.length, fixtures.length);
});

test('a finish that never happens, or always does, has nothing to explain', () => {
  const spec = league(null);
  const { runs } = sim.simulateSeason({ ...spec, record: true });
  assert.equal(sim.scenarioAnalysis(spec, 0, 0, runs).enough, false);
  assert.equal(sim.scenarioAnalysis(spec, 2, 0, runs).enough, false);
});

test('?lock= round-trips, and drops what the report does not have', () => {
  const locks = parseLocks('5105025:2-1,9:0-0,bad,7:3-');
  assert.deepEqual([...locks], [['5105025', [2, 1]], ['9', [0, 0]]]);
  const report = { results: [{ match_id: 9 }], fixtures: [{ match_id: 5105025 }] };
  assert.equal(lockParam(locks, report), '5105025:2-1,9:0-0');
  assert.equal(lockParam(locks, { results: [], fixtures: [{ match_id: 5105025 }] }), '5105025:2-1');
});

test('the swing is the chance that moved furthest', () => {
  const band = { first: 1, last: 1 };
  const rows = [
    { row: { team: 'A' }, bands: [{ band, before: 0.5, after: 0.52 }] },
    { row: { team: 'B' }, bands: [{ band, before: 0.3, after: 0.1 }] },
  ];
  assert.equal(whatIfSwing(rows).row.team, 'B');
  assert.equal(whatIfSwing([{ row: { team: 'A' }, bands: [{ band, before: 0.5, after: 0.5002 }] }]), null);
});

test('with nothing locked the rows are the published chances', () => {
  const report = {
    model: { simulations: 1000 },
    league: { bands: [{ first: 1, last: 2 }] },
    table: [{ team: 'A', expected_points: 60, position_probabilities: [0.6, 0.3, 0.1] }],
  };
  const [row] = whatIfRows(report, null);
  assert.equal(row.pointsAfter, 60);
  assert.ok(Math.abs(row.bands[0].after - 0.9) < 1e-12 && row.bands[0].after === row.bands[0].before);
});

test('what-if points are the mean plus a difference of means, not the median', () => {
  const report = {
    model: { simulations: 1000 },
    league: { bands: [{ first: 1, last: 2 }] },
    table: [{ team: 'A', expected_points: 60, mean_points: 59.4, position_probabilities: [0.6, 0.3, 0.1] }],
  };
  const [none] = whatIfRows(report, null);
  assert.equal(none.pointsBefore, 59.4);
  assert.equal(none.shownDigits, 1);
  const [moved] = whatIfRows(report, { baseline: { totals: [60000], counts: [] }, scenario: { totals: [62500], counts: [] } });
  assert.ok(Math.abs(moved.pointsAfter - 61.9) < 1e-9 && moved.pointsBefore === 59.4);
  // An older report has only the median.
  const [old] = whatIfRows({ ...report, table: [{ ...report.table[0], mean_points: undefined }] }, null);
  assert.equal(old.pointsBefore, 60);
  assert.equal(old.shownDigits, 0);
});

/* Re-rating: the port of the rating filter and the attack/defence update, held to
   what the Python model makes of the same season (tests/test_rerate.py writes
   the golden file; its payload is what the report carries as `rerate`). */
const RERATE = JSON.parse(fs.readFileSync(`${__dirname}/fixtures/rerate.json`, 'utf8'));
const close = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, `${a} vs ${b}`);
const sameRatings = (got, want) => {
  Object.entries(want.ratings).forEach(([team, rating]) => close(got.ratings[team], rating));
  Object.entries(want.teams).forEach(([team, values]) => values.forEach((v, i) => close(got.teams[team][i], v)));
};

test('replaying the season as played gives the ratings the model made', () => {
  sameRatings(sim.rerateSeason(RERATE.payload, new Map(), []), RERATE.expected.as_played);
});

test('a changed result and a fixture taken as played re-rate as the model does', () => {
  const { changed, appended } = RERATE.edits;
  const got = sim.rerateSeason(RERATE.payload, new Map(Object.entries(changed)), appended);
  sameRatings(got, RERATE.expected.edited);
  // And it is a different season: the clubs in those matches moved.
  const before = sim.rerateSeason(RERATE.payload, new Map(), []);
  assert.ok(Object.keys(got.ratings).some((team) => Math.abs(got.ratings[team] - before.ratings[team]) > 1));
});

test('the keeping windows are used, not skipped', () => {
  // Every club has a full window in the golden season, so keeping is not 0.
  const { teams } = sim.rerateSeason(RERATE.payload, new Map(), []);
  assert.ok(Object.values(teams).some((t) => Math.abs(t[3]) > 1e-6));
});

/* The tags on a fixture card: what moved its odds beyond the ratings. */
test('a fixture card names the surface edge and table pressure that moved its odds', () => {
  setLang('en');
  const game = { home: 'Brann', away: 'Viking', surface_elo: 20, stakes_elo: -21.4 };
  assert.deepEqual(fixtureModifiers(game), ['Surface edge for Brann: +20 points', 'Table pressure for Viking: +21 points']);
  setLang('no');
  assert.deepEqual(fixtureModifiers(game), ['Underlagsfordel for Brann: +20 poeng', 'Tabellpress for Viking: +21 poeng']);
  // Nothing moved, or an older report without the terms: no tags.
  assert.deepEqual(fixtureModifiers({ home: 'A', away: 'B' }), []);
  setLang('en');
});

/* Rival watch: a rival match's entry in words. */
test('a rival match says what each result does to the club', () => {
  const entry = { home: 'Brann', away: 'Viking', p_baseline: 0.31, helps: 'home', p_helps: 0.42, hurts: 'away', p_hurts: 0.12 };
  setLang('en');
  assert.deepEqual(rivalCopy(entry), { main: 'Brann – Viking', sub: '31% → 42% with a home win, 12% with an away win' });
  setLang('no');
  assert.equal(rivalCopy(entry).sub, `31${NBSP}% → 42${NBSP}% ved hjemmeseier, 12${NBSP}% ved borteseier`);
  setLang('en');
});

test('the model card strings added with elo-v17.0 exist in both languages', () => {
  assertBothLanguages(['model.stakesScope', 'model.stakesScopeValue', 'model.tiebreak', 'model.tiebreakValue',
    'model.expectedPoints', 'model.expectedPointsValue']);
});

/* The head-to-head meetings come as a compact file the Compare page expands. */
test('head-to-head meetings expand to what the Compare page reads', () => {
  const short = (name) => name.replace('Fotballklubb', 'FK');
  const meetings = expandH2h({
    names: ['A Fotballklubb', 'B'],
    matches: { 'a\tb': [['2020-05-01', 2020, 'a', 'b', 2, 1, 0, 1, 'm1', 5], ['2021-05-01', 2021, 'b', 'a', 0, 0, 1, 0, 'm2', 6]] },
  }, short);
  assert.deepEqual(meetings['a\tb'][0], {
    date: '2020-05-01', season: 2020, home_id: 'a', away_id: 'b', home_goals: 2, away_goals: 1, home: 'A FK', away: 'B', match_id: 'm1', round: 5,
  });
  assert.equal(meetings['a\tb'][1].home, 'B');
  assert.deepEqual(expandH2h({}, short), {});
});

test('the search finds every season: older ones lower, a season written first and its neighbours after', () => {
  const { searchData, searchMatches, searchRounds, searchWords } = require('../public/app/search.js');
  const kept = { state: globalThis.state, findMatch: globalThis.findMatch, localeDate: globalThis.localeDate, clubCode: globalThis.clubCode, roundPath: globalThis.roundPath };
  const game = (year, id, home, away) => ({ match_id: id, season: year, date: `${year}-05-16`, round: 5, home, away, home_id: home, away_id: away, home_goals: 1, away_goals: 0 });
  const past = [];
  for (let year = 2015; year <= 2026; year += 1) past.push(game(year, `h${year}`, 'Brann', 'Viking'), game(year, `o${year}`, 'Molde', 'Brann'));
  Object.assign(globalThis, {
    state: { h2h: { a: past } }, findMatch: () => null, localeDate: () => 'en-GB', clubCode: (name) => name.slice(0, 3), roundPath: (league, season, round) => `${league}/${season}/${round}`,
  });
  const coming = { ...game(2027, 'n2027', 'Viking', 'Brann'), home_goals: null, away_goals: null };
  searchData.reports.set(2027, { eliteserien: { fixtures: [coming], results: [] } });
  searchData.reports.set(2026, { eliteserien: { fixtures: [], results: [past.at(-2), past.at(-1)] } });
  const ids = (text) => searchMatches(searchWords(text)).map((row) => row.href.split('/')[3]);
  try {
    assert.deepEqual(ids('brann viking'), ['n2027', 'h2026', 'h2025', 'h2024', 'h2023', 'h2022', 'h2021', 'h2020']);   // 2026 once, though both files have it
    assert.deepEqual(ids('brann viking 2019'), ['h2019', 'h2020', 'h2018']);
    assert.deepEqual(ids('2019 molde'), ['o2019', 'o2020', 'o2018']);
    assert.deepEqual(ids('viking 2027'), ['n2027', 'h2026']);
    assert.deepEqual(ids('viking 16 may 2016 round 5'), ['h2016', 'h2017', 'h2015']);
    assert.deepEqual(ids('viking 2001'), []);
    assert.deepEqual(searchRounds(searchWords('round 5')).map((row) => row.href), ['eliteserien/2027/5', 'eliteserien/2026/5']);
    assert.deepEqual(searchRounds(searchWords('round 5 2026')).map((row) => row.href), ['eliteserien/2026/5']);
    assert.deepEqual(searchRounds(searchWords('2026')), []);
  } finally {
    Object.assign(globalThis, kept);
  }
});

test('a rival match draws its three results as the decisive matches do', () => {
  const entry = { p_home_win: 0.42, p_draw: 0.3, p_away_win: 0.12 };
  assert.deepEqual(rivalResults(entry), [
    { key: 'win', value: 0.42 }, { key: 'draw', value: 0.3 }, { key: 'loss', value: 0.12 },
  ]);
  // A thin draw branch leaves the draw's pin out, as a decisive match's does.
  assert.deepEqual(rivalResults({ ...entry, p_draw: null }).map((result) => result.key), ['win', 'loss']);
});

test('the rival-watch strings exist in both languages', () => {
  assertBothLanguages(['rival.title', 'rival.line', 'rival.home', 'rival.draw', 'rival.away']);
});

test('the fixture-card tag strings exist in both languages', () => {
  assertBothLanguages(['fixture.surfaceTag', 'fixture.stakesTag', 'fixture.lineupTag']);
  assertBothLanguages(['model.lineup', 'model.lineupValue', 'model.lineupScope', 'model.lineupScopeValue']);
});

/* A fixture's card odds: the published ones, moved by the re-rating's ratio. */

test('a fixture the re-rating did not move shows its published odds', () => {
  const game = { home_id: 'A', away_id: 'B', home_win: 0.2, draw: 0.25, away_win: 0.55 };
  const odds = matchOdds(MODEL, 1500, 1500);
  const base = { win: 0.3, draw: 0.3, odds, model: MODEL };
  const shown = whatIfShown(game, base, null);
  assert.ok(Math.abs(shown.home_win - 0.2) < 1e-12 && Math.abs(shown.away_win - 0.55) < 1e-12);
  assert.equal(shown.scorelines.length, 4);
  // The likeliest score is of the likeliest result: an away win here.
  assert.ok(shown.likeliest[1] > shown.likeliest[0]);
});

test('a home side priced up by the re-rating gains the same share on the card', () => {
  const game = { home_id: 'A', away_id: 'B', home_win: 0.2, draw: 0.25, away_win: 0.55 };
  const odds = matchOdds(MODEL, 1500, 1500);
  const base = { win: 0.3, draw: 0.3, odds, model: MODEL };
  const shown = whatIfShown(game, base, { win: 0.45, draw: 0.28, odds, model: MODEL });
  assert.ok(shown.home_win > 0.2 && shown.away_win < 0.55);
  assert.ok(Math.abs(shown.home_win + shown.draw + shown.away_win - 1) < 1e-12);
});

test('the clubs\' recent play moves the what-if\'s matches up to its last day and none after', () => {
  const report = { model: { ...MODEL, box_share: { ...GOLDEN.app.box_share.model, until: '2026-06-01' } } };
  const at = (date) => ({ home: 0, away: 1, game: { home_id: 'A', away_id: 'B', home_rating: 1500, away_rating: 1500, date } });
  const [near, far] = whatIfPrice(report, { games: [at('2026-06-01'), at('2026-06-02')] }, null);
  const plain = blendOdds(MODEL, far.odds, 'A', 'B');
  assert.ok(Math.abs(far.win - plain.home_win) < 1e-12 && Math.abs(near.win - plain.home_win) > 1e-4);
});

/* Which locks a fixture is priced after: those of earlier weeks only. */

test('weeks start on Monday, in order as text', () => {
  assert.equal(weekStart('2026-11-21'), '2026-11-16'); // a Saturday
  assert.equal(weekStart('2026-11-22'), '2026-11-16'); // the Sunday ends the same week
  assert.equal(weekStart('2026-11-23'), '2026-11-23'); // a Monday starts the next
  assert.ok(weekStart('2026-12-31') < weekStart('2027-01-04'));
});

test('a locked fixture moves only the fixtures of later weeks', () => {
  const games = ['2026-11-21', '2026-11-22', '2026-11-28', '2026-11-29', '2026-12-05'].map((date) => ({ game: { date } }));
  // Nothing locked: every fixture at the published ratings.
  assert.deepEqual(whatIfStages(games, []), [0, 0, 0, 0, 0]);
  // A lock this Sunday leaves Saturday's match, and the Sunday's, alone.
  assert.deepEqual(whatIfStages(games, [1]), [0, 0, 1, 1, 1]);
  // Locks next week leave this week as it was, and count for the week after.
  assert.deepEqual(whatIfStages(games, [2, 3]), [0, 0, 0, 0, 2]);
  assert.deepEqual(whatIfStages(games, [0, 2]), [0, 0, 1, 1, 2]);
});

const { runInRows } = require('../public/app/explore-runin.js');

test('run-in rows read each fixture from both sides, easiest run-in first', () => {
  const table = [{ team_id: 'A', team: 'A' }, { team_id: 'B', team: 'B' }, { team_id: 'C', team: 'C' }, { team_id: 'D', team: 'D' }];
  const fixtures = [
    { date: '2026-10-25', home_id: 'B', away_id: 'A', home: 'B', away: 'A', home_win: 0.2, draw: 0.3, away_win: 0.5 },
    { date: '2026-10-18', home_id: 'A', away_id: 'C', home: 'A', away: 'C', home_win: 0.6, draw: 0.25, away_win: 0.15 },
  ];
  const rows = runInRows(table, fixtures);
  assert.deepEqual(rows.map((row) => row.team_id), ['A', 'B', 'C']);  // D has nothing left
  const a = rows.find((row) => row.team_id === 'A');
  assert.deepEqual(a.games.map((g) => [g.date, g.home, g.win]), [['2026-10-18', true, 0.6], ['2026-10-25', false, 0.5]]);
  assert.ok(Math.abs(a.points - (3 * 0.6 + 0.25 + 3 * 0.5 + 0.3) / 2) < 1e-12);
  assert.ok(Math.abs(a.games[0].points - (3 * 0.6 + 0.25)) < 1e-12);
});

test('run-in rows can price every game for an average side instead of the club', () => {
  const table = [{ team_id: 'A', team: 'A' }, { team_id: 'B', team: 'B' }];
  const fixtures = [
    { date: '2026-10-18', home_id: 'A', away_id: 'B', home: 'A', away: 'B', home_rating: 1600, away_rating: 1400, home_win: 0.7, draw: 0.2, away_win: 0.1 },
  ];
  // The stub reads the opponent's rating and the venue it is given.
  const seen = [];
  const rows = runInRows(table, fixtures, (rating, home) => {
    seen.push([rating, home]);
    return { win: 0.5, draw: 0.25, loss: 0.25 };
  });
  assert.deepEqual(seen, [[1400, true], [1600, false]]);
  assert.deepEqual(rows.map((row) => row.points), [1.75, 1.75]);
  assert.equal(rows[0].games[0].win, 0.5);
});

test('every run-in string exists in both languages', () => {
  assertBothLanguages([
    'explore.runin.title', 'explore.runin.desc', 'runin.empty', 'runin.aria', 'runin.club',
    'runin.mode', 'runin.mode.team', 'runin.mode.average', 'runin.note.team', 'runin.note.average',
    'runin.averageSide', 'runin.next', 'runin.homeLong', 'runin.awayLong', 'runin.tip', 'runin.fact.hardest',
    'runin.fact.easiest', 'runin.fact.runText', 'runin.fact.gap', 'runin.fact.gapText', 'runin.fact.surest',
    'runin.fact.surestText',
  ]);
});

/* A repeated key in an object literal is silently won by the later copy, so
   the parsed table cannot show it; the source can. */
test('i18n.js has no repeated key within a language, and the two languages share every key', () => {
  const source = (code) => Object.values(headData.WORDS[code]).map((file) => fs.readFileSync(path.join(PUBLIC_DIR, file), 'utf8')).join('\n');
  const [enSrc, noSrc] = [source('en'), source('no')];
  const keysOf = (block) => [...block.matchAll(/^\s+'([^']+)':/gm)].map((m) => m[1]);
  const [en, no] = [keysOf(enSrc), keysOf(noSrc)];
  const repeats = (keys) => keys.filter((key, i) => keys.indexOf(key) !== i);
  assert.deepEqual(repeats(en), [], 'repeated en keys');
  assert.deepEqual(repeats(no), [], 'repeated no keys');
  assert.deepEqual(en.filter((key) => !no.includes(key)), [], 'en keys missing from no');
  assert.deepEqual(no.filter((key) => !en.includes(key)), [], 'no keys missing from en');
});

test('a timeline date becomes report-shaped tables, named from the loaded report', () => {
  const timeline = { season: 2025, dates: {
    '2025-03-01': {
      eliteserien: [[1, 2, 1500.5, [0.25, 0.75]], ['2', 1, 1490, [0.75, 0.25]]],
      obosligaen: [[9, 1, 1400, [1]]],
    },
  } };
  const names = new Map([['1', 'Viking'], ['2', 'Brann'], ['9', 'Aalesund']]);
  const day = timelineReports(timeline, '2025-03-01', names);
  assert.deepEqual(day.eliteserien.table[0], { team_id: 1, team: 'Viking', position: 2, rating: 1500.5, position_probabilities: [0.25, 0.75] });
  assert.equal(day.eliteserien.table[1].team, 'Brann', 'a string id still finds its name');
  assert.equal(day.obosligaen.table[0].team, 'Aalesund');
  assert.equal(timelineReports(timeline, '2025-03-02', names), null);
  assert.equal(timelineReports(null, '2025-03-01', names), null);
});

test('club slugs fold æøå and punctuation, the same as pages.py', () => {
  assert.equal(clubSlug('Bodø/Glimt'), 'bodo-glimt');
  assert.equal(clubSlug('Sarpsborg 08'), 'sarpsborg-08');
  assert.equal(clubSlug('Ullensaker/Kisa'), 'ullensaker-kisa');
  assert.equal(clubSlug('Strømsgodset'), 'stromsgodset');
  assert.equal(clubSlug('Åsane'), 'asane');
  assert.equal(clubSlug('Lillestrøm'), 'lillestrom');
  assert.equal(clubSlug('Kvik Halden'), 'kvik-halden');
});

test('a referee page path reads back as its view and slug, and the slug is pages.py\'s', () => {
  const appCode = fs.readFileSync(path.join(PUBLIC_DIR, 'app.js'), 'utf8');
  const slugs = appCode.match(/const EXPLORE_SLUGS = \{[\s\S]*?\};/)[0];
  const viewSlugs = appCode.match(/const VIEW_SLUGS = \{[\s\S]*?\};/)[0];
  const fn = appCode.match(/function routeOfPath\(pathname\) \{[\s\S]*?\n\}/)[0];
  const europeSlugs = fs.readFileSync(path.join(PUBLIC_DIR, 'app', 'shared.js'), 'utf8').match(/const EUROPE_SLUGS = \{.*?\};/)[0];
  const routeOfPath = new Function(`${slugs}\n${viewSlugs}\n${europeSlugs}\n${fn}\nreturn routeOfPath;`)();
  assert.equal(clubSlug('Marius Hansen Grøtta'), 'marius-hansen-grotta');
  assert.equal(clubSlug('Sivert Øksnes Amland'), 'sivert-oksnes-amland');
  assert.deepEqual(routeOfPath(`/dommer/${clubSlug('Marius Hansen Grøtta')}/`), { view: 'referee', ref: 'marius-hansen-grotta' });
  assert.deepEqual(routeOfPath('/klubb/viking/'), { view: 'team', team: 'viking' });
  assert.deepEqual(routeOfPath('/tabell/'), { view: 'table' });
  assert.deepEqual(routeOfPath('/kamper/'), { view: 'matches' });
  assert.deepEqual(routeOfPath('/tabell/obos-ligaen/'), { view: 'table', league: 'obosligaen' });
  assert.deepEqual(routeOfPath('/kamper/obos-ligaen/'), { view: 'matches', league: 'obosligaen' });
  assert.deepEqual(routeOfPath('/sammenlign/'), { view: 'compare' });
  assert.deepEqual(routeOfPath('/europa/'), { view: 'europe' });
  assert.deepEqual(routeOfPath('/europa/champions-league/'), { view: 'europe', comp: 'cl' });
  assert.deepEqual(routeOfPath('/europa/kamp/23c577j7/'), { view: 'europe', match: '23c577j7' });
  assert.deepEqual(routeOfPath('/europa/annet/'), {});
  assert.deepEqual(routeOfPath('/dommer/'), {});
});

test('favorite club helpers persist, match and clear cleanly', () => {
  const { FAV_CLUB_KEY, getFavoriteClub, setFavoriteClub, isFavoriteClub } = require(path.join(PUBLIC_DIR, 'app', 'helpers.js'));
  const store = new Map();
  global.localStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  };
  try {
    assert.equal(getFavoriteClub(), null);
    assert.equal(isFavoriteClub('viking'), false);
    setFavoriteClub('viking');
    assert.equal(store.get(FAV_CLUB_KEY), 'viking');
    assert.equal(getFavoriteClub(), 'viking');
    assert.equal(isFavoriteClub('viking'), true);
    assert.equal(isFavoriteClub('brann'), false);
    setFavoriteClub(null);
    assert.equal(getFavoriteClub(), null);
    assert.equal(isFavoriteClub('viking'), false);
  } finally {
    delete global.localStorage;
  }
});

test('esc makes a club name safe to put in the tooltip markup', () => {
  assert.equal(esc('Bodø/Glimt'), 'Bodø/Glimt');
  assert.equal(esc('A & B <i>"x"</i>'), 'A &amp; B &lt;i&gt;&quot;x&quot;&lt;/i&gt;');
  assert.equal(esc(12), '12');
});

/* The relegation play-off page's grid: rows and columns from the published pairs. */
test('the play-off grid sums each club\'s pairings and how often the Eliteserien club stays up', () => {
  const tie = {
    teams: { a: 'A', b: 'B', x: 'X', y: 'Y', z: 'Z' },
    pairs: [
      { top: 'a', bottom: 'x', p: 0.3, stay: 0.5 },
      { top: 'a', bottom: 'y', p: 0.1, stay: 0.7 },
      { top: 'b', bottom: 'x', p: 0.4, stay: 0.4 },
      { top: 'b', bottom: 'z', p: 0.19, stay: 0.6 },
      { top: 'b', bottom: 'y', p: 0.01, stay: 1 },
    ],
  };
  const grid = playoffGrid(tie);
  assert.deepEqual(grid.rows.map((row) => row.id), ['b', 'a']);
  assert.deepEqual(grid.cols.map((col) => col.id), ['x', 'z', 'y']);
  assert.ok(Math.abs(grid.rows[0].total - 0.6) < 1e-12 && Math.abs(grid.rows[1].total - 0.4) < 1e-12);
  assert.ok(Math.abs(grid.rows[1].stay - (0.15 + 0.07) / 0.4) < 1e-12);
  assert.ok(Math.abs(grid.total - 1) < 1e-12);
  assert.ok(Math.abs(grid.stay - (0.15 + 0.07 + 0.16 + 0.114 + 0.01)) < 1e-12);
  assert.equal(grid.cells.get('b|z').stay, 0.6);
  // A club under the share is off the grid but still in the overall figure.
  const thin = playoffGrid(tie, 0.15);
  assert.deepEqual(thin.cols.map((col) => col.id), ['x', 'z']);
  assert.ok(Math.abs(thin.stay - grid.stay) < 1e-12);
});

test('every relegation play-off string exists in both languages', () => {
  assertBothLanguages([
    'explore.playoff.title', 'explore.playoff.desc', 'playoff.empty', 'playoff.lead', 'playoff.note', 'playoff.how',
    'playoff.v', 'playoff.aria', 'playoff.tip',
    'playoff.headline.es', 'playoff.headline.obos', 'playoff.waffle.aria', 'playoff.side.es', 'playoff.side.obos',
    'playoff.how.title', 'playoff.bracket.note', 'playoff.bracket.noteOld', 'playoff.round.1', 'playoff.round.2',
    'playoff.round.3', 'playoff.round.final', 'playoff.semi', 'playoff.tie', 'playoff.leg1', 'playoff.leg2',
    'playoff.winnerOf1', 'playoff.winnerOf2', 'playoff.winnerOfSemi', 'playoff.bracketWinner',
    'playoff.eliteserien14th', 'playoff.obosPlace', 'playoff.who', 'playoff.who.es', 'playoff.who.obos',
    'playoff.of100', 'playoff.rowTail', 'playoff.colTail', 'playoff.others', 'playoff.ties', 'playoff.ties.note',
    'playoff.card.freq', 'playoff.all', 'playoff.allNote',
    'playoff.survival.title', 'playoff.survival.text', 'playoff.survival.row', 'playoff.survival.stays',
    'playoff.likely', 'playoff.pairingTip',
    'playoff.next.badge', 'playoff.next.short', 'playoff.leg1Title', 'playoff.leg2Title',
    'playoff.next.odds90', 'playoff.next.home', 'playoff.next.draw', 'playoff.next.away',
    'playoff.next.xg', 'playoff.next.advance', 'playoff.next.spot', 'playoff.next.firstLeg',
    'playoff.next.aggLevel', 'playoff.next.aggLeads', 'playoff.next.ruleLevel',
    'playoff.next.ruleLead1', 'playoff.next.ruleLeadMany', 'playoff.next.etNote',
    'playoff.next.leg1Note', 'playoff.locked.title', 'playoff.locked.sub',
    'playoff.next.homeTag', 'playoff.next.awayTag',
    'playoff.next.topScores', 'playoff.spot.title', 'playoff.spot.intro',
    'playoff.settled.badge', 'playoff.settled.headlineStayed', 'playoff.settled.headlineDown',
    'playoff.settled.agg', 'playoff.settled.penalties', 'playoff.settled.path',
  ]);
});

test('the play-off page counts in whole seasons out of a hundred', () => {
  assert.equal(playoffOf100(0.631), '63');
  assert.equal(playoffOf100(0.004), '<1');
  assert.equal(playoffOf100(0.9951), '100');
});

test('the likeliest matches are the common pairings, most common first, capped', () => {
  const tie = { pairs: [
    { top: 'a', bottom: 'x', p: 0.005, stay: 0.5 }, { top: 'a', bottom: 'y', p: 0.2, stay: 0.4 },
    { top: 'b', bottom: 'x', p: 0.3, stay: 0.6 }, { top: 'b', bottom: 'y', p: 0.02, stay: 0.7 },
  ] };
  assert.deepEqual(playoffCards(tie).map((pair) => `${pair.top}${pair.bottom}`), ['bx', 'ay', 'by']);
  assert.deepEqual(playoffCards(tie, 0.01, 2).map((pair) => `${pair.top}${pair.bottom}`), ['bx', 'ay']);
});

test('a bracket match lists its three likeliest pairings, and none once either side is settled', () => {
  const pair = (home, away, p) => ({ home, away, p });
  const open = [pair('a', 'x', 0.2), pair('b', 'y', 0.5), pair('c', 'x', 0.005), pair('d', 'x', 0.25), pair('e', 'y', 0.045)];
  assert.deepEqual(playoffLikely(open).map((x) => x.home), ['b', 'd', 'a']);
  assert.deepEqual(playoffLikely([pair('a', 'x', 1)]), []);
  assert.deepEqual(playoffLikely([pair('a', 'x', 0.004)]), []);
  // The ladder's seed at home every time: the pairings only repeat the other slot.
  assert.deepEqual(playoffLikely([pair('a', 'x', 0.6), pair('a', 'y', 0.4)]), []);
  assert.deepEqual(playoffLikely([pair('a', 'z', 0.6), pair('b', 'z', 0.4)]), []);
});

test('a bracket match\'s winners add each pairing\'s chance of each side going through', () => {
  const winners = playoffWinners([
    { home: 'a', away: 'b', p: 0.6, home_win: 0.5 },
    { home: 'a', away: 'c', p: 0.4, home_win: 0.25 },
  ]);
  assert.equal(winners[0].id, 'a');
  const share = Object.fromEntries(winners.map((w) => [w.id, w.chance]));
  assert.ok(Math.abs(share.a - 0.4) < 1e-12 && Math.abs(share.b - 0.3) < 1e-12 && Math.abs(share.c - 0.3) < 1e-12);
});

test('playoffFixtures and playoffNextMatch track bracket rounds and two-legged ties cleanly', () => {
  const base = {
    settled: false,
    teams: { odd: 'Odd', bryne: 'Bryne', stabaek: 'Stabæk', kil: 'Kongsvinger', hamkam: 'HamKam' },
    pairs: [{ top: 'hamkam', bottom: 'kil', p: 1, stay: 0.81 }],
    bracket: [
      [{ home: 'odd', away: 'bryne', p: 1, home_win: 1 }],
      [{ home: 'stabaek', away: 'odd', p: 1, home_win: 0.64 }],
      [{ home: 'kil', away: 'stabaek', p: 1, home_win: 0.58 }],
    ],
    matches: [
      { home: 'odd', away: 'bryne', date: '2026-11-22', time: '13:30', home_goals: 1, away_goals: 0 },
      { home: 'stabaek', away: 'odd', date: '2026-11-29', time: '14:30', home_goals: null, away_goals: null },
    ],
  };
  const midBracket = playoffNextMatch(base, 2026);
  assert.equal(midBracket.kind, 'bracket');
  assert.equal(midBracket.roundIndex, 1);
  assert.equal(midBracket.roundTitle, 'playoff.round.2');
  assert.equal(midBracket.fixture.home, 'stabaek');
  assert.equal(midBracket.advanceHome, 0.64);
  assert.equal(midBracket.homeSide, 'obos');
  assert.equal(midBracket.awaySide, 'obos');

  // Between Leg 1 (1-1) and Leg 2:
  const betweenLegs = {
    ...base,
    bracket: [
      [{ home: 'odd', away: 'bryne', p: 1, home_win: 1 }],
      [{ home: 'stabaek', away: 'odd', p: 1, home_win: 1 }],
      [{ home: 'kil', away: 'stabaek', p: 1, home_win: 1 }],
    ],
    matches: [
      { home: 'odd', away: 'bryne', date: '2026-11-22', time: '13:30', home_goals: 1, away_goals: 0 },
      { home: 'stabaek', away: 'odd', date: '2026-11-29', time: '14:30', home_goals: 2, away_goals: 1 },
      { home: 'kil', away: 'stabaek', date: '2026-12-06', time: '17:00', home_goals: 2, away_goals: 1 },
      { home: 'kil', away: 'hamkam', date: '2026-12-17', time: '18:00', home_goals: 1, away_goals: 1 },
      { home: 'hamkam', away: 'kil', date: '2026-12-21', time: '18:00', home_goals: null, away_goals: null },
    ],
  };
  const fx = playoffFixtures(betweenLegs);
  assert.equal(fx.legs.length, 2);
  assert.equal(fx.bracketByRound.filter(Boolean).length, 3);
  const leg2 = playoffNextMatch(betweenLegs, 2026);
  assert.equal(leg2.kind, 'leg2');
  assert.equal(leg2.roundTitle, 'playoff.leg2Title');
  assert.equal(leg2.fixture.home, 'hamkam');
  assert.equal(leg2.advanceHome, 0.81);
  assert.equal(leg2.homeSide, 'es');
  assert.equal(leg2.awaySide, 'obos');
  assert.equal(leg2.firstLeg.home_goals, 1);
  assert.equal(playoffNextMatch({ ...betweenLegs, settled: true }, 2026), null);
});

test('playoffLeg2State and playoffBracketWinner resolve aggregate and penalty winners', () => {
  const leg2 = { home: 'hamkam', away: 'kil' };
  assert.equal(playoffLeg2State(leg2, { home: 'kil', away: 'hamkam', home_goals: 1, away_goals: 1 }).status, 'level');
  const homeAhead = playoffLeg2State(leg2, { home: 'kil', away: 'hamkam', home_goals: 0, away_goals: 2 });
  assert.equal(homeAhead.status, 'home_leads');
  assert.equal(homeAhead.leader, 'hamkam');
  assert.equal(homeAhead.margin, 2);
  const awayAhead = playoffLeg2State(leg2, { home: 'kil', away: 'hamkam', home_goals: 2, away_goals: 1 });
  assert.equal(awayAhead.status, 'away_leads');
  assert.equal(awayAhead.leader, 'kil');
  assert.equal(awayAhead.margin, 1);

  assert.equal(playoffBracketWinner({ home: 'a', away: 'b', home_goals: 2, away_goals: 1 }, []), 'a');
  assert.equal(playoffBracketWinner({ home: 'a', away: 'b', home_goals: 1, away_goals: 1 }, [{ home: 'a', away: 'b', home_win: 0 }]), 'b');

  const spot = playoffSpotOdds({
    teams: { es1: 'Kristiansund', es2: 'HamKam', ob1: 'Kongsvinger', ob2: 'Stabæk' },
    pairs: [
      { top: 'es1', bottom: 'ob1', p: 0.5, stay: 0.8 },
      { top: 'es2', bottom: 'ob1', p: 0.3, stay: 0.7 },
      { top: 'es2', bottom: 'ob2', p: 0.2, stay: 0.75 },
    ],
  });
  assert.equal(spot[0].id, 'es1');
  assert.ok(Math.abs(spot[0].chance - 0.4) < 1e-12);
  assert.equal(spot[1].id, 'es2');
  assert.ok(Math.abs(spot[1].chance - 0.36) < 1e-12);
  assert.equal(spot[2].id, 'ob1');
  assert.ok(Math.abs(spot[2].chance - 0.19) < 1e-12);
  assert.ok(Math.abs(spot.reduce((s, e) => s + e.chance, 0) - 1) < 1e-12);

  // Finished play-off detection (both settled=true and live-finished after Leg 2) and aggregate.
  const finished = {
    settled: false,
    teams: { hamkam: 'HamKam', kil: 'Kongsvinger', odd: 'Odd', bryne: 'Bryne', stabaek: 'Stabæk' },
    pairs: [{ top: 'hamkam', bottom: 'kil', p: 1, stay: 1 }],
    matches: [
      { home: 'odd', away: 'bryne', date: '2026-11-22', time: '13:30', home_goals: 1, away_goals: 0 },
      { home: 'stabaek', away: 'odd', date: '2026-11-29', time: '14:30', home_goals: 2, away_goals: 1 },
      { home: 'kil', away: 'stabaek', date: '2026-12-06', time: '17:00', home_goals: 2, away_goals: 1 },
      { home: 'kil', away: 'hamkam', date: '2026-12-17', time: '18:00', home_goals: 1, away_goals: 1 },
      { home: 'hamkam', away: 'kil', date: '2026-12-21', time: '18:00', home_goals: 1, away_goals: 0 },
    ],
  };
  assert.equal(playoffIsFinished(finished), true);
  assert.equal(playoffIsFinished({ ...finished, settled: true, matches: [] }), true);
  assert.equal(playoffIsFinished({ ...finished, pairs: [{ top: 'hamkam', bottom: 'kil', p: 1, stay: 0.81 }] }), false);
  const fxSettled = playoffFixtures(finished);
  assert.equal(fxSettled.bracketByRound.length, 3);
  assert.equal(fxSettled.legs.length, 2);
  const agg = playoffAggregate(finished.pairs[0], fxSettled.legs);
  assert.deepEqual(agg, { topGoals: 2, bottomGoals: 1, decidedOnPens: false });
  assert.equal(playoffBracketWinner({ home: 'a', away: 'b', home_goals: 1, away_goals: 1, eliminated: 'a' }, []), 'b');
});

/* The Overview's Predict invite: the round a newcomer would tip next, from the report alone. */

test('the Predict invite names the next full round and its closest call', () => {
  const f = (round, date, time, h, d, a, id) => ({ round, date, time, home_win: h, draw: d, away_win: a, match_id: id });
  const fixtures = [
    f(20, '2026-11-20', '18:00', 0.5, 0.25, 0.25, 'past'),
    f(20, '2026-12-10', '19:00', 0.4, 0.3, 0.3, 'postponed'),
    f(28, '2026-11-29', '17:00', 0.6, 0.2, 0.2, 'a'),
    f(28, '2026-11-29', '17:00', 0.38, 0.27, 0.35, 'b'),
    f(28, '2026-11-30', '19:00', 0.7, 0.2, 0.1, 'c'),
    f(29, '2026-12-06', '17:00', 0.36, 0.3, 0.34, 'd'),
  ];
  const now = Date.parse('2026-11-24T12:00:00+01:00');
  const next = predictInviteRound(fixtures, now);
  assert.equal(next.round, 28, 'a lone postponed match gives way to the full round');
  assert.equal(next.n, 3);
  assert.equal(next.date, '2026-11-29');
  assert.equal(next.pick.match_id, 'b', 'the smallest top chance');
  assert.equal(next.start, Date.parse('2026-11-29T17:00:00+01:00'));
  assert.ok(next.opens < now, 'open a week before its first match');
  assert.equal(predictInviteRound(fixtures, Date.parse('2026-12-11T12:00:00+01:00')), null, 'nothing ahead: no invite');
  assert.equal(predictInviteRound([], now), null);
});

/* The old touch ripple put position: relative and overflow: hidden on touched buttons, clipping ::before
   44px hit areas and breaking ::after chevrons/stretched card overlays. Verify it stays removed. */
test('the touch ripple is removed so button pseudo-elements stay intact', () => {
  const gesturesSrc = fs.readFileSync(path.join(PUBLIC_DIR, 'app', 'gestures-analytics.js'), 'utf8');
  assert.ok(!gesturesSrc.includes('touch-ripple'), 'gestures-analytics.js should not add .touch-ripple');
});

/* A browser holding a Predict session is signed in: its Overview card is the game's or nothing, never the invite. */
test('the Overview shows the Predict invite only to a browser with no session', () => {
  const overviewSrc = fs.readFileSync(path.join(PUBLIC_DIR, 'app', 'overview.js'), 'utf8');
  const body = overviewSrc.slice(overviewSrc.indexOf('function overviewPredict('));
  const afterLoad = body.slice(body.indexOf('loadOverviewPredict().then'));
  assert.ok(!afterLoad.includes('fillPredictInvite'), 'a signed-in browser is never shown the invite');
  assert.match(body, /if \(!hasPredictSession\(\)\) return[^;]*fillPredictInvite/);
});

/* Back: a page is its view, Explore tool and club; the division, season, rewind and the like only replace the
   history entry (render's address write), so Back walks the pages the reader opened. */
test('a history entry is a view, a tool, a club and a match, and nothing else in the address', () => {
  const key = (query) => pageKeyOf(new URLSearchParams(query));
  assert.equal(key('view=overview'), 'overview||||');
  assert.notEqual(key('view=referee&ref=Tore Hansen'), key('view=referee&ref=Espen Eskås'), 'each referee is a page');
  assert.equal(key('view=referee&ref=Marius Hansen Grøtta'), key('view=referee&ref=marius-hansen-grotta'), 'by name or by slug');
  assert.notEqual(key('view=match&match=1'), key('view=match&match=2'), 'each match is a page of its own');
  assert.notEqual(key('view=explore&viz=races'), key('view=explore'), 'a tool is a page of its own');
  assert.notEqual(key('view=team&team=Viking'), key('view=team&team=Brann'), 'so is each club');
  for (const rest of ['&league=obosligaen', '&season=2025', '&asof=2026-05-01', '&sort=rating&dir=desc', '&lock=1:2-1', '&compare=1:2', '&scenario=3:1']) {
    assert.equal(key(`view=explore&viz=whatif${rest}`), key('view=explore&viz=whatif'), `${rest} stays on the page`);
  }
});

test('Back goes through the app where the page has something behind it, else to the arrow\'s own fallback', () => {
  const prevWindow = globalThis.window;
  const run = (history) => {
    const calls = [];
    globalThis.window = { history: { ...history, back: () => calls.push('back') } };
    try { goBackOr(() => calls.push('fallback')); } finally { globalThis.window = prevWindow; }
    return calls;
  };
  assert.deepEqual(run({ state: { n: 2 } }), ['back']);
  assert.deepEqual(run({ state: null }), ['fallback'], 'a page opened by a link never leaves the site');
  assert.deepEqual(run({ state: { n: 0 } }), ['fallback']);
});

test('Back returns to a page of the site that led here by a page load, not in a new tab or from elsewhere', () => {
  const prev = { window: globalThis.window, document: globalThis.document };
  const run = (length, referrer) => {
    const calls = [];
    globalThis.window = { history: { state: null, length, back: () => calls.push('back') }, location: { origin: 'https://elitetracker.no' } };
    globalThis.document = { referrer };
    try { goBackOr(() => calls.push('fallback')); } finally { Object.assign(globalThis, prev); }
    return calls;
  };
  assert.deepEqual(run(2, 'https://elitetracker.no/terminliste/'), ['back']);
  assert.deepEqual(run(1, 'https://elitetracker.no/terminliste/'), ['fallback'], 'a new tab');
  assert.deepEqual(run(2, 'https://www.google.com/'), ['fallback']);
  assert.deepEqual(run(2, ''), ['fallback']);
});

test('referee aggregation computes benefit/drawback, home bias, and fouls per card without foul-missing bias', () => {
  const payload = {
    leagues: ['eliteserien', 'obosligaen'],
    referees: ['Ref A', 'Ref B'],
    teams: { '1': 'Viking', '2': 'Brann', '3': 'Molde' },
    seasons: [2024, 2025],
    matches: [
      // ... home rating change, expected change, home xG, away xG
      ['m1', '2024-05-01', 2024, 0, 0, '1', '2', 2, 1, 1.8, 0.9, 2, 1, 0, 0, 10, 14, 4, 1, 1.8, 0.9],
      ['m2', '2025-05-01', 2025, 0, 0, '3', '1', 0, 2, 1.5, 1.2, 1, 1, 0, 1, null, null, -5, 2, 0.7, 1.4],
      ['m3', '2025-05-02', 2025, 0, 1, '2', '3', 1, 1, 1.4, 1.3, 3, 2, 0, 0, 12, 8, 0.5, -0.5, 1.2, 1.1],
    ],
  };
  const rows = expandReferees(payload);
  assert.equal(rows.length, 3);
  assert.equal(rows[0].referee, 'Ref A');

  const only2025 = refereeFilter(rows, { league: 'eliteserien', season: 2025 });
  assert.equal(only2025.length, 2);

  const overview = refereeOverview(rows);
  assert.equal(overview[0].referee, 'Ref A');
  assert.equal(overview[0].matches, 2);
  assert.equal(overview[0].cards, 6);
  // m1 has 24 fouls and 3 cards; m2 has null fouls (3 cards must not dilute foulsPerCard)
  assert.equal(overview[0].foulsMatches, 1);
  assert.equal(overview[0].foulsPerMatch, 24);
  assert.equal(overview[0].foulsPerCard, 8);
  assert.ok(Math.abs(overview[0].homeBias - (3 - 3.3)) < 1e-9);
  assert.equal(overview[0].awayHomeCardGap, 0);   // m1 away-home -1, m2 +1
  // Recent matches weighted up: half-life 1 match gives m1 weight 0.5, m2 weight 1.
  const recent = refereeOverview(rows, { half: 1 })[0];
  assert.equal(recent.matches, 2);
  assert.equal(recent.cards, 6);
  assert.ok(Math.abs(recent.awayHomeCardGap - (0.5 * -1 + 1) / 1.5) < 1e-9);
  assert.ok(Math.abs(recent.goalsPerMatch - (0.5 * 3 + 2) / 1.5) < 1e-9);
  assert.equal(recent.foulsPerMatch, 24);   // m1 alone has fouls
  assert.equal(recent.foulsPerCard, 8);

  const byClub = refereeTeamRows(rows, 'Ref A');
  const viking = byClub.find((r) => r.team_id === '1');
  assert.equal(viking.points, 6);
  // Performance = rating change - expected change: m1 home +3, m2 away -(-5 - 2) = +7.
  assert.equal(rows[1].away_perf, 7);
  assert.ok(Math.abs(viking.diff - 10) < 1e-9);
  assert.ok(Math.abs(viking.perMatch - 5) < 1e-9);

  const byRef = teamRefereeRows(rows, '1');
  assert.equal(byRef.length, 1);
  assert.equal(byRef[0].referee, 'Ref A');
  assert.equal(byRef[0].matches, 2);

  assert.equal(refereeMinFilter([{ matches: 9 }, { matches: 10 }, { matches: 14 }], 10).length, 2);
  assert.equal(refereeMinFilter([{ matches: 4 }, { matches: 10 }], 0).length, 2);

  // Chance band: the spread of (points - expected) over all six team-matches,
  // 1.96 sd / sqrt(n) per match and 1.96 sd sqrt(n) summed; a club's baseline
  // is its points against expectation per match with every referee.
  const diffs = [3, -3, -7, 7, 1, -1];
  const mean = diffs.reduce((a, b) => a + b, 0) / diffs.length;
  const sd = Math.sqrt(diffs.reduce((a, b) => a + (b - mean) ** 2, 0) / (diffs.length - 1));
  assert.ok(Math.abs(refereeChanceSd(rows) - sd) < 1e-9);
  assert.ok(Math.abs(refereeChanceBand(sd, 4, 'perMatch') - 1.96 * sd / 2) < 1e-9);
  assert.ok(Math.abs(refereeChanceBand(sd, 4, 'total') - 1.96 * sd * 2) < 1e-9);
  assert.equal(refereeChanceBand(sd, 0, 'perMatch'), 0);
  assert.equal(refereeChanceSd([]), 0);
  assert.ok(Math.abs(refereeClubBaseline(rows, '1') - 5) < 1e-9);
  assert.equal(refereeClubBaseline(rows, '99'), null);

  // Pairings, club discipline, and season trends
  assert.equal(refereePairings(rows, 2).length, 1);
  assert.equal(refereePairings(rows, 2)[0].team_id, '1');

  const clubs = clubDisciplineRows(rows);
  const vClub = clubs.find((c) => c.team_id === '1');
  // m1: Viking (home) 2Y+0R vs 1Y+0R; m2: Viking (away) 1Y+1R vs 1Y+0R -> 4 cardsFor, 2 cardsAgainst
  assert.equal(vClub.cardsFor, 4);
  assert.equal(vClub.cardsAgainst, 2);
  assert.equal(vClub.netCardsPerMatch, -1);
  assert.equal(vClub.netReds, -1);
  assert.equal(vClub.redsForPerMatch, 0.5);
  assert.equal(vClub.redsAgainstPerMatch, 0);
  assert.equal(vClub.netRedsPerMatch, -0.5);
  assert.equal(vClub.homeCardsPerMatch, 2);
  assert.equal(vClub.awayCardsPerMatch, 2);
  assert.equal(vClub.foulsForPerMatch, 10);
  assert.equal(vClub.foulsAgainstPerMatch, 14);
  assert.equal(vClub.netFoulsPerMatch, 4);
  // m1 had 2 cards for Viking (10 fouls) and 1 opponent card (14 fouls); m2 had null fouls so its cards must not dilute fpc
  assert.equal(vClub.foulsPerCard, 5);
  assert.equal(vClub.foulsPerCardAgainst, 14);
  assert.equal(vClub.netFoulsPerCard, -9);

  // Club with 0 opponent cards in foul-tracked matches yields null opponent/net fpc
  const zeroOppCardClub = clubDisciplineRows([
    { ...rows[0], home_yellow: 2, home_red: 0, away_yellow: 0, away_red: 0, home_fouls: 10, away_fouls: 12 },
  ]).find((c) => c.team_id === '1');
  assert.equal(zeroOppCardClub.foulsPerCard, 5);
  assert.equal(zeroOppCardClub.foulsPerCardAgainst, null);
  assert.equal(zeroOppCardClub.netFoulsPerCard, null);

  const seasons = seasonDisciplineRows(rows);
  assert.deepEqual(seasons.map((s) => s.season), [2024, 2025]);
  assert.equal(seasons[0].cardsPerMatch, 3);
  assert.equal(seasons[0].foulsPerCard, 8);
  assert.ok(Math.abs(seasons[1].redMatchPct - 50) < 1e-9);

  // Pairing match log (newest first)
  const pairingLog = refereePairingMatches(rows, 'Ref A', '1');
  assert.equal(pairingLog.length, 2);
  assert.equal(pairingLog[0].match_id, 'm2');
  assert.equal(pairingLog[0].isHome, false);
  assert.equal(pairingLog[0].rf, 1);
  // Away side: changes flip sign; xG reads from the club's side.
  assert.equal(pairingLog[0].change, 5);
  assert.equal(pairingLog[0].expected, -2);
  assert.equal(pairingLog[0].diff, 7);
  assert.equal(pairingLog[0].xgf, 1.4);

  // Red card impact & feistiest matches
  const rc = redCardImpact(rows);
  assert.equal(rc.received.n, 1);
  assert.equal(rc.drawn.n, 1);
  assert.equal(rc.received.diffPerMatch, 7);
  assert.equal(rc.drawn.diffPerMatch, -7);
  assert.ok(Math.abs(rc.redMatchPct - (100 / 3)) < 1e-9);
  const feisty = feistiestMatches(rows, 2);
  assert.equal(feisty[0].match_id, 'm3');
  assert.equal(feisty[0].totalCards, 5);

  // Disambiguating colliding referee surnames
  const labels = refereeScatterLabels([{ referee: 'Christian Moen' }, { referee: 'Svein Oddvar Moen' }, { referee: 'Tore Hansen' }]);
  assert.equal(labels.get('Christian Moen'), 'C. Moen');
  assert.equal(labels.get('Svein Oddvar Moen'), 'S. O. Moen');
  assert.equal(labels.get('Tore Hansen'), 'Hansen');

  // VAR era comparison requires >=10 matches per era
  assert.equal(varEraComparison(rows), null);
  const manyPre = Array.from({ length: 10 }, (_, i) => ({ ...rows[0], match_id: `p${i}`, season: 2022 }));
  const manyVar = Array.from({ length: 10 }, (_, i) => ({ ...rows[1], match_id: `v${i}`, season: 2023 }));
  const varCmp = varEraComparison([...manyPre, ...manyVar]);
  assert.equal(varCmp.preVar.n, 10);
  assert.equal(varCmp.varEra.redsPerMatch, 1);
});

test('clubDisciplineBenchmarks computes league averages, ranks, neutral deadband, and outlier-resistant ratios', () => {
  assert.equal(clubDisciplineBenchmarks([], '1'), null);

  const sampleMatches = [
    // Club 1 (cleanest): home 1Y/0R vs Club 2 3Y/1R, fouls 8 vs 14
    { home_id: '1', away_id: '2', home: 'A', away: 'B', home_yellow: 1, away_yellow: 3, home_red: 0, away_red: 1, home_fouls: 8, away_fouls: 14 },
    // Club 2 home 2Y/0R vs Club 1 away 1Y/0R, fouls 12 vs 10
    { home_id: '2', away_id: '1', home: 'B', away: 'A', home_yellow: 2, away_yellow: 1, home_red: 0, away_red: 0, home_fouls: 12, away_fouls: 10 },
  ];
  const clubs = clubDisciplineRows(sampleMatches);
  assert.equal(clubDisciplineBenchmarks(clubs, '999'), null);

  const b1 = clubDisciplineBenchmarks(clubs, '1');
  // Total team-matches = 4; total cards = 1+4+2+1 = 8 -> avg 2.0; yellows = 7 -> 1.75; reds = 1 -> 0.25
  assert.equal(b1.clubCount, 2);
  assert.equal(b1.avg.cardsPerMatch, 2);
  assert.equal(b1.avg.yellowsPerMatch, 1.75);
  assert.equal(b1.avg.redsPerMatch, 0.25);
  assert.equal(b1.avg.homeCardsPerMatch, 1.5);
  assert.equal(b1.avg.awayCardsPerMatch, 2.5);
  assert.equal(b1.avg.foulsPerMatch, 11);
  assert.equal(b1.avg.foulsPerCard, 44 / 8);

  // Club 1: cardsFor = 1.0 vs avg 2.0 -> diff -1, pct -50, rank #1 of 2, good
  assert.equal(b1.metrics.cardsFor.diff, -1);
  assert.equal(b1.metrics.cardsFor.pct, -50);
  assert.equal(b1.metrics.cardsFor.rank, 1);
  assert.equal(b1.metrics.cardsFor.of, 2);
  assert.equal(b1.metrics.cardsFor.tone, 'good');
  assert.equal(b1.metrics.cardsFor.ratio, -1);

  // Club 1: cardsAgainst = 3.0 vs avg 2.0 -> diff +1, rank #1, good
  assert.equal(b1.metrics.cardsAgainst.rank, 1);
  assert.equal(b1.metrics.cardsAgainst.tone, 'good');
  assert.equal(b1.metrics.netCards.value, 2);
  assert.equal(b1.metrics.netCards.avg, 0);
  assert.equal(b1.metrics.netCards.pct, null);
  assert.equal(b1.metrics.netCards.tone, 'good');

  // Missing fouls yield null foul metrics
  const noFoulsClubs = clubDisciplineRows([
    { home_id: '1', away_id: '2', home: 'A', away: 'B', home_yellow: 2, away_yellow: 2, home_red: 0, away_red: 0, home_fouls: null, away_fouls: null },
  ]);
  const bNoFouls = clubDisciplineBenchmarks(noFoulsClubs, '1');
  assert.equal(bNoFouls.metrics.foulsFor, null);
  assert.equal(bNoFouls.metrics.foulsPerCard, null);
  assert.equal(bNoFouls.metrics.cardsFor.tone, 'neutral');
  assert.equal(bNoFouls.metrics.netCards.tone, 'neutral');

  // Outlier-resistant scaling with 6 clubs: 1 extreme outlier clamps to ±1 while #2 also reaches ±1
  const synthetic = [
    { team_id: '1', team: 'Outlier', matches: 10, homeMatches: 5, awayMatches: 5, homeCardsFor: 2, awayCardsFor: 3, yellowsFor: 5, redsFor: 0, cardsFor: 5, cardsForPerMatch: 0.5, cardsAgainstPerMatch: 2.0, netCardsPerMatch: 1.5, homeCardsPerMatch: 0.4, awayCardsPerMatch: 0.6, foulsMatches: 0, foulsFor: 0, cardsForWithFouls: 0, foulsForPerMatch: null, foulsAgainstPerMatch: null, foulsPerCard: null },
    { team_id: '2', team: 'High', matches: 10, homeMatches: 5, awayMatches: 5, homeCardsFor: 10, awayCardsFor: 11, yellowsFor: 21, redsFor: 0, cardsFor: 21, cardsForPerMatch: 2.1, cardsAgainstPerMatch: 1.8, netCardsPerMatch: -0.3, homeCardsPerMatch: 2.0, awayCardsPerMatch: 2.2, foulsMatches: 0, foulsFor: 0, cardsForWithFouls: 0, foulsForPerMatch: null, foulsAgainstPerMatch: null, foulsPerCard: null },
    { team_id: '3', team: 'C', matches: 10, homeMatches: 5, awayMatches: 5, homeCardsFor: 9, awayCardsFor: 9, yellowsFor: 18, redsFor: 0, cardsFor: 18, cardsForPerMatch: 1.8, cardsAgainstPerMatch: 1.8, netCardsPerMatch: 0, homeCardsPerMatch: 1.8, awayCardsPerMatch: 1.8, foulsMatches: 0, foulsFor: 0, cardsForWithFouls: 0, foulsForPerMatch: null, foulsAgainstPerMatch: null, foulsPerCard: null },
    { team_id: '4', team: 'D', matches: 10, homeMatches: 5, awayMatches: 5, homeCardsFor: 9, awayCardsFor: 9, yellowsFor: 18, redsFor: 0, cardsFor: 18, cardsForPerMatch: 1.8, cardsAgainstPerMatch: 1.8, netCardsPerMatch: 0, homeCardsPerMatch: 1.8, awayCardsPerMatch: 1.8, foulsMatches: 0, foulsFor: 0, cardsForWithFouls: 0, foulsForPerMatch: null, foulsAgainstPerMatch: null, foulsPerCard: null },
    { team_id: '5', team: 'E', matches: 10, homeMatches: 5, awayMatches: 5, homeCardsFor: 9, awayCardsFor: 9, yellowsFor: 18, redsFor: 0, cardsFor: 18, cardsForPerMatch: 1.8, cardsAgainstPerMatch: 1.8, netCardsPerMatch: 0, homeCardsPerMatch: 1.8, awayCardsPerMatch: 1.8, foulsMatches: 0, foulsFor: 0, cardsForWithFouls: 0, foulsForPerMatch: null, foulsAgainstPerMatch: null, foulsPerCard: null },
    { team_id: '6', team: 'F', matches: 10, homeMatches: 5, awayMatches: 5, homeCardsFor: 9, awayCardsFor: 9, yellowsFor: 18, redsFor: 0, cardsFor: 18, cardsForPerMatch: 1.8, cardsAgainstPerMatch: 1.8, netCardsPerMatch: 0, homeCardsPerMatch: 1.8, awayCardsPerMatch: 1.8, foulsMatches: 0, foulsFor: 0, cardsForWithFouls: 0, foulsForPerMatch: null, foulsAgainstPerMatch: null, foulsPerCard: null },
  ];
  const bOutlier = clubDisciplineBenchmarks(synthetic, '1');
  const bHigh = clubDisciplineBenchmarks(synthetic, '2');
  assert.equal(bOutlier.metrics.cardsFor.ratio, -1);
  assert.equal(bHigh.metrics.cardsFor.ratio, 1);
});

test('team performance rows read from the club side, with a trailing 5-match average', () => {
  const data = {
    leagues: ['eliteserien', 'obosligaen'],
    teams: { '1': 'Viking', '2': 'Brann' },
    matches: [
      // [date, season, league, home, away, hg, ag, home change, home expected]
      ['2025-04-01', 2025, 0, '1', '2', 2, 0, 6, 2],
      ['2025-04-08', 2025, 0, '2', '1', 1, 1, 1, -1],
      ['2025-04-15', 2025, 0, '1', '2', 0, 1, -8, 3],
      ['2025-04-22', 2025, 0, '2', '1', 0, 3, -9, 1],
      ['2026-04-01', 2026, 1, '1', '2', 1, 0, 2, 2],
      ['2026-04-08', 2026, 1, '2', '1', 2, 2, 0, 0],
    ],
  };
  const rows = teamPerformanceRows(data, '1');
  assert.equal(rows.length, 6);
  // Home: 6 - 2 = +4. Away: -(1 - -1) = -2, and the opponent is named.
  assert.equal(rows[0].perf, 4);
  assert.equal(rows[1].perf, -2);
  assert.equal(rows[1].isHome, false);
  assert.equal(rows[1].opponent, 'Brann');
  assert.equal(rows[1].change, -1);
  assert.equal(rows[3].perf, 10);
  assert.equal(rows[4].league, 'obosligaen');
  // No average until five matches; then the mean of the last five.
  assert.equal(rows[3].avg, null);
  assert.equal(rows[4].avg, (4 - 2 - 11 + 10 + 0) / 5);
  assert.equal(rows[5].avg, (-2 - 11 + 10 + 0 + 0) / 5);
  // The rewind stops at its date.
  assert.equal(teamPerformanceRows(data, '1', { asof: '2025-12-31' }).length, 4);
  assert.deepEqual(teamPerformanceRows(data, '99'), []);
});

test('referee i18n keys exist in both English and Norwegian', () => {
  assertBothLanguages([
    'explore.referees.title', 'explore.referees.desc', 'team.tab.referees',
    'referees.col.fpc', 'referees.col.reds', 'referees.col.awayGap',
    'referees.how.title', 'referees.benefit', 'referees.drawback',
    'referees.min.five', 'referees.min.ten', 'referees.min.all', 'referees.emptyMin',
    'referees.showAllBtn', 'referees.obosNotice', 'referees.switchEliteserien',
    'referees.teamEliteserienFallback',
    'referees.section.overview', 'referees.section.clubs', 'referees.section.pairings',
    'referees.hero.cardsLabel', 'referees.hero.redSwingLabel', 'referees.hero.varLabel', 'referees.hero.awayTiltLabel',
    'referees.active.all', 'referees.active.only', 'referees.mode.byRef', 'referees.mode.byClub',
    'referees.pairings.intro', 'referees.pairings.clickHint', 'referees.pairings.title',
    'referees.clubs.viewChart', 'referees.clubs.viewTable', 'referees.clubs.factBestReds',
    'referees.style.title', 'referees.seasons.title', 'referees.seasons.y', 'referees.seasons.yRed', 'referees.appoint.stricter', 'referees.jump.appoint',
    'referees.feisty.title', 'referees.clubs.scatterTitle', 'referees.clubs.metricReds', 'referees.clubs.netRedsTitle',
    'referees.clubs.metricFpc', 'referees.clubs.netFpcTitle', 'referees.clubs.netFpcLead', 'referees.clubs.netFpcX',
    'referees.clubs.scatterFoulsTitle', 'referees.clubs.scatterFoulsLead', 'referees.clubs.scatterFoulsAria',
    'referees.clubs.foulsX', 'referees.clubs.foulsY',
    'referees.clubs.foulsQTopLeft', 'referees.clubs.foulsQTopRight', 'referees.clubs.foulsQBotLeft', 'referees.clubs.foulsQBotRight',
    'referees.clubs.scatterRedsTitle', 'referees.clubs.scatterRedsLead', 'referees.clubs.scatterRedsAria',
    'referees.clubs.redsX', 'referees.clubs.redsY',
    'referees.clubs.redsQTopLeft', 'referees.clubs.redsQTopRight', 'referees.clubs.redsQBotLeft', 'referees.clubs.redsQBotRight',
    'referees.clubs.scatterFpcTitle', 'referees.clubs.scatterFpcLead', 'referees.clubs.scatterFpcAria',
    'referees.clubs.fpcX', 'referees.clubs.fpcY',
    'referees.clubs.fpcQTopLeft', 'referees.clubs.fpcQTopRight', 'referees.clubs.fpcQBotLeft', 'referees.clubs.fpcQBotRight',
    'referees.clubs.tipFoulsNet', 'referees.clubs.tipRedsPerMatch', 'referees.clubs.tipFpc', 'referees.clubs.tipFpcSub',
    'referees.clubs.col.fpcAgainst', 'referees.clubs.colTip.fpcAgainst',
    'referees.drawer.openClub', 'referees.drawer.openRef', 'referees.drawer.colDiff',
    'referees.teamCard.title', 'referees.teamRecord.title',
    'referees.teamCard.meta', 'referees.teamCard.vsAvg', 'referees.teamCard.avgShort', 'referees.teamCard.rankOf',
    'referees.teamCard.favourable', 'referees.teamCard.unfavourable', 'referees.teamCard.leagueAvg',
    'referees.teamCard.rowCardsFor', 'referees.teamCard.rowCardsAgainst', 'referees.teamCard.rowFoulsFor',
    'referees.teamCard.rowFoulsAgainst', 'referees.teamCard.rowFpc',
    'referees.teamCard.totalsTitle', 'referees.teamCard.totalsMatches', 'referees.teamCard.opponents',
    'referees.teamCard.yellowShort', 'referees.teamCard.redShort', 'referees.teamCard.venueTitle', 'referees.teamCard.venueSub',
    'referees.teamCard.empty', 'referees.teamCard.showAllSeasons', 'referees.teamCard.compareAll',
    'referees.teamCard.rowTip', 'referees.teamCard.fpcOppNote', 'referees.teamCard.avgTotalsTip',
    'referees.explain.title', 'referees.explain.actual', 'referees.explain.expected', 'referees.explain.perf',
    'referees.explain.line', 'referees.explain.win', 'referees.explain.loss', 'referees.explain.example',
    'referees.tipInside', 'referees.tipOutside', 'referees.chanceNote', 'referees.chanceNoteClub', 'referees.how.chance',
  ]);
});

test('all classic scripts in HTML and Predict parse cleanly and have no duplicate top-level declarations', () => {
  assert.ok(indexScripts.includes('app.js'));
  const lazy = Object.keys(headData.VIEW_CODE).flatMap(viewFiles).filter((file) => file.endsWith('.js'));
  const allAppScripts = [...new Set([...indexScripts, 'i18n/en.js', 'i18n/no.js', ...lazy, 'app/search.js'])];
  const seen = new Map();
  const dupes = [];
  for (const rel of allAppScripts) {
    const filePath = path.join(PUBLIC_DIR, rel);
    assert.ok(fs.existsSync(filePath), `missing script: ${rel}`);
    const code = fs.readFileSync(filePath, 'utf8');
    new vm.Script(code, { filename: rel });
    for (const [idx, line] of code.split(/\r?\n/).entries()) {
      const m = line.match(/^(?:async\s+)?function\s+([A-Za-z_$][\w$]*)|^(?:const|let|var)\s+([A-Za-z_$][\w$]*)/);
      if (!m) continue;
      const name = m[1] || m[2];
      if (seen.has(name)) dupes.push(`${name}: ${seen.get(name)} vs ${rel}:${idx + 1}`);
      else seen.set(name, `${rel}:${idx + 1}`);
    }
  }
  assert.deepEqual(dupes, []);

  // Also check model.html scripts parse cleanly.
  const modelHtml = fs.readFileSync(path.join(PUBLIC_DIR, 'model.html'), 'utf8');
  const modelScripts = [...modelHtml.matchAll(/<script\s+src="\/([^"]+)"\s+defer><\/script>/g)].map((m) => m[1]);
  for (const rel of modelScripts) {
    const filePath = path.join(PUBLIC_DIR, rel);
    assert.ok(fs.existsSync(filePath), `missing script: ${rel}`);
    new vm.Script(fs.readFileSync(filePath, 'utf8'), { filename: rel });
  }
});

/* A script that is not in the page yet cannot be called: what the page's own scripts use of a view's is
   behind a gate (withCode, needCode, a typeof, or a view that is only drawn once its code is in), and a view's
   files find everything they use among themselves and the page's own. New uses must join the list knowingly. */
test('no script calls into one that may not be loaded', () => {
  const read = (rel) => fs.readFileSync(path.join(PUBLIC_DIR, rel), 'utf8');
  const strip = (code) => code.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '').replace(/\s\/\/ .*$/gm, '').replace(/if \(typeof module[\s\S]*$/, '');
  const app = [...new Set([...indexScripts, ...Object.keys(headData.VIEW_CODE).flatMap(viewFiles).filter((f) => f.endsWith('.js') && !f.startsWith('i18n/')), 'app/search.js'])];
  const declared = new Map();
  for (const file of app) for (const [, name] of strip(read(file)).matchAll(/^(?:async\s+)?(?:function|const|let)\s+([A-Za-z_$][\w$]*)/gm)) declared.set(name, file);
  const uses = (files) => {
    const found = new Set();
    for (const file of files) {
      const code = strip(read(file));
      for (const [, name] of code.matchAll(/(?<![\w$.'-])([A-Za-z_$][\w$]*)\s*(?=\()/g)) {
        const home = declared.get(name);
        if (home && !files.includes(home) && !indexScripts.includes(home) && !code.includes(`typeof ${name}`)
          && !new RegExp(`(?:const|let|function) ${name}\\b`).test(code)) found.add(name);
      }
    }
    return [...found].sort();
  };
  assert.deepEqual(uses(indexScripts), [
    'animFrame', 'animSetSpeed', 'animStart', 'animStop', 'animView', 'applyScenarioParameter', 'closeSearch',
    'drawCompareHistory', 'drawTeamChart', 'drawTeamShape', 'openShareSheet', 'populateCompare',
    'renderAttackMap', 'renderBest', 'renderCompare', 'renderEurope', 'renderGrid', 'renderLadder', 'renderLuck', 'renderMatchView', 'renderMatches', 'renderModelCard', 'renderMountain', 'renderOverview',
    'renderPlayoff', 'renderPoints', 'renderRatings', 'renderReferees', 'renderReview', 'renderStandings', 'renderTeamView', 'renderWhatIf',
    'shareFinishGrid', 'showSearch',
  ]);
  const referee = ['cardScale', 'expectedCards', 'expectedCardsReach', 'pointsResidualSd', 'refereeOverview'];
  const allowed = {
    overview: ['beatShare', 'createClient', 'currentRoundIndex', 'fixed', 'humanRanks', 'percentText', 'predictConfig', 'roundStatus',
      'seasonHighlights', 'seasonSeries', 'shareRace', 'shareTitleRace', 'uidHash'],
    grid: ['initLadderAnimation', 'openScenario', 'scenarioWarm', 'updateLadderAnimationFrame'],
    europe: ['renderEuropeMatch'],      // drawn only once 'europe:match' is in (viewKey)
    'europe:match': referee,
    ladder: ['openScenario', 'scenarioWarm'],
    team: ['clubDisciplineBenchmarks', 'clubDisciplineRows', 'refereeFilter', 'refereeSwitchGroup', 'shareClub'],
    match: referee, compare: [...referee, 'shareMatch'], scenario: ['shareFinish'],
    share: ['overviewRound', 'overviewTitleRace', 'scenarioAvoidTie', 'scenarioByDate', 'scenarioDeciders', 'scenarioOutcome', 'scenarioOwner', 'scenarioRequest', 'whatIfPrepare'],
  };
  for (const key of Object.keys(headData.VIEW_CODE)) {
    const files = viewFiles(key).filter((f) => f.endsWith('.js') && !f.startsWith('i18n/'));
    const extra = uses(files).filter((name) => !(allowed[key] || (key === 'predict' ? allowed.share : [])).includes(name));
    assert.deepEqual(extra, [], `the ${key} view calls into files it does not bring`);
  }
});

/* dateText writes the names itself, since the browser's formatter is slow to make: the same words as it. */
test('dates read as Intl writes them', () => {
  const was = i18n.getLang();
  for (const [lang, locale] of [['no', 'nb-NO'], ['en', 'en-GB']]) {
    i18n.setLang(lang);
    for (const weekday of [undefined, 'short', 'long']) for (const day of [undefined, 'numeric']) for (const month of ['short', 'long']) for (const year of [undefined, 'numeric']) {
      if (weekday && !day) continue;
      const options = { weekday, day, month, year, timeZone: 'UTC' };
      const format = new Intl.DateTimeFormat(locale, options);
      for (let n = 0; n < 366; n += 1) {
        const date = new Date(Date.UTC(2028, 0, 1 + n, 12));
        assert.equal(helpers.dateText(date, options), format.format(date), `${locale} ${JSON.stringify(options)}`);
      }
    }
  }
  i18n.setLang(was);
});

/* A view shows a word's key when its set is missing: every key written out in a file is in the page's own
   words or in a set the view brings. */
test('each view brings the words it uses', () => {
  const keysOf = (file) => [...fs.readFileSync(path.join(PUBLIC_DIR, file), 'utf8').matchAll(/^\s+'([^']+)':|(?<=', )'([a-z][\w.]+)':/gm)].map((m) => m[1] || m[2]);
  const home = new Map(Object.entries(headData.WORDS.no).flatMap(([set, file]) => keysOf(file).map((key) => [key, set])));
  const missing = [];
  const check = (what, files, sets) => {
    for (const file of files) {
      const code = fs.readFileSync(path.join(PUBLIC_DIR, file), 'utf8');
      for (const [, key] of code.matchAll(/\bt\(\s*'([^']+)'/g)) if (home.has(key) && !sets.has(home.get(key))) missing.push(`${what}: ${key} (${file})`);
    }
  };
  check('every page', [...indexScripts, 'app/search.js'], new Set(['core']));
  for (const [key, names] of Object.entries(headData.VIEW_CODE)) {
    const sets = new Set(['core', ...names.filter((name) => name.startsWith('words:')).map((name) => name.slice(6))]);
    check(key, viewFiles(key).filter((f) => f.endsWith('.js') && !f.startsWith('i18n/')), sets);
  }
  const marked = [...indexHtml.matchAll(/data-i18n="([^"]+)"/g)].map((m) => m[1]).filter((key) => home.get(key) !== 'core');
  assert.deepEqual([...missing, ...marked], []);
});

test('all stylesheets linked from HTML pages exist and have balanced braces', () => {
  for (const htmlName of ['index.html', 'model.html', '404.html', 'personvern.html', 'kontakt.html']) {
    const html = fs.readFileSync(path.join(PUBLIC_DIR, htmlName), 'utf8');
    const sheets = [...html.matchAll(/<link\s+rel="stylesheet"\s+href="\/([^"]+)">/g)].map((m) => m[1]);
    assert.ok(sheets.length > 0, `no stylesheets in ${htmlName}`);
    for (const rel of sheets) {
      const filePath = path.join(PUBLIC_DIR, rel);
      assert.ok(fs.existsSync(filePath), `missing stylesheet ${rel} in ${htmlName}`);
      const css = fs.readFileSync(filePath, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/'[^']*'|"[^"]*"/g, '');
      let depth = 0;
      for (const ch of css) {
        if (ch === '{') depth += 1;
        else if (ch === '}') depth -= 1;
        assert.ok(depth >= 0, `unexpected closing brace in ${rel}`);
      }
      assert.equal(depth, 0, `unclosed brace in ${rel}`);
    }
  }
});

/* The design system's scale (docs/frontend.md, "Design system"): a font size, a gap, a padding or a
   margin written in rem is a step of it. review.css is the season story, a design of its own. */
test('the European page: where a competition is, and what is settled for a club', () => {
  const eu = require('../public/app/europe.js');
  const none = { playoff: [], r16: [], qf: [], sf: [], final: [] };
  const club = (place, reach) => ({ place, reach });
  const data = { rounds: 8, done: false, table: [club(3, { top24: 1, r16: 0.9, qf: 0.4, sf: 0, final: 0 }), club(20, { top24: 0.5 }), club(30)],
    matches: [{ r: 1, score: [1, 0] }, { r: 2 }], ties: none };
  assert.equal(eu.europeStage(data), 'league');
  assert.equal(eu.europeStep(data), '2');
  assert.deepEqual(eu.europeSteps(data), ['1', '2', '3', '4', '5', '6', '7', '8']);
  assert.deepEqual(eu.europeCell(data, 0, 'playoff'), { state: 'in', p: 1 });
  assert.deepEqual(eu.europeCell(data, 1, 'playoff'), { state: 'open', p: 0.5 });
  assert.deepEqual(eu.europeCell(data, 2, 'qf'), { state: 'open', p: null });       // no odds: not a zero
  const done = { ...data, done: true, matches: [{ r: 1, score: [1, 0] }] };
  assert.equal(eu.europeStage(done), 'playoff');
  assert.equal(eu.europeCell(done, 0, 'playoff').state, 'skip');
  assert.equal(eu.europeCell(done, 0, 'r16').state, 'in');
  assert.equal(eu.europeCell(done, 2, 'playoff').state, 'out');
  const played = { ...done, ties: { ...none, playoff: [{ c: [1, 5], won: 5 }] } };
  assert.equal(eu.europeStage(played), 'r16');
  assert.equal(eu.europeCell(played, 1, 'playoff').state, 'in');
  // The rounds go on into the knockouts once they are drawn, and the one to open on is the next to be played.
  const legs = { ...done, ties: { ...none, playoff: [{ c: [1, 5], legs: [{ r: 'playoff', score: [1, 0] }, { r: 'playoff' }] }] } };
  assert.equal(eu.europeSteps(legs).at(-1), 'playoff');
  assert.equal(eu.europeStep(legs), 'playoff');
  assert.equal(eu.europeStep(done), '8');
  assert.equal(eu.europeCell(played, 1, 'r16').state, 'out');
  const curve = [[5, 0], [6, 0], [7, 0.2], [8, 0.95], [9, 1], [10, 1]];
  assert.equal(eu.europeEnough(curve), 8);
  assert.equal(eu.europeEnough([[5, 0.1]]), null);
  assert.deepEqual(eu.europeWindow(curve).map(([points]) => points), [6, 7, 8, 9]);
});

test('the European bracket: every tie in the half its winner comes out of', () => {
  const eu = require('../public/app/europe.js');
  const ties = { playoff: [], r16: [], qf: [], sf: [], final: [] };
  const table = Array.from({ length: 36 }, (_, k) => ({ place: k + 1 }));
  // Before the draw a seat has the two places that lead to it: 15 and 16 against 17 and 18 (the table's index is place - 1).
  const open = { ties, table, done: true };
  const sides = eu.europeSides(open, eu.europeSeats(open), 'playoff', 0, 0);
  assert.deepEqual(sides.map((side) => side.clubs), [[14, 15], [16, 17]]);
  assert.equal(sides[0].chances, null);                    // settled places: no chance beside them
  // The quarter-final decides which half a play-off's winner was in, though the file lists the ties the other way round.
  const playoff = [{ c: [14, 17], won: 14, path: 0 }, { c: [15, 16], won: 16, path: 0 }];
  const r16 = [{ c: [0, 16], path: 0, half: 0 }, { c: [1, 14], path: 0, half: 1 }];
  const seats = eu.europeSeats({ ties: { ...ties, playoff, r16 }, table, done: true });
  assert.deepEqual(seats.r16.map((half) => half[0].c), [[0, 16], [1, 14]]);
  assert.deepEqual(seats.playoff.map((half) => half[0].won), [16, 14]);
  // An open quarter-final waits for the winner of a tie that is played, and for both clubs of one that is not.
  const next = eu.europeSides({ ties, table, done: true }, eu.europeSeats({ ties: { ...ties, r16: [{ ...r16[0], won: 0 }, r16[1]] }, table, done: true }), 'qf', 0, 0);
  assert.deepEqual(next[0].clubs, [0]);
});

test('the European bracket is one half until the last 16 is drawn, and then each club stands in its own', () => {
  const eu = require('../public/app/europe.js');
  const none = { playoff: [], r16: [], qf: [], sf: [], final: [] };
  const table = Array.from({ length: 36 }, (_, k) => ({ place: k + 1 }));
  const playoff = [{ c: [14, 17], won: 14, path: 0 }, { c: [15, 16], path: 0 }];
  const r16 = [{ c: [0, 14], path: 0, half: 0 }, { c: [1, 16], path: 0, half: 1 }];
  const spots = { r16: [[[], [[14, 1], [16, 0.6], [15, 0.4]]]], sf: [[[[1, 0.5], [0, 0.4], [16, 0.2], [14, 0.1]], []]] };
  assert.equal(eu.europeHalved({ ties: none }), false);
  assert.equal(eu.europeHalved({ ties: { ...none, playoff } }), false);
  assert.equal(eu.europeHalved({ ties: { ...none, playoff, r16: r16.map(({ half, ...tie }) => tie) } }), false);   // listed, halves not known
  assert.equal(eu.europeHalved({ ties: { ...none, playoff, r16 } }), true);
  // One seat for both halves: the likeliest of both ties, and once both are played their winners.
  const open = { ties: { ...none, playoff }, table, spots, done: true };
  assert.deepEqual(eu.europeSides(open, eu.europeSeats(open), 'r16', null, 0)[1].clubs, [14, 16]);
  const settled = { ...open, ties: { ...none, playoff: [playoff[0], { ...playoff[1], won: 16 }] } };
  const winners = eu.europeSides(settled, eu.europeSeats(settled), 'r16', null, 0)[1];
  assert.deepEqual([winners.clubs, winners.chances], [[14, 16], null]);
  // Drawn: the chances are listed for both halves together, and a half has its own clubs only.
  const drawn = { ...open, ties: { ...none, playoff, r16 } };
  const semi = [0, 1].map((half) => eu.europeSides(drawn, eu.europeSeats(drawn), 'sf', half, 0)[0].clubs);
  assert.deepEqual(semi, [[0, 14], [1, 16]]);
});

test('the European page: what a club waits for and its distance to the line', () => {
  const eu = require('../public/app/europe.js');
  const none = { playoff: [], r16: [], qf: [], sf: [], final: [] };
  const table = Array.from({ length: 36 }, (_, i) => ({ place: i + 1, points: 36 - i }));
  const open = { done: false, table, ties: none, matches: [{ h: 0, a: 1, score: [2, 1] }, { h: 1, a: 2, score: [0, 0] }, { h: 2, a: 1, score: [0, 3] }, { h: 1, a: 3 }] };
  assert.equal(eu.europeNext(open, 1).match, open.matches[3]);
  assert.equal(eu.europeNext(open, 0).kind, 'wait');
  assert.deepEqual(eu.europeLine(open, 23), { in: true, by: 1 });
  assert.deepEqual(eu.europeLine(open, 26), { in: false, by: 3 });
  const done = { ...open, done: true, matches: [] };
  assert.deepEqual(eu.europeNext(done, 7), { kind: 'draw', stage: 'r16' });
  assert.deepEqual(eu.europeNext(done, 8), { kind: 'draw', stage: 'playoff' });
  assert.deepEqual(eu.europeNext(done, 24), { kind: 'out', stage: 'league' });
  const tie = { c: [8, 23], won: null, legs: [{ score: [1, 0] }, { h: 8, a: 23 }] };
  const drawn = { ...done, ties: { ...none, playoff: [tie] } };
  assert.equal(eu.europeNext(drawn, 23).match, tie.legs[1]);
  tie.won = 8;
  assert.equal(eu.europeNext(drawn, 23).kind, 'out');
  assert.deepEqual(eu.europeNext(drawn, 8), { kind: 'draw', stage: 'r16' });
  // A followed club opens its own competition; one that never came through the qualifying, the one it went out of.
  const all = { matches: [{ comp: 'clq', home_id: 7 }, { comp: 'el', away_id: 7 }, { comp: 'ecl', home_id: 9 }, { comp: 'elq', home_id: 6 }, { comp: 'eclq', home_id: 6 }],
    clubs: [{ id: 5, comp: 'el' }] };
  assert.equal(eu.europeHome(all, '6'), 'ecl');
  assert.equal(eu.europeHome(all, '5'), 'el');             // knocked down from the Champions League, no new match yet
  assert.equal(eu.europeHome(all, '7'), 'el');
  assert.equal(eu.europeHome(all, '8'), 'cl');
});

test('the European qualifying: its rounds come before the league phase, and before the draw they are all there is', () => {
  const eu = require('../public/app/europe.js');
  const none = { playoff: [], r16: [], qf: [], sf: [], final: [] };
  const tie = (r, won) => ({ r, c: [0, 1], goals: [3, 2], won, legs: [{ r, h: 1, a: 0, score: [1, 0] }, { r, h: 0, a: 1, ...(won == null ? {} : { score: [3, 1] }) }] });
  const summer = { rounds: 8, done: false, table: [], matches: [], ties: none, qualifying: { clubs: [], ties: [tie('q1', 0), tie('q2')] } };
  assert.equal(eu.europeStage(summer), 'qualifying');
  assert.deepEqual(eu.europeSteps(summer), ['q1', 'q2']);
  assert.equal(eu.europeStep(summer), 'q2');
  const autumn = { ...summer, qualifying: { clubs: [], ties: [tie('q1', 0), tie('qpo', 0)] }, table: [{ place: 1 }], matches: [{ r: 1, h: 0, a: 1 }] };
  assert.equal(eu.europeStage(autumn), 'league');
  assert.deepEqual(eu.europeSteps(autumn).slice(0, 3), ['q1', 'qpo', '1']);
  assert.equal(eu.europeStep(autumn), '1');
});

test('a tie in the European qualifying: the total and its matches, the same club first in both', () => {
  const before = { europeDay: global.europeDay, t: global.t };
  Object.assign(global, { europeDay: (date) => date, t: (key) => key });
  const { europeTieFigures } = require('../public/app/europe.js');
  const legs = [{ h: 1, a: 0, date: '7.7.', time: '18:00', score: [2, 1] }, { h: 0, a: 1, date: '14.7.', time: '19:00', score: [1, 0] }];
  assert.deepEqual(europeTieFigures({ c: [0, 1], goals: [2, 2], legs, won: 0, end: 'pen' }), { main: '2–2', under: '1–2, 1–0 europe.afterShort.pen' });
  assert.deepEqual(europeTieFigures({ c: [0, 1], goals: [1, 2], legs: [legs[0], { ...legs[1], score: undefined }] }), { main: '1–2', under: '1–2, 14.7.' });
  assert.deepEqual(europeTieFigures({ c: [0, 1], goals: null, legs: legs.map(({ score, ...leg }) => leg) }), { main: '7.7.', under: '18:00' });
  Object.assign(global, before);
});

test('every club in Europe has its crest, and every match played its own file', () => {
  const root = path.join(__dirname, '..');
  const data = JSON.parse(fs.readFileSync(path.join(root, 'data', 'europe.json'), 'utf8'));
  const crests = fs.readdirSync(path.join(PUBLIC_DIR, 'logos', 'europe')).filter((name) => name.endsWith('.webp'));
  const theirs = Object.keys(data.names).filter((club) => !data.clubs[club]);
  assert.ok(crests.length >= theirs.length, `${crests.length} crests for ${theirs.length} clubs`);
  const match = JSON.parse(fs.readFileSync(path.join(root, 'data', 'europe', fs.readdirSync(path.join(root, 'data', 'europe'))[0]), 'utf8'));
  const pitch = require('../public/app/pitch-extras.js');
  assert.ok(pitch.lineupMatchEvents(match.lineups).every((event) => event.name));
});

test('a European match: its goal grid adds up to its odds', () => {
  const { europePriced } = require('../public/app/europe-match.js');
  assert.equal(europePriced({ p: [0.5, 0.3, 0.2] }), null);
  // simulation/europe.py, score_odds(1.8, 0.9)
  const { grid, odds } = europePriced({ p: [0.586, 0.229, 0.185], goals: [1.8, 0.9] });
  const sum = (keep) => grid.reduce((all, row, i) => all + row.reduce((a, p, j) => a + (keep(i, j) ? p : 0), 0), 0);
  assert.ok(Math.abs(sum(() => true) - 1) < 1e-9);
  assert.ok(Math.abs(sum((i, j) => i > j) - odds.home_win) < 0.001);
  assert.ok(Math.abs(sum((i, j) => i === j) - odds.draw) < 0.001);
});

test('a European match: which leg it is, and the two of them together', () => {
  const { europeAggregate } = require('../public/app/europe-match.js');
  assert.equal(europeAggregate({ score: [2, 1] }), null);                                         // the league phase
  assert.deepEqual(europeAggregate({ leg: { n: 2, score: [2, 1] } }), [1, 2]);                     // the other leg had them the other way round
  assert.deepEqual(europeAggregate({ score: [3, 0], leg: { n: 2, score: [2, 1] } }), [4, 2]);
  assert.equal(europeAggregate({ leg: { n: 1 } }), null);
});

test('type and spacing in the stylesheets stay on the scale', () => {
  const TYPE_PX = [8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 24, 28, 32, 36, 40, 44, 48];
  const SPACE_PX = [0, 1, 2, 4, 6, 8, 10, 12, 16, 20, 24, 28, 32, 40, 48, 56, 64, 72, 80, 96];
  const stylesDir = path.join(PUBLIC_DIR, 'styles');
  const files = [...fs.readdirSync(stylesDir).filter((f) => f.endsWith('.css') && f !== 'review.css').map((f) => path.join(stylesDir, f)),
    path.join(PUBLIC_DIR, 'predict.css')];
  const off = [];
  for (const file of files) {
    const css = fs.readFileSync(file, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
    for (const [, prop, value] of css.matchAll(/(?<![\w-])(font-size|(?:row-|column-)?gap|(?:padding|margin)(?:-[a-z-]+)?)\s*:\s*([^;}]+)/g)) {
      // clamp(), calc() and max() mix units: only the plain values are steps.
      let plain = value;
      while (/\([^()]*\)/.test(plain)) plain = plain.replace(/[\w-]*\([^()]*\)/g, '');
      const scale = prop === 'font-size' ? TYPE_PX : SPACE_PX;
      for (const [, rem] of plain.matchAll(/(?<![\w.])-?(\d*\.?\d+)rem\b/g)) {
        if (!scale.includes(Number(rem) * 16)) off.push(`${path.basename(file)}: ${prop}: ${value.trim()}`);
      }
    }
  }
  assert.deepEqual(off, []);
});

const {
  ladderTeams, ladderStats, ladderTicks, packLadderLanes, layoutLadder,
} = require('../public/app/ladder.js');

test('ladderTeams sorts descending, computes neighbour gaps, and filters by division', () => {
  const reports = {
    eliteserien: {
      table: [
        { team: 'Viking', team_id: 2, rating: 1848.6, rating_change: 38, position: 2 },
        { team: 'Bodø/Glimt', team_id: 1, rating: 1913.1, rating_change: 73, position: 1 },
        { team: 'Start', team_id: 3, rating: 1497.3, rating_change: 3, position: 16 },
      ],
    },
    obosligaen: {
      table: [
        { team: 'Strømsgodset', team_id: 4, rating: 1563.3, rating_change: 107, position: 1 },
        { team: 'Raufoss', team_id: 5, rating: 1180.6, rating_change: -128, position: 16 },
      ],
    },
  };
  const all = ladderTeams(reports, 'all');
  assert.deepEqual(all.map((t) => t.team), ['Bodø/Glimt', 'Viking', 'Strømsgodset', 'Start', 'Raufoss']);
  assert.equal(all[0]._rank, 1);
  assert.equal(all[0].gapAbove, null);
  assert.ok(Math.abs(all[0].gapBelow - 64.5) < 1e-6);
  assert.equal(all[1].aboveTeam, 'Bodø/Glimt');
  assert.equal(all[4].gapBelow, null);

  const es = ladderTeams(reports, 'eliteserien');
  assert.deepEqual(es.map((t) => t.team), ['Bodø/Glimt', 'Viking', 'Start']);
  assert.equal(es[2]._rank, 3);
});

test('ladderStats computes averages, overlap, and crossover count', () => {
  const reports = {
    eliteserien: { table: [{ team: 'A', team_id: 1, rating: 1700 }, { team: 'B', team_id: 2, rating: 1500 }] },
    obosligaen: { table: [{ team: 'C', team_id: 3, rating: 1560 }, { team: 'D', team_id: 4, rating: 1300 }] },
  };
  const stats = ladderStats(ladderTeams(reports, 'all'));
  assert.equal(stats.byTier[1].avg, 1600);
  assert.equal(stats.byTier[2].avg, 1430);
  assert.equal(stats.overlap, 60);
  assert.equal(stats.crossoverCount, 1);

  // Zero-overlap case
  const clean = ladderStats([
    { team: 'A', teamId: '1', rating: 1700, tier: 1 },
    { team: 'B', teamId: '2', rating: 1400, tier: 2 },
  ]);
  assert.equal(clean.overlap, 0);
  assert.equal(clean.crossoverCount, 0);
});

test('packLadderLanes packs tight clusters into compact non-overlapping lanes without staircase cascade', () => {
  // 2026-like dense mid-table cluster across 1080px (1181..1913)
  const ratings = [1913, 1849, 1742, 1698, 1691, 1690, 1668, 1604, 1602, 1595, 1588, 1570, 1559, 1545, 1531, 1497];
  const teams = ratings.map((r, i) => ({ team: `T${i}`, teamId: String(i), rating: r, tier: 1 }));
  const xOf = (r) => 24 + ((r - 1181) / (1913 - 1181)) * 1032;
  const minSep = 38;
  const depth = packLadderLanes(teams, xOf, minSep);
  assert.ok(depth <= 4, `expected compact <= 4 lanes, got ${depth}`);
  // Verify zero horizontal overlap within every lane
  for (let lane = 0; lane < depth; lane += 1) {
    const xs = teams.filter((t) => t._lane === lane).map((t) => xOf(t.rating)).sort((a, b) => a - b);
    for (let i = 1; i < xs.length; i += 1) {
      assert.ok(xs[i] - xs[i - 1] >= minSep - 1e-6, `overlap in lane ${lane}: ${xs[i - 1]} vs ${xs[i]}`);
    }
  }
});

test('ladderTicks chooses clean monotonic ticks across wide, narrow, and zoomed spans', () => {
  for (const [low, high, width, compact] of [[1181, 1913, 1100, false], [1181, 1913, 360, true], [1497, 1913, 1100, false]]) {
    const ticks = ladderTicks(low, high, width, compact);
    assert.ok(ticks.length >= 2);
    for (let i = 1; i < ticks.length; i += 1) {
      assert.ok(ticks[i].value > ticks[i - 1].value);
    }
  }
});

test('layoutLadder produces valid split-axis coordinates, stems, and compact mode', () => {
  const reports = {
    eliteserien: {
      table: [
        { team: 'Bodø/Glimt', team_id: 1, rating: 1913 },
        { team: 'Viking', team_id: 2, rating: 1849 },
        { team: 'Rosenborg', team_id: 3, rating: 1742 },
        { team: 'Start', team_id: 4, rating: 1497 },
      ],
    },
    obosligaen: {
      table: [
        { team: 'Strømsgodset', team_id: 5, rating: 1563 },
        { team: 'Raufoss', team_id: 6, rating: 1181 },
      ],
    },
  };
  const teams = ladderTeams(reports, 'all');
  const wide = layoutLadder(teams, { clientWidth: 1100 });
  assert.equal(wide.compact, false);
  assert.equal(wide.split, true);
  assert.ok(teams.every((t) => t._stemH > 0), 'every club on wide strip has a positive drop-stem');
  assert.equal(teams.find((t) => t.team === 'Bodø/Glimt')._side, 'above');
  assert.equal(teams.find((t) => t.team === 'Strømsgodset')._side, 'below');

  const narrow = layoutLadder(teams, { clientWidth: 360 });
  assert.equal(narrow.compact, true);
  assert.equal(narrow.heightPx, 78);
});

test('expectedCards matches the Python reference (referee_card_fixtures.py)', () => {
  // The card rows the cases read, frozen by referee_card_fixtures.py (public/data is built, not in git).
  const data = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'referee_card_rows.json'), 'utf8'));
  const rows = expandReferees(data);
  const { rivalry: table, cases } = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'expected_cards.json'), 'utf8'));
  for (const [a, b, v] of table) { assert.equal(rivalry(a, b), v); assert.equal(rivalry(b, a), v); }
  assert.ok(cases.some((f) => f.expected && f.expected.rivalry > 0), 'a derby among the fixtures');
  for (const f of cases) {
    const got = expectedCards(rows, 'eliteserien', f.date, f.home_id, f.away_id, f.referee, f.gap);
    if (f.expected === null) { assert.equal(got, null, f.match_id); continue; }
    const close = (a, b, what) => assert.ok(Math.abs(a - b) < 1e-6, `${f.match_id} ${what}: ${a} vs ${b}`);
    close(got.league, f.expected.league, 'league'); close(got.referee, f.expected.referee, 'referee'); close(got.derby, f.expected.derby, 'derby');
    for (const s of ['home', 'away']) for (const k of ['mu', 'own', 'opp', 'venue']) close(got[s][k], f.expected[s][k], s + '.' + k);
    for (const s of ['home', 'away']) close(got[s].where * got[s].strength * Math.exp(0.1261 / 2), got[s].venue, s + ' where x strength');
    assert.ok(got.home.where < 1 && got.away.where > 1, 'home below an average side, away above');
  }
  assert.equal(expectedCards(rows, 'obosligaen', '2026-07-01', 1, 2, 'X', 0), null);
});

test('expectedCardsSeries gives every match what expectedCards gives it, in one walk', () => {
  const data = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'referee_card_rows.json'), 'utf8'));
  const rows = expandReferees(data);
  const series = expectedCardsSeries(rows, 'eliteserien');
  const es = rows.filter((r) => r.league === 'eliteserien');
  const firstDay = es.reduce((d, r) => (r.date < d ? r.date : d), '9999');
  assert.equal(series.size, es.filter((r) => r.date > firstDay).length, 'every match after the first day');
  for (const r of es.filter((_, i) => i % 53 === 0 && _.date > firstDay)) {
    const one = expectedCards(rows, 'eliteserien', r.date, r.home_id, r.away_id, r.referee, (r.home_xpts || 0) - (r.away_xpts || 0));
    const got = series.get(String(r.match_id));
    for (const [a, b] of [[got.home, one.home.mu], [got.away, one.away.mu], [got.referee, one.referee], [got.league, one.league]]) assert.ok(Math.abs(a - b) < 1e-12, r.match_id);
  }
  const reach = expectedCardsReach(rows, 'eliteserien');
  const furthest = Math.max(...[...series.values()].map((x) => Math.abs(x.home + x.away - x.league)));
  assert.equal(reach, furthest, 'the furthest any match has been from its day’s average');
  assert.equal(cardScale(3, 3, reach).value, 50, 'the average sits in the middle');
  assert.equal(cardScale(3 + reach, 3, reach).value, 100, 'the furthest match reaches the end');
  assert.ok(Math.abs(cardScale(3 - reach / 4, 3, reach).value - 25) < 1e-9, 'square-root spaced: a quarter of the reach goes half way');
  assert.equal(cardScale(3 + 2 * reach, 3, reach).value, 100, 'a value further out widens the scale');
});

test('referee pages: the rule pages.py writes them by, the residuals and the card minutes', () => {
  const row = (id, ref, league = 'eliteserien') => ({ match_id: id, referee: ref, league, home_id: 'a', away_id: 'b', home: 'A', away: 'B',
    home_yellow: 2, away_yellow: 1, home_red: 0, away_red: 0 });
  const rows = [...Array.from({ length: REF_PAGE_FROM }, (_, i) => row(`m${i}`, 'Ola')),
    ...Array.from({ length: REF_PAGE_FROM - 1 }, (_, i) => row(`n${i}`, 'Kari')), row('o1', 'Kari', 'obosligaen')];
  assert.deepEqual(refereePageNames(rows), ['Ola'], 'ten Eliteserien matches; OBOS-ligaen does not count');
  const series = new Map(rows.map((r) => [r.match_id, { home: 1.5, away: 1.5, referee: 1 }]));
  const clubs = refereeClubResiduals(rows, 'Ola', series);
  const a = clubs.find((c) => c.team_id === 'a');
  assert.equal(a.matches, REF_PAGE_FROM);
  assert.ok(Math.abs(a.perMatch - 0.5) < 1e-12 && Math.abs(a.sd - Math.sqrt(1.5)) < 1e-12);
  const minutes = cardMinuteShares([{ cards_at: [{ minute: 1 }, { minute: 15 }, { minute: 16 }, { minute: 47 }, { minute: 90 }, { minute: 95 }] }, { cards_at: null }]);
  assert.equal(minutes.matches, 1);
  assert.deepEqual(minutes.shares.map((v) => v * 6), [2, 1, 0, 1, 0, 2]);
});

test('a referee is read against the league in his own seasons, and the funnel band never narrows below Poisson', () => {
  const m = (id, season, date, cards, ref = 'X') => ({ match_id: id, season, date, referee: ref, home_yellow: cards, away_yellow: 0, home_red: 0, away_red: 0,
    home_fouls: null, away_fouls: null, home_pens: null, away_pens: null });
  const league = [m('a', 2020, '2020-05-01', 2, 'Y'), m('b', 2020, '2020-05-02', 2, 'Y'), m('c', 2026, '2026-05-01', 4, 'Y'), m('d', 2026, '2026-05-02', 4)];
  // Only 2026 for X: the league's 2026 level (4), not the all-season one (3).
  assert.equal(refereeBenchmark([league[3]], league).cards, 4);
  const both = [m('e', 2020, '2020-06-01', 1), m('f', 2026, '2026-06-01', 1)];
  assert.equal(refereeBenchmark(both, league).cards, 3, 'a season each, alike');
  assert.ok(refereeBenchmark(both, league, { half: 1 }).cards > 3, 'the newer season weighs more');
  assert.equal(refereeBenchmark(both, league).fouls, null, 'no fouls known');
  assert.equal(refereeBenchmark(both, league).foulsPerCard, null, 'no fouls, no fouls per card');
  const fouled = [{ ...m('g', 2021, '2021-06-01', 2), home_fouls: 10, away_fouls: 10 }, { ...m('h', 2021, '2021-06-02', 3), home_fouls: 12, away_fouls: 8 }];
  assert.equal(refereeBenchmark([fouled[0]], fouled).foulsPerCard, 8, 'the season’s 40 fouls over its 5 cards');
  const series = new Map([['a', { home: 1, away: 1 }], ['b', { home: 1, away: 1 }]]);
  const exact = [m('a', 2020, '2020-05-01', 1), m('b', 2020, '2020-05-02', 1)].map((r) => ({ ...r, away_yellow: 1 }));
  assert.equal(cardDispersion(exact, series), 1, 'no spread: Poisson stays the floor');
  const wide = [m('a', 2020, '2020-05-01', 5), m('b', 2020, '2020-05-02', 0)];
  assert.ok(cardDispersion(wide, series) > 1);
});

test('a club’s results with a referee: won-drawn-lost, points against expected, and one side’s chance spread', () => {
  const m = (ref, hg, ag, hx, ax) => ({ referee: ref, home_id: 'a', away_id: 'b', home: 'A', away: 'B', home_goals: hg, away_goals: ag, home_xpts: hx, away_xpts: ax });
  const rows = [m('X', 2, 0, 1.5, 1.2), m('X', 1, 1, 1.5, 1.2), m('Y', 0, 1, 1.5, 1.2)];
  const clubs = refereeClubResults(rows, 'X');
  const a = clubs.find((c) => c.team_id === 'a');
  assert.deepEqual([a.matches, a.wins, a.draws, a.losses, a.points], [2, 1, 1, 0, 4]);
  assert.ok(Math.abs(a.perMatch - (4 - 3) / 2) < 1e-12);
  const b = clubs.find((c) => c.team_id === 'b');
  assert.deepEqual([b.wins, b.draws, b.losses], [0, 1, 1]);
  assert.ok(Math.abs(b.perMatch - (1 - 2.4) / 2) < 1e-12);
  assert.ok(pointsResidualSd(rows) > 0.5 && pointsResidualSd(rows) < 2);
});

test('a referee’s strictness: cards against an average referee per match, its standard error and a verdict only past chance', () => {
  const row = (id, ref, cards) => ({ match_id: id, referee: ref, home_yellow: cards, away_yellow: 0, home_red: 0, away_red: 0 });
  // Expected 3 with an average referee: home 1 + away 2 over a referee factor of 1.
  const series = new Map();
  const rows = [];
  for (let i = 0; i < 12; i += 1) {
    series.set(`s${i}`, { home: 1, away: 2, referee: 1 });
    rows.push(row(`s${i}`, 'Strict', i % 2 ? 5 : 4));      // +1.5 a match, steady: past chance
    series.set(`e${i}`, { home: 1.2, away: 2.4, referee: 1.2 });
    rows.push(row(`e${i}`, 'Even', i % 2 ? 6 : 0));        // 0 on average, wide: inside chance
  }
  rows.push(row('unpriced', 'Strict', 9));                  // no expectation: left out
  const by = new Map(refereeStrictness(rows, series).map((s) => [s.referee, s]));
  assert.equal(by.get('Strict').matches, 12);
  assert.ok(Math.abs(by.get('Strict').diff - 1.5) < 1e-12);
  assert.ok(Math.abs(by.get('Strict').se - Math.sqrt(12 * 0.25 / 11) / Math.sqrt(12)) < 1e-12);
  assert.ok(Math.abs(by.get('Even').diff) < 1e-12);
  assert.equal(strictnessVerdict(by.get('Strict')), 'stricter');
  assert.equal(strictnessVerdict(by.get('Even')), 'even');
  assert.equal(strictnessVerdict({ ...by.get('Strict'), diff: -1.5 }), 'milder');
  assert.equal(strictnessVerdict({ ...by.get('Strict'), matches: 9 }), null, 'too few matches for a verdict');
  assert.equal(strictnessVerdict(null), null);
});

test('match kits: the away side changes shirt only on a clash', () => {
  const { matchKits, clubAccent } = helpers;
  const VIKING = 'viking', ROSENBORG = 'rosenborg', MOLDE = 'molde', VALERENGA = 'valerenga', FREDRIKSTAD = 'fredrikstad';
  assert.equal(matchKits(VIKING, MOLDE).home, clubAccent(VIKING));
  assert.equal(matchKits(ROSENBORG, VIKING).away, clubAccent(VIKING));
  assert.equal(matchKits(MOLDE, VIKING).away, '#e5e7eb');
  assert.equal(matchKits(VALERENGA, VIKING).away, '#e5e7eb');
  assert.equal(matchKits(ROSENBORG, FREDRIKSTAD).away, '#dc2626');
  assert.deepEqual(matchKits(1, 2), { home: null, away: null });
});

test('single-club matches page inverts played results while keeping upcoming fixtures soonest-first', () => {
  const results = Array.from({ length: 9 }, (_, i) => ({
    date: `2026-04-${String(i + 1).padStart(2, '0')}`,
    home_id: i % 2 === 0 ? 10 : 20,
    away_id: i % 2 === 0 ? 20 : 10,
    home_goals: 2,
    away_goals: 1,
  }));
  // Unrelated match and unplayed result without goals should be ignored.
  results.push({ date: '2026-04-15', home_id: 30, away_id: 40, home_goals: 1, away_goals: 0 });
  results.push({ date: '2026-04-16', home_id: 10, away_id: 20, home_goals: null, away_goals: null });
  const fixtures = [
    { date: '2026-04-20', home_id: 10, away_id: 30 },
    { date: '2026-04-25', home_id: 30, away_id: 40 },
  ];
  const report = { results, fixtures };

  const last = favMatchesPage(report, 10, null, 8);
  assert.equal(last.totalPages, 2);
  assert.equal(last.page, 1);
  assert.equal(last.playedCount, 9);
  assert.equal(last.upcomingCount, 1);
  assert.deepEqual(last.fixtures.map((m) => m.date), ['2026-04-20']);
  assert.deepEqual(last.results.map((m) => m.date), [
    '2026-04-09', '2026-04-08', '2026-04-07', '2026-04-06', '2026-04-05', '2026-04-04', '2026-04-03',
  ]);

  const earlier = favMatchesPage(report, 10, 0, 8);
  assert.equal(earlier.page, 0);
  assert.deepEqual(earlier.fixtures, []);
  assert.deepEqual(earlier.results.map((m) => m.date), ['2026-04-02', '2026-04-01']);

  const multiUpcoming = favMatchesPage({
    results: results.slice(0, 2),
    fixtures: [
      { date: '2026-04-22', home_id: 10, away_id: 30 },
      { date: '2026-04-18', home_id: 20, away_id: 10 },
    ],
  }, 10, null, 8);
  assert.deepEqual(multiUpcoming.fixtures.map((m) => m.date), ['2026-04-18', '2026-04-22']);
  assert.deepEqual(multiUpcoming.results.map((m) => m.date), ['2026-04-02', '2026-04-01']);
});

test('MOTW V2 matchStakes scales by expected band change E[|dP|], uses max+0.5*2nd, and avoids rival_watch double-counting', () => {
  const eve = {
    next_stakes: [
      { match_id: 'm1', team_id: 'viking', band_label: 'Champions', band_tone: 'champion', p_baseline: 0.25, p_favourable: 0.39, p_unfavourable: 0.07, p_draw: 0.14, swing: 0.32 },
    ],
    high_stakes: [],
    rival_watch: [
      // Same band as participant (two-horse race mirror) -> MUST NOT double-count
      { match_id: 'm1', team_id: 'bodo-glimt', band_label: 'Champions', band_tone: 'champion', p_baseline: 0.75, p_home_win: 0.93, p_draw: 0.86, p_away_win: 0.61, swing: 0.32 },
      // Different band -> SHOULD count (non-redundant)
      { match_id: 'm1', team_id: 'brann', band_label: 'Europe', band_tone: 'europe', p_baseline: 0.40, p_home_win: 0.55, p_draw: 0.40, p_away_win: 0.35, swing: 0.20 },
    ],
  };
  const tightFix = { match_id: 'm1', home_id: 'tromso', home_win: 0.23, draw: 0.23, away_win: 0.54 };
  const lopsidedFix = { match_id: 'm1', home_id: 'tromso', home_win: 0.08, draw: 0.12, away_win: 0.80 };
  const sTight = matchStakes(eve, 'm1', { outcome: 'home_win', homeId: 'tromso', fixture: tightFix });
  const sLopsided = matchStakes(eve, 'm1', { outcome: 'home_win', homeId: 'tromso', fixture: lopsidedFix });
  assert.ok(sTight.swing > sLopsided.swing, 'tight match has higher expected stakes than lopsided mismatch');
  assert.ok(sTight.realized > 0.7, 'single-club 18pp realized swing scores strongly via max+0.5*2nd');

  // Six-pointer bonus when both clubs share the same band (fallback 0.40*swing when fixture absent)
  const sixPtr = matchStakes({
    next_stakes: [
      { match_id: 'm2', team_id: 'viking', band_label: 'Champions', band_tone: 'champion', p_baseline: 0.5, p_favourable: 0.7, p_unfavourable: 0.3, swing: 0.2 },
      { match_id: 'm2', team_id: 'bodo-glimt', band_label: 'Champions', band_tone: 'champion', p_baseline: 0.5, p_favourable: 0.7, p_unfavourable: 0.3, swing: 0.2 },
    ],
    high_stakes: [],
    rival_watch: [],
  }, 'm2');
  // per club = 0.40 * 0.2 = 0.08; max + 0.5*2nd = 0.12; * 1.15 = 0.138
  assert.ok(Math.abs(sixPtr.swing - 0.12 * 1.15) < 1e-6);
});

test('MOTW V2 scoreResult uses eve odds/model, is draw-neutral, and rewards cards, moments and screamers', () => {
  const model = MODEL;
  const table = [
    { team_id: 'a', rating: 1500 }, { team_id: 'b', rating: 1600 },
    { team_id: 'c', rating: 1700 }, { team_id: 'd', rating: 1800 },
  ];
  const eve = {
    model,
    table,
    fixtures: [
      { match_id: 'm_even', home_id: 'b', away_id: 'c', home_rating: 1650, away_rating: 1650, home_win: 0.38, draw: 0.26, away_win: 0.36 },
      { match_id: 'm_fav', home_id: 'd', away_id: 'a', home_rating: 1800, away_rating: 1500, home_win: 0.78, draw: 0.14, away_win: 0.08 },
    ],
    next_stakes: [],
    high_stakes: [],
    rival_watch: [],
  };
  const report = { model, table };
  const evenDraw = scoreResult(report, { match_id: 'm_even', date: '2026-06-01', home_id: 'b', away_id: 'c', home_goals: 1, away_goals: 1, xg: [1.1, 1.1] }, eve);
  const shockDraw = scoreResult(report, { match_id: 'm_fav', date: '2026-06-01', home_id: 'd', away_id: 'a', home_goals: 1, away_goals: 1, xg: [1.1, 1.1] }, eve);
  assert.ok(shockDraw.score > evenDraw.score, 'heavy-favourite draw should outscore even-game draw');
  assert.equal(evenDraw.odds.draw, 0.26, 'reads exact pre-match odds from eve.fixtures');

  const spicy = scoreResult(report, {
    match_id: 'm_even', date: '2026-06-01', home_id: 'b', away_id: 'c',
    home_goals: 3, away_goals: 2, xg: [2.2, 2.0],
    cards: [3, 3, 1, 0], shot_swing: 1.55, low_xg_goals: [0.03], comeback: 0.76,
  }, eve);
  const quiet = scoreResult(report, {
    match_id: 'm_even', date: '2026-06-01', home_id: 'b', away_id: 'c',
    home_goals: 3, away_goals: 2, xg: [2.2, 2.0],
    cards: [1, 1, 0, 0], shot_swing: 0.0, low_xg_goals: [], comeback: 0.0,
  }, eve);
  assert.ok(spicy.score > quiet.score);
  // V3 mutual-xG chances cleanup & momentum_drama responsiveness
  const balancedXg = scoreResult(report, {
    match_id: 'm_even', date: '2026-06-01', home_id: 'b', away_id: 'c',
    home_goals: 2, away_goals: 1, xg: [2.0, 2.0], momentum_drama: 0.5,
  }, eve);
  const onesidedXg = scoreResult(report, {
    match_id: 'm_even', date: '2026-06-01', home_id: 'b', away_id: 'c',
    home_goals: 2, away_goals: 1, xg: [3.9, 0.1], momentum_drama: 0.5,
  }, eve);
  assert.ok(balancedXg.score > onesidedXg.score);
  const highMom = scoreResult(report, {
    match_id: 'm_even', date: '2026-06-01', home_id: 'b', away_id: 'c',
    home_goals: 2, away_goals: 1, xg: [1.5, 1.4], momentum_drama: 0.9,
  }, eve);
  const lowMom = scoreResult(report, {
    match_id: 'm_even', date: '2026-06-01', home_id: 'b', away_id: 'c',
    home_goals: 2, away_goals: 1, xg: [1.5, 1.4], momentum_drama: 0.1,
  }, eve);
  assert.ok(highMom.score > lowMom.score);
  // The crowd comes with the result, a goal fest earns closeness, and an awarded match is scored as played.
  const played = (over) => scoreResult(report, { match_id: 'm_even', date: '2026-06-01', home_id: 'b', away_id: 'c', home_goals: 3, away_goals: 0, ...over }, eve).score;
  assert.ok(Math.abs(played({ crowd: 1 }) - played({ crowd: 0 }) - 0.8 * 0.03) < 1e-9);
  assert.equal(played({}), played({ crowd: 0.37 }));
  assert.ok(played({ home_goals: 8 }) > played({ home_goals: 6 }) + 0.05);
  assert.equal(played({ played_score: [3, 3] }), played({ away_goals: 3 }));
  assert.equal(played({ played_score: null }), null);
  assert.equal(cardDramaScore([1, 1, 0, 0]), 0);
  assert.equal(cardDramaScore([3, 3, 1, 0]), 1);
  assert.equal(momentScore(0.45), 0);
  assert.equal(momentScore(1.65), 1);
  assert.equal(screamerScore([0.015]), 1);
  assert.equal(screamerScore([0.05]), 0);
  // Full marks for the league's two best meeting, whatever they are rated; 1800 and 1700 here.
  assert.equal(clubQuality(eve, 1800, 1700), 1);
  assert.equal(clubQuality({ table: [{ rating: 1500 }, { rating: 1480 }, { rating: 1400 }] }, 1480, 1500), 1);
  assert.ok(clubQuality(eve, 1700, 1600) < 1);
  assert.equal(clubQuality(eve, 1320, 1320), 0);
  assert.equal(clubQuality(null, 1500, 1540), 0.5);
  // OBOS-ligaen's two best meeting is a little short of that.
  assert.equal(clubQuality({ league: { slug: 'obosligaen' }, table: [{ rating: 1500 }, { rating: 1480 }] }, 1480, 1500), 0.9);
  // A fixture's own swing is read before the entries, which know little beyond the next match.
  const ahead = { match_id: 'far', home_id: 'a', away_id: 'b', home_win: 0.4, draw: 0.3, away_win: 0.3, swing: 0.2 };
  assert.equal(matchStakes(eve, 'far', { fixture: ahead }).swing, 0.2);
  assert.equal(matchStakes(eve, 'far', { fixture: { ...ahead, swing: undefined } }).swing, 0);
  // A second-tier stake counts 0.8 of the same top-flight one.
  const stake = [{ match_id: 'm1', team_id: 'a', team: 'A', band_label: 'Opprykk', band_tone: 'top', swing: 0.2,
    p_favourable: 0.6, p_unfavourable: 0.3, p_draw: 0.45, p_baseline: 0.45 }];
  const last = [{ match_id: 'm1', date: '2026-11-01', home_id: 'a', away_id: 'b', home_win: 0.4, draw: 0.2, away_win: 0.4 }];
  const top = matchStakes({ league: { slug: 'eliteserien' }, fixtures: last, next_stakes: stake }, 'm1');
  const second = matchStakes({ league: { slug: 'obosligaen' }, fixtures: last, next_stakes: stake }, 'm1');
  assert.ok(top.tension > 0);
  assert.ok(Math.abs(second.tension - 0.8 * top.tension) < 1e-9);
});

test('tension: the same swing counts more the fewer matches are left, and nothing without a swing', () => {
  assert.equal(tensionScore(0.30, 1), 1);
  assert.ok(Math.abs(tensionScore(0.30, 4) - 0.575) < 1e-9);
  assert.ok(Math.abs(tensionScore(0.30, 30) - 0.305) < 0.001);
  assert.equal(tensionScore(0.90, 1), 1);
  assert.equal(tensionScore(0, 1), 0);
  assert.equal(tensionScore(0.30, null), 0);

  const fx = (id, date, home, away) => ({ match_id: id, date, home_id: home, away_id: away, home_win: 0.4, draw: 0.3, away_win: 0.3 });
  // a has three left, b two: the match counts as two from the end, itself included.
  const fixtures = [fx('m1', '2026-11-01', 'a', 'b'), fx('m2', '2026-11-08', 'c', 'a'), fx('m3', '2026-11-15', 'a', 'd'), fx('m4', '2026-11-15', 'b', 'c')];
  assert.equal(matchesLeft({ fixtures }, fixtures[0]), 2);
  assert.equal(matchesLeft({ fixtures }, fixtures[2]), 1);
  assert.equal(matchesLeft({ fixtures }, fx('other', '2026-11-01', 'a', 'b')), null);

  const stake = [{ match_id: 'm1', team_id: 'a', band_label: 'Champions', band_tone: 'champion', swing: 1, p_baseline: 0.4, p_favourable: 0.6, p_unfavourable: 0.2, p_draw: 0.3 }];
  const last = matchStakes({ fixtures: [fixtures[0]], next_stakes: stake }, 'm1');
  const earlier = matchStakes({ fixtures, next_stakes: stake }, 'm1');
  assert.equal(last.swing, earlier.swing);
  assert.ok(Math.abs(earlier.tension - last.tension * (0.15 + 0.85 / Math.sqrt(2))) < 1e-9);
  assert.equal(matchStakes({ fixtures }, 'm1').tension, 0);
});

test('a match with nothing on it is a duller prospect late in the season than early', () => {
  const f = { match_id: 'm1', date: '2026-11-01', home_id: 'a', away_id: 'b', home_win: 0.4, draw: 0.2, away_win: 0.4 };
  const table = Array.from({ length: 16 }, (_, i) => ({ team_id: `t${i}` }));
  const at = (left, next = []) => scoreFixtures({ table, model: { matches_remaining: left }, fixtures: [f], next_stakes: next }, [f])[0].score;
  assert.ok(at(8) < at(120) && at(120) < at(240));
  assert.ok(Math.abs(at(8) / at(240) - 0.6 / (1 - 0.4 * (0.15 + 0.85 / Math.sqrt(30)))) < 1e-9);
  const decider = [{ match_id: 'm1', team_id: 'a', band_label: 'Champions', band_tone: 'champion', swing: 1, p_baseline: 0.5, p_favourable: 1, p_unfavourable: 0, p_draw: 0.5 }];
  assert.ok(at(8, decider) > at(8) + 0.5);
});

test('matchStakes scores race_stakes: the title over a bigger lesser swing, a medal when nothing outranks it', () => {
  const fixtures = [{ match_id: 'm1', date: '2026-11-01', home_id: 'a', away_id: 'b', home_win: 0.4, draw: 0.2, away_win: 0.4 }];
  const entry = (team, label, tone, swing) => ({ match_id: 'm1', team_id: team, band_label: label, band_tone: tone, swing,
    p_baseline: 0.5, p_favourable: 0.5 + swing / 2, p_unfavourable: 0.5 - swing / 2, p_draw: 0.5 });
  const run = (next, races) => matchStakes({ fixtures, next_stakes: next, race_stakes: races }, 'm1');
  const cl = entry('a', 'CL', 'top', 0.11);
  const title = entry('a', 'Champions', 'champion', 0.10);
  // 0.8 of the results move the chance by half the swing: 0.4 x swing x weight.
  assert.ok(Math.abs(run([cl], []).swing - 0.4 * 0.11 * 0.85) < 1e-9);
  assert.ok(Math.abs(run([cl], [title]).swing - 0.4 * 0.10) < 1e-9);
  const silver = [entry('a', 'Silver', 'silver', 0.2), entry('b', 'Silver', 'silver', 0.2)];
  // Both race for it: a six-pointer; and a race is scored but not shown.
  const both = run([], silver);
  assert.ok(Math.abs(both.swing - 1.5 * 1.15 * 0.4 * 0.2 * 0.55) < 1e-9);
  assert.deepEqual(both.entries, []);
  // The shared race makes a six-pointer although one club's biggest is another.
  const mixed = run([entry('a', 'Europe', 'europe', 0.2)], silver);
  assert.ok(Math.abs(mixed.swing - 1.15 * 0.4 * 0.2 * (0.70 + 0.5 * 0.55)) < 1e-9);
  // The medal races are scored alike.
  assert.equal(matchStakes({ fixtures, medal_stakes: silver }, 'm1').swing, both.swing);
});

test('teamFixtures gives one club its matches to come, first to last', () => {
  const fixtures = [
    { match_id: 'f3', date: '2026-05-10', time: '20:00', home_id: 'lillestrom', away_id: 'aalesund' },
    { match_id: 'f2', date: '2026-05-10', time: '18:00', home_id: 'valerenga', away_id: 'lillestrom' },
    { match_id: 'f4', date: '2026-05-02', home_id: 'valerenga', away_id: 'start' },
    { match_id: 'f1', date: '2026-05-01', time: '18:00', home_id: 'lillestrom', away_id: 'start' },
  ];
  assert.deepEqual(teamFixtures({ fixtures }, 'lillestrom').map((f) => f.match_id), ['f1', 'f2', 'f3']);
  assert.deepEqual(teamFixtures({}, 'lillestrom'), []);
});

test('teamExcitingRows supports neutral and positive team perspectives', () => {
  const data = {
    leagues: ['eliteserien', 'obosligaen'],
    teams: { viking: 'Viking', brann: 'Brann', molde: 'Molde' },
    matches: [
      // Loss for Viking (home_pos = null, away_pos = 0.65)
      ['m1', '2026-08-01', 2026, 0, 18, 'viking', 'brann', 2, 3, 0.70, null, 0.65, 1.8, 1.9, 5, 0, 1.2, 1, 0.9, 0.62, 0.10, 0.52],
      // Win for Viking (home_pos = 0.62)
      ['m2', '2026-09-01', 2026, 0, 22, 'viking', 'molde', 3, 2, 0.62, 0.62, null, 2.1, 1.5, 4, 1, 0.9, 0, 0.0, 0.76, 0.76, 0.0],
    ],
  };
  const neutral = teamExcitingRows(data, 'viking', { mode: 'neutral' });
  assert.deepEqual(neutral.map((r) => r.match_id), ['m1', 'm2']);
  assert.equal(neutral[0].comeback, 0.62);

  const positive = teamExcitingRows(data, 'viking', { mode: 'team' });
  assert.deepEqual(positive.map((r) => r.match_id), ['m2']);
  assert.equal(positive[0].comeback, 0.76);
});

const { matchExcitementScores, matchStakeEntries, goalOrderEvents } = require('../public/app/match.js');

test('the match page shows one race per club, the one that weighs most', () => {
  const entry = (team, tone, swing) => ({ match_id: 'm1', team_id: team, band_label: tone, band_tone: tone, swing });
  const shown = (report) => matchStakeEntries(report, 'm1').map((e) => `${e.team_id} ${e.band_tone}`);
  // Europe before a bronze that moves more; a medal only where the club has no other race.
  assert.deepEqual(shown({
    next_stakes: [entry('a', 'europe', 0.18)],
    high_stakes: [entry('b', 'europe', 0.30), entry('a', 'europe', 0.18)],
    medal_stakes: [entry('b', 'bronze', 0.17), entry('a', 'bronze', 0.33), { ...entry('c', 'bronze', 0.4), match_id: 'm2' }],
  }), ['b europe', 'a europe']);
  assert.deepEqual(shown({ next_stakes: [entry('a', 'top', 0.14)], medal_stakes: [entry('b', 'bronze', 0.07)] }), ['a top', 'b bronze']);
  // The title before a promotion place that moves a little more, but not before one that moves far more.
  assert.deepEqual(shown({ next_stakes: [entry('a', 'top', 0.29)], race_stakes: [entry('a', 'champion', 0.28)] }), ['a champion']);
  assert.deepEqual(shown({ high_stakes: [entry('a', 'champion', 0.10), entry('a', 'top', 0.40)] }), ['a top']);
  assert.deepEqual(matchStakeEntries(null, 'm1'), []);
  assert.deepEqual(matchStakeEntries({ next_stakes: [] }, 'm1'), []);
  assertBothLanguages(['table.zone.good.silver', 'table.zone.good.bronze']);
});

test('goalOrderEvents reads the goal order into events with minutes and running score', () => {
  const row = (id, date, home, away, goals) => [id, date, 2018, 0, 1, home, away, 2, 1, 0.4, 1, 2, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, goals];
  const data = { matches: [row('a1', '2018-05-01', 'x', 'y', [12, -45.02, 90.03]), row('a2', '2018-05-02', 'x', 'z', null)] };
  const ev = goalOrderEvents(data, { match_id: 'zz', date: '2018-05-01', home_id: 'x', away_id: 'y' });
  assert.deepEqual(ev.map((e) => [e.min, e.side, e.score]), [['12', 'home', '1–0'], ['45+2', 'away', '1–1'], ['90+3', 'home', '2–1']]);
  assert.deepEqual(goalOrderEvents(data, { match_id: 'a2' }), []);
  assert.deepEqual(goalOrderEvents(null, { match_id: 'a1' }), []);
});

test('matchExcitementScores returns pre-match and post-match scores for upcoming and played matches', () => {
  const fixture = {
    match_id: 'm_exc', date: '2026-08-15', round: 18,
    home_id: 'lillestrom', away_id: 'valerenga',
    home_rating: 1690, away_rating: 1680,
    home_win: 0.42, draw: 0.26, away_win: 0.32,
  };
  const eve = {
    model: { ...MODEL, matches_remaining: 100 },
    table: [
      { team_id: 'lillestrom', rating: 1690 },
      { team_id: 'valerenga', rating: 1680 },
      { team_id: 'aalesund', rating: 1500 },
      { team_id: 'start', rating: 1490 },
    ],
    fixtures: [fixture],
    next_stakes: [],
    high_stakes: [],
    rival_watch: [],
  };

  // Upcoming fixture: pre-match score only, post-match is null
  const upcoming = matchExcitementScores(eve, fixture, false, null, null);
  assert.ok(upcoming.pre > 0 && upcoming.pre <= 1);
  assert.equal(upcoming.post, null);

  // Played match with eve report: matches scoreFixtures(eve) and scoreResult(report, match, eve)
  const playedMatch = {
    ...fixture,
    home_goals: 3, away_goals: 2, xg: [2.1, 1.8],
    cards: [4, 3, 1, 0], shot_swing: 1.4, low_xg_goals: [0.04], comeback: 0.65,
  };
  const after = matchExcitementScores(eve, playedMatch, true, null, eve);
  assert.equal(after.pre, scoreFixtures(eve, [fixture])[0].score);
  assert.equal(after.post, scoreResult(eve, playedMatch, eve).score);

  // When canonical exciting-matches.json data is present, Match View matches it exactly
  const excData = {
    matches: [
      ['m_exc', '2026-08-15', 2026, 0, 18, 'lillestrom', 'valerenga', 3, 2, 0.512],
      ['other_id', '2026-08-20', 2026, 0, 19, 'aalesund', 'start', 2, 2, 0.444],
    ],
  };
  const canonical = matchExcitementScores(eve, playedMatch, true, null, eve, excData);
  assert.equal(canonical.post, 0.512);
  // Fallback lookup by (date, home_id, away_id) when match_id differs
  const legacyMatch = { ...playedMatch, match_id: 'legacy_999', date: '2026-08-20', home_id: 'aalesund', away_id: 'start' };
  assert.equal(matchExcitementScores(eve, legacyMatch, true, null, eve, excData).post, 0.444);
});

const { EXCITEMENT_CALIBRATION, excitementRating, excitementTier, loadExcitingMatches } = require('../public/app/hero-model.js');

test('excitementRating maps raw scores onto the ceiling-anchored FotMob 1.0-10.0 scale', () => {
  assert.equal(typeof loadExcitingMatches, 'function');
  assertBothLanguages(['team.exciting.tagRedOne', 'team.exciting.tagRedMany', 'team.exciting.tagYellow']);
  assert.equal(excitementRating(0.246, 'post'), 6.0);
  assert.equal(excitementRating(0.079, 'post'), 2.4);
  assert.equal(excitementRating(0.269, 'pre'), 6.0);
  assert.equal(excitementRating(0.099, 'pre'), 2.4);
  // The best match played (Aalesund 4-3 Strømsgodset 2017; Brann - Viking 2024 before the match) is not a
  // 10.0, nor would it be if its score drifted by 0.02; the best realistic one is.
  for (const [best, perfect, kind] of [[0.726, 0.911, 'post'], [0.889, 0.958, 'pre']]) {
    assert.equal(excitementRating(best, kind), 9.9);
    assert.equal(excitementRating(best + 0.02, kind), 9.9);
    assert.equal(excitementRating(perfect, kind), 10.0);
    assert.equal(excitementRating(EXCITEMENT_CALIBRATION[kind].t10, kind), 10.0);
  }
  assert.equal(excitementRating(null, 'post'), null);
  // No kink at the median: the scale is as steep just below 6.0 as just above it.
  for (const [kind, { med, floor, t10, a, b }] of Object.entries(EXCITEMENT_CALIBRATION)) {
    const up = (3.95 * a) / (1 - Math.exp(-a)) / (t10 - med);
    const down = (3.6 * b) / (1 - Math.exp(-b)) / (med - floor);
    assert.ok(Math.abs(up / down - 1) < 0.01, `${kind}: ${up} above, ${down} below`);
  }

  assert.equal(excitementTier(9.9), 'elite');
  assert.equal(excitementTier(9.0), 'elite');
  assert.equal(excitementTier(8.5), 'great');
  assert.equal(excitementTier(7.4), 'good');
  assert.equal(excitementTier(6.0), 'average');
  assert.equal(excitementTier(4.8), 'low');
});

test('excitingScoreLookup indexes match scores by id and identifies all-time #1', () => {
  const empty = excitingScoreLookup(null);
  assert.equal(empty.byId.size, 0);
  assert.equal(empty.bestId, null);

  const data = {
    matches: [
      ['m_best', '2020-12-09', 2020, 0, 28, 'kristiansund', 'odd', 4, 3, 0.666],
      ['m_next', '2023-10-22', 2023, 0, 25, 'viking', 'tromso', 3, 4, 0.653],
    ],
  };
  const lookup = excitingScoreLookup(data);
  assert.equal(lookup.bestId, 'm_best');
  assert.equal(lookup.byId.get('m_best'), 0.666);
  assert.equal(lookup.byId.get('m_next'), 0.653);
  assert.equal(lookup.byKey.get('2020-12-09|kristiansund|odd'), 0.666);
  assert.deepEqual(excitingScoreFor(data, { match_id: 'm_best' }), { score: 0.666, isRecord: true });
  assert.deepEqual(
    excitingScoreFor(data, { match_id: 'legacy_id', date: '2023-10-22', home_id: 'viking', away_id: 'tromso' }),
    { score: 0.653, isRecord: false },
  );
});

const {
  pitchPlayerName, kitInk, formationPositions,
  lineupRatingClass, pitchMetricPill, playerPosCode, shotsForPlayer,
  lineupExt, lineupOffMinute, lineupCardKind, playerMatchStatGroups, playerEventLine,
  seasonPercentile, seasonPercentileRows, lineupMatchEvents, playerMatchBests,
} = require('../public/app/pitch-extras.js');

test('lineupRatingClass applies the 5-tier scale (purple >=9, blue 8-9, green 7-8, amber 6-7, red <6)', () => {
  assert.equal(lineupRatingClass(9.2), 'is-elite');
  assert.equal(lineupRatingClass(8.5), 'is-great');
  assert.equal(lineupRatingClass(7.4), 'is-good');
  assert.equal(lineupRatingClass(6.5), 'is-mid');
  assert.equal(lineupRatingClass(5.8), 'is-low');
  assert.equal(lineupRatingClass(null), '');
});

test('pitchMetricPill formats Rating, VAEP, and xG overlays accurately', () => {
  const player = ['p1', 'Oskar Spiten-Nysæter', 107, '21', 9.2, 90, 2, 0, 0.72, 0.14, 0.45, 0.31];
  const rMotm = pitchMetricPill(player, 'rating', true);
  assert.equal(rMotm.text, '9.2');
  assert.equal(rMotm.star, true);
  assert.ok(rMotm.cls.includes('is-elite') && rMotm.cls.includes('is-motm'));

  const vaep = pitchMetricPill(player, 'vaep', false);
  assert.equal(vaep.text, '+0.45');
  assert.equal(vaep.cls, 'is-vaep-pos');

  const xg = pitchMetricPill(player, 'xg', false);
  assert.equal(xg.text, '0.72');
  assert.equal(xg.cls, 'is-xg');

  const zeroXg = ['p2', 'Keeper', 11, '1', 7.1, 90, 0, 0, 0, null, -0.22, 0.01];
  assert.equal(pitchMetricPill(zeroXg, 'xg', false), null);
  assert.equal(pitchMetricPill(zeroXg, 'vaep', false).cls, 'is-vaep-neg');
});

test('playerPosCode and shotsForPlayer classify positions and filter shots by side and player', () => {
  assert.equal(playerPosCode(0), 'gk');
  assert.equal(playerPosCode(11), 'gk');
  assert.equal(playerPosCode(34), 'def');
  assert.equal(playerPosCode(75), 'mid');
  assert.equal(playerPosCode(115), 'fwd');

  const shots = [
    [26, 0, 92, 34, 0.14, 0.2, 1, 0, 1, 'OpenPlay', 'RightFoot', 'Oskar Spiten-Nysæter'],
    [51, 1, 95, 35, 0.42, 0.5, 1, 0, 1, 'Corner', 'Header', 'Henrik Heggheim'],
  ];
  assert.equal(shotsForPlayer(shots, 'home', 'Oskar Spiten-Nysæter').length, 1);
  assert.equal(shotsForPlayer(shots, 'away', 'Oskar Spiten-Nysæter').length, 0);
});

test('pitchPlayerName shortens multi-word names while keeping single words and surname prefixes', () => {
  assert.equal(pitchPlayerName('Vá'), 'Vá');
  assert.equal(pitchPlayerName('Fredrik André Bjørkan'), 'Bjørkan');
  assert.equal(pitchPlayerName('Ulrik Yttergård Jenssen'), 'Jenssen');
  assert.equal(pitchPlayerName('Virgil van Dijk'), 'van Dijk');
  assert.equal(pitchPlayerName(''), '–');
});

test('kitInk picks dark ink on light kits and white ink on dark kits', () => {
  assert.equal(kitInk('#facc15'), '#0f1828');
  assert.equal(kitInk('#e5e7eb'), '#0f1828');
  assert.equal(kitInk('#1e3a8a'), '#ffffff');
  assert.equal(kitInk('#dc2626'), '#ffffff');
  assert.equal(kitInk('var(--home)'), '#ffffff');
});

test('formationPositions places 4-3-3, 4-2-3-1, 5-3-2 and string-fallback lineups accurately', () => {
  const mk = (pids) => pids.map((pid, i) => [`p${i}`, `Player ${i}`, pid, String(i + 1), 7.0, 90, 0, 0, null, null, 0.1, 0.05]);

  const home433 = formationPositions(mk([11, 32, 34, 36, 38, 73, 75, 77, 103, 105, 107]), '4-3-3', 'home');
  const away4231 = formationPositions(mk([11, 32, 34, 36, 38, 64, 66, 83, 85, 87, 115]), '4-2-3-1', 'away');
  assert.equal(home433.length, 11);
  assert.equal(away4231.length, 11);
  assert.ok(home433.every((p) => p.hx < 50 && p.vy < 50));
  assert.ok(away4231.every((p) => p.hx > 50 && p.vy > 50));
  // Home LB (pos 38, index 4) and Away RB (pos 32, index 1) share the same flank
  assert.ok(home433[4].hy < 50 && away4231[1].hy < 50);
  assert.ok(home433[4].vx > 50 && away4231[1].vx > 50);

  // 5-3-2 wingbacks (51, 59) sit further forward than the three CBs (33, 35, 37)
  const home532 = formationPositions(mk([11, 33, 35, 37, 51, 59, 73, 75, 77, 104, 106]), '5-3-2', 'home');
  assert.ok(home532[4].hx > home532[1].hx);
  assert.ok(home532[5].hx > home532[3].hx);

  // Fallback when pos_id is null uses the recorded formation string
  const fallback = formationPositions(mk(Array(11).fill(null)), '4-2-3-1', 'home');
  assert.equal(fallback.length, 11);
  assert.ok(fallback.every((p) => p.hx < 50 && p.vy < 50));
  assert.ok(fallback[10].hx > fallback[0].hx);
});

test('lineup enrichment: off minute, card kind, event line and stat groups', () => {
  const base = ['p_1', 'A Player', 75, '8', 7.1, 70, 1, 0, 0.4, 0.1, 0.2, 0.1];
  assert.deepEqual(lineupExt(base), {});
  assert.equal(lineupOffMinute(base), '70');
  assert.equal(lineupOffMinute([...base.slice(0, 5), 90, ...base.slice(6)]), null);
  const row = [...base, { c: 1, g: ['12'], pen: ['12'], y: ['30', '61'], r: ['61'], off: '61', for: 'p_2', s: { pas: [20, 25], dw: 3, dl: 1, tkl: 2 } }];
  assert.equal(lineupOffMinute(row), '61');
  assert.equal(lineupCardKind(row), 'second');
  assert.equal(lineupCardKind([...base, { r: ['50'] }]), 'red');
  assert.equal(lineupCardKind([...base, { y: ['50'] }]), 'yellow');
  const line = playerEventLine(row, new Map([['p_2', 'Sub Guy']]));
  assert.match(line, /12'/);
  assert.match(line, /61'/);
  assert.match(line, /Sub Guy/);
  const groups = playerMatchStatGroups(row);
  assert.deepEqual(groups.map((g) => g.key), ['passing', 'defending', 'duels']);
  assert.deepEqual(groups[0].rows[0], ['passes', { text: '20/25', pct: 80 }]);
  assert.deepEqual(groups[2].rows[0], ['duelsWon', { text: '3/4', pct: 75 }]);
  // Zeros are left out.
  const quiet = playerMatchStatGroups([...base, { s: { tkl: 0, int: 0, kp: 1 } }]);
  assert.deepEqual(quiet.map((g) => [g.key, g.rows.length]), [['passing', 1]]);
});

test('season percentiles rank a player within their role pool of 450+ minutes', () => {
  assert.equal(seasonPercentile(5, [1, 2, 3, 4]), 100);
  assert.equal(seasonPercentile(2, [1, 2, 3, 4]), 38);
  assert.equal(seasonPercentile(null, [1]), null);
  const players = [
    { id: 'a', is_gk: false, mins: 900, rating: 7.4, kp90: 2 },
    { id: 'b', is_gk: false, mins: 900, rating: 6.8, kp90: 1 },
    { id: 'c', is_gk: false, mins: 100, rating: 9, kp90: 9 },
    { id: 'g', is_gk: true, mins: 900, rating: 7.0 },
  ];
  const rows = seasonPercentileRows(players[0], players);
  assert.deepEqual(rows.map((r) => [r.key, r.pct]), [['rating', 75], ['kp90', 75]]);
});

test('lineupMatchEvents orders goals, cards and subs and credits own goals to the other side', () => {
  const row = (pid, name, ext) => [pid, name, 75, '8', 7, 90, 0, 0, null, null, 0, 0, ext];
  const lineup = {
    home: { starters: [row('h1', 'Ola Nordmann', { g: ['45+2', '12'], pen: ['12'], y: ['30'], off: '70', for: 'h2' })], subs: [row('h2', 'Kari Hansen', { on: '70', for: 'h1' })] },
    away: { starters: [row('a1', 'Per Berg', { og: ['80'], y: ['20', '60'], r: ['60'] })], subs: [] },
  };
  const ev = lineupMatchEvents(lineup);
  assert.deepEqual(ev.map((e) => [e.min, e.side, e.kind]), [
    ['12', 'home', 'pen'], ['20', 'away', 'yellow'], ['30', 'home', 'yellow'], ['45+2', 'home', 'goal'],
    ['60', 'away', 'second'], ['70', 'home', 'sub'], ['80', 'home', 'og'],
  ]);
  assert.deepEqual(ev.filter((e) => e.score).map((e) => e.score), ['1–0', '2–0', '3–0']);
});

test('playerMatchBests lists only stats nobody in the match beat, above the floor', () => {
  const row = (vaep, s) => ['p', 'X', 75, '8', 7, 90, 0, 0, 0.1, 0, vaep, 0, { s }];
  const rows = [row(0.5, { kp: 4, tkl: 3 }), row(0.2, { kp: 2, tkl: 3 }), row(0.1, { kp: 1, tkl: 1, sh: 5 })];
  assert.deepEqual(playerMatchBests(rows, 0).map((b) => [b.key, b.value, b.joint]), [
    ['vaep', 0.5, false], ['keyPasses', 4, false], ['tackles', 3, true],
  ]);
  assert.deepEqual(playerMatchBests(rows, 2).map((b) => b.key), ['shots']);
  assert.deepEqual(playerMatchBests(rows, 1).map((b) => [b.key, b.joint]), [['tackles', true]]);
});

test('teamUsualEleven fills the most used shape with each line\'s regulars, each in his usual place', () => {
  const posCode = globalThis.playerPosCode;
  globalThis.playerPosCode = (n) => (n === 11 ? 'gk' : n < 60 ? 'def' : n < 100 ? 'mid' : 'fwd');
  try {
    const xi = (formation, ids) => ({ formation, starters: ids.map(([id, pos]) => [id, id.toUpperCase(), pos, id.length]) });
    const base = [['gk', 11], ['d1', 32], ['d2', 34], ['d3', 36], ['d4', 38], ['m1', 73], ['m2', 75], ['m3', 77], ['f1', 103], ['f2', 105], ['f3', 107]];
    const sides = [
      xi('4-3-3', base),
      xi('4-3-3', base.map(([id, pos]) => (id === 'f3' ? ['f4', pos] : [id, pos]))),
      xi('4-3-3', base.map(([id, pos]) => (id === 'm1' ? ['m4', 77] : id === 'm3' ? ['m1', 73] : [id, pos]))),
      xi('4-4-2', base.slice(0, 10)),
    ];
    const usual = teamUsualEleven(sides);
    assert.equal(usual.formation, '4-3-3');
    assert.equal(usual.matches, 3);
    const at = Object.fromEntries(usual.starters.map((row) => [row[2], row[0]]));
    assert.equal(at[11], 'gk');
    assert.equal(at[73], 'm1');
    assert.equal(at[77], 'm3');
    assert.equal(at[107], 'f3', 'two starts beat one');
    assert.equal(new Set(usual.starters.map((row) => row[0])).size, 11);
    assert.equal(teamUsualEleven([]), null);
  } finally {
    globalThis.playerPosCode = posCode;
  }
});

test('teamUsualEleven counts recent matches most and keeps an injured regular\'s standing', () => {
  const posCode = globalThis.playerPosCode;
  globalThis.playerPosCode = (n) => (n === 11 ? 'gk' : n < 60 ? 'def' : n < 100 ? 'mid' : 'fwd');
  try {
    const base = [['gk', 11], ['d1', 32], ['d2', 34], ['d3', 36], ['d4', 38], ['m1', 73], ['m2', 75], ['m3', 77], ['f1', 103], ['f2', 105], ['f3', 107]];
    const swap = (out, inn) => base.map(([id, pos]) => (id === out ? [inn, pos] : [id, pos]));
    // f3 started six, then new boy f4 the last three: recent form wins the place.
    const lineups = [...Array(6).fill(base), ...Array(3).fill(swap('f3', 'f4'))];
    const sides = lineups.map((xi) => ({ side: { formation: '4-3-3', starters: xi.map(([id, pos]) => [id, id, pos, 1]) } }));
    const at = (u) => Object.fromEntries(u.starters.map((row) => [row[2], row[0]]));
    assert.equal(at(teamUsualEleven(sides))[107], 'f4');
    assert.equal(at(teamUsualEleven(sides, new Set(), new Map([['f3', 'Late December 2026']])))[107], 'f3', 'out injured, not dropped');
  } finally {
    globalThis.playerPosCode = posCode;
  }
});

test('teamTopPlayers ranks the club\'s players three deep and leaves out short spells from the rating', () => {
  const players = [
    { id: 'a', name: 'A', team_id: 'x', mins: 900, rating: 7.4, goals: 5, assists: 1, xg: 4.2, ext: { kp: 10, tkl: 3, int: 2 } },
    { id: 'b', name: 'B', team_id: 'x', mins: 300, rating: 8.9, goals: 2, assists: 0, xg: 1.1, ext: { kp: 2, tkl: 9, int: 1 } },
    { id: 'c', name: 'C', team_id: 'x', mins: 800, rating: 7.1, goals: 0, assists: 3, xg: 0.3, ext: { kp: 12, tkl: 0, int: 0 } },
    { id: 'd', name: 'D', team_id: 'y', mins: 900, rating: 9.5, goals: 20, assists: 9, xg: 15, ext: { kp: 40, tkl: 40, int: 9 } },
  ];
  const cats = Object.fromEntries(teamTopPlayers(players, 'x').map((c) => [c.key, c.rows.map((r) => [r.player.id, r.value])]));
  assert.deepEqual(cats.rating, [['a', '7.4'], ['c', '7.1']]);
  assert.deepEqual(cats.goals, [['a', '5'], ['b', '2']]);
  assert.deepEqual(cats.xg, [['a', '4.2'], ['b', '1.1'], ['c', '0.3']]);
  assert.deepEqual(cats.defending, [['b', '10'], ['a', '5']]);
});

test('teamCurrentSquad joins fotmob\'s squad by the build\'s player ids and lists who has gone and who is injured', () => {
  const players = [
    { id: 'a', name: 'Zlatko Tripić', team_id: 'v', mins: 900 },
    { id: 'b', name: 'Henrik Rørvik Bjørdal', team_id: 'v', mins: 500 },
    { id: 'c', name: 'Edvin Austbø', team_id: 'v', mins: 300 },
    { id: 'd', name: 'Sakarias Opsahl', team_id: 'h', mins: 400 },
  ];
  const squad = teamCurrentSquad([
    ['Zlatko Tripić', 10, 'fwd', null, 'a', 3.03, 'w'],
    ['Henrik Bjørdal', 16, 'mid', 'Mid December 2026', 'b', 1.08, 'st cm w'],
    ['Sakarias Opsahl', 5, 'mid', null, 'd', 0.2, 'cm'],
    ['New Boy', 42, 'fwd', null, null, -0.4, 'w'],
  ], players, 'v');
  assert.deepEqual(squad.rows.map((r) => r.player?.id ?? null), ['a', 'b', 'd', null]);
  assert.deepEqual(squad.rows[1].roles, ['st', 'cm', 'w']);
  assert.equal(squad.rows[3].q, -0.4);
  assert.deepEqual([...squad.gone], ['c']);
  assert.deepEqual([...squad.injured], [['b', 'Mid December 2026']]);
  assert.equal(teamCurrentSquad(null, players, 'v'), null);
});

test('roleOfPos reads fotmob\'s position grid as the build does', () => {
  const roles = Object.fromEntries([11, 32, 34, 36, 38, 33, 51, 59, 64, 73, 72, 78, 83, 85, 87, 103, 105, 107, 104, 115].map((n) => [n, roleOfPos(n)]));
  assert.deepEqual(roles, {
    11: 'gk', 32: 'fb', 34: 'cb', 36: 'cb', 38: 'fb', 33: 'cb', 51: 'fb', 59: 'fb', 64: 'cm', 73: 'cm', 72: 'w', 78: 'w',
    83: 'w', 85: 'cm', 87: 'w', 103: 'w', 105: 'st', 107: 'w', 104: 'st', 115: 'st',
  });
  assert.equal(roleOfPos(null), null);
  assert.equal(roleOfPos(3), null);
});

test('assignMin finds the cheapest one-to-one assignment', () => {
  assert.deepEqual(assignMin([[4, 1, 3], [2, 0, 5], [3, 2, 2]]), [1, 0, 2]);
  assert.deepEqual(assignMin([[1, 9, 9, 0], [9, 1, 9, 9]]), [3, 1]);
});

test('teamDepth takes the coach\'s stand-ins: his past picks for the place, then his trust in the role', () => {
  const posCode = globalThis.playerPosCode;
  globalThis.playerPosCode = (n) => (n === 11 ? 'gk' : n < 60 ? 'def' : n < 100 ? 'mid' : 'fwd');
  try {
    const base = [['gk', 11], ['d1', 32], ['d2', 34], ['d3', 36], ['d4', 38], ['m1', 73], ['m2', 75], ['m3', 77], ['f1', 103], ['f2', 105], ['f3', 107]];
    const swap = (out, inn) => base.map(([id, pos]) => (id === out ? [inn, pos] : [id, pos]));
    const lineups = [swap('d2', 'cb2'), base, base, swap('d1', 'fbx'), base, swap('m1', 'moi'), swap('m1', 'moi'), base];
    const sides = lineups.map((xi) => ({ side: { formation: '4-3-3', starters: xi.map(([id, pos]) => [id, id, pos, 1]) } }));
    const role = { 11: 'gk', 32: 'fb', 34: 'cb', 36: 'cb', 38: 'fb', 73: 'cm', 75: 'cm', 77: 'cm', 103: 'w', 105: 'st', 107: 'w' };
    const row = (id, career, roles, injury = null) => ({ name: id, player: { id, name: id }, q: 0, career, roles, injury });
    const squad = {
      rows: [
        ...base.map(([id, pos]) => row(id, 0.4, [role[pos]])),
        row('gk2', 0.4, ['gk']), // never played: the only keeper left, as good
        row('cb2', 0, ['cb']), // one old start at centre-back
        row('fbx', 0.2, ['fb']), // a full-back: only a slice of the centre-back places
        row('moi', 0.1, ['cm']), // twice in m1's place lately
        row('kvia', 0.3, ['cm']), // better, but never picked
        row('hurt', 1, ['cm'], 'Doubtful'),
      ],
      gone: new Set(),
      injured: new Map(),
    };
    const { picks } = teamStandIns(sides);
    assert.deepEqual([...picks.get('m1').keys()], ['moi']);
    assert.deepEqual([...picks.get('d1').keys()], ['fbx']);
    const d = teamDepth(sides, squad, { per_regular: 7.8, per_gap: 12.9 });
    const at = Object.fromEntries(d.slots.map((s) => [s.pid, s]));
    const near = (a, b) => Math.abs(a - b) < 1e-9;
    assert.equal(at.m1.standIns[0].row.player.id, 'moi');
    assert.equal(at.m1.standIns[0].p, 1, 'kvia has never started: the coach\'s picks and trust leave him out');
    assert.ok(near(at.m1.elo, 7.8 + 12.9 * 0.3), 'the regular out, plus the career gap at the odds\' weights');
    assert.deepEqual(at.d2.standIns.map((x) => [x.row.player.id, x.p]), [['cb2', 0.75], ['fbx', 0.25]]);
    assert.ok(near(at.d2.elo, 0.75 * (7.8 + 12.9 * 0.4) + 0.25 * (7.8 + 12.9 * 0.2)), 'as in the lineup term: no charge for the role');
    assert.ok(near(at.gk.standIns[0].elo, 7.8), 'as good a keeper still costs the regular out');
    assert.equal(at.f2.standIns.length, 0, 'no one fits up front');
    assert.ok(near(at.f2.elo, 7.8 + 12.9 * 0.4), 'a newcomer at the role\'s league mean');
    assert.ok(d.slots.every((s) => s.standIns.every((x) => x.row.player.id !== 'hurt')));
    assert.equal(teamDepth(sides, null), null);
    assert.ok(near(teamDepth(sides, squad).slots.find((s) => s.pid === 'm1').elo, at.m1.elo), 'v9.0\'s weights by default');

    const club = { ...d, id: 'x', rating: 1600 };
    const curve = depthCurve(club);
    assert.equal(curve.length, 6);
    assert.equal(curve[0], 1600);
    for (let k = 1; k < curve.length; k++) assert.ok(curve[k] < curve[k - 1]);
    const mean = d.slots.reduce((a, s) => a + s.elo, 0) / d.slots.length;
    assert.ok(Math.abs(1600 - curve[1] - mean) < 1.5, 'one out loses the mean place');
    assert.deepEqual(depthCurve(club), curve, 'the same draw every time');
  } finally {
    globalThis.playerPosCode = posCode;
  }
});

const {
  bestFilter, bestBins, bestSeasons, bestClubs, bestTags, bestFromParams, bestToParams, bestGoals,
} = require('../public/app/explore-best.js');

test('Best matches: filters, the club view, marks and the summaries', () => {
  globalThis.excitementRating = excitementRating;
  globalThis.excitementTier = excitementTier;
  const data = {
    leagues: ['eliteserien', 'obosligaen'],
    teams: { a: 'A', b: 'B', c: 'C' },
    matches: [
      ['m1', '2024-05-01', 2024, 0, 5, 'a', 'b', 4, 3, 0.70, 0.65, 0.40, 2.1, 1.9, 3, 1, 1.5, 1, 0, 0.8, 0.9, 0.1],
      ['m2', '2023-06-01', 2023, 1, 7, 'c', 'a', 2, 2, 0.50, 0.30, 0.60, null, null, 2, 0, null, null, 0.5, 0.2, 0.1, 0.6],
      ['m3', '2024-08-01', 2024, 0, 9, 'b', 'c', 0, 0, 0.10, 0.10, 0.10, 0.3, 0.4, 1, 0, 0.2, 0, 0, 0.05, 0.05, 0.05],
    ],
  };
  const ids = (rows) => rows.map((m) => m.match_id);
  assert.deepEqual(ids(bestFilter(data, {})), ['m1', 'm2', 'm3']);
  assert.equal(bestFilter(data, {})[0].rating, excitementRating(0.70, 'post'));
  assert.deepEqual(ids(bestFilter(data, { league: 'obosligaen' })), ['m2']);
  assert.deepEqual(ids(bestFilter(data, { season: 2024 })), ['m1', 'm3']);
  assert.deepEqual(ids(bestFilter(data, { season: 2024 }, { skip: 'season' })), ['m1', 'm2', 'm3']);
  assert.deepEqual(ids(bestFilter(data, { club: 'a' })), ['m1', 'm2']);
  // The club's own view ranks by its score and reads the comeback from its side.
  const own = bestFilter(data, { club: 'c', view: 'club' });
  assert.deepEqual(ids(own), ['m2', 'm3']);
  assert.equal(own[0].score, 0.30);
  assert.deepEqual(ids(bestFilter(data, { club: 'a', flags: ['comeback'] })), ['m1']);
  assert.deepEqual(ids(bestFilter(data, { club: 'a', view: 'club', flags: ['comeback'] })), ['m1', 'm2']);
  assert.deepEqual(ids(bestFilter(data, { flags: ['red'] })), ['m1']);
  // m2's 0.5 is a rivalry weight between made-up clubs, not a derby: no tag, no match for the filter.
  assert.deepEqual(ids(bestFilter(data, { flags: ['derby'] })), []);
  const derby = { leagues: ['eliteserien'], teams: {}, matches: [['d1', '2024-04-01', 2024, 0, 1, 'valerenga', 'lillestrom', 1, 0, 0.3, 0.3, 0.3, null, null, null, null, null, null, 1.0, 0, 0, 0, null]] };
  const rival = { leagues: ['eliteserien'], teams: {}, matches: [['r1', '2024-04-01', 2024, 0, 1, 'brann', 'viking', 1, 0, 0.3, 0.3, 0.3, null, null, null, null, null, null, 0.9, 0, 0, 0, null]] };
  assert.deepEqual(ids(bestFilter(derby, { flags: ['derby'] })), ['d1']);
  assert.deepEqual(ids(bestFilter(rival, { flags: ['derby'] })), []);

  const rows = bestFilter(data, {});
  const bins = bestBins(rows, 2.4);
  assert.equal(bins[0].from, 2.0);
  assert.equal(bins.at(-1).from, 9.5);
  assert.equal(bins.reduce((sum, b) => sum + b.n, 0), rows.length);
  const seasons = bestSeasons(rows);
  assert.deepEqual(seasons.get(2024).eliteserien, { n: 2, hits: 1 });
  assert.deepEqual(bestClubs(rows).map((c) => [c.id, c.n]), [['a', 2], ['b', 1], ['c', 1]]);
  // Worst first: the order turns, by the club's own score too, and the summaries count the poor ones.
  const worst = bestFilter(data, { order: 'worst' });
  assert.deepEqual(ids(worst), ['m3', 'm2', 'm1']);
  assert.ok(worst[0].rating < 4);
  assert.deepEqual(ids(bestFilter(data, { order: 'worst', club: 'b', view: 'club' })), ['m3', 'm1']);
  assert.deepEqual(bestSeasons(worst, 'worst').get(2024).eliteserien, { n: 2, hits: 1 });
  assert.deepEqual(bestClubs(worst, 'worst').map((c) => [c.id, c.n, c.total]).sort(), [['b', 1, 2], ['c', 1, 2]]);
  assert.deepEqual(bestTags(rows[0]).map((tag) => tag.kind), ['comeback', 'moment', 'screamer', 'red', 'goals']);

  // The timeline: signed minutes, home positive; added time sits just past 45 or 90.
  const goals = bestGoals([12, -45.02, 90.03]);
  assert.deepEqual(goals.map((g) => [g.side, g.label, g.score]), [['home', "12'", '1–0'], ['away', "45+2'", '1–1'], ['home', "90+3'", '2–1']]);
  assert.equal(goals[1].at, 46 / 94);
  assert.equal(goals[2].at, 91.5 / 94);
  assert.deepEqual(bestGoals(null), []);

  const filter = { order: 'worst', league: 'obosligaen', season: 2023, club: 'c', view: 'club', flags: ['derby'], shown: 50, focus: null };
  const params = bestToParams(filter, new URLSearchParams('view=explore'));
  assert.equal(params.toString(), 'view=explore&bo=worst&bl=obos&bs=2023&bc=c&bv=club&bf=derby');
  assert.deepEqual(bestFromParams(params), filter);
  assert.equal(bestToParams(bestFromParams(new URLSearchParams('')), new URLSearchParams('view=explore')).toString(), 'view=explore');

  assertBothLanguages([
    'explore.best.title', 'explore.best.desc', 'explore.best.short', 'explore.best.seo',
    'best.loading', 'best.unavailable', 'best.league.label', 'best.league.all', 'best.season.label', 'best.season.all',
    'best.club.label', 'best.club.all', 'best.flags.label', 'best.flag.comeback', 'best.flag.red',
    'best.empty', 'best.reset', 'best.side', 'best.heroAria', 'best.round', 'best.goals', 'best.list.title', 'best.count',
    'best.more', 'best.shown', 'best.dist.title', 'best.dist.lead', 'best.dist.aria', 'best.dist.tip',
    'best.seasons.title', 'best.seasons.lead', 'best.clubs.title', 'best.clubs.lead',
    'best.clubs.tip', 'best.clubs.none', 'best.seeAll', 'best.matchRank', 'best.timeline', 'best.halfTime',
    'best.order.label', 'best.order.best', 'best.order.worst', 'best.heroAria.worst', 'best.dist.lead.worst', 'best.dist.aria.worst',
    'best.seasons.lead.worst', 'best.clubs.lead.worst', 'best.clubs.tip.worst', 'best.clubs.none.worst',
  ]);
  delete globalThis.excitementRating;
  delete globalThis.excitementTier;
});

test('analytics opt-out: normal visits never write storage, ?intern= toggles umami.disabled', () => {
  const makeStore = (initial = {}) => {
    const map = new Map(Object.entries(initial));
    const writes = [];
    const removes = [];
    return {
      writes,
      removes,
      getItem: (k) => (map.has(k) ? map.get(k) : null),
      setItem: (k, v) => { writes.push([k, v]); map.set(k, String(v)); },
      removeItem: (k) => { removes.push(k); map.delete(k); },
    };
  };

  // Normal visit on clean browser: no writes, not disabled.
  const clean = makeStore();
  assert.equal(handleInternalFlag('', clean), false);
  assert.equal(isUmamiDisabled(clean), false);
  assert.deepEqual(clean.writes, []);
  assert.deepEqual(clean.removes, []);

  // Normal visit preserving an existing opt-out: no writes or removes.
  const optedOut = makeStore({ 'umami.disabled': '1' });
  assert.equal(handleInternalFlag('?season=2026', optedOut), true);
  assert.equal(isUmamiDisabled(optedOut), true);
  assert.deepEqual(optedOut.writes, []);
  assert.deepEqual(optedOut.removes, []);

  // ?intern=1 sets umami.disabled; ?intern=0 clears it (and legacy key).
  const owner = makeStore({ 'elitetracker-internal': '1' });
  assert.equal(handleInternalFlag('?intern=1', owner), true);
  assert.equal(isUmamiDisabled(owner), true);
  assert.equal(handleInternalFlag('?intern=0', owner), false);
  assert.equal(isUmamiDisabled(owner), false);
  assert.ok(owner.removes.includes('umami.disabled'));
  assert.ok(owner.removes.includes('elitetracker-internal'));
});

test('personvern.html includes opt-out toggle, Umami processor disclosure, and plain-text contact fallback', () => {
  const html = fs.readFileSync(path.join(PUBLIC_DIR, 'personvern.html'), 'utf8');
  assert.ok(html.includes('data-umami-toggle="no"'));
  assert.ok(html.includes('data-umami-toggle="en"'));
  assert.ok(html.includes('Umami Software, Inc.'));
  assert.ok(html.includes('tobias.samsonsen [at] gmail.com'));
  assert.ok(html.includes('umami.disabled'));
  assert.ok(!html.includes('byttes hver dag'));
  assert.ok(!html.includes('changes every day'));
});

test('a page of the match timeline is named by the round its matches belong to', () => {
  const page = (...rounds) => rounds.map((round) => ({ match: { round } }));
  const was = globalThis.t;
  globalThis.t = (key, { n }) => `${key} ${n}`;
  try {
    assert.equal(timelineRoundLabel(page(22, 22, 22, 22), 21), 'played.round 22');
    assert.equal(timelineRoundLabel(page(22, 22, 22, 19), 21), 'matches.approxRound 22');
    assert.equal(timelineRoundLabel(page(22, 22, 19, 18), 21), 'matches.approxRound 21');
    assert.equal(timelineRoundLabel(page(undefined, undefined), 3), 'matches.approxRound 3');
  } finally { globalThis.t = was; }
});

test('before the first match a table has no places: ties go to the better rating, not the alphabet', () => {
  const row = (team, position, rating, played = 0) => ({ team, position, rating, played, expected_points: 30 });
  const rows = [row('Haugesund', 6, 1517), row('Strømsgodset', 13, 1574)];
  assert.equal(helpers.isPreseason({ table: rows }), true);
  assert.equal(helpers.isPreseason({ table: [...rows, row('Viking', 15, 1839, 1)] }), false);
  assert.equal(helpers.isPreseason({ table: [] }), false);
  const names = (list, sort) => sortedStandings(list, sort).map((r) => r.team);
  assert.deepEqual(names(rows, { key: 'expected_points', dir: -1 }), ['Strømsgodset', 'Haugesund']);
  assert.deepEqual(names(rows.map((r) => ({ ...r, played: 3 })), { key: 'expected_points', dir: -1 }), ['Haugesund', 'Strømsgodset']);
});

test('a finished Eliteserien shows who comes up beside who goes down, once OBOS-ligaen is over too', () => {
  const was = { state: globalThis.state, bandChance: globalThis.bandChance };
  const division = (slug, tone, left) => ({
    league: { slug, bands: [{ tone, first: 1, last: 1 }] },
    model: { matches_remaining: left },
    table: [{ team: `${slug}-a`, position_probabilities: [1, 0] }, { team: `${slug}-b`, position_probabilities: [0, 1] }],
  });
  const top = division('eliteserien', 'relegation', 0);
  globalThis.bandChance = bandChance;
  try {
    const teams = (obos) => {
      globalThis.state = { reports: { eliteserien: top, obosligaen: obos } };
      return overviewOutcomes(top).map(({ band, ranked }) => [band.tone, ...ranked.map(({ row }) => row.team)]);
    };
    assert.deepEqual(teams(division('obosligaen', 'top', 0)), [['relegation', 'eliteserien-a'], ['top', 'obosligaen-a']]);
    assert.deepEqual(teams(division('obosligaen', 'top', 8)), [['relegation', 'eliteserien-a']]);
    assert.deepEqual(teams(undefined), [['relegation', 'eliteserien-a']]);
  } finally { Object.assign(globalThis, was); }
});

/* ---------- answers.js, explore-points.js ---------- */

const answerReport = (over = {}) => ({
  league: { slug: 'eliteserien', name: 'Eliteserien', season: 2026, current_season: 2026, bands: [
    { label: 'Champion', first: 1, last: 1, tone: 'champion' },
    { label: 'CL', first: 1, last: 2, tone: 'top' },
    { label: 'Playoff', first: 3, last: 3, tone: 'playoff' },
    { label: 'Relegation', first: 4, last: 4, tone: 'relegation' }] },
  model: { matches_remaining: 6 },
  fixtures: [], results: [{ date: '2026-05-01', home_goals: 1, away_goals: 0 }],
  table: [
    ['Alfa', 1, 20, [0.7, 0.2, 0.1, 0]], ['Beta', 2, 17, [0.3, 0.6, 0.1, 0]],
    ['Gamma', 3, 9, [0, 0.2, 0.5, 0.3]], ['Delta', 4, 7, [0, 0, 0.3, 0.7]],
  ].map(([team, position, points, probs]) => ({ team, team_id: team.toLowerCase(), position, points, played: 9, rating: 1700 - 50 * position,
    rating_change: 12, expected_points: points + 5, points_range: [points + 2, points + 8], position_probabilities: probs,
    title_probability: probs[0], relegation_probability: probs[3] })),
  ...over,
});

test('the followed club stands by its own race, with the chance before the last round', () => {
  const report = answerReport();
  assert.equal(answersMod.clubRace(report.table[1], report).band.tone, 'champion');     // a real title chance leads
  assert.equal(answersMod.clubRace(report.table[3], report).band.tone, 'relegation');
  const before = answerReport();
  before.table[3] = { ...before.table[3], position_probabilities: [0, 0, 0.5, 0.5], relegation_probability: 0.5 };
  const stands = answersMod.clubStanding(report.table[3], report, before);
  assert.deepEqual([stands.chance, stands.was, stands.bad, stands.race], [0.7, 0.5, true, 'relegation']);
  assert.equal(answersMod.clubStanding(report.table[3], report).was, null);
  const gone = { ...report.table[3], position_probabilities: [0, 0, 0, 1], relegation_probability: 1 };
  assert.deepEqual(answersMod.clubStanding(gone, report), { text: 'Going down.' });   // never "relegation secured"
});

test('a redraw puts sideways rows, the page and the pressed control back where they were', () => {
  const { holdRows, holdPlace, holdSpot } = helpers;
  const row = (name, left) => ({ classList: [name], scrollLeft: left, scrollTo({ left: to }) { this.scrollLeft = to; } });
  const rootOf = (rows) => ({
    rows, style: { minHeight: '' }, offsetHeight: 900,
    querySelectorAll() { return this.rows; },
    getElementsByClassName(name) { return this.rows.filter((r) => r.classList[0] === name); },
  });
  const root = rootOf([row('bar', 0), row('bar', 120), row('strip', 40)]);
  const back = holdRows(root);
  root.rows = [row('bar', 0), row('bar', 0)];               // built anew, and one row is gone
  back();
  assert.deepEqual(root.rows.map((r) => r.scrollLeft), [0, 120]);

  const before = global.window;
  global.window = { scrollY: 700, scrollTo({ top }) { this.scrollY = top; }, scrollBy({ top }) { this.scrollY += top; } };
  try {
    const done = holdPlace(root);
    assert.equal(root.style.minHeight, '900px');
    global.window.scrollY = 300;                            // the browser pulled the page up
    done();
    assert.equal(root.style.minHeight, '');
    assert.equal(global.window.scrollY, 700);
    let top = 200;
    const button = { isConnected: true, getBoundingClientRect: () => ({ top }) };
    holdSpot(button, () => { top = 248; });
    assert.equal(global.window.scrollY, 748);
    holdSpot(button, () => { top = 0; }, () => null);       // nothing to follow: the page stays
    assert.equal(global.window.scrollY, 748);
  } finally { global.window = before; }
});

test('points needed: the chance per total, and the lowest total that is usually enough', () => {
  // Two places, totals 10 to 13: the share of runs each place ended on each.
  const placePoints = { from: 10, rows: [[0, 0.1, 0.32, 0.6], [0.4, 0.4, 0.08, 0.1]] };
  const curve = pointsMod.pointsCurve(placePoints, 1);
  assert.deepEqual(curve.map(({ points }) => points), [10, 11, 12, 13]);
  assert.ok(Math.abs(curve[2].chance - 0.8) < 1e-9);
  assert.equal(pointsMod.pointsEnough(curve), 12);
  assert.equal(pointsMod.pointsEnough(curve, 0.99), null);
  assert.deepEqual(pointsMod.pointsCurve(undefined, 1), []);
});

test('points needed: every goal shows the same number of totals, and a chance never falls', () => {
  const curve = [{ points: 11, chance: 0.2 }, { points: 12, chance: 0.8 }, { points: 13, chance: 0.75 }];
  const cells = pointsMod.pointsWindow(curve, 12);
  assert.deepEqual(cells.map(({ points }) => points), [6, 7, 8, 9, 10, 11, 12, 13, 14]);
  assert.deepEqual(cells.map(({ chance }) => chance), [0, 0, 0, 0, 0, 0.2, 0.8, 0.8, 1]);
  assert.deepEqual(pointsMod.pointsWindow([], null), []);
});

test('points needed: what is left to take, and when it is out of reach', () => {
  assert.deepEqual(pointsMod.pointsLeft({ points: 50 }, 9, 72), { need: 22, matches: 9, pace: 22 / 9, over: false });
  assert.equal(pointsMod.pointsLeft({ points: 50 }, 3, 72).over, true);
  assert.equal(pointsMod.pointsLeft({ points: 50 }, 3, 40).need, 0);
});

test('points needed: the goals are the bands of the top half and staying clear of the play-off', () => {
  assert.deepEqual(pointsMod.pointsGoals(answerReport()).map(({ last }) => last), [1, 2, 2]);
});

test('points needed: past seasons come from whole tables only, newest first', () => {
  const season = (year, position, points) => ({ season: year, league: 'eliteserien', position, played: 30, points });
  const teams = [{ seasons: [season(2024, 1, 60), season(2025, 1, 70)] }, { seasons: [season(2024, 2, 50)] }, { seasons: [season(2025, 2, 65)] },
    { seasons: [season(2023, 1, 58)] }];
  assert.deepEqual(pointsMod.pointsHistory(teams, 'eliteserien', [{ last: 1 }, { last: 2 }], 2), [
    { season: 2025, points: [70, 65] }, { season: 2024, points: [60, 50] }]);
  assert.equal(pointsMod.pointsHistory(teams, 'eliteserien', [{ last: 1 }], 2, 2025).length, 1);
});

test('a cache past its limit drops its oldest entries', () => {
  const cache = new Map();
  for (const key of ['a', 'b', 'c']) helpers.cacheSet(cache, key, key, 2);
  assert.deepStrictEqual([...cache.keys()], ['b', 'c']);
  helpers.cacheSet(cache, 'b', undefined, 2);            // a stored key takes no room
  assert.deepStrictEqual([...cache.keys()], ['b', 'c']);
});

test('European matches: a club sees its own, the soonest first, and a match called off drops out', () => {
  const m = (date, home, away, goals = null) => ({ comp: 'cl', date, time: '21:00', home_id: home, away_id: away, home_goals: goals, away_goals: goals });
  const data = { matches: [m('2026-12-08', 'viking', null, 3), m('2026-12-09', null, 'glimt', 0), m('2027-01-20', 'viking', null), m('2027-01-19', 'glimt', null), m('2026-07-23', 'glimt', null)] };
  const dates = (part) => part.map((one) => one.date);
  assert.deepEqual(dates(sharedMod.europeSplit(data, null, '2026-12-29').next), ['2027-01-19', '2027-01-20']);
  assert.deepEqual(dates(sharedMod.europeSplit(data, null, '2026-12-29').played), ['2026-12-09', '2026-12-08']);
  assert.deepEqual(dates(sharedMod.europeSplit(data, 'viking', '2026-12-29').next), ['2027-01-20']);
  assert.deepEqual(sharedMod.europeSplit(null).next, []);
});

/* ---------- explore-ratings.js ---------- */

const { ratedData, ratedLeagues, ratedClubs, ratedTicks } = require('../public/app/explore-ratings.js');
const { ratingsFromParams } = require('../public/app/shared.js');

test('Clubs of Europe: the three ways to rank a league, the search and the address', () => {
  // A deep league, and one with five strong clubs over a long tail: the average puts A first, the five best put B first.
  const clubs = [
    ...[1700, 1690, 1680, 1670, 1660, 1650].map((rating, i) => [`A${i}`, 'AAA', rating, null, null]),
    ...[1750, 1740, 1730, 1720, 1711, 1000].map((rating, i) => [`B${i}`, 'BBB', rating, null, null]),
    ['Łódź', 'CCC', 1800, null, null], ['Bodø/Glimt', 'CCC', 1400, 'bodo-glimt', null], ['Alone', 'DDD', 1500, null, null],
  ].sort((a, b) => b[2] - a[2]);
  const mean = (land) => { const own = clubs.filter((club) => club[1] === land); return Math.round(own.reduce((sum, club) => sum + club[2], 0) / own.length); };
  const data = ratedData({ asof: '2026-12-31', clubs, leagues: ['AAA', 'BBB', 'CCC'].map((land) => [land, `Liga ${land}`, mean(land), 6, 0]) });
  const order = (sort) => ratedLeagues(data, sort).map((league) => league.land).join(' ');
  assert.equal(order('mean'), 'AAA BBB CCC');
  assert.equal(order('top'), 'BBB AAA CCC');
  assert.equal(order('best'), 'CCC BBB AAA');
  assert.equal(data.league.get('BBB').top, 1730);
  assert.equal(data.league.get('CCC').top, 1600, 'fewer than five clubs: all of them');
  assert.deepEqual([data.low, data.high], [1000, 1800]);
  assert.deepEqual(ratedTicks(data), [1200, 1400, 1600]);

  // A country's second division is a league of its own, and its clubs are not the first's.
  const two = ratedData({ asof: '2026-12-31', clubs: [['A', 'AAA', 1700, null, null], ['B', 'AAA', 1600, null, null, 2], ['C', 'AAA', 1500, null, null]],
    leagues: [['AAA', 'Første', 1600, 2, 0], ['AAA', 'Andre', 1600, 1, 1, 2]] });
  assert.deepEqual(two.leagues.map((league) => [league.key, league.clubs.map((club) => club.name).join('')]), [['AAA', 'AC'], ['AAA2', 'B']]);
  assert.deepEqual(ratedClubs(two, 'AAA', 'andre', () => 'Land').map((club) => club.name), ['B']);

  const country = (land) => ({ AAA: 'Østerrike', BBB: 'Belgia', CCC: 'Polen', DDD: 'Malta' }[land]);
  const found = (query, land = '') => ratedClubs(data, land, query, country).map((club) => club.name);
  assert.deepEqual(found('lodz'), ['Łódź']);
  assert.deepEqual(found('glimt'), ['Bodø/Glimt']);
  assert.deepEqual(found('malta'), ['Alone']);
  assert.equal(found('osterrike liga').length, 6);
  assert.deepEqual(found('b0', 'AAA'), []);
  assert.equal(found('').length, clubs.length);

  const at = (query) => ratingsFromParams(new URLSearchParams(query));
  assert.deepEqual(at(''), { view: 'clubs', sort: 'mean', land: '' });
  assert.deepEqual(at('rv=ligaer&rs=topp5'), { view: 'leagues', sort: 'top', land: '' });
  assert.deepEqual(at('rs=mean&rl=<b>'), { view: 'clubs', sort: 'mean', land: '' });
  assertBothLanguages([
    'explore.ratings.title', 'explore.ratings.desc', 'explore.ratings.short', 'explore.ratings.seo', 'ratings.view', 'ratings.clubs', 'ratings.leagues',
    'ratings.club', 'ratings.league', 'ratings.search', 'ratings.country', 'ratings.everyCountry', 'ratings.norwegian', 'ratings.all', 'ratings.none',
    'ratings.unavailable', 'ratings.asof', 'ratings.inside', 'ratings.press', 'ratings.scale', 'ratings.sort', 'ratings.how.clubs', 'europe.rank',
    ...['mean', 'top', 'best'].flatMap((sort) => [`ratings.sort.${sort}`, `ratings.col.${sort}`, `ratings.how.${sort}`]),
  ]);
});
