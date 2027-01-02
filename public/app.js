/* EliteTracker front end.
   Plain modules, no framework: the whole payload is one JSON document and the
   page is a few pure render functions over it. */

const state = {
  reports: null,
  league: 'eliteserien',
  season: null,
  careers: null,
  // All-time meetings (h2h.json), fetched when Compare first wants them.
  h2h: null,
  // Referee stats (referees.json), fetched lazily for Explore and Team views.
  referees: null,
  refereeScope: 'all',
  refereeMetric: 'perMatch',
  refereeMinMatches: 5,
  // The Dommere list starts with the season's own referees; its search box.
  refereeActiveOnly: true,
  refereeQuery: '',
  // A referee's page (/dommer/<navn>/): the name (a slug until referees.json names it) and its match list's page.
  refereeFocus: null,
  refereeMatchesPage: 0,
  refereeSelected: null,
  refereeClubSelected: null,
  refereePairingMode: 'referee',
  refereePairingTeam: null,
  refereeSort: { key: 'matches', dir: -1 },
  refereeSection: 'overview',
  refereeExplainOpen: false,
  clubDisciplineMetric: 'cards',
  clubDisciplineView: 'chart',
  clubDisciplineSort: { key: 'netCardsPerMatch', dir: -1 },
  teamRefereeSelected: null,
  // Default view is the league table as it actually stands.
  sort: { key: 'position', dir: 1 },
  // Table view mode: 'current' shows live stats, 'prediction' shows model stats.
  tableView: (typeof localStorage !== 'undefined' && localStorage.getItem('elitetracker-table-view')) || 'current',
  // Last sort used in each table view, restored when switching back to it.
  sortByView: {},
  // ISO date the whole page is rewound to; null means live.
  asof: null,
  rewindTimer: null,
  // Key of the league+season the compare pickers were last populated for.
  compareKey: '',
  // Compare venue ('home' | 'neutral'), rating history range ('all' | '3y' | '1y'), and optional referee.
  compareVenue: 'home',
  compareRange: 'all',
  compareRef: '',
  // Active view tab: 'overview', 'grid', 'table', 'ladder', 'matches', 'compare', 'explore', 'team', 'model'
  // ?view= still wins -- see applyViewParameter.
  activeView: 'overview',
  lastPrimaryView: null,
  // Open visualisation in the explore view (?viz=); null shows the gallery.
  exploreItem: null,
  reviewTeam: null,
  raceBand: null,
  _prevActiveView: null,
  // Team focus: team_id when viewing the team tab, null otherwise.
  teamFocusId: null,
  // Open group in the team view: 'overview', 'forecast' or 'history'.
  teamTab: 'overview',
  // Week index on the Matches timeline; null opens on the current week.
  matchesWeek: null,
  // The week Back to the Matches view returns to (from its history entry), used once by render.
  matchesWeekBack: null,
  // The what-if page: match_id -> locked [home, away] score, and its own week index.
  whatIfLocks: new Map(),
  // The locks the auto-fill set, which its button can take away again.
  whatIfAuto: new Set(),
  // Which list the what-if page shows: 'week' or 'changes'; whether the auto-filled group is open.
  whatIfView: 'week',
  runInMode: 'average',
  whatIfAutoOpen: false,
  whatIfWeek: null,
  // Pagination for team focus view.
  teamFixturesPage: 0,
  teamFixturesSort: 'date',
  teamExcitingMode: 'neutral',
  teamResultsPage: 0,
  teamResultsOpen: false,
  teamSeasonsPage: 0,
  // Finish-grid animation state.
  anim: {
    playing: false,
    matchdayIndex: 0,
    speed: 1,       // 1, 2, or 4
    reports: null,   // Map<int, {eliteserien, obosligaen}> once prefetched
    raf: null,
    lastTick: 0,
    interval: 600,   // ms per matchday at 1x
    // DOM references for in-place grid updates
    gridRows: null,  // Map<team_id, HTMLTableRowElement>
    gridCells: null, // Map<team_id, HTMLTableCellElement[]>
    gridTable: null,
    gridTableData: null,
    // In-place ladder updates: { teams, els: Map<team_id, HTMLElement>, track, maxStack }
    ladder: null,
  },
};
const anim = state.anim;

function localeDate() { return currentLang === 'no' ? 'nb-NO' : 'en-GB'; }

/* The source stores clubs under their registered names. These are what people
   actually call them -- HamKam brands itself that way, and "Odds Ballklubb"
   is the formal form of a club everyone calls Odd. Applied once to the
   payload rather than at each render, so the table, ladder, results, compare
   tool and career panel can never disagree about a club's name. Ratings and
   fixtures join on team_id, so this touches nothing but the labels. */
const SHORT_NAMES = {
  'Hamarkameratene': 'HamKam',
  'Odds Ballklubb': 'Odd',
  'Arendal Fotball': 'Arendal',
  'Stjørdals Blink': 'Blink',
  'FK Haugesund': 'Haugesund',
  'Øygarden FK': 'Øygarden',
};

const shortName = (name) => SHORT_NAMES[name] || name;

function applyShortNames(reports) {
  for (const report of Object.values(reports || {})) {
    for (const row of report.table || []) row.team = shortName(row.team);
    for (const list of [report.fixtures, report.results]) {
      for (const match of list || []) {
        match.home = shortName(match.home);
        match.away = shortName(match.away);
      }
    }
    for (const list of [report.high_stakes, report.next_stakes, report.race_stakes, report.medal_stakes]) {
      for (const stake of list || []) {
        stake.team = shortName(stake.team);
        stake.opponent = shortName(stake.opponent);
      }
    }
    for (const list of [report.rival_watch, report.round_watch]) {
      for (const match of list || []) {
        match.home = shortName(match.home);
        match.away = shortName(match.away);
      }
    }
    for (const team of report.history?.teams || []) team.team = shortName(team.team);
    for (const [id, name] of Object.entries(report.relegation_playoff?.teams || {})) report.relegation_playoff.teams[id] = shortName(name);
  }
  return reports;
}

function applyShortNamesToCareers(careers) {
  for (const team of careers?.teams || []) {
    team.team = shortName(team.team);
    // Next season is in the file before its first match, with an alphabetical place: no history yet,
    // only that the club plays in it.
    team.next_season = (team.seasons || []).find((season) => season.played === 0)?.season;
    team.seasons = (team.seasons || []).filter((season) => season.played !== 0);
  }
  return careers;
}

/* One URL scheme for both hosts. Firebase serves these as files built by
   build_site; the local server computes the same names on request, so nothing
   here has to know which one is answering.
     /data/report.json                    current season
     /data/report-<season>.json           that season, live
     /data/report-<season>-<asof>.json    rewound to that date */
function reportUrl(season, asof = null) {
  if (asof) return `/data/report-${season}-${asof}.json`;
  if (season) return `/data/report-${season}.json`;
  return '/data/report.json';
}

const $ = (selector) => document.querySelector(selector);
const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};

/* Club crests, served locally from the prebuilt logo bundle so the page stays
   dependency-free at render time. Keyed by the same club id the data uses
   (public_ids.TEAM_SLUGS), so a missing crest fails silently rather than breaking a row. */
/* `decorative`: the club's name is written beside the crest, so a screen
   reader would hear it twice; the crest then has no alt text of its own. */
const teamLogo = (teamId, name, decorative = false) => {
  if (!teamId) return null;
  const img = el('img', 'team-logo');
  img.src = `/logos/${teamId}.webp`;
  img.alt = decorative ? '' : name;
  img.loading = 'lazy';
  img.title = name;
  return img;
};


/* ---------- accessibility utilities ---------------------------------- */

/* Focus trap for modal dialogs. Returns a cleanup function. */
function trapFocus(element) {
  const queryFocusable = () => [...element.querySelectorAll(
    'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
  )].filter((el) => !el.hidden && !el.disabled && el.offsetParent !== null);

  function handleTab(event) {
    if (event.key !== 'Tab') return;
    const focusable = queryFocusable();
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  element.addEventListener('keydown', handleTab);
  queryFocusable()[0]?.focus();

  return () => element.removeEventListener('keydown', handleTab);
}

const SEQ_STEPS = 7;
const HEAT_STOPS = [0.005, 0.02, 0.05, 0.1, 0.2, 0.35, 0.6];

function heatStep(probability) {
  let step = 0;
  while (step < HEAT_STOPS.length && probability >= HEAT_STOPS[step]) step += 1;
  return step; // 0 = effectively never, 1..7 = the ramp
}

function seqStepColor(step) {
  return step <= 0 ? 'var(--panel-sunk)' : `var(--seq-${Math.min(step, SEQ_STEPS)})`;
}

/* A continuous position on the ramp, for encodings with more levels than the
   ramp has stops. t = 0 sits nearest the surface, t = 1 furthest from it. */
function seqColor(t) {
  const clamped = Math.max(0, Math.min(1, t));
  const scaled = clamped * (SEQ_STEPS - 1);
  const lower = Math.floor(scaled);
  const upper = Math.min(SEQ_STEPS - 1, lower + 1);
  const blend = (scaled - lower) * 100;
  return `color-mix(in oklab, var(--seq-${upper + 1}) ${blend.toFixed(1)}%, var(--seq-${lower + 1}))`;
}

function outcomeClass(position, bands, count) {
  const band = bandFor(bands, position);
  if (!band) return 'neutral';
  // A band in the top half of the table is something to win, one in the
  // bottom half something to avoid. Used only for the qualification markers,
  // which are labelled status marks rather than part of the data encoding.
  return band.first < (count + 1) / 2 ? 'good' : 'bad';
}

/* Text must stay legible as the fill darkens (light theme) or brightens (dark
   theme). Step 5 is where the other ink clears 4.5:1 in both palettes: on
   light step 4 dark ink is 4.7:1 but white only 3.8:1. */
function heatTextClass(step) {
  return step >= 5 ? 'cell--invert' : '';
}

/* ---------- tooltip ---------------------------------------------- */

const tooltip = $('#tooltip');
let tooltipTrigger = null;

function showTooltip(event, html, triggerElement = null) {
  tooltip.innerHTML = html;
  tooltip.dataset.show = 'true';
  if (triggerElement) {
    // The readout is announced through the thing that raised it, so a
    // keyboard user hears the cell's text when focus lands on it.
    tooltipTrigger?.removeAttribute('aria-describedby');
    tooltipTrigger = triggerElement;
    triggerElement.setAttribute('aria-describedby', 'tooltip');
  }
  moveTooltip(event);
}

const coarsePointer = window.matchMedia('(pointer: coarse)');
/* The phone layout (the tab bar, bottom sheets): the same 760px as the CSS. */
const PHONE_SHEETS = window.matchMedia('(max-width: 760px)');

// Where the pointer is, so an animation frame can re-check what is under it
// without waiting for the next pointer event. Tracked on the whole document:
// updated only over cells, it went stale when the pointer left the grid, and
// every frame then found a cell at the old spot and kept the readout up.
const lastPointer = { x: -1, y: -1 };
document.addEventListener('pointermove', (event) => {
  lastPointer.x = event.clientX;
  lastPointer.y = event.clientY;
}, { passive: true });

/* The screen's bottom inset (a phone's home indicator), measured once from a
   probe sized by env(), since script cannot read env() directly. */
let safeBottomProbe = null;
function safeBottom() {
  if (!safeBottomProbe) {
    safeBottomProbe = el('div');
    safeBottomProbe.setAttribute('aria-hidden', 'true');
    safeBottomProbe.style.cssText = 'position:fixed;left:0;bottom:0;width:0;height:env(safe-area-inset-bottom,0px);visibility:hidden;pointer-events:none';
    document.body.appendChild(safeBottomProbe);
  }
  return safeBottomProbe.offsetHeight;
}

/* The top of whatever is docked at the foot of the screen (the tab bar, What
   if's bar), or the screen's foot above its inset. */
function bottomObstacle() {
  let floor = window.innerHeight - safeBottom();
  for (const node of document.querySelectorAll('#mobilebar, .whatif__bar, .mountain__transport, .mountain__readout')) {
    if (node.hidden || node.closest('[hidden]')) continue;
    const rect = node.getBoundingClientRect();
    const pos = getComputedStyle(node).position;
    if (!rect.height || (pos !== 'fixed' && pos !== 'absolute' && pos !== 'sticky')) continue;
    if (rect.top < floor && rect.bottom > window.innerHeight - 160) floor = rect.top;
  }
  return floor;
}

function moveTooltip(event) {
  const box = tooltip.getBoundingClientRect();

  // A finger covers the thing it is pointing at, so on touch the readout is
  // parked above whatever is docked at the foot of the screen instead of
  // chasing the contact point.
  if (coarsePointer.matches) {
    tooltip.style.left = `${Math.max(8, (window.innerWidth - box.width) / 2)}px`;
    tooltip.style.top = `${Math.max(8, bottomObstacle() - box.height - 8)}px`;
    return;
  }

  const pad = 14;
  let x = event.clientX + pad;
  let y = event.clientY + pad;
  if (x + box.width > window.innerWidth - 8) x = event.clientX - box.width - pad;
  if (y + box.height > window.innerHeight - 8) y = event.clientY - box.height - pad;
  tooltip.style.left = `${Math.max(8, x)}px`;
  tooltip.style.top = `${Math.max(8, y)}px`;
}


function hideTooltip() {
  tooltip.dataset.show = 'false';
  tooltipTrigger?.removeAttribute('aria-describedby');
  tooltipTrigger = null;
}

/* A hover readout that also works on touch. A tap fires pointerenter and then
   pointerleave straight away, which cleared the readout before it could be
   read; on touch it now stays until the next tap lands somewhere else. */
function attachTip(target, html) {
  target.addEventListener('pointerenter', (event) => {
    if (event.pointerType === 'touch' && tooltipTrigger === target && tooltip.dataset.show === 'true') {
      hideTooltip();
      return;
    }
    showTooltip(event, typeof html === 'function' ? html() : html, target);
  });
  target.addEventListener('pointermove', (event) => { if (event.pointerType !== 'touch') moveTooltip(event); });
  target.addEventListener('pointerleave', (event) => { if (event.pointerType !== 'touch') hideTooltip(); });
}

document.addEventListener('pointerdown', (event) => {
  if (event.pointerType === 'touch' && tooltipTrigger && !tooltipTrigger.contains(event.target)) hideTooltip();
}, { passive: true });

window.addEventListener('scroll', () => {
  if (tooltip.dataset.show === 'true') hideTooltip();
}, { passive: true });

document.addEventListener('pointermove', (event) => {
  if (event.pointerType !== 'touch' && tooltipTrigger && (!tooltipTrigger.isConnected || !tooltipTrigger.contains(event.target))) {
    hideTooltip();
  }
}, { passive: true });


/* The title and description the page was served with (pages.py writes one
   pair per route page, index.html holds the front page's). While the reader
   is on that page, in the current season and in Norwegian, they stand:
   Google reads the rendered page, and the generic runtime copy would
   otherwise replace each page's own search text. */
const SHIPPED_HEAD = {
  path: window.location.pathname,
  title: document.title,
  desc: document.querySelector('meta[name=description]')?.content || '',
  // A match's page is right in any season; one without a page (hosting answers with index.html) has no copy of its own.
  match: (document.querySelector('meta[name="et-route"]')?.content || '').includes('"view": "match"'),
};
/* A page whose content is its own HTML (a fixture list, a round; pages.py): the tab it
   belongs under and its English title, else null. The app draws only its header there (the view `page`),
   and leaving it for another view is the app's; every way back to one is a page load. */
const OWN_PAGE = (() => {
  try {
    const route = JSON.parse(document.querySelector('meta[name="et-route"]')?.content || '{}');
    return route.view === 'page' ? route : null;
  } catch {
    return null;
  }
})();

/* Address of the page on show. build_site writes a static page for each
   club of the current season and each Explore tool (pages.py); the app keeps
   the view in the query as well, so a link that predates the pages, or one to
   a club with no page, still opens the same view. `clubSlug` and
   `EXPLORE_SLUGS` mirror pages.py (a test compares them). */
const EXPLORE_SLUGS = {
  mountain: 'sesongfjellet', attack: 'angrep-mot-forsvar', luck: 'flakstabellen',
  referees: 'dommere', races: 'kapplopene', whatif: 'hva-om', runin: 'restprogrammet', points: 'poengkrav', playoff: 'nedrykkskvalik',
  best: 'beste-kamper', ratings: 'europas-klubber', review: 'sesongoppsummering',
};
const VIEW_SLUGS = {
  table: 'tabell', grid: 'sluttabell', ladder: 'stige', matches: 'kamper', compare: 'sammenlign', europe: 'europa',
};
const routeClubs = new Set(); // slugs of the clubs that have a page, set at boot
// Slugs of the referees that have a page (pages.py: 10+ Eliteserien matches), set when referees.json lands
// (refereePageNames in referee.js); until then a referee keeps the /dommer/ path the page opened on.
const routeReferees = new Set();


/* What a route page's path says, as the query would say it: routePath read backwards. A club is
   named by its slug, which applyTeamParameter matches as it matches a name. */
function routeOfPath(pathname) {
  const club = /^\/klubb\/([a-z0-9-]+)\/?$/.exec(pathname);
  if (club) return { view: 'team', team: club[1] };
  const referee = /^\/dommer\/([a-z0-9-]+)\/?$/.exec(pathname);
  if (referee) return { view: 'referee', ref: referee[1] };
  const match = /^\/kamp\/(\d{4})\/([a-z0-9]+)\/?$/.exec(pathname);
  if (match) return { view: 'match', match: match[2], season: match[1] };
  const tool = /^\/utforsk\/([a-z0-9-]+)\/?$/.exec(pathname);
  const item = tool && Object.keys(EXPLORE_SLUGS).find((key) => EXPLORE_SLUGS[key] === tool[1]);
  if (item) return { view: 'explore', viz: item };
  if (/^\/predict\/?$/.test(pathname)) return { view: 'predict' };
  if (/^\/(terminliste(\/[a-z0-9-]+)?|(eliteserien|obos-ligaen)\/\d{4}\/runde-\d+)\/?$/.test(pathname)) return { view: 'page' };
  const second = /^\/(tabell|kamper)\/obos-ligaen\/?$/.exec(pathname);
  if (second) return { view: second[1] === 'tabell' ? 'table' : 'matches', league: 'obosligaen' };
  const europe = /^\/europa\/(?:kamp\/([a-z0-9]+)|([a-z-]+))\/?$/.exec(pathname);
  const comp = europe && Object.keys(EUROPE_SLUGS).find((key) => EUROPE_SLUGS[key] === europe[2]);
  if (europe?.[1]) return { view: 'europe', match: europe[1] };
  if (comp) return { view: 'europe', comp };
  const viewSlug = /^\/([a-z0-9-]+)\/?$/.exec(pathname);
  const view = viewSlug && Object.keys(VIEW_SLUGS).find((key) => VIEW_SLUGS[key] === viewSlug[1]);
  if (view) return { view };
  if (/^\/obos-ligaen\/?$/.test(pathname)) return { league: 'obosligaen' };
  return {};
}

/* The query without what the path already says: /klubb/viking/, not /klubb/viking/?view=team&team=Viking. */
function queryBesidePath(params, route) {
  const said = routeOfPath(route);
  for (const key of Object.keys(said)) params.delete(key);
  if (said.view) for (const key of ['view', 'team', 'viz', 'ref']) params.delete(key);
  if (said.view === 'europe' && said.match) params.delete('comp');   // the match says which
  return params;
}

function routePath() {
  if (state.activeView === 'team' && state.teamFocusId) {
    const slug = clubSlug(String(teamNameById(state.teamFocusId)));
    // A club that has left the divisions keeps the page it was opened on (pages.py, `_former_pages`).
    if (routeClubs.has(slug) || window.location.pathname === `/klubb/${slug}/`) return `/klubb/${slug}/`;
  } else if (state.activeView === 'referee' && state.refereeFocus) {
    const slug = clubSlug(state.refereeFocus);
    if (routeReferees.has(slug) || (!routeReferees.size && window.location.pathname === `/dommer/${slug}/`)) return `/dommer/${slug}/`;
  } else if (state.activeView === 'match' && state.matchId && /^[a-z0-9]+$/.test(state.matchId)) {
    // Its season is in the address: a page is written for this season's and the next's, and an older one gets the app.
    return `/kamp/${state.season}/${state.matchId}/`;
  } else if (state.activeView === 'explore' && EXPLORE_SLUGS[state.exploreItem]) {
    return `/utforsk/${EXPLORE_SLUGS[state.exploreItem]}/`;
  } else if (state.activeView === 'predict') {
    return '/predict/';
  } else if (state.activeView === 'europe') {
    return europeRoute(state.europeComp, state.europeMatch);
  } else if (state.activeView === 'page') {
    return SHIPPED_HEAD.path;
  } else if (VIEW_SLUGS[state.activeView]) {
    // The table and the matches have a page per division.
    const second = state.league === 'obosligaen' && ['table', 'matches'].includes(state.activeView);
    return `/${VIEW_SLUGS[state.activeView]}/${second ? 'obos-ligaen/' : ''}`;
  }
  return state.league === 'eliteserien' ? '/' : '/obos-ligaen/';
}

/* The query, plus what a route page names (its <meta name="et-route">) for
   whatever the query leaves out. Only until boot has finished: after that the
   address is the whole truth, and a stale route must not answer for it. */
function pageParams() {
  const params = new URLSearchParams(window.location.search);
  // The path names the page (render leaves out of the query what it says); an old link
  // with ?view=team&team=Viking on it still wins, as it names the page itself.
  if (!params.has('view') && !params.has('team')) {
    for (const [key, value] of Object.entries(routeOfPath(window.location.pathname))) if (!params.has(key)) params.set(key, value);
  }
  // A page of its own names its division in its head, not in its path.
  if (OWN_PAGE?.league && params.get('view') === 'page' && !params.has('league')) params.set('league', OWN_PAGE.league);
  if (booted) return params;
  try {
    const route = JSON.parse(document.querySelector('meta[name="et-route"]')?.content || '{}');
    // A query that names a view or a club is a link of its own: the route then
    // only says which division the page belongs to.
    const own = params.has('view') || params.has('team');
    for (const [key, value] of Object.entries(route)) if (!params.has(key) && (!own || key === 'league')) params.set(key, value);
  } catch {
    // A malformed route leaves the address as it is.
  }
  return params;
}

/* The history entry's state follows the view on show: a club's entry remembers
   the club only while that club is open, so Back from a later club lands on a
   club or on the view the reader left, never on a stale one. */
function entryState() {
  return window.history.state;
}

/* A popup or sheet over the page takes an entry of its own, so Back closes it and stays. It reuses an
   entry that already is one (a popup opened from a sheet) and is not pushed while the page is still booting
   (a link that opens one has nothing to go back to). */
function pushOverlay(kind) {
  if (!booted) return;
  const current = window.history.state || {};
  // An entry that already is an overlay's is reused when this is the only one open (a popup opened from a
  // sheet, which closed first); one over another (the share sheet over the popup) gets its own.
  if (current.overlay && openOverlays() <= 1) { window.history.replaceState({ ...current, overlay: kind }, ''); return; }
  window.history.replaceState({ ...current, y: window.scrollY }, '');
  window.history.pushState({ n: historyDepth() + 1, overlay: kind }, '', window.location.href);
}
/* The × / scrim / swipe of an overlay: it closes at once, and its entry, when it has one, is stepped back off
   (the popstate then finds nothing left to close). */
let overlaySteppedBack = false;
function dismissOverlay(close) {
  const marked = Boolean(window.history.state && window.history.state.overlay);
  close();
  // The popstate this step fires closes nothing more: the share sheet over a popup opened by a link (which
  // has no entry of its own) steps back onto the page's entry, and the popup under it stays.
  if (marked) { overlaySteppedBack = true; window.history.back(); }
}
const dismissScenario = () => dismissOverlay(() => closeScenario());
const dismissSheet = () => dismissOverlay(() => closeSheet());
const shareOpen = () => typeof shareClose === 'function' && Boolean(shareClose);   // share.js
const searchOpen = () => Boolean($('#search')?.open);
/* Search (app/search.js), fetched when it is first asked for. */
function openSearch() {
  closeAllMenus();
  loadScript('/app/search.js').then(() => showSearch(), (error) => console.warn('[Search]', error));
  track('search_open', {});
}
function openOverlays() {
  const sheet = $('#more-sheet');
  const scrimOpen = Boolean(typeof menuScrimEl !== 'undefined' && menuScrimEl && !menuScrimEl.hidden);
  return (scenarioState.root ? 1 : 0) + (searchOpen() ? 1 : 0) + (sheet && !sheet.hidden ? 1 : 0) + (shareOpen() ? 1 : 0) + (scrimOpen ? 1 : 0);
}
function overlayOpen() {
  return openOverlays() > 0;
}
function syncSheetLock() {
  document.body.classList.toggle('has-sheet', PHONE_SHEETS.matches && overlayOpen());
}

let mobileDrillCleanup = null;
function setMobileDrillBar(config) {
  if (mobileDrillCleanup) {
    mobileDrillCleanup();
    mobileDrillCleanup = null;
  }
  let bar = $('#masthead-drill');
  if (!bar) {
    const inner = $('.masthead__inner');
    if (inner) {
      bar = el('div', 'masthead__drill');
      bar.id = 'masthead-drill';
      bar.hidden = true;
      const b = el('button', 'masthead__back');
      b.id = 'masthead-back';
      b.type = 'button';
      b.setAttribute('aria-label', t('team.back'));
      b.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg>';
      const m = el('div', 'masthead__drill-mid');
      m.id = 'masthead-drill-mid';
      const e = el('div', 'masthead__drill-end');
      e.id = 'masthead-drill-end';
      bar.append(b, m, e);
      const wm = inner.querySelector('.wordmark');
      if (wm) wm.after(bar);
      else inner.prepend(bar);
    }
  }
  const backBtn = $('#masthead-back');
  const mid = $('#masthead-drill-mid');
  const end = $('#masthead-drill-end');
  if (!bar || !backBtn || !mid || !end) return;
  if (!config || !PHONE_SHEETS.matches) {
    document.body.classList.remove('has-drill-bar', 'has-drill-bar--no-pickers');
    bar.hidden = true;
    mid.replaceChildren();
    end.replaceChildren();
    backBtn.onclick = null;
    return;
  }
  document.body.classList.add('has-drill-bar');
  document.body.classList.toggle('has-drill-bar--no-pickers', !config.keepPickers);
  bar.hidden = false;
  backBtn.onclick = config.back || null;
  mid.replaceChildren();
  if (config.mid) mid.append(config.mid);
  end.replaceChildren();
  for (const node of config.actions || []) {
    if (node) end.append(node);
  }
  if (typeof config.cleanup === 'function') mobileDrillCleanup = config.cleanup;
}

/* The links on Matches and Table into the Explore tools. */
/* `origin`: the link pressed; a thumbnail in it is what the tool grows out of and closes back into. */
function openTool(id, origin = null) {
  if (anim.playing) animStop();
  const card = toolCardOf(origin);
  const index = card ? toolThumbs(id).indexOf(card) : -1;
  toolOpenedFrom = index >= 0 ? { id, view: state.activeView, index } : null;
  state.activeView = 'explore';
  markActiveView();
  openExplore(id, index >= 0 ? card : null);
}

/* A referee's page (/dommer/<navn>/). `from` names the link pressed, for the referee_open event. */
function openRefereeView(name, from = null) {
  if (!name) return;
  if (anim.playing) animStop();
  if (from) track('referee_open', { from });
  state.refereeFocus = name;
  state.refereeMatchesPage = 0;
  const run = () => {
    state.activeView = 'referee';
    markActiveView();
    render();
    window.scrollTo({ top: 0, behavior: 'instant' });
  };
  if (typeof withViewTransition === 'function') withViewTransition(run, 1);
  else run();
}

/* Whether a referee has a page; the slugs are noted the first time referees.json is asked. */
function refereeHasPage(name) {
  if (!name || !state.referees) return false;
  if (!routeReferees.size && typeof refereePageNames === 'function') for (const n of refereePageNames(state.referees.rows)) routeReferees.add(clubSlug(n));
  return routeReferees.has(clubSlug(name));
}

/* A referee's name as a link to his page (a real link, so it opens in a new tab too), or plain text
   for a referee without one. */
function refereeLink(name, from, cls = 'ref-link') {
  if (!refereeHasPage(name)) return el('span', cls, name);
  const a = el('a', cls, name);
  a.href = `/dommer/${clubSlug(name)}/`;
  a.addEventListener('click', (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    openRefereeView(name, from);
  });
  return a;
}

/* The page's code and referees.json come when it first opens (referee.js draws it). */
let refereePageToken = 0;
async function renderRefereePage(report) {
  const box = $('#referee-content');
  if (!box) return;
  const token = ++refereePageToken;
  if (typeof renderRefereeView !== 'function') {
    box.replaceChildren(el('p', 'explore-empty', t('referees.loading')));
    try {
      await needCode('referee');
    } catch (error) {
      console.warn('[Referee] page module could not load', error);
      track('load_error', { file: 'referee', message: error.message });
      box.replaceChildren(el('p', 'explore-empty', t('referees.empty')));
      return;
    }
  }
  if (token !== refereePageToken || state.activeView !== 'referee') return;
  renderRefereeView(report, box);
}

/* A view opened from a card of its own (the Ladder from Overview's movers card) opens out of it as a tool does. */
function openCardView(view, origin = null) {
  const card = toolCardOf(origin);
  const index = card ? toolThumbs(view).indexOf(card) : -1;
  toolOpenedFrom = index >= 0 ? { id: view, view: state.activeView, index } : null;
  switchView(view, { card: index >= 0 ? card : null });
}

/* Marker colour for a qualification band.
   Each band gets its own distinct hue so the decisive-match dot is
   instantly recognisable without text. Tone alone is not enough:
   a play-off is a good thing in OBOS-ligaen (promotion) and a bad
   one in Eliteserien (relegation). Promotion takes the blue, not the
   champions' yellow: its top place is both, so a club decisive for both
   shows two dots that must differ. Blue is free in OBOS-ligaen and the
   colour-blind-safe partner of the relegation red. */
function bandColor(band, count) {
  if (band.tone === 'silver' || band.tone === 'bronze') return `var(--medal-${band.tone})`;
  const label = band.label;
  if (label === 'Champions') return 'var(--band-champion)';
  if (label === 'Champions League qualification') return 'var(--outcome-good)';
  if (label === 'Europa League qualification') return 'var(--edge-el)';
  if (label === 'Conference League qualification') return 'var(--edge-ecl)';
  if (label === 'Relegation') return 'var(--outcome-bad)';
  if (label === 'Relegation play-off') return 'var(--band-relegation-playoff)';
  if (label === 'Promotion') return 'var(--outcome-good)';
  if (label === 'Promotion play-off') return 'var(--edge-el)';
  // Fallback: good vs bad based on table half
  return outcomeClass(band.first, [band], count) === 'good'
    ? 'var(--outcome-good)'
    : 'var(--outcome-bad)';
}

function ordinal(n) {
  return currentLang === 'no' ? `${n}. plass` : `${ordinalShort(n)} place`;
}

/* "3rd" / "3.": for tiles where the label already says it is a position. */
function ordinalShort(n) {
  if (currentLang === 'no') return `${n}.`;
  const suffix = ['th', 'st', 'nd', 'rd'][(n % 100 - 20) % 10] || ['th', 'st', 'nd', 'rd'][n % 100] || 'th';
  return `${n}${suffix}`;
}

/* One notation for the same fact in every view (DESIGN_PLAN, Round 1 item 4;
   written out in docs/frontend.md). A rank standing alone is `3.` in
   Norwegian and `#3` in English, each language's own way (a rank inside a
   sentence stays an ordinal: "3rd place"); a
   change is an arrow and its size, ▲ up and ▼ down, in the outcome colours,
   with no sign (the arrow is the sign). Only for a change that rounds to
   something: callers leave a zero out. */
const rankText = (n) => (currentLang === 'no' ? `${n}.` : `#${n}`);
const changeText = (value, digits = 0) => `${value > 0 ? '▲' : '▼'} ${num(Math.abs(value), digits)}`;

/* ---------- legends ----------------------------------------------- */

function renderGridLegend(report) {
  const legend = $('#grid-legend');
  legend.replaceChildren();

  legend.appendChild(el('span', 'label', t('grid.legend.label')));
  const key = el('span', 'legend__key');
  key.appendChild(el('span', '', t('grid.legend.unlikely')));
  const ramp = el('span', 'legend__ramp');
  for (let step = 1; step <= SEQ_STEPS; step += 1) {
    const swatch = el('i');
    swatch.style.background = seqStepColor(step);
    ramp.appendChild(swatch);
  }
  key.appendChild(ramp);
  key.appendChild(el('span', '', t('grid.legend.likely')));
  legend.appendChild(key);

  // Where a square opens what it takes (a season left to play), the view's
  // description says so, for touch and mouse alike; the legend adds the
  // mouse's decimals, and on touch, where a tap opens it, nothing more.
  const opens = scenarioAvailable(report) ? 'Open' : '';
  const desc = $('#grid-desc');
  desc.dataset.i18n = opens ? 'grid.descOpen' : 'grid.desc';
  desc.textContent = t(desc.dataset.i18n);
  if (!(coarsePointer.matches && opens)) {
    legend.appendChild(el('span', '', t(coarsePointer.matches ? 'grid.legend.hintTouch' : `grid.legend.hint${opens}`)));
  }
}

function renderBandLegend(report) {
  const legend = $('#band-legend');
  legend.replaceChildren();
  for (const band of report.league.bands) {
    const key = el('span', 'legend__key');
    const swatch = el('span', 'legend__swatch');
    swatch.style.background = bandColor(band, report.table.length);
    key.appendChild(swatch);
    const range = band.first === band.last ? `${band.first}` : `${band.first}–${band.last}`;
    key.appendChild(el('span', '', `${bandName(band)} (${range})`));
    legend.appendChild(key);
  }
}

function renderOddsLegend(report) {
  const legend = $('#odds-legend');
  legend.replaceChildren();
  legend.appendChild(el('span', 'label', t('next.result')));
  for (const [outcome, key] of [['home', 'next.homeWin'], ['draw', 'next.draw'], ['away', 'next.awayWin']]) {
    const entry = el('span', 'legend__key');
    const swatch = el('span', 'legend__swatch');
    swatch.style.background = `var(--${outcome})`;
    entry.appendChild(swatch);
    entry.appendChild(el('span', '', t(key)));
    legend.appendChild(entry);
  }
  // The dots beside a club are otherwise explained only on hover.
  if (report?.high_stakes?.length) {
    const entry = el('span', 'legend__key');
    const dots = el('span', 'stake-flag__dots');
    for (const colour of ['--band-champion', '--outcome-good', '--outcome-bad']) {
      const dot = el('span', 'stake-flag__dot');
      dot.style.background = `var(${colour})`;
      dots.appendChild(dot);
    }
    entry.append(dots, el('span', '', t('next.decisive')));
    legend.appendChild(entry);
  }
}

/* ---------- season shape: stacked area over the season ------------- */

/* Career points are dated by matchday, not by clock time. Midday UTC keeps a
   point on its own day in every timezone the page is read in. */
const pointTime = (point) => Date.parse(`${point[0]}T12:00:00Z`);

const SVG_NS = 'http://www.w3.org/2000/svg';
const svgEl = (tag, attrs = {}) => {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  return node;
};

/* Views and feature modules live in public/app/*.js, loaded before this file. */

/* ---------- theme -------------------------------------------------- */

function resolveTheme() {
  const chosen = localStorage.getItem('elitetracker-theme');
  document.documentElement.dataset.resolvedTheme = chosen === 'light' || chosen === 'dark' ? chosen
    : window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  $('meta[name=theme-color]').content =
    document.documentElement.dataset.resolvedTheme === 'dark' ? '#0c0e12' : '#f2f4f7';
  for (const button of document.querySelectorAll('[data-theme-choice]')) {
    button.setAttribute('aria-pressed', String(button.dataset.themeChoice === chosen));
    // With no choice made the device decides: its theme is outlined, not lit.
    button.toggleAttribute('data-auto', !chosen && button.dataset.themeChoice === document.documentElement.dataset.resolvedTheme);
  }
}

/* ---------- skeleton loading helpers ---------------------------------- */

/* Show skeleton placeholders while data loads. Called before render functions
   to provide immediate visual feedback. */
function showSkeleton(view) {
  const section = document.querySelector(`[data-section="${view}"]`);
  if (!section) return;

  const panel = section.querySelector('.panel');
  if (!panel) return;

  // Clear existing content except panel head
  const panelHead = panel.querySelector('.panel__head');
  const scroller = panel.querySelector('.scroller');
  const legend = panel.querySelector('.legend');
  const fixtures = panel.querySelector('.fixtures');
  const compareOutput = panel.querySelector('#compare-output');
  const modelGrid = panel.querySelector('.model-grid');
  const caveats = panel.querySelector('.caveats');
  const ladderTrack = panel.querySelector('.ladder__track');
  const gridAnimBar = panel.querySelector('.grid-anim-bar');

  // Remove old skeletons
  panel.querySelectorAll('.skeleton-row, .skeleton-fixture, .skeleton-played-card, .skeleton-grid-cell, .skeleton-ladder-row').forEach(el => el.remove());

  if (view === 'table' || view === 'grid') {
    const table = scroller?.querySelector('table') || panel.querySelector('table');
    if (table) {
      const tbody = table.querySelector('tbody');
      if (tbody) {
        // Add 8 skeleton rows
        for (let i = 0; i < 8; i++) {
          const tr = document.createElement('tr');
          tr.className = 'skeleton-row';
          if (view === 'grid') {
            // Grid has 17 columns (pos + 16 positions)
            for (let j = 0; j < 17; j++) {
              const td = document.createElement('td');
              td.className = 'skeleton skeleton-grid-cell';
              tr.appendChild(td);
            }
          } else {
            // Standings table
            for (let j = 0; j < 10; j++) {
              const td = document.createElement('td');
              td.className = 'skeleton skeleton-cell';
              tr.appendChild(td);
            }
          }
          tbody.appendChild(tr);
        }
      }
    }
  } else if (view === 'ladder') {
    if (ladderTrack) {
      for (let i = 0; i < 10; i++) {
        const div = document.createElement('div');
        div.className = 'skeleton skeleton-ladder-row';
        ladderTrack.appendChild(div);
      }
    }
  } else if (view === 'matches') {
    if (fixtures) {
      for (let i = 0; i < 5; i++) {
        const div = document.createElement('div');
        div.className = 'skeleton skeleton-fixture';
        fixtures.appendChild(div);
      }
    }
  }
}

/* ---------- Predict: the prediction game, a view of its own ----------

   Its code (predict*.js, predict.css; docs/predict.md) is fetched the first
   time the view opens, so the rest of the site never pays for it. It reads
   none of the season report, so a link to /predict/ draws the game at once
   instead of waiting for the report (bootPredict). */
const PREDICT_HASHES = new Set(['table', 'boards', 'leagues', 'me', 'how']);
let predictLoad = null;

/* One script, once: the game and the Overview's Predict card share the first four, and a classic
   script run twice is a redeclaration error. Scripts added in order run in order. */
const predictScriptsInOrder = (files) => loadScriptsInOrder(files);

function loadPredict() {
  if (window.PredictGame) return Promise.resolve();
  if (!predictLoad) {
    // One after the other: each needs the one before. A failure leaves the files that did load alone, so
    // the retry runs only the rest (running a loaded file again is a redeclaration error).
    predictLoad = needCode('predict').catch((error) => {
      predictLoad = null;
      throw error;
    });
  }
  return predictLoad;
}

function renderPredict() {
  if (window.PredictGame) {
    window.PredictGame.show();
    return;
  }
  loadPredict().then(() => {
    if (state.activeView === 'predict') window.PredictGame.show();
  }).catch((error) => {
    console.warn('[Predict] could not load', error);
    track('load_error', { file: 'predict', message: error.message });
    const retry = el('button', 'pbtn', t('predict.retry'));
    retry.type = 'button';
    retry.addEventListener('click', renderPredict);
    $('#predict-view').replaceChildren(el('p', 'pempty', t('predict.err.load')), retry);
  });
}

/* Before the season report has landed (or when it failed): the sections for
   the open view, and the game if that is the view. Every other view waits for
   the report, which draws the page again when it lands. */
function renderWithoutReport() {
  for (const section of document.querySelectorAll('[data-section]')) {
    section.hidden = !section.dataset.section.split(' ').includes(state.activeView);
  }
  document.body.dataset.view = state.activeView;
  document.body.dataset.viz = '';
  const params = new URLSearchParams(window.location.search);
  params.set('view', state.activeView);
  const path = state.activeView === 'predict' ? '/predict/' : window.location.pathname;
  const query = queryBesidePath(params, path).toString();
  window.history.replaceState(window.history.state, '', `${path}${query ? `?${query}` : ''}${window.location.hash}`);
  if (state.activeView === 'predict') renderPredict();
}

/* A link to the game opens it at once, before the report has loaded. */
function bootPredict() {
  if (pageParams().get('view') !== 'predict') return;
  state.activeView = 'predict';
  document.documentElement.dataset.static = 'off';
  markActiveView();
  $('#status').hidden = true;
  $('#content').hidden = false;
  renderWithoutReport();
}

/* Clear skeletons after render */
function clearSkeleton(view) {
  const section = document.querySelector(`[data-section="${view}"]`);
  if (!section) return;
  section.querySelectorAll('.skeleton-row, .skeleton-fixture, .skeleton-played-card, .skeleton-grid-cell, .skeleton-ladder-row').forEach(el => el.remove());
}

/* ---------- wiring -------------------------------------------------- */

/* The open view's name in VIEW_CODE: an Explore tool is one of its own, and a club or referee page without
   its subject falls back on another (render). */
function viewKey() {
  if (state.activeView === 'explore') return state.exploreItem ? `explore:${state.exploreItem}` : 'explore';
  if (state.activeView === 'team' && !state.teamFocusId) return 'table';
  if (state.activeView === 'europe' && state.europeMatch) return 'europe:match';
  return state.activeView;
}

/* These draw their own loading line and bring their code themselves; they wait for their styles only. */
const LOADS_ITSELF = new Set(['explore', 'referee', 'predict']);
const viewReady = (key = viewKey()) => (LOADS_ITSELF.has(state.activeView) ? stylesReady(key) : codeReady(key));

/* A view opened before its code is in (a tap in the first moments, before warmViews has been): the page
   being left stays up, dimmed as a rewind's is, until it can be drawn. */
let waitingFor = null;
function drawWhenReady() {
  const key = viewKey();
  if (waitingFor === key) return;
  waitingFor = key;
  const content = $('#content');
  content.classList.add('is-rewinding');
  content.setAttribute('aria-busy', 'true');
  const settle = () => {
    if (waitingFor !== key) return false;      // another view was opened meanwhile
    waitingFor = null;
    if (!seasonLoading) {
      content.classList.remove('is-rewinding');
      content.removeAttribute('aria-busy');
    }
    return true;
  };
  needCode(key).then(() => { if (settle()) render(); }, (error) => {
    if (!settle()) return;
    console.warn(`[Code] ${key} did not load`, error);
    track('load_error', { file: key, message: error.message });
    showStatusError(t('status.couldNotLoadSeason'), () => { $('#status').hidden = true; render(); });
  });
}

/* The other views' code, fetched and run a view at a time while the page is idle, so opening one is
   instant. Not on a connection that asks to save data: there a view brings its own when it opens. */
const WARM = ['overview', 'table', 'matches', 'team', 'match', 'grid', 'scenario', 'compare', 'ladder', 'share', 'explore:whatif'];
function warmViews() {
  if (navigator.connection?.saveData) return;
  const idle = window.requestIdleCallback ? (run) => window.requestIdleCallback(run, { timeout: 4000 }) : (run) => setTimeout(run, 300);
  const next = () => {
    const key = WARM.shift();
    if (key) idle(() => needCode(key).catch(() => { /* it is asked for again when it opens */ }).then(next));
    // Last, the club histories a club's page and Compare draw with.
    else if (!OWN_PAGE) idle(() => attachCareers(loadCareers()));
  };
  next();
}

function render() {
  // Before the sections change: a page that shortens clamps it. (The first draw leaves no page behind.)
  const scrolled = lastPageKey === null ? 0 : window.scrollY;
  // The same page drawn again (a club followed, a step in time, more data in) leaves the reader where they were.
  const subject = [state.activeView, state.exploreItem, state.teamFocusId, state.matchId, state.refereeFocus, state.league].join('|');
  const putBack = subject === state._drawnSubject ? holdPlace($('#content')) : null;
  state._drawnSubject = subject;
  const report = state.reports[state.league];
  // A readout raised on the old view would float over the new one: a tap on
  // a club name both raises the stake readout and opens the club.
  hideTooltip();
  if (!viewReady()) {
    drawWhenReady();
    return;
  }
  if (state.activeView !== 'predict') {
    window.PredictGame?.hide();
  }
  // The season is still on its way (or failed to come): only the game, which
  // does not read it, can be drawn (bootPredict).
  if (!report) {
    renderWithoutReport();
    return;
  }

  // Always render these (they're either always visible or quick)
  for (const button of document.querySelectorAll('[data-league]')) {
    button.hidden = !state.reports[button.dataset.league];
    button.setAttribute('aria-pressed', String(button.dataset.league === state.league));
  }
  renderSeasonOptions(report);
  renderTimeline(report);
  renderHero(report);

  // Show/hide sections based on active view
  for (const section of document.querySelectorAll('[data-section]')) {
    const views = section.dataset.section.split(' ');
    section.hidden = !views.includes(state.activeView);
  }

  // Europe has a file of its own to wait for: what the page arrived with stays up until it is drawn (renderEurope).
  const arrived = document.documentElement.dataset;
  arrived.static = state.activeView === 'page' || (state.activeView === 'europe' && arrived.static === 'on') ? 'on' : 'off';

  renderToolLinks(report);

  // Hide the rewind timeline on views where it isn't relevant
  const noRewind = new Set(['matches', 'europe', 'compare', 'model', 'team', 'predict', 'match', 'referee', 'page']);
  // In explore only the views of one rewound report follow it (EXPLORE_REWIND);
  // the mountain has its own build-up.
  placeTimeline(!noRewind.has(state.activeView)
    && (state.activeView !== 'explore' || EXPLORE_REWIND.has(state.exploreItem))
    && liveMatchdaysFor(state.league).length >= 2);
  // Lets the stylesheet slim the league hero down in a club's view, and fit
  // the season mountain to a phone's screen.
  document.body.dataset.view = state.activeView;
  document.body.dataset.viz = state.activeView === 'explore' ? state.exploreItem || '' : '';
  // The mountain fills the screen with chrome of its own; before the season it is an ordinary page.
  if (state.exploreItem === 'mountain' && exploreUnplayed()) document.body.dataset.viz = 'unplayed';
  // The hero just set the model badge beside the wordmark, which can take
  // room from the tabs.
  fitViews();

  // Team view requires a selected team; fall back to table if none
  if (state.activeView === 'team' && !state.teamFocusId) {
    state.activeView = 'table';
    markActiveView();
  }
  // A referee's page without a referee is the referees' list.
  if (state.activeView === 'referee' && !state.refereeFocus) {
    state.activeView = 'explore';
    state.exploreItem = 'referees';
    markActiveView();
  }

  // View-specific renders
  setMobileDrillBar(null);
  // Clear skeletons from previous view
  clearSkeleton(state._prevActiveView);
  clearSkeleton(state.activeView);
  switch (state.activeView) {
    case 'overview':
      renderOverview();
      break;
    case 'table':
      renderStandings(report);
      renderBandLegend(report);
      break;
    case 'grid':
      if (!anim.playing) {
        renderGrid(report);
        renderGridLegend(report);
        $('#grid-anim-play').hidden = liveMatchdaysFor(state.league).length < 2;
      }
      break;
    case 'ladder':
      if (!anim.playing) {
        renderLadder(state.reports);
        const days = liveMatchdaysFor(state.league);
        $('#ladder-anim-play').hidden = days.length < 2;
      }
      break;
    case 'matches':
      if (state._prevActiveView !== 'matches') state.matchesWeek = state.matchesWeekBack;
      state.matchesWeekBack = null;
      renderMatches(report);
      renderOddsLegend(report);
      break;
    case 'europe':
      renderEurope();
      break;
    case 'compare':
      populateCompare(report);
      renderCompare(report);
      break;
    case 'team':
      renderTeamView(report);
      break;
    case 'match':
      renderMatchView();
      break;
    case 'referee':
      renderRefereePage(report);
      break;
    case 'explore':
      renderExplore(report);
      break;
    case 'model':
      renderModelCard(report);
      break;
    case 'predict':
      renderPredict();
      break;
  }

  putBack?.();

  // Persist active view to URL for linkability
  const params = new URLSearchParams(window.location.search);
  params.set('view', state.activeView);
  if (state.activeView === 'team' && state.teamFocusId) {
    const teamName = (state.reports[state.league].table.find((t) => String(t.team_id) === String(state.teamFocusId)) || careerById(state.teamFocusId) || {}).team;
    if (teamName) params.set('team', teamName);
    else params.delete('team');
  } else {
    params.delete('team');
  }
  if (state.activeView === 'referee' && state.refereeFocus) params.set('ref', state.refereeFocus);
  else params.delete('ref');
  if (state.activeView === 'match' && state.matchId) params.set('match', state.matchId);
  else params.delete('match');   // a European match writes its own (europeAddress)
  if (state.activeView === 'explore' && state.exploreItem) params.set('viz', state.exploreItem);
  else params.delete('viz');
  if (state.activeView !== 'compare') { params.delete('compare'); params.delete('venue'); } // renderCompare writes them
  if (state.activeView !== 'explore' || state.exploreItem !== 'best') for (const key of ['bl', 'bs', 'bc', 'bv', 'bf', 'bo']) params.delete(key); // renderBest writes them
  europeAddress(params);
  ratingsAddress(params);
  if (state.activeView !== 'predict') params.delete('join');
  const locked = state.activeView === 'explore' && state.exploreItem === 'whatif' ? lockParam(state.whatIfLocks, report) : '';
  if (locked) params.set('lock', locked);
  else params.delete('lock');
  // Season and rewind date too, so a reload or a shared link lands where the
  // reader was; boot reads both back.
  if (report.league.season !== report.league.current_season) params.set('season', report.league.season);
  else params.delete('season');
  if (state.asof) params.set('asof', state.asof);
  else params.delete('asof');
  if (state.league !== 'eliteserien' && state.activeView !== 'page') params.set('league', state.league);
  else params.delete('league');

  // One search result per division: the canonical keeps only the league, so
  // view, team, season and rewind links all fold into their division's page.
  const meta = { league: report.league.name, season: report.league.season, chances: t(`meta.chances.${state.league}`) };
  // A division may carry its own search title (OBOS-ligaen leads with "odds").
  const leagueTitle = `meta.title.${state.league}`;
  document.title = t(t(leagueTitle) !== leagueTitle ? leagueTitle : 'meta.title', meta);
  if (state.activeView === 'team' && state.teamFocusId) {
    document.title = t('meta.team.title', { team: teamNameById(state.teamFocusId), season: meta.season });
  } else if (state.activeView === 'explore' && EXPLORE_ITEMS.includes(state.exploreItem)) {
    const seo = `explore.${state.exploreItem}.seo`;
    document.title = t(seo) !== seo ? t(seo, state.exploreItem === 'review' ? { ...meta, season: REVIEW_SEASON } : meta)
      : t('meta.tool.title', { tool: t(`explore.${state.exploreItem}.title`), league: meta.league, season: meta.season });
  }
  // A match without a page is on its competition's address, and is not that page.
  const visiting = state.activeView === 'europe' && state.europeMatch && !routePath().startsWith('/europa/kamp/');
  if (state.activeView === 'europe') {
    document.title = (state.europeMatch && europeTitle) || (state.europeComp ? t('meta.europe.comp', { comp: t(`europe.${state.europeComp}`) }) : t('meta.europe.title'));
  }
  if (state.activeView === 'match' && typeof findMatch === 'function') {
    const found = state.matchId ? findMatch(state.matchId) : null;
    if (found) document.title = t('match.meta.title', { home: found.match.home, away: found.match.away, date: formatDate(found.match.date) });
  }
  if (state.activeView === 'predict') document.title = window.PredictGame?.title() || `${t('predict.title')} — EliteTracker`;
  if (state.activeView === 'referee' && state.refereeFocus) document.title = t('meta.referee.title', { name: state.refereeFocus });
  document.querySelector('meta[name=description]').content = state.activeView === 'predict' ? t('predict.tagline')
    : state.activeView === 'referee' ? t('meta.referee.desc', { name: state.refereeFocus }) : t('meta.desc', meta);
  if (state.activeView === 'page') {
    document.title = currentLang === 'no' ? SHIPPED_HEAD.title : OWN_PAGE.title_en;
    document.querySelector('meta[name=description]').content = SHIPPED_HEAD.desc;
  } else if (!visiting && routePath() === SHIPPED_HEAD.path && currentLang === 'no' && !state.asof
      && (state.activeView === 'match' ? SHIPPED_HEAD.match : report.league.season === report.league.current_season)) {
    document.title = SHIPPED_HEAD.title;
    document.querySelector('meta[name=description]').content = SHIPPED_HEAD.desc;
  }
  // The newest result the numbers rest on (the report holds no build time).
  const through = report.league.matchdays?.at(-1)?.date;
  $('#footer-data').textContent = through
    ? t('footer.data', { date: dateText(new Date(`${through}T12:00:00Z`), { day: 'numeric', month: 'long', year: 'numeric' }) })
    : '';
  let canonical = document.querySelector('link[rel=canonical]');
  if (!canonical) {
    canonical = document.createElement('link');
    canonical.rel = 'canonical';
    document.head.appendChild(canonical);
  }
  const route = routePath();
  canonical.href = `https://elitetracker.no${route}`;
  // The page's key is read with the view and club in it, before the path takes them over.
  const key = pageKeyOf(params);
  queryBesidePath(params, route);
  const query = params.toString();
  // The game's own addresses (#boards, #leagues, #me, ...) are not another view's.
  const foreign = (state.activeView !== 'predict' && PREDICT_HASHES.has(window.location.hash.slice(1)))
    || (state.activeView !== 'page' && window.location.hash.startsWith('#runde-'));   // a fixture list's own (wireOwnPage)
  const hash = foreign ? '' : window.location.hash;
  const address = `${route}${query ? `?${query}` : ''}${hash}`;
  const here = window.history.state || {};
  if (lastPageKey !== null && key !== lastPageKey) {
    // A new page. Remember where the old one was scrolled to (and the Matches view its week, so Back from a
    // match lands on the week it was opened from); an overlay's entry becomes the new page's.
    if (!here.overlay) {
      const week = state._prevActiveView === 'matches' && state.matchesWeek != null ? { week: state.matchesWeek } : {};
      window.history.replaceState({ ...here, y: scrolled, ...week }, '');
      window.history.pushState({ n: historyDepth() + 1 }, '', address);
    } else {
      window.history.replaceState({ n: here.n }, '', address);
    }
  } else {
    window.history.replaceState(entryState(), '', address);
  }
  lastPageKey = key;
  // After the title, which the page view carries.
  syncFavoriteClubUi();
  pageView();
  state._prevActiveView = state.activeView;
  followWithCareers();
}

/* The list of clubs to follow, opened from the settings, the More sheet and the Overview. */
function openFavoritePicker(btn) {
  const current = getFavoriteClub();
  const options = [];
  if (current) options.push({ value: '', text: t('fav.none') });
  for (const slug of ['eliteserien', 'obosligaen']) {
    const rep = state.reports?.[slug];
    if (!rep?.table?.length) continue;
    const div = slug === 'eliteserien' ? 'Eliteserien' : 'OBOS';
    const sorted = [...rep.table].sort((a, b) => a.team.localeCompare(b.team, localeDate()));
    for (const row of sorted) options.push({ value: String(row.team_id), text: `${row.team} · ${div}` });
  }
  if (!options.length || typeof openPickMenu !== 'function') return;
  openPickMenu(btn, { label: t('fav.pick'), value: current || '', options, onPick: (val) => setFavoriteClub(val || null) });
}

function syncFavoriteClubUi() {
  const favId = typeof getFavoriteClub === 'function' ? getFavoriteClub() : null;
  const favName = favId && typeof teamNameById === 'function' ? teamNameById(favId) : null;
  for (const btn of [$('#settings-fav-btn'), $('#sheet-fav-btn')]) {
    if (!btn) continue;
    btn.replaceChildren();
    if (favId && favName) {
      const crest = teamLogo(favId, favName, true);
      if (crest) { crest.alt = ''; crest.setAttribute('aria-hidden', 'true'); btn.appendChild(crest); }
      btn.appendChild(el('span', '', shortName(favName)));
      btn.classList.add('has-fav');
    } else {
      btn.appendChild(el('span', '', t('fav.pick')));
      btn.classList.remove('has-fav');
    }
  }
}

/* Shared enter/exit View Transition for Team view: glides .overview-clubs
   smoothly between Overview and Team on every entry/exit path (crest click,
   Back button, Oversikt tab, or browser Back/Forward). */
function runTeamTransition(kind, update) {
  if (!document.startViewTransition || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    update();
    return;
  }
  const root = document.documentElement;
  root.style.setProperty('--view-scroll', `${window.scrollY}px`);
  root.dataset.transition = kind;
  const visibleStrip = () => document.querySelector('#team-content .overview-clubs, [data-section="overview"]:not([hidden]) .overview-clubs');
  const beforeStrip = visibleStrip();
  if (beforeStrip) beforeStrip.style.viewTransitionName = 'club-strip';
  let afterStrip = null;
  document.startViewTransition(() => {
    if (beforeStrip) beforeStrip.style.viewTransitionName = '';
    update();
    afterStrip = visibleStrip();
    if (afterStrip) afterStrip.style.viewTransitionName = 'club-strip';
  }).finished.finally(() => {
    if (afterStrip) afterStrip.style.viewTransitionName = '';
    delete root.dataset.transition;
  });
}

/* A card opening into a whole view, after Android 12's app launch (a container transform): the card
   pressed is a window that grows to the whole view, the view inside it scaled to the window's width
   and cropped below, coming in over the card's own picture as the page behind recedes; Back runs it
   the other way, the window shrinking into the card on the page returned to as that page comes
   forward. The card and the view's section carry one view-transition-name (card-window), the card on
   one side of the swap and the section on the other, and animateWindow drives the window's box, both
   pictures and the page behind (see "A card opens into its view"). A match opens out of its card
   (runMatchTransition), an Explore tool out of its thumbnail (runExploreWindow). */
const WINDOW_OPEN = { duration: 450, easing: 'cubic-bezier(0.2, 0, 0, 1)' };
const WINDOW_CLOSE = { duration: 380, easing: 'cubic-bezier(0.2, 0, 0, 1)' };
const WINDOW_RECEDE = 0.94;
function shownCard(node) {
  if (!node?.isConnected) return null;
  const r = node.getBoundingClientRect();
  return r.width && r.height && r.bottom > 0 && r.top < window.innerHeight ? node : null;
}
/* A match can have more than one card on a page (the match of the week and its row in the list): the
   one opened from is remembered by its place among them, so closing goes back into that one, or, with
   it on the page but off screen, into none. */
let matchOpenedFrom = null;
const matchCards = (id) => [...document.querySelectorAll(`#content [data-match-open="${CSS.escape(String(id))}"]`)];
function matchCardOnPage(id) {
  if (!id) return null;
  const cards = matchCards(id);
  if (matchOpenedFrom?.id === String(id) && cards[matchOpenedFrom.index]) return shownCard(cards[matchOpenedFrom.index]);
  return cards.find(shownCard) || null;
}
const viewSection = (name) => shownCard(document.querySelector(`#content [data-section="${name}"]`));
function animateWindow(opening, { card, view, radius, before, after }) {
  const html = document.documentElement;
  const vh = window.innerHeight;
  const timing = opening ? WINDOW_OPEN : WINDOW_CLOSE;
  const run = (pseudo, keyframes, opts) => html.animate(keyframes, { ...timing, fill: 'both', pseudoElement: pseudo, ...opts });
  const fade = (pseudo, keyframes) => run(pseudo, keyframes, { easing: 'linear' });
  // The window ends (or starts) as the part of the view on screen, never the whole page-tall view.
  const shown = { left: view.left, right: view.right, top: Math.max(view.top, 0), bottom: Math.min(view.bottom, vh) };
  const [a, b] = opening ? [card, shown] : [shown, card];
  const box = (r, rad) => ({ transform: `translate(${r.left}px, ${r.top}px)`, width: `${r.right - r.left}px`, height: `${r.bottom - r.top}px`, borderRadius: `${rad}px` });
  run('::view-transition-group(card-window)', [box(a, opening ? radius : 0), box(b, opening ? 0 : radius)]);
  // The view fills the window's width; scrolled, its part above the screen stays above the window.
  const hidden = shown.top - view.top;
  const lift = (r) => ({ transform: `translateY(${-hidden * (r.right - r.left) / (view.right - view.left)}px)` });
  const viewPic = `::view-transition-${opening ? 'new' : 'old'}(card-window)`;
  const cardPic = `::view-transition-${opening ? 'old' : 'new'}(card-window)`;
  run(viewPic, [lift(a), lift(b)]);
  // The page behind recedes about the middle of the screen (its picture's top stands where the page's did).
  const recede = (top) => ({ transformOrigin: `50% ${vh / 2 - top}px` });
  if (opening) {
    // The view (above the card in the window, on the page colour) comes in over the card, which stays.
    fade(viewPic, [{ opacity: 0 }, { opacity: 1, offset: 0.2 }, { opacity: 1 }]);
    run('::view-transition-old(content)', [{ ...recede(before.top), transform: 'scale(1)' }, { ...recede(before.top), transform: `scale(${WINDOW_RECEDE})` }]);
    fade('::view-transition-old(content)', [{ opacity: 1 }, { opacity: 1, offset: 0.5 }, { opacity: 0 }]);
    fade('::view-transition-new(content)', [{ opacity: 0 }, { opacity: 0, offset: 0.6 }, { opacity: 1 }]);
  } else {
    // The card (above the view) comes in as the window nears its size; the view goes only once it is covered.
    fade(cardPic, [{ opacity: 0 }, { opacity: 0, offset: 0.35 }, { opacity: 1, offset: 0.75 }, { opacity: 1 }]);
    fade(viewPic, [{ opacity: 1 }, { opacity: 1, offset: 0.9 }, { opacity: 0 }]);
    run('::view-transition-new(content)', [{ ...recede(after.top), transform: `scale(${WINDOW_RECEDE})` }, { ...recede(after.top), transform: 'scale(1)' }]);
    fade('::view-transition-old(content)', [{ opacity: 1 }, { opacity: 0, offset: 0.2 }, { opacity: 0 }]);
  }
}
/* `from`: what is named on the side being left (the card opening, the view's section closing);
   `find`: the same on the side arrived at, after the update. With either missing the page takes
   the `fallback` transition (a data-transition value) instead. */
function runWindowTransition(opening, update, { from = null, find = () => null, fallback } = {}) {
  if (!document.startViewTransition || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    update();
    return;
  }
  const root = document.documentElement;
  const content = $('#content');
  const before = content.getBoundingClientRect();
  const oldNode = shownCard(from);
  const oldBox = oldNode?.getBoundingClientRect();
  // Read now: the draw may take the card off the page.
  const cardRadius = (node) => parseFloat(getComputedStyle(node).borderTopLeftRadius) || 0;
  const openRadius = opening && oldNode ? cardRadius(oldNode) : 0;
  if (oldNode) oldNode.style.viewTransitionName = 'card-window';
  root.style.setProperty('--view-scroll', `${window.scrollY}px`);
  if (fallback) root.dataset.transition = fallback;
  else delete root.dataset.transition;
  let newNode = null;
  let frame = null;
  const transition = document.startViewTransition(async () => {
    if (oldNode) oldNode.style.viewTransitionName = '';
    // An update may hand back a promise of its draw (an Explore tool loading): the pictures wait for it.
    await update();
    const after = content.getBoundingClientRect();
    // The old picture stands where the old page stood, however far the new one is scrolled.
    root.style.setProperty('--view-scroll', `${after.top - before.top}px`);
    if (!oldNode) return;
    newNode = find();
    if (!newNode) return;
    newNode.style.viewTransitionName = 'card-window';
    const newBox = newNode.getBoundingClientRect();
    frame = {
      card: opening ? oldBox : newBox,
      view: opening ? newBox : oldBox,
      radius: opening ? openRadius : cardRadius(newNode),
      before,
      after,
    };
    root.dataset.transition = opening ? 'window-in' : 'window-out';
  });
  transition.ready.then(() => { if (frame) animateWindow(opening, frame); }).catch(() => {});
  transition.finished.finally(() => {
    if (newNode) newNode.style.viewTransitionName = '';
    delete root.dataset.transition;
  });
}
/* Into and out of a match: out of the card pressed (else the one on the page carrying the match's
   data-match-open) and back into it; with none on screen the view drills sideways. */
function runMatchTransition(kind, update, { origin = null, matchId = null } = {}) {
  const opening = kind === 'match-in';
  if (opening) {
    const card = shownCard(origin) || matchCardOnPage(matchId);
    const index = card && matchId ? matchCards(matchId).indexOf(card) : -1;
    matchOpenedFrom = index >= 0 ? { id: String(matchId), index } : null;
  }
  runWindowTransition(opening, update, {
    from: opening ? (shownCard(origin) || matchCardOnPage(matchId)) : viewSection('match'),
    find: () => (opening ? viewSection('match') : matchCardOnPage(matchId)),
    fallback: opening ? 'drill-in' : 'drill-out',
  });
}

// Switch the active view: shared by top-strip/bar clicks and the bar swipe.
// The page slides the way the tabs run (a swipe passes its own way, so the
// page follows the finger); see "Switching tab" in the stylesheet. On a
// phone the views in the More sheet are not beside the bar's, so going to
// one the page rises from below, as the sheet did, and coming back it sinks.
/* Into the game from somewhere on the site, counted by where (predict_open's `from`): which of the
   site's doors to Predict are used is the first thing the funnel has to show. */
function openPredict(from, focus = null) {
  track('predict_open', focus?.lean ? { from, pick: focus.lean } : { from });
  // A match to open on (the Match View's "Hvem vinner?"), picked up by predict.js when it draws.
  window.__predictFocus = focus;
  switchView('predict');
}

function switchView(view, { dir, origin, card, match = null } = {}) {
  closeSheet({ instant: true });
  if (anim.playing && view !== state.activeView) animStop();
  const order = VIEW_ORDER;
  const from = order.indexOf(state.activeView);
  const to = order.indexOf(view);
  const inSheet = (v) => !!document.querySelector(`.sheet__item[data-view="${v}"]`);
  const bar = $('#mobilebar');
  const vertical = dir === undefined && bar && getComputedStyle(bar).display !== 'none'
    && (inSheet(view) || inSheet(state.activeView));
  const update = () => {
    // The Explore tab always opens on its gallery.
    if (view === 'explore') state.exploreItem = null;
    // The Europe tab always opens on a competition, not on the match last read.
    if (view === 'europe') state.europeMatch = match;
    state.activeView = view;
    markActiveView();
    render();
    hideTooltip();
    window.scrollTo({ top: 0, behavior: 'instant' });
  };
  if (card && view !== state.activeView) {
    runWindowTransition(true, update, { from: card, find: () => viewSection(view), fallback: 'explore' });
    return;
  }
  if (state.activeView === 'team' && view !== 'team' && view !== 'match') {
    runTeamTransition('team-out', update);
    return;
  }
  if (view === state.activeView || !document.startViewTransition
      || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    update();
    return;
  }
  if ((view === 'match') !== (state.activeView === 'match')) {
    runMatchTransition(view === 'match' ? 'match-in' : 'match-out', update, { origin, matchId: state.matchId });
    return;
  }
  const root = document.documentElement;
  // The old view's picture leaves from where it stood (see "Switching tab").
  root.style.setProperty('--view-scroll', `${window.scrollY}px`);
  if (vertical) {
    root.dataset.transition = 'vertical';
    root.style.setProperty('--view-dir', inSheet(view) ? '1' : '-1');
  } else {
    root.style.setProperty('--view-dir', String(dir ?? (from >= 0 && to >= 0 && to < from ? -1 : 1)));
  }
  document.startViewTransition(update).finished.finally(() => { delete root.dataset.transition; });
}

function wire() {

  for (const button of document.querySelectorAll('[data-league]')) {
    button.addEventListener('click', () => {
      closeAllMenus();
      if (anim.playing) animStop();
      state.league = button.dataset.league;
      for (const other of document.querySelectorAll('[data-league]')) {
        other.setAttribute('aria-pressed', String(other === button));
      }
      render();
      hideTooltip();
    });
  }

  for (const button of document.querySelectorAll('[data-theme-choice]')) {
    button.addEventListener('click', () => {
      const choice = button.dataset.themeChoice;
      const current = localStorage.getItem('elitetracker-theme');
      if (current === choice) localStorage.removeItem('elitetracker-theme');
      else localStorage.setItem('elitetracker-theme', choice);
      resolveTheme();
      render();
    });
  }

  for (const button of document.querySelectorAll('[data-lang]')) {
    button.addEventListener('click', async () => {
      const lang = button.dataset.lang;
      try {
        await ensureLang(lang);
      } catch (error) {
        console.warn('[i18n] language load failed', error);
        return;
      }
      setLang(lang);
      for (const other of document.querySelectorAll('[data-lang]')) {
        other.setAttribute('aria-pressed', String(other === button));
      }
      render();
    });
  }

  for (const button of document.querySelectorAll('[data-view]')) {
    button.addEventListener('click', () => {
      if (button.dataset.view === 'predict') openPredict(button.closest('.mobilebar') ? 'mobilebar' : 'nav');
      else {
        if (button.dataset.view === 'europe') track('europe_open', { from: 'nav' });   // it keeps the competition last looked at
        switchView(button.dataset.view);
      }
    });
  }
  // A plain link to a view (the footer's to the game) stays in the page.
  for (const link of document.querySelectorAll('[data-view-link]')) {
    link.addEventListener('click', (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
      event.preventDefault();
      if (link.dataset.viewLink === 'predict') openPredict('footer');
      else switchView(link.dataset.viewLink);
    });
  }

  // Panel descriptions are clamped to two lines on a phone; a tap opens one.
  // Delegated, because every view rebuilds its own panel content.
  document.addEventListener('click', (event) => {
    const description = event.target.closest('.panel__head p');
    if (description) description.classList.toggle('is-expanded');
  });

  // Settings gear: toggle settings popover.
  const settingsBtn = $('#settings-btn');
  const settingsMenu = $('#settings-menu');
  settingsBtn.addEventListener('click', (event) => {
    event.stopPropagation();
    const open = !settingsMenu.hidden;
    settingsMenu.hidden = open;
    settingsBtn.setAttribute('aria-expanded', String(!open));
    if (!open) {
      positionPopover(settingsMenu, settingsBtn);
      menuFocusCleanup = trapFocus(settingsMenu);
    } else {
      menuFocusCleanup?.();
      menuFocusCleanup = null;
    }
  });

  // Masthead More tab: the views the strip has no room for.
  const viewsMore = $('#views-more');
  const viewsMenu = $('#views-more-menu');
  viewsMore.addEventListener('click', (event) => {
    event.stopPropagation();
    const open = !viewsMenu.hidden;
    closeAllMenus();
    if (open) return;
    viewsMenu.hidden = false;
    viewsMore.setAttribute('aria-expanded', 'true');
    positionPopover(viewsMenu, viewsMore);
    menuFocusCleanup = trapFocus(viewsMenu);
  });
  viewsMenu.addEventListener('click', (event) => {
    if (event.target.closest('[data-view]')) closeAllMenus();
  });
  window.addEventListener('resize', () => {
    if (!viewsMenu.hidden) closeAllMenus();
    refitViews();
  });
  document.fonts?.ready.then(refitViews);

  // Sync --masthead-h so sticky sub-bars (.team-tabs, etc.) never tuck under the masthead.
  const mastheadEl = $('.masthead');
  if (mastheadEl && typeof ResizeObserver === 'function') {
    const syncMastheadH = () => {
      const h = Math.round(mastheadEl.getBoundingClientRect().height);
      if (h > 0) document.documentElement.style.setProperty('--masthead-h', `${h}px`);
    };
    syncMastheadH();
    new ResizeObserver(syncMastheadH).observe(mastheadEl);
  }
  PHONE_SHEETS.addEventListener('change', () => {
    if (state.reports) render();
  });

  for (const button of document.querySelectorAll('[data-search]')) button.addEventListener('click', openSearch);

  // Mobile More button: toggle the sheet.
  const moreButton = $('#more-button');
  const moreSheet = $('#more-sheet');
  if (moreButton) {
    moreButton.addEventListener('click', () => {
      if (moreSheet.hidden) openSheet();
      else dismissSheet();
    });
  }
  for (const closer of document.querySelectorAll('[data-close-sheet]')) {
    closer.addEventListener('click', dismissSheet);
  }

  const stepMatchday = (delta) => {
    const range = $('#timeline-range');
    range.value = String(Number(range.value) + delta);
    range.dispatchEvent(new Event('input', { bubbles: true }));
  };
  $('#timeline-back').addEventListener('click', () => stepMatchday(-1));
  $('#timeline-forward').addEventListener('click', () => stepMatchday(1));

  $('#grid-anim-play').addEventListener('click', () => animStart());
  // The finish grid as a picture (share.js), or its link.
  $('[data-section="grid"] .panel__tools').append(shareButton({
    title: () => `${t('grid.title')} · ${state.reports[state.league]?.league.name || ''}`,
    image: () => shareFinishGrid(state.reports[state.league]),
  }));
  // Leaving the grid always clears its readout, even when the cell that had
  // the pointer was moved or replaced mid-animation and fires no leave itself.
  $('#grid').addEventListener('pointerleave', hideTooltip);

  $('#ladder-anim-play').addEventListener('click', () => animStart());
  for (const button of document.querySelectorAll('.grid-anim-speed [data-speed]')) {
    button.addEventListener('click', () => animSetSpeed(Number(button.dataset.speed)));
  }

  for (const button of document.querySelectorAll('#standings .sort-btn')) {
    button.addEventListener('click', () => toggleSort(button.dataset.sortKey));
  }

  // Bind table view toggle buttons.
  for (const button of document.querySelectorAll('[data-table-tab]')) {
    button.addEventListener('click', () => openTableTab(button.dataset.tableTab));
  }

  $('#season-select').addEventListener('change', async (event) => {
    await loadSeason(Number(event.target.value));
  });

  $('#timeline-range').addEventListener('input', onTimelineInput);
  $('#timeline-now').addEventListener('click', () => { if (anim.playing) animStop(); rewindTo(null); });
  // Folding the panel on a rewound page goes back to live as well: a page
  // that shows an old day must keep the slider that says so.
  $('#timeline-toggle').addEventListener('click', () => {
    const open = !$('#timeline').classList.contains('is-open');
    setTimelineOpen(open);
    if (!open && state.asof) {
      if (anim.playing) animStop();
      rewindTo(null);
    }
  });

  for (const select of [$('#compare-a'), $('#compare-b')]) {
    select.addEventListener('change', () => {
      renderCompare(state.reports[state.league]);
      const a = $('#compare-a');
      const b = $('#compare-b');
      track('compare_clubs', {
        club_a: (typeof teamNameById === 'function' && teamNameById(a.value)) || a.selectedOptions[0]?.text,
        club_b: (typeof teamNameById === 'function' && teamNameById(b.value)) || b.selectedOptions[0]?.text,
        venue: state.compareVenue || 'home',
      });
    });
  }

  for (const btn of [$('#settings-fav-btn'), $('#sheet-fav-btn')]) {
    if (!btn) continue;
    btn.addEventListener('click', () => openFavoritePicker(btn));
  }

  document.addEventListener('keydown', (event) => {
    const typing = event.target.closest?.('input, textarea, select, [contenteditable]');
    const key = event.key?.toLowerCase();      // none when the browser fills a field in
    if ((key === '/' && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) || (key === 'k' && (event.ctrlKey || event.metaKey) && !event.shiftKey && !event.altKey)) {
      event.preventDefault();
      if (!searchOpen()) openSearch();
      return;
    }
    if (event.key !== 'Escape' || searchOpen()) return;   // the search dialog closes itself
    const hasSheet = !$('#more-sheet')?.hidden
      || !!document.querySelector('.popover-menu.is-sheet:not([hidden]), .compare__menu.is-sheet:not([hidden])');
    if (hasSheet && typeof dismissOverlay === 'function') dismissOverlay(() => closeAllMenus());
    else closeAllMenus();
  });

// Close menus when clicking outside.
  document.addEventListener('pointerdown', (event) => {
    const settingsMenu = $('#settings-menu');
    const settingsBtn = $('#settings-btn');
    const leagueMenu = $('#hero-league-menu');
    const seasonMenu = $('#hero-season-menu');
    const viewsMenu = $('#views-more-menu');
    if (!viewsMenu.hidden && !viewsMenu.contains(event.target) && !event.target.closest('#views-more')) {
      viewsMenu.hidden = true;
      $('#views-more').setAttribute('aria-expanded', 'false');
      menuFocusCleanup?.();
      menuFocusCleanup = null;
    }
    if (!settingsMenu.hidden && !settingsMenu.contains(event.target) && event.target !== settingsBtn) {
      settingsMenu.hidden = true;
      settingsBtn.setAttribute('aria-expanded', 'false');
      menuFocusCleanup?.();
      menuFocusCleanup = null;
    }
    if (!leagueMenu.hidden && !leagueMenu.contains(event.target) && !event.target.closest('.hero-title-part[data-role="division"]')) {
      if (leagueMenu.classList.contains('is-sheet') && event.target.closest?.('.menu-scrim')) return;
      const closeLeague = () => {
        leagueMenu.hidden = true;
        leagueMenu.classList.remove('is-sheet');
        $('.hero-title-part[data-role="division"]')?.setAttribute('aria-expanded', 'false');
        if (typeof hideMenuScrim === 'function') hideMenuScrim();
        menuFocusCleanup?.();
        menuFocusCleanup = null;
      };
      if (leagueMenu.classList.contains('is-sheet') && typeof dismissOverlay === 'function') dismissOverlay(closeLeague);
      else closeLeague();
    }
    if (!seasonMenu.hidden && !seasonMenu.contains(event.target) && !event.target.closest('.hero-title-part[data-role="season"]')) {
      if (seasonMenu.classList.contains('is-sheet') && event.target.closest?.('.menu-scrim')) return;
      const closeSeason = () => {
        seasonMenu.hidden = true;
        seasonMenu.classList.remove('is-sheet');
        $('.hero-title-part[data-role="season"]')?.setAttribute('aria-expanded', 'false');
        if (typeof hideMenuScrim === 'function') hideMenuScrim();
        menuFocusCleanup?.();
        menuFocusCleanup = null;
      };
      if (seasonMenu.classList.contains('is-sheet') && typeof dismissOverlay === 'function') dismissOverlay(closeSeason);
      else closeSeason();
    }
  });

  // Mobile gesture handling: swipe navigation, pull-to-refresh, swipe-to-dismiss sheet
  initMobileGestures();

  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    resolveTheme();
    render();
  });

  document.addEventListener('click', (event) => {
    const link = event.target.closest('[data-open-tool]');
    if (link) openTool(link.dataset.openTool, link);
  });

  window.addEventListener('popstate', (event) => restoreFromAddress(event.state, event.hasUAVisualTransition));
}

/* Back and Forward: the page the address names. A popup or sheet open over the page closes first (Back
   from it stays on the page); a different page (view, tool, club) is read back from the query, whatever it
   leaves out reset to its default. The game's own entries (a tab's #hash) are its own. */
/* `uaTransition`: the browser has already animated the step (a phone's swipe back), so no transition runs. */
function restoreFromAddress(entry, uaTransition = false) {
  if (!booted || !state.reports[state.league]) return;
  const params = pageParams();
  const ownStep = overlaySteppedBack;      // an overlay's ×, scrim or Escape stepping off its entry (dismissOverlay)
  overlaySteppedBack = false;
  // Landed on an overlay's own entry (Back from the share sheet over the popup): only what lies above it closes.
  if (entry && entry.overlay) {
    if (entry.overlay !== 'share' && shareOpen()) shareClose();
    return;
  }
  // A popup, sheet or picker still open belongs to the page being left.
  if (!ownStep) {
    if (shareOpen()) shareClose();
    closeScenario({ restore: false });
    closeAllMenus();
  }
  const key = pageKeyOf(params);
  if (key === lastPageKey) return;
  lastPageKey = key;                       // so the draw below replaces the entry instead of pushing
  if (anim.playing) animStop();
  const wasTeam = state.activeView === 'team';
  const nextIsTeam = params.get('view') === 'team' || Boolean(params.get('team'));
  const wasMatch = state.activeView === 'match';
  const nextIsMatch = params.get('view') === 'match';
  const matchId = wasMatch ? state.matchId : params.get('match');
  const doRestore = () => {
    const league = params.get('league');
    state.league = league && state.reports[league] ? league : 'eliteserien';
    for (const button of document.querySelectorAll('[data-league]')) {
      button.setAttribute('aria-pressed', String(button.dataset.league === state.league));
    }
    state.teamFocusId = null;
    state.exploreItem = null;
    state.refereeFocus = null;
    applyViewParameter();
    if (state.activeView === 'matches' && Number.isInteger(entry?.week)) state.matchesWeek = state.matchesWeekBack = entry.week;
    if (state.activeView === 'team') applyTeamParameter();
    if (state.activeView !== 'team' || !state.teamFocusId) render();
    window.scrollTo({ top: (entry && entry.y) || 0, behavior: 'instant' });
  };
  // An Explore tool opened from or closed to the gallery (not one tool to another).
  const nextPage = pageParams();
  const wasTool = state.activeView === 'explore' ? state.exploreItem : null;
  const nextTool = nextPage.get('view') === 'explore' && EXPLORE_ITEMS.includes(nextPage.get('viz')) ? nextPage.get('viz') : null;
  const toolStep = state.activeView === 'explore' && nextPage.get('view') === 'explore' && !wasTool !== !nextTool;
  // Back from a tool (or the Ladder) to the page whose card it was opened from.
  const leaving = state.activeView === 'explore' ? wasTool : state.activeView;
  const toolBack = Boolean(leaving) && toolOpenedFrom?.id === leaving && (nextPage.get('view') || '') !== state.activeView;
  const go = (animate = true) => {
    if (toolBack) {
      if (!animate || uaTransition) doRestore();
      else if (wasTool) runExploreWindow(wasTool, false, doRestore);
      else runWindowTransition(false, doRestore, { from: viewSection(leaving), find: () => toolThumbOnPage(leaving), fallback: 'explore' });
    // A match grows from and shrinks into its card, the club's page included.
    } else if (wasMatch !== nextIsMatch) {
      if (animate && !uaTransition) runMatchTransition(wasMatch ? 'match-out' : 'match-in', doRestore, { matchId });
      else doRestore();
    } else if (toolStep) {
      // An Explore tool grows from and shrinks into its thumbnail.
      if (animate && !uaTransition) runExploreWindow(wasTool || nextTool, Boolean(nextTool), doRestore);
      else doRestore();
    } else if (wasTeam !== nextIsTeam) runTeamTransition(wasTeam ? 'team-out' : 'team-in', doRestore);
    else doRestore();
  };
  // The entry's season comes back too: an earlier meeting opened from the
  // match view loads its own season, and Back to the match it came from
  // must load that one again, or the match is not in the reports.
  const current = state.reports[state.league]?.league.current_season;
  const wanted = Number(params.get('season')) || current;
  if (wanted && wanted !== Number(state.season)) {
    // The view and match first: the season load draws the page, and that draw
    // must be of the entry being returned to, or it would push a new one.
    applyViewParameter();
    // That load has drawn the page already: nothing is left to grow or shrink.
    loadSeason(wanted).then(() => { if (Number(state.season) === wanted) go(false); });
    return;
  }
  go();
}

/* ?league=obosligaen&team=Viking makes any view linkable. Team is matched on
   name so a shared link stays readable. */
/* ?sort=rating&dir=desc — the table view is linkable like the rest. */
function applySortParameter() {
  const params = new URLSearchParams(window.location.search);
  const key = params.get('sort');
  state.sort = DEFAULT_SORT[state.tableView] || DEFAULT_SORT.current;
  if (!key) return;
  const known = document.querySelector(`#standings th[data-sort-col="${CSS.escape(key)}"]`);
  if (!known) return;
  const dir = params.get('dir') === 'asc' ? 1 : params.get('dir') === 'desc' ? -1
    : SORT_ASCENDING_FIRST.has(key) ? 1 : -1;
  state.sort = { key, dir };
}

function applyLeagueParameter() {
  const league = pageParams().get('league');
  if (!league || !state.reports[league]) return;
  state.league = league;
  for (const button of document.querySelectorAll('[data-league]')) {
    button.setAttribute('aria-pressed', String(button.dataset.league === league));
  }
}

/* Team is matched on name so a shared link stays readable. Applied after the
   first render, once the club list exists. */
function applyTeamParameter({ draw = true } = {}) {
  const wanted = pageParams().get('team');
  if (!wanted) return;
  const pool = state.careers?.teams || Object.values(state.reports).flatMap((r) => r.table);
  const club = pool.find((team) => team.team.toLowerCase() === wanted.toLowerCase())
    || pool.find((team) => clubSlug(team.team) === clubSlug(wanted));
  if (!club) return;
  if (draw) { openTeamView(club.team_id, club.team); return; }
  followTeamLeague(club.team_id);
  state.teamFocusId = club.team_id;
  state.activeView = 'team';
  markActiveView();
}

/* The tab strip, mobile bar, and any other data-view buttons are marked from
   here. On desktop the strip scrolls sideways once it outgrows its container,
   so its active tab is pulled back into sight. On mobile the fixed bar shows
   four views; when the current one lives in the sheet, More carries the mark
   so the bar is never blank. */
/* The masthead's tabs that do not fit go behind a "More" tab, last first, as
   the phone's More sheet holds what its bottom bar has no room for; More is
   marked when the open view is among them. Measured rather than set by a
   breakpoint, since the labels' width differs by language. A phone hides the
   whole strip for its bottom bar. */
/* The views in the navigation's order: the five the masthead always shows,
   then the three under More. A slide between views moves this way. */
const VIEW_ORDER = ['overview', 'table', 'grid', 'ladder', 'matches', 'predict', 'explore', 'europe', 'compare', 'model'];

/* The masthead's right-hand group keeps the width it has with every picker
   on show, so the views that hide the division picker (the overview, the
   ladder, ...) leave its room empty rather than hand it to the tabs, and the
   tabs never move between views. */
function reserveMastheadEnd() {
  const end = $('.masthead__end');
  if (!end) return;
  if (PHONE_SHEETS.matches) {
    end.style.minWidth = '';
    return;
  }
  end.style.minWidth = '';
  document.body.classList.add('masthead-measure');
  const width = end.getBoundingClientRect().width;
  document.body.classList.remove('masthead-measure');
  end.style.minWidth = `${Math.ceil(width)}px`;
}

/* The masthead's tabs: the five primary views, More always after them (the
   ladder, the compare tool and the model card). Only when the window is too
   narrow for all five does one fold into More, from the end; what folds
   depends on the window's width alone, never on the view open. */
let viewsFitFor = null;       // the words the tabs were last measured with; null when the window or the font changed
function fitViews() {
  const holder = $('.masthead__views');
  const more = $('#views-more');
  if (!holder || !more) return;
  const words = PHONE_SHEETS.matches ? 'phone' : `${holder.textContent}|${$('.wordmark')?.textContent}|${$('.masthead__end')?.textContent}`;
  if (words !== viewsFitFor) measureViews(holder);
  viewsFitFor = words;
  const inMenu = !!document.querySelector(`#views-more-menu [data-view="${state.activeView}"]:not([hidden])`);
  more.setAttribute('aria-pressed', String(inMenu));
}
function refitViews() {
  viewsFitFor = null;
  fitViews();
}

function measureViews(holder) {
  reserveMastheadEnd();
  if (PHONE_SHEETS.matches) return;
  const tabs = [...holder.querySelectorAll('.switch [data-view]')];
  const items = new Map([...document.querySelectorAll('#views-more-menu [data-view]')].map((item) => [item.dataset.view, item]));
  for (const tab of tabs) {
    tab.hidden = false;
    items.get(tab.dataset.view).hidden = true;
  }
  const fits = () => holder.scrollWidth <= holder.clientWidth + 1;
  if (holder.offsetParent && !fits()) {
    for (const tab of [...tabs].reverse()) {
      if (fits() || tab.dataset.view === 'overview') break;
      tab.hidden = true;
      items.get(tab.dataset.view).hidden = false;
    }
  }
}

/* The views that share the table's tabs. */
const TABLE_VIEWS = new Set(['table', 'grid', 'ladder']);

function markTableTabs() {
  const tabs = $('#table-tabs');
  tabs.hidden = !TABLE_VIEWS.has(state.activeView);
  const open = state.activeView === 'table' ? state.tableView : state.activeView;
  for (const button of tabs.querySelectorAll('[data-table-tab]')) {
    button.setAttribute('aria-pressed', String(button.dataset.tableTab === open));
  }
}

/* A tab of the table's: a view of its own (grid, ladder), or one of the table's sets of columns. */
function openTableTab(tab) {
  if (TABLE_VIEWS.has(tab)) {
    if (tab !== state.activeView) switchView(tab);
  } else if (state.activeView === 'table') {
    toggleTableView(tab);
  } else {
    setTableView(tab);
    switchView('table');
  }
  track('set_table_view', { table_view: tab });
}

function markActiveView() {
  // A referee's page belongs to Explore, as the referees' list does.
  // The finish grid and the ladder are tabs of the table's (markTableTabs).
  const shown = state.activeView === 'referee' ? 'explore' : state.activeView === 'page' ? OWN_PAGE.tab
    : TABLE_VIEWS.has(state.activeView) ? 'table' : state.activeView;
  for (const button of document.querySelectorAll('[data-view]')) {
    const active = button.dataset.view === shown;
    button.setAttribute('aria-pressed', String(active));
    if (active && !PHONE_SHEETS.matches && button.closest('.masthead__views')) {
      button.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }
  }
  // The mobile bar shows four views; when the current one lives in the sheet,
  // More carries the mark so the bar is never blank.
  // A single match is opened from Kamper; a club keeps the primary tab it was opened from, and has none
  // when it is the first page of the visit (a link, a search result).
  if (['overview', 'table', 'matches', 'predict', 'explore'].includes(shown)) {
    state.lastPrimaryView = shown;
  }
  const barView = state.activeView === 'match' ? 'matches'
    : state.activeView === 'team' ? (state.lastPrimaryView || null)
      : shown;
  const barItems = [...document.querySelectorAll('.mobilebar__item[data-view]')];
  for (const button of barItems) {
    if (button.dataset.view === barView) button.setAttribute('aria-pressed', 'true');
  }
  const inBar = barItems.some((button) => button.dataset.view === barView);
  const moreBtn = $('#more-button');
  if (moreBtn) moreBtn.setAttribute('aria-pressed', String(!inBar && barView !== null));
  markTableTabs();
  fitViews();
}

/* Focus trap cleanup for whichever popover is open; only one can be, since
   every opener closes the rest first. */
let menuFocusCleanup = null;

function closeAllMenus() {
  if (searchOpen()) closeSearch();
  for (const menu of document.querySelectorAll('.popover-menu')) menu.hidden = true;
  for (const part of document.querySelectorAll('.hero-title-part')) part.setAttribute('aria-expanded', 'false');
  if (typeof closePickMenu === 'function') closePickMenu();
  if (typeof closeCompareMenu === 'function') closeCompareMenu();
  const btn = $('#settings-btn');
  if (btn) btn.setAttribute('aria-expanded', 'false');
  $('#views-more')?.setAttribute('aria-expanded', 'false');
  menuFocusCleanup?.();
  menuFocusCleanup = null;
  hideMenuScrim();
  closeSheet({ instant: true });
  syncSheetLock();
}

/* On a phone a picker (division, season, a club to compare) opens as a
   bottom sheet over a scrim, as the More sheet does, instead of a dropdown
   as narrow as the pill that opened it. */
let menuScrimEl = null;
function phoneMenu(menu, close, { handle = null } = {}) {
  if (!PHONE_SHEETS.matches) return;
  if (!menuScrimEl) {
    menuScrimEl = el('div', 'menu-scrim');
    menuScrimEl.setAttribute('aria-hidden', 'true');
    document.body.appendChild(menuScrimEl);
  }
  const dismiss = () => dismissOverlay(() => close());
  menuScrimEl.hidden = false;
  menuScrimEl.onclick = (event) => { event.stopPropagation(); dismiss(); };
  for (const prop of ['top', 'left', 'right', 'width', 'minWidth']) menu.style[prop] = '';
  menu.classList.add('is-sheet');
  attachSheetDrag(menu, { scrim: menuScrimEl, dismiss, handle });
  pushOverlay('menu');
  syncSheetLock();
  menu.querySelector('[aria-current="true"], [aria-selected="true"]')?.scrollIntoView({ block: 'center' });
}
function hideMenuScrim() {
  if (menuScrimEl) menuScrimEl.hidden = true;
  for (const menu of document.querySelectorAll('.is-sheet')) menu.classList.remove('is-sheet');
  syncSheetLock();
}

function positionPopover(menu, anchor) {
  const rect = anchor.getBoundingClientRect();
  menu.style.position = 'fixed';
  menu.style.top = `${rect.bottom + 6}px`;
  menu.style.right = `${window.innerWidth - rect.right}px`;
}

let sheetFocusCleanup = null;
let sheetCloseTimer = 0;

function openSheet() {
  const sheet = $('#more-sheet');
  const btn = $('#more-button');
  if (!sheet) return;
  if (sheetCloseTimer) {
    clearTimeout(sheetCloseTimer);
    sheetCloseTimer = 0;
  }
  sheet.classList.remove('is-closing');
  sheet.hidden = false;
  if (btn) btn.setAttribute('aria-expanded', 'true');
  sheetFocusCleanup = trapFocus(sheet.querySelector('.sheet__panel'));
  pushOverlay('sheet');
  syncSheetLock();
}

function closeSheet({ instant = false } = {}) {
  const sheet = $('#more-sheet');
  const btn = $('#more-button');
  if (!sheet || sheet.hidden) return;
  const finish = () => {
    sheetCloseTimer = 0;
    const hadFocus = sheet.contains(document.activeElement);
    sheet.classList.remove('is-closing');
    sheet.hidden = true;
    if (sheetFocusCleanup) {
      sheetFocusCleanup();
      sheetFocusCleanup = null;
    }
    if (btn) {
      btn.setAttribute('aria-expanded', 'false');
      if (hadFocus) btn.focus();
    }
    syncSheetLock();
  };
  if (instant || sheet.classList.contains('is-closing') || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
    if (sheetCloseTimer) clearTimeout(sheetCloseTimer);
    finish();
    return;
  }
  sheet.classList.add('is-closing');
  if (sheetCloseTimer) clearTimeout(sheetCloseTimer);
  sheetCloseTimer = setTimeout(finish, 170);
}

/* ?view=grid makes any view linkable. Applied early so the first render
   shows the requested view instead of the default table. */
function applyViewParameter() {
  const params = pageParams();
  const asked = params.get('view');
  // Next Up and Played Results were merged into Matches; old links still land.
  const view = asked === 'next-up' || asked === 'played' ? 'matches' : asked;
  const validViews = new Set(['overview', 'table', 'grid', 'ladder', 'matches', 'europe', 'compare', 'explore', 'team', 'model', 'predict', 'match', 'referee']);
  if (OWN_PAGE) validViews.add('page');
  if (view && validViews.has(view)) {
    state.activeView = view;
    if (view === 'match') state.matchId = params.get('match');
    if (view === 'referee') state.refereeFocus = params.get('ref');
    if (view === 'europe') {
      Object.assign(state, { europeComp: params.get('comp'), europeTab: params.get('tab'), europeRound: params.get('round'),
        europeMatch: params.get('match') });
    }
    if (EXPLORE_ITEMS.includes(params.get('viz'))) state.exploreItem = params.get('viz');
    if (state.exploreItem === 'ratings') state.ratings = ratingsFromParams(params);
    state.whatIfLocks = parseLocks(params.get('lock'));
    markActiveView();
  }
}

/* Before a season's first match the table opens on the prediction, not on
   alphabetical zeros; a season under way puts back the table that replaced. */
let tableOpenedOnPrediction = false;
function openTableForSeason(report) {
  if (isPreseason(report)) {
    if (state.tableView !== 'current') return;
    tableOpenedOnPrediction = true;
    state.tableView = 'prediction';
  } else {
    if (tableOpenedOnPrediction && state.tableView === 'prediction') state.tableView = 'current';
    else if (!tableOpenedOnPrediction) return;
    tableOpenedOnPrediction = false;
  }
  state.sort = DEFAULT_SORT[state.tableView];
}

/* Older seasons exist as static files (or are built on the live server the
   first time they are asked for), so this can take a moment. Say so rather
   than appearing to hang. */
async function loadSeason(season) {
  // Every way into a new season goes through here, so the animation and a
  // pending slider fetch (both tied to the old season) are stopped here too.
  if (anim.playing) animStop();
  clearTimeout(state.rewindTimer);
  const token = ++latestLoad;
  seasonLoading = true;
  const select = $('#season-select');
  select.disabled = true;
  const previous = state.season;
  // A past season is a larger download: dim the page and mark it busy, as a
  // rewind does, so a slow fetch does not look like a dead click.
  const content = $('#content');
  content.classList.add('is-rewinding');
  content.setAttribute('aria-busy', 'true');
  try {
    const response = await fetch(reportUrl(season));
    if (!response.ok) throw new Error(`server returned ${response.status}`);
    const reports = applyShortNames(await response.json());
    if (token !== latestLoad) return;
    state.reports = reports;
    rememberLiveMatchdays(reports);
    state.season = season;
    state.matchesWeek = null;
    state.whatIfWeek = null;
    if (!reports[state.league]) {
      const fallback = Object.keys(reports)[0];
      if (fallback) state.league = fallback;
    }
    openTableForSeason(reports[state.league]);
    // Only now: a failed load leaves the old (possibly rewound) page up, and
    // state.asof must keep describing it.
    state.asof = requestedAsof = null;
    if (state.activeView === 'team' && state.teamFocusId) followTeamLeague(state.teamFocusId);
    $('#status').hidden = true; // clears an earlier failure's message
    render();
  } catch (error) {
    if (token !== latestLoad) return;
    requestedAsof = state.asof; // a rewind this load cancelled never landed
    select.value = String(previous);
    console.warn('[Season] load failed', error);
    showStatusError(t('status.couldNotLoad', { season }), () => loadSeason(season));
  } finally {
    if (token === latestLoad) {
      seasonLoading = false;
      select.disabled = false;
      content.classList.remove('is-rewinding');
      content.removeAttribute('aria-busy');
    }
  }
}

function renderSeasonOptions(report) {
  const select = $('#season-select');
  const seasons = report.league.seasons || [report.league.season];
  if (select.options.length !== seasons.length) {
    select.replaceChildren();
    for (const season of [...seasons].reverse()) {
      const option = el('option', '', season === report.league.current_season ? t('season.live', { season }) : String(season));
      option.value = String(season);
      select.appendChild(option);
    }
  }
  select.value = String(report.league.season);
}

/* A page of its own (OWN_PAGE): its rows of numbers and clubs open on the one that is current, a round's
   number goes to the round further down, and the number follows the reader. */
function wireOwnPage() {
  const block = $('#static');
  const centre = (a) => {
    const row = a.closest('ol, ul');
    row.scrollLeft += a.getBoundingClientRect().left - row.getBoundingClientRect().left - (row.clientWidth - a.offsetWidth) / 2;
  };
  block.querySelectorAll('.static-clubs [aria-current]').forEach(centre);
  const numbers = new Map([...block.querySelectorAll('.static-jump a')].map((a) => [a.hash.slice(1), a]));
  if (!numbers.size) return;
  const rounds = [...block.querySelectorAll('.static-season > [id]')];
  let marked = null;
  const mark = (a) => {
    if (!a || a === marked) return;
    marked?.removeAttribute('aria-current');
    a.setAttribute('aria-current', 'true');
    marked = a;
    centre(a);
  };
  block.querySelector('.static-jump').addEventListener('click', (event) => {
    const a = event.target.closest('a');
    if (!a || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    // The same entry: Back leaves the page, however many rounds were looked at.
    window.history.replaceState(window.history.state, '', a.hash);
    const round = document.getElementById(a.hash.slice(1));
    round.tabIndex = -1;
    round.focus({ preventScroll: true });
    round.scrollIntoView({ behavior: 'instant' });
    mark(a);
  });
  // The round whose card crosses a line a little under the numbers.
  const seen = new IntersectionObserver((entries) => {
    const at = entries.find((entry) => entry.isIntersecting);
    if (at) mark(numbers.get(at.target.id));
  }, { rootMargin: '-140px 0px -60% 0px' });
  rounds.forEach((round) => seen.observe(round));
  mark(numbers.get(rounds[0].id));
}

/* Where a page of its own was left, for Back from another page: the part at the top of the screen and how far
   into it, which holds where a crest or a font still to come moves what stands above. */
const ownPageParts = () => [...$('#static').querySelectorAll(':scope > *, .static-season > *')];
function ownPagePlace() {
  const parts = ownPageParts();
  const at = parts.findLastIndex((part) => !part.matches('.static-season, .static-jump') && part.getBoundingClientRect().top <= 0);
  return at < 0 ? null : [at, Math.round(-parts[at].getBoundingClientRect().top)];
}
function restoreOwnPagePlace([at, into]) {
  const part = ownPageParts()[at];
  if (!part) return;
  part.scrollIntoView({ behavior: 'instant' });
  window.scrollBy({ top: part.getBoundingClientRect().top + into, behavior: 'instant' });
}

async function boot() {
  const place = OWN_PAGE && window.history.state?.place;
  // Back lands where the page was left (restoreFromAddress); the browser's own guess comes too early.
  try { window.history.scrollRestoration = 'manual'; } catch { /* the browser's own */ }
  resolveTheme();
  document.documentElement.lang = htmlLang(currentLang);
  for (const button of document.querySelectorAll('[data-lang]')) {
    button.setAttribute('aria-pressed', String(button.dataset.lang === currentLang));
  }
  // Start report + careers fetches immediately while the active language table finishes loading.
  const reportLoad = fetch(reportUrl(null)).then((r) => {
    if (!r.ok) throw new Error(`server returned ${r.status}`);
    return r.json();
  });
  reportLoad.catch(() => {}); // it can fail while the words still load; the try below says so, not an unhandled rejection
  // The opening view's own code, asked for in the page's head, comes in beside the words; a view that needs
  // its code to draw waits for it below, or asks again (render).
  const viewCode = needCode(OPENING_VIEW).catch((error) => console.warn('[Boot] view code unavailable', error));
  await ensureLang(currentLang);
  applyTranslations();
  wire();
  bootPredict();

  // The report draws the page. careers.json (club histories, head-to-heads,
  // the rating each result moved) is several times its size, so it follows
  // behind and the views that read it are drawn again when it lands.
  try {
    // The season's ratings are a few KB and come beside it for the views that show them, which then draw once.
    // The clubs' whole histories come behind it: they would only slow what draws the page. (A page of its own
    // reads none: it waits until the reader opens a view.)
    const recent = ['overview', 'table', 'matches', 'match'].includes(OPENING_VIEW) ? loadCareers('careers-recent').catch(() => null) : null;
    if (/^(team|compare)$/.test(OPENING_VIEW)) reportLoad.then(() => loadCareers(), () => {});
    // The overview's card for the clubs in Europe can stand at the top: in with the rest, it moves nothing. A second at most.
    const europe = /^(overview|team)$/.test(OPENING_VIEW) ? Promise.race([fetchEurope(), new Promise((done) => { setTimeout(done, 1000); })]) : null;
    const [reports, ratings] = await Promise.all([reportLoad, recent, viewCode, europe]);
    if (ratings) state.careers = applyShortNamesToCareers(ratings);

    state.reports = applyShortNames(reports);
    rememberLiveMatchdays(state.reports);
    state.season = reports[state.league].league.season;

    $('#status').hidden = true;
    $('#content').hidden = false;

    const params = pageParams();
    for (const r of Object.values(state.reports)) for (const row of r.table) routeClubs.add(clubSlug(row.team));
    applyLeagueParameter();
    // The bare front page opens on the division of the club the reader follows; any other address says its own.
    const favourite = getFavoriteClub();
    if (favourite && window.location.pathname === '/' && !window.location.search) followTeamLeague(favourite);
    openTableForSeason(state.reports[state.league]);
    applySortParameter();
    applyViewParameter();
    // A club link can name a club only careers.json knows (one from another
    // season), so that one link waits for it.
    // (a club in this season's tables, which a club page names, need not wait for it)
    const wantedClub = params.get('team')?.toLowerCase();
    const inTables = Object.values(state.reports).some((r) => wantedClub && r.table.some((row) => row.team.toLowerCase() === wantedClub || clubSlug(row.team) === clubSlug(wantedClub)));
    if (wantedClub && !inTables) await attachCareers(loadCareers());
    applyTeamParameter({ draw: false });

    render();

    const wantedSeason = Number(params.get('season'));
    if (wantedSeason && wantedSeason !== state.season) await loadSeason(wantedSeason);

    const wantedAsof = params.get('asof');
    if (wantedAsof) await rewindTo(wantedAsof);
    if (params.has('scenario')) withCode('scenario', () => applyScenarioParameter());
    // The browser resolved any #fragment while the content was still hidden,
    // so re-run it now that the sections exist.
    if (OWN_PAGE) {
      wireOwnPage();
      window.addEventListener('pagehide', () => {
        if (state.activeView === 'page') window.history.replaceState({ ...window.history.state, place: ownPagePlace() }, '');
      });
    }
    if (place) {
      restoreOwnPagePlace(place);
    } else if (window.location.hash) {
      document.querySelector(window.location.hash)?.scrollIntoView();
    }
  } catch (error) {
    console.error('[Boot] ERROR:', error);
    track('load_error', { file: 'report', message: error.message });
    showStatusError(t('status.couldNotLoadSeason'), () => location.reload());
  }
  booted = true;
  pageView();
  warmViews();
}

/* The views that read careers.json, drawn again when it lands: the rating
   each result moved (the table's trend arrows, the results' deltas), club
   histories and head-to-heads. */
const CAREER_VIEWS = new Set(['overview', 'table', 'matches', 'team', 'compare']);

/* careers.json, or its slice with only the current season's ratings (slices.py: a tenth of the file, and all
   that a page about this season reads: the table's arrows, a result's rating change). Each asked for once. */
const careersLoads = {};
function loadCareers(file = 'careers') {
  if (!careersLoads[file]) {
    careersLoads[file] = fetch(`/data/${file}.json`).then((r) => {
      if (!r.ok) throw new Error(`/data/${file}.json ${r.status}`);
      return r.json();
    });
    careersLoads[file].catch(() => {}); // reported by attachCareers, not as an unhandled rejection
  }
  return careersLoads[file];
}

/* The views with a club's whole history on them, and any season but the current one. */
function careersNeeded() {
  const league = state.reports[state.league].league;
  return ['team', 'compare'].includes(state.activeView) || (state.activeView === 'explore' && state.exploreItem === 'points')
    || league.season !== league.current_season ? 'careers' : 'careers-recent';
}

/* After the first draw of a view: the club histories, and the views that read them once more. */
let careersFollowing = null;
function followWithCareers() {
  const file = careersNeeded();
  if ((state.careers && (file === 'careers-recent' || !state.careers.recent)) || careersFollowing === file || state.activeView === 'page') return;
  careersFollowing = file;
  attachCareers(loadCareers(file)).then((loaded) => {
    if (careersFollowing === file) careersFollowing = null;
    if (loaded && (CAREER_VIEWS.has(state.activeView) || (state.activeView === 'explore' && state.exploreItem === 'points'))) render();
  });
}

/* Puts careers.json on the state once it lands; true when it did. A failure
   leaves those views without club history, and says so. */
async function attachCareers(load) {
  try {
    const careers = await load;
    if (state.careers && careers.recent) return false;      // the whole file came first
    if (state.careers !== careers) state.careers = applyShortNamesToCareers(careers);
    return true;
  } catch (error) {
    console.warn('[Boot] careers.json unavailable', error);
    track('load_error', { file: 'careers', message: error.message });
    showStatusError(t('status.couldNotLoadHistory'), () => location.reload());
    return false;
  }
}

/* A failed load in the reader's words, with a way to try again. The
   technical reason goes to the console and the load_error event instead. */
function showStatusError(message, retry) {
  const status = $('#status');
  status.hidden = false;
  status.dataset.error = '';
  status.replaceChildren(message);
  const button = el('button', 'status__retry', t('status.retry'));
  button.type = 'button';
  button.addEventListener('click', retry);
  status.append(' ', button);
}

window.addEventListener('orientationchange', handleOrientationChange);
let shapeResizeTimer;
window.addEventListener('resize', () => {
  // Only reinitialize gestures if crossing the mobile breakpoint
  const wasMobile = document.body.dataset.wasMobile === 'true';
  const isMobile = window.innerWidth <= 760;
  if (wasMobile !== isMobile) {
    document.body.dataset.wasMobile = String(isMobile);
    // Re-init would require removing old listeners; for simplicity, just refresh on next interaction
  }
  // The season-shape chart is sized to its container's width; redraw it when
  // a resize crosses the narrow/desktop split, and not on every pixel.
  clearTimeout(shapeResizeTimer);
  shapeResizeTimer = setTimeout(() => {
    if (state.activeView === 'ladder' && !anim.playing && state.reports) {
      const track = $('#ladder-lanes');
      const w = track?.clientWidth || 0;
      if (w && Math.abs(w - ladderLastWidth) > 8) renderLadder(state.reports);
    }
    if (lastTeamChart?.chart.isConnected) {
      const width = lastTeamChart.chart.getBoundingClientRect().width;
      if (width && (width < SHAPE_NARROW) !== lastTeamChart.narrow) drawTeamChart(lastTeamChart.career);
    }
    if (lastCompareChart?.svg.isConnected) {
      const { svg, careerA, careerB, labelA, labelB, range, narrow } = lastCompareChart;
      const width = svg.getBoundingClientRect().width;
      if (width && (width < SHAPE_NARROW) !== narrow) drawCompareHistory(svg, careerA, careerB, labelA, labelB, range);
    }
    if (!lastShape || !lastShape.chart.isConnected) return;
    const box = lastShape.chart.getBoundingClientRect().width;
    if (!box) return;
    if ((box < SHAPE_NARROW) !== lastShape.narrow || (box < SHAPE_COMPACT) !== lastShape.compact) {
      drawTeamShape(lastShape.report, lastShape.team, lastShape.chart, box);
    }
  }, 150);
});

// Initialize viewport height variable for CSS
handleOrientationChange();

boot();
