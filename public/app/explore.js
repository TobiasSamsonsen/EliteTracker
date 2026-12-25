/* ---------- explore: other ways to look at the numbers -------------- */

/* A gallery of cards, each opening one visualisation in the same panel. */
const EXPLORE_ITEMS = ['review', 'whatif', 'points', 'luck', 'best', 'races', 'attack', 'mountain', 'runin', 'referees', 'playoff'];
/* The visualisations that follow the rewind slider: they read one day's
   report. The rest take a whole season or every season, or carry time along
   an axis of their own, which the slider would only cut short. */
const EXPLORE_REWIND = new Set(['attack', 'luck', 'referees', 'whatif', 'playoff', 'points']);

function exploreThumb(id) {
  const svg = svgEl('svg', { class: 'explore-card__thumb', viewBox: '0 0 160 90', 'aria-hidden': 'true', 'data-tool': id });
  if (id === 'review') {
    svg.appendChild(svgEl('rect', { x: 0, y: 0, width: 160, height: 90, rx: 8, style: 'fill: #08101f' }));
    svg.appendChild(svgEl('path', { d: 'M0 24 Q40 10 80 24 T160 20', style: 'fill: none; stroke: #1f5eff; stroke-width: 1.8; opacity: 0.65' }));
    svg.appendChild(svgEl('path', { d: 'M0 52 Q45 36 90 52 T160 46', style: 'fill: none; stroke: #3db2c4; stroke-width: 1.6; opacity: 0.55' }));
    svg.appendChild(svgEl('path', { d: 'M0 74 Q40 62 80 74 T160 70', style: 'fill: none; stroke: #f2c600; stroke-width: 1.4; opacity: 0.45' }));
    svg.appendChild(svgEl('circle', { cx: 80, cy: 45, r: 19, style: 'fill: #1f5eff; opacity: 0.22' }));
    svg.appendChild(svgEl('path', { d: 'M80 29 L84 40 L96 41 L87 48 L90 59 L80 53 L70 59 L73 48 L64 41 L76 40 Z', style: 'fill: #f2c600' }));
    return svg;
  }
  if (id === 'mountain') {
    // Horizon baseline + crisp layered Viridis/YlGnBu probability peak.
    svg.appendChild(svgEl('line', { class: 'explore-thumb__avg', x1: 14, x2: 146, y1: 81, y2: 81 }));
    [1, 2, 3, 5, 7, 9, 8, 6, 5, 3, 2, 1].forEach((height, column) => {
      for (let level = 0; level < height; level += 1) {
        svg.appendChild(svgEl('rect', {
          x: 20 + column * 10, y: 79 - (level + 1) * 7.2, width: 8.6, height: 6.2, rx: 1.4,
          style: `fill: var(--seq-${Math.min(SEQ_STEPS, level + 1)})`,
        }));
      }
    });
  } else if (id === 'points') {
    // The chance climbing with each point, past the line where it is usually enough.
    [6, 10, 17, 27, 38, 48, 55, 59].forEach((height, i) => {
      svg.appendChild(svgEl('rect', { x: 18 + i * 16, y: 76 - height, width: 12, height, rx: 2.5, style: `fill: ${i < 5 ? 'var(--ink-faint)' : 'var(--accent)'}; opacity: ${i < 5 ? 0.45 : 1}` }));
    });
    svg.appendChild(svgEl('line', { class: 'explore-thumb__avg', x1: 14, x2: 146, y1: 77, y2: 77 }));
  } else if (id === 'races') {
    // Subtle horizontal gridlines + translucent area fill under leader + 4 crisp curves with endpoints.
    for (const y of [22, 46, 70]) {
      svg.appendChild(svgEl('line', { class: 'explore-thumb__avg', x1: 16, x2: 144, y1: y, y2: y, style: 'opacity: 0.45' }));
    }
    svg.appendChild(svgEl('polygon', {
      points: '20,68 50,58 80,38 110,22 140,14 140,78 20,78',
      style: `fill: ${raceColour(0)}; opacity: 0.14`,
    }));
    [[68, 58, 38, 22, 14], [22, 32, 48, 60, 72], [50, 44, 52, 64, 76], [76, 74, 70, 72, 75]].forEach((ys, i) => {
      const pts = ys.map((v, k) => `${20 + k * 30},${v}`).join(' ');
      svg.appendChild(svgEl('polyline', {
        points: pts,
        style: `fill: none; stroke: ${raceColour(i)}; stroke-width: ${i === 0 ? 3.2 : 2.5}; stroke-linejoin: round; stroke-linecap: round`,
      }));
      svg.appendChild(svgEl('circle', {
        cx: 140, cy: ys[ys.length - 1], r: i === 0 ? 3.6 : 2.8,
        style: `fill: ${raceColour(i)}; stroke: var(--panel); stroke-width: 1.2`,
      }));
    });
  } else if (id === 'predict') {
    // The game's own gesture: one odds bar, the grey draw handle lifted and
    // dragged by a pointer. One shape, readable at 72px.
    svg.appendChild(svgEl('rect', { x: 14, y: 33, width: 60, height: 24, rx: 6, style: 'fill: var(--home)' }));
    svg.appendChild(svgEl('rect', { x: 104, y: 33, width: 42, height: 24, rx: 6, style: 'fill: var(--away)' }));
    svg.appendChild(svgEl('rect', { x: 77, y: 33, width: 24, height: 24, rx: 6, style: 'fill: var(--draw); opacity: 0.28' }));
    svg.appendChild(svgEl('rect', { x: 72, y: 26, width: 30, height: 38, rx: 8, style: 'fill: var(--draw); stroke: var(--panel); stroke-width: 2.5' }));
    svg.appendChild(svgEl('line', { x1: 83, x2: 83, y1: 38, y2: 52, style: 'stroke: var(--panel); stroke-width: 2.4; stroke-linecap: round' }));
    svg.appendChild(svgEl('line', { x1: 91, x2: 91, y1: 38, y2: 52, style: 'stroke: var(--panel); stroke-width: 2.4; stroke-linecap: round' }));
    svg.appendChild(svgEl('path', {
      d: 'M95 56 V76 L100 71 L104 80 L108.5 78 L104.5 69 H111 Z',
      style: 'fill: var(--ink); stroke: var(--panel); stroke-width: 1.8; stroke-linejoin: round',
    }));
  } else if (id === 'whatif') {
    // The fork: the real score at the stem splits into the one you set (in the
    // accent) and the one that happened (dashed): one result, two histories.
    const pill = (x, y, label, on) => {
      svg.appendChild(svgEl('rect', {
        x, y, width: 42, height: 22, rx: 6,
        style: on ? 'fill: var(--accent)' : 'fill: var(--panel); stroke: var(--rule-strong); stroke-width: 1.4' + (on === false ? '; stroke-dasharray: 3 2.5' : ''),
      }));
      const text = svgEl('text', { x: x + 21, y: y + 15.5, 'text-anchor': 'middle', style: `font: 800 12px var(--display); fill: ${on ? 'var(--on-accent)' : on === false ? 'var(--ink-faint)' : 'var(--ink)'}` });
      text.textContent = label;
      svg.appendChild(text);
    };
    svg.appendChild(svgEl('path', { d: 'M56 45 C78 45 80 22 104 22', style: 'fill: none; stroke: var(--accent); stroke-width: 2.6; stroke-linecap: round' }));
    svg.appendChild(svgEl('path', { d: 'M56 45 C78 45 80 68 104 68', style: 'fill: none; stroke: var(--ink-faint); stroke-width: 2; stroke-dasharray: 3 3; stroke-linecap: round' }));
    pill(14, 34, '1–1', null);
    pill(104, 11, '2–1', true);
    pill(104, 57, '1–1', false);
  } else if (id === 'best') {
    // A ranked list: five rows, each a rank, a scoreline stub and its match
    // value pill, the values falling from the elite purple down the scale.
    [['--rating-elite', 92], ['--rating-elite', 84], ['--rating-great', 76], ['--rating-great', 70], ['--rating-good', 62]].forEach(([tone, width], row) => {
      const y = 12 + row * 14;
      svg.appendChild(svgEl('circle', { cx: 22, cy: y + 4.5, r: 3, style: 'fill: var(--ink-faint); opacity: 0.6' }));
      svg.appendChild(svgEl('rect', { x: 32, y: y + 2, width, height: 5, rx: 2.5, style: 'fill: var(--ink-muted); opacity: 0.35' }));
      svg.appendChild(svgEl('rect', { x: 128, y, width: 18, height: 9, rx: 3, style: `fill: var(${tone})` }));
    });
  } else if (id === 'luck') {
    // Two dice the same size, a six in the home blue and a one in the away red,
    // leaning towards each other as if just thrown --
    // luck both ways, the points a club got against what its chances earned.
    const die = (cx, cy, size, angle, fill, pips) => {
      const g = svgEl('g', { transform: `rotate(${angle} ${cx} ${cy})` });
      g.appendChild(svgEl('rect', {
        x: cx - size / 2, y: cy - size / 2, width: size, height: size, rx: size * 0.2,
        style: `fill: ${fill}; stroke: var(--panel); stroke-width: 2`,
      }));
      const d = size * 0.26;
      for (const [dx, dy] of pips) {
        g.appendChild(svgEl('circle', { cx: cx + dx * d, cy: cy + dy * d, r: size * 0.085, style: 'fill: #ffffff' }));
      }
      svg.appendChild(g);
    };
    die(58, 42, 38, 8, 'var(--home)', [[-1, -1], [-1, 0], [-1, 1], [1, -1], [1, 0], [1, 1]]);
    die(104, 49, 38, -8, 'var(--away)', [[0, 0]]);
  } else if (id === 'referees') {
    // The referee: a yellow and a red card fanned out on the left, a minimal
    // whistle on the right (mouthpiece into a round chamber, the slot on top).
    svg.appendChild(svgEl('rect', { x: 20, y: 16, width: 28, height: 42, rx: 4, transform: 'rotate(-14 34 37)', style: 'fill: #eab308; stroke: var(--panel); stroke-width: 2' }));
    svg.appendChild(svgEl('rect', { x: 40, y: 14, width: 28, height: 42, rx: 4, transform: 'rotate(8 54 35)', style: 'fill: #dc2626; stroke: var(--panel); stroke-width: 2' }));
    svg.appendChild(svgEl('path', { d: 'M88 46 H122 A16 16 0 1 1 108 66 H92 Q88 66 88 62 V50 Q88 46 92 46 Z', style: 'fill: var(--ink-muted); stroke: var(--panel); stroke-width: 2' }));
    svg.appendChild(svgEl('rect', { x: 110, y: 43, width: 8, height: 5, rx: 1.5, style: 'fill: var(--panel)' }));
  } else if (id === 'runin') {
    // Club row stubs on left + crisp 8x5 fixture-difficulty tile matrix.
    for (let r = 0; r < 5; r += 1) {
      svg.appendChild(svgEl('rect', { x: 14, y: 14 + r * 14.5, width: 14, height: 5, rx: 2, style: 'fill: var(--ink-muted); opacity: 0.45' }));
      for (let c = 0; c < 8; c += 1) {
        svg.appendChild(svgEl('rect', {
          x: 34 + c * 14, y: 10 + r * 14.5, width: 12, height: 12, rx: 2.5,
          style: `fill: ${seqColor(((r * 7 + c * 5) % 9) / 9 * 0.82 + 0.1)}`,
        }));
      }
    }
  } else if (id === 'playoff') {
    // 4-stage tournament bracket climbing to Eliteserien's 14th, who waits
    // in the top slot of the final; the qualifier comes up into the bottom one.
    const width = 28;
    const top = (i) => 58 - i * 13;
    for (let i = 0; i < 4; i += 1) {
      const x = 10 + i * 37;
      const slots = i === 0 ? ['--tier-2', '--tier-2'] : i === 3 ? ['--tier-1', null] : ['--tier-2', null];
      slots.forEach((fill, s) => {
        svg.appendChild(svgEl('rect', {
          x, y: top(i) + s * 10, width, height: 8, rx: 2,
          style: fill ? `fill: var(${fill})` : 'fill: none; stroke: var(--ink-faint); stroke-width: 1.4; stroke-dasharray: 3 2',
        }));
      });
      if (i === 3) {
        svg.appendChild(svgEl('rect', { x: x - 3, y: top(i) - 3, width: width + 6, height: 24, rx: 4, style: 'fill: color-mix(in srgb, var(--tier-1) 12%, transparent); stroke: var(--tier-1); stroke-width: 1.6' }));
      }
      if (i < 3) {
        const to = top(i + 1) + 14;
        const mid = x + width + 4.5;
        svg.appendChild(svgEl('path', {
          d: `M${x + width} ${top(i) + 9} H${mid} V${to} H${x + 37}`,
          style: 'fill: none; stroke: var(--ink-faint); stroke-width: 1.4',
        }));
      }
    }
  } else if (id === 'ladder') {
    // As the page draws it: one rating axis, Eliteserien's clubs on stems above
    // it and OBOS-ligaen's below, the two overlapping in the middle.
    svg.appendChild(svgEl('line', { x1: 12, x2: 148, y1: 46, y2: 46, style: 'stroke: var(--ink-faint); stroke-width: 1.5' }));
    for (let x = 20; x <= 140; x += 24) {
      svg.appendChild(svgEl('line', { x1: x, x2: x, y1: 43.5, y2: 48.5, style: 'stroke: var(--ink-faint); stroke-width: 1.2' }));
    }
    const club = (x, y, tier) => {
      svg.appendChild(svgEl('line', { x1: x, x2: x, y1: 46, y2: y, style: `stroke: var(--tier-${tier}); stroke-width: 1.5; opacity: 0.7` }));
      svg.appendChild(svgEl('circle', { cx: x, cy: y, r: 5.5, style: `fill: var(--tier-${tier}); stroke: var(--panel); stroke-width: 1.5` }));
    };
    [[80, 31], [92, 19], [100, 31], [108, 11], [117, 25], [130, 31], [141, 17]].forEach(([x, y]) => club(x, y, 1));
    [[20, 61], [31, 73], [42, 61], [53, 77], [63, 63], [74, 73], [86, 61]].forEach(([x, y]) => club(x, y, 2));
  } else {
    // Attack vs Defence: subtle quadrant tints + dashed average crosshairs + crisp scatter dots.
    svg.appendChild(svgEl('rect', { x: 82, y: 10, width: 62, height: 36, rx: 3, style: 'fill: var(--outcome-good); opacity: 0.08' }));
    svg.appendChild(svgEl('rect', { x: 16, y: 46, width: 66, height: 34, rx: 3, style: 'fill: var(--outcome-bad); opacity: 0.07' }));
    svg.appendChild(svgEl('line', { class: 'explore-thumb__avg', x1: 82, x2: 82, y1: 10, y2: 80 }));
    svg.appendChild(svgEl('line', { class: 'explore-thumb__avg', x1: 16, x2: 144, y1: 46, y2: 46 }));
    for (const [x, y] of [[128, 20], [112, 30], [98, 18], [90, 54], [72, 36], [62, 60], [54, 28], [40, 68], [118, 62], [34, 44], [76, 72], [104, 40]]) {
      svg.appendChild(svgEl('circle', { cx: x, cy: y, r: 5.5, style: `fill: ${seqColor((x - y + 40) / 140)}; stroke: var(--panel); stroke-width: 1.2` }));
    }
  }
  return svg;
}

/* Open a visualisation (or, with null, go back to the gallery). From the
   gallery the tool opens out of its card's thumbnail and Back closes it into
   that thumbnail again, as a match opens out of its card (runExploreWindow);
   from one tool to the next the page slides the way the switcher runs. */
const galleryThumb = (item) => shownCard(document.querySelector(`#content .explore-card[data-item="${item}"] .explore-card__thumb`));
/* The tool's draw: some load their script or data first, and a picture taken before they are done
   would open a half-drawn view whose rest pops in after the move. The transition waits for the draw
   (and a frame for the mountain's canvas), but no longer than EXPLORE_SETTLE_MS. */
const EXPLORE_SETTLE_MS = 800;
let exploreDrawn = Promise.resolve();
function exploreSettled() {
  const drawn = exploreDrawn.catch(() => {}).then(() => new Promise((done) => {
    requestAnimationFrame(() => done());
    setTimeout(done, 50);
  }));
  return Promise.race([drawn, new Promise((done) => setTimeout(done, EXPLORE_SETTLE_MS))]);
}
/* A tool opened from a card of its own elsewhere (a thumbnail on Overview, Matches, a club's or a
   match's page, or an Overview race card; openTool), or the Ladder from Overview's movers card (openCardView),
   grows out of it, and Back to that page closes it into the same one, found by its place among that
   page's cards for it (each carries data-tool). */
let toolOpenedFrom = null;
const toolThumbs = (item) => [...document.querySelectorAll(`#content [data-tool="${item}"]`)];
// The card a pressed link stands for: the link itself, the thumbnail in it, or the card it heads.
const toolCardOf = (origin) => (!origin?.matches ? null
  : origin.matches('[data-tool]') ? origin : origin.querySelector('[data-tool]') || origin.closest('[data-tool]'));
function toolThumbOnPage(item) {
  const from = toolOpenedFrom;
  if (!from || from.id !== item || from.view !== state.activeView) return null;
  return shownCard(toolThumbs(item)[from.index]);
}
function runExploreWindow(item, opening, update, origin = null) {
  const drawn = () => {
    update();
    return opening ? exploreSettled() : undefined;
  };
  runWindowTransition(opening, drawn, {
    from: opening ? (shownCard(origin) || galleryThumb(item)) : viewSection('explore'),
    find: () => (opening ? viewSection('explore') : (galleryThumb(item) || toolThumbOnPage(item))),
    fallback: 'explore',
  });
}
function openExplore(id, origin = null) {
  const from = state.exploreItem;
  const update = () => {
    state.exploreItem = id;
    if (id === 'whatif') { state.whatIfWeek = null; state.whatIfView = 'week'; }
    render();
    window.scrollTo({ top: 0, behavior: 'instant' });
  };
  if (from && id && from !== id) {
    if (!document.startViewTransition || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      update();
      return;
    }
    const root = document.documentElement;
    const inlineSwap = from !== 'mountain' && id !== 'mountain';
    root.style.setProperty('--view-scroll', `${window.scrollY}px`);
    root.style.setProperty('--view-dir', String(EXPLORE_ITEMS.indexOf(id) > EXPLORE_ITEMS.indexOf(from) ? 1 : -1));
    if (inlineSwap) root.dataset.transition = 'explore-swap';
    const vt = document.startViewTransition(() => {
      update();
      return exploreSettled();
    });
    if (inlineSwap) vt.finished.finally(() => { if (root.dataset.transition === 'explore-swap') delete root.dataset.transition; });
    return;
  }
  if (!id && !from) {
    update();
    return;
  }
  runExploreWindow(id || from, Boolean(id), update, origin);
}

/* Best matches opened from elsewhere: a club's list (`club`) or one match to
   find and mark in it (`focus`). The tool's own script loads later, so the
   filter is set here. */
function openBest(origin = null, { club = null, view = 'neutral', focus = null } = {}) {
  state.best = {
    order: 'best', league: 'all', season: null, club: club != null ? String(club) : null, view: club != null ? view : 'neutral', flags: [],
    shown: window.matchMedia('(max-width: 760px)').matches ? 20 : 50,
    focus: focus != null ? String(focus) : null,
  };
  openTool('best', origin);
}

const EXPLORE_SCRIPTS = {
  mountain: ['/app/explore-mountain.js'],
  luck: ['/app/explore-luck.js'],
  referees: ['/app/explore-referees-data.js', '/app/explore-referees.js'],
  races: ['/app/explore-mountain.js', '/app/explore-races.js'],
  points: ['/app/explore-points.js'],
  runin: ['/app/explore-runin.js'],
  playoff: ['/app/explore-playoff.js'],
  best: ['/app/explore-best.js'],
  review: ['/app/review-data.js', '/app/review-canvas.js', '/app/review.js'],
};
let exploreLoadToken = 0;

function renderExplore(report) {
  const item = EXPLORE_ITEMS.includes(state.exploreItem) ? state.exploreItem : null;
  $('#explore-title').textContent = t(item ? `explore.${item}.title` : 'explore.title');
  $('#explore-desc').textContent = t(item ? `explore.${item}.desc` : 'explore.desc');
  const back = $('#explore-back');
  back.hidden = !item;
  back.onclick = () => goBackOr(() => openExplore(null));
  const body = $('#explore-body');
  exploreDrawn = Promise.resolve();
  if (item !== 'mountain' && typeof mountainStop === 'function') mountainStop();
  if (item !== 'review' && typeof reviewStop === 'function') reviewStop();
  if (item !== 'whatif') whatIfLeave();

  // Horizontal quick-switcher bar when an Explore tool is open (1-click hop between tools).
  if (item && (item !== 'mountain' || exploreUnplayed()) && typeof PHONE_SHEETS !== 'undefined' && PHONE_SHEETS.matches && typeof setMobileDrillBar === 'function') {
    setMobileDrillBar({
      back: () => goBackOr(() => openExplore(null)),
      mid: el('span', 'masthead__title', t(`explore.${item}.title`)),
      actions: [],
      keepPickers: item !== 'review',
    });
  }
  const panel = body.closest('.panel');
  let switcher = panel?.querySelector('.explore-switcher');
  if (item && panel) {
    if (!switcher) {
      switcher = el('nav', 'explore-switcher');
      switcher.setAttribute('aria-label', t('explore.title'));
      panel.prepend(switcher);
    }
    const existing = switcher.querySelectorAll('.explore-switcher__btn');
    if (existing.length !== EXPLORE_ITEMS.length) {
      switcher.replaceChildren();
      for (const id of EXPLORE_ITEMS) {
        const btn = el('button', 'explore-switcher__btn', t(`explore.${id}.title`));
        btn.type = 'button';
        btn.dataset.toolId = id;
        btn.setAttribute('aria-pressed', String(id === item));
        btn.addEventListener('click', () => { if (id !== state.exploreItem) openExplore(id); });
        switcher.appendChild(btn);
      }
    } else {
      for (const btn of existing) {
        const id = btn.dataset.toolId;
        btn.textContent = t(`explore.${id}.title`);
        btn.setAttribute('aria-pressed', String(id === item));
      }
    }
    const activeBtn = switcher.querySelector('[aria-pressed="true"]');
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    // Only when the tool changes: a redraw of the same one (a step in time, another season) leaves the row alone.
    const moved = switcher.dataset.at !== item;
    switcher.dataset.at = item;
    if (activeBtn && moved) requestAnimationFrame(() => activeBtn.scrollIntoView({ inline: 'center', block: 'nearest', behavior: reduceMotion ? 'instant' : 'smooth' }));
  } else if (switcher) {
    switcher.remove();
  }

  if (exploreUnplayed()) {
    exploreLoadToken += 1; // a tool still loading must not draw over this
    if (typeof mountainStop === 'function') mountainStop();
    body.replaceChildren(unplayedSeason(report));
    return;
  }

  const drawItem = (which) => {
    if (which === 'mountain') return renderMountain(report, body);
    if (which === 'luck') return renderLuck(report, body);
    if (which === 'referees') return renderReferees(report, body);
    if (which === 'races') return renderTimeAxis(which, report, body, renderRaces, false);
    if (which === 'points') return renderPoints(report, body);
    if (which === 'runin') return renderTimeAxis(which, report, body, renderRunIn, true);
    if (which === 'playoff') return renderPlayoff(report, body);
    if (which === 'best') return renderBest(report, body);
    if (which === 'review') return renderReview(report, body);
  };
  const ready = {
    mountain: () => typeof renderMountain === 'function',
    luck: () => typeof renderLuck === 'function',
    referees: () => typeof renderReferees === 'function',
    races: () => typeof renderRaces === 'function',
    points: () => typeof renderPoints === 'function',
    runin: () => typeof renderRunIn === 'function',
    playoff: () => typeof renderPlayoff === 'function',
    best: () => typeof renderBest === 'function',
    review: () => typeof renderReview === 'function',
  };

  if (item === 'attack') return renderAttackMap(report, body);
  if (item === 'whatif') return renderWhatIf(report, body);
  if (item && EXPLORE_SCRIPTS[item]) {
    if (ready[item]()) return (exploreDrawn = Promise.resolve(drawItem(item)));
    const token = ++exploreLoadToken;
    body.replaceChildren(el('p', 'explore-empty', t('status.loading')));
    exploreDrawn = loadScriptsInOrder(EXPLORE_SCRIPTS[item]).then(() => {
      if (token === exploreLoadToken && state.activeView === 'explore' && state.exploreItem === item) return drawItem(item);
    }).catch((error) => {
      if (token !== exploreLoadToken) return;
      console.warn(`[Explore] ${item} could not load`, error);
      track('load_error', { file: `explore-${item}`, message: error.message });
      const retry = el('button', 'pbtn', t('status.retry'));
      retry.type = 'button';
      retry.addEventListener('click', () => renderExplore(report));
      body.replaceChildren(el('p', 'explore-empty', t('status.couldNotLoadSeason')), retry);
    });
    return;
  }
  const gallery = el('div', 'explore-gallery');
  const interactive = new Set(['review', 'whatif', 'mountain']);
  for (const id of EXPLORE_ITEMS) {
    const card = el('button', 'explore-card');
    card.type = 'button';
    card.dataset.item = id;
    card.appendChild(exploreThumb(id));
    const titleRow = el('span', 'explore-card__title-row');
    titleRow.appendChild(el('span', 'explore-card__title', t(`explore.${id}.title`)));
    if (interactive.has(id)) titleRow.appendChild(el('span', 'explore-card__badge', t('explore.badge.interactive')));
    card.appendChild(titleRow);
    card.appendChild(el('span', 'explore-card__desc', t(`explore.${id}.desc`)));
    card.addEventListener('click', () => { toolOpenedFrom = null; openExplore(id); });
    gallery.appendChild(card);
  }
  body.replaceChildren(gallery);
}

/* Whether the open tool has nothing to stack, race or play off yet (a rewind
   to before the season keeps the tool's own views). */
function exploreUnplayed() {
  const report = state.reports?.[state.league];
  return ['mountain', 'races', 'playoff'].includes(state.exploreItem) && !state.asof && isPreseason(report)
    && !(state.exploreItem === 'playoff' && report.relegation_playoff);
}

/* What a tool or tab built on played matches shows before the season's first
   one: that it has not started, and the way to the last season that was played. */
function unplayedSeason(report) {
  const season = Number(report.league.season);
  const box = el('div', 'season-empty');
  box.append(el('p', 'season-empty__title', t('season.unplayed.title', { season })), el('p', 'season-empty__text', t('season.unplayed.text')));
  const last = Math.max(...(report.league.seasons || []).map(Number).filter((other) => other < season));
  if (Number.isFinite(last)) {
    const go = setArrowLabel(el('button', 'season-empty__cta'), t('season.unplayed.cta', { season: last }), 14);
    go.type = 'button';
    go.addEventListener('click', () => loadSeason(last));
    box.appendChild(go);
  }
  return box;
}

/* Key figures under a visualisation: each a number, what it is, and one
   sentence on how to read it. */
function exploreFacts(facts) {
  const box = el('div', 'explore-facts');
  box.appendChild(el('h3', 'explore-facts__title', t('explore.facts')));
  const grid = el('div', 'explore-facts__grid');
  grid.dataset.count = String(facts.length);
  for (const { value, label, text } of facts) {
    const fact = el('div', 'explore-fact');
    fact.appendChild(el('b', 'explore-fact__value', value));
    fact.appendChild(el('span', 'explore-fact__label', label));
    fact.appendChild(el('p', 'explore-fact__text', text));
    grid.appendChild(fact);
  }
  box.appendChild(grid);
  return box;
}

/* Each club where its expected goals put it: chances made across, chances
   given up down with the fewest at the top, crossed at the division average. */
function renderAttackMap(report, body) {
  const rows = report.table.filter((row) => row.attack != null && row.defence != null);
  if (!rows.length) {
    body.replaceChildren(el('p', 'explore-empty', t('attack.empty')));
    return;
  }
  const wrap = el('div', 'attack-map');
  const svg = svgEl('svg', { class: 'chart', role: 'group', 'aria-label': t('attack.aria') });
  wrap.appendChild(svg);
  body.replaceChildren(wrap);

  const box = wrap.getBoundingClientRect().width || 940;
  const narrow = box < SHAPE_NARROW;
  const width = narrow ? Math.round(box) : 940;
  const height = narrow ? width : 540;
  const pad = narrow ? { top: 30, right: 14, bottom: 34, left: 38 } : { top: 34, right: 24, bottom: 40, left: 48 };
  const crest = narrow ? 24 : 32;
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);

  const step = narrow ? 0.5 : 0.25;
  const domain = (values) => [
    Math.floor((Math.min(...values) - 0.1) / step) * step,
    Math.ceil((Math.max(...values) + 0.1) / step) * step,
  ];
  const [a0, a1] = domain(rows.map((row) => row.attack));
  const [d0, d1] = domain(rows.map((row) => row.defence));
  const right = width - pad.right;
  const bottom = height - pad.bottom;
  const x = (value) => pad.left + ((value - a0) / (a1 - a0)) * (right - pad.left);
  const y = (value) => pad.top + ((value - d0) / (d1 - d0)) * (bottom - pad.top);
  const text = (className, content, attrs) => {
    const node = svgEl('text', { class: className, ...attrs });
    node.textContent = content;
    svg.appendChild(node);
  };

  for (let i = 0; a0 + i * step <= a1 + 1e-9; i += 1) {
    const value = a0 + i * step;
    svg.appendChild(svgEl('line', { class: 'grid-line', x1: x(value), x2: x(value), y1: pad.top, y2: bottom }));
    text('tick', num(value, 2), { x: x(value), y: bottom + 14, 'text-anchor': 'middle' });
  }
  for (let i = 0; d0 + i * step <= d1 + 1e-9; i += 1) {
    const value = d0 + i * step;
    svg.appendChild(svgEl('line', { class: 'grid-line', x1: pad.left, x2: right, y1: y(value), y2: y(value) }));
    text('tick', num(value, 2), { x: pad.left - 6, y: y(value) + 3.5, 'text-anchor': 'end' });
  }

  const mean = (key) => rows.reduce((sum, row) => sum + row[key], 0) / rows.length;
  // The division's trend, by orthogonal regression since neither axis is the
  // outcome of the other. Along it, how good a club is overall; above it, a
  // club defends better than its attack would suggest, below it, the other way
  // round. Sixteen clubs leave one season's slope to chance, so these clubs
  // are pooled with the division's earlier seasons (`attack_trend`, each
  // season centred on its own mean); the line runs through this season's
  // average club.
  const [ma, md] = [mean('attack'), mean('defence')];
  let [sxx, syy, sxy] = [0, 0, 0];
  for (const row of rows) {
    const [da, dd] = [row.attack - ma, row.defence - md];
    sxx += da * da;
    syy += dd * dd;
    sxy += da * dd;
  }
  const pooled = report.attack_trend;
  const [pxx, pyy, pxy] = pooled ? [sxx + pooled.sxx, syy + pooled.syy, sxy + pooled.sxy] : [sxx, syy, sxy];
  const fit = pxy ? (pyy - pxx + Math.hypot(pyy - pxx, 2 * pxy)) / (2 * pxy) : 0;

  // Reference lines, defence = slope * attack + offset. Each label runs along
  // its line, at the stretch furthest from the crests and the corner labels.
  const diagonals = fit ? [[fit, md - fit * ma, 'attack-map__even', t('attack.trend')]] : [];
  const obstacles = rows.map((row) => [x(row.attack), y(row.defence)]);
  for (const [cx, cy, dir] of [[pad.left, pad.top + 10, 1], [right, bottom - 12, -1]]) {
    for (let s = 0; s <= 240; s += 30) obstacles.push([cx + dir * s, cy]);
  }
  for (const [slope, offset, className, content] of diagonals) {
    const defenceAt = (attack) => slope * attack + offset;
    const [e0, e1] = [(d0 - offset) / slope, (d1 - offset) / slope]; // where it leaves the defence range
    const lo = Math.max(a0, Math.min(e0, e1));
    const hi = Math.min(a1, Math.max(e0, e1));
    if (lo >= hi) continue;
    const [x1, y1, x2, y2] = [x(lo), y(defenceAt(lo)), x(hi), y(defenceAt(hi))];
    svg.appendChild(svgEl('line', { class: className, x1, y1, x2, y2 }));
    const label = svgEl('text', { class: 'attack-map__diag' });
    label.textContent = content;
    svg.appendChild(label);
    const length = label.getComputedTextLength();
    const span = Math.hypot(x2 - x1, y2 - y1);
    const [ux, uy] = [(x2 - x1) / span, (y2 - y1) / span];
    let best = null;
    for (let f = 0.03; f * span + length <= 0.97 * span; f += 0.02) {
      const [sx, sy] = [x1 + ux * f * span, y1 + uy * f * span];
      let clearance = Infinity;
      for (let s = 0; s <= length; s += length / 4 || 1) {
        for (const [ox, oy] of obstacles) clearance = Math.min(clearance, Math.hypot(sx + ux * s - ox, sy + uy * s - oy));
      }
      if (!best || clearance > best.clearance) best = { clearance, sx, sy };
    }
    if (!best) { label.remove(); continue; }
    const angle = (Math.atan2(uy, ux) * 180) / Math.PI;
    label.setAttribute('x', best.sx);
    label.setAttribute('y', best.sy - 5);
    label.setAttribute('transform', `rotate(${angle.toFixed(2)} ${best.sx} ${best.sy})`);
  }
  // The two sides of the trend, in the corners each one points to.
  text('attack-map__quad', t('attack.side.defence'), { x: pad.left + 6, y: pad.top + 14 });
  text('attack-map__quad', t('attack.side.attack'), { x: right - 6, y: bottom - 8, 'text-anchor': 'end' });
  // Which way is better, next to what each axis measures.
  const guide = (attrs, parts) => {
    const node = svgEl('text', attrs);
    parts.forEach(([className, content], i) => {
      const span = svgEl('tspan', { class: className, dx: i ? 8 : 0 });
      span.textContent = content;
      node.appendChild(span);
    });
    svg.appendChild(node);
  };
  guide({ x: right, y: height - 6, 'text-anchor': 'end' }, [['axis-title', t('attack.x')], ['attack-map__guide', t('attack.betterAttack')]]);
  guide({ x: pad.left, y: pad.top - 12 }, [['attack-map__guide', t('attack.betterDefence')], ['axis-title', t('attack.y')]]);

  // Which side of the trend a club is on, read along the axis that side is
  // better on: above it, how much less it concedes than the trend gives its
  // attack; below it, how much more it creates than the trend gives its
  // defence. `distance`, square to the line, ranks both sides alike.
  const balanceOf = (row) => {
    const conceded = md + fit * (row.attack - ma) - row.defence;
    const distance = conceded / Math.hypot(1, fit);
    return conceded > 0
      ? { side: 'defence', distance, v: conceded }
      : { side: 'attack', distance, v: row.attack - ma - (row.defence - md) / fit };
  };
  const balanceText = (b) => t(b.side === 'defence' ? 'attack.balanceDefence' : 'attack.balanceAttack', { v: num(b.v, 2) });

  for (const row of rows) {
    const cx = x(row.attack);
    const cy = y(row.defence);
    const tip = t('attack.tip', { for: num(row.attack, 2), against: num(row.defence, 2) });
    let balance = '';
    if (fit) {
      const b = balanceOf(row);
      balance = Math.abs(b.distance) < 0.05 ? t('attack.balanced') : balanceText(b);
    }
    const lines = [tip, balance].filter(Boolean);
    const club = svgEl('g', { class: 'attack-map__club', tabindex: 0, role: 'button', 'aria-label': `${row.team}: ${lines.join('. ')}` });
    club.appendChild(svgEl('circle', { cx, cy, r: crest / 2 + 2 }));
    club.appendChild(svgEl('image', { href: `/logos/${row.team_id}.webp`, x: cx - crest / 2, y: cy - crest / 2, width: crest, height: crest }));
    attachTip(club, `<b>${esc(row.team)}</b><br>${lines.join('<br>')}`);
    club.addEventListener('click', () => openTeamView(row.team_id, row.team));
    club.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      event.preventDefault();
      openTeamView(row.team_id, row.team);
    });
    svg.appendChild(club);
  }

  if (!fit) return;
  const ranked = [...rows].sort((a, b) => balanceOf(b).distance - balanceOf(a).distance);
  const [defenceLed, attackLed] = [ranked[0], ranked[ranked.length - 1]];
  wrap.appendChild(exploreFacts([
    { value: num(Math.abs(fit), 2), label: t('attack.fact.slope'), text: pooled
      ? t('attack.fact.slopePooledText', { v: num(Math.abs(fit), 2), from: pooled.first, to: report.league.season })
      : t('attack.fact.slopeText', { v: num(Math.abs(fit), 2) }) },
    { value: num(sxy / Math.sqrt(sxx * syy), 2), label: t('attack.fact.r'), text: t('attack.fact.rText') },
    { value: attackLed.team, label: t('attack.fact.attack'), text: `${balanceText(balanceOf(attackLed))}.` },
    { value: defenceLed.team, label: t('attack.fact.defence'), text: `${balanceText(balanceOf(defenceLed))}.` },
  ]));
}

/* ---------- explore: shared by the further views ---------------------- */

/* One fetch per report file, the last REPORTS_KEPT of them kept: the season
   mountain's layers, the scorecard's seasons, the time-axis views' other days
   and the club page's season picker. A phone scrubbing through seasons would
   otherwise keep every parsed report. */
const REPORTS_KEPT = 30;
const mountainReports = new Map();
const fetchedReport = (url) => {
  if (!mountainReports.has(url)) {
    cacheSet(mountainReports, url, fetch(url)
      .then((res) => { if (!res.ok) throw new Error(`HTTP ${res.status}`); return res.json(); })
      .catch((error) => { mountainReports.delete(url); throw error; }), REPORTS_KEPT);
  }
  return mountainReports.get(url);
};

/* The views with a time axis of their own carry time across the chart, so
   they take no rewind: they read the season's latest report, not a rewound
   one. A finished season has nothing left to run in, so the ones that look
   ahead (`runIn`) stand where its last RUN_IN_ROUNDS rounds began, the point
   from which pipeline.py marks the decisive matches. */
const RUN_IN_ROUNDS = 10;
let timeAxisToken = 0;

/* The first matchday with at most RUN_IN_ROUNDS rounds' worth of matches
   left, or null. */
function runInStart(report) {
  const total = report.model.matches_played + report.model.matches_remaining;
  const left = RUN_IN_ROUNDS * Math.floor(report.table.length / 2);
  const day = (report.league.matchdays || []).find((d) => !d.preseason && total - d.matches_played <= left);
  return day ? day.date : null;
}

async function renderTimeAxis(item, report, body, draw, runIn) {
  const token = ++timeAxisToken;
  const { season, slug } = report.league;
  let shown = report;
  let from = null;
  try {
    if (state.asof) shown = applyShortNames(await fetchedReport(reportUrl(season)))[slug];
    from = runIn && !shown.model.matches_remaining ? runInStart(shown) : null;
    if (from) shown = applyShortNames(await fetchedReport(reportUrl(season, from)))[slug];
  } catch (error) {
    if (token === timeAxisToken) body.replaceChildren(el('p', 'explore-empty', t('status.couldNotLoad', { season, error: error.message })));
    return;
  }
  if (token !== timeAxisToken || state.activeView !== 'explore' || state.exploreItem !== item) return;
  draw(shown, body);
  if (from && !body.firstChild.matches('.explore-empty')) {
    body.firstChild.prepend(el('p', 'explore-note explore-note--lead', t('explore.runInFrom', { date: whenDate(from) })));
  }
}

if (typeof module !== 'undefined') {
  module.exports = { RUN_IN_ROUNDS, runInStart };
}
