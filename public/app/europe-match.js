/* ---------- one European match, on a page of its own ------------------------------------------------- */

/* /europa/kamp/<id>/ for a Norwegian club's match, /europa/champions-league/?match=<id> for another, drawn from `europe-match/<id>.json` (europe_view.match_payloads): the two clubs with their
   ratings and their form before the match, the odds or the result, the other leg, and once played the match itself (events,
   momentum, shots, stats, lineups) by the parts the Norwegian matches use (match.js, pitch-extras.js). The clubs come
   from every league in Europe, so what rests on our own ratings is not here. */

const europeMatchFiles = new Map();
function fetchEuropeMatch(id) {
  if (!europeMatchFiles.has(id)) {
    europeMatchFiles.set(id, fetch(`/data/europe-match/${encodeURIComponent(id)}.json`)
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error(`server returned ${response.status}`))))
      .catch((error) => { europeMatchFiles.delete(id); throw error; }));
  }
  return europeMatchFiles.get(id);
}

/* "Champions League · Runde 7", or the stage and which leg it is. */
function europeMatchRound(match) {
  if (typeof match.r === 'number') return t('europe.round', { n: match.r });
  return [t(`europe.long.${match.r}`), match.leg ? t(`europe.leg${match.leg.n}`) : ''].filter(Boolean).join(', ');
}

/* The two legs' goals so far, this match's home side first; null for a match that stands alone or has none yet. */
function europeAggregate(match) {
  const legs = [match.score, match.leg?.score && [match.leg.score[1], match.leg.score[0]]].filter(Boolean);
  if (!match.leg || !legs.length) return null;
  return [0, 1].map((side) => legs.reduce((sum, goals) => sum + goals[side], 0));
}

/* The odds and the chance of every score from each side's expected goals: two Poissons, with the home wins, the draws and the
   away wins each scaled to the odds, which know more than two Poissons do (score_odds in simulation/europe.py); null without them. A played match has them as they stood before it. */
function europePriced(match) {
  if (!match.p || !match.goals) return null;
  const chances = match.goals.map((mean) => {
    const list = [Math.exp(-mean)];
    for (let k = 1; k < 10; k += 1) list.push((list[k - 1] * mean) / k);
    return list;
  });
  const [home, draw, away] = match.p;
  const side = (h, a) => (h > a ? 0 : h === a ? 1 : 2);
  const total = [0, 0, 0];
  chances[0].forEach((p, h) => chances[1].forEach((q, a) => { total[side(h, a)] += p * q; }));
  const grid = chances[0].map((p, h) => chances[1].map((q, a) => (p * q * match.p[side(h, a)]) / total[side(h, a)]));
  return { odds: { home_win: home, draw, away_win: away }, expected: match.goals, grid };
}

const europeToList = (match) => goBackOr(() => { state.europeRound = String(match.r); state.europeTab = 'matches'; switchView('europe'); });

function europeMatchHead(match) {
  const played = !!match.score;
  const head = el('div', 'match-card match-head');
  const top = el('div', 'match-head__top');
  const back = el('button', 'team-back match-head__back');
  back.type = 'button';
  back.setAttribute('aria-label', t('team.back'));
  back.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M15 6l-6 6 6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  back.addEventListener('click', () => europeToList(match));
  top.append(back, el('span', 'match-head__title', `${t(`europe.${match.comp}`)} · ${europeMatchRound(match)}`), shareButton({ title: `${match.home.name} – ${match.away.name}` }));
  const club = (side) => {
    const node = el(side.id ? 'button' : 'div', 'match-head__club');
    if (side.id) {
      node.type = 'button';
      node.addEventListener('click', () => openTeamView(side.id, side.name));
    }
    node.append(europeCrest(side), el('span', `match-head__name${side.name.split(' ').some((word) => word.length > 10) ? ' is-long' : ''}`, side.name));
    if (side.rating) {
      const info = el('span', 'match-head__info');
      const now = el('span', 'match-head__rating');
      now.append(el('b', '', String(side.rating)));
      if (side.change) now.append(el('b', `match-head__delta is-${side.change > 0 ? 'up' : 'down'}`, `${side.change > 0 ? '▲' : '▼'}${Math.abs(side.change)}`));
      info.append(now, el('span', '', t(played ? 'europe.rankNow' : 'europe.rank', { n: num(side.rank) })));
      node.append(info);
    }
    return node;
  };
  const mid = el('div', 'match-head__mid');
  const total = europeAggregate(match);
  const under = [];
  if (played) {
    const score = el('div', 'match-head__score', String(match.score[0]));
    score.append(el('span', 'match-head__dash', '–'), String(match.score[1]));
    mid.append(score);
    under.push(t(match.end ? `europe.after.${match.end}` : 'match.fulltime'));
    if (match.xg) under.push(`xG ${num(match.xg[0], 1)}–${num(match.xg[1], 1)}`);
  } else {
    mid.append(el('div', 'match-head__time', match.time));
    under.push(t('match.kickoff'));
  }
  mid.append(el('div', 'match-head__sub', under.join(' · ')));
  if (total) mid.append(el('div', 'match-head__sub', t('europe.aggregate', { score: `${total[0]}–${total[1]}` })));
  if (match.won) mid.append(el('div', 'match-head__sub', t('europe.through', { club: match[match.won].name })));
  const board = el('div', 'match-head__board');
  board.append(club(match.home), mid, club(match.away));
  head.append(top, el('div', 'match-head__date', longDate(match.date) + (played ? ` · ${match.time}` : '')), board);
  return head;
}

/* Back, the round and the share button in the phone's own bar, as on every page a level down. */
function europeMatchBar(match) {
  if (!PHONE_SHEETS.matches) return;
  setMobileDrillBar({
    back: () => europeToList(match),
    mid: el('span', 'masthead__title', `${t(`europe.${match.comp}`)} · ${europeMatchRound(match)}`),
    actions: [shareButton({ title: `${match.home.name} – ${match.away.name}` })],
    keepPickers: false,
  });
}

/* The clubs' league phases side by side. */
function europeMatchCompare(match) {
  const { home, away } = match;
  if (!home.played || !away.played) return null;
  const card = matchCard(t('match.compare'), t('europe.tableNow'));
  const list = el('div', 'match-cmp');
  const line = (label, key, less = false) => {
    const [h, a] = [home[key], away[key]];
    const share = Math.max(0.12, Math.min(0.88, h + a ? (less ? a : h) / (h + a) : 0.5)) * 100;
    const row = el('div', `match-cmp__row${h === a ? '' : (h > a) !== less ? ' is-home-ahead' : ' is-away-ahead'}`);
    const bars = el('div', 'match-cmp__bars match-cmp__bars--converge');
    for (const [side, width] of [['home', share], ['away', 100 - share]]) {
      const fill = el('b', `match-cmp__seg match-cmp__seg--${side}`);
      fill.style.width = `calc(${width.toFixed(1)}% - 2px)`;
      bars.append(fill);
    }
    row.append(el('span', 'match-cmp__label', label), el('span', 'match-cmp__v', num(h)), bars, el('span', 'match-cmp__v match-cmp__v--away', num(a)));
    return row;
  };
  list.append(line(t('europe.col.place'), 'place', true), line(t('europe.col.points'), 'points'), line(t('europe.scored'), 'gf'), line(t('europe.conceded'), 'ga', true));
  card.append(list);
  return card;
}

/* The clubs' matches in the competition before this one, the latest first; each opens its own page. */
function europeMatchForm(match) {
  if (!match.home.form.length && !match.away.form.length) return null;
  const card = matchCard(t('europe.before'), '');
  const both = el('div', 'eu-form');
  for (const side of [match.home, match.away]) {
    const box = el('div', 'eu-form__side');
    const name = el('h3', 'eu-form__club');
    name.append(europeCrest(side), el('span', '', side.name));
    box.append(name);
    for (const one of side.form) {
      const goals = one.home ? one.score : [one.score[1], one.score[0]];
      const letter = goals[0] > goals[1] ? 'W' : goals[0] < goals[1] ? 'L' : 'D';
      const row = europeMatchLink(match.comp, one.id, 'eu-form__match', 'europe_form');
      row.append(el('span', `form__chip form__chip--${letter.toLowerCase()}`, t(`form.${letter}`)), europeCrest(one.other),
        el('span', 'eu-form__other', one.other.name), el('small', '', t(one.home ? 'europe.homeShort' : 'europe.awayShort')), el('b', '', `${goals[0]}–${goals[1]}`));
      box.append(row);
    }
    if (!side.form.length) box.append(el('p', 'match-card__empty', t('europe.noForm')));
    both.append(box);
  }
  card.append(both);
  return card;
}

/* The other leg of a tie, a press away. */
function europeMatchLeg(match) {
  const { leg } = match;
  if (!leg) return null;
  const card = matchCard(t(`europe.leg${leg.n === 1 ? 2 : 1}`), europeDate(leg.date));
  const row = europeMatchLink(match.comp, leg.id, `match-row${leg.score ? '' : ' is-open'}`, 'europe_leg');
  const mid = el('span', 'match-row__mid');
  mid.append(el('b', '', leg.score ? `${leg.score[0]}–${leg.score[1]}` : leg.time));
  const name = (side, className = '') => {
    const node = el('span', `eu-club ${className}`.trim());
    node.append(europeCrest(side), el('span', 'eu-club__name', side.name));
    return node;
  };
  const [home, away] = leg.home ? [match.home, match.away] : [match.away, match.home];
  row.append(name(home, 'match-row__home'), mid, name(away));
  card.append(row);
  return card;
}

/* What the match does to each club's chance of the best twenty-four, where the model has odds. */
function europeMatchSwing(match) {
  if (!match.swing) return null;
  const card = matchCard(t('europe.atStake'), '');
  for (const side of ['home', 'away']) {
    if (!match.swing[side]) continue;
    const box = el('div', 'eu-form__side');
    const name = el('h3', 'eu-form__club');
    name.append(europeCrest(match[side]), el('span', '', match[side].name));
    box.append(name, europeWays(t('europe.onWith'), europeSwingTiles(match.swing[side])));
    card.append(box);
  }
  return card;
}

function europeMatchFacts(match) {
  const rows = [['europe.fact.stadium', match.stadium], ['europe.fact.referee', match.referee]].filter(([, value]) => value);
  if (!rows.length) return null;
  const card = matchCard(t('europe.facts'), '');
  const list = el('dl', 'eu-facts');
  for (const [label, value] of rows) {
    const row = el('div');
    row.append(el('dt', '', t(label)), el('dd', '', value));
    list.append(row);
  }
  card.append(list);
  return card;
}

function europeMatchPage(match) {
  const page = el('div', 'eu-page eu-matchpage');
  const names = { homeName: match.home.name, awayName: match.away.name };
  const colours = { homeColor: 'var(--home)', awayColor: 'var(--away)' };
  const played = !!match.score;
  const events = match.lineups ? lineupMatchEvents(match.lineups) : [];
  const extras = match.extras || {};
  const views = {
    overview: () => {
      const main = el('div', 'match-main');
      const side = el('aside', 'match-side');
      const fun = match.fun ? excitementCard(excitementRating(match.fun[0], 'pre'), excitementRating(match.fun[1], 'post'), played) : null;
      const wave = extras.momentum ? renderMomentumWave(extras.momentum, { ...names, ...colours, shots: extras.shots, events }) : null;
      main.append(...[
        priced ? oddsCard() : null,
        priced && !played ? matchGridCard(sides, false, priced) : null,
        wave || (events.length ? renderEventTimeline(events, { ...names, ...colours }) : null),
        europeMatchForm(match),
      ].filter(Boolean));
      side.append(...[fun, europeMatchLeg(match), europeMatchSwing(match), europeMatchCompare(match), europeMatchFacts(match)].filter(Boolean));
      const split = el('div', 'match-split');
      split.append(main, side);
      return split;
    },
    odds: () => {
      const main = el('div', 'match-main');
      const side = el('aside', 'match-side');
      main.append(oddsCard(), matchGridCard(sides, true, priced));
      side.append(...[matchXgCard(sides, priced), europeMatchLeg(match)].filter(Boolean));
      const split = el('div', 'match-split');
      split.append(main, side);
      return split;
    },
    lineups: () => renderLineupsPanel(match.lineups, { ...names, ...colours, homeId: match.home.id || match.home.crest, awayId: match.away.id || match.away.crest, shots: extras.shots || [] }),
    stats: () => {
      const wrap = el('div', 'match-flow-wrap');
      wrap.append(...[renderShotMap(extras.shots, { ...names, ...colours }), renderMatchStatsCard(extras.stats, extras.advanced, { ...names, ...colours })].filter(Boolean));
      return wrap;
    },
  };
  // The match in the shape the Norwegian matches' cards read. Their note before kick-off names a model these odds are not from.
  const sides = { home: match.home.name, away: match.away.name, home_goals: match.score?.[0], away_goals: match.score?.[1], xg: match.xg };
  const priced = europePriced(match);
  const oddsCard = () => {
    const card = matchOddsCard(sides, played, priced);
    if (!played) card.querySelector('.match-card__note')?.remove();
    return card;
  };
  const tabs = ['overview', ...(played && priced ? ['odds'] : []), ...(played && match.lineups ? ['lineups'] : []), ...(played && match.extras ? ['stats'] : [])];
  const head = europeMatchHead(match);
  const scorers = events.length ? renderScorerLines(events) : null;
  if (scorers) head.append(scorers);
  const body = el('div', 'match-body-slot');
  const draw = () => {
    if (!tabs.includes(state.matchTab)) state.matchTab = 'overview';
    body.replaceChildren(...[views[state.matchTab]()].filter(Boolean));
  };
  if (tabs.length > 1) {
    const slot = el('div', 'match-tabs-slot');
    const bar = el('div', 'team-tabs match-tabs');
    bar.setAttribute('role', 'group');
    bar.setAttribute('aria-label', t('match.tabs'));
    for (const key of tabs) {
      const button = el('button', '', t(`match.tab.${key}`));
      button.type = 'button';
      button.setAttribute('aria-pressed', String((tabs.includes(state.matchTab) ? state.matchTab : 'overview') === key));
      button.addEventListener('click', () => {
        state.matchTab = key;
        for (const other of bar.querySelectorAll('button')) other.setAttribute('aria-pressed', String(other === button));
        draw();
      });
      bar.append(button);
    }
    slot.append(bar);
    head.append(slot);
  }
  draw();
  page.append(head, body);
  return page;
}

function renderEuropeMatch(root, comp, id) {
  const key = europeKey();
  const file = europeMatchFiles.get(id);
  if (europeDrawn?.key === key && europeDrawn.file === file && root.querySelector('.eu-matchpage')) {
    europeMatchBar(europeDrawn.match);           // every render of the app takes the phone's bar down first
    return;
  }
  root.replaceChildren(europeSkeleton());
  fetchEuropeMatch(id).then((match) => {
    if (state.activeView !== 'europe' || state.europeMatch !== id) return;
    root.dataset.comp = state.europeComp = match.comp;
    root.replaceChildren(europeMatchPage(match));
    europeMatchBar(match);
    europeDrawn = { key: europeKey(), file: europeMatchFiles.get(id), match };
    document.documentElement.dataset.static = 'off';
    europeTitle = t('match.meta.title', { home: match.home.name, away: match.away.name, date: formatDate(match.date) });
    // The page's own title stands while it is the one it was served with (SHIPPED_HEAD, app.js).
    if (currentLang !== 'no' || SHIPPED_HEAD.path !== `/europa/kamp/${id}/`) document.title = europeTitle;
    // An old link (?comp=cl&match=<id>) to a Norwegian club's match moves to the match's own page.
    if ((match.home.id || match.away.id) && !europePaged.has(id)) {
      europePaged.add(id);
      render();
    }
  }, () => {
    document.documentElement.dataset.static = 'off';
    root.replaceChildren(europeMissing());
  });
}

if (typeof module !== 'undefined') {
  module.exports = { europeAggregate, europePriced, europeMatchRound };
}
