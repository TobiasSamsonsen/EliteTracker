/* ---------- Europe: the Champions League, the Europa League and the Conference League ----------------- */

/* One competition is one road: a league phase of 36 clubs, then play-off, last 16, quarter-finals, semi-finals and
   the final. The road at the top is both the answer (each Norwegian club's chance of getting that far, and what its next
   match does to it) and the way round the page: a column opens its stage below, for every club. `europe-<comp>.json`
   (europe_view.py) may come without strengths; then it has no odds, and everything drawn from them stays out. */
const EUROPE_COMPS = ['cl', 'el', 'ecl'];
const EUROPE_STAGES = ['league', 'playoff', 'r16', 'qf', 'sf', 'final'];
/* The figure a stage's column gives: the chance of playing in it. */
const EUROPE_REACH = { league: null, playoff: 'top24', r16: 'r16', qf: 'qf', sf: 'sf', final: 'final' };
const EUROPE_PLACES = [
  [[1, 2], [15, 16], [17, 18]], [[7, 8], [9, 10], [23, 24]], [[5, 6], [11, 12], [21, 22]], [[3, 4], [13, 14], [19, 20]],
];
const EUROPE_BOXES = { playoff: 4, r16: 4, qf: 2, sf: 1, final: 1 };
const EUROPE_TIES = { playoff: 8, r16: 8, qf: 4, sf: 2, final: 1 };
const EUROPE_ROWS = 12;           // clubs in the knockout table before the rest are asked for
const EUROPE_FAVOURITES = 5;

const europeFiles = new Map();
function fetchEuropeComp(comp) {
  if (!europeFiles.has(comp)) {
    europeFiles.set(comp, fetch(`/data/europe-${comp}.json`)
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error(`server returned ${response.status}`))))
      .catch((error) => { europeFiles.delete(comp); throw error; }));
  }
  return europeFiles.get(comp);
}

/* ---------- what the figures say ---------- */

const europeOurs = (data) => data.clubs.map((club, i) => ({ ...club, i })).filter((club) => club.id);
const europeWinner = (data) => data.clubs[data.ties.final[0]?.won] || null;
const europeHasOdds = (data) => !!data.table[0]?.reach;

/* Where the competition is now: the first stage with something left to play. */
function europeStage(data) {
  if (data.matches.some((match) => !match.score)) return 'league';
  const open = ['playoff', 'r16', 'qf', 'sf', 'final'].find((stage) => {
    const ties = data.ties[stage];
    return !ties.length || ties.some((tie) => tie.won == null);
  });
  return open || 'final';
}

/* The round to show first: the next with a match to come, else the last. */
function europeRound(data) {
  return data.matches.find((match) => !match.score)?.r ?? data.rounds;
}

/* One club at one stage: { state: 'in' | 'skip' | 'out' | 'open', p }. A place is settled when the matches say so, or
   when every run agrees; without odds only the matches can. */
function europeCell(data, i, stage) {
  const row = data.table[i];
  const seated = (one) => data.ties[one].some((tie) => tie.c.includes(i));
  if (seated(stage)) return { state: 'in', p: 1 };
  const order = EUROPE_STAGES.slice(1);
  const out = order.slice(0, order.indexOf(stage)).some((one) => data.ties[one].some((tie) => tie.c.includes(i) && tie.won != null && tie.won !== i));
  if (out || (data.done && row.place > 24)) return { state: 'out', p: 0 };
  if (data.done && (stage === 'playoff' || (stage === 'r16' && row.place <= 8))) {
    return stage === 'playoff' && row.place <= 8 ? { state: 'skip', p: 1 } : { state: 'in', p: 1 };
  }
  const p = row.reach?.[EUROPE_REACH[stage]];
  if (p == null) return { state: 'open', p: null };
  return { state: p >= 0.9995 ? 'in' : 'open', p };
}

/* What a club waits for now: its next league match, the draw, an open tie, or nothing more.
   { kind: 'match' | 'draw' | 'tie' | 'out' | 'won', ... } */
function europeNext(data, i) {
  const match = data.matches.find((one) => !one.score && (one.h === i || one.a === i));
  if (match) return { kind: 'match', match };
  let last = null;
  for (const stage of EUROPE_STAGES.slice(1)) {
    const tie = data.ties[stage].find((one) => one.c.includes(i));
    if (tie) last = { stage, tie };
  }
  if (last && last.tie.won == null) return { kind: 'tie', ...last, match: last.tie.legs.find((leg) => !leg.score) || null };
  if (last && last.tie.won !== i) return { kind: 'out', ...last };
  if (last?.stage === 'final') return { kind: 'won', ...last };
  if (!data.done) return { kind: 'wait' };
  if (data.table[i].place > 24) return { kind: 'out', stage: 'league' };
  const order = EUROPE_STAGES.slice(1);
  return { kind: 'draw', stage: last ? order[order.indexOf(last.stage) + 1] : data.table[i].place <= 8 ? 'r16' : 'playoff' };
}

/* Points over the line after 24th place, or up to it: { in, by }. By 0 the goal difference decides. */
function europeLine(data, i) {
  const row = data.table[i];
  const inside = row.place <= 24;
  const other = data.table[inside ? 24 : 23];
  return { in: inside, by: Math.abs(row.points - (other?.points ?? row.points)) };
}

/* W, D or L of a club's latest league-phase matches, the newest last. */
function europeForm(data, i, count = 5) {
  return data.matches.filter((match) => match.score && (match.h === i || match.a === i)).slice(-count).map((match) => {
    const gap = (match.score[0] - match.score[1]) * (match.h === i ? 1 : -1);
    return gap > 0 ? 'W' : gap < 0 ? 'L' : 'D';
  });
}

/* The smallest points total that is enough in `share` of the runs that ended on it. */
function europeEnough(curve, share = 0.9) {
  return curve?.find(([, chance]) => chance >= share)?.[0] ?? null;
}

/* The totals worth showing round a cut-off: where the chance goes from next to none to next to all. */
function europeWindow(curve) {
  if (!curve?.length) return [];
  const first = curve.findIndex(([, p]) => p >= 0.005);
  let last = curve.findIndex(([, p]) => p >= 0.995);
  if (last < 0) last = curve.length - 1;
  return curve.slice(Math.max(0, first - 1), last + 1);
}

const europeZone = (place) => (place <= 8 ? 'direct' : place <= 24 ? 'playoff' : 'out');

const europeNoon = (date) => new Date(`${date}T12:00:00Z`);
const europeDate = (date) => dateText(europeNoon(date), { weekday: 'short', day: 'numeric', month: 'short' });
/* A day where only a few letters fit: 19.1. or 19/1. */
const europeDay = (date) => { const [, month, day] = date.split('-').map(Number); return currentLang === 'no' ? `${day}.${month}.` : `${day}/${month}`; };
const europeSeason = (data) => `${data.season}/${String(data.season + 1).slice(2)}`;

/* A chance that is not settled never reads as if it were. */
const europePct = (p) => (p <= 0 ? `0${percentSign()}` : p < 0.005 ? `<1${percentSign()}` : p > 0.995 ? `>99${percentSign()}` : pct(p, 0));

/* The competition a club plays in now, qualifying left out. */
function europeHome(all, clubId) {
  const mine = (all?.matches || []).filter((match) => EUROPE_COMPS.includes(match.comp) && [match.home_id, match.away_id].map(String).includes(String(clubId)));
  return mine.at(-1)?.comp || 'cl';
}

/* ---------- the pieces ---------- */

/* A club by its crest (ours) or its country's flag (theirs). Ours leads to its page, but in a table, where the row opens. */
function europeClub(data, i, { link = true, className = '' } = {}) {
  const club = data.clubs[i];
  const press = link && club.id;
  const node = el(press ? 'button' : 'span', `eu-club${club.id ? ' is-ours' : ''} ${className}`.trim());
  if (press) {
    node.type = 'button';
    node.addEventListener('click', (event) => { event.stopPropagation(); openTeamView(club.id, club.name); });
  }
  const crest = club.id ? teamLogo(club.id, club.name, true) : null;
  if (crest) { crest.alt = ''; crest.setAttribute('aria-hidden', 'true'); node.append(crest); }
  else if (!club.id) node.append(flagEl(club.nat));
  const name = el('span', 'eu-club__name', club.name);
  name.title = club.name;   // where the room cuts it short
  node.append(name);
  return node;
}

function europeHeat(p, tag = 'td') {
  const cell = el(tag);
  paintCell(cell, p);
  cell.classList.add('eu-heat');
  if (p > 0 && p < 0.005) { cell.textContent = '<1'; cell.classList.remove('cell--empty'); cell.classList.add('is-trace'); }
  else if (p >= 0.995 && p < 0.9995) cell.textContent = '>99';
  return cell;
}

function europeOdds(p) {
  const bar = el('div', 'odds eu-odds');
  bar.setAttribute('role', 'img');
  bar.setAttribute('aria-label', t('europe.oddsAria', { home: pct(p[0], 0), draw: pct(p[1], 0), away: pct(p[2], 0) }));
  ['home', 'draw', 'away'].forEach((outcome, k) => {
    const part = el('div', 'odds__seg', pct(p[k], 0));
    part.dataset.outcome = outcome;
    part.style.flex = `${p[k]}`;
    bar.append(part);
  });
  return bar;
}

function europeMatch(data, match, { dated = false, link = true } = {}) {
  const ours = data.clubs[match.h].id || data.clubs[match.a].id;
  const row = el('div', `eu-match${match.score ? '' : ' is-open'}${ours ? ' is-ours' : ''}`);
  const end = el('b', 'eu-match__mid', match.score ? `${match.score[0]}–${match.score[1]}` : match.time);
  if (dated) end.prepend(el('small', 'eu-match__date', dateText(europeNoon(match.date), { day: 'numeric', month: 'short' })));
  const sides = [europeClub(data, match.h, { link, className: 'eu-match__home' }), europeClub(data, match.a, { link })];
  if (match.score && match.score[0] !== match.score[1]) sides[match.score[0] > match.score[1] ? 1 : 0].classList.add('is-beaten');
  row.append(sides[0], end, sides[1]);
  if (match.p) row.append(europeOdds(match.p));
  return row;
}

function europeCard(title, note = null, className = '', aside = null) {
  const card = el('section', `eu-card ${className}`.trim());
  const head = el('div', 'eu-card__head');
  const words = el('div', 'eu-card__words');
  words.append(el('h2', 'eu-card__title', title));
  if (note) words.append(el('p', 'eu-card__note', note));
  head.append(words);
  if (aside) head.append(aside);
  card.append(head);
  return card;
}

/* The site's segmented switch; the pill slides by itself (thumbs.js). */
function europeSwitch(label, items, pressed, pick, className = '') {
  const group = el('div', `table-controls eu-switch ${className}`.trim());
  group.setAttribute('role', 'group');
  group.setAttribute('aria-label', label);
  const mark = (key) => { for (const button of group.querySelectorAll('button')) button.setAttribute('aria-pressed', String(button.dataset.key === String(key))); };
  for (const { key, text, name } of items) {
    const button = el('button', 'table-control-btn');
    button.type = 'button';
    button.dataset.key = key;
    if (name) button.setAttribute('aria-label', name);
    button.append(text);
    button.addEventListener('click', () => { mark(key); pick(key); });
    group.append(button);
  }
  mark(pressed);
  return group;
}

/* ---------- the road ---------- */

/* A row per Norwegian club, a column per stage. The column heads are the page's tabs. */
function europeRoad(data, stage, open) {
  const now = europeStage(data);
  const share = shareButton({ title: () => `${t(`europe.${data.comp}`)} ${europeSeason(data)}` });
  const card = europeCard(t('europe.road'), [europeSeason(data), t(europeHasOdds(data) && !europeWinner(data) ? 'europe.roadOdds' : 'europe.roadNote')].join(' · '), 'eu-card--road', share);
  const road = el('div', 'eu-road');
  road.style.setProperty('--stages', EUROPE_STAGES.length);
  const tabs = el('div', 'eu-road__tabs');
  tabs.setAttribute('role', 'group');
  tabs.setAttribute('aria-label', t('europe.stages'));
  tabs.append(el('span', 'eu-road__corner'));
  const past = EUROPE_STAGES.indexOf(now);
  const played = data.matches.filter((match) => match.score).length / 18;
  const finished = !!europeWinner(data);
  EUROPE_STAGES.forEach((key, k) => {
    const gone = k < past || finished;
    const button = el('button', `eu-road__tab${gone ? ' is-done' : k === past ? ' is-now' : ''}`);
    button.type = 'button';
    button.dataset.stage = key;
    button.setAttribute('aria-pressed', String(key === stage));
    button.style.setProperty('--gone', gone ? 1 : k === past && key === 'league' ? played / data.rounds : 0);
    const when = key === 'league' && !gone ? t('europe.roundOf', { n: Math.floor(played), of: data.rounds }) : gone ? t('europe.done') : t(`europe.when.${key}`);
    button.append(el('span', 'eu-road__stage', t(`europe.stage.${key}`)), el('span', 'eu-road__when', when));
    button.addEventListener('click', () => open(key));
    tabs.append(button);
  });
  road.append(tabs);
  for (const club of europeOurs(data)) {
    const row = el('div', 'eu-road__row');
    row.append(europeClub(data, club.i, { className: 'eu-road__club' }));
    // With the league phase open and no odds the cells to come would be blank: where the club stands instead.
    if (!data.done && !europeHasOdds(data)) row.append(europeRoadCell(data, club.i, 'league'), europeStanding(data, club.i));
    else for (const key of EUROPE_STAGES) row.append(europeRoadCell(data, club.i, key));
    const block = el('div', 'eu-road__block');
    block.append(row, europeNextLine(data, club.i));
    road.append(block);
  }
  card.append(road);
  return card;
}

function europeRoadCell(data, i, key) {
  if (key === 'league') {
    const { place, points } = data.table[i];
    const cell = el('span', 'eu-road__cell eu-road__cell--place');
    cell.append(el('b', '', rankText(place)), el('small', '', t('europe.points', { n: points })));
    cell.setAttribute('aria-label', `${t('europe.place', { n: place })}, ${t('europe.points', { n: points })}`);
    cell.dataset.zone = europeZone(place);
    return cell;
  }
  const { state: how, p } = europeCell(data, i, key);
  let cell;
  if (how === 'open' && p != null) {
    cell = europeHeat(Math.max(p, 1e-6), 'span');   // no run is not no chance
    if (cell.textContent) cell.append(el('small', '', percentSign()));
    cell.setAttribute('aria-label', `${t(`europe.stage.${key}`)}: ${europePct(p)}`);
  } else {
    cell = el('span', '', how === 'in' ? '✓' : how === 'skip' ? '→' : how === 'out' ? '–' : '·');
    cell.setAttribute('aria-label', `${t(`europe.stage.${key}`)}: ${t(`europe.state.${how}`)}`);
    cell.title = t(`europe.state.${how}`);
  }
  cell.classList.add('eu-road__cell', `is-${how}`);
  return cell;
}

function europeStanding(data, i) {
  const { in: inside, by } = europeLine(data, i);
  const cell = el('span', 'eu-road__standing');
  cell.append(el('b', '', t(by ? (inside ? 'europe.over' : 'europe.under') : (inside ? 'europe.overGoals' : 'europe.underGoals'), { n: by })),
    ' ', el('span', '', t('europe.lineIs')));
  return cell;
}

/* A club's league phase match by match: the opponent's flag and the result, its own goals first, or the day. */
function europeRun(data, i) {
  const list = el('ol', 'eu-run');
  for (const match of data.matches.filter((one) => one.h === i || one.a === i)) {
    const home = match.h === i;
    const other = data.clubs[home ? match.a : match.h];
    const goals = match.score && (home ? match.score : [match.score[1], match.score[0]]);
    const tile = el('li', 'eu-run__match');
    if (goals) tile.dataset.result = goals[0] > goals[1] ? 'W' : goals[0] < goals[1] ? 'L' : 'D';
    const flag = flagEl(other.nat);
    flag.removeAttribute('title');
    tile.append(flag, el('b', '', goals ? `${goals[0]}–${goals[1]}` : europeDay(match.date)));
    const words = `${europeDate(match.date)}: ${data.clubs[match.h].name} – ${data.clubs[match.a].name}${match.score ? ` ${match.score[0]}–${match.score[1]}` : ` ${match.time}`}`;
    tile.setAttribute('aria-label', words);
    attachTip(tile, () => esc(words));
    list.append(tile);
  }
  return list;
}

/* Under a club's chances: what comes next, and what each way it can go does to them. */
function europeNextLine(data, i) {
  const next = europeNext(data, i);
  const line = el('div', 'eu-next');
  const what = el('div', 'eu-next__what');
  const say = (label, text) => what.append(el('span', 'eu-next__label', label), text);
  // Both sides in the order the odds bar has them.
  const sides = (match) => {
    const words = el('span', 'eu-next__match');
    words.append(europeClub(data, match.h), el('span', 'eu-next__dash', '–'), europeClub(data, match.a));
    return words;
  };
  const tiles = [];
  let lead = '';
  if (next.kind === 'match' || (next.kind === 'tie' && next.match)) {
    say(`${europeDate(next.match.date)} ${next.match.time}`, sides(next.match));
  }
  if (next.kind === 'match') {
    const swing = data.swing?.[i];
    if (swing) {
      lead = t('europe.onWith');
      for (const key of ['win', 'draw', 'loss']) if (swing[key]) tiles.push([t(`europe.${key}`), swing[key][0], key]);
    }
  } else if (next.kind === 'tie') {
    const side = next.tie.c.indexOf(i);
    if (!next.match) say(t(`europe.long.${next.stage}`), europeClub(data, next.tie.c[1 - side]));
    if (next.tie.goals) lead = t('europe.aggregate', { score: `${next.tie.goals[side]}–${next.tie.goals[1 - side]}` });
    if (next.tie.p != null) tiles.push([t('europe.on'), side ? 1 - next.tie.p : next.tie.p, 'win']);
  } else if (next.kind === 'draw') {
    const met = data.met?.[next.stage]?.[i] || [];
    say(t('europe.waits'), el('b', '', t(`europe.long.${next.stage}`)));
    if (met.length && met.length <= 4) {
      lead = t('europe.onAgainst');
      for (const [other, , through] of met) tiles.push([data.clubs[other].name, through, 'win', other]);
    }
  } else if (next.kind === 'out') {
    if (next.stage === 'league') say(t('europe.finished'), el('b', '', t('europe.outLeague', { n: data.table[i].place })));
    else {
      const side = next.tie.c.indexOf(i);
      say(`${t(`europe.long.${next.stage}`)} · ${t('europe.outBy')}`, europeClub(data, next.tie.c[1 - side]));
      if (next.tie.goals) lead = t('europe.aggregate', { score: `${next.tie.goals[side]}–${next.tie.goals[1 - side]}` });
    }
  } else if (next.kind === 'won') say(t('europe.finished'), el('b', '', t('europe.stage.win')));
  line.append(what);
  if (next.match?.p) line.append(europeOdds(next.match.p));
  if (next.kind === 'match' && !next.match.p) line.append(europeRun(data, i));
  if (lead || tiles.length) {
    const ways = el('div', 'eu-next__ways');
    if (lead) ways.append(el('span', 'eu-next__lead', lead));
    if (tiles.length) {
      const list = el('ul', 'eu-next__tiles');
      for (const [name, p, , other] of tiles) {
        const tile = el('li', 'eu-next__tile');
        const words = el('span', 'eu-next__way');
        if (other != null && data.clubs[other].nat) words.append(flagEl(data.clubs[other].nat));
        words.append(name);
        tile.append(words, el('b', '', europePct(Math.max(p, 1e-6))));
        list.append(tile);
      }
      ways.append(list);
    }
    line.append(ways);
  }
  return line;
}

/* ---------- the league phase ---------- */

/* How a club's league phase ends, as one bar: the best eight, the play-off, out. */
function europeEnds(row) {
  const ends = [['direct', row.reach.top8], ['playoff', Math.max(0, row.reach.top24 - row.reach.top8)], ['out', 1 - row.reach.top24]];
  const bar = el('span', 'eu-ends');
  const words = ends.filter(([, p]) => p > 0).map(([key, p]) => `${t(`europe.end.${key}`)} ${europePct(p)}`);
  bar.setAttribute('role', 'img');
  bar.setAttribute('aria-label', words.join(', '));
  for (const [key, p] of ends) {
    if (p < 0.01) continue;
    const part = el('span', 'eu-ends__part');
    part.dataset.zone = key;
    part.dataset.fit = p >= 0.32 ? 'all' : p >= 0.17 ? 'wide' : 'none';
    part.style.flexGrow = p;
    part.append(el('span', '', europePct(p)));
    bar.append(part);
  }
  attachTip(bar, () => words.map(esc).join('<br>'));
  return bar;
}

function europeLegend() {
  const list = el('ul', 'eu-legend');
  for (const zone of ['direct', 'playoff', 'out']) {
    const item = el('li', '', t(`europe.end.${zone}`));
    item.dataset.zone = zone;
    list.append(item);
  }
  return list;
}

function europeChips(form) {
  const chips = el('span', 'form__chips');
  for (const letter of form) chips.append(el('span', `form__chip form__chip--${letter.toLowerCase()}`, t(`form.${letter}`)));
  return chips;
}

function europeTable(data) {
  const odds = europeHasOdds(data) && !data.done;
  const card = europeCard(t('europe.table'), t('europe.tableNote'), 'eu-card--table', odds ? europeLegend() : null);
  const table = el('table', 'eu-table');
  const heads = [['#', 'europe.col.place'], [t('europe.col.club')], [t('europe.col.playedShort'), 'europe.col.played', 'is-wide'],
    ...(odds ? [] : [[t('europe.col.goalsShort'), 'europe.col.goals', 'is-wide']]),
    ['+/−', 'europe.col.diff'], [t('europe.col.pointsShort'), 'europe.col.points'],
    odds ? [t('europe.col.ends'), 'europe.col.endsLong', 'eu-table__ends'] : [t('europe.col.form'), null, 'eu-table__form']];
  const tr = el('tr');
  for (const [text, label, className] of heads) {
    const th = el('th', className || '', text);
    th.scope = 'col';
    if (label) { th.title = t(label); th.setAttribute('aria-label', t(label)); }
    tr.append(th);
  }
  const thead = el('thead');
  thead.append(tr);
  const body = el('tbody');
  data.table.forEach((row, i) => {
    const zone = europeZone(row.place);
    if (row.place === 1 || row.place === 9 || row.place === 25) {
      const line = el('tr', 'eu-table__zone');
      const cell = el('td', '', t(`europe.zone.${zone}`));
      cell.colSpan = heads.length;
      line.append(cell);
      body.append(line);
    }
    const line = el('tr', `is-link${data.clubs[i].id ? ' is-ours' : ''}`);
    line.dataset.zone = zone;
    const club = el('th');
    club.scope = 'row';
    const more = el('button', 'eu-table__open');
    more.type = 'button';
    more.setAttribute('aria-expanded', 'false');
    more.append(europeClub(data, i, { link: false }), uiIcon('chevron-down', 12));
    club.append(more);
    line.append(el('td', 'eu-table__place', num(row.place)), club, el('td', 'is-wide', num(row.played)));
    if (!odds) line.append(el('td', 'is-wide', `${row.gf}–${row.ga}`));
    line.append(el('td', gdTone(row.gf - row.ga).trim(), signed(row.gf - row.ga)), el('td', 'eu-table__points', num(row.points)));
    const last = el('td', odds ? 'eu-table__ends' : 'eu-table__form');
    last.append(odds ? europeEnds(row) : europeChips(europeForm(data, i)));
    line.append(last);
    line.addEventListener('click', () => {
      const shut = more.getAttribute('aria-expanded') !== 'true';
      more.setAttribute('aria-expanded', String(shut));
      if (shut) line.after(europeClubRow(data, i, heads.length));
      else line.nextElementSibling?.remove();
    });
    body.append(line);
  });
  table.append(thead, body);
  card.append(table);
  return card;
}

/* A club opened in the table: where it can end, its matches left and its last ones. */
function europeClubRow(data, i, span) {
  const line = el('tr', 'eu-table__detail');
  const cell = el('td');
  cell.colSpan = span;
  const row = data.table[i];
  const box = el('div', 'eu-detail');
  if (row.places && !data.done) {
    const chart = el('div', 'eu-places');
    const top = Math.max(...row.places);
    const likely = row.places.map((p, k) => [p, k + 1]).filter(([p]) => p >= 0.005);
    chart.setAttribute('role', 'img');
    chart.setAttribute('aria-label', t('europe.placesAria', { from: likely[0]?.[1], to: likely.at(-1)?.[1], best: row.places.indexOf(top) + 1 }));
    row.places.forEach((p, k) => {
      const bar = el('span', 'eu-places__bar');
      bar.dataset.zone = europeZone(k + 1);
      bar.style.setProperty('--h', `${top ? (p / top) * 100 : 0}%`);
      attachTip(bar, () => `<b>${esc(t('europe.place', { n: k + 1 }))}</b><br>${esc(europePct(p))}`);
      chart.append(bar);
    });
    const axis = el('div', 'eu-places__axis');
    for (const n of [1, 8, 24, 36]) {
      const mark = el('span', '', num(n));
      mark.style.left = `${((n - 0.5) / 36) * 100}%`;
      axis.append(mark);
    }
    const left = el('div', 'eu-detail__places');
    left.append(el('h3', 'eu-detail__title', t('europe.places')), chart, axis,
      el('p', 'eu-detail__line', t('europe.expects', { n: num(row.xpts, 1), from: likely[0]?.[1], to: likely.at(-1)?.[1] })));
    box.append(left);
  }
  const mine = data.matches.filter((match) => match.h === i || match.a === i);
  const list = el('div', 'eu-detail__matches');
  const todo = mine.filter((match) => !match.score);
  if (todo.length) list.append(el('h3', 'eu-detail__title', t('europe.left')), ...todo.map((match) => europeMatch(data, match, { dated: true })));
  const past = mine.filter((match) => match.score).reverse().slice(0, todo.length ? 3 : 8);
  if (past.length) list.append(el('h3', 'eu-detail__title', t('europe.last')), ...past.map((match) => europeMatch(data, match, { dated: true })));
  box.append(list);
  cell.append(box);
  line.append(cell);
  return line;
}

/* On a narrow screen the table, the matches and the forecast take turns. */
function europeParts(main, data) {
  const parts = ['table', 'matches', ...(europeHasOdds(data) && !data.done ? ['forecast'] : [])];
  const pressed = parts.includes(state.europePart) ? state.europePart : 'table';
  main.dataset.part = pressed;
  return europeSwitch(t('europe.parts'), parts.map((key) => ({ key, text: t(`europe.part.${key}`) })), pressed,
    (key) => { state.europePart = key; main.dataset.part = key; }, 'eu-parts');
}

/* A round's matches, a day at a time, a day's Norwegian ones first. */
function europeRounds(data) {
  const card = europeCard(t('europe.matches'), null, 'eu-card--matches');
  const list = el('div', 'eu-rounds__list');
  const draw = (round) => {
    list.replaceChildren();
    const rows = data.matches.filter((one) => one.r === round);
    const ours = (match) => (data.clubs[match.h].id || data.clubs[match.a].id ? 0 : 1);
    for (const day of [...new Set(rows.map((match) => match.date))]) {
      list.append(el('h3', 'eu-day', europeDate(day)));
      const matches = rows.filter((match) => match.date === day);
      list.append(...matches.sort((a, b) => ours(a) - ours(b) || a.time.localeCompare(b.time)).map((match) => europeMatch(data, match)));
    }
  };
  const first = state.europeRound && state.europeRound <= data.rounds ? state.europeRound : europeRound(data);
  const pick = europeSwitch(t('europe.pickRound'), Array.from({ length: data.rounds }, (_, k) => ({ key: k + 1, text: num(k + 1), name: t('europe.round', { n: k + 1 }) })),
    first, (round) => { state.europeRound = round; draw(round); }, `eu-rounds${data.rounds > 6 ? ' is-long' : ''}`);
  draw(first);
  card.append(pick, list);
  return card;
}

/* Every club over its points total, so how close it is round the two lines can be seen. */
function europeSpread(data) {
  const card = europeCard(t('europe.spread'), t('europe.spreadNote'), 'eu-card--spread', europeLegend());
  const totals = data.table.map((row) => row.points);
  const [low, high] = [Math.min(...totals), Math.max(...totals)];
  const plot = el('ol', 'eu-spread');
  for (let points = low; points <= high; points += 1) {
    const stack = el('li', 'eu-spread__stack');
    const clubs = data.table.map((row, i) => ({ row, i })).filter(({ row }) => row.points === points);
    stack.setAttribute('aria-label', `${t('europe.points', { n: points })}: ${clubs.map(({ i }) => data.clubs[i].name).join(', ') || '–'}`);
    const holder = el('span', 'eu-spread__clubs');
    for (const { row, i } of clubs) {
      const club = data.clubs[i];
      const mark = el('span', `eu-spread__club${club.id ? ' is-ours' : ''}`);
      mark.dataset.zone = europeZone(row.place);
      const crest = club.id ? teamLogo(club.id, club.name, true) : null;
      if (crest) crest.alt = '';
      mark.append(crest || flagEl(club.nat));
      mark.firstChild.removeAttribute('title');
      attachTip(mark, () => `<b>${esc(club.name)}</b><br>${esc(`${t('europe.place', { n: row.place })}, ${t('europe.points', { n: points })}`)}`);
      holder.append(mark);
    }
    stack.append(holder, el('span', 'eu-spread__points', num(points)));
    plot.append(stack);
  }
  card.append(plot);
  return card;
}

/* How many points it takes, for both cut-offs. */
function europePoints(data) {
  if (!data.enough || data.done) return null;
  const card = europeCard(t('europe.enough'), t('europe.enoughNote'), 'eu-card--forecast');
  for (const cut of ['24', '8']) {
    const curve = data.enough[cut];
    const figure = europeEnough(curve);
    const goal = el('div', 'eu-enough');
    goal.dataset.zone = cut === '8' ? 'direct' : 'playoff';
    const head = el('div', 'eu-enough__head');
    head.append(el('h3', '', t(`europe.cut.${cut}`)), el('b', '', figure == null ? '–' : t('europe.points', { n: figure })));
    const strip = el('ol', 'eu-strip');
    for (const [points, chance] of europeWindow(curve)) {
      const cell = el('li', `eu-strip__cell${figure != null && points >= figure ? ' is-enough' : ''}`);
      cell.style.setProperty('--p', `${Math.round(chance * 100)}%`);
      cell.setAttribute('aria-label', t('europe.enoughAria', { points, p: europePct(chance) }));
      cell.append(el('span', 'eu-strip__chance', europePct(chance)), el('span', 'eu-strip__bar'), el('span', 'eu-strip__points', num(points)));
      strip.append(cell);
    }
    goal.append(head, strip);
    card.append(goal);
  }
  return card;
}

/* The likeliest winners, and the way to every club's chances. */
function europeFavourites(data, open) {
  if (!europeHasOdds(data)) return null;
  const more = setArrowLabel(el('button', 'eu-link'), t('europe.allChances'), 14);
  more.type = 'button';
  more.addEventListener('click', () => open('final'));
  const card = europeCard(t('europe.favourites'), null, 'eu-card--forecast', more);
  const order = data.table.map((row, i) => [i, row.reach.win]).sort((a, b) => b[1] - a[1]).slice(0, EUROPE_FAVOURITES);
  const list = el('ol', 'eu-favourites');
  for (const [i, p] of order) {
    const item = el('li');
    const bar = el('span', 'eu-favourites__bar');
    bar.style.setProperty('--w', `${(p / order[0][1]) * 100}%`);
    item.append(europeClub(data, i), bar, el('b', '', europePct(p)));
    list.append(item);
  }
  card.append(list);
  return card;
}

/* ---------- the knockouts ---------- */

/* The bracket as UEFA has fixed it, before any draw: four paths that become two halves and a final. A box holds the two
   ties of its part; until they are known, the clubs likeliest to be in them. The same boxes in both states, so
   nothing moves when the draw comes. */
function europeBracket(data, stage, open) {
  const wrap = el('div', 'eu-bracket');
  wrap.dataset.stage = stage;
  for (const key of EUROPE_STAGES.slice(1)) {
    const column = el('div', `eu-bracket__col${key === stage ? ' is-open' : ''}`);
    column.dataset.stage = key;
    const head = el('button', 'eu-bracket__head', t(`europe.stage.${key}`));
    head.type = 'button';
    head.setAttribute('aria-pressed', String(key === stage));
    head.addEventListener('click', () => open(key));
    const slots = el('div', 'eu-bracket__slots');
    for (let part = 0; part < EUROPE_BOXES[key]; part += 1) {
      const slot = el('div', 'eu-bracket__slot');
      slot.append(europeBox(data, key, part, key === stage));
      slots.append(slot);
    }
    column.append(head, slots);
    wrap.append(column);
  }
  return wrap;
}

/* Whether the open stage still names likely clubs in place of drawn ties. */
const europeGuessed = (data, stage) => !!data.spots && data.ties[stage].length < EUROPE_TIES[stage];

function europeBoxName(stage, part) {
  const pair = (places) => `${places[0]}–${places[1]}`;
  if (stage === 'playoff') return t('europe.box.playoff', { a: pair(EUROPE_PLACES[part][1]), b: pair(EUROPE_PLACES[part][2]) });
  if (stage === 'r16') return t('europe.box.r16', { a: pair(EUROPE_PLACES[part][0]) });
  return t(`europe.box.${stage}`);
}

function europeBox(data, stage, part, wide) {
  const ties = data.ties[stage].filter((tie) => tie.path === part);
  const ours = ties.some((tie) => tie.c.some((club) => data.clubs[club].id));
  const box = el('div', `eu-box${ours ? ' is-ours' : ''}`);
  box.append(el('p', 'eu-box__name', europeBoxName(stage, part)));
  for (const tie of ties) box.append(europeTie(data, tie, wide));
  if (ties.length >= (stage === 'final' ? 1 : 2)) return box;
  const sides = data.spots?.[stage]?.[part];
  if (!sides) {
    if (!ties.length) box.append(el('p', 'eu-box__wait', t('europe.notDrawn')));
    return box;
  }
  const seen = new Set(ties.flatMap((tie) => tie.c));
  sides.forEach((side) => {
    const left = side.filter(([one]) => !seen.has(one));
    // A Norwegian club that can be here is always named, whoever is likelier.
    const shown = left.filter(([one], k) => k < (wide ? 4 : 2) || data.clubs[one].id);
    if (!shown.length) return;
    const list = el('ul', 'eu-likely');
    for (const [club, p] of shown) {
      const item = el('li');
      item.append(europeClub(data, club), el('span', 'eu-likely__p', p >= 0.9995 ? '✓' : europePct(p)));
      list.append(item);
    }
    box.append(list);
  });
  return box;
}

function europeTie(data, tie, wide) {
  const node = el('div', `eu-tie${tie.won != null ? ' is-done' : ''}`);
  tie.c.forEach((club, k) => {
    const line = el('div', `eu-tie__side${tie.won === club ? ' is-through' : tie.won != null ? ' is-gone' : ''}`);
    const chance = tie.won != null || tie.p == null ? null : k ? 1 - tie.p : tie.p;
    line.append(europeClub(data, club));
    if (chance != null) line.append(el('span', 'eu-tie__p', europePct(chance)));
    if (tie.goals) line.append(el('b', 'eu-tie__goals', num(tie.goals[k])));
    node.append(line);
  });
  if (wide) {
    // Each leg by its own home side: the tie names the other one first in one of them.
    for (const leg of tie.legs) {
      const row = el('div', 'eu-leg');
      row.append(el('span', 'eu-leg__date', dateText(europeNoon(leg.date), { day: 'numeric', month: 'short' })), el('span', 'eu-leg__sides', `${data.clubs[leg.h].name} – ${data.clubs[leg.a].name}`),
        el('b', '', leg.score ? `${leg.score[0]}–${leg.score[1]}` : leg.time));
      if (leg.p) row.append(europeOdds(leg.p));
      node.append(row);
    }
  }
  // Level after both legs with a winner: extra time or penalties settled it, and the list does not say which.
  if (tie.won != null && tie.goals && tie.goals[0] === tie.goals[1]) node.append(el('p', 'eu-tie__note', t('europe.penalties')));
  return node;
}

/* Whom a Norwegian club can meet at this stage, given that it gets there, and its chance against each. */
function europeOpponents(data, stage) {
  const rows = europeOurs(data).map((club) => {
    const met = data.met?.[stage]?.[club.i];
    const total = europeCell(data, club.i, stage).p;
    return met && total >= 0.005 && !data.ties[stage].some((tie) => tie.c.includes(club.i)) ? { club, met, total } : null;
  }).filter(Boolean);
  if (!rows.length) return null;
  const card = europeCard(t('europe.meet'), t('europe.meetNote'), 'eu-card--meet');
  const table = el('table', 'eu-table eu-table--meet');
  const tr = el('tr');
  tr.append(el('th', '', t('europe.col.club')), el('th', '', t('europe.col.meets')), el('th', '', t('europe.on')));
  for (const th of tr.children) th.scope = 'col';
  const thead = el('thead');
  thead.append(tr);
  table.append(thead);
  for (const { club, met, total } of rows) {
    const body = el('tbody');
    const line = el('tr', 'eu-table__zone');
    const cell = el('td');
    cell.colSpan = 3;
    cell.append(europeClub(data, club.i));
    line.append(cell);
    body.append(line);
    for (const [other, p, through] of met.filter(([, one]) => one / total >= 0.005)) {
      const row = el('tr');
      const name = el('th');
      name.scope = 'row';
      name.append(europeClub(data, other));
      row.append(name, el('td', '', europePct(Math.min(1, p / total))), el('td', 'eu-table__points', europePct(through)));
      body.append(row);
    }
    table.append(body);
  }
  card.append(table);
  return card;
}

/* Every club's chance of every stage, by the one that is open. */
function europeChances(data, stage) {
  if (!europeHasOdds(data) || europeWinner(data)) return null;   // nothing left to have a chance of
  const card = europeCard(t('europe.chances'), t('europe.chancesNote', { runs: num(data.runs) }), 'eu-card--chances');
  const columns = ['r16', 'qf', 'sf', 'final', 'win'];
  const by = stage === 'playoff' ? 'r16' : stage === 'final' ? 'win' : stage;
  const table = el('table', 'eu-table eu-table--chances');
  const tr = el('tr');
  const first = el('th', '', t('europe.col.club'));
  first.scope = 'col';
  tr.append(first, ...columns.map((key) => {
    const th = el('th', key === by ? 'is-sorted' : '', t(`europe.short.${key}`));
    th.scope = 'col';
    th.title = t(`europe.stage.${key}`);
    if (key === by) th.setAttribute('aria-sort', 'descending');
    return th;
  }));
  const thead = el('thead');
  thead.append(tr);
  const body = el('tbody');
  const order = data.table.map((row, i) => i).sort((a, b) => data.table[b].reach[by] - data.table[a].reach[by] || data.table[b].reach.win - data.table[a].reach.win);
  const draw = (all) => {
    const shown = all ? order : order.filter((i, k) => k < EUROPE_ROWS || (data.clubs[i].id && data.table[i].reach.r16 > 0));
    body.replaceChildren(...shown.map((i) => {
      const line = el('tr', data.clubs[i].id ? 'is-ours' : '');
      const club = el('th');
      club.scope = 'row';
      club.append(europeClub(data, i));
      line.append(club, ...columns.map((key) => europeHeat(data.table[i].reach[key])));
      return line;
    }));
  };
  draw(false);
  table.append(thead, body);
  const all = el('button', 'eu-more', t('europe.allClubs'));
  all.type = 'button';
  all.setAttribute('aria-expanded', 'false');
  all.addEventListener('click', () => {
    const open = all.getAttribute('aria-expanded') !== 'true';
    all.setAttribute('aria-expanded', String(open));
    all.textContent = t(open ? 'europe.fewerClubs' : 'europe.allClubs');
    draw(open);
  });
  card.append(table, all);
  return card;
}

function europeHow(data) {
  if (!europeHasOdds(data) || europeWinner(data)) return null;
  const fold = el('details', 'eu-how');
  fold.append(el('summary', '', t('europe.how')), el('p', '', t('europe.howText', { runs: num(data.runs) })));
  return fold;
}

/* ---------- the page ---------- */

/* The competitions, each with the crests of the Norwegian clubs in it, so a reader sees where to look. */
function europeComps(comp) {
  const items = EUROPE_COMPS.map((key) => {
    const text = el('span', 'eu-comps__item');
    const [name, league] = t(`europe.${key}`).split(/ (?=League$)/);
    const words = el('span', 'eu-comps__name', name);
    if (league) words.append(el('span', 'eu-comps__league', ` ${league}`));
    text.append(words, el('span', 'eu-comps__crests'));
    return { key, text, name: t(`europe.${key}`) };
  });
  const group = europeSwitch(t('europe.pickComp'), items, comp, (key) => {
    if (key === comp) return;
    state.europeComp = key;
    state.europeStage = null;
    state.europeRound = null;
    track('select_europe', { comp: key });
    render();
  }, 'eu-comps');
  fetchEurope().then((all) => {
    for (const button of group.querySelectorAll('button')) {
      const clubs = new Map();
      for (const match of all?.matches || []) {
        if (match.comp !== button.dataset.key) continue;
        if (match.home_id) clubs.set(match.home_id, match.home);
        if (match.away_id) clubs.set(match.away_id, match.away);
      }
      const holder = button.querySelector('.eu-comps__crests');
      for (const [id, name] of clubs) {
        const crest = teamLogo(id, name, true);
        if (crest) { crest.alt = ''; holder.append(crest); }
      }
      if (clubs.size) button.setAttribute('aria-label', `${t(`europe.${button.dataset.key}`)}: ${[...clubs.values()].join(', ')}`);
    }
  });
  return group;
}

function europeSkeleton() {
  const page = el('div', 'eu-page eu-page--wait');
  page.setAttribute('aria-busy', 'true');
  for (const size of ['road', 'table']) page.append(el('div', `eu-wait eu-wait--${size}`));
  return page;
}

let europeDrawn = null;   // what is on the page: loads in the background draw every view anew, and that must not shut an opened row
function renderEurope() {
  const root = $('#europe-body');
  if (!root) return;
  const followed = !state.europeComp && getFavoriteClub();
  if (followed) {                                            // a reader's own club first
    if (!root.firstChild) root.replaceChildren(europeSkeleton());
    fetchEurope().then((all) => {
      state.europeComp ||= europeHome(all, followed);
      if (state.activeView === 'europe') render();
    });
    return;
  }
  const comp = EUROPE_COMPS.includes(state.europeComp) ? state.europeComp : 'cl';
  const want = { key: [comp, state.europeStage, currentLang, document.documentElement.dataset.theme, matchMedia('(prefers-color-scheme: dark)').matches].join('|'), file: europeFiles.get(comp) };
  if (europeDrawn?.key === want.key && europeDrawn.file === want.file && root.querySelector('.eu-page:not(.is-waiting, .eu-page--wait)')) return;
  const held = root.contains(document.activeElement) ? document.activeElement.dataset : null;
  const focus = held?.stage ? `.eu-road__tab[data-stage="${held.stage}"]` : held?.key && EUROPE_COMPS.includes(held.key) ? `.eu-comps [data-key="${held.key}"]` : null;
  const show = (...nodes) => {
    root.replaceChildren(...nodes);
    if (focus) root.querySelector(focus)?.focus({ preventScroll: true });   // the page is drawn anew under the reader's finger
  };
  const switcher = europeComps(comp);
  // What is up stays, dimmed, until the next competition is in, so nothing jumps.
  const before = root.querySelector('.eu-page');
  before?.classList.add('is-waiting');
  show(switcher, before || europeSkeleton());
  fetchEuropeComp(comp).then((data) => {
    if (state.activeView !== 'europe' || (EUROPE_COMPS.includes(state.europeComp) ? state.europeComp : 'cl') !== comp) return;
    show(switcher, europePage(data));
    europeDrawn = { ...want, file: europeFiles.get(comp) };
  }, () => {
    const note = el('div', 'eu-card eu-missing');
    const again = el('button', 'eu-more', t('europe.retry'));
    again.type = 'button';
    again.addEventListener('click', () => renderEurope());
    note.append(el('p', '', t('europe.missing')), again);
    root.replaceChildren(switcher, note);
  });
}

function europePage(data) {
  const page = el('div', 'eu-page');
  const stage = EUROPE_STAGES.includes(state.europeStage) ? state.europeStage : europeStage(data);
  const open = (key) => {
    if (key === stage) return;
    state.europeStage = key;
    track('select_europe_stage', { comp: data.comp, stage: key });
    render();
  };
  page.append(europeRoad(data, stage, open));
  if (stage === 'league') {
    // Two columns of about the same height; on a narrow screen the switch shows the cards of one part.
    const left = el('div', 'eu-column');
    left.append(...[europeTable(data), data.done ? null : europeFavourites(data, open)].filter(Boolean));
    const right = el('div', 'eu-column');
    right.append(...[europeRounds(data), europeSpread(data), europePoints(data)].filter(Boolean));
    const main = el('div', 'eu-main');
    main.append(europeParts(main, data), left, right);
    page.append(main);
  } else {
    const winner = stage === 'final' && europeWinner(data);
    const card = europeCard(t(`europe.long.${stage}`), winner ? t('europe.wonBy', { club: winner.name, season: europeSeason(data) }) : [t(`europe.about.${stage}`), europeGuessed(data, stage) ? t('europe.aboutLikely') : ''].join(' ').trim(), 'eu-card--bracket');
    card.append(europeBracket(data, stage, open));
    page.append(card);
    const below = [europeChances(data, stage), europeOpponents(data, stage)].filter(Boolean);
    if (below.length) {
      const row = el('div', `eu-main${below.length > 1 ? '' : ' eu-main--one'}`);
      row.append(...below);
      page.append(row);
    }
  }
  const how = europeHow(data);
  if (how) page.append(how);
  return page;
}

if (typeof module !== 'undefined') {
  module.exports = { europeStage, europeRound, europeCell, europeNext, europeLine, europeForm, europeEnough, europeWindow, europeZone, europeHome };
}
