/* ---------- explore: relegation play-off (viz=playoff) ----------------- */

/* The tie between Eliteserien's 14th and OBOS-ligaen's play-off winner as a
   grid (`report.relegation_playoff.pairs`): a row per club that can finish 14th,
   a column per club that can win OBOS-ligaen's bracket, a cell per pairing the
   runs produced. Rows and columns hold their share of the runs and how often the
   Eliteserien club stays up inside them; clubs under `minShare` are left off the
   grid (their pairings are noise at this run count) but stay in the overall figure. */
const PLAYOFF_MIN_SHARE = 0.005;
function playoffGrid(tie, minShare = PLAYOFF_MIN_SHARE) {
  const rows = new Map();
  const cols = new Map();
  const cells = new Map();
  let total = 0;
  let kept = 0;
  const add = (map, id, pair) => {
    const side = map.get(id) || { id, name: tie.teams[id] || id, total: 0, kept: 0 };
    side.total += pair.p;
    side.kept += pair.p * pair.stay;
    map.set(id, side);
  };
  for (const pair of tie.pairs) {
    add(rows, pair.top, pair);
    add(cols, pair.bottom, pair);
    cells.set(`${pair.top}|${pair.bottom}`, pair);
    total += pair.p;
    kept += pair.p * pair.stay;
  }
  const shown = (map) => [...map.values()]
    .filter((side) => side.total >= minShare)
    .map((side) => ({ ...side, stay: side.kept / side.total }))
    .sort((a, b) => b.total - a.total || a.name.localeCompare(b.name));
  return { rows: shown(rows), cols: shown(cols), cells, total, stay: total ? kept / total : 0 };
}

function renderPlayoff(report, body) {
  const tie = report.relegation_playoff;
  if (!tie || (!tie.pairs.length && !tie.survival?.length)) {
    body.replaceChildren(el('p', 'explore-empty', t('playoff.empty')));
    return;
  }
  const wrap = el('div', 'playoff');
  if (tie.pairs.length) wrap.appendChild(playoffIsFinished(tie) ? playoffSettled(report, tie) : playoffMatrix(report, tie));
  if (tie.survival?.length) wrap.appendChild(playoffSurvival(tie));
  body.replaceChildren(wrap);
}

/* A club's crest and name, opening its page. */
function playoffClub(id, name, className) {
  const club = el('button', className);
  club.type = 'button';
  const crest = teamLogo(id, name, true);
  if (crest) club.appendChild(crest);
  club.appendChild(el('span', '', name));
  club.addEventListener('click', () => openTeamView(id, name));
  return club;
}

/* Whether the play-off tie is finished: either explicitly marked settled on
   file, or both legs of the locked tie have been played with a decided winner. */
function playoffIsFinished(tie) {
  if (!tie?.pairs?.length) return false;
  if (tie.settled) return true;
  if (tie.pairs.length !== 1) return false;
  const [pair] = tie.pairs;
  if (pair.p < 0.995 || (pair.stay !== 0 && pair.stay !== 1)) return false;
  const { legs } = playoffFixtures(tie);
  return legs.length === 2 && legs.every((leg) => leg.home_goals != null && leg.away_goals != null);
}

/* Aggregate goals over the two-legged tie, from the Eliteserien club (`pair.top`)
   and OBOS-ligaen club (`pair.bottom`) perspectives. */
function playoffAggregate(pair, legs) {
  if (!pair || !legs || legs.length < 2 || legs.some((l) => l.home_goals == null || l.away_goals == null)) return null;
  let topGoals = 0;
  let bottomGoals = 0;
  for (const leg of legs) {
    if (leg.home === pair.top) {
      topGoals += leg.home_goals;
      bottomGoals += leg.away_goals;
    } else if (leg.away === pair.top) {
      topGoals += leg.away_goals;
      bottomGoals += leg.home_goals;
    }
  }
  return { topGoals, bottomGoals, decidedOnPens: topGoals === bottomGoals };
}

/* A played play-off: summary card (winner, aggregate, leg scores) and the full
   completed bracket underneath when match results are on file. */
function playoffSettled(report, tie) {
  const [pair] = tie.pairs;
  const top = tie.teams[pair.top] || pair.top;
  const bottom = tie.teams[pair.bottom] || pair.bottom;
  const stayed = pair.stay >= 0.5;
  const fx = playoffFixtures(tie);
  const agg = playoffAggregate(pair, fx.legs);

  const wrap = el('div', 'playoff__view');
  const card = el('section', 'playoff__next playoff__summary');

  const head = el('div', 'playoff__next-head');
  const meta = el('div', 'playoff__next-meta');
  meta.append(el('span', 'playoff__next-badge', t('playoff.settled.badge')), el('span', 'playoff__next-round', t('playoff.tie')));
  head.append(meta, el('span', 'playoff__next-when', String(report.league.season)));
  card.appendChild(head);

  const matchup = el('div', 'playoff__next-matchup playoff__summary-matchup');
  const topWrap = el('div', `playoff__next-side playoff__next-side--es${stayed ? '' : ' playoff__next-side--lost'}`);
  topWrap.append(
    el('span', 'playoff__next-venue', t('playoff.eliteserien14th')),
    playoffClub(pair.top, top, 'playoff__club playoff__club--hero'),
  );
  const bottomWrap = el('div', `playoff__next-side playoff__next-side--obos playoff__next-side--away${stayed ? ' playoff__next-side--lost' : ''}`);
  bottomWrap.append(
    el('span', 'playoff__next-venue', t('playoff.bracketWinner')),
    playoffClub(pair.bottom, bottom, 'playoff__club playoff__club--hero'),
  );
  const mid = agg
    ? el('div', 'playoff__agg-box')
    : el('span', 'playoff__next-v', t('playoff.v'));
  if (agg) {
    mid.append(
      el('b', 'playoff__agg-score', `${agg.topGoals}–${agg.bottomGoals}`),
      el('span', 'playoff__agg-label', t('playoff.settled.agg')),
    );
  }
  matchup.append(topWrap, mid, bottomWrap);
  card.appendChild(matchup);

  card.appendChild(el(
    'p',
    `playoff__next-verdict playoff__next-verdict--${stayed ? 'es' : 'obos'}`,
    t(stayed ? 'playoff.settled.headlineStayed' : 'playoff.settled.headlineDown', { top, bottom }),
  ));
  card.appendChild(el('p', 'playoff__next-note', t(stayed ? 'playoff.settled.stayed' : 'playoff.settled.down', { top, bottom })));

  if (agg) {
    const legList = el('div', 'playoff__legs-summary');
    fx.legs.forEach((leg, i) => {
      const row = el('div', 'playoff__leg-row');
      const label = `${t(i === 0 ? 'playoff.leg1Title' : 'playoff.leg2Title')}${leg.date ? ` · ${formatDate(leg.date)}` : ''}`;
      const home = tie.teams[leg.home] || leg.home;
      const away = tie.teams[leg.away] || leg.away;
      row.append(
        el('span', 'playoff__leg-meta', label),
        el('b', 'playoff__leg-score', `${home} ${leg.home_goals}–${leg.away_goals} ${away}`),
      );
      legList.appendChild(row);
    });
    if (agg.decidedOnPens) {
      legList.appendChild(el('p', 'playoff__next-note', t('playoff.settled.penalties')));
    }
    card.appendChild(legList);
  }

  wrap.appendChild(card);

  if ((tie.matches || []).length) {
    wrap.appendChild(playoffBracket(report, playoffGrid(tie), tie, fx, null, true));
  }
  return wrap;
}

/* "N of 100 seasons": how often something happens, as a whole number out of a
   hundred ("<1" for what rounds to none). */
function playoffOf100(share) {
  const n = Math.round(share * 100);
  return n < 1 ? '<1' : num(n);
}

/* The ties worth a card: pairings of at least `minShare` of the runs (thinner
   ones are Monte Carlo noise, so no chance of winning is printed for them), most
   common first, at most `limit`. */
function playoffCards(tie, minShare = 0.01, limit = 6) {
  return tie.pairs.filter((pair) => pair.p >= minShare).sort((a, b) => b.p - a.p).slice(0, limit);
}

/* The ladder replaced semi-finals in this season's play-off (mirrors LADDER_FROM in
   simulation/playoffs.py). */
const PLAYOFF_LADDER_FROM = 2019;
/* The dates NFF drew for a season's play-offs (nff.no, "Slik spilles
   kvalifiseringskampene", 22 Oct 2026): the bracket's rounds, then the two legs of
   the tie with Eliteserien's 14th. A season not listed shows its bracket without dates. */
const PLAYOFF_CALENDAR = {
  2026: { rounds: ['2026-11-22', '2026-11-29', '2026-12-06'], legs: ['2026-12-17', '2026-12-21'] },
};

/* "5th" in English, "5." in Norwegian. */
function playoffPlace(n) {
  if (currentLang === 'no') return `${n}.`;
  const last = n % 100 > 10 && n % 100 < 14 ? 0 : n % 10;
  return `${n}${last === 1 ? 'st' : last === 2 ? 'nd' : last === 3 ? 'rd' : 'th'}`;
}

/* A copy string with its {n} drawn as a figure in display type. */
function playoffSentence(key, figure, className) {
  const line = el('p', className);
  const [before, after = ''] = t(key, { n: '\u0000' }).split('\u0000');
  line.append(before, el('b', `${className}-n`, figure), after);
  return line;
}

/* Classify `tie.matches` into OBOS bracket rounds (indexed 0..2) and the
   two-legged Eliteserien v OBOS tie legs (sorted chronologically). */
function playoffFixtures(tie) {
  const fixtures = tie.matches || [];
  const pairing = (fixture) => `${fixture.home}|${fixture.away}`;
  const sidesKey = (a, b) => [a, b].sort().join('|');
  const sideCounts = new Map();
  for (const fixture of fixtures) {
    const k = sidesKey(fixture.home, fixture.away);
    sideCounts.set(k, (sideCounts.get(k) || 0) + 1);
  }
  const tiePairKeys = new Set((tie.pairs || []).map((pair) => sidesKey(pair.top, pair.bottom)));
  const bracketPairings = new Set((tie.bracket || []).flat().map(pairing));
  const isLeg = (fixture) => {
    const k = sidesKey(fixture.home, fixture.away);
    return sideCounts.get(k) === 2 || (tiePairKeys.has(k) && !bracketPairings.has(pairing(fixture)));
  };
  const byTime = (a, b) => (a.date || '').localeCompare(b.date || '') || (a.time || '').localeCompare(b.time || '');
  const legs = fixtures.filter(isLeg).sort(byTime);
  const nonLegs = fixtures.filter((fixture) => !isLeg(fixture)).sort(byTime);
  const bracketByRound = (tie.bracket && tie.bracket.length)
    ? tie.bracket.map((roundPairs) =>
      nonLegs.find((fixture) => roundPairs.some((pair) => pairing(pair) === pairing(fixture))) || null
    )
    : nonLegs.slice(0, 3);
  return { bracketByRound, legs };
}

/* The next unplayed play-off match, with its round context, Leg 1 state (if
   this is Leg 2), division colours, and advancement probability. */
function playoffNextMatch(tie, season) {
  if (tie.settled || !(tie.matches || []).length) return null;
  const ladder = season >= PLAYOFF_LADDER_FROM;
  const { bracketByRound, legs } = playoffFixtures(tie);
  const candidates = [];
  const roundTitles = ladder
    ? ['playoff.round.1', 'playoff.round.2', 'playoff.round.3']
    : ['playoff.semi', 'playoff.semi', 'playoff.round.final'];

  bracketByRound.forEach((fixture, index) => {
    if (!fixture || fixture.home_goals != null) return;
    const matchPair = (tie.bracket?.[index] || []).find((p) => p.home === fixture.home && p.away === fixture.away);
    candidates.push({
      kind: 'bracket',
      roundIndex: index,
      roundTitle: roundTitles[index] || 'playoff.round.1',
      fixture,
      firstLeg: null,
      advanceHome: matchPair ? matchPair.home_win : null,
      homeSide: 'obos',
      awaySide: 'obos',
    });
  });

  legs.forEach((fixture, index) => {
    if (fixture.home_goals != null) return;
    const sidesKey = [fixture.home, fixture.away].sort().join('|');
    const tiePair = (tie.pairs || []).find((p) => [p.top, p.bottom].sort().join('|') === sidesKey);
    const homeIsEs = tiePair ? fixture.home === tiePair.top : index === 1;
    const advanceHome = tiePair ? (homeIsEs ? tiePair.stay : 1 - tiePair.stay) : null;
    const firstLeg = index === 1 && legs[0]?.home_goals != null ? legs[0] : null;
    candidates.push({
      kind: index === 0 ? 'leg1' : 'leg2',
      roundIndex: ladder ? 3 : 2,
      roundTitle: index === 0 ? 'playoff.leg1Title' : 'playoff.leg2Title',
      fixture,
      firstLeg,
      advanceHome,
      homeSide: homeIsEs ? 'es' : 'obos',
      awaySide: homeIsEs ? 'obos' : 'es',
    });
  });

  if (!candidates.length) return null;
  candidates.sort((a, b) =>
    (a.fixture.date || '').localeCompare(b.fixture.date || '')
    || (a.fixture.time || '').localeCompare(b.fixture.time || '')
    || a.roundIndex - b.roundIndex
  );
  return candidates[0];
}

/* Aggregate state heading into Leg 2, from the Leg 2 host's perspective. */
function playoffLeg2State(fixture, firstLeg) {
  if (!fixture || !firstLeg || firstLeg.home_goals == null || firstLeg.away_goals == null) return null;
  const homeAgg = firstLeg.home === fixture.home ? firstLeg.home_goals : firstLeg.away_goals;
  const awayAgg = firstLeg.home === fixture.away ? firstLeg.home_goals : firstLeg.away_goals;
  const diff = homeAgg - awayAgg;
  if (diff === 0) return { homeAgg, awayAgg, diff: 0, status: 'level', leader: null, trailer: null, margin: 0 };
  return diff > 0
    ? { homeAgg, awayAgg, diff, status: 'home_leads', leader: fixture.home, trailer: fixture.away, margin: diff }
    : { homeAgg, awayAgg, diff, status: 'away_leads', leader: fixture.away, trailer: fixture.home, margin: -diff };
}

/* 90-minute match odds, expected goals & top 3 scorelines for a play-off
   fixture, using the browser's port of the pricing model (`priceCompare`). */
function playoffMatchOdds(report, homeId, awayId) {
  if (typeof priceCompare !== 'function' || typeof ratingById !== 'function') return null;
  if (!report?.model?.attack_defence) return null;
  const homeRating = ratingById(homeId);
  const awayRating = ratingById(awayId);
  if (!homeRating || !awayRating) return null;
  const priced = priceCompare(report.model, String(homeId), String(awayId), homeRating, awayRating, 'home');
  const scores = [];
  if (priced.grid) {
    priced.grid.forEach((row, i) => row.forEach((p, j) => scores.push({ home: i, away: j, p })));
    scores.sort((a, b) => b.p - a.p);
  }
  return {
    home_win: priced.odds.home_win,
    draw: priced.odds.draw,
    away_win: priced.odds.away_win,
    expected: priced.expected,
    topScores: scores.slice(0, 3),
  };
}

/* Each club's overall chance of winning the play-off and taking the final
   Eliteserien spot (sums to 1 across all clubs in `tie.pairs`). */
function playoffSpotOdds(tie, minShare = 0.01) {
  const map = new Map();
  const add = (id, side, share) => {
    const cur = map.get(id) || { id, name: tie.teams[id] || id, side, chance: 0 };
    cur.chance += share;
    map.set(id, cur);
  };
  for (const pair of tie.pairs || []) {
    add(pair.top, 'es', pair.p * pair.stay);
    add(pair.bottom, 'obos', pair.p * (1 - pair.stay));
  }
  return [...map.values()]
    .filter((entry) => entry.chance >= minShare)
    .sort((a, b) => b.chance - a.chance || a.name.localeCompare(b.name));
}

/* Spotlight for the next play-off match: matchup, kickoff, Leg 1 aggregate
   context, 90-minute H/D/A likelihood, and advancement/tie odds. */
function playoffNextMatchCard(report, tie, next) {
  const { fixture, firstLeg, advanceHome, homeSide, awaySide, kind, roundTitle } = next;
  const homeName = tie.teams[fixture.home] || fixture.home;
  const awayName = tie.teams[fixture.away] || fixture.away;
  const card = el('section', 'playoff__next');

  // Header: eyebrow badge + round + kickoff date/time.
  const head = el('div', 'playoff__next-head');
  const meta = el('div', 'playoff__next-meta');
  meta.append(el('span', 'playoff__next-badge', t('playoff.next.badge')), el('span', 'playoff__next-round', t(roundTitle)));
  const when = [fixture.date ? formatDate(fixture.date) : '', fixture.time || ''].filter(Boolean).join(' · ');
  head.append(meta, when ? el('span', 'playoff__next-when', when) : '');
  card.appendChild(head);

  // Leg 1 aggregate banner when heading into Leg 2.
  const agg = firstLeg ? playoffLeg2State(fixture, firstLeg) : null;
  if (agg) {
    const leg1Home = tie.teams[firstLeg.home] || firstLeg.home;
    const leg1Away = tie.teams[firstLeg.away] || firstLeg.away;
    const strip = el('div', 'playoff__next-agg');
    const score = el('span', 'playoff__next-agg-score', t('playoff.next.firstLeg', {
      home: leg1Home, away: leg1Away, hg: firstLeg.home_goals, ag: firstLeg.away_goals,
    }));
    const statusText = agg.status === 'level'
      ? t('playoff.next.aggLevel')
      : t('playoff.next.aggLeads', {
        leader: tie.teams[agg.leader] || agg.leader,
        a: Math.max(agg.homeAgg, agg.awayAgg),
        b: Math.min(agg.homeAgg, agg.awayAgg),
      });
    strip.append(score, el('span', 'playoff__next-agg-status', statusText));
    card.appendChild(strip);
  }

  // Matchup row: home club vs away club, with subtle Home / Away tags.
  const matchup = el('div', 'playoff__next-matchup');
  const homeWrap = el('div', `playoff__next-side playoff__next-side--${homeSide}`);
  homeWrap.append(
    el('span', 'playoff__next-venue', t('playoff.next.homeTag')),
    playoffClub(fixture.home, homeName, 'playoff__club playoff__club--hero'),
  );
  const awayWrap = el('div', `playoff__next-side playoff__next-side--${awaySide} playoff__next-side--away`);
  awayWrap.append(
    el('span', 'playoff__next-venue', t('playoff.next.awayTag')),
    playoffClub(fixture.away, awayName, 'playoff__club playoff__club--hero'),
  );
  matchup.append(homeWrap, el('span', 'playoff__next-v', '–'), awayWrap);
  card.appendChild(matchup);

  // Clear verdict naming who is favourite for the Eliteserien spot when in the tie.
  if (kind !== 'bracket' && advanceHome != null) {
    const homeFav = advanceHome >= 0.5;
    const favName = homeFav ? homeName : awayName;
    const favSide = homeFav ? homeSide : awaySide;
    const favP = homeFav ? advanceHome : 1 - advanceHome;
    card.appendChild(el('p', `playoff__next-verdict playoff__next-verdict--${favSide}`, t('playoff.next.verdict', { club: favName, p: pct(favP, 0) })));
  }

  // 90-minute match result likelihood (H / D / A).
  const odds = playoffMatchOdds(report, fixture.home, fixture.away);
  if (odds) {
    const block = el('div', 'playoff__next-block');
    const blockHead = el('div', 'playoff__next-label-row');
    blockHead.appendChild(el('span', 'playoff__next-label', t('playoff.next.odds90')));
    if (odds.expected) {
      blockHead.appendChild(el('span', 'playoff__next-xg', t('playoff.next.xg', {
        home: odds.expected[0].toFixed(2),
        away: odds.expected[1].toFixed(2),
      })));
    }
    block.appendChild(blockHead);

    const bar = el('div', 'playoff__odds-bar');
    bar.setAttribute('role', 'img');
    bar.setAttribute('aria-label', `${homeName} ${pct(odds.home_win, 0)}, ${t('playoff.next.draw')} ${pct(odds.draw, 0)}, ${awayName} ${pct(odds.away_win, 0)}`);
    const segH = el('span', `playoff__odds-seg playoff__odds-seg--${homeSide}`);
    segH.style.width = `${(odds.home_win * 100).toFixed(2)}%`;
    const segD = el('span', 'playoff__odds-seg playoff__odds-seg--draw');
    segD.style.width = `${(odds.draw * 100).toFixed(2)}%`;
    const segA = el('span', `playoff__odds-seg playoff__odds-seg--${awaySide}${homeSide === awaySide ? ' playoff__odds-seg--alt' : ''}`);
    segA.style.width = `${(odds.away_win * 100).toFixed(2)}%`;
    bar.append(segH, segD, segA);
    block.appendChild(bar);

    const nums = el('div', 'playoff__odds-nums');
    const item = (cls, label, val) => {
      const box = el('div', `playoff__odds-item ${cls}`);
      box.append(el('span', 'playoff__odds-key', label), el('b', 'playoff__odds-val', val));
      return box;
    };
    nums.append(
      item(`playoff__odds-item--${homeSide}`, `${t('playoff.next.home')} · ${homeName}`, pct(odds.home_win, 0)),
      item('playoff__odds-item--draw', t('playoff.next.draw'), pct(odds.draw, 0)),
      item(`playoff__odds-item--${awaySide} playoff__odds-item--right`, `${awayName} · ${t('playoff.next.away')}`, pct(odds.away_win, 0)),
    );
    block.appendChild(nums);

    if (odds.topScores?.length) {
      const scoresRow = el('div', 'playoff__scores');
      scoresRow.appendChild(el('span', 'playoff__scores-label', t('playoff.next.topScores')));
      const pills = el('div', 'playoff__scores-list');
      for (const s of odds.topScores) {
        const pill = el('span', 'playoff__score-pill');
        pill.append(el('b', '', `${s.home}–${s.away}`), el('span', '', pct(s.p, 0)));
        pills.appendChild(pill);
      }
      scoresRow.appendChild(pills);
      block.appendChild(scoresRow);
    }
    card.appendChild(block);
  }

  // Advancement / Eliteserien spot split bar.
  if (advanceHome != null) {
    const adv = el('div', 'playoff__next-block playoff__next-block--advance');
    adv.appendChild(el('span', 'playoff__next-label', t(kind === 'bracket' ? 'playoff.next.advance' : 'playoff.next.spot')));
    const row = el('div', 'playoff__next-adv-row');
    const advSide = (side, name, share, right) => {
      const box = el('span', `playoff__next-adv-side playoff__next-adv-side--${side}${right ? ' playoff__next-adv-side--right' : ''}`);
      const label = el('span', 'playoff__next-adv-name', name);
      const val = el('b', 'playoff__next-adv-val', pct(share, 0));
      if (right) box.append(val, label);
      else box.append(label, val);
      return box;
    };
    row.append(advSide(homeSide, homeName, advanceHome, false), advSide(awaySide, awayName, 1 - advanceHome, true));
    const split = el('div', 'playoff__split playoff__split--tall');
    split.setAttribute('role', 'img');
    split.setAttribute('aria-label', `${homeName} ${pct(advanceHome, 0)}, ${awayName} ${pct(1 - advanceHome, 0)}`);
    const left = el('span', `playoff__split-${homeSide}`);
    left.style.width = `${(advanceHome * 100).toFixed(2)}%`;
    const right = el('span', `playoff__split-${awaySide}${homeSide === awaySide ? ' playoff__split--alt' : ''}`);
    split.append(left, right);
    adv.append(row, split);
    card.appendChild(adv);
  }

  // Concise rule / scenario note.
  let noteText = '';
  if (agg) {
    if (agg.status === 'level') {
      noteText = t('playoff.next.ruleLevel');
    } else {
      const leader = tie.teams[agg.leader] || agg.leader;
      const trailer = tie.teams[agg.trailer] || agg.trailer;
      noteText = agg.margin === 1
        ? t('playoff.next.ruleLead1', { leader, trailer })
        : t('playoff.next.ruleLeadMany', { leader, trailer, margin: agg.margin, tol: agg.margin - 1 });
    }
  } else if (kind === 'bracket') {
    noteText = t('playoff.next.etNote');
  } else if (kind === 'leg1') {
    noteText = t('playoff.next.leg1Note', { away: awayName });
  }
  if (noteText) card.appendChild(el('p', 'playoff__next-note', noteText));

  return card;
}

/* Locked-tie hero when both clubs are decided but fixture dates aren't listed yet. */
function playoffLockedHero(tie, grid) {
  const [pair] = tie.pairs;
  const top = tie.teams[pair.top] || pair.top;
  const bottom = tie.teams[pair.bottom] || pair.bottom;
  const card = el('section', 'playoff__next');
  const head = el('div', 'playoff__next-head');
  head.append(el('span', 'playoff__next-badge', t('playoff.locked.title')), el('span', 'playoff__next-when', t('playoff.locked.sub')));
  card.appendChild(head);
  const matchup = el('div', 'playoff__next-matchup');
  const homeWrap = el('div', 'playoff__next-side playoff__next-side--es');
  homeWrap.appendChild(playoffClub(pair.top, top, 'playoff__club playoff__club--hero'));
  const awayWrap = el('div', 'playoff__next-side playoff__next-side--obos playoff__next-side--away');
  awayWrap.appendChild(playoffClub(pair.bottom, bottom, 'playoff__club playoff__club--hero'));
  matchup.append(homeWrap, el('span', 'playoff__next-v', t('playoff.v')), awayWrap);
  card.appendChild(matchup);

  const esFav = grid.stay >= 0.5;
  card.appendChild(el(
    'p',
    `playoff__next-verdict playoff__next-verdict--${esFav ? 'es' : 'obos'}`,
    t('playoff.next.verdict', { club: esFav ? top : bottom, p: pct(esFav ? grid.stay : 1 - grid.stay, 0) }),
  ));

  const adv = el('div', 'playoff__next-block playoff__next-block--advance');
  adv.appendChild(el('span', 'playoff__next-label', t('playoff.next.spot')));
  const row = el('div', 'playoff__next-adv-row');
  const leftSide = el('span', 'playoff__next-adv-side playoff__next-adv-side--es');
  leftSide.append(el('span', 'playoff__next-adv-name', top), el('b', 'playoff__next-adv-val', pct(grid.stay, 0)));
  const rightSide = el('span', 'playoff__next-adv-side playoff__next-adv-side--obos playoff__next-adv-side--right');
  rightSide.append(el('b', 'playoff__next-adv-val', pct(1 - grid.stay, 0)), el('span', 'playoff__next-adv-name', bottom));
  row.append(leftSide, rightSide);
  const split = el('div', 'playoff__split playoff__split--tall');
  const left = el('span', 'playoff__split-es');
  left.style.width = `${(grid.stay * 100).toFixed(2)}%`;
  split.append(left, el('span', 'playoff__split-obos'));
  adv.append(row, split);
  card.appendChild(adv);
  return card;
}

/* The answer first: a hundred seasons as a hundred squares, in the colours of the
   two divisions, the division the page is read from first. */
function playoffHeadline(report, grid) {
  const obos = report.league.slug === 'obosligaen';
  const stay = Math.round(grid.stay * 100);
  const own = obos ? 100 - stay : stay;
  const box = el('section', 'playoff__headline');
  box.appendChild(playoffSentence(obos ? 'playoff.headline.obos' : 'playoff.headline.es', num(own), 'playoff__answer'));
  const waffle = el('div', 'playoff__waffle');
  waffle.setAttribute('role', 'img');
  waffle.setAttribute('aria-label', t('playoff.waffle.aria', { es: num(stay), obos: num(100 - stay) }));
  const first = obos ? 'obos' : 'es';
  const second = obos ? 'es' : 'obos';
  for (let i = 0; i < 100; i += 1) waffle.appendChild(el('span', `playoff__season playoff__season--${i < own ? first : second}`));
  const key = el('div', 'playoff__key');
  for (const side of [first, second]) {
    const item = el('span', `playoff__key-item playoff__key-item--${side}`);
    item.append(el('i', ''), `${t(`playoff.side.${side}`)}: ${num(side === 'es' ? stay : 100 - stay)}`);
    key.appendChild(item);
  }
  box.append(waffle, key);
  return box;
}

/* Determine who won a played single-leg bracket match (handles ET/penalties via
   `fixture.eliminated` or `tie.bracket[index]` when goals are level). */
function playoffBracketWinner(fixture, roundPairs) {
  if (!fixture || fixture.home_goals == null) return null;
  if (fixture.eliminated === fixture.home) return fixture.away;
  if (fixture.eliminated === fixture.away) return fixture.home;
  if (fixture.home_goals > fixture.away_goals) return fixture.home;
  if (fixture.away_goals > fixture.home_goals) return fixture.away;
  const pair = (roundPairs || []).find((p) => p.home === fixture.home && p.away === fixture.away);
  if (pair?.home_win === 1) return fixture.home;
  if (pair?.home_win === 0) return fixture.away;
  return null;
}

/* The knockout table: OBOS-ligaen's places 3-6 as the season's format has them
   (from 2019 a ladder, drawn rising round by round; before that two semi-finals
   and a final), then the two-legged tie with Eliteserien's 14th. A seed slot names
   the clubs likely to finish there, the 14th's slot those likely to finish 14th;
   each slot is edged in its division's colour. */
function playoffBracket(report, grid, tie, fx, next, finished = false) {
  const season = report.league.season;
  const ladder = season >= PLAYOFF_LADDER_FROM;
  const calendar = PLAYOFF_CALENDAR[season];
  const obosTable = state.reports?.obosligaen?.table || [];
  const seed = (place) => ({ seed: place });
  // A winner's slot names the match it comes from (its index in `tie.bracket`).
  const winner = (label, from) => ({ winner: label, from });
  const rounds = ladder
    ? [
      { title: 'playoff.round.1', matches: [[seed(5), seed(6)]] },
      { title: 'playoff.round.2', matches: [[seed(4), winner('playoff.winnerOf1', 0)]] },
      { title: 'playoff.round.3', matches: [[seed(3), winner('playoff.winnerOf2', 1)]] },
    ]
    : [
      { title: 'playoff.semi', matches: [[seed(3), seed(6)], [seed(4), seed(5)]] },
      { title: 'playoff.round.final', matches: [[winner('playoff.winnerOfSemi', 0), winner('playoff.winnerOfSemi', 1)]] },
    ];
  rounds.push({ title: 'playoff.tie', legs: true, matches: [[winner('playoff.bracketWinner', 2), { fourteenth: true }]] });

  const slotLabel = (side) => (side.winner ? t(side.winner)
    : side.fourteenth ? t('playoff.eliteserien14th') : t('playoff.obosPlace', { place: playoffPlace(side.seed) }));

  const slot = (side, winChance = null) => {
    const clubs = side.winner
      ? (tie.bracket?.[side.from] ? playoffWinners(tie.bracket[side.from]) : side.from === 2 ? grid.cols.map((col) => ({ id: col.id, chance: col.total })) : [])
        .map((club) => ({ ...club, name: tie.teams[club.id] || club.id }))
      : side.fourteenth
        ? grid.rows.map((row) => ({ id: row.id, name: row.name, chance: row.total }))
        : obosTable.map((row) => ({ id: row.team_id, name: row.team, chance: row.position_probabilities[side.seed - 1] || 0 }));
    if (side.winner && !clubs.length) return el('div', 'playoff__slot playoff__slot--winner', t(side.winner));
    const box = el('div', `playoff__slot playoff__slot--${side.fourteenth ? 'es' : 'obos'}`);
    box.appendChild(el('span', 'playoff__slot-label', slotLabel(side)));
    const likely = clubs.filter((club) => club.chance >= 0.05).sort((a, b) => b.chance - a.chance).slice(0, 3);
    for (const club of likely) {
      const line = el('div', 'playoff__slot-club');
      const settledClub = club.chance >= 0.995;
      const rightText = settledClub ? (winChance != null ? pct(winChance, 0) : '') : pct(club.chance, 0);
      line.append(
        playoffClub(club.id, club.name, 'playoff__club'),
        el('span', `playoff__slot-chance${settledClub && winChance != null ? ' playoff__slot-chance--win' : ''}`, rightText),
      );
      box.appendChild(line);
    }
    return box;
  };

  /* A played single-leg bracket match: two compact score rows, winner highlighted,
     eliminated club dimmed — no redundant text line repeating the names below. */
  const playedSlot = (side, teamId, goals, won) => {
    const name = tie.teams[teamId] || teamId;
    const cls = `playoff__slot playoff__slot--${side.fourteenth ? 'es' : 'obos'} playoff__slot--${won ? 'won' : 'lost'}`;
    const box = el('div', cls);
    box.appendChild(el('span', 'playoff__slot-label', slotLabel(side)));
    const line = el('div', 'playoff__slot-club');
    line.append(playoffClub(teamId, name, 'playoff__club'), el('b', 'playoff__slot-score', String(goals)));
    box.appendChild(line);
    return box;
  };

  const { bracketByRound, legs } = fx || playoffFixtures(tie);
  const tieLocked = grid.rows.length === 1 && grid.cols.length === 1;

  let played = 0; // the bracket's matches in order, as `tie.bracket` lists them
  const wrap = el('section', 'playoff__section');
  wrap.appendChild(el('h3', 'playoff__heading', t(finished ? 'playoff.settled.path' : 'playoff.how.title')));
  if (!finished) wrap.appendChild(el('p', 'playoff__intro', t(ladder ? 'playoff.bracket.note' : 'playoff.bracket.noteOld')));
  const scroller = el('div', 'playoff__scroll');
  const columns = el('ol', `playoff__rounds${ladder ? ' playoff__rounds--ladder' : ''}`);
  rounds.forEach((round, index) => {
    const isNextRound = next && (round.legs ? (next.kind === 'leg1' || next.kind === 'leg2') : (next.kind === 'bracket' && next.roundIndex === played));
    const column = el('li', `playoff__round${round.legs ? ' playoff__round--tie' : ''}${isNextRound ? ' playoff__round--next' : ''}`);
    column.style.setProperty('--step', String(rounds.length - 1 - index));
    const titleRow = el('div', 'playoff__round-head');
    titleRow.appendChild(el('span', 'playoff__round-title', t(round.title)));
    if (isNextRound) titleRow.appendChild(el('span', 'playoff__round-pill', t('playoff.next.short')));
    column.appendChild(titleRow);
    if (calendar && !(round.legs && legs.length)) {
      const dates = round.legs
        ? [t('playoff.leg1', { date: formatDate(calendar.legs[0]) }), t('playoff.leg2', { date: formatDate(calendar.legs[1]) })]
        : calendar.rounds[index] ? [formatDate(calendar.rounds[index])] : [];
      for (const date of dates) column.appendChild(el('span', 'playoff__round-date', date));
    }
    for (const [a, b] of round.matches) {
      if (!round.legs) {
        const roundIdx = played;
        played += 1;
        const fixture = bracketByRound[roundIdx];
        const roundPairs = tie.bracket?.[roundIdx] || [];
        const done = fixture && fixture.home_goals != null;
        const isNextMatch = next && next.kind === 'bracket' && next.roundIndex === roundIdx;
        const match = el('div', `playoff__match${done ? ' playoff__match--played' : ''}${isNextMatch ? ' playoff__match--next' : ''}`);
        if (done) {
          const winnerId = playoffBracketWinner(fixture, roundPairs);
          match.append(
            playedSlot(a, fixture.home, fixture.home_goals, winnerId === fixture.home),
            playedSlot(b, fixture.away, fixture.away_goals, winnerId === fixture.away),
          );
        } else {
          // If both sides are settled (one pairing with p >= 0.995), show their advancement odds.
          const settledPair = roundPairs.length === 1 && roundPairs[0].p >= 0.995 ? roundPairs[0] : null;
          match.append(
            slot(a, settledPair ? settledPair.home_win : null),
            slot(b, settledPair ? 1 - settledPair.home_win : null),
          );
          if (fixture) match.appendChild(playoffFixture(tie, fixture, calendar?.rounds[index], isNextMatch));
          const pairings = roundPairs.map((pair) => ({
            ...pair,
            tip: t('playoff.pairingTip', { home: tie.teams[pair.home], away: tie.teams[pair.away], p: pct(pair.p, 1), win: pct(pair.home_win, 0) }),
          }));
          const list = playoffPairings(tie, pairings);
          if (list) match.appendChild(list);
        }
        column.appendChild(match);
      } else {
        const isNextTie = next && (next.kind === 'leg1' || next.kind === 'leg2');
        const match = el('div', `playoff__match${isNextTie ? ' playoff__match--next' : ''}${finished ? ' playoff__match--played' : ''}`);
        const [pair] = tie.pairs || [];
        const agg = finished && pair ? playoffAggregate(pair, legs) : null;
        if (finished && pair && agg) {
          const stayed = pair.stay >= 0.5;
          match.append(
            playedSlot(a, pair.bottom, agg.bottomGoals, !stayed),
            playedSlot(b, pair.top, agg.topGoals, stayed),
          );
        } else {
          match.append(
            slot(a, tieLocked ? 1 - grid.stay : null),
            slot(b, tieLocked ? grid.stay : null),
          );
        }
        legs.forEach((leg, i) => {
          const isNextLeg = next && ((i === 0 && next.kind === 'leg1') || (i === 1 && next.kind === 'leg2'));
          match.appendChild(playoffFixture(tie, leg, null, isNextLeg, i + 1));
        });
        column.appendChild(match);
      }
    }
    columns.appendChild(column);
  });
  scroller.appendChild(columns);
  wrap.appendChild(scroller);
  // On narrow viewports, scroll the bracket straight to the active round (or the
  // final tie once locked) so the user doesn't start on already-played Round 1.
  const focusRound = columns.querySelector('.playoff__round--next') || (tieLocked ? columns.lastElementChild : null);
  if (focusRound && typeof requestAnimationFrame === 'function') {
    requestAnimationFrame(() => {
      const left = focusRound.offsetLeft - Math.max(0, (scroller.clientWidth - focusRound.offsetWidth) / 2);
      if (left > 0) scroller.scrollLeft = left;
    });
  }
  return wrap;
}

/* One play-off match as listed: the score once played, else its kickoff
   (the date only where it is not the one the round's heading already gives). */
function playoffFixture(tie, fixture, roundDate, isNext = false, legNum = null) {
  const home = tie.teams[fixture.home] || fixture.home;
  const away = tie.teams[fixture.away] || fixture.away;
  const done = fixture.home_goals != null;
  const when = [fixture.date !== roundDate ? formatDate(fixture.date) : '', fixture.time || ''].filter(Boolean).join(' ');
  const prefix = legNum ? `${t(legNum === 1 ? 'playoff.leg1Title' : 'playoff.leg2Title')}: ` : '';
  const text = done
    ? `${prefix}${home} ${fixture.home_goals}–${fixture.away_goals} ${away}`
    : `${prefix}${t('playoff.fixture.kickoff', { when })}`;
  return el('p', `playoff__fixture${done ? ' playoff__fixture--played' : ''}${isNext ? ' playoff__fixture--next' : ''}`, text);
}

/* Who wins one of the bracket's matches (its pairings from `tie.bracket`): each
   club's share of the runs, likeliest first. */
function playoffWinners(match) {
  const won = new Map();
  const add = (id, share) => won.set(id, (won.get(id) || 0) + share);
  for (const pair of match) {
    add(pair.home, pair.p * pair.home_win);
    add(pair.away, pair.p * (1 - pair.home_win));
  }
  return [...won].map(([id, chance]) => ({ id, chance })).sort((a, b) => b.chance - a.chance);
}

/* A match's likeliest pairings, home side first: the three commonest of at least
   1 % of the runs, each with how often it comes up. Null where either side is
   settled (the slots above already say it all) or nothing clears the bar. */
function playoffLikely(pairings) {
  const common = [...pairings].filter((pair) => pair.p >= 0.01).sort((a, b) => b.p - a.p);
  // With one side settled (the ladder's seed at home), the pairings only repeat
  // the other slot's clubs, so there is nothing to add.
  const oneSide = (side) => common.every((pair) => pair[side] === common[0][side]);
  return !common.length || oneSide('home') || oneSide('away') ? [] : common.slice(0, 3);
}

function playoffPairings(tie, pairings) {
  const likely = playoffLikely(pairings);
  if (!likely.length) return null;
  const box = el('div', 'playoff__pairings');
  box.appendChild(el('span', 'playoff__slot-label', t('playoff.likely')));
  for (const pair of likely) {
    const line = el('div', 'playoff__pairing');
    const names = el('span', 'playoff__pairing-names');
    for (const [index, id] of [pair.home, pair.away].entries()) {
      if (index) names.appendChild(el('span', 'playoff__pairing-v', '–'));
      const crest = teamLogo(id, tie.teams[id], true);
      if (crest) names.appendChild(crest);
      names.appendChild(el('span', '', tie.teams[id] || id));
    }
    line.append(names, el('b', 'playoff__slot-chance', pct(pair.p, 0)));
    line.tabIndex = 0;
    line.setAttribute('aria-label', pair.tip);
    attachTip(line, pair.tip);
    box.appendChild(line);
  }
  return box;
}

/* One side of the tie: the clubs that can be there, each with how often (a bar
   and "N of 100 seasons") and what follows; the five likeliest, the rest as one line. */
function playoffSide(side, title, entries) {
  const box = el('div', `playoff__side playoff__side--${side}`);
  box.appendChild(el('h4', 'playoff__side-title', title));
  const largest = Math.max(...entries.map((entry) => entry.total));
  const line = (club, total, tail) => {
    const row = el('div', 'playoff__line');
    const bar = el('div', 'playoff__bar');
    const fill = el('span', 'playoff__bar-fill');
    fill.style.width = `${(total / largest * 100).toFixed(1)}%`;
    bar.appendChild(fill);
    row.append(club, el('span', 'playoff__of100', t('playoff.of100', { n: playoffOf100(total) })), bar);
    if (tail) row.appendChild(el('span', 'playoff__tail', tail));
    box.appendChild(row);
  };
  for (const entry of entries.slice(0, 5)) line(playoffClub(entry.id, entry.name, 'playoff__club'), entry.total, entry.tail);
  const rest = entries.slice(5).reduce((sum, entry) => sum + entry.total, 0);
  if (rest >= 0.005) line(el('span', 'playoff__club playoff__club--rest', t('playoff.others')), rest, null);
  return box;
}

/* One likely tie, as a scoreboard: how often it comes up, each club with its
   chance of winning it, and the split between them in the divisions' colours. */
function playoffCard(tie, pair) {
  const top = tie.teams[pair.top];
  const bottom = tie.teams[pair.bottom];
  const card = el('div', 'playoff__card');
  card.appendChild(el('p', 'playoff__freq', t('playoff.card.freq', { n: playoffOf100(pair.p) })));
  for (const [id, name, chance, side] of [[pair.top, top, pair.stay, 'es'], [pair.bottom, bottom, 1 - pair.stay, 'obos']]) {
    const row = el('div', `playoff__card-club playoff__card-club--${side}`);
    row.append(playoffClub(id, name, 'playoff__club'), el('b', 'playoff__card-chance', pct(chance, 0)));
    card.appendChild(row);
  }
  const split = el('div', 'playoff__split');
  split.setAttribute('role', 'img');
  split.setAttribute('aria-label', t('playoff.tip', { top, bottom, p: pct(pair.p, 1), stay: pct(pair.stay, 0) }));
  const kept = el('span', 'playoff__split-es');
  kept.style.width = `${(pair.stay * 100).toFixed(2)}%`;
  split.append(kept, el('span', 'playoff__split-obos'));
  card.appendChild(split);
  return card;
}

/* Methodology disclosure, shared between the full matrix view and the locked-tie view. */
function playoffHow(report) {
  const how = el('details', 'playoff__how');
  how.append(el('summary', '', t('playoff.how')), el('p', 'playoff__intro', t('playoff.note', { n: num(report.model.simulations) })));
  return how;
}

function playoffWhoSection(grid) {
  const openEs = grid.rows.length > 1;
  const openObos = grid.cols.length > 1;
  if (!openEs && !openObos) return null;
  const who = el('section', 'playoff__section');
  who.appendChild(el('h3', 'playoff__heading', t('playoff.who')));
  const sides = el('div', `playoff__sides${openEs !== openObos ? ' playoff__sides--single' : ''}`);
  if (openEs) {
    sides.appendChild(playoffSide('es', t('playoff.who.es'), grid.rows.map((row) => ({ ...row, tail: t('playoff.rowTail', { p: pct(row.stay, 0) }) }))));
  }
  if (openObos) {
    sides.appendChild(playoffSide('obos', t('playoff.who.obos'), grid.cols.map((col) => ({ ...col, tail: t('playoff.colTail', { p: pct(1 - col.stay, 0) }) }))));
  }
  who.appendChild(sides);
  return who;
}

/* Club-by-club ranking of who is most likely to win the play-off and take the
   final Eliteserien spot, across both divisions. */
function playoffSpotSection(tie) {
  const entries = playoffSpotOdds(tie, 0.01);
  if (!entries.length) return null;
  const top = entries[0];
  const box = el('section', 'playoff__section playoff__spot');
  box.appendChild(el('h3', 'playoff__heading', t('playoff.spot.title')));
  box.appendChild(el('p', 'playoff__spot-lead', t('playoff.spot.lead', { club: top.name, p: pct(top.chance, 0) })));
  box.appendChild(el('p', 'playoff__intro', t('playoff.spot.intro')));
  const list = el('div', 'playoff__spot-list');
  const largest = top.chance;
  const shown = entries.slice(0, 6);
  for (const entry of shown) {
    const row = el('div', `playoff__spot-row playoff__spot-row--${entry.side}`);
    const bar = el('div', 'playoff__bar');
    const fill = el('span', 'playoff__bar-fill');
    fill.style.width = `${(entry.chance / largest * 100).toFixed(1)}%`;
    bar.appendChild(fill);
    row.append(
      playoffClub(entry.id, entry.name, 'playoff__club'),
      el('b', 'playoff__spot-pct', pct(entry.chance, 0)),
      bar,
    );
    list.appendChild(row);
  }
  const rest = Math.max(0, 1 - shown.reduce((sum, entry) => sum + entry.chance, 0));
  if (rest >= 0.01) {
    const row = el('div', 'playoff__spot-row playoff__spot-row--rest');
    const bar = el('div', 'playoff__bar');
    const fill = el('span', 'playoff__bar-fill');
    fill.style.width = `${Math.min(100, (rest / largest * 100)).toFixed(1)}%`;
    bar.appendChild(fill);
    row.append(el('span', 'playoff__club playoff__club--rest', t('playoff.others')), el('b', 'playoff__spot-pct', pct(rest, 0)), bar);
    list.appendChild(row);
  }
  box.appendChild(list);
  return box;
}

function playoffMatrix(report, tie) {
  const grid = playoffGrid(tie);
  const fx = playoffFixtures(tie);
  const next = playoffNextMatch(tie, report.league.season);
  const tieLocked = grid.rows.length === 1 && grid.cols.length === 1;
  const box = el('div', 'playoff__view');

  if (next) {
    // Live play-off mode: lead with the next match spotlight, then the bracket.
    box.appendChild(playoffNextMatchCard(report, tie, next));
    box.appendChild(playoffBracket(report, grid, tie, fx, next));
    if (tieLocked) {
      box.appendChild(playoffHow(report));
      return box;
    }
    const spot = playoffSpotSection(tie);
    if (spot) box.appendChild(spot);
    box.appendChild(playoffHeadline(report, grid));
    const ties = el('section', 'playoff__section');
    ties.append(el('h3', 'playoff__heading', t('playoff.ties')), el('p', 'playoff__intro', t('playoff.ties.note')));
    const cards = el('div', 'playoff__cards');
    for (const pair of playoffCards(tie)) cards.appendChild(playoffCard(tie, pair));
    ties.appendChild(cards);
    box.appendChild(ties);
    const who = playoffWhoSection(grid);
    if (who) box.appendChild(who);
    box.appendChild(playoffAll(grid, report));
    return box;
  }

  if (tieLocked) {
    // Both clubs decided, fixture dates not published yet.
    box.appendChild(playoffLockedHero(tie, grid));
    box.appendChild(playoffBracket(report, grid, tie, fx, null));
    box.appendChild(playoffHow(report));
    return box;
  }

  // Regular-season mode: division headline, most likely play-off winner, likeliest ties, bracket, contenders, full matrix.
  box.appendChild(el('p', 'playoff__lead', t('playoff.lead')));
  box.appendChild(playoffHeadline(report, grid));
  const spot = playoffSpotSection(tie);
  if (spot) box.appendChild(spot);

  const ties = el('section', 'playoff__section');
  ties.append(el('h3', 'playoff__heading', t('playoff.ties')), el('p', 'playoff__intro', t('playoff.ties.note')));
  const cards = el('div', 'playoff__cards');
  for (const pair of playoffCards(tie)) cards.appendChild(playoffCard(tie, pair));
  ties.appendChild(cards);
  box.appendChild(ties);

  box.appendChild(playoffBracket(report, grid, tie, fx, null));

  const who = playoffWhoSection(grid);
  if (who) box.appendChild(who);

  box.appendChild(playoffAll(grid, report));
  return box;
}

/* Every pairing in one grid, closed until asked for: each cell is the chance the
   Eliteserien club stays up in it, tinted in the favoured division's colour, and
   more strongly the more one-sided the tie. Under it, how the numbers are made. */
function playoffAll(grid, report) {
  const details = el('details', 'playoff__all');
  details.appendChild(el('summary', '', t('playoff.all')));
  details.appendChild(el('p', 'playoff__intro', t('playoff.allNote')));
  const scroller = el('div', 'playoff__scroll');
  const table = el('table', 'playoff__table');
  table.setAttribute('aria-label', t('playoff.aria'));
  const head = el('tr');
  head.appendChild(el('th', 'playoff__corner'));
  for (const col of grid.cols) {
    const th = el('th', 'playoff__col');
    th.appendChild(playoffClub(col.id, col.name, 'playoff__club playoff__club--col'));
    head.appendChild(th);
  }
  table.appendChild(head);
  for (const row of grid.rows) {
    const tr = el('tr');
    const name = el('th', 'playoff__row');
    name.appendChild(playoffClub(row.id, row.name, 'playoff__club'));
    tr.appendChild(name);
    for (const col of grid.cols) {
      const pair = grid.cells.get(`${row.id}|${col.id}`);
      if (!pair || pair.p < PLAYOFF_MIN_SHARE / 10) { tr.appendChild(el('td', 'playoff__none')); continue; }
      const cell = el('td', 'playoff__cell');
      // The favoured division's colour, stronger the more one-sided the tie.
      const lean = Math.abs(pair.stay - 0.5) * 2;
      cell.style.background = `color-mix(in oklab, var(${pair.stay >= 0.5 ? '--tier-1' : '--tier-2'}) ${(12 + 48 * lean).toFixed(0)}%, var(--panel))`;
      cell.textContent = pct(pair.stay, 0);
      const tip = t('playoff.tip', { top: row.name, bottom: col.name, p: pct(pair.p, 1), stay: pct(pair.stay, 0) });
      cell.tabIndex = 0;
      cell.setAttribute('aria-label', tip);
      attachTip(cell, tip);
      tr.appendChild(cell);
    }
    table.appendChild(tr);
  }
  scroller.appendChild(table);
  details.appendChild(scroller);
  details.appendChild(playoffHow(report));
  return details;
}

/* OBOS-ligaen's 14th against a second-tier side, over two legs: its own report only. */
function playoffSurvival(tie) {
  const box = el('section', 'playoff__section playoff__survival');
  box.append(el('h3', 'playoff__heading', t('playoff.survival.title')), el('p', 'playoff__intro', t('playoff.survival.text')));
  for (const entry of tie.survival) {
    const name = tie.teams[entry.team_id] || entry.team_id;
    const row = el('div', 'playoff__survival-row');
    const split = el('div', 'playoff__split playoff__split--below');
    split.setAttribute('role', 'img');
    split.setAttribute('aria-label', `${t('playoff.survival.stays')}: ${pct(entry.stay, 0)}`);
    const kept = el('span', 'playoff__split-obos');
    kept.style.width = `${(entry.stay * 100).toFixed(2)}%`;
    split.append(kept, el('span', 'playoff__split-rest'));
    row.append(
      playoffClub(entry.team_id, name, 'playoff__club'),
      el('span', 'playoff__survival-p', t('playoff.survival.row', { p: pct(entry.p, 0) })),
      split,
      el('b', 'playoff__survival-stay', `${pct(entry.stay, 0)} ${t('playoff.survival.stays')}`),
    );
    box.appendChild(row);
  }
  return box;
}

if (typeof module !== 'undefined') {
  module.exports = {
    PLAYOFF_MIN_SHARE, playoffGrid, playoffOf100, playoffCards, playoffWinners, playoffLikely,
    playoffFixtures, playoffNextMatch, playoffLeg2State, playoffMatchOdds, playoffBracketWinner,
    playoffSpotOdds, playoffIsFinished, playoffAggregate,
  };
}
