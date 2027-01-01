/* ---------- Europe: the Champions League, the Europa League and the Conference League ----------------- */

/* One competition at a time, in its own colour, and one thing at a time: the tabs under its name are the Norwegian clubs, the
   table, the matches round by round, the bracket and the forecast. `europe-<comp>.json` (europe_view.py) may come without
   strengths; then it has no odds, no forecast tab, and everything drawn from them stays out. A match opens a page of its
   own (europe-match.js). The qualifying (`data.qualifying`, with clubs of its own) is the first rounds among the matches; in the
   summer, before the league phase is drawn, it is all there is. */
const EUROPE_COMPS = ['cl', 'el', 'ecl'];
const EUROPE_TABS = ['overview', 'table', 'matches', 'bracket', 'forecast'];
const EUROPE_QUALIFYING = ['q1', 'q2', 'q3', 'qpo'];
const EUROPE_STAGES = ['league', 'playoff', 'r16', 'qf', 'sf', 'final'];
/* The figure a stage's column gives: the chance of playing in it. */
const EUROPE_REACH = { league: null, playoff: 'top24', r16: 'r16', qf: 'qf', sf: 'sf', final: 'final' };
const EUROPE_PLACES = [
  [[1, 2], [15, 16], [17, 18]], [[7, 8], [9, 10], [23, 24]], [[5, 6], [11, 12], [21, 22]], [[3, 4], [13, 14], [19, 20]],
];
const EUROPE_TIES = { playoff: 8, r16: 8, qf: 4, sf: 2, final: 1 };
const EUROPE_ROWS = 16;           // clubs in the forecast before the rest are asked for

const europeFiles = new Map();
function fetchEuropeComp(comp) {
  if (!europeFiles.has(comp)) {
    europeFiles.set(comp, fetch(`/data/europe-${comp}.json`)
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error(`server returned ${response.status}`))))
      .catch((error) => { europeFiles.delete(comp); throw error; }));
  }
  return europeFiles.get(comp);
}

/* UEFA's ranking of the associations (europe_coefficient.py): the same card whichever competition is up, and none without the file. */
let uefaFile = null;
let uefaRanking = null;
function fetchUefa() {
  uefaFile ||= fetch('/data/uefa.json').then((response) => (response.ok ? response.json() : null))
    .catch(() => { uefaFile = null; return null; }).then((ranking) => { uefaRanking = ranking; });
  return uefaFile;
}

/* ---------- what the figures say ---------- */

const europeOurs = (data) => data.clubs.map((club, i) => ({ ...club, i })).filter((club) => club.id);

const europeWinner = (data) => data.clubs[data.ties.final[0]?.won] || null;

const europeHasOdds = (data) => !!data.table[0]?.reach;

const europeQualiTies = (data) => data.qualifying?.ties || [];

/* Before the league phase is drawn there is only the qualifying. */
const europeEarly = (data) => !data.matches.length && !data.done && europeQualiTies(data).length > 0;

/* Where the competition is now: the first stage with something left to play. */
function europeStage(data) {
  if (europeEarly(data)) return 'qualifying';
  if (data.matches.some((match) => !match.score)) return 'league';
  const open = ['playoff', 'r16', 'qf', 'sf', 'final'].find((stage) => {
    const ties = data.ties[stage];
    return !ties.length || ties.some((tie) => tie.won == null);
  });
  return open || 'final';
}

/* Every match of the competition: the league phase, then the ties' legs in the order of the stages. */
const europeEvery = (data) => [...data.matches, ...EUROPE_STAGES.slice(1).flatMap((stage) => data.ties[stage].flatMap((tie) => tie.legs))];

/* The rounds the matches can be read by: the qualifying's, each league round, then each stage that is drawn. As the address names them. */
function europeSteps(data) {
  return [...EUROPE_QUALIFYING.filter((round) => europeQualiTies(data).some((tie) => tie.r === round)),
    ...Array.from({ length: europeEarly(data) ? 0 : data.rounds }, (_, k) => String(k + 1)), ...EUROPE_STAGES.slice(1).filter((stage) => data.ties[stage].some((tie) => tie.legs.length))];
}

/* The one to open on: the first with a match to come, else the last. */
function europeStep(data) {
  const next = [...europeQualiTies(data).flatMap((tie) => tie.legs), ...europeEvery(data)].find((match) => !match.score);
  return next ? String(next.r) : europeSteps(data).at(-1);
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
const europeSeason = (data) => `${data.season}/${String(data.season + 1).slice(2)}`;

/* A chance that is not settled never reads as if it were. */
const europePct = (p) => (p <= 0 ? `0${percentSign()}` : p < 0.005 ? `<1${percentSign()}` : p > 0.995 ? `>99${percentSign()}` : pct(p, 0));

/* The competition a club plays in now, or the one it was last in. */
function europeHome(all, clubId) {
  const mine = (all?.matches || []).filter((match) => [match.home_id, match.away_id].map(String).includes(String(clubId)));
  return all?.clubs?.find((club) => String(club.id) === String(clubId))?.comp || mine.at(-1)?.comp.replace(/q$/, '') || 'cl';
}

/* ---------- the pieces ---------- */

/* A club from the qualifying may have no crest here: its room is kept, so the names stay in line. */
function europeCrest(club) {
  const crest = teamLogo(club.id || club.crest, club.name, true) || el('span', 'team-logo is-missing');
  crest.setAttribute('aria-hidden', 'true');
  crest.removeAttribute('title');
  return crest;
}

/* A club by its crest and name. Ours leads to its page, but not from a row that leads somewhere itself. */
function europeClub(data, i, { link = false, className = '' } = {}) {
  const club = data.clubs[i];
  const press = link && club.id;
  const node = el(press ? 'button' : 'span', `eu-club${club.id ? ' is-ours' : ''} ${className}`.trim());
  if (press) {
    node.type = 'button';
    node.addEventListener('click', () => openTeamView(club.id, club.name));
  }
  const name = el('span', 'eu-club__name');
  name.append(el('span', 'eu-club__full', club.name));
  if (club.short) name.append(el('span', 'eu-club__short', club.short));
  name.title = club.name;   // where the room cuts it short
  node.append(europeCrest(club), name);
  return node;
}

/* A chance as the competition's colour, stronger the likelier (the root sets it over 0 with the square root's curve,
   so a tenth is still seen). */
function europeHeat(p, tag = 'td') {
  const cell = el(tag, 'eu-heat', p <= 0 ? '' : p < 0.005 ? '<1' : p >= 0.9995 ? '100' : p >= 0.995 ? '>99' : String(Math.round(p * 100)));
  cell.style.setProperty('--heat', p < 0.005 ? 0 : Math.sqrt(p).toFixed(3));
  if (p < 0.005) cell.classList.add('is-trace');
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

/* One match on a line that opens it: the clubs round the score or the time, its chances or expected goals under them. */
function europeMatch(data, match, under = '') {
  const ours = data.clubs[match.h].id || data.clubs[match.a].id;
  const row = europeMatchLink(data.comp, match.id, `eu-match${match.score ? '' : ' is-open'}${ours ? ' is-ours' : ''}`);
  const mid = el('span', 'eu-match__mid');
  mid.append(el('b', '', match.score ? `${match.score[0]}–${match.score[1]}` : match.time));
  const small = under || (match.xg ? `xG ${num(match.xg[0], 1)}–${num(match.xg[1], 1)}` : '');
  if (small || match.fun) {
    const line = el('span', 'eu-match__sub');
    if (small) line.append(el('small', '', small));
    if (match.fun) line.append(matchRatingBadge(match.fun[match.score ? 1 : 0], match.score ? 'post' : 'pre'));
    mid.append(line);
  }
  const sides = [europeClub(data, match.h, { className: 'eu-match__home' }), europeClub(data, match.a)];
  if (match.score && match.score[0] !== match.score[1]) sides[match.score[0] > match.score[1] ? 1 : 0].classList.add('is-beaten');
  row.append(sides[0], mid, sides[1]);
  if (match.p && !match.score) row.append(europeOdds(match.p));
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

/* ---------- the head: the competition, how far it has come, and the tabs ---------- */

function europeSteppers(data) {
  const now = europeStage(data);
  const stages = data.qualifying ? ['qualifying', ...EUROPE_STAGES] : EUROPE_STAGES;
  const past = stages.indexOf(now);
  const settled = EUROPE_QUALIFYING.filter((round) => europeQualiTies(data).some((tie) => tie.r === round && tie.won != null) && !europeQualiTies(data).some((tie) => tie.r === round && tie.won == null)).length;
  const played = data.matches.filter((match) => match.score).length / 18;
  const finished = !!europeWinner(data);
  const list = el('ol', 'eu-steps');
  list.setAttribute('aria-label', t('europe.stages'));
  stages.forEach((key, k) => {
    const gone = k < past || finished;
    const step = el('li', gone ? 'is-done' : k === past ? 'is-now' : '');
    if (k === past && !finished) step.setAttribute('aria-current', 'step');
    step.style.setProperty('--gone', gone ? 1 : k !== past ? 0 : key === 'league' ? played / data.rounds : key === 'qualifying' ? settled / EUROPE_QUALIFYING.length : 0);
    const when = key === 'league' && k === past && !gone ? t('europe.roundOf', { n: Math.floor(played), of: data.rounds }) : gone ? t('europe.done') : t(`europe.when.${key === 'qualifying' ? europeStep(data) : key}`);
    step.append(el('b', '', t(`europe.stage.${key}`)), el('span', '', when));
    list.append(step);
  });
  return list;
}

function europeHead(data, tabs, tab, pick) {
  const head = el('div', 'match-card match-head eu-head');
  const top = el('div', 'eu-head__top');
  const words = el('div', 'eu-head__words');
  const winner = europeWinner(data);
  words.append(el('h2', 'eu-head__name', t(`europe.${data.comp}`)), el('p', 'eu-head__season', winner ? t('europe.wonBy', { club: winner.name, season: europeSeason(data) }) : europeSeason(data)));
  if (winner) top.append(europeCrest(winner));
  top.append(words, shareButton({ title: () => `${t(`europe.${data.comp}`)} ${europeSeason(data)}` }));
  const bar = el('div', 'team-tabs match-tabs');
  bar.setAttribute('role', 'group');
  bar.setAttribute('aria-label', t('europe.parts'));
  for (const key of tabs) {
    const button = el('button', '', t(`europe.part.${key}`));
    button.type = 'button';
    button.dataset.tab = key;
    button.setAttribute('aria-pressed', String(key === tab));
    button.addEventListener('click', () => {
      if (button.getAttribute('aria-pressed') === 'true') return;
      for (const other of bar.querySelectorAll('button')) other.setAttribute('aria-pressed', String(other === button));
      pick(key);
    });
    bar.append(button);
  }
  const slot = el('div', 'match-tabs-slot');
  slot.append(bar);
  head.append(top, europeSteppers(data), slot);
  return head;
}

/* ---------- the overview: each Norwegian club, then all of them by points ---------- */

/* The places a club can end on: the likeliest, and the first and the last with half a per cent or more. */
function europeLikely(places) {
  const open = places.map((p, k) => [p, k + 1]).filter(([p]) => p >= 0.005);
  return { from: open[0]?.[1], to: open.at(-1)?.[1], best: places.indexOf(Math.max(...places)) + 1 };
}

const EUROPE_ZONES = [['direct', 8], ['playoff', 16], ['out', 12]];

/* Where the league phase ends for a club: a bar per place, the likeliest named, over the three ways it can end and the
   chance of each. */
function europeFinish(data, i) {
  const { places } = data.table[i];
  const { from, to, best } = europeLikely(places);
  const top = places[best - 1];
  const within = (from, to) => places.slice(from, to).reduce((sum, p) => sum + p, 0);
  const chance = { direct: within(0, 8), playoff: within(8, 24), out: within(24) };
  const chart = el('div', 'eu-finish');
  chart.setAttribute('role', 'img');
  chart.setAttribute('aria-label', `${t('europe.placesAria', { from, to, best })} ${EUROPE_ZONES.map(([zone]) => `${t(`europe.end.${zone}`)}: ${europePct(chance[zone])}`).join(', ')}`);
  let place = 0;
  for (const [zone, size] of EUROPE_ZONES) {
    const part = el('div', 'eu-finish__zone');
    part.dataset.zone = zone;
    part.style.flexGrow = size;
    const bars = el('div', 'eu-finish__bars');
    for (let k = 0; k < size; k += 1) {
      place += 1;
      const [at, p] = [place, places[place - 1]];
      const bar = el('span', `eu-finish__bar${at === best ? ' is-best' : ''}`);
      bar.style.setProperty('--h', `${top ? (p / top) * 100 : 0}%`);
      if (at === best) {
        const name = el('b', 'eu-finish__best', `${rankText(at)} · ${europePct(p)}`);
        if (at < 4) name.dataset.edge = 'start';
        if (at > 33) name.dataset.edge = 'end';
        bar.append(name);
      }
      attachTip(bar, () => `<b>${esc(t('europe.place', { n: at }))}</b><br>${esc(europePct(p))}`);
      bars.append(bar);
    }
    const words = el('span', 'eu-finish__words', t(`europe.end.${zone}`));
    words.append(el('b', '', europePct(chance[zone])));
    part.append(bars, words);
    chart.append(part);
  }
  return chart;
}

/* The same places without a forecast (no odds, or the league phase is over): the club on its place. */
function europeTrack(data, i) {
  const { place } = data.table[i];
  const track = el('div', 'eu-track');
  track.setAttribute('role', 'img');
  track.setAttribute('aria-label', `${t('europe.place', { n: place })}: ${t(`europe.zone.${europeZone(place)}`)}`);
  for (const [zone, size] of EUROPE_ZONES) {
    const part = el('span', 'eu-track__zone', t(`europe.end.${zone}`));
    part.dataset.zone = zone;
    part.style.flexGrow = size;
    track.append(part);
  }
  const mark = el('span', 'eu-track__mark');
  mark.style.setProperty('--at', `${((place - 0.5) / 36) * 100}%`);
  mark.append(europeCrest(data.clubs[i]));
  track.append(mark);
  return track;
}

/* A club's matches, side by side: the other club's crest, the result with its own goals first, or the day. Each `one` is
   { comp, id, r, date, time, home, score, other }, the score with the club's own goals first. */
function europeTiles(name, matches) {
  const list = el('ol', 'eu-run');
  for (const one of matches) {
    const { score: goals, home, other } = one;
    const tile = europeMatchLink(one.comp, one.id, 'eu-run__match');
    const result = goals && (goals[0] > goals[1] ? 'w' : goals[0] < goals[1] ? 'l' : 'd');
    tile.append(el('small', '', typeof one.r === 'number' ? t(home ? 'europe.homeShort' : 'europe.awayShort') : t(`europe.short.${one.r}`)),
      europeCrest(other), el('b', result ? `form__chip--${result}` : '', goals ? `${goals[0]}–${goals[1]}` : europeDay(one.date)));
    const [clubs, score] = home ? [[name, other.name], goals] : [[other.name, name], goals && [goals[1], goals[0]]];
    const round = EUROPE_QUALIFYING.includes(one.r) ? `${t(`europe.${one.comp}`)}, ${t(`europe.long.${one.r}`)}. ` : '';
    const words = `${round}${europeDate(one.date)}: ${clubs.join(' – ')} ${score ? `${score[0]}–${score[1]}${one.end ? ` ${t(`europe.after.${one.end}`)}` : ''}` : one.time}`;
    tile.setAttribute('aria-label', words);
    attachTip(tile, () => esc(words));
    const item = el('li');
    item.append(tile);
    list.append(item);
  }
  return list;
}

function europeRun(data, i) {
  return europeTiles(data.clubs[i].name, europeEvery(data).filter((one) => one.h === i || one.a === i).map((match) => {
    const home = match.h === i;
    return { ...match, comp: data.comp, home, other: data.clubs[home ? match.a : match.h], score: match.score && (home ? match.score : [match.score[1], match.score[0]]) };
  }));
}

/* What each way the next match can go does to the club's chance, or nothing without odds. */
function europeWays(lead, tiles) {
  const ways = el('div', 'eu-ways');
  if (lead) ways.append(el('span', 'eu-ways__lead', lead));
  if (tiles.length) {
    const list = el('ul', 'eu-ways__list');
    for (const [name, p, club] of tiles) {
      const tile = el('li');
      const words = el('span', 'eu-ways__way');
      if (club) words.append(europeCrest(club));
      words.append(name);
      tile.append(words, el('b', '', europePct(Math.max(p, 1e-6))));
      list.append(tile);
    }
    ways.append(list);
  }
  return ways;
}

function europeSwingTiles(swing) {
  return ['win', 'draw', 'loss'].filter((key) => swing?.[key]).map((key) => [t(`europe.${key}`), swing[key][0]]);
}

/* What comes next for a club: the match, the draw, or how it ended. */
function europeComing(data, i) {
  const next = europeNext(data, i);
  const box = el('div', 'eu-coming');
  const title = (words) => box.append(el('h3', 'eu-sub', words));
  const tie = next.tie;
  const side = tie?.c.indexOf(i);
  const total = tie?.goals ? t('europe.aggregate', { score: `${tie.goals[side]}–${tie.goals[1 - side]}` }) : '';
  if (next.match) {
    title([t(next.kind === 'tie' ? `europe.long.${next.stage}` : 'europe.nextMatch'), `${europeDate(next.match.date)}`].join(' · '));
    box.append(europeMatch(data, next.match, europeLegNote(data, next.match)));
  }
  if (next.kind === 'match' && data.swing?.[i]) box.append(europeWays(t('europe.onWith'), europeSwingTiles(data.swing[i])));
  else if (next.kind === 'tie') {
    if (!next.match) { title(t(`europe.long.${next.stage}`)); box.append(europeClub(data, tie.c[1 - side])); }
  } else if (next.kind === 'draw') {
    title(t('europe.waits'));
    const { place } = data.table[i];
    const [, high, low] = next.stage === 'playoff' ? EUROPE_PLACES.find((groups) => groups.some((places) => places.includes(place))) : [];
    if (high) {                            // the two clubs the draw can give it, in the words the Overview has
      const line = el('p', 'eu-coming__line');
      const words = t('europe.meets', { a: '|', b: '|' }).split('|');
      (high.includes(place) ? low : high).forEach((other, k) => line.append(words[k], europeClub(data, data.table.findIndex((row) => row.place === other))));
      box.append(line);
    } else box.append(el('b', '', t(`europe.long.${next.stage}`)));
    const met = data.met?.[next.stage]?.[i] || [];
    if (met.length && met.length <= 4) box.append(europeWays(t('europe.onAgainst'), met.map(([other, , through]) => [data.clubs[other].name, through, data.clubs[other]])));
  } else if (next.kind === 'out') {
    title(t('europe.finished'));
    if (next.stage === 'league') box.append(el('b', '', t('europe.outLeague', { n: data.table[i].place })));
    else {
      const line = el('p', 'eu-coming__line');
      line.append(`${t(`europe.long.${next.stage}`)}: ${t('europe.outBy')} `, europeClub(data, tie.c[1 - side]), ` ${total}`);
      box.append(line);
    }
  } else if (next.kind === 'won') { title(t('europe.finished')); box.append(el('b', '', t('europe.stage.win'))); }
  return box;
}

/* The chance of each stage, in the order they are played. */
function europeWay(data, i) {
  const list = el('ol', 'eu-way');
  for (const key of EUROPE_STAGES.slice(1)) {
    const { state: how, p } = europeCell(data, i, key);
    const item = el('li');
    let cell;
    if (how === 'open' && p != null) {
      cell = europeHeat(Math.max(p, 1e-6), 'b');   // no run is not no chance
      cell.append(el('small', '', percentSign()));
    } else {
      cell = el('b', '', how === 'in' ? '✓' : how === 'skip' ? '→' : how === 'out' ? '–' : '·');
      cell.setAttribute('aria-label', t(`europe.state.${how}`));
      cell.title = t(`europe.state.${how}`);
    }
    cell.classList.add('eu-way__cell', `is-${how}`);
    item.append(el('span', '', t(`europe.stage.${key}`)), cell);
    list.append(item);
  }
  return list;
}

function europeOwn(data, club) {
  const row = data.table[club.i];
  const { in: inside, by } = europeLine(data, club.i);
  const card = el('section', 'eu-card eu-own');
  const head = el('div', 'eu-own__head');
  const words = el('div', 'eu-own__words');
  const name = el('h2', 'eu-own__name');
  const open = el('button', '', club.name);
  open.type = 'button';
  open.addEventListener('click', () => openTeamView(club.id, club.name));
  name.append(open);
  const line = data.done ? t(`europe.zone.${europeZone(row.place)}`) : t(by ? (inside ? 'europe.over' : 'europe.under') : (inside ? 'europe.overGoals' : 'europe.underGoals'), { n: by });
  words.append(name, el('p', 'eu-own__line', line));
  const figures = el('dl', 'eu-own__figures');
  for (const [label, value] of [['europe.col.place', rankText(row.place)], ['europe.col.points', num(row.points)]]) {
    const figure = el('div');
    figure.append(el('dt', '', t(label)), el('dd', '', value));
    figures.append(figure);
  }
  head.append(europeCrest(club), words, figures);
  const run = el('div');
  run.append(el('h3', 'eu-sub', t('europe.matches')), europeRun(data, club.i));
  let track = europeTrack(data, club.i);
  if (row.places && !data.done) {
    track = el('div', 'eu-own__finish');
    track.append(el('h3', 'eu-sub', t('europe.finish')), europeFinish(data, club.i));
  }
  card.append(head, track, europeComing(data, club.i));
  if (europeHasOdds(data) || data.ties.playoff.length) {
    const way = el('div');
    way.append(el('h3', 'eu-sub', t(europeHasOdds(data) && !europeWinner(data) ? 'europe.roadOdds' : 'europe.road')), europeWay(data, club.i));
    card.append(way);
  }
  card.append(run);
  const road = data.road?.find((one) => one.id === club.id);
  if (road) card.append(europeRoad(road));
  return card;
}

/* The qualifying matches a Norwegian club has played, in any of the three competitions. */
function europeRoad(road) {
  const box = el('div');
  box.append(el('h3', 'eu-sub', t('europe.stage.qualifying')), europeTiles(road.name, road.matches));
  return box;
}

/* A Norwegian club that is not in the league phase: still in the qualifying, or knocked out of it. */
function europeRoadCard(data, road) {
  const card = el('section', 'eu-card eu-own eu-own--road');
  const head = el('div', 'eu-own__head');
  const words = el('div', 'eu-own__words');
  const name = el('h2', 'eu-own__name');
  const open = el('button', '', road.name);
  open.type = 'button';
  open.addEventListener('click', () => openTeamView(road.id, road.name));
  name.append(open);
  words.append(name, el('p', 'eu-own__line', europeWaits(road)));
  head.append(europeCrest(road), words);
  card.append(head);
  const quali = { comp: data.comp, clubs: data.qualifying?.clubs || [] };
  const tie = europeQualiTies(data).find((one) => one.won == null && one.c.some((i) => quali.clubs[i].id === road.id));
  const next = tie?.legs.find((leg) => !leg.score);
  if (next) {
    const box = el('div', 'eu-coming');
    box.append(el('h3', 'eu-sub', `${t(`europe.long.${tie.r}`)} · ${europeDate(next.date)}`), europeMatch(quali, next, europeQualiLeg(tie, next)));
    card.append(box);
  }
  card.append(europeRoad(road));
  return card;
}

/* Every club over its points total, so how close it is round the two lines can be seen. */
function europeSpread(data) {
  const card = europeCard(t('europe.spread'), null, 'eu-card--spread', europeLegend());
  const totals = data.table.map((row) => row.points);
  const [low, high] = [Math.min(...totals), Math.max(...totals)];
  const plot = el('ol', 'eu-spread');
  for (let points = low; points <= high; points += 1) {
    const stack = el('li', 'eu-spread__stack');
    stack.style.setProperty('--order', high - points);
    const clubs = data.table.map((row, i) => ({ row, i })).filter(({ row }) => row.points === points);
    stack.setAttribute('aria-label', `${t('europe.points', { n: points })}: ${clubs.map(({ i }) => data.clubs[i].name).join(', ') || '–'}`);
    const holder = el('span', 'eu-spread__clubs');
    for (const { row, i } of clubs) {
      const club = data.clubs[i];
      const mark = el('span', `eu-spread__club${club.id ? ' is-ours' : ''}`);
      mark.dataset.zone = europeZone(row.place);
      mark.append(europeCrest(club));
      attachTip(mark, () => `<b>${esc(club.name)}</b><br>${esc(`${t('europe.place', { n: row.place })}, ${t('europe.points', { n: points })}`)}`);
      holder.append(mark);
    }
    stack.append(holder, el('span', 'eu-spread__points', num(points)));
    plot.append(stack);
  }
  const axis = el('span', 'eu-spread__axis', t('europe.col.points'));
  axis.setAttribute('aria-hidden', 'true');
  card.append(plot, axis);
  return card;
}

/* The players with most goals, and beside them the Norwegian clubs' own. */
function europeScorers(data) {
  if (!data.scorers) return null;
  const card = europeCard(t('europe.scorers'), t('europe.scorersNote'), 'eu-card--scorers');
  const lists = el('div', 'eu-scorers');
  for (const [key, rows] of [['all', data.scorers], ['ours', data.ourScorers]]) {
    if (!rows.length) continue;
    const table = el('table', 'eu-table eu-table--scorers');
    table.append(el('caption', 'eu-sub', t(`europe.scorers.${key}`)));
    const head = el('tr');
    for (const [words, short] of [['europe.col.player', null], ['europe.col.scored', null], ['europe.col.assists', 'europe.col.assistsShort']]) {
      const cell = el('th', '', t(short || words));
      cell.scope = 'col';
      if (short) cell.setAttribute('aria-label', t(words));
      head.append(cell);
    }
    const thead = el('thead');
    thead.append(head);
    const body = el('tbody');
    for (const [name, club, goals, assists] of rows) {
      const line = el('tr', key === 'all' && data.clubs[club].id ? 'is-ours' : '');
      const player = el('th');
      player.scope = 'row';
      const words = el('span', 'eu-scorer');
      words.append(europeCrest(data.clubs[club]), el('b', '', name), el('small', '', data.clubs[club].short || data.clubs[club].name));
      player.append(words);
      line.append(player, el('td', 'eu-table__points', num(goals)), el('td', '', num(assists)));
      body.append(line);
    }
    table.append(thead, body);
    lists.append(table);
  }
  card.append(lists);
  return card;
}

/* ---------- UEFA's ranking: Norway among its neighbours, who earned it, and the seasons that count ---------- */

const uefaSeason = (year) => `${year - 1}/${String(year).slice(2)}`;

/* The ranking round Norway, under a heading for what each step of it gives the Eliteserien, with Norway's chance of ending there. */
function uefaTable(data) {
  const ahead = data.table.some((row) => row.ends != null);
  const table = el('table', 'eu-table eu-table--uefa');
  const columns = [
    ['#', 'europe.col.place', '', (row) => el('td', 'eu-table__place', num(row.rank))],
    [t('uefa.col.country'), null, '', (row) => { const name = el('th', '', t(`country.${row.code}`)); name.scope = 'row'; return name; }],
    [t('uefa.col.left'), 'uefa.col.leftLong', 'is-wide', (row) => el('td', 'is-wide', t('uefa.left', { n: row.left, of: row.clubs }))],
    [uefaSeason(data.season), null, 'is-wide', (row) => el('td', 'is-wide', num(row.seasons.at(-1), 3))],
    [t('europe.col.points'), null, '', (row) => el('td', 'eu-table__points', num(row.total, 3))],
    ...(ahead ? [[t('uefa.col.ends'), 'uefa.col.endsLong', '', (row) => el('td', '', num(row.ends, 1))],
      [t('uefa.col.place'), 'uefa.col.placeLong', '', (row) => el('td', 'eu-table__points', num(row.place))]] : []),
  ];
  const tr = el('tr');
  for (const [text, label, className] of columns) {
    const th = el('th', className, text);
    th.scope = 'col';
    if (label) { th.title = t(label); th.setAttribute('aria-label', t(label)); }
    tr.append(th);
  }
  const thead = el('thead');
  thead.append(tr);
  const body = el('tbody');
  let step = null;
  for (const row of data.table) {
    const at = data.steps.find(([last]) => row.rank <= last);
    if (at && at !== step) {
      step = at;
      const line = el('tr', 'eu-table__zone');
      const cell = el('td');
      const words = el('span', 'eu-uefa__step', t(`uefa.step.${at[0]}`));
      if (at[1] != null) words.append(el('b', '', t('uefa.chance', { p: europePct(at[1]) })));
      cell.colSpan = columns.length;
      cell.append(words);
      line.append(cell);
      body.append(line);
    }
    const line = el('tr', row.code === 'NOR' ? 'is-ours' : '');
    line.append(...columns.map(([, , , cell]) => cell(row)));
    body.append(line);
  }
  table.append(thead, body);
  const part = el('div');
  part.append(table);
  if (ahead) part.append(el('p', 'eu-card__note', t('uefa.ends')));
  return part;
}

/* Norway's place in June: the chance of each, the likeliest in full colour. */
function uefaFinish({ place, places, total, range }) {
  const part = el('div');
  const most = Math.max(...places.map(([, p]) => p));
  const list = el('ol', 'eu-uefa__years');
  for (const [rank, p] of places) {
    const item = el('li', rank === place ? 'is-counted' : '');
    const bar = el('span', 'eu-uefa__year');
    bar.style.setProperty('--share', (p / most).toFixed(3));
    bar.append(el('small', '', europePct(p)));
    item.append(bar, el('b', '', num(rank)));
    item.setAttribute('aria-label', `${t('europe.place', { n: rank })}: ${europePct(p)}`);
    list.append(item);
  }
  part.append(el('h3', 'eu-sub', t('uefa.finish')), list, el('p', 'eu-card__note', t('uefa.finishNote', { total: num(total, 1), from: num(range[0], 1), to: num(range[1], 1) })));
  return part;
}

/* The Norwegian clubs in UEFA's ranking of the clubs, and where each ends in June. */
function uefaRankingOfClubs(data) {
  const ahead = data.ranking.some((row) => row.places);
  const table = el('table', 'eu-table eu-table--uefa');
  table.append(el('caption', 'eu-sub', t('uefa.ranking')));
  const tr = el('tr');
  for (const [text, label] of [['#', 'europe.col.place'], [t('europe.col.club')], [t('europe.col.points')], ...(ahead ? [[t('uefa.col.ends'), 'uefa.col.endsLong'], [t('uefa.col.place'), 'uefa.col.placeLong']] : [])]) {
    const th = el('th', '', text);
    th.scope = 'col';
    if (label) { th.title = t(label); th.setAttribute('aria-label', t(label)); }
    tr.append(th);
  }
  const body = el('tbody');
  for (const row of data.ranking) {
    const line = el('tr');
    const name = el('th');
    name.scope = 'row';
    const club = el('span', 'eu-club');
    if (row.id) club.append(europeCrest(row));
    club.append(el('span', 'eu-club__name', row.name));
    name.append(club);
    line.append(el('td', 'eu-table__place', num(row.rank)), name, el('td', 'eu-table__points', num(row.total, 1)));
    if (ahead) {
      const [from, to] = row.places || [];
      line.append(el('td', '', row.ends == null ? '' : num(row.ends, 1)), el('td', 'eu-table__points', from == null ? '' : from === to ? num(from) : `${from}–${to}`));
    }
    body.append(line);
  }
  const thead = el('thead');
  thead.append(tr);
  table.append(thead, body);
  const part = el('div', 'eu-uefa__ranking');
  part.append(table, el('p', 'eu-card__note', `${ahead ? `${t('uefa.rankingEnds')} ` : ''}${t('uefa.rankingNote', { least: num(data.total / 5, 1) })}`));
  return part;
}

const UEFA_PARTS = ['matches', 'qualifying', 'bonus'];

/* What each Norwegian club has given this season, on one scale. */
function uefaClubs(data) {
  const part = el('div');
  const total = (club) => UEFA_PARTS.reduce((sum, key) => sum + club[key], 0);
  const parts = data.ours.some((club) => club.more) ? [...UEFA_PARTS, 'more'] : UEFA_PARTS;
  const most = Math.max(...data.ours.map((club) => total(club) + (club.more || 0)));
  const legend = el('ul', 'eu-legend');
  for (const key of parts) {
    const item = el('li', '', t(`uefa.part.${key}`));
    item.dataset.part = key;
    legend.append(item);
  }
  const list = el('ul', 'eu-uefa__clubs');
  for (const club of data.ours) {
    const row = el('li');
    const name = el('span', 'eu-club');
    name.append(europeCrest(club), el('span', 'eu-club__name', club.name));
    const bar = el('span', 'eu-uefa__bar');
    for (const key of parts) {
      if (!club[key]) continue;
      const piece = el('span');
      piece.dataset.part = key;
      piece.style.width = `${(club[key] / most) * 100}%`;
      bar.append(piece);
    }
    const words = parts.filter((key) => club[key]).map((key) => `${t(`uefa.part.${key}`)}: ${num(club[key], 1)}`);
    bar.setAttribute('role', 'img');
    bar.setAttribute('aria-label', words.join(', '));
    attachTip(bar, () => words.map(esc).join('<br>'));
    const sum = el('b', '', num(total(club), 1));
    if (club.more) sum.append(el('span', '', ` → ${num(total(club) + club.more, 1)}`));
    row.append(name, bar, sum);
    list.append(row);
  }
  part.append(el('h3', 'eu-sub', t('uefa.clubs', { season: uefaSeason(data.season) })), legend, list,
    el('p', 'eu-card__note', t('uefa.worth', { n: data.clubs, points: num(data.points, 1), sum: num(data.seasons.at(-1), 3), win: num(2 / data.clubs, 2), draw: num(1 / data.clubs, 2) })));
  return part;
}

/* What every season gave and Norway's rank after it: the last five are the ones added together. */
function uefaYears(data) {
  const part = el('div');
  const years = Object.entries(data.history).map(([year, [rank, points]]) => ({ year: Number(year), rank, points }));
  const most = Math.max(...years.map((one) => one.points));
  const list = el('ol', 'eu-uefa__years');
  for (const { year, rank, points } of years) {
    const item = el('li', year > data.season - 5 ? 'is-counted' : '');
    const bar = el('span', 'eu-uefa__year');
    bar.style.setProperty('--share', (points / most).toFixed(3));
    bar.append(el('small', '', num(points, 1)));
    item.append(bar, el('b', '', num(rank)));
    item.setAttribute('aria-label', t('uefa.yearAria', { season: uefaSeason(year), points: num(points, 3), rank }));
    attachTip(item, () => `<b>${esc(uefaSeason(year))}</b><br>${esc(t('uefa.yearTip', { points: num(points, 3), rank }))}`);
    list.append(item);
  }
  const ends = el('div', 'eu-uefa__ends');
  ends.append(el('span', '', uefaSeason(years[0].year)), el('span', '', uefaSeason(data.season)));
  part.append(el('h3', 'eu-sub', t('uefa.years')), list, ends);
  const { rank, behind, by } = data.next;
  part.append(el('p', 'eu-card__note', t(behind ? 'uefa.next' : 'uefa.nextFirst', { season: uefaSeason(data.season - 4), rank, country: behind && t(`country.${behind}`), by: num(by || 0, 1) })));
  return part;
}

function uefaCard(data) {
  if (!data) return null;
  const ends = data.finish?.place;
  const card = europeCard(t(!ends ? 'uefa.title' : ends === data.rank ? 'uefa.titleStays' : 'uefa.titleMoves', { rank: data.rank, ends }), t('uefa.note', { season: data.season, when: uefaSeason(data.season + 2) }), 'eu-card--uefa');
  const side = el('div', 'eu-uefa__side');
  if (data.finish) side.append(uefaFinish(data.finish));
  if (data.ours?.length) side.append(uefaClubs(data));
  side.append(uefaYears(data));
  const main = el('div', 'eu-uefa');
  const lists = el('div', 'eu-uefa__side');
  lists.append(uefaTable(data));
  if (data.ranking?.length) lists.append(uefaRankingOfClubs(data));
  main.append(lists, side);
  card.append(main);
  return card;
}

function europeOverview(data) {
  const cards = [...europeOurs(data).map((club) => europeOwn(data, club)), ...(data.road || []).filter((road) => road.now).map((road) => europeRoadCard(data, road))];
  const own = el('div', `eu-owns${cards.length > 1 ? '' : ' eu-owns--one'}`);
  own.append(...cards);
  if (!data.table.length) return [own, uefaCard(uefaRanking)];
  // Where the odds have a view of their own, how they are worked out is told there.
  return [own, uefaCard(uefaRanking), data.done ? null : europeSpread(data), europeScorers(data), data.runs && !europeHasOdds(data) ? europeHow(data) : null];
}

/* ---------- the table ---------- */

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

function europeTable(data) {
  const odds = europeHasOdds(data) && !data.done;
  const card = europeCard(t('europe.table'), t('europe.tableNote'), 'eu-card--table', odds ? europeLegend() : null);
  const form = formByTeam(data.matches.filter((match) => match.score)
    .map((match) => ({ date: `${match.date} ${match.time}`, home: match.h, away: match.a, home_goals: match.score[0], away_goals: match.score[1] })));
  const table = el('table', 'eu-table');
  // [heading, its full name, class, cell]
  const columns = [
    ['#', 'europe.col.place', '', (row) => el('td', 'eu-table__place', num(row.place))],
    [t('europe.col.club'), null, '', null],
    [t('europe.col.playedShort'), 'europe.col.played', 'is-wide', (row) => el('td', 'is-wide', num(row.played))],
    ...[['wonShort', 'won'], ['drawnShort', 'drawn'], ['lostShort', 'lost']].map(([short, key]) => [t(`europe.col.${short}`), `europe.col.${key}`, 'is-wide', (row) => el('td', 'is-wide', num(row[key]))]),
    [t('europe.col.goalsShort'), 'europe.col.goals', 'is-wide', (row) => el('td', 'is-wide', `${row.gf}–${row.ga}`)],
    ['+/−', 'europe.col.diff', '', (row) => el('td', gdTone(row.gf - row.ga).trim(), signed(row.gf - row.ga))],
    [t('europe.col.pointsShort'), 'europe.col.points', '', (row) => el('td', 'eu-table__points', num(row.points))],
    [t('europe.col.form'), null, `eu-table__form${odds ? ' is-wide' : ''}`, (row, i) => {
      const cell = el('td', `eu-table__form${odds ? ' is-wide' : ''}`);
      cell.append(formChipsEl(form[i]));
      return cell;
    }],
    ...(data.done ? [] : [[t('europe.col.next'), 'europe.col.nextLong', 'eu-table__next is-wide', (row, i) => {
      const cell = el('td', 'eu-table__next is-wide');
      const { match } = europeNext(data, i);
      if (match) {
        const other = data.clubs[match.h === i ? match.a : match.h];
        const words = `${europeDate(match.date)}: ${data.clubs[match.h].name} – ${data.clubs[match.a].name}`;
        const link = europeMatchLink(data.comp, match.id, 'eu-table__opponent');
        link.setAttribute('aria-label', words);
        link.append(europeCrest(other));
        link.addEventListener('click', (event) => event.stopPropagation());
        attachTip(link, () => esc(words));
        cell.append(link);
      }
      return cell;
    }]]),
    ...(odds ? [[t('europe.col.ends'), 'europe.col.endsLong', 'eu-table__ends', (row) => {
      const cell = el('td', 'eu-table__ends');
      cell.append(europeEnds(row));
      return cell;
    }]] : []),
  ];
  const tr = el('tr');
  for (const [text, label, className] of columns) {
    const th = el('th', className, text);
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
      cell.colSpan = columns.length;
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
    more.append(europeClub(data, i), uiIcon('chevron-down', 12));
    club.append(more);
    line.append(...columns.map(([, , , cell]) => (cell ? cell(row, i) : club)));
    line.addEventListener('click', () => {
      const open = more.getAttribute('aria-expanded') !== 'true';
      more.setAttribute('aria-expanded', String(open));
      if (open) line.after(europeClubRow(data, i, columns.length));
      else line.nextElementSibling?.remove();
    });
    body.append(line);
  });
  table.append(thead, body);
  // Thirty-six rows on a phone: a press to each of ours.
  const jump = el('div', 'eu-jump');
  for (const club of europeOurs(data)) {
    const button = el('button');
    button.type = 'button';
    button.append(europeCrest(club), club.name, el('b', '', rankText(data.table[club.i].place)));
    button.addEventListener('click', () => {
      const line = body.querySelectorAll('tr[data-zone]')[club.i];
      line.classList.remove('is-found');
      line.scrollIntoView({ block: 'center', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
      requestAnimationFrame(() => line.classList.add('is-found'));
      line.querySelector('.eu-table__open').focus({ preventScroll: true });
    });
    jump.append(button);
  }
  card.append(jump, table);
  return card;
}

/* A club opened in the table: its matches, and where it can end. */
function europeClubRow(data, i, span) {
  const line = el('tr', 'eu-table__detail');
  const cell = el('td');
  cell.colSpan = span;
  const row = data.table[i];
  const box = el('div', 'eu-detail');
  const run = el('div');
  run.append(el('h3', 'eu-sub', t('europe.matches')), europeRun(data, i));
  box.append(run);
  if (row.places && !data.done) {
    const { from, to } = europeLikely(row.places);
    const left = el('div', 'eu-detail__places');
    left.append(el('h3', 'eu-sub', t('europe.places')), europeFinish(data, i),
      el('p', 'eu-detail__line', t('europe.expects', { n: num(row.xpts, 1), from, to })));
    box.append(left);
  }
  cell.append(box);
  line.append(cell);
  return line;
}

/* ---------- the matches, a round at a time ---------- */

const europeStepName = (step) => (/^\d+$/.test(step) ? t('europe.round', { n: step }) : t(`europe.long.${step}`));

/* The site's pager over every round, those played and those to come, and the drawn stages after them; its middle names them all. */
function europeRounds(data) {
  const card = el('section', 'eu-card eu-card--matches');
  const steps = europeSteps(data);
  const now = europeStep(data);
  const draw = (step, focus = null) => {
    const at = steps.indexOf(step);
    const go = (to) => (to < 0 || to >= steps.length ? null : () => {
      state.europeRound = steps[to];
      europeKeep();
      draw(steps[to], to < at ? 0 : 1);
    });
    const label = (one) => europeStepName(one) + (one === now ? ` · ${t([...europeQualiTies(data).flatMap((tie) => tie.legs), ...europeEvery(data)].some((match) => !match.score) ? 'europe.nextRound' : 'europe.lastRound')}` : '');
    const pager = pageNav(label(step), go(at - 1), go(at + 1));
    const middle = el('button', 'played-nav__label played-nav__pick');
    middle.type = 'button';
    middle.setAttribute('aria-label', `${t('europe.pickRound')}: ${label(step)}`);
    middle.append(el('span', 'played-nav__pick-text', label(step)));
    middle.addEventListener('click', () => openPickMenu(middle, { label: t('europe.pickRound'), value: step,
      options: steps.map((one) => ({ value: one, text: label(one) })), onPick: (one) => go(steps.indexOf(one))() }));
    pager.querySelector('.played-nav__label').replaceWith(middle);
    const nav = el('div', 'matches-bar__nav eu-pager');
    nav.append(pager);
    if (EUROPE_QUALIFYING.includes(step)) card.replaceChildren(nav, europeQualiRound(data, step));
    const rows = europeEvery(data).filter((match) => String(match.r) === step);
    const ours = (match) => (data.clubs[match.h].id || data.clubs[match.a].id ? 0 : 1);
    const days = [...new Set(rows.map((match) => match.date))].sort().map((day, n) => {
      const group = el('div', 'eu-day');
      const list = el('div', 'eu-day__list');
      const matches = rows.filter((match) => match.date === day).sort((a, b) => ours(a) - ours(b) || a.time.localeCompare(b.time));
      list.append(...matches.map((match) => europeMatch(data, match, europeLegNote(data, match))));
      const head = el('div', 'eu-day__head');
      head.append(el('h3', 'eu-sub', europeDate(day)));
      // What the coloured figures are, said once.
      if (!n && rows.some((match) => match.fun)) head.append(el('span', 'eu-day__note', `${t('matches.metric.rating')} · 1–10`));
      group.append(head, list);
      return group;
    });
    if (rows.length) card.replaceChildren(nav, ...days);
    // The pager is drawn anew under the reader's finger.
    if (focus != null) {
      const buttons = [...pager.querySelectorAll('.played-nav__btn')];
      (buttons[focus].disabled ? buttons[1 - focus] : buttons[focus]).focus({ preventScroll: true });
    }
  };
  draw(steps.includes(state.europeRound) ? state.europeRound : now);
  return card;
}

/* ---------- the qualifying, a round of ties at a time ---------- */

/* Which leg of its tie a match is, or under the second the total, its own home side first. */
function europeQualiLeg(tie, match) {
  const leg = tie.legs.indexOf(match);
  if (!leg || !tie.goals) return t(`europe.leg${leg + 1}`);
  const goals = match.h === tie.c[0] ? tie.goals : [tie.goals[1], tie.goals[0]];
  return t('europe.aggregate', { score: `${goals[0]}–${goals[1]}` });
}

/* What a tie's line says between the two clubs: the total over its matches, the first club's goals first in both, or the day. */
function europeTieFigures(tie) {
  const next = tie.legs.find((leg) => !leg.score);
  if (!tie.goals) return { main: europeDay(next.date), under: next.time };
  const legs = tie.legs.filter((leg) => leg.score).map((leg) => (leg.h === tie.c[0] ? leg.score : [leg.score[1], leg.score[0]]).join('–'));
  if (next) legs.push(europeDay(next.date));
  return { main: tie.goals.join('–'), under: `${legs.join(', ')}${tie.end ? ` ${t(`europe.afterShort.${tie.end}`)}` : ''}` };
}

/* A tie on a line, the club at home in the second match first. It opens its next match, or the one that settled it. */
function europeQualiTie(data, tie) {
  const quali = { comp: data.comp, clubs: data.qualifying.clubs };
  const match = tie.legs.find((leg) => !leg.score) || tie.legs.at(-1);
  const [first, second] = tie.c.map((i) => quali.clubs[i]);
  const row = europeMatchLink(data.comp, match.id, `eu-match${tie.goals ? '' : ' is-open'}${first.id || second.id ? ' is-ours' : ''}`);
  const { main, under } = europeTieFigures(tie);
  const mid = el('span', 'eu-match__mid');
  mid.append(el('b', '', main), el('small', '', under));
  const sides = [europeClub(quali, tie.c[0], { className: 'eu-match__home' }), europeClub(quali, tie.c[1])];
  if (tie.won != null) sides[tie.won === tie.c[0] ? 1 : 0].classList.add('is-beaten');
  row.append(sides[0], mid, sides[1]);
  const odds = !match.score && match.p;                   // the next match's, the club on the left first
  if (odds) row.append(europeOdds(match.h === tie.c[0] ? odds : [...odds].reverse()));
  row.setAttribute('aria-label', [`${first.name} – ${second.name}${tie.goals ? ` ${t('europe.aggregate', { score: main })}` : ''}`,
    ...tie.legs.map((leg) => `${europeDate(leg.date)}: ${quali.clubs[leg.h].name} ${leg.score ? leg.score.join('–') : leg.time} ${quali.clubs[leg.a].name}`),
    odds ? t('europe.oddsAria', { home: pct(odds[0], 0), draw: pct(odds[1], 0), away: pct(odds[2], 0) }) : '',
    tie.won != null ? t('europe.through', { club: quali.clubs[tie.won].name }) : ''].filter(Boolean).join('. '));
  return row;
}

function europeQualiRound(data, step) {
  const { clubs } = data.qualifying;
  const ours = (tie) => (tie.c.some((i) => clubs[i].id) ? 0 : 1);
  const when = (leg) => `${leg.date} ${leg.time}`;
  const ties = europeQualiTies(data).filter((tie) => tie.r === step).sort((a, b) => ours(a) - ours(b) || when(a.legs[0]).localeCompare(when(b.legs[0])));
  const days = ties.flatMap((tie) => tie.legs.map((leg) => leg.date)).sort();
  const box = el('div', 'eu-day');
  const head = el('div', 'eu-day__head');
  head.append(el('h3', 'eu-sub', days[0] === days.at(-1) ? europeDate(days[0]) : `${europeDate(days[0])} – ${europeDate(days.at(-1))}`));
  const notes = [ties.some((tie) => tie.goals) && t('europe.tiesNote'), ties.some((tie) => tie.legs.some((leg) => leg.p && !leg.score)) && t('europe.tiesOdds')].filter(Boolean);
  if (notes.length) head.append(el('span', 'eu-day__note', notes.join(' · ')));
  const list = el('div', 'eu-day__list');
  list.append(...ties.map((tie) => europeQualiTie(data, tie)));
  box.append(head, list);
  return box;
}

/* Under a knockout match: which leg it is, or under the second the total, its own home side first. */
function europeLegNote(data, match) {
  if (typeof match.r === 'number' || match.r === 'final') return '';
  const tie = data.ties[match.r].find((one) => one.legs.includes(match));
  const leg = tie.legs.indexOf(match);
  if (!leg || !tie.goals) return t(`europe.leg${leg + 1}`);
  const goals = match.h === tie.c[0] ? tie.goals : [tie.goals[1], tie.goals[0]];
  return t('europe.aggregate', { score: `${goals[0]}–${goals[1]}` });
}

/* ---------- the bracket ---------- */

/* Where each tie stands: its half of the tree and its place there from the top, as UEFA has fixed the places. Two ties share a
   part (the clubs from 15 and 16 against 17 and 18), one in each half. Which is which the draw says (`half`), or who meets whom
   later; until then they stand as listed. -> { stage: [[tie or null, ...] for each half] } */
function europeSeats(data) {
  const seats = {};
  let above = null;
  for (const stage of ['sf', 'qf', 'r16', 'playoff']) {
    const parts = EUROPE_TIES[stage] / 2;
    const halves = [Array(parts).fill(null), Array(parts).fill(null)];
    const meets = (tie) => (above || []).findIndex((half) => half.some((next) => next && tie.c.some((club) => next.c.includes(club))));
    for (let part = 0; part < parts; part += 1) {
      const ties = data.ties[stage].filter((tie) => (parts === 1 ? true : tie.path === part)).slice(0, 2);
      const known = ties.map((tie) => tie.half ?? meets(tie));
      ties.forEach((tie, k) => {
        let half = known[k] >= 0 ? known[k] : known[1 - k] >= 0 ? 1 - known[1 - k] : k;
        if (halves[half][part]) half = 1 - half;
        halves[half][part] = tie;
      });
    }
    seats[stage] = halves;
    above = halves;
  }
  return seats;
}

/* Whether the two halves can be told apart. Until the last 16 is drawn they are set up alike, and the tree is drawn as one. */
const europeHalved = (data) => data.ties.qf.length > 0 || data.ties.r16.some((tie) => tie.half != null);

/* Who can stand on the two sides of a seat without a tie: the clubs on the places that lead to it, those of the tie before it,
   or the likeliest. `half` null: the seat stands for the same one in both halves.
   -> [{ places, clubs: [index], chances: [[index, p], ...] or null }] */
function europeSides(data, seats, stage, half, part) {
  const table = (places) => ({ places, clubs: places.map((place) => data.table.findIndex((row) => row.place === place)) });
  // The chances are for both halves together; a club drawn into one of them stands in that one alone.
  const here = (club) => half == null || seats.r16[half].some((tie) => tie?.c.includes(club));
  const spot = (k) => data.spots?.[stage]?.[part]?.[k]?.filter(([club, p]) => p >= 0.005 && here(club)) || null;
  const from = (before, seat, k) => {
    const ties = (half == null ? [0, 1] : [half]).map((side) => seats[before][side][seat]).filter(Boolean);
    const won = ties.map((tie) => tie.won).filter((club) => club != null);
    if (half != null && ties.length) return { clubs: won.length ? won : ties[0].c, chances: null };
    if (won.length === 2 || !spot(k)) return { clubs: won, chances: null };
    return { clubs: spot(k).slice(0, 2).map(([club]) => club), chances: spot(k), likely: true };
  };
  if (stage === 'playoff') return [1, 2].map((k) => ({ ...table(EUROPE_PLACES[part][k]), chances: data.done ? null : spot(k - 1) }));
  if (stage === 'r16') return [{ ...table(EUROPE_PLACES[part][0]), chances: data.done ? null : spot(0) }, from('playoff', part, 1)];
  const before = EUROPE_STAGES[EUROPE_STAGES.indexOf(stage) - 1];
  return stage === 'sf' ? [from(before, 0, 0), from(before, 1, 1)] : [from(before, part * 2, 0), from(before, part * 2 + 1, 1)];
}

/* A club's line in the tree. The narrow tree shows the crest and the figure alone (europe.css). */
function europeLeaf(data, i, { place = null, figure = null, strong = false } = {}) {
  const club = data.clubs[i];
  const line = el('span', `eu-leaf${club.id ? ' is-ours' : ''}`);
  if (place != null) line.append(el('span', 'eu-leaf__place', num(place)));
  line.append(europeCrest(club), el('span', 'eu-leaf__name', club.short || club.name));
  if (figure != null) line.append(el(strong ? 'b' : 'span', 'eu-leaf__figure', figure));
  return line;
}

const europeNames = (data, clubs) => clubs.map((i) => data.clubs[i].name).join(` ${t('europe.or')} `);

/* A seat before its tie is known: both sides with everyone who can stand there. A press or a hover names them. */
function europeOpenSeat(data, seats, stage, half, part) {
  const sides = europeSides(data, seats, stage, half, part);
  const tile = el('button', 'eu-tile is-open');
  tile.type = 'button';
  const words = sides.map((side) => {
    const who = side.places ? t('europe.placesOf', { a: side.places[0], b: side.places[1] }) : t(`europe.winnerOf.${stage}`);
    if (side.chances?.length) return [who, side.chances.map(([club, p]) => `${data.clubs[club].name} ${europePct(p)}`)];
    return [who, side.clubs.map((club, k) => (side.places ? `${rankText(side.places[k])} ${data.clubs[club].name}` : data.clubs[club].name))];
  });
  for (const side of sides) {
    const box = el('span', `eu-side${side.likely ? ' is-likely' : ''}`);
    if (half == null && side !== sides[0]) box.append(el('span', 'eu-side__against', t('europe.against')));
    if (side.places) box.append(el('span', 'eu-side__places', `${side.places[0]}/${side.places[1]}`));
    if (side.clubs.length) {
      const chance = (club) => (half == null && side.likely ? europePct(side.chances.find(([one]) => one === club)[1]) : null);
      side.clubs.forEach((club, k) => box.append(europeLeaf(data, club, { place: side.places?.[k], figure: chance(club) })));
    } else {
      const wait = el('span', 'eu-leaf eu-leaf--wait');
      if (stage === 'r16') wait.append(el('span', 'eu-leaf__name', t('europe.winner')));   // from here on the lines say it
      box.append(wait);
    }
    tile.append(box);
  }
  if (tile.querySelector('.is-ours')) tile.classList.add('is-ours');
  if (!sides.some((side) => side.clubs.length)) tile.classList.add('is-empty');
  tile.setAttribute('aria-label', `${t(`europe.long.${stage}`)}. ${words.map(([who, names]) => `${who}: ${names.join(', ') || t('europe.notDrawn')}`).join('. ')}`);
  attachTip(tile, () => words.map(([who, names]) => `<b>${esc(who)}</b><br>${names.map(esc).join('<br>') || esc(t('europe.notDrawn'))}`).join('<br>'));
  return tile;
}

/* A tie opens its next match, or the one that settled it. */
function europeTie(data, tie, stage) {
  const next = tie.legs.find((leg) => !leg.score);
  const tile = europeMatchLink(data.comp, (next || tie.legs.at(-1))?.id, `eu-tile${tie.won != null ? ' is-done' : ''}`);
  const chance = tie.won == null && tie.p != null ? [tie.p, 1 - tie.p] : null;
  tie.c.forEach((club, k) => {
    const side = el('span', `eu-side${tie.won === club ? ' is-through' : tie.won != null ? ' is-gone' : ''}`);
    side.append(europeLeaf(data, club, { figure: tie.goals ? num(tie.goals[k]) : chance ? europePct(chance[k]) : null, strong: !!tie.goals }));
    tile.append(side);
  });
  // Level after both legs with a winner: extra time or penalties settled it, and the list does not say which.
  const settled = tie.won != null && tie.goals && tie.goals[0] === tie.goals[1];
  if (next) tile.append(el('span', 'eu-tile__note', europeDay(next.date)));
  else if (settled) tile.append(el('span', 'eu-tile__note', t('europe.extra')));
  if (tile.querySelector('.is-ours')) tile.classList.add('is-ours');
  const score = tie.goals ? ` ${tie.goals[0]}–${tie.goals[1]}` : '';
  const words = [t(`europe.long.${stage}`), `${data.clubs[tie.c[0]].name} – ${data.clubs[tie.c[1]].name}${score}`,
    chance ? `${t('europe.on')}: ${data.clubs[tie.c[0]].name} ${europePct(chance[0])}, ${data.clubs[tie.c[1]].name} ${europePct(chance[1])}` : '',
    ...tie.legs.map((leg) => `${europeDate(leg.date)}: ${data.clubs[leg.h].name} ${leg.score ? `${leg.score[0]}–${leg.score[1]}` : leg.time} ${data.clubs[leg.a].name}`),
    settled ? t('europe.penalties') : ''].filter(Boolean);
  tile.setAttribute('aria-label', words.join('. '));
  attachTip(tile, () => `<b>${esc(words[1])}</b><br>${words.slice(2).map(esc).join('<br>')}`);
  return tile;
}

/* The final, in the middle of the tree: the two clubs, or who can win it all. A seat like the others, only larger. */
function europeFinal(data, seats) {
  const box = el('div', 'eu-final');
  const [tie] = data.ties.final;
  const head = el('h3', 'eu-final__name', t('europe.stage.final'));
  head.append(el('small', '', tie ? europeDate(tie.legs[0].date) : t('europe.when.final')));
  box.append(head);
  if (europeWinner(data)) box.classList.add('is-won');
  box.append(tie ? europeTie(data, tie, 'final') : europeOpenFinal(data, seats));
  return box;
}

/* The final before its clubs are known: who can win it all, or without odds the finalists there are. */
function europeOpenFinal(data, seats) {
  const tile = el('div', 'eu-tile');
  if (europeHasOdds(data)) {
    const list = el('ol', 'eu-final__list');
    const likely = data.table.map((row, i) => [i, row.reach?.win || 0]).sort((a, b) => b[1] - a[1]).slice(0, 3);
    for (const [club, p] of likely) { const item = el('li'); item.append(europeLeaf(data, club, { figure: europePct(p), strong: true })); list.append(item); }
    tile.append(el('span', 'eu-final__lead', t('europe.winChance')), list);
  } else {
    for (const half of [0, 1]) {
      const side = el('span', 'eu-side');
      const won = seats.sf[half][0]?.won;
      side.append(won != null ? europeLeaf(data, won) : el('span', 'eu-leaf eu-leaf--wait'));
      tile.append(side);
    }
    if (!tile.querySelector('.team-logo')) tile.classList.add('is-empty');
  }
  return tile;
}

/* What the places mean for each Norwegian club, in words: whom it meets first, and whom the winner meets. */
function europePaths(data) {
  if (data.ties.playoff.length) return null;               // the tree itself has them now
  const list = el('ul', 'eu-paths');
  const at = (place) => data.table.findIndex((row) => row.place === place);
  for (const club of europeOurs(data)) {
    const { place } = data.table[club.i];
    const item = el('li', 'eu-paths__club');
    const words = el('span', 'eu-paths__words');
    const part = EUROPE_PLACES.find((groups) => groups.some((places) => places.includes(place)));
    const seeds = part && europeNames(data, part[0].map(at));
    let text;
    if (!part) {
      const { by } = europeLine(data, club.i);
      text = data.done ? t('europe.path.gone', { n: place }) : t(by ? 'europe.path.out' : 'europe.path.outGoals', { n: place, by });
    } else if (part[0].includes(place)) text = t('europe.path.direct', { n: place });
    else text = t('europe.path.playoff', { n: place, a: europeNames(data, part[part[1].includes(place) ? 2 : 1].map(at)), b: seeds });
    words.append(el('b', '', club.name), text);
    item.append(europeCrest(club), words);
    list.append(item);
  }
  return list.children.length ? list : null;
}

/* The whole tree at once. Until the last 16 is drawn the two halves are alike, so it is one half that runs to the final, each
   seat with everyone who can be drawn there (or both ties, once the play-offs are drawn); after it, two halves that meet in
   the final. It lies down on a wide screen and stands on a phone. */
function europeBracket(data) {
  const seats = europeSeats(data);
  const drawn = europeHalved(data);
  const note = [drawn ? '' : t(data.ties.playoff.length ? 'europe.aboutHalves' : data.done ? 'europe.aboutPlaces' : 'europe.aboutNow'),
    data.spots && !data.ties.final.length ? t(drawn ? 'europe.aboutLikely' : 'europe.aboutLikelyChance') : ''].filter(Boolean).join(' ');
  const card = europeCard(t('europe.road'), note, 'eu-card--bracket');
  const paths = europePaths(data);
  if (paths) card.append(paths);
  const tree = el('div', `eu-tree ${drawn ? 'eu-tree--two' : 'eu-tree--one'}`);
  for (const half of drawn ? [0, 1] : [null]) {
    const side = el('section', 'eu-half');
    side.dataset.half = half ? 'b' : 'a';
    side.setAttribute('aria-label', drawn ? t('europe.half', { n: half + 1 }) : t('europe.eitherHalf'));
    for (const stage of ['playoff', 'r16', 'qf', 'sf', ...(drawn ? [] : ['final'])]) {
      const round = el('div', 'eu-round');
      round.dataset.stage = stage;
      const name = el('h3', 'eu-round__name', t(`europe.stage.${stage}`));
      name.append(el('small', '', t(`europe.when.${stage}`)));
      const list = el('ol', 'eu-round__seats');
      if (stage === 'final') {
        const seat = el('li', 'eu-seat');
        const box = el('div', 'eu-final');
        box.append(europeOpenFinal(data, seats), el('p', 'eu-final__other', t('europe.otherHalf')));
        seat.append(box);
        list.append(seat);
      } else seats[stage][half ?? 0].forEach((tie, part) => {
        const ties = (drawn ? [tie] : [tie, seats[stage][1][part]]).filter(Boolean);
        const seat = el('li', 'eu-seat');
        const tiles = ties.map((one) => europeTie(data, one, stage));
        if (tiles.length > 1) { const pair = el('div', 'eu-pair'); pair.append(...tiles); seat.append(pair); }
        else seat.append(tiles[0] || europeOpenSeat(data, seats, stage, half, part));
        list.append(seat);
      });
      round.append(name, list);
      side.append(round);
    }
    tree.append(side);
    if (half === 0) tree.append(europeFinal(data, seats));
  }
  const how = el('details', 'eu-how');
  const rules = el('ul', 'eu-how__list');
  for (const stage of EUROPE_STAGES.slice(1)) {
    const rule = el('li', '', t(`europe.about.${stage}`));
    rule.prepend(el('b', '', `${t(`europe.long.${stage}`)}: `));
    rules.append(rule);
  }
  how.append(el('summary', '', t('europe.rules')), rules);
  if (tree.querySelector('.is-open')) card.append(el('p', 'eu-tree__hint', t('europe.pressSeat')));
  card.append(tree, how);
  return card;
}

/* ---------- the forecast ---------- */

/* Every club's chance of every stage, the likeliest winner first. */
function europeChances(data) {
  const card = europeCard(t('europe.chances'), t('europe.chancesNote', { runs: num(data.runs) }), 'eu-card--chances');
  const columns = [...(data.done ? [] : ['top24', 'top8']), 'r16', 'qf', 'sf', 'final', 'win'];
  const table = el('table', 'eu-table eu-table--chances');
  const tr = el('tr');
  const first = el('th', '', t('europe.col.club'));
  first.scope = 'col';
  const wide = (key) => (key === 'top24' || key === 'top8' ? 'is-wide' : '');
  tr.append(first, ...columns.map((key) => {
    const th = el('th', wide(key), t(`europe.short.${key}`));
    th.scope = 'col';
    th.title = t(`europe.stage.${key}`);
    if (key === 'win') th.setAttribute('aria-sort', 'descending');
    return th;
  }));
  const thead = el('thead');
  thead.append(tr);
  const body = el('tbody');
  const order = data.table.map((row, i) => i).sort((a, b) => ['win', 'final', 'sf', 'qf', 'r16'].reduce((gap, key) => gap || data.table[b].reach[key] - data.table[a].reach[key], 0));
  const draw = (all) => {
    const shown = all ? order : order.filter((i, k) => k < EUROPE_ROWS || data.clubs[i].id);
    body.replaceChildren(...shown.map((i) => {
      const line = el('tr', data.clubs[i].id ? 'is-ours' : '');
      const club = el('th');
      club.scope = 'row';
      club.append(europeClub(data, i, { link: true }));
      line.append(club, ...columns.map((key) => { const cell = europeHeat(data.table[i].reach[key]); if (wide(key)) cell.classList.add('is-wide'); return cell; }));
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

/* The next stage a Norwegian club can reach: whom it can meet there, and its chance against each. */
function europeOpponents(data) {
  const rows = europeOurs(data).map((club) => {
    const stage = EUROPE_STAGES.slice(1).find((key) => data.met?.[key]?.[club.i] && !data.ties[key].some((tie) => tie.c.includes(club.i)) && europeCell(data, club.i, key).p >= 0.005);
    return stage ? { club, stage, met: data.met[stage][club.i], total: europeCell(data, club.i, stage).p } : null;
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
  for (const { club, stage, met, total } of rows) {
    const body = el('tbody');
    const line = el('tr', 'eu-table__zone');
    const cell = el('td');
    cell.colSpan = 3;
    cell.append(europeClub(data, club.i), el('span', '', t(`europe.long.${stage}`)));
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

function europeForecast(data) {
  const side = el('div', 'eu-column');
  side.append(...[europePoints(data), europeOpponents(data)].filter(Boolean));
  const main = el('div', `eu-main${side.children.length ? '' : ' eu-main--one'}`);
  main.append(europeChances(data));
  if (side.children.length) main.append(side);
  return [main, europeHow(data)];
}

function europeHow(data) {
  const how = el('details', 'eu-how');
  how.append(el('summary', '', t('europe.how')), el('p', '', t('europe.howText', { runs: num(data.runs) })));
  return how;
}

/* ---------- the page ---------- */

/* The competitions, each in its colour with the crests of the Norwegian clubs in it, so a reader sees where to look. */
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
    state.europeRound = null;
    track('select_europe', { comp: key });
    render();
  }, 'eu-comps');
  fetchEurope().then((all) => {
    for (const button of group.querySelectorAll('button')) {
      const clubs = new Map();
      for (const club of all?.clubs || []) if (club.comp === button.dataset.key && club.now !== 'out') clubs.set(club.id, club.name);
      for (const match of all?.matches || []) {
        if (match.comp !== button.dataset.key) continue;
        if (match.home_id) clubs.set(match.home_id, match.home);
        if (match.away_id) clubs.set(match.away_id, match.away);
      }
      const holder = button.querySelector('.eu-comps__crests');
      for (const [id, name] of clubs) {
        const crest = teamLogo(id, name, true);
        if (crest) holder.append(crest);
      }
      if (clubs.size) button.setAttribute('aria-label', `${t(`europe.${button.dataset.key}`)}: ${[...clubs.values()].join(', ')}`);
    }
  });
  return group;
}

function europeSkeleton() {
  const page = el('div', 'eu-page eu-page--wait');
  page.setAttribute('aria-busy', 'true');
  for (const size of ['head', 'body']) page.append(el('div', `eu-wait eu-wait--${size}`));
  return page;
}

const europeComp = () => (EUROPE_COMPS.includes(state.europeComp) ? state.europeComp : 'cl');
/* What the page on screen was drawn from: loads in the background draw every view anew, and that must not shut an opened row. */
let europeDrawn = null;
const europeKey = () => [europeComp(), state.europeTab, state.europeRound, state.europeMatch, currentLang].join('|');
/* A choice inside the page changed what is drawn by itself: the address and the key follow it. */
function europeKeep() {
  const params = new URLSearchParams(window.location.search);
  europeAddress(params);
  window.history.replaceState(entryState(), '', addressWith(params));
  if (europeDrawn) europeDrawn.key = europeKey();
}

/* One failed file, and the way to ask again. */
function europeMissing() {
  const note = el('div', 'eu-card eu-missing');
  const again = el('button', 'eu-more', t('europe.retry'));
  again.type = 'button';
  again.addEventListener('click', () => renderEurope());
  note.append(el('p', '', t('europe.missing')), again);
  return note;
}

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
  const comp = europeComp();
  root.dataset.comp = comp;
  if (state.europeMatch) { renderEuropeMatch(root, comp, state.europeMatch); return; }
  const key = europeKey();
  if (europeDrawn?.key === key && europeDrawn.file === europeFiles.get(comp) && root.querySelector('.eu-page:not(.is-waiting, .eu-page--wait)')) return;
  const held = root.contains(document.activeElement) ? document.activeElement.dataset.key : null;
  const show = (...nodes) => {
    root.replaceChildren(...nodes);
    if (EUROPE_COMPS.includes(held)) root.querySelector(`.eu-comps [data-key="${held}"]`)?.focus({ preventScroll: true });   // drawn anew under the reader's finger
  };
  const switcher = europeComps(comp);
  // What is up stays, dimmed, until the next competition is in, so nothing jumps.
  const before = europeDrawn?.match ? null : root.querySelector('.eu-page');
  before?.classList.add('is-waiting');
  show(switcher, before || europeSkeleton());
  Promise.all([fetchEuropeComp(comp), fetchUefa()]).then(([data]) => {
    if (state.activeView !== 'europe' || state.europeMatch || europeComp() !== comp) return;
    document.documentElement.dataset.static = 'off';
    show(switcher, europePage(data));
    europeDrawn = { key: europeKey(), file: europeFiles.get(comp) };
  }, () => {
    document.documentElement.dataset.static = 'off';
    show(switcher, europeMissing());
  });
}

function europePage(data) {
  const page = el('div', 'eu-page');
  const early = europeEarly(data);
  const has = { overview: !early || !!data.road, table: !early, matches: true, bracket: !early, forecast: europeHasOdds(data) && !europeWinner(data) };
  const tabs = EUROPE_TABS.filter((key) => has[key]);
  const body = el('div', 'eu-body');
  const draw = (tab) => {
    const views = { overview: europeOverview, table: europeTable, matches: europeRounds, bracket: europeBracket, forecast: europeForecast };
    body.dataset.part = tab;
    body.replaceChildren(...[views[tab](data)].flat().filter(Boolean));
  };
  const first = tabs.includes(state.europeTab) ? state.europeTab : tabs[0];
  draw(first);
  page.append(europeHead(data, tabs, first, (tab) => {
    state.europeTab = tab === tabs[0] ? null : tab;
    track('select_europe_tab', { comp: data.comp, tab });
    europeKeep();
    draw(tab);
  }), body);
  return page;
}

if (typeof module !== 'undefined') {
  module.exports = { europeHalved, europeSeats, europeSides, europeStage, europeStep, europeSteps, europeCell, europeNext, europeLine, europeEnough, europeWindow, europeZone, europeHome, europeTieFigures };
}
