/* Pure formatting, escaping, band-label, slug and history-key helpers (loaded before /app.js). */

/* The em-dash threshold follows the precision: anything that would print as a
   bare 0% is shown as nothing instead, and the same at the top end. */
const smallestShown = (digits) => 0.5 / 10 ** digits / 100;

/* A decimal point in both languages (AGENTS.md); the rest follows the
   reader's convention. Norwegian puts a space between thousands (not at four
   digits, so ratings stay "1794") and before the percent sign: "70.3 %",
   "50 000". */
function localeNumber() { return (typeof getLang === 'function' ? getLang() : currentLang) === 'no' ? 'nb-NO' : 'en-GB'; }

const numberFormats = new Map();
const num = (value, digits = 0) => {
  const key = `${localeNumber()}|${digits}`;
  if (!numberFormats.has(key)) {
    numberFormats.set(key, new Intl.NumberFormat(localeNumber(), {
      minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: 'min2',
    }));
  }
  return numberFormats.get(key).formatToParts(value)
    .map((part) => (part.type === 'decimal' ? '.' : part.value)).join('');
};

/* Signed on the shown value, so ±0.04 at one digit reads "0.0", not "+0.0". */
const signed = (value, digits = 0) => {
  const shown = Math.round(value * 10 ** digits) / 10 ** digits || 0;
  return (shown > 0 ? '+' : '') + num(shown, digits);
};

/* A goal difference's tone: blue above zero, red below, as the rest of the
   site reads a gain and a loss. */
const gdTone = (value) => {
  const shown = Math.round(value);
  return shown > 0 ? ' gd--up' : shown < 0 ? ' gd--down' : '';
};

const percentSign = () => ((typeof getLang === 'function' ? getLang() : currentLang) === 'no' ? String.fromCharCode(160) + '%' : '%'); // no-break space

const pct = (value, digits = 1) => {
  const smallest = smallestShown(digits);
  if (value >= 1 - smallest) return `100${percentSign()}`;
  if (value < smallest) return '—';
  return `${num(value * 100, digits)}${percentSign()}`;
};

const pctShort = (value) =>
  value < 0.005 ? '' : `${Math.round(value * 100)}`;

/* Club names go into the readout as markup; escape them so a name with an
   ampersand or an angle bracket can never break it. */
function esc(text) {
  return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/* Club kits for the ambient washes on the club header and the match cards
   (FotMob / Apple Sports style): [home, away] per club, each a colour family
   from KIT_COLOURS or a [family, hex] pair when the club's own shade matters.
   The family decides clashes; the hex is what gets painted. White kits paint a
   pale grey so the wash still reads on a light panel. */
const KIT_COLOURS = {
  blue: '#1d4ed8',
  navy: '#1e3a8a',
  sky: '#38bdf8',
  white: '#e5e7eb',
  black: '#1f2937',
  red: '#dc2626',
  yellow: '#facc15',
  green: '#16a34a',
  orange: '#f97316',
  brown: '#92400e',
};

const CLUB_KITS = {
  'bodo-glimt': ['yellow', 'white'], // Bodø/Glimt
  'viking': [['navy', '#1e4b8f'], 'white'], // Viking
  'rosenborg': ['white', 'black'], // Rosenborg
  'brann': ['red', 'white'], // Brann
  'molde': ['blue', 'white'], // Molde
  'lillestrom': ['yellow', 'black'], // Lillestrøm
  'tromso': ['red', 'white'], // Tromsø
  'valerenga': ['navy', 'white'], // Vålerenga
  'fredrikstad': ['white', 'red'], // Fredrikstad
  'hamkam': ['green', 'white'], // HamKam
  'sarpsborg-08': ['blue', 'white'], // Sarpsborg 08
  'sandefjord': ['blue', 'white'], // Sandefjord
  'kfum': ['red', 'white'], // KFUM
  'kristiansund': ['navy', 'white'], // Kristiansund
  'aalesund': ['orange', 'white'], // Aalesund
  'start': ['yellow', 'black'], // Start
  'odd': ['white', 'black'], // Odd
  'stromsgodset': ['navy', 'white'], // Strømsgodset
  'stabaek': ['blue', 'white'], // Stabæk
  'haugesund': ['white', 'navy'], // Haugesund
  'bryne': ['red', 'white'], // Bryne
  'kongsvinger': ['red', 'white'], // Kongsvinger
  'lyn': ['red', 'white'], // Lyn
  'sogndal': ['white', 'black'], // Sogndal
  'ranheim': ['blue', 'white'], // Ranheim
  'moss': ['yellow', 'white'], // Moss
  'egersund': ['yellow', 'blue'], // Egersund
  'raufoss': ['yellow', 'blue'], // Raufoss
  'mjondalen': ['brown', 'white'], // Mjøndalen
  'asane': ['orange', 'white'], // Åsane
  'hodd': ['blue', 'white'], // Hødd
  'skeid': ['red', 'white'], // Skeid
  'sandnes-ulf': ['sky', 'white'], // Sandnes Ulf
  'levanger': ['white', 'blue'], // Levanger
  'strommen': ['white', 'black'], // Strømmen
  'ull-kisa': ['yellow', 'blue'], // Ull/Kisa
  'jerv': ['yellow', 'white'], // Jerv
};

/* Blue and navy are one family for a clash: a dark-blue side never meets a
   royal-blue one in its home shirt. */
const KIT_CLASH_FAMILY = { navy: 'blue' };

function kitOf(teamId, which) {
  const kits = CLUB_KITS[String(teamId)];
  if (!kits) return null;
  const kit = kits[which === 'away' ? 1 : 0];
  const [family, hex] = Array.isArray(kit) ? kit : [kit, KIT_COLOURS[kit]];
  return { family: KIT_CLASH_FAMILY[family] || family, hex };
}

/* A club's own colour, its home shirt: the club header and anything that
   stands for the club rather than one match. */
function clubAccent(teamId) {
  return kitOf(teamId, 'home')?.hex || null;
}

/* The shirts a match is played in: the home side wears its home kit; the away
   side wears its home kit too unless that clashes with the home side's, then
   its away kit. So Viking are blue at home, blue away at a white side and white
   away at a blue one. */
function matchKits(homeId, awayId) {
  const home = kitOf(homeId, 'home');
  let away = kitOf(awayId, 'home');
  if (home && away && home.family === away.family) away = kitOf(awayId, 'away');
  return { home: home?.hex || null, away: away?.hex || null };
}

/* ---------- bands ------------------------------------------------- */

/* The most specific band wins, so "Champions" beats the broader
   "Champions League qualification" block it sits inside. */
function bandFor(bands, position) {
  const matches = bands.filter((band) => position >= band.first && position <= band.last);
  if (!matches.length) return null;
  return matches.reduce((best, band) =>
    band.last - band.first < best.last - best.first ? band : best
  );
}

/* A band's full name in the reader's language; the report carries English. */
function bandName(band) {
  const key = `band.${band.label}`;
  return t(key) === key ? band.label : t(key);
}

/* Short edge label for season-shape chart lines and stake badges.
   European bands map to CL/EL/ECL keys; champion maps to Title; others fall back. */
function bandEdgeName(band) {
  const label = band.label;
  let key;
  if (label === 'Champions') key = 'table.zone.good.champion'; // "Title"
  else if (label === 'Champions League qualification') key = 'band.edge.CL';
  else if (label === 'Europa League qualification') key = 'band.edge.EL';
  else if (label === 'Conference League qualification') key = 'band.edge.ECL';
  else if (label === 'Relegation play-off') key = 'table.zone.bad.playoff'; // "Nedrykkskvalik"
  else return bandName(band);
  return t(key) === key ? bandName(band) : t(key);
}

/* Short category label for the table's zone badges. tone alone cannot tell a
   good play-off from a bad one (OBOS promotion vs Elite relegation), so the
   top/bottom half decides like outcomeClass does, and whether the top band is
   the title race or promotion. */
function shortBandLabel(band, report) {
  const count = report.table.length;
  const good = band.first < (count + 1) / 2;
  let key = `table.zone.${good ? 'good' : 'bad'}.${band.tone}`;
  if (band.tone === 'top' && report.league.slug === 'obosligaen') key = 'table.zone.good.promotion';
  if (band.label === 'Europa League qualification') key = 'table.zone.good.EL';
  if (band.label === 'Conference League qualification') key = 'table.zone.good.ECL';
  return t(key) === key ? bandName(band) : t(key);
}

function clubSlug(name) {
  return name.toLowerCase().replace(/æ/g, 'ae').replace(/ø/g, 'o').replace(/å/g, 'a')
    .normalize('NFD').replace(/\p{M}/gu, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
}

/* A date in the reader's language, as Intl.DateTimeFormat writes it (frontend.test.js holds the two together):
   the browser's formatter takes longer to make than the rest of a view's first draw takes to run. */
const DATE_NAMES = {
  no: {
    long: ['januar', 'februar', 'mars', 'april', 'mai', 'juni', 'juli', 'august', 'september', 'oktober', 'november', 'desember'],
    short: ['jan.', 'feb.', 'mars', 'apr.', 'mai', 'juni', 'juli', 'aug.', 'sep.', 'okt.', 'nov.', 'des.'],
    days: ['søndag', 'mandag', 'tirsdag', 'onsdag', 'torsdag', 'fredag', 'lørdag'],
  },
  en: {
    long: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'],
    short: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sept', 'Oct', 'Nov', 'Dec'],
    days: ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'],
  },
};
function dateText(date, { weekday, day, month, year, timeZone }) {
  const english = getLang() === 'en';
  const names = DATE_NAMES[english ? 'en' : 'no'];
  const at = (part) => date[`get${timeZone === 'UTC' ? 'UTC' : ''}${part}`]();
  const name = weekday && names.days[at('Day')];
  const parts = [
    name && (weekday === 'short' ? `${name.slice(0, 3)}${english ? '' : '.'}` : name) + (english && year ? ',' : ''),
    day && `${at('Date')}${english ? '' : '.'}`,
    // Alone, a short Norwegian month is three letters without a dot.
    day || year || english || month === 'long' ? names[month][at('Month')] : names[month][at('Month')].slice(0, 3),
    year && at('FullYear'),
  ];
  return parts.filter(Boolean).join(' ');
}

/* This page's address with another query (none leaves no bare "?"). */
function addressWith(params) {
  const query = params.toString();
  return `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`;
}

/* Back. Every page the reader opens (a view, an Explore tool, a club) is a history entry of its own, pushed
   by render's address write when the page's key changes, so the phone's Back and swipe-back, the installed
   app's too, walk the same path as the arrows in the pages. Changes inside a page (the division, season,
   rewind, sort, locks, compared pair) only replace the entry. The key reads the address render has just
   written: view, tool and club. */
let lastPageKey = null;
function pageKeyOf(params) {
  // The club by slug: the path names it so (/klubb/viking/), the query by name (team=Viking).
  return [params.get('view') || '', params.get('viz') || '', clubSlug(params.get('team') || ''), params.get('match') || '',
    clubSlug(params.get('ref') || '')].join('|');
}
// How many entries of the app lie behind this one (0 on a page opened by a link); kept in the entry's state.
function historyDepth() {
  return (window.history.state && window.history.state.n) || 0;
}
/* Whether another of the site's own pages led here by a page load (a match opened from a fixture list). A new
   tab has nothing behind it, whatever its referrer says. */
function openedFromSite() {
  const { history, location } = window;
  return history.length > 1 && Boolean(location) && document.referrer.startsWith(`${location.origin}/`);
}
/* The pages' own back arrows: the browser's Back where the site has somewhere behind, else `fallback`. */
function goBackOr(fallback) {
  if (historyDepth() > 0 || openedFromSite()) window.history.back();
  else fallback();
}

/* A round tick step (1, 2 or 5 times a power of ten) at least `raw`. */
function refNiceStep(raw) {
  const power = 10 ** Math.floor(Math.log10(Math.max(raw, 1e-9)));
  return [1, 2, 5, 10].map((m) => m * power).find((v) => v >= raw - 1e-9);
}

function venueIcon(isHome, { badge = true, className = '' } = {}) {
  const label = t(isHome ? 'team.home' : 'team.away');
  const cls = [
    'venue-icon',
    badge ? 'venue-icon--badge' : 'venue-icon--inline',
    isHome ? 'venue-icon--home' : 'venue-icon--away',
    className,
  ].filter(Boolean).join(' ');
  const wrap = el('span', cls);
  wrap.title = label;
  wrap.setAttribute('aria-label', label);
  const svg = svgEl('svg', { viewBox: '0 0 16 16', 'aria-hidden': 'true' });
  const d = isHome
    ? 'M8 2.2 2 7.2v1.1h1.3V13.5h3.3V10h2.8v3.5h3.3V8.3H14V7.2L8 2.2Z'
    : 'M14.2 1.8a1.1 1.1 0 0 0-1.55 0L9.1 5.35 3.2 3.3 2 4.5l4.8 3.1-2.5 2.5-1.9-.3-.9.9 2.4 1.4 1.4 2.4.9-.9-.3-1.9 2.5-2.5 3.1 4.8 1.2-1.2-2.05-5.9 3.55-3.55a1.1 1.1 0 0 0 0-1.55Z';
  svg.appendChild(svgEl('path', { d, fill: 'currentColor' }));
  wrap.appendChild(svg);
  return wrap;
}

/* A chance as a figure: whole percent, a decimal under 0.5 %, and a plain
   0 % rather than the grid's dash, which reads as missing in a sentence. */
function shareText(p) {
  if (p >= 0.005) return pct(p, 0);
  if (p >= 0.0005) return pct(p, 1);
  return p > 0 ? `<${pct(0.001, 1)}` : `0${percentSign()}`;
}

/* Eight high-contrast, colour-vision-separated hues from CSS tokens (light & dark);
   eliminated clubs beyond the featured set use a quiet muted grey. */
const raceColour = (index) => (index < 8 ? `var(--race-${index + 1})` : 'var(--ink-faint)');

/* Touch-first SVG chart scrub helper: tap locks a point, horizontal drag scrubs
   with axis lock while vertical drag still scrolls the page, and pointercancel
   always cleans up so vertical scrolling never leaves crosshairs/tooltips stuck. */
function attachChartScrub(overlay, { onMove, onEnd }) {
  if (!overlay) return;
  overlay.style.touchAction = 'pan-y';
  let startX = 0;
  let startY = 0;
  let moved = false;
  let scrubbing = false;
  let touchPinned = false;
  overlay.addEventListener('pointerdown', (event) => {
    if (event.pointerType === 'touch') {
      startX = event.clientX;
      startY = event.clientY;
      moved = false;
      scrubbing = false;
    }
  });
  overlay.addEventListener('pointermove', (event) => {
    if (event.pointerType === 'touch') {
      const dx = Math.abs(event.clientX - startX);
      const dy = Math.abs(event.clientY - startY);
      if (dx > 8 || dy > 8) moved = true;
      if (!scrubbing && dx > 8 && dx > dy) {
        scrubbing = true;
        touchPinned = true;
        try { overlay.setPointerCapture(event.pointerId); } catch { /* ignore */ }
      }
      if (scrubbing) {
        event.preventDefault();
        onMove(event);
      }
      return;
    }
    onMove(event);
  });
  overlay.addEventListener('pointerup', (event) => {
    if (event.pointerType === 'touch') {
      if (!moved && !scrubbing) {
        touchPinned = true;
        onMove(event);
      }
      scrubbing = false;
    }
  });
  overlay.addEventListener('pointercancel', (event) => {
    if (event.pointerType === 'touch') {
      scrubbing = false;
      if (!touchPinned) onEnd();
    }
  });
  overlay.addEventListener('pointerleave', (event) => {
    if (event.pointerType !== 'touch') onEnd();
  });
  document.addEventListener('pointerdown', (event) => {
    if (event.pointerType === 'touch' && touchPinned && !overlay.contains(event.target)) {
      touchPinned = false;
      onEnd();
    }
  }, { passive: true });
}

/* Unified crisp geometric inline SVG icons (replacing font-dependent text arrows). */
const UI_ICON_PATHS = {
  'arrow-right': '<path d="M3 8h10M9 4l4 4-4 4"/>',
  'arrow-left': '<path d="M13 8H3M7 4L3 8l4 4"/>',
  'arrow-up': '<path d="M8 13V3M4 7l4-4 4 4"/>',
  'arrow-down': '<path d="M8 3v10M4 9l4 4 4-4"/>',
  'chevron-right': '<path d="M6 3.5L10.5 8 6 12.5"/>',
  'chevron-down': '<path d="M3.5 6L8 10.5 12.5 6"/>',
  'chevron-left': '<path d="M10 3.5L5.5 8 10 12.5"/>',
  close: '<path d="M4 4l8 8M12 4l-8 8"/>',
  reset: '<path d="M3.2 8a4.8 4.8 0 1 0 1.4-3.4M3.2 2.6v2.9h2.9"/>',
  swap: '<path d="M2 5h10M9 2l3 3-3 3M14 11H4M7 8l-3 3 3 3"/>',
  play: '<path d="M5 3.5l7.5 4.5L5 12.5z" fill="currentColor" stroke="none"/>',
  stop: '<rect x="4" y="4" width="8" height="8" rx="1.5" fill="currentColor" stroke="none"/>',
  star: '<path d="M8 2.2l1.8 3.6 4 .6-2.9 2.8.7 4L8 11.3 4.4 13.2l.7-4-2.9-2.8 4-.6z"/>',
  'star-filled': '<path d="M8 2.2l1.8 3.6 4 .6-2.9 2.8.7 4L8 11.3 4.4 13.2l.7-4-2.9-2.8 4-.6z" fill="currentColor"/>',
};
function uiIcon(name, size = 14) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 16 16');
  svg.setAttribute('width', String(size));
  svg.setAttribute('height', String(size));
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('focusable', 'false');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '1.8');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  svg.setAttribute('class', `ui-ico ui-ico--${name}`);
  svg.innerHTML = UI_ICON_PATHS[name] || '';
  return svg;
}
function setArrowLabel(node, text, size = 14) {
  const str = String(text || '');
  const lead = { '← ': 'arrow-left', '↑ ': 'arrow-up', '↓ ': 'arrow-down' };
  const trail = { ' →': 'arrow-right', ' ↓': 'arrow-down', ' ↑': 'arrow-up' };
  for (const [prefix, icon] of Object.entries(lead)) {
    if (str.startsWith(prefix)) {
      node.classList.add('has-ui-arrow');
      node.replaceChildren(uiIcon(icon, size), document.createTextNode(str.slice(prefix.length)));
      return node;
    }
  }
  for (const [suffix, icon] of Object.entries(trail)) {
    if (str.endsWith(suffix)) {
      node.classList.add('has-ui-arrow');
      node.replaceChildren(document.createTextNode(str.slice(0, -suffix.length)), uiIcon(icon, size));
      return node;
    }
  }
  node.textContent = str;
  return node;
}

/* Pinned inline readout card for touch chart inspection (replaces hover-only
   floating tooltips and prevents first-tap accidental navigation). */
function chartReadoutBar(hintText) {
  const bar = el('div', 'chart-readout');
  bar.setAttribute('aria-live', 'polite');
  const body = el('div', 'chart-readout__body', hintText || '');
  const action = el('button', 'chart-readout__action');
  action.type = 'button';
  action.hidden = true;
  bar.append(body, action);
  return {
    el: bar,
    set(html, { actionLabel = null, onAction = null } = {}) {
      body.innerHTML = html;
      if (actionLabel && onAction) {
        setArrowLabel(action, actionLabel, 13);
        action.onclick = onAction;
        action.hidden = false;
      } else {
        action.hidden = true;
        action.onclick = null;
      }
      bar.classList.add('is-active');
    },
    clear() {
      body.textContent = hintText || '';
      action.hidden = true;
      action.onclick = null;
      bar.classList.remove('is-active');
    },
  };
}

const CLUB_CODES = {
  'Aalesund': 'AAFK', 'Arendal': 'ARE', 'Bodø/Glimt': 'B/G', 'Brann': 'BRA', 'Bryne': 'BRY',
  'Egersund': 'EIK', 'Fredrikstad': 'FFK', 'Grorud': 'GRO', 'HamKam': 'HAM', 'Haugesund': 'FKH',
  'Hødd': 'HØD', 'Jerv': 'JERV', 'KFUM': 'KFUM', 'Kongsvinger': 'KIL', 'Kristiansund': 'KBK',
  'Levanger': 'LFK', 'Lillestrøm': 'LSK', 'Lyn': 'LYN', 'Mjøndalen': 'MIF', 'Molde': 'MOL',
  'Moss': 'MOS', 'Odd': 'ODD', 'Ranheim': 'RAN', 'Raufoss': 'RAU', 'Rosenborg': 'RBK',
  'Sandefjord': 'SAN', 'Sandnes Ulf': 'ULF', 'Sarpsborg 08': 'S08', 'Skeid': 'SKE',
  'Sogndal': 'SOG', 'Stabæk': 'STB', 'Start': 'STA', 'Strømmen': 'STR', 'Strømsgodset': 'SIF',
  'Tromsdalen': 'TUIL', 'Tromsø': 'TIL', 'Ull/Kisa': 'U/K', 'Viking': 'VIK', 'Vålerenga': 'VIF',
  'Øygarden': 'ØYG', 'Åsane': 'ÅSA',
};
function clubCode(name) {
  return CLUB_CODES[name] || (String(name).match(/\p{L}/gu) || []).slice(0, 3).join('').toUpperCase();
}

const FAV_CLUB_KEY = 'elitetracker-favorite-club';

/* The rest of a long page, closed under one line: `label` says whose, `what` what is in it. Its cards are
   built the first time it opens (a chart sizes itself to a box that is on show), and a fold opened on one
   page of a kind (`key`) is open on the next. */
const openedFolds = new Set();
function moreFold(key, label, what, build) {
  const fold = el('details', 'more-fold');
  const summary = el('summary');
  const words = el('span', 'more-fold__words');
  words.append(el('span', 'more-fold__label', label), el('span', 'more-fold__what', what));
  summary.appendChild(words);
  const body = el('div', 'more-fold__body');
  fold.append(summary, body);
  let built = false;
  fold.addEventListener('toggle', () => {
    if (fold.open) openedFolds.add(key); else openedFolds.delete(key);
    if (!fold.open || built) return;
    built = true;
    build(body);
  });
  fold.open = openedFolds.has(key);
  return fold;
}

const STAR_ICON = '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M8 1.5l2 4.1 4.5.65-3.25 3.17.77 4.48L8 11.78 3.98 13.9l.77-4.48L1.5 6.25 6 5.6 8 1.5z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>';

function getFavoriteClub() {
  if (typeof state !== 'undefined' && state.favoriteClub !== undefined) return state.favoriteClub;
  try {
    const raw = typeof localStorage !== 'undefined' ? localStorage.getItem(FAV_CLUB_KEY) : null;
    return raw ? String(raw) : null;
  } catch { return null; }
}

function setFavoriteClub(teamId) {
  const next = teamId ? String(teamId) : null;
  try {
    if (typeof localStorage !== 'undefined') {
      if (next) localStorage.setItem(FAV_CLUB_KEY, next);
      else localStorage.removeItem(FAV_CLUB_KEY);
    }
  } catch { /* storage blocked */ }
  if (typeof state !== 'undefined') {
    state.favoriteClub = next;
    if (!next) state.matchesFavOnly = false;
  }
  if (typeof syncFavoriteClubUi === 'function') syncFavoriteClubUi();
  if (typeof render === 'function' && typeof state !== 'undefined' && state.reports?.[state.league]) render();
  return next;
}

function isFavoriteClub(teamId) {
  if (!teamId) return false;
  const fav = getFavoriteClub();
  return Boolean(fav && String(fav) === String(teamId));
}

/* Rivalry ratings 0-1 (experiments/improvements/rivalries.py: 1 the biggest derby, 0.8-0.9 a named
   derby, 0.5-0.7 regional, 0.3-0.5 nearby or historic rivals), keyed by the two club ids (public_ids.TEAM_SLUGS) in order. */
const RIVALRY = new Map([
  ['lillestrom|valerenga', 1],
  ['mjondalen|stromsgodset', 0.9],
  ['bodo-glimt|tromso', 0.85],
  ['fredrikstad|sarpsborg-08', 0.85],
  ['jerv|start', 0.8],
  ['sandnes-ulf|viking', 0.8],
  ['aalesund|molde', 0.75],
  ['haugesund|viking', 0.7],
  ['bryne|viking', 0.7],
  ['kfum|valerenga', 0.6],
  ['kristiansund|molde', 0.6],
  ['aalesund|kristiansund', 0.5],
  ['stabaek|valerenga', 0.5],
  ['brann|viking', 0.9],
  ['molde|rosenborg', 0.85],
  ['bodo-glimt|viking', 0.5],
  ['brann|rosenborg', 0.5],
  ['rosenborg|valerenga', 0.4],
  ['bodo-glimt|molde', 0.4],
  ['brann|haugesund', 0.4],
]);
/* The pairs above that are derbies (geography); the rest are rivalries (a lasting sporting reason). */
const DERBIES = new Set([
  'lillestrom|valerenga',
  'mjondalen|stromsgodset',
  'bodo-glimt|tromso',
  'fredrikstad|sarpsborg-08',
  'jerv|start',
  'sandnes-ulf|viking',
  'aalesund|molde',
  'haugesund|viking',
  'bryne|viking',
  'kfum|valerenga',
  'kristiansund|molde',
  'aalesund|kristiansund',
  'stabaek|valerenga',
]);

function rivalry(a, b) {
  const [x, y] = [String(a), String(b)].sort();
  return RIVALRY.get(`${x}|${y}`) || 0;
}

/* A season none of whose matches is played: its table is in alphabetical
   order, so `row.position` is no place and must not be shown as one. */
function isPreseason(report) {
  return Boolean(report?.table?.length) && report.table.every((row) => row.played === 0);
}

/* Stores a value in a Map used as a cache and drops the oldest entries past
   `limit`, so a long visit does not keep every report it has read. */
function cacheSet(map, key, value, limit) {
  map.set(key, value);
  while (map.size > limit) map.delete(map.keys().next().value);
  return value;
}

/* True for a derby, false for a rivalry or no pairing. */
function isDerby(a, b) {
  const [x, y] = [String(a), String(b)].sort();
  return DERBIES.has(`${x}|${y}`);
}

/* Picking something must not move the reader. Three helpers for the code that redraws a part of the page:

   holdRows(root): a row that scrolls sideways (a filter bar, a table) starts at its left end when it is built anew.
   Call it before the redraw, and what it returns after it, to put each row back where it was. A row is known by its
   first class and its place among the rows of that class.
   holdPlace(root): the same, and the page's own scroll. The root keeps its height while it is rebuilt, or the browser
   pulls the page up as soon as it is, for a moment, shorter than the scroll.
   holdSpot(node, paint, find): runs `paint`, then scrolls the page by what the pressed control moved, so it stays
   under the finger when something above it grew or shrank. `find` gives its successor when it is built anew. */
function holdRows(root) {
  const held = [];
  for (const node of root.querySelectorAll('[class]')) {
    if (!(node.scrollLeft > 0)) continue;
    const name = node.classList[0];
    held.push([name, [...root.getElementsByClassName(name)].indexOf(node), node.scrollLeft]);
  }
  return () => {
    for (const [name, at, left] of held) root.getElementsByClassName(name)[at]?.scrollTo({ left, behavior: 'instant' });
  };
}
function holdPlace(root) {
  const y = window.scrollY;
  const height = root.style.minHeight;
  const putRowsBack = holdRows(root);
  root.style.minHeight = `${root.offsetHeight}px`;
  return () => {
    root.style.minHeight = height;
    putRowsBack();
    if (Math.abs(window.scrollY - y) > 1) window.scrollTo({ top: y, behavior: 'instant' });
  };
}
function holdSpot(node, paint, find = () => node) {
  const top = node.getBoundingClientRect().top;
  paint();
  const now = find();
  const moved = now?.isConnected ? now.getBoundingClientRect().top - top : 0;
  if (Math.abs(moved) > 1) window.scrollBy({ top: moved, behavior: 'instant' });
}

if (typeof module !== 'undefined') {
  module.exports = {
    holdRows, holdPlace, holdSpot,
    smallestShown, localeNumber, num, signed, gdTone, percentSign, pct, pctShort,
    esc, bandFor, bandName, bandEdgeName, shortBandLabel,
    dateText, clubSlug, pageKeyOf, historyDepth, goBackOr,
    refNiceStep, venueIcon, shareText, raceColour,
    clubAccent, matchKits,
    RIVALRY, rivalry, isDerby, isPreseason, cacheSet,
    FAV_CLUB_KEY, getFavoriteClub, setFavoriteClub, isFavoriteClub,
  };
}
