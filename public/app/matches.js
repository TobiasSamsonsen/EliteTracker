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


/* What moved a fixture's odds beyond the ratings, as short tags: the surface
   edge, the run-in's table pressure, the lineups and the clubs' share of the play lately, in Elo points for the side they favour.
   The report leaves a term out when it moved nothing (and older ones lack both). */
function fixtureModifiers(fixture) {
  const tag = (key, elo) => (elo
    ? t(key, { team: elo > 0 ? fixture.home : fixture.away, elo: num(Math.abs(elo)) })
    : null);
  return [tag('fixture.surfaceTag', fixture.surface_elo), tag('fixture.stakesTag', fixture.stakes_elo),
    tag('fixture.lineupTag', fixture.lineup_elo), tag('fixture.boxTag', fixture.box_elo), tag('fixture.shotTag', fixture.shot_elo)].filter(Boolean);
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
  const first = data.ranks ? data.matches[data.ranks.indexOf(0)] : data.matches[0];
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

/* The name of one page of the timeline: the round its matches belong to
   when they share one, "~ Runde n" of the most common otherwise (a match put
   off sits where it is played). */
function timelineRoundLabel(items, k) {
  const counts = new Map();
  for (const { match } of items || []) if (match.round) counts.set(match.round, (counts.get(match.round) || 0) + 1);
  const [top] = [...counts].sort((a, b) => b[1] - a[1]);
  if (!top || top[1] <= items.length / 2) return t('matches.approxRound', { n: k });
  return t(top[1] === items.length ? 'played.round' : 'matches.approxRound', { n: top[0] });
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
   career.points is an array of [date, rating, change] after each match, and [date, rating] the day before a season.
   Returns a Map keyed "teamId|date" -> { change, rating } where rating is
   the rating after the match and change is what the match gave it: between matches the others' results move it a little too.
   Built once per careers payload: the table asks for it on every row. */
const ratingChangesCache = new WeakMap();

function buildRatingChanges(careers) {
  const changes = new Map();
  if (!careers?.teams) return changes;
  if (ratingChangesCache.has(careers)) return ratingChangesCache.get(careers);
  ratingChangesCache.set(careers, changes);

  for (const career of careers.teams) {
    const points = career.points;
    if (!points) continue;

    points.forEach(([date, rating, moved], i) => {
      const change = moved ?? (i ? rating - points[i - 1][1] : null);
      if (change !== null) changes.set(`${career.team_id}|${date}`, { change: Math.round(change), rating: Math.round(rating) });
    });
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
  return dateText(date, { weekday: 'short', day: 'numeric', month: 'short' });
}

/* The rewind status's date: in full on a wide screen; on a phone without the
   year (the hero names the season), so the line keeps to its reserved room. */
function whenDate(iso) {
  return window.matchMedia('(max-width: 760px)').matches ? formatDate(iso) : longDate(iso);
}

function longDate(iso) {
  return dateText(new Date(`${iso}T12:00:00Z`), {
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
    formByTeam, formPoints, weekStart, whatIfStages, excitingScoreLookup, excitingScoreFor,
    timelineRoundLabel,
  };
}
