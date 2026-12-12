/* ---------- fixtures ---------------------------------------------- */

/* One half of a matchup: name button and crest, both opening the club's focus
   view. The crest sits toward the centre of the card, so away flips the order.
   In a match card (toTeam false) the name is plain text and the crest inert: a
   tap anywhere on the card opens the match, and the match view links the clubs. */
function sideBlock(name, id, away, nameClass = 'played-card__team-name', { toTeam = true } = {}) {
  const team = el('span', 'played-card__team');
  const nameBtn = el(toTeam ? 'button' : 'span', nameClass, name);
  if (toTeam) {
    nameBtn.type = 'button';
    nameBtn.setAttribute('aria-label', name);
    nameBtn.addEventListener('click', () => openTeamView(id, name));
  }
  const code = typeof clubCode === 'function' ? el('span', 'played-card__code', clubCode(name)) : null;
  if (code) code.setAttribute('aria-hidden', 'true');
  const crest = teamLogo(id, name);
  if (crest && !toTeam) {
    crest.alt = '';
    crest.setAttribute('aria-hidden', 'true');
  } else if (crest) {
    crest.addEventListener('click', () => openTeamView(id, name));
    crest.style.cursor = 'pointer';
    // The name button beside it is the control; the crest is a mouse extra.
    crest.alt = '';
    crest.setAttribute('aria-hidden', 'true');
  }
  const nodes = away ? [crest, nameBtn, code] : [nameBtn, crest, code];
  for (const node of nodes) if (node) team.appendChild(node);
  return team;
}

/* ---------- high stakes ------------------------------------------- */

/* The report's `high_stakes` array names, per contender, the one remaining
   fixture that swings its band chance most. All DOM-free, so the node suite
   can pin them: keep every body indented (pick() slices to the first
   column-zero `}`). */

/* One decimal, always: a 0.04 swing reads "4.0%", never rounded up into
   something bigger and never hidden as "—" the way pct() hides dust. */
function stakePct(value, lang, digits = 1) {
  if (!Number.isFinite(value)) return '—';
  const clamped = Math.max(0, Math.min(1, value));
  // A decimal point in both languages (AGENTS.md); at most 100.0, so no grouping.
  const figure = (clamped * 100).toLocaleString('en-GB', {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  });
  return lang === 'no' ? `${figure} %` : `${figure}%`;
}

/* This club's entries, driven by its table row's high_stakes_match_ids.
   Older reports without that key fall back to matching team_id; a report
   without high_stakes at all yields nothing rather than throwing. */
function teamStakes(report, teamId) {
  const rows = (report && report.table) || [];
  const row = rows.find((r) => String(r.team_id) === String(teamId));
  const ids = row && Array.isArray(row.high_stakes_match_ids)
    ? new Set(row.high_stakes_match_ids.map(String))
    : null;
  const all = (report && report.high_stakes) || [];
  if (ids) {
    // Match on the club too: two clubs can hold stakes on the same fixture
    // (once per club, or one club twice for two bands), and the ids alone
    // cannot tell their entries apart.
    return all.filter((entry) => ids.has(String(entry.match_id)) && String(entry.team_id) === String(teamId));
  }
  return all.filter((entry) => String(entry.team_id) === String(teamId));
}

/* The stake of the club's next match, or null. Unlike the decisive entries
   this is there all season (reports without next_stakes simply have none). */
function nextStake(report, teamId) {
  return ((report && report.next_stakes) || []).find((entry) => String(entry.team_id) === String(teamId)) || null;
}

/* Every stake riding on one fixture: one club, or two, or one club twice
   (two bands). Returns all of them so the card merges the reasons into a
   single badge instead of dropping one or stacking two. */
function stakesForFixture(entries, matchId) {
  return (entries || []).filter((entry) => String(entry.match_id) === String(matchId));
}

/* Both legs of the pairing, oldest first, from the fixture list. Empty when
   the legs are unknown, so the team view names the pairing only when it can
   show both halves of it. */
function stakeLegs(entry, fixtures) {
  const legs = (entry && entry.leg_match_ids) || [];
  if (!legs.length) return [];
  const wanted = new Set(legs.map(String));
  return (fixtures || [])
    .filter((f) => wanted.has(String(f.match_id)))
    .sort((a, b) => String(a.date).localeCompare(String(b.date)));
}

/* Plain-language consequence of an entry: the race, its chance now, and where
   the result takes it ("Title 31% → 35% with a win vs Fredrikstad" / "17% with
   a loss"). The tone decides the verb: every band but relegation is something
   to win toward, while relegation is what a loss brings closer -- never "a win
   seals relegation". */
function stakeCopy(entry, lang) {
  const loss = entry.band_tone === 'relegation';
  const args = {
    band: bandEdgeName({ label: entry.band_label }),
    opponent: entry.opponent,
    base: stakePct(entry.p_baseline, lang),
    fav: stakePct(entry.p_favourable, lang),
    unfav: stakePct(entry.p_unfavourable, lang),
  };
  const kind = loss ? 'lose' : 'win';
  return { main: t(`stake.${kind}.main`, args), sub: t(`stake.${kind}.sub`, args) };
}

/* The decisive-match tooltip: the race and its chance after each of the
   club's own results ("Title W 92% · D 61% · L 31%"). Relegation's
   favourable side is the loss, so it is turned back to the club's results.
   Reports built before the draw was kept show the win and the loss. */
function stakeTip(entry, lang) {
  const relegation = entry.band_tone === 'relegation';
  const results = [
    ['W', relegation ? entry.p_unfavourable : entry.p_favourable],
    ['D', entry.p_draw],
    ['L', relegation ? entry.p_favourable : entry.p_unfavourable],
  ].filter(([, value]) => value != null);
  const line = results.map(([key, value]) => `${t(`form.${key}`)} ${stakePct(value, lang, 0)}`).join(' · ');
  return `<b>${bandEdgeName({ label: entry.band_label })}</b> ${line}`;
}

/* The coloured dot that marks a decisive match, in its band's colour, with the
   stake as its readout. On touch the club name beside it opens the club, so
   the dot is its own tap target and explains itself without navigating. */
function stakeDot(entry, count) {
  const band = { first: entry.band_first, last: entry.band_last, tone: entry.band_tone, label: entry.band_label };
  const dot = el('span', 'stake-dot');
  dot.style.background = bandColor(band, count);
  dot.setAttribute('aria-hidden', 'true');
  dot.tip = () => stakeTip(entry, currentLang);
  attachTip(dot, dot.tip);
  dot.addEventListener('click', (event) => event.stopPropagation());
  return dot;
}

/* One merged badge for a fixture card, or null when nothing rides on it. The
   text always names whose stake it is ("Decisive for Bodø/Glimt (Title)"),
   never a bare "important match". The dots reuse the band palette, so the
   flag reads as informative rather than alarming. */
function stakeFlag(stakes, report) {
  if (!stakes || !stakes.length) return null;
  const count = (report.table || []).length || 16;
  const flag = el('div', 'stake-flag');
  const dots = el('span', 'stake-flag__dots');
  dots.setAttribute('aria-hidden', 'true');
  const items = [];
  for (const entry of stakes) {
    const band = { first: entry.band_first, last: entry.band_last, tone: entry.band_tone, label: entry.band_label };
    const dot = el('span', 'stake-flag__dot');
    dot.style.background = bandColor(band, count);
    dots.appendChild(dot);
    items.push(`${entry.team} (${bandEdgeName(band)})`);
  }
  flag.appendChild(dots);
  flag.appendChild(el('span', 'stake-flag__text', t('stake.badge', { list: items.join(' · ') })));
  return flag;
}

/* What moved a fixture's odds beyond the ratings, as short tags: the surface
   edge and the run-in's table pressure, in Elo points for the side they favour.
   The report leaves a term out when it moved nothing (and older ones lack both). */
function fixtureModifiers(fixture) {
  const tag = (key, elo) => (elo
    ? t(key, { team: elo > 0 ? fixture.home : fixture.away, elo: num(Math.abs(elo)) })
    : null);
  return [tag('fixture.surfaceTag', fixture.surface_elo), tag('fixture.stakesTag', fixture.stakes_elo),
    tag('fixture.lineupTag', fixture.lineup_elo)].filter(Boolean);
}

const MATCHES_METRIC_KEY = 'elitetracker-matches-metric';

function matchesMetricMode() {
  if (typeof state !== 'undefined' && (state.matchesMetric === 'elo' || state.matchesMetric === 'excitement')) {
    return state.matchesMetric;
  }
  try {
    const saved = localStorage.getItem(MATCHES_METRIC_KEY);
    if (saved === 'excitement' || saved === 'elo') {
      if (typeof state !== 'undefined') state.matchesMetric = saved;
      return saved;
    }
  } catch { /* private window */ }
  return 'elo';
}

function setMatchesMetricMode(mode) {
  const val = mode === 'excitement' ? 'excitement' : 'elo';
  if (typeof state !== 'undefined') state.matchesMetric = val;
  try { localStorage.setItem(MATCHES_METRIC_KEY, val); } catch { /* private window */ }
  return val;
}

const excitingLookupCache = new WeakMap();
function excitingScoreLookup(data) {
  if (!data || !Array.isArray(data.matches) || !data.matches.length) {
    return { byId: new Map(), byKey: new Map(), bestId: null, bestKey: null };
  }
  if (excitingLookupCache.has(data)) return excitingLookupCache.get(data);
  const byId = new Map();
  const byKey = new Map();
  for (const row of data.matches) {
    if (!row || row[9] == null) continue;
    if (row[0] != null) byId.set(String(row[0]), row[9]);
    if (row[1] != null && row[5] != null && row[6] != null) {
      byKey.set(`${row[1]}|${row[5]}|${row[6]}`, row[9]);
    }
  }
  const first = data.matches[0];
  const bestId = first?.[0] != null ? String(first[0]) : null;
  const bestKey = first?.[1] != null && first?.[5] != null && first?.[6] != null
    ? `${first[1]}|${first[5]}|${first[6]}`
    : null;
  const result = { byId, byKey, bestId, bestKey };
  excitingLookupCache.set(data, result);
  return result;
}

function excitingScoreFor(data, match) {
  if (!data || !match) return { score: null, isRecord: false };
  const lookup = excitingScoreLookup(data);
  const id = match.match_id != null ? String(match.match_id) : null;
  const key = match.date != null && match.home_id != null && match.away_id != null
    ? `${match.date}|${match.home_id}|${match.away_id}`
    : null;
  let score = id != null && lookup.byId.has(id) ? lookup.byId.get(id) : null;
  if (score == null && key != null && lookup.byKey.has(key)) score = lookup.byKey.get(key);
  const isRecord = Boolean(
    (id != null && lookup.bestId != null && id === lookup.bestId)
    || (key != null && lookup.bestKey != null && key === lookup.bestKey),
  );
  return { score, isRecord };
}

function matchRatingBadge(rawScore, kind, { isRecord = false } = {}) {
  const wrap = el('div', 'played-card__exc');
  if (rawScore == null) {
    wrap.appendChild(el('span', 'team-match__exc-pill played-card__exc-dash', '–'));
    return wrap;
  }
  const rating = typeof excitementRating === 'function' ? excitementRating(rawScore, kind) : Math.round(rawScore * 100) / 10;
  const tier = typeof excitementTier === 'function' ? excitementTier(rating) : 'average';
  const pill = el(
    'span',
    `team-match__exc-pill team-match__exc-pill--${tier}${isRecord ? ' team-match__exc-pill--record' : ''}`,
    isRecord ? `★ ${rating.toFixed(1)}` : rating.toFixed(1),
  );
  pill.title = t(kind === 'pre' ? 'matches.rating.preTip' : 'matches.rating.postTip', { n: rating.toFixed(1) });
  wrap.appendChild(pill);
  return wrap;
}

function buildFixtureCard(fixture, stakes, report, { matchRating = undefined } = {}) {
  const showExc = matchRating !== undefined;
  const card = el('div', `played-card${showExc ? ' played-card--exc' : ''}`);
  card.appendChild(el('div', 'played-card__date', formatDate(fixture.date) + (fixture.time ? ` \u00b7 ${fixture.time}` : '')));

  const matchup = el('div', 'played-card__matchup');
  const homeSide = el('div', 'played-card__side played-card__side--home');
  if (!showExc) homeSide.appendChild(el('span', 'played-card__rating-value', num(fixture.home_rating)));
  const homeName = sideBlock(fixture.home, fixture.home_id, false, undefined, { toTeam: !fixture.match_id });
  homeSide.appendChild(homeName);
  matchup.appendChild(homeSide);

  const oddsCol = el('div', 'fixture__odds-col');
  oddsCol.appendChild(oddsBar(fixture.home, fixture.away, fixture));
  matchup.appendChild(oddsCol);

  const awaySide = el('div', 'played-card__side played-card__side--away');
  const awayName = sideBlock(fixture.away, fixture.away_id, true, undefined, { toTeam: !fixture.match_id });
  awaySide.appendChild(awayName);
  if (!showExc) awaySide.appendChild(el('span', 'played-card__rating-value', num(fixture.away_rating)));
  matchup.appendChild(awaySide);
  if (showExc) matchup.appendChild(matchRatingBadge(matchRating, 'pre'));
  card.appendChild(matchup);

  // Decisive-match dots: one per band a team has a stake in on this fixture,
  // stacked when there are several. The team name shares the first dot's
  // tooltip on hover.
  if (stakes && stakes.length && report) {
    const count = report.table.length;
    const stacks = new Map();
    for (const entry of stakes) {
      const isHome = entry.team_id === fixture.home_id;
      const nameEl = isHome ? homeName : awayName;
      if (!nameEl) continue;
      const dot = stakeDot(entry, count);
      if (!stacks.has(isHome)) {
        const stack = el('span', 'stake-dots');
        // On the outside of the rating: left of the home one, right of the away one.
        if (isHome) homeSide.prepend(stack); else awaySide.append(stack);
        stacks.set(isHome, stack);
        attachTip(nameEl, dot.tip);
      }
      stacks.get(isHome).appendChild(dot);
    }
  }
  if (fixture.scorelines && fixture.scorelines.length) {
    const lines = el('div', 'fixture__lines');
    for (const line of fixture.scorelines.slice(0, 4)) {
      const chip = el('span', 'fixture__line');
      // The score reads first, its chance after it in a quieter tone: run
      // together, "1-2 10 %" read as one string of digits.
      const score = el('span', 'fixture__score');
      score.textContent = `${line.home_goals}–${line.away_goals}`;
      chip.append(score, ` ${pct(line.probability, 0)}`);
      chip.setAttribute(
        'aria-label',
        t('aria.scoreline', { score: `${line.home_goals}-${line.away_goals}`, pct: pct(line.probability, 1) })
      );
      lines.appendChild(chip);
    }
    card.appendChild(lines);
  }
  // What moved the odds beyond the ratings, under the scorelines.
  const modifiers = fixtureModifiers(fixture);
  if (modifiers.length) card.appendChild(el('div', 'fixture__mods', modifiers.join(' · ')));
  if (typeof linkToMatch === 'function') linkToMatch(card, fixture.match_id);

  return card;
}

/* A completed match: score in the middle, each side's rating after the match
   with the delta the result produced on the outside. */
function playedCard(match, ratingChanges, { matchRating = undefined, isRecord = false } = {}) {
  const showExc = matchRating !== undefined;
  const card = el('div', `played-card${showExc ? ' played-card--exc' : ''}`);
  if (match.home_goals > match.away_goals) card.classList.add('played-card--home-win');
  else if (match.away_goals > match.home_goals) card.classList.add('played-card--away-win');
  // The winner's shirt for this match washes in from its own side, as Ukens kamp's do.
  if (match.home_goals !== match.away_goals && typeof matchKits === 'function') {
    const kits = matchKits(match.home_id, match.away_id);
    const tint = match.home_goals > match.away_goals ? kits.home : kits.away;
    if (tint) card.style.setProperty('--win-tint', tint);
  }
  card.appendChild(el('div', 'played-card__date', formatDate(match.date) + (match.round ? ` \u00b7 ${t('played.round', { n: match.round })}` : '')));

  const ratingBlock = (id) => {
    const info = ratingChanges.get(`${id}|${match.date}`);
    const node = el('div', 'played-card__rating');
    if (!info) return node;
    node.appendChild(el('span', 'played-card__rating-value', String(info.rating)));
    if (info.change !== 0) {
      const up = info.change > 0;
      node.appendChild(el('span', `played-card__delta played-card__delta--${up ? 'up' : 'down'}`,
        changeText(info.change)));
    }
    return node;
  };

  const matchup = el('div', 'played-card__matchup');
  const homeSide = el('div', 'played-card__side played-card__side--home');
  if (!showExc) homeSide.appendChild(ratingBlock(match.home_id));
  homeSide.appendChild(sideBlock(match.home, match.home_id, false, undefined, { toTeam: !match.match_id }));
  const awaySide = el('div', 'played-card__side played-card__side--away');
  awaySide.appendChild(sideBlock(match.away, match.away_id, true, undefined, { toTeam: !match.match_id }));
  if (!showExc) awaySide.appendChild(ratingBlock(match.away_id));
  matchup.appendChild(homeSide);
  const score = el('div', 'played-card__score', `${match.home_goals}\u2013${match.away_goals}`);
  // xG under the score: the rating moves on both, so a "lucky" win shows why
  // it earned less than the scoreline suggests.
  if (match.xg) {
    const xg = el('span', 'played-card__xg', `xG ${num(match.xg[0], 1)}\u2013${num(match.xg[1], 1)}`);
    xg.title = t('played.xgHint');
    score.appendChild(xg);
  }
  matchup.appendChild(score);
  matchup.appendChild(awaySide);
  if (showExc) matchup.appendChild(matchRatingBadge(matchRating, 'post', { isRecord }));
  card.appendChild(matchup);
  if (typeof linkToMatch === 'function') linkToMatch(card, match.match_id);
  return card;
}

/* Results and fixtures on one timeline, a week a page: Prev goes back in time
   and Next forward, as on FotMob. It opens on the week of the next fixture --
   which in mid-round also holds the results already in -- or, once the season
   is over, on its last week. */
/* Results and fixtures on one timeline, bucketed into chronological ~Rounds
   (half the division's clubs per bucket, e.g. 8 matches for 16 clubs), with
   the ~Round the view opens on: the next fixture's, or the last once the
   season is over. The matches view and its hero share it. */
function matchesTimeline(report, week = state.matchesWeek) {
  const played = (report.results || []).map((match) => ({ match, played: true }));
  const upcoming = (report.fixtures || []).map((match) => ({ match, played: false }));
  const timeline = [...played, ...upcoming].sort((a, b) =>
    `${a.match.date} ${a.match.time || ''}`.localeCompare(`${b.match.date} ${b.match.time || ''}`));
  const perRound = Math.max(1, Math.floor((report.table?.length || 16) / 2));
  const weeks = [];
  const byWeek = new Map();
  for (let i = 0; i < timeline.length; i += perRound) {
    const k = Math.floor(i / perRound) + 1;
    weeks.push(k);
    byWeek.set(k, timeline.slice(i, i + perRound).map((item) => ({ ...item, date: item.match.date })));
  }
  const firstUpcomingIdx = timeline.findIndex((item) => !item.played);
  const firstUpcoming = firstUpcomingIdx >= 0 ? timeline[firstUpcomingIdx] : undefined;
  const current = firstUpcomingIdx >= 0 ? Math.floor(firstUpcomingIdx / perRound) : Math.max(0, weeks.length - 1);
  const index = Math.max(0, Math.min(week ?? current, Math.max(0, weeks.length - 1)));
  return { timeline, weeks, byWeek, firstUpcoming, current, index };
}

function renderMatchesSidebar(report, hasUpcoming, week = state.matchesWeek) {
  const aside = $('#matches-aside');
  const featuredHost = $('#matches-featured');
  if (featuredHost) {
    const mobileFeatured = typeof overviewMatch === 'function' ? overviewMatch(report, week) : null;
    if (mobileFeatured) {
      featuredHost.replaceChildren(mobileFeatured);
      featuredHost.hidden = false;
    } else {
      featuredHost.replaceChildren();
      featuredHost.hidden = true;
    }
  }
  if (!aside) return;
  aside.replaceChildren();
  const featured = typeof overviewMatch === 'function' ? overviewMatch(report, week) : null;
  // On < 960px, #matches-featured below the week bar shows this match.
  if (featured) { featured.classList.add('matches-aside__featured'); aside.appendChild(featured); }
  if ((report.model?.matches_remaining ?? 0) > 0) {
    const card = el('div', 'matches-side-card');
    card.appendChild(el('h3', 'matches-side-card__title', t('matches.sidebar.title')));
    const list = el('div', 'matches-side-card__list');
    const makeTool = (id, title, shortText, onClick) => {
      const btn = el('button', 'overview-tool');
      btn.type = 'button';
      const text = el('span', 'overview-tool__text');
      text.append(el('span', 'overview-tool__title', title), el('span', 'overview-tool__short', shortText));
      if (typeof exploreThumb === 'function') btn.append(exploreThumb(id));
      btn.append(text);
      btn.addEventListener('click', onClick);
      return btn;
    };
    if (hasUpcoming) {
      // The row says when the next round starts, the one thing that makes it worth a tap today.
      const next = typeof predictInviteRound === 'function' ? predictInviteRound(report.fixtures, Date.now()) : null;
      let short = t('predict.short');
      if (next) {
        short = next.opens > Date.now()
          ? t('matches.sidebar.predictOpens', { round: next.round, date: predictLongDate(new Date(next.opens).toISOString().slice(0, 10)) })
          : t('matches.sidebar.predictStarts', { round: next.round, span: predictSpanLong(next.start - Date.now()) });
      }
      list.appendChild(makeTool('predict', t('predict.title'), short, () => openPredict('matches')));
    }
    list.appendChild(makeTool('whatif', t('explore.whatif.title'), t('explore.whatif.short'), (event) => openTool('whatif', event.currentTarget)));
    card.appendChild(list);
    aside.appendChild(card);
  }
}

function appendGroupedMatches(container, list, buildCard) {
  let lastGroup = null;
  for (const item of list) {
    const groupKey = `${item.date}|${item.round || ''}`;
    if (groupKey !== lastGroup) {
      lastGroup = groupKey;
      const label = formatDate(item.date) + (item.round ? ` · ${t('played.round', { n: item.round })}` : '');
      container.appendChild(el('div', 'matches-date-head', label));
    }
    const card = buildCard(item);
    // Remove redundant per-card date line when grouped under a date sub-header
    // (keep kick-off time on upcoming fixtures if present).
    const dateEl = card.querySelector('.played-card__date');
    if (dateEl) {
      if (item.time && item.home_goals == null) dateEl.textContent = item.time;
      else dateEl.remove();
    }
    container.appendChild(card);
  }
}

function renderMatches(report) {
  const holder = $('#fixtures');
  const navHost = $('#matches-nav');
  holder.replaceChildren();
  if (navHost) navHost.replaceChildren();
  const { timeline, weeks, byWeek, firstUpcoming, current, index } = matchesTimeline(report);
  if (holder && !holder.dataset.weekSwipe) {
    holder.dataset.weekSwipe = '1';
    let sx = 0; let sy = 0; let active = false;
    holder.addEventListener('touchstart', (e) => {
      if (typeof PHONE_SHEETS === 'undefined' || !PHONE_SHEETS.matches || e.touches.length !== 1) return;
      if (e.target.closest('.odds, button')) return;
      sx = e.touches[0].clientX;
      sy = e.touches[0].clientY;
      active = true;
    }, { passive: true });
    holder.addEventListener('touchend', (e) => {
      if (!active || !e.changedTouches.length) return;
      active = false;
      const dx = e.changedTouches[0].clientX - sx;
      const dy = Math.abs(e.changedTouches[0].clientY - sy);
      if (Math.abs(dx) > 55 && Math.abs(dx) > dy * 1.5) {
        const rep = state.reports[state.league];
        if (state.matchesFavOnly) {
          const favId = typeof getFavoriteClub === 'function' ? getFavoriteClub() : null;
          const involves = (m) => favId && (String(m.home_id) === String(favId) || String(m.away_id) === String(favId));
          const total = (rep.fixtures || []).filter(involves).length + (rep.results || []).filter((m) => involves(m) && m.home_goals != null).length;
          const pages = Math.max(1, Math.ceil(total / MATCHES_FAV_PAGE_SIZE));
          const curPage = state.matchesFavPage != null ? state.matchesFavPage : pages - 1;
          const nextPage = Math.max(0, Math.min(pages - 1, curPage + (dx < 0 ? 1 : -1)));
          if (nextPage !== curPage) { matchesSwapDir = nextPage > curPage ? 1 : -1; state.matchesFavPage = nextPage; renderMatches(rep); }
        } else {
          const cur = matchesTimeline(rep);
          const next = Math.max(0, Math.min(cur.weeks.length - 1, cur.index + (dx < 0 ? 1 : -1)));
          if (next !== cur.index) { state.matchesWeek = next; renderMatches(rep); }
        }
      }
    }, { passive: true });
  }
  if (!timeline.length) {
    $('#fixture-count').textContent = '';
    holder.appendChild(el('p', 'muted', t('played.empty')));
    renderMatchesSidebar(report, false);
    return;
  }
  state.matchesWeek = index;
  const items = byWeek.get(weeks[state.matchesWeek]);
  const results = items.filter((item) => item.played).map((item) => item.match);
  const fixtures = items.filter((item) => !item.played).map((item) => item.match);
  $('#fixture-count').textContent = t('matches.count', { played: results.length, upcoming: fixtures.length });

  const go = (week) => () => {
    matchesSwapDir = week > state.matchesWeek ? 1 : week < state.matchesWeek ? -1 : 0;
    state.matchesWeek = week;
    renderMatches(report);
    renderRace(report);
  };
  const favId = typeof getFavoriteClub === 'function' ? getFavoriteClub() : null;
  const favRow = favId ? (report.table || []).find((r) => String(r.team_id) === String(favId)) : null;
  if (!favRow && state.matchesFavOnly) { state.matchesFavOnly = false; state.matchesFavPage = null; }
  const favOnly = Boolean(favRow && state.matchesFavOnly);

  const metric = matchesMetricMode();
  const showExc = metric === 'excitement';
  const matchesBar = document.querySelector('.matches-bar');
  const matchesHead = matchesBar?.querySelector('.matches-bar__head');
  if (matchesBar) {
    matchesBar.classList.toggle('has-fav', Boolean(favRow));
    matchesBar.classList.add('has-tools');
  }
  if (matchesHead) {
    matchesHead.querySelector('.matches-bar__tools')?.remove();
    matchesHead.querySelector('.matches-fav-filter')?.remove();
    const tools = el('div', 'matches-bar__tools');
    const sw = el('div', 'switch switch--compact matches-metric-switch');
    sw.setAttribute('role', 'group');
    sw.setAttribute('aria-label', t('matches.metric.label'));
    for (const [val, label] of [['elo', t('matches.metric.elo')], ['excitement', t('matches.metric.rating')]]) {
      const btn = el('button', '', label);
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(metric === val));
      btn.addEventListener('click', () => {
        if (matchesMetricMode() === val) return;
        setMatchesMetricMode(val);
        renderMatches(report);
      });
      sw.appendChild(btn);
    }
    tools.appendChild(sw);
    if (favRow) {
      const filterBtn = el('button', `matches-fav-filter${favOnly ? ' is-active' : ''}`);
      filterBtn.type = 'button';
      filterBtn.setAttribute('aria-pressed', String(favOnly));
      const crest = teamLogo(favRow.team_id, favRow.team, true);
      if (crest) { crest.alt = ''; crest.setAttribute('aria-hidden', 'true'); filterBtn.appendChild(crest); }
      filterBtn.appendChild(el('span', '', t('fav.onlyClub', { team: shortName(favRow.team) })));
      filterBtn.addEventListener('click', () => {
        state.matchesFavOnly = !state.matchesFavOnly;
        state.matchesFavPage = null;
        renderMatches(report);
      });
      tools.appendChild(filterBtn);
    }
    matchesHead.appendChild(tools);
    if (typeof syncSwitchThumbs === 'function' && matchesBar) syncSwitchThumbs(matchesBar);
  }

  const involvesFav = (m) => favId && (String(m.home_id) === String(favId) || String(m.away_id) === String(favId));
  const markFav = (card, m) => { if (involvesFav(m)) card.classList.add('is-fav'); return card; };

  let shownResults = results;
  let shownFixtures = fixtures;
  let favPage = 0;
  let favTotalPages = 1;
  if (favOnly) {
    const fav = favMatchesPage(report, favId, state.matchesFavPage);
    favPage = fav.page;
    favTotalPages = fav.totalPages;
    state.matchesFavPage = favPage;
    shownFixtures = fav.fixtures;
    shownResults = fav.results;
    $('#fixture-count').textContent = t('matches.count', { played: fav.playedCount, upcoming: fav.upcomingCount });
  }

  const goFav = (nextPage) => () => {
    matchesSwapDir = nextPage > favPage ? 1 : nextPage < favPage ? -1 : 0;
    state.matchesFavPage = nextPage;
    renderMatches(report);
  };

  if (navHost) {
    if (favOnly) {
      const pager = pageNav(
        t('page.of', { n: favPage + 1, total: favTotalPages }),
        favPage > 0 ? goFav(favPage - 1) : null,
        favPage < favTotalPages - 1 ? goFav(favPage + 1) : null,
      );
      const labelSpan = pager.querySelector('.played-nav__label');
      if (labelSpan && favTotalPages > 1 && typeof openPickMenu === 'function') {
        const pickBtn = el('button', 'played-nav__label played-nav__pick');
        pickBtn.appendChild(el('span', 'played-nav__pick-text', labelSpan.textContent));
        pickBtn.type = 'button';
        pickBtn.setAttribute('aria-label', t('page.of', { n: favPage + 1, total: favTotalPages }));
        pickBtn.addEventListener('click', () => {
          openPickMenu(pickBtn, {
            label: shortName(favRow.team),
            value: String(favPage),
            options: Array.from({ length: favTotalPages }, (_, i) => ({
              value: String(i),
              text: t('page.of', { n: i + 1, total: favTotalPages }),
            })),
            onPick: (val) => goFav(Number(val))(),
          });
        });
        labelSpan.replaceWith(pickBtn);
      }
      navHost.appendChild(pager);
    } else {
      const pager = pageNav(
        t('matches.approxRound', { n: weeks[state.matchesWeek] }) + (state.matchesWeek === current && firstUpcoming ? ` · ${t('matches.currentRound')}` : ''),
        state.matchesWeek > 0 ? go(state.matchesWeek - 1) : null,
        state.matchesWeek < weeks.length - 1 ? go(state.matchesWeek + 1) : null,
      );
      // Turn the ~Round label into a clickable picker (pick-menu.js) to jump to any ~Round.
      const labelSpan = pager.querySelector('.played-nav__label');
      if (labelSpan && typeof openPickMenu === 'function') {
        const pickBtn = el('button', 'played-nav__label played-nav__pick');
        pickBtn.appendChild(el('span', 'played-nav__pick-text', labelSpan.textContent));
        pickBtn.type = 'button';
        pickBtn.setAttribute('aria-label', t('matches.pickRound'));
        pickBtn.addEventListener('click', () => {
          openPickMenu(pickBtn, {
            label: t('matches.pickRound'),
            value: String(state.matchesWeek),
            options: weeks.map((w, i) => ({
              value: String(i),
              text: t('matches.approxRound', { n: w }) + (i === current && firstUpcoming ? ` · ${t('matches.currentRound')}` : ''),
            })),
            onPick: (val) => go(Number(val))(),
          });
        });
        labelSpan.replaceWith(pickBtn);
      }
      navHost.appendChild(pager);
    }
  }

  // Group results and upcoming fixtures into clean, unified FotMob-style cards
  // with date sub-headers instead of repeating the date on every row.
  let preScores = null;
  let excLookup = { byId: new Map(), bestId: null };
  let weekEveRep = null;
  if (showExc) {
    if (shownFixtures.length && typeof scoreFixtures === 'function') {
      preScores = new Map(scoreFixtures(report, shownFixtures).map((x) => [String(x.fixture.match_id), x.score]));
    }
    if (shownResults.length) {
      if (!state.excitingMatches && typeof loadExcitingMatches === 'function') {
        loadExcitingMatches().then((data) => {
          if (data?.matches?.length && state.activeView === 'matches' && matchesMetricMode() === 'excitement' && state.reports?.[state.league]) {
            renderMatches(state.reports[state.league]);
          }
        });
      }
      if (!favOnly && typeof weekEve === 'function') {
        const eve = weekEve(report, items);
        weekEveRep = eve === undefined ? null : eve;
      }
    }
  }
  const fixtureOpts = (fixture) => (showExc ? { matchRating: preScores?.get(String(fixture.match_id)) ?? null } : {});
  const resultOpts = (match) => {
    if (!showExc) return {};
    const found = excitingScoreFor(state.excitingMatches, match);
    let raw = found.score;
    if (raw == null && typeof scoreResult === 'function') {
      raw = scoreResult(report, match, weekEveRep)?.score ?? null;
    }
    return { matchRating: raw ?? null, isRecord: found.isRecord };
  };

  const cardHead = (title, subKey) => {
    const head = el('div', 'matches-card__head');
    head.appendChild(el('span', '', title));
    if (showExc) head.appendChild(el('span', 'matches-card__head-meta', `${t(subKey)} · ${t('match.excitement.scale')}`));
    return head;
  };
  if (favOnly && shownFixtures.length) {
    const group = el('div', 'matches-card');
    group.appendChild(cardHead(t('matches.upcoming'), 'match.excitement.preSub'));
    appendGroupedMatches(group, shownFixtures, (fixture) => markFav(buildFixtureCard(fixture, stakesForFixture(report.high_stakes, fixture.match_id), report, fixtureOpts(fixture)), fixture));
    holder.appendChild(group);
  }
  if (shownResults.length) {
    const group = el('div', 'matches-card');
    group.appendChild(cardHead(t('matches.results'), 'match.excitement.postSub'));
    const ratingChanges = buildRatingChanges(state.careers);
    appendGroupedMatches(group, shownResults, (match) => markFav(playedCard(match, ratingChanges, resultOpts(match)), match));
    holder.appendChild(group);
  }
  if (!favOnly && shownFixtures.length) {
    const group = el('div', 'matches-card');
    group.appendChild(cardHead(t('matches.upcoming'), 'match.excitement.preSub'));
    appendGroupedMatches(group, shownFixtures, (fixture) => markFav(buildFixtureCard(fixture, stakesForFixture(report.high_stakes, fixture.match_id), report, fixtureOpts(fixture)), fixture));
    holder.appendChild(group);
  }
  $('#odds-legend').hidden = !shownFixtures.length;
  if (matchesSwapDir) {
    holder.style.setProperty('--swap-dir', String(matchesSwapDir));
    holder.classList.remove('is-swap-in');
    void holder.offsetWidth;
    holder.classList.add('is-swap-in');
    holder.addEventListener('animationend', () => holder.classList.remove('is-swap-in'), { once: true });
    matchesSwapDir = 0;
  }
  renderMatchesSidebar(report, Boolean(fixtures.length || firstUpcoming), state.matchesWeek);
}

const MATCHES_FAV_PAGE_SIZE = 8;
let matchesSwapDir = 0;

/* One page of a single club's season timeline in the Matches view. Pages run
   oldest to newest (aligned to the end of the list), upcoming fixtures stay
   soonest-first, and played results invert to newest-first so the match right
   before the next fixture sits directly beneath the upcoming card. */
function favMatchesPage(report, favId, requestedPage = null, pageSize = MATCHES_FAV_PAGE_SIZE) {
  const involves = (m) => favId != null && (String(m.home_id) === String(favId) || String(m.away_id) === String(favId));
  const allFavResults = [...(report.results || [])]
    .filter((m) => involves(m) && m.home_goals != null)
    .sort((a, b) => a.date.localeCompare(b.date));
  const allFavFixtures = [...(report.fixtures || [])]
    .filter(involves)
    .sort((a, b) => a.date.localeCompare(b.date));
  const favAll = [
    ...allFavResults.map((match) => ({ played: true, match })),
    ...allFavFixtures.map((match) => ({ played: false, match })),
  ];
  const totalPages = Math.max(1, Math.ceil(favAll.length / pageSize));
  const firstUpIdx = favAll.findIndex((x) => !x.played);
  const defaultPage = firstUpIdx >= 0
    ? Math.max(0, totalPages - 1 - Math.floor((favAll.length - 1 - firstUpIdx) / pageSize))
    : totalPages - 1;
  const page = Math.max(0, Math.min(requestedPage != null ? requestedPage : defaultPage, totalPages - 1));
  const end = favAll.length - (totalPages - 1 - page) * pageSize;
  const start = Math.max(0, end - pageSize);
  const pageSlice = favAll.slice(start, end);
  return {
    page,
    totalPages,
    playedCount: allFavResults.length,
    upcomingCount: allFavFixtures.length,
    fixtures: pageSlice.filter((x) => !x.played).map((x) => x.match),
    results: pageSlice.filter((x) => x.played).map((x) => x.match).reverse(),
  };
}

/* Matches bucketed by ISO week, weeks in the order the list first meets them. */
function groupByWeek(matches) {
  const weeks = [];
  const byWeek = new Map();
  for (const match of matches) {
    const week = isoWeek(match.date);
    if (!byWeek.has(week)) {
      byWeek.set(week, []);
      weeks.push(week);
    }
    byWeek.get(week).push(match);
  }
  return { weeks, byWeek };
}

/* The one pagination control on the site, modelled on Matches: Prev,
   what is on show, Next. Prev always goes back in time and Next forward; a
   missing handler disables that side. */
function pageNav(label, onPrev, onNext, [prevText, nextText] = [t('played.prev'), t('played.next')]) {
  const nav = el('div', 'played-nav');
  const prev = setArrowLabel(el('button', 'played-nav__btn'), prevText, 14);
  const next = setArrowLabel(el('button', 'played-nav__btn'), nextText, 14);
  for (const [button, handler] of [[prev, onPrev], [next, onNext]]) {
    button.type = 'button';
    button.disabled = !handler;
    if (handler) button.addEventListener('click', handler);
  }
  nav.appendChild(prev);
  nav.appendChild(el('span', 'played-nav__label', label));
  nav.appendChild(next);
  return nav;
}

/* ---------- played results ------------------------------------------ */

/* Build a map of rating changes per team per match date from careers data.
   career.points is an array of [date, rating] after each match.
   Returns a Map keyed "teamId|date" -> { change, rating } where rating is
   the rating after the match and change is the delta from the previous match.
   Built once per careers payload: the table asks for it on every row. */
const ratingChangesCache = new WeakMap();

function buildRatingChanges(careers) {
  const changes = new Map();
  if (!careers?.teams) return changes;
  if (ratingChangesCache.has(careers)) return ratingChangesCache.get(careers);
  ratingChangesCache.set(careers, changes);

  for (const career of careers.teams) {
    const points = career.points;
    if (!points || points.length < 2) continue;

    for (let i = 1; i < points.length; i++) {
      const [date, ratingAfter] = points[i];
      const [, ratingBefore] = points[i - 1];
      changes.set(`${career.team_id}|${date}`, {
        change: Math.round(ratingAfter - ratingBefore),
        rating: Math.round(ratingAfter),
      });
    }
  }
  return changes;
}

/* ISO week number from an ISO date string. */
/* The Monday that starts a date's ISO week, as YYYY-MM-DD: weeks in order,
   the same weeks `isoWeek` numbers. */
function weekStart(dateStr) {
  const d = new Date(`${dateStr}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1 - (d.getUTCDay() || 7));
  return d.toISOString().slice(0, 10);
}

/* Which locked fixtures each fixture is priced after: those in earlier weeks
   only, so a score set this week, or later, leaves this week's odds as they
   were. `games` are the fixtures in order ({ game }), `locked` the indices of
   the locked ones. Returns, per fixture, how many of `locked` (taken in order)
   come in weeks before its own. */
function whatIfStages(games, locked) {
  const weeks = games.map(({ game }) => weekStart(game.date));
  const lockedWeeks = locked.map((i) => weeks[i]);
  return weeks.map((week) => lockedWeeks.filter((other) => other < week).length);
}

function isoWeek(dateStr) {
  const d = new Date(`${dateStr}T12:00:00Z`);
  const day = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - day);
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  return Math.ceil(((d - yearStart) / 86400000 + 1) / 7);
}

function formatDate(iso) {
  const date = new Date(`${iso}T12:00:00Z`);
  return date.toLocaleDateString(localeDate(), { weekday: 'short', day: 'numeric', month: 'short' });
}

/* The rewind status's date: in full on a wide screen; on a phone without the
   year (the hero names the season), so the line keeps to its reserved room. */
function whenDate(iso) {
  return window.matchMedia('(max-width: 760px)').matches ? formatDate(iso) : longDate(iso);
}

function longDate(iso) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString(localeDate(), {
    weekday: 'short', day: 'numeric', month: 'long', year: 'numeric',
  });
}

/* Recent results per club, newest last. Built from the played-results list so
   it follows the rewind slider (that list is per-asof). */
function formByTeam(results) {
  const map = {};
  const sorted = [...(results || [])].sort((a, b) =>
    a.date < b.date ? -1 : a.date > b.date ? 1 : 0
  );
  for (const r of sorted) {
    if (r.home_goals == null || r.away_goals == null) continue;
    const draw = r.home_goals === r.away_goals;
    (map[r.home] ||= []).push(draw ? 'D' : r.home_goals > r.away_goals ? 'W' : 'L');
    (map[r.away] ||= []).push(draw ? 'D' : r.home_goals > r.away_goals ? 'L' : 'W');
  }
  for (const name in map) map[name] = map[name].slice(-5);
  return map;
}

function formPoints(form) {
  if (!form || !form.length) return 0;
  return form.reduce((total, letter) => total + (letter === 'W' ? 3 : letter === 'D' ? 1 : 0), 0);
}

function formChipsEl(form) {
  const holder = el('span', 'form__chips');
  const last5 = (form || []).slice(-5);
  if (!last5.length) return holder;
  // W/D/L stay the data; the chip shows the reader's letter (S/U/T in Norwegian).
  for (const letter of last5) {
    const chip = el('span', `form__chip form__chip--${letter.toLowerCase()}`, t(`form.${letter}`));
    holder.appendChild(chip);
  }
  // Whole-form tooltip from i18n (e.g. "2W 1D 2L" / "2S 1U 2T")
  const w = last5.filter((r) => r === 'W').length;
  const d = last5.filter((r) => r === 'D').length;
  const l = last5.filter((r) => r === 'L').length;
  holder.title = t('form.tooltip', { w, d, l });
  return holder;
}

if (typeof module !== 'undefined') {
  module.exports = {
    stakePct, teamStakes, nextStake, stakesForFixture, stakeLegs, stakeCopy, stakeTip, fixtureModifiers,
    formByTeam, formPoints, weekStart, whatIfStages, favMatchesPage, excitingScoreLookup, excitingScoreFor,
  };
}
