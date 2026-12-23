/* ---------- overview: both divisions on one page --------------------- */

/* Built from what the other views already draw, so it adds composition and no
   figure of its own. Each division opens on its title race (one bar split
   between the contenders), then a card per other open race (a bar per club),
   then the match of the week as Kamper picks it beside the climber and the
   faller, then two tiles on to its table and its matches. Every chance carries
   its move since the last round, in the table's arrows. A finished division
   opens on its champion, the next places under it, then its promotion and
   relegation cards. Every block opens the page it summarises (its name is a
   button stretched over it), and a club in it opens the club. One button into
   the Explore tools closes the page. */
const OVERVIEW_DIVISIONS = ['eliteserien', 'obosligaen'];
const OVERVIEW_TOOL_ORDER = ['review', 'whatif', 'points', 'luck', 'best', 'races', 'attack', 'mountain', 'runin', 'referees', 'playoff'];
const OVERVIEW_RACE_CLUBS = 4;
const OVERVIEW_DONE_CLUBS = 6;
const OVERVIEW_TOP_ROWS = 4;
/* A result elsewhere is worth a line on the followed club's card from this much of a chance up. */
const MINE_NOTICE = 0.03;
const OVERVIEW_TITLE_CLUBS = 5;
/* A chance's move, in percentage points, for the table's arrow: past `strong`
   the arrow stands upright, any other move leans (`trendDegree`). */
const CHANCE_CUTS = { mild: 0, strong: 10 };

/* The races still open (RACE_OPEN to RACE_SETTLED, as the hero reads them), in
   the order the league lists its bands, with the clubs that have a chance of
   one from RACE_SHOWN up. The title has a row of its own, and a play-off is
   not a race of its own: relegation and promotion already count it
   (`bandChance`), so each division has one card for the bottom and one for the
   top. */
function overviewRaces(report) {
  if (report.model.matches_remaining === 0) return [];
  const slug = report.league.slug;
  return report.league.bands
    .filter((band) => band.tone !== 'playoff' && band.tone !== 'champion')
    .map((band) => {
      const ranked = report.table
        .map((row) => ({ row, chance: bandChance(row, band, slug) }))
        .filter(({ chance }) => chance > RACE_SHOWN)
        .sort((a, b) => b.chance - a.chance);
      return ranked.some(({ chance }) => chance > RACE_OPEN && chance < RACE_SETTLED) ? { band, ranked } : null;
    })
    .filter(Boolean);
}

/* The round the division has reached, of the rounds a season has (every club
   meets every other twice). Null before the first. */
function overviewRound(report) {
  const played = Math.max(0, ...(report.results || []).map((match) => Number(match.round) || 0));
  return played ? { n: played, total: (report.table.length - 1) * 2 } : null;
}

/* The match of the round most worth watching by the live report alone: the
   fallback while the match of the week's eve loads (`weekMatch`), aligned to
   `matchesTimeline` so the settled card does not swap on load. */
function overviewKeyMatch(report) {
  if (typeof matchesTimeline === 'function') {
    const { timeline, weeks, byWeek, index } = matchesTimeline(report, null);
    if (timeline.length) {
      const items = byWeek.get(weeks[index]) || [];
      const upcoming = items.filter((item) => !item.played).map((item) => item.match);
      if (upcoming.length) return pickFixture(report, upcoming);
    }
  }
  const upcoming = [...(report.fixtures || [])]
    .sort((a, b) => `${a.date} ${a.time || ''}`.localeCompare(`${b.date} ${b.time || ''}`));
  if (!upcoming.length) return null;
  const week = isoWeek(upcoming[0].date);
  const round = upcoming.filter((fixture) => isoWeek(fixture.date) === week);
  return pickFixture(report, round);
}

/* The division as it stood before the round now being played (the latest
   round with a result): the report of the last matchday before that round's
   first match, or the pre-season one. Undefined while it loads, null with no
   round played or no report. */
function overviewBefore(report) {
  const results = report.results || [];
  const round = Math.max(0, ...results.map((match) => Number(match.round) || 0));
  if (!round) return null;
  const first = results
    .filter((match) => Number(match.round) === round)
    .reduce((min, match) => (match.date < min ? match.date : min), '9999-12-31');
  const day = (report.league.matchdays || []).findLast((matchday) => matchday.date < first)?.date || report.league.preseason;
  return divisionOnDay(report, day);
}

/* A club's row in an earlier report of its division, or null. */
function rowIn(before, row) {
  return before?.table?.find((other) => String(other.team_id) === String(row.team_id)) || null;
}

/* A chance's move since the last round, drawn as the table draws a rating's
   (`trendArrowSVG`: upright past CHANCE_CUTS.strong, leaning below it) with
   its size in percentage points. In the good tone when the move is good for
   the club, so a relegation chance that falls is good. Null when it rounds to
   nothing or there is nothing to compare with. */
function chanceChange(now, before, { bad = false, digits = 0, say = 'overview.change', words = {} } = {}) {
  if (before == null || now == null) return null;
  const points = (now - before) * 100;
  const shown = Math.round(points * 10 ** digits) / 10 ** digits;
  if (!shown) return null;
  const { direction } = trendDegree(points, CHANCE_CUTS);
  const change = el('span', `overview-change ${(points > 0) !== bad ? 'is-good' : 'is-bad'}`);
  const arrow = el('span', 'overview-change__arrow');
  arrow.innerHTML = trendArrowSVG(direction);
  change.append(arrow, `${num(Math.abs(shown), digits)}${percentSign()}`);
  const text = t(say, { ...words, n: signed(shown, digits) });
  change.title = text;
  change.setAttribute('role', 'img');
  change.setAttribute('aria-label', text);
  return change;
}

/* Show a view of the division a link or card sits under. */
function showDivision(slug) {
  if (state.league === slug) return;
  state.league = slug;
  for (const button of document.querySelectorAll('[data-league]')) {
    button.setAttribute('aria-pressed', String(button.dataset.league === slug));
  }
}

function openDivisionView(slug, view, tableView) {
  showDivision(slug);
  if (tableView) toggleTableView(tableView);
  switchView(view);
}

/* A race card opens the race lines of its division, on that race. */
function openRaceLines(slug, band, origin = null) {
  showDivision(slug);
  state.raceBand = band.label;
  openTool('races', origin);
}

/* A club as a button: its crest and name, opening its page. */
function clubButton(row, className) {
  const button = el('button', className);
  button.type = 'button';
  const crest = teamLogo(row.team_id, row.team, true);
  if (crest) {
    crest.alt = '';
    crest.setAttribute('aria-hidden', 'true');
    button.appendChild(crest);
  }
  button.appendChild(document.createTextNode(row.team));
  button.addEventListener('click', () => openTeamView(row.team_id, row.team));
  return button;
}

/* The head of a block that opens a page: its name as the button (stretched
   over the whole block in CSS, so a click anywhere on it that is not a club
   opens the page) and a caption saying what the figures are, as one line of
   text that may wrap. No arrow: the whole card lifts on hover. */
function overviewCardHead(title, caption, go) {
  const head = el('div', 'overview-card__head');
  const button = el('button', 'overview-card__open', title);
  button.type = 'button';
  button.addEventListener('click', go);
  const label = el('span', 'overview-card__label');
  label.append(button);
  if (caption) label.append(el('span', 'overview-card__caption', caption));
  head.append(label);
  return head;
}

/* A place in a final table, marked in its band's colour as the table marks it. */
function placeBadge(report, position) {
  const place = el('span', 'overview-top__place', String(position));
  const band = bandFor(report.league.bands, position);
  if (band) {
    place.style.setProperty('--strip', bandColor(band, report.table.length));
    place.title = bandName(band);
  }
  return place;
}

/* A finished division's champion, in the title race's row: the club and its
   points in display type, the next places smaller under it. Opens the final
   table. */
function overviewChampionCard(report) {
  const rows = [...report.table].sort((a, b) => a.position - b.position);
  const [first] = rows;
  if (!first) return null;
  const band = report.league.bands.find((b) => b.tone === 'champion') || { label: 'Champions', first: 1, last: 1, tone: 'champion' };
  const card = el('div', 'overview-card overview-title overview-champion');
  card.style.setProperty('--band-color', bandColor(band, report.table.length));
  card.appendChild(overviewCardHead(t('band.Champions'), t('overview.tableFinal'), () => openDivisionView(report.league.slug, 'table', 'current')));
  const lead = el('div', 'overview-champion__lead');
  lead.append(clubButton(first, 'overview-champion__club'), el('b', 'overview-champion__points', t('overview.pointsShort', { n: num(first.points) })));
  card.appendChild(lead);
  const rest = el('ol', 'overview-champion__rest');
  for (const row of rows.slice(1, OVERVIEW_TOP_ROWS)) {
    const item = el('li', 'overview-top__row');
    item.append(placeBadge(report, row.position), clubButton(row, 'overview-race__name'),
      el('b', 'overview-top__points', t('overview.pointsShort', { n: num(row.points) })));
    rest.appendChild(item);
  }
  if (rest.children.length) card.appendChild(rest);
  return card;
}

/* A finished division's outcomes, as races: promotion (OBOS-ligaen) and
   relegation, with the clubs already through and those still in a play-off
   with their chance of it. */
function overviewOutcomes(report) {
  const slug = report.league.slug;
  return report.league.bands
    .filter((band) => band.tone === 'relegation' || (band.tone === 'top' && slug === 'obosligaen'))
    .map((band) => {
      const ranked = report.table
        .map((row) => ({ row, chance: bandChance(row, band, slug) }))
        .filter(({ chance }) => chance > 0.001)
        .sort((a, b) => b.chance - a.chance);
      return ranked.length ? { band, ranked } : null;
    })
    .concat(slug === 'eliteserien' ? overviewComingUp() : [])
    .filter(Boolean);
}

/* Beside Eliteserien's relegated clubs, the ones that take their places: OBOS-ligaen's
   promotion, once that season is over too. */
function overviewComingUp() {
  const obos = state.reports.obosligaen;
  if (!obos || obos.model.matches_remaining > 0) return [];
  return overviewOutcomes(obos).filter(({ band }) => band.tone === 'top')
    .map((entry) => ({ ...entry, report: obos }));
}

/* A race at a glance: a card in the band's own colour, a row per club with
   its chance large (and its move since the last round) and a bar under it. A
   club already through is told in words once the season is over, and greyed
   while it is still on. */
function overviewRaceCard(report, { band, ranked }, finished) {
  const slug = report.league.slug;
  const before = finished ? null : overviewBefore(report);
  const card = el('div', finished ? 'overview-card overview-race is-finished' : 'overview-card overview-race');
  card.style.setProperty('--band-color', bandColor(band, report.table.length));
  const withPlayoff = ranked.some(({ row }) => bandWithPlayoff(row, band, slug));
  const pending = finished && ranked.some(({ chance }) => chance < 0.999);
  // Another division's clubs on this page (overviewComingUp) are told apart by its name.
  const caption = report.league.slug !== state.league ? report.league.name : pending ? t('overview.inPlayoff') : !finished && withPlayoff ? t('overview.playoffIncluded') : '';
  // The card is the Races tool's (data-tool): the tool opens out of it (openTool).
  card.dataset.tool = 'races';
  const head = overviewCardHead(bandName(band), caption, (event) => openRaceLines(slug, band, event.currentTarget));
  // The race as a picture (share.js), as the title race has it.
  head.append(shareButton({
    title: () => `${bandName(band)} · ${report.league.name} ${report.league.season}`,
    image: () => shareRace(report, { band, ranked }, finished),
    className: 'overview-card__share',
  }));
  card.appendChild(head);
  const list = el('ol', 'overview-race__list');
  for (const { row, chance } of ranked.slice(0, finished ? OVERVIEW_DONE_CLUBS : OVERVIEW_RACE_CLUBS)) {
    const done = finished && chance >= 0.999;
    const item = el('li', done || chance >= RACE_SETTLED ? 'overview-race__club is-through' : 'overview-race__club');
    const value = el('span', 'overview-race__value');
    const old = rowIn(before, row);
    const change = old && chanceChange(chance, bandChance(old, band, slug), { bad: band.tone === 'relegation' });
    if (change) value.append(change);
    value.append(el('b', done ? 'overview-race__figure is-done' : 'overview-race__figure',
      done ? t(band.tone === 'relegation' ? 'overview.relegated' : 'overview.promoted') : pct(chance, chance < 0.1 ? 1 : 0)));
    item.append(clubButton(row, 'overview-race__name'), value);
    if (done) item.append(el('span', 'overview-race__final', `${ordinalShort(row.position)} · ${t('overview.pointsShort', { n: num(row.points) })}`));
    // A club already up or down needs no bar: the words say it.
    if (!done) {
      const bar = el('span', 'overview-race__bar');
      bar.style.setProperty('--p', `${Math.round(chance * 100)}%`);
      bar.setAttribute('aria-hidden', 'true');
      item.append(bar);
    }
    list.appendChild(item);
  }
  card.dataset.count = String(list.children.length);
  card.appendChild(list);
  return card;
}

/* The title race: the clubs with a chance worth showing, two at least. */
function overviewTitleRace(report) {
  const band = report.league.bands.find((b) => b.tone === 'champion') || { label: 'Champions', first: 1, last: 1, tone: 'champion' };
  const ranked = report.table
    .map((row) => ({ row, chance: row.position_probabilities[0] }))
    .sort((a, b) => b.chance - a.chance)
    .filter(({ chance }, i) => i < 2 || chance > RACE_SHOWN);
  return { band, ranked };
}

/* The title race, the row the division leads with: each contender's chance in
   display type, with its move since the last round, over one bar split between
   them, as long as its chance. The favourite's share is the title gold and the
   rest of the field one dim slate (CSS): no medal colour, since silver would
   name a second place and a second gold dulls the favourite's share. The
   field's segments are told apart by the gaps and their order, the clubs' own
   from left to right. Whatever the clubs shown leave over is the bar's bare
   track at the end. */
function overviewTitleCard(report, { band, ranked }) {
  const slug = report.league.slug;
  const before = overviewBefore(report);
  const card = el('div', 'overview-card overview-title');
  card.style.setProperty('--band-color', bandColor(band, report.table.length));
  const leaderTint = ranked[0]?.row && typeof clubAccent === 'function' ? clubAccent(ranked[0].row.team_id) : null;
  if (leaderTint) card.style.setProperty('--leader-tint', leaderTint);
  card.dataset.tool = 'races';
  const head = overviewCardHead(t('hero.race.title'), '', (event) => openRaceLines(slug, band, event.currentTarget));
  // The title race as a picture (share.js), or the overview's link, at the
  // head's right.
  head.append(shareButton({
    title: () => `${t('hero.race.title')} · ${report.league.name} ${report.league.season}`,
    image: () => shareTitleRace(report),
    className: 'overview-card__share',
  }));
  card.appendChild(head);
  const shown = ranked.slice(0, OVERVIEW_TITLE_CLUBS);
  const clubs = el('ol', 'overview-title__clubs');
  clubs.dataset.count = String(shown.length);
  const bar = el('div', 'overview-title__bar');
  bar.setAttribute('aria-hidden', 'true');
  shown.forEach(({ row, chance }) => {
    const item = el('li', 'overview-title__club');
    const value = el('span', 'overview-title__value');
    value.append(el('b', 'overview-title__figure', pct(chance, 1)));
    const old = rowIn(before, row);
    const change = old && chanceChange(chance, old.position_probabilities[0], { digits: 1 });
    if (change) value.append(change);
    item.append(value, clubButton(row, 'overview-race__name'));
    clubs.appendChild(item);
    const segment = el('span', 'overview-title__seg');
    segment.style.flex = String(Math.max(chance, 0.002));
    bar.appendChild(segment);
  });
  const rest = 1 - shown.reduce((sum, { chance }) => sum + chance, 0);
  if (rest > 0.005) {
    const segment = el('span', 'overview-title__seg is-rest');
    segment.style.flex = String(rest);
    bar.appendChild(segment);
  }
  card.append(clubs, bar);
  return card;
}

/* What a fixture decides, one line per club with a stake in it: its biggest
   band (for the line's colour mark), and the sentence, its chance with a win
   and with a defeat; the home side first. */
function stakeSentences(report, fixture) {
  const best = new Map();
  for (const stake of stakesForFixture([...(report.next_stakes || []), ...(report.high_stakes || [])], fixture.match_id)) {
    const id = String(stake.team_id);
    if (!best.has(id) || stake.swing > best.get(id).swing) best.set(id, stake);
  }
  return [fixture.home_id, fixture.away_id].map((id) => best.get(String(id))).filter(Boolean).map((stake) => {
    const band = { label: stake.band_label, first: stake.band_first, last: stake.band_last, tone: stake.band_tone };
    const relegation = stake.band_tone === 'relegation';
    return {
      band,
      teamId: String(stake.team_id),
      win: pct(relegation ? stake.p_unfavourable : stake.p_favourable, 0),
      loss: pct(relegation ? stake.p_favourable : stake.p_unfavourable, 0),
      text: t('overview.stake', {
        band: bandEdgeName(band),
        team: stake.team,
        win: pct(relegation ? stake.p_unfavourable : stake.p_favourable, 0),
        loss: pct(relegation ? stake.p_favourable : stake.p_unfavourable, 0),
      }),
    };
  });
}

/* One side of the match of the week's board: the club's crest large over its
   name (one button, opening the club), and a line under it. */
function matchSide(row, sub, className) {
  const side = el('div', `overview-match__side ${className}`);
  const button = el('button', 'overview-match__club');
  button.type = 'button';
  const crest = teamLogo(row.team_id, row.team, true);
  if (crest) button.appendChild(crest);
  button.appendChild(el('span', 'overview-match__name', row.team));
  button.addEventListener('click', () => openTeamView(row.team_id, row.team));
  side.appendChild(button);
  if (sub) side.appendChild(el('span', 'overview-match__sub', sub));
  return side;
}

/* The match of the week, the one Kamper's hero shows (`weekMatch`, the week
   the matches view opens on), as a scoreboard: each club's crest large over
   its name, the kick-off time between them before the match and the score
   after (the loser then steps back), the odds bar under the board before it
   and each side's chance as it stood before the match under it after; then what the match decides or did, a line per club marked in
   its band's colour. While the week's eve loads, the live report's pick. */
function overviewMatch(report, week = null, { onOpen } = {}) {
  let pick = weekMatch(report, week);
  if (week != null && pick === undefined) {
    // While the selected week's eve snapshot loads, pick synchronously from
    // that week's own matches so switching weeks updates immediately.
    const { timeline, weeks, byWeek, index } = matchesTimeline(report, week);
    if (timeline.length) {
      const items = byWeek.get(weeks[index]) || [];
      const wFixtures = items.filter((item) => !item.played).map((item) => item.match);
      const wResults = items.filter((item) => item.played).map((item) => item.match);
      if (wFixtures.length) pick = { fixture: pickFixture(report, wFixtures) };
      else if (wResults.length) pick = { result: wResults.map((m) => scoreResult(report, m, null)).reduce((a, b) => (b.score > a.score ? b : a)) };
    }
  }
  const fixture = pick?.fixture || (pick === undefined ? overviewKeyMatch(report) : null);
  const result = pick?.result || null;
  const match = fixture || result?.match;
  if (!match) return null;
  const block = el('div', `overview-card overview-match${result ? ' is-played' : ''}`);
  if (typeof matchKits === 'function') {
    const kits = matchKits(match.home_id, match.away_id);
    if (kits.home) block.style.setProperty('--home-tint', kits.home);
    if (kits.away) block.style.setProperty('--away-tint', kits.away);
  }
  const openAction = onOpen === undefined
    ? () => (typeof openMatchView === 'function' && match.match_id ? openMatchView(match.match_id, block) : openDivisionView(report.league.slug, 'matches'))
    : onOpen;
  if (typeof linkToMatch === 'function') linkToMatch(block, match.match_id);
  const head = overviewCardHead(t('hero.match.title'), formatDate(match.date), openAction);
  const chevron = el('span', 'overview-match__chevron');
  chevron.appendChild(uiIcon('chevron-right', 15));
  chevron.setAttribute('aria-hidden', 'true');
  head.appendChild(chevron);
  block.appendChild(head);
  const home = { team_id: match.home_id, team: match.home };
  const away = { team_id: match.away_id, team: match.away };
  const body = el('div', 'overview-match__body');
  const board = el('div', 'overview-match__board');
  const notes = [];
  if (fixture) {
    board.append(
      matchSide(home, null, 'is-home'),
      el('b', 'overview-match__time', fixture.time || '–'),
      matchSide(away, null, 'is-away'));
    body.append(board, oddsBar(fixture.home, fixture.away, fixture));
    notes.push(...stakeSentences(report, fixture));
  } else {
    const hero = resultHero(report, result);
    const diff = match.home_goals - match.away_goals;
    if (diff > 0) block.classList.add('is-home-win');
    else if (diff < 0) block.classList.add('is-away-win');
    // The dash in a span of its own: the figure type's tight tracking pressed it against the goals.
    const center = el('div', 'overview-match__center');
    const score = el('b', 'overview-match__score', String(match.home_goals));
    score.append(el('span', 'overview-match__dash', '–'), String(match.away_goals));
    center.appendChild(score);
    if (match.xg) {
      const xg = el('span', 'overview-match__xg', `xG ${num(match.xg[0], 1)}–${num(match.xg[1], 1)}`);
      xg.title = t('played.xgHint');
      center.appendChild(xg);
    }
    board.append(
      matchSide(home, hero.items[0].sub, `is-home${diff < 0 ? ' is-lost' : ''}`),
      center,
      matchSide(away, hero.items[2].sub, `is-away${diff > 0 ? ' is-lost' : ''}`));
    body.append(board);
    if (hero.note) notes.push({ band: result.shift?.move >= 0.02 ? result.shift.band : null, text: hero.note });
  }
  block.appendChild(body);
  if (notes.length) {
    const list = el('ul', 'overview-match__notes');
    for (const { band, text } of notes) {
      const item = el('li', 'overview-match__note', text);
      if (band) item.style.setProperty('--mark', bandColor(band, report.table.length));
      list.appendChild(item);
    }
    block.appendChild(list);
  }
  return block;
}

/* The climber and the faller over the last five matches, each under its own
   label, its rating change in the table's arrow (`trendArrowSVG`, the table's
   cuts and colours) and its rating before and after. It opens the ladder. */
function overviewMovers(report) {
  const movers = heroMovers(report);
  if (!movers) return null;
  const card = el('div', 'overview-card overview-race overview-movers');
  // The card is the Ladder's (data-tool): the Ladder opens out of it (openCardView).
  card.dataset.tool = 'ladder';
  card.appendChild(overviewCardHead(t('overview.moversTitle'), t('overview.moversCaption'), (event) => {
    showDivision(report.league.slug);
    openCardView('ladder', event.currentTarget);
  }));
  const list = el('ol', 'overview-race__list');
  for (const item of movers.items) {
    const li = el('li', 'overview-race__club overview-movers__club');
    const { direction } = trendDegree(item.change, TREND_CUTS);
    const value = el('span', `overview-race__value overview-movers__value rating-trend--${direction}`);
    const arrow = el('span', 'overview-change__arrow');
    arrow.innerHTML = trendArrowSVG(direction);
    arrow.setAttribute('aria-hidden', 'true');
    value.append(arrow, el('b', 'overview-race__figure', num(Math.abs(Math.round(item.change)))));
    value.setAttribute('aria-label', signed(item.change));
    li.append(
      el('span', 'overview-movers__label', t(item.tone === 'up' ? 'overview.climber' : 'overview.faller')),
      clubButton(item.row, 'overview-race__name'), value,
      el('span', 'overview-race__sub', t('overview.ratingFrom', { range: item.sub })));
    list.appendChild(li);
  }
  card.appendChild(list);
  return card;
}

/* Compact live standings snapshot for Overview: top 6 and bottom 3 clubs when
   paired beside Match of the Week, or all clubs split across two balanced
   columns when finished (solo full-width). Each row opens the club page. */
function overviewStandingsCard(report, { full = false } = {}) {
  const slug = report.league.slug;
  const live = report.model.matches_remaining > 0;
  const preseason = live && report.table.length > 0 && report.table.every((r) => r.played === 0);
  const rows = preseason
    ? [...report.table].sort((a, b) => (b.expected_points ?? 0) - (a.expected_points ?? 0) || b.rating - a.rating)
    : [...report.table].sort((a, b) => a.position - b.position);
  if (!rows.length) return null;
  const targetTableView = preseason ? 'prediction' : undefined;
  const card = el('div', 'overview-card overview-standings');
  const caption = full ? t('overview.tableFinal')
    : preseason ? t('overview.standingsPreseason')
    : live ? t('overview.standingsCaption') : t('overview.tableFinal');
  const head = overviewCardHead(t('tab.table'), caption, () => openDivisionView(slug, 'table', targetTableView));
  const fullBtn = setArrowLabel(el('button', 'overview-card__action'), t('overview.fullTable'), 14);
  fullBtn.type = 'button';
  fullBtn.addEventListener('click', () => openDivisionView(slug, 'table', targetTableView));
  head.append(fullBtn);
  card.appendChild(head);

  const buildTable = (list) => {
    const table = el('table', `overview-standings__table${preseason ? ' is-preseason' : ''}`);
    const thead = el('thead');
    const hr = el('tr');
    if (preseason) {
      hr.append(
        el('th', 'overview-standings__pos', '#'),
        el('th', 'overview-standings__club', t('table.col.club')),
        el('th', 'overview-standings__num', t('table.col.ratingShort')),
        el('th', 'overview-standings__num', t('th.expected_pointsShort')),
        el('th', 'overview-standings__num', slug === 'obosligaen' ? t('th.up.obos') : t('th.up.es')),
      );
    } else {
      hr.append(
        el('th', 'overview-standings__pos', '#'),
        el('th', 'overview-standings__club', t('table.col.club')),
        el('th', 'overview-standings__num', t('th.played')),
        el('th', 'overview-standings__num', t('th.points')),
        el('th', 'overview-standings__num', live ? t('th.expected_pointsShort') : t('th.goal_difference')),
      );
    }
    thead.appendChild(hr);
    table.appendChild(thead);

    const tbody = el('tbody');
    const topBand = report.league.bands.find((b) => b.tone === 'top');
    for (const row of list) {
      if (!row) {
        const gap = el('tr', 'overview-standings__gap');
        const td = el('td', '', '···');
        td.colSpan = 5;
        gap.appendChild(td);
        tbody.appendChild(gap);
        continue;
      }
      const tr = el('tr', 'overview-standings__row');
      const rank = preseason ? rows.indexOf(row) + 1 : row.position;
      const posCell = el('td', 'overview-standings__pos');
      posCell.appendChild(placeBadge(report, rank));
      const clubCell = el('td', 'overview-standings__club');
      clubCell.appendChild(clubButton(row, 'overview-race__name'));
      if (preseason) {
        const ratingCell = el('td', 'overview-standings__num overview-standings__muted', num(Math.round(row.rating)));
        const xpCell = el('td', 'overview-standings__num overview-standings__pts', num(row.expected_points, 0));
        const upChance = slug === 'obosligaen' && topBand ? bandChance(row, topBand, slug) : (row.position_probabilities?.[0] ?? 0);
        const upCell = el('td', 'overview-standings__num overview-standings__muted', upChance >= 0.005 ? pct(upChance, upChance < 0.1 ? 1 : 0) : '–');
        tr.append(posCell, clubCell, ratingCell, xpCell, upCell);
      } else {
        const playedCell = el('td', 'overview-standings__num overview-standings__muted', num(row.played));
        const ptsCell = el('td', 'overview-standings__num overview-standings__pts', num(row.points));
        const extraVal = live && row.expected_points != null
          ? num(row.expected_points, 0)
          : signed(row.goal_difference);
        const extraCell = el('td', 'overview-standings__num overview-standings__muted', extraVal);
        tr.append(posCell, clubCell, playedCell, ptsCell, extraCell);
      }
      tbody.appendChild(tr);
    }
    table.appendChild(tbody);
    return table;
  };

  if (full && rows.length > 8) {
    const mid = Math.ceil(rows.length / 2);
    const cols = el('div', 'overview-standings__cols');
    cols.append(buildTable(rows.slice(0, mid)), buildTable(rows.slice(mid)));
    card.appendChild(cols);
  } else {
    const split = rows.length > 9;
    const shown = split ? [...rows.slice(0, 6), null, ...rows.slice(-3)] : rows;
    card.appendChild(buildTable(shown));
  }
  return card;
}

let overviewSwapDir = 0;

/* Top bar on Overview: inline division switch (Eliteserien | OBOS-ligaen). */
function overviewTopBar(activeReport) {
  const bar = [];
  const nav = el('div', 'overview-div-switch');
  nav.setAttribute('role', 'group');
  nav.setAttribute('aria-label', t('hero.changeDivision'));
  for (const slug of OVERVIEW_DIVISIONS) {
    const rep = state.reports[slug];
    if (!rep) continue;
    const btn = el('button', 'overview-div-switch__btn');
    btn.type = 'button';
    btn.dataset.tier = slug === 'eliteserien' ? '1' : '2';
    btn.setAttribute('aria-pressed', String(slug === activeReport.league.slug));
    const round = overviewRound(rep);
    const live = rep.model.matches_remaining > 0;
    const sub = live ? (round ? t('overview.round', round) : t('overview.preseason')) : t('overview.finished');
    btn.append(el('span', 'overview-div-switch__name', rep.league.name), el('span', 'overview-div-switch__sub', sub));
    btn.addEventListener('click', () => {
      if (state.league === slug) return;
      overviewSwapDir = OVERVIEW_DIVISIONS.indexOf(slug) > OVERVIEW_DIVISIONS.indexOf(state.league) ? 1 : -1;
      showDivision(slug);
      renderOverview();
    });
    nav.appendChild(btn);
  }
  // One division (a season drawn up before the other's): nothing to switch between.
  if (nav.children.length > 1) bar.push(nav);
  // The club card below says the rest; without a club, the way to one.
  if (typeof getFavoriteClub === 'function' && !getFavoriteClub()) {
    const pick = el('button', 'overview-fav-pill');
    pick.type = 'button';
    pick.setAttribute('aria-haspopup', 'true');
    pick.innerHTML = STAR_ICON;
    pick.appendChild(el('span', '', t('fav.start')));
    pick.addEventListener('click', () => openFavoritePicker(pick));
    bar.push(pick);
  }
  return bar;
}

/* The club the reader follows, first on the page: where it stands and what the last round did to its
   season (clubAnswer), its next match, and the results elsewhere in the coming round that would help it
   most (`round_watch`). A finished season gives way to what the model expects of the next one. Null
   without a club, or in a season it does not play in these divisions. */
function overviewMyClub() {
  const favId = typeof getFavoriteClub === 'function' ? getFavoriteClub() : null;
  if (!favId) return null;
  const report = Object.values(state.reports || {}).find((one) => one.table.some((row) => String(row.team_id) === String(favId)));
  if (!report) return null;
  const row = report.table.find((one) => String(one.team_id) === String(favId));
  const live = report.model.matches_remaining > 0;
  const card = el('div', 'overview-card overview-mine');
  card.setAttribute('role', 'group');
  card.setAttribute('aria-label', t('fav.label'));
  const tint = typeof clubAccent === 'function' ? clubAccent(favId) : null;
  if (tint) card.style.setProperty('--club-tint', tint);

  const head = el('div', 'overview-mine__head');
  const club = el('button', 'overview-mine__club');
  club.type = 'button';
  const crest = teamLogo(row.team_id, row.team, true);
  if (crest) club.appendChild(crest);
  const names = el('span', 'overview-mine__names');
  const slug = report.league.slug;
  names.append(el('span', 'overview-mine__name', row.team), el('span', 'overview-mine__place', isPreseason(report)
    ? report.league.name : t('mine.place', { pos: num(row.position), points: num(row.points), league: report.league.name })));
  club.append(names, uiIcon('chevron-right', 16));
  club.addEventListener('click', () => { showDivision(report.league.slug); openTeamView(row.team_id, row.team); });
  head.appendChild(club);
  card.appendChild(head);
  // A finished season's place and points stand in the head: what is left to say is the rating, and next season.
  const said = clubAnswer(row, report, live ? overviewBefore(report) : null);
  const answer = live ? answerNode(said) : el('p', 'answer', said?.more || '');
  if (answer) card.appendChild(answer);
  if (live && report.model.place_points) {
    const link = setArrowLabel(el('button', 'overview-card__action overview-mine__points'), `${t('mine.points')} →`, 14);
    link.type = 'button';
    link.addEventListener('click', () => { state.pointsClub = null; showDivision(slug); openTool('points'); });
    answer.append(' ', link);
  }

  const cols = el('div', 'overview-mine__cols');
  const column = (title) => {
    const box = el('div', 'overview-mine__col');
    box.appendChild(el('h3', 'overview-mine__label', title));
    cols.appendChild(box);
    return box;
  };
  const mine = (match) => String(match.home_id) === String(favId) || String(match.away_id) === String(favId);
  const next = [...(report.fixtures || [])].filter(mine).sort((a, b) => String(a.date).localeCompare(String(b.date)))[0];
  if (next) {
    const box = column(t('team.nextMatch'));
    box.appendChild(teamMatchRow(next, favId, report, buildRatingChanges(state.careers)));
    const stake = stakeSentences(report, next).find(({ teamId }) => teamId === String(favId));
    if (stake) {
      box.appendChild(el('p', 'overview-mine__note', t(stake.band.tone === 'relegation' ? 'mine.stakeDown' : 'mine.stake',
        { win: stake.win, loss: stake.loss, race: slug === 'obosligaen' && stake.band.tone === 'top' ? t('mine.straightUp') : answerBandWord(stake.band, slug) })));
    }
  }
  // Only what the reader would notice, and never a better chance of the relegation play-off as good news.
  const watch = (report.round_watch || []).filter((entry) => String(entry.team_id) === String(favId)
    && !(entry.band_tone === 'playoff' && entry.band_first > report.table.length / 2)
    && Math.abs(entry.p_helps - entry.p_baseline) >= MINE_NOTICE);
  if (watch.length) {
    const box = column(t('mine.cheer'));
    const list = el('ul', 'overview-mine__cheer');
    for (const entry of watch) {
      const item = el('li');
      const button = el('button', 'overview-mine__result');
      button.type = 'button';
      const band = { label: entry.band_label, first: entry.band_first, last: entry.band_last, tone: entry.band_tone };
      const side = entry.helps === 'home' ? entry.home : entry.helps === 'away' ? entry.away : null;
      const race = bandEdgeName(band);
      const effect = el('span', 'overview-mine__effect', race);
      effect.append(chanceChange(entry.p_helps, entry.p_baseline, { bad: entry.band_tone === 'relegation', say: 'mine.effect', words: { race } }));
      button.append(
        el('span', 'overview-mine__want', side ? t('mine.win', { team: side, other: entry.helps === 'home' ? entry.away : entry.home }) : t('mine.draw', { home: entry.home, away: entry.away })),
        effect);
      button.addEventListener('click', () => { showDivision(report.league.slug); openMatchView(entry.match_id, card); });
      item.appendChild(button);
      list.appendChild(item);
    }
    box.appendChild(list);
  }
  if (!live && !state.asof) fillMyClubNext(answer, favId, report);
  if (cols.childNodes.length) card.appendChild(cols);
  return card;
}

/* After the season: the club's next one as the model sees it, once its report is in. */
function fillMyClubNext(node, favId, report) {
  const following = (report.league.seasons || []).map(Number).find((season) => season > Number(report.league.season));
  if (!following || Number(report.league.season) !== Number(report.league.current_season)) return;
  nextSeasonReport(following).then((next) => {
    const row = next?.table.find((one) => String(one.team_id) === String(favId));
    const answer = row ? clubAnswer(row, next) : null;
    if (!answer) return;
    // The sentence goes on after "Next season:", so a word it opens on is not capitalised.
    const says = answer.main.charAt(0).toLowerCase() + answer.main.slice(1);
    node.prepend(el('b', 'answer__main', t('mine.next', { answer: says })), ` ${answer.more} `);
  });
}

/* Quick-pick alphabetical club crest strip at the top of Overview for all
   visitors: 1-click shortcut directly to every club page in the active division. */
function overviewClubStrip(report, { activeTeamId = null } = {}) {
  if (!report?.table?.length) return null;
  const nav = el('nav', 'overview-clubs');
  nav.setAttribute('aria-label', t('overview.clubStripLabel'));
  const activeId = activeTeamId != null ? String(activeTeamId) : null;
  const clubs = [...report.table].sort((a, b) => a.team.localeCompare(b.team, localeDate()));
  for (const row of clubs) {
    const isCurrent = activeId && String(row.team_id) === activeId;
    const isFav = typeof isFavoriteClub === 'function' && isFavoriteClub(row.team_id);
    const btn = el('button', `overview-clubs__btn${isCurrent ? ' is-current' : ''}${isFav ? ' is-fav' : ''}`);
    btn.type = 'button';
    btn.setAttribute('aria-label', row.team);
    btn.setAttribute('aria-pressed', String(Boolean(isCurrent)));
    if (isCurrent) btn.setAttribute('aria-current', 'page');
    const crest = teamLogo(row.team_id, row.team, true);
    if (crest) {
      crest.alt = '';
      crest.setAttribute('aria-hidden', 'true');
      btn.appendChild(crest);
    }
    attachTip(btn, row.played > 0
      ? `<b>${esc(row.team)}</b> · ${rankText(row.position)} · ${num(Math.round(row.rating))}`
      : `<b>${esc(row.team)}</b> · ${t('table.col.ratingShort')} ${num(Math.round(row.rating))}`);
    btn.addEventListener('click', () => openTeamView(row.team_id, row.team));
    nav.appendChild(btn);
  }
  // On a phone the strip scrolls: bring the club whose page this is into the middle
  // of it once it is on the page, or Viking's crest is marked out of sight.
  if (activeId) {
    requestAnimationFrame(() => {
      const current = nav.querySelector('.is-current');
      if (!current || nav.scrollWidth <= nav.clientWidth) return;
      const box = current.getBoundingClientRect();
      const strip = nav.getBoundingClientRect();
      nav.scrollLeft += box.left - strip.left - (strip.width - box.width) / 2;
    });
  }
  return nav;
}

function overviewDivision(report) {
  const live = report.model.matches_remaining > 0;
  const group = el('div', 'overview__division');

  // Row 1: Title race (or Champion) paired directly beside the other open races
  // in one balanced bento row (eliminating the 600px dead void in Gullkampen).
  const lead = live ? overviewTitleCard(report, overviewTitleRace(report)) : overviewChampionCard(report);
  const races = live ? overviewRaces(report) : overviewOutcomes(report);
  const topCards = [];
  if (lead) topCards.push(lead);
  const raceCards = races.map((entry) => overviewRaceCard(entry.report || report, entry, !live));
  if (lead || raceCards.length) {
    const row = el('div', 'overview__top-row');
    row.dataset.count = String((lead ? 1 : 0) + raceCards.length);
    if (lead) row.appendChild(lead);
    if (raceCards.length) {
      const secWrap = el('div', 'overview__secondary-races');
      const track = el('div', 'overview__races-track');
      for (const card of raceCards) track.appendChild(card);
      secWrap.appendChild(track);
      if (raceCards.length > 1) {
        const dots = el('div', 'overview__races-dots');
        dots.setAttribute('aria-hidden', 'true');
        const dotEls = raceCards.map((_, i) => {
          const d = el('span', `overview__races-dot${i === 0 ? ' is-active' : ''}`);
          dots.appendChild(d);
          return d;
        });
        track.addEventListener('scroll', () => {
          const w = track.clientWidth || 1;
          const idx = Math.max(0, Math.min(dotEls.length - 1, Math.round(track.scrollLeft / w)));
          dotEls.forEach((d, i) => d.classList.toggle('is-active', i === idx));
        }, { passive: true });
        secWrap.appendChild(dots);
      }
      row.appendChild(secWrap);
    }
    group.appendChild(row);
  }

  // Row 2: Standings snapshot beside Match of the Week + Movers when live
  // (matching heights to the pixel), or full-width 2-column final table when finished.
  const match = live ? overviewMatch(report) : null;
  const movers = live ? overviewMovers(report) : null;
  const hasSide = Boolean(match || movers);
  const standings = overviewStandingsCard(report, { full: !hasSide });
  if (standings || hasSide) {
    const main = el('div', 'overview__main');
    if (standings) main.appendChild(standings);
    if (hasSide) {
      const side = el('div', 'overview__side');
      if (match) side.appendChild(match);
      if (movers) side.appendChild(movers);
      main.appendChild(side);
    }
    group.appendChild(main);
  }
  return group;
}

/* A tile that leads on: its name in the accent colour, a fact from behind it
   and an arrow. */
function overviewTile(title, fact, go, className = '') {
  const button = el('button', `overview-link ${className}`.trim());
  button.type = 'button';
  const text = el('span', 'overview-link__text');
  text.append(el('span', 'overview-link__title', title));
  if (fact) text.append(el('span', 'overview-link__fact', fact));
  const arrow = el('span', 'overview-link__arrow');
  arrow.appendChild(uiIcon('arrow-right', 15));
  arrow.setAttribute('aria-hidden', 'true');
  button.append(text, arrow);
  button.addEventListener('click', go);
  return button;
}

/* The way on from a division: its table (who tops it) and its matches (when
   the next round starts and how many it has), two tiles across the width. */
function overviewDivisionLinks(report, round) {
  const slug = report.league.slug;
  const leader = [...report.table].sort((a, b) => a.position - b.position)[0];
  const remaining = report.model.matches_remaining;
  const upcoming = [...(report.fixtures || [])]
    .sort((a, b) => `${a.date} ${a.time || ''}`.localeCompare(`${b.date} ${b.time || ''}`));
  let matchesFact = t('overview.matchesDone');
  if (remaining > 0 && upcoming.length) {
    const week = isoWeek(upcoming[0].date);
    const count = upcoming.filter((fixture) => isoWeek(fixture.date) === week).length;
    matchesFact = t(count === 1 ? 'overview.nextOne' : 'overview.next', { date: formatDate(upcoming[0].date), n: num(count) });
  }
  const links = el('nav', 'overview__links');
  links.setAttribute('aria-label', report.league.name);
  links.append(
    overviewTile(t('tab.table'),
      remaining === 0 ? t('overview.tableFinal')
        : round && leader ? t('overview.tableFact', { team: leader.team, points: num(leader.points) }) : t('overview.tableFresh'),
      () => openDivisionView(slug, 'table')),
    overviewTile(t('tab.matches'), matchesFact, () => openDivisionView(slug, 'matches')));
  return links;
}

/* Predict on the Overview, for people who already play: the round last scored and the next one, with
   how much of it is tipped. Nothing is fetched (not even the game's scripts) unless this browser holds a
   Predict session, and the answer is kept for ten minutes: three small reads, no more. */
const PREDICT_CARD_FILES = ['/elo-curve.js', '/predict-core.js', '/predict-util.js', '/predict-api.js'];
const PREDICT_CARD_KEY = 'predict.card';
/* The answer, kept for ten minutes in this tab's session storage (a reload or a second visit to the Overview costs no
   reads), under the player's id so another player in the same tab never sees it. */
function predictCardKept() {
  try {
    const kept = JSON.parse(sessionStorage.getItem(PREDICT_CARD_KEY) || 'null');
    return kept && Date.now() - kept.at < 600000 ? kept : null;
  } catch { return null; }
}
function predictCardKeep(uid, data) {
  try { sessionStorage.setItem(PREDICT_CARD_KEY, JSON.stringify({ at: Date.now(), uid, data })); } catch { /* storage blocked: it is asked again */ }
}

function hasPredictSession() {
  try {
    for (let i = 0; i < localStorage.length; i += 1) if (localStorage.key(i).startsWith('predict.session')) return true;
  } catch { /* storage blocked: no card */ }
  return false;
}

async function loadOverviewPredict() {
  await predictScriptsInOrder(PREDICT_CARD_FILES);
  const client = createClient({ config: predictConfig() });
  if (!client.uid) return null;
  const kept = predictCardKept();
  if (kept && kept.uid === client.uid) return kept.data;
  let league = 'eliteserien';
  try { if (['eliteserien', 'obosligaen'].includes(localStorage.getItem('predict.league'))) league = localStorage.getItem('predict.league'); } catch { /* the default */ }
  const [index, stats] = await Promise.all([client.get('meta/rounds'), client.get(`stats/${client.uid}`)]);
  if (!index) return null;
  const nowMs = client.serverNow();
  const rounds = (index.rounds || []).filter((r) => r.league === league).sort((a, b) => a.round - b.round);
  rounds.forEach((r) => { r.kicks = r.ks; });
  // The round the game itself opens on (a round with one match put off for weeks is not it).
  const current = rounds.length ? rounds[currentRoundIndex(rounds, nowMs)] : null;
  // A round with some matches played and others still ahead ('partial') still has matches to tip.
  const currentStatus = current ? roundStatus(current, nowMs) : null;
  const upcoming = current && ['open', 'future', 'partial'].includes(currentStatus) ? current : null;
  const data = { next: null, last: null, season: null, place: null };
  // This season in the game's division, from the stats already read: totals, best round, rounds ahead of the model.
  const series = seasonSeries(stats, index.season, league);
  const high = seasonHighlights(series);
  if (high) {
    data.season = { season: index.season, league, name: state.reports?.[league]?.league?.name, pts: series.reduce((sum, r) => sum + r.pts, 0), acc: series[series.length - 1].acc,
      rounds: high.rounds, best: { round: high.best.round, pts: high.best.pts }, beat: high.beat };
  }
  const open = Boolean(upcoming) && upcoming.opens.getTime() <= nowMs;
  // The open round's entry and, for a player with a season, the season board (your place): side by side.
  const [entry, board, own] = await Promise.all([
    open ? client.get(`entries/${client.uid}/rounds/${upcoming.key}`).catch(() => null) : null,
    data.season ? client.get(`boards/season_${index.season}_${league}`).catch(() => null) : null,
    data.season ? uidHash(client.uid) : null,
  ]);
  if (upcoming) {
    const done = Object.keys((entry && entry.p) || {}).length;
    const nextKick = currentStatus === 'partial' ? Math.min(...(upcoming.kicks || []).map((k) => k.getTime()).filter((k) => k > nowMs)) : null;
    data.next = { round: upcoming.round, open, done, total: upcoming.n, when: Number.isFinite(nextKick) ? nextKick : (open ? upcoming.closes : upcoming.opens).getTime() };
  }
  if (board && data.season) {
    // Your place among people (the model and the crowd take none); past the board's rows, or with a
    // hidden name, the share of players ahead of you from its percentile table.
    const row = (board.rows || []).find((r) => r.kind === 'player' && r.u === own);
    const players = Number(board.players) || 0;
    if (row) data.place = { place: humanRanks(board.rows).get(row), players };
    else {
      const beat = beatShare(board.pct, data.season.pts, board.players);
      if (beat !== null) data.place = { top: Math.max(1, 100 - beat), players };
    }
  }
  let latest = null;
  for (const [key, row] of Object.entries((stats && stats.rounds) || {})) {
    const [season, slug, round] = key.split('_');
    if (slug !== league || !(row.n > 0) || Number(season) !== index.season) continue;
    if (!latest || Number(round) > latest.round) latest = { round: Number(round), pts: 10 * (row.n - row.b), acc: 100 * (1 - row.b / row.n / 2) };
  }
  data.last = latest;
  // Scored in any round, any season: a player, not a newcomer with a session from one visit.
  data.played = Object.keys((stats && stats.rounds) || {}).length > 0;
  const answer = data.next || data.last || data.season ? data : null;
  predictCardKeep(client.uid, answer);
  return answer;
}

/* The invite: Predict on the Overview for a browser with no session, so nobody signed in is ever asked to
   play (a session exists from the first pick, or the first Google sign-in). Built from the season report alone, so it fetches nothing: the next round of
   the division the game opens on, and that round's hardest match to call with the model's odds, as a
   question. Its × rests it for two weeks in this browser. */
const PREDICT_INVITE_REST_KEY = 'predict.invite.rest';
const PREDICT_INVITE_REST_MS = 14 * 86400000;

/* The round a newcomer would tip next, from a division's unplayed fixtures: the earliest round with a
   kick-off still ahead (a lone match or two put off from an earlier round gives way to a full round
   after it), how many of its matches are ahead, when the first is and the round opens (a week before),
   and the closest call among them (the smallest top chance). Kick-offs are Norwegian time, read as
   CET: an hour out in summer, which no line here shows. */
function predictInviteRound(fixtures, nowMs) {
  const kick = (f) => Date.parse(`${f.date}T${f.time || '12:00'}:00+01:00`);
  const ahead = (fixtures || []).filter((f) => Number.isFinite(f.round) && kick(f) > nowMs);
  if (!ahead.length) return null;
  const rounds = new Map();
  for (const f of ahead) rounds.set(f.round, [...(rounds.get(f.round) || []), f]);
  const first = (list) => Math.min(...list.map(kick));
  const ordered = [...rounds.values()].sort((a, b) => first(a) - first(b));
  const matches = ordered.find((list) => list.length >= 3) || ordered[0];
  const top = (f) => Math.max(f.home_win, f.draw, f.away_win);
  const pick = [...matches].sort((a, b) => top(a) - top(b) || kick(a) - kick(b))[0];
  const start = first(matches);
  const date = matches.map((f) => f.date).sort()[0];
  return { round: matches[0].round, n: matches.length, date, start, opens: start - 7 * 86400000, pick };
}

/* spanParts' rule (predict-util.js), for the pages that have not loaded the game. */
function predictSpanParts(ms) {
  const minutes = Math.floor(Math.abs(ms) / 60000);
  if (minutes < 1) return { unit: 'now', n: 0 };
  if (minutes < 60) return { unit: 'minute', n: minutes };
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return { unit: 'hour', n: hours };
  const days = Math.floor(hours / 24);
  if (days < 14) return { unit: 'day', n: days };
  return { unit: 'week', n: Math.floor(days / 7) };
}

/* A span in full words, never "2 d": "2 dager og 4 timer" under three days, else one unit. */
function predictSpanLong(ms) {
  // predict-util.js (spanParts) loads with the game; the invite and the Matches sidebar run without it.
  const { unit, n } = typeof spanParts === 'function' ? spanParts(ms) : predictSpanParts(ms);
  if (unit === 'now') return t('overview.predict.span.now');
  const words = (u, k) => t(`overview.predict.span.${u}${k === 1 ? '1' : ''}`, { n: k });
  const hours = Math.floor(Math.abs(ms) / 3600000) - n * 24;
  return unit === 'day' && n < 3 && hours > 0 ? t('overview.predict.span.and', { a: words('day', n), b: words('hour', hours) }) : words(unit, n);
}

/* A date written out: "lørdag 28. november". */
function predictLongDate(iso) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString(localeDate(), { weekday: 'long', day: 'numeric', month: 'long' });
}

/* The card's pill: its words and an arrow drawn as an icon (a text arrow sits off the line in Archivo). */
function predictPill(text) {
  const pill = el('span', 'overview-predict__cta');
  const icon = svgEl('svg', { viewBox: '0 0 16 16', 'aria-hidden': 'true', fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
  icon.append(svgEl('path', { d: 'M3 8h10M9 4l4 4-4 4' }));
  pill.append(el('span', '', text), icon);
  return pill;
}

function predictInviteResting() {
  try { return Date.now() - Number(localStorage.getItem(PREDICT_INVITE_REST_KEY) || 0) < PREDICT_INVITE_REST_MS; } catch { return false; }
}

/* Fills `card` with the invite and says whether there was a round to invite to (none between seasons). */
function fillPredictInvite(card, nowMs = Date.now()) {
  let stored = null;
  try { stored = localStorage.getItem('predict.league'); } catch { /* the default */ }
  const slugs = [...new Set([stored, ...OVERVIEW_DIVISIONS].filter((slug) => OVERVIEW_DIVISIONS.includes(slug)))];
  let next = null;
  for (const slug of slugs) {
    next = state.reports[slug] ? predictInviteRound(state.reports[slug].fixtures, nowMs) : null;
    if (next) break;
  }
  if (!next) return false;
  card.classList.add('overview-predict--invite');
  card.dataset.state = 'invite';
  const head = overviewCardHead(t('overview.predict.title'), null, () => openPredict('overview'));
  const rest = el('button', 'overview-predict__rest');
  rest.appendChild(uiIcon('close', 14));
  rest.type = 'button';
  rest.setAttribute('aria-label', t('overview.predict.rest'));
  rest.title = t('overview.predict.rest');
  rest.addEventListener('click', () => {
    try { localStorage.setItem(PREDICT_INVITE_REST_KEY, String(Date.now())); } catch { /* storage blocked: gone until the next visit */ }
    card.remove();
  });
  head.append(rest);

  const body = el('div', 'overview-predict__body');
  body.append(el('p', 'overview-predict__headline', t('overview.predict.inviteTitle')),
    el('p', 'overview-predict__pitch', t('overview.predict.invitePitch')));

  const { pick } = next;
  const teaser = el('div', 'overview-predict__teaser');
  teaser.append(el('span', 'overview-predict__round', t('overview.predict.closest', { round: next.round })));
  const pair = el('div', 'overview-predict__pair');
  for (const [id, name, side] of [[pick.home_id, shortName(pick.home), 'home'], [pick.away_id, shortName(pick.away), 'away']]) {
    const club = el('span', `overview-predict__club overview-predict__club--${side}`);
    const crest = teamLogo(id, name, true);
    if (crest) club.append(crest);
    club.append(el('span', '', name));
    pair.append(club);
    if (side === 'home') pair.append(el('span', 'overview-predict__vs', '–'));
  }
  teaser.append(pair, oddsBar(shortName(pick.home), shortName(pick.away), pick), el('span', 'overview-predict__ask', t('overview.predict.ask')));

  const meta = el('div', 'overview-predict__meta overview-predict__go');
  const opens = next.opens > nowMs;
  // In the last two days before the round's first kick-off the date gives way to the time left:
  // the deadline is what makes "now" worth it.
  const toStart = next.start - nowMs;
  const soon = !opens && toStart < 2 * 86400000;
  const when = opens
    ? t('overview.predict.inviteOpens', { date: predictLongDate(new Date(next.opens).toISOString().slice(0, 10)) })
    : soon ? t('overview.predict.inviteCloses', { span: predictSpanLong(toStart), n: next.n })
      : t('overview.predict.inviteRound', { n: next.n, date: predictLongDate(next.date) });
  const sub = el('span', 'overview-predict__sub', when);
  if (soon && toStart < 86400000) sub.dataset.urgent = 'true';
  meta.append(predictPill(t(opens ? 'overview.predict.look' : 'overview.predict.play')), sub);

  card.append(head, body, teaser, meta);
  return true;
}

/* Between seasons there is no round to invite to: the card says what comes next instead (the table
   game opens with next season's fixtures), in the same spot and size, never promoted. */
function fillPredictOffseason(card) {
  const rep = state.reports.eliteserien || Object.values(state.reports)[0];
  const season = rep?.league?.season;
  // A past season's page: the one after it is long played, nothing to tip.
  if (!season || season < Number(rep.league.current_season)) return false;
  const nextSeason = season + 1;
  const hasNext = Boolean((rep.league.seasons || []).map(Number).includes(nextSeason));
  card.classList.add('overview-predict--invite');
  card.dataset.state = 'offseason';
  const open = () => openPredict('overview_offseason', hasNext ? { tab: 'table', league: 'eliteserien', season: nextSeason } : null);
  const head = overviewCardHead(t('overview.predict.title'), null, open);
  const body = el('div', 'overview-predict__body');
  body.append(el('p', 'overview-predict__headline', t('overview.predict.offTitle', { season: nextSeason })),
    el('p', 'overview-predict__pitch', t('overview.predict.offPitch')));
  const meta = el('div', 'overview-predict__meta overview-predict__go');
  meta.append(
    predictPill(t(hasNext ? 'overview.predict.offCtaOpen' : 'overview.predict.look')),
    el('span', 'overview-predict__sub', t(hasNext ? 'overview.predict.offWhenOpen' : 'overview.predict.offWhen')),
  );
  card.append(head, body, meta);
  return true;
}

/* The signed-in card appears after its read, above the rest of the Overview. Back to a scrolled Overview
   (from a match, say) the scroll is already restored by then, so the page would jump down by the card's
   height: when the card lands above the viewport, the scroll moves by what the content below it moved
   (nothing when the browser's own scroll anchoring has already done it). */
function revealPredictCard(card) {
  const anchor = card.nextElementSibling || card.parentElement;
  const before = anchor && window.scrollY > 0 ? anchor.getBoundingClientRect().top : null;
  card.hidden = false;
  if (before === null || card.getBoundingClientRect().top >= 0) return;
  const shift = anchor.getBoundingClientRect().top - before;
  if (shift) window.scrollBy({ top: shift, behavior: 'instant' });
}

function overviewPredict() {
  const card = el('div', 'overview-card overview-race overview-predict');
  if (!hasPredictSession()) return !predictInviteResting() && (fillPredictInvite(card) || fillPredictOffseason(card)) ? card : null;
  card.hidden = true;
  loadOverviewPredict().then((data) => {
    // A browser that holds a session is signed in: with nothing to show (no round ahead, a read that came
    // back empty) it gets no card, never the invite. Someone who has not tipped yet sees the open round's.
    if (!data) return;
    // The card is one slim row. Left: where the open round stands (nothing tipped, some, all) with a small
    // button while there is something to tip. Right: what the last scored round came to.
    card.appendChild(overviewCardHead(t('overview.predict.title'), t('overview.predict.caption'), () => openPredict('overview')));
    const next = data.next;
    const state = !next ? 'calm' : !next.open ? 'soon' : next.done === 0 ? 'empty' : next.done < next.total ? 'partial' : 'done';
    card.dataset.state = state;
    if (next) {
      const left = predictSpanLong(next.when - Date.now());
      const body = el('div', 'overview-predict__body');
      if (state === 'done') {
        // Every match tipped: a confirmation, a check in the good colour and what can still be done.
        body.classList.add('overview-predict__body--done');
        const check = el('span', 'overview-predict__check');
        const icon = svgEl('svg', { viewBox: '0 0 16 16', 'aria-hidden': 'true', fill: 'none', stroke: 'currentColor', 'stroke-width': 2.4, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
        icon.append(svgEl('path', { d: 'M3.5 8.5l3 3 6-7' }));
        check.append(icon);
        body.append(check, el('p', 'overview-predict__title', t('overview.predict.inTitle')),
          el('span', 'overview-predict__sub', t('overview.predict.inText', { round: next.round, total: next.total, span: left })));
      } else if (next.open) {
        const title = state === 'empty' ? t('overview.predict.emptyTitle', { round: next.round })
          : t('overview.predict.partialTitle', { round: next.round, done: next.done, total: next.total });
        body.appendChild(el('p', 'overview-predict__title', title));
        const meta = el('div', 'overview-predict__meta');
        const sub = el('span', 'overview-predict__sub', t('overview.predict.closesIn', { span: left }));
        if (next.when - Date.now() < 86400000) sub.dataset.urgent = 'true';
        // The pill first, then when the round closes: the invite's order.
        meta.append(predictPill(t(state === 'empty' ? 'overview.predict.tip' : 'overview.predict.finish')), sub);
        body.appendChild(meta);
      } else {
        body.appendChild(el('p', 'overview-predict__title', t('overview.predict.opens', { round: next.round, span: left })));
      }
      card.appendChild(body);
    }
    const signed = (value) => `${value > 0.05 ? '+' : value < -0.05 ? '-' : ''}${fixed(Math.abs(value), 1)}`;
    // "av 340 spillere"; a phone keeps "av 340".
    const placeLabel = (n) => {
      const label = el('span', '', t('overview.predict.placeOf', { n: num(n) }));
      label.append(el('span', 'overview-predict__long', ` ${t('overview.predict.players')}`));
      return label;
    };
    const place = data.place;
    const placeText = place && (place.place ? rankText(place.place) : t('overview.predict.top', { p: place.top }));
    const season = data.season;
    if (state === 'calm' && season) {
      // No round ahead: the season so far across the card's width, your place first.
      card.classList.add('overview-predict--season');
      const name = season.name || (season.league === 'obosligaen' ? 'OBOS-ligaen' : 'Eliteserien');
      const body = el('div', 'overview-predict__body');
      body.appendChild(el('p', 'overview-predict__title', t('overview.predict.seasonTitle', { league: name, season: season.season })));
      const strip = el('ul', 'overview-predict__season');
      const stat = (value, label, tone) => {
        const item = el('li', 'overview-predict__stat');
        if (tone) item.dataset.tone = tone;
        item.append(el('strong', '', value), typeof label === 'string' ? el('span', '', label) : label);
        strip.appendChild(item);
      };
      if (place) stat(placeText, placeLabel(place.players));
      stat(signed(season.pts), t('predict.recap.pts'), season.pts < -0.05 ? 'bad' : 'good');
      stat(percentText(season.acc, currentLang, 1), t('predict.recap.acc'));
      body.appendChild(strip);
      // What comes next between seasons: the table game, with next season's fixtures.
      const nextSeason = season.season + 1;
      const hasNext = Boolean(state.reports?.[season.league]?.league?.seasons?.includes(nextSeason));
      body.appendChild(el('p', 'overview-predict__sub overview-predict__next',
        t(hasNext ? 'overview.predict.offNextOpen' : 'overview.predict.offNext', { season: nextSeason })));
      card.appendChild(body);
      revealPredictCard(card);
      return;
    }
    // Right: your place on the season board, then what the last scored round came to.
    const figure = (value, label, kind) => {
      const box = el('div', 'overview-predict__fig');
      if (kind) box.dataset.kind = kind;
      box.append(el('strong', '', value), typeof label === 'string' ? el('span', '', label) : label);
      return box;
    };
    const side = el('div', 'overview-predict__side');
    if (place) {
      const group = el('div', 'overview-predict__last overview-predict__place');
      const figures = el('div', 'overview-predict__figs');
      figures.append(figure(placeText, placeLabel(place.players), 'place'));
      group.append(el('span', 'overview-predict__round', t('overview.predict.board')), figures);
      side.appendChild(group);
    }
    const last = data.last;
    if (last && Number.isFinite(last.acc)) {
      const result = el('div', 'overview-predict__last');
      result.appendChild(el('span', 'overview-predict__round', t('overview.predict.lastRound', { round: last.round })));
      const figures = el('div', 'overview-predict__figs');
      // "poeng"; a phone, whose strip has no "Runde 27" over it, says "poeng i runde 27".
      const ptsLabel = el('span', '', t('predict.recap.pts'));
      ptsLabel.append(el('span', 'overview-predict__phone', ` ${t('overview.predict.inRound', { round: last.round })}`));
      figures.append(figure(signed(last.pts), ptsLabel, 'pts'), figure(percentText(last.acc, currentLang, 1), t('predict.recap.acc'), 'acc'));
      figures.firstChild.dataset.tone = last.pts < -0.05 ? 'bad' : 'good';
      result.appendChild(figures);
      side.appendChild(result);
    }
    if (side.children.length) card.appendChild(side);
    revealPredictCard(card);
  }).catch(() => { /* the card is a convenience: no card */ });
  return card;
}

function overviewNextSeason(report) {
  if (!report?.league || state.asof) return null; // a rewound page is about that day
  const season = Number(report.league.season);
  const current = Number(report.league.current_season);
  if (season !== current) return null;
  const seasons = (report.league.seasons || []).map(Number);
  const nextSeason = seasons.find((s) => s > current);
  if (!nextSeason) return null;
  const targetSlug = 'eliteserien';
  const targetName = state.reports?.eliteserien?.league?.name || 'Eliteserien';
  const goNext = () => {
    showDivision(targetSlug);
    loadSeason(nextSeason);
  };
  const card = el('div', 'overview-card overview-race overview-next-season');
  const head = overviewCardHead(t('overview.nextSeason.kicker'), String(nextSeason), goNext);
  const body = el('div', 'overview-next-season__body');
  body.append(
    el('p', 'overview-next-season__title', t('overview.nextSeason.title', { league: targetName, season: nextSeason })),
    el('p', 'overview-next-season__sub', t('overview.nextSeason.sub', { season: nextSeason })),
  );
  const actions = el('div', 'overview-next-season__actions');
  const viewBtn = el('button', 'overview-predict__cta overview-next-season__cta');
  viewBtn.type = 'button';
  const arrow = svgEl('svg', { viewBox: '0 0 16 16', 'aria-hidden': 'true', fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
  arrow.append(svgEl('path', { d: 'M3 8h10M9 4l4 4-4 4' }));
  viewBtn.append(el('span', '', t('overview.nextSeason.cta', { season: nextSeason })), arrow);
  viewBtn.addEventListener('click', (event) => {
    event.stopPropagation();
    goNext();
  });
  const tipBtn = el('button', 'overview-next-season__secondary');
  tipBtn.type = 'button';
  tipBtn.textContent = t('overview.nextSeason.tableTip', { season: nextSeason });
  tipBtn.addEventListener('click', (event) => {
    event.stopPropagation();
    openPredict('overview_next', { tab: 'table', league: targetSlug, season: nextSeason });
  });
  actions.append(viewBtn, tipBtn);
  body.appendChild(actions);
  card.append(head, body);
  const side = el('div', 'overview-next-season__side');
  card.appendChild(side);
  nextSeasonReport(nextSeason).then((next) => {
    if (next) fillNextFavourites(side, next);
    else side.remove(); // the card stands without them
  });
  return card;
}

/* Next season's Eliteserien report, read once for the card's favourites; null when it cannot be read. */
const nextSeasonReports = new Map();
function nextSeasonReport(season) {
  if (!nextSeasonReports.has(season)) {
    nextSeasonReports.set(season, fetch(reportUrl(season))
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error(`server returned ${response.status}`))))
      .then((reports) => applyShortNames(reports).eliteserien || null)
      .catch(() => { nextSeasonReports.delete(season); return null; }));
  }
  return nextSeasonReports.get(season);
}

/* The clubs the model gives the best chance of next season's title, as a race's rows. */
function fillNextFavourites(side, next) {
  const { band, ranked } = overviewTitleRace(next);
  side.style.setProperty('--band-color', bandColor(band, next.table.length));
  const list = el('ol', 'overview-race__list');
  for (const { row, chance } of ranked.slice(0, OVERVIEW_RACE_CLUBS)) {
    const item = el('li', 'overview-race__club');
    const value = el('span', 'overview-race__value');
    value.append(el('b', 'overview-race__figure', pct(chance, chance < 0.1 ? 1 : 0)));
    const bar = el('span', 'overview-race__bar');
    bar.style.setProperty('--p', `${Math.round(chance * 100)}%`);
    bar.setAttribute('aria-hidden', 'true');
    item.append(clubButton(row, 'overview-race__name'), value, bar);
    list.appendChild(item);
  }
  side.replaceChildren(el('span', 'overview-next-season__label', t('overview.nextSeason.favourites')), list);
}

function renderOverview() {
  // A page built before the overview existed has no place for it.
  const body = $('#overview-body');
  if (!body) return;
  const activeSlug = state.reports[state.league] ? state.league : OVERVIEW_DIVISIONS.find((slug) => state.reports[slug]);
  const activeReport = activeSlug ? state.reports[activeSlug] : null;
  const blocks = [];
  if (activeReport) {
    const head = el('div', 'overview__intro');
    // The controls on one line where they fit, then what the page says.
    const topHead = el('div', 'overview__top-head');
    topHead.append(...overviewTopBar(activeReport));
    const strip = overviewClubStrip(activeReport);
    if (strip) topHead.appendChild(strip);
    head.appendChild(topHead);
    const lead = answerNode(overviewAnswer(activeReport, overviewBefore(activeReport)), 'overview__lead');
    if (lead) head.appendChild(lead);
    blocks.push(head);
    const mine = overviewMyClub();
    if (mine) blocks.push(mine);
    if (Number(activeReport.league?.season) === 2026 && (activeReport.model?.matches_remaining ?? 99) <= 16) {
      const banner = el('div', 'overview-review-banner');
      const copy = el('div');
      copy.append(
        el('h2', 'overview-review-banner__title', t('review.banner.title', { league: activeReport.league.name, season: activeReport.league.season })),
        el('p', 'overview-review-banner__sub', t('review.banner.sub'))
      );
      const acts = el('div', 'overview-review-banner__actions');
      const openBtn = el('button', 'overview-review-banner__btn', t('review.banner.cta'));
      openBtn.type = 'button';
      openBtn.addEventListener('click', () => {
        state.reviewTeam = null;
        openTool('review');
      });
      acts.appendChild(openBtn);
      const favId = typeof getFavoriteClub === 'function' ? getFavoriteClub() : null;
      const favRow = favId && activeReport.table?.find((r) => String(r.team_id) === String(favId));
      if (favRow) {
        const favBtn = el('button', 'overview-review-banner__btn overview-review-banner__btn--club', t('review.banner.favCta', { team: favRow.team }));
        favBtn.type = 'button';
        favBtn.addEventListener('click', () => {
          state.reviewTeam = String(favId);
          openTool('review');
        });
        acts.appendChild(favBtn);
      }
      banner.append(copy, acts);
      blocks.push(banner);
    }
  }
  const nextCard = activeReport ? overviewNextSeason(activeReport) : null;
  let predict = overviewPredict();
  // The next-season card has the table game's button: the invite to it would say the same again.
  if (nextCard && predict?.dataset.state === 'offseason') predict = null;
  const returningPlayer = hasPredictSession();
  if (returningPlayer && (predict || nextCard)) {
    if (predict && nextCard) {
      const row = el('div', 'overview-top-row');
      row.append(predict, nextCard);
      blocks.push(row);
    } else {
      blocks.push(predict || nextCard);
    }
  } else if (!returningPlayer && nextCard) {
    blocks.push(nextCard);
  }
  let divisionNode = null;
  if (activeReport) {
    divisionNode = overviewDivision(activeReport);
    blocks.push(divisionNode);
  }
  if (predict && !returningPlayer) blocks.push(predict);
  blocks.push(overviewTools());
  body.replaceChildren(...blocks);
  if (overviewSwapDir && divisionNode) {
    divisionNode.style.setProperty('--swap-dir', String(overviewSwapDir));
    divisionNode.classList.add('is-swap-in');
    divisionNode.addEventListener('animationend', () => divisionNode.classList.remove('is-swap-in'), { once: true });
  }
  overviewSwapDir = 0;
}

/* The Explore tools on both desktop and mobile: ordered by strongest
   interactive hooks first. */
function overviewTools() {
  const tools = el('div', 'overview__division overview__explore');
  const head = el('div', 'overview__division-head');
  const all = setArrowLabel(el('button', 'team-mini__full'), t('overview.allTools'), 14);
  all.type = 'button';
  all.addEventListener('click', () => switchView('explore'));
  head.append(el('h2', 'overview__division-name', t('overview.tools')), all);
  const strip = el('div', 'overview__tools');
  const ordered = [
    ...OVERVIEW_TOOL_ORDER.filter((id) => EXPLORE_ITEMS.includes(id)),
    ...EXPLORE_ITEMS.filter((id) => !OVERVIEW_TOOL_ORDER.includes(id)),
  ];
  for (const id of ordered) {
    const tool = el('button', 'overview-tool');
    tool.type = 'button';
    const text = el('span', 'overview-tool__text');
    text.append(el('span', 'overview-tool__title', t(`explore.${id}.title`)), el('span', 'overview-tool__desc', t(`explore.${id}.desc`)));
    tool.append(exploreThumb(id), text);
    tool.addEventListener('click', (event) => openTool(id, event.currentTarget));
    strip.appendChild(tool);
  }
  tools.append(head, strip);
  return tools;
}

/* Where a view's Explore tools stand (placeToolLinks): where the markup has
   them on a desktop or a tablet (beside the panel, or under it), and at the
   panel's foot on a phone, under its legend, so the view's own content comes
   first. data-place-wide="foot" keeps them at the foot on every width (the
   ladder). A marker keeps each one's place, and crossing 760px moves them
   back and forth. */
function placeToolLinks() {
  const phone = PHONE_SHEETS.matches;
  for (const nav of document.querySelectorAll('.tool-links[data-tools]')) {
    if (!nav.toolHome) {
      nav.toolHome = document.createComment(' tool links ');
      nav.before(nav.toolHome);
    }
    const panel = nav.toolHome.parentElement.closest('.panel')
      || nav.toolHome.parentElement.closest('section')?.querySelector('.panel');
    if (!panel) continue;
    const foot = phone || nav.dataset.placeWide === 'foot';
    if (foot) {
      if (nav.parentElement !== panel || nav !== panel.lastElementChild) panel.appendChild(nav);
    } else if (nav.previousSibling !== nav.toolHome) nav.toolHome.after(nav);
    nav.classList.toggle('tool-links--foot', foot);
  }
}
if (typeof window !== 'undefined' && window.matchMedia) {
  window.matchMedia('(max-width: 760px)').addEventListener('change', placeToolLinks);
}

/* The Explore tools (and the ladder) a view leads on to (data-tools), each
   its thumbnail, name and what it shows, as on the overview; placed by
   placeToolLinks. Rebuilt only when the language changes. What if goes once
   the season is played, and a strip with nothing left in it goes with it. */
function renderToolLinks(report) {
  placeToolLinks();
  const open = report.model?.matches_remaining > 0;
  for (const foot of document.querySelectorAll('.tool-links[data-tools]')) {
    if (foot.dataset.lang !== currentLang) {
      foot.dataset.lang = currentLang;
      const list = el('div', 'tool-links__list');
      for (const id of foot.dataset.tools.split(' ')) {
        // A view of its own (the ladder) opens as that view.
        const view = !EXPLORE_ITEMS.includes(id);
        const copy = view ? id : `explore.${id}`;
        const tool = el('button', 'overview-tool');
        tool.type = 'button';
        if (view) tool.addEventListener('click', (event) => openCardView(id, event.currentTarget));
        else tool.dataset.openTool = id;
        const text = el('span', 'overview-tool__text');
        // The rows show the short line in place of the description.
        text.append(el('span', 'overview-tool__title', t(`${copy}.title`)), el('span', 'overview-tool__desc', t(`${copy}.desc`)),
          el('span', 'overview-tool__short', t(`${copy}.short`)));
        tool.append(exploreThumb(id), text);
        list.appendChild(tool);
      }
      foot.replaceChildren(el('div', 'label', t('toollink.heading')), list);
    }
    const whatIf = foot.querySelector('[data-open-tool="whatif"]');
    if (whatIf) whatIf.hidden = !open;
    const shown = [...foot.querySelectorAll('.overview-tool')].filter((tool) => !tool.hidden).length;
    foot.dataset.count = String(shown);
    foot.hidden = !shown;
  }
}

/* The Explore tools on a phone: one large button, its picture the first
   four tools' thumbnails two by two, its tools named under its title. */
const OVERVIEW_EXPLORE_THUMBS = 4;
function overviewExploreButton() {
  const button = overviewTile(t('overview.exploreTitle'), EXPLORE_ITEMS.map((id) => t(`explore.${id}.title`)).join(' · '),
    () => switchView('explore'), 'overview-explore');
  const thumbs = el('span', 'overview-explore__thumbs');
  thumbs.setAttribute('aria-hidden', 'true');
  for (const id of EXPLORE_ITEMS.slice(0, OVERVIEW_EXPLORE_THUMBS)) thumbs.appendChild(exploreThumb(id));
  button.prepend(thumbs);
  return button;
}

if (typeof module !== 'undefined') {
  module.exports = { predictInviteRound, overviewOutcomes, rowIn };
}
