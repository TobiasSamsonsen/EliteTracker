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
const TEAM_TABS = [['overview', 'team.tab.overview'], ['forecast', 'team.tab.forecast'], ['history', 'team.tab.history'], ['referees', 'team.tab.referees']];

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

  const tabs = TEAM_TABS.filter(([key]) => key !== 'forecast' || (row && report.model?.matches_remaining > 0));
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
      safeRender(() => renderTeamTableStats(row, career, colMain), 'stats');
      safeRender(() => renderTeamGlance(teamId, report, colMain), 'glance');
      safeRender(() => renderTeamPlayStyle(teamId, teamName, report, colMain), 'playStyle');
      safeRender(() => renderTeamResults(teamId, teamName, report, colMain), 'results');
      safeRender(() => renderTeamStrength(row, report, colSide), 'strength');
      safeRender(() => renderTeamKeyPlayers(teamId, report, colSide), 'keyPlayers');
      safeRender(() => renderTeamMiniTable(row, report, colSide), 'miniTable');
      safeRender(() => renderTeamPositions(career, colSide), 'positions');
      safeRender(() => renderTeamSplit(teamId, report, colSide), 'split');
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
  content.appendChild(sentinel);
  content.appendChild(bar);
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
    formEl.append(el('span', 'team-summary__form-key', t('team.xgForm')), icon, el('span', '', form.label));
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
      label: t('team.hub.whatif'),
      short: t('explore.whatif.short'),
      go: (event) => openTool('whatif', event?.currentTarget),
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
    const kits = typeof clubKit === 'function' ? clubKit(teamId) : null;
    const color = kits?.primary || 'var(--accent)';
    const card = renderPlayStyleRadar(style, null, doc.league_avg, doc.style_bounds, {
      aName: typeof shortName === 'function' ? shortName(teamName) : teamName,
      aColor: color,
      title: t('style.teamTitle'),
      note: t('style.matchesNote', { n: style.n }),
    });
    if (card) slot.replaceChildren(card);
    else slot.remove();
  });
}

/* Key players: the squad's leaders this season from the PitchAPI lineups
   (players-{season}.json), one line each, and a way into the full list. */
let teamKeyPlayersToken = 0;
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
  const sign = (v) => `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)}`;
  const leaders = [];
  const add = (key, hit, fmt) => { if (hit) leaders.push({ key, player: hit.p, value: fmt(hit.v, hit.p) }); };
  add('strength', best((p) => (p.composite == null ? null : p.composite + 100), (p) => p.mins >= 450), (_, p) => sign(p.composite));
  add('goals', best((p) => p.goals), (v, p) => `${v} (${Number(p.xg || 0).toFixed(1)} xG)`);
  add('assists', best((p) => p.assists), (v) => String(v));
  add('chances', best((p) => p.ext?.kp), (v) => String(v));
  add('defending', best((p) => (p.ext ? (p.ext.tkl || 0) + (p.ext.int || 0) : null)), (v) => String(v));
  add('captain', best((p) => p.ext?.capt), (v) => t('team.key.matches', { n: v }));
  add('cards', best((p) => (p.ext ? (p.ext.yc || 0) + 3 * (p.ext.rc || 0) : null)), (_, p) => ({ yc: p.ext.yc || 0, rc: p.ext.rc || 0 }));
  return leaders;
}

function renderTeamKeyPlayers(teamId, report, container) {
  const season = Number(report?.league?.season);
  if (report?.league?.slug !== 'eliteserien' || season < 2025 || typeof fetchSeasonPlayers !== 'function') return;
  const slot = el('div', 'team-keyplayers-slot');
  container.appendChild(slot);
  const token = ++teamKeyPlayersToken;
  fetchSeasonPlayers(season).then((doc) => {
    if (token !== teamKeyPlayersToken || state.activeView !== 'team' || state.teamTab !== 'overview' || String(state.teamFocusId) !== String(teamId)) return;
    const leaders = teamKeyPlayerLeaders(doc?.players, teamId);
    if (!leaders.length) { slot.remove(); return; }
    const section = el('div', 'team-section team-keyplayers');
    const head = el('div', 'team-section__header');
    head.appendChild(el('div', 'label', t('team.keyPlayers')));
    const all = setArrowLabel(el('button', 'team-mini__full'), t('team.allPlayers'), 14);
    all.type = 'button';
    all.addEventListener('click', (event) => {
      state.playersClub = String(teamId);
      openTool('players', event.currentTarget);
    });
    head.appendChild(all);
    section.appendChild(head);
    const list = el('dl', 'team-keyplayers__list');
    for (const { key, player, value } of leaders) {
      const name = el('dd', 'team-keyplayers__name');
      const nameBtn = el('button', 'team-keyplayers__btn', player.name);
      nameBtn.type = 'button';
      nameBtn.addEventListener('click', () => openPlayerSeasonModal(player, doc.players, { clubName: typeof shortName === 'function' ? shortName(fallbackNameById(teamId) || '') : '' }));
      name.appendChild(nameBtn);
      const val = el('dd', 'team-keyplayers__val');
      if (typeof value === 'object') {
        for (const [n, kind] of [[value.yc, 'yellow'], [value.rc, 'red']]) {
          if (!n) continue;
          const chip = el('span', 'team-keyplayers__cards');
          chip.append(document.createTextNode(String(n)), el('i', `team-keyplayers__card is-${kind}`));
          chip.title = t(kind === 'yellow' ? 'players.col.yc' : 'players.col.rc');
          val.appendChild(chip);
        }
      } else {
        val.textContent = value;
      }
      list.append(el('dt', 'team-keyplayers__label', t(`team.key.${key}`)), name, val);
    }
    section.appendChild(list);
    slot.replaceChildren(section);
  });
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
    card.appendChild(el('div', 'label', t('team.nextMatch')));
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
    const card = el('div', 'team-card');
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
  const table = [...report.table].sort((a, b) => a.position - b.position);
  const at = table.findIndex((r) => r.team_id === row.team_id);
  if (at < 0 || table.length < 3) return;
  // Five rows with the club in the middle, of which a phone keeps three.
  const wide = Math.min(5, table.length);
  const from = Math.max(0, Math.min(at - Math.floor(wide / 2), table.length - wide));
  const near = Math.max(0, Math.min(at - 1, table.length - 3));
  const section = el('div', 'team-section team-mini-card');
  const head = el('div', 'team-section__header');
  head.appendChild(el('div', 'label', report.league.name));
  const full = setArrowLabel(el('button', 'team-mini__full'), t('team.fullTable'), 14);
  full.type = 'button';
  full.addEventListener('click', () => switchView('table'));
  head.appendChild(full);
  section.appendChild(head);
  const grid = el('div', 'team-mini');
  const line = (cls, cells) => {
    const r = el(cls.includes('head') ? 'div' : 'button', `team-mini__row ${cls}`);
    if (r.tagName === 'BUTTON') r.type = 'button';
    cells.forEach((cell, i) => r.appendChild(typeof cell === 'string' ? el('span', i === 1 ? 'team-mini__club' : 'team-mini__num', cell) : cell));
    return r;
  };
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
  const gutter = 44; // the left, where the divisions are named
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
function renderTeamTableStats(row, career, container) {
  if (row) {
    const table = el('dl', 'team-stats');
    table.appendChild(summaryStat(t('team.position'), rankText(row.position)));
    table.appendChild(summaryStat(t('team.points'), String(row.points)));
    table.appendChild(summaryStat(t('team.gd'), signed(row.goal_difference)));
    table.appendChild(summaryStat(t('team.played'), String(row.played)));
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
    box.appendChild(el('div', 'label', label));
    if (!box.querySelector('.legend')) box.appendChild(stakeLegend());
    const list = el('ul', 'team-stakes__list');
    for (const entry of items) list.appendChild(stakeRow(entry, report, count));
    box.appendChild(list);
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
  if (next) section(t('stake.next', { date: formatDate(next.date) }), [next]);
  if (shown.length) section(t('stake.title'), shown);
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
    const figure = el('span', `stake__figure stake__figure--${result.key}`, pct(result.value, 0));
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
  // The last five are already above as chips: on a phone the full list waits
  // behind a button, unless it was open (or paged) a moment ago.
  if (window.matchMedia('(max-width: 760px)').matches) {
    const open = !!state.teamResultsOpen;
    // Closed, the card still shows its three latest rows rather than nothing.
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
  module.exports = { trendDegree, rivalCopy, rivalResults, sortTeamFixtures };
}
