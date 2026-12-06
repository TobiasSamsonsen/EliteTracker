/* A match date in a list across seasons: day, month and year, no weekday
   ("29. mai 2025"), short enough for a phone's row. */
function refDate(iso) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString(localeDate(), { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
}

/* ---------- explore: referees (viz=referees) -------------------------- */

let refereesPromise = null;
function fetchReferees() {
  if (state.referees) return Promise.resolve(state.referees);
  if (!refereesPromise) {
    refereesPromise = fetch('/data/referees.json')
      .then((response) => {
        if (!response.ok) throw new Error(`/data/referees.json ${response.status}`);
        return response.json();
      })
      .then((data) => {
        state.referees = { ...data, rows: expandReferees(data) };
        return state.referees;
      })
      .catch((error) => {
        console.warn('[Referees] referees.json unavailable', error);
        return { leagues: ['eliteserien', 'obosligaen'], referees: [], teams: {}, seasons: [], rows: [] };
      });
  }
  return refereesPromise;
}

/* Performance is in rating points: about ±10 a match, a few points a match
   on average over a pairing, tens in total. */
const refPerfDigits = (metric) => (metric === 'perMatch' ? 1 : 0);

/* Expected (hollow) to actual (filled) rating change on a shared ±scale: one
   match at a glance. The bar between them is the performance. */
function refPerfDumbbell(expected, actual, scale, width = 92) {
  const height = 14;
  const svg = svgEl('svg', { class: 'ref-dumbbell', width, height, viewBox: `0 0 ${width} ${height}`, 'aria-hidden': 'true' });
  const x = (v) => 5 + ((Math.max(-scale, Math.min(scale, v)) + scale) / (2 * scale)) * (width - 10);
  const up = actual >= expected;
  svg.appendChild(svgEl('line', { class: 'ref-dumbbell__axis', x1: x(0), x2: x(0), y1: 1, y2: height - 1 }));
  svg.appendChild(svgEl('line', {
    class: `ref-dumbbell__bar ${up ? 'ref-dumbbell__bar--up' : 'ref-dumbbell__bar--down'}`,
    x1: x(expected), x2: x(actual), y1: height / 2, y2: height / 2,
  }));
  svg.appendChild(svgEl('circle', { class: 'ref-dumbbell__exp', cx: x(expected), cy: height / 2, r: 3.6 }));
  svg.appendChild(svgEl('circle', { class: `ref-dumbbell__act ${up ? 'ref-dumbbell__act--up' : 'ref-dumbbell__act--down'}`, cx: x(actual), cy: height / 2, r: 3.6 }));
  return svg;
}

/* The measure, explained by two real matches from the selection: a win that
   still scored below zero and a loss that scored above it. */
function refPerfExplainer(rows, teamId = null) {
  const sides = [];
  for (const r of rows || []) {
    for (const home of [true, false]) {
      const id = home ? r.home_id : r.away_id;
      if (teamId != null && String(id) !== String(teamId)) continue;
      const sign = home ? 1 : -1;
      const [gf, ga] = home ? [r.home_goals, r.away_goals] : [r.away_goals, r.home_goals];
      sides.push({
        r, gf, ga, team_id: id,
        change: sign * r.home_change, expected: sign * r.home_expected, perf: home ? r.home_perf : r.away_perf,
        xgf: home ? r.home_xg : r.away_xg, xga: home ? r.away_xg : r.home_xg,
      });
    }
  }
  // Only matches that make the point: a win below zero, a loss above it.
  const lowWin = sides.filter((x) => x.gf > x.ga && x.perf < 0).sort((a, b) => a.perf - b.perf)[0];
  const highLoss = sides.filter((x) => x.gf < x.ga && x.perf > 0 && x.r !== lowWin?.r).sort((a, b) => b.perf - a.perf)[0];

  const box = el('details', 'ref-explain');
  box.open = state.refereeExplainOpen;
  box.addEventListener('toggle', () => { state.refereeExplainOpen = box.open; });
  box.appendChild(el('summary', 'ref-explain__title', t('referees.explain.title')));
  const eq = el('div', 'ref-explain__eq');
  const chip = (cls, label) => {
    const c = el('span', `ref-explain__chip ${cls}`);
    c.append(el('i', 'ref-explain__dot'), label);
    return c;
  };
  eq.append(
    chip('ref-explain__chip--act', t('referees.explain.actual')),
    el('span', 'ref-explain__op', '−'),
    chip('ref-explain__chip--exp', t('referees.explain.expected')),
    el('span', 'ref-explain__op', '='),
    chip('ref-explain__chip--perf', t('referees.explain.perf')),
  );
  box.appendChild(eq);
  box.appendChild(el('p', 'ref-explain__line', t('referees.explain.line')));
  const examples = [[lowWin, 'referees.explain.win'], [highLoss, 'referees.explain.loss']].filter(([x]) => x);
  if (examples.length) {
    const scale = Math.max(5, ...examples.flatMap(([x]) => [Math.abs(x.change), Math.abs(x.expected)]));
    const list = el('div', 'ref-explain__examples');
    for (const [x, key] of examples) {
      const row = el('div', 'ref-explain__example');
      const logo = el('img', 'ref-explain__logo', '');
      logo.src = `/logos/${x.team_id}.webp`;
      logo.alt = '';
      logo.width = 20;
      logo.height = 20;
      const text = el('span', 'ref-explain__text');
      const r = x.r;
      text.append(
        el('strong', '', `${r.home} ${r.home_goals}–${r.away_goals} ${r.away}`),
        el('small', '', [t(key), x.xgf != null ? `xG ${num(x.xgf, 1)}–${num(x.xga, 1)}` : '', r.referee].filter(Boolean).join(' · ')),
      );
      const value = el('span', `ref-explain__value ${x.perf >= 0 ? 'ref-pos' : 'ref-neg'}`, signed(x.perf, 1));
      row.append(logo, text, refPerfDumbbell(x.expected, x.change, scale, 120), value);
      row.title = t('referees.explain.example', { actual: signed(x.change, 1), expected: signed(x.expected, 1) });
      list.appendChild(row);
    }
    box.appendChild(list);
  }
  return box;
}

function drawRefBarChart(wrap, rows, opts) {
  const {
    metric = 'total', kind = 'club', ariaLabel = '', onClickRow, emptyText = '',
    activeKey = null, onRelaxMin = null, chanceSd = 0, baseline = null,
  } = opts;
  if (!rows.length) {
    wrap.appendChild(refereeEmptyWithRelax(emptyText, onRelaxMin));
    return;
  }
  const centreOf = (row) => (baseline == null ? 0 : (metric === 'perMatch' ? baseline : baseline * row.matches));
  const valueOf = (row) => (metric === 'perMatch' ? row.perMatch : row.diff);
  const digits = refPerfDigits(metric);
  const sorted = [...rows].sort((a, b) => valueOf(b) - valueOf(a)
    || (kind === 'club' ? a.team.localeCompare(b.team) : a.referee.localeCompare(b.referee)));

  const svg = svgEl('svg', { class: 'chart', role: 'group', 'aria-label': ariaLabel });
  wrap.appendChild(svg);
  const box = wrap.getBoundingClientRect().width || 940;
  const narrow = box < SHAPE_NARROW;
  const width = narrow ? Math.round(box) : 940;
  const rowHeight = 26;
  const pad = { top: 26, bottom: 36, left: narrow ? 142 : 210, right: 48 };
  const height = pad.top + sorted.length * rowHeight + pad.bottom;
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);

  const maxAbs = Math.max(...sorted.map((r) => Math.abs(valueOf(r))), baseline == null ? 0 : Math.abs(baseline), 1);
  const baseStep = refNiceStep(maxAbs / 2);
  const reach = Math.ceil(maxAbs / baseStep) * baseStep;
  const x = (value) => pad.left + ((value + reach) / (2 * reach)) * (width - pad.left - pad.right);
  const text = (className, content, attrs) => {
    const node = svgEl('text', { class: className, ...attrs });
    node.textContent = content;
    svg.appendChild(node);
    return node;
  };
  const step = narrow ? reach : baseStep;
  const tickDigits = step % 1 !== 0 ? 1 : 0;
  for (let v = -reach; v <= reach + 1e-9; v += step) {
    const rounded = Math.abs(v) < 1e-9 ? 0 : v;
    svg.appendChild(svgEl('line', { class: rounded ? 'grid-line' : 'axis-line', x1: x(rounded), x2: x(rounded), y1: pad.top - 6, y2: height - pad.bottom }));
    text('tick', rounded === 0 ? '0' : signed(rounded, tickDigits), { x: x(rounded), y: height - pad.bottom + 14, 'text-anchor': 'middle' });
  }
  text('axis-title', t(metric === 'perMatch' ? 'referees.xPerMatch' : (narrow ? 'referees.xShort' : 'referees.x')), { x: width - pad.right, y: height - 3, 'text-anchor': 'end' });
  text('luck__side', t(narrow ? 'referees.drawbackShort' : 'referees.drawback'), { x: x(-reach), y: pad.top - 10 });
  text('luck__side', t(narrow ? 'referees.benefitShort' : 'referees.benefit'), { x: x(reach), y: pad.top - 10, 'text-anchor': 'end' });
  text('luck__side', t('referees.col.matches'), { x: 18, y: pad.top - 10, 'text-anchor': 'end' });
  if (baseline != null && metric === 'perMatch') {
    const bx = x(Math.max(-reach, Math.min(reach, baseline)));
    svg.appendChild(svgEl('line', { class: 'attack-map__band', x1: bx, x2: bx, y1: pad.top - 4, y2: height - pad.bottom }));
    if (!narrow) {
      const lblX = Math.max(x(-reach) + 95, Math.min(x(reach) - 95, bx));
      text('ref-baseline-label', t('referees.baselineLabel', { v: signed(baseline, 1) }), { x: lblX, y: pad.top - 10, 'text-anchor': 'middle' });
    }
  }
  const clampX = (v) => x(Math.max(-reach, Math.min(reach, v)));

  sorted.forEach((row, i) => {
    const val = valueOf(row);
    const top = pad.top + i * rowHeight;
    const rowKey = kind === 'club' ? String(row.team_id) : row.referee;
    const isActive = activeKey != null && String(activeKey) === rowKey;
    const g = svgEl('g', { class: `luck__row${isActive ? ' ref-bar--active' : ''}`, tabindex: 0, role: 'button' });
    const [a, b] = [x(0), x(val)];
    const centre = centreOf(row);
    const band = refereeChanceBand(chanceSd, row.matches, metric);
    const withinChance = band > 0 && Math.abs(val - centre) <= band;
    g.appendChild(svgEl('rect', {
      class: isActive ? 'ref-bar__highlight' : 'ref-bar__hit',
      x: 0, y: top + 1, width: width - 2, height: rowHeight - 2, rx: 4,
    }));
    if (band > 0) {
      const [lo, hi] = [clampX(centre - band), clampX(centre + band)];
      g.appendChild(svgEl('rect', { class: 'ref-chance', x: lo, y: top + 3, width: Math.max(1, hi - lo), height: rowHeight - 6, rx: 3 }));
    }
    g.appendChild(svgEl('rect', {
      class: `luck__bar ${val >= 0 ? 'luck__bar--up' : 'luck__bar--down'}${withinChance ? ' ref-bar--chance' : ''}`,
      x: Math.min(a, b), y: top + 5, width: Math.max(1, Math.abs(b - a)), height: rowHeight - 10, rx: 3,
    }));
    const countNode = svgEl('text', { class: 'luck__place', x: 18, y: top + 17, 'text-anchor': 'end' });
    countNode.textContent = String(row.matches);
    g.appendChild(countNode);
    const label = kind === 'club' ? row.team : row.referee;
    const displayLabel = narrow && label.length > 13 ? `${label.slice(0, 12)}…` : label;
    if (kind === 'club') {
      g.appendChild(svgEl('image', { href: `/logos/${row.team_id}.webp`, x: 24, y: top + 3, width: 20, height: 20 }));
    }
    const name = svgEl('text', { class: 'luck__name', x: kind === 'club' ? 50 : 26, y: top + 17 });
    name.textContent = displayLabel;
    g.appendChild(name);
    const valueNode = svgEl('text', {
      class: 'luck__value', y: top + 17,
      x: val >= 0 ? b + 5 : b - 5, 'text-anchor': val >= 0 ? 'start' : 'end',
    });
    valueNode.textContent = signed(val, digits);
    g.appendChild(valueNode);

    const cardLine = t('referees.tipCards', {
      yf: row.yellowsFor, rf: row.redsFor, ya: row.yellowsAgainst, ra: row.redsAgainst,
    });
    const foulLine = row.foulsMatches
      ? `<br><span class="tooltip__muted">${t('referees.tipFouls', {
        ff: num(row.foulsFor / row.foulsMatches, 1), fa: num(row.foulsAgainst / row.foulsMatches, 1),
      })}</span>`
      : '';
    const mainLine = t('referees.tip', {
      diff: signed(row.diff, 0), per: signed(row.perMatch, 1), n: row.matches, w: row.wins, d: row.draws, l: row.losses,
    });
    const chanceLine = band > 0
      ? t(withinChance ? 'referees.tipInside' : 'referees.tipOutside', {
        n: row.matches, lo: signed(centre - band, digits), hi: signed(centre + band, digits),
      })
      : '';
    g.setAttribute('aria-label', `${label}: ${mainLine}${chanceLine ? `. ${chanceLine}` : ''}`);
    attachTip(g, `<b>${esc(label)}</b><br>${mainLine}${chanceLine ? `<br>${chanceLine}` : ''}<br><span class="tooltip__muted">${cardLine}</span>${foulLine}`);
    if (onClickRow) {
      g.addEventListener('click', () => { hideTooltip(); onClickRow(row); });
      g.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        hideTooltip();
        onClickRow(row);
      });
    }
    svg.appendChild(g);
  });
  return sorted;
}

function refereeEmptyWithRelax(message, onRelaxMin) {
  const box = el('div', 'ref-empty-wrap');
  box.appendChild(el('p', 'explore-empty', message));
  if (onRelaxMin) {
    const btn = el('button', 'ref-inline-btn', t('referees.showAllBtn'));
    btn.type = 'button';
    btn.addEventListener('click', onRelaxMin);
    box.appendChild(btn);
  }
  return box;
}

function refereeCardPills(yellows, reds) {
  const span = el('span', 'ref-card-pills');
  if (yellows > 0) {
    const y = el('span', 'ref-card-pill ref-card-pill--y', `${yellows}`);
    y.title = t('referees.drawer.yellows');
    span.appendChild(y);
  }
  if (reds > 0) {
    const r = el('span', 'ref-card-pill ref-card-pill--r', `${reds}`);
    r.title = t('referees.drawer.reds');
    span.appendChild(r);
  }
  if (yellows === 0 && reds === 0) span.appendChild(el('span', 'ref-card-pill--none', '0'));
  return span;
}

function renderPairingDrawer(rows, referee, teamId, opts) {
  const { context = 'explore', onClose, onNavigate } = opts;
  const matches = refereePairingMatches(rows, referee, teamId);
  if (!matches.length) return null;

  const teamName = matches[0].team;
  let w = 0, d = 0, l = 0, perf = 0, yf = 0, rf = 0, ya = 0, ra = 0;
  for (const m of matches) {
    if (m.gf > m.ga) w += 1;
    else if (m.gf === m.ga) d += 1;
    else l += 1;
    perf += m.diff;
    yf += m.yf; rf += m.rf; ya += m.ya; ra += m.ra;
  }
  const perM = perf / matches.length;
  const scale = Math.max(5, ...matches.flatMap((m) => [Math.abs(m.change), Math.abs(m.expected)]));

  const drawer = el('div', 'ref-drawer');
  const head = el('div', 'ref-drawer__head');
  const titleWrap = el('div', 'ref-drawer__title');
  const logo = el('img', 'ref-drawer__logo', '');
  logo.src = `/logos/${teamId}.webp`;
  logo.alt = '';
  logo.width = 22;
  logo.height = 22;
  titleWrap.append(logo, el('h4', '', `${teamName} + ${referee}`));
  head.appendChild(titleWrap);

  const actions = el('div', 'ref-drawer__actions');
  if (onNavigate) {
    const navBtn = setArrowLabel(el('button', 'ref-inline-btn'), t(context === 'team' ? 'referees.drawer.openRef' : 'referees.drawer.openClub'), 14);
    navBtn.type = 'button';
    navBtn.addEventListener('click', onNavigate);
    actions.appendChild(navBtn);
  }
  const closeBtn = el('button', 'ref-drawer__close', '×');
  closeBtn.type = 'button';
  closeBtn.setAttribute('aria-label', t('referees.drawer.close'));
  closeBtn.addEventListener('click', onClose);
  actions.appendChild(closeBtn);
  head.appendChild(actions);
  drawer.appendChild(head);

  const summary = el('div', 'ref-badges ref-drawer__summary');
  summary.appendChild(el('span', 'ref-badge', `${matches.length} ${t('referees.pairings.matches')} · ${w}-${d}-${l}`));
  const diffBadge = el('span', `ref-badge ${perf >= 0 ? 'ref-pos' : 'ref-neg'}`,
    t('referees.drawer.summaryPts', { sum: signed(perf, 0), per: signed(perM, 1) }));
  summary.appendChild(diffBadge);
  summary.appendChild(el('span', 'ref-badge', t('referees.tipCards', { yf, rf, ya, ra })));
  drawer.appendChild(summary);

  const tableWrap = el('div', 'ref-table-wrap ref-drawer__table-wrap');
  const table = el('table', 'ref-table ref-drawer__table');
  const thead = el('thead');
  const hr = el('tr');
  for (const [labelText, isNum] of [
    [t('referees.drawer.colDate'), false],
    [t('referees.drawer.colMatch'), false],
    [t('referees.drawer.colScore'), true],
    [t('referees.drawer.colXg'), true],
    [t('referees.drawer.colDiff'), false],
    [t('referees.drawer.colCardsPair', { team: teamName }), false],
    [t('referees.drawer.colFouls'), true],
  ]) {
    hr.appendChild(el('th', isNum ? 'num' : '', labelText));
  }
  thead.appendChild(hr);
  table.appendChild(thead);

  const tbody = el('tbody');
  for (const m of matches) {
    const tr = el('tr');
    tr.appendChild(el('td', 'ref-drawer__date', `${refDate(m.date)}`));
    const matchTd = el('td', 'ref-drawer__match');
    const matchWrap = el('span', 'ref-drawer__match-wrap');
    const oppLogo = el('img', 'ref-drawer__opp-logo', '');
    oppLogo.src = `/logos/${m.opponent_id}.webp`;
    oppLogo.alt = '';
    oppLogo.width = 18;
    oppLogo.height = 18;
    matchWrap.append(
      venueIcon(m.isHome, { className: 'ref-drawer__venue' }),
      el('span', 'ref-drawer__vs-word', t('referees.drawer.vsTag')),
      oppLogo,
      el('span', 'ref-drawer__opp-name', m.opponent),
    );
    matchTd.appendChild(matchWrap);
    tr.appendChild(matchTd);
    tr.appendChild(el('td', 'num', `${m.gf}–${m.ga}`));
    tr.appendChild(el('td', 'num ref-drawer__pts', m.xgf != null ? `${num(m.xgf, 1)}–${num(m.xga, 1)}` : '–'));
    const perfTd = el('td', 'ref-drawer__perf');
    perfTd.title = t('referees.explain.example', { actual: signed(m.change, 1), expected: signed(m.expected, 1) });
    const perfWrap = el('span', 'ref-drawer__perf-wrap');
    perfWrap.append(refPerfDumbbell(m.expected, m.change, scale), el('span', `ref-drawer__perf-val ${m.diff >= 0 ? 'ref-pos' : 'ref-neg'}`, signed(m.diff, 1)));
    perfTd.appendChild(perfWrap);
    tr.appendChild(perfTd);
    // The flex row sits inside the cell: a flex <td> leaves the table and
    // breaks the row's border.
    const cardsTd = el('td');
    const pills = el('span', 'ref-drawer__cards');
    pills.append(refereeCardPills(m.yf, m.rf), el('span', 'ref-drawer__vs', '/'), refereeCardPills(m.ya, m.ra));
    cardsTd.appendChild(pills);
    tr.appendChild(cardsTd);
    tr.appendChild(el('td', 'num', m.ff != null && m.fa != null ? `${m.ff}–${m.fa}` : '–'));
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  tableWrap.appendChild(table);
  drawer.appendChild(tableWrap);
  return drawer;
}

function refereeHowBox(defaultOpen) {
  const box = el('details', 'luck-how');
  box.open = defaultOpen;
  box.appendChild(el('summary', 'luck-how__title', t('referees.how.title')));
  const steps = el('ol', 'luck-how__steps');
  for (const key of ['referees.how.expected', 'referees.how.diff', 'referees.how.chance', 'referees.how.discipline', 'referees.how.sample']) {
    const [lead, ...rest] = t(key).split('. ');
    const item = el('li');
    item.append(el('b', null, `${lead}.`), ` ${rest.join('. ')}`);
    steps.appendChild(item);
  }
  box.appendChild(steps);
  return box;
}

function refereeSwitchGroup(label, options, current, onChange) {
  const group = el('div', 'switch ref-switch');
  group.setAttribute('role', 'group');
  group.setAttribute('aria-label', label);
  for (const [value, textLabel] of options) {
    const btn = el('button', '', textLabel);
    btn.type = 'button';
    btn.setAttribute('aria-pressed', String(current === value));
    btn.addEventListener('click', () => {
      if (current === value) return;
      onChange(value);
    });
    group.appendChild(btn);
  }
  return group;
}

let refereesToken = 0;
async function renderReferees(report, body, opts = {}) {
  const token = ++refereesToken;
  if (!state.referees && !body.querySelector('.referees')) body.replaceChildren(el('p', 'explore-empty', t('referees.loading')));
  const payload = state.referees || await fetchReferees();
  if (token !== refereesToken || state.activeView !== 'explore' || state.exploreItem !== 'referees') return;

  const prevHeight = body.offsetHeight;
  const prevScroll = window.scrollY;
  if (prevHeight > 0) body.style.minHeight = `${prevHeight}px`;

  const wrap = el('div', 'referees');
  body.replaceChildren(wrap);
  hideTooltip();

  try {
    const topbar = el('div', 'ref-topbar');
    const sections = refereeSwitchGroup(
      t('referees.section.label'),
      [
        ['overview', t('referees.section.overview')],
        ['clubs', t('referees.section.clubs')],
        // Club x referee is hidden (2026-12-02): no referee-club pairing beats chance
        // (PROJECT_STATUS.md, "Referee bias in decisions, not results"), so a page of them read as findings.
      ],
      state.refereeSection,
      (val) => { state.refereeSection = val; renderReferees(report, body); },
    );
    sections.classList.add('ref-sections');
    topbar.appendChild(sections);

    const seasons = payload.seasons || [];
    const allSpan = seasons.length >= 2 ? `${seasons[0]}–${seasons[seasons.length - 1]}` : t('referees.scope.all');
    const seasonNow = Number(report.league.season);
    const rightBar = el('div', 'ref-topbar__right');
    // Referees read every season, recent matches weighted up (refereeOverview); the season switch is the clubs'.
    const clubsView = state.refereeSection === 'clubs';
    // The referees' own filter (active or all) sits over their list.
    if (clubsView) {
      rightBar.appendChild(refereeSwitchGroup(
        t('referees.scope.label'),
        [['all', allSpan], ['season', String(report.league.season)]],
        state.refereeScope,
        (val) => {
          state.refereeScope = val;
          state.refereeMinMatches = val === 'all' ? 5 : 0;
          state.refereePairingTeam = null;
          renderReferees(report, body);
        },
      ));
    }
    topbar.appendChild(rightBar);
    wrap.appendChild(topbar);

    const filtered = refereeFilter(payload.rows, {
      league: report.league.slug,
      season: clubsView && state.refereeScope === 'season' ? report.league.season : 'all',
      asof: report.league.asof || null,
    });
    if (!filtered.length) {
      if (report.league.slug !== 'eliteserien' && payload.rows.some((r) => r.league === 'eliteserien')) {
        const box = el('div', 'ref-obos-notice');
        box.appendChild(el('p', 'explore-empty', t('referees.obosNotice')));
        const switchBtn = el('button', 'ref-inline-btn', t('referees.switchEliteserien'));
        switchBtn.type = 'button';
        switchBtn.addEventListener('click', () => {
          showDivision('eliteserien');
          render();
        });
        box.appendChild(switchBtn);
        wrap.appendChild(box);
        return;
      }
      wrap.appendChild(el('p', 'explore-empty', t('referees.empty')));
      return;
    }

    const rerender = (subOpts) => renderReferees(report, body, subOpts);
    if (state.refereeSection === 'pairings') state.refereeSection = 'overview';   // an old link to the hidden section
    if (state.refereeSection === 'clubs') {
      renderClubDisciplineSection(report, wrap, filtered, rerender);
      return;
    }
    if (state.refereeSection === 'pairings') {
      renderRefPairingsSection(report, wrap, filtered, rerender);
      return;
    }
    renderRefOverviewSection(report, wrap, filtered, rerender, payload);
  } finally {
    body.style.minHeight = '';
    if (opts.scrollToDrawer) {
      const drawer = wrap.querySelector('.ref-drawer');
      if (drawer) drawer.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    } else if (opts.scrollTop) {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } else if (Math.abs(window.scrollY - prevScroll) > 2) {
      window.scrollTo({ top: prevScroll, behavior: 'instant' });
    }
  }
}

function refHeroCard(label, value, detail, opts = {}) {
  const { tone = '', onClick = null, club = null } = opts;
  const card = el(onClick ? 'button' : 'div', `ref-hero-card${onClick ? ' ref-hero-card--interactive' : ''}`);
  if (onClick) {
    card.type = 'button';
    card.addEventListener('click', onClick);
  }
  card.appendChild(el('span', 'ref-hero-card__label', label));
  const valEl = el('strong', `ref-hero-card__value${tone ? ` ${tone}` : ''}`);
  if (value instanceof Node) valEl.appendChild(value);
  else valEl.textContent = String(value);
  card.appendChild(valEl);
  if (club) {
    const clubRow = el('span', 'ref-hero-card__club');
    const logo = el('img', '', '');
    logo.src = `/logos/${club.id}.webp`;
    logo.alt = '';
    logo.width = 20;
    logo.height = 20;
    clubRow.append(logo, el('span', '', club.name));
    card.appendChild(clubRow);
  }
  card.appendChild(el('span', 'ref-hero-card__detail', detail));
  return card;
}

/* A jump bar: a chip for each section drawn (its data-jump names it), sticky under the masthead, the chip
   of the section being read marked as you scroll. Placed after `after` (or first in `box`). A long phone
   page gets to any section in one tap and shows what is further down. One bar lives at a time. */
let refJumpObserver = null;
function refJumpBar(box, sections, after = null) {
  refJumpObserver?.disconnect();
  refJumpObserver = null;
  if (sections.length < 3) return null;
  const nav = el('nav', 'ref-jump');
  nav.setAttribute('aria-label', t('referee.jump.aria'));
  const chips = new Map();
  const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  for (const sec of sections) {
    const chip = el('button', 'ref-jump__chip', sec.dataset.jump);
    chip.type = 'button';
    chip.addEventListener('click', () => sec.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' }));
    chips.set(sec, chip);
    nav.appendChild(chip);
  }
  box.insertBefore(nav, after ? after.nextSibling : box.firstChild);
  if (typeof IntersectionObserver !== 'function') return nav;
  const shown = new Set();
  const mark = () => {
    const current = sections.find((sec) => shown.has(sec));
    for (const [sec, chip] of chips) {
      if (sec === current) {
        if (chip.getAttribute('aria-current') !== 'true') {
          chip.setAttribute('aria-current', 'true');
          // Keep the marked chip in view in a bar that scrolls sideways.
          const left = chip.offsetLeft - (nav.clientWidth - chip.offsetWidth) / 2;
          nav.scrollTo({ left: Math.max(0, left), behavior: reduce ? 'auto' : 'smooth' });
        }
      } else chip.removeAttribute('aria-current');
    }
  };
  // A section counts as being read while it crosses a line a third of the way down the screen.
  refJumpObserver = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (e.isIntersecting) shown.add(e.target);
      else shown.delete(e.target);
    }
    mark();
  }, { rootMargin: '-33% 0px -66% 0px', threshold: 0 });
  for (const sec of sections) refJumpObserver.observe(sec);
  return nav;
}

/* ---------- Dommere: the page ---------------------------------------------
   Who referees the coming matches first (what readers search for: "dommeroppsett"), then every
   referee with a profile behind a tap, then the league's card level, the style map, the seasons
   and the card-heaviest matches. */

/* An appointed referee as our data spells the name (FotMob's fixture page and its match data differ:
   "Jørgen" / "Joergen", a middle name or not); refereeKey is match.js's. */
function refKnownName(payload, appointed) {
  if (!appointed) return null;
  const key = refereeKey(appointed);
  return (payload.referees || []).find((known) => refereeKey(known) === key) || appointed;
}

/* A referee's style in the style map's words, against the division's average, from REF_STYLE_FROM matches. */
function refStyleKey(row, avg) {
  if (!row || row.matches < REF_STYLE_FROM || row.foulsPerMatch == null || avg.fouls == null) return null;
  const strict = row.cardsPerMatch >= avg.cards;
  const busy = row.foulsPerMatch >= avg.fouls;
  return strict ? (busy ? 'qTopRight' : 'qTopLeft') : (busy ? 'qBotRight' : 'qBotLeft');
}

function refFixtureWhen(date, time) {
  const day = new Date(`${date}T12:00:00Z`).toLocaleDateString(localeDate(), {
    weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC',
  });
  return time ? `${day} ${time}` : day;
}

/* Crest, "Home – Away" (or the score between them), crest. */
function refFixtureLabel(m, score = null) {
  const box = el('span', 'ref-fixture');
  const home = teamLogo(m.home_id, m.home, true);
  if (home) box.appendChild(home);
  box.appendChild(el('span', 'ref-fixture__teams', `${m.home} ${score || '–'} ${m.away}`));
  const away = teamLogo(m.away_id, m.away, true);
  if (away) box.appendChild(away);
  return box;
}

/* A match of the loaded season opens its Match View; with allowPast, an older season loads via openMeeting. */
function refMatchButton(cls, m, content, { allowPast = false } = {}) {
  const inSeason = typeof findMatch === 'function' && findMatch(m.match_id);
  const canOpenPast = !inSeason && allowPast && typeof openMeeting === 'function' && m.season && m.home_id && m.away_id;
  const opens = Boolean(inSeason || canOpenPast);
  const node = el(opens ? 'button' : 'div', opens ? `${cls} is-openable` : cls);
  if (opens) {
    node.type = 'button';
    if (inSeason) node.dataset.matchOpen = String(m.match_id);
    node.addEventListener('click', () => (inSeason
      ? openMatchView(m.match_id, node, state.activeView)
      : openMeeting(m, state.activeView)));
  }
  node.append(...content);
  if (opens) {
    const chev = el('span', 'ref-match__chev');
    chev.setAttribute('aria-hidden', 'true');
    chev.innerHTML = '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3.5 10.5 8 6 12.5"/></svg>';
    node.appendChild(chev);
  }
  return node;
}

/* One appointment (or, between rounds, one match of the last round), two lines on a phone: the kick-off
   and the match across the row, then under the teams the referee (a link to his page, with "streng" or "mild" once his cards against an
   average referee are past chance, strictnessVerdict). On the right the cards the model expects, with a
   small bar against the league's average, or, once played, the cards shown. */
function refAppointRow({ match, name, stats, avg, verdict, expected = null, got = null, reach = 0 }) {
  const row = el('div', `ref-slate__row${got ? ' ref-slate__row--played' : ''}`);
  const score = got ? `${match.home_goals}–${match.away_goals}` : null;
  if (!got) row.appendChild(el('span', 'ref-slate__time', match.time || '–'));
  row.appendChild(refMatchButton('ref-slate__match', match, [refFixtureLabel(match, score)]));

  const who = el('span', 'ref-slate__ref');
  who.appendChild(refereeLink(name, 'appointment', 'ref-slate__name'));
  if (!stats) who.appendChild(el('span', 'ref-slate__tag', t('referees.appoint.new')));
  else if (verdict === 'stricter' || verdict === 'milder') {
    who.appendChild(el('span', `ref-slate__tag ref-slate__tag--${verdict}`, t(`referees.appoint.${verdict}`)));
  }
  row.appendChild(who);

  const nums = el('div', 'ref-slate__nums');
  if (got) {
    nums.appendChild(refereeCardPills(got.home_yellow + got.away_yellow, got.home_red + got.away_red));
  } else if (expected) {
    const x = el('span', 'ref-slate__x');
    x.append(el('b', '', num(expected, 1)), el('span', 'ref-slate__unit', t('referees.appoint.expected')));
    nums.appendChild(x);
    // How card-heavy against the league's average: the average a tick in the middle, the bar out from it,
    // the ends as far from the average as any match's expected cards have ever been (expectedCardsReach),
    // square-root spaced so the usual small gaps show (cardScale).
    const meter = el('span', `ref-slate__meter${expected > avg.cards ? ' ref-slate__meter--more' : ''}`);
    const fill = el('span', 'ref-slate__meter-fill');
    const sc = cardScale(expected, avg.cards, reach);
    fill.style.left = `${Math.min(sc.value, sc.avg)}%`;
    fill.style.width = `${Math.abs(sc.value - sc.avg)}%`;
    const tick = el('span', 'ref-slate__meter-avg');
    tick.style.left = `${sc.avg}%`;
    meter.append(fill, tick);
    nums.appendChild(meter);
    nums.title = t('referees.appoint.meterTip', { v: num(expected, 1), avg: num(avg.cards, 1) });
  }
  row.appendChild(nums);
  return row;
}

/* A day's heading in the slate: "Søndag 6. desember". */
function refSlateDay(date) {
  const day = new Date(`${date}T12:00:00Z`).toLocaleDateString(localeDate(), { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' });
  return day.charAt(0).toUpperCase() + day.slice(1);
}

/* The coming appointments (referees.json "upcoming", from the refresh), or the last round's referees
   when none is known yet, a day at a time. A rewound page shows the last round as of that day. */
function renderRefAppointments(report, wrap, payload, filtered, ctx) {
  const { byName, avg, verdicts, upcomingFixtures } = ctx;
  const sec = el('section', 'ref-appoint');
  sec.dataset.jump = t('referees.jump.appoint');
  const list = el('div', 'ref-slate');
  let day = null;
  const dayHead = (date) => {
    if (date === day) return;
    day = date;
    list.appendChild(el('h4', 'ref-slate__day', refSlateDay(date)));
  };
  if (upcomingFixtures.length) {
    sec.append(el('h3', 'ref-section-title', t('referees.appoint.title')),
      el('p', 'explore-note explore-note--lead', t('referees.appoint.lead')));
    const reach = expectedCardsReach(payload.rows, report.league.slug);
    for (const { fixture: f, name } of upcomingFixtures) {
      let expected = null;
      if (f.home_win != null) {
        const xpGap = (3 * f.home_win + f.draw) - (3 * f.away_win + f.draw);
        const model = expectedCards(payload.rows, report.league.slug, f.date, f.home_id, f.away_id, name, xpGap);
        if (model) expected = model.home.mu + model.away.mu;
      }
      dayHead(f.date);
      list.appendChild(refAppointRow({ match: f, name, stats: byName.get(name), avg, verdict: verdicts.get(name), expected, reach }));
    }
  } else {
    const byId = new Map(filtered.map((r) => [String(r.match_id), r]));
    const done = (report.results || []).filter((r) => byId.has(String(r.match_id)));
    if (!done.length) return;
    const round = Math.max(...done.map((r) => r.round || 0));
    const lastDate = done.reduce((d, r) => (r.date > d ? r.date : d), '');
    const last = done.filter((r) => (round ? r.round === round : r.date === lastDate))
      .sort((a, b) => `${a.date}${a.time || ''}`.localeCompare(`${b.date}${b.time || ''}`));
    sec.append(
      el('h3', 'ref-section-title', round ? t('referees.appoint.lastTitle', { round }) : t('referees.appoint.lastTitleAny')),
      el('p', 'explore-note explore-note--lead', t('referees.appoint.lastLead')),
    );
    for (const m of last) {
      const played = byId.get(String(m.match_id));
      dayHead(m.date);
      list.appendChild(refAppointRow({ match: m, name: played.referee, stats: byName.get(played.referee), avg, verdict: verdicts.get(played.referee), got: played }));
    }
  }
  sec.appendChild(list);
  wrap.appendChild(sec);
}

function renderRefOverviewSection(report, wrap, filtered, rerender, payload) {
  const seasonNow = Number(report.league.season);
  const allRefs = refereeOverview(filtered, { half: REF_DISPLAY_HALF });
  const byName = new Map(allRefs.map((r) => [r.referee, r]));
  const baseRefs = refereeMinFilter(allRefs, 10);
  const displayRefs = state.refereeActiveOnly
    ? baseRefs.filter((r) => r.seasonMax >= seasonNow)
    : baseRefs;

  const totalMatches = filtered.length;
  const totalCards = filtered.reduce((s, r) => s + r.home_yellow + r.away_yellow + r.home_red + r.away_red, 0);
  const totalReds = filtered.reduce((s, r) => s + r.home_red + r.away_red, 0);
  const foulsRows = filtered.filter((r) => r.home_fouls != null && r.away_fouls != null);
  const totalFouls = foulsRows.reduce((s, r) => s + r.home_fouls + r.away_fouls, 0);
  const cardsWithFouls = foulsRows.reduce((s, r) => s + r.home_yellow + r.away_yellow + r.home_red + r.away_red, 0);
  const avgCards = totalMatches ? totalCards / totalMatches : 0;
  const avgFouls = foulsRows.length ? totalFouls / foulsRows.length : null;
  const avgFpc = cardsWithFouls > 0 ? totalFouls / cardsWithFouls : null;
  const awayGapAll = totalMatches
    ? filtered.reduce((s, r) => s + (r.away_yellow + r.away_red) - (r.home_yellow + r.home_red), 0) / totalMatches
    : 0;
  const avg = { cards: avgCards, fouls: avgFouls, reds: totalMatches ? totalReds / totalMatches : 0, gap: awayGapAll };

  // The appointments known now (not on a rewound page), in kick-off order, by the name our data knows.
  const upcoming = payload.upcoming || {};
  const upcomingFixtures = report.league.asof ? [] : (report.fixtures || [])
    .filter((f) => upcoming[String(f.match_id)])
    .sort((a, b) => `${a.date}${a.time || ''}`.localeCompare(`${b.date}${b.time || ''}`))
    .map((fixture) => ({ fixture, name: refKnownName(payload, upcoming[String(fixture.match_id)]) }));

  // Every referee with a page of his own opens it, from anywhere on this one.
  const openRef = (name, from) => {
    if (refereeHasPage(name)) openRefereeView(name, from);
  };

  // Stricter or milder than an average referee in the same matches, once past chance (as on his page).
  const verdicts = new Map(refereeStrictness(filtered, expectedCardsSeries(filtered, report.league.slug))
    .map((s) => [s.referee, strictnessVerdict(s)]));

  // 1. Appointments (or the last round)
  renderRefAppointments(report, wrap, payload, filtered, { byName, avg, verdicts, upcomingFixtures });

  // 2. The referees, each a link to his page
  const tableSec = el('section', 'ref-subsection');
  tableSec.dataset.jump = t('referees.jump.table');
  const tableHead = el('div', 'ref-section-head');
  const tableTitles = el('div', 'ref-section-head__text');
  tableTitles.append(el('h3', 'ref-section-title', t('referees.table.title')),
    el('p', 'explore-note explore-note--lead', t('referees.table.lead')));
  tableHead.appendChild(tableTitles);
  tableSec.appendChild(tableHead);
  const tools = el('div', 'ref-table-tools');
  const search = el('input', 'ref-search');
  search.type = 'search';
  search.placeholder = t('referees.search.placeholder');
  search.setAttribute('aria-label', t('referees.search.label'));
  search.value = state.refereeQuery || '';
  tools.appendChild(search);
  tools.appendChild(refereeSwitchGroup(
    t('referees.active.label'),
    [['active', t('referees.active.only', { season: seasonNow })], ['all', t('referees.active.all')]],
    state.refereeActiveOnly ? 'active' : 'all',
    (val) => { state.refereeActiveOnly = (val === 'active'); rerender(); },
  ));
  tableSec.appendChild(tools);
  // Each referee's cards against the league in his own seasons, weighted as his rate is (refereeBenchmark).
  const rowsByRef = new Map();
  for (const r of filtered) {
    if (!rowsByRef.has(r.referee)) rowsByRef.set(r.referee, []);
    rowsByRef.get(r.referee).push(r);
  }
  const bench = new Map(displayRefs.map((r) => [r.referee, refereeBenchmark(rowsByRef.get(r.referee), filtered, { half: REF_DISPLAY_HALF }).cards]));
  const table = renderVisualRefTable(tableSec, displayRefs, seasonNow, openRef, bench);
  search.addEventListener('input', () => { state.refereeQuery = search.value; table.refresh(); });
  wrap.appendChild(tableSec);

  // 3. The league's card level
  const leagueSec = el('section', 'ref-subsection');
  leagueSec.dataset.jump = t('referees.jump.league');
  const seasonsSpan = filtered.length
    ? `${Math.min(...filtered.map((r) => r.season))}–${Math.max(...filtered.map((r) => r.season))}` : '';
  leagueSec.append(el('h3', 'ref-section-title', t('referees.league.title')),
    el('p', 'explore-note explore-note--lead', t('referees.league.lead', { span: seasonsSpan })));
  const redStats = redCardImpact(filtered);
  const varStats = varEraComparison(filtered);
  const hero = el('div', 'ref-hero-grid ref-hero-grid--league');
  hero.appendChild(refHeroCard(
    t('referees.hero.cardsLabel'),
    num(avgCards, 2),
    t('referees.hero.cardsDetail', {
      f: avgFouls != null ? num(avgFouls, 1) : '–',
      fpc: avgFpc != null ? num(avgFpc, 1) : '–',
      n: totalMatches,
    }),
  ));
  if (redStats.received.n > 0) {
    hero.appendChild(refHeroCard(
      t('referees.hero.redSwingLabel'),
      signed(redStats.received.diffPerMatch, 1),
      t('referees.hero.redSwingDetail', {
        pts: num(redStats.received.ptsPerMatch, 2),
        drw: signed(redStats.drawn.diffPerMatch, 1),
        n: redStats.received.n,
      }),
      { tone: redStats.received.diffPerMatch >= 0 ? 'ref-pos' : 'ref-neg' },
    ));
  }
  if (varStats) {
    const varVal = document.createDocumentFragment();
    varVal.append(
      `${num(varStats.preVar.redMatchPct, 1)} % `,
      uiIcon('arrow-right', 18),
      ` ${num(varStats.varEra.redMatchPct, 1)} %`,
    );
    hero.appendChild(refHeroCard(
      t('referees.hero.varLabel'),
      varVal,
      t('referees.hero.varDetail', {
        preR: num(varStats.preVar.redsPerMatch, 2),
        varR: num(varStats.varEra.redsPerMatch, 2),
      }),
    ));
  } else {
    hero.appendChild(refHeroCard(
      t('referees.hero.awayTiltLabel'),
      signed(awayGapAll, 2),
      t('referees.hero.awayTiltDetail', { n: totalMatches }),
    ));
  }
  leagueSec.appendChild(hero);
  wrap.appendChild(leagueSec);

  // 4. Style map
  const styleSec = el('section', 'ref-subsection');
  styleSec.dataset.jump = t('referees.jump.style');
  styleSec.append(el('h3', 'ref-section-title', t('referees.style.title')),
    el('p', 'explore-note explore-note--lead', t('referees.style.lead')));
  wrap.appendChild(styleSec);
  const legend = el('div', 'ref-legend');
  if (!state.refereeActiveOnly) {
    legend.innerHTML = `<span class="ref-legend__item"><i class="ref-legend__dot ref-legend__dot--active"></i>${esc(t('referees.style.legendActive', { season: seasonNow }))}</span>`
      + `<span class="ref-legend__item"><i class="ref-legend__dot ref-legend__dot--past"></i>${esc(t('referees.style.legendPast'))}</span>`;
  }
  legend.innerHTML += `<span class="ref-legend__item">${esc(t('referees.style.legendSize'))}</span>`;
  styleSec.appendChild(legend);
  drawRefStyleScatter(styleSec, displayRefs.filter((r) => r.matches >= 10), (name) => openRef(name, 'scatter'), seasonNow);

  // 5. Season trend and the card-heaviest matches
  const seasons = seasonDisciplineRows(filtered);
  const feisty = feistiestMatches(filtered, 5);
  if (seasons.length >= 2 || feisty.length) {
    const split = el('div', `ref-split-row${seasons.length >= 2 ? '' : ' ref-split-row--single'}`);
    // In the page before drawing: the chart sizes itself to its column.
    wrap.appendChild(split);
    if (seasons.length >= 2) {
      const seasonSec = el('section', 'ref-subsection');
      seasonSec.dataset.jump = t('referees.jump.seasons');
      split.appendChild(seasonSec);
      seasonSec.append(el('h3', 'ref-section-title', t('referees.seasons.title')),
        el('p', 'explore-note explore-note--lead', t('referees.seasons.lead')));
      drawSeasonDisciplineChart(seasonSec, seasons);
    }
    if (feisty.length) {
      const feistySec = el('section', 'ref-subsection');
      feistySec.dataset.jump = t('referees.jump.feisty');
      feistySec.append(el('h3', 'ref-section-title', t('referees.feisty.title')),
        el('p', 'explore-note explore-note--lead', t('referees.feisty.lead')));
      const list = el('div', 'ref-feisty-list');
      for (const m of feisty) {
        const rowBtn = el('button', 'ref-feisty-row');
        rowBtn.type = 'button';
        rowBtn.addEventListener('click', () => openRef(m.referee, 'feisty'));
        const fixture = el('span', 'ref-feisty-row__match');
        const hLogo = el('img', '', '');
        hLogo.src = `/logos/${m.home_id}.webp`; hLogo.alt = ''; hLogo.width = 18; hLogo.height = 18;
        const aLogo = el('img', '', '');
        aLogo.src = `/logos/${m.away_id}.webp`; aLogo.alt = ''; aLogo.width = 18; aLogo.height = 18;
        fixture.append(hLogo, el('strong', '', `${m.home} ${m.home_goals}–${m.away_goals} ${m.away}`), aLogo);
        rowBtn.appendChild(fixture);
        rowBtn.appendChild(el('span', 'ref-feisty-row__date', `${refDate(m.date)} · ${m.referee}`));
        const meta = el('span', 'ref-feisty-row__meta');
        meta.appendChild(refereeCardPills(m.yellows, m.reds));
        if (m.totalFouls != null) meta.appendChild(el('span', 'ref-feisty-row__fouls', `${m.totalFouls} ${t('referees.feisty.fouls')}`));
        rowBtn.appendChild(meta);
        list.appendChild(rowBtn);
      }
      feistySec.appendChild(list);
      split.appendChild(feistySec);
    }
  }
  refJumpBar(wrap, [...wrap.querySelectorAll('[data-jump]')], wrap.querySelector('.ref-topbar'));
}

/* The referee list: sortable, filtered by the search box, each row opening the referee's page.
   On a phone the fouls, fouls-per-card and away-home columns give way (the page has them).
   Returns { refresh } for the search box. */
function renderVisualRefTable(wrap, rows, seasonNow, openRef, bench = new Map()) {
  const maxAbsGap = Math.max(...rows.map((r) => Math.abs(r.awayHomeCardGap)), 0.5);
  const devOf = (r) => (bench.get(r.referee) != null ? r.cardsPerMatch - bench.get(r.referee) : null);
  const maxDev = Math.max(0.3, ...rows.map((r) => Math.abs(devOf(r) ?? 0)));

  const tableWrap = el('div', 'ref-table-wrap');
  const table = el('table', 'ref-table ref-table--visual');
  const thead = el('thead');
  const headRow = el('tr');
  const cols = [
    ['referee', 'referee', false],
    ['matches', 'matches', true],
    ['cards', 'cardsPerMatch', true],
    ['reds', 'redsPerMatch', true],
    ['fouls', 'foulsPerMatch', true],
    ['fpc', 'foulsPerCard', true],
    ['awayGap', 'awayHomeCardGap', true],
  ];
  const tbody = el('tbody');
  const empty = el('p', 'explore-empty ref-search-empty', t('referees.search.none'));
  empty.hidden = true;

  function sortRows() {
    const { key, dir } = state.refereeSort;
    const validKey = cols.some(([, sk]) => sk === key) ? key : 'matches';
    return [...rows].sort((a, b) => {
      const av = a[validKey];
      const bv = b[validKey];
      if (av == null && bv == null) return a.referee.localeCompare(b.referee);
      if (av == null) return 1;
      if (bv == null) return -1;
      if (typeof av === 'string') return dir * av.localeCompare(bv);
      return dir * (av - bv) || a.referee.localeCompare(b.referee);
    });
  }

  const cell = (labelKey, cls, text) => el('td', `ref-col-${labelKey}${cls ? ` ${cls}` : ''}`, text);

  function renderBody() {
    tbody.replaceChildren();
    const sortedKey = state.refereeSort.key;
    const sorted = (k) => (sortedKey === k ? ' ref-col--sorted' : '');
    const query = refereeKeyLoose(state.refereeQuery || '');
    let shown = 0;
    for (const row of sortRows()) {
      if (query && !refereeKeyLoose(row.referee).includes(query)) continue;
      shown += 1;
      const isActive = row.seasonMax >= seasonNow;
      const linked = refereeHasPage(row.referee);
      const tr = el('tr', `${isActive ? '' : 'ref-row--inactive'}${linked ? ' ref-row--link' : ''}`);
      // The whole row opens the page; the name is the link itself (a new tab, a crawler).
      if (linked) {
        tr.addEventListener('click', (event) => {
          if (event.target.closest('a')) return;   // the link itself: its own click (a new tab with ctrl or cmd)
          openRef(row.referee, 'list');
        });
      }

      const nameTd = cell('referee', `ref-name${sorted('referee')}`);
      nameTd.appendChild(refereeLink(row.referee, 'list', 'ref-row__link'));
      if (!isActive) {
        const spanTxt = row.seasonMin === row.seasonMax ? String(row.seasonMin) : `${row.seasonMin}–${String(row.seasonMax).slice(2)}`;
        nameTd.appendChild(el('span', 'ref-inactive-tag', spanTxt));
      }
      if (linked) nameTd.appendChild(el('span', 'ref-row__chev', '›'));
      tr.appendChild(nameTd);
      tr.appendChild(cell('matches', `num${sorted('matches')}`, String(row.matches)));
      // Cards per match, and a bar either side of the league's average in his seasons: amber more, grey fewer.
      const cardsTd = cell('cards', `num ref-bar-cell${sorted('cardsPerMatch')}`);
      const cardsWrap = el('div', 'ref-divbar');
      const dev = devOf(row);
      if (dev != null) {
        const track = el('span', 'ref-divbar__track ref-divbar__track--cards');
        track.appendChild(el('span', 'ref-divbar__zero'));
        const fill = el('span', `ref-divbar__fill ${dev >= 0 ? 'ref-divbar__fill--away' : 'ref-divbar__fill--home'}`);
        fill.style.width = `${Math.min(50, Math.round((Math.abs(dev) / maxDev) * 50))}%`;
        if (dev >= 0) fill.style.left = '50%';
        else fill.style.right = '50%';
        track.appendChild(fill);
        cardsWrap.appendChild(track);
        cardsTd.title = t('referees.cardsTip', { v: num(row.cardsPerMatch, 2), avg: num(bench.get(row.referee), 2) });
      }
      cardsWrap.appendChild(el('span', 'ref-vbar__num', num(row.cardsPerMatch, 2)));
      cardsTd.appendChild(cardsWrap);
      tr.appendChild(cardsTd);
      tr.appendChild(cell('reds', `num${row.redsPerMatch >= 0.17 ? ' ref-neg' : ''}${sorted('redsPerMatch')}`, num(row.redsPerMatch, 2)));
      tr.appendChild(cell('fouls', `num${sorted('foulsPerMatch')}`, row.foulsPerMatch != null ? num(row.foulsPerMatch, 1) : '–'));
      tr.appendChild(cell('fpc', `num${sorted('foulsPerCard')}`, row.foulsPerCard != null ? num(row.foulsPerCard, 1) : '–'));

      // Away-home diverging micro-bar (amber for away-more, slate for home-more)
      const gapTd = cell('awayGap', `num ref-bar-cell${sorted('awayHomeCardGap')}`);
      const gapWrap = el('div', 'ref-divbar');
      const gapTrack = el('span', 'ref-divbar__track');
      gapTrack.appendChild(el('span', 'ref-divbar__zero'));
      const gapFill = el('span', `ref-divbar__fill ${row.awayHomeCardGap >= 0 ? 'ref-divbar__fill--away' : 'ref-divbar__fill--home'}`);
      const pct = Math.min(50, Math.round((Math.abs(row.awayHomeCardGap) / maxAbsGap) * 50));
      gapFill.style.width = `${pct}%`;
      if (row.awayHomeCardGap >= 0) gapFill.style.left = '50%';
      else gapFill.style.right = '50%';
      gapTrack.appendChild(gapFill);
      gapWrap.append(gapTrack, el('span', 'ref-vbar__num', signed(row.awayHomeCardGap, 2)));
      gapTd.appendChild(gapWrap);
      tr.appendChild(gapTd);
      tbody.appendChild(tr);
    }
    empty.hidden = shown > 0;
    tableWrap.hidden = shown === 0;
  }

  for (const [labelKey, sortKey, isNum] of cols) {
    const th = el('th', `ref-col-${labelKey}${isNum ? ' num' : ''}`, t(`referees.col.${labelKey}`));
    th.dataset.sort = sortKey;
    th.tabIndex = 0;
    if (labelKey !== 'referee') th.title = t(`referees.colTip.${labelKey}`);
    if (state.refereeSort.key === sortKey) {
      th.setAttribute('aria-sort', state.refereeSort.dir === 1 ? 'ascending' : 'descending');
    }
    const toggle = () => {
      const same = state.refereeSort.key === sortKey;
      state.refereeSort = { key: sortKey, dir: same ? -state.refereeSort.dir : (sortKey === 'referee' ? 1 : -1) };
      for (const other of headRow.querySelectorAll('th')) other.removeAttribute('aria-sort');
      th.setAttribute('aria-sort', state.refereeSort.dir === 1 ? 'ascending' : 'descending');
      renderBody();
    };
    th.addEventListener('click', toggle);
    th.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      event.preventDefault();
      toggle();
    });
    headRow.appendChild(th);
  }
  thead.appendChild(headRow);
  table.appendChild(thead);
  table.appendChild(tbody);
  tableWrap.appendChild(table);
  wrap.append(tableWrap, empty);
  renderBody();
  return { refresh: renderBody };
}

/* A name for the search box: lower case, æ ø å and accents folded ("grotta" finds Grøtta). */
function refereeKeyLoose(name) {
  return String(name).toLowerCase().replace(/ø/g, 'o').replace(/æ/g, 'ae').replace(/å/g, 'a')
    .normalize('NFD').replace(/[̀-ͯ]/g, '').trim();
}

function renderRefPairingsSection(report, wrap, filtered, rerender) {
  wrap.appendChild(el('p', 'explore-note ref-pairings-intro', t('referees.pairings.intro')));
  wrap.appendChild(refPerfExplainer(filtered));

  const allRefs = refereeOverview(filtered);
  const allClubs = clubDisciplineRows(filtered).sort((a, b) => a.team.localeCompare(b.team));
  const minMatches = state.refereeMinMatches;
  const relaxMin = minMatches > 0 ? () => { state.refereeMinMatches = 0; rerender(); } : null;

  if (!allRefs.some((r) => r.referee === state.refereeSelected)) {
    state.refereeSelected = allRefs[0]?.referee || null;
  }
  if (!allClubs.some((c) => String(c.team_id) === String(state.refereeClubSelected))) {
    state.refereeClubSelected = allClubs[0]?.team_id || null;
  }

  const explorer = el('section', 'ref-explorer-card');
  const head = el('div', 'ref-explorer-card__head');
  const leftControls = el('div', 'ref-explorer-card__left');
  leftControls.appendChild(refereeSwitchGroup(
    t('referees.mode.label'),
    [['referee', t('referees.mode.byRef')], ['club', t('referees.mode.byClub')]],
    state.refereePairingMode,
    (val) => { state.refereePairingMode = val; state.refereePairingTeam = null; rerender(); },
  ));

  const pickerWrap = el('label', 'ref-picker');
  const select = el('select', 'ref-picker__select');
  if (state.refereePairingMode === 'club') {
    for (const c of allClubs) {
      const opt = el('option', '', `${c.team} (${c.matches})`);
      opt.value = String(c.team_id);
      if (String(c.team_id) === String(state.refereeClubSelected)) opt.selected = true;
      select.appendChild(opt);
    }
    select.addEventListener('change', () => {
      state.refereeClubSelected = select.value;
      state.refereePairingTeam = null;
      rerender();
    });
  } else {
    for (const r of allRefs) {
      const opt = el('option', '', `${r.referee} (${r.matches})`);
      opt.value = r.referee;
      if (r.referee === state.refereeSelected) opt.selected = true;
      select.appendChild(opt);
    }
    select.addEventListener('change', () => {
      state.refereeSelected = select.value;
      state.refereePairingTeam = null;
      rerender();
    });
  }
  pickerWrap.appendChild(select);
  leftControls.appendChild(pickerWrap);
  head.appendChild(leftControls);

  const rightControls = el('div', 'ref-explorer-card__right');
  rightControls.appendChild(refereeSwitchGroup(
    t('referees.metric.label'),
    [['perMatch', t('referees.metric.perMatch')], ['total', t('referees.metric.total')]],
    state.refereeMetric,
    (val) => { state.refereeMetric = val; rerender(); },
  ));
  rightControls.appendChild(refereeSwitchGroup(
    t('referees.min.label'),
    [['5', t('referees.min.five')], ['10', t('referees.min.ten')], ['0', t('referees.min.all')]],
    String(state.refereeMinMatches),
    (val) => { state.refereeMinMatches = Number(val); rerender(); },
  ));
  head.appendChild(rightControls);
  explorer.appendChild(head);

  const metaLine = el('div', 'ref-meta-line');
  const addMeta = (text) => metaLine.appendChild(el('span', 'ref-meta-line__item', text));
  let chartRows = [];
  let chartKind = 'club';
  let activeKey = null;
  let ariaLabel = '';

  if (state.refereePairingMode === 'club') {
    const activeClub = allClubs.find((c) => String(c.team_id) === String(state.refereeClubSelected)) || allClubs[0];
    if (activeClub) {
      addMeta(t('referees.badge.matches', { n: activeClub.matches }));
      addMeta(t('referees.badge.cards', { v: num(activeClub.cardsForPerMatch, 2) }));
      addMeta(t('referees.badge.netCards', { v: signed(activeClub.netCardsPerMatch, 2) }));
      if (activeClub.homeCardsPerMatch != null && activeClub.awayCardsPerMatch != null) {
        addMeta(t('referees.clubs.tipHomeAway', {
          h: num(activeClub.homeCardsPerMatch, 2), a: num(activeClub.awayCardsPerMatch, 2),
        }));
      }
      chartRows = refereeMinFilter(teamRefereeRows(filtered, activeClub.team_id), minMatches);
      chartKind = 'referee';
      activeKey = state.refereePairingTeam;
      ariaLabel = t('referees.teamAria', { team: activeClub.team });
    }
  } else {
    const activeRef = allRefs.find((r) => r.referee === state.refereeSelected) || allRefs[0];
    if (activeRef) {
      const spanStr = activeRef.seasonMin === activeRef.seasonMax ? String(activeRef.seasonMin) : `${activeRef.seasonMin}–${activeRef.seasonMax}`;
      addMeta(`${t('referees.badge.matches', { n: activeRef.matches })} (${spanStr})`);
      addMeta(t('referees.badge.cards', { v: num(activeRef.cardsPerMatch, 2) }));
      addMeta(t('referees.badge.reds', { v: num(activeRef.redsPerMatch, 2) }));
      if (activeRef.foulsPerMatch != null) addMeta(t('referees.badge.fouls', { v: num(activeRef.foulsPerMatch, 1) }));
      chartRows = refereeMinFilter(refereeTeamRows(filtered, activeRef.referee), minMatches);
      chartKind = 'club';
      activeKey = state.refereePairingTeam;
      ariaLabel = t('referees.aria', { ref: activeRef.referee });
    }
  }
  explorer.appendChild(metaLine);
  wrap.appendChild(explorer);

  const baseline = state.refereePairingMode === 'club' && state.refereeClubSelected != null
    ? refereeClubBaseline(filtered, state.refereeClubSelected)
    : null;
  drawRefBarChart(explorer, chartRows, {
    metric: state.refereeMetric,
    kind: chartKind,
    ariaLabel,
    emptyText: minMatches ? t('referees.emptyMin', { min: minMatches }) : t('referees.empty'),
    activeKey,
    onRelaxMin: relaxMin,
    chanceSd: refereeChanceSd(filtered),
    baseline,
    onClickRow: (row) => {
      const clickedKey = chartKind === 'club' ? String(row.team_id) : row.referee;
      const closing = String(state.refereePairingTeam) === clickedKey;
      state.refereePairingTeam = closing ? null : clickedKey;
      rerender(closing ? {} : { scrollToDrawer: true });
    },
  });
  if (chartRows.length) {
    const foot = el('div', 'ref-chart-foot');
    const key = el('span', 'ref-chance-key');
    key.append(
      el('i', 'ref-chance-swatch'),
      el('span', '', baseline != null ? t('referees.chanceNoteClub', { v: signed(baseline, 1) }) : t('referees.chanceNote')),
    );
    foot.append(key, el('span', 'ref-chart-foot__hint', t('referees.pairings.clickHint')));
    explorer.appendChild(foot);
  }

  if (state.refereePairingTeam != null) {
    const drawerRef = state.refereePairingMode === 'club' ? state.refereePairingTeam : state.refereeSelected;
    const drawerTeam = state.refereePairingMode === 'club' ? state.refereeClubSelected : state.refereePairingTeam;
    const drawer = renderPairingDrawer(filtered, drawerRef, drawerTeam, {
      context: 'explore',
      onClose: () => { state.refereePairingTeam = null; rerender(); },
      onNavigate: () => {
        const clubObj = allClubs.find((c) => String(c.team_id) === String(drawerTeam));
        state.teamTab = 'referees';
        state.teamRefereeSelected = drawerRef;
        openTeamView(drawerTeam, clubObj?.team || '');
      },
    });
    if (drawer) explorer.appendChild(drawer);
  }

  // Notable pairings (10+ matches on All seasons so iconic samples lead)
  const notableMin = state.refereeScope === 'all' ? Math.max(minMatches, 10) : minMatches;
  const pairings = refereePairings(filtered, notableMin);
  if (pairings.length >= 2) {
    const pairingsWrap = el('section', 'ref-subsection');
    pairingsWrap.appendChild(el('h3', 'ref-section-title', t('referees.pairings.title')));
    pairingsWrap.appendChild(el('p', 'explore-note explore-note--lead', t('referees.pairings.leadMin', { min: notableMin || 1 })));
    const byMetric = [...pairings].sort((a, b) => (state.refereeMetric === 'perMatch' ? b.perMatch - a.perMatch : b.diff - a.diff) || b.matches - a.matches);
    const digits = refPerfDigits(state.refereeMetric);
    const fmt = (row) => (state.refereeMetric === 'perMatch'
      ? t('referees.unit.perMatch', { v: signed(row.perMatch, digits) })
      : signed(row.diff, digits));
    const grid = el('div', 'ref-pairings');
    for (const [titleKey, tone, slice] of [
      ['referees.pairings.best', 'ref-pos', byMetric.slice(0, 5)],
      ['referees.pairings.worst', 'ref-neg', byMetric.slice(-5).reverse()],
    ]) {
      const card = el('div', 'ref-pairing-card');
      card.appendChild(el('h4', 'ref-pairing-card__title', t(titleKey)));
      const list = el('div', 'ref-pairing-list');
      for (const row of slice) {
        const btn = el('button', 'ref-pairing-row');
        btn.type = 'button';
        btn.appendChild(el('img', 'ref-pairing-row__logo', ''));
        btn.lastChild.src = `/logos/${row.team_id}.webp`;
        btn.lastChild.alt = '';
        btn.lastChild.width = 20;
        btn.lastChild.height = 20;
        const textWrap = el('span', 'ref-pairing-row__text');
        textWrap.appendChild(el('strong', '', `${row.team} + ${row.referee}`));
        const altTotal = state.refereeMetric === 'perMatch'
          ? t('referees.unit.pts', { v: signed(row.diff, 0) })
          : t('referees.unit.perMatch', { v: signed(row.perMatch, 1) });
        textWrap.appendChild(el('small', '', `${row.matches} ${t('referees.pairings.matches')} · ${row.wins}-${row.draws}-${row.losses} · ${altTotal}`));
        btn.appendChild(textWrap);
        btn.appendChild(el('span', `ref-pairing-row__val ${tone}`, fmt(row)));
        btn.addEventListener('click', () => {
          state.refereePairingMode = 'referee';
          state.refereeSelected = row.referee;
          state.refereePairingTeam = row.team_id;
          rerender({ scrollToDrawer: true });
        });
        list.appendChild(btn);
      }
      card.appendChild(list);
      grid.appendChild(card);
    }
    pairingsWrap.appendChild(grid);
    wrap.appendChild(pairingsWrap);
  }

  wrap.appendChild(refereeHowBox(false));
}

function drawRefStyleScatter(wrap, rows, onPickRef, seasonNow = 0) {
  const withFouls = rows.filter((r) => r.foulsPerMatch != null);
  if (withFouls.length < 2) {
    wrap.appendChild(el('p', 'explore-empty', t('referees.empty')));
    return;
  }
  const svg = svgEl('svg', { class: 'chart', role: 'group', 'aria-label': t('referees.style.aria') });
  wrap.appendChild(svg);
  const box = wrap.getBoundingClientRect().width || 940;
  const narrow = box < SHAPE_NARROW;
  const width = narrow ? Math.round(box) : 940;
  const height = narrow ? Math.round(width * 0.92) : 420;
  const pad = narrow ? { top: 30, right: 16, bottom: 36, left: 40 } : { top: 34, right: 24, bottom: 42, left: 48 };
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);

  const fVals = withFouls.map((r) => r.foulsPerMatch);
  const cVals = withFouls.map((r) => r.cardsPerMatch);
  const [f0, f1] = [Math.floor(Math.min(...fVals) - 0.8), Math.ceil(Math.max(...fVals) + 0.8)];
  const [c0, c1] = [Math.floor((Math.min(...cVals) - 0.2) * 4) / 4, Math.ceil((Math.max(...cVals) + 0.2) * 4) / 4];
  const right = width - pad.right;
  const bottom = height - pad.bottom;
  const x = (v) => pad.left + ((v - f0) / (f1 - f0 || 1)) * (right - pad.left);
  const y = (v) => bottom - ((v - c0) / (c1 - c0 || 1)) * (bottom - pad.top);

  const fStep = (f1 - f0) > 6 ? 2 : 1;
  for (let v = Math.ceil(f0); v <= f1; v += fStep) {
    svg.appendChild(svgEl('line', { class: 'grid-line', x1: x(v), x2: x(v), y1: pad.top, y2: bottom }));
    svg.appendChild(svgEl('text', { class: 'tick', x: x(v), y: bottom + 14, 'text-anchor': 'middle' })).textContent = num(v, 0);
  }
  const cStep = 0.5;
  for (let v = Math.ceil(c0 * 2) / 2; v <= c1 + 1e-9; v += cStep) {
    svg.appendChild(svgEl('line', { class: 'grid-line', x1: pad.left, x2: right, y1: y(v), y2: y(v) }));
    svg.appendChild(svgEl('text', { class: 'tick', x: pad.left - 6, y: y(v) + 3.5, 'text-anchor': 'end' })).textContent = num(v, 1);
  }

  const totalM = withFouls.reduce((s, r) => s + r.matches, 0);
  const avgF = withFouls.reduce((s, r) => s + r.foulsPerMatch * r.matches, 0) / totalM;
  const avgC = withFouls.reduce((s, r) => s + r.cardsPerMatch * r.matches, 0) / totalM;
  svg.appendChild(svgEl('line', { class: 'attack-map__band', x1: x(avgF), x2: x(avgF), y1: pad.top, y2: bottom }));
  svg.appendChild(svgEl('line', { class: 'attack-map__band', x1: pad.left, x2: right, y1: y(avgC), y2: y(avgC) }));

  const quad = (key, attrs) => {
    const node = svgEl('text', { class: 'attack-map__quad', ...attrs });
    node.textContent = t(key);
    svg.appendChild(node);
  };
  quad('referees.style.qTopLeft', { x: pad.left + 6, y: pad.top + 14 });
  quad('referees.style.qTopRight', { x: right - 6, y: pad.top + 14, 'text-anchor': 'end' });
  quad('referees.style.qBotLeft', { x: pad.left + 6, y: bottom - 8 });
  quad('referees.style.qBotRight', { x: right - 6, y: bottom - 8, 'text-anchor': 'end' });

  svg.appendChild(svgEl('text', { class: 'axis-title', x: right, y: height - 6, 'text-anchor': 'end' })).textContent = t('referees.style.x');
  svg.appendChild(svgEl('text', { class: 'axis-title', x: pad.left, y: pad.top - 10 })).textContent = t('referees.style.y');

  const shortMap = refereeScatterLabels(withFouls);
  const maxM = Math.max(...withFouls.map((r) => r.matches));
  const placedBoxes = [];
  const isAct = (r) => !seasonNow || r.seasonMax >= seasonNow;
  // Place active labels first (largest first), then past seasons.
  const sortedForLabels = [...withFouls].sort((a, b) => Number(isAct(b)) - Number(isAct(a)) || b.matches - a.matches);
  const points = sortedForLabels.map((row) => ({
    row,
    active: isAct(row),
    cx: x(row.foulsPerMatch),
    cy: y(row.cardsPerMatch),
    rad: (narrow ? 4.5 : 5.5) + (narrow ? 6 : 8) * Math.sqrt(row.matches / maxM),
  }));

  const dotNodes = [];
  for (const pt of points) {
    const { row, active, cx, cy, rad } = pt;
    const g = svgEl('g', { class: `ref-scatter-dot${active ? '' : ' ref-scatter-dot--past'}`, tabindex: 0, role: 'button' });
    g.appendChild(svgEl('circle', { cx, cy, r: rad }));
    const shortRef = shortMap.get(row.referee) || row.referee;
    const lblW = Math.max(30, shortRef.length * 6.8 + 4);
    const lblH = 12;
    const d = rad * 0.78;
    const candidates = [
      [cx, cy - rad - 4, 'middle', cx - lblW / 2, cy - rad - 4 - lblH],
      [cx, cy + rad + 11, 'middle', cx - lblW / 2, cy + rad + 1],
      [cx + rad + 4, cy + 3.5, 'start', cx + rad + 4, cy - 6],
      [cx - rad - 4, cy + 3.5, 'end', cx - rad - 4 - lblW, cy - 6],
      [cx + d + 3, cy - d - 2, 'start', cx + d + 3, cy - d - 2 - lblH],
      [cx - d - 3, cy - d - 2, 'end', cx - d - 3 - lblW, cy - d - 2 - lblH],
      [cx + d + 3, cy + d + 10, 'start', cx + d + 3, cy + d],
      [cx - d - 3, cy + d + 10, 'end', cx - d - 3 - lblW, cy + d],
    ];
    const fits = (bx, by) => bx >= pad.left + 2 && bx + lblW <= right - 2 && by >= pad.top + 14 && by + lblH <= bottom - 14
      && !placedBoxes.some(([px, py, pw, ph]) => bx < px + pw + 3 && bx + lblW + 3 > px && by < py + ph + 2 && by + lblH + 2 > py)
      && !points.some((o) => o.row !== row && o.cx + o.rad + 3 > bx && o.cx - o.rad - 3 < bx + lblW && o.cy + o.rad + 3 > by && o.cy - o.rad - 3 < by + lblH);
    if (!narrow || row.matches >= 30) {
      const chosen = candidates.find(([, , , bx, by]) => fits(bx, by));
      if (chosen) {
        const [lx, ly, anchor, bx, by] = chosen;
        const lbl = svgEl('text', { class: `ref-scatter-label${active ? '' : ' ref-scatter-label--past'}`, x: lx, y: ly, 'text-anchor': anchor });
        lbl.textContent = shortRef;
        g.appendChild(lbl);
        placedBoxes.push([bx, by, lblW, lblH]);
      }
    }
    const spanTxt = row.seasonMin === row.seasonMax ? String(row.seasonMin) : `${row.seasonMin}–${row.seasonMax}`;
    const tip = `${t('referees.style.tip', {
      n: row.matches, c: num(row.cardsPerMatch, 2), f: num(row.foulsPerMatch, 1), fpc: num(row.foulsPerCard, 1),
    })}<br><span class="tooltip__muted">${t('referees.style.tipMore', {
      r: num(row.redsPerMatch, 2), gap: signed(row.awayHomeCardGap, 2),
    })} · ${spanTxt}</span>`;
    g.setAttribute('aria-label', `${row.referee}: ${t('referees.style.tip', {
      n: row.matches, c: num(row.cardsPerMatch, 2), f: num(row.foulsPerMatch, 1), fpc: num(row.foulsPerCard, 1),
    })}`);
    attachTip(g, `<b>${esc(row.referee)}</b><br>${tip}`);
    if (onPickRef) {
      g.addEventListener('click', () => { hideTooltip(); onPickRef(row.referee); });
      g.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        hideTooltip();
        onPickRef(row.referee);
      });
    }
    dotNodes.push({ g, active });
  }
  // Draw past-season dots first so active dots sit on top.
  for (const d of dotNodes) if (!d.active) svg.appendChild(d.g);
  for (const d of dotNodes) if (d.active) svg.appendChild(d.g);
}

function drawSeasonDisciplineChart(wrap, seasons) {
  // Two panels on one season axis, each with its own scale on the left: cards per match above, red
  // cards per match below. One axis each, never two scales on one plot.
  const svg = svgEl('svg', { class: 'chart ref-seasons', role: 'group', 'aria-label': t('referees.seasons.aria') });
  wrap.appendChild(svg);
  const width = Math.max(300, Math.min(620, Math.round(wrap.getBoundingClientRect().width || 520)));
  const pad = { left: 34, right: 12 };
  const top1 = 26; const h1 = 112;
  const top2 = top1 + h1 + 34; const h2 = 56;
  const height = top2 + h2 + 26;
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  const right = width - pad.right;
  const stepX = (right - pad.left) / seasons.length;
  const xAt = (i) => pad.left + (i + 0.5) * stepX;

  // Cards: a line, its scale the half-cards around the seasons.
  const cards = seasons.map((s) => s.cardsPerMatch);
  const lo = Math.max(0, Math.floor(Math.min(...cards) * 2) / 2);
  const hi = Math.ceil(Math.max(...cards) * 2) / 2 + 0.25;
  const y1 = (v) => top1 + h1 - ((v - lo) / (hi - lo)) * h1;
  for (let v = lo; v <= hi + 1e-9; v += 0.5) {
    svg.appendChild(svgEl('line', { class: v === lo ? 'axis-line' : 'grid-line', x1: pad.left, x2: right, y1: y1(v), y2: y1(v) }));
    svg.appendChild(svgEl('text', { class: 'tick', x: pad.left - 6, y: y1(v) + 3.5, 'text-anchor': 'end' })).textContent = num(v, 1);
  }
  svg.appendChild(svgEl('text', { class: 'axis-title', x: pad.left, y: top1 - 12 })).textContent = t('referees.seasons.y');

  // Reds: bars from zero.
  const maxR = Math.max(0.1, Math.ceil(Math.max(...seasons.map((s) => s.redsPerMatch)) * 20) / 20);
  const y2 = (v) => top2 + h2 - (v / maxR) * h2;
  svg.appendChild(svgEl('line', { class: 'grid-line', x1: pad.left, x2: right, y1: y2(maxR), y2: y2(maxR) }));
  svg.appendChild(svgEl('text', { class: 'tick', x: pad.left - 6, y: y2(maxR) + 3.5, 'text-anchor': 'end' })).textContent = num(maxR, 2);
  svg.appendChild(svgEl('line', { class: 'axis-line', x1: pad.left, x2: right, y1: y2(0), y2: y2(0) }));
  svg.appendChild(svgEl('text', { class: 'tick', x: pad.left - 6, y: y2(0) + 3.5, 'text-anchor': 'end' })).textContent = '0';
  svg.appendChild(svgEl('text', { class: 'axis-title', x: pad.left, y: top2 - 12 })).textContent = t('referees.seasons.yRed');

  const varIdx = seasons.findIndex((s) => s.season === 2023);
  if (varIdx > 0) {
    // A boundary between the last season without VAR and the first with it, through both panels.
    const vx = xAt(varIdx) - stepX / 2;
    svg.appendChild(svgEl('line', { class: 'ref-var-line', x1: vx, x2: vx, y1: top1 - 4, y2: top2 + h2 }));
    svg.appendChild(svgEl('text', { class: 'tick ref-var-label', x: vx + 4, y: top1 - 12 })).textContent = 'VAR →';
  }

  svg.appendChild(svgEl('polyline', { class: 'ref-season-line', points: seasons.map((s, i) => `${xAt(i)},${y1(s.cardsPerMatch)}`).join(' ') }));
  const barW = Math.min(22, Math.max(8, Math.round(stepX * 0.5)));
  const last = seasons.length - 1;
  seasons.forEach((s, i) => {
    const cx = xAt(i);
    const g = svgEl('g', { class: 'ref-season-pt', tabindex: 0 });
    // The whole column answers a hover or a tap, not just the dot.
    g.appendChild(svgEl('rect', { class: 'ref-season-hit', x: cx - stepX / 2, y: top1 - 4, width: stepX, height: top2 + h2 - top1 + 4 }));
    const redH = Math.max(1.5, y2(0) - y2(s.redsPerMatch));
    g.appendChild(svgEl('rect', { class: 'ref-season-bar', x: cx - barW / 2, y: y2(0) - redH, width: barW, height: redH, rx: 2 }));
    g.appendChild(svgEl('circle', { class: 'ref-season-dot', cx, cy: y1(s.cardsPerMatch), r: 4 }));
    // Direct labels on the first and the latest season only; the rest in the tooltip.
    if (i === 0 || i === last) {
      g.appendChild(svgEl('text', { class: 'tick ref-season-val', x: cx, y: y1(s.cardsPerMatch) - 9, 'text-anchor': 'middle' })).textContent = num(s.cardsPerMatch, 2);
      g.appendChild(svgEl('text', { class: 'tick ref-season-val', x: cx, y: y2(0) - redH - 5, 'text-anchor': 'middle' })).textContent = num(s.redsPerMatch, 2);
    }
    const yr = svgEl('text', { class: 'tick', x: cx, y: y2(0) + 16, 'text-anchor': 'middle' });
    yr.textContent = seasons.length > 8 && width < 420 ? `’${String(s.season).slice(2)}` : String(s.season);
    g.appendChild(yr);
    const tip = t('referees.seasons.tip', {
      s: s.season, c: num(s.cardsPerMatch, 2), y: num(s.yellowsPerMatch, 2), r: num(s.redsPerMatch, 2),
      rpct: num(s.redMatchPct, 1),
      f: s.foulsPerMatch != null ? num(s.foulsPerMatch, 1) : '–', fpc: s.foulsPerCard != null ? num(s.foulsPerCard, 1) : '–',
    });
    g.setAttribute('aria-label', `${s.season}: ${tip}`);
    attachTip(g, `<b>${s.season}</b><br>${tip}`);
    svg.appendChild(g);
  });
}

function clubDisciplineMetricMeta(metric) {
  if (metric === 'fouls') {
    return {
      scatterTitle: 'referees.clubs.scatterFoulsTitle',
      scatterLead: 'referees.clubs.scatterFoulsLead',
      scatterAria: 'referees.clubs.scatterFoulsAria',
      xAxis: 'referees.clubs.foulsX',
      yAxis: 'referees.clubs.foulsY',
      quads: ['referees.clubs.foulsQTopLeft', 'referees.clubs.foulsQTopRight', 'referees.clubs.foulsQBotLeft', 'referees.clubs.foulsQBotRight'],
      netTitle: 'referees.clubs.netFoulsTitle',
      netLead: 'referees.clubs.netFoulsLead',
      netX: 'referees.clubs.netFoulsX',
      xVal: (r) => r.foulsForPerMatch,
      yVal: (r) => r.foulsAgainstPerMatch,
      netVal: (r) => r.netFoulsPerMatch,
      digits: 1,
      minMaxAbs: 1.0,
      minSpan: 1.0,
      avg: (rows) => {
        const tm = rows.reduce((s, c) => s + c.foulsMatches, 0) || 1;
        return [
          rows.reduce((s, c) => s + c.foulsFor, 0) / tm,
          rows.reduce((s, c) => s + c.foulsAgainst, 0) / tm,
        ];
      },
      tipMain: (r) => t('referees.clubs.tipFoulsNet', {
        ff: num(r.foulsForPerMatch, 1), fa: num(r.foulsAgainstPerMatch, 1), net: signed(r.netFoulsPerMatch, 1), n: r.foulsMatches,
      }),
      tipExtra: (r, isScatter) => (isScatter
        ? `<br><span class="tooltip__muted">${t('referees.clubs.tip', {
          f: num(r.cardsForPerMatch, 2), a: num(r.cardsAgainstPerMatch, 2), net: signed(r.netCardsPerMatch, 2), n: r.matches,
        })}</span>`
        : ''),
    };
  }
  if (metric === 'reds') {
    return {
      scatterTitle: 'referees.clubs.scatterRedsTitle',
      scatterLead: 'referees.clubs.scatterRedsLead',
      scatterAria: 'referees.clubs.scatterRedsAria',
      xAxis: 'referees.clubs.redsX',
      yAxis: 'referees.clubs.redsY',
      quads: ['referees.clubs.redsQTopLeft', 'referees.clubs.redsQTopRight', 'referees.clubs.redsQBotLeft', 'referees.clubs.redsQBotRight'],
      netTitle: 'referees.clubs.netRedsTitle',
      netLead: 'referees.clubs.netRedsLead',
      netX: 'referees.clubs.netRedsX',
      xVal: (r) => r.redsForPerMatch,
      yVal: (r) => r.redsAgainstPerMatch,
      netVal: (r) => r.netRedsPerMatch,
      digits: 2,
      minMaxAbs: 0.04,
      minSpan: 0.04,
      avg: (rows) => {
        const tm = rows.reduce((s, c) => s + c.matches, 0) || 1;
        return [
          rows.reduce((s, c) => s + c.redsFor, 0) / tm,
          rows.reduce((s, c) => s + c.redsAgainst, 0) / tm,
        ];
      },
      tipMain: (r) => t('referees.clubs.tipRedsPerMatch', {
        rfpm: num(r.redsForPerMatch, 2), rf: r.redsFor, rapm: num(r.redsAgainstPerMatch, 2), ra: r.redsAgainst, net: signed(r.netRedsPerMatch, 2), n: r.matches,
      }),
      tipExtra: () => '',
    };
  }
  if (metric === 'fpc') {
    return {
      scatterTitle: 'referees.clubs.scatterFpcTitle',
      scatterLead: 'referees.clubs.scatterFpcLead',
      scatterAria: 'referees.clubs.scatterFpcAria',
      xAxis: 'referees.clubs.fpcX',
      yAxis: 'referees.clubs.fpcY',
      quads: ['referees.clubs.fpcQTopLeft', 'referees.clubs.fpcQTopRight', 'referees.clubs.fpcQBotLeft', 'referees.clubs.fpcQBotRight'],
      netTitle: 'referees.clubs.netFpcTitle',
      netLead: 'referees.clubs.netFpcLead',
      netX: 'referees.clubs.netFpcX',
      xVal: (r) => r.foulsPerCard,
      yVal: (r) => r.foulsPerCardAgainst,
      netVal: (r) => r.netFoulsPerCard,
      digits: 1,
      minMaxAbs: 1.0,
      minSpan: 1.0,
      avg: (rows) => {
        const cf = rows.reduce((s, c) => s + c.cardsForWithFouls, 0) || 1;
        const ca = rows.reduce((s, c) => s + c.cardsAgainstWithFouls, 0) || 1;
        return [
          rows.reduce((s, c) => s + c.foulsFor, 0) / cf,
          rows.reduce((s, c) => s + c.foulsAgainst, 0) / ca,
        ];
      },
      tipMain: (r) => t('referees.clubs.tipFpc', {
        own: num(r.foulsPerCard, 1), opp: num(r.foulsPerCardAgainst, 1), net: signed(r.netFoulsPerCard, 1), n: r.foulsMatches,
      }),
      tipExtra: (r) => `<br><span class="tooltip__muted">${t('referees.clubs.tipFpcSub', {
        ff: r.foulsFor, cf: r.cardsForWithFouls, fa: r.foulsAgainst, ca: r.cardsAgainstWithFouls,
      })}</span>`,
    };
  }
  return {
    scatterTitle: 'referees.clubs.scatterTitle',
    scatterLead: 'referees.clubs.scatterLead',
    scatterAria: 'referees.clubs.scatterAria',
    xAxis: 'referees.clubs.x',
    yAxis: 'referees.clubs.y',
    quads: ['referees.clubs.qTopLeft', 'referees.clubs.qTopRight', 'referees.clubs.qBotLeft', 'referees.clubs.qBotRight'],
    netTitle: 'referees.clubs.netCardsTitle',
    netLead: 'referees.clubs.netCardsLead',
    netX: 'referees.clubs.netCardsX',
    xVal: (r) => r.cardsForPerMatch,
    yVal: (r) => r.cardsAgainstPerMatch,
    netVal: (r) => r.netCardsPerMatch,
    digits: 2,
    minMaxAbs: 0.4,
    minSpan: 0.2,
    avg: (rows) => {
      const tm = rows.reduce((s, c) => s + c.matches, 0) || 1;
      return [
        rows.reduce((s, c) => s + c.cardsFor, 0) / tm,
        rows.reduce((s, c) => s + c.cardsAgainst, 0) / tm,
      ];
    },
    tipMain: (r) => t('referees.clubs.tip', {
      f: num(r.cardsForPerMatch, 2), a: num(r.cardsAgainstPerMatch, 2), net: signed(r.netCardsPerMatch, 2), n: r.matches,
    }),
    tipExtra: (r, isScatter) => {
      if (!isScatter) return '';
      const tipHomeAway = r.homeCardsPerMatch != null && r.awayCardsPerMatch != null
        ? `<br><span class="tooltip__muted">${t('referees.clubs.tipHomeAway', { h: num(r.homeCardsPerMatch, 2), a: num(r.awayCardsPerMatch, 2) })}</span>`
        : '';
      const tipSub = r.foulsForPerMatch != null
        ? `<br><span class="tooltip__muted">${t('referees.clubs.tipFouls', {
          ff: num(r.foulsForPerMatch, 1), fa: num(r.foulsAgainstPerMatch, 1), fpc: r.foulsPerCard != null ? num(r.foulsPerCard, 1) : '–',
        })}</span>`
        : '';
      return `${tipHomeAway}${tipSub}`;
    },
  };
}

function renderClubDisciplineSection(report, wrap, filtered, rerender) {
  const minFloor = state.refereeScope === 'all' ? 10 : 0;
  const clubs = minFloor ? refereeMinFilter(clubDisciplineRows(filtered), minFloor) : clubDisciplineRows(filtered);
  if (!clubs.length) {
    wrap.appendChild(el('p', 'explore-empty', t('referees.empty')));
    return;
  }
  const openClub = (teamId, teamName) => {
    state.teamTab = 'referees';
    openTeamView(teamId, teamName);
  };
  const metric = state.clubDisciplineMetric;
  const meta = clubDisciplineMetricMeta(metric);
  const makeMetricSwitch = () => refereeSwitchGroup(
    t('referees.clubs.metricLabel'),
    [
      ['cards', t('referees.clubs.metricCards')],
      ['reds', t('referees.clubs.metricReds')],
      ['fouls', t('referees.clubs.metricFouls')],
      ['fpc', t('referees.clubs.metricFpc')],
    ],
    state.clubDisciplineMetric,
    (val) => { state.clubDisciplineMetric = val; rerender(); },
  );

  // 1. 3-Card Editorial Hero Strip
  const byBooked = [...clubs].sort((a, b) => a.cardsForPerMatch - b.cardsForPerMatch);
  const byDrawn = [...clubs].sort((a, b) => b.cardsAgainstPerMatch - a.cardsAgainstPerMatch);
  const byNetReds = [...clubs].sort((a, b) => b.netReds - a.netReds || a.team.localeCompare(b.team));
  const cleanest = byBooked[0];
  const mostDrawn = byDrawn[0];
  const bestReds = byNetReds[0];

  const hero = el('div', 'ref-hero-grid ref-hero-grid--league');
  hero.appendChild(refHeroCard(
    t('referees.clubs.factClean'),
    num(cleanest.cardsForPerMatch, 2),
    t('referees.clubs.factCleanSub', { a: num(cleanest.cardsAgainstPerMatch, 2), n: cleanest.matches }),
    { club: { id: cleanest.team_id, name: cleanest.team }, onClick: () => openClub(cleanest.team_id, cleanest.team) },
  ));
  hero.appendChild(refHeroCard(
    t('referees.clubs.factDrawn'),
    num(mostDrawn.cardsAgainstPerMatch, 2),
    t('referees.clubs.factDrawnSub', { f: num(mostDrawn.cardsForPerMatch, 2), n: mostDrawn.matches }),
    { club: { id: mostDrawn.team_id, name: mostDrawn.team }, onClick: () => openClub(mostDrawn.team_id, mostDrawn.team) },
  ));
  hero.appendChild(refHeroCard(
    t('referees.clubs.factBestReds'),
    signed(bestReds.netReds, 0),
    t('referees.clubs.factRedsSub', { rf: bestReds.redsFor, ra: bestReds.redsAgainst, n: bestReds.matches }),
    { tone: bestReds.netReds >= 0 ? 'ref-pos' : 'ref-neg', club: { id: bestReds.team_id, name: bestReds.team }, onClick: () => openClub(bestReds.team_id, bestReds.team) },
  ));
  wrap.appendChild(hero);

  // 2. Crest Scatter Plot (connected to the net bar chart below)
  const scatterSec = el('section', 'ref-subsection');
  const scatterHead = el('div', 'ref-section-head');
  const scatterTitles = el('div', 'ref-section-head__text');
  scatterTitles.appendChild(el('h3', 'ref-section-title', t(meta.scatterTitle)));
  scatterTitles.appendChild(el('p', 'explore-note explore-note--lead', t(meta.scatterLead)));
  scatterHead.appendChild(scatterTitles);
  const scatterControls = el('div', 'ref-section-head__controls');
  scatterControls.appendChild(makeMetricSwitch());
  scatterHead.appendChild(scatterControls);
  scatterSec.appendChild(scatterHead);
  wrap.appendChild(scatterSec);
  drawClubDisciplineScatter(scatterSec, clubs, metric, openClub);

  // 3. Unified Club Ranking Section (Chart <-> Table Switcher)
  const rankSec = el('section', 'ref-subsection');
  wrap.appendChild(rankSec);
  const rankHead = el('div', 'ref-section-head');
  const rankTitles = el('div', 'ref-section-head__text');
  rankTitles.appendChild(el('h3', 'ref-section-title', state.clubDisciplineView === 'table' ? t('referees.clubs.tableTitle') : t(meta.netTitle)));
  rankTitles.appendChild(el('p', 'explore-note explore-note--lead', state.clubDisciplineView === 'table' ? t('referees.clubs.tableLead') : t(meta.netLead)));
  rankHead.appendChild(rankTitles);

  const rankControls = el('div', 'ref-section-head__controls');
  if (state.clubDisciplineView === 'chart') {
    rankControls.appendChild(makeMetricSwitch());
  }
  rankControls.appendChild(refereeSwitchGroup(
    t('referees.clubs.viewLabel'),
    [['chart', t('referees.clubs.viewChart')], ['table', t('referees.clubs.viewTable')]],
    state.clubDisciplineView,
    (val) => { state.clubDisciplineView = val; rerender(); },
  ));
  rankHead.appendChild(rankControls);
  rankSec.appendChild(rankHead);

  if (state.clubDisciplineView === 'chart') {
    drawClubNetChart(rankSec, clubs, metric, openClub);
    return;
  }

  const tableWrap = el('div', 'ref-table-wrap');
  const table = el('table', 'ref-table');
  const thead = el('thead');
  const headRow = el('tr');
  const cols = [
    ['club', 'team', false],
    ['matches', 'matches', true],
    ['cardsFor', 'cardsForPerMatch', true],
    ['cardsAgainst', 'cardsAgainstPerMatch', true],
    ['netCards', 'netCardsPerMatch', true],
    ['netReds', 'netReds', true],
    ['foulsFor', 'foulsForPerMatch', true],
    ['foulsAgainst', 'foulsAgainstPerMatch', true],
    ['fpc', 'foulsPerCard', true],
    ['fpcAgainst', 'foulsPerCardAgainst', true],
  ];
  const tbody = el('tbody');

  function sortClubs() {
    const { key, dir } = state.clubDisciplineSort;
    return [...clubs].sort((a, b) => {
      const av = a[key];
      const bv = b[key];
      if (av == null && bv == null) return a.team.localeCompare(b.team);
      if (av == null) return 1;
      if (bv == null) return -1;
      if (typeof av === 'string') return dir * av.localeCompare(bv);
      return dir * (av - bv) || a.team.localeCompare(b.team);
    });
  }

  function renderClubTableBody() {
    tbody.replaceChildren();
    const sortedKey = state.clubDisciplineSort.key;
    for (const row of sortClubs()) {
      const tr = el('tr');
      tr.tabIndex = 0;
      tr.addEventListener('click', () => openClub(row.team_id, row.team));
      tr.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        openClub(row.team_id, row.team);
      });
      const tdName = el('td', `ref-club-cell${sortedKey === 'team' ? ' ref-col--sorted' : ''}`);
      const logo = el('img', '', '');
      logo.src = `/logos/${row.team_id}.webp`;
      logo.alt = '';
      logo.width = 18;
      logo.height = 18;
      tdName.append(logo, el('span', '', row.team));
      tr.appendChild(tdName);
      tr.appendChild(el('td', `num${sortedKey === 'matches' ? ' ref-col--sorted' : ''}`, String(row.matches)));
      tr.appendChild(el('td', `num${sortedKey === 'cardsForPerMatch' ? ' ref-col--sorted' : ''}`, num(row.cardsForPerMatch, 2)));
      tr.appendChild(el('td', `num${sortedKey === 'cardsAgainstPerMatch' ? ' ref-col--sorted' : ''}`, num(row.cardsAgainstPerMatch, 2)));
      tr.appendChild(el('td', `num ${row.netCardsPerMatch >= 0 ? 'ref-pos' : 'ref-neg'}${sortedKey === 'netCardsPerMatch' ? ' ref-col--sorted' : ''}`, signed(row.netCardsPerMatch, 2)));
      const redsTd = el('td', `num ${row.netReds > 0 ? 'ref-pos' : row.netReds < 0 ? 'ref-neg' : ''}${sortedKey === 'netReds' ? ' ref-col--sorted' : ''}`, signed(row.netReds, 0));
      redsTd.title = t('referees.clubs.tipReds', { rf: row.redsFor, ra: row.redsAgainst, net: signed(row.netReds, 0), n: row.matches });
      tr.appendChild(redsTd);
      tr.appendChild(el('td', `num${sortedKey === 'foulsForPerMatch' ? ' ref-col--sorted' : ''}`, row.foulsForPerMatch != null ? num(row.foulsForPerMatch, 1) : '–'));
      tr.appendChild(el('td', `num${sortedKey === 'foulsAgainstPerMatch' ? ' ref-col--sorted' : ''}`, row.foulsAgainstPerMatch != null ? num(row.foulsAgainstPerMatch, 1) : '–'));
      tr.appendChild(el('td', `num${sortedKey === 'foulsPerCard' ? ' ref-col--sorted' : ''}`, row.foulsPerCard != null ? num(row.foulsPerCard, 1) : '–'));
      tr.appendChild(el('td', `num${sortedKey === 'foulsPerCardAgainst' ? ' ref-col--sorted' : ''}`, row.foulsPerCardAgainst != null ? num(row.foulsPerCardAgainst, 1) : '–'));
      tbody.appendChild(tr);
    }
  }

  for (const [labelKey, sortKey, isNum] of cols) {
    const th = el('th', isNum ? 'num' : '', t(`referees.clubs.col.${labelKey}`));
    th.dataset.sort = sortKey;
    th.tabIndex = 0;
    if (labelKey !== 'club') th.title = t(`referees.clubs.colTip.${labelKey}`);
    if (state.clubDisciplineSort.key === sortKey) {
      th.setAttribute('aria-sort', state.clubDisciplineSort.dir === 1 ? 'ascending' : 'descending');
    }
    const toggle = () => {
      const same = state.clubDisciplineSort.key === sortKey;
      state.clubDisciplineSort = { key: sortKey, dir: same ? -state.clubDisciplineSort.dir : (sortKey === 'team' ? 1 : -1) };
      for (const other of headRow.querySelectorAll('th')) other.removeAttribute('aria-sort');
      th.setAttribute('aria-sort', state.clubDisciplineSort.dir === 1 ? 'ascending' : 'descending');
      renderClubTableBody();
    };
    th.addEventListener('click', toggle);
    th.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      event.preventDefault();
      toggle();
    });
    headRow.appendChild(th);
  }
  thead.appendChild(headRow);
  table.appendChild(thead);
  renderClubTableBody();
  table.appendChild(tbody);
  tableWrap.appendChild(table);
  rankSec.appendChild(tableWrap);
}

function drawClubDisciplineScatter(wrap, clubs, metric, onPickClub) {
  const meta = clubDisciplineMetricMeta(metric);
  const rows = clubs.filter((c) => meta.xVal(c) != null && meta.yVal(c) != null);
  if (!rows.length) {
    wrap.appendChild(el('p', 'explore-empty', t('referees.empty')));
    return;
  }
  const svg = svgEl('svg', { class: 'chart', role: 'group', 'aria-label': t(meta.scatterAria) });
  wrap.appendChild(svg);
  const box = wrap.getBoundingClientRect().width || 940;
  const narrow = box < SHAPE_NARROW;
  const width = narrow ? Math.round(box) : 940;
  const height = narrow ? width : 520;
  const pad = narrow ? { top: 30, right: 14, bottom: 34, left: 38 } : { top: 34, right: 24, bottom: 40, left: 48 };
  const crest = narrow ? 22 : 26;
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);

  const xVals = rows.map(meta.xVal);
  const yVals = rows.map(meta.yVal);
  const minX = Math.min(...xVals);
  const maxX = Math.max(...xVals);
  const minY = Math.min(...yVals);
  const maxY = Math.max(...yVals);
  const xSpan = Math.max(maxX - minX, meta.minSpan);
  const ySpan = Math.max(maxY - minY, meta.minSpan);
  const axisBounds = (minV, maxV, span) => {
    const step = refNiceStep(span / (narrow ? 4 : 7));
    const lo = Math.max(0, Math.floor((minV - span * 0.06) / step + 1e-9) * step);
    const hi = Math.ceil((maxV + span * 0.06) / step - 1e-9) * step;
    return { lo, hi: hi > lo ? hi : lo + step, step };
  };
  let bx;
  let by;
  if (Math.max(xSpan, ySpan) > 1.5 * Math.min(xSpan, ySpan)) {
    bx = axisBounds(minX, maxX, xSpan);
    by = axisBounds(minY, maxY, ySpan);
  } else {
    const allMin = Math.min(minX, minY);
    const allMax = Math.max(maxX, maxY);
    bx = axisBounds(allMin, allMax, Math.max(allMax - allMin, meta.minSpan));
    by = bx;
  }

  const right = width - pad.right;
  const bottom = height - pad.bottom;
  const leftEdge = pad.left + (bx.lo === 0 && minX === 0 ? 12 : 0);
  const bottomEdge = bottom - (by.lo === 0 && minY === 0 ? 12 : 0);
  const x = (v) => leftEdge + ((v - bx.lo) / (bx.hi - bx.lo || 1)) * (right - leftEdge);
  const y = (v) => bottomEdge - ((v - by.lo) / (by.hi - by.lo || 1)) * (bottomEdge - pad.top);
  const stepDigits = (s) => (s < 0.1 ? 2 : s < 1 ? 1 : 0);
  const xDigits = stepDigits(bx.step);
  const yDigits = stepDigits(by.step);

  for (let v = bx.lo; v <= bx.hi + 1e-9; v += bx.step) {
    svg.appendChild(svgEl('line', { class: 'grid-line', x1: x(v), x2: x(v), y1: pad.top, y2: bottomEdge }));
    svg.appendChild(svgEl('text', { class: 'tick', x: x(v), y: bottom + 14, 'text-anchor': 'middle' })).textContent = num(v, xDigits);
  }
  for (let v = by.lo; v <= by.hi + 1e-9; v += by.step) {
    svg.appendChild(svgEl('line', { class: 'grid-line', x1: leftEdge, x2: right, y1: y(v), y2: y(v) }));
    svg.appendChild(svgEl('text', { class: 'tick', x: pad.left - 6, y: y(v) + 3.5, 'text-anchor': 'end' })).textContent = num(v, yDigits);
  }
  const d0 = Math.max(bx.lo, by.lo);
  const d1 = Math.min(bx.hi, by.hi);
  if (d1 > d0) {
    svg.appendChild(svgEl('line', { class: 'attack-map__even', x1: x(d0), y1: y(d0), x2: x(d1), y2: y(d1) }));
  }
  const [avgX, avgY] = meta.avg(rows);
  if (avgX >= bx.lo && avgX <= bx.hi) {
    svg.appendChild(svgEl('line', { class: 'attack-map__band', x1: x(avgX), x2: x(avgX), y1: pad.top, y2: bottomEdge }));
  }
  if (avgY >= by.lo && avgY <= by.hi) {
    svg.appendChild(svgEl('line', { class: 'attack-map__band', x1: leftEdge, x2: right, y1: y(avgY), y2: y(avgY) }));
  }

  const quad = (key, attrs) => {
    const node = svgEl('text', { class: 'attack-map__quad', ...attrs });
    node.textContent = t(key);
    svg.appendChild(node);
  };
  quad(meta.quads[0], { x: leftEdge + 6, y: pad.top + 14 });
  quad(meta.quads[1], { x: right - 6, y: pad.top + 14, 'text-anchor': 'end' });
  quad(meta.quads[2], { x: leftEdge + 6, y: bottomEdge - 8 });
  quad(meta.quads[3], { x: right - 6, y: bottomEdge - 8, 'text-anchor': 'end' });

  svg.appendChild(svgEl('text', { class: 'axis-title', x: right, y: height - 6, 'text-anchor': 'end' })).textContent = t(meta.xAxis);
  svg.appendChild(svgEl('text', { class: 'axis-title', x: pad.left, y: pad.top - 10 })).textContent = t(meta.yAxis);

  // Spread exact-overlapping crests (e.g., identical red-card counts in a single season).
  const buckets = new Map();
  const plotted = rows.map((row) => {
    const rawCx = x(meta.xVal(row));
    const rawCy = y(meta.yVal(row));
    const key = `${Math.round(rawCx * 2)},${Math.round(rawCy * 2)}`;
    const list = buckets.get(key) || [];
    list.push(row);
    buckets.set(key, list);
    return { row, rawCx, rawCy, key };
  });
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  for (const pt of plotted) {
    const { row, rawCx, rawCy, key } = pt;
    const group = buckets.get(key);
    let cx = rawCx;
    let cy = rawCy;
    if (group.length === 2) {
      const idx = group.indexOf(row);
      cx = clamp(rawCx + (idx === 0 ? -1 : 1) * crest * 0.42, pad.left + crest / 2, right - crest / 2);
    } else if (group.length >= 3) {
      const idx = group.indexOf(row);
      const angle = -Math.PI / 2 + (2 * Math.PI * idx) / group.length;
      cx = clamp(rawCx + Math.cos(angle) * crest * 0.52, pad.left + crest / 2, right - crest / 2);
      cy = clamp(rawCy + Math.sin(angle) * crest * 0.52, pad.top + crest / 2, bottom - crest / 2);
    }
    const club = svgEl('g', { class: 'attack-map__club', tabindex: 0, role: 'button' });
    club.appendChild(svgEl('circle', { cx, cy, r: crest / 2 + 2 }));
    club.appendChild(svgEl('image', { href: `/logos/${row.team_id}.webp`, x: cx - crest / 2, y: cy - crest / 2, width: crest, height: crest }));
    const tipMain = meta.tipMain(row);
    const tipExtra = meta.tipExtra(row, true);
    club.setAttribute('aria-label', `${row.team}: ${tipMain}`);
    attachTip(club, `<b>${esc(row.team)}</b><br>${tipMain}${tipExtra}`);
    club.addEventListener('pointerenter', () => { svg.appendChild(club); });
    club.addEventListener('focus', () => { svg.appendChild(club); });
    club.addEventListener('click', () => { hideTooltip(); onPickClub(row.team_id, row.team); });
    club.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      event.preventDefault();
      hideTooltip();
      onPickClub(row.team_id, row.team);
    });
    svg.appendChild(club);
  }
}

function drawClubNetChart(wrap, clubs, metric, onPickClub) {
  const meta = clubDisciplineMetricMeta(metric);
  const rows = clubs.filter((c) => meta.netVal(c) != null);
  if (!rows.length) {
    wrap.appendChild(el('p', 'explore-empty', t('referees.empty')));
    return;
  }
  const valueOf = meta.netVal;
  const digits = meta.digits;
  const sorted = [...rows].sort((a, b) => valueOf(b) - valueOf(a) || a.team.localeCompare(b.team));

  // Which way is which, over the plot in HTML: on a phone the two sides wrap to a line each instead of
  // running into each other in the middle.
  const sides = el('div', 'ref-net-sides');
  sides.append(el('span', '', t('referees.clubs.netNeg')), el('span', 'ref-net-sides__pos', t('referees.clubs.netPos')));
  wrap.appendChild(sides);
  const svg = svgEl('svg', { class: 'chart', role: 'group', 'aria-label': t(meta.netTitle) });
  wrap.appendChild(svg);
  const box = wrap.getBoundingClientRect().width || 940;
  const narrow = box < SHAPE_NARROW;
  const width = narrow ? Math.round(box) : 940;
  const rowHeight = 25;
  const pad = { top: 18, bottom: 30, left: narrow ? 152 : 190, right: 48 };
  if (!narrow) {
    sides.style.paddingLeft = `${(100 * pad.left) / width}%`;
    sides.style.paddingRight = `${(100 * pad.right) / width}%`;
  }
  const height = pad.top + sorted.length * rowHeight + pad.bottom;
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);

  const maxAbs = Math.max(...sorted.map((r) => Math.abs(valueOf(r))), meta.minMaxAbs);
  const baseStep = refNiceStep(maxAbs / 3);
  const reach = Math.ceil(maxAbs / baseStep - 1e-9) * baseStep;
  const x = (v) => pad.left + ((v + reach) / (2 * reach)) * (width - pad.left - pad.right);
  const step = narrow ? reach : baseStep;
  const tDigits = step < 0.1 ? 2 : Math.abs(step - Math.round(step)) > 1e-6 ? 1 : 0;
  for (let v = -reach; v <= reach + 1e-9; v += step) {
    const r = Math.abs(v) < 1e-9 ? 0 : v;
    svg.appendChild(svgEl('line', { class: r ? 'grid-line' : 'axis-line', x1: x(r), x2: x(r), y1: pad.top - 6, y2: height - pad.bottom }));
    svg.appendChild(svgEl('text', { class: 'tick', x: x(r), y: height - pad.bottom + 14, 'text-anchor': 'middle' })).textContent = r === 0 ? '0' : signed(r, tDigits);
  }
  svg.appendChild(svgEl('text', { class: 'axis-title', x: width - pad.right, y: height - 4, 'text-anchor': 'end' })).textContent = t(meta.netX);
  svg.appendChild(svgEl('text', { class: 'luck__side', x: 18, y: pad.top - 8, 'text-anchor': 'end' })).textContent = t('referees.clubs.col.matches');

  sorted.forEach((row, i) => {
    const val = valueOf(row);
    const top = pad.top + i * rowHeight;
    const g = svgEl('g', { class: 'luck__row', tabindex: 0, role: 'button' });
    const [a, b] = [x(0), x(val)];
    g.appendChild(svgEl('rect', { class: 'ref-bar__hit', x: 0, y: top + 1, width: width - 2, height: rowHeight - 2, rx: 4 }));
    g.appendChild(svgEl('rect', {
      class: `luck__bar ${val >= 0 ? 'luck__bar--up' : 'luck__bar--down'}`,
      x: Math.min(a, b), y: top + 5, width: Math.max(1, Math.abs(b - a)), height: rowHeight - 10, rx: 3,
    }));
    const count = svgEl('text', { class: 'luck__place', x: 18, y: top + 17, 'text-anchor': 'end' });
    count.textContent = String(row.matches);
    g.appendChild(count);
    g.appendChild(svgEl('image', { href: `/logos/${row.team_id}.webp`, x: 24, y: top + 3, width: 20, height: 20 }));
    const name = svgEl('text', { class: 'luck__name', x: 50, y: top + 17 });
    name.textContent = narrow && row.team.length > 13 ? `${row.team.slice(0, 12)}…` : row.team;
    g.appendChild(name);
    const valNode = svgEl('text', { class: 'luck__value', y: top + 17, x: val >= 0 ? b + 5 : b - 5, 'text-anchor': val >= 0 ? 'start' : 'end' });
    valNode.textContent = signed(val, digits);
    g.appendChild(valNode);
    const tip = `${meta.tipMain(row)}${meta.tipExtra(row, false)}`;
    g.setAttribute('aria-label', `${row.team}: ${signed(val, digits)}`);
    attachTip(g, `<b>${esc(row.team)}</b><br>${tip}`);
    g.addEventListener('click', () => { hideTooltip(); onPickClub(row.team_id, row.team); });
    g.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      event.preventDefault();
      hideTooltip();
      onPickClub(row.team_id, row.team);
    });
    svg.appendChild(g);
  });
}
