/* ---------- PitchAPI lazy loaders & shared SVG visualisations ---------- */

const _pitchCache = new Map();

function _fetchPitchJson(url) {
  if (!_pitchCache.has(url)) {
    _pitchCache.set(
      url,
      fetch(url)
        .then((res) => (res.ok ? res.json() : null))
        .catch(() => null),
    );
  }
  return _pitchCache.get(url);
}

// The clubs' play styles of a season, and one played match's { extras, lineups }: slices of the season's
// files (slices.py), so a page reads the few KB it shows.
function fetchStyles(season) {
  if (!season || Number(season) < 2025) return Promise.resolve(null);
  return _fetchPitchJson(`/data/styles-${season}.json`);
}

function fetchMatchDetail(season, matchId) {
  return _fetchPitchJson(`/data/match/${season}/${matchId}.json`);
}

// Who played where and how long in every match, without their figures in it (a match's own file has them).
function fetchSeasonLineups(season) {
  if (!season || Number(season) < 2025) return Promise.resolve(null);
  return _fetchPitchJson(`/data/lineups-${season}-brief.json`);
}

// The running season's squads and injuries from fotmob (none for a past season: the fetch 404s to null).
function fetchSeasonSquads(season) {
  if (!season || Number(season) < 2025) return Promise.resolve(null);
  return _fetchPitchJson(`/data/squads-${season}.json`);
}

function fetchSeasonPlayers(season) {
  if (!season || Number(season) < 2025) return Promise.resolve(null);
  return _fetchPitchJson(`/data/players-${season}.json`);
}

/* The six corners of the play-style hexagon: how a club plays, not how good it is. Territory and box
   entries are left out: across the league they move with possession and xT almost one for one (r 0.92 to
   0.98), so they drew the same thing three times and made the shape a picture of strength. Attack on the
   right (the ball, danger, directness), the game without the ball on the left. `invert`: less is more
   (PPDA counts the passes a side allows before it acts). */
const PLAY_STYLE_AXES = [
  { key: 'possession_pct', label: 'style.axis.possession', fmt: (v) => `${Number(v).toFixed(1)} %` },
  { key: 'xt', label: 'style.axis.threat', fmt: (v) => `${Number(v).toFixed(2)} xT` },
  { key: 'direct_speed', label: 'style.axis.directness', fmt: (v) => `${Number(v).toFixed(2)} m/s` },
  { key: 'counterpress_5s', label: 'style.axis.counterpress', fmt: (v) => `${Number(v).toFixed(1)}` },
  { key: 'high_turnovers', label: 'style.axis.highTurnovers', fmt: (v) => `${Number(v).toFixed(1)}` },
  { key: 'ppda', label: 'style.axis.pressing', invert: true, fmt: (v) => `${Number(v).toFixed(1)} PPDA` },
];

/* How far out on its spoke a value sits, 0 to 1, with the league average at the middle ring (0.5): two
   standard deviations either side reach the rim and the centre, so one outlier (Glimt's 74 % field tilt)
   no longer squeezes the other fifteen together. Without a spread (older files), the min-max scale. */
const STYLE_SD_REACH = 2.5;
function stylePos(value, axis, { avg = null, sd = null, bounds = null } = {}) {
  if (value == null) return null;
  const mean = avg?.[axis.key];
  const spread = sd?.[axis.key];
  let p;
  if (mean != null && spread > 0) {
    p = 0.5 + ((value - mean) / spread) / (2 * STYLE_SD_REACH);
  } else {
    const [lo, hi] = bounds?.[axis.key] || [];
    p = hi > lo ? (value - lo) / (hi - lo) : 0.5;
  }
  if (axis.invert) p = 1 - p;
  return Math.max(0.06, Math.min(1, p));
}

/* A colour that reads as a dot on the panel: the kit's own unless it is pale. */
function styleDotColor(color, fallback) {
  return typeof kitInk === 'function' && kitInk(color) === '#ffffff' ? color : fallback;
}

function renderPlayStyleRadar(aStyle, bStyle, leagueAvg, bounds, {
  aName = '',
  bName = '',
  aColor = 'var(--home)',
  bColor = 'var(--away)',
  sd = null,
  title = '',
  note = '',
} = {}) {
  if (!aStyle) return null;
  const card = matchCard(title || t('style.title'), note || '');
  card.classList.add('style-card');
  const aDot = styleDotColor(aColor, 'var(--home)');
  let bDot = styleDotColor(bColor, 'var(--away)');
  if (bStyle && aDot === bDot) bDot = 'var(--away)';
  const scale = { avg: leagueAvg, sd, bounds };

  // The hexagon: rings at a quarter, half (the league average), three quarters and the rim.
  const W = 340;
  const H = 250;
  const cx = W / 2;
  const cy = 126;
  const R = 94;
  const n = PLAY_STYLE_AXES.length;
  const pt = (i, f) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / n;
    return [cx + Math.cos(a) * R * f, cy + Math.sin(a) * R * f];
  };
  const pts = (fs) => fs.map((f, i) => pt(i, f).map((v) => v.toFixed(1)).join(',')).join(' ');
  const svg = svgEl('svg', { class: 'style-radar', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': title || t('style.title') });
  for (const ring of [0.25, 0.5, 0.75, 1]) {
    svg.appendChild(svgEl('polygon', { class: `style-radar__grid${ring === 1 ? ' is-rim' : ''}`, points: pts(PLAY_STYLE_AXES.map(() => ring)) }));
  }
  PLAY_STYLE_AXES.forEach((axis, i) => {
    const [x, y] = pt(i, 1);
    svg.appendChild(svgEl('line', { class: 'style-radar__spoke', x1: cx, y1: cy, x2: x.toFixed(1), y2: y.toFixed(1) }));
    const [lx, ly] = pt(i, 1.1);
    const centred = Math.abs(lx - cx) < 1;
    const label = svgEl('text', {
      class: 'style-radar__label',
      x: (centred ? cx : lx + (lx > cx ? 5 : -5)).toFixed(1),
      y: (centred ? (ly < cy ? ly - 3 : ly + 11) : ly + 4).toFixed(1),
      'text-anchor': centred ? 'middle' : lx > cx ? 'start' : 'end',
    });
    label.textContent = t(axis.label);
    svg.appendChild(label);
  });
  // The league average is the middle ring by construction: drawn dashed, it is the reference line.
  if (leagueAvg) {
    svg.appendChild(svgEl('polygon', { class: 'style-radar__avg', points: pts(PLAY_STYLE_AXES.map((axis) => stylePos(leagueAvg[axis.key], axis, scale) ?? 0.5)) }));
  }
  const drawSide = (style, color, cls, name) => {
    const fs = PLAY_STYLE_AXES.map((axis) => stylePos(style[axis.key], axis, scale) ?? 0.06);
    svg.appendChild(svgEl('polygon', { class: `style-radar__poly ${cls}`, points: pts(fs), style: `fill: ${color}; stroke: ${color}` }));
    PLAY_STYLE_AXES.forEach((axis, i) => {
      const [x, y] = pt(i, fs[i]);
      const dot = svgEl('circle', { class: 'style-radar__dot', cx: x.toFixed(1), cy: y.toFixed(1), r: 3.4, style: `fill: ${color}` });
      const v = style[axis.key];
      const rank = style.ranks?.[axis.key];
      if (v != null && typeof attachTip === 'function') {
        attachTip(dot, `<b>${esc(name)}</b> · ${esc(t(axis.label))}<br>${esc(axis.fmt(v))}${rank != null ? ` · ${esc(t('style.rank', { n: rank }))}` : ''}`);
      }
      svg.appendChild(dot);
    });
  };
  if (bStyle) drawSide(bStyle, bDot, 'style-radar__poly--b', bName);
  drawSide(aStyle, aDot, 'style-radar__poly--a', aName);
  card.appendChild(svg);

  // The key: who is which colour, and the dashed average.
  const legend = el('div', 'style-legend');
  const item = (label, color, dashed = false) => {
    const span = el('span', 'style-legend__item');
    const sw = el('i', `style-legend__swatch${dashed ? ' is-dashed' : ''}`);
    sw.style.setProperty('--swatch', color);
    span.append(sw, document.createTextNode(label));
    legend.appendChild(span);
  };
  if (aName) item(aName, aDot);
  if (bStyle && bName) item(bName, bDot);
  if (leagueAvg) item(t('style.leagueAvg'), 'var(--ink-faint)', true);
  card.appendChild(legend);

  // The numbers behind it, folded: the technical names and units live here only.
  const more = el('details', 'style-numbers');
  more.appendChild(el('summary', '', t('style.numbers')));
  const table = el('div', 'style-numbers__rows');
  for (const axis of PLAY_STYLE_AXES) {
    const row = el('div', 'style-numbers__row');
    const val = (style) => {
      const cell = el('span', 'style-numbers__val', style?.[axis.key] != null ? axis.fmt(style[axis.key]) : '–');
      const rank = style?.ranks?.[axis.key];
      if (rank != null) cell.appendChild(el('em', '', t('style.rank', { n: rank })));
      return cell;
    };
    row.append(val(aStyle), el('span', 'style-numbers__label', t(axis.label)));
    if (bStyle) row.appendChild(val(bStyle));
    else if (leagueAvg) row.appendChild(el('span', 'style-numbers__val is-avg', leagueAvg[axis.key] != null ? axis.fmt(leagueAvg[axis.key]) : '–'));
    table.appendChild(row);
  }
  more.appendChild(table);
  card.appendChild(more);
  return card;
}

function renderMomentumWave(momentum, {
  homeName = '',
  awayName = '',
  homeColor = 'var(--home)',
  awayColor = 'var(--away)',
  shots = [],
  events = null,
} = {}) {
  if (!Array.isArray(momentum) || !momentum.length) return null;
  const card = matchCard(t('match.flow.momentum'), '');
  card.classList.add('momentum-card');
  homeColor = styleDotColor(homeColor, 'var(--home)');
  awayColor = styleDotColor(awayColor, 'var(--away)');
  if (homeColor === awayColor) awayColor = 'var(--away)';

  // Drawn about as wide as it shows, so marks keep their size: narrower on phones.
  const narrow = typeof matchMedia === 'function' && matchMedia('(max-width: 760px)').matches;
  const W = narrow ? 440 : 660;
  const H = 168;
  const pad = { top: 26, right: 10, bottom: 26, left: 10 };
  const pw = W - pad.left - pad.right;
  const midY = pad.top + (H - pad.top - pad.bottom) / 2;
  const halfH = (H - pad.top - pad.bottom) / 2 - 4;
  const maxMin = Math.max(92, ...momentum.map(([m]) => Number(m) || 0));
  const xOf = (m) => pad.left + (Math.min(maxMin, Math.max(0, Number(m))) / maxMin) * pw;

  const svg = svgEl('svg', { class: 'momentum-svg', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': t('match.flow.momentum') });
  svg.appendChild(svgEl('line', { class: 'momentum-mid', x1: pad.left, x2: W - pad.right, y1: midY, y2: midY }));
  const htX = xOf(45);
  svg.appendChild(svgEl('line', { class: 'momentum-ht', x1: htX, x2: htX, y1: pad.top, y2: H - pad.bottom }));

  // One smooth line through the minutes, filled to the middle: above it in the home colour,
  // below in the away colour (the same path, clipped to each half).
  const pts = [...momentum]
    .filter(([m]) => Number.isFinite(Number(m)))
    .sort((p, q) => p[0] - q[0])
    .map(([m, v]) => [xOf(m), midY - (Math.max(-100, Math.min(100, Number(v) || 0)) / 100) * halfH]);
  if (pts.length > 1) {
    let d = `M${pts[0][0].toFixed(1)},${midY.toFixed(1)} L${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
    for (let i = 0; i < pts.length - 1; i += 1) {
      const p0 = pts[Math.max(0, i - 1)];
      const p1 = pts[i];
      const p2 = pts[i + 1];
      const p3 = pts[Math.min(pts.length - 1, i + 2)];
      const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
      const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
      d += ` C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
    }
    d += ` L${pts[pts.length - 1][0].toFixed(1)},${midY.toFixed(1)} Z`;
    const uid = `mw${Math.random().toString(36).slice(2, 8)}`;
    const defs = svgEl('defs', {});
    const clipTop = svgEl('clipPath', { id: `${uid}t` });
    clipTop.appendChild(svgEl('rect', { x: 0, y: 0, width: W, height: midY }));
    const clipBot = svgEl('clipPath', { id: `${uid}b` });
    clipBot.appendChild(svgEl('rect', { x: 0, y: midY, width: W, height: H - midY }));
    defs.append(clipTop, clipBot);
    svg.appendChild(defs);
    svg.appendChild(svgEl('path', { class: 'momentum-area', d, 'clip-path': `url(#${uid}t)`, style: `fill: ${homeColor}` }));
    svg.appendChild(svgEl('path', { class: 'momentum-area', d, 'clip-path': `url(#${uid}b)`, style: `fill: ${awayColor}` }));
  }
  // Invisible minute strips carry the tooltips.
  if (typeof attachTip === 'function') {
    const stripW = pw / Math.max(momentum.length, 1);
    for (const [m, val] of momentum) {
      if (!val) continue;
      const hit = svgEl('rect', { class: 'momentum-hit', x: (xOf(m) - stripW / 2).toFixed(1), y: pad.top, width: stripW.toFixed(1), height: H - pad.top - pad.bottom });
      attachTip(hit, `<b>${Math.round(m)}'</b> · ${esc(val > 0 ? homeName : awayName)}`);
      svg.appendChild(hit);
    }
  }

  // Goals and red cards from the lineup events, on each side's edge: home above, away below.
  const marks = (events || []).filter((e) => _isGoal(e) || e.kind === 'red' || e.kind === 'second');
  if (marks.length) {
    const placed = { home: [], away: [] };
    for (const e of marks) {
      const x = xOf(_minuteValue(e.min));
      let lane = 0;
      while (placed[e.side].some((u) => u.lane === lane && Math.abs(u.x - x) < 22)) lane += 1;
      placed[e.side].push({ x, lane });
      const y = e.side === 'home' ? pad.top - 13 + lane * 21 : H - pad.bottom + 13 - lane * 21;
      const color = e.side === 'home' ? homeColor : awayColor;
      const g = svgEl('g', { class: `momentum-event is-${e.kind}`, transform: `translate(${x.toFixed(1)} ${y.toFixed(1)})` });
      if (_isGoal(e)) {
        // The ball icon used everywhere else, on a disc in the side's colour.
        g.appendChild(svgEl('circle', { r: 10, style: `fill: ${color}` }));
        const ball = _lineupIcon('goal');
        for (const [k, v] of Object.entries({ x: -8, y: -8, width: 16, height: 16 })) ball.setAttribute(k, v);
        ball.style.color = kitInk(color);
        g.appendChild(ball);
      } else {
        if (e.kind === 'second') g.appendChild(svgEl('rect', { x: -5, y: -6, width: 7, height: 10, rx: 1.2, class: 'momentum-event__yellow' }));
        g.appendChild(svgEl('rect', { x: -2.5, y: -4.5, width: 7, height: 10, rx: 1.2, class: 'momentum-event__red' }));
      }
      if (typeof attachTip === 'function') {
        const what = e.kind === 'og' ? t('match.flow.ownGoal') : _isGoal(e) ? t('match.flow.goal') : e.kind === 'second' ? t('match.lineups.secondYellow') : t('match.lineups.red');
        attachTip(g, `<b>${esc(e.min)}' ${what}${e.score ? ` ${e.score}` : ''}</b> · ${esc(e.name)}${e.kind === 'pen' ? ` (${t('match.lineups.penShort')})` : ''}`);
      }
      svg.appendChild(g);
    }
  }
  // Without lineup events: goal pins from the shots.
  for (const s of marks.length ? [] : shots || []) {
    const [min, side, , , xg, , goal, og, , , , player] = s;
    if (!goal) continue;
    const scorerSide = og ? 1 - side : side;
    const gx = xOf(min);
    const gy = scorerSide === 0 ? pad.top - 7 : H - pad.bottom + 7;
    const dot = svgEl('circle', {
      class: 'momentum-goal',
      cx: gx.toFixed(1),
      cy: gy.toFixed(1),
      r: 4.2,
      style: `fill: ${scorerSide === 0 ? homeColor : awayColor}`,
    });
    if (typeof attachTip === 'function') {
      attachTip(dot, `<b>${min}' ${t('match.flow.goal')}</b>${player ? ` · ${esc(player)}` : ''} (${Number(xg || 0).toFixed(2)} xG)`);
    }
    svg.appendChild(dot);
  }

  card.appendChild(svg);
  // The minute axis as text under the chart, so it reads the same size on every screen.
  const axis = el('div', 'momentum-axis');
  axis.append(el('span', '', "0'"), el('span', '', t('match.flow.ht')), el('span', '', "90'"));
  card.appendChild(axis);
  const leg = el('div', 'style-legend');
  const mk = (name, color) => {
    const s = el('span', 'style-legend__item');
    const sw = el('i', 'style-legend__swatch');
    sw.style.setProperty('--swatch', color);
    s.append(sw, document.createTextNode(name));
    return s;
  };
  leg.append(mk(homeName, homeColor), mk(awayName, awayColor));
  card.appendChild(leg);
  return card;
}

function renderShotMap(shots, {
  homeName = '',
  awayName = '',
  homeColor = 'var(--home)',
  awayColor = 'var(--away)',
} = {}) {
  if (!Array.isArray(shots) || !shots.length) return null;
  const card = matchCard(t('match.flow.shotMap'), '');
  card.classList.add('shotmap-card');
  homeColor = styleDotColor(homeColor, 'var(--home)');
  awayColor = styleDotColor(awayColor, 'var(--away)');
  if (homeColor === awayColor) awayColor = 'var(--away)';

  // Each side's shots in two numbers first: how many, and their chance quality.
  const tally = [0, 1].map((side) => {
    const mine = shots.filter((x) => x[1] === side);
    return {
      n: mine.length,
      xg: mine.reduce((acc, x) => acc + (Number(x[4]) || 0), 0),
    };
  });
  const sum = el('div', 'shotmap-sum');
  for (const [side, name, color] of [[0, homeName, homeColor], [1, awayName, awayColor]]) {
    const col = el('div', `shotmap-sum__side is-${side ? 'a' : 'h'}`);
    col.style.setProperty('--c', color);
    col.appendChild(el('span', 'shotmap-sum__name', name));
    const figs = el('div', 'shotmap-sum__figs');
    for (const [v, label] of [[tally[side].n, t('match.flow.shots')], [tally[side].xg.toFixed(1), 'xG']]) {
      const f = el('span', 'shotmap-sum__fig');
      f.append(el('b', '', String(v)), el('small', '', label));
      figs.appendChild(f);
    }
    col.appendChild(figs);
    sum.appendChild(col);
  }
  card.appendChild(sum);

  // 105 x 68 pitch scaled 4x -> 420 x 272 with 12px margin
  const S = 4;
  const M = 12;
  const W = 105 * S + 2 * M;
  const H = 68 * S + 2 * M;
  const px = (x) => M + x * S;
  const py = (y) => M + y * S;

  const svg = svgEl('svg', { class: 'shotmap-svg', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': t('match.flow.shotMap') });
  svg.appendChild(svgEl('rect', { class: 'pitch-bg', x: M, y: M, width: 105 * S, height: 68 * S, rx: 4 }));
  // Halfway line & center circle
  svg.appendChild(svgEl('line', { class: 'pitch-line', x1: px(52.5), x2: px(52.5), y1: py(0), y2: py(68) }));
  svg.appendChild(svgEl('circle', { class: 'pitch-line', cx: px(52.5), cy: py(34), r: 9.15 * S }));
  // Left & right penalty areas (16.5m deep, 40.32m wide) + 6-yard boxes
  for (const left of [true, false]) {
    const bx = left ? 0 : 105 - 16.5;
    const sx = left ? 0 : 105 - 5.5;
    svg.appendChild(svgEl('rect', { class: 'pitch-line', x: px(bx), y: py(34 - 20.16), width: 16.5 * S, height: 40.32 * S }));
    svg.appendChild(svgEl('rect', { class: 'pitch-line', x: px(sx), y: py(34 - 9.16), width: 5.5 * S, height: 18.32 * S }));
    svg.appendChild(svgEl('circle', { class: 'pitch-spot', cx: px(left ? 11 : 94), cy: py(34), r: 1.8 }));
  }

  // Draw non-goals first, then goals on top
  const ordered = [...shots].sort((a, b) => (a[6] || 0) - (b[6] || 0));
  for (const s of ordered) {
    const [min, side, rawX, rawY, xg, xgot, goal, og, onTarget, situation, shotType, player] = s;
    if (rawX == null || rawY == null) continue;
    // Home attacks right (x), Away attacks left (105 - x, 68 - y)
    const x = side === 0 ? rawX : 105 - rawX;
    const y = side === 0 ? rawY : 68 - rawY;
    const r = Math.max(3.2, 2.8 + 11.5 * Math.sqrt(Math.max(0, Number(xg) || 0)));
    const color = side === 0 ? homeColor : awayColor;
    const cls = goal ? 'shot-dot is-goal' : onTarget ? 'shot-dot is-ontarget' : 'shot-dot';
    const circle = svgEl('circle', {
      class: cls,
      cx: px(x).toFixed(1),
      cy: py(y).toFixed(1),
      r: r.toFixed(1),
      style: `fill: ${color}; stroke: ${goal ? 'var(--ink)' : color}`,
    });
    if (typeof attachTip === 'function') {
      const sideName = side === 0 ? homeName : awayName;
      const xgotTxt = xgot != null ? ` · ${Number(xgot).toFixed(2)} xGOT` : '';
      const outcomeTxt = goal ? (og ? t('match.flow.ownGoal') : t('match.flow.goal')) : onTarget ? t('match.flow.onTarget') : t('match.flow.offTarget');
      const extra = [situation, shotType].filter(Boolean).join(' · ');
      attachTip(circle, `<b>${min}' ${esc(player || sideName)}</b><br>${outcomeTxt} · ${Number(xg || 0).toFixed(2)} xG${xgotTxt}${extra ? `<br>${esc(extra)}` : ''}`);
    }
    svg.appendChild(circle);
  }

  card.appendChild(svg);
  const foot = el('div', 'shotmap-foot');
  foot.append(
    el('span', 'shotmap-foot__dir', `← ${awayName}`),
    el('span', 'shotmap-foot__dir', `${homeName} →`),
  );
  card.appendChild(foot);
  // The key as marks, not a sentence: dot size is the chance (xG), a ring is a goal.
  const key = el('p', 'shotmap-key');
  const item = (marks, label) => {
    const span = el('span', 'shotmap-key__item');
    for (const m of marks) span.appendChild(el('i', `shotmap-key__dot ${m}`));
    span.appendChild(document.createTextNode(label));
    key.appendChild(span);
  };
  item(['is-s', 'is-l'], 'xG');
  item(['is-goal'], t('match.flow.goal'));
  card.appendChild(key);
  return card;
}

function renderMatchStatsCard(stats, advanced, {
  homeName = '',
  awayName = '',
  homeColor = 'var(--home)',
  awayColor = 'var(--away)',
} = {}) {
  const groups = { play: [], shots: [], model: [] };
  const push = (group, label, pair, fmt = (v) => String(v), invert = false) => {
    if (!pair || pair[0] == null || pair[1] == null) return;
    groups[group].push({ label, h: Number(pair[0]), a: Number(pair[1]), fmt, invert });
  };
  const int = (v) => String(Math.round(v));
  if (stats) {
    push('play', t('match.stats.possession'), stats.possession, (v) => `${Math.round(v)} %`);
    push('play', t('match.stats.touchesBox'), stats.touches_opp_box, int);
    push('play', t('match.stats.corners'), stats.corners, int);
    push('shots', t('match.stats.shotsOnTarget'), stats.shots_on_target, int);
    push('shots', t('match.stats.shotsInBox'), stats.shots_inside_box, int);
    push('shots', t('match.stats.bigChances'), stats.big_chances, int);
    push('shots', t('match.stats.saves'), stats.saves, int);
  }
  if (advanced) {
    push('play', t('match.stats.fieldTilt'), advanced.field_tilt, (v) => `${Math.round(v)} %`);
  }
  if (!Object.values(groups).some((g) => g.length)) return null;

  const card = matchCard(t('match.stats.title'), `${homeName} – ${awayName}`);
  card.classList.add('mstats-card');
  card.style.setProperty('--home-c', homeColor);
  card.style.setProperty('--away-c', awayColor);
  card.style.setProperty('--home-ink', kitInk(homeColor));
  card.style.setProperty('--away-ink', kitInk(awayColor));
  // A white or pale kit vanishes as a bar on a light card: such a side's bars go slate instead.
  card.style.setProperty('--home-bar', kitInk(homeColor) === '#ffffff' ? homeColor : '#94a3b8');
  card.style.setProperty('--away-bar', kitInk(awayColor) === '#ffffff' ? awayColor : '#94a3b8');
  // Possession first, as one wide bar with each side's share inside it.
  const poss = stats?.possession;
  const hasPoss = poss && poss[0] != null && poss[1] != null;
  if (hasPoss) {
    const box = el('div', 'mstats-poss');
    box.appendChild(el('span', 'mstats-poss__label', t('match.stats.possession')));
    const bar = el('div', 'mstats-poss__bar');
    const h = el('span', 'is-h', `${Math.round(poss[0])}%`);
    const a = el('span', 'is-a', `${Math.round(poss[1])}%`);
    h.style.flexGrow = String(Math.max(1, Number(poss[0])));
    a.style.flexGrow = String(Math.max(1, Number(poss[1])));
    bar.append(h, a);
    box.appendChild(bar);
    card.appendChild(box);
  }
  const shownBig = new Set(hasPoss ? [t('match.stats.possession')] : []);
  const wrap = el('div', 'mstats-groups');
  for (const [key, all] of Object.entries(groups)) {
    const rows = all.filter((r) => !shownBig.has(r.label));
    if (!rows.length) continue;
    const box = el('div', 'mstats-group');
    box.appendChild(el('h4', 'mstats-group__title', t(`match.stats.group.${key}`)));
    for (const r of rows) {
      const lead = r.h === r.a ? '' : (r.invert ? r.h < r.a : r.h > r.a) ? 'h' : 'a';
      const item = el('div', `mstats-row${lead ? ` lead-${lead}` : ''}`);
      const top = el('div', 'mstats-row__top');
      top.append(
        el('span', `mstats-row__val is-h${lead === 'h' ? ' is-lead' : ''}`, r.fmt(r.h)),
        el('span', 'mstats-row__label', r.label),
        el('span', `mstats-row__val is-a${lead === 'a' ? ' is-lead' : ''}`, r.fmt(r.a)),
      );
      item.appendChild(top);
      // No bar under each row: the leader's figure is marked, and the possession bar carries the one picture.
      box.appendChild(item);
    }
    wrap.appendChild(box);
  }
  card.appendChild(wrap);
  return card;
}

const _SURNAME_PREFIXES = new Set([
  'van', 'von', 'de', 'da', 'di', 'del', 'dos', 'der', 'den',
  'el', 'al', 'af', 'av', 'st.', 'sankt', 'la', 'le',
]);

function pitchPlayerName(fullName) {
  const s = String(fullName || '').trim();
  if (!s) return '–';
  const parts = s.split(/\s+/);
  if (parts.length <= 1) return parts[0];
  const prev = parts[parts.length - 2].toLowerCase();
  if (_SURNAME_PREFIXES.has(prev)) {
    return `${parts[parts.length - 2]} ${parts[parts.length - 1]}`;
  }
  return parts[parts.length - 1];
}

function kitInk(color) {
  const m = typeof color === 'string' && /^#([0-9a-f]{6})$/i.exec(color.trim());
  if (!m) return '#ffffff';
  const hex = m[1];
  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);
  const lum = 0.299 * r + 0.587 * g + 0.114 * b;
  return lum > 165 ? '#0f1828' : '#ffffff';
}

function _lineLateralFracs(k) {
  if (k <= 1) return [0.5];
  if (k === 2) return [0.375, 0.625];
  if (k === 3) return [0.25, 0.5, 0.75];
  if (k === 4) return [0.125, 0.375, 0.625, 0.875];
  return Array.from({ length: k }, (_, j) => j / (k - 1));
}

function formationPositions(starters, formation, side = 'home') {
  if (!Array.isArray(starters) || !starters.length) return [];
  const hasPosIds = starters.every((p) => Number.isInteger(p?.[2]) && p[2] >= 11)
    && starters.some((p) => p[2] >= 30);

  let norm = [];
  if (hasPosIds) {
    const parsed = starters.map((p) => {
      const pid = p[2];
      if (pid === 11) return { row: 1, col: 5 };
      return { row: Math.floor(pid / 10), col: pid % 10 };
    });
    const maxRow = Math.max(10, ...parsed.map((x) => x.row));
    norm = parsed.map(({ row, col }) => ({
      d: row <= 1 ? 0 : (row - 1) / (maxRow - 1),
      u: Math.max(0, Math.min(1, (col - 1) / 8)),
    }));
  } else {
    const parts = String(formation || '').split('-').map(Number).filter((n) => Number.isFinite(n) && n > 0);
    const lines = (1 + parts.reduce((a, b) => a + b, 0) === starters.length)
      ? [1, ...parts]
      : [1, 4, 4, Math.max(1, starters.length - 9)];
    const L = lines.length;
    let idx = 0;
    for (let i = 0; i < L && idx < starters.length; i++) {
      const count = Math.min(lines[i], starters.length - idx);
      const d = L > 1 ? i / (L - 1) : 0;
      const us = _lineLateralFracs(count);
      for (let j = 0; j < count; j++) {
        norm.push({ d, u: us[j] });
        idx += 1;
      }
    }
    while (norm.length < starters.length) norm.push({ d: 0.5, u: 0.5 });
  }

  const isHome = side !== 'away';
  return starters.map((player, i) => {
    const { d, u } = norm[i];
    const hx = isHome ? 6.5 + d * 38 : 93.5 - d * 38;
    // Kept off the touchlines, so a wing-back's marker and its pill stay on the pitch.
    const hy = isHome ? 13 + (1 - u) * 74 : 13 + u * 74;
    const vx = isHome ? 12 + u * 76 : 12 + (1 - u) * 76;
    const vy = isHome ? 6.5 + d * 38 : 93.5 - d * 38;
    return { player, hx, hy, vx, vy };
  });
}

function _buildLineupPitchSvg(vertical) {
  const cls = vertical ? 'lineup-pitch__svg lineup-pitch__svg--v' : 'lineup-pitch__svg lineup-pitch__svg--h';
  if (!vertical) {
    // 1050 x 680 horizontal pitch (outer rect: 24,24 -> 1002 x 632)
    const svg = svgEl('svg', { class: cls, viewBox: '0 0 1050 680', 'aria-hidden': 'true' });
    const add = (tag, attrs) => svg.appendChild(svgEl(tag, attrs));
    add('rect', { class: 'lineup-pitch__line', x: 24, y: 24, width: 1002, height: 632, rx: 4 });
    // Halfway line, center circle & spot
    add('line', { class: 'lineup-pitch__line', x1: 525, y1: 24, x2: 525, y2: 656 });
    add('circle', { class: 'lineup-pitch__line', cx: 525, cy: 340, r: 87 });
    add('circle', { class: 'lineup-pitch__spot', cx: 525, cy: 340, r: 3.5 });
    // Left & right penalty boxes, 6-yard boxes, penalty spots, arcs & goals
    add('rect', { class: 'lineup-pitch__line', x: 24, y: 148, width: 158, height: 384 });
    add('rect', { class: 'lineup-pitch__line', x: 24, y: 253, width: 53, height: 174 });
    add('circle', { class: 'lineup-pitch__spot', cx: 129, cy: 340, r: 3 });
    add('path', { class: 'lineup-pitch__line', d: 'M 182 271 A 87 87 0 0 1 182 409' });
    add('rect', { class: 'lineup-pitch__line', x: 12, y: 305, width: 12, height: 70 });

    add('rect', { class: 'lineup-pitch__line', x: 868, y: 148, width: 158, height: 384 });
    add('rect', { class: 'lineup-pitch__line', x: 973, y: 253, width: 53, height: 174 });
    add('circle', { class: 'lineup-pitch__spot', cx: 921, cy: 340, r: 3 });
    add('path', { class: 'lineup-pitch__line', d: 'M 868 271 A 87 87 0 0 0 868 409' });
    add('rect', { class: 'lineup-pitch__line', x: 1026, y: 305, width: 12, height: 70 });
    // Corner arcs
    add('path', { class: 'lineup-pitch__line', d: 'M 24 38 A 14 14 0 0 0 38 24' });
    add('path', { class: 'lineup-pitch__line', d: 'M 1012 24 A 14 14 0 0 0 1026 38' });
    add('path', { class: 'lineup-pitch__line', d: 'M 24 642 A 14 14 0 0 1 38 656' });
    add('path', { class: 'lineup-pitch__line', d: 'M 1012 656 A 14 14 0 0 1 1026 642' });
    return svg;
  }

  // 680 x 1160 vertical pitch (outer rect: 24,24 -> 632 x 1112)
  const svg = svgEl('svg', { class: cls, viewBox: '0 0 680 1160', 'aria-hidden': 'true' });
  const add = (tag, attrs) => svg.appendChild(svgEl(tag, attrs));
  add('rect', { class: 'lineup-pitch__line', x: 24, y: 24, width: 632, height: 1112, rx: 4 });
  add('line', { class: 'lineup-pitch__line', x1: 24, y1: 580, x2: 656, y2: 580 });
  add('circle', { class: 'lineup-pitch__line', cx: 340, cy: 580, r: 84 });
  add('circle', { class: 'lineup-pitch__spot', cx: 340, cy: 580, r: 3.5 });
  // Top & bottom penalty boxes, 6-yard boxes, penalty spots, arcs & goals
  add('rect', { class: 'lineup-pitch__line', x: 148, y: 24, width: 384, height: 164 });
  add('rect', { class: 'lineup-pitch__line', x: 253, y: 24, width: 174, height: 55 });
  add('circle', { class: 'lineup-pitch__spot', cx: 340, cy: 134, r: 3 });
  add('path', { class: 'lineup-pitch__line', d: 'M 274 188 A 84 84 0 0 0 406 188' });
  add('rect', { class: 'lineup-pitch__line', x: 305, y: 12, width: 70, height: 12 });

  add('rect', { class: 'lineup-pitch__line', x: 148, y: 972, width: 384, height: 164 });
  add('rect', { class: 'lineup-pitch__line', x: 253, y: 1081, width: 174, height: 55 });
  add('circle', { class: 'lineup-pitch__spot', cx: 340, cy: 1026, r: 3 });
  add('path', { class: 'lineup-pitch__line', d: 'M 274 972 A 84 84 0 0 1 406 972' });
  add('rect', { class: 'lineup-pitch__line', x: 305, y: 1136, width: 70, height: 12 });
  // Corner arcs
  add('path', { class: 'lineup-pitch__line', d: 'M 38 24 A 14 14 0 0 1 24 38' });
  add('path', { class: 'lineup-pitch__line', d: 'M 642 24 A 14 14 0 0 0 656 38' });
  add('path', { class: 'lineup-pitch__line', d: 'M 24 1122 A 14 14 0 0 1 38 1136' });
  add('path', { class: 'lineup-pitch__line', d: 'M 656 1122 A 14 14 0 0 0 642 1136' });
  return svg;
}

/* Whether any player of the match has a rating. */
function lineupRated(lineup) {
  return ['home', 'away'].some((side) => [...(lineup?.[side]?.starters || []), ...(lineup?.[side]?.subs || [])].some((row) => row[4] != null));
}

function pitchMetricPill(player, mode = 'rating', isMotm = false) {
  if (!Array.isArray(player)) return null;
  const [, , , , rating, , , , xg, , vaep] = player;
  if (mode === 'vaep') {
    if (vaep == null) return null;
    const v = Number(vaep);
    const cls = v >= 0.15 ? 'is-vaep-pos' : v <= -0.15 ? 'is-vaep-neg' : 'is-vaep-flat';
    return { text: `${v >= 0 ? '+' : ''}${v.toFixed(2)}`, cls, star: false };
  }
  if (mode === 'xg') {
    if (xg == null || Number(xg) <= 0) return null;
    return { text: Number(xg).toFixed(2), cls: 'is-xg', star: false };
  }
  if (rating == null) return null;
  const cls = [lineupRatingClass(rating), isMotm ? 'is-motm' : ''].filter(Boolean).join(' ');
  return { text: Number(rating).toFixed(1), cls, star: Boolean(isMotm) };
}

function playerPosCode(posId) {
  if (posId == null) return null;
  const n = Number(posId);
  if (n === 0 || n === 11) return 'gk';
  if (n === 1 || (n >= 30 && n < 60)) return 'def';
  if (n === 2 || (n >= 60 && n < 100)) return 'mid';
  if (n === 3 || n >= 100) return 'fwd';
  return null;
}

function shotsForPlayer(shots, sideKey, playerName) {
  if (!Array.isArray(shots) || !shots.length || !playerName) return [];
  const wantSide = sideKey === 'home' ? 0 : 1;
  const norm = String(playerName).trim().toLowerCase();
  const sideShots = shots.filter((s) => s && s[1] === wantSide && s[11]);
  const exact = sideShots.filter((s) => String(s[11]).trim().toLowerCase() === norm);
  if (exact.length) return exact;
  const last = norm.split(/\s+/).pop();
  if (!last || last.length < 3) return [];
  return sideShots.filter((s) => String(s[11]).trim().toLowerCase().split(/\s+/).pop() === last);
}

/* Lineup row element 12 (format 2): captain, events, swap partner, match stats. */
function lineupExt(row) {
  const ext = Array.isArray(row) ? row[12] : null;
  return ext && typeof ext === 'object' ? ext : {};
}

// Minute a starter went off: the event's minute, else inferred from minutes played.
function lineupOffMinute(row) {
  const ext = lineupExt(row);
  if (ext.off != null) return String(ext.off);
  const mins = row?.[5];
  return mins != null && mins > 0 && mins < 90 ? String(mins) : null;
}

// 'red', 'second' (second yellow), 'yellow' or null.
function lineupCardKind(row) {
  const ext = lineupExt(row);
  const reds = ext.r?.length || 0;
  const yellows = ext.y?.length || 0;
  if (reds) return yellows >= 2 || (yellows && ext.y.includes(ext.r[0])) ? 'second' : 'red';
  return yellows ? 'yellow' : null;
}

function _pct(pair) {
  return Array.isArray(pair) && pair[1] > 0 ? Math.round((100 * pair[0]) / pair[1]) : null;
}

// Grouped match stats for the player modal; groups with nothing recorded are left out.
function playerMatchStatGroups(row) {
  const st = lineupExt(row).s;
  if (!st || typeof st !== 'object') return [];
  const num = (k) => (typeof st[k] === 'number' ? st[k] : null);
  const pair = (k) => (Array.isArray(st[k]) && st[k].length === 2 ? st[k] : null);
  const ratio = (k) => {
    const v = pair(k);
    if (!v || !v[1]) return null;
    return { text: `${v[0]}/${v[1]}`, pct: _pct(v) };
  };
  const isGk = Number(row?.[2]) === 0 || Number(row?.[2]) === 11;
  const duelTotal = (num('dw') ?? 0) + (num('dl') ?? 0);
  const duels = duelTotal > 0 ? { text: `${num('dw') ?? 0}/${duelTotal}`, pct: _pct([num('dw') ?? 0, duelTotal]) } : null;
  const groups = [
    ['keeping', isGk ? [
      ['saves', num('sav')],
      ['goalsPrevented', num('gpr') != null ? `${num('gpr') >= 0 ? '+' : ''}${num('gpr').toFixed(2)}` : null],
      ['conceded', num('gc')],
    ] : []],
    ['passing', [
      ['passes', ratio('pas')],
      ['keyPasses', num('kp')],
      ['finalThird', num('ft')],
      ['longBalls', ratio('lb')],
    ]],
    ['attack', isGk ? [] : [
      ['shots', num('sh') > 0 ? { text: `${num('sot') ?? 0}/${num('sh')}`, pct: _pct([num('sot') ?? 0, num('sh')]) } : null],
      ['dribbles', ratio('drb')],
      ['touches', num('tch')],
      ['boxTouches', num('box')],
    ]],
    ['defending', [
      ['tackles', num('tkl')],
      ['interceptions', num('int')],
      ['recoveries', num('rec')],
      ['clearances', num('clr')],
      ['blocks', num('blk')],
    ]],
    ['duels', [
      ['duelsWon', duels],
      ['aerials', ratio('aer')],
      ['fouls', num('fls')],
      ['fouled', num('fld')],
    ]],
  ];
  // Zeros say nothing at a glance: only what the player did is listed (a keeper's saves excepted).
  const shown = (k, v) => (v != null && v !== 0 && v !== '0') || (k === 'saves' && v === 0);
  return groups
    .map(([key, rows]) => ({ key, rows: rows.filter(([k, v]) => shown(k, v)) }))
    .filter((g) => g.rows.length);
}

function _cardIcon(kind) {
  const svg = svgEl('svg', { class: `lineup-icon lineup-icon--card is-${kind}`, viewBox: '0 0 12 14', 'aria-hidden': 'true' });
  if (kind === 'second') {
    svg.appendChild(svgEl('rect', { x: 1, y: 0.8, width: 7, height: 10, rx: 1.2, fill: '#facc15' }));
    svg.appendChild(svgEl('rect', { x: 4, y: 3.2, width: 7, height: 10, rx: 1.2, fill: '#ef4444', stroke: '#0f172a', 'stroke-width': 0.6 }));
  } else {
    svg.appendChild(svgEl('rect', { x: 2.5, y: 1.5, width: 7, height: 11, rx: 1.2, fill: kind === 'yellow' ? '#facc15' : '#ef4444' }));
  }
  return svg;
}

function _captainBadge(cls) {
  // The C is drawn, not typed: a glyph sits off-centre by the font's own metrics.
  const b = el('span', cls);
  b.title = t('match.lineups.captain');
  b.setAttribute('aria-label', t('match.lineups.captain'));
  const svg = svgEl('svg', { viewBox: '0 0 12 12', 'aria-hidden': 'true' });
  svg.appendChild(svgEl('path', { d: 'M7.95 3.9A3 3 0 1 0 7.95 8.1', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.7, 'stroke-linecap': 'round' }));
  b.appendChild(svg);
  return b;
}

// One ball per goal, side by side, up to three (a brace, a hat-trick); four or more is one ball and ×N.
function _goalBalls(parent, goals) {
  const n = goals > 3 ? 1 : goals;
  for (let i = 0; i < n; i += 1) parent.appendChild(_lineupIcon('goal'));
  if (goals > 3) parent.appendChild(el('span', 'goal-count', `×${goals}`));
  parent.classList.toggle('is-multi', goals > 1);
  return parent;
}

// Inline chips for list rows: cards and captaincy after the name.
function appendLineupFlags(parent, row) {
  const ext = lineupExt(row);
  // Captaincy sits right after the name, before goal and assist pills.
  if (ext.c) parent.insertBefore(_captainBadge('lineup-capt'), parent.childNodes[1] || null);
  const card = lineupCardKind(row);
  if (card) {
    const chip = el('span', `lineup-card-chip is-${card}`);
    chip.appendChild(_cardIcon(card));
    const mins = card === 'yellow' ? ext.y : ext.r;
    if (mins?.length) chip.appendChild(document.createTextNode(`${mins[0]}'`));
    parent.appendChild(chip);
  }
}

// player_id -> name over both sides, for "on for X" lines.
function lineupNameIndex(lineup) {
  const names = new Map();
  for (const side of ['home', 'away']) {
    for (const p of [...(lineup?.[side]?.starters || []), ...(lineup?.[side]?.subs || [])]) {
      if (p?.[0]) names.set(p[0], p[1]);
    }
  }
  return names;
}

// One line of what happened to a player: goals, cards, captaincy, substitution.
function playerEventLine(row, names = new Map()) {
  const ext = lineupExt(row);
  const parts = [];
  if (ext.g?.length) {
    const pens = new Set(ext.pen || []);
    parts.push(`${t('match.lineups.goalShort')} ${ext.g.map((m) => `${m}'${pens.has(m) ? ` (${t('match.lineups.penShort')})` : ''}`).join(', ')}`);
  }
  if (ext.og?.length) parts.push(`${t('match.flow.ownGoal')} ${ext.og.map((m) => `${m}'`).join(', ')}`);
  const card = lineupCardKind(row);
  if (card === 'yellow') parts.push(`${t('match.lineups.yellow')} ${ext.y[0]}'`);
  else if (card) parts.push(`${t(card === 'second' ? 'match.lineups.secondYellow' : 'match.lineups.red')} ${ext.r[0]}'`);
  const other = ext.for ? names.get(ext.for) : null;
  if (ext.on != null) parts.push(other ? t('match.lineups.onFor', { min: ext.on, name: other }) : `${t('match.lineups.on')} ${ext.on}'`);
  if (ext.off != null) parts.push(other ? t('match.lineups.offFor', { min: ext.off, name: other }) : `${t('match.lineups.off')} ${ext.off}'`);
  return parts.join(' · ');
}

function _lineupIcon(kind) {
  if (kind === 'goal') {
    const svg = svgEl('svg', { class: 'lineup-icon lineup-icon--goal', viewBox: '0 0 16 16', 'aria-hidden': 'true' });
    // A ball turned in 3D (25° yaw, 20° pitch): a truncated icosahedron on a sphere, projected flat.
    // Patches and seams on the near side only, cut at the rim.
    svg.appendChild(svgEl('circle', { cx: 8, cy: 8, r: 6.9, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.2 }));
    svg.appendChild(svgEl('path', { d: 'M13 7.2L12.8 6.2L12.5 5.1L12.1 4.2L11.2 4L10.3 3.8L9.3 3.8L9 4.6L8.7 5.5L8.4 6.4L9.2 7.1L10 7.8L10.7 8.5L11.5 8.1L12.3 7.6ZM3.7 2.8L4 2.9L4.3 3.1L4.8 3.5L5.8 3.1L6.8 2.8L7.8 2.6L8.1 2L8.3 1.6L8.6 1.3L7.7 1.2L6.8 1.2L6 1.4L5.2 1.7L4.4 2.2ZM3.1 10.2L3.8 10.2L4.7 10.2L5.6 10.1L5.8 9.1L6.1 8.1L6.3 7.1L5.6 6.4L4.8 5.8L4.2 5.3L3.4 5.9L2.8 6.6L2.2 7.3L2.4 8.3L2.7 9.3ZM5.5 14.4L5.4 14.4L5.3 14.2L5.2 13.8L4.4 13.3L3.6 12.5L2.9 11.7L2.4 11.6L2 11.3L1.8 11L2.1 11.7L2.6 12.3L3.1 12.9L3.9 13.5L4.7 14.1ZM14.8 9.3L14.9 8.5L14.9 7.7L14.8 7L14.7 7.4L14.5 7.9L14.1 8.3L14 9.3L13.8 10.4L13.4 11.3L13.6 11.6L13.7 11.8L13.7 11.9L14.2 11.1L14.5 10.2ZM9.8 14.2L10.5 13.7L11.2 13L11.8 12.3L11.4 11.8L10.8 11.2L10.2 10.6L9.2 11L8.2 11.3L7.2 11.5L7.1 12.4L7 13.1L7 13.8L7.9 14L8.9 14.2ZM11 1.8L10.8 1.7L10.7 1.6L10.5 1.6L11.3 2L12 2.6L12.6 3.3L13.3 3.8L13.8 4.4L14.2 5L14 4.7L13.8 4.3L13.6 3.9L12.8 3.1L11.9 2.3ZM1.2 9L1.1 8.3L1.2 7.5L1.4 6.8L1.6 5.8L1.9 4.9L2.3 4.1L2.3 4.2L2.2 4.3L2.1 4.4L1.6 5.4L1.3 6.5L1.1 7.7L1.1 8.2L1.1 8.6Z', fill: 'currentColor' }));
    svg.appendChild(svgEl('path', { d: 'M9.3 3.8L8.8 3.3L8.3 2.9L7.8 2.6M8.4 6.4L7.7 6.6L7 6.8L6.3 7.1M13 7.2L13.4 7.5L13.8 7.9L14.1 8.3M10.7 8.5L10.6 9.2L10.4 9.9L10.2 10.6M12.1 4.2L12.3 3.9L12.5 3.6L12.6 3.3M4.8 3.5L4.6 4.1L4.4 4.7L4.2 5.3M3.1 10.2L3 10.8L2.9 11.3L2.9 11.7M5.6 10.1L6.1 10.6L6.7 11.1L7.2 11.5M2.2 7.3L1.9 7.1L1.6 6.9M5.2 13.8L5.8 13.9L6.4 13.8L7 13.8M13.4 11.3L12.9 11.7L12.4 12L11.8 12.3', fill: 'none', stroke: 'currentColor', 'stroke-width': 0.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }));
    return svg;
  }
  if (kind === 'assist') {
    // A low-cut football boot, turned 20° toe-down: the upper with three lace slits cut out,
    // joined to the sole, and five short studs.
    const svg = svgEl('svg', { class: 'lineup-icon lineup-icon--assist', viewBox: '0 0 16 16', 'aria-hidden': 'true' });
    const boot = svgEl('g', { transform: 'translate(3.53 -4.62) scale(1.06) rotate(20)' });
    boot.appendChild(svgEl('path', {
      d: 'M1.68 10.92C1.38 9.52 1.58 7.8 2.42 6.58C3.56 6.92 4.92 6.88 6.12 6.22C7.16 7.44 8.76 8.1 10.76 8.56L13.18 9.12C14.68 9.52 15.38 10.14 15.18 10.84Z'
        + 'M7.45 7.21L7.86 7.43L7.35 8.45L6.94 8.23ZM8.73 7.79L9.14 8.01L8.63 9.03L8.22 8.81ZM10.01 8.29L10.42 8.51L9.91 9.53L9.5 9.31Z',
      fill: 'currentColor',
      'fill-rule': 'evenodd',
    }));
    boot.appendChild(svgEl('path', {
      d: 'M1.63 10.68H15.21C15.26 11.28 15 11.98 14 12.2H2.34C1.86 12.2 1.58 11.84 1.63 11.38Z'
        + 'M2.34 12.2H3.4L3.28 12.75H2.46ZM4.4 12.2H5.46L5.34 12.75H4.52ZM8.64 12.2H9.7L9.58 12.75H8.76ZM10.9 12.2H11.96L11.84 12.75H11.02ZM13.06 12.2H14.02L13.9 12.75H13.18Z',
      fill: 'currentColor',
    }));
    svg.appendChild(boot);
    return svg;
  }
  if (kind === 'subOut' || kind === 'subIn') {
    const svg = svgEl('svg', { class: `lineup-icon lineup-icon--${kind}`, viewBox: '0 0 14 14', 'aria-hidden': 'true' });
    svg.appendChild(svgEl('circle', { cx: 7, cy: 7, r: 6.2, fill: 'currentColor' }));
    const d = kind === 'subOut'
      ? 'M9.6 7H4.6M6.8 4.7L4.4 7l2.4 2.3'
      : 'M4.4 7h5M7.2 4.7L9.6 7 7.2 9.3';
    svg.appendChild(svgEl('path', { d, fill: 'none', stroke: '#ffffff', 'stroke-width': 1.6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }));
    return svg;
  }
  if (kind === 'star') {
    const svg = svgEl('svg', { class: 'lineup-icon lineup-icon--star', viewBox: '0 0 12 12', 'aria-hidden': 'true' });
    svg.appendChild(svgEl('polygon', { points: '6,0.9 7.5,4.1 11,4.6 8.4,7 9.1,10.5 6,8.8 2.9,10.5 3.6,7 1,4.6 4.5,4.1', fill: 'currentColor' }));
    return svg;
  }
  if (kind === 'prev' || kind === 'next') {
    const svg = svgEl('svg', { class: 'lineup-icon', viewBox: '0 0 16 16', 'aria-hidden': 'true' });
    const d = kind === 'prev' ? 'M10 3.5L5.5 8 10 12.5' : 'M6 3.5L10.5 8 6 12.5';
    svg.appendChild(svgEl('path', { d, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }));
    return svg;
  }
  const svg = svgEl('svg', { class: 'lineup-icon', viewBox: '0 0 16 16', 'aria-hidden': 'true' });
  svg.appendChild(svgEl('path', { d: 'M4 4l8 8M12 4l-8 8', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.8, 'stroke-linecap': 'round' }));
  return svg;
}

function _applyMetricPill(pillEl, metric) {
  if (!metric) {
    pillEl.hidden = true;
    pillEl.replaceChildren();
    pillEl.className = 'pitch-player__rating';
    return;
  }
  pillEl.hidden = false;
  pillEl.className = ['pitch-player__rating', metric.cls].filter(Boolean).join(' ');
  pillEl.replaceChildren(document.createTextNode(metric.text));
  if (metric.star) pillEl.appendChild(_lineupIcon('star'));
}

function renderLineupPitch(lineup, {
  homeName = '',
  awayName = '',
  homeColor = 'var(--home)',
  awayColor = 'var(--away)',
  homeId = null,
  awayId = null,
  homeElo = null,
  awayElo = null,
  motmId = null,
  onPlayerClick = null,
} = {}) {
  const hasAny = (lineup?.home?.starters?.length || 0) + (lineup?.away?.starters?.length || 0) > 0;
  if (!hasAny) return null;

  const card = el('div', 'match-card lineup-pitch-card');
  const head = el('div', 'lineup-pitch__head');
  const buildSideHead = (sideKey, name, color, teamId, elo) => {
    const sd = lineup[sideKey] || {};
    const box = el('div', `lineup-pitch__side lineup-pitch__side--${sideKey}`);
    // The rating is in the match header already; the pitch head names the side, its shape and its average.
    if (teamId && typeof teamLogo === 'function') {
      box.appendChild(teamLogo(teamId, name));
    } else {
      const dot = el('i', 'lineup-pitch__dot');
      dot.style.background = color;
      box.appendChild(dot);
    }
    const meta = el('div', 'lineup-pitch__team-meta');
    const topRow = el('div', 'lineup-pitch__team-row');
    topRow.appendChild(el('strong', 'lineup-pitch__team-name', name));
    if (sd.formation) topRow.appendChild(el('span', 'lineup-pitch__form', sd.formation));
    // Team rating: the plain mean of every rated player, as FotMob and Sofascore show it.
    const rated = [...(sd.starters || []), ...(sd.subs || [])].map((r) => r[4]).filter((r) => r != null && Number.isFinite(Number(r)));
    if (rated.length) {
      const avg = rated.reduce((a, b) => a + Number(b), 0) / rated.length;
      const chip = el('span', `lineup-row__rating lineup-pitch__avg ${lineupRatingClass(avg)}`, avg.toFixed(1));
      chip.title = t('match.lineups.teamRating');
      topRow.appendChild(chip);
    }
    meta.appendChild(topRow);
    box.appendChild(meta);
    return box;
  };
  head.append(
    buildSideHead('home', homeName, homeColor, homeId, homeElo),
    buildSideHead('away', awayName, awayColor, awayId, awayElo),
  );
  card.appendChild(head);

  // Overlay mode switcher: Rating | VAEP | xG. A European match has no ratings, so it opens on the impact.
  const modeBar = el('div', 'lineup-pitch__modes');
  modeBar.setAttribute('role', 'group');
  modeBar.setAttribute('aria-label', t('match.lineups.modes'));
  const pillRefs = [];
  const modes = [
    ...(lineupRated(lineup) ? [['rating', t('match.lineups.modeRating')]] : []),
    ['vaep', t('match.lineups.modeImpact')],
    ['xg', 'xG'],
  ];
  let activeMode = modes[0][0];
  for (const [key, label] of modes) {
    const btn = el('button', 'lineup-pitch__mode', label);
    btn.type = 'button';
    btn.setAttribute('aria-pressed', String(key === activeMode));
    btn.addEventListener('click', () => {
      if (activeMode === key) return;
      activeMode = key;
      for (const other of modeBar.children) other.setAttribute('aria-pressed', String(other === btn));
      for (const ref of pillRefs) {
        _applyMetricPill(ref.pillEl, pitchMetricPill(ref.player, activeMode, ref.isMotm));
      }
    });
    modeBar.appendChild(btn);
  }
  card.appendChild(modeBar);

  const stage = el('div', 'lineup-pitch__stage');
  stage.append(_buildLineupPitchSvg(false), _buildLineupPitchSvg(true));

  const playersLayer = el('div', 'lineup-pitch__players');
  const nameOf = lineupNameIndex(lineup);

  for (const [sideKey, sideName, color] of [['home', homeName, homeColor], ['away', awayName, awayColor]]) {
    const sd = lineup[sideKey];
    if (!sd?.starters?.length) continue;
    const placed = formationPositions(sd.starters, sd.formation, sideKey);
    const fg = kitInk(color);
    for (const { player, hx, hy, vx, vy } of placed) {
      const [pid, name, , shirt, rating, mins, goals, assists, xg, xa, vaep] = player;
      const isMotm = Boolean(motmId && pid && pid === motmId);
      const item = el('button', `pitch-player pitch-player--${sideKey}`);
      item.type = 'button';
      item.style.setProperty('--hx', `${hx.toFixed(2)}%`);
      item.style.setProperty('--hy', `${hy.toFixed(2)}%`);
      item.style.setProperty('--vx', `${vx.toFixed(2)}%`);
      item.style.setProperty('--vy', `${vy.toFixed(2)}%`);
      item.style.setProperty('--kit-bg', color);
      item.style.setProperty('--kit-fg', fg);

      const node = el('span', 'pitch-player__node');
      node.appendChild(el('span', 'pitch-player__num', shirt != null ? String(shirt) : ''));

      const pillEl = el('span', 'pitch-player__rating');
      _applyMetricPill(pillEl, pitchMetricPill(player, activeMode, isMotm));
      pillRefs.push({ pillEl, player, isMotm });
      node.appendChild(pillEl);

      const ext = lineupExt(player);
      const offAt = lineupOffMinute(player);
      if (offAt != null) {
        const subOff = el('span', 'pitch-player__suboff');
        subOff.appendChild(_lineupIcon('subOut'));
        node.appendChild(subOff);
      }

      if (goals > 0) {
        const gBadge = el('span', 'pitch-player__goals');
        _goalBalls(gBadge, goals);
        node.appendChild(gBadge);
      }
      if (assists > 0) {
        const aBadge = el('span', 'pitch-player__assists');
        aBadge.appendChild(_lineupIcon('assist'));
        if (assists > 1) aBadge.appendChild(el('span', 'pitch-player__ev-count', String(assists)));
        node.appendChild(aBadge);
      }

      const label = el('span', 'pitch-player__name');
      if (ext.c) label.appendChild(_captainBadge('pitch-player__capt'));
      label.appendChild(el('span', 'pitch-player__label', pitchPlayerName(name)));
      const cardKind = lineupCardKind(player);
      if (cardKind) label.appendChild(_cardIcon(cardKind));
      item.append(node, label);

      if (typeof onPlayerClick === 'function') {
        item.addEventListener('click', () => onPlayerClick(pid, sideKey));
      }

      if (typeof attachTip === 'function') {
        const bits = [];
        if (rating != null) bits.push(Number(rating).toFixed(1));
        if (mins != null && mins > 0) bits.push(`${mins}'`);
        if (goals > 0) bits.push(`${goals} ${t('match.lineups.goals').toLowerCase()}`);
        if (assists > 0) bits.push(`${assists} ${t('match.lineups.assists').toLowerCase()}`);
        const evLine = playerEventLine(player, nameOf);
        const adv = [];
        if (xg != null && xg > 0) adv.push(`${Number(xg).toFixed(2)} xG`);
        if (xa != null && xa > 0) adv.push(`${Number(xa).toFixed(2)} xA`);
        if (vaep != null) adv.push(`${t('match.lineups.modeImpact')} ${vaep >= 0 ? '+' : ''}${Number(vaep).toFixed(2)}`);
        const numPrefix = shirt != null ? `#${esc(String(shirt))} ` : '';
        attachTip(
          item,
          `<b>${numPrefix}${esc(name || sideName)}</b>`
            + (bits.length ? `<br>${bits.join(' · ')}` : '')
            + (adv.length ? `<br>${adv.join(' · ')}` : '')
            + (evLine ? `<br>${esc(evLine)}` : ''),
        );
      }
      playersLayer.appendChild(item);
    }
  }

  stage.appendChild(playersLayer);
  card.appendChild(stage);

  if (lineup.home?.coach || lineup.away?.coach) {
    const coaches = el('div', 'lineup-pitch__coaches');
    coaches.append(
      el('span', 'lineup-pitch__coach-name lineup-pitch__coach-name--home', lineup.home?.coach || '–'),
      el('span', 'lineup-pitch__coach-label', t('match.lineups.coach')),
      el('span', 'lineup-pitch__coach-name lineup-pitch__coach-name--away', lineup.away?.coach || '–'),
    );
    card.appendChild(coaches);
  }
  return card;
}

/* Season rates from the enriched lineup totals (`ext`, see pipeline._add_player_ext). */
function playerDerivedStats(p) {
  const e = p?.ext;
  if (!e) return {};
  const per90 = (k) => (e.m > 0 && typeof e[k] === 'number' ? (90 * e[k]) / e.m : null);
  const pct = (pair) => (Array.isArray(pair) && pair[1] > 0 ? (100 * pair[0]) / pair[1] : null);
  const duels = (e.dw || 0) + (e.dl || 0);
  const faced = (e.sav || 0) + (e.gc || 0);
  return {
    kp90: per90('kp'), sh90: per90('sh'), box90: per90('box'), ft90: per90('ft'),
    drb90: per90('drb') ?? (e.m > 0 && Array.isArray(e.drb) ? (90 * e.drb[0]) / e.m : null),
    tkl90: per90('tkl'), int90: per90('int'), rec90: per90('rec'), sav90: per90('sav'),
    duelPct: duels > 0 ? (100 * (e.dw || 0)) / duels : null,
    aerPct: pct(e.aer), pasPct: pct(e.pas), lbPct: pct(e.lb),
    savePct: p.is_gk && faced > 0 ? (100 * (e.sav || 0)) / faced : null,
    yc: e.yc, rc: e.rc, fls: e.fls ?? null, fld: e.fld ?? null, capt: e.capt, gpr: p.is_gk ? e.gpr : null,
  };
}

// Percentile metrics for the season card, by role.
const SEASON_METRICS = {
  out: [
    ['rating', 'players.col.rating', 'f2'],
    ['kp90', 'players.col.kp90', 'f2'],
    ['sh90', 'players.col.sh90', 'f2'],
    ['drb90', 'players.col.drb90', 'f2'],
    ['pasPct', 'players.col.pasPct', 'pct'],
    ['tkl90', 'players.col.tkl90', 'f2'],
    ['int90', 'players.col.int90', 'f2'],
    ['duelPct', 'players.col.duelPct', 'pct'],
    ['aerPct', 'players.col.aerPct', 'pct'],
  ],
  gk: [
    ['rating', 'players.col.rating', 'f2'],
    ['gpr', 'players.col.gpr', 'sign'],
    ['savePct', 'players.col.savePct', 'pct'],
    ['sav90', 'players.col.sav90', 'f2'],
    ['pasPct', 'players.col.pasPct', 'pct'],
    ['lbPct', 'players.col.lbPct', 'pct'],
  ],
};
const SEASON_MIN_MINS = 450;

function _fmtSeason(v, kind) {
  if (v == null) return '–';
  if (kind === 'sign') return `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)}`;
  if (kind === 'pct') return `${Math.round(v)} %`;
  return Number(v).toFixed(2);
}

// Share of the role's pool (450+ minutes) below the value, ties counted half: 0-100.
function seasonPercentile(value, pool) {
  if (value == null || !pool.length) return null;
  let below = 0;
  let same = 0;
  for (const v of pool) {
    if (v < value) below += 1;
    else if (v === value) same += 1;
  }
  return Math.round((100 * (below + same / 2)) / pool.length);
}

function seasonPercentileRows(player, players) {
  const role = player?.is_gk ? 'gk' : 'out';
  const peers = (players || []).filter((q) => Boolean(q.is_gk) === Boolean(player?.is_gk) && (q.mins || 0) >= SEASON_MIN_MINS);
  return SEASON_METRICS[role]
    .map(([key, label, kind]) => {
      const pool = peers.map((q) => q[key]).filter((v) => typeof v === 'number');
      const value = player?.[key];
      return { key, label, kind, value, pct: typeof value === 'number' ? seasonPercentile(value, pool) : null };
    })
    .filter((r) => r.pct != null);
}

function _pctTier(pct) {
  if (pct >= 80) return 'is-top';
  if (pct >= 55) return 'is-good';
  if (pct >= 30) return 'is-mid';
  return 'is-low';
}

function openPlayerSeasonModal(player, players, { clubName = '' } = {}) {
  if (!player || typeof document === 'undefined' || !document.body) return;
  for (const q of players || []) if (q.ext && q.kp90 === undefined) Object.assign(q, playerDerivedStats(q));
  if (player.ext && player.kp90 === undefined) Object.assign(player, playerDerivedStats(player));
  document.querySelector('.player-modal-backdrop')?.remove();
  const backdrop = el('div', 'player-modal-backdrop');
  const dialog = el('div', 'player-modal player-modal--season');
  dialog.setAttribute('role', 'dialog');
  dialog.setAttribute('aria-modal', 'true');
  dialog.setAttribute('aria-label', player.name);
  backdrop.appendChild(dialog);
  const close = () => { document.removeEventListener('keydown', onKey); backdrop.remove(); };
  const onKey = (ev) => { if (ev.key === 'Escape') close(); };
  backdrop.addEventListener('click', (ev) => { if (ev.target === backdrop) close(); });
  document.addEventListener('keydown', onKey);

  const head = el('div', 'player-modal__head');
  const ident = el('div', 'player-modal__ident');
  if (player.team_id && typeof teamLogo === 'function') ident.appendChild(teamLogo(player.team_id, clubName));
  const titleBox = el('div', 'player-modal__titlebox');
  titleBox.appendChild(el('strong', 'player-modal__name', player.name));
  const sub = [clubName, player.is_gk ? t('match.lineups.pos.gk') : null, player.nat || null].filter(Boolean).join(' · ');
  titleBox.appendChild(el('span', 'player-modal__sub', sub));
  ident.appendChild(titleBox);
  const closeBtn = el('button', 'player-modal__close');
  closeBtn.type = 'button';
  closeBtn.setAttribute('aria-label', t('match.lineups.close'));
  closeBtn.appendChild(_lineupIcon('close'));
  closeBtn.addEventListener('click', close);
  const actions = el('div', 'player-modal__actions');
  actions.appendChild(closeBtn);
  head.append(actions, ident);
  dialog.appendChild(head);

  const chips = el('div', 'season-chips');
  const chip = (val, label) => {
    const c = el('div', 'season-chip');
    c.append(el('strong', '', val), el('span', '', label));
    chips.appendChild(c);
  };
  chip(String(player.apps ?? 0), t('players.season.apps'));
  chip(String(player.mins ?? 0), t('players.col.mins'));
  if (player.goals > 0) chip(String(player.goals), t('match.lineups.goals'));
  if (player.assists > 0) chip(String(player.assists), t('match.lineups.assists'));
  if (player.ext?.capt) chip(String(player.ext.capt), t('match.lineups.captain'));
  dialog.appendChild(chips);

  // Form: last ten matches, oldest left, coloured on the rating scale used everywhere.
  const form = (player.form || []).filter((f) => Array.isArray(f));
  if (form.length) {
    const box = el('div', 'season-form');
    box.appendChild(el('div', 'player-modal__shots-head', t('players.season.form')));
    const strip = el('div', 'season-form__strip');
    for (const [rating, opp] of form) {
      const cell = el('div', 'season-form__cell');
      cell.appendChild(el('span', `season-form__rating ${rating != null ? lineupRatingClass(rating) : 'is-empty'}`, rating != null ? Number(rating).toFixed(1) : '–'));
      if (opp && typeof teamLogo === 'function') cell.appendChild(teamLogo(opp, '', true));
      strip.appendChild(cell);
    }
    box.appendChild(strip);
    dialog.appendChild(box);
  }

  const rows = seasonPercentileRows(player, players);
  if (rows.length) {
    const label = (r) => (r.label.includes('.') ? t(r.label) : r.label);
    // Strengths and weaknesses in words first: top fifth and bottom fifth of the role.
    const good = rows.filter((r) => r.pct >= 80).sort((x, y) => y.pct - x.pct).slice(0, 3);
    const weak = rows.filter((r) => r.pct <= 20).sort((x, y) => x.pct - y.pct).slice(0, 2);
    if (good.length || weak.length) {
      const sw = el('div', 'season-strengths');
      sw.appendChild(el('div', 'player-modal__shots-head', t(player.is_gk ? 'players.season.vsGk' : 'players.season.vsOut', { n: SEASON_MIN_MINS })));
      const list = el('div', 'season-strengths__list');
      for (const r of good) {
        const c = el('span', 'season-strength is-good');
        c.append(el('b', '', t('players.season.top', { n: Math.max(1, 100 - r.pct) })), document.createTextNode(` ${label(r)}`));
        list.appendChild(c);
      }
      for (const r of weak) {
        const c = el('span', 'season-strength is-weak');
        c.append(el('b', '', t('players.season.bottom', { n: Math.max(1, r.pct) })), document.createTextNode(` ${label(r)}`));
        list.appendChild(c);
      }
      sw.appendChild(list);
      dialog.appendChild(sw);
    }
    const fold = el('details', 'player-modal__more');
    fold.appendChild(el('summary', '', t('players.season.allBars')));
    const box = el('div', 'season-pct');
    for (const r of rows) {
      const line = el('div', `season-pct__row ${_pctTier(r.pct)}`);
      const bar = el('span', 'season-pct__bar');
      const fill = el('i', 'season-pct__fill');
      fill.style.width = `${Math.max(3, r.pct)}%`;
      bar.appendChild(fill);
      line.append(
        el('span', 'season-pct__label', label(r)),
        bar,
        el('span', 'season-pct__val', _fmtSeason(r.value, r.kind)),
        el('span', 'season-pct__num', String(r.pct)),
      );
      line.title = t('players.season.pctTip', { pct: r.pct });
      box.appendChild(line);
    }
    fold.appendChild(box);
    dialog.appendChild(fold);
    if (player.mins < SEASON_MIN_MINS) dialog.appendChild(el('p', 'player-modal__events', t('players.season.fewMins', { n: SEASON_MIN_MINS })));
  }
  document.body.appendChild(backdrop);
  closeBtn.focus({ preventScroll: true });
}

/* ---------- Match events from the enriched lineups: scorers and a timeline ---------- */

// "45+2" -> 45.2 for ordering, and the minute on the track (stoppage time sits just past its half).
function _minuteValue(label) {
  const [base, added] = String(label).split('+').map(Number);
  return (Number.isFinite(base) ? base : 0) + (Number.isFinite(added) ? Math.min(added, 9) / 10 : 0);
}

// Every goal, card and substitution in a match, oldest first. Own goals count for the other side.
function lineupMatchEvents(lineup) {
  const events = [];
  const names = lineupNameIndex(lineup);
  for (const side of ['home', 'away']) {
    const other = side === 'home' ? 'away' : 'home';
    for (const row of [...(lineup?.[side]?.starters || []), ...(lineup?.[side]?.subs || [])]) {
      const ext = lineupExt(row);
      const name = pitchPlayerName(row[1]);
      const pens = new Set(ext.pen || []);
      for (const m of ext.g || []) events.push({ min: m, side, kind: pens.has(m) ? 'pen' : 'goal', name });
      for (const m of ext.og || []) events.push({ min: m, side: other, kind: 'og', name });
      const card = lineupCardKind(row);
      if (card === 'yellow') events.push({ min: ext.y[0], side, kind: 'yellow', name });
      else if (card) {
        if (card === 'second' && ext.y?.[0] && ext.y[0] !== ext.r[0]) events.push({ min: ext.y[0], side, kind: 'yellow', name });
        events.push({ min: ext.r[0], side, kind: card === 'second' ? 'second' : 'red', name });
      }
      if (ext.on != null) events.push({ min: ext.on, side, kind: 'sub', name, other: ext.for ? pitchPlayerName(names.get(ext.for) || '') : '' });
    }
  }
  const order = { goal: 0, pen: 0, og: 0, second: 1, red: 1, yellow: 2, sub: 3 };
  events.sort((a, b) => _minuteValue(a.min) - _minuteValue(b.min) || order[a.kind] - order[b.kind]);
  // The score after each goal, as FotMob prints it: "1–2".
  const score = { home: 0, away: 0 };
  for (const e of events) {
    if (e.kind !== 'goal' && e.kind !== 'pen' && e.kind !== 'og') continue;
    score[e.side] += 1;
    e.score = `${score.home}–${score.away}`;
  }
  return events;
}

function _isGoal(e) { return e.kind === 'goal' || e.kind === 'pen' || e.kind === 'og'; }

// Scorers under the scoreline, grouped by player: "Kapskarmo 17', 39'".
function renderScorerLines(events) {
  const goals = events.filter(_isGoal);
  const reds = events.filter((e) => e.kind === 'red' || e.kind === 'second');
  if (!goals.length && !reds.length) return null;
  const wrap = el('div', 'match-scorers');
  for (const side of ['home', 'away']) {
    const col = el('div', `match-scorers__side match-scorers__side--${side}`);
    const byName = new Map();
    for (const e of goals.filter((x) => x.side === side)) {
      const key = `${e.name}|${e.kind === 'og'}`;
      if (!byName.has(key)) byName.set(key, { name: e.name, og: e.kind === 'og', mins: [] });
      byName.get(key).mins.push(`${e.min}'${e.kind === 'pen' ? ` (${t('match.lineups.penShort')})` : ''}`);
    }
    for (const g of byName.values()) {
      const line = el('div', 'match-scorers__line');
      line.append(_lineupIcon('goal'), el('span', '', `${g.name}${g.og ? ` (${t('match.lineups.ogShort')})` : ''} ${g.mins.join(', ')}`));
      col.appendChild(line);
    }
    for (const e of reds.filter((x) => x.side === side)) {
      const line = el('div', 'match-scorers__line');
      line.append(_cardIcon(e.kind === 'second' ? 'second' : 'red'), el('span', '', `${e.name} ${e.min}'`));
      col.appendChild(line);
    }
    wrap.appendChild(col);
  }
  return wrap;
}

// Key events on one minute axis: home above, away below. Close events stack in lanes.
function renderEventTimeline(events, { homeName = '', awayName = '', homeColor = 'var(--home)', awayColor = 'var(--away)' } = {}) {
  if (!events.length) return null;
  const end = Math.max(90, ...events.map((e) => Math.ceil(_minuteValue(e.min))));
  const card = matchCard(t('match.events.title'), '');
  card.classList.add('match-events-card');
  const track = el('div', 'match-events');
  track.style.setProperty('--home-c', homeColor);
  track.style.setProperty('--away-c', awayColor);
  track.style.setProperty('--home-ink', kitInk(homeColor));
  track.style.setProperty('--away-ink', kitInk(awayColor));
  const axis = el('div', 'match-events__axis');
  for (const m of [0, 45, 90]) {
    const tick = el('span', 'match-events__tick', m === 45 ? t('match.events.ht') : `${m}'`);
    tick.style.left = `${(100 * m) / end}%`;
    axis.appendChild(tick);
  }
  track.appendChild(axis);
  const lanes = { home: [], away: [] };
  for (const e of events) {
    const x = (100 * Math.min(_minuteValue(e.min), end)) / end;
    if (e.kind === 'sub') {
      // Substitutions are context, not headlines: a small tick on the side's edge of the axis.
      const tick = el('span', `match-events__sub is-${e.side}`);
      tick.style.left = `${x}%`;
      const tip = `${e.min}' · ${t('match.lineups.on')} · ${e.other ? `${e.name} ↔ ${e.other}` : e.name}`;
      tick.setAttribute('aria-label', tip);
      tick.setAttribute('role', 'img');
      if (typeof attachTip === 'function') attachTip(tick, esc(tip));
      track.appendChild(tick);
      continue;
    }
    const used = lanes[e.side];
    let lane = 0;
    while (used.some((u) => u.lane === lane && Math.abs(u.x - x) < 5)) lane += 1;
    used.push({ x, lane });
    const mark = el('span', `match-events__mark is-${e.side} is-${e.kind}`);
    mark.style.left = `${x}%`;
    mark.style.setProperty('--lane', String(Math.min(lane, 3)));
    if (_isGoal(e)) mark.appendChild(_lineupIcon('goal'));
    else if (e.kind === 'sub') mark.appendChild(_lineupIcon('subIn'));
    else mark.appendChild(_cardIcon(e.kind === 'second' ? 'second' : e.kind));
    const what = {
      goal: t('match.flow.goal'), pen: `${t('match.flow.goal')} (${t('match.lineups.penShort')})`, og: t('match.flow.ownGoal'),
      yellow: t('match.lineups.yellow'), red: t('match.lineups.red'), second: t('match.lineups.secondYellow'), sub: t('match.lineups.on'),
    }[e.kind];
    const who = e.kind === 'sub' && e.other ? `${e.name} ↔ ${e.other}` : e.name;
    const team = e.side === 'home' ? homeName : awayName;
    const tip = `${e.min}' · ${what}${e.score ? ` ${e.score}` : ''} · ${who ? `${who} (${team})` : team}`;
    mark.setAttribute('aria-label', tip);
    mark.setAttribute('role', 'img');
    if (typeof attachTip === 'function') attachTip(mark, esc(tip));
    else mark.title = tip;
    track.appendChild(mark);
  }
  // The axis sits mid-track, so a stacked lane on either side adds a lane's height on both.
  const deepest = Math.min(3, Math.max(0, ...lanes.home.map((u) => u.lane), ...lanes.away.map((u) => u.lane)));
  if (deepest) track.style.height = `${104 + deepest * 44}px`;
  const legend = el('div', 'match-events-legend');
  for (const [name, color, arrow] of [[homeName, homeColor, '▲'], [awayName, awayColor, '▼']]) {
    const item = el('span');
    const dot = el('i');
    dot.style.background = color;
    item.append(dot, document.createTextNode(`${arrow} ${name}`));
    legend.appendChild(item);
  }
  card.append(track, legend);
  return card;
}

/* Who led the match in what, FotMob's "highlights" as chips: for one player, the stats where nobody in
   the match (either side) did more, above a floor that keeps trivial leads out. Most telling first. */
const MATCH_BEST_STATS = [
  ['vaep', (r) => r[10], 0.3],
  ['xg', (r) => r[8], 0.4],
  ['keyPasses', (r) => _statNum(r, 'kp'), 3],
  ['shots', (r) => _statNum(r, 'sh'), 3],
  ['dribbles', (r) => _statNum(r, 'drb'), 3],
  ['boxTouches', (r) => _statNum(r, 'box'), 5],
  ['finalThird', (r) => _statNum(r, 'ft'), 5],
  ['tackles', (r) => _statNum(r, 'tkl'), 3],
  ['interceptions', (r) => _statNum(r, 'int'), 3],
  ['recoveries', (r) => _statNum(r, 'rec'), 6],
  ['clearances', (r) => _statNum(r, 'clr'), 5],
  ['duelsWon', (r) => _statNum(r, 'dw'), 6],
  ['aerials', (r) => _statNum(r, 'aer'), 3],
  ['saves', (r) => _statNum(r, 'sav'), 3],
];

function _statNum(row, k) {
  const v = lineupExt(row).s?.[k];
  const n = Array.isArray(v) ? v[0] : v;
  return typeof n === 'number' ? n : null;
}

function playerMatchBests(rows, index, limit = 3) {
  const mine = rows[index];
  if (!mine) return [];
  const out = [];
  for (const [key, get, floor] of MATCH_BEST_STATS) {
    const v = get(mine);
    if (v == null || !(Number(v) >= floor)) continue;
    const others = rows.filter((_, i) => i !== index).map(get).filter((x) => x != null).map(Number);
    const top = Math.max(-Infinity, ...others);
    if (Number(v) < top) continue;
    out.push({ key, value: Number(v), joint: Number(v) === top });
    if (out.length >= limit) break;
  }
  return out;
}

function openPlayerMatchModal(players, startIndex, shots = [], nameIndex = new Map()) {
  if (!Array.isArray(players) || !players.length || typeof document === 'undefined' || !document.body) return;
  let idx = Math.max(0, Math.min(players.length - 1, startIndex));

  const existing = document.querySelector('.player-modal-backdrop');
  if (existing) existing.remove();

  const backdrop = el('div', 'player-modal-backdrop');
  const dialog = el('div', 'player-modal');
  dialog.setAttribute('role', 'dialog');
  dialog.setAttribute('aria-modal', 'true');
  backdrop.appendChild(dialog);

  const close = () => {
    document.removeEventListener('keydown', onKey);
    backdrop.remove();
  };
  const onKey = (ev) => {
    if (ev.key === 'Escape') close();
    else if (ev.key === 'ArrowLeft') { idx = (idx - 1 + players.length) % players.length; draw(); }
    else if (ev.key === 'ArrowRight') { idx = (idx + 1) % players.length; draw(); }
  };
  backdrop.addEventListener('click', (ev) => {
    if (ev.target === backdrop) close();
  });
  document.addEventListener('keydown', onKey);

  const draw = () => {
    const entry = players[idx];
    const [, name, posId, shirt, rating, mins, goals, assists, xg, xa, vaep, xt] = entry.row;
    dialog.replaceChildren();

    const head = el('div', 'player-modal__head');
    const navLeft = el('button', 'player-modal__nav');
    navLeft.type = 'button';
    navLeft.setAttribute('aria-label', t('match.lineups.prev'));
    navLeft.appendChild(_lineupIcon('prev'));
    navLeft.addEventListener('click', () => { idx = (idx - 1 + players.length) % players.length; draw(); });

    const navRight = el('button', 'player-modal__nav');
    navRight.type = 'button';
    navRight.setAttribute('aria-label', t('match.lineups.next'));
    navRight.appendChild(_lineupIcon('next'));
    navRight.addEventListener('click', () => { idx = (idx + 1) % players.length; draw(); });

    const closeBtn = el('button', 'player-modal__close');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', t('match.lineups.close'));
    closeBtn.appendChild(_lineupIcon('close'));
    closeBtn.addEventListener('click', close);

    const ident = el('div', 'player-modal__ident');
    if (entry.teamId && typeof teamLogo === 'function') {
      ident.appendChild(teamLogo(entry.teamId, entry.sideName));
    }
    const titleBox = el('div', 'player-modal__titlebox');
    const nameRow = el('div', 'player-modal__namerow');
    nameRow.appendChild(el('strong', 'player-modal__name', name || '–'));
    titleBox.appendChild(nameRow);
    const posCode = playerPosCode(posId);
    const subBits = [
      entry.sideName,
      shirt != null ? t('match.lineups.shirt', { n: shirt }) : null,
      posCode ? t(`match.lineups.posLong.${posCode}`) : null,
      mins != null && mins > 0 ? `${mins} min` : null,
      lineupExt(entry.row).c ? t('match.lineups.captain') : null,
    ].filter(Boolean);
    titleBox.appendChild(el('span', 'player-modal__sub', subBits.join(' · ')));
    ident.appendChild(titleBox);

    if (rating != null) {
      const rBadge = el('span', ['player-modal__rating', lineupRatingClass(rating), entry.isMotm ? 'is-motm' : ''].filter(Boolean).join(' '));
      rBadge.appendChild(document.createTextNode(Number(rating).toFixed(1)));
      if (entry.isMotm) rBadge.appendChild(_lineupIcon('star'));
      ident.appendChild(rBadge);
    }

    const navWrap = el('div', 'player-modal__actions');
    navWrap.append(navLeft, navRight, closeBtn);
    head.append(navWrap, ident);
    dialog.appendChild(head);

    const evLine = playerEventLine(entry.row, nameIndex);
    if (evLine) dialog.appendChild(el('p', 'player-modal__events', evLine));
    const bests = playerMatchBests(players.map((p) => p.row), idx);
    const bestKeys = new Set(bests.map((x) => x.key));
    const statLabel = (key) => (key === 'vaep' ? t('match.lineups.modeImpact') : key === 'xg' ? 'xG' : key === 'shots' ? t('match.lineups.stat.shotsAll') : t(`match.lineups.stat.${key}`));
    if (bests.length) {
      const strip = el('div', 'match-best');
      strip.setAttribute('aria-label', t('match.lineups.best'));
      for (const x of bests) {
        const pill = el('span', 'match-best__pill');
        pill.append(_lineupIcon('star'), document.createTextNode(t(x.joint ? 'match.lineups.mostJoint' : 'match.lineups.most', { stat: statLabel(x.key).toLowerCase() })));
        strip.appendChild(pill);
      }
      dialog.appendChild(strip);
    }

    // The few numbers that tell this player's match, large; the rest folded below.
    const nums = playerKeyNumbers(entry.row, 4);
    if (nums.length) {
      const strip = el('div', 'motm-hero__nums player-modal__keynums');
      for (const n of nums) {
        const cell = el('div', 'motm-hero__num');
        cell.append(el('strong', '', n.text), el('span', '', n.label));
        strip.appendChild(cell);
      }
      dialog.appendChild(strip);
    }

    const more = el('details', 'player-modal__more');
    more.appendChild(el('summary', '', t('match.lineups.allStats')));
    const statsGrid = el('div', 'player-modal__stats');
    const addStat = (label, val) => {
      const tile = el('div', 'player-modal__stat');
      tile.append(el('span', 'player-modal__stat-label', label), el('strong', 'player-modal__stat-val', val));
      statsGrid.appendChild(tile);
    };
    if (xg > 0) addStat(t('match.lineups.xgLong'), Number(xg).toFixed(2));
    if (xa > 0) addStat(t('match.lineups.xaLong'), Number(xa).toFixed(2));
    if (vaep != null) addStat(t('match.lineups.modeImpact'), `${vaep >= 0 ? '+' : ''}${Number(vaep).toFixed(2)}`);
    if (xt != null) addStat(t('match.lineups.xtLong'), `${xt >= 0 ? '+' : ''}${Number(xt).toFixed(2)}`);
    if (statsGrid.childNodes.length) more.appendChild(statsGrid);

    const groups = playerMatchStatGroups(entry.row);
    if (groups.length) {
      const gWrap = el('div', 'player-modal__groups');
      for (const g of groups) {
        const box = el('div', 'player-modal__group');
        box.appendChild(el('div', 'player-modal__shots-head', t(`match.lineups.group.${g.key}`)));
        const grid = el('div', 'stat-chips');
        for (const [k, v] of g.rows) {
          const c = el('div', `stat-chip${bestKeys.has(k) ? ' is-best' : ''}`);
          const isRatio = v && typeof v === 'object';
          c.append(el('strong', '', isRatio ? (v.pct != null ? `${v.pct} %` : v.text) : String(v)), el('span', '', t(`match.lineups.stat.${k}`)));
          if (isRatio && v.pct != null) {
            const bar = el('i', 'stat-chip__bar');
            bar.style.setProperty('--w', `${v.pct}%`);
            c.appendChild(bar);
            c.title = v.text;
            c.appendChild(el('small', '', v.text));
          }
          grid.appendChild(c);
        }
        box.appendChild(grid);
        gWrap.appendChild(box);
      }
      more.appendChild(gWrap);
    }
    if (more.childNodes.length > 1) dialog.appendChild(more);

    const pShots = shotsForPlayer(shots, entry.sideKey, name);
    if (pShots.length) {
      const sSec = el('div', 'player-modal__shots');
      sSec.appendChild(el('div', 'player-modal__shots-head', t('match.lineups.shots')));
      const list = el('div', 'player-modal__shots-list');
      for (const s of pShots) {
        const [min, , , , sxg, sxgot, sgoal, sog, sonTarget] = s;
        const chip = el('span', `player-modal__shot${sgoal ? ' is-goal' : sonTarget ? ' is-on' : ''}`);
        chip.appendChild(el('b', '', `${min}'`));
        if (sgoal) chip.appendChild(_lineupIcon('goal'));
        const outcome = sgoal ? (sog ? t('match.flow.ownGoal') : t('match.flow.goal')) : sonTarget ? t('match.flow.onTarget') : t('match.flow.offTarget');
        const extra = sxgot != null ? ` · ${Number(sxgot).toFixed(2)} xGOT` : '';
        chip.appendChild(document.createTextNode(` ${Number(sxg || 0).toFixed(2)}`));
        chip.title = `${Number(sxg || 0).toFixed(2)} xG${extra} · ${outcome}`;
        list.appendChild(chip);
      }
      sSec.appendChild(list);
      dialog.appendChild(sSec);
    }
  };

  draw();
  document.body.appendChild(backdrop);
}

function renderLineupsPanel(lineup, {
  homeName = '',
  awayName = '',
  homeColor = 'var(--home)',
  awayColor = 'var(--away)',
  homeId = null,
  awayId = null,
  homeElo = null,
  awayElo = null,
  shots = [],
} = {}) {
  if (!lineup || (!lineup.home && !lineup.away)) return null;
  const wrap = el('div', 'lineups-wrap');

  const sides = [
    ['home', homeName, homeColor, homeId],
    ['away', awayName, awayColor, awayId],
  ];

  // Find Man of the Match (highest FotMob rating) and Top VAEP
  const allPlayers = [];
  for (const [sideKey, sideName, color, teamId] of sides) {
    const sd = lineup[sideKey];
    if (!sd) continue;
    for (const p of [...(sd.starters || []), ...(sd.subs || [])]) {
      allPlayers.push({ row: p, sideKey, sideName, color, teamId });
    }
  }
  const byRating = [...allPlayers].filter((x) => x.row[4] != null).sort((a, b) => b.row[4] - a.row[4]);
  const motmId = byRating[0]?.row?.[0] || null;

  // Ordered active players (starters + used subs) for click-a-player modal navigation
  const activePlayers = [];
  const activeIndex = new Map();
  for (const [sideKey, sideName, color, teamId] of sides) {
    const sd = lineup[sideKey];
    if (!sd) continue;
    const used = (sd.subs || []).filter((p) => p[5] != null && p[5] > 0);
    for (const p of [...(sd.starters || []), ...used]) {
      const idx = activePlayers.length;
      activePlayers.push({ row: p, sideKey, sideName, color, teamId, isMotm: Boolean(motmId && p[0] === motmId) });
      if (p[0]) activeIndex.set(`${sideKey}:${p[0]}`, idx);
    }
  }
  const nameOf = lineupNameIndex(lineup);
  const openPlayer = (pid, sideKey) => {
    const idx = activeIndex.get(`${sideKey}:${pid}`);
    if (idx != null) openPlayerMatchModal(activePlayers, idx, shots, nameOf);
  };

  // 1. Best on the pitch: who, how good, and what they did, before the pitch itself.
  if (byRating.length) {
    const top = byRating[0];
    const hero = el('div', 'match-card motm-hero is-clickable');
    hero.setAttribute('role', 'button');
    hero.tabIndex = 0;
    hero.style.setProperty('--kit-bg', top.color);
    hero.style.setProperty('--kit-fg', kitInk(top.color));
    const shirt = el('span', 'motm-hero__shirt', top.row[3] != null ? String(top.row[3]) : '');
    const who = el('div', 'motm-hero__who');
    who.append(
      el('span', 'motm-hero__label', t(byRating[1] && byRating[1].row[4] === top.row[4] ? 'match.lineups.bestJoint' : 'match.lineups.motm')),
      el('strong', 'motm-hero__name', top.row[1] || '–'),
    );
    const team = el('span', 'motm-hero__team');
    const crest = top.teamId && typeof teamLogo === 'function' ? teamLogo(top.teamId, top.sideName, true) : null;
    if (crest) team.appendChild(crest);
    team.appendChild(document.createTextNode(top.sideName));
    who.appendChild(team);
    const rating = el('span', `motm-hero__rating ${lineupRatingClass(top.row[4])}`);
    rating.append(document.createTextNode(Number(top.row[4]).toFixed(1)), _lineupIcon('star'));
    const headRow = el('div', 'motm-hero__head');
    headRow.append(shirt, who, rating);
    hero.appendChild(headRow);
    const nums = playerKeyNumbers(top.row, 3);
    if (nums.length) {
      const strip = el('div', 'motm-hero__nums');
      for (const n of nums) {
        const cell = el('div', 'motm-hero__num');
        cell.append(el('strong', '', n.text), el('span', '', n.label));
        strip.appendChild(cell);
      }
      hero.appendChild(strip);
    }
    const open = () => openPlayer(top.row[0], top.sideKey);
    hero.addEventListener('click', open);
    hero.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } });
    wrap.appendChild(hero);
  }

  // 2. The pitch.
  const pitchCard = renderLineupPitch(lineup, {
    homeName, awayName, homeColor, awayColor, homeId, awayId, homeElo, awayElo, motmId,
    onPlayerClick: openPlayer,
  });
  if (pitchCard) wrap.appendChild(pitchCard);

  const appendEventIcons = (parent, goals, assists) => {
    if (goals > 0) {
      const g = el('span', 'lineup-pill is-goal');
      _goalBalls(g, goals);
      parent.appendChild(g);
    }
    if (assists > 0) {
      const a = el('span', 'lineup-pill is-assist');
      a.appendChild(_lineupIcon('assist'));
      if (assists > 1) a.appendChild(document.createTextNode(String(assists)));
      parent.appendChild(a);
    }
  };

  // 3. One list of the players, a team at a time: starters best first, then who came on,
  // then the unused bench folded.
  const rated = lineupRated(lineup);
  const figure = rated ? 4 : 10;      // the rating, or without any the impact
  const byRatingDesc = (rows) => [...rows].sort((a, b) => (b[figure] ?? -Infinity) - (a[figure] ?? -Infinity));
  const playerRow = (p, sideKey, { sub = false } = {}) => {
    const [pid, name, , shirt, rating, mins, goals, assists] = p;
    const row = el('button', 'lineup-row is-clickable');
    row.type = 'button';
    row.addEventListener('click', () => openPlayer(pid, sideKey));
    row.appendChild(el('span', 'lineup-row__num', shirt != null ? String(shirt) : ''));
    const main = el('span', 'lineup-row__name');
    main.appendChild(el('span', 'lineup-row__nm', name || '–'));
    appendEventIcons(main, goals, assists);
    appendLineupFlags(main, p);
    const ext = lineupExt(p);
    let note = null;
    if (sub) {
      const replaced = ext.for ? nameOf.get(ext.for) : null;
      note = `${ext.on ?? (90 - mins)}'${replaced ? ` · ${t('match.lineups.forName', { name: pitchPlayerName(replaced) })}` : ''}`;
    } else {
      const off = lineupOffMinute(p);
      if (off != null) note = t('match.lineups.offAt', { min: off });
    }
    if (note) {
      const stack = el('span', 'lineup-row__stack');
      const sm = el('span', 'lineup-row__for');
      sm.append(_lineupIcon(sub ? 'subIn' : 'subOut'), document.createTextNode(note));
      stack.append(main, sm);
      row.appendChild(stack);
    } else {
      row.appendChild(main);
    }
    const isMotm = Boolean(motmId && pid && pid === motmId);
    if (!rated) {
      const pill = pitchMetricPill(p, 'vaep');
      const impact = el('span', `lineup-row__rating ${pill?.cls || 'is-empty'}`, pill?.text || '–');
      impact.title = t('match.lineups.modeImpact');
      row.appendChild(impact);
      return row;
    }
    const rEl = el('span', ['lineup-row__rating', rating != null ? lineupRatingClass(rating) : 'is-empty', isMotm ? 'is-motm' : ''].filter(Boolean).join(' '));
    rEl.appendChild(document.createTextNode(rating != null ? Number(rating).toFixed(1) : '–'));
    if (isMotm) rEl.appendChild(_lineupIcon('star'));
    row.appendChild(rEl);
    return row;
  };

  const listCard = el('div', 'match-card lineup-players');
  const switcher = el('div', 'lineup-players__switch');
  switcher.setAttribute('role', 'tablist');
  const panes = [];
  for (const [sideKey, sideName, color, teamId] of sides) {
    const sd = lineup[sideKey];
    if (!sd) continue;
    const btn = el('button', 'lineup-players__tab');
    btn.type = 'button';
    btn.setAttribute('role', 'tab');
    const crest = teamId && typeof teamLogo === 'function' ? teamLogo(teamId, sideName, true) : null;
    if (crest) btn.appendChild(crest);
    btn.appendChild(el('span', '', sideName));
    switcher.appendChild(btn);

    const pane = el('div', 'lineup-players__pane');
    // Its team's name over each list where both show side by side (a wide screen, match.css).
    const paneHead = el('div', 'lineup-players__pane-head');
    const paneCrest = teamId && typeof teamLogo === 'function' ? teamLogo(teamId, sideName, true) : null;
    if (paneCrest) { paneCrest.alt = ''; paneHead.appendChild(paneCrest); }
    paneHead.appendChild(el('span', '', sideName));
    if (!rated) paneHead.appendChild(el('small', 'lineup-players__figure', t('match.lineups.modeImpact')));
    pane.appendChild(paneHead);
    const list = el('div', 'lineup-list');
    for (const p of byRatingDesc(sd.starters || [])) list.appendChild(playerRow(p, sideKey));
    pane.appendChild(list);
    const used = byRatingDesc((sd.subs || []).filter((p) => p[5] != null && p[5] > 0));
    if (used.length) {
      pane.appendChild(el('div', 'lineup-subhead', t('match.lineups.subs')));
      const subList = el('div', 'lineup-list');
      for (const p of used) subList.appendChild(playerRow(p, sideKey, { sub: true }));
      pane.appendChild(subList);
    }
    const bench = (sd.subs || []).filter((p) => p[5] == null || p[5] === 0);
    if (bench.length) {
      const fold = el('details', 'lineup-bench');
      fold.appendChild(el('summary', '', t('match.lineups.benchN', { n: bench.length })));
      const benchList = el('div', 'lineup-list');
      for (const p of bench) {
        const [, name, posId, shirt] = p;
        const row = el('div', 'lineup-row lineup-row--bench');
        row.appendChild(el('span', 'lineup-row__num', shirt != null ? String(shirt) : ''));
        row.appendChild(el('span', 'lineup-row__name', name || '–'));
        const posCode = playerPosCode(posId);
        row.appendChild(posCode ? el('span', 'lineup-pos-tag', t(`match.lineups.pos.${posCode}`)) : el('span', ''));
        benchList.appendChild(row);
      }
      fold.appendChild(benchList);
      pane.appendChild(fold);
    }
    panes.push({ btn, pane, color });
    listCard.appendChild(pane);
  }
  const show = (i) => panes.forEach((x, j) => {
    x.btn.setAttribute('aria-selected', String(i === j));
    x.pane.hidden = i !== j;
  });
  panes.forEach((x, i) => {
    x.btn.addEventListener('click', () => show(i));
    x.btn.style.setProperty('--side-color', x.color);
  });
  show(0);
  listCard.insertBefore(switcher, listCard.firstChild);
  listCard.insertBefore(el('h3', 'match-card__title', t('match.lineups.players')), switcher);
  wrap.appendChild(listCard);
  return wrap;
}

/* A player's few numbers that tell the story of their match, chosen by position:
   goals and assists first when there are any, then what the role is judged on. */
function playerKeyNumbers(row, limit = 4) {
  const st = lineupExt(row).s || {};
  const num = (k) => (typeof st[k] === 'number' && st[k] > 0 ? st[k] : null);
  const pair = (k) => (Array.isArray(st[k]) && st[k][1] > 0 ? `${st[k][0]}/${st[k][1]}` : null);
  const out = [];
  const add = (key, v) => { if (v != null && out.length < limit) out.push({ label: t(key), text: String(v) }); };
  add('match.lineups.goals', row?.[6] > 0 ? row[6] : null);
  add('match.lineups.assists', row?.[7] > 0 ? row[7] : null);
  const pos = typeof playerPosCode === 'function' ? playerPosCode(row?.[2]) : null;
  const shots = num('sh') ? `${st.sot ?? 0}/${st.sh}` : null;
  const defActs = (st.tkl || 0) + (st.int || 0) || null;
  const plan = {
    gk: [['match.lineups.stat.saves', typeof st.sav === 'number' ? st.sav : null], ['match.lineups.stat.conceded', typeof st.gc === 'number' ? st.gc : null], ['match.lineups.stat.passes', pair('pas')]],
    def: [['match.lineups.stat.tacklesInt', defActs], ['match.lineups.stat.clearances', num('clr')], ['match.lineups.stat.duelsWon', num('dw')], ['match.lineups.stat.passes', pair('pas')]],
    mid: [['match.lineups.stat.keyPasses', num('kp')], ['match.lineups.stat.passes', pair('pas')], ['match.lineups.stat.tacklesInt', defActs], ['match.lineups.stat.dribbles', pair('drb')]],
    fwd: [['match.lineups.stat.shots', shots], ['match.lineups.stat.keyPasses', num('kp')], ['match.lineups.stat.dribbles', pair('drb')], ['match.lineups.stat.boxTouches', num('box')]],
  }[pos || 'mid'] || [];
  for (const [key, v] of plan) add(key, v);
  return out;
}

if (typeof module !== 'undefined') {
  module.exports = {
    PLAY_STYLE_AXES,
    stylePos,
    pitchPlayerName,
    kitInk,
    formationPositions,
    lineupRatingClass,
    pitchMetricPill,
    playerPosCode,
    shotsForPlayer,
    lineupExt,
    lineupOffMinute,
    lineupCardKind,
    playerMatchStatGroups,
    playerKeyNumbers,
    playerEventLine,
    playerDerivedStats,
    seasonPercentile,
    seasonPercentileRows,
    lineupMatchEvents,
    playerMatchBests,
  };
}
