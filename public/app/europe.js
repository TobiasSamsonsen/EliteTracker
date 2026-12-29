/* ---------- Europe: the Champions League, the Europa League and the Conference League ----------------- */

/* One competition is one road: a league phase of 36 clubs, then play-off, last 16, quarter-finals, semi-finals and
   the final. The road at the top is both the answer (each Norwegian club's chance of getting that far) and the way
   round the page: a column opens its stage below, for every club. `europe-<comp>.json` (europe_view.py) may come without
   strengths; then it has no odds, and everything drawn from them stays out. */
const EUROPE_COMPS = ['cl', 'el', 'ecl'];
const EUROPE_STAGES = ['league', 'playoff', 'r16', 'qf', 'sf', 'final'];
/* The figure a stage's column gives: the chance of playing in it. */
const EUROPE_REACH = { league: null, playoff: 'top24', r16: 'r16', qf: 'qf', sf: 'sf', final: 'final' };
const EUROPE_PLACES = [
  [[1, 2], [15, 16], [17, 18]], [[7, 8], [9, 10], [23, 24]], [[5, 6], [11, 12], [21, 22]], [[3, 4], [13, 14], [19, 20]],
];
const EUROPE_ROWS = 12;           // clubs in the knockout table before the rest are asked for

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

/* One club at one stage: { state: 'in' | 'out' | 'open', p }. A place is settled when the matches say so, or when
   every run agrees; without odds only the matches can. */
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

const europeDate = (date) => dateText(new Date(`${date}T12:00:00Z`), { weekday: 'short', day: 'numeric', month: 'short' });

/* A chance that is not settled never reads as if it were. */
const europePct = (p) => (p < 0.005 ? `<1${percentSign()}` : p > 0.995 ? `>99${percentSign()}` : pct(p, 0));

/* ---------- the pieces ---------- */

function europeClub(data, i, { code = true, className = '' } = {}) {
  const club = data.clubs[i];
  const node = el(club.id ? 'button' : 'span', `eu-club${club.id ? ' is-ours' : ''} ${className}`.trim());
  if (club.id) {
    node.type = 'button';
    const crest = teamLogo(club.id, club.name, true);
    if (crest) { crest.alt = ''; crest.setAttribute('aria-hidden', 'true'); node.append(crest); }
    node.addEventListener('click', (event) => { event.stopPropagation(); openTeamView(club.id, club.name); });
  }
  node.append(el('span', 'eu-club__name', club.name));
  if (code && club.nat && !club.id) node.append(el('span', 'eu-club__nat', club.nat));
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
    const part = el('div', 'odds__seg', `${Math.round(p[k] * 100)}`);
    part.dataset.outcome = outcome;
    part.style.flex = `${p[k]}`;
    bar.append(part);
  });
  return bar;
}

function europeMatch(data, match, dated = false) {
  const row = el('div', `eu-match${match.score ? '' : ' is-open'}`);
  const end = el('b', 'eu-match__mid', match.score ? `${match.score[0]}–${match.score[1]}` : match.time);
  if (dated) end.prepend(el('small', 'eu-match__date', dateText(new Date(`${match.date}T12:00:00Z`), { day: 'numeric', month: 'short' })));
  row.append(europeClub(data, match.h, { code: false, className: 'eu-match__home' }), end, europeClub(data, match.a, { code: false }));
  if (match.p) row.append(europeOdds(match.p));
  return row;
}

function europeCard(title, note = null, className = '') {
  const card = el('section', `eu-card ${className}`.trim());
  const head = el('div', 'eu-card__head');
  head.append(el('h2', 'eu-card__title', title));
  if (note) head.append(el('p', 'eu-card__note', note));
  card.append(head);
  return card;
}

/* ---------- the road ---------- */

/* A row per Norwegian club, a column per stage. The column heads are the page's tabs. */
function europeRoad(data, stage, open) {
  const now = europeStage(data);
  const road = el('div', 'eu-road');
  road.style.setProperty('--stages', EUROPE_STAGES.length);
  const tabs = el('div', 'eu-road__tabs');
  tabs.setAttribute('role', 'group');
  tabs.setAttribute('aria-label', t('europe.stages'));
  tabs.append(el('span', 'eu-road__corner'));
  const past = EUROPE_STAGES.indexOf(now);
  EUROPE_STAGES.forEach((key, k) => {
    const button = el('button', `eu-road__tab${k < past ? ' is-done' : k === past ? ' is-now' : ''}`);
    button.type = 'button';
    button.dataset.stage = key;
    button.setAttribute('aria-pressed', String(key === stage));
    const when = key === 'league' && k === past
      ? t('europe.roundOf', { n: data.matches.filter((m) => m.score).length ? europeRound(data) - 1 : 0, of: data.rounds })
      : k < past ? t('europe.done') : t(`europe.when.${key}`);
    button.append(el('span', 'eu-road__stage', t(`europe.stage.${key}`)), el('span', 'eu-road__when', when));
    button.addEventListener('click', () => open(key));
    tabs.append(button);
  });
  road.append(tabs);
  for (const club of europeOurs(data)) {
    const row = el('div', 'eu-road__row');
    row.append(europeClub(data, club.i, { className: 'eu-road__club' }));
    for (const key of EUROPE_STAGES) {
      if (key === 'league') {
        const place = el('span', 'eu-road__cell eu-road__cell--place');
        place.append(el('b', '', t('europe.placeShort', { n: data.table[club.i].place })), el('small', '', t('europe.points', { n: data.table[club.i].points })));
        place.setAttribute('aria-label', `${t('europe.place', { n: data.table[club.i].place })}, ${t('europe.points', { n: data.table[club.i].points })}`);
        row.append(place);
        continue;
      }
      const { state: how, p } = europeCell(data, club.i, key);
      let cell;
      if (how === 'open' && p != null) {
        cell = europeHeat(p, 'span');
        if (cell.textContent && !/[<>]/.test(cell.textContent)) cell.append(el('small', '', percentSign()));
        cell.setAttribute('aria-label', `${t(`europe.stage.${key}`)}: ${p > 0 && p < 0.005 ? `<1${percentSign()}` : pct(p, 0)}`);
      } else {
        cell = el('span', '', how === 'in' ? '✓' : how === 'skip' ? '→' : how === 'out' ? '–' : '');
        cell.setAttribute('aria-label', `${t(`europe.stage.${key}`)}: ${t(`europe.state.${how}`)}`);
      }
      cell.classList.add('eu-road__cell', `is-${how}`);
      row.append(cell);
    }
    road.append(row);
  }
  return road;
}

/* ---------- the league phase ---------- */

const europeZone = (place) => (place <= 8 ? 'direct' : place <= 24 ? 'playoff' : 'out');

function europeTable(data) {
  const odds = !!data.table[0]?.reach;
  const card = europeCard(t('europe.table'), t(odds ? 'europe.tableNoteOdds' : 'europe.tableNote'), 'eu-card--table');
  const table = el('table', 'eu-table');
  const heads = [['#', 'europe.col.place'], [t('europe.col.club')], [t('europe.col.playedShort'), 'europe.col.played', 'is-wide'], [t('europe.col.goalsShort'), 'europe.col.goals', 'is-wide'],
    ['+/−', 'europe.col.diff'], [t('europe.col.pointsShort'), 'europe.col.points'],
    ...(odds ? [[t('europe.col.xptsShort'), 'europe.col.xpts', 'is-wide'], [t('europe.col.top8Short'), 'europe.col.top8'], [t('europe.col.top24Short'), 'europe.col.top24']] : [])];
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
      line.dataset.zone = zone;
      const cell = el('td', '', t(`europe.zone.${zone}`));
      cell.colSpan = heads.length;
      line.append(cell);
      body.append(line);
    }
    const line = el('tr', data.clubs[i].id ? 'is-ours' : '');
    line.dataset.zone = zone;
    const club = el('th');
    club.scope = 'row';
    club.append(europeClub(data, i));
    line.append(el('td', 'eu-table__place', num(row.place)), club, el('td', 'is-wide', num(row.played)), el('td', 'is-wide', `${row.gf}–${row.ga}`),
      el('td', `${gdTone(row.gf - row.ga)}`.trim(), signed(row.gf - row.ga)), el('td', 'eu-table__points', num(row.points)));
    if (odds) {
      line.append(el('td', 'is-wide', num(row.xpts, 1)), europeHeat(row.reach.top8), europeHeat(row.reach.top24));
      line.classList.add('is-link');
      const more = el('button', 'eu-table__more');
      more.type = 'button';
      more.setAttribute('aria-expanded', 'false');
      more.setAttribute('aria-label', t('europe.more', { team: data.clubs[i].name }));
      more.append(uiIcon('chevron-down', 14));
      club.append(more);
      const toggle = () => {
        const shut = more.getAttribute('aria-expanded') !== 'true';
        more.setAttribute('aria-expanded', String(shut));
        if (shut) line.after(europeClubRow(data, i, heads.length));
        else line.nextElementSibling?.remove();
      };
      line.addEventListener('click', toggle);
      more.addEventListener('click', (event) => { event.stopPropagation(); toggle(); });
    }
    body.append(line);
  });
  table.append(thead, body);
  card.append(table);
  return card;
}

/* A club opened in the table: where it can end, and what it has left. */
function europeClubRow(data, i, span) {
  const line = el('tr', 'eu-table__detail');
  const cell = el('td');
  cell.colSpan = span;
  const row = data.table[i];
  const box = el('div', 'eu-detail');
  const chart = el('div', 'eu-places');
  const top = Math.max(...row.places);
  const likely = row.places.map((p, k) => [p, k + 1]).filter(([p]) => p >= 0.005);
  chart.setAttribute('role', 'img');
  chart.setAttribute('aria-label', t('europe.placesAria', { from: likely[0]?.[1], to: likely.at(-1)?.[1], best: row.places.indexOf(top) + 1 }));
  row.places.forEach((p, k) => {
    const bar = el('span', 'eu-places__bar');
    bar.dataset.zone = europeZone(k + 1);
    bar.style.setProperty('--h', `${top ? (p / top) * 100 : 0}%`);
    attachTip(bar, () => `<b>${esc(t('europe.place', { n: k + 1 }))}</b><br>${esc(pct(p, 1))}`);
    chart.append(bar);
  });
  const axis = el('div', 'eu-places__axis');
  for (const n of [1, 8, 24, 36]) {
    const mark = el('span', '', num(n));
    mark.style.left = `${((n - 0.5) / 36) * 100}%`;
    axis.append(mark);
  }
  const left = el('div', 'eu-detail__places');
  left.append(el('h3', 'eu-detail__title', t('europe.places')), chart, axis);
  box.append(left);
  const todo = data.matches.filter((match) => !match.score && (match.h === i || match.a === i));
  const played = data.matches.filter((match) => match.score && (match.h === i || match.a === i)).slice(-3);
  const list = el('div', 'eu-detail__matches');
  list.append(el('h3', 'eu-detail__title', t(todo.length ? 'europe.left' : 'europe.last')), ...(todo.length ? todo : played).map((match) => europeMatch(data, match, true)));
  box.append(list);
  cell.append(box);
  line.append(cell);
  return line;
}

/* On a narrow screen the table, the matches and the points take turns. */
function europeParts(main, data) {
  const parts = ['table', 'matches', ...(data.enough && !data.done ? ['enough'] : [])];
  const nav = el('div', 'eu-parts');
  nav.setAttribute('role', 'group');
  nav.setAttribute('aria-label', t('europe.parts'));
  const show = (part) => {
    main.dataset.part = part;
    for (const button of nav.children) button.setAttribute('aria-pressed', String(button.dataset.part === part));
  };
  for (const part of parts) {
    const button = el('button', 'eu-rounds__btn', t(`europe.part.${part}`));
    button.type = 'button';
    button.dataset.part = part;
    button.addEventListener('click', () => { state.europePart = part; show(part); });
    nav.append(button);
  }
  show(parts.includes(state.europePart) ? state.europePart : 'table');
  return nav;
}

/* A round's matches, a day at a time. */
function europeRounds(data) {
  const card = europeCard(t('europe.matches'), null, 'eu-card--matches');
  const pick = el('div', 'eu-rounds');
  pick.setAttribute('role', 'group');
  pick.setAttribute('aria-label', t('europe.pickRound'));
  const list = el('div', 'eu-rounds__list');
  const draw = (round) => {
    for (const button of pick.children) button.setAttribute('aria-pressed', String(Number(button.dataset.round) === round));
    list.replaceChildren();
    let day = null;
    for (const match of data.matches.filter((one) => one.r === round)) {
      if (match.date !== day) { day = match.date; list.append(el('h3', 'eu-day', europeDate(day))); }
      list.append(europeMatch(data, match));
    }
  };
  for (let round = 1; round <= data.rounds; round += 1) {
    const button = el('button', 'eu-rounds__btn', num(round));
    button.type = 'button';
    button.dataset.round = round;
    button.setAttribute('aria-label', t('europe.round', { n: round }));
    button.addEventListener('click', () => { state.europeRound = round; draw(round); });
    pick.append(button);
  }
  draw(state.europeRound && state.europeRound <= data.rounds ? state.europeRound : europeRound(data));
  card.append(pick, list);
  return card;
}

/* How many points it takes, for both cut-offs. */
function europePoints(data) {
  if (!data.enough || data.done) return null;
  const card = europeCard(t('europe.enough'), t('europe.enoughNote'), 'eu-card--enough');
  for (const cut of ['24', '8']) {
    const curve = data.enough[cut];
    const figure = europeEnough(curve);
    const goal = el('div', 'eu-enough');
    goal.style.setProperty('--goal', cut === '8' ? 'var(--eu-direct)' : 'var(--eu-playoff)');
    const head = el('div', 'eu-enough__head');
    head.append(el('h3', '', t(`europe.cut.${cut}`)), el('b', '', figure == null ? '–' : t('europe.points', { n: figure })));
    const strip = el('ol', 'eu-strip');
    for (const [points, chance] of europeWindow(curve)) {
      const cell = el('li', `eu-strip__cell${figure != null && points >= figure ? ' is-enough' : ''}`);
      cell.style.setProperty('--p', `${Math.round(chance * 100)}%`);
      cell.setAttribute('aria-label', t('europe.enoughAria', { points, p: pct(chance, 0) }));
      cell.append(el('span', 'eu-strip__chance', chance > 0 && chance < 0.005 ? '<1' : num(Math.round(chance * 100))), el('span', 'eu-strip__bar'), el('span', 'eu-strip__points', num(points)));
      strip.append(cell);
    }
    goal.append(head, strip);
    card.append(goal);
  }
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
    const boxes = el('div', 'eu-bracket__boxes');
    const count = { playoff: 4, r16: 4, qf: 2, sf: 1, final: 1 }[key];
    for (let part = 0; part < count; part += 1) boxes.append(europeBox(data, key, part, key === stage));
    column.append(head, boxes);
    wrap.append(column);
  }
  return wrap;
}

/* Whether the open stage still names likely clubs in place of drawn ties. */
const europeGuessed = (data, stage) => !!data.spots && data.ties[stage].length < { playoff: 8, r16: 8, qf: 4, sf: 2, final: 1 }[stage];

function europeBoxName(stage, part) {
  const pair = (places) => `${places[0]}–${places[1]}`;
  if (stage === 'playoff') return t('europe.box.playoff', { a: pair(EUROPE_PLACES[part][1]), b: pair(EUROPE_PLACES[part][2]) });
  if (stage === 'r16') return t('europe.box.r16', { a: pair(EUROPE_PLACES[part][0]) });
  if (stage === 'qf') return t('europe.box.qf', { a: pair(EUROPE_PLACES[part * 2][0]), b: pair(EUROPE_PLACES[part * 2 + 1][0]) });
  return '';
}

function europeBox(data, stage, part, wide) {
  const box = el('div', 'eu-box');
  const name = europeBoxName(stage, part);
  if (name) box.append(el('p', 'eu-box__name', name));
  const ties = data.ties[stage].filter((tie) => tie.path === part);
  const size = stage === 'final' ? 1 : 2;
  for (const tie of ties) box.append(europeTie(data, tie, wide));
  if (ties.length >= size) return box;
  const sides = data.spots?.[stage]?.[part];
  if (!sides) {
    if (!ties.length) box.append(el('p', 'eu-box__wait', t('europe.notDrawn')));
    return box;
  }
  const seen = new Set(ties.flatMap((tie) => tie.c));
  sides.forEach((side, k) => {
    const list = el('ul', 'eu-likely');
    for (const [club, p] of side.filter(([one]) => !seen.has(one)).slice(0, wide ? 4 : 2)) {
      const item = el('li');
      item.append(europeClub(data, club, { code: false }), el('span', 'eu-likely__p', p >= 0.9995 ? '✓' : europePct(p)));
      list.append(item);
    }
    if (!list.children.length) return;
    if (k && box.querySelector('.eu-likely')) box.append(el('p', 'eu-box__vs', t('europe.against')));
    box.append(list);
  });
  return box;
}

function europeTie(data, tie, wide) {
  const node = el('div', `eu-tie${tie.won != null ? ' is-done' : ''}`);
  tie.c.forEach((club, k) => {
    const line = el('div', `eu-tie__side${tie.won === club ? ' is-through' : tie.won != null ? ' is-gone' : ''}`);
    const chance = tie.won != null || tie.p == null ? null : k ? 1 - tie.p : tie.p;
    line.append(europeClub(data, club, { code: false }));
    if (chance != null) line.append(el('span', 'eu-tie__p', europePct(chance)));
    if (tie.goals) line.append(el('b', 'eu-tie__goals', num(tie.goals[k])));
    node.append(line);
  });
  if (wide) {
    // Each leg by its own home side: the tie names the other one first in one of them.
    for (const leg of tie.legs) {
      const row = el('div', 'eu-leg');
      row.append(el('span', 'eu-leg__date', europeDate(leg.date)), el('span', 'eu-leg__sides', `${data.clubs[leg.h].name} – ${data.clubs[leg.a].name}`),
        el('b', '', leg.score ? `${leg.score[0]}–${leg.score[1]}` : leg.time));
      if (leg.p) row.append(europeOdds(leg.p));
      node.append(row);
    }
  }
  // Level after both legs with a winner: extra time or penalties settled it, and the list does not say which.
  if (tie.won != null && tie.goals && tie.goals[0] === tie.goals[1]) node.append(el('p', 'eu-tie__note', t('europe.penalties')));
  return node;
}

/* Whom a Norwegian club can meet at this stage, given that it gets there. */
function europeOpponents(data, stage) {
  const rows = europeOurs(data).map((club) => {
    const met = data.met?.[stage]?.[club.i];
    const cell = europeCell(data, club.i, stage);
    const total = cell.p;
    return met && total >= 0.005 && !data.ties[stage].some((tie) => tie.c.includes(club.i)) ? { club, met, total } : null;
  }).filter(Boolean);
  if (!rows.length) return null;
  const card = europeCard(t('europe.meet'), t('europe.meetNote'), 'eu-card--meet');
  for (const { club, met, total } of rows) {
    const line = el('div', 'eu-meet');
    line.append(europeClub(data, club.i));
    const list = el('ul', 'eu-meet__list');
    for (const [other, p] of met) {
      const item = el('li');
      item.append(el('span', '', data.clubs[other].name), el('b', '', pct(Math.min(1, p / total), 0)));
      list.append(item);
    }
    line.append(list);
    card.append(line);
  }
  return card;
}

/* Every club's chance of every stage, by the one that is open. */
function europeChances(data, stage) {
  if (!data.table[0]?.reach || data.ties.final[0]?.won != null) return null;   // nothing left to have a chance of
  const card = europeCard(t('europe.chances'), t('europe.chancesNote', { runs: num(data.runs) }), 'eu-card--chances');
  const columns = ['r16', 'qf', 'sf', 'final', 'win'];
  const by = stage === 'playoff' ? 'r16' : stage === 'final' ? 'win' : stage;
  const table = el('table', 'eu-table eu-table--chances');
  const tr = el('tr');
  tr.append(el('th', '', t('europe.col.club')), ...columns.map((key) => {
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
  const all = el('button', 'eu-all', t('europe.allClubs'));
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

/* ---------- the page ---------- */

function renderEurope() {
  const root = $('#europe-body');
  if (!root) return;
  const comp = EUROPE_COMPS.includes(state.europeComp) ? state.europeComp : 'cl';
  const switcher = el('div', 'eu-comps');
  switcher.setAttribute('role', 'group');
  switcher.setAttribute('aria-label', t('europe.pickComp'));
  for (const key of EUROPE_COMPS) {
    const button = el('button', 'eu-comps__btn', t(`europe.${key}`));
    button.type = 'button';
    button.setAttribute('aria-pressed', String(key === comp));
    button.addEventListener('click', () => {
      if (key === comp) return;
      state.europeComp = key;
      state.europeStage = null;
      state.europeRound = null;
      track('select_europe', { comp: key });
      render();
    });
    switcher.append(button);
  }
  const page = el('div', 'eu-page');
  page.setAttribute('aria-busy', 'true');
  // What is up stays until the next competition is in, so nothing jumps.
  const before = root.querySelector('.eu-page');
  root.replaceChildren(switcher, before || page);
  before?.classList.add('is-waiting');
  fetchEuropeComp(comp).then((data) => {
    if (state.activeView !== 'europe' || (EUROPE_COMPS.includes(state.europeComp) ? state.europeComp : 'cl') !== comp) return;
    root.replaceChildren(switcher, europePage(data));
  }, () => {
    const note = el('div', 'eu-card');
    const again = el('button', 'eu-all', t('europe.retry'));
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
    const side = el('div', 'eu-side');
    side.append(...[europeRounds(data), europePoints(data)].filter(Boolean));
    const main = el('div', 'eu-main');
    main.append(europeParts(main, data), europeTable(data), side);
    page.append(main);
  } else {
    const card = europeCard(t(`europe.long.${stage}`), [t(`europe.about.${stage}`), europeGuessed(data, stage) ? t('europe.aboutLikely') : ''].join(' ').trim(), 'eu-card--bracket');
    card.append(europeBracket(data, stage, open));
    page.append(card);
    const below = [europeChances(data, stage), europeOpponents(data, stage)].filter(Boolean);
    if (below.length) {
      const row = el('div', `eu-main${below.length > 1 ? '' : ' eu-main--one'}`);
      row.append(...below);
      page.append(row);
    }
  }
  return page;
}

if (typeof module !== 'undefined') {
  module.exports = { europeStage, europeRound, europeCell, europeEnough, europeWindow, europeZone };
}
