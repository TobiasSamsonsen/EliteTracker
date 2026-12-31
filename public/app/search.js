/* Search: clubs, matches, rounds, referees and tools, in one dialog (openSearch in app.js loads this file).
   Everything is found in the reader's own browser, in the reports the site already serves; the words typed
   go nowhere. Each result is a real link, so it opens in a new tab as any link does. */

const SEARCH_LIMIT = { clubs: 6, rounds: 4, matches: 8, referees: 6, tools: 8 };
const searchData = { reports: new Map(), loading: null, rows: null, rowsOf: '' };   // reports: season -> report by division
let searchDialog = null;

/* A text as the words a query is held against: lower case, æ ø å and accents folded. */
const searchWords = (text) => clubSlug(String(text)).split('-').filter(Boolean);

/* Every word of the query begins some word of the text; a number is the whole word ("1" is not "13"). */
function searchHit(query, words) {
  return query.every((q) => words.some((word) => (/^\d+$/.test(q) ? word === q : word.startsWith(q))));
}

const clubWords = (name) => [...searchWords(name), searchWords(name).join(''), ...searchWords(clubCode(name))];

/* The latest two seasons, whatever season is on show: the coming fixtures and the last results. */
function loadSearchSeasons() {
  if (state.season && !state.asof) searchData.reports.set(Number(state.season), state.reports);
  if (!searchData.loading) {
    const seasons = [...$('#season-select').options].map((option) => Number(option.value)).filter(Boolean).sort((a, b) => b - a).slice(0, 2);
    searchData.loading = Promise.all(seasons.filter((season) => !searchData.reports.has(season)).map((season) =>
      fetch(reportUrl(season)).then((r) => (r.ok ? r.json() : null)).then((report) => {
        if (report) searchData.reports.set(season, applyShortNames(report));
      }).catch(() => { /* the season on show is still searched */ })));
  }
  return searchData.loading;
}

function searchClubs(query) {
  const clubs = new Map();
  for (const season of [...searchData.reports.keys()].sort((a, b) => b - a)) {
    for (const [league, report] of Object.entries(searchData.reports.get(season))) {
      for (const row of report.table || []) if (!clubs.has(row.team_id)) clubs.set(row.team_id, { ...row, league, season });
    }
  }
  return [...clubs.values()].filter((club) => searchHit(query, clubWords(club.team)))
    .sort((a, b) => b.rating - a.rating)
    .map((club) => ({
      type: 'club', href: `/klubb/${clubSlug(club.team)}/`, crests: [[club.team_id, club.team]], text: club.team,
      note: club.league === 'obosligaen' ? 'OBOS-ligaen' : 'Eliteserien',
      open: () => openTeamView(String(club.team_id), club.team),
    }));
}

/* A season written in the query, "2019", and the words beside it. */
function splitYear(query) {
  const at = query.findIndex((word) => /^20\d\d$/.test(word));
  return at < 0 ? { year: null, rest: query } : { year: Number(query[at]), rest: query.filter((_, i) => i !== at) };
}

/* A query's round, "runde 5" or "round 5" anywhere in it, and the words beside it. */
function splitRound(query) {
  const at = query.findIndex((word, i) => word.length > 2 && ('runde'.startsWith(word) || 'round'.startsWith(word)) && /^\d+$/.test(query[i + 1] || ''));
  return at < 0 ? { round: null, rest: query } : { round: Number(query[at + 1]), rest: query.filter((_, i) => i !== at && i !== at + 1) };
}

/* Every match there is to find: the loaded seasons' from their reports, the older ones' from h2h.json
   (played matches back to 2015). Their words are made once, not at every key pressed. */
function searchRows() {
  const past = Object.values(state.h2h || {});
  const of = [localeDate(), past.length, ...searchData.reports.keys()].join();
  if (searchData.rows && searchData.rowsOf === of) return searchData.rows;
  const dayText = new Intl.DateTimeFormat(localeDate(), { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
  const names = new Map();
  const words = (name) => names.get(name) || names.set(name, clubWords(name)).get(name);
  const rows = [];
  const add = (match, season, coming) => {
    if (!match.match_id) return;
    const day = dayText.format(new Date(`${match.date}T12:00:00Z`));
    rows.push({ match, season: Number(season), coming, day, words: [...words(match.home), ...words(match.away), ...searchWords(day)] });
  };
  for (const [season, reports] of searchData.reports) {
    for (const report of Object.values(reports)) {
      for (const match of report.fixtures || []) add(match, season, true);
      for (const match of report.results || []) add(match, season, false);
    }
  }
  for (const match of past.flat()) if (!searchData.reports.has(match.season)) add(match, match.season, false);
  searchData.rows = rows;
  searchData.rowsOf = of;
  return rows;
}

/* The coming matches first, soonest first, then the played, latest first: half the places each while both have some. */
function pickMatches(rows, places) {
  const coming = rows.filter((row) => row.coming).sort((a, b) => a.match.date.localeCompare(b.match.date));
  const played = rows.filter((row) => !row.coming).sort((a, b) => b.match.date.localeCompare(a.match.date));
  const first = coming.slice(0, Math.max(Math.floor(places / 2), places - played.length));
  return [...first, ...played.slice(0, places - first.length)];
}

/* The older a season, the lower its matches. A season written in the query goes first, then the ones
   beside it; no others. */
function searchMatches(query) {
  const { year, rest: asked } = splitYear(query);
  const { round, rest } = splitRound(asked);
  const found = searchRows().filter((row) => (round === null || row.match.round === round)
    && (year === null || Math.abs(row.season - year) <= 1) && searchHit(rest, row.words));
  const first = pickMatches(year === null ? found : found.filter((row) => row.season === year), SEARCH_LIMIT.matches);
  const beside = year === null ? [] : pickMatches(found.filter((row) => row.season !== year), SEARCH_LIMIT.matches - first.length);
  return [...first, ...beside].map(({ match, season, day }) => {
    const scored = match.home_goals != null && match.away_goals != null;
    return {
      type: 'match', href: `/kamp/${season}/${match.match_id}/`,
      crests: [[match.home_id, match.home], [match.away_id, match.away]],
      text: scored ? `${match.home} ${match.home_goals}–${match.away_goals} ${match.away}` : `${match.home} – ${match.away}`,
      note: match.round ? `${day} · ${t('search.round').toLowerCase()} ${match.round}` : day,
      open: findMatch(match.match_id) ? () => openMatchView(match.match_id, null, 'search') : null,
    };
  });
}

/* "Runde 5", "round 5" or just "5": the round's own page, in both divisions. */
function searchRounds(query) {
  const { year, rest: asked } = splitYear(query);
  const { round, rest } = splitRound(asked);
  const number = round !== null && !rest.length ? round : asked.length === 1 && /^\d+$/.test(asked[0]) ? Number(asked[0]) : null;
  if (number === null) return [];
  const found = [];
  for (const season of [...searchData.reports.keys()].sort((a, b) => b - a)
    .filter((season) => season >= searchLatest() - 1 && (year === null || season === year))) {
    for (const [league, report] of Object.entries(searchData.reports.get(season))) {
      if (![...(report.fixtures || []), ...(report.results || [])].some((match) => match.round === number)) continue;
      found.push({
        type: 'round', href: roundPath(league, season, number), text: `${t('search.round')} ${number}`,
        note: `${league === 'obosligaen' ? 'OBOS-ligaen' : 'Eliteserien'} ${season}`,
      });
    }
  }
  return found;
}
const searchLatest = () => Math.max(...searchData.reports.keys());

function searchReferees(query) {
  if (!state.referees || typeof refereePageNames !== 'function') return [];
  return refereePageNames(state.referees.rows).filter((name) => searchHit(query, searchWords(name)))
    .sort((a, b) => a.localeCompare(b, 'nb'))
    .map((name) => ({
      type: 'referee', href: `/dommer/${clubSlug(name)}/`, text: name, note: t('search.referee'),
      open: () => { refereeHasPage(name); openRefereeView(name, 'search'); },   // the first call learns who has a page
    }));
}

/* The fixture lists: each division's, and a club's once the query names it ("terminliste brann"). */
function searchFixtureLists(query) {
  const current = Number(Object.values(state.reports)[0]?.league.current_season);
  const lists = [];
  const clubs = [];
  for (const league of ['eliteserien', 'obosligaen']) {
    const [now, next] = [current, current + 1].map((season) => searchData.reports.get(season)?.[league]);
    const report = next && !(now?.fixtures || []).length ? next : now;
    const title = (name) => `${t('footer.fixtures')} ${name}${report ? ` ${report.league.season}` : ''}`;
    lists.push({ title: title(league === 'obosligaen' ? 'OBOS-ligaen' : 'Eliteserien'), desc: '', href: fixtureListPath(league) });
    for (const row of report?.table || []) {
      if (query.some((word) => searchHit([word], clubWords(row.team)))) clubs.push({ title: title(row.team), desc: '', href: fixtureListPath(null, row.team) });
    }
  }
  return [...lists, ...clubs];
}

/* The views and tools by name, then by what they say they do. */
function searchTools(query) {
  const views = [['table', 'tab.table'], ['grid', 'tab.grid', 'grid.desc'], ['ladder', 'tab.ladder', 'ladder.desc'], ['matches', 'tab.matches'],
    ['compare', 'compare.title']].map(([view, title, desc]) => ({
    title: t(title), desc: desc ? t(desc) : '', href: `/${VIEW_SLUGS[view]}/`, open: () => switchView(view),
  }));
  const tools = EXPLORE_ITEMS.map((id) => ({
    title: t(`explore.${id}.title`), desc: t(`explore.${id}.desc`), href: `/utforsk/${EXPLORE_SLUGS[id]}/`, open: () => openTool(id),
  }));
  const pages = [
    ...searchFixtureLists(query),
    { title: t('tab.predict'), desc: '', href: '/predict/', open: () => switchView('predict') },
    { title: t('tab.model'), desc: '', href: '/model.html' },
    { title: t('accuracy.record'), desc: '', href: '/?view=model#accuracy-record' },
    { title: t('footer.contact'), desc: '', href: '/kontakt.html' },
  ];
  const all = [...tools, ...views, ...pages];
  const byName = all.filter((tool) => searchHit(query, searchWords(tool.title)));
  const byText = query.join('').length > 2 ? all.filter((tool) => !byName.includes(tool) && searchHit(query, searchWords(`${tool.title} ${tool.desc}`))) : [];
  return [...byName, ...byText].map((tool) => ({ type: 'tool', href: tool.href, text: tool.title, note: tool.desc, open: tool.open }));
}

function searchResults(text) {
  const query = searchWords(text);
  if (!query.length) {
    const own = state.favoriteTeamId ? searchClubs([]).filter((club) => String(club.crests[0][0]) === String(state.favoriteTeamId)) : [];
    return [['clubs', own], ['tools', searchTools([])]];
  }
  return [
    ['clubs', searchClubs(query)], ['rounds', searchRounds(query)], ['referees', searchReferees(query)],
    ['matches', searchMatches(query)], ['tools', searchTools(query)],
  ].map(([group, found]) => [group, found.slice(0, SEARCH_LIMIT[group])]);
}

/* A result chosen: the dialog closes and its history entry becomes the new page's, as a sheet's does. */
function followResult(result, event) {
  track('search_open_result', { type: result.type });
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
  event.preventDefault();
  closeSearch();
  // On a page with its own HTML the app holds no view to change; there, and for one, the link is a link.
  if (result.open && state.activeView !== 'page') result.open();
  else window.location.assign(result.href);
}

function drawSearch() {
  const list = searchDialog.querySelector('.search__results');
  const text = searchDialog.querySelector('.search__input').value;
  const groups = searchResults(text).filter(([, found]) => found.length);
  list.replaceChildren(...groups.map(([group, found]) => {
    const section = el('section', 'search__group');
    const heading = el('h3', 'search__heading', t(`search.group.${group}`));
    const rows = found.map((result) => {
      const a = el('a', 'search__result');
      a.href = result.href;
      if (result.crests) {
        const crests = el('span', 'search__crests');
        for (const [id, name] of result.crests) {
          const crest = teamLogo(id, name, true);
          if (crest) crests.appendChild(crest);
        }
        a.appendChild(crests);
      }
      const words = el('span', 'search__text');
      words.append(el('span', 'search__name', result.text));
      if (result.note) words.append(el('span', 'search__note', result.note));
      a.appendChild(words);
      a.addEventListener('click', (event) => followResult(result, event));
      return a;
    });
    section.append(heading, ...rows);
    return section;
  }));
  if (!groups.length) list.replaceChildren(el('p', 'search__empty', t('search.empty', { query: text.trim() })));
  searchDialog.querySelector('.search__count').textContent = t('search.count', { n: groups.reduce((sum, [, found]) => sum + found.length, 0) });
}

function searchKeys(event) {
  const input = searchDialog.querySelector('.search__input');
  const links = [...searchDialog.querySelectorAll('.search__result')];
  const at = links.indexOf(document.activeElement);
  if (event.key === 'Enter' && document.activeElement === input) {
    event.preventDefault();
    if (input.value.trim()) links[0]?.click();
  } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    const next = at + (event.key === 'ArrowDown' ? 1 : -1);
    if (next < 0) input.focus();
    else links[Math.min(next, links.length - 1)]?.focus();
  }
}

function buildSearch() {
  const dialog = el('dialog', 'search');
  dialog.id = 'search';
  const bar = el('div', 'search__bar');
  const input = el('input', 'search__input');
  input.type = 'search';
  input.autocomplete = 'off';
  input.spellcheck = false;
  input.enterKeyHint = 'go';
  input.addEventListener('input', drawSearch);
  const close = el('button', 'search__close');
  close.type = 'button';
  close.addEventListener('click', () => dismissOverlay(closeSearch));
  bar.append(input, close);
  const count = el('p', 'visually-hidden search__count');
  count.setAttribute('role', 'status');
  dialog.append(bar, count, el('div', 'search__results'));
  dialog.addEventListener('keydown', searchKeys);
  dialog.addEventListener('cancel', (event) => { event.preventDefault(); dismissOverlay(closeSearch); });
  dialog.addEventListener('click', (event) => { if (event.target === dialog) dismissOverlay(closeSearch); });   // the backdrop
  document.body.appendChild(dialog);
  return dialog;
}

function closeSearch() {
  if (searchDialog?.open) searchDialog.close();
  syncSheetLock();
}

function showSearch() {
  searchDialog ??= buildSearch();
  if (searchDialog.open) return;
  const input = searchDialog.querySelector('.search__input');
  searchDialog.setAttribute('aria-label', t('search.title'));
  input.placeholder = t('search.placeholder');
  input.setAttribute('aria-label', t('search.title'));
  searchDialog.querySelector('.search__close').textContent = t('search.close');
  input.value = '';
  searchDialog.showModal();
  pushOverlay('search');
  syncSheetLock();
  loadSearchSeasons().then(() => { if (searchDialog.open) drawSearch(); });
  requestH2h().then(() => { if (searchDialog.open) drawSearch(); });           // the seasons before them (compare.js)
  matchReferees();                                   // referees.json, fetched once for the whole site (match.js)
  matchRefsPromise?.then(() => { if (searchDialog.open) drawSearch(); });
  drawSearch();
  input.focus();
}

if (typeof module !== 'undefined') {
  module.exports = { searchData, searchMatches, searchRounds, searchWords };
}
