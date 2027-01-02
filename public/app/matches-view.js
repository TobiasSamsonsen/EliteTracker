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

/* One match on a line, as Europe's lists have it: the clubs round the score or the kick-off, each with its rating under its name,
   and a match to come with its odds along the bottom. What else there is to know is on the match's own page. */
function matchRow(match, { main, small = '', played = false, ratings }) {
  const row = el('div', `match-row${played ? '' : ' is-open'}`);
  const beaten = played && match.home_goals !== match.away_goals ? (match.home_goals > match.away_goals ? 1 : 0) : null;
  const sides = [[match.home_id, match.home], [match.away_id, match.away]].map(([id, name], i) => {
    const side = el('span', `match-row__club${i ? '' : ' match-row__home'}${beaten === i ? ' is-beaten' : ''}`);
    const crest = teamLogo(id, name);
    if (crest) { crest.alt = ''; side.append(crest); }
    const words = el('span', 'match-row__words');
    words.append(el('span', 'match-row__name', name), ratings[i]);
    side.append(words);
    return side;
  });
  const mid = el('span', 'match-row__mid');
  mid.append(el('b', '', main));
  if (small) mid.append(el('small', '', small));
  row.append(sides[0], mid, sides[1]);
  return row;
}

/* A match to come: the ratings as they stand, the odds, and outside a club's name a dot for each race the match can decide for it, stacked. */
function buildFixtureCard(fixture, stakes, report) {
  const ratings = [fixture.home_rating, fixture.away_rating].map((rating) => el('span', 'match-row__rating', num(rating)));
  const row = matchRow(fixture, { main: fixture.time || '–', ratings });
  const sides = row.querySelectorAll('.match-row__club');
  for (const [i, id] of [fixture.home_id, fixture.away_id].entries()) {
    const own = ((report && stakes) || []).filter((entry) => entry.team_id === id);
    if (!own.length) continue;
    const dots = el('span', 'stake-dots');
    dots.append(...own.map((entry) => stakeDot(entry, report.table.length)));
    sides[i].append(dots);
  }
  row.append(oddsBar(fixture.home, fixture.away, fixture));
  linkToMatch(row, fixture.match_id);
  return row;
}

/* A played one: the ratings after it and what it moved them, and the xG, since the ratings move by both. */
function playedCard(match, ratingChanges) {
  const ratings = [match.home_id, match.away_id].map((id) => {
    const info = ratingChanges.get(`${id}|${match.date}`);
    const line = el('span', 'match-row__rating', info ? String(info.rating) : '');
    if (info?.change) line.append(el('b', `played-card__delta played-card__delta--${info.change > 0 ? 'up' : 'down'}`, changeText(info.change)));
    return line;
  });
  const row = matchRow(match, { main: `${match.home_goals}–${match.away_goals}`, small: match.xg ? `xG ${num(match.xg[0], 1)}–${num(match.xg[1], 1)}` : '', played: true, ratings });
  linkToMatch(row, match.match_id);
  return row;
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
    container.appendChild(buildCard(item));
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
  const listLink = $('#fixtures-link');
  const listSeason = fixtureListSeason(report);
  listLink.href = fixtureListPath(state.league);
  listLink.textContent = listSeason ? t('fixtures.season', { season: listSeason }) : t('footer.fixtures');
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
  // Only the club's matches on show: its own list, when it is in the season listed.
  if (favOnly && (listSeason === report.league.season || (listSeason && careerById(favId)?.next_season === listSeason))) {
    listLink.href = fixtureListPath(null, favRow.team);
  }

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
  const cardHead = (title) => {
    const head = el('div', 'matches-card__head');
    head.appendChild(el('span', '', title));
    return head;
  };
  if (favOnly && shownFixtures.length) {
    const group = el('div', 'matches-card');
    group.appendChild(cardHead(t('matches.upcoming')));
    appendGroupedMatches(group, shownFixtures, (fixture) => markFav(buildFixtureCard(fixture, stakesForFixture(report.high_stakes, fixture.match_id), report), fixture));
    holder.appendChild(group);
  }
  if (shownResults.length) {
    const group = el('div', 'matches-card');
    group.appendChild(cardHead(t('matches.results')));
    const ratingChanges = buildRatingChanges(state.careers);
    appendGroupedMatches(group, shownResults, (match) => markFav(playedCard(match, ratingChanges), match));
    holder.appendChild(group);
  }
  if (!favOnly && shownFixtures.length) {
    const group = el('div', 'matches-card');
    group.appendChild(cardHead(t('matches.upcoming')));
    appendGroupedMatches(group, shownFixtures, (fixture) => markFav(buildFixtureCard(fixture, stakesForFixture(report.high_stakes, fixture.match_id), report), fixture));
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
