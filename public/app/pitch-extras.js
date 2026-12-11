/* ---------- PitchAPI lazy loaders & shared SVG visualisations ---------- */

const _pitchExtrasCache = new Map();
const _pitchLineupsCache = new Map();
const _pitchPlayersCache = new Map();

function _fetchSeasonJson(cache, url) {
  if (!cache.has(url)) {
    cache.set(
      url,
      fetch(url)
        .then((res) => (res.ok ? res.json() : null))
        .catch(() => null),
    );
  }
  return cache.get(url);
}

function fetchMatchExtras(season) {
  if (!season || Number(season) < 2025) return Promise.resolve(null);
  return _fetchSeasonJson(_pitchExtrasCache, `/data/match-extras-${season}.json`);
}

function fetchSeasonLineups(season) {
  if (!season || Number(season) < 2025) return Promise.resolve(null);
  return _fetchSeasonJson(_pitchLineupsCache, `/data/lineups-${season}.json`);
}

function fetchSeasonPlayers(season) {
  if (!season || Number(season) < 2025) return Promise.resolve(null);
  return _fetchSeasonJson(_pitchPlayersCache, `/data/players-${season}.json`);
}

/* Six tactical axes for the overlapping Play-Style radar. */
const PLAY_STYLE_AXES = [
  { key: 'ppda', label: 'style.axis.pressing', invert: true, fmt: (v) => `${Number(v).toFixed(1)} PPDA` },
  { key: 'field_tilt', label: 'style.axis.fieldTilt', invert: false, fmt: (v) => `${Number(v).toFixed(1)} %` },
  { key: 'direct_speed', label: 'style.axis.directness', invert: false, fmt: (v) => `${Number(v).toFixed(2)} m/s` },
  { key: 'xt', label: 'style.axis.threat', invert: false, fmt: (v) => `${Number(v).toFixed(2)} xT` },
  { key: 'box_entries', label: 'style.axis.boxEntries', invert: false, fmt: (v) => `${Number(v).toFixed(1)}` },
  { key: 'high_turnovers', label: 'style.axis.highTurnovers', invert: false, fmt: (v) => `${Number(v).toFixed(1)}` },
];

function styleAxisNorm(value, bounds, invert = false) {
  if (value == null || !Array.isArray(bounds) || bounds.length < 2) return 0.5;
  const [lo, hi] = bounds;
  if (hi <= lo) return 0.5;
  const raw = (value - lo) / (hi - lo);
  const clamped = Math.max(0, Math.min(1, invert ? 1 - raw : raw));
  return 0.16 + clamped * 0.80;
}

function renderPlayStyleRadar(aStyle, bStyle, leagueAvg, bounds, {
  aName = '',
  bName = '',
  aColor = 'var(--home)',
  bColor = 'var(--away)',
  title = '',
  note = '',
} = {}) {
  if (!aStyle) return null;
  const card = matchCard(title || t('style.title'), note || '');
  card.classList.add('style-card');
  card.style.setProperty('--style-a', aColor);
  card.style.setProperty('--home-bar', kitInk(aColor) === '#ffffff' ? aColor : '#94a3b8');
  card.style.setProperty('--away-bar', kitInk(bColor) === '#ffffff' ? bColor : '#94a3b8');

  const wrap = el('div', 'style-radar-wrap');
  const W = 380;
  const H = 256;
  const cx = W / 2;
  const cy = H / 2;
  const radius = 78;
  const svg = svgEl('svg', { class: 'style-radar', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': title || t('style.title') });

  const n = PLAY_STYLE_AXES.length;
  const pt = (i, rFrac) => {
    const angle = -Math.PI / 2 + (i * 2 * Math.PI) / n;
    return [cx + Math.cos(angle) * radius * rFrac, cy + Math.sin(angle) * radius * rFrac];
  };

  for (const ring of [0.25, 0.5, 0.75, 1.0]) {
    const pts = PLAY_STYLE_AXES.map((_, i) => pt(i, ring).map((v) => v.toFixed(1)).join(',')).join(' ');
    svg.appendChild(svgEl('polygon', { class: 'style-radar__grid', points: pts }));
  }
  PLAY_STYLE_AXES.forEach((axis, i) => {
    const [x2, y2] = pt(i, 1.0);
    svg.appendChild(svgEl('line', { class: 'style-radar__spoke', x1: cx, y1: cy, x2: x2.toFixed(1), y2: y2.toFixed(1) }));
    const [lx, ly] = pt(i, 1.22);
    const isCenter = Math.abs(lx - cx) < 12;
    const lbl = svgEl('text', {
      class: 'style-radar__label',
      x: (isCenter ? cx : lx + (lx > cx ? 4 : -4)).toFixed(1),
      y: (isCenter ? (ly < cy ? ly - 2 : ly + 8) : ly + 3.5).toFixed(1),
      'text-anchor': isCenter ? 'middle' : lx > cx ? 'start' : 'end',
    });
    lbl.textContent = t(axis.label);
    svg.appendChild(lbl);
  });

  if (leagueAvg) {
    const avgPts = PLAY_STYLE_AXES.map((axis, i) => pt(i, styleAxisNorm(leagueAvg[axis.key], bounds?.[axis.key], axis.invert)).map((v) => v.toFixed(1)).join(',')).join(' ');
    svg.appendChild(svgEl('polygon', { class: 'style-radar__avg', points: avgPts }));
  }

  const drawPoly = (style, color, cls) => {
    if (!style) return;
    const pts = PLAY_STYLE_AXES.map((axis, i) => pt(i, styleAxisNorm(style[axis.key], bounds?.[axis.key], axis.invert)).map((v) => v.toFixed(1)).join(',')).join(' ');
    svg.appendChild(svgEl('polygon', {
      class: `style-radar__poly ${cls}`,
      points: pts,
      style: `fill: ${color}; stroke: ${color}`,
    }));
    PLAY_STYLE_AXES.forEach((axis, i) => {
      const [px, py] = pt(i, styleAxisNorm(style[axis.key], bounds?.[axis.key], axis.invert));
      svg.appendChild(svgEl('circle', {
        class: 'style-radar__dot',
        cx: px.toFixed(1),
        cy: py.toFixed(1),
        r: 3.2,
        style: `fill: ${color}`,
      }));
    });
  };

  drawPoly(bStyle, bColor, 'style-radar__poly--b');
  drawPoly(aStyle, aColor, 'style-radar__poly--a');
  wrap.appendChild(svg);

  // Legend
  const legend = el('div', 'style-legend');
  const legItem = (label, color, dashed = false) => {
    const span = el('span', 'style-legend__item');
    const sw = el('i', dashed ? 'style-legend__swatch is-dashed' : 'style-legend__swatch');
    sw.style.setProperty('--swatch', color);
    span.append(sw, document.createTextNode(label));
    return span;
  };
  legend.appendChild(legItem(aName, aColor));
  if (bStyle && bName) legend.appendChild(legItem(bName, bColor));
  if (leagueAvg) legend.appendChild(legItem(t('style.leagueAvg'), 'var(--ink-faint)', true));
  wrap.appendChild(legend);

  // Compact 6-row breakdown table
  const table = el('div', 'style-rows');
  for (const axis of PLAY_STYLE_AXES) {
    const row = el('div', 'style-row');
    const aVal = aStyle[axis.key];
    const aRank = aStyle.ranks?.[axis.key];
    const left = el('span', 'style-row__val style-row__val--a');
    left.textContent = aVal != null ? axis.fmt(aVal) : '–';
    if (aRank != null) left.appendChild(el('em', 'style-row__rank', `#${aRank}`));

    const mid = el('span', 'style-row__label', t(axis.label));
    row.append(left, mid);

    if (bStyle) {
      const bVal = bStyle[axis.key];
      const bRank = bStyle.ranks?.[axis.key];
      const right = el('span', 'style-row__val style-row__val--b');
      if (bRank != null) right.appendChild(el('em', 'style-row__rank', `#${bRank}`));
      right.appendChild(document.createTextNode(bVal != null ? axis.fmt(bVal) : '–'));
      row.appendChild(right);
    } else if (leagueAvg) {
      const avgVal = leagueAvg[axis.key];
      const right = el('span', 'style-row__val style-row__val--avg', avgVal != null ? axis.fmt(avgVal) : '–');
      row.appendChild(right);
    }
    // The radar's scale as a bar under each row, read without the numbers: one club against the
    // league-average tick, or two clubs from the middle with the one further along bright.
    const norm = (style) => (style?.[axis.key] != null ? styleAxisNorm(style[axis.key], bounds?.[axis.key], axis.invert) : null);
    const aN = norm(aStyle);
    if (bStyle) {
      const bN = norm(bStyle);
      if (aN != null && bN != null) {
        if (aN !== bN) row.classList.add(aN > bN ? 'lead-h' : 'lead-a');
        const bars = el('div', 'mstats-bars style-row__bars');
        for (const [side, v] of [['h', aN], ['a', bN]]) {
          const track = el('span', `mstats-track is-${side}`);
          const fill = el('i');
          fill.style.width = `${(v * 100).toFixed(1)}%`;
          track.appendChild(fill);
          bars.appendChild(track);
        }
        row.appendChild(bars);
      }
    } else if (aN != null) {
      const bar = el('div', 'style-row__bar');
      const fill = el('i');
      fill.style.width = `${(aN * 100).toFixed(1)}%`;
      bar.appendChild(fill);
      const avgN = leagueAvg?.[axis.key] != null ? styleAxisNorm(leagueAvg[axis.key], bounds?.[axis.key], axis.invert) : null;
      if (avgN != null) {
        const tick = el('b', 'style-row__avg-tick');
        tick.style.left = `${(avgN * 100).toFixed(1)}%`;
        bar.appendChild(tick);
      }
      row.appendChild(bar);
    }
    table.appendChild(row);
  }

  const body = el('div', 'style-body');
  body.append(wrap, table);
  card.appendChild(body);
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
  const card = matchCard(t('match.flow.momentum'), t('match.flow.momentumNote'));
  card.classList.add('momentum-card');

  const W = 560;
  const H = 148;
  const pad = { top: 20, right: 10, bottom: 24, left: 10 };
  const pw = W - pad.left - pad.right;
  const midY = pad.top + (H - pad.top - pad.bottom) / 2;
  const halfH = (H - pad.top - pad.bottom) / 2 - 4;
  const maxMin = Math.max(92, ...momentum.map(([m]) => Number(m) || 0));
  const xOf = (m) => pad.left + (Math.min(maxMin, Math.max(0, Number(m))) / maxMin) * pw;

  const svg = svgEl('svg', { class: 'momentum-svg', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': t('match.flow.momentum') });
  svg.appendChild(svgEl('line', { class: 'momentum-mid', x1: pad.left, x2: W - pad.right, y1: midY, y2: midY }));
  const htX = xOf(45);
  svg.appendChild(svgEl('line', { class: 'momentum-ht', x1: htX, x2: htX, y1: pad.top, y2: H - pad.bottom }));

  const barW = Math.max(2.2, (pw / Math.max(momentum.length, 90)) * 0.78);
  for (const [m, val] of momentum) {
    if (!val) continue;
    const h = Math.max(2, (Math.min(100, Math.abs(val)) / 100) * halfH);
    const x = xOf(m) - barW / 2;
    const y = val > 0 ? midY - h : midY;
    const rect = svgEl('rect', {
      class: 'momentum-bar',
      x: x.toFixed(1),
      y: y.toFixed(1),
      width: barW.toFixed(1),
      height: h.toFixed(1),
      rx: 1,
      style: `fill: ${val > 0 ? homeColor : awayColor}`,
    });
    if (typeof attachTip === 'function') {
      const side = val > 0 ? homeName : awayName;
      attachTip(rect, `<b>${Math.round(m)}'</b> · ${esc(side)} (${Math.abs(Math.round(val))})`);
    }
    svg.appendChild(rect);
  }

  // Goals and red cards from the lineup events, on each side's edge: home above, away below.
  const marks = (events || []).filter((e) => _isGoal(e) || e.kind === 'red' || e.kind === 'second');
  if (marks.length) {
    const placed = { home: [], away: [] };
    for (const e of marks) {
      const x = xOf(_minuteValue(e.min));
      let lane = 0;
      while (placed[e.side].some((u) => u.lane === lane && Math.abs(u.x - x) < 15)) lane += 1;
      placed[e.side].push({ x, lane });
      const y = e.side === 'home' ? pad.top - 9 + lane * 15 : H - pad.bottom + 9 - lane * 15;
      const color = e.side === 'home' ? homeColor : awayColor;
      const g = svgEl('g', { class: `momentum-event is-${e.kind}`, transform: `translate(${x.toFixed(1)} ${y.toFixed(1)})` });
      if (_isGoal(e)) {
        // The ball icon used everywhere else, on a disc in the side's colour.
        g.appendChild(svgEl('circle', { r: 7.5, style: `fill: ${color}` }));
        const ball = _lineupIcon('goal');
        for (const [k, v] of Object.entries({ x: -6, y: -6, width: 12, height: 12 })) ball.setAttribute(k, v);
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

  for (const [m, lbl] of [[0, "0'"], [45, 'HT'], [90, "90'"]]) {
    const tx = svgEl('text', { class: 'momentum-tick', x: xOf(m).toFixed(1), y: H - 4, 'text-anchor': m === 0 ? 'start' : m === 90 ? 'end' : 'middle' });
    tx.textContent = lbl;
    svg.appendChild(tx);
  }

  card.appendChild(svg);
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
  const card = matchCard(t('match.flow.shotMap'), t('match.flow.shotMapNote'));
  card.classList.add('shotmap-card');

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
    el('span', 'shotmap-foot__key', t('match.flow.shotLegend')),
    el('span', 'shotmap-foot__dir', `${homeName} →`),
  );
  card.appendChild(foot);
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
    push('play', t('style.axis.fieldTilt'), advanced.field_tilt, (v) => `${Number(v).toFixed(1)} %`);
    push('model', t('style.axis.threat'), advanced.xt, (v) => Number(v).toFixed(2));
    push('model', 'VAEP', advanced.vaep, (v) => Number(v).toFixed(2));
    push('model', t('style.axis.pressing'), advanced.ppda, (v) => `${Number(v).toFixed(1)} PPDA`, true);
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
  const wrap = el('div', 'mstats-groups');
  for (const [key, rows] of Object.entries(groups)) {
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
      const hPos = Math.max(0, r.h);
      const aPos = Math.max(0, r.a);
      const sum = hPos + aPos;
      // A lower PPDA is the better press: the bars show each side's share of the better value.
      const hShare = sum > 0 ? (r.invert ? aPos : hPos) / sum : 0.5;
      if (key === 'play' && r.label === t('match.stats.possession')) {
        // Possession splits one whole: one bar, as both sites draw it.
        const bar = el('div', 'mstats-split');
        const bh = el('i', 'is-h');
        bh.style.width = `${(hShare * 100).toFixed(1)}%`;
        bar.append(bh, el('i', 'is-a'));
        item.appendChild(bar);
      } else {
        // Each side grows from the middle on its own track; the leader is bright, the other dimmed.
        const bars = el('div', 'mstats-bars');
        for (const [side, share] of [['h', hShare], ['a', 1 - hShare]]) {
          const track = el('span', `mstats-track is-${side}`);
          const fill = el('i');
          fill.style.width = `${(share * 100).toFixed(1)}%`;
          track.appendChild(fill);
          bars.appendChild(track);
        }
        item.appendChild(bars);
      }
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
    const hy = isHome ? 9 + (1 - u) * 82 : 9 + u * 82;
    const vx = isHome ? 9 + u * 82 : 9 + (1 - u) * 82;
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

function lineupRatingClass(r) {
  if (r == null) return '';
  if (r >= 9.0) return 'is-elite';
  if (r >= 8.0) return 'is-great';
  if (r >= 7.0) return 'is-good';
  if (r >= 6.0) return 'is-mid';
  return 'is-low';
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
    if (elo != null) {
      const eloPill = el('span', 'lineup-pitch__elo', String(elo));
      eloPill.title = `Elo ${elo}`;
      box.appendChild(eloPill);
    }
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

  // Overlay mode switcher: Rating | VAEP | xG
  let activeMode = 'rating';
  const modeBar = el('div', 'lineup-pitch__modes');
  modeBar.setAttribute('role', 'group');
  modeBar.setAttribute('aria-label', t('match.lineups.modes'));
  const pillRefs = [];
  const modes = [
    ['rating', t('match.lineups.modeRating')],
    ['vaep', 'VAEP'],
    ['xg', 'xG'],
  ];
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
        subOff.append(_lineupIcon('subOut'), el('span', '', `${offAt}'`));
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
        if (vaep != null) adv.push(`${vaep >= 0 ? '+' : ''}${Number(vaep).toFixed(2)} VAEP`);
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
    ['composite', 'players.col.impact', 'sign'],
    ['vaep90', 'VAEP/90', 'sign'],
    ['xt90', 'xT/90', 'f2'],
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
    ['composite', 'players.col.impact', 'sign'],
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
  head.append(ident, actions);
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
    const box = el('div', 'season-pct');
    box.appendChild(el('div', 'player-modal__shots-head', t(player.is_gk ? 'players.season.vsGk' : 'players.season.vsOut', { n: SEASON_MIN_MINS })));
    for (const r of rows) {
      const line = el('div', `season-pct__row ${_pctTier(r.pct)}`);
      const bar = el('span', 'season-pct__bar');
      const fill = el('i', 'season-pct__fill');
      fill.style.width = `${Math.max(3, r.pct)}%`;
      bar.appendChild(fill);
      line.append(
        el('span', 'season-pct__label', r.label.includes('.') ? t(r.label) : r.label),
        bar,
        el('span', 'season-pct__val', _fmtSeason(r.value, r.kind)),
        el('span', 'season-pct__num', String(r.pct)),
      );
      line.title = t('players.season.pctTip', { pct: r.pct });
      box.appendChild(line);
    }
    dialog.appendChild(box);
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
    const tip = `${e.min}' · ${what}${e.score ? ` ${e.score}` : ''} · ${who} (${e.side === 'home' ? homeName : awayName})`;
    mark.setAttribute('aria-label', tip);
    mark.setAttribute('role', 'img');
    if (typeof attachTip === 'function') attachTip(mark, esc(tip));
    else mark.title = tip;
    track.appendChild(mark);
  }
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
    if (shirt != null) nameRow.appendChild(el('span', 'player-modal__num', `#${shirt}`));
    nameRow.appendChild(el('strong', 'player-modal__name', name || '–'));
    titleBox.appendChild(nameRow);
    const posCode = playerPosCode(posId);
    const subBits = [
      entry.sideName,
      posCode ? t(`match.lineups.pos.${posCode}`) : null,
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
    head.append(ident, navWrap);
    dialog.appendChild(head);

    const statsGrid = el('div', 'player-modal__stats');
    const addStat = (label, val) => {
      const tile = el('div', 'player-modal__stat');
      tile.append(el('span', 'player-modal__stat-label', label), el('strong', 'player-modal__stat-val', val));
      statsGrid.appendChild(tile);
    };
    addStat(t('match.lineups.minutes'), mins != null ? `${mins}'` : '–');
    if (goals > 0) addStat(t('match.lineups.goals'), String(goals));
    if (assists > 0) addStat(t('match.lineups.assists'), String(assists));
    if (xg > 0) addStat('xG', Number(xg).toFixed(2));
    if (xa > 0) addStat('xA', Number(xa).toFixed(2));
    addStat('VAEP', vaep != null ? `${vaep >= 0 ? '+' : ''}${Number(vaep).toFixed(2)}` : '–');
    addStat('xT', xt != null ? `${xt >= 0 ? '+' : ''}${Number(xt).toFixed(2)}` : '–');
    const evLine = playerEventLine(entry.row, nameIndex);
    if (evLine) dialog.appendChild(el('p', 'player-modal__events', evLine));
    const bests = playerMatchBests(players.map((p) => p.row), idx);
    const bestKeys = new Set(bests.map((x) => x.key));
    if (bests.length) {
      const strip = el('div', 'match-best');
      strip.setAttribute('aria-label', t('match.lineups.best'));
      for (const x of bests) {
        const pill = el('span', 'match-best__pill');
        const label = x.key === 'vaep' ? 'VAEP' : x.key === 'xg' ? 'xG' : x.key === 'shots' ? t('match.lineups.stat.shotsAll') : t(`match.lineups.stat.${x.key}`);
        const shown = x.key === 'vaep' ? `+${x.value.toFixed(2)}` : x.key === 'xg' ? x.value.toFixed(2) : String(x.value);
        pill.append(el('b', 'match-best__rank', x.joint ? '=1' : '1'), document.createTextNode(` ${label} `), el('strong', '', shown));
        pill.title = t(x.joint ? 'match.lineups.bestJoint' : 'match.lineups.best');
        strip.appendChild(pill);
      }
      dialog.appendChild(strip);
    }
    dialog.appendChild(statsGrid);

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
      dialog.appendChild(gWrap);
    }

    const pShots = shotsForPlayer(shots, entry.sideKey, name);
    if (pShots.length) {
      const sSec = el('div', 'player-modal__shots');
      sSec.appendChild(el('div', 'player-modal__shots-head', `${t('match.lineups.shots')} · xG`));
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
  const byVaep = [...allPlayers].filter((x) => x.row[10] != null).sort((a, b) => b.row[10] - a.row[10]);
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

  // 1. Pitch Card
  const pitchCard = renderLineupPitch(lineup, {
    homeName, awayName, homeColor, awayColor, homeId, awayId, homeElo, awayElo, motmId,
    onPlayerClick: openPlayer,
  });
  if (pitchCard) wrap.appendChild(pitchCard);

  // 2. MotM + Top VAEP strip
  if (byRating.length || byVaep.length) {
    const motmCard = el('div', 'match-card motm-strip');
    if (byRating.length) {
      const top = byRating[0];
      const box = el('div', 'motm-item');
      const valRow = el('span', 'motm-item__sub');
      const rBadge = el('span', `lineup-row__rating ${lineupRatingClass(top.row[4])} is-motm`);
      rBadge.append(document.createTextNode(Number(top.row[4]).toFixed(1)), _lineupIcon('star'));
      valRow.append(document.createTextNode(`${top.sideName} · `), rBadge);
      box.append(
        el('span', 'motm-item__label', t('match.lineups.motm')),
        el('strong', 'motm-item__name', top.row[1] || '–'),
        valRow,
      );
      motmCard.appendChild(box);
    }
    if (byVaep.length) {
      const topV = byVaep[0];
      const box = el('div', 'motm-item');
      box.append(
        el('span', 'motm-item__label', t('match.lineups.topVaep')),
        el('strong', 'motm-item__name', topV.row[1] || '–'),
        el('span', 'motm-item__sub', `${topV.sideName} · ${topV.row[10] >= 0 ? '+' : ''}${Number(topV.row[10]).toFixed(2)} VAEP`),
      );
      motmCard.appendChild(box);
    }
    wrap.appendChild(motmCard);
  }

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

  // 3. Used Substitutes (2-column Home | Away split)
  // Every player list below the pitch reads best first: highest rating on top, unrated last.
  const byRatingDesc = (rows) => [...rows].sort((a, b) => (b[4] ?? -Infinity) - (a[4] ?? -Infinity));
  const usedHome = byRatingDesc((lineup.home?.subs || []).filter((p) => p[5] != null && p[5] > 0));
  const usedAway = byRatingDesc((lineup.away?.subs || []).filter((p) => p[5] != null && p[5] > 0));
  if (usedHome.length || usedAway.length) {
    const subsCard = matchCard(t('match.lineups.subs'), '');
    subsCard.classList.add('lineup-split-card');
    const cols = el('div', 'lineup-split-cols');
    for (const [sideKey, sideName, rows] of [['home', homeName, usedHome], ['away', awayName, usedAway]]) {
      const col = el('div', 'lineup-split-col');
      col.appendChild(el('div', 'lineup-subhead', sideName));
      const ul = el('div', 'lineup-list');
      for (const p of rows) {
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
        const replaced = ext.for ? nameOf.get(ext.for) : null;
        if (replaced) {
          const stack = el('span', 'lineup-row__stack');
          stack.append(main, el('span', 'lineup-row__for', t('match.lineups.forName', { name: pitchPlayerName(replaced) })));
          row.appendChild(stack);
        } else {
          row.appendChild(main);
        }
        const metaCols = el('span', 'lineup-row__meta');
        const subIn = el('span', 'lineup-row__subin');
        subIn.append(_lineupIcon('subIn'), document.createTextNode(`${ext.on ?? (90 - mins)}'`));
        metaCols.appendChild(subIn);
        row.appendChild(metaCols);
        row.appendChild(
          rating != null
            ? el('span', `lineup-row__rating ${lineupRatingClass(rating)}`, Number(rating).toFixed(1))
            : el('span', 'lineup-row__rating is-empty', '–'),
        );
        ul.appendChild(row);
      }
      col.appendChild(ul);
      cols.appendChild(col);
    }
    subsCard.appendChild(cols);
    wrap.appendChild(subsCard);
  }

  // 4. Unused Bench (2-column Home | Away split)
  const benchHome = (lineup.home?.subs || []).filter((p) => p[5] == null || p[5] === 0);
  const benchAway = (lineup.away?.subs || []).filter((p) => p[5] == null || p[5] === 0);
  if (benchHome.length || benchAway.length) {
    const benchCard = matchCard(t('match.lineups.bench'), '');
    benchCard.classList.add('lineup-split-card', 'lineup-bench-card');
    const cols = el('div', 'lineup-split-cols');
    for (const [, sideName, rows] of [['home', homeName, benchHome], ['away', awayName, benchAway]]) {
      const col = el('div', 'lineup-split-col');
      col.appendChild(el('div', 'lineup-subhead', sideName));
      const ul = el('div', 'lineup-list');
      for (const p of rows) {
        const [, name, posId, shirt] = p;
        const row = el('div', 'lineup-row lineup-row--bench');
        row.appendChild(el('span', 'lineup-row__num', shirt != null ? String(shirt) : ''));
        const main = el('span', 'lineup-row__name');
        main.appendChild(el('span', 'lineup-row__nm', name || '–'));
        row.appendChild(main);
        const posCode = playerPosCode(posId);
        row.appendChild(posCode ? el('span', 'lineup-pos-tag', t(`match.lineups.pos.${posCode}`)) : el('span', ''));
        ul.appendChild(row);
      }
      col.appendChild(ul);
      cols.appendChild(col);
    }
    benchCard.appendChild(cols);
    wrap.appendChild(benchCard);
  }

  // 5. Full Player Stats below (starters + used subs, clickable)
  const statsSection = el('div', 'lineups-stats-section');
  statsSection.appendChild(el('h3', 'lineups-stats-section__title', t('match.lineups.fullStats')));
  const grid = el('div', 'lineups-grid');

  for (const [sideKey, sideName, color] of sides) {
    const sd = lineup[sideKey];
    if (!sd) continue;
    const meta = [sd.formation, sd.coach ? `${t('match.lineups.coach')}: ${sd.coach}` : ''].filter(Boolean).join(' · ');
    const card = matchCard(sideName, meta);
    card.classList.add('lineup-card');
    card.style.setProperty('--side-color', color);

    const renderList = (rows, heading) => {
      if (!rows.length) return;
      if (heading) card.appendChild(el('div', 'lineup-subhead', heading));
      const ul = el('div', 'lineup-list');
      for (const p of rows) {
        const [pid, name, , shirt, rating, , goals, assists] = p;
        const row = el('button', 'lineup-row is-clickable');
        row.type = 'button';
        row.addEventListener('click', () => openPlayer(pid, sideKey));
        row.appendChild(el('span', 'lineup-row__num', shirt != null ? String(shirt) : ''));
        const main = el('span', 'lineup-row__name');
        main.appendChild(el('span', 'lineup-row__nm', name || '–'));
        appendEventIcons(main, goals, assists);
        appendLineupFlags(main, p);
        row.appendChild(main);
        const isMotm = Boolean(motmId && pid && pid === motmId);
        const rEl = el('span', ['lineup-row__rating', lineupRatingClass(rating), isMotm ? 'is-motm' : ''].filter(Boolean).join(' '));
        rEl.appendChild(document.createTextNode(rating != null ? Number(rating).toFixed(1) : '–'));
        if (isMotm) rEl.appendChild(_lineupIcon('star'));
        row.appendChild(rEl);
        ul.appendChild(row);
      }
      card.appendChild(ul);
    };

    renderList(byRatingDesc(sd.starters || []), t('match.lineups.starters'));
    const usedSubs = byRatingDesc((sd.subs || []).filter((p) => p[5] != null && p[5] > 0));
    renderList(usedSubs, t('match.lineups.subs'));
    grid.appendChild(card);
  }
  statsSection.appendChild(grid);
  wrap.appendChild(statsSection);
  return wrap;
}

if (typeof module !== 'undefined') {
  module.exports = {
    PLAY_STYLE_AXES,
    styleAxisNorm,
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
    playerEventLine,
    playerDerivedStats,
    seasonPercentile,
    seasonPercentileRows,
    lineupMatchEvents,
    playerMatchBests,
  };
}
