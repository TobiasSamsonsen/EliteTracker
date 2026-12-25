/* The Matches view: its fixture and result cards, their groups by day and the week's sidebar. What other
   views share with it (the stakes, dates, form and ratings) is in matches.js. */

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

function matchRatingBadge(rawScore, kind, { isRecord = false } = {}) {
  const wrap = el('span', 'played-card__exc');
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
  const card = el('div', 'played-card');
  const dateLine = el('div', 'played-card__date', formatDate(fixture.date) + (fixture.time ? ` \u00b7 ${fixture.time}` : ''));
  // The match rating rides on the kick-off line, as it rides on the xG line under a result.
  if (showExc) dateLine.appendChild(matchRatingBadge(matchRating, 'pre'));
  card.appendChild(dateLine);

  const matchup = el('div', 'played-card__matchup');
  const homeSide = el('div', 'played-card__side played-card__side--home');
  homeSide.appendChild(el('span', 'played-card__rating-value', num(fixture.home_rating)));
  const homeName = sideBlock(fixture.home, fixture.home_id, false, undefined, { toTeam: !fixture.match_id });
  homeSide.appendChild(homeName);
  matchup.appendChild(homeSide);

  const oddsCol = el('div', 'fixture__odds-col');
  oddsCol.appendChild(oddsBar(fixture.home, fixture.away, fixture));
  matchup.appendChild(oddsCol);

  const awaySide = el('div', 'played-card__side played-card__side--away');
  const awayName = sideBlock(fixture.away, fixture.away_id, true, undefined, { toTeam: !fixture.match_id });
  awaySide.appendChild(awayName);
  awaySide.appendChild(el('span', 'played-card__rating-value', num(fixture.away_rating)));
  matchup.appendChild(awaySide);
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
  // What moved the odds beyond the ratings is told on the match page, not in the list.
  if (typeof linkToMatch === 'function') linkToMatch(card, fixture.match_id);

  return card;
}

/* A completed match: score in the middle, each side's rating after the match
   with the delta the result produced on the outside. */
function playedCard(match, ratingChanges, { matchRating = undefined, isRecord = false } = {}) {
  const showExc = matchRating !== undefined;
  const card = el('div', 'played-card');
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
  homeSide.appendChild(ratingBlock(match.home_id));
  homeSide.appendChild(sideBlock(match.home, match.home_id, false, undefined, { toTeam: !match.match_id }));
  const awaySide = el('div', 'played-card__side played-card__side--away');
  awaySide.appendChild(sideBlock(match.away, match.away_id, true, undefined, { toTeam: !match.match_id }));
  awaySide.appendChild(ratingBlock(match.away_id));
  matchup.appendChild(homeSide);
  const score = el('div', 'played-card__score', `${match.home_goals}\u2013${match.away_goals}`);
  // xG under the score: the rating moves on both, so a "lucky" win shows why
  // it earned less than the scoreline suggests.
  const xg = match.xg ? el('span', 'played-card__xg', `xG ${num(match.xg[0], 1)}\u2013${num(match.xg[1], 1)}`) : null;
  if (xg) xg.title = t('played.xgHint');
  if (showExc) {
    // The match rating sits beside the xG under the score, in the row's own middle.
    const meta = el('span', 'played-card__meta');
    if (xg) meta.appendChild(xg);
    meta.appendChild(matchRatingBadge(matchRating, 'post', { isRecord }));
    score.appendChild(meta);
  } else if (xg) {
    score.appendChild(xg);
  }
  matchup.appendChild(score);
  matchup.appendChild(awaySide);
  card.appendChild(matchup);
  if (typeof linkToMatch === 'function') linkToMatch(card, match.match_id);
  return card;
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
    list.appendChild(makeTool('best', t('explore.best.title'), t('explore.best.short'), (event) => openTool('best', event.currentTarget)));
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
      const badge = dateEl.querySelector('.played-card__exc');
      if (item.time && item.home_goals == null) dateEl.textContent = item.time;
      else if (badge) dateEl.textContent = '';
      else dateEl.remove();
      if (badge && dateEl.parentNode) dateEl.appendChild(badge);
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
  $('#fixtures-link').href = fixtureListPath(state.league);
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
    if (tools.childNodes.length) matchesHead.appendChild(tools);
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
        timelineRoundLabel(byWeek.get(weeks[state.matchesWeek]), weeks[state.matchesWeek]) + (state.matchesWeek === current && firstUpcoming ? ` · ${t('matches.currentRound')}` : ''),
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
              text: timelineRoundLabel(byWeek.get(w), w) + (i === current && firstUpcoming ? ` · ${t('matches.currentRound')}` : ''),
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
  {
    if (shownFixtures.length && typeof scoreFixtures === 'function') {
      preScores = new Map(scoreFixtures(report, shownFixtures).map((x) => [String(x.fixture.match_id), x.score]));
    }
    if (shownResults.length) {
      if (excitingMissing(report)) {
        loadExcitingSeason(Number(report.league.season)).then((data) => {
          if (data?.matches?.length && state.activeView === 'matches' && state.reports?.[state.league]) {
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
  // Every card carries both the clubs' Elo and the match rating (1-10) in its middle.
  const fixtureOpts = (fixture) => ({ matchRating: preScores?.get(String(fixture.match_id)) ?? null });
  const resultOpts = (match) => {
    const found = excitingScoreFor(excitingOf(report), match);
    let raw = found.score;
    if (raw == null && typeof scoreResult === 'function') {
      raw = scoreResult(report, match, weekEveRep)?.score ?? null;
    }
    return { matchRating: raw ?? null, isRecord: found.isRecord };
  };

  const cardHead = (title, subKey) => {
    const head = el('div', 'matches-card__head');
    head.appendChild(el('span', '', title));
    head.appendChild(el('span', 'matches-card__head-meta', `${t('matches.metric.rating')} · ${t(subKey).toLowerCase()} · ${t('match.excitement.scale')}`));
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

if (typeof module !== 'undefined') {
  module.exports = { favMatchesPage };
}
