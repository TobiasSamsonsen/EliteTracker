/* ---------- a referee's page (/dommer/<navn>/) --------------------------------
   One referee: who and how strict against the league, the matches he is appointed to, his cards
   against what an average referee would have shown in the same matches, the seasons, when the cards
   come, home and away, the clubs (noise first: no pairing beats chance, PROJECT_STATUS.md "Re-test
   2026-12-06") and every match. Each section is one chart and one plain sentence. Loaded with
   explore-referees(-data).js when the page first opens (renderRefereePage in app.js). */

const REF_AMBER = '#d97706';                 // more cards than expected, as in the Dommere list
const REF_MATCHES_PER_PAGE = 15;
const REF_MINUTES_FROM = 15;                 // matches with card minutes before the timing chart shows

/* A referee's name or slug (a /dommer/ path names him by slug) as referees.json spells it. */
function refereeByFocus(payload, focus) {
  if (!focus) return null;
  const names = payload.referees || [];
  return names.find((n) => n === focus) || names.find((n) => clubSlug(n) === clubSlug(focus)) || null;
}

let refereeViewToken = 0;
async function renderRefereeView(report, box) {
  const token = ++refereeViewToken;
  if (!state.referees) box.replaceChildren(el('p', 'explore-empty', t('referees.loading')));
  const payload = state.referees || await fetchReferees();
  if (token !== refereeViewToken || state.activeView !== 'referee') return;
  const name = refereeByFocus(payload, state.refereeFocus);
  if (!name) {
    box.replaceChildren(el('p', 'explore-empty', t('referee.unknown')));
    return;
  }
  refereeHasPage(name);
  if (name !== state.refereeFocus) {
    // The path named him by slug: the address, title and history key now take his name.
    state.refereeFocus = name;
    render();
    return;
  }
  hideTooltip();
  box.replaceChildren();
  const safe = (fn, what) => {
    try { fn(); } catch (error) { console.error(`[Referee] ${what} failed:`, error); }
  };

  const rows = payload.rows || [];
  const league = rows.filter((r) => r.league === 'eliteserien');
  const es = league.filter((r) => r.referee === name);
  const mine = rows.filter((r) => r.referee === name);
  const series = expectedCardsSeries(rows, 'eliteserien');
  const ctx = {
    report, payload, name, rows, league, es, mine, series,
    // Like with like: the league in his seasons, weighted as his own rates are (refereeBenchmark).
    avg: refereeBenchmark(es, league, { half: REF_DISPLAY_HALF }),
    avgPlain: refereeBenchmark(es, league),
    dispersion: cardDispersion(league, series),
    // Every referee with a page of his own, his cards against an average referee's: the verdict and the strip.
    strictness: refereeStrictness(league, series),
    upcoming: refUpcoming(payload, name),
  };

  safe(() => refPageHeader(box, ctx), 'header');
  safe(() => refPageUpcoming(box, ctx), 'upcoming');
  if (es.length) {
    safe(() => refPageStrictness(box, ctx), 'strictness');
    safe(() => refPageSeasons(box, ctx), 'seasons');
    safe(() => refPageMinutes(box, ctx), 'minutes');
    safe(() => refPageHomeAway(box, ctx), 'home and away');
    safe(() => refPageClubs(box, ctx), 'clubs');
  }
  safe(() => refPageMatches(box, ctx), 'matches');
  safe(() => refPageJump(box), 'jump bar');
}

/* A section of the page; `jump` names it in the jump bar (referee.jump.<key>). */
function refSection(box, cls, title, lead = null, jump = null) {
  const sec = el('section', `ref-page__section ${cls}`);
  if (jump) sec.dataset.jump = t(`referee.jump.${jump}`);
  sec.appendChild(el('h3', 'ref-section-title', title));
  if (lead) sec.appendChild(el('p', 'explore-note explore-note--lead', lead));
  box.appendChild(sec);
  return sec;
}

/* A rate as a bar on a track, the league's average a tick on it: no table. */
function refRateBar(label, value, avgValue, digits, max) {
  const row = el('div', 'ref-rate');
  row.appendChild(el('span', 'ref-rate__label', label));
  const track = el('span', 'ref-rate__track');
  const fill = el('span', `ref-rate__fill${avgValue != null && value > avgValue ? ' ref-rate__fill--more' : ''}`);
  fill.style.width = `${Math.min(100, (100 * value) / max)}%`;
  track.appendChild(fill);
  if (avgValue != null) {
    const tick = el('span', 'ref-rate__avg');
    tick.style.left = `${Math.min(100, (100 * avgValue) / max)}%`;
    track.appendChild(tick);
  }
  row.appendChild(track);
  const nums = el('span', 'ref-rate__nums');
  nums.append(el('b', '', num(value, digits)));
  if (avgValue != null) nums.append(el('span', 'ref-rate__avgtext', t('referee.rate.avg', { v: num(avgValue, digits) })));
  row.appendChild(nums);
  return row;
}

/* 1. The answer first: name, matches and style, then the verdict (stricter, milder or like an average
   referee, past chance or not), where he stands among the other referees, and its figures against the
   league, each a button that shows that stat in the strip. Between rounds, one line says no match is
   appointed yet. */
function refPageHeader(box, ctx) {
  const { name, es, mine, avg, avgPlain, upcoming } = ctx;
  const head = el('header', 'ref-page__head');
  const top = el('div', 'ref-page__top');
  const back = el('button', 'team-back');
  back.type = 'button';
  back.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg>';
  back.setAttribute('aria-label', t('referee.back'));
  const goBack = () => goBackOr(() => openTool('referees'));
  back.addEventListener('click', goBack);
  top.appendChild(back);
  const titles = el('div', 'ref-page__titles');
  titles.appendChild(el('p', 'ref-page__kicker', t('referee.kicker')));
  titles.appendChild(el('h2', 'ref-page__name', name));
  top.appendChild(titles);
  top.appendChild(shareButton({ title: t('meta.referee.title', { name }) }));
  head.appendChild(top);
  box.appendChild(head);           // in the page before the strip measures its width

  const me = es.length ? refereeOverview(es, { half: REF_DISPLAY_HALF })[0] : null;
  const seasons = es.map((r) => r.season);
  const sub = el('p', 'ref-page__sub');
  if (me) {
    const span = Math.min(...seasons) === Math.max(...seasons) ? String(seasons[0]) : `${Math.min(...seasons)}–${Math.max(...seasons)}`;
    sub.appendChild(document.createTextNode(t('referee.sub', { n: es.length, span })));
  }
  const obos = mine.length - es.length;
  if (obos > 0) sub.appendChild(document.createTextNode(`${me ? ' · ' : ''}${t('referee.subObos', { n: obos })}`));
  const style = me ? refStyleKey(me, avg) : null;
  if (style) sub.appendChild(el('span', 'ref-page__style', t('referees.style.' + style)));
  head.appendChild(sub);

  const showStat = refVerdict(head, ctx);

  if (me) {
    const tiles = el('div', 'ref-tiles');
    const add = (key, label, value, avgValue, digits) => {
      const tile = refTile(label, value, avgValue, digits, showStat ? key : null);
      if (showStat) {
        tile.addEventListener('click', () => {
          if (!showStat(key)) return;
          refStat = key;
          for (const b of tiles.children) b.setAttribute('aria-pressed', String(b === tile));
        });
        tile.setAttribute('aria-pressed', String(key === refStat));
      }
      tiles.appendChild(tile);
    };
    add('cards', t('referee.rate.cards'), me.cardsPerMatch, avg.cards, 1);
    add('reds', t('referee.rate.reds'), me.redsPerMatch, avg.reds, 2);
    if (me.foulsPerMatch != null && avg.fouls != null) add('fouls', t('referee.rate.fouls'), me.foulsPerMatch, avg.fouls, 1);
    if (me.foulsPerCard != null && avg.foulsPerCard != null) add('fpc', t('referee.rate.fpc'), me.foulsPerCard, avg.foulsPerCard, 1);
    const withPens = es.filter((r) => r.home_pens != null && r.away_pens != null);
    if (withPens.length >= 5 && avgPlain.pens != null) {
      add('pens', t('referee.rate.pens'), withPens.reduce((s, r) => s + r.home_pens + r.away_pens, 0) / withPens.length, avgPlain.pens, 2);
    }
    head.appendChild(tiles);
    // A stat chosen on another referee's page that this one lacks: back to cards.
    if (showStat && ![...tiles.children].some((b) => b.getAttribute('aria-pressed') === 'true')) {
      refStat = 'cards';
      tiles.firstChild.setAttribute('aria-pressed', 'true');
      showStat('cards');
    }
  }
  if (!upcoming.length) {
    const next = el('p', 'ref-page__nextline');
    next.innerHTML = '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/></svg>';
    next.appendChild(el('span', '', t('referee.next.none')));
    head.appendChild(next);
  }

  if (typeof PHONE_SHEETS !== 'undefined' && PHONE_SHEETS.matches) {
    setMobileDrillBar({ back: goBack, mid: el('span', 'masthead__title', name), actions: [], keepPickers: false });
  }
}

/* A figure against the league: the value, then how far above or below the average it is, in words as
   well as an arrow, so the colour is never the only cue. With `key`, a button that shows the stat in the
   strip above (refVerdict). */
function refTile(label, value, avgValue, digits, key = null) {
  const tile = el(key ? 'button' : 'div', key ? 'ref-tile ref-tile--pick' : 'ref-tile');
  if (key) tile.type = 'button';
  tile.appendChild(el('span', 'ref-tile__label', label));
  tile.appendChild(el('span', 'ref-tile__value', num(value, digits)));
  const meta = el('span', 'ref-tile__meta');
  if (avgValue != null) {
    const shown = Math.round((value - avgValue) * 10 ** digits) / 10 ** digits;
    const dir = shown > 0 ? 'up' : shown < 0 ? 'down' : 'even';
    meta.appendChild(el('span', `ref-tile__delta ref-tile__delta--${dir}`,
      t(`referee.tile.${dir}`, { v: num(Math.abs(shown), digits) })));
    meta.appendChild(el('span', 'ref-tile__avg', t('referee.rate.avg', { v: num(avgValue, digits) })));
  }
  tile.appendChild(meta);
  return tile;
}

/* The verdict on his cards against an average referee in the same matches, and a strip of every referee
   with a page on the same scale: him in ink with the 95 % range of his average, the others grey, each a
   way to his own page. No verdict before REF_PAGE_FROM priced matches. Returns a function that redraws the
   strip for another stat (the tiles under it: cards against an average referee, or a rate against the
   league in each referee's own seasons), or null with no strip. */
let refStat = 'cards';               // the stat the strip shows, kept from one referee's page to the next
const REF_STAT_DIGITS = { cards: 1, reds: 2, fouls: 1, fpc: 1, pens: 2 };
function refVerdict(head, { name, strictness, league }) {
  const meStrict = strictness.find((s) => s.referee === name);
  const verdict = strictnessVerdict(meStrict);
  if (!verdict) return;
  const wrap = el('div', `ref-verdict ref-verdict--${verdict}`);
  wrap.appendChild(el('p', 'ref-verdict__chip', t(`referee.verdict.${verdict}`)));
  const fig = el('p', 'ref-verdict__figure');
  fig.append(el('b', '', signed(meStrict.diff, 1)), el('span', 'ref-verdict__unit', t('referee.verdict.unit')));
  wrap.appendChild(fig);
  const lo = meStrict.diff - 1.96 * meStrict.se;
  const hi = meStrict.diff + 1.96 * meStrict.se;
  wrap.appendChild(el('p', 'ref-verdict__why', verdict === 'even'
    ? t('referee.verdict.whyEven')
    : t('referee.verdict.whySide', { lo: signed(lo, 1), hi: signed(hi, 1) })));

  const pages = new Set(typeof refereePageNames === 'function' ? refereePageNames(state.referees?.rows || []) : []);
  const peers = strictness.filter((s) => s.referee !== name && s.matches >= REF_PAGE_FROM && pages.has(s.referee));
  head.appendChild(wrap);
  if (peers.length < 3) return null;
  let strip = null;
  const show = (key) => {
    let opts;
    if (key === 'cards') {
      opts = { me: meStrict, peers, lo, hi, digits: 1, title: t('referee.peers.title', { n: peers.length + 1 }),
        aria: t('referee.peers.aria'), ends: [t('referee.peers.milder'), t('referee.peers.stricter')],
        tip: (p) => t('referee.peers.tip', { d: signed(p.diff, 1), n: p.matches }),
        tipMe: t('referee.peers.tipMe', { d: signed(meStrict.diff, 1), lo: signed(lo, 1), hi: signed(hi, 1), n: meStrict.matches }) };
    } else {
      const all = refStatPeers(key, league, new Set([name, ...peers.map((p) => p.referee)]));
      const me = all.find((p) => p.referee === name);
      const others = all.filter((p) => p.referee !== name);
      if (!me || others.length < 3) return false;
      const d = REF_STAT_DIGITS[key];
      const stat = t(`referee.rate.${key}`);
      opts = { me, peers: others, lo: me.diff, hi: me.diff, digits: d, title: t('referee.peers.titleStat', { stat, n: others.length + 1 }),
        aria: t('referee.peers.ariaStat', { stat }), ends: [t('referee.peers.fewer'), t('referee.peers.more')],
        tip: (p) => t('referee.peers.tipStat', { v: num(p.value, d), d: signed(p.diff, d), n: p.matches }),
        tipMe: t('referee.peers.tipStat', { v: num(me.value, d), d: signed(me.diff, d), n: me.matches }) };
    }
    const next = refPeerStrip(opts, name);
    if (strip) strip.replaceWith(next); else wrap.appendChild(next);
    strip = next;
    refPeerDraw(strip, opts, name);
    return true;
  };
  if (!show(refStat)) { refStat = 'cards'; show('cards'); }
  return show;
}

/* Each referee's `key` rate against the league in his own seasons (refereeBenchmark), as on his tiles:
   weighted as the tiles are, penalties plain and from 5 matches with them. Only the names in `names`. */
function refStatPeers(key, league, names) {
  const byRef = new Map();
  for (const r of league) {
    if (!names.has(r.referee)) continue;
    if (!byRef.has(r.referee)) byRef.set(r.referee, []);
    byRef.get(r.referee).push(r);
  }
  const out = [];
  for (const [referee, ms] of byRef) {
    if (key === 'pens') {
      const w = ms.filter((r) => r.home_pens != null && r.away_pens != null);
      const b = refereeBenchmark(ms, league).pens;
      if (w.length < 5 || b == null) continue;
      const value = w.reduce((s, r) => s + r.home_pens + r.away_pens, 0) / w.length;
      out.push({ referee, value, diff: value - b, matches: w.length });
      continue;
    }
    const [field, avgKey] = { reds: ['redsPerMatch', 'reds'], fouls: ['foulsPerMatch', 'fouls'], fpc: ['foulsPerCard', 'foulsPerCard'] }[key];
    const row = refereeOverview(ms, { half: REF_DISPLAY_HALF })[0];
    const b = refereeBenchmark(ms, league, { half: REF_DISPLAY_HALF })[avgKey];
    if (row?.[field] == null || b == null) continue;
    out.push({ referee, value: row[field], diff: row[field] - b, matches: key === 'reds' ? row.matches : row.foulsMatches });
  }
  return out;
}

/* The strip's frame, put in the page before refPeerDraw measures its width. */
function refPeerStrip({ title, aria }) {
  const fig = el('figure', 'ref-peers');
  fig.appendChild(el('figcaption', 'ref-peers__title', title));
  fig.appendChild(svgEl('svg', { class: 'chart ref-peers__svg', role: 'group', 'aria-label': aria }));
  return fig;
}

let armedPeer = null;             // the grey dot a first tap showed, which a second tap opens
function refPeerDraw(fig, { me, peers, lo, hi, ends, tip: tipOf, tipMe: meTip, digits }, name) {
  const svg = fig.querySelector('svg');
  const width = Math.max(280, Math.round(fig.getBoundingClientRect().width || 600));
  const extent = Math.max(...peers.map((p) => Math.abs(p.diff)), Math.abs(lo), Math.abs(hi), digits === 1 ? 0.5 : 0.05);
  const step = digits === 1 ? 2 : 20;
  const lim = Math.ceil(extent * step * 1.05) / step;
  const pad = { left: 12, right: 12 };
  const x = (v) => pad.left + ((v + lim) / (2 * lim)) * (width - pad.left - pad.right);
  // A beeswarm: each grey dot takes the row nearest the axis where it touches no other; row 0 is his,
  // from the low end of his range to the high.
  const r = 5;
  const rowH = 2 * r + 2;
  const rows = new Map([[0, [[x(lo) - r - 2, x(hi) + r + 2]]]]);
  // Above his dot runs the line to his name: no grey dot sits on it.
  const mx = x(me.diff);
  const placed = [...peers].sort((a, b) => a.diff - b.diff).map((p) => {
    const cx = x(p.diff);
    for (let k = 0; ; k += 1) {
      const level = k % 2 ? -Math.ceil(k / 2) : k / 2;
      const taken = rows.get(level) || [];
      if (level < 0 && Math.abs(cx - mx) < r + 3) continue;
      if (taken.every(([a, b]) => cx + r + 1 < a || cx - r - 1 > b)) {
        taken.push([cx - r, cx + r]);
        rows.set(level, taken);
        return { ...p, cx, level };
      }
    }
  });
  const levels = placed.map((p) => p.level);
  const up = Math.max(1, -Math.min(0, ...levels));
  const down = Math.max(1, Math.max(0, ...levels));
  const labelH = 16;
  const top = labelH + up * rowH + 4;
  const height = top + down * rowH + 26;
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  const y0 = top;
  svg.appendChild(svgEl('line', { class: 'ref-peers__zero', x1: x(0), x2: x(0), y1: labelH + 2, y2: height - 20 }));
  svg.appendChild(svgEl('text', { class: 'tick', x: x(0), y: height - 8, 'text-anchor': 'middle' })).textContent = t('referee.peers.avg');
  svg.appendChild(svgEl('text', { class: 'axis-title', x: pad.left, y: height - 8 })).textContent = ends[0];
  svg.appendChild(svgEl('text', { class: 'axis-title', x: width - pad.right, y: height - 8, 'text-anchor': 'end' })).textContent = ends[1];
  for (const p of placed) {
    const g = svgEl('g', { class: 'ref-peers__peer', tabindex: 0, role: 'link' });
    const cy = y0 + p.level * rowH;
    g.appendChild(svgEl('circle', { class: 'ref-peers__hit', cx: p.cx, cy, r: 11 }));
    g.appendChild(svgEl('circle', { class: 'ref-peers__dot', cx: p.cx, cy, r }));
    const tip = tipOf(p);
    g.setAttribute('aria-label', `${p.referee}: ${tip}`);
    // A tap first shows who the dot is; a second tap on it opens his page. A mouse opens it at once.
    let touch = false;
    g.addEventListener('pointerenter', (event) => { touch = event.pointerType === 'touch'; });   // before attachTip's own
    attachTip(g, () => `<b>${esc(p.referee)}</b><br>${esc(tip)}${touch ? `<br><i>${esc(t('referee.peers.open'))}</i>` : ''}`);
    const open = () => openRefereeView(p.referee, 'referee_peers');
    g.addEventListener('click', () => {
      if (touch && armedPeer !== g) { armedPeer = g; return; }
      open();
    });
    g.addEventListener('keydown', (event) => { if (event.key === 'Enter') open(); });
    svg.appendChild(g);
  }
  if (hi > lo) {
    svg.appendChild(svgEl('line', { class: 'ref-peers__range', x1: x(lo), x2: x(hi), y1: y0, y2: y0 }));
    for (const v of [lo, hi]) svg.appendChild(svgEl('line', { class: 'ref-peers__range', x1: x(v), x2: x(v), y1: y0 - 4, y2: y0 + 4 }));
  }
  const meDot = svgEl('circle', { class: 'ref-peers__me', cx: mx, cy: y0, r: 6.5, tabindex: 0 });
  meDot.setAttribute('aria-label', `${name}: ${meTip}`);
  attachTip(meDot, `<b>${esc(name)}</b><br>${esc(meTip)}`);
  svg.appendChild(meDot);
  const anchor = mx < 70 ? 'start' : mx > width - 70 ? 'end' : 'middle';
  svg.appendChild(svgEl('text', { class: 'ref-peers__name', x: anchor === 'start' ? Math.max(pad.left, mx - 6) : anchor === 'end' ? Math.min(width - pad.right, mx + 6) : mx, y: 11, 'text-anchor': anchor }))
    .textContent = name;
  svg.appendChild(svgEl('line', { class: 'ref-peers__pointer', x1: mx, x2: mx, y1: 14, y2: y0 - 8 }));
}

/* The matches he is appointed to (referees.json "upcoming"), from the reports loaded, soonest first. */
function refUpcoming(payload, name) {
  const upcoming = payload.upcoming || {};
  const out = [];
  for (const [slug, report] of Object.entries(state.reports || {})) {
    if (report.league.asof) continue;
    for (const f of report.fixtures || []) {
      const appointed = upcoming[String(f.match_id)];
      if (appointed && refKnownName(payload, appointed) === name) out.push({ f, slug });
    }
  }
  return out.sort((a, b) => `${a.f.date}${a.f.time || ''}`.localeCompare(`${b.f.date}${b.f.time || ''}`));
}

/* 2. The matches he is appointed to, with the cards the model expects; none, and the header says so. */
function refPageUpcoming(box, { name, rows, upcoming }) {
  if (!upcoming.length) return;
  const sec = refSection(box, 'ref-page__next', t('referee.next.title'), null, 'next');
  const list = el('div', 'ref-appoint__list');
  for (const { f, slug } of upcoming) {
    const opens = typeof findMatch === 'function' && findMatch(f.match_id);
    const row = el(opens ? 'button' : 'div', opens ? 'ref-appoint__row ref-appoint__row--own ref-appoint__row--btn' : 'ref-appoint__row ref-appoint__row--own');
    if (opens) {
      row.type = 'button';
      row.dataset.matchOpen = String(f.match_id);
      row.addEventListener('click', () => openMatchView(f.match_id, row, 'referee'));
    }
    const matchInfo = el('span', 'ref-appoint__match');
    matchInfo.append(refFixtureLabel(f), el('span', 'ref-appoint__when', refFixtureWhen(f.date, f.time)));
    row.appendChild(matchInfo);
    if (f.home_win != null) {
      const xpGap = (3 * f.home_win + f.draw) - (3 * f.away_win + f.draw);
      const model = expectedCards(rows, slug, f.date, f.home_id, f.away_id, name, xpGap);
      if (model) {
        const x = el('span', 'ref-appoint__x');
        x.append(el('b', '', num(model.home.mu + model.away.mu, 1)), el('span', 'ref-appoint__unit', t('referees.appoint.expected')));
        const nums = el('div', 'ref-appoint__nums');
        nums.appendChild(x);
        row.appendChild(nums);
      }
    }
    if (opens) {
      const chev = el('span', 'ref-match__chev');
      chev.setAttribute('aria-hidden', 'true');
      chev.innerHTML = '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3.5 10.5 8 6 12.5"/></svg>';
      row.appendChild(chev);
    }
    list.appendChild(row);
  }
  sec.appendChild(list);
}

/* 3. Each match as a dot: his cards against what an average referee would have shown in that match
   (the card model without his own factor: the clubs, home and away, strength and a derby). */
function refPageStrictness(box, { name, es, series }) {
  const items = es.map((r) => {
    const x = series.get(String(r.match_id));
    if (!x) return null;
    const expected = (x.home + x.away) / x.referee;
    const got = r.home_yellow + r.away_yellow + r.home_red + r.away_red;
    return { r, got, expected, diff: got - expected };
  }).filter(Boolean);
  if (items.length < 5) return;
  const more = items.filter((i) => i.diff > 0).length;
  const gotAvg = items.reduce((s, i) => s + i.got, 0) / items.length;
  const expAvg = items.reduce((s, i) => s + i.expected, 0) / items.length;
  const sec = refSection(box, 'ref-page__strict', t('referee.strict.title'), null, 'strict');
  const big = el('p', 'ref-page__headline');
  big.innerHTML = t('referee.strict.headline', { k: `<b>${more}</b>`, n: items.length });
  sec.appendChild(big);
  sec.appendChild(el('p', 'explore-note explore-note--lead', t('referee.strict.lead', { got: num(gotAvg, 1), exp: num(expAvg, 1) })));

  const svg = svgEl('svg', { class: 'chart ref-strip', role: 'group', 'aria-label': t('referee.strict.aria') });
  sec.appendChild(svg);
  const width = Math.max(300, Math.min(760, Math.round(sec.getBoundingClientRect().width || 600)));
  const lim = 6;
  const binW = 0.5;
  const stacks = new Map();
  const placed = items.sort((a, b) => a.diff - b.diff).map((i) => {
    const bin = Math.round(Math.max(-lim, Math.min(lim, i.diff)) / binW);
    const level = stacks.get(bin) || 0;
    stacks.set(bin, level + 1);
    return { ...i, bin, level };
  });
  const step = 8;
  const maxLevel = Math.max(...stacks.values());
  const pad = { top: 30, right: 14, bottom: 34, left: 14 };   // room for the average's marker over the tallest column
  const plotH = Math.max(60, maxLevel * step);
  const height = pad.top + plotH + pad.bottom;
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  const bottom = pad.top + plotH;
  const x = (v) => pad.left + ((v + lim) / (2 * lim)) * (width - pad.left - pad.right);
  svg.appendChild(svgEl('line', { class: 'axis-line', x1: pad.left, x2: width - pad.right, y1: bottom + 1, y2: bottom + 1 }));
  for (let v = -lim + 2; v <= lim - 2; v += 2) {
    svg.appendChild(svgEl('text', { class: 'tick', x: x(v), y: bottom + 15, 'text-anchor': 'middle' })).textContent = v > 0 ? `+${v}` : v < 0 ? `−${-v}` : '0';
  }
  svg.appendChild(svgEl('line', { class: 'ref-strip__zero', x1: x(0), x2: x(0), y1: pad.top - 6, y2: bottom + 4 }));
  svg.appendChild(svgEl('text', { class: 'axis-title', x: pad.left, y: bottom + 30 })).textContent = t('referee.strict.fewer');
  svg.appendChild(svgEl('text', { class: 'axis-title', x: width - pad.right, y: bottom + 30, 'text-anchor': 'end' })).textContent = t('referee.strict.more');
  for (const p of placed) {
    const cx = x(p.bin * binW);
    const cy = bottom - step / 2 - p.level * step;
    const dot = svgEl('circle', { class: 'ref-strip__dot', cx, cy, r: 3.6, fill: p.diff > 0 ? REF_AMBER : 'var(--ink-faint)', tabindex: 0 });
    const tip = t('referee.strict.tip', { got: p.got, exp: num(p.expected, 1) });
    const label = `${p.r.home} ${p.r.home_goals}–${p.r.away_goals} ${p.r.away}, ${refDate(p.r.date)}`;
    dot.setAttribute('aria-label', `${label}: ${tip}`);
    attachTip(dot, `<b>${esc(label)}</b><br>${esc(tip)}`);
    if (typeof findMatch === 'function' && findMatch(p.r.match_id)) {
      dot.classList.add('ref-strip__dot--open');
      dot.addEventListener('click', () => openMatchView(p.r.match_id));
    }
    svg.appendChild(dot);
  }
  // His average difference, marked on the axis.
  const mean = gotAvg - expAvg;
  const mx = x(Math.max(-lim, Math.min(lim, mean)));
  svg.appendChild(svgEl('path', { class: 'ref-strip__mean', d: `M${mx - 5},${pad.top - 12} L${mx + 5},${pad.top - 12} L${mx},${pad.top - 5} Z` }));
  svg.appendChild(svgEl('text', { class: 'tick ref-strip__meanlabel', x: mx, y: pad.top - 15, 'text-anchor': mx > width - 80 ? 'end' : mx < 80 ? 'start' : 'middle' }))
    .textContent = t('referee.strict.mean', { v: signed(mean, 1) });
}

/* 4. His cards per match each season against the league's. */
function refPageSeasons(box, { name, es, league }) {
  const his = seasonDisciplineRows(es);
  if (his.length < 2) return;
  const all = new Map(seasonDisciplineRows(league).map((s) => [s.season, s]));
  const sec = refSection(box, 'ref-page__seasons', t('referee.seasons.title'), null, 'seasons');
  const legend = el('div', 'ref-legend');
  legend.innerHTML = `<span class="ref-legend__item"><i class="ref-legend__swatch ref-page__swatch--me"></i>${esc(name)}</span>`
    + `<span class="ref-legend__item"><i class="ref-legend__swatch ref-page__swatch--league"></i>${esc(t('referee.seasons.league'))}</span>`;
  sec.appendChild(legend);
  const svg = svgEl('svg', { class: 'chart', role: 'group', 'aria-label': t('referee.seasons.title') });
  sec.appendChild(svg);
  const width = Math.max(300, Math.min(760, Math.round(sec.getBoundingClientRect().width || 600)));
  const height = 220;
  const pad = { top: 24, right: 16, bottom: 30, left: 32 };
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  const seasons = [...new Set([...his.map((s) => s.season)])].sort((a, b) => a - b);
  const right = width - pad.right;
  const bottom = height - pad.bottom;
  const stepX = (right - pad.left) / seasons.length;
  const xAt = (season) => pad.left + (seasons.indexOf(season) + 0.5) * stepX;
  const values = [...his.map((s) => s.cardsPerMatch), ...seasons.map((s) => all.get(s)?.cardsPerMatch || 0)];
  const lo = Math.max(0, Math.floor(Math.min(...values) - 0.5));
  const hi = Math.ceil(Math.max(...values) + 0.5);
  const y = (v) => bottom - ((v - lo) / (hi - lo || 1)) * (bottom - pad.top);
  for (let v = lo; v <= hi; v += 1) {
    svg.appendChild(svgEl('line', { class: v === lo ? 'axis-line' : 'grid-line', x1: pad.left, x2: right, y1: y(v), y2: y(v) }));
    svg.appendChild(svgEl('text', { class: 'tick', x: pad.left - 6, y: y(v) + 3.5, 'text-anchor': 'end' })).textContent = num(v, 0);
  }
  svg.appendChild(svgEl('text', { class: 'axis-title', x: pad.left, y: pad.top - 10 })).textContent = t('referee.seasons.y');
  svg.appendChild(svgEl('polyline', { class: 'ref-page__league-line', points: seasons.filter((s) => all.has(s)).map((s) => `${xAt(s)},${y(all.get(s).cardsPerMatch)}`).join(' ') }));
  svg.appendChild(svgEl('polyline', { class: 'ref-page__me-line', points: his.map((s) => `${xAt(s.season)},${y(s.cardsPerMatch)}`).join(' ') }));
  for (const s of his) {
    const g = svgEl('g', { class: 'ref-season-pt', tabindex: 0 });
    g.appendChild(svgEl('circle', { class: 'ref-page__me-dot', cx: xAt(s.season), cy: y(s.cardsPerMatch), r: 4.5 }));
    g.appendChild(svgEl('circle', { cx: xAt(s.season), cy: y(s.cardsPerMatch), r: 18, fill: 'transparent' }));
    const yrLabel = seasons.length > 8 && width < 420 ? `’${String(s.season).slice(-2)}` : String(s.season);
    svg.appendChild(svgEl('text', { class: 'tick', x: xAt(s.season), y: bottom + 16, 'text-anchor': 'middle' })).textContent = yrLabel;
    const tip = t('referee.seasons.tip', { n: s.matches, c: num(s.cardsPerMatch, 1), avg: num(all.get(s.season)?.cardsPerMatch || 0, 1) });
    g.setAttribute('aria-label', `${s.season}: ${tip}`);
    attachTip(g, `<b>${s.season}</b><br>${esc(tip)}`);
    svg.appendChild(g);
  }
}

/* 5. When the cards come, by quarter of an hour, against the league: only once enough of his matches
   have their card minutes (the refresh keeps them from 2026-12; older ones come from the backfill). */
function refPageMinutes(box, { name, es, league }) {
  const his = cardMinuteShares(es);
  const all = cardMinuteShares(league);
  if (his.matches < REF_MINUTES_FROM || !his.cards) return;
  const sec = refSection(box, 'ref-page__minutes', t('referee.minutes.title'), t('referee.minutes.lead', { n: his.matches }), 'minutes');
  const cols = el('div', 'ref-minutes');
  const labels = ['1–15', '16–30', '31–45+', '46–60', '61–75', '76–90+'];
  const max = Math.max(...his.shares, ...all.shares) || 1;
  his.shares.forEach((share, i) => {
    const col = el('div', 'ref-minutes__col');
    const bar = el('div', 'ref-minutes__track');
    const fill = el('span', 'ref-minutes__fill');
    fill.style.height = `${(100 * share) / max}%`;
    const tick = el('span', 'ref-minutes__avg');
    tick.style.bottom = `${(100 * all.shares[i]) / max}%`;
    bar.append(fill, tick);
    col.append(el('span', 'ref-minutes__pct', `${num(100 * share, 0)} %`), bar, el('span', 'ref-minutes__label', labels[i]));
    col.title = t('referee.minutes.tip', { me: num(100 * share, 0), avg: num(100 * all.shares[i], 0) });
    cols.appendChild(col);
  });
  sec.appendChild(cols);
}

/* 6. The cards and fouls each side gets from him, against the league's own home-away tilt. */
function refPageHomeAway(box, { name, es, avgPlain: avg }) {
  const n = es.length;
  const homeCards = es.reduce((s, r) => s + r.home_yellow + r.home_red, 0) / n;
  const awayCards = es.reduce((s, r) => s + r.away_yellow + r.away_red, 0) / n;
  const gap = awayCards - homeCards;
  const leagueGap = avg.awayCards - avg.homeCards;
  const sec = refSection(box, 'ref-page__homeaway', t('referee.homeaway.title'),
    t(gap >= 0 ? 'referee.homeaway.leadAway' : 'referee.homeaway.leadHome', { v: num(Math.abs(gap), 2), avg: num(leagueGap, 2) }), 'homeaway');
  const rates = el('div', 'ref-rates');
  const max = Math.max(homeCards, awayCards, avg.homeCards, avg.awayCards) * 1.3;
  rates.appendChild(refRateBar(t('referee.homeaway.homeCards'), homeCards, avg.homeCards, 2, max));
  rates.appendChild(refRateBar(t('referee.homeaway.awayCards'), awayCards, avg.awayCards, 2, max));
  const withFouls = es.filter((r) => r.home_fouls != null && r.away_fouls != null);
  if (withFouls.length >= 5 && avg.homeFouls != null) {
    const hf = withFouls.reduce((s, r) => s + r.home_fouls, 0) / withFouls.length;
    const af = withFouls.reduce((s, r) => s + r.away_fouls, 0) / withFouls.length;
    const fmax = Math.max(hf, af, avg.homeFouls, avg.awayFouls) * 1.3;
    rates.appendChild(refRateBar(t('referee.homeaway.homeFouls'), hf, avg.homeFouls, 1, fmax));
    rates.appendChild(refRateBar(t('referee.homeaway.awayFouls'), af, avg.awayFouls, 1, fmax));
  }
  sec.appendChild(rates);
}

/* 7. The clubs, one section with a switch: each club's cards from him against what the card model
   expected, or its points against what the model expected before each match, both as a funnel. Noise
   first: the band is what chance alone gives a club with that many matches; our tests found chance
   explains the whole spread of cards between pairings and leaves only a trace in results
   (PROJECT_STATUS.md, "Re-test 2026-12-06"), so no club is named as treated harder. */
function refPageClubs(box, ctx) {
  const { name, es, series } = ctx;
  const data = {
    cards: refereeClubResiduals(es, name, series).filter((c) => c.matches >= 2),
    results: refereeClubResults(es, name).filter((c) => c.matches >= 2),
  };
  const modes = ['cards', 'results'].filter((m) => data[m].length >= 3);
  if (!modes.length) return;
  const sec = refSection(box, 'ref-page__clubs', t('referee.clubs.title'), null, 'clubs');
  const body = el('div', 'ref-page__clubs-body');
  sec.appendChild(body);
  const draw = () => {
    const mode = modes.includes(state.refereeClubsMode) ? state.refereeClubsMode : modes[0];
    body.replaceChildren();
    hideTooltip();
    if (modes.length > 1) {
      body.appendChild(refereeSwitchGroup(t('referee.clubs.modeAria'), modes.map((m) => [m, t(`referee.clubs.mode.${m}`)]), mode, (v) => {
        state.refereeClubsMode = v;
        draw();
      }));
    }
    if (mode === 'cards') refClubCards(body, data.cards, ctx);
    else refClubResults(body, data.results, ctx);
  };
  draw();
}

function refNoise(sec, kind) {
  sec.appendChild(el('p', 'ref-page__noise', t(`referee.${kind}.noise`)));
}

function refClubCards(sec, clubs, { series, dispersion }) {
  // A club's cards in one match by chance: Poisson around what the model expects, widened by how much more
  // real card counts vary (cardDispersion).
  const sd = Math.sqrt(dispersion * clubs.reduce((s, c) => s + c.expected, 0) / clubs.reduce((s, c) => s + c.matches, 0));
  const outside = clubs.filter((c) => Math.abs(c.perMatch) > 1.96 * sd / Math.sqrt(c.matches)).length;
  refNoise(sec, 'clubs');
  sec.appendChild(el('p', 'explore-note explore-note--lead', t('referee.clubs.lead', {
    n: clubs.length, out: outside, chance: num(0.05 * clubs.length, 1),
  })));
  refFunnel(sec, clubs, sd, {
    aria: t('referee.clubs.aria'), y: t('referee.clubs.y'),
    tip: (c) => t('referee.clubs.tip', { n: c.matches, got: num(c.cards / c.matches, 1), exp: num(c.expected / c.matches, 1), d: signed(c.perMatch, 1) }),
  });
  refRawTable(sec, clubs, 'clubs', (c) => [num(c.cards / c.matches, 2), num(c.expected / c.matches, 2), signed(c.perMatch, 2)]);
}

/* The clubs' results with him: won-drawn-lost, and points against the points the model expected before
   each match (3 P(win) + P(draw)), the mean per match: the expectation is itself a mean, so it evens out for
   any side over time, where a median would credit favourites (usually a win, now and then a loss). Points
   over rating change for the reader (PROJECT_STATUS.md, "Re-test 2026-12-06: referee x club in results":
   neither passes, points keep a little more of the spread). */
function refClubResults(sec, clubs, { league }) {
  const sd = pointsResidualSd(league);
  const outside = clubs.filter((c) => Math.abs(c.perMatch) > 1.96 * sd / Math.sqrt(c.matches)).length;
  refNoise(sec, 'results');
  sec.appendChild(el('p', 'explore-note explore-note--lead', t('referee.results.lead', {
    n: clubs.length, out: outside, chance: num(0.05 * clubs.length, 1),
  })));
  const wdl = (c) => `${c.wins}-${c.draws}-${c.losses}`;
  refFunnel(sec, clubs, sd, {
    aria: t('referee.results.aria'), y: t('referee.results.y'),
    tip: (c) => t('referee.results.tip', { n: c.matches, wdl: wdl(c), got: num(c.points / c.matches, 2), exp: num(c.expected / c.matches, 2), d: signed(c.perMatch, 2) }),
  });
  refRawTable(sec, clubs, 'results', (c) => [wdl(c), num(c.points / c.matches, 2), num(c.expected / c.matches, 2), signed(c.perMatch, 2)],
    ['wdl', 'got', 'exp', 'diff']);
}

/* A funnel: each club by matches with the referee (x) and its difference per match (y), crests as the
   marks, and the band chance alone gives a club with that many matches (1.96 sd / sqrt(n)). */
function refFunnel(sec, clubs, sd, { aria, y: yTitle, tip }) {
  const svg = svgEl('svg', { class: 'chart ref-funnel', role: 'group', 'aria-label': aria });
  sec.appendChild(svg);
  const width = Math.max(300, Math.min(760, Math.round(sec.getBoundingClientRect().width || 600)));
  const height = width < 480 ? 260 : 300;
  const pad = { top: 22, right: 18, bottom: 34, left: 36 };
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  const maxN = Math.max(...clubs.map((c) => c.matches)) + 1;
  const raw = Math.max(1, Math.max(...clubs.map((c) => Math.abs(c.perMatch)), 1.96 * sd / Math.sqrt(3)));
  // Round ticks, about four a side: 0.5 for cards, 2 or 5 for rating points.
  const tick = raw > 2 ? refNiceStep(raw / 4) : 0.5;
  const lim = Math.ceil(raw / tick) * tick;
  const right = width - pad.right;
  const bottom = height - pad.bottom;
  const x = (n) => pad.left + (n / maxN) * (right - pad.left);
  const y = (v) => pad.top + ((lim - Math.max(-lim, Math.min(lim, v))) / (2 * lim)) * (bottom - pad.top);
  // From n = 0, where chance allows any difference: the band fills the plot's height there.
  const upper = []; const lower = [];
  for (let n = 0; n <= maxN; n += 0.25) {
    const w = n ? 1.96 * sd / Math.sqrt(n) : Infinity;
    upper.push(`${x(n)},${y(w)}`);
    lower.unshift(`${x(n)},${y(-w)}`);
  }
  svg.appendChild(svgEl('polygon', { class: 'ref-funnel__band', points: [...upper, ...lower].join(' ') }));
  for (let v = -lim; v <= lim + 1e-9; v += tick) {
    svg.appendChild(svgEl('line', { class: v === 0 ? 'axis-line' : 'grid-line', x1: pad.left, x2: right, y1: y(v), y2: y(v) }));
    svg.appendChild(svgEl('text', { class: 'tick', x: pad.left - 6, y: y(v) + 3.5, 'text-anchor': 'end' })).textContent = v > 0 ? `+${num(v, v % 1 ? 1 : 0)}` : v < 0 ? `−${num(-v, v % 1 ? 1 : 0)}` : '0';
  }
  const nStep = maxN > 24 ? 10 : 5;
  for (let n = 0; n < maxN; n += nStep) {
    svg.appendChild(svgEl('text', { class: 'tick', x: x(n), y: bottom + 15, 'text-anchor': 'middle' })).textContent = String(n);
  }
  svg.appendChild(svgEl('text', { class: 'axis-title', x: pad.left, y: pad.top - 9 })).textContent = yTitle;
  svg.appendChild(svgEl('text', { class: 'axis-title', x: right, y: bottom + 30, 'text-anchor': 'end' })).textContent = t('referee.clubs.x');
  svg.appendChild(svgEl('text', { class: 'tick ref-funnel__bandlabel', x: x(0) + 4, y: pad.top + 12 })).textContent = t('referee.clubs.band');
  // Crests stay at their true height (the distance from the middle is what the chart says) and slide only
  // sideways, never as far as half a match, so a crest reads as its own match count. Close crests may
  // still overlap, but each keeps most of its badge in view (centres at least GAP apart where room allows).
  const R = 10;
  const GAP = 16;
  const cap = 0.45 * (x(1) - x(0));
  const marks = clubs.map((c) => ({ c, tx: x(c.matches), x: x(c.matches), y: y(c.perMatch) }));
  marks.sort((a, b) => a.tx - b.tx || a.y - b.y);
  for (let it = 0; it < 200; it++) {
    let moved = false;
    for (let i = 0; i < marks.length; i++) {
      for (let j = i + 1; j < marks.length; j++) {
        const a = marks[i]; const b = marks[j];
        const dy = Math.abs(b.y - a.y);
        if (dy >= GAP) continue;
        const need = Math.sqrt(GAP * GAP - dy * dy);
        const dx = b.x - a.x;
        if (Math.abs(dx) >= need - 0.01) continue;
        const dir = dx > 0 || (dx === 0 && b.tx >= a.tx) ? 1 : -1;
        const push = (need - Math.abs(dx)) / 2;
        a.x -= dir * push; b.x += dir * push;
        moved = true;
      }
    }
    for (const m of marks) m.x = Math.max(m.tx - cap, Math.min(m.tx + cap, Math.max(pad.left + R, Math.min(right - R, m.x))));
    if (!moved) break;
  }
  for (const { c, x: cx, y: cy } of marks) {
    const g = svgEl('g', { class: 'ref-funnel__club', tabindex: 0 });
    g.appendChild(svgEl('circle', { class: 'ref-funnel__ring', cx, cy, r: R }));
    g.appendChild(svgEl('image', { href: `/logos/${c.team_id}.webp`, x: cx - 8, y: cy - 8, width: 16, height: 16 }));
    const text = tip(c);
    g.setAttribute('aria-label', `${c.team}: ${text}`);
    attachTip(g, `<b>${esc(c.team)}</b><br>${esc(text)}`);
    svg.appendChild(g);
  }
}

/* The funnel's figures in a closed table: club, matches, then `kind`'s own columns (`keys`). */
function refRawTable(sec, clubs, kind, cells, keys = ['got', 'exp', 'diff']) {
  const raw = el('details', 'ref-page__raw');
  raw.appendChild(el('summary', '', t('referee.clubs.raw')));
  const table = el('table', 'ref-raw-table');
  const head = el('tr');
  head.append(el('th', '', t('referee.clubs.col.club')), el('th', 'num', t('referee.clubs.col.matches')));
  for (const key of keys) head.appendChild(el('th', 'num', t(`referee.${kind}.col.${key}`)));
  const thead = el('thead');
  thead.appendChild(head);
  const tbody = el('tbody');
  for (const c of clubs) {
    const tr = el('tr');
    const club = el('td', '');
    club.appendChild(refFixtureLabelClub(c));
    tr.append(club, el('td', 'num', String(c.matches)), ...cells(c).map((v) => el('td', 'num', v)));
    tbody.appendChild(tr);
  }
  table.append(thead, tbody);
  raw.appendChild(table);
  sec.appendChild(raw);
}

function refFixtureLabelClub(c) {
  const box = el('span', 'ref-fixture');
  const crest = teamLogo(c.team_id, c.team, true);
  if (crest) box.appendChild(crest);
  box.appendChild(el('span', 'ref-fixture__teams', c.team));
  return box;
}

/* 8. Every match, newest first, by season, a page at a time. */
function refPageMatches(box, ctx) {
  const { mine, series } = ctx;
  if (!mine.length) return;
  const sorted = [...mine].sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0));
  const sec = refSection(box, 'ref-page__matches', t('referee.matches.title'), t('referee.matches.lead', { n: sorted.length }), 'matches');
  const list = el('div', 'ref-matches');
  sec.appendChild(list);
  const pages = Math.ceil(sorted.length / REF_MATCHES_PER_PAGE);
  const draw = () => {
    const page = Math.min(state.refereeMatchesPage || 0, pages - 1);
    list.replaceChildren();
    let season = null;
    for (const m of sorted.slice(page * REF_MATCHES_PER_PAGE, (page + 1) * REF_MATCHES_PER_PAGE)) {
      if (m.season !== season) {
        season = m.season;
        list.appendChild(el('h4', 'ref-matches__season', String(season)));
      }
      const meta = el('span', 'ref-matches__meta');
      meta.appendChild(el('span', 'ref-appoint__when', `${refDate(m.date)}${m.league !== 'eliteserien' ? ' · OBOS-ligaen' : ''}`));
      const nums = el('span', 'ref-matches__nums');
      nums.appendChild(refereeCardPills(m.home_yellow + m.away_yellow, m.home_red + m.away_red));
      const pens = m.home_pens != null ? m.home_pens + m.away_pens : 0;
      if (pens > 0) nums.appendChild(el('span', 'ref-matches__pens', t('referee.matches.pens', { n: pens })));
      const x = series.get(String(m.match_id));
      if (x) {
        const diff = m.home_yellow + m.away_yellow + m.home_red + m.away_red - (x.home + x.away) / x.referee;
        const tick = el('span', `ref-matches__diff${diff > 0.05 ? ' ref-matches__diff--more' : ''}`, signed(diff, 1));
        tick.title = t('referee.matches.diffTip', { exp: num((x.home + x.away) / x.referee, 1) });
        nums.appendChild(tick);
      }
      meta.appendChild(nums);
      list.appendChild(refMatchButton('ref-matches__row ref-matches__match', m, [refFixtureLabel(m, `${m.home_goals}–${m.away_goals}`), meta], { allowPast: true }));
    }
    if (pages > 1) {
      list.appendChild(paginator(page, pages, (p) => {
        state.refereeMatchesPage = p;
        draw();
        sec.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }, true));
    }
  };
  draw();
}

/* The jump bar over the referee's sections (refJumpBar, explore-referees.js), under his header. */
function refPageJump(box) {
  refJumpBar(box, [...box.querySelectorAll('.ref-page__section[data-jump]')], box.querySelector('.ref-page__head'));
}

if (typeof module !== 'undefined') {
  module.exports = { refereeByFocus };
}
