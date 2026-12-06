/* Pure referee & club-discipline aggregation helpers (loaded before /app/explore-referees.js). */

function refereeMinFilter(rows, minMatches) {
  return minMatches > 0 ? (rows || []).filter((r) => r.matches >= minMatches) : (rows || []);
}

/* How far a side's performance drifts from zero by luck alone: its spread
   over every team-match in the selection.
   Walk-forward, no referee-club pairing beats this (PROJECT_STATUS.md,
   "Referee tracker"), so the charts shade the 95 % range it allows. */
function refereeChanceSd(rows) {
  let n = 0, sum = 0, sq = 0;
  for (const r of rows || []) {
    for (const d of [r.home_perf, r.away_perf]) { n += 1; sum += d; sq += d * d; }
  }
  return n > 1 ? Math.sqrt(Math.max(0, (sq - (sum * sum) / n) / (n - 1))) : 0;
}

/* Half-width of that 95 % range over `matches` matches, per match or summed. */
function refereeChanceBand(sd, matches, metric) {
  if (!sd || !matches) return 0;
  return 1.96 * sd * (metric === 'perMatch' ? 1 / Math.sqrt(matches) : Math.sqrt(matches));
}

/* A club's performance per match with every referee: the
   level its referee bars are read against (clubs beat or trail the model
   for reasons of their own, and that carries over between seasons). */
function refereeClubBaseline(rows, teamId) {
  let matches = 0, diff = 0;
  for (const row of teamRefereeRows(rows, teamId)) { matches += row.matches; diff += row.diff; }
  return matches ? diff / matches : null;
}

function expandReferees(data) {
  const leagues = data?.leagues || ['eliteserien', 'obosligaen'];
  const refs = data?.referees || [];
  const teams = data?.teams || {};
  const label = (id) => {
    const raw = teams[id] || String(id);
    return typeof shortName === 'function' ? shortName(raw) : raw;
  };
  return (data?.matches || []).map((row) => ({
    match_id: row[0],
    date: row[1],
    season: row[2],
    league: leagues[row[3]] || 'eliteserien',
    referee: refs[row[4]] || 'Unknown',
    home_id: row[5],
    away_id: row[6],
    home: label(row[5]),
    away: label(row[6]),
    home_goals: row[7],
    away_goals: row[8],
    home_xpts: row[9],
    away_xpts: row[10],
    home_yellow: row[11] || 0,
    away_yellow: row[12] || 0,
    home_red: row[13] || 0,
    away_red: row[14] || 0,
    home_fouls: row[15] ?? null,
    away_fouls: row[16] ?? null,
    // Rating change against what the model expected before kickoff (home
    // side; the away side's is the negative): the referee view's measure.
    home_change: row[17] ?? 0,
    home_expected: row[18] ?? 0,
    home_perf: (row[17] ?? 0) - (row[18] ?? 0),
    away_perf: (row[18] ?? 0) - (row[17] ?? 0),
    home_xg: row[19] ?? null,
    away_xg: row[20] ?? null,
    // Penalties taken and the cards' minutes, for the referee pages; null where not known.
    home_pens: row[21] ?? null,
    away_pens: row[22] ?? null,
    cards_at: Array.isArray(row[23])
      ? row[23].map((v) => ({ minute: v >> 2, side: (v >> 1) & 1, red: (v & 1) === 1 }))
      : null,
  }));
}

function refereeFilter(rows, { league, season, asof } = {}) {
  return (rows || []).filter((r) => {
    if (league && r.league !== league) return false;
    if (season && season !== 'all' && r.season !== Number(season)) return false;
    if (asof && r.date > asof) return false;
    return true;
  });
}

/* Per referee. Counts and totals are plain; with `half`, the per-match rates weigh recent matches up:
   a match counts half as much once the referee has done `half` more. */
function refereeOverview(rows, { half = 0 } = {}) {
  const weight = new Map();
  if (half > 0) {
    const dec = 0.5 ** (1 / half);
    const sorted = [...(rows || [])].sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1
      : String(a.match_id) < String(b.match_id) ? -1 : String(a.match_id) > String(b.match_id) ? 1 : 0));
    const left = new Map();
    for (const r of sorted) left.set(r.referee, (left.get(r.referee) || 0) + 1);
    for (const r of sorted) {
      const n = left.get(r.referee) - 1;
      left.set(r.referee, n);
      weight.set(r, dec ** n);
    }
  }
  const byRef = new Map();
  for (const r of rows || []) {
    const w = weight.get(r) ?? 1;
    const cur = byRef.get(r.referee) || {
      referee: r.referee,
      matches: 0,
      seasonMin: r.season,
      seasonMax: r.season,
      homeWins: 0,
      draws: 0,
      awayWins: 0,
      homePts: 0,
      homeXpts: 0,
      goals: 0,
      yellows: 0,
      reds: 0,
      homeCards: 0,
      awayCards: 0,
      fouls: 0,
      homeFouls: 0,
      awayFouls: 0,
      foulsMatches: 0,
      cardsWithFouls: 0,
      // The same sums weighted (w = 1 without `half`): the per-match rates read these.
      w: { matches: 0, goals: 0, homeBias: 0, reds: 0, homeCards: 0, awayCards: 0, fouls: 0, homeFouls: 0, awayFouls: 0, foulsMatches: 0, cardsWithFouls: 0 },
    };
    const W = cur.w;
    cur.matches += 1;
    W.matches += w;
    if (r.season < cur.seasonMin) cur.seasonMin = r.season;
    if (r.season > cur.seasonMax) cur.seasonMax = r.season;
    cur.goals += (r.home_goals || 0) + (r.away_goals || 0);
    if (r.home_goals > r.away_goals) { cur.homeWins += 1; cur.homePts += 3; }
    else if (r.home_goals === r.away_goals) { cur.draws += 1; cur.homePts += 1; }
    else { cur.awayWins += 1; }
    cur.homeXpts += r.home_xpts;
    W.goals += w * ((r.home_goals || 0) + (r.away_goals || 0));
    W.homeBias += w * ((r.home_goals > r.away_goals ? 3 : r.home_goals === r.away_goals ? 1 : 0) - r.home_xpts);
    const matchYellows = r.home_yellow + r.away_yellow;
    const matchReds = r.home_red + r.away_red;
    cur.yellows += matchYellows;
    cur.reds += matchReds;
    cur.homeCards += r.home_yellow + r.home_red;
    cur.awayCards += r.away_yellow + r.away_red;
    W.reds += w * matchReds;
    W.homeCards += w * (r.home_yellow + r.home_red);
    W.awayCards += w * (r.away_yellow + r.away_red);
    if (r.home_fouls != null && r.away_fouls != null) {
      W.fouls += w * (r.home_fouls + r.away_fouls);
      W.homeFouls += w * r.home_fouls;
      W.awayFouls += w * r.away_fouls;
      W.foulsMatches += w;
      W.cardsWithFouls += w * (matchYellows + matchReds);
      cur.fouls += r.home_fouls + r.away_fouls;
      cur.homeFouls += r.home_fouls;
      cur.awayFouls += r.away_fouls;
      cur.foulsMatches += 1;
      cur.cardsWithFouls += matchYellows + matchReds;
    }
    byRef.set(r.referee, cur);
  }
  return [...byRef.values()]
    .map((row) => {
      const { w: W, ...rest } = row;
      const cards = row.yellows + row.reds;
      const homeBias = row.homePts - row.homeXpts;
      const per = (x) => (W.matches ? x / W.matches : 0);
      const perF = (x) => (row.foulsMatches ? x / W.foulsMatches : null);
      return {
        ...rest,
        cards,
        homeBias,
        homeBiasPerMatch: per(W.homeBias),
        goalsPerMatch: per(W.goals),
        homeCardsPerMatch: per(W.homeCards),
        awayCardsPerMatch: per(W.awayCards),
        awayHomeCardGap: per(W.awayCards - W.homeCards),
        redsPerMatch: per(W.reds),
        cardsPerMatch: per(W.homeCards + W.awayCards),
        foulsPerMatch: perF(W.fouls),
        homeFoulsPerMatch: perF(W.homeFouls),
        awayFoulsPerMatch: perF(W.awayFouls),
        foulsPerCard: row.foulsMatches && W.cardsWithFouls > 0 ? W.fouls / W.cardsWithFouls : null,
      };
    })
    .sort((a, b) => b.matches - a.matches || a.referee.localeCompare(b.referee));
}

function refereePairings(rows, minMatches = 10) {
  const byPair = new Map();
  for (const r of rows || []) {
    const sides = [
      [r.home_id, r.home, r.home_goals, r.away_goals, r.home_perf],
      [r.away_id, r.away, r.away_goals, r.home_goals, r.away_perf],
    ];
    for (const [id, team, gf, ga, perf] of sides) {
      const key = `${r.referee}\t${id}`;
      const cur = byPair.get(key) || {
        referee: r.referee,
        team_id: id,
        team,
        matches: 0,
        wins: 0,
        draws: 0,
        losses: 0,
        points: 0,
        perf: 0,
      };
      cur.matches += 1;
      if (gf > ga) { cur.wins += 1; cur.points += 3; }
      else if (gf === ga) { cur.draws += 1; cur.points += 1; }
      else { cur.losses += 1; }
      cur.perf += perf;
      byPair.set(key, cur);
    }
  }
  return [...byPair.values()]
    .filter((row) => row.matches >= minMatches)
    .map((row) => {
      return { ...row, diff: row.perf, perMatch: row.matches ? row.perf / row.matches : 0 };
    })
    .sort((a, b) => b.perMatch - a.perMatch || b.diff - a.diff);
}

function clubDisciplineRows(rows) {
  const byClub = new Map();
  for (const r of rows || []) {
    const sides = [
      [r.home_id, r.home, true, r.home_yellow, r.away_yellow, r.home_red, r.away_red, r.home_fouls, r.away_fouls],
      [r.away_id, r.away, false, r.away_yellow, r.home_yellow, r.away_red, r.home_red, r.away_fouls, r.home_fouls],
    ];
    for (const [id, team, isHome, yf, ya, rf, ra, ff, fa] of sides) {
      const cur = byClub.get(id) || {
        team_id: id,
        team,
        matches: 0,
        homeMatches: 0,
        awayMatches: 0,
        homeCardsFor: 0,
        awayCardsFor: 0,
        yellowsFor: 0,
        yellowsAgainst: 0,
        redsFor: 0,
        redsAgainst: 0,
        cardsForWithFouls: 0,
        cardsAgainstWithFouls: 0,
        foulsFor: 0,
        foulsAgainst: 0,
        foulsMatches: 0,
      };
      cur.matches += 1;
      if (isHome) { cur.homeMatches += 1; cur.homeCardsFor += yf + rf; }
      else { cur.awayMatches += 1; cur.awayCardsFor += yf + rf; }
      cur.yellowsFor += yf;
      cur.yellowsAgainst += ya;
      cur.redsFor += rf;
      cur.redsAgainst += ra;
      if (ff != null && fa != null) {
        cur.foulsFor += ff;
        cur.foulsAgainst += fa;
        cur.foulsMatches += 1;
        cur.cardsForWithFouls += yf + rf;
        cur.cardsAgainstWithFouls += ya + ra;
      }
      byClub.set(id, cur);
    }
  }
  return [...byClub.values()]
    .map((row) => {
      const cardsFor = row.yellowsFor + row.redsFor;
      const cardsAgainst = row.yellowsAgainst + row.redsAgainst;
      const cardsForPerMatch = row.matches ? cardsFor / row.matches : 0;
      const cardsAgainstPerMatch = row.matches ? cardsAgainst / row.matches : 0;
      const redsForPerMatch = row.matches ? row.redsFor / row.matches : 0;
      const redsAgainstPerMatch = row.matches ? row.redsAgainst / row.matches : 0;
      const foulsForPerMatch = row.foulsMatches ? row.foulsFor / row.foulsMatches : null;
      const foulsAgainstPerMatch = row.foulsMatches ? row.foulsAgainst / row.foulsMatches : null;
      const foulsPerCard = row.foulsMatches && row.cardsForWithFouls > 0 ? row.foulsFor / row.cardsForWithFouls : null;
      const foulsPerCardAgainst = row.foulsMatches && row.cardsAgainstWithFouls > 0 ? row.foulsAgainst / row.cardsAgainstWithFouls : null;
      return {
        ...row,
        cardsFor,
        cardsAgainst,
        cardsForPerMatch,
        cardsAgainstPerMatch,
        homeCardsPerMatch: row.homeMatches ? row.homeCardsFor / row.homeMatches : null,
        awayCardsPerMatch: row.awayMatches ? row.awayCardsFor / row.awayMatches : null,
        netCardsPerMatch: cardsAgainstPerMatch - cardsForPerMatch,
        redsForPerMatch,
        redsAgainstPerMatch,
        netRedsPerMatch: redsAgainstPerMatch - redsForPerMatch,
        netReds: row.redsAgainst - row.redsFor,
        totalCardsPerMatch: cardsForPerMatch + cardsAgainstPerMatch,
        foulsForPerMatch,
        foulsAgainstPerMatch,
        netFoulsPerMatch: row.foulsMatches ? (row.foulsAgainst - row.foulsFor) / row.foulsMatches : null,
        foulsPerCard,
        foulsPerCardAgainst,
        netFoulsPerCard: foulsPerCard != null && foulsPerCardAgainst != null ? foulsPerCard - foulsPerCardAgainst : null,
      };
    })
    .sort((a, b) => b.netCardsPerMatch - a.netCardsPerMatch || a.team.localeCompare(b.team));
}

function clubDisciplineBenchmarks(clubRows, teamId) {
  const rows = clubRows || [];
  const club = rows.find((c) => String(c.team_id) === String(teamId));
  if (!club || !rows.length) return null;

  const totalMatches = rows.reduce((s, c) => s + c.matches, 0);
  const totalHomeMatches = rows.reduce((s, c) => s + c.homeMatches, 0);
  const totalAwayMatches = rows.reduce((s, c) => s + c.awayMatches, 0);
  const totalFoulsMatches = rows.reduce((s, c) => s + c.foulsMatches, 0);
  const totalCardsWithFouls = rows.reduce((s, c) => s + c.cardsForWithFouls, 0);

  const avg = {
    cardsPerMatch: totalMatches ? rows.reduce((s, c) => s + c.cardsFor, 0) / totalMatches : 0,
    yellowsPerMatch: totalMatches ? rows.reduce((s, c) => s + c.yellowsFor, 0) / totalMatches : 0,
    redsPerMatch: totalMatches ? rows.reduce((s, c) => s + c.redsFor, 0) / totalMatches : 0,
    netCardsPerMatch: 0,
    homeCardsPerMatch: totalHomeMatches ? rows.reduce((s, c) => s + c.homeCardsFor, 0) / totalHomeMatches : null,
    awayCardsPerMatch: totalAwayMatches ? rows.reduce((s, c) => s + c.awayCardsFor, 0) / totalAwayMatches : null,
    foulsPerMatch: totalFoulsMatches ? rows.reduce((s, c) => s + c.foulsFor, 0) / totalFoulsMatches : null,
    foulsPerCard: totalFoulsMatches && totalCardsWithFouls > 0
      ? rows.reduce((s, c) => s + c.foulsFor, 0) / totalCardsWithFouls
      : null,
  };

  const buildMetric = (key, avgVal, higherIsBetter, neutralDiff = 0.03) => {
    const value = club[key];
    if (value == null || avgVal == null) return null;
    const valid = rows.filter((c) => c[key] != null);
    const diff = value - avgVal;
    const pct = avgVal > 0 ? (diff / avgVal) * 100 : null;
    const rank = 1 + valid.filter((c) => (higherIsBetter ? c[key] > value : c[key] < value)).length;
    const absDiffs = valid.map((c) => Math.abs(c[key] - avgVal)).sort((a, b) => b - a);
    const scale = absDiffs.length >= 6 && absDiffs[1] > 0 && absDiffs[0] > absDiffs[1] * 1.5
      ? absDiffs[1]
      : (absDiffs[0] || 1);
    const ratio = Math.max(-1, Math.min(1, diff / scale));
    let tone;
    if (pct != null ? Math.abs(pct) < 2 : Math.abs(diff) < neutralDiff) tone = 'neutral';
    else tone = (higherIsBetter ? diff > 0 : diff < 0) ? 'good' : 'bad';
    return { value, avg: avgVal, diff, pct, ratio, higherIsBetter, rank, of: valid.length, tone };
  };

  return {
    club,
    clubCount: rows.length,
    avg,
    metrics: {
      cardsFor: buildMetric('cardsForPerMatch', avg.cardsPerMatch, false),
      cardsAgainst: buildMetric('cardsAgainstPerMatch', avg.cardsPerMatch, true),
      netCards: buildMetric('netCardsPerMatch', 0, true, 0.05),
      foulsFor: buildMetric('foulsForPerMatch', avg.foulsPerMatch, false),
      foulsAgainst: buildMetric('foulsAgainstPerMatch', avg.foulsPerMatch, true),
      foulsPerCard: buildMetric('foulsPerCard', avg.foulsPerCard, true),
      homeCards: buildMetric('homeCardsPerMatch', avg.homeCardsPerMatch, false),
      awayCards: buildMetric('awayCardsPerMatch', avg.awayCardsPerMatch, false),
    },
  };
}

function seasonDisciplineRows(rows) {
  const bySeason = new Map();
  for (const r of rows || []) {
    const cur = bySeason.get(r.season) || {
      season: r.season,
      matches: 0,
      matchesWithRed: 0,
      yellows: 0,
      reds: 0,
      homeCards: 0,
      awayCards: 0,
      fouls: 0,
      foulsMatches: 0,
      cardsWithFouls: 0,
    };
    cur.matches += 1;
    const my = r.home_yellow + r.away_yellow;
    const mr = r.home_red + r.away_red;
    if (mr > 0) cur.matchesWithRed += 1;
    cur.yellows += my;
    cur.reds += mr;
    cur.homeCards += r.home_yellow + r.home_red;
    cur.awayCards += r.away_yellow + r.away_red;
    if (r.home_fouls != null && r.away_fouls != null) {
      cur.fouls += r.home_fouls + r.away_fouls;
      cur.foulsMatches += 1;
      cur.cardsWithFouls += my + mr;
    }
    bySeason.set(r.season, cur);
  }
  return [...bySeason.values()]
    .sort((a, b) => a.season - b.season)
    .map((row) => ({
      season: row.season,
      matches: row.matches,
      yellowsPerMatch: row.matches ? row.yellows / row.matches : 0,
      redsPerMatch: row.matches ? row.reds / row.matches : 0,
      redMatchPct: row.matches ? (100 * row.matchesWithRed) / row.matches : 0,
      cardsPerMatch: row.matches ? (row.yellows + row.reds) / row.matches : 0,
      foulsPerMatch: row.foulsMatches ? row.fouls / row.foulsMatches : null,
      foulsPerCard: row.foulsMatches && row.cardsWithFouls > 0 ? row.fouls / row.cardsWithFouls : null,
      awayHomeCardGap: row.matches ? (row.awayCards - row.homeCards) / row.matches : 0,
    }));
}

function refereeTeamRows(rows, referee) {
  const byTeam = new Map();
  for (const r of rows || []) {
    if (r.referee !== referee) continue;
    const sides = [
      [r.home_id, r.home, r.home_goals, r.away_goals, r.home_perf, r.home_yellow, r.away_yellow, r.home_red, r.away_red, r.home_fouls, r.away_fouls],
      [r.away_id, r.away, r.away_goals, r.home_goals, r.away_perf, r.away_yellow, r.home_yellow, r.away_red, r.home_red, r.away_fouls, r.home_fouls],
    ];
    for (const [id, team, gf, ga, perf, yf, ya, rf, ra, ff, fa] of sides) {
      const cur = byTeam.get(id) || {
        team_id: id,
        team,
        matches: 0,
        wins: 0,
        draws: 0,
        losses: 0,
        points: 0,
        perf: 0,
        yellowsFor: 0,
        yellowsAgainst: 0,
        redsFor: 0,
        redsAgainst: 0,
        foulsFor: 0,
        foulsAgainst: 0,
        foulsMatches: 0,
      };
      cur.matches += 1;
      if (gf > ga) { cur.wins += 1; cur.points += 3; }
      else if (gf === ga) { cur.draws += 1; cur.points += 1; }
      else { cur.losses += 1; }
      cur.perf += perf;
      cur.yellowsFor += yf;
      cur.yellowsAgainst += ya;
      cur.redsFor += rf;
      cur.redsAgainst += ra;
      if (ff != null && fa != null) {
        cur.foulsFor += ff;
        cur.foulsAgainst += fa;
        cur.foulsMatches += 1;
      }
      byTeam.set(id, cur);
    }
  }
  return [...byTeam.values()]
    .map((row) => ({ ...row, diff: row.perf, perMatch: row.matches ? row.perf / row.matches : 0 }))
    .sort((a, b) => b.diff - a.diff || a.team.localeCompare(b.team));
}

function teamRefereeRows(rows, teamId) {
  const target = String(teamId);
  const byRef = new Map();
  for (const r of rows || []) {
    const isHome = String(r.home_id) === target;
    const isAway = String(r.away_id) === target;
    if (!isHome && !isAway) continue;
    const [gf, ga, perf, yf, ya, rf, ra, ff, fa] = isHome
      ? [r.home_goals, r.away_goals, r.home_perf, r.home_yellow, r.away_yellow, r.home_red, r.away_red, r.home_fouls, r.away_fouls]
      : [r.away_goals, r.home_goals, r.away_perf, r.away_yellow, r.home_yellow, r.away_red, r.home_red, r.away_fouls, r.home_fouls];
    const cur = byRef.get(r.referee) || {
      referee: r.referee,
      matches: 0,
      wins: 0,
      draws: 0,
      losses: 0,
      points: 0,
      perf: 0,
      yellowsFor: 0,
      yellowsAgainst: 0,
      redsFor: 0,
      redsAgainst: 0,
      foulsFor: 0,
      foulsAgainst: 0,
      foulsMatches: 0,
    };
    cur.matches += 1;
    if (gf > ga) { cur.wins += 1; cur.points += 3; }
    else if (gf === ga) { cur.draws += 1; cur.points += 1; }
    else { cur.losses += 1; }
    cur.perf += perf;
    cur.yellowsFor += yf;
    cur.yellowsAgainst += ya;
    cur.redsFor += rf;
    cur.redsAgainst += ra;
    if (ff != null && fa != null) {
      cur.foulsFor += ff;
      cur.foulsAgainst += fa;
      cur.foulsMatches += 1;
    }
    byRef.set(r.referee, cur);
  }
  return [...byRef.values()]
    .map((row) => ({ ...row, diff: row.perf, perMatch: row.matches ? row.perf / row.matches : 0 }))
    .sort((a, b) => b.diff - a.diff || a.referee.localeCompare(b.referee));
}

function refereePairingMatches(rows, referee, teamId) {
  const target = String(teamId);
  const out = [];
  for (const r of rows || []) {
    if (r.referee !== referee) continue;
    const isHome = String(r.home_id) === target;
    const isAway = String(r.away_id) === target;
    if (!isHome && !isAway) continue;
    const sign = isHome ? 1 : -1;
    const [gf, ga, xgf, xga, yf, rf, ya, ra, ff, fa, oppId, oppName, teamName] = isHome
      ? [r.home_goals, r.away_goals, r.home_xg, r.away_xg, r.home_yellow, r.home_red, r.away_yellow, r.away_red, r.home_fouls, r.away_fouls, r.away_id, r.away, r.home]
      : [r.away_goals, r.home_goals, r.away_xg, r.home_xg, r.away_yellow, r.away_red, r.home_yellow, r.home_red, r.away_fouls, r.home_fouls, r.home_id, r.home, r.away];
    const pts = gf > ga ? 3 : (gf === ga ? 1 : 0);
    out.push({
      match_id: r.match_id,
      date: r.date,
      season: r.season,
      isHome,
      team_id: target,
      team: teamName,
      opponent_id: oppId,
      opponent: oppName,
      gf,
      ga,
      pts,
      xgf,
      xga,
      change: sign * r.home_change,
      expected: sign * r.home_expected,
      diff: sign * (r.home_change - r.home_expected),
      yf,
      rf,
      ya,
      ra,
      ff,
      fa,
    });
  }
  return out.sort((a, b) => b.date.localeCompare(a.date) || String(b.match_id).localeCompare(String(a.match_id)));
}

function redCardImpact(rows) {
  let recN = 0, recPts = 0, recPerf = 0;
  let drwN = 0, drwPts = 0, drwPerf = 0;
  let redMatches = 0, totalReds = 0;
  const totalMatches = (rows || []).length;
  for (const r of rows || []) {
    const matchReds = (r.home_red || 0) + (r.away_red || 0);
    if (matchReds > 0) redMatches += 1;
    totalReds += matchReds;
    const hp = r.home_goals > r.away_goals ? 3 : (r.home_goals === r.away_goals ? 1 : 0);
    const ap = r.away_goals > r.home_goals ? 3 : (r.away_goals === r.home_goals ? 1 : 0);
    for (const [pts, perf, rf, ra] of [[hp, r.home_perf, r.home_red, r.away_red], [ap, r.away_perf, r.away_red, r.home_red]]) {
      if (rf > 0 && ra === 0) { recN += 1; recPts += pts; recPerf += perf; }
      else if (ra > 0 && rf === 0) { drwN += 1; drwPts += pts; drwPerf += perf; }
    }
  }
  return {
    totalMatches,
    totalReds,
    redMatchPct: totalMatches ? (100 * redMatches) / totalMatches : 0,
    received: {
      n: recN,
      ptsPerMatch: recN ? recPts / recN : null,
      diffPerMatch: recN ? recPerf / recN : null,
    },
    drawn: {
      n: drwN,
      ptsPerMatch: drwN ? drwPts / drwN : null,
      diffPerMatch: drwN ? drwPerf / drwN : null,
    },
  };
}

function varEraComparison(rows) {
  const agg = (subset) => {
    const n = subset.length;
    let cards = 0, reds = 0, redM = 0, fouls = 0, foulsM = 0;
    for (const r of subset) {
      const mr = (r.home_red || 0) + (r.away_red || 0);
      cards += (r.home_yellow || 0) + (r.away_yellow || 0) + mr;
      reds += mr;
      if (mr > 0) redM += 1;
      if (r.home_fouls != null && r.away_fouls != null) { fouls += r.home_fouls + r.away_fouls; foulsM += 1; }
    }
    return {
      n,
      cardsPerMatch: n ? cards / n : 0,
      redsPerMatch: n ? reds / n : 0,
      redMatchPct: n ? (100 * redM) / n : 0,
      foulsPerMatch: foulsM ? fouls / foulsM : null,
    };
  };
  const pre = (rows || []).filter((r) => r.season < 2023);
  const varR = (rows || []).filter((r) => r.season >= 2023);
  if (pre.length < 10 || varR.length < 10) return null;
  const preVar = agg(pre);
  const varEra = agg(varR);
  const redLiftPct = preVar.redsPerMatch > 0 ? ((varEra.redsPerMatch - preVar.redsPerMatch) / preVar.redsPerMatch) * 100 : null;
  return { preVar, varEra, redLiftPct };
}

function feistiestMatches(rows, limit = 5) {
  return [...(rows || [])]
    .map((r) => {
      const yellows = (r.home_yellow || 0) + (r.away_yellow || 0);
      const reds = (r.home_red || 0) + (r.away_red || 0);
      const fouls = r.home_fouls != null && r.away_fouls != null ? r.home_fouls + r.away_fouls : null;
      return { ...r, yellows, reds, totalCards: yellows + reds, totalFouls: fouls };
    })
    .sort((a, b) => b.totalCards - a.totalCards
      || b.reds - a.reds
      || (b.totalFouls ?? -1) - (a.totalFouls ?? -1)
      || b.date.localeCompare(a.date))
    .slice(0, limit);
}

function refereeScatterLabels(rows) {
  const byLast = new Map();
  for (const r of rows) {
    const parts = r.referee.trim().split(/\s+/);
    const last = parts[parts.length - 1];
    byLast.set(last, (byLast.get(last) || 0) + 1);
  }
  return new Map(rows.map((r) => {
    const parts = r.referee.trim().split(/\s+/);
    const last = parts[parts.length - 1];
    if ((byLast.get(last) || 0) <= 1 || parts.length === 1) return [r.referee, last];
    const initials = parts.slice(0, -1).map((p) => `${p[0]}.`).join(' ');
    return [r.referee, `${initials} ${last}`];
  }));
}

/* The match view's expected cards per side (PROJECT_STATUS.md, "Re-test with the teams' own stats";
   experiments/improvements/referee_team_card_forecast.py, constants refitted on Eliteserien 2020-2026,
   1,599 matches; mirrored by referee_card_fixtures.py). From matches before the match's day only:
   a side's cards = base x its own card rate x the cards its opponent usually draws x the referee's
   card rate (each against the league, decayed and shrunk) x the away and underdog tilt every referee
   shares x a derby factor, exp(0.43 x rivalry x exp(-|xP gap|)), so an even derby runs hottest.
   Walk-forward on 2022-2026 it beats the tilt alone by 71 deviance (t -4.5, all five seasons); the
   derby factor adds -13.3 more (t -2.66, all five; referee_card_derbies.py).
   Null when the league has no earlier matches (OBOS-ligaen has no referee rows yet). */
/* The referee's own rates on display (match view tiles, Dommere view): half-life in his matches. Shorter
   than the model's refHalf: 25 predicts his next match's cards best of 8-60 (and ties 34), and follows a
   change of style twice as fast (PROJECT_STATUS.md, "Referee rates weighted to recent matches"). */
const REF_DISPLAY_HALF = 25;
const CARD_MODEL = {
  b0: 0.3839, away: 0.1253, underdog: 0.0624, club: 0.8556, drawn: 0.6554, referee: 1.3278, derby: 0.4294,
  clubHalf: 38, clubShrink: 15, refHalf: 60, refShrink: 40,
};
/* Rivalry ratings 0-1 (experiments/improvements/rivalries.py: 1 the biggest derby, 0.8-0.9 a named
   derby, 0.5-0.7 regional, 0.3-0.5 nearby or historic rivals), keyed by the two club ids (public_ids.TEAM_SLUGS) in order. */
const RIVALRY = new Map([
  ['jerv|start', 0.8],
  ['kfum|valerenga', 0.6],
  ['kfum|lillestrom', 0.3],
  ['kfum|stabaek', 0.4],
  ['mjondalen|odd', 0.3],
  ['mjondalen|stromsgodset', 0.9],
  ['odd|stromsgodset', 0.4],
  ['odd|sandefjord', 0.6],
  ['odd|start', 0.3],
  ['stromsgodset|valerenga', 0.3],
  ['rosenborg|valerenga', 0.4],
  ['hamkam|valerenga', 0.3],
  ['lillestrom|valerenga', 1],
  ['stabaek|valerenga', 0.5],
  ['sandefjord|stromsgodset', 0.4],
  ['bodo-glimt|rosenborg', 0.5],
  ['bodo-glimt|tromso', 0.85],
  ['bodo-glimt|molde', 0.4],
  ['aalesund|kristiansund', 0.5],
  ['aalesund|molde', 0.75],
  ['fredrikstad|sarpsborg-08', 0.85],
  ['brann|rosenborg', 0.5],
  ['kristiansund|rosenborg', 0.4],
  ['rosenborg|tromso', 0.3],
  ['molde|rosenborg', 0.85],
  ['hamkam|lillestrom', 0.5],
  ['brann|viking', 0.9],
  ['brann|haugesund', 0.4],
  ['lillestrom|stabaek', 0.3],
  ['haugesund|viking', 0.7],
  ['bryne|viking', 0.7],
  ['bryne|haugesund', 0.5],
  ['kristiansund|molde', 0.6],
]);
function rivalry(a, b) {
  const [x, y] = [String(a), String(b)].sort();
  return RIVALRY.get(`${x}|${y}`) || 0;
}
function expectedCards(rows, league, cutoff, homeId, awayId, referee, xpGap, { neutral = false } = {}) {
  const M = CARD_MODEL;
  const day = String(cutoff).slice(0, 10);
  const prior = (rows || []).filter((r) => r.league === league && r.date < day)
    .sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : String(a.match_id) < String(b.match_id) ? -1 : 1));
  if (!prior.length) return null;
  const clubDec = 0.5 ** (1 / M.clubHalf);
  const refDec = 0.5 ** (1 / M.refHalf);
  const own = new Map(); const drawn = new Map(); const refs = new Map();
  const add = (map, key, x, dec) => {
    const cur = map.get(key) || [0, 0];
    map.set(key, [cur[0] * dec + x, cur[1] * dec + 1]);
  };
  let total = 0;
  for (const r of prior) {
    const hc = r.home_yellow + r.home_red;
    const ac = r.away_yellow + r.away_red;
    const h = String(r.home_id); const a = String(r.away_id);
    add(own, h, hc, clubDec); add(drawn, h, ac, clubDec);
    add(own, a, ac, clubDec); add(drawn, a, hc, clubDec);
    add(refs, r.referee, hc + ac, refDec);
    total += hc + ac;
  }
  const lc = total / (2 * prior.length);
  const rate = (map, key, priorRate, shrink) => {
    const [v, w] = map.get(key) || [0, 0];
    return (v + shrink * priorRate) / (w + shrink);
  };
  const refFactor = (rate(refs, referee, 2 * lc, M.refShrink) / (2 * lc)) ** M.referee;
  const riv = rivalry(homeId, awayId);
  const derby = Math.exp(M.derby * riv * Math.exp(-Math.abs(xpGap)));
  const side = (club, opp, away, under) => {
    const o = (rate(own, String(club), lc, M.clubShrink) / lc) ** M.club;
    const d = (rate(drawn, String(opp), lc, M.clubShrink) / lc) ** M.drawn;
    const venue = Math.exp(M.away * away + M.underdog * under);
    // For display, venue split in two and centred on an average side (neither home nor away):
    // where = home x0.94 / away x1.06, strength = the underdog tilt; where x strength x exp(away/2) = venue.
    const where = Math.exp(M.away * (away - 0.5));
    const strength = Math.exp(M.underdog * under);
    return { mu: Math.exp(M.b0) * o * d * venue * refFactor * derby, own: o, opp: d, venue, where, strength };
  };
  return {
    league: 2 * lc,
    referee: refFactor,
    rivalry: riv,
    derby,
    home: side(homeId, awayId, neutral ? 0.5 : 0, -xpGap),
    away: side(awayId, homeId, neutral ? 0.5 : 1, xpGap),
  };
}

/* expectedCards for every match of a division at once, each as of its own day (only earlier days count):
   one walk in (date, match id) order instead of one pass per match. Map match_id -> { home, away, referee },
   home and away the sides' expected cards (mu), referee the referee's factor and league the day's league
   cards per match, as expectedCards gives them;
   a side's cards with an average referee are mu / referee. The match's xpGap is home_xpts - away_xpts. */
function expectedCardsSeries(rows, league) {
  const M = CARD_MODEL;
  const list = (rows || []).filter((r) => r.league === league)
    .sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : String(a.match_id) < String(b.match_id) ? -1 : 1));
  const clubDec = 0.5 ** (1 / M.clubHalf);
  const refDec = 0.5 ** (1 / M.refHalf);
  const own = new Map(); const drawn = new Map(); const refs = new Map();
  const add = (map, key, x, dec) => {
    const cur = map.get(key) || [0, 0];
    map.set(key, [cur[0] * dec + x, cur[1] * dec + 1]);
  };
  const rate = (map, key, priorRate, shrink) => {
    const [v, w] = map.get(key) || [0, 0];
    return (v + shrink * priorRate) / (w + shrink);
  };
  const out = new Map();
  let total = 0; let count = 0;
  for (let i = 0; i < list.length;) {
    let j = i;
    while (j < list.length && list[j].date === list[i].date) j += 1;
    if (count) {
      const lc = total / (2 * count);
      for (let k = i; k < j; k += 1) {
        const r = list[k];
        const xpGap = (r.home_xpts || 0) - (r.away_xpts || 0);
        const refFactor = (rate(refs, r.referee, 2 * lc, M.refShrink) / (2 * lc)) ** M.referee;
        const derby = Math.exp(M.derby * rivalry(r.home_id, r.away_id) * Math.exp(-Math.abs(xpGap)));
        const side = (club, opp, away, under) => Math.exp(M.b0)
          * (rate(own, String(club), lc, M.clubShrink) / lc) ** M.club
          * (rate(drawn, String(opp), lc, M.clubShrink) / lc) ** M.drawn
          * Math.exp(M.away * away + M.underdog * under) * refFactor * derby;
        out.set(String(r.match_id), { home: side(r.home_id, r.away_id, 0, -xpGap), away: side(r.away_id, r.home_id, 1, xpGap), referee: refFactor, league: 2 * lc });
      }
    }
    for (let k = i; k < j; k += 1) {
      const r = list[k];
      const hc = r.home_yellow + r.home_red;
      const ac = r.away_yellow + r.away_red;
      const h = String(r.home_id); const a = String(r.away_id);
      add(own, h, hc, clubDec); add(drawn, h, ac, clubDec);
      add(own, a, ac, clubDec); add(drawn, a, hc, clubDec);
      add(refs, r.referee, hc + ac, refDec);
      total += hc + ac;
      count += 1;
    }
    i = j;
  }
  return out;
}

/* The furthest any match's expected cards (referee and pairing in) have been from the league's average of
   its day, above or below (expectedCardsSeries): the half-width of an expected-cards scale centred on the
   average, so the most extreme match ever reaches one end. Kept per rows array and division. */
const cardReachCache = new WeakMap();
function expectedCardsReach(rows, league) {
  if (!rows) return 0;
  const byLeague = cardReachCache.get(rows) || new Map();
  cardReachCache.set(rows, byLeague);
  if (!byLeague.has(league)) {
    let reach = 0;
    for (const x of expectedCardsSeries(rows, league).values()) reach = Math.max(reach, Math.abs(x.home + x.away - x.league));
    byLeague.set(league, reach);
  }
  return byLeague.get(league);
}

/* Where a value sits, in percent, on an expected-cards scale centred on avg and reaching avg +- reach
   (the value itself widens it if it lies further out). Square-root spaced, so the usual gaps (median
   0.27 cards against a record 2.03) show: a tenth of the reach goes a third of the way to the end.
   Returns the place function and the value's and the average's place. */
function cardScale(value, avg, reach) {
  const half = Math.max(reach, Math.abs(value - avg), 0.5);
  const at = (v) => {
    const d = Math.min(1, Math.abs(v - avg) / half);
    return 50 + Math.sign(v - avg) * 50 * Math.sqrt(d);
  };
  return { at, value: at(value), avg: 50 };
}

/* The referees with a page of their own (/dommer/<navn>/): REF_PAGE_FROM Eliteserien matches or more, the
   rule pages.py writes them by. */
const REF_PAGE_FROM = 10;
function refereePageNames(rows) {
  const count = new Map();
  for (const r of rows || []) if (r.league === 'eliteserien') count.set(r.referee, (count.get(r.referee) || 0) + 1);
  return [...count].filter(([name, n]) => n >= REF_PAGE_FROM && name !== 'Unknown').map(([name]) => name);
}

/* Each referee's cards against what an average referee would have shown in the same matches (the card
   model without his own factor, as the referee page's dot strip reads it): the mean difference per match
   and its standard error, from the matches `series` (expectedCardsSeries) prices. */
function refereeStrictness(rows, series) {
  const byRef = new Map();
  for (const r of rows || []) {
    const x = series.get(String(r.match_id));
    if (!x) continue;
    const d = r.home_yellow + r.away_yellow + r.home_red + r.away_red - (x.home + x.away) / x.referee;
    const cur = byRef.get(r.referee) || { referee: r.referee, matches: 0, sum: 0, sq: 0 };
    cur.matches += 1; cur.sum += d; cur.sq += d * d;
    byRef.set(r.referee, cur);
  }
  return [...byRef.values()].map(({ referee, matches, sum, sq }) => {
    const diff = sum / matches;
    const sd = matches > 1 ? Math.sqrt(Math.max(0, (sq - matches * diff * diff) / (matches - 1))) : null;
    return { referee, matches, diff, se: sd == null ? null : sd / Math.sqrt(matches) };
  });
}

/* Stricter, milder or like an average referee: only a difference chance alone would give less than one
   time in twenty (1.96 standard errors) gets a side, and only from REF_PAGE_FROM matches. */
function strictnessVerdict(s) {
  if (!s || s.se == null || s.matches < REF_PAGE_FROM) return null;
  if (Math.abs(s.diff) < 1.96 * s.se) return 'even';
  return s.diff > 0 ? 'stricter' : 'milder';
}

/* Each club with one referee: its cards against what the card model expected (the club's own rate, its
   opponent's, home or away, strength, a derby and this referee's own rate are all in it), so what is left
   is the pairing. `series` is expectedCardsSeries. sd: the spread of a club's cards in one match by chance
   (Poisson: the square root of the cards expected), for the funnel's band, 1.96 sd / sqrt(n). */
function refereeClubResiduals(rows, referee, series) {
  const byClub = new Map();
  for (const r of rows || []) {
    if (r.referee !== referee) continue;
    const x = series.get(String(r.match_id));
    if (!x) continue;
    for (const [id, team, got, mu] of [[r.home_id, r.home, r.home_yellow + r.home_red, x.home], [r.away_id, r.away, r.away_yellow + r.away_red, x.away]]) {
      const cur = byClub.get(id) || { team_id: id, team, matches: 0, cards: 0, expected: 0 };
      cur.matches += 1; cur.cards += got; cur.expected += mu;
      byClub.set(id, cur);
    }
  }
  return [...byClub.values()].map((c) => ({
    ...c,
    perMatch: (c.cards - c.expected) / c.matches,
    sd: Math.sqrt(c.expected / c.matches),
  })).sort((a, b) => b.matches - a.matches || String(a.team).localeCompare(String(b.team)));
}

/* The league's rates to read one referee's against, like with like: each of his matches stands for its
   season's league average, weighted as refereeOverview weighs his own matches (with `half`, recent ones
   count more; without, all alike). League card levels move between seasons, so a plain average over
   every season would make anyone active in a high-card season look strict. */
function refereeBenchmark(mine, league, { half = 0 } = {}) {
  const keys = ['cards', 'reds', 'fouls', 'pens', 'homeCards', 'awayCards', 'homeFouls', 'awayFouls', 'foulsPerCard'];
  const bySeason = new Map();
  for (const r of league || []) {
    const s = bySeason.get(r.season) || { n: 0, nf: 0, np: 0, cf: 0, cards: 0, reds: 0, fouls: 0, pens: 0, homeCards: 0, awayCards: 0, homeFouls: 0, awayFouls: 0 };
    s.n += 1;
    s.cards += r.home_yellow + r.away_yellow + r.home_red + r.away_red;
    s.reds += r.home_red + r.away_red;
    s.homeCards += r.home_yellow + r.home_red;
    s.awayCards += r.away_yellow + r.away_red;
    if (r.home_fouls != null && r.away_fouls != null) { s.nf += 1; s.cf += r.home_yellow + r.away_yellow + r.home_red + r.away_red; s.fouls += r.home_fouls + r.away_fouls; s.homeFouls += r.home_fouls; s.awayFouls += r.away_fouls; }
    if (r.home_pens != null && r.away_pens != null) { s.np += 1; s.pens += r.home_pens + r.away_pens; }
    bySeason.set(r.season, s);
  }
  const rate = (s, key) => {
    if (key === 'foulsPerCard') return s.cf ? s.fouls / s.cf : null;
    const n = ['fouls', 'homeFouls', 'awayFouls'].includes(key) ? s.nf : key === 'pens' ? s.np : s.n;
    return n ? s[key] / n : null;
  };
  const sorted = [...(mine || [])].sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
  const dec = half > 0 ? 0.5 ** (1 / half) : 1;
  const sum = Object.fromEntries(keys.map((k) => [k, [0, 0]]));
  sorted.forEach((r, i) => {
    const s = bySeason.get(r.season);
    if (!s) return;
    const w = dec ** (sorted.length - 1 - i);
    for (const k of keys) {
      const v = rate(s, k);
      if (v != null) { sum[k][0] += w * v; sum[k][1] += w; }
    }
  });
  return Object.fromEntries(keys.map((k) => [k, sum[k][1] ? sum[k][0] / sum[k][1] : null]));
}

/* How much more a side's cards vary from match to match than Poisson allows (variance over mean of the
   card model's residuals, every side of every match in `series`; at least 1): the funnel's band widens by
   its square root, so it holds what chance gives real card counts. */
function cardDispersion(rows, series) {
  let sq = 0; let mu = 0;
  for (const r of rows || []) {
    const x = series.get(String(r.match_id));
    if (!x) continue;
    sq += (r.home_yellow + r.home_red - x.home) ** 2 + (r.away_yellow + r.away_red - x.away) ** 2;
    mu += x.home + x.away;
  }
  return mu ? Math.max(1, sq / mu) : 1;
}

/* Each club's results with one referee: won-drawn-lost, and points against the points the model expected
   before kick-off (3 P(win) + P(draw), the rows' xpts), per match. */
function refereeClubResults(rows, referee) {
  const byClub = new Map();
  for (const r of rows || []) {
    if (r.referee !== referee || r.home_xpts == null || r.away_xpts == null) continue;
    for (const [id, team, gf, ga, xp] of [[r.home_id, r.home, r.home_goals, r.away_goals, r.home_xpts], [r.away_id, r.away, r.away_goals, r.home_goals, r.away_xpts]]) {
      const cur = byClub.get(id) || { team_id: id, team, matches: 0, wins: 0, draws: 0, losses: 0, points: 0, expected: 0 };
      cur.matches += 1;
      if (gf > ga) { cur.wins += 1; cur.points += 3; } else if (gf === ga) { cur.draws += 1; cur.points += 1; } else cur.losses += 1;
      cur.expected += xp;
      byClub.set(id, cur);
    }
  }
  return [...byClub.values()].map((c) => ({ ...c, perMatch: (c.points - c.expected) / c.matches }))
    .sort((a, b) => b.matches - a.matches || String(a.team).localeCompare(String(b.team)));
}

/* How far one side's points stray from what the model expected, by chance, in one match: the spread of
   points minus expected points over every side of `rows` (points are 0, 1 or 3: no Poisson here). */
function pointsResidualSd(rows) {
  let n = 0; let sum = 0; let sq = 0;
  for (const r of rows || []) {
    if (r.home_xpts == null || r.away_xpts == null) continue;
    const pts = (gf, ga) => (gf > ga ? 3 : gf === ga ? 1 : 0);
    for (const d of [pts(r.home_goals, r.away_goals) - r.home_xpts, pts(r.away_goals, r.home_goals) - r.away_xpts]) { n += 1; sum += d; sq += d * d; }
  }
  return n > 1 ? Math.sqrt((sq - (sum * sum) / n) / (n - 1)) : 1.2;
}

/* Cards by quarter of an hour (0-15, ..., 76-90, stoppage time in its half's last block), as shares:
   from the matches whose card minutes are known. */
function cardMinuteShares(rows) {
  const bins = [0, 0, 0, 0, 0, 0];
  let matches = 0;
  for (const r of rows || []) {
    if (!Array.isArray(r.cards_at)) continue;
    matches += 1;
    for (const c of r.cards_at) bins[Math.min(5, Math.max(0, Math.ceil(c.minute / 15) - 1))] += 1;
  }
  const total = bins.reduce((s, v) => s + v, 0);
  return { matches, cards: total, shares: bins.map((v) => (total ? v / total : 0)) };
}

if (typeof module !== 'undefined') {
  module.exports = {
    expectedCardsSeries, refereePageNames, refereeClubResiduals, cardMinuteShares, REF_PAGE_FROM,
    refereeBenchmark, cardDispersion, refereeClubResults, pointsResidualSd, refereeStrictness, strictnessVerdict,
    refereeMinFilter, refereeChanceSd, refereeChanceBand, refereeClubBaseline,
    expandReferees, refereeFilter, refereeOverview, refereePairings,
    clubDisciplineRows, clubDisciplineBenchmarks, seasonDisciplineRows, refereeTeamRows, teamRefereeRows,
    refereePairingMatches, redCardImpact, varEraComparison, feistiestMatches,
    refereeScatterLabels, expectedCards, rivalry, expectedCardsReach, cardScale,
  };
}
