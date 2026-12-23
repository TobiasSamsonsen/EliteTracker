/* ---------- team: one club's focus view ----------------------------- */

/* Show the division the club plays in this season. Clubs move between the
   two, so this runs on opening a club and again whenever a season loads. */
function followTeamLeague(teamId) {
  const currentReport = state.reports?.[state.league];
  if (!currentReport || currentReport.table.some((t) => String(t.team_id) === String(teamId))) return;
  for (const [league, report] of Object.entries(state.reports)) {
    if (report.table.some((t) => String(t.team_id) === String(teamId))) {
      state.league = league;
      for (const button of document.querySelectorAll('[data-league]')) {
        button.setAttribute('aria-pressed', String(button.dataset.league === league));
      }
      return;
    }
  }
}

function openTeamView(teamId, fallbackName) {
  if (anim.playing) animStop();
  const alreadyTeam = state.activeView === 'team';
  const update = () => {
    followTeamLeague(teamId);
    state.teamFocusId = teamId;
    state.teamFixturesPage = 0;
    state.teamExcitingPage = 0;
    state.teamResultsPage = 0;
    state.teamResultsOpen = false;
    state.teamSeasonsPage = 0;
    state.activeView = 'team';
    markActiveView();
    render();
    if (!alreadyTeam) window.scrollTo({ top: 0, behavior: 'instant' });
  };
  if (alreadyTeam || typeof runTeamTransition !== 'function') {
    update();
    return;
  }
  runTeamTransition('team-in', update);
}

function closeTeamView() {
  goBackOr(() => switchView('overview'));
}

/* The club header stays on top; everything else sits in three groups behind
   a segmented control -- this season, the forecast, the club's history -- so
   a phone shows one group at a time instead of eleven sections in a row.
   Only the open group is drawn: the charts size themselves to their box,
   which a hidden panel does not have. A finished season has no forecast. */
const TEAM_TABS = [['overview', 'team.tab.overview'], ['squad', 'team.tab.squad'], ['forecast', 'team.tab.forecast'], ['history', 'team.tab.history'], ['referees', 'team.tab.referees']];

function renderTeamView(report) {
  const teamId = state.teamFocusId;
  const content = $('#team-content');
  if (!content) { console.error('[TeamView] team-content not found in DOM'); return; }
  content.replaceChildren();
  if (!teamId) { console.warn('[TeamView] no teamId'); return; }

  const back = el('button', 'team-back');
  back.type = 'button';
  back.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg>';
  back.appendChild(el('span', '', t('team.back')));
  back.setAttribute('aria-label', t('team.back'));
  back.addEventListener('click', () => closeTeamView());

  const row = report.table.find((t) => String(t.team_id) === String(teamId));
  const career = careerById(teamId);
  const teamName = row?.team || career?.team || fallbackNameById(teamId) || 'Unknown';

  const safeRender = (fn, context = 'section') => {
    try { fn(); }
    catch (e) { console.error(`[TeamView] ${context} failed:`, e); }
  };

  if (typeof overviewClubStrip === 'function') {
    const strip = overviewClubStrip(report, { activeTeamId: teamId });
    if (strip) content.appendChild(strip);
  }
  const headerCard = el('div', 'team-header');
  const tint = typeof clubAccent === 'function' ? clubAccent(teamId) : null;
  if (tint) headerCard.style.setProperty('--club-tint', tint);
  content.appendChild(headerCard);

  safeRender(() => renderTeamSummary(teamId, row, career, report, headerCard), 'summary');
  const answer = el('p', 'answer team-answer');
  answer.dataset.answer = 'team';
  answer.hidden = true;
  headerCard.appendChild(answer);
  // Back is an icon at the head of the summary, not a row of its own.
  const summaryHead = headerCard.querySelector('.team-summary__header');
  if (summaryHead) summaryHead.prepend(back);
  else headerCard.prepend(back);
  // Shared as the club's card (share.js) while it plays in the season shown,
  // else as the link; beside Compare.
  const clubActions = headerCard.querySelector('.team-summary__actions');
  if (clubActions) {
    if (typeof isFavoriteClub === 'function' && typeof setFavoriteClub === 'function') {
      const fav = isFavoriteClub(teamId);
      const favBtn = el('button', `team-summary__fav${fav ? ' is-fav' : ''}`);
      favBtn.type = 'button';
      favBtn.setAttribute('aria-pressed', String(fav));
      favBtn.title = t(fav ? 'fav.following' : 'fav.follow');
      favBtn.setAttribute('aria-label', t(fav ? 'fav.unfollowAria' : 'fav.followAria', { team: teamName }));
      favBtn.innerHTML = `<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M8 1.5l2 4.1 4.5.65-3.25 3.17.77 4.48L8 11.78 3.98 13.9l.77-4.48L1.5 6.25 6 5.6 8 1.5z" fill="${fav ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>`;
      favBtn.appendChild(el('span', 'team-summary__fav-words', t(fav ? 'fav.following' : 'fav.follow')));
      favBtn.addEventListener('click', () => setFavoriteClub(fav ? null : teamId));
      clubActions.appendChild(favBtn);
    }
    const compareBtn = el('button', 'team-summary__compare');
    compareBtn.type = 'button';
    compareBtn.title = t('team.compare');
    compareBtn.setAttribute('aria-label', t('team.compare'));
    compareBtn.innerHTML = '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M2 5h10M9 2l3 3-3 3M14 11H4M7 8l-3 3 3 3" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    compareBtn.appendChild(el('span', 'team-summary__compare-words', t('team.compare')));
    compareBtn.addEventListener('click', () => {
      const nextFix = [...(report.fixtures || [])]
        .filter((f) => String(f.home_id) === String(teamId) || String(f.away_id) === String(teamId))
        .sort((a, b) => String(a.date).localeCompare(String(b.date)))[0];
      const nextOppId = nextFix ? (String(nextFix.home_id) === String(teamId) ? nextFix.away_id : nextFix.home_id) : null;
      openCompareWith(teamId, nextOppId);
    });
    clubActions.appendChild(compareBtn);
    clubActions.appendChild(shareButton({ title: teamName, image: row ? () => shareClub(report, teamId) : null }));
  }

  // Native mobile drill-in top bar: '< Back' on the left, league/season picker on the right.
  if (typeof PHONE_SHEETS !== 'undefined' && PHONE_SHEETS.matches && typeof setMobileDrillBar === 'function') {
    setMobileDrillBar({
      back: () => closeTeamView(),
      mid: null,
      actions: [],
      keepPickers: true,
    });
  }

  const tabs = TEAM_TABS.filter(([key]) => (key !== 'forecast' || (row && report.model?.matches_remaining > 0))
    && (key !== 'squad' || teamHasSquad(report)));
  if (!tabs.some(([key]) => key === state.teamTab)) state.teamTab = 'overview';
  const bar = el('div', 'team-tabs');
  bar.setAttribute('role', 'group');
  bar.setAttribute('aria-label', t('team.tabs'));
  const tabBody = el('div', 'team-tab-body');

  const drawTab = () => {
    tabBody.replaceChildren();
    if (state.teamTab === 'overview') {
      // Two clean, independent vertical column stacks on desktop (>= 960px)
      // so card heights never create crooked empty gaps across columns.
      const overview = el('div', 'team-overview');
      const colMain = el('div', 'team-col-main');
      const colSide = el('div', 'team-col-side');
      overview.append(colMain, colSide);
      tabBody.appendChild(overview);
      safeRender(() => renderTeamTableStats(row, career, colMain, report), 'stats');
      safeRender(() => renderTeamGlance(teamId, report, colMain), 'glance');
      safeRender(() => renderTeamResults(teamId, teamName, report, colMain), 'results');
      safeRender(() => renderTeamStrength(row, report, colSide), 'strength');
      safeRender(() => renderTeamMiniTable(row, report, colSide), 'miniTable');
      const early = isPreseason(report);
      // Before the first match the main column has no results: the places fill it, and there is no more to fold away.
      if (early) safeRender(() => renderTeamPositions(career, colMain), 'positions');
      else {
        tabBody.appendChild(moreFold('team', t('more.team', { team: teamName }), t('more.teamWhat'), (body) => {
          const main = el('div', 'team-col-main');
          const side = el('div', 'team-col-side');
          const more = el('div', 'team-overview');
          more.append(main, side);
          body.appendChild(more);
          safeRender(() => renderTeamPlayStyle(teamId, teamName, report, main), 'playStyle');
          safeRender(() => renderTeamKeyPlayers(teamId, report, side), 'keyPlayers');
          safeRender(() => renderTeamPositions(career, side), 'positions');
          safeRender(() => renderTeamSplit(teamId, report, side), 'split');
        }));
      }
    } else if (state.teamTab === 'forecast') {
      const forecast = el('div', 'team-forecast');
      tabBody.appendChild(forecast);
      safeRender(() => {
        const section = renderTeamGridRow(teamId, row, report, forecast);
        if (section) renderTeamOutlook(section, row, report, teamId);
      }, 'outlook');
      safeRender(() => {
        const section = el('div', 'team-section');
        renderTeamStakes(section, report, teamId);
        renderRivalWatch(section, report, teamId);
        if (section.childNodes.length) forecast.appendChild(section);
      }, 'stakes');
      safeRender(() => renderTeamFixtures(teamId, teamName, report, forecast), 'fixtures');
    } else if (state.teamTab === 'squad') {
      safeRender(() => renderTeamSquad(teamId, report, tabBody), 'squad');
    } else if (state.teamTab === 'referees') {
      safeRender(() => renderTeamReferees(teamId, teamName, report, tabBody), 'referees');
    } else {
      if (career?.points?.length >= 2) safeRender(() => renderTeamRatingHistory(career, tabBody), 'ratingHistory');
      safeRender(() => renderTeamExcitingMatches(teamId, teamName, tabBody, report), 'excitingMatches');
      safeRender(() => renderTeamPerformanceHistory(teamId, tabBody, report), 'performance');
      if (career?.seasons?.length) safeRender(() => renderSeasonBySeason(career, teamId, tabBody, report), 'seasons');
    }
    safeRender(() => renderTeamExploreHub(teamId, teamName, row, report, tabBody), 'exploreHub');
  };
  const sentinel = el('div', 'team-tabs-sentinel');
  sentinel.setAttribute('aria-hidden', 'true');
  for (const [key, label] of tabs) {
    const button = el('button', '', t(label));
    button.type = 'button';
    button.dataset.tab = key;
    button.setAttribute('aria-pressed', String(key === state.teamTab));
    button.addEventListener('click', () => {
      if (state.teamTab === key) return;
      const prevIdx = tabs.findIndex(([k]) => k === state.teamTab);
      const nextIdx = tabs.findIndex(([k]) => k === key);
      state.teamTab = key;
      track('select_team_tab', { tab: key });
      for (const other of bar.querySelectorAll('button')) other.setAttribute('aria-pressed', String(other === button));
      button.scrollIntoView({ inline: 'center', block: 'nearest' });
      const sentinelTop = sentinel.getBoundingClientRect().top;
      const mastH = document.querySelector('.masthead')?.offsetHeight || 52;
      if (sentinelTop < mastH + 4) window.scrollTo({ top: Math.max(0, window.scrollY + sentinelTop - mastH - 8), behavior: 'smooth' });
      content.style.minHeight = `${content.offsetHeight}px`;
      drawTab();
      content.style.minHeight = '';
      tabBody.style.setProperty('--swap-dir', nextIdx > prevIdx ? '1' : '-1');
      tabBody.classList.remove('is-swap-in');
      void tabBody.offsetWidth;
      tabBody.classList.add('is-swap-in');
      tabBody.addEventListener('animationend', () => tabBody.classList.remove('is-swap-in'), { once: true });
    });
    bar.appendChild(button);
  }
  // The tabs are the header card's foot, as on the match page.
  headerCard.append(sentinel, bar);
  if (row && Number(report.league?.season) === 2026) {
    const reviewCard = el('button', 'team-review-card');
    reviewCard.type = 'button';
    if (tint) reviewCard.style.setProperty('--club-tint', tint);

    const lead = el('span', 'team-review-card__lead');
    const icon = el('span', 'team-review-card__icon');
    icon.setAttribute('aria-hidden', 'true');
    icon.innerHTML = '<svg viewBox="0 0 16 16" width="16" height="16" focusable="false" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M5 2.5h6v4a3 3 0 0 1-6 0v-4Z"/><path d="M5 4H2.8a1 1 0 0 0-1 1v.5a2.2 2.2 0 0 0 2.2 2.2H5M11 4h2.2a1 1 0 0 1 1 1v.5a2.2 2.2 0 0 1-2.2 2.2H11"/><path d="M8 9.5V13M5.5 13.5h5"/></svg>';
    const copy = el('span', 'team-review-card__copy');
    copy.append(
      el('span', 'team-review-card__title', t('review.teamCard.title', { season: report.league.season })),
      el('span', 'team-review-card__sub', t('review.teamCard.sub')),
    );
    lead.append(icon, copy);

    const cta = el('span', 'team-review-card__cta');
    cta.append(
      el('span', '', t('review.teamCard.cta')),
      (() => {
        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('viewBox', '0 0 12 12');
        svg.setAttribute('width', '11');
        svg.setAttribute('height', '11');
        svg.setAttribute('aria-hidden', 'true');
        svg.setAttribute('focusable', 'false');
        svg.innerHTML = '<path d="M4.5 2.5 8 6l-3.5 3.5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>';
        return svg;
      })(),
    );

    reviewCard.append(lead, cta);
    reviewCard.addEventListener('click', () => {
      state.reviewTeam = String(teamId);
      if (typeof openTool === 'function') openTool('review');
      else if (typeof openExplore === 'function') openExplore('review');
    });
    content.appendChild(reviewCard);
  }
  content.appendChild(tabBody);
  drawTab();
}

function fallbackNameById(teamId) {
  return allTeams().find((t) => String(t.team_id) === String(teamId))?.team;
}

/* Numbered pages in the shared control. `reversed` lists run newest first,
   so going back in time (Prev) is the next page up. */
function paginator(page, totalPages, go, reversed = false) {
  const earlier = reversed ? page + 1 : page - 1;
  const later = reversed ? page - 1 : page + 1;
  const valid = (p) => p >= 0 && p < totalPages;
  // Named for time rather than page order: on a newest-first list, page 1
  // with "Prev" live and "Next" dead read as the last page.
  return pageNav(
    t('page.of', { n: page + 1, total: totalPages }),
    valid(earlier) ? () => go(earlier) : null,
    valid(later) ? () => go(later) : null,
    reversed ? [t('page.older'), t('page.newer')] : [t('page.earlier'), t('page.later')],
  );
}

function renderTeamSummary(teamId, row, career, report, container) {
  const card = el('div', 'team-summary');

  const header = el('div', 'team-summary__header');

  // Crest
  const crest = teamLogo(teamId, row?.team || career?.team || '');
  if (crest) {
    crest.classList.add('team-logo--large');
    // 72px is past what the 96px WebP stays sharp at; the 192px original is.
    crest.src = `/logos/${teamId}.png`;
    header.appendChild(crest);
  }

  // Name (pushes right side to the end)
  const nameBlock = el('div', 'team-summary__name-block');
  const nameEl = el('h3', 'team-summary__name', row?.team || career?.team || 'Unknown');
  fitClubName(nameEl);
  nameBlock.appendChild(nameEl);
  // The club's actions in one row: Compare, then the share button (renderTeamView).
  const actions = el('div', 'team-summary__actions');
  nameBlock.appendChild(actions);
  header.appendChild(nameBlock);

  // Rating block: [rating + arrow] / position
  const ratingBlock = el('div', 'team-summary__rating-block');
  const ratingLine = el('div', 'team-summary__rating-line');
  const rating = Math.round(row?.rating || career?.current_rating || 0);
  const ratingEl = el('span', 'team-summary__rating', String(rating));
  ratingEl.tabIndex = 0;
  attachTip(ratingEl, () => t('team.ratingTip'));
  ratingLine.appendChild(ratingEl);
  const teamName = row?.team || career?.team;
  const trend = computeRatingTrend(teamName, report);
  if (trend) {
    const trendEl = el('span', `team-summary__trend team-summary__trend--${trend.direction}`);
    trendEl.innerHTML = trend.svg;
    trendEl.setAttribute('role', 'img');
    trendEl.setAttribute('aria-label', trend.detail);
    trendEl.tabIndex = 0;
    // The site's own tooltip rather than a title: it shows at once, takes
    // the extra lines, and a tap brings it up on a phone.
    attachTip(trendEl, trend.tip);
    ratingLine.appendChild(trendEl);
  }
  ratingBlock.appendChild(ratingLine);
  // Rank by rating across both divisions, like the ladder
  const allTeams = state.reports
    ? Object.values(state.reports).flatMap((r) => r.table.map((t) => ({ team_id: t.team_id, rating: t.rating })))
    : [];
  allTeams.sort((a, b) => b.rating - a.rating);
  const crossRank = allTeams.findIndex((t) => String(t.team_id) === String(teamId));
  const totalTeams = allTeams.length || report.table.length;
  ratingBlock.appendChild(el('span', 'team-summary__rating-pos', t('team.rankOf', { rank: rankText(crossRank >= 0 ? crossRank + 1 : (row?.position ?? 0)), total: totalTeams })));
  // How the club has played by its chances, labelled: an unlabelled second
  // arrow would read as a second opinion on the rating.
  const form = computeXgForm(teamName, report);
  if (form) {
    const formEl = el('span', 'team-summary__form');
    formEl.tabIndex = 0;
    formEl.setAttribute('aria-label', form.detail);
    const icon = el('span', `team-summary__form-icon team-summary__trend--${form.direction}`);
    icon.innerHTML = form.svg;
    // The key and the arrow; the words behind it live in the tooltip.
    formEl.append(el('span', 'team-summary__form-key', t('team.xgForm')), icon);
    attachTip(formEl, form.tip);
    ratingBlock.appendChild(formEl);
  }
  header.appendChild(ratingBlock);

  card.appendChild(header);
  container.appendChild(card);
}

function buildCompareThumb(teamId, teamName, rival, row, report) {
  const thumb = el('div', 'team-hub__compare-thumb');
  thumb.setAttribute('aria-hidden', 'true');
  const crests = el('div', 'team-hub__compare-crests');
  const c1 = teamLogo(teamId, teamName, true);
  const c2 = teamLogo(rival.team_id, rival.team, true);
  if (c1) crests.appendChild(c1);
  crests.appendChild(el('span', 'team-hub__compare-vs', 'vs'));
  if (c2) crests.appendChild(c2);
  thumb.appendChild(crests);

  let hw = 0.4;
  let dr = 0.25;
  let aw = 0.35;
  if (row && report?.model && typeof matchOdds === 'function' && typeof blendOdds === 'function') {
    try {
      const base = matchOdds(report.model, row.rating + (typeof surfaceEdge === 'function' ? surfaceEdge(report.model, teamId, rival.team_id) : 0), rival.rating);
      const blended = blendOdds(report.model, base, teamId, rival.team_id);
      if (blended && Number.isFinite(blended.home_win)) {
        hw = blended.home_win;
        dr = blended.draw;
        aw = blended.away_win;
      }
    } catch { /* fallback to neutral preview bar */ }
  }
  const bar = el('div', 'team-hub__compare-bar');
  const seg = (cls, flex) => {
    const s = el('span', `team-hub__compare-seg team-hub__compare-seg--${cls}`);
    s.style.flexGrow = String(Math.max(0.08, flex));
    return s;
  };
  bar.append(seg('home', hw), seg('draw', dr), seg('away', aw));
  thumb.appendChild(bar);
  return thumb;
}

/* Outgoing exploration hub at the bottom of the club page: turns club visits
   (75 % of early interactions) into natural hops to Compare, Explore, and Predict. */
function renderTeamExploreHub(teamId, teamName, row, report, container) {
  const live = (report.model?.matches_remaining ?? 0) > 0;
  const rival = closestRivalFor(teamId, report);
  const hasUpcoming = live && (report.fixtures || []).some(
    (f) => String(f.home_id) === String(teamId) || String(f.away_id) === String(teamId)
  );
  const links = [];
  if (rival) {
    links.push({
      thumb: buildCompareThumb(teamId, teamName, rival, row, report),
      label: t('team.hub.compare', { rival: rival.team }),
      short: t('team.hub.compareShort'),
      go: () => openCompareWith(teamId, rival.team_id),
    });
  }
  if (live) {
    links.push({
      id: 'whatif',
      label: t(isPreseason(report) ? 'team.hub.whatifSeason' : 'team.hub.whatif'),
      short: t('explore.whatif.short'),
      go: (event) => openTool('whatif', event?.currentTarget),
    });
  }
  if (live && report.model.place_points) {
    links.push({
      id: 'points',
      label: t('team.hub.points', { team: teamName }),
      short: t('explore.points.short'),
      go: (event) => { state.pointsClub = String(teamId); openTool('points', event?.currentTarget); },
    });
  }
  if (hasUpcoming) {
    links.push({
      id: 'predict',
      label: t('team.hub.predict'),
      short: t('predict.short'),
      go: () => openPredict('club'),
    });
  }
  links.push({
    id: 'races',
    label: t('team.hub.races'),
    short: t('explore.races.short'),
    go: (event) => openTool('races', event?.currentTarget),
  });
  links.push({
    id: 'luck',
    label: t('team.hub.luck'),
    short: t('explore.luck.short'),
    go: (event) => openTool('luck', event?.currentTarget),
  });
  if (!links.length) return;
  const hub = el('nav', 'team-hub');
  hub.setAttribute('aria-label', t('team.hub.title', { team: teamName }));
  hub.appendChild(el('h3', 'team-hub__title', t('team.hub.title', { team: teamName })));
  const rowEl = el('div', 'team-hub__links');
  for (const item of links) {
    const btn = el('button', 'team-hub__card');
    btn.type = 'button';
    if (item.thumb) btn.appendChild(item.thumb);
    else if (item.id && typeof exploreThumb === 'function') btn.appendChild(exploreThumb(item.id));
    const text = el('span', 'team-hub__text');
    text.append(el('span', 'team-hub__label', item.label));
    if (item.short) text.append(el('span', 'team-hub__short', item.short));
    btn.appendChild(text);
    btn.addEventListener('click', item.go);
    rowEl.appendChild(btn);
  }
  hub.appendChild(rowEl);
  container.appendChild(hub);
}

/* The overview's first screen, after the club app's: what is next and how the
   club has played -- the next match in a card, then the last five as score
   chips (green win, grey draw, red loss) with the opponent's crest under each. */
let teamStyleToken = 0;
function renderTeamPlayStyle(teamId, teamName, report, container) {
  const season = Number(report?.league?.season);
  if (report?.league?.slug !== 'eliteserien' || season < 2025 || typeof fetchMatchExtras !== 'function') return;
  const slot = el('div', 'team-style-slot');
  container.appendChild(slot);
  const token = ++teamStyleToken;
  fetchMatchExtras(season).then((doc) => {
    if (token !== teamStyleToken || state.activeView !== 'team' || state.teamTab !== 'overview' || String(state.teamFocusId) !== String(teamId)) return;
    const style = doc?.styles?.[String(teamId)];
    if (!style || typeof renderPlayStyleRadar !== 'function') { slot.remove(); return; }
    const color = (typeof clubAccent === 'function' && clubAccent(teamId)) || 'var(--accent)';
    const card = renderPlayStyleRadar(style, null, doc.league_avg, doc.style_bounds, {
      aName: typeof shortName === 'function' ? shortName(teamName) : teamName,
      aColor: color,
      sd: doc.style_sd,
      title: t('style.teamTitle'),
      note: t('style.matchesNote', { n: style.n }),
    });
    if (card) slot.replaceChildren(card);
    else slot.remove();
  });
}

/* The season's players as one club sees them: a player who moved mid-season (the payload's `clubs`) gets
   that club's matches only (minutes, starts, goals, rating ...) and counts as its player. */
function playersForTeam(players, teamId) {
  const id = String(teamId);
  return (players || []).map((p) => {
    const c = p.clubs?.[id];
    return c ? { ...p, ...c, team_id: typeof p.team_id === 'number' ? Number(id) : id, ext: c.ext ?? p.ext } : p;
  });
}

/* Key players: the squad's leaders this season from the PitchAPI lineups
   (players-{season}.json), one line each, and a way into the full list. */
let teamKeyPlayersToken = 0;
// The overview shows four of them; the squad tab has the rest, three deep.
const TEAM_KEY_OVERVIEW = ['strength', 'goals', 'assists', 'chances'];
function teamKeyPlayerLeaders(players, teamId) {
  const mine = (players || []).filter((p) => String(p.team_id) === String(teamId) && p.mins > 0);
  const best = (score, keep = () => true) => {
    let top = null;
    for (const p of mine) {
      const v = score(p);
      if (v == null || !(v > 0) || !keep(p)) continue;
      if (!top || v > top.v || (v === top.v && p.mins > top.p.mins)) top = { p, v };
    }
    return top;
  };
  const leaders = [];
  const add = (key, hit, fmt) => { if (hit) leaders.push({ key, player: hit.p, value: fmt(hit.v, hit.p) }); };
  add('strength', best((p) => p.rating, (p) => p.mins >= 450), (v) => Number(v).toFixed(1));
  add('goals', best((p) => p.goals), (v) => String(v));
  add('assists', best((p) => p.assists), (v) => String(v));
  add('chances', best((p) => p.ext?.kp), (v) => String(v));
  add('defending', best((p) => (p.ext ? (p.ext.tkl || 0) + (p.ext.int || 0) : null)), (v) => String(v));
  add('captain', best((p) => p.ext?.capt), (v) => String(v));
  add('cards', best((p) => (p.ext ? (p.ext.yc || 0) + 3 * (p.ext.rc || 0) : null)), (_, p) => String((p.ext.yc || 0) + (p.ext.rc || 0)));
  return leaders;
}

function renderTeamKeyPlayers(teamId, report, container) {
  const season = Number(report?.league?.season);
  if (report?.league?.slug !== 'eliteserien' || season < 2025 || typeof fetchSeasonPlayers !== 'function') return;
  const slot = el('div', 'team-keyplayers-slot');
  container.appendChild(slot);
  const token = ++teamKeyPlayersToken;
  const squads = typeof fetchSeasonSquads === 'function' ? fetchSeasonSquads(season) : Promise.resolve(null);
  Promise.all([fetchSeasonPlayers(season), squads]).then(([doc, squadsDoc]) => {
    if (token !== teamKeyPlayersToken || state.activeView !== 'team' || state.teamTab !== 'overview' || String(state.teamFocusId) !== String(teamId)) return;
    const teamPlayers = playersForTeam(doc?.players, teamId);
    const gone = teamCurrentSquad(squadsDoc?.teams?.[String(teamId)], teamPlayers, teamId)?.gone || new Set();
    const leaders = teamKeyPlayerLeaders(teamPlayers.filter((p) => !gone.has(p.id)), teamId).filter((l) => TEAM_KEY_OVERVIEW.includes(l.key));
    if (!leaders.length) { slot.remove(); return; }
    const section = el('div', 'team-section team-keyplayers');
    const head = el('div', 'team-section__header');
    head.appendChild(el('div', 'label', t('team.keyPlayers')));
    const squadTab = document.querySelector('.team-tabs button[data-tab="squad"]');
    if (squadTab) {
      const toSquad = setArrowLabel(el('button', 'team-mini__full'), t('team.toSquad'), 14);
      toSquad.type = 'button';
      toSquad.addEventListener('click', () => squadTab.click());
      head.appendChild(toSquad);
    }
    section.appendChild(head);
    // One tile per leader: what for, the number large, who.
    const list = el('div', 'team-keyplayers__grid');
    for (const { key, player, value } of leaders) {
      const tile = el('button', `team-keyplayers__tile is-${key}`);
      tile.type = 'button';
      tile.addEventListener('click', () => openPlayerSeasonModal(player, doc.players, { clubName: typeof shortName === 'function' ? shortName(fallbackNameById(teamId) || '') : '' }));
      const big = el('span', 'team-keyplayers__val');
      if (key === 'strength' && typeof lineupRatingClass === 'function') {
        big.appendChild(el('span', `lineup-row__rating ${lineupRatingClass(Number(value))}`, value));
      } else {
        big.textContent = value;
        if (key === 'cards') big.appendChild(el('i', 'team-keyplayers__card is-yellow'));
      }
      tile.append(
        el('span', 'team-keyplayers__label', t(`team.key.${key}`)),
        big,
        el('span', 'team-keyplayers__name', typeof pitchPlayerName === 'function' ? pitchPlayerName(player.name) : player.name),
      );
      list.appendChild(tile);
    }
    section.appendChild(list);
    slot.replaceChildren(section);
  });
}

/* ---------- Squad tab: its leaders, the side, and who plays ---------- */

function teamHasSquad(report) {
  return report?.league?.slug === 'eliteserien' && Number(report?.league?.season) >= 2025
    && typeof fetchSeasonPlayers === 'function' && typeof fetchSeasonLineups === 'function';
}

/* The club's side of each played match with a lineup, oldest first. */
function teamLineupSides(teamId, report, lineupsDoc) {
  const out = [];
  const played = (report?.results || []).filter((m) => m.home_goals != null
    && (String(m.home_id) === String(teamId) || String(m.away_id) === String(teamId)))
    .sort((a, b) => String(a.date).localeCompare(String(b.date)));
  for (const match of played) {
    const lineup = lineupsDoc?.matches?.[String(match.match_id)];
    const home = String(match.home_id) === String(teamId);
    const side = lineup?.[home ? 'home' : 'away'];
    if (side?.starters?.length) out.push({ side, match, home });
  }
  return out;
}

const _topKey = (counts) => [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;

/* Each player's usual line (keeper, defence, midfield, attack) and shirt, from every lineup he is in. */
function teamSquadRoles(sides) {
  const roles = new Map();
  for (const { side } of sides) {
    for (const [list, starter] of [[side.starters || [], true], [side.subs || [], false]]) {
      for (const row of list) {
        const pid = row?.[0];
        if (!pid) continue;
        const on = starter || row[5] > 0;
        if (!on) continue;
        const r = roles.get(pid) || { name: row[1], pos: new Map(), shirts: new Map(), starts: 0, lineStarts: {} };
        const code = typeof playerPosCode === 'function' ? playerPosCode(row[2]) : null;
        if (code) r.pos.set(code, (r.pos.get(code) || 0) + (starter ? 2 : 1));
        if (code && starter) r.lineStarts[code] = (r.lineStarts[code] || 0) + 1;
        if (row[3] != null) r.shirts.set(String(row[3]), (r.shirts.get(String(row[3])) || 0) + 1);
        if (starter) r.starts += 1;
        roles.set(pid, r);
      }
    }
  }
  const out = new Map();
  for (const [pid, r] of roles) out.set(pid, { name: r.name, pos: _topKey(r.pos), shirt: _topKey(r.shirts), starts: r.starts, lineStarts: r.lineStarts });
  return out;
}

/* Recency: a club's matches count half as much for every TEAM_HALF_LIFE matches back. Three named the next
   starters best, eight matches ahead too, and the coach's next stand-ins (experiments/improvements/
   squad_replacements.py). */
const TEAM_HALF_LIFE = 3;
const _recency = (n, i) => 0.5 ** ((n - 1 - i) / TEAM_HALF_LIFE);

/* The side a club usually sends out, recent matches counting most: its shape, filled line by line with the
   players who have started most there lately (keeper, defence, midfield, attack), each put in the place of
   that shape he has started in most. A player out injured (`injured`, see teamCurrentSquad) keeps the
   standing he had at his last start, if that was within ten matches. Returns starter rows in the lineup
   format, so the pitch code places them. Players in `gone` are passed over. */
function teamUsualEleven(sides, gone = new Set(), injured = new Map()) {
  const full = (sides || []).map((s) => s.side || s).filter((s) => s?.starters?.length === 11);
  if (!full.length) return null;
  const n = full.length;
  const shapes = new Map();
  full.forEach((s, i) => shapes.set(s.formation || '', (shapes.get(s.formation || '') || 0) + _recency(n, i)));
  const formation = [...shapes.entries()].sort((a, b) => b[1] - a[1])[0][0];
  const inShape = full.map((s, i) => [s, i]).filter(([s]) => (s.formation || '') === formation);
  const template = inShape[inShape.length - 1][0].starters;
  const byPos = template.every((row) => Number.isInteger(row[2]) && row[2] >= 11)
    && new Set(template.map((row) => row[2])).size === template.length;
  const slotOf = (row, i) => (byPos ? `p${row[2]}` : `i${i}`);
  const lineOfPos = (pos) => (typeof playerPosCode === 'function' ? playerPosCode(pos) : null);
  const roles = teamSquadRoles(full.map((side) => ({ side: { starters: side.starters } })));
  const pairs = new Map();
  for (const [s, at] of inShape) {
    s.starters.forEach((row, i) => {
      const key = `${slotOf(row, i)}|${row[0]}`;
      pairs.set(key, (pairs.get(key) || 0) + _recency(n, at));
    });
  }
  const startedAt = new Map();
  full.forEach((s, i) => s.starters.forEach((row) => {
    if (!row?.[0]) return;
    if (!startedAt.has(row[0])) startedAt.set(row[0], []);
    startedAt.get(row[0]).push(i);
  }));
  // Standing: the recency-weighted share of starts, to the end of the run or to an injured player's last start.
  const standing = new Map();
  for (const [pid, at] of startedAt) {
    const lastStart = at[at.length - 1];
    const end = injured.has(pid) && lastStart >= n - 10 ? lastStart : n - 1;
    let num = 0;
    let den = 0;
    for (let i = 0; i <= end; i++) den += 0.5 ** ((end - i) / TEAM_HALF_LIFE);
    for (const i of at) if (i <= end) num += 0.5 ** ((end - i) / TEAM_HALF_LIFE);
    standing.set(pid, num / den);
  }
  const byStarts = [...roles.entries()].sort((a, b) => (standing.get(b[0]) || 0) - (standing.get(a[0]) || 0) || b[1].starts - a[1].starts);
  const picked = new Map();
  const used = new Set();
  const lines = new Map();
  template.forEach((row, i) => {
    const line = lineOfPos(row[2]) || 'mid';
    if (!lines.has(line)) lines.set(line, []);
    lines.get(line).push(slotOf(row, i));
  });
  for (const [line, slots] of lines) {
    // The line's regulars: most starts there lately, topped up from anyone left if the line runs short.
    const crew = byStarts.filter(([id, r]) => r.pos === line && !used.has(id) && !gone.has(id)).slice(0, slots.length).map(([id]) => id);
    for (const [id] of byStarts) {
      if (crew.length >= slots.length) break;
      if (!used.has(id) && !gone.has(id) && !crew.includes(id) && (line === 'gk') === (roles.get(id).pos === 'gk')) crew.push(id);
    }
    crew.forEach((id) => used.add(id));
    const ranked = [];
    for (const id of crew) for (const slot of slots) ranked.push({ id, slot, n: pairs.get(`${slot}|${id}`) || 0 });
    ranked.sort((a, b) => b.n - a.n);
    const placed = new Set();
    for (const r of ranked) {
      if (picked.has(r.slot) || placed.has(r.id)) continue;
      if (r.n === 0) break;
      picked.set(r.slot, r.id);
      placed.add(r.id);
    }
    const rest = crew.filter((id) => !placed.has(id));
    for (const slot of slots) if (!picked.has(slot) && rest.length) picked.set(slot, rest.shift());
  }
  const starters = template.map((row, i) => {
    const pid = picked.get(slotOf(row, i)) || row[0];
    const role = roles.get(pid) || {};
    return [pid, role.name || row[1], row[2], role.shirt, null];
  });
  return { formation, starters, matches: full.length, starts: new Map([...roles].map(([id, r]) => [id, r.starts])) };
}

/* ---------- The current squad: fotmob's team pages (squads-{season}.json), refreshed daily ---------- */

/* The club's squad as fotmob lists it today, each row joined to the player's season record where he has one
   (the build matches the names: model/squad_depth.py), with his quality and the places he can fill for the
   coverage card. `gone` holds the club's players no longer in the squad (sold, released, loaned out);
   `injured` the season records of those fotmob lists as injured. Null without a squad on file (a past
   season), and then everyone who played counts. */
function teamCurrentSquad(squadRows, players, teamId) {
  if (!Array.isArray(squadRows) || !squadRows.length) return null;
  const byId = new Map((players || []).map((p) => [p.id, p]));
  const rows = squadRows.map(([name, shirt, line, injury, pid, q, roles, career]) => ({
    name,
    shirt,
    line,
    injury,
    player: (pid && byId.get(pid)) || null,
    q: q ?? null,
    roles: String(roles || '').split(' ').filter(Boolean),
    career: Number(career) || 0,
  }));
  const kept = new Set(rows.map((r) => r.player?.id).filter(Boolean));
  return {
    rows,
    gone: new Set((players || []).filter((p) => String(p.team_id) === String(teamId) && !kept.has(p.id)).map((p) => p.id)),
    injured: new Map(rows.filter((r) => r.player && r.injury != null).map((r) => [r.player.id, r.injury])),
  };
}

const _MONTHS_EN = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'];
/* Fotmob's expected return ("Mid December 2026", "Doubtful", "Out for season") in the reader's language. */
function injuryText(raw) {
  const s = String(raw ?? '').trim();
  const m = /^(early|mid|late)\s+([a-z]+)\s+(\d{4})$/i.exec(s);
  const month = m ? _MONTHS_EN.indexOf(m[2].toLowerCase()) : -1;
  if (month >= 0) {
    const name = new Date(Date.UTC(Number(m[3]), month, 15)).toLocaleDateString(localeDate(), { month: 'long', timeZone: 'UTC' });
    return t(`team.injury.${m[1].toLowerCase()}`, { month: name });
  }
  const key = { doubtful: 'doubtful', 'out for season': 'season', 'a few weeks': 'weeks', 'a few days': 'days', unknown: 'unknown' }[s.toLowerCase()];
  if (key) return t(`team.injury.${key}`);
  return s;
}

function injuryLine(raw) {
  const when = injuryText(raw);
  return when ? `${t('team.squad.injured')} · ${when}` : t('team.squad.injured');
}

function _injuryIcon(cls) {
  const svg = svgEl('svg', { class: cls, viewBox: '0 0 12 12', 'aria-hidden': 'true' });
  svg.appendChild(svgEl('rect', { x: 0.5, y: 0.5, width: 11, height: 11, rx: 2.5 }));
  svg.appendChild(svgEl('path', { d: 'M6 3v6M3 6h6' }));
  return svg;
}

/* Coverage: what the club is worth with a regular out, in Elo. The usual eleven's places each get the
   stand-ins the coach would pick (teamStandIns): those he has started in that regular's place lately, and his
   trust in the role (recent starts there, with DEPTH_NEAR_SHARE of it to those from a neighbouring role),
   worth one recent match of picks; past both, any fit squad player. The coach's picks named the actual stand-in 47 % of the time, the best
   player for the role 39 % (experiments/improvements/squad_replacements.py). A stand-in costs what the odds
   charge once the XIs are confirmed (v9.0, model/lineup.py; the report's model.lineup): DEPTH_PER_REGULAR
   for the regular out, plus DEPTH_PER_GAP per point of career rating (FotMob rating against the role's
   league mean, shrunk with 696 minutes) the regular has over him. A place no one fits gets a newcomer at the
   role's league mean (career 0). */
const DEPTH_LINES = ['gk', 'def', 'mid', 'fwd'];
const DEPTH_RELATED = new Set(['cb fb', 'cm w', 'st w']);
const DEPTH_NEAR_SHARE = 0.25;
const DEPTH_PER_REGULAR = 7.8;
const DEPTH_PER_GAP = 12.9;
const DEPTH_GOOD_ELO = 7;
const DEPTH_BAD_ELO = 11;
const DEPTH_CURVE_OUT = 5;

/* A role group from fotmob's position id (row * 10 + column, columns 1-9 right to left), as role_of in
   model/squad_depth.py: keeper, centre-back, full-back, central midfield, wide, striker. */
function roleOfPos(pos) {
  const n = Number(pos);
  if (!Number.isInteger(n) || n < 11 || (n > 11 && n < 21)) return null;
  if (n === 11) return 'gk';
  const row = Math.floor(n / 10);
  const col = n % 10;
  const wide = [1, 2, 8, 9].includes(col);
  if (row <= 4) return wide ? 'fb' : 'cb';
  if (row === 5) return col === 5 ? 'cb' : 'fb';
  if (row === 6) return 'cm';
  if (row === 7) return wide ? 'w' : 'cm';
  if (row <= 10) return [1, 2, 3, 7, 8, 9].includes(col) ? 'w' : row === 8 ? 'cm' : 'st';
  return 'st';
}

const _depthRelated = (a, b) => DEPTH_RELATED.has([a, b].sort().join(' '));

/* The cheapest way to give each row a column of its own (no more rows than columns): the Hungarian method. */
function assignMin(cost) {
  const n = cost.length;
  const m = n ? cost[0].length : 0;
  const u = new Array(n + 1).fill(0);
  const v = new Array(m + 1).fill(0);
  const p = new Array(m + 1).fill(0);
  const way = new Array(m + 1).fill(0);
  for (let i = 1; i <= n; i++) {
    p[0] = i;
    let j0 = 0;
    const minv = new Array(m + 1).fill(Infinity);
    const used = new Array(m + 1).fill(false);
    do {
      used[j0] = true;
      const i0 = p[j0];
      let delta = Infinity;
      let j1 = 0;
      for (let j = 1; j <= m; j++) {
        if (used[j]) continue;
        const cur = cost[i0 - 1][j - 1] - u[i0] - v[j];
        if (cur < minv[j]) { minv[j] = cur; way[j] = j0; }
        if (minv[j] < delta) { delta = minv[j]; j1 = j; }
      }
      for (let j = 0; j <= m; j++) {
        if (used[j]) { u[p[j]] += delta; v[j] -= delta; } else minv[j] -= delta;
      }
      j0 = j1;
    } while (p[j0] !== 0);
    do { const j1 = way[j0]; p[j0] = p[j1]; j0 = j1; } while (j0);
  }
  const out = new Array(n).fill(-1);
  for (let j = 1; j <= m; j++) if (p[j]) out[p[j] - 1] = j - 1;
  return out;
}

/* How far someone with these roles is from this one: 0 his own, 1 a neighbouring one, null if he cannot play it. */
function _depthFitCost(roles, role) {
  if (roles.includes(role)) return 0;
  if (role === 'gk' || roles.includes('gk')) return null;
  return roles.some((r) => _depthRelated(r, role)) ? 1 : null;
}

/* Who the coach has sent out in a regular's place: each match's missing regulars (the usual eleven before
   it) paired with its newcomers, by role and then by side of the pitch, recent matches counting most
   (`picks`: regular -> Map(stand-in -> weight)); and each player's recent starts per role (`trust`). */
function teamStandIns(sides) {
  const full = (sides || []).map((s) => s.side || s).filter((s) => s?.starters?.length === 11);
  const n = full.length;
  const picks = new Map();
  const trust = new Map();
  full.forEach((side, i) => {
    const w = _recency(n, i);
    for (const [pid, , pos] of side.starters) {
      const role = roleOfPos(pos);
      if (!pid || !role) continue;
      if (!trust.has(pid)) trust.set(pid, new Map());
      trust.get(pid).set(role, (trust.get(pid).get(role) || 0) + w);
    }
    if (i < 3) return;
    const usual = teamUsualEleven(full.slice(0, i));
    if (!usual) return;
    const now = new Set(side.starters.map((row) => row[0]));
    const regular = new Set(usual.starters.map((row) => row[0]));
    const missing = usual.starters.filter(([pid]) => !now.has(pid));
    const fresh = side.starters.filter(([pid]) => pid && !regular.has(pid));
    if (!missing.length || !fresh.length) return;
    const cost = (a, b) => {
      const ra = roleOfPos(a);
      const rb = roleOfPos(b);
      return (ra === rb ? 0 : ra && rb && _depthRelated(ra, rb) ? 1 : 3) + 0.05 * Math.abs((a % 10) - (b % 10));
    };
    const pairs = [];
    if (missing.length <= fresh.length) {
      assignMin(missing.map(([, , a]) => fresh.map(([, , b]) => cost(a, b)))).forEach((j, k) => pairs.push([missing[k][0], fresh[j][0]]));
    } else {
      assignMin(fresh.map(([, , b]) => missing.map(([, , a]) => cost(a, b)))).forEach((k, j) => pairs.push([missing[k][0], fresh[j][0]]));
    }
    for (const [reg, sub] of pairs) {
      if (!picks.has(reg)) picks.set(reg, new Map());
      picks.get(reg).set(sub, (picks.get(reg).get(sub) || 0) + w);
    }
  });
  return { picks, trust };
}

/* The usual eleven's places, each with its stand-ins (`standIns`: {row, p, elo}, likeliest first; row is
   the squad row, p the chance he is the one, elo what the place loses with him), the expected loss `elo` and
   `none`, the loss to a newcomer at the role's league mean (the place's loss when no one fits). Needs the
   squad (teamCurrentSquad) for the players' roles and careers; `weights` the report's model.lineup. */
function teamDepth(sides, squad, weights = null) {
  const perRegular = weights?.per_regular ?? DEPTH_PER_REGULAR;
  const perGap = weights?.per_gap ?? DEPTH_PER_GAP;
  if (!squad) return null;
  const usual = teamUsualEleven(sides, squad.gone, squad.injured);
  if (!usual) return null;
  const { picks, trust } = teamStandIns(sides);
  const byPid = new Map(squad.rows.filter((r) => r.player).map((r) => [r.player.id, r]));
  const lineOf = (pos) => (typeof playerPosCode === 'function' ? playerPosCode(pos) : null) || 'mid';
  const xi = new Set(usual.starters.map(([pid]) => pid));
  const pool = squad.rows.filter((r) => r.injury == null && r.q != null && !(r.player && xi.has(r.player.id)));
  const sum = (xs) => xs.reduce((a, x) => a + x, 0);
  const slots = usual.starters.map(([pid, name, pos]) => {
    const row = byPid.get(pid);
    const role = roleOfPos(pos) || row?.roles[0] || 'cm';
    const career = row?.career ?? 0;
    const weight = new Map();
    const past = picks.get(pid);
    for (const r of pool) if (r.player && past?.has(r.player.id)) weight.set(r, past.get(r.player.id));
    // Trust: recent starts in the role itself, or failing that a neighbouring one; each tier shared out
    // within itself, so a backup's few starts there still count beside a busy player from next door.
    const exact = new Map();
    const near = new Map();
    for (const r of pool) {
      const roles = r.player && trust.get(r.player.id);
      if (!roles) continue;
      if (roles.get(role) > 0) exact.set(r, roles.get(role));
      else {
        const f = sum([...roles].filter(([k]) => _depthRelated(k, role)).map(([, v]) => v));
        if (f > 0) near.set(r, f);
      }
    }
    const nearShare = exact.size ? DEPTH_NEAR_SHARE : 1;
    for (const [tier, mass] of [[exact, 1 - nearShare], [near, nearShare]]) {
      const tierSum = sum([...tier.values()]);
      for (const [r, v] of tier) weight.set(r, (weight.get(r) || 0) + (mass * v) / tierSum);
    }
    if (!weight.size) {
      for (const r of pool) {
        const c = _depthFitCost(r.roles, role);
        if (c != null) weight.set(r, c ? DEPTH_NEAR_SHARE : 1);
      }
    }
    const total = sum([...weight.values()]);
    const standIns = [...weight].map(([r, w]) => ({
      row: r,
      p: w / total,
      elo: perRegular + perGap * (career - r.career),
    })).sort((a, b) => b.p - a.p);
    const none = perRegular + perGap * career;
    return {
      pid,
      name: row?.player?.name || name,
      line: lineOf(pos),
      role,
      injury: row?.injury ?? null,
      standIns,
      none,
      elo: standIns.length ? sum(standIns.map((s) => s.p * s.elo)) : none,
    };
  });
  return { formation: usual.formation, slots };
}

/* Every club's depth chart in Elo (see the coverage note above), once per report and set of files: per
   stand-in and place `elo`, per line its mean, and the club's `loss` (mean per absence), `rating` (Elo now)
   and `oneOut` (rating less loss). */
const _depthCache = new WeakMap();
function leagueDepth(report, lineupsDoc, players, squadsDoc) {
  const hit = report && _depthCache.get(report);
  if (hit && hit.doc === lineupsDoc && hit.players === players && hit.squads === squadsDoc) return hit.out;
  const out = new Map();
  for (const row of report?.table || []) {
    const squad = teamCurrentSquad(squadsDoc?.teams?.[String(row.team_id)], players, row.team_id);
    const d = teamDepth(teamLineupSides(row.team_id, report, lineupsDoc), squad, report.model?.lineup);
    if (d) out.set(String(row.team_id), { ...d, id: String(row.team_id), name: row.team, rating: Number(row.rating) });
  }
  const avg = (xs) => xs.reduce((a, x) => a + x, 0) / xs.length;
  for (const d of out.values()) {
    d.lines = {};
    for (const line of DEPTH_LINES) {
      const mine = d.slots.filter((s) => s.line === line);
      if (mine.length) d.lines[line] = avg(mine.map((s) => s.elo));
    }
    d.loss = avg(d.slots.map((s) => s.elo));
    d.oneOut = d.rating - d.loss;
  }
  if (report) _depthCache.set(report, { doc: lineupsDoc, players, squads: squadsDoc, out });
  return out;
}

/* The club's Elo with 0 to `most` of its regulars out at random, each place taken by one of its stand-ins
   as often as the coach picks him, no one standing in twice (a fixed-seed draw, so it reads the same every
   time). */
function depthCurve(d, most = DEPTH_CURVE_OUT, runs = 600) {
  let seed = 7;
  for (const ch of String(d.id)) seed = (Math.imul(seed, 31) + ch.charCodeAt(0)) >>> 0;
  const rand = () => {
    seed = (seed + 0x6d2b79f5) >>> 0;
    let x = seed;
    x = Math.imul(x ^ (x >>> 15), x | 1);
    x ^= x + Math.imul(x ^ (x >>> 7), x | 61);
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
  const out = [d.rating];
  const n = d.slots.length;
  for (let k = 1; k <= Math.min(most, n); k++) {
    let total = 0;
    for (let run = 0; run < runs; run++) {
      const order = d.slots.map((_, i) => i);
      for (let i = n - 1; i > 0; i--) {
        const j = Math.floor(rand() * (i + 1));
        [order[i], order[j]] = [order[j], order[i]];
      }
      const used = new Set();
      for (const i of order.slice(0, k)) {
        const free = d.slots[i].standIns.filter((x) => !used.has(x.row));
        const mass = free.reduce((a, x) => a + x.p, 0);
        if (!(mass > 0)) { total += d.slots[i].none; continue; }
        let u = rand() * mass;
        let pick = free[free.length - 1];
        for (const x of free) { u -= x.p; if (u <= 0) { pick = x; break; } }
        used.add(pick.row);
        total += pick.elo;
      }
    }
    out.push(d.rating - total / runs);
  }
  return out;
}

/* Leaders three deep, for the squad tab. */
const TEAM_TOP_STATS = [
  { key: 'rating', score: (p) => (p.mins >= 450 ? p.rating : null), fmt: (v) => Number(v).toFixed(1), pill: true },
  { key: 'goals', score: (p) => p.goals, fmt: (v) => String(v) },
  { key: 'assists', score: (p) => p.assists, fmt: (v) => String(v) },
  { key: 'xg', score: (p) => p.xg, fmt: (v) => Number(v).toFixed(1) },
  { key: 'chances', score: (p) => p.ext?.kp, fmt: (v) => String(v) },
  { key: 'defending', score: (p) => (p.ext ? (p.ext.tkl || 0) + (p.ext.int || 0) : null), fmt: (v) => String(v) },
];
function teamTopPlayers(players, teamId, n = 3) {
  const mine = (players || []).filter((p) => String(p.team_id) === String(teamId) && p.mins > 0);
  const out = [];
  for (const stat of TEAM_TOP_STATS) {
    const rows = mine.map((p) => ({ player: p, v: stat.score(p) }))
      .filter((r) => r.v != null && r.v > 0)
      .sort((a, b) => b.v - a.v || b.player.mins - a.player.mins)
      .slice(0, n)
      .map((r) => ({ ...r, value: stat.fmt(r.v) }));
    if (rows.length) out.push({ key: stat.key, pill: Boolean(stat.pill), rows });
  }
  return out;
}

/* A one-club pitch, own goal at the bottom. */
function _squadPitchSvg() {
  const svg = svgEl('svg', { class: 'lineup-pitch__svg squad-pitch__svg', viewBox: '0 0 680 780', preserveAspectRatio: 'none', 'aria-hidden': 'true' });
  const add = (tag, attrs) => svg.appendChild(svgEl(tag, { class: 'lineup-pitch__line', ...attrs }));
  add('rect', { x: 20, y: 20, width: 640, height: 740, rx: 4 });
  add('line', { x1: 20, y1: 390, x2: 660, y2: 390 });
  add('circle', { cx: 340, cy: 390, r: 68 });
  for (const top of [true, false]) {
    const y0 = top ? 20 : 760;
    const dir = top ? 1 : -1;
    add('rect', { x: 150, y: top ? 20 : 760 - 120, width: 380, height: 120 });
    add('rect', { x: 255, y: top ? 20 : 760 - 42, width: 170, height: 42 });
    add('path', { d: `M 282 ${y0 + dir * 120} A 72 72 0 0 ${top ? 0 : 1} 398 ${y0 + dir * 120}` });
  }
  return svg;
}

function renderSquadPitch(starters, formation, { teamId, captainId = null, pill = () => null, tip = () => '', onClick = null, injured = new Map() } = {}) {
  const stage = el('div', 'lineup-pitch__stage squad-pitch');
  stage.appendChild(_squadPitchSvg());
  const layer = el('div', 'lineup-pitch__players');
  const color = (typeof clubAccent === 'function' && clubAccent(teamId)) || '#1e293b';
  const fg = typeof kitInk === 'function' ? kitInk(color) : '#fff';
  // formationPositions draws the home side attacking down the top half; turn it to attack up the whole
  // pitch, the keeper on his line and the outfield lines spread from the back line to the forwards.
  const placed = formationPositions(starters, formation, 'home').map((p) => ({ ...p, depth: (p.vy - 6.5) / 38 }));
  const outfield = placed.filter((p) => p.depth > 0.01).map((p) => p.depth);
  const lo = Math.min(...outfield);
  const hi = Math.max(...outfield);
  for (const { player, vx, depth } of placed) {
    const y = depth <= 0.01 ? 89 : hi > lo ? 72 - ((depth - lo) / (hi - lo)) * 58 : 45;
    const item = el('button', 'pitch-player squad-pitch__player');
    item.type = 'button';
    item.style.setProperty('--sx', `${(100 - vx).toFixed(2)}%`);
    item.style.setProperty('--sy', `${y.toFixed(2)}%`);
    item.style.setProperty('--kit-bg', color);
    item.style.setProperty('--kit-fg', fg);
    const [pid, name, , shirt] = player;
    const node = el('span', 'pitch-player__node');
    node.appendChild(el('span', 'pitch-player__num', shirt != null ? String(shirt) : ''));
    const metric = pill(player);
    if (metric) node.appendChild(el('span', `pitch-player__rating ${metric.cls || ''}`, metric.text));
    if (injured.has(pid)) {
      item.classList.add('is-injured');
      node.appendChild(_injuryIcon('squad-pitch__inj'));
    }
    const label = el('span', 'pitch-player__name');
    if (captainId && pid === captainId && typeof _captainBadge === 'function') label.appendChild(_captainBadge('pitch-player__capt'));
    label.appendChild(el('span', 'pitch-player__label', pitchPlayerName(name)));
    item.append(node, label);
    const tipHtml = tip(player);
    if (tipHtml && typeof attachTip === 'function') attachTip(item, tipHtml);
    if (onClick) item.addEventListener('click', () => onClick(pid));
    layer.appendChild(item);
  }
  stage.appendChild(layer);
  return stage;
}

let teamSquadToken = 0;
let teamSquadXi = 'usual';
function renderTeamSquad(teamId, report, container) {
  const season = Number(report?.league?.season);
  const wrap = el('div', 'team-squad');
  wrap.appendChild(el('p', 'team-shape--loading', t('match.loading')));
  container.appendChild(wrap);
  const token = ++teamSquadToken;
  const squads = typeof fetchSeasonSquads === 'function' ? fetchSeasonSquads(season) : Promise.resolve(null);
  Promise.all([fetchSeasonPlayers(season), fetchSeasonLineups(season), squads]).then(([playersDoc, lineupsDoc, squadsDoc]) => {
    if (token !== teamSquadToken || state.activeView !== 'team' || state.teamTab !== 'squad' || String(state.teamFocusId) !== String(teamId)) return;
    const players = playersForTeam(playersDoc?.players, teamId);
    const sides = teamLineupSides(teamId, report, lineupsDoc);
    const squad = teamCurrentSquad(squadsDoc?.teams?.[String(teamId)], players, teamId);
    const gone = squad?.gone || new Set();
    const current = players.filter((p) => !gone.has(p.id));
    const roles = teamSquadRoles(sides);
    // Who to list: fotmob's squad when there is one, else everyone who has played for the club.
    const entries = squad
      ? squad.rows.map((r) => ({ name: r.player?.name || r.name, shirt: r.shirt ?? roles.get(r.player?.id)?.shirt ?? null, line: r.line, injury: r.injury, player: r.player }))
      : current.filter((p) => String(p.team_id) === String(teamId) && p.mins > 0)
        .map((p) => ({ name: p.name, shirt: roles.get(p.id)?.shirt ?? null, line: p.is_gk ? 'gk' : roles.get(p.id)?.pos || 'mid', injury: null, player: p }));
    if (!entries.length && !sides.length) { wrap.replaceChildren(isPreseason(report) ? unplayedSeason(report) : el('p', 'explore-empty', t('players.unavailable'))); return; }
    const byId = new Map(players.map((p) => [p.id, p]));
    const club = typeof shortName === 'function' ? shortName(fallbackNameById(teamId) || '') : '';
    const open = (pid) => { const p = byId.get(pid); if (p) openPlayerSeasonModal(p, players, { clubName: club }); };
    // Two columns of about equal length: the side and its cover on the left, the leaders over everyone
    // on the right. In one column (team.css) they read leaders, side, cover, everyone.
    const colA = el('div', 'team-squad__col');
    const colB = el('div', 'team-squad__col');
    wrap.replaceChildren(colA, colB);
    if (sides.length) colA.appendChild(renderTeamEleven(teamId, sides, byId, open, gone, squad?.injured || new Map()));
    const cover = renderTeamCoverage(teamId, leagueDepth(report, lineupsDoc, players, squadsDoc), open);
    if (cover) colA.appendChild(cover);
    const top = renderTeamTopPlayers(teamId, current, open);
    if (top) colB.appendChild(top);
    if (entries.length) colB.appendChild(renderTeamSquadList(entries, sides.length, open));
  });
}

function renderTeamEleven(teamId, sides, byId, open, gone, injured = new Map()) {
  const usual = teamUsualEleven(sides, gone, injured);
  const last = sides[sides.length - 1];
  const section = el('div', 'team-section team-eleven');
  const head = el('div', 'team-section__header');
  head.appendChild(el('div', 'label', t('team.xi.title')));
  const modes = el('div', 'switch switch--compact');
  modes.setAttribute('role', 'group');
  modes.setAttribute('aria-label', t('team.xi.title'));
  head.appendChild(modes);
  section.appendChild(head);
  const meta = el('div', 'team-eleven__meta');
  const body = el('div', 'team-eleven__body');
  section.append(meta, body);
  const captainOf = (rows) => {
    let best = null;
    for (const [pid] of rows) {
      const capt = byId.get(pid)?.ext?.capt || 0;
      if (capt > 0 && (!best || capt > best.capt)) best = { pid, capt };
    }
    return best?.pid || null;
  };
  const draw = () => {
    const mode = teamSquadXi === 'last' || !usual ? 'last' : 'usual';
    for (const b of modes.children) b.setAttribute('aria-pressed', String(b.dataset.mode === mode));
    if (mode === 'usual') {
      meta.replaceChildren(el('strong', 'team-eleven__shape', usual.formation || '–'));
      const rows = usual.starters.map((row) => [row[0], byId.get(row[0])?.name || row[1], ...row.slice(2)]);
      body.replaceChildren(renderSquadPitch(rows, usual.formation, {
        teamId,
        captainId: captainOf(usual.starters),
        pill: ([pid]) => {
          const r = byId.get(pid)?.rating;
          return r != null ? { text: Number(r).toFixed(1), cls: lineupRatingClass(r) } : null;
        },
        tip: ([pid, name]) => `<b>${esc(name)}</b><br>${esc(t('team.xi.starts', { n: usual.starts.get(pid) || 0, total: usual.matches }))}`
          + (injured.has(pid) ? `<br>${esc(injuryLine(injured.get(pid)))}` : ''),
        injured,
        onClick: open,
      }));
    } else {
      const { side, match, home } = last;
      const opp = shortName(home ? match.away : match.home);
      const gf = home ? match.home_goals : match.away_goals;
      const ga = home ? match.away_goals : match.home_goals;
      const res = gf > ga ? 'w' : gf < ga ? 'l' : 'd';
      const score = el('span', `team-last__score team-eleven__score form__chip--${res}`, `${gf}–${ga}`);
      const when = new Date(`${match.date}T12:00:00Z`).toLocaleDateString(localeDate(), { day: 'numeric', month: 'short' });
      meta.replaceChildren(
        el('strong', 'team-eleven__shape', side.formation || '–'),
        el('span', 'team-eleven__match', `${t(home ? 'team.xi.home' : 'team.xi.away', { opponent: opp })} · ${when}`),
        score,
      );
      const capt = side.starters.find((row) => row[12]?.c)?.[0] || null;
      const rows = side.starters.map((row) => [row[0], byId.get(row[0])?.name || row[1], ...row.slice(2)]);
      body.replaceChildren(renderSquadPitch(rows, side.formation, {
        teamId,
        captainId: capt,
        pill: (row) => (row[4] != null ? { text: Number(row[4]).toFixed(1), cls: lineupRatingClass(row[4]) } : null),
        tip: (row) => `<b>${esc(row[1])}</b>${row[5] ? `<br>${row[5]}'` : ''}`,
        onClick: open,
      }));
    }
  };
  if (usual) {
    for (const [key, label] of [['usual', t('team.xi.usual')], ['last', t('team.xi.last')]]) {
      const b = el('button', '', label);
      b.type = 'button';
      b.dataset.mode = key;
      b.addEventListener('click', () => { teamSquadXi = key; draw(); });
      modes.appendChild(b);
    }
  } else modes.remove();
  draw();
  return section;
}

function renderTeamTopPlayers(teamId, players, open) {
  const cats = teamTopPlayers(players, teamId);
  if (!cats.length) return null;
  const section = el('div', 'team-section team-top');
  const head = el('div', 'team-section__header');
  head.appendChild(el('div', 'label', t('team.topPlayers')));
  section.appendChild(head);
  const grid = el('div', 'team-top__grid');
  for (const { key, pill, rows } of cats) {
    const cat = el('div', 'team-top__cat');
    cat.appendChild(el('div', 'team-top__label', t(`team.top.${key}`)));
    const list = el('ol', 'team-top__list');
    rows.forEach(({ player, v, value }, i) => {
      const li = el('li', `team-top__row${i ? '' : ' is-first'}`);
      const b = el('button', 'team-top__btn');
      b.type = 'button';
      b.addEventListener('click', () => open(player.id));
      b.appendChild(el('span', 'team-top__name', pitchPlayerName(player.name)));
      b.appendChild(pill ? el('span', `lineup-row__rating team-top__val ${lineupRatingClass(v)}`, value) : el('span', 'team-top__val', value));
      li.appendChild(b);
      list.appendChild(li);
    });
    cat.appendChild(list);
    grid.appendChild(cat);
  }
  section.appendChild(grid);
  return section;
}

/* Coverage card: the club's Elo with one regular out and its rank on that, a curve of its Elo with up to
   DEPTH_CURVE_OUT out against the clubs around it, then each line's places from starter to the coach's
   likeliest stand-in (the others in a tip). Dots: blue under DEPTH_GOOD_ELO, red over DEPTH_BAD_ELO. */
function renderTeamCoverage(teamId, league, open) {
  const mine = league.get(String(teamId));
  if (!mine) return null;
  const all = [...league.values()];
  const section = el('div', 'team-section team-cover');
  const head = el('div', 'team-section__header');
  const label = el('div', 'label', t('team.cover.title'));
  head.appendChild(label);
  section.appendChild(head);
  const weights = { regular: num(DEPTH_PER_REGULAR, 1), gap: num(DEPTH_PER_GAP, 1) };
  if (typeof attachTip === 'function') attachTip(label, esc(t('team.cover.tip', weights)));
  const loss = (v) => (Math.round(v) > 0 ? `−${Math.round(v)}` : '0');
  const band = (s) => (!s.standIns.length || s.elo > DEPTH_BAD_ELO ? 'is-bad' : s.elo < DEPTH_GOOD_ELO ? 'is-good' : 'is-mid');

  const sum = el('div', 'team-cover__sum');
  const big = el('div', 'team-cover__big');
  big.append(el('strong', 'team-cover__elo', String(Math.round(mine.oneOut))), el('span', 'team-cover__unit', t('team.cover.oneOut')));
  const side = el('div', 'team-cover__side');
  side.append(
    el('span', 'team-cover__rank', t('team.cover.rank', { rank: 1 + all.filter((c) => c.oneOut > mine.oneOut + 1e-9).length, n: all.length })),
    el('span', 'team-cover__caption', t('team.cover.perOut', { n: loss(mine.loss) })),
  );
  sum.append(big, side);
  section.appendChild(sum);

  const chart = svgEl('svg', { class: 'team-cover__chart', role: 'img', 'aria-label': t('team.cover.chart') });
  section.appendChild(chart);
  const curve = depthCurve(mine);
  let drawnAt = 0;
  const draw = () => {
    const width = Math.round(chart.getBoundingClientRect().width);
    if (!width || width === drawnAt) return;
    drawnAt = width;
    _drawDepthCurve(chart, width, mine, curve, all);
  };
  if (typeof ResizeObserver === 'function') new ResizeObserver(draw).observe(chart);
  else if (typeof requestAnimationFrame === 'function') requestAnimationFrame(draw);

  const nameCell = (player, name, cls) => {
    if (!player) return el('span', `${cls} team-cover__name`, pitchPlayerName(name));
    const b = el('button', `${cls} team-cover__name`, pitchPlayerName(player.name || name));
    b.type = 'button';
    b.addEventListener('click', () => open(player.id));
    return b;
  };
  for (const line of DEPTH_LINES) {
    if (mine.lines[line] == null) continue;
    const group = el('div', 'team-cover__group');
    const lh = el('div', 'team-cover__line');
    lh.append(el('span', 'team-cover__label', t(`team.cover.${line}`)), el('span', 'team-cover__lineval', loss(mine.lines[line])));
    group.appendChild(lh);
    for (const s of mine.slots.filter((x) => x.line === line)) {
      const row = el('div', 'team-cover__slot');
      const starter = el('span', 'team-cover__starter');
      starter.appendChild(nameCell({ id: s.pid, name: s.name }, s.name, 'team-cover__who'));
      if (s.injury != null) starter.appendChild(_injuryIcon('team-roster__inj'));
      const arrow = el('span', 'team-cover__arrow', '→');
      arrow.setAttribute('aria-hidden', 'true');
      const sub = el('span', 'team-cover__sub');
      const first = s.standIns[0];
      if (!first) sub.appendChild(el('span', 'team-cover__who team-cover__none', t('team.cover.none')));
      else {
        sub.appendChild(nameCell(first.row.player, first.row.name, 'team-cover__who'));
        const more = s.standIns.filter((x) => x.p >= 0.05).slice(0, 5);
        if (more.length > 1 || first.p < 0.95) {
          const tip = more.map((x) => `${esc(pitchPlayerName(x.row.player?.name || x.row.name))} <b>${Math.round(100 * x.p)} %</b>`).join('<br>');
          const chip = el('span', 'team-cover__more', more.length > 1 ? `+${more.length - 1}` : `${Math.round(100 * first.p)} %`);
          chip.tabIndex = 0;
          if (typeof attachTip === 'function') attachTip(chip, tip);
          sub.appendChild(chip);
        }
      }
      row.append(el('i', `team-cover__dot ${band(s)}`), starter, arrow, sub, el('span', 'team-cover__v', loss(s.elo)));
      group.appendChild(row);
    }
    section.appendChild(group);
  }
  const key = el('div', 'team-cover__key');
  for (const [cls, text] of [
    ['is-good', t('team.cover.keyGood', { n: DEPTH_GOOD_ELO })],
    ['is-mid', `${DEPTH_GOOD_ELO}–${DEPTH_BAD_ELO}`],
    ['is-bad', t('team.cover.keyBad', { n: DEPTH_BAD_ELO })],
  ]) {
    const item = el('span', 'team-cover__keyitem');
    item.append(el('i', `team-cover__dot ${cls}`), document.createTextNode(text));
    key.appendChild(item);
  }
  section.appendChild(key);
  return section;
}

/* The curve: the club's Elo by regulars out, the clubs around it as faint rules. */
function _drawDepthCurve(svg, width, mine, curve, all) {
  const height = 140;
  const pad = { top: 16, right: 76, bottom: 32, left: 10 };
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  svg.setAttribute('height', String(height));
  svg.replaceChildren();
  const lo = Math.min(...curve);
  const hi = Math.max(...curve);
  // The clubs the curve passes, and the nearest above and below it (within 90 Elo), four at most.
  const others = all.filter((c) => c.id !== mine.id);
  const inside = others.filter((c) => c.rating >= lo && c.rating <= hi);
  const above = others.filter((c) => c.rating > hi && c.rating <= hi + 90).sort((a, b) => a.rating - b.rating)[0];
  const below = others.filter((c) => c.rating < lo && c.rating >= lo - 90).sort((a, b) => b.rating - a.rating)[0];
  const rivals = [above, below, ...inside.sort((a, b) => Math.abs(a.rating - (lo + hi) / 2) - Math.abs(b.rating - (lo + hi) / 2))]
    .filter(Boolean).slice(0, 4);
  const yMin = Math.min(lo, ...rivals.map((c) => c.rating)) - 6;
  const yMax = Math.max(hi, ...rivals.map((c) => c.rating)) + 6;
  const x = (k) => pad.left + (k / (curve.length - 1)) * (width - pad.left - pad.right);
  const y = (v) => pad.top + ((yMax - v) / (yMax - yMin || 1)) * (height - pad.top - pad.bottom);
  const add = (tag, attrs, text) => {
    const node = svgEl(tag, attrs);
    if (text != null) node.textContent = text;
    svg.appendChild(node);
    return node;
  };
  const placed = [];
  for (const c of rivals.sort((a, b) => b.rating - a.rating)) {
    const yy = y(c.rating);
    add('line', { class: 'team-cover__rival', x1: pad.left, x2: width - pad.right + 6, y1: yy, y2: yy });
    if (placed.every((p) => Math.abs(p - yy) >= 12)) {
      placed.push(yy);
      const name = typeof shortName === 'function' ? shortName(c.name || '') : c.name;
      add('text', { class: 'team-cover__rivalname', x: width - pad.right + 10, y: yy + 4 }, name);
    }
  }
  add('polyline', { class: 'team-cover__curve', points: curve.map((v, k) => `${x(k).toFixed(1)},${y(v).toFixed(1)}`).join(' ') });
  curve.forEach((v, k) => {
    add('circle', { class: 'team-cover__point', cx: x(k), cy: y(v), r: 3.5 });
    add('text', { class: 'team-cover__tick', x: x(k), y: height - 6, 'text-anchor': 'middle' }, String(k));
  });
  add('text', { class: 'team-cover__val', x: x(0), y: y(curve[0]) - 8, 'text-anchor': 'start' }, String(Math.round(curve[0])));
  const last = curve.length - 1;
  add('text', { class: 'team-cover__val', x: x(last), y: y(curve[last]) + 16, 'text-anchor': 'end' }, String(Math.round(curve[last])));
  add('text', { class: 'team-cover__tick', x: width - pad.right + 10, y: height - 6 }, t('team.cover.out'));
}

/* The squad by line, most minutes first, those yet to play last: the bar is a player's share of the club's
   minutes; a cross marks an injury, with fotmob's expected return in its tip. */
function renderTeamSquadList(entries, matches, open) {
  const section = el('div', 'team-section team-roster');
  const head = el('div', 'team-section__header');
  head.appendChild(el('div', 'label', t('team.squad.title')));
  section.appendChild(head);
  const cols = el('div', 'team-roster__row team-roster__cols');
  cols.setAttribute('aria-hidden', 'true');
  cols.append(el('span', 'team-roster__num', '#'), el('span', 'team-roster__name', ''), el('span', 'team-roster__bar', t('team.squad.mins')),
    el('span', 'team-roster__apps', t('team.squad.apps')), el('span', 'team-roster__rating', t('team.squad.rating')));
  section.appendChild(cols);
  const total = Math.max(1, matches) * 90;
  for (const line of ['gk', 'def', 'mid', 'fwd']) {
    const group = entries.filter((e) => e.line === line)
      .sort((a, b) => (b.player?.mins || 0) - (a.player?.mins || 0) || (a.shirt ?? 999) - (b.shirt ?? 999));
    if (!group.length) continue;
    section.appendChild(el('div', 'team-roster__line', t(`team.squad.${line}`)));
    for (const { name, shirt, injury, player: p } of group) {
      const row = el(p ? 'button' : 'div', `team-roster__row${p ? '' : ' is-unplayed'}${injury != null ? ' is-injured' : ''}`);
      if (p) {
        row.type = 'button';
        row.addEventListener('click', () => open(p.id));
      }
      const bar = el('span', 'team-roster__bar');
      if (p?.mins > 0) {
        const fill = el('i', 'team-roster__fill');
        fill.style.width = `${(Math.min(1, p.mins / total) * 100).toFixed(1)}%`;
        bar.appendChild(fill);
      }
      const nameCell = el('span', 'team-roster__name');
      nameCell.appendChild(el('span', 'team-roster__text', name));
      if (injury != null) nameCell.appendChild(_injuryIcon('team-roster__inj'));
      const rating = p?.rating != null
        ? el('span', `lineup-row__rating team-roster__rating ${lineupRatingClass(p.rating)}`, Number(p.rating).toFixed(1))
        : el('span', 'team-roster__rating is-none', '–');
      row.append(
        el('span', 'team-roster__num', shirt != null ? String(shirt) : ''),
        nameCell,
        bar,
        el('span', 'team-roster__apps', p ? String(p.apps ?? 0) : '–'),
        rating,
      );
      const facts = [p ? t('team.squad.aria', { mins: p.mins, apps: p.apps ?? 0, starts: p.starts ?? 0 }) : t('team.squad.unplayed')];
      if (injury != null) facts.push(injuryLine(injury));
      row.setAttribute('aria-label', `${name}: ${facts.join(' · ')}`);
      if (typeof attachTip === 'function') attachTip(row, `<b>${esc(name)}</b><br>${facts.map(esc).join('<br>')}`);
      section.appendChild(row);
    }
  }
  return section;
}

function renderTeamGlance(teamId, report, container) {
  const mine = (m) => String(m.home_id) === String(teamId) || String(m.away_id) === String(teamId);
  const upcoming = [...(report.fixtures || [])].filter(mine).sort((a, b) => String(a.date).localeCompare(String(b.date))).slice(0, 3);
  const next = upcoming[0];
  const last = [...(report.results || [])].filter((m) => mine(m) && m.home_goals != null)
    .sort((a, b) => a.date.localeCompare(b.date)).slice(-5);
  if (!next && !last.length) return;
  const section = el('div', 'team-section team-glance');
  if (next) {
    const card = el('div', 'team-card');
    // A phone shows the first of the three (team.css).
    const several = upcoming.length > 1 && !window.matchMedia('(max-width: 760px)').matches;
    card.appendChild(el('div', 'label', t(several ? 'team.nextMatches' : 'team.nextMatch')));
    const list = el('div', 'team-matches');
    const changes = buildRatingChanges(state.careers);
    upcoming.forEach((fixture, i) => {
      const line = teamMatchRow(fixture, teamId, report, changes);
      if (i) line.classList.add('team-match--later');
      list.appendChild(line);
    });
    card.appendChild(list);
    const nextOppId = String(next.home_id) === String(teamId) ? next.away_id : next.home_id;
    const nextOppName = shortName(String(next.home_id) === String(teamId) ? next.away : next.home);
    if (nextOppId && typeof openCompareWith === 'function') {
      const cmp = setArrowLabel(el('button', 'team-mini__full team-next__compare'), t('team.compareNext', { opponent: nextOppName }), 14);
      cmp.type = 'button';
      cmp.addEventListener('click', () => openCompareWith(teamId, nextOppId));
      card.appendChild(cmp);
    }
    section.appendChild(card);
  }
  if (last.length) {
    const card = el('div', 'team-card team-card--last');
    card.appendChild(el('div', 'label', t('team.lastFive', { n: last.length })));
    const chips = el('div', 'team-last');
    for (const match of last) {
      const home = String(match.home_id) === String(teamId);
      const [scored, conceded] = home ? [match.home_goals, match.away_goals] : [match.away_goals, match.home_goals];
      const letter = scored > conceded ? 'W' : scored < conceded ? 'L' : 'D';
      const opponent = home ? match.away : match.home;
      const opponentId = home ? match.away_id : match.home_id;
      const item = el('button', 'team-last__item');
      item.type = 'button';
      item.title = `${match.home} ${match.home_goals}–${match.away_goals} ${match.away} · ${formatDate(match.date)}`;
      item.setAttribute('aria-label', item.title);
      // The club's own goals first, as in the results list below; the chip's colour says how it went.
      item.appendChild(el('span', `team-last__score form__chip--${letter.toLowerCase()}`, `${scored}–${conceded}`));
      const crest = teamLogo(opponentId, opponent);
      if (crest) item.appendChild(crest);
      item.appendChild(el('span', 'team-last__opp', shortName(opponent)));
      // The chip is the match: it opens the match view (the opponent's page
      // is one tap further, from the match header).
      if (match.match_id) item.dataset.matchOpen = String(match.match_id);
      item.addEventListener('click', () => (typeof openMatchView === 'function' && match.match_id
        ? openMatchView(match.match_id, item) : openTeamView(opponentId, opponent)));
      chips.appendChild(item);
    }
    card.appendChild(chips);
    section.appendChild(card);
  }
  container.appendChild(section);
}

/* The division's table in three rows: the club's, with the club above and the
   one below (or the three leading places for the leader), and a link to the
   whole. Short columns -- played, goal difference, points -- so it fits. */
function renderTeamMiniTable(row, report, container) {
  if (!row) return;
  const preseason = report.table.length > 0 && report.table.every((r) => r.played === 0);
  const table = preseason
    ? [...report.table].sort((a, b) => (b.expected_points ?? 0) - (a.expected_points ?? 0) || b.rating - a.rating)
    : [...report.table].sort((a, b) => a.position - b.position);
  const at = table.findIndex((r) => r.team_id === row.team_id);
  if (at < 0 || table.length < 3) return;
  // Five rows with the club in the middle, of which a phone keeps three.
  const wide = Math.min(5, table.length);
  const from = Math.max(0, Math.min(at - Math.floor(wide / 2), table.length - wide));
  const near = Math.max(0, Math.min(at - 1, table.length - 3));
  const section = el('div', 'team-section team-mini-card');
  const head = el('div', 'team-section__header');
  head.appendChild(el('div', 'label', preseason ? `${report.league.name} · ${t('overview.standingsPreseason')}` : report.league.name));
  const full = setArrowLabel(el('button', 'team-mini__full'), t('team.fullTable'), 14);
  full.type = 'button';
  full.addEventListener('click', () => {
    if (preseason && typeof toggleTableView === 'function') toggleTableView('prediction');
    else switchView('table');
  });
  head.appendChild(full);
  section.appendChild(head);
  const grid = el('div', 'team-mini');
  const line = (cls, cells) => {
    const r = el(cls.includes('head') ? 'div' : 'button', `team-mini__row ${cls}`);
    if (r.tagName === 'BUTTON') r.type = 'button';
    cells.forEach((cell, i) => r.appendChild(typeof cell === 'string' ? el('span', i === 1 ? 'team-mini__club' : 'team-mini__num', cell) : cell));
    return r;
  };
  if (preseason) {
    grid.classList.add('team-mini--preseason');
    grid.appendChild(line('team-mini__head', ['#', t('table.col.club'), t('table.col.ratingShort'), t('th.expected_pointsShort')]));
    table.slice(from, from + wide).forEach((r, k) => {
      const club = el('span', 'team-mini__club');
      const crest = teamLogo(r.team_id, r.team, true);
      if (crest) club.appendChild(crest);
      club.appendChild(el('span', '', r.team));
      const far = from + k < near || from + k >= near + 3;
      const entry = line(`${r.team_id === row.team_id ? 'is-own' : ''}${far ? ' team-mini__row--far' : ''}`,
        [String(from + k + 1), club, num(Math.round(r.rating)), num(r.expected_points, 0)]);
      if (r.team_id !== row.team_id) entry.addEventListener('click', () => openTeamView(r.team_id, r.team));
      else entry.disabled = true;
      grid.appendChild(entry);
    });
  } else {
    // Wins, draws and losses are for a wide screen: the phone keeps P, GD, Pts.
    const record = (cells) => [
      cells[0], cells[1], cells[2],
      ...cells.slice(3, 6).map((v) => el('span', 'team-mini__num team-mini__extra', v)),
      cells[6], cells[7],
    ];
    grid.appendChild(line('team-mini__head', record(['#', t('table.col.club'), t('team.mini.played'), t('form.W'), t('form.D'), t('form.L'), t('team.gd'), t('team.mini.pts')])));
    table.slice(from, from + wide).forEach((r, k) => {
      const club = el('span', 'team-mini__club');
      const crest = teamLogo(r.team_id, r.team, true);
      if (crest) club.appendChild(crest);
      club.appendChild(el('span', '', r.team));
      const far = from + k < near || from + k >= near + 3;
      const entry = line(`${r.team_id === row.team_id ? 'is-own' : ''}${far ? ' team-mini__row--far' : ''}`,
        record([String(r.position), club, String(r.played), String(r.wins ?? ''), String(r.draws ?? ''), String(r.losses ?? ''),
          signed(r.goal_difference), String(r.points)]));
      if (r.team_id !== row.team_id) entry.addEventListener('click', () => openTeamView(r.team_id, r.team));
      else entry.disabled = true;
      grid.appendChild(entry);
    });
  }
  section.appendChild(grid);
  container.appendChild(section);
}

/* Where the club finished in its last ten seasons, as a line: the best place at
   the top, a circle on each year with its place, the line green where the club
   rose, red where it fell. The divisions share one scale, Eliteserien above
   OBOS-ligaen under a dashed rule, so a relegation is a drop through it; the
   division is the circle's colour, a title the gold, the season in play lit.
   After the club app's "historical table positions". */
function renderTeamPositions(career, container) {
  const seasons = (career?.seasons || []).slice(-10);
  if (seasons.length < 2) return;
  const LEAGUE_SIZE = 16;
  const tierOf = (record) => (record.league === 'eliteserien' ? 1 : 2);
  const rankOf = (record) => record.position + (tierOf(record) === 2 ? LEAGUE_SIZE : 0);
  const ranks = seasons.map(rankOf);
  const low = Math.min(...ranks);
  const high = Math.max(...ranks);
  const span = Math.max(high - low, 3);
  const W = 340;
  const gutter = 56; // the left, where the divisions are named
  const edge = 20;
  const top = 16;
  const bottom = 26;
  const H = Math.round(Math.min(180, Math.max(104, 48 + span * 7)));
  const x = (index) => gutter + (index / (seasons.length - 1)) * (W - gutter - edge);
  const y = (rank) => top + ((rank - low) / span) * (H - top - bottom);

  const section = el('div', 'team-section team-positions-card');
  section.appendChild(el('div', 'label', t('team.positions')));
  const svg = svgEl('svg', { class: 'team-positions', viewBox: `0 0 ${W} ${H}`, role: 'img' });
  svg.setAttribute('aria-label', seasons.map((r) => `${r.season} #${r.position}`).join(', '));

  // The rule between the divisions, when the line crosses it.
  if (low <= LEAGUE_SIZE && high > LEAGUE_SIZE) {
    const rule = y(LEAGUE_SIZE + 0.5);
    svg.appendChild(svgEl('line', { class: 'team-positions__rule', x1: 0, x2: W, y1: rule, y2: rule }));
    const up = svgEl('text', { class: 'team-positions__tier', x: 2, y: rule - 4 });
    up.textContent = 'ELITE';
    const down = svgEl('text', { class: 'team-positions__tier', x: 2, y: rule + 11 });
    down.textContent = 'OBOS';
    svg.append(up, down);
  }
  for (let i = 1; i < seasons.length; i += 1) {
    const change = ranks[i - 1] - ranks[i];
    svg.appendChild(svgEl('line', {
      class: `team-positions__seg team-positions__seg--${change > 0 ? 'up' : change < 0 ? 'down' : 'flat'}`,
      x1: x(i - 1), y1: y(ranks[i - 1]), x2: x(i), y2: y(ranks[i]),
    }));
  }
  seasons.forEach((record, i) => {
    const group = svgEl('g', { class: `team-positions__item${i === seasons.length - 1 ? ' is-now' : ''}` });
    const title = svgEl('title');
    title.textContent = `${record.season} \u00b7 ${record.league_name} \u00b7 #${record.position}`;
    const crowned = tierOf(record) === 1 && record.position === 1;
    group.append(
      title,
      svgEl('circle', { class: `team-positions__dot team-positions__dot--${crowned ? 'champion' : `tier${tierOf(record)}`}`, cx: x(i), cy: y(ranks[i]), r: 11 }),
    );
    const number = svgEl('text', { class: 'team-positions__num', x: x(i), y: y(ranks[i]) });
    number.textContent = String(record.position);
    const year = svgEl('text', { class: 'team-positions__year', x: x(i), y: H - 8 });
    year.textContent = String(record.season);
    group.append(number, year);
    svg.appendChild(group);
  });
  section.appendChild(svg);
  container.appendChild(section);
}

/* Home and away side by side: the season's record and goals from each, for a
   wide screen (a phone has the results list and the table for this). */
function renderTeamSplit(teamId, report, container) {
  const split = { home: { p: 0, w: 0, d: 0, l: 0, gf: 0, ga: 0 }, away: { p: 0, w: 0, d: 0, l: 0, gf: 0, ga: 0 } };
  for (const m of report.results || []) {
    if (m.home_goals == null) continue;
    const home = String(m.home_id) === String(teamId);
    if (!home && String(m.away_id) !== String(teamId)) continue;
    const side = split[home ? 'home' : 'away'];
    const [gf, ga] = home ? [m.home_goals, m.away_goals] : [m.away_goals, m.home_goals];
    side.p += 1;
    side.gf += gf;
    side.ga += ga;
    side[gf > ga ? 'w' : gf < ga ? 'l' : 'd'] += 1;
  }
  if (!split.home.p && !split.away.p) return;
  const section = el('div', 'team-section team-split');
  section.appendChild(el('div', 'label', t('team.homeAway')));
  const grid = el('div', 'team-split__grid');
  const cells = (cls, values) => values.forEach((v, i) => grid.appendChild(el('span', `team-split__cell${i ? ' num' : ''} ${cls}`, v)));
  cells('team-split__head', ['', t('team.mini.played'), t('form.W'), t('form.D'), t('form.L'), t('team.gf'), t('team.ga'), t('team.mini.pts')]);
  for (const key of ['home', 'away']) {
    const x = split[key];
    const labelCell = el('span', 'team-split__cell team-split__label');
    labelCell.append(venueIcon(key === 'home', { badge: false }), el('span', '', t(`team.${key}`)));
    grid.appendChild(labelCell);
    [x.p, x.w, x.d, x.l, x.gf, x.ga, x.w * 3 + x.d].forEach((v) => {
      grid.appendChild(el('span', 'team-split__cell num', String(v)));
    });
  }
  section.appendChild(grid);
  container.appendChild(section);
}

/* Left-column top strip: 4 compact table stats (Position, Points, GD, Played). */
function renderTeamTableStats(row, career, container, report = null) {
  if (row) {
    const table = el('dl', 'team-stats');
    const preseason = row.played === 0 && (!report || report.table.every((r) => r.played === 0));
    if (preseason && report) {
      const projected = [...report.table].sort((a, b) => (b.expected_points ?? 0) - (a.expected_points ?? 0) || b.rating - a.rating);
      const projRank = projected.findIndex((r) => r.team_id === row.team_id) + 1;
      const slug = report.league.slug;
      const topBand = report.league.bands.find((b) => b.tone === 'top');
      const relBand = report.league.bands.find((b) => b.tone === 'relegation');
      const upChance = slug === 'obosligaen' && topBand ? bandChance(row, topBand, slug) : (row.position_probabilities?.[0] ?? 0);
      const downChance = relBand ? bandChance(row, relBand, slug) : 0;
      table.appendChild(summaryStat(t('team.projectedPos'), rankText(projRank || row.position)));
      table.appendChild(summaryStat(t('th.expected_pointsShort'), num(row.expected_points, 1)));
      table.appendChild(summaryStat(t(slug === 'obosligaen' ? 'th.up.obos' : 'th.up.es'), pct(upChance, upChance < 0.1 ? 1 : 0)));
      table.appendChild(summaryStat(t('th.down'), pct(downChance, downChance < 0.1 ? 1 : 0)));
    } else {
      table.appendChild(summaryStat(t('team.position'), rankText(row.position)));
      table.appendChild(summaryStat(t('team.points'), String(row.points)));
      table.appendChild(summaryStat(t('team.gd'), signed(row.goal_difference)));
      table.appendChild(summaryStat(t('team.played'), String(row.played)));
    }
    container.appendChild(table);
  } else if (career) {
    const table = el('dl', 'team-stats');
    table.appendChild(summaryStat(t('team.matches'), String(career.points.length)));
    container.appendChild(table);
  }
}

/* On a phone the club's name shares its row with the back button, crest and three
   actions, so a long word (Kristiansund, Strømsgodset) may not fit at full size. Step the
   size down a pixel at a time until no word runs past the name's box, never below 13px:
   the name wraps between words, never inside one. Measured again when the box resizes. */
function fitClubName(nameEl) {
  const fit = () => {
    nameEl.style.fontSize = '';
    if (!nameEl.isConnected || !window.matchMedia('(max-width: 760px)').matches) return;
    let size = parseFloat(getComputedStyle(nameEl).fontSize);
    while (nameEl.scrollWidth > nameEl.clientWidth + 0.5 && size > 13) {
      size -= 1;
      nameEl.style.fontSize = `${size}px`;
    }
  };
  requestAnimationFrame(fit);
  if (window.ResizeObserver) {
    let width = 0;
    new ResizeObserver(([entry]) => {
      const next = Math.round(entry.contentRect.width);
      if (next !== width) { width = next; fit(); }
    }).observe(nameEl);
  }
}

/* Right-column top strip: Attack & Defence relative to division average. */
function renderTeamStrength(row, report, container) {
  if (!row) return;
  const xg = el('dl', 'team-stats team-stats--xg');
  xg.appendChild(xgStat(t('team.attack'), t('team.attackHint'), row.attack, report.table.map((r) => r.attack), true));
  xg.appendChild(xgStat(t('team.defence'), t('team.defenceHint'), row.defence, report.table.map((r) => r.defence), false));
  container.appendChild(xg);
}

/* The arrow beside a rating: how far the rating moved over the club's last
   five matches -- the five the table's form column shows, which it tracks
   best (r 0.85 against the points in them; 3 matches 0.65, 8 matches 0.73).
   A plain total reads at once ("+12 over the last 5") and swings between
   rising and falling from one match to the next only 2.5 % of the time.
   Cut-offs from every club-season since 2015: steady within ±8 (about 30 %
   of matches), fast beyond ±20 (about 30 %). */
const TREND_MATCHES = 5;
const TREND_CUTS = { mild: 8, strong: 20 };

/* xG form, the team view's second line: per match, K * (xG-implied score -
   expected score), the rating change the chances alone would have produced
   (`xg_form` in the results, from pipeline.xg_form). It is the signal that
   looks ahead -- a recent average tracks the next few matches (r ~0.17) where
   rating changes, mostly result luck, do not (~0.05; both measured over six
   matches). Weights 0.2..0.6 over the last 5 matches, the window of the
   rating trend and the form column, so the latest three carry 75 %. */
const FORM_WEIGHTS = [0.2, 0.3, 0.4, 0.5, 0.6];
const FORM_CUTS = { mild: 1, strong: 4 };

function teamMatchSeries(teamName, report) {
  const results = [...(report.results || [])].sort((a, b) => a.date.localeCompare(b.date));
  const ratingChanges = buildRatingChanges(state.careers);
  const xgForm = [];
  const changes = [];
  for (const r of results) {
    if (r.home_goals == null) continue;
    const isHome = r.home === teamName;
    if (!isHome && r.away !== teamName) continue;
    // Each value with its match, so a tooltip can say which match it was.
    const match = {
      date: r.date,
      opponent: isHome ? r.away : r.home,
      home: isHome,
      goals: isHome ? [r.home_goals, r.away_goals] : [r.away_goals, r.home_goals],
    };
    if (r.xg_form) xgForm.push({ ...match, value: r.xg_form[isHome ? 0 : 1] });
    const info = ratingChanges.get(`${isHome ? r.home_id : r.away_id}|${r.date}`);
    if (info) changes.push({ ...match, value: info.change });
  }
  return { xgForm, changes };
}

/* The matches behind a trend or form figure, newest first: date, opponent,
   home or away, and the score from the club's side. */
function matchesTip(entries, digits) {
  const day = (iso) => new Date(`${iso}T12:00:00Z`).toLocaleDateString(localeDate(), { day: 'numeric', month: 'short' });
  const rows = [...entries].reverse().map((entry) => `<tr><td>${day(entry.date)}</td>`
    + `<td>${entry.opponent} (${t(entry.home ? 'trend.home' : 'trend.away')})</td>`
    + `<td>${entry.goals[0]}–${entry.goals[1]}</td><td>${signed(entry.value, digits)}</td></tr>`).join('');
  return `<br><span class="tooltip__muted">${t('trend.tipLast', { count: entries.length })}</span>`
    + `<table class="tooltip__matches">${rows}</table>`;
}

/* Five degrees: strong rise, rise, steady, fall, strong fall. */
function trendDegree(value, { mild, strong }) {
  const key = value > strong ? 'strongRise' : value > mild ? 'rise' : value >= -mild ? 'steady' : value >= -strong ? 'fall' : 'strongFall';
  return { key, direction: key.replace('strongR', 'strong-r').replace('strongF', 'strong-f') };
}

function computeRatingTrend(teamName, report) {
  if (!teamName) return null;
  const entries = teamMatchSeries(teamName, report).changes.slice(-TREND_MATCHES);
  if (entries.length < TREND_MATCHES) return null;
  const diff = entries.reduce((sum, entry) => sum + entry.value, 0);
  const { key, direction } = trendDegree(diff, TREND_CUTS);
  const label = t(`trend.${key}`);
  const total = signed(diff, 0);
  // One line for the table's arrow and for screen readers; the team view
  // shows `tip`, which adds the matches behind the number.
  const detail = t('trend.detail', { label, n: total });
  const tip = `<b>${label}</b> ${total}${matchesTip(entries, 0)}`;
  return { direction, svg: trendArrowSVG(direction), detail, tip, diff };
}

function computeXgForm(teamName, report) {
  if (!teamName) return null;
  const entries = teamMatchSeries(teamName, report).xgForm.slice(-FORM_WEIGHTS.length);
  if (entries.length < FORM_WEIGHTS.length) return null;
  const diff = entries.reduce((sum, entry, i) => sum + entry.value * FORM_WEIGHTS[i], 0)
    / FORM_WEIGHTS.reduce((a, b) => a + b, 0);
  const { key, direction } = trendDegree(diff, FORM_CUTS);
  const label = t(`form.${key}`);
  const perMatch = signed(diff, 1);
  const tip = `<b>${label}</b> ${t('form.tipPerMatch', { n: perMatch })}${matchesTip(entries, 1)}`;
  return { direction, svg: trendArrowSVG(direction), label, detail: t('form.detail', { label, n: perMatch }), tip };
}

function trendArrowSVG(direction) {
  const rotation = {
    'strong-rise': '0',
    'rise': '45',
    'steady': '90',
    'fall': '135',
    'strong-fall': '180',
  }[direction];

  return `<svg width="1em" height="1em" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" style="transform:rotate(${rotation}deg)"><path d="M12 19V5"/><polyline points="5 12 12 5 19 12"/></svg>`;
}

/* The club's own high-stakes entries: one compact line each, the band carried
   by a dot in its palette colour and the consequence in words ("Win vs Brann
   and the Champions chance is 92%. Lose and it falls to 31%."). Nothing is
   rendered when the club has no entries, so mid-table clubs get no chrome.
   Above them, the next match's stake in the same words, all season; it is
   left out when that match is already listed as decisive for the band. */
function renderTeamStakes(card, report, teamId) {
  const entries = teamStakes(report, teamId);
  let next = nextStake(report, teamId);
  if (next && entries.some((e) => String(e.match_id) === String(next.match_id) && e.band_label === next.band_label)) next = null;
  if (!entries.length && !next) return;
  const box = el('div', 'team-stakes');
  const count = (report.table || []).length || 16;
  const section = (label, items) => {
    const part = el('div', 'team-stakes__part');
    part.appendChild(el('div', 'label', label));
    if (!box.querySelector('.legend') && !('pair' in box.dataset)) part.appendChild(stakeLegend());
    const list = el('ul', 'team-stakes__list');
    for (const entry of items) list.appendChild(stakeRow(entry, report, count));
    part.appendChild(list);
    box.appendChild(part);
  };
  // The fixture list below marks every decisive match with its dot, so this
  // list keeps the few that swing a race most, in date order.
  const swing = (entry) => Math.abs((entry.p_favourable ?? 0) - (entry.p_unfavourable ?? 0));
  // A wide screen has the room: all of them, beside the fixture list.
  const limit = window.matchMedia('(min-width: 961px)').matches ? Infinity : STAKES_SHOWN;
  const byDate = (a, b) => String(a.date).localeCompare(String(b.date));
  const shown = entries.length > limit
    ? [...entries].sort((a, b) => swing(b) - swing(a)).slice(0, limit).sort(byDate)
    : [...entries].sort(byDate);
  if (next && shown.length === 1) box.dataset.pair = '';
  if (next) section(t('stake.next', { date: formatDate(next.date) }), [next]);
  if (shown.length) section(t('stake.title'), shown);
  // Two side by side share one legend, under both.
  if ('pair' in box.dataset) box.appendChild(stakeLegend());
  if (shown.length < entries.length) box.appendChild(el('p', 'team-stakes__more', t('stake.more', { n: entries.length - shown.length })));
  card.appendChild(box);
}
const STAKES_SHOWN = 3;

/* A rival match's entry in words: where the club's chance of the race goes with
   the result that helps it and with the one that hurts it. */
function rivalCopy(entry) {
  const result = (key) => t(`rival.${key}`);
  return {
    main: `${entry.home} – ${entry.away}`,
    sub: t('rival.line', {
      base: pct(entry.p_baseline, 0),
      best: pct(entry.p_helps, 0), bestResult: result(entry.helps),
      worst: pct(entry.p_hurts, 0), worstResult: result(entry.hurts),
    }),
  };
}

/* The three results of a rival match as a decisive match's track draws them: the
   match's home win, draw and away win (blue, grey, red, as the odds bars have
   them), each at the club's chance of the race after it. */
function rivalResults(entry) {
  return [
    { key: 'win', value: entry.p_home_win },
    { key: 'draw', value: entry.p_draw },
    { key: 'loss', value: entry.p_away_win },
  ].filter((result) => result.value != null);
}

/* One rival match, in the decisive matches' form: the race and the match with its
   date on one line, the race's track under it. */
function rivalRow(entry, count) {
  const copy = rivalCopy(entry);
  const band = { first: entry.band_first, last: entry.band_last, tone: entry.band_tone, label: entry.band_label };
  const color = bandColor(band, count);
  const item = el('li', 'stake');
  item.title = `${copy.main} · ${copy.sub}`;
  const head = el('div', 'stake__head');
  const race = el('span', 'stake__race');
  const dot = el('span', 'stake__dot');
  dot.style.background = color;
  race.append(dot, el('span', '', bandEdgeName(band)));
  head.append(race, el('span', 'stake__match', copy.main), el('span', 'stake__when', formatDate(entry.date)));
  item.appendChild(head);
  item.appendChild(stakeTrack(rivalResults(entry), entry.p_baseline, color, entry.band_tone === 'relegation', `${copy.main} · ${copy.sub}`));
  return item;
}

/* The legend of a rival match's track: the match's results, and where the club stands now. */
function rivalLegend() {
  const legend = el('div', 'legend team-match__legend');
  for (const [outcome, key] of [['home', 'next.homeWin'], ['draw', 'next.draw'], ['away', 'next.awayWin']]) {
    const entry = el('span', 'legend__key');
    const swatch = el('span', 'legend__swatch');
    swatch.style.background = `var(--${outcome})`;
    entry.append(swatch, el('span', '', t(key)));
    legend.appendChild(entry);
  }
  const now = el('span', 'legend__key');
  now.append(el('span', 'stake__now-key'), el('span', '', t('stake.now')));
  legend.appendChild(now);
  return legend;
}

/* Other clubs' matches that move a race the club has a chance in, drawn as the
   decisive matches are: the club's chance of the race after each result of the
   match. Nothing is drawn for a club with none (and reports from before
   `rival_watch` have none). */
function renderRivalWatch(card, report, teamId) {
  const entries = ((report && report.rival_watch) || []).filter((entry) => String(entry.team_id) === String(teamId));
  if (!entries.length) return;
  const count = (report.table || []).length || 16;
  const box = el('div', 'team-stakes team-rivals');
  box.appendChild(el('div', 'label', t('rival.title')));
  box.appendChild(rivalLegend());
  const list = el('ul', 'team-stakes__list');
  for (const entry of entries) list.appendChild(rivalRow(entry, count));
  box.appendChild(list);
  card.appendChild(box);
}

/* What a decisive match does to a race, drawn: a track for the club's chance of
   it, 0 to 100 %, a pin where each result would leave it -- win, draw, loss --
   the stretch between them in the race's colour, and a tick where the chance
   stands now. The words stay as the tooltip and the screen reader's. */
function stakeLegend() {
  const legend = teamOddsLegend();
  const now = el('span', 'legend__key');
  now.append(el('span', 'stake__now-key'), el('span', '', t('stake.now')));
  legend.appendChild(now);
  return legend;
}

/* The track of a stake: the chance of the race, 0 to 100 %, a pin where each
   result would leave it (`results`: win, draw, loss, each with the chance it
   leaves), the stretch between them in the race's colour and a tick where the
   chance stands now. The drop's track is mirrored, so that on every race a win
   lands to the right and a loss to the left, the figures printed staying the
   chance of the race itself. `words` is the tooltip and the screen reader's. */
function stakeTrack(results, baseline, color, drop, words) {
  const at = (value) => (drop ? 1 - value : value);
  const track = el('div', 'stake__track');
  track.setAttribute('role', 'img');
  track.setAttribute('aria-label', words);
  const values = results.map((result) => at(result.value));
  const low = Math.min(...values, at(baseline));
  const high = Math.max(...values, at(baseline));
  const span = el('span', 'stake__span');
  span.style.left = `${low * 100}%`;
  span.style.width = `${(high - low) * 100}%`;
  span.style.background = color;
  track.appendChild(span);
  const now = el('span', 'stake__now');
  now.style.left = `${at(baseline) * 100}%`;
  track.appendChild(now);
  for (const result of results) {
    const pin = el('span', `stake__pin stake__pin--${result.key}`);
    pin.style.left = `${at(result.value) * 100}%`;
    track.appendChild(pin);
  }
  // The figures: the two ends of the swing, the lower one's right edge at its
  // pin and the higher one's left edge at its pin, so they never meet; the
  // draw's and the baseline's are in the tooltip, not on the chart.
  const ends = results.filter((result) => result.key !== 'draw').sort((a, b) => at(a.value) - at(b.value));
  const positions = ends.map((r) => at(r.value));
  if (positions.length === 2 && positions[1] - positions[0] < 0.15) {
    if (positions[1] > 0.85) positions[0] = Math.max(0.12, positions[1] - 0.15);
    else positions[1] = Math.min(0.88, positions[0] + 0.15);
  }
  ends.forEach((result, index) => {
    // A race lost outright reads 0 %, not pct's dash for "too small to show".
    const figure = el('span', `stake__figure stake__figure--${result.key}`, result.value < 0.005 ? `0${percentSign()}` : pct(result.value, 0));
    const lower = index === 0;
    const pos = positions[index];
    const near = lower ? pos < 0.1 : pos > 0.9;
    figure.style.left = `${pos * 100}%`;
    figure.style.transform = `translateX(${(lower ? !near : near) ? '-100%' : '0'})`;
    track.appendChild(figure);
  });
  return track;
}

function stakeRow(entry, report, count) {
  const copy = stakeCopy(entry, currentLang);
  const band = { first: entry.band_first, last: entry.band_last, tone: entry.band_tone, label: entry.band_label };
  const color = bandColor(band, count);
  const item = el('li', 'stake');
  item.title = `${copy.main} \u00b7 ${copy.sub}`;

  // Who, where and when, on one line under the race's name.
  const head = el('div', 'stake__head');
  const race = el('span', 'stake__race');
  const dot = el('span', 'stake__dot');
  dot.style.background = color;
  race.append(dot, el('span', '', bandEdgeName(band)));
  const who = el('button', 'stake__who');
  who.type = 'button';
  who.addEventListener('click', () => openTeamView(entry.opponent_id, entry.opponent));
  const crest = teamLogo(entry.opponent_id, entry.opponent, true);
  if (crest) who.appendChild(crest);
  who.appendChild(el('span', '', entry.opponent));
  const legs = stakeLegs(entry, report.fixtures || []);
  const whenEl = el('span', 'stake__when');
  if (legs.length >= 2) {
    whenEl.textContent = legs.map((leg) => formatDate(leg.date)).join(' \u00b7 ');
  } else {
    const isHome = String(entry.home_id) === String(entry.team_id);
    whenEl.append(venueIcon(isHome, { badge: false }), document.createTextNode(` \u00b7 ${formatDate(entry.date)}`));
  }
  head.append(race, who, whenEl);
  item.appendChild(head);

  const drop = entry.band_tone === 'relegation';
  const results = [
    { key: 'win', value: drop ? entry.p_unfavourable : entry.p_favourable },
    { key: 'draw', value: entry.p_draw },
    { key: 'loss', value: drop ? entry.p_favourable : entry.p_unfavourable },
  ].filter((result) => result.value != null);
  const track = stakeTrack(results, entry.p_baseline, color, drop, `${copy.main} · ${copy.sub}`);
  item.appendChild(track);
  return item;
}

/* One tile: the label comes first for screen readers (dt before dd) and the
   CSS lifts the value above it. */
function summaryStat(label, value, title) {
  const item = el('div', 'team-stats__tile');
  if (title) item.title = title;
  item.appendChild(el('dt', 'team-stats__label', label));
  item.appendChild(el('dd', 'team-stats__value', value));
  return item;
}

/* An xG rate as a percentage above or below the division average, the one
   number that says what the rate means. Defence is turned round (conceding
   fewer is the good direction) so + is better on both tiles. The bar
   diverges from a centre line at the average, scaled to the division's
   widest gap; the raw rate stays underneath. */
function xgStat(label, hint, value, division, higherIsBetter) {
  const average = division.reduce((sum, v) => sum + v, 0) / (division.length || 1);
  const relative = (v) => (higherIsBetter ? v / average - 1 : 1 - v / average);
  const share = relative(value);
  const widest = Math.max(...division.map((v) => Math.abs(relative(v))), Math.abs(share)) || 1;
  // The raw rate and the division average sit in the tooltip, not under the bar.
  const raw = t('team.xgRaw', { value: num(value, 2), avg: num(average, 2) });
  const item = summaryStat(label, `${signed(share * 100)}${percentSign()}`, `${hint} · ${raw}`);
  const half = (Math.abs(share) / widest) * 50;
  const bar = el('dd', `team-stats__bar team-stats__bar--${share >= 0 ? 'good' : 'bad'}`);
  bar.setAttribute('aria-hidden', 'true');
  bar.style.setProperty('--from', `${share >= 0 ? 50 : 50 - half}%`);
  bar.style.setProperty('--width', `${half}%`);
  item.appendChild(bar);
  return item;
}

function renderTeamGridRow(teamId, row, report, container) {
  if (!row) return;
  const section = el('div', 'team-section');
  section.appendChild(el('div', 'label', t('team.finishProbs')));

  const wrap = el('div', 'team-grid-row');
  const bands = report.league.bands;
  const count = row.position_probabilities.length;
  // A wide screen shows every place. A phone starts at the first place the club
  // can finish in and ends at the last, and when that is few the cells keep a
  // roomy fixed size, the width beyond them filled with blank cells of the same
  // size rather than left empty (see below, once the row is in the page).
  const phone = window.matchMedia('(max-width: 760px)').matches;
  const open = row.position_probabilities.map((prob, i) => (pctShort(prob) ? i : -1)).filter((i) => i >= 0);
  const [from, to] = phone && open.length ? [open[0], open[open.length - 1]] : [0, count - 1];
  const roomy = to - from < 8;
  wrap.classList.toggle('team-grid-row--roomy', roomy);
  // Never fewer than five cells on a phone: a club whose places lie at the
  // bottom starts earlier, so there are five places to hold them.
  const MIN_CELLS = 5;
  const start = phone && roomy ? Math.max(0, Math.min(from, count - MIN_CELLS)) : from;
  const last = phone && roomy ? count - 1 : to;
  for (let i = start; i <= last; i++) {
    const prob = row.position_probabilities[i];
    const position = i + 1;
    const step = heatStep(prob);
    const cell = el('div', `team-grid-row__cell ${heatTextClass(step)}`.trim());
    cell.style.background = seqStepColor(step);
    cell.textContent = pctShort(prob);
    if (!cell.textContent) cell.classList.add('team-grid-row__cell--empty');

    const band = bandFor(bands, position);
    cell.addEventListener('pointerenter', (event) =>
      showTooltip(event, `<b>${esc(row.team)}</b> ${ordinal(position)}<br>${pct(prob, 2)}` + (band ? `<br>${bandName(band)}` : ''))
    );
    cell.addEventListener('pointermove', moveTooltip);
    cell.addEventListener('pointerleave', hideTooltip);

    const posLabel = el('span', 'team-grid-row__pos', String(position));
    const cellWrap = el('div', 'team-grid-row__cell-wrap');
    cellWrap.appendChild(posLabel);
    cellWrap.appendChild(cell);
    wrap.appendChild(cellWrap);
  }
  section.appendChild(wrap);
  container.appendChild(section);
  // As many blank cells as the row holds whole, never a clipped one.
  if (phone && roomy && wrap.firstElementChild) {
    const gap = 3;
    const size = wrap.firstElementChild.getBoundingClientRect().width;
    const fit = size ? Math.floor((wrap.clientWidth + gap) / (size + gap)) : 0;
    while (wrap.children.length > Math.max(fit, to - start + 1, MIN_CELLS)) wrap.lastElementChild.remove();
    // The count settled at the roomy size, the cells now share the row exactly, so
    // the space either side is the card's own padding however many there are.
    wrap.classList.add('team-grid-row--fill');
  }
  return section;
}

let teamRefereesToken = 0;
async function renderTeamReferees(teamId, teamName, report, content) {
  const token = ++teamRefereesToken;
  const section = el('div', 'team-section team-referees');
  section.appendChild(el('p', 'explore-empty', t('referees.loading')));
  content.appendChild(section);

  if (typeof fetchReferees !== 'function') {
    try {
      await loadScriptsInOrder(['/app/explore-referees-data.js', '/app/explore-referees.js']);
    } catch (error) {
      if (token !== teamRefereesToken) return;
      console.warn('[Team] referees module could not load', error);
      track('load_error', { file: 'explore-referees', message: error.message });
      section.replaceChildren(el('p', 'explore-empty', t('status.retry')));
      return;
    }
    if (token !== teamRefereesToken || state.activeView !== 'team' || state.teamTab !== 'referees' || String(state.teamFocusId) !== String(teamId)) return;
  }

  const payload = await fetchReferees();
  if (token !== teamRefereesToken || state.activeView !== 'team' || state.teamTab !== 'referees' || String(state.teamFocusId) !== String(teamId)) return;

  function drawSection() {
    const prevHeight = section.offsetHeight;
    const prevScroll = window.scrollY;
    if (prevHeight > 0) section.style.minHeight = `${prevHeight}px`;
    section.replaceChildren();
    hideTooltip();
    try {
      const seasons = payload.seasons || [];
      const allSpan = seasons.length >= 2 ? `${seasons[0]}–${seasons[seasons.length - 1]}` : t('referees.scope.all');

      let filtered = refereeFilter(payload.rows, {
        league: report.league.slug,
        season: state.refereeScope === 'season' ? report.league.season : 'all',
        asof: report.league.asof || null,
      });
      let usedEliteserienFallback = false;
      const hasClubInLeague = filtered.some((r) => String(r.home_id) === String(teamId) || String(r.away_id) === String(teamId));
      if (!hasClubInLeague && report.league.slug !== 'eliteserien') {
        const esFiltered = refereeFilter(payload.rows, {
          league: 'eliteserien',
          season: state.refereeScope === 'season' ? report.league.season : 'all',
          asof: report.league.asof || null,
        });
        const esHas = esFiltered.some((r) => String(r.home_id) === String(teamId) || String(r.away_id) === String(teamId));
        const esAny = esHas ? esFiltered : refereeFilter(payload.rows, { league: 'eliteserien', season: 'all', asof: report.league.asof || null });
        if (esAny.some((r) => String(r.home_id) === String(teamId) || String(r.away_id) === String(teamId))) {
          filtered = esAny;
          usedEliteserienFallback = true;
        }
      }

      const clubRows = clubDisciplineRows(filtered);
      const bench = clubDisciplineBenchmarks(clubRows, teamId);

      // Band 1: Header & scope switch
      const head = el('div', 'disc-head');
      const headText = el('div', 'disc-head__text');
      headText.appendChild(el('h3', 'ref-section-title', t('referees.teamCard.title')));
      if (bench) {
        headText.appendChild(el('p', 'disc-head__meta', t('referees.teamCard.meta', {
          n: bench.club.matches,
          rank: rankText(bench.metrics.cardsFor.rank),
          of: bench.clubCount,
        })));
      }
      head.appendChild(headText);
      head.appendChild(refereeSwitchGroup(
        t('referees.scope.label'),
        [['all', allSpan], ['season', String(report.league.season)]],
        state.refereeScope,
        (val) => {
          state.refereeScope = val;
          state.refereeMinMatches = val === 'all' ? 5 : 0;
          state.teamRefereeSelected = null;
          drawSection();
        },
      ));
      section.appendChild(head);

      if (usedEliteserienFallback) {
        section.appendChild(el('p', 'explore-note explore-note--lead', t('referees.teamEliteserienFallback')));
      }

      if (!bench) {
        const empty = el('div', 'disc-empty');
        empty.appendChild(el('p', 'explore-note', t('referees.teamCard.empty')));
        if (state.refereeScope === 'season') {
          const allCheck = refereeFilter(payload.rows, {
            league: usedEliteserienFallback ? 'eliteserien' : report.league.slug,
            season: 'all',
            asof: report.league.asof || null,
          });
          const esAllCheck = report.league.slug !== 'eliteserien'
            ? refereeFilter(payload.rows, { league: 'eliteserien', season: 'all', asof: report.league.asof || null })
            : [];
          const hasAny = [...allCheck, ...esAllCheck].some((r) => String(r.home_id) === String(teamId) || String(r.away_id) === String(teamId));
          if (hasAny) {
            const btn = el('button', 'ref-inline-btn', t('referees.teamCard.showAllSeasons', { span: allSpan }));
            btn.type = 'button';
            btn.addEventListener('click', () => {
              state.refereeScope = 'all';
              state.refereeMinMatches = 5;
              drawSection();
            });
            empty.appendChild(btn);
          }
        }
        section.appendChild(empty);
        return;
      }

      const { club, avg, metrics } = bench;
      const toneClass = (tone) => (tone === 'good' ? 'ref-pos' : tone === 'bad' ? 'ref-neg' : '');
      const deltaBadge = (text, tone) => el('span', `disc-pill disc-pill--${tone}`, text);

      const divergingBar = (metric) => {
        const bar = el('div', 'disc-bar');
        bar.setAttribute('aria-hidden', 'true');
        const fill = el('span', `disc-bar__fill disc-bar__fill--${metric.tone}`);
        const half = Math.abs(metric.ratio) * 50;
        fill.style.left = `${metric.ratio >= 0 ? 50 : 50 - half}%`;
        fill.style.width = `${half}%`;
        if (Math.abs(metric.ratio) > 0.01) fill.style.minWidth = '2px';
        bar.appendChild(fill);
        return bar;
      };

      const rowTipHtml = (label, metric, digits, extra = '') => t('referees.teamCard.rowTip', {
        label,
        val: num(metric.value, digits),
        avg: num(metric.avg, digits),
        diff: signed(metric.diff, digits),
        pct: metric.pct != null ? `, ${signed(metric.pct, 0)}${percentSign()}` : '',
        rank: rankText(metric.rank),
        of: metric.of,
      }) + extra;

      // Band 2: Summary hero strip (3 balanced tiles)
      const hero = el('div', 'disc-hero');
      const buildTile = (label, valText, pillText, tone, footText, valTone = '') => {
        const tile = el('div', 'disc-tile');
        tile.appendChild(el('span', 'disc-tile__label', label));
        const main = el('div', 'disc-tile__main');
        main.appendChild(el('strong', `disc-tile__value${valTone ? ` ${valTone}` : ''}`, valText));
        main.appendChild(deltaBadge(pillText, tone));
        tile.appendChild(main);
        tile.appendChild(el('span', 'disc-tile__foot', footText));
        return tile;
      };

      const mCards = metrics.cardsFor;
      hero.appendChild(buildTile(
        t('referees.teamCard.cards'),
        num(mCards.value, 2),
        mCards.tone === 'neutral' ? t('referees.teamCard.atAvg') : `${signed(mCards.pct, 0)}${percentSign()}`,
        mCards.tone,
        `${t('referees.teamCard.avgShort', { v: num(mCards.avg, 2) })} · ${t('referees.teamCard.rankOf', { rank: rankText(mCards.rank), of: mCards.of })}`,
      ));

      const mNet = metrics.netCards;
      const netLabel = mNet.tone === 'good'
        ? t('referees.teamCard.netAdv')
        : mNet.tone === 'bad'
          ? t('referees.teamCard.netDisadv')
          : t('referees.teamCard.netEven');
      hero.appendChild(buildTile(
        t('referees.teamCard.netCards'),
        signed(mNet.value, 2),
        netLabel,
        mNet.tone,
        `${t('referees.teamCard.avgShort', { v: num(0, 2) })} · ${t('referees.teamCard.rankOf', { rank: rankText(mNet.rank), of: mNet.of })}`,
        toneClass(mNet.tone),
      ));

      const mThird = metrics.foulsPerCard || metrics.cardsAgainst;
      const thirdIsFpc = Boolean(metrics.foulsPerCard);
      const thirdDigits = thirdIsFpc ? 1 : 2;
      hero.appendChild(buildTile(
        t(thirdIsFpc ? 'referees.teamCard.fpc' : 'referees.teamCard.rowCardsAgainst'),
        num(mThird.value, thirdDigits),
        mThird.tone === 'neutral' ? t('referees.teamCard.atAvg') : `${signed(mThird.pct, 0)}${percentSign()}`,
        mThird.tone,
        `${t('referees.teamCard.avgShort', { v: num(mThird.avg, thirdDigits) })} · ${t('referees.teamCard.rankOf', { rank: rankText(mThird.rank), of: mThird.of })}`,
      ));
      section.appendChild(hero);

      // Band 3: Compared to league average diverging benchmark list
      const benchSec = el('div', 'disc-bench');
      const benchHead = el('div', 'disc-bench__head');
      benchHead.appendChild(el('h4', 'disc-subhead', t('referees.teamCard.vsAvg')));
      const legend = el('div', 'disc-legend');
      const legendItem = (swatchCls, label) => {
        const item = el('span', 'disc-legend__item');
        item.append(el('i', swatchCls), el('span', '', label));
        return item;
      };
      legend.append(
        legendItem('disc-legend__dot disc-legend__dot--good', t('referees.teamCard.favourable')),
        legendItem('disc-legend__dot disc-legend__dot--bad', t('referees.teamCard.unfavourable')),
        legendItem('disc-legend__tick', t('referees.teamCard.leagueAvg')),
      );
      benchHead.appendChild(legend);
      benchSec.appendChild(benchHead);

      const axis = el('div', 'disc-bench__axis');
      axis.setAttribute('aria-hidden', 'true');
      axis.appendChild(el('span', '', t('referees.teamCard.perMatchSub')));
      axis.appendChild(el('span', '', ''));
      const axisTrack = el('div', 'disc-axis-track');
      axisTrack.append(
        el('span', '', `← ${t('referees.teamCard.belowAvg')}`),
        el('span', '', t('referees.teamCard.avgCol')),
        el('span', '', `${t('referees.teamCard.aboveAvg')} →`),
      );
      axis.appendChild(axisTrack);
      axis.appendChild(el('span', 'disc-bench__axis-num', '±'));
      axis.appendChild(el('span', 'disc-bench__axis-num', t('referees.teamCard.rankCol')));
      benchSec.appendChild(axis);

      const cardSpecs = [
        { label: t('referees.teamCard.rowCardsFor'), metric: metrics.cardsFor, digits: 2 },
        { label: t('referees.teamCard.rowCardsAgainst'), metric: metrics.cardsAgainst, digits: 2 },
      ].filter((s) => s.metric);
      const foulSpecs = [
        { label: t('referees.teamCard.rowFoulsFor'), metric: metrics.foulsFor, digits: 1 },
        { label: t('referees.teamCard.rowFoulsAgainst'), metric: metrics.foulsAgainst, digits: 1 },
        {
          label: t('referees.teamCard.rowFpc'),
          metric: metrics.foulsPerCard,
          digits: 1,
          extra: club.foulsPerCardAgainst != null ? t('referees.teamCard.fpcOppNote', { opp: num(club.foulsPerCardAgainst, 1) }) : '',
        },
      ].filter((s) => s.metric);

      const list = el('div', 'disc-bench__list');
      const appendBenchRow = (spec, groupStart = false) => {
        const { label, metric, digits, extra = '' } = spec;
        const rowEl = el('div', `disc-row${groupStart ? ' disc-row--group-start' : ''}`);
        rowEl.tabIndex = 0;
        attachTip(rowEl, () => rowTipHtml(label, metric, digits, extra));
        const nameCol = el('div', 'disc-row__name');
        nameCol.append(el('strong', '', label), el('small', '', t('referees.teamCard.avgShort', { v: num(metric.avg, digits) })));
        const valCol = el('span', 'disc-row__val', num(metric.value, digits));
        const barCol = el('div', 'disc-row__bar');
        barCol.appendChild(divergingBar(metric));
        const diffCol = el('span', `disc-row__diff ${toneClass(metric.tone)}`.trim(), signed(metric.diff, digits));
        const rankCol = el('span', 'disc-row__rank', rankText(metric.rank));
        rankCol.title = t('referees.teamCard.rankOf', { rank: rankText(metric.rank), of: metric.of });
        rowEl.append(nameCol, valCol, barCol, diffCol, rankCol);
        list.appendChild(rowEl);
      };
      cardSpecs.forEach((s) => appendBenchRow(s, false));
      foulSpecs.forEach((s, idx) => appendBenchRow(s, idx === 0 && cardSpecs.length > 0));
      benchSec.appendChild(list);
      section.appendChild(benchSec);

      // Band 4: Breakdown cards (Cards total + Home vs. away)
      const details = el('div', 'disc-details');

      // Card A: Cards total
      const totalsCard = el('div', 'disc-card');
      const totalsHead = el('div', 'disc-card__head');
      totalsHead.append(
        el('h4', 'disc-subhead', t('referees.teamCard.totalsTitle')),
        el('span', 'disc-card__meta', t('referees.teamCard.totalsMatches', { n: club.matches })),
      );
      totalsCard.appendChild(totalsHead);

      const totalsGrid = el('div', 'disc-totals');
      totalsGrid.append(
        el('span', 'disc-totals__head', ''),
        el('span', 'disc-totals__head', t('referees.teamCard.yellowShort')),
        el('span', 'disc-totals__head', t('referees.teamCard.redShort')),
      );
      const cardPill = (count, kind) => {
        const wrap = el('span', 'disc-totals__num');
        wrap.appendChild(count > 0
          ? el('span', `ref-card-pill ref-card-pill--${kind}`, String(count))
          : el('span', 'ref-card-pill--none', '0'));
        return wrap;
      };
      totalsGrid.append(
        el('span', 'disc-totals__name', club.team),
        cardPill(club.yellowsFor, 'y'),
        cardPill(club.redsFor, 'r'),
        el('span', 'disc-totals__name', t('referees.teamCard.opponents')),
        cardPill(club.yellowsAgainst, 'y'),
        cardPill(club.redsAgainst, 'r'),
      );
      const avgName = el('span', 'disc-totals__name disc-totals__avg', t('referees.teamCard.leagueAvg'));
      const avgY = el('span', 'disc-totals__num disc-totals__avg', num(avg.yellowsPerMatch * club.matches, 1));
      const avgR = el('span', 'disc-totals__num disc-totals__avg', num(avg.redsPerMatch * club.matches, 1));
      const avgTip = () => t('referees.teamCard.avgTotalsTip', {
        n: club.matches,
        y: num(avg.yellowsPerMatch, 2),
        r: num(avg.redsPerMatch, 2),
      });
      for (const cell of [avgName, avgY, avgR]) {
        cell.tabIndex = 0;
        attachTip(cell, avgTip);
      }
      totalsGrid.append(avgName, avgY, avgR);
      totalsCard.appendChild(totalsGrid);
      details.appendChild(totalsCard);

      // Card B: Home vs. away cards
      if (metrics.homeCards || metrics.awayCards) {
        const venueCard = el('div', 'disc-card');
        const venueHead = el('div', 'disc-card__head');
        venueHead.append(
          el('h4', 'disc-subhead', t('referees.teamCard.venueTitle')),
          el('span', 'disc-card__meta', t('referees.teamCard.venueSub')),
        );
        venueCard.appendChild(venueHead);

        const venueList = el('div', 'disc-venue-list');
        const venueSpecs = [
          { isHome: true, metric: metrics.homeCards, label: t('team.home') },
          { isHome: false, metric: metrics.awayCards, label: t('team.away') },
        ].filter((v) => v.metric);
        for (const { isHome, metric, label } of venueSpecs) {
          const vRow = el('div', 'disc-venue-row');
          vRow.tabIndex = 0;
          attachTip(vRow, () => rowTipHtml(label, metric, 2));
          const vLabel = el('div', 'disc-venue-row__label');
          vLabel.appendChild(venueIcon(isHome, { badge: true }));
          const vText = el('div', 'disc-row__name');
          vText.append(el('strong', '', label), el('small', '', t('referees.teamCard.avgShort', { v: num(metric.avg, 2) })));
          vLabel.appendChild(vText);
          const vVal = el('span', 'disc-row__val', num(metric.value, 2));
          const vBar = el('div', 'disc-venue-row__bar');
          vBar.appendChild(divergingBar(metric));
          const vDiff = el('span', `disc-row__diff ${toneClass(metric.tone)}`.trim(), signed(metric.diff, 2));
          vRow.append(vLabel, vVal, vBar, vDiff);
          venueList.appendChild(vRow);
        }
        venueCard.appendChild(venueList);
        details.appendChild(venueCard);
      }

      section.appendChild(details);

      // Band 5: Link to Explore > Referees > Club discipline
      if (typeof openTool === 'function') {
        const foot = el('div', 'disc-foot');
        const link = setArrowLabel(el('button', 'team-mini__full'), `${t('referees.teamCard.compareAll')} →`, 14);
        link.type = 'button';
        link.addEventListener('click', () => {
          state.refereeSection = 'clubs';
          openTool('referees');
        });
        foot.appendChild(link);
        section.appendChild(foot);
      }
    } finally {
      section.style.minHeight = '';
      if (Math.abs(window.scrollY - prevScroll) > 2) {
        window.scrollTo({ top: prevScroll, behavior: 'instant' });
      }
    }
  }

  drawSection();
}

/* Under the finish strip: expected points and the chance of each race the
   club is in (at least 1 %, top three in table order), then the pre-season
   call. The likeliest place is left to the strip, whose tallest cell it is,
   and the rating change since the start to the season list. */
function renderTeamOutlook(card, row, report, teamId) {
  const probs = row.position_probabilities || [];
  if (!probs.length || !report.model?.matches_remaining) return;
  const box = el('div', 'team-outlook');
  const tiles = el('dl', 'team-stats team-stats--outlook');
  tiles.appendChild(summaryStat(t('team.xPts'), num(row.expected_points)));
  const slug = report.league.slug;
  const races = report.league.bands
    .map((band) => ({ band, chance: bandChance(row, band, slug) }))
    .filter(({ chance }) => chance >= 0.01)
    .slice(0, 3);
  for (const { band, chance } of races) {
    const name = bandWithPlayoff(row, band, slug) ? `${bandName(band)} (${t('team.playoffIncluded')})` : bandName(band);
    tiles.appendChild(summaryStat(bandEdgeName(band), pct(chance, 0), name));
  }
  // A club in none of the races (mid-table, nothing to win or lose) is told
  // where it is expected to end: the median place, the one the club finishes
  // at or above in half the runs.
  if (!races.length) {
    let running = 0;
    const median = probs.findIndex((p) => (running += p) >= 0.5) + 1;
    tiles.appendChild(summaryStat(t('team.expectedPlace'), rankText(median)));
  }
  box.appendChild(tiles);

  const historyTeam = report.history?.teams?.find((team) => String(team.team_id) === String(teamId));
  if (historyTeam?.positions?.length >= 2) {
    const pre = historyTeam.positions[0];
    box.appendChild(el('p', 'team-outlook__note', t('team.preSeason', { pos: ordinalShort(pre.indexOf(Math.max(...pre)) + 1) })));
  }
  card.appendChild(box);
}

/* Like the season shape, a narrow container gets a viewBox of its own width:
   the 940-wide desktop box read at a phone's ~0.35 scale left 4px text. The
   narrow box ticks every 100 points and labels seasons as '16, skipping one
   that would crowd the last. */
/* The team view's fixtures and results, one compact row each from the club's
   side: date, home or away, the opponent, then the three-way odds as win /
   draw / loss, or the result with its score the club's way round, the xG and
   what it did to the rating. The league-wide cards, centred on both clubs,
   repeated this club's own name and rating in every row. With scorelines (the
   forecast tab's fixture list), a fixture also shows its likeliest scores,
   the club's way round as its results are. */
function teamMatchRow(match, teamId, report, ratingChanges, { scorelines = false, entertainmentScore = null } = {}) {
  const home = String(match.home_id) === String(teamId);
  const row = el('div', 'team-match');
  row.appendChild(el('span', 'team-match__date', formatDate(match.date)));
  row.appendChild(venueIcon(home, { className: 'team-match__venue' }));
  const opponent = sideBlock(home ? match.away : match.home, home ? match.away_id : match.home_id, true, 'team-match__name', { toTeam: !match.match_id });
  opponent.classList.add('team-match__opponent');
  // The name and any stake dot share a box, so a narrow screen can stand the
  // crest beside both lines while the dot stays with the name.
  const label = el('span', 'team-match__label');
  const name = opponent.querySelector('.team-match__name');
  name.replaceWith(label);
  label.appendChild(name);
  row.appendChild(opponent);

  if (match.home_goals != null) {
    const [scored, conceded] = home ? [match.home_goals, match.away_goals] : [match.away_goals, match.home_goals];
    const letter = scored > conceded ? 'W' : scored < conceded ? 'L' : 'D';
    const result = el('span', 'team-match__result');
    result.appendChild(el('span', `form__chip form__chip--${letter.toLowerCase()}`, t(`form.${letter}`)));
    result.appendChild(el('span', 'team-match__score', `${scored}–${conceded}`));
    if (match.xg) {
      const [xgFor, xgAgainst] = home ? match.xg : [match.xg[1], match.xg[0]];
      const xg = el('span', 'team-match__xg', `xG ${num(xgFor, 1)}–${num(xgAgainst, 1)}`);
      xg.title = t('played.xgHint');
      result.appendChild(xg);
    }
    const info = ratingChanges.get(`${teamId}|${match.date}`);
    if (info) {
      const delta = el('span', `team-match__delta${info.change > 0 ? ' up' : info.change < 0 ? ' down' : ''}`, info.change ? changeText(info.change) : '0');
      delta.title = t('team.ratingAfter', { n: info.rating });
      result.appendChild(delta);
    }
    if (match.match_id) {
      const chev = el('span', 'team-match__chev');
      chev.setAttribute('aria-hidden', 'true');
      chev.innerHTML = '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3.5 10.5 8 6 12.5"/></svg>';
      result.appendChild(chev);
    }
    row.appendChild(result);
  } else {
    const [win, loss] = home ? [match.home_win, match.away_win] : [match.away_win, match.home_win];
    // The three chances in figures above a slim bar of the same, each figure in
    // its outcome's colour, so no segment has to be wide enough to hold one.
    const odds = el('div', 'team-match__odds');
    odds.setAttribute('role', 'img');
    odds.setAttribute('aria-label', t('aria.teamOdds', { w: pct(win), d: pct(match.draw), l: pct(loss) }));
    const figures = el('div', 'team-match__pcts');
    // Columns in the bar's own proportions, so each figure stands over its
    // segment; a narrow one keeps room for its text rather than overlapping.
    // Percent, not fractions: fr factors that sum below 1 leave part of the
    // row unused once a column holds at its minimum, and the last figure
    // would stop short of the bar's end.
    figures.style.gridTemplateColumns = [win, match.draw, loss]
      .map((value) => `minmax(min-content, ${Math.max(value, 0.001) * 100}fr)`).join(' ');
    const bar = el('div', 'odds');
    for (const [outcome, value, key, tone] of [['home', win, 'team.oddsWin', 'win'], ['draw', match.draw, 'next.draw', 'draw'], ['away', loss, 'team.oddsLoss', 'loss']]) {
      figures.appendChild(el('span', `team-match__pct team-match__pct--${tone}`, pct(value, 0)));
      const segment = el('div', 'odds__seg');
      segment.dataset.outcome = outcome;
      segment.style.flex = `${Math.max(value, 0.001)}`;
      attachTip(segment, `<b>${t(key)}</b><br>${pct(value, 1)}`);
      bar.appendChild(segment);
    }
    odds.append(figures, bar);
    if (scorelines && match.scorelines?.length) {
      row.classList.add('team-match--lines');
      row.appendChild(teamMatchLines(match.scorelines, home));
    }
    row.appendChild(odds);
    const stake = (report.high_stakes || []).find((entry) =>
      String(entry.match_id) === String(match.match_id) && String(entry.team_id) === String(teamId));
    if (stake) label.appendChild(stakeDot(stake, report.table.length));
    if (entertainmentScore != null) {
      const rating = typeof excitementRating === 'function' ? excitementRating(entertainmentScore, 'pre') : Math.round(entertainmentScore * 100) / 10;
      const tier = typeof excitementTier === 'function' ? excitementTier(rating) : 'average';
      const pill = el('span', `team-match__exc-pill team-match__exc-pill--${tier}`, rating.toFixed(1));
      pill.title = t('team.fixtures.excitementTip', { n: rating.toFixed(1) });
      label.appendChild(pill);
    }
    if (match.match_id) {
      const chev = el('span', 'team-match__chev');
      chev.setAttribute('aria-hidden', 'true');
      chev.innerHTML = '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3.5 10.5 8 6 12.5"/></svg>';
      label.appendChild(chev);
    }
  }
  if (typeof linkToMatch === 'function') linkToMatch(row, match.match_id);
  return row;
}

/* A fixture's three likeliest scores as the fixture cards' pills, turned to
   the club's side: scored first, conceded second. */
function teamMatchLines(scorelines, home) {
  const lines = el('div', 'team-match__lines');
  for (const line of scorelines.slice(0, 3)) {
    const [scored, conceded] = home ? [line.home_goals, line.away_goals] : [line.away_goals, line.home_goals];
    const chip = el('span', 'fixture__line');
    chip.append(el('span', 'fixture__score', `${scored}–${conceded}`), ` ${pct(line.probability, 0)}`);
    chip.setAttribute('aria-label', t('aria.scoreline', { score: `${scored}-${conceded}`, pct: pct(line.probability, 1) }));
    lines.appendChild(chip);
  }
  return lines;
}

/* Win, draw and loss in the odds bars' colours, said once above the rows. */
function teamOddsLegend() {
  const legend = el('div', 'legend team-match__legend');
  for (const [outcome, key] of [['home', 'team.oddsWin'], ['draw', 'next.draw'], ['away', 'team.oddsLoss']]) {
    const entry = el('span', 'legend__key');
    const swatch = el('span', 'legend__swatch');
    swatch.style.background = `var(--${outcome})`;
    entry.append(swatch, el('span', '', t(key)));
    legend.appendChild(entry);
  }
  return legend;
}

/* Upcoming fixtures for one club, filtered by venue (`all` | `home` | `away`)
   and sorted chronologically (`date`) or by V2 entertainment value (`exciting`). */
function sortTeamFixtures(fixtures, report, teamId, { sort = 'date', venue = 'all' } = {}) {
  const id = String(teamId);
  const filtered = (fixtures || []).filter((f) => {
    const isHome = String(f.home_id) === id;
    const isAway = String(f.away_id) === id;
    if (!isHome && !isAway) return false;
    if (venue === 'home') return isHome;
    if (venue === 'away') return isAway;
    return true;
  });
  const scored = typeof scoreFixtures === 'function' && report
    ? scoreFixtures(report, filtered).map(({ fixture, score }) => ({ fixture, entertainmentScore: score }))
    : filtered.map((fixture) => ({ fixture, entertainmentScore: 0 }));
  const byDate = (a, b) => `${a.fixture.date} ${a.fixture.time || ''}`.localeCompare(`${b.fixture.date} ${b.fixture.time || ''}`);
  if (sort === 'exciting') {
    scored.sort((a, b) => (b.entertainmentScore - a.entertainmentScore) || byDate(a, b));
  } else {
    scored.sort(byDate);
  }
  return scored;
}

function renderTeamFixtures(teamId, teamName, report, container) {
  const mineAll = (report.fixtures || []).filter(
    (f) => String(f.home_id) === String(teamId) || String(f.away_id) === String(teamId)
  );
  if (!mineAll.length) return;

  const hasHome = mineAll.some((f) => String(f.home_id) === String(teamId));
  const hasAway = mineAll.some((f) => String(f.away_id) === String(teamId));
  const venueMode = hasHome && hasAway ? (state.teamFixturesVenue || 'all') : 'all';
  const allFixtures = sortTeamFixtures(mineAll, report, teamId, { sort: 'date', venue: venueMode });

  const PAGE = 6;
  const totalPages = Math.max(1, Math.ceil(allFixtures.length / PAGE));
  state.teamFixturesPage = Math.min(state.teamFixturesPage, totalPages - 1);
  const page = state.teamFixturesPage;
  const fixtures = allFixtures.slice(page * PAGE, (page + 1) * PAGE);

  const section = el('div', 'team-section team-fc-fixtures');
  const header = el('div', 'team-section__header');
  header.appendChild(el('div', 'label', t('team.upcomingFixtures', { n: allFixtures.length })));
  header.appendChild(teamOddsLegend());
  section.appendChild(header);

  if (hasHome && hasAway) {
    const controls = el('div', 'team-fc-controls');
    const group = el('div', 'switch switch--compact');
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', t('team.fixtures.venueLabel'));
    for (const [val, label] of [
      ['all', t('team.fixtures.venueAll')],
      ['home', t('team.home')],
      ['away', t('team.away')],
    ]) {
      const btn = el('button', '', label);
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(val === venueMode));
      btn.addEventListener('click', () => {
        if (val === venueMode) return;
        state.teamFixturesVenue = val;
        state.teamFixturesPage = 0;
        renderTeamView(report);
      });
      group.appendChild(btn);
    }
    controls.appendChild(group);
    section.appendChild(controls);
  }

  if (!fixtures.length) {
    section.appendChild(el('p', 'team-section__hint', t('team.fixtures.noneVenue')));
  } else {
    const list = el('div', 'team-matches');
    for (const item of fixtures) {
      list.appendChild(teamMatchRow(item.fixture, teamId, report, undefined, {
        scorelines: true,
        entertainmentScore: item.entertainmentScore,
      }));
    }
    section.appendChild(list);
    if (totalPages > 1) {
      section.appendChild(paginator(page, totalPages, (p) => { state.teamFixturesPage = p; renderTeamView(report); }));
    }
  }
  container.appendChild(section);
}

function renderTeamResults(teamId, teamName, report, container) {
  const allResults = (report.results || []).filter(
    (r) => String(r.home_id) === String(teamId) || String(r.away_id) === String(teamId)
  );
  if (!allResults.length) return;

  const ratingChanges = buildRatingChanges(state.careers);
  const sorted = [...allResults].sort((a, b) => b.date.localeCompare(a.date));

  const PAGE = 8;
  const totalPages = Math.ceil(sorted.length / PAGE);
  state.teamResultsPage = Math.min(state.teamResultsPage, totalPages - 1);
  const page = state.teamResultsPage;
  const matches = sorted.slice(page * PAGE, (page + 1) * PAGE);

  const section = el('div', 'team-section team-results-card');
  const header = el('div', 'team-section__header');
  header.appendChild(el('div', 'label', t('team.recentResults', { n: allResults.length })));
  section.appendChild(header);
  const body = el('div', 'team-results');
  const list = el('div', 'team-matches');
  for (const match of matches) list.appendChild(teamMatchRow(match, teamId, report, ratingChanges));
  body.appendChild(list);
  if (totalPages > 1) {
    body.appendChild(paginator(page, totalPages, (p) => { state.teamResultsPage = p; state.teamResultsOpen = true; renderTeamView(report); }, true));
  }
  section.appendChild(body);
  // The last five are already above as chips: a phone shows the latest three rows
  // and keeps the rest behind a button, unless it was open (or paged) a moment ago.
  if (window.matchMedia('(max-width: 760px)').matches) {
    const open = !!state.teamResultsOpen;
    body.classList.toggle('is-preview', !open);
    const toggle = el('button', 'team-mini__full', t(open ? 'team.hideResults' : 'team.allResults'));
    toggle.type = 'button';
    toggle.setAttribute('aria-expanded', String(open));
    toggle.addEventListener('click', () => {
      const show = body.classList.contains('is-preview');
      body.classList.toggle('is-preview', !show);
      state.teamResultsOpen = show;
      toggle.setAttribute('aria-expanded', String(show));
      toggle.textContent = t(show ? 'team.hideResults' : 'team.allResults');
    });
    header.appendChild(toggle);
  }
  container.appendChild(section);
}

/* Below this container width the chart gets a viewBox of its own width: a
   phone reads the 900-wide desktop box at ~0.4 scale, which shrinks the 10px
   ticks to 4px. `lastShape` is what a window resize redraws when the chart
   crosses that width. */
if (typeof module !== 'undefined') {
  module.exports = {
    trendDegree, rivalCopy, rivalResults, sortTeamFixtures, teamUsualEleven, teamStandIns, depthCurve, teamTopPlayers, teamSquadRoles,
    teamCurrentSquad, roleOfPos, assignMin, teamDepth, leagueDepth,
  };
}
