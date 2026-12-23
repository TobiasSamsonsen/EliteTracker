/* ---------- rating ladder ----------------------------------------- */

const LADDER_COMPACT_W = 560;    // px below which the strip switches to compact overview dots
const LADDER_MARKER_PX = 32;     // px square badge size on the wide strip
const LADDER_LANE_STEP = 40;     // px vertical distance between packed lanes
const LADDER_AXIS_BAND = 46;     // px height of the central axis band on wide strip
const LADDER_AXIS_GAP = 18;      // px clearance between axis band and lane 0
const LADDER_EDGE_PAD = 24;      // px horizontal inset on each end of the wide strip
const LADDER_COMPACT_PAD = 12;   // px horizontal inset on each end of the compact strip
const LADDER_LARGE_GAP = 40;     // Elo points considered a major tier break

let ladderFilter = 'all';
let ladderLastWidth = 0;

/* Collect clubs across both divisions (or one when filtered), sorted highest
   rating first, with overall/filtered rank and exact point gaps to neighbours. */
function ladderTeams(reports, filter = 'all') {
  const entries = Object.entries(reports || {}).filter(([slug]) =>
    filter === 'all' || slug === filter
  );
  const teams = entries.flatMap(([slug, report]) =>
    (report?.table || []).map((row) => ({
      team: row.team,
      teamId: String(row.team_id),
      rating: Number(row.rating),
      ratingChange: row.rating_change != null ? Number(row.rating_change) : null,
      ratingStart: row.rating_start != null ? Number(row.rating_start) : null,
      divisionPos: row.position != null ? Number(row.position) : null,
      tier: slug === 'eliteserien' ? 1 : 2,
      slug,
    }))
  );
  teams.sort((a, b) => b.rating - a.rating || a.team.localeCompare(b.team));
  teams.forEach((team, i) => {
    team._rank = i + 1;
    const above = i > 0 ? teams[i - 1] : null;
    const below = i < teams.length - 1 ? teams[i + 1] : null;
    team.gapAbove = above ? above.rating - team.rating : null;
    team.aboveTeam = above ? above.team : null;
    team.gapBelow = below ? team.rating - below.rating : null;
    team.belowTeam = below ? below.team : null;
  });
  return teams;
}

/* Aggregate summary statistics for the visible clubs: bounds, per-division
   averages/ranges, and division overlap (when OBOS's best exceeds ES's worst). */
function ladderStats(teams) {
  if (!teams || !teams.length) {
    return {
      low: 1500, high: 1500, span: 0,
      byTier: { 1: null, 2: null },
      overlap: 0, overlapMin: null, overlapMax: null, crossoverCount: 0,
    };
  }
  const ratings = teams.map((t) => t.rating);
  const low = Math.min(...ratings);
  const high = Math.max(...ratings);
  const byTier = { 1: null, 2: null };
  for (const tier of [1, 2]) {
    const group = teams.filter((t) => t.tier === tier);
    if (!group.length) continue;
    const vals = group.map((t) => t.rating);
    const sum = vals.reduce((acc, v) => acc + v, 0);
    byTier[tier] = {
      count: group.length,
      avg: sum / group.length,
      min: Math.min(...vals),
      max: Math.max(...vals),
    };
  }
  let overlap = 0;
  let overlapMin = null;
  let overlapMax = null;
  let crossoverCount = 0;
  if (byTier[1] && byTier[2] && byTier[2].max > byTier[1].min) {
    overlapMin = byTier[1].min;
    overlapMax = byTier[2].max;
    overlap = overlapMax - overlapMin;
    crossoverCount = teams.filter((t) => t.tier === 2 && t.rating > byTier[1].min).length;
  }
  return { low, high, span: high - low, byTier, overlap, overlapMin, overlapMax, crossoverCount };
}

/* Choose clean round Elo tick steps so labels never crowd each other. */
function ladderTicks(low, high, widthPx, compact = false) {
  const span = Math.max(high - low, 1);
  const minPx = compact ? 64 : 110;
  const usable = Math.max(widthPx - (compact ? LADDER_COMPACT_PAD : LADDER_EDGE_PAD) * 2, 80);
  const candidates = [25, 50, 100, 200, 250];
  let step = candidates[candidates.length - 1];
  for (const s of candidates) {
    const count = Math.floor(high / s) - Math.ceil(low / s) + 1;
    if (count <= 1 || usable / count >= minPx) {
      step = s;
      break;
    }
  }
  const ticks = [];
  const start = Math.ceil(low / step) * step;
  for (let r = start; r <= high; r += step) {
    ticks.push({ value: r, label: String(r), fraction: (r - low) / span });
  }
  return ticks;
}

/* Greedy lowest-free-lane interval packing.
   Places clubs highest-first into the smallest non-negative lane whose
   already-placed items are all at least `minSepPx` away horizontally. */
function packLadderLanes(sideTeams, xOf, minSepPx) {
  const ordered = [...sideTeams].sort((a, b) => b.rating - a.rating || a.team.localeCompare(b.team));
  const lanes = [];
  for (const team of ordered) {
    const x = xOf(team.rating);
    let lane = 0;
    while (lanes[lane] && lanes[lane].some((px) => Math.abs(px - x) < minSepPx)) {
      lane += 1;
    }
    if (!lanes[lane]) lanes[lane] = [];
    lanes[lane].push(x);
    team._lane = lane;
  }
  return lanes.length;
}

/* Compute exact proportional coordinates for the strip and the list.
   Supports legacy numeric 3rd arg (`maxStack`) or an options object. */
function layoutLadder(teams, track, opts = {}) {
  const options = typeof opts === 'number' ? { maxAbove: opts } : (opts || {});
  const stats = ladderStats(teams);
  const low = options.bounds ? options.bounds.low : stats.low;
  const high = options.bounds ? options.bounds.high : stats.high;
  const span = high - low;
  const trackWidth = (track && track.clientWidth) || options.width || 1000;
  const compact = options.compact != null ? options.compact : trackWidth < LADDER_COMPACT_W;
  const hasBoth = teams.some((t) => t.tier === 1) && teams.some((t) => t.tier === 2);
  const split = options.split != null ? options.split : hasBoth;
  const pad = compact ? LADDER_COMPACT_PAD : LADDER_EDGE_PAD;
  const usable = Math.max(trackWidth - pad * 2, 1);

  const fraction = (rating) => (span <= 0 ? 0.5 : (rating - low) / span);
  const xPx = (rating) => pad + fraction(rating) * usable;
  const xCss = (rating) => `calc(${pad}px + ${fraction(rating).toFixed(5)} * (100% - ${pad * 2}px))`;
  const listX = (rating) => `calc(0.5rem + ${fraction(rating).toFixed(5)} * (100% - 1rem))`;

  const ticks = ladderTicks(low, high, trackWidth, compact).map((tick) => ({
    ...tick,
    left: xCss(tick.value),
    listLeft: listX(tick.value),
  }));

  for (const team of teams) {
    team._fraction = fraction(team.rating);
    team._xPx = xPx(team.rating);
    team._left = xCss(team.rating);
    team._listX = listX(team.rating);
    team._side = split ? (team.tier === 1 ? 'above' : 'below') : 'above';
    team._label = null;
  }

  if (compact) {
    const axisY = split ? 34 : 38;
    const height = split ? 78 : 58;
    for (const team of teams) {
      team._lane = 0;
      team._topPx = team._side === 'above' ? axisY - 17 : axisY + 23;
      team._top = `${team._topPx}px`;
      team._stemH = 0;
    }
    return {
      compact: true, split, low, high, span, pad, width: trackWidth,
      axisY, height: `${height}px`, heightPx: height,
      depthAbove: 1, depthBelow: split ? 1 : 0, depth: 1,
      ticks, xCss, listX, fraction,
    };
  }

  const markerPx = trackWidth < 760 ? 28 : LADDER_MARKER_PX;
  const laneStep = markerPx + 8;
  const minSepPx = markerPx + 8;
  const aboveTeams = teams.filter((t) => t._side === 'above');
  const belowTeams = teams.filter((t) => t._side === 'below');

  const usedAbove = packLadderLanes(aboveTeams, xPx, minSepPx);
  const usedBelow = split ? packLadderLanes(belowTeams, xPx, minSepPx) : 0;
  const depthAbove = Math.max(options.maxAbove || 0, usedAbove, 1);
  const depthBelow = split ? Math.max(options.maxBelow || 0, usedBelow, 1) : 0;

  const topPad = 32;
  const bottomPad = split ? 32 : 20;
  const aboveBlock = topPad + depthAbove * laneStep + LADDER_AXIS_GAP;
  const axisY = aboveBlock + LADDER_AXIS_BAND / 2;
  const belowBlock = split ? (LADDER_AXIS_GAP + depthBelow * laneStep + bottomPad) : bottomPad;
  const heightPx = Math.round(aboveBlock + LADDER_AXIS_BAND + belowBlock);

  for (const team of teams) {
    if (team._side === 'above') {
      const bottomEdge = aboveBlock - LADDER_AXIS_GAP - team._lane * laneStep;
      team._topPx = bottomEdge - markerPx;
      team._stemH = Math.max(0, axisY - (team._topPx + markerPx));
    } else {
      team._topPx = aboveBlock + LADDER_AXIS_BAND + LADDER_AXIS_GAP + team._lane * laneStep;
      team._stemH = Math.max(0, team._topPx - axisY);
    }
    team._top = `${team._topPx}px`;
  }

  return {
    compact: false, split, low, high, span, pad, width: trackWidth,
    markerPx, axisY, aboveBlock, height: `${heightPx}px`, heightPx,
    depthAbove, depthBelow, depth: Math.max(depthAbove, depthBelow),
    ticks, xCss, listX, fraction,
  };
}

/* Build human-readable gap text for a club's tooltip. */
function ladderGapCopy(team) {
  const parts = [];
  if (team._rank === 1 && team.belowTeam) {
    const gap = Math.round(team.gapBelow);
    parts.push(gap === 0
      ? t('ladder.tip.tied', { team: team.belowTeam })
      : t('ladder.tip.leadsBy', { n: num(gap), team: team.belowTeam }));
  } else {
    if (team.aboveTeam) {
      const gap = Math.round(team.gapAbove);
      parts.push(gap === 0
        ? t('ladder.tip.tied', { team: team.aboveTeam })
        : t('ladder.tip.behind', { n: num(gap), team: team.aboveTeam }));
    }
    if (team.belowTeam) {
      const gap = Math.round(team.gapBelow);
      if (gap > 0) parts.push(t('ladder.tip.ahead', { n: num(gap), team: team.belowTeam }));
    }
  }
  return parts.join(' · ');
}

function ladderAriaLabel(team) {
  const rank = typeof rankText === 'function' ? rankText(team._rank) : `#${team._rank}`;
  const div = team.tier === 1 ? 'Eliteserien' : 'OBOS-ligaen';
  const rating = num(Math.round(team.rating));
  const gap = ladderGapCopy(team);
  return gap ? `${rank} ${team.team}, ${div}, ${rating}. ${gap}` : `${rank} ${team.team}, ${div}, ${rating}`;
}

/* The division on show: the picked one, or the only one a season has yet. */
function ladderShown(filter) {
  const slugs = Object.keys(state.reports || {});
  return slugs.length === 1 ? slugs[0] : filter;
}

/* Render division filter buttons and bind clicks once. */
function renderLadderFilter(reports) {
  const group = $('#ladder-filter');
  if (!group) return;
  const hasEs = (reports?.eliteserien?.table || []).length > 0;
  const hasOb = (reports?.obosligaen?.table || []).length > 0;
  if (ladderFilter === 'eliteserien' && !hasEs) ladderFilter = 'all';
  if (ladderFilter === 'obosligaen' && !hasOb) ladderFilter = 'all';
  group.hidden = !(hasEs && hasOb);
  for (const btn of group.querySelectorAll('[data-ladder-filter]')) {
    btn.setAttribute('aria-pressed', String(btn.dataset.ladderFilter === ladderFilter));
  }
  if (!group.dataset.bound) {
    group.dataset.bound = 'true';
    group.addEventListener('click', (event) => {
      const btn = event.target.closest('[data-ladder-filter]');
      if (!btn || btn.dataset.ladderFilter === ladderFilter) return;
      ladderFilter = btn.dataset.ladderFilter;
      if (typeof state !== 'undefined' && state.reports) renderLadder(state.reports);
    });
  }
}

/* Render the compact inline summary beside the filter. */
function renderLadderSummary(stats, filter) {
  const box = $('#ladder-summary');
  if (!box) return;
  filter = ladderShown(filter);
  box.replaceChildren();
  if (!stats.span && !stats.byTier[1] && !stats.byTier[2]) return;

  const addStat = (cls, dotTier, text) => {
    const item = el('span', `ladder__stat ${cls || ''}`.trim());
    if (dotTier) item.appendChild(el('span', `ladder__stat-dot ladder__stat-dot--t${dotTier}`));
    item.appendChild(el('span', '', text));
    box.appendChild(item);
  };

  if (filter === 'all' && stats.byTier[1] && stats.byTier[2]) {
    addStat('', 1, `Eliteserien ${t('ladder.avg').toLowerCase()} ${num(Math.round(stats.byTier[1].avg))}`);
    addStat('', 2, `OBOS ${t('ladder.avg').toLowerCase()} ${num(Math.round(stats.byTier[2].avg))}`);
    if (stats.overlap > 0) {
      const btn = el('span', 'ladder__stat ladder__stat--overlap', t('ladder.overlap', { n: num(Math.round(stats.overlap)) }));
      btn.dataset.overlapTrigger = 'true';
      box.appendChild(btn);
    } else {
      addStat('', 0, t('ladder.span', { n: num(Math.round(stats.span)) }));
    }
  } else {
    const tier = filter === 'obosligaen' ? 2 : 1;
    const info = stats.byTier[tier];
    if (info) {
      addStat('', tier, `${t('ladder.avg')} ${num(Math.round(info.avg))}`);
      addStat('', 0, t('ladder.span', { n: num(Math.round(stats.span)) }));
    }
  }
}

/* Build the central axis, vertical gridlines, division range/avg markers, and overlap band. */
function renderLadderAxisDOM(track, layout, stats) {
  track.querySelector('.ladder__grid')?.remove();
  track.querySelector('.ladder__axis')?.remove();
  track.classList.toggle('ladder__track--compact', layout.compact);
  track.classList.toggle('ladder__track--single', !layout.split);
  track.style.height = layout.height;
  track.style.setProperty('--axis-y', `${layout.axisY}px`);

  // Full-height subtle vertical gridlines + on-demand overlap wash
  const grid = el('div', 'ladder__grid');
  grid.setAttribute('aria-hidden', 'true');
  for (const tick of layout.ticks) {
    const line = el('div', 'ladder__gridline');
    line.style.left = tick.left;
    grid.appendChild(line);
  }
  if (layout.split && stats.overlap > 0 && layout.span > 0) {
    const leftF = layout.fraction(stats.overlapMin);
    const rightF = layout.fraction(stats.overlapMax);
    const band = el('div', 'ladder__overlap');
    band.style.left = layout.xCss(stats.overlapMin);
    band.style.width = `calc(${Math.max(0, rightF - leftF).toFixed(5)} * (100% - ${layout.pad * 2}px))`;
    grid.appendChild(band);
  }
  // Division average dashed reference guides + outer labels
  for (const tier of [1, 2]) {
    const info = stats.byTier[tier];
    if (!info) continue;
    const side = layout.split ? (tier === 1 ? 'above' : 'below') : 'above';
    const guide = el('div', `ladder__avg-guide ladder__avg-guide--t${tier}`);
    guide.dataset.side = side;
    guide.style.left = layout.xCss(info.avg);
    if (!layout.compact) {
      guide.appendChild(el('span', 'ladder__avg-label', `${t('ladder.avg')} ${num(Math.round(info.avg))}`));
    }
    grid.appendChild(guide);
  }
  grid.appendChild(el('div', 'ladder__rail'));
  track.appendChild(grid);

  // Central axis band (ticks, average diamonds, live rating pill — above stems & dots)
  const axis = el('div', 'ladder__axis');
  axis.setAttribute('aria-hidden', 'true');

  // Division average diamond markers on the axis
  for (const tier of [1, 2]) {
    const info = stats.byTier[tier];
    if (!info) continue;
    const avg = el('div', `ladder__avg ladder__avg--t${tier}`);
    avg.style.left = layout.xCss(info.avg);
    axis.appendChild(avg);
  }

  // Numeric tick labels
  for (const tick of layout.ticks) {
    const node = el('div', 'ladder__tick');
    node.style.left = tick.left;
    node.appendChild(el('span', '', tick.label));
    axis.appendChild(node);
  }

  // Live hover rating pill on the axis
  const pin = el('div', 'ladder__axis-pin');
  pin.hidden = true;
  axis.appendChild(pin);

  track.appendChild(axis);

  // Subtle side labels on wide split strip
  track.querySelectorAll('.ladder__side-label').forEach((n) => n.remove());
  if (!layout.compact && layout.split) {
    const topLbl = el('span', 'ladder__side-label ladder__side-label--above', 'Eliteserien');
    const botLbl = el('span', 'ladder__side-label ladder__side-label--below', 'OBOS-ligaen');
    topLbl.setAttribute('aria-hidden', 'true');
    botLbl.setAttribute('aria-hidden', 'true');
    track.append(topLbl, botLbl);
  }
}

function createLadderStem(team) {
  const stem = el('span', 'ladder__stem');
  stem.dataset.teamId = team.teamId;
  stem.dataset.tier = String(team.tier);
  stem.dataset.side = team._side;
  stem.appendChild(el('span', 'ladder__anchor'));
  return stem;
}

function placeLadderStem(stem, team, layout) {
  stem.style.left = team._left;
  stem.dataset.side = team._side;
  if (team._side === 'above') {
    stem.style.top = `${team._topPx + layout.markerPx}px`;
  } else {
    stem.style.top = `${layout.axisY}px`;
  }
  stem.style.height = `${team._stemH}px`;
}

function createLadderMarker(team, layout) {
  if (layout.compact) {
    const wrap = el('span', 'ladder__marker ladder__marker--compact');
    wrap.dataset.tier = String(team.tier);
    wrap.dataset.side = team._side;
    wrap.dataset.teamId = team.teamId;
    wrap.setAttribute('aria-hidden', 'true');
    wrap.appendChild(el('span', 'ladder__pip'));
    return wrap;
  }

  const wrap = el('button', 'ladder__marker');
  wrap.type = 'button';
  wrap.dataset.tier = String(team.tier);
  wrap.dataset.side = team._side;
  wrap.dataset.teamId = team.teamId;
  wrap.dataset.team = team.team;
  if (typeof isFavoriteClub === 'function' && isFavoriteClub(team.teamId)) wrap.classList.add('is-fav');

  const badge = el('span', 'ladder__badge');
  const img = el('img');
  img.src = `/logos/${team.teamId}.webp`;
  img.alt = '';
  img.loading = 'lazy';
  badge.appendChild(img);
  wrap.appendChild(badge);
  return wrap;
}

function placeLadderMarker(wrap, team, layout) {
  wrap.style.left = team._left;
  wrap.style.top = team._top;
  wrap.dataset.side = team._side;
  if (!layout.compact) {
    wrap.setAttribute('aria-label', ladderAriaLabel(team));
    wrap.style.setProperty('--marker-px', `${layout.markerPx}px`);
  }
}

/* Render the proportional rating strip into `#ladder-lanes`. */
function renderLadderStrip(track, teams, layout, stats, { animate = false } = {}) {
  track.replaceChildren();
  renderLadderAxisDOM(track, layout, stats);
  const els = new Map();
  const stems = new Map();

  if (!layout.compact) {
    const stemLayer = el('div', 'ladder__stems');
    stemLayer.setAttribute('aria-hidden', 'true');
    for (const team of teams) {
      const stem = createLadderStem(team);
      placeLadderStem(stem, team, layout);
      stemLayer.appendChild(stem);
      stems.set(team.teamId, stem);
    }
    track.appendChild(stemLayer);
  }

  for (const team of teams) {
    const marker = createLadderMarker(team, layout);
    placeLadderMarker(marker, team, layout);
    track.appendChild(marker);
    els.set(team.teamId, marker);
  }
  if (!animate && !layout.compact) {
    const tip = el('div', 'ladder__tip');
    tip.id = 'ladder-tip';
    tip.setAttribute('role', 'tooltip');
    tip.hidden = true;
    track.appendChild(tip);
  }
  return { els, stems };
}

/* Render the scannable ranked list with proportional scale track into `#ladder-list`. */
function renderLadderList(listEl, teams, layout, stats) {
  if (!listEl) return new Map();
  listEl.replaceChildren();
  listEl.setAttribute('role', 'region');
  listEl.setAttribute('aria-label', t('ladder.listAria'));

  const hasChanges = teams.some((team) => team.ratingChange != null);
  listEl.classList.toggle('ladder__list--no-change', !hasChanges);

  // Header row with aligned scale ticks
  const head = el('div', 'ladder__list-head');
  head.setAttribute('aria-hidden', 'true');
  head.append(
    el('span', 'ladder__col-rank', t('ladder.col.rank')),
    el('span', 'ladder__col-club', t('ladder.col.club')),
    el('span', 'ladder__col-rating', t('ladder.col.rating')),
    el('span', 'ladder__col-gap', t('ladder.col.gap')),
    el('span', 'ladder__col-change', t('ladder.col.change')),
  );
  const scaleHead = el('span', 'ladder__col-scale');
  const listTicks = ladderTicks(layout.low, layout.high, Math.max(200, Math.round(layout.width * 0.44)), layout.compact);
  for (const tick of listTicks) {
    const lbl = el('span', 'ladder__scale-tick', tick.label);
    lbl.style.left = layout.listX(tick.value);
    scaleHead.appendChild(lbl);
  }
  head.appendChild(scaleHead);
  listEl.appendChild(head);

  // Rows container with shared vertical gridlines & division avg reference lines
  const body = el('div', 'ladder__list-body');
  const scaleBg = el('div', 'ladder__list-grid');
  scaleBg.setAttribute('aria-hidden', 'true');
  for (const tick of layout.ticks) {
    const line = el('span', 'ladder__list-gridline');
    line.style.left = tick.listLeft;
    scaleBg.appendChild(line);
  }
  for (const tier of [1, 2]) {
    const info = stats.byTier[tier];
    if (!info) continue;
    const avgLine = el('span', `ladder__list-avg ladder__list-avg--t${tier}`);
    avgLine.style.left = layout.listX(info.avg);
    scaleBg.appendChild(avgLine);
  }
  body.appendChild(scaleBg);

  const rows = new Map();
  for (const team of teams) {
    const row = el('button', 'ladder__row');
    row.type = 'button';
    row.dataset.tier = String(team.tier);
    row.dataset.teamId = team.teamId;
    row.dataset.team = team.team;
    if (typeof isFavoriteClub === 'function' && isFavoriteClub(team.teamId)) row.classList.add('is-fav');
    row.setAttribute('aria-label', ladderAriaLabel(team));

    const rankStr = typeof rankText === 'function' ? rankText(team._rank) : `${team._rank}.`;
    const rank = el('span', 'ladder__row-rank', rankStr);

    const club = el('span', 'ladder__row-club');
    const img = el('img', 'ladder__row-logo');
    img.src = `/logos/${team.teamId}.webp`;
    img.alt = '';
    img.loading = 'lazy';
    club.append(img, el('span', 'ladder__row-name', team.team));

    const ratingCell = el('span', 'ladder__row-rating');
    ratingCell.appendChild(el('span', 'ladder__row-val', num(Math.round(team.rating))));
    // Compact mobile change sub-label (hidden on wide screens where Change has its own column)
    if (hasChanges && team.ratingChange != null && Math.round(team.ratingChange) !== 0) {
      const chg = Math.round(team.ratingChange);
      const sub = el('span', `ladder__row-subchg ${chg > 0 ? 'is-up' : 'is-down'}`, changeText(chg));
      ratingCell.appendChild(sub);
    }

    const gapVal = team.gapAbove != null ? Math.round(team.gapAbove) : null;
    const gapCell = el('span', `ladder__row-gap${gapVal != null && gapVal >= LADDER_LARGE_GAP ? ' is-large-gap' : ''}`,
      gapVal == null ? '—' : gapVal === 0 ? '0' : `−${num(gapVal)}`);

    const changeCell = el('span', 'ladder__row-change');
    if (hasChanges && team.ratingChange != null && Math.round(team.ratingChange) !== 0) {
      const chg = Math.round(team.ratingChange);
      changeCell.classList.add(chg > 0 ? 'is-up' : 'is-down');
      changeCell.textContent = changeText(chg);
    } else {
      changeCell.textContent = '—';
    }

    const scale = el('span', 'ladder__row-scale');
    scale.appendChild(el('span', 'ladder__row-rail'));
    const dot = el('span', 'ladder__dot');
    dot.style.left = team._listX;
    scale.appendChild(dot);

    row.append(rank, club, ratingCell, gapCell, changeCell, scale);
    body.appendChild(row);
    rows.set(team.teamId, row);
  }
  listEl.appendChild(body);
  return rows;
}

/* Position and show the floating tooltip inside `#ladder-lanes`, clamped so it
   never overflows the left or right edge of the track. */
function showLadderTip(track, team, layout) {
  const tip = track.querySelector('#ladder-tip');
  if (!tip || !team) return;
  const rankStr = typeof rankText === 'function' ? rankText(team._rank) : `#${team._rank}`;
  const divName = team.tier === 1 ? 'Eliteserien' : 'OBOS-ligaen';

  const topLine = el('div', 'ladder__tip-head');
  topLine.append(
    el('span', 'ladder__tip-rank', rankStr),
    el('span', 'ladder__tip-name', team.team),
    el('span', `ladder__tip-tier ladder__tip-tier--t${team.tier}`, divName),
  );

  const metrics = el('div', 'ladder__tip-metrics');
  metrics.appendChild(el('strong', 'ladder__tip-rating', num(Math.round(team.rating))));
  if (team.ratingChange != null && Math.round(team.ratingChange) !== 0) {
    const chg = Math.round(team.ratingChange);
    metrics.appendChild(el('span', `ladder__tip-chg ${chg > 0 ? 'is-up' : 'is-down'}`, changeText(chg)));
  }

  tip.replaceChildren(topLine, metrics);
  const gapStr = ladderGapCopy(team);
  if (gapStr) tip.appendChild(el('div', 'ladder__tip-gap', gapStr));

  tip.hidden = false;
  const trackW = track.clientWidth || layout.width || 1000;
  const tipW = tip.offsetWidth || 180;
  const tipH = tip.offsetHeight || 64;
  const clampedX = Math.max(tipW / 2 + 8, Math.min(trackW - tipW / 2 - 8, team._xPx));
  tip.style.left = `${clampedX}px`;

  // Open away from the central axis so the tooltip never covers the rail or rating pill.
  if (team._side === 'below') {
    tip.style.top = `${team._topPx + (layout.markerPx || LADDER_MARKER_PX) + 10}px`;
  } else {
    tip.style.top = `${team._topPx - tipH - 10}px`;
  }

  const pin = track.querySelector('.ladder__axis-pin');
  if (pin) {
    pin.hidden = false;
    pin.style.left = team._left;
    pin.textContent = String(Math.round(team.rating));
    pin.dataset.tier = String(team.tier);
  }
}

function hideLadderTip(track) {
  const tip = track.querySelector('#ladder-tip');
  if (tip) tip.hidden = true;
  const pin = track.querySelector('.ladder__axis-pin');
  if (pin) pin.hidden = true;
}

/* Cross-highlight strip marker <-> list row, clicks, touch peek, and keyboard navigation. */
function bindLadderInteractions(ladderEl) {
  if (!ladderEl || ladderEl.dataset.bound) return;
  ladderEl.dataset.bound = 'true';

  const getTrack = () => $('#ladder-lanes');
  const getList = () => $('#ladder-list');

  const clearHighlight = () => {
    const track = getTrack();
    const list = getList();
    if (track) {
      track.classList.remove('is-hovering');
      track.querySelectorAll('.is-highlighted').forEach((n) => n.classList.remove('is-highlighted'));
      hideLadderTip(track);
    }
    if (list) list.querySelectorAll('.is-highlighted').forEach((n) => n.classList.remove('is-highlighted'));
  };

  const highlightTeam = (teamId, { showTip = true } = {}) => {
    const track = getTrack();
    const list = getList();
    clearHighlight();
    if (!teamId || !track) return;
    track.classList.add('is-hovering');
    const marker = track.querySelector(`.ladder__marker[data-team-id="${teamId}"]`);
    const stem = track.querySelector(`.ladder__stem[data-team-id="${teamId}"]`);
    const row = list?.querySelector(`.ladder__row[data-team-id="${teamId}"]`);
    if (marker) marker.classList.add('is-highlighted');
    if (stem) stem.classList.add('is-highlighted');
    if (row) row.classList.add('is-highlighted');
    if (showTip && track._ladderTeams && track._ladderLayout) {
      const team = track._ladderTeams.find((item) => item.teamId === teamId);
      if (team) showLadderTip(track, team, track._ladderLayout);
    }
  };

  ladderEl.addEventListener('click', (event) => {
    const overlap = event.target.closest('[data-overlap-trigger]');
    if (!overlap) return;
    const track = getTrack();
    if (track) track.classList.toggle('is-overlap-active');
  });

  ladderEl.addEventListener('pointerover', (event) => {
    if (event.pointerType === 'touch') return;
    if (event.target.closest('[data-overlap-trigger]')) {
      const track = getTrack();
      if (track) track.classList.add('is-overlap-active');
      return;
    }
    const target = event.target.closest('.ladder__marker, .ladder__row');
    if (!target) return;
    const fromStrip = target.classList.contains('ladder__marker');
    highlightTeam(target.dataset.teamId, { showTip: fromStrip });
  });

  ladderEl.addEventListener('pointerout', (event) => {
    if (event.pointerType === 'touch') return;
    if (event.target.closest('[data-overlap-trigger]')) {
      const track = getTrack();
      if (track) track.classList.remove('is-overlap-active');
      return;
    }
    const leaving = event.target.closest('.ladder__marker, .ladder__row');
    if (!leaving) return;
    const entering = event.relatedTarget?.closest?.('.ladder__marker, .ladder__row');
    if (entering && entering.dataset.teamId === leaving.dataset.teamId) return;
    if (!entering) clearHighlight();
  });

  ladderEl.addEventListener('focusin', (event) => {
    const target = event.target.closest('.ladder__marker, .ladder__row');
    if (!target) return;
    highlightTeam(target.dataset.teamId, { showTip: target.classList.contains('ladder__marker') });
  });

  ladderEl.addEventListener('focusout', (event) => {
    if (!ladderEl.contains(event.relatedTarget)) clearHighlight();
  });

  ladderEl.addEventListener('click', (event) => {
    const marker = event.target.closest('.ladder__marker');
    if (marker) {
      event.stopPropagation();
      const track = getTrack();
      const tapToPeek = typeof coarsePointer !== 'undefined' && coarsePointer.matches && !track?.classList.contains('ladder__track--compact');
      if (tapToPeek && !marker.hasAttribute('data-tip-visible')) {
        track.querySelectorAll('.ladder__marker[data-tip-visible]').forEach((o) => o.removeAttribute('data-tip-visible'));
        marker.setAttribute('data-tip-visible', '');
        highlightTeam(marker.dataset.teamId, { showTip: true });
        return;
      }
      openTeamView(marker.dataset.teamId, marker.dataset.team);
      return;
    }
    const row = event.target.closest('.ladder__row');
    if (row) {
      event.stopPropagation();
      openTeamView(row.dataset.teamId, row.dataset.team);
    }
  });

  ladderEl.addEventListener('keydown', (event) => {
    const marker = event.target.closest('.ladder__marker');
    const row = event.target.closest('.ladder__row');
    if (!marker && !row) return;
    const isMarker = !!marker;
    const selector = isMarker ? '.ladder__marker' : '.ladder__row';
    const items = [...ladderEl.querySelectorAll(selector)].filter((item) => item.offsetParent);
    const idx = items.indexOf(event.target);
    if (idx === -1) return;

    let next = -1;
    if (event.key === 'Home') { event.preventDefault(); next = 0; }
    else if (event.key === 'End') { event.preventDefault(); next = items.length - 1; }
    else if (isMarker && event.key === 'ArrowLeft') { event.preventDefault(); next = Math.min(idx + 1, items.length - 1); }
    else if (isMarker && event.key === 'ArrowRight') { event.preventDefault(); next = Math.max(idx - 1, 0); }
    else if (!isMarker && event.key === 'ArrowDown') { event.preventDefault(); next = Math.min(idx + 1, items.length - 1); }
    else if (!isMarker && event.key === 'ArrowUp') { event.preventDefault(); next = Math.max(idx - 1, 0); }
    else if (event.key === 'Escape') { clearHighlight(); event.target.blur(); return; }

    if (next >= 0 && next !== idx) items[next].focus();
  });

  document.addEventListener('click', () => {
    const track = getTrack();
    if (!track) return;
    track.querySelectorAll('.ladder__marker[data-tip-visible]').forEach((w) => w.removeAttribute('data-tip-visible'));
    clearHighlight();
  }, { passive: true });
}

/* Render the legend under the ladder. */
function renderLadderLegend(stats, filter) {
  const legend = $('#ladder-legend');
  if (!legend) return;
  filter = ladderShown(filter);
  legend.replaceChildren();

  const items = [];
  if (filter === 'all' || filter === 'eliteserien') {
    items.push({ kind: 'tier', tier: 1, label: 'Eliteserien' });
  }
  if (filter === 'all' || filter === 'obosligaen') {
    items.push({ kind: 'tier', tier: 2, label: 'OBOS-ligaen' });
  }
  items.push({ kind: 'avg', label: t('ladder.legend.avg') });

  for (const item of items) {
    const key = el('span', 'legend__key');
    if (item.kind === 'tier') {
      const swatch = el('span', 'legend__swatch');
      swatch.style.background = item.tier === 1 ? 'var(--tier-1)' : 'var(--tier-2)';
      swatch.style.borderRadius = '2px';
      key.appendChild(swatch);
    } else if (item.kind === 'avg') {
      key.appendChild(el('span', 'legend__diamond'));
    } else if (item.kind === 'overlap') {
      key.appendChild(el('span', 'legend__overlap'));
    }
    key.appendChild(el('span', '', item.label));
    legend.appendChild(key);
  }
}

/* Main entry point called by app.js render(). */
function renderLadder(reports) {
  const track = $('#ladder-lanes');
  const listEl = $('#ladder-list');
  if (!track) return;

  renderLadderFilter(reports);
  const leagues = Object.values(reports);
  const lead = $('section[data-section="ladder"] .panel__head p');
  if (lead) lead.textContent = leagues.length === 1 ? t('ladder.descOne', { league: leagues[0].league.name }) : t('ladder.desc');
  const teams = ladderTeams(reports, ladderFilter);
  const stats = ladderStats(teams);
  renderLadderSummary(stats, ladderFilter);

  const layout = layoutLadder(teams, track);
  ladderLastWidth = layout.width;
  track._ladderTeams = teams;
  track._ladderLayout = layout;

  renderLadderStrip(track, teams, layout, stats);
  renderLadderList(listEl, teams, layout, stats);
  renderLadderLegend(stats, ladderFilter);
  bindLadderInteractions(track.closest('.ladder'));
}

/* ---------- ladder animation (delegated from grid.js) -------------- */

function initLadderAnimation(allReports) {
  const track = $('#ladder-lanes');
  const listEl = $('#ladder-list');
  if (!track) return null;

  let globalLow = Infinity;
  let globalHigh = -Infinity;
  let maxAbove = 1;
  let maxBelow = 0;

  for (const [, day] of allReports) {
    const dayTeams = ladderTeams(day, ladderFilter);
    if (!dayTeams.length) continue;
    for (const team of dayTeams) {
      if (team.rating < globalLow) globalLow = team.rating;
      if (team.rating > globalHigh) globalHigh = team.rating;
    }
  }
  const bounds = { low: globalLow, high: globalHigh };
  for (const [, day] of allReports) {
    const dayTeams = ladderTeams(day, ladderFilter);
    if (!dayTeams.length) continue;
    const lay = layoutLadder(dayTeams, track, { bounds, animate: true });
    maxAbove = Math.max(maxAbove, lay.depthAbove);
    maxBelow = Math.max(maxBelow, lay.depthBelow);
  }

  const teams = ladderTeams(allReports.get(0), ladderFilter);
  const stats = ladderStats(teams);
  const layout = layoutLadder(teams, track, { bounds, maxAbove, maxBelow, animate: true });
  const { els, stems } = renderLadderStrip(track, teams, layout, stats, { animate: true });
  renderLadderSummary(stats, ladderFilter);
  if (listEl) listEl.classList.add('is-animating');
  return { teams, els, stems, track, listEl, bounds, maxAbove, maxBelow };
}

function updateLadderAnimationFrame(animState, reports) {
  if (!animState) return;
  const latest = new Map(ladderTeams(reports, ladderFilter).map((team) => [team.teamId, team]));
  for (const team of animState.teams) {
    const next = latest.get(team.teamId);
    if (next) {
      team.rating = next.rating;
      team.ratingChange = next.ratingChange;
    }
  }
  animState.teams.sort((a, b) => b.rating - a.rating || a.team.localeCompare(b.team));
  animState.teams.forEach((t, i) => { t._rank = i + 1; });

  const stats = ladderStats(animState.teams);
  const layout = layoutLadder(animState.teams, animState.track, {
    bounds: animState.bounds,
    maxAbove: animState.maxAbove,
    maxBelow: animState.maxBelow,
    animate: true,
  });

  // Update axis markers (averages & overlap) and team positions in place
  for (const tier of [1, 2]) {
    const avgEl = animState.track.querySelector(`.ladder__avg--t${tier}`);
    const guideEl = animState.track.querySelector(`.ladder__avg-guide--t${tier}`);
    const info = stats.byTier[tier];
    if (avgEl && info) avgEl.style.left = layout.xCss(info.avg);
    if (guideEl && info) {
      guideEl.style.left = layout.xCss(info.avg);
      const lbl = guideEl.querySelector('.ladder__avg-label');
      if (lbl) lbl.textContent = `${t('ladder.avg')} ${num(Math.round(info.avg))}`;
    }
  }
  const overlapEl = animState.track.querySelector('.ladder__overlap');
  if (overlapEl) {
    if (stats.overlap > 0 && layout.span > 0) {
      overlapEl.hidden = false;
      overlapEl.style.left = layout.xCss(stats.overlapMin);
      overlapEl.style.width = `calc(${Math.max(0, layout.fraction(stats.overlapMax) - layout.fraction(stats.overlapMin)).toFixed(5)} * (100% - ${layout.pad * 2}px))`;
    } else {
      overlapEl.hidden = true;
    }
  }
  for (const team of animState.teams) {
    const wrap = animState.els.get(team.teamId);
    if (wrap) placeLadderMarker(wrap, team, layout);
    const stem = animState.stems?.get(team.teamId);
    if (stem) placeLadderStem(stem, team, layout);
  }
  renderLadderSummary(stats, ladderFilter);
}

if (typeof module !== 'undefined') {
  module.exports = {
    LADDER_LARGE_GAP,
    ladderTeams,
    ladderStats,
    ladderTicks,
    packLadderLanes,
    layoutLadder,
  };
}
