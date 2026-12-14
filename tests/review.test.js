const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const {
  reviewReadableAccent,
  reviewContrastInk,
  reviewExcitementScale,
  reviewFormatNum,
  reviewFormatSigned,
  reviewFormatPct,
  reviewBuildLeagueSlides,
  reviewBuildClubSlides,
} = require(path.join(__dirname, '..', 'public', 'app', 'review-data.js'));

test('reviewExcitementScale converts raw 0..1 excitement score onto 1..10 scale', () => {
  const scaled = reviewExcitementScale(0.636);
  assert.ok(scaled >= 9.0 && scaled <= 10.0, `expected 9..10, got ${scaled}`);
});

test('reviewFormatNum and reviewFormatPct always use decimal point in no and en', () => {
  assert.equal(reviewFormatNum(0.26, 2, 'no'), '0.26');
  assert.equal(reviewFormatNum(0.26, 2, 'en'), '0.26');
  assert.equal(reviewFormatPct(0.692, 1, 'no'), '69.2 %');
  assert.equal(reviewFormatPct(0.692, 1, 'en'), '69.2%');
  assert.equal(reviewFormatNum(1794, 0, 'no'), '1794');
  assert.equal(reviewFormatNum(50000, 0, 'no'), '50 000');
  assert.equal(reviewFormatNum(50000, 0, 'en'), '50,000');
  assert.equal(reviewFormatSigned(12.4, 1, 'no'), '+12.4');
  assert.equal(reviewFormatSigned(-3.5, 1, 'en'), '−3.5');
});

test('reviewReadableAccent adjusts near-white and near-black colors for dark stage contrast', () => {
  assert.equal(reviewReadableAccent('#ffffff'), '#e8be3a');
  assert.equal(reviewReadableAccent('#050505'), '#4f86ff');
  assert.equal(reviewReadableAccent('#1f5eff'), '#1f5eff');
  assert.equal(reviewContrastInk('#f5c518'), '#08101f');
  assert.equal(reviewContrastInk('#1f5eff'), '#ffffff');
});

test('reviewBuildLeagueSlides includes all 19 slides with intentional auto-continue pacing', () => {
  const full = {
    meta: { slug: 'eliteserien', name: 'Eliteserien', season: 2026 },
    totals: { matches: 240, goals: 700, goals_per_match: 2.92, total_xg: 680.0, goal_bins: [90, 100, 110, 120, 130, 150] },
    eras: [{ key: 'spring', leader: { team_id: 'a', team: 'A', ppg: 2.5 } }],
    overachievers: { quiz_choices: [{ team_id: 'a' }, { team_id: 'b' }, { team_id: 'c' }] },
    title_race: { dates: ['2026-04-01', '2026-11-30'], series: [{ team_id: 'a', probs: [0.5, 0.9], positions: [2, 1] }, { team_id: 'b', probs: [0.3, 0.1], positions: [1, 2] }] },
    champion: { team_id: 'a', team: 'A', points: 70, rating: 1900 },
    streaks: { win_streak: { length: 9, teams: [{ team_id: 'a', team: 'A' }] } },
    movers: { riser: { team_id: 'a' }, faller: { team_id: 'b' } },
    luck: { heist: { match_id: 'm1' }, table: { top: [{ team_id: 'a', diff: 8 }], bottom: [{ team_id: 'b', diff: -8 }] } },
    drama: { wildest: { match_id: 'm2' } },
    styles: { awards: [{ key: 'pressing', team_id: 'a' }] },
    players: { awards: [{ key: 'mvp', name: 'Player' }], mvp_quiz: [{ id: '1', is_winner: true }, { id: '2', is_winner: false }] },
    referees: { strictest: { name: 'Ref' } },
    bottom: { relegated: [{ team_id: 'z' }] },
  };
  const fullSlides = reviewBuildLeagueSlides(full, { score: 120.5, rank: 12 });
  assert.equal(fullSlides.length, 19);
  assert.equal(fullSlides[0].type, 'opener');
  assert.equal(fullSlides[fullSlides.length - 1].type, 'finale');
  // Interactive/explorable slides never auto-continue
  for (const id of ['quiz_odds', 'season_mountain', 'title_race', 'luck_table', 'luck_heist', 'match_replay', 'styles', 'quiz_mvp', 'players', 'predict', 'finale']) {
    const s = fullSlides.find((x) => x.id === id);
    assert.equal(s.durationMs, 0, `${id} should not auto-continue`);
  }
  // Passive narrative slides auto-continue
  for (const id of ['opener', 'intro', 'eras', 'champion', 'streaks', 'movers', 'referees', 'bottom']) {
    const s = fullSlides.find((x) => x.id === id);
    assert.ok(s.durationMs > 0, `${id} should auto-continue`);
  }

  const minimal = { ...full, styles: null, players: null, referees: null };
  const minSlides = reviewBuildLeagueSlides(minimal, null);
  assert.equal(minSlides.length, 15);
  assert.equal(minSlides.some((s) => s.type === 'styles' || s.type === 'players' || s.type === 'quiz_mvp' || s.type === 'referees'), false);
});

test('reviewBuildClubSlides builds 10 slides with full data and 8 without players/radar', () => {
  const league = {
    meta: { slug: 'eliteserien', name: 'Eliteserien', season: 2026 },
    clubs: {
      viking: {
        team_id: 'viking',
        team: 'Viking',
        position: 2,
        points: 68,
        archetype: 'pressing',
        eras: [{ key: 'spring', ppg: 2.3, wins: 7, draws: 1, losses: 1 }],
        radar: [0.8, 0.7, 0.75, 0.6, 0.85],
        quiz_choices: [{ match_id: '1' }, { match_id: '2' }],
        trajectory: [{ date: '2026-04-01', pos: 4, rating: 1800 }, { date: '2026-11-30', pos: 2, rating: 1860 }],
        best_win: { score: '3–1', opponent: 'Brann' },
        top_players: [{ name: 'Zlatko Tripić' }],
        luck: { pts: 68, xpts: 63.4, diff: 4.6 },
      },
    },
  };
  assert.equal(reviewBuildClubSlides(league, 'viking').length, 10);
  league.clubs.viking.top_players = [];
  league.clubs.viking.radar = null;
  assert.equal(reviewBuildClubSlides(league, 'viking').length, 8);
});
