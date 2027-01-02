/* ---------- explore: every club and league in Europe by one rating ---------- */

/* `europe-ratings.json` (europe_view.ratings_payload) in two lists. The clubs, each on the scale among the clubs of its own league;
   and the leagues, by the average of all their clubs, of their five best or by the best one alone, each opening on its clubs. What is
   picked is `state.ratings` (ratingsFromParams and ratingsAddress, shared.js); the words searched for are not in the address. */
const RATED_FIRST = 50;           // clubs in the list before the rest are asked for
const RATED_TOP = 5;              // the clubs in a league's second average
const RATED_TICK = 200;
const RATED_LETTERS = { ł: 'l', đ: 'd', ð: 'd', ß: 'ss', ı: 'i', þ: 'th', œ: 'oe' };      // no accent to take off: clubSlug would drop them

const ratedWords = (text) => clubSlug(String(text).toLowerCase().replace(/[łđðßıþœ]/g, (letter) => RATED_LETTERS[letter])).split('-').filter(Boolean);

/* The file as the page reads it: clubs with their place, leagues with their clubs (the best first) and the three figures they sort by.
   A league's key is its country, with a 2 after it for the second division. */
function ratedData(file) {
  const clubs = file.clubs.map(([name, land, rating, id, crest, two = ''], i) => ({ name, land, key: land + two, rating, id, crest, place: i + 1 }));
  const leagues = file.leagues.map(([land, name, mean, , , two = '']) => {
    const key = land + two;
    const own = clubs.filter((club) => club.key === key);
    const top = own.slice(0, RATED_TOP);
    return { land, key, name, clubs: own, mean, top: Math.round(top.reduce((sum, club) => sum + club.rating, 0) / top.length), best: own[0].rating };
  });
  return {
    asof: file.asof, clubs, leagues, league: new Map(leagues.map((league) => [league.key, league])),
    low: Math.floor(clubs[clubs.length - 1].rating / 100) * 100, high: Math.ceil(clubs[0].rating / 100) * 100,
  };
}

const ratedLeagues = (data, sort) => [...data.leagues].sort((a, b) => b[sort] - a[sort] || b.mean - a.mean);

/* The clubs of a country (or all) in whose name, country or league every word asked for begins a word. */
function ratedClubs(data, land, query, country) {
  const asked = ratedWords(query);
  return data.clubs.filter((club) => {
    if (land && club.land !== land) return false;
    if (!asked.length) return true;
    const words = ratedWords(`${club.name} ${country(club.land)} ${data.league.get(club.key)?.name || ''}`);
    return asked.every((word) => words.some((other) => other.startsWith(word)));
  });
}

let ratedFile = null;
let ratedDrawn = null;            // what the page on screen was drawn from: a load in the background must not empty the search field
const ratedOpen = new Set();      // the leagues that stand open

async function renderRatings(body) {
  const key = () => [currentLang, state.ratings.view, state.ratings.sort, state.ratings.land].join('|');
  if (ratedDrawn?.page.parentElement === body && ratedDrawn.key === key()) return;
  ratedFile ||= fetch('/data/europe-ratings.json')
    .then((response) => (response.ok ? response.json() : Promise.reject(new Error(`server returned ${response.status}`)))).then(ratedData)
    .catch((error) => { ratedFile = null; throw error; });
  let data;
  try {
    data = await ratedFile;
  } catch (error) {
    console.warn('[Ratings] unavailable', error);
    if (state.exploreItem !== 'ratings') return;
    const again = el('button', 'pbtn', t('status.retry'));
    again.type = 'button';
    again.addEventListener('click', () => renderRatings(body));
    body.replaceChildren(el('p', 'explore-empty', t('ratings.unavailable')), again);
    return;
  }
  if (state.activeView !== 'explore' || state.exploreItem !== 'ratings') return;
  const page = el('div', 'rated');
  const draw = () => {
    page.replaceChildren(...(state.ratings.view === 'leagues' ? ratedLeagueView(data, set) : ratedClubView(data, set)));
    ratedDrawn = { page, key: key() };
  };
  /* A choice on the page: kept in the address, and the control pressed keeps the focus when the page is drawn anew. */
  const set = (patch, redraw = true) => {
    Object.assign(state.ratings, patch);
    track('select_ratings', { view: state.ratings.view, sort: state.ratings.sort });
    const params = new URLSearchParams(window.location.search);
    ratingsAddress(params);
    window.history.replaceState(entryState(), '', addressWith(params));
    const held = document.activeElement?.dataset.ratedKey;
    if (redraw) draw();
    else ratedDrawn.key = key();
    if (held && redraw) page.querySelector(`[data-rated-key="${held}"]`)?.focus({ preventScroll: true });
  };
  draw();
  body.replaceChildren(page);
}

/* ---------- the parts both lists have ---------- */

const ratedLand = (land) => t(`country.${land}`);

function ratedButton(className, text, key, press) {
  const button = el('button', className, text);
  button.type = 'button';
  if (key) button.dataset.ratedKey = key;
  button.addEventListener('click', press);
  return button;
}

function ratedSwitch(label, items, pressed, pick) {
  const group = el('div', 'table-controls');
  group.setAttribute('role', 'group');
  group.setAttribute('aria-label', label);
  for (const [value, text] of items) {
    const button = ratedButton('table-control-btn', text, `to-${value}`, () => { if (value !== pressed) pick(value); });
    button.setAttribute('aria-pressed', String(value === pressed));
    group.append(button);
  }
  return group;
}

function ratedBar(set, ...controls) {
  const bar = el('div', 'rated__bar');
  bar.append(ratedSwitch(t('ratings.view'), ['clubs', 'leagues'].map((view) => [view, t(`ratings.${view}`)]), state.ratings.view, (view) => set({ view })),
    ...controls, shareButton({ title: () => t('explore.ratings.title') }));
  return bar;
}

/* A line of text over or under a list, in pieces: each with the widths it is for (`is-wide`, `is-phone`, or '' for both). */
function ratedNote(className, ...pieces) {
  const note = el('p', `rated__note ${className}`.trim());
  for (const [width, text] of pieces) note.append(el('span', width, text), ' ');
  return note;
}
const ratedAsOf = (data) => t('ratings.asof', { date: dateText(new Date(`${data.asof}T12:00:00Z`), { day: 'numeric', month: 'short' }) });

/* Clubs as lines on the one scale: `pale` for those that do not count, `counted`, and a tall one at `mark`. */
function ratedLines(data, { pale = [], counted = [], mark }) {
  const at = (rating) => ((rating - data.low) / (data.high - data.low) * 1000).toFixed(1);
  const svg = svgEl('svg', { class: 'rated-lines', viewBox: '0 0 1000 40', preserveAspectRatio: 'none', 'aria-hidden': 'true' });
  const draw = (name, ratings, from, to) => {
    if (ratings.length) svg.append(svgEl('path', { class: `rated-lines__${name}`, d: ratings.map((rating) => `M${at(rating)} ${from}V${to}`).join('') }));
  };
  draw('grid', ratedTicks(data), 0, 40);
  draw('pale', pale.map((club) => club.rating), 13, 27);
  draw('counted', counted.map((club) => club.rating), 13, 27);
  draw('mark', [mark], 6, 34);
  return svg;
}

function ratedTicks(data) {
  const ticks = [];
  for (let tick = Math.ceil((data.low + 1) / RATED_TICK) * RATED_TICK; tick < data.high; tick += RATED_TICK) ticks.push(tick);
  return ticks;
}

function ratedAxis(data) {
  const axis = el('span', 'rated-axis');
  axis.setAttribute('aria-hidden', 'true');
  for (const tick of ratedTicks(data)) {
    const label = el('span', '', num(tick));
    label.style.left = `${(tick - data.low) / (data.high - data.low) * 100}%`;
    axis.append(label);
  }
  return axis;
}

/* A table whose rows are grids, so a phone can put the lines under the name; the roles say what the display takes away.
   A column: { head, name, cell, sort }. The second one names the row. */
function ratedTable(className, columns, rows, line = () => []) {
  const table = el('table', `rated-table ${className}`);
  const head = el('thead');
  const body = el('tbody');
  const row = (cells) => { const tr = el('tr'); tr.setAttribute('role', 'row'); tr.append(...cells); return tr; };
  table.setAttribute('role', 'table');
  for (const part of [head, body]) part.setAttribute('role', 'rowgroup');
  head.append(row(columns.map(({ head: text, name, sort }) => {
    const th = el('th', `rated-table__${name}`);
    th.scope = 'col';
    th.setAttribute('role', 'columnheader');
    th.append(text);
    if (sort) th.setAttribute('aria-sort', sort);
    return th;
  })));
  for (const item of rows) {
    const tr = row(columns.map(({ name, cell }, k) => {
      const node = el(k === 1 ? 'th' : 'td', `rated-table__${name}`);
      node.setAttribute('role', k === 1 ? 'rowheader' : 'cell');
      if (k === 1) node.scope = 'row';
      node.append(cell(item));
      return node;
    }));
    body.append(tr, ...line(tr, item));
  }
  table.append(head, body);
  return table;
}

/* A club by its crest and name; a Norwegian one leads to its page. */
function ratedClub(club) {
  const node = club.id ? ratedButton('rated-club is-ours', null, null, () => openTeamView(club.id, club.name)) : el('span', 'rated-club');
  node.append(ratedCrest(club), el('span', 'rated-club__name', club.name));
  return node;
}

function ratedCrest(club) {
  const crest = teamLogo(club.id || club.crest, club.name, true) || el('span', 'team-logo is-missing');
  crest.setAttribute('aria-hidden', 'true');
  crest.removeAttribute('title');
  return crest;
}

function ratedFlag(land, country) {
  const flag = el('img', 'rated-flag');
  Object.assign(flag, { src: `/logos/flags/${land}.webp`, alt: country, width: 20, height: 15, loading: 'lazy' });
  return flag;
}

/* ---------- the clubs ---------- */

function ratedClubView(data, set) {
  const { land } = state.ratings;
  const field = el('input', 'rated__search');
  Object.assign(field, { type: 'search', placeholder: t('ratings.search'), autocomplete: 'off', spellcheck: false });
  field.setAttribute('aria-label', t('ratings.search'));
  const select = el('select', 'mountain__select');
  select.setAttribute('aria-label', t('ratings.country'));
  const lands = [...new Set(data.clubs.map((club) => club.land))].map((key) => [key, ratedLand(key)]).sort((a, b) => a[1].localeCompare(b[1], currentLang));
  for (const [value, text] of [['', t('ratings.everyCountry')], ...lands]) select.append(new Option(text, value, false, value === land));
  select.addEventListener('change', () => set({ land: select.value }));
  const ours = ratedButton('rated__ours', t('ratings.norwegian'), 'ours', () => set({ land: land === 'NOR' ? '' : 'NOR' }));
  ours.setAttribute('aria-pressed', String(land === 'NOR'));
  const bar = ratedBar(set, field, select, ours);
  pickSelect(select);

  const list = el('div', 'rated__list');
  let all = false;
  const draw = () => {
    const found = ratedClubs(data, land, field.value, ratedLand);
    const rows = all || land || field.value.trim() ? found : found.slice(0, RATED_FIRST);
    if (!found.length) { list.replaceChildren(el('p', 'rated__empty', t('ratings.none'))); return; }
    list.replaceChildren(ratedTable(`rated-table--clubs${land ? ' is-one-land' : ''}`, [
      { head: '#', name: 'place', cell: (club) => num(club.place) },
      { head: t('ratings.club'), name: 'name', cell: ratedClub },
      { head: t('ratings.league'), name: 'league', cell: (club) => {
        const country = ratedLand(club.land);
        const league = el('button', 'rated-league');
        league.type = 'button';
        league.disabled = !!land;
        league.title = country;
        league.addEventListener('click', () => { set({ land: club.land }); window.scrollTo({ top: 0, behavior: 'instant' }); });
        league.append(ratedFlag(club.land, country), el('span', '', data.league.get(club.key)?.name || country));
        return league;
      } },
      { head: ratedAxis(data), name: 'lines', cell: (club) => ratedLines(data, { pale: data.league.get(club.key)?.clubs, mark: club.rating }) },
      { head: t('ratings.rating'), name: 'figure', cell: (club) => el('b', '', num(club.rating)) },
    ], rows, (tr, club) => { tr.classList.toggle('is-ours', !!club.id && !land); return []; }));
    if (rows.length < found.length) list.append(ratedButton('best-more rated__more', t('ratings.all', { n: num(found.length) }), null, () => { all = true; draw(); }));
  };
  field.addEventListener('input', draw);
  draw();
  // A phone has no lines beside the clubs, and no description over the page: the scale is said here.
  return [bar, ratedNote('', ['is-wide', t('ratings.how.clubs')], ['is-phone', t('ratings.scale')], ['', t('ratings.same')], ['', ratedAsOf(data)]), list];
}

/* ---------- the leagues ---------- */

function ratedLeagueView(data, set) {
  const { sort } = state.ratings;
  const sorts = el('div', 'rated__sort');
  sorts.append(el('span', '', t('ratings.sort')), ratedSwitch(t('ratings.sort'), RATINGS_SORTS.map((key) => [key, t(`ratings.sort.${key}`)]), sort, (key) => set({ sort: key })));
  const figure = (key, cell = (league) => num(league[key])) => {
    const head = ratedButton('rated-table__sort', t(`ratings.col.${key}`), `col-${key}`, () => { if (key !== sort) set({ sort: key }); });
    if (key === sort) head.tabIndex = -1;      // nothing to press, and a phone has it for a screen reader alone
    return { head, name: `figure${key === sort ? ' is-sorted' : ''}`, sort: key === sort ? 'descending' : 'none', cell };
  };
  const rows = ratedLeagues(data, sort);
  const counted = { mean: Infinity, top: RATED_TOP, best: 1 }[sort];
  const table = ratedTable(`rated-table--leagues is-by-${sort}`, [
    { head: '#', name: 'place', cell: (league) => num(rows.indexOf(league) + 1) },
    { head: t('ratings.league'), name: 'name', cell: (league) => {
      const open = ratedButton('rated-league', ratedLand(league.land), `open-${league.key}`, () => {});
      open.append(el('small', '', league.name));
      open.setAttribute('aria-expanded', String(ratedOpen.has(league.key)));
      return open;
    } },
    { head: ratedAxis(data), name: 'lines', cell: (league) => ratedLines(data, { pale: league.clubs.slice(counted), counted: league.clubs.slice(0, counted), mark: league[sort] }) },
    figure('mean'), figure('top'),
    figure('best', (league) => {
      const best = el('span', 'rated-best', num(league.best));
      best.title = league.clubs[0].name;
      best.prepend(ratedCrest(league.clubs[0]));
      return best;
    }),
  ], rows, (tr, league) => {
    tr.classList.add('is-link');
    tr.classList.toggle('is-ours', league.land === 'NOR');
    const inside = el('tr', 'rated-table__inside');
    inside.setAttribute('role', 'row');
    const fill = () => {
      const open = ratedOpen.has(league.key);
      inside.hidden = !open;
      tr.querySelector('.rated-league').setAttribute('aria-expanded', String(open));
      if (!open || inside.firstChild) return;
      const cell = el('td');
      cell.colSpan = 6;
      cell.setAttribute('role', 'cell');
      const list = el('ol', 'rated-inside');
      for (const club of league.clubs) {
        const item = el('li');
        item.append(el('span', 'rated-inside__place', num(club.place)), ratedClub(club), el('b', '', num(club.rating)));
        list.append(item);
      }
      cell.append(el('p', 'rated-inside__note', t('ratings.inside')), list);
      inside.append(cell);
    };
    fill();
    tr.addEventListener('click', () => {
      if (!ratedOpen.delete(league.key)) ratedOpen.add(league.key);
      fill();
    });
    return [inside];
  });
  return [ratedBar(set, sorts), ratedNote('', ['', t(`ratings.how.${sort}`)], ['is-wide', t('ratings.press')], ['is-wide', ratedAsOf(data)]), table,
    ratedNote('is-phone', ['', t('ratings.scale')], ['', ratedAsOf(data)])];
}

if (typeof module !== 'undefined') {
  module.exports = { ratedData, ratedLeagues, ratedClubs, ratedTicks };
}
