/* ---------- explore: luck table (viz=luck) --------------------------- */

/* Expected points from one match's xG: each side's goals Poisson at its xG,
   summed to 12 goals and normalised (as model.elo.xg_implied_score). */
function xgPoints(homeXg, awayXg) {
  let [ph, pa] = [Math.exp(-homeXg), Math.exp(-awayXg)];
  let [below, home, draw, homeMass] = [0, 0, 0, 0];
  for (let k = 0; k <= 12; k += 1) {
    if (k) {
      ph *= homeXg / k;
      pa *= awayXg / k;
    }
    home += ph * below;
    draw += ph * pa;
    below += pa;
    homeMass += ph;
  }
  const mass = homeMass * below;
  [home, draw] = [home / mass, draw / mass];
  return [3 * home + draw, 3 * (1 - home - draw) + draw];
}

/* Each match's chances are scaled by each side's finishing last season (its
   goals against its xG then, against the division's), at LUCK_FINISHING of
   its size; a club that was not in the division gets none. */
const LUCK_FINISHING = 0.5;

/* match id -> [home, away] xG points from the chances scaled by last
   season's finishing. `reports` are one division's seasons, each with its
   `league.season` and `results`. Matches without xG are skipped. */
function luckChances(reports) {
  const finishing = new Map();
  for (const { league, results } of reports) {
    const clubs = new Map();
    let [goals, xg] = [0, 0];
    for (const r of results) {
      if (r.home_goals == null || !r.xg) continue;
      for (const [team, scored, chances] of [[r.home_id, r.home_goals, r.xg[0]], [r.away_id, r.away_goals, r.xg[1]]]) {
        const [g, x] = clubs.get(team) || [0, 0];
        clubs.set(team, [g + scored, x + chances]);
        goals += scored;
        xg += chances;
      }
    }
    if (!(goals > 0 && xg > 0)) continue;
    const division = Math.log(goals / xg);
    finishing.set(league.season, new Map([...clubs]
      .filter(([, [g, x]]) => g > 0 && x > 0)
      .map(([team, [g, x]]) => [team, Math.log(g / x) - division])));
  }
  const out = new Map();
  for (const { league, results } of reports) {
    const last = finishing.get(league.season - 1) || new Map();
    const scale = (team) => Math.exp(LUCK_FINISHING * (last.get(team) || 0));
    for (const r of results) {
      if (r.home_goals == null || !r.xg) continue;
      out.set(r.match_id, xgPoints(r.xg[0] * scale(r.home_id), r.xg[1] * scale(r.away_id)));
    }
  }
  return out;
}

/* Per club, over the played matches that have xG: its points, the points its
   xG would have earned on average (`xpts`), the same from the chances scaled
   by last season's finishing (`chances`, from `luckChances` or `shotMap`) and
   the gap to those (`gap`). */
function luckRows(results, chances = new Map(), shotMap = null) {
  const rows = new Map();
  for (const r of results) {
    if (r.home_goals == null || !r.xg) continue;
    const shot = shotMap?.get(r.match_id);
    const plain = shot ? [shot[0], shot[1]] : xgPoints(r.xg[0], r.xg[1]);
    const scaled = shot ? [shot[2], shot[3]] : (chances.get(r.match_id) || plain);
    const sides = [
      [r.home_id, r.home, r.home_goals, r.away_goals, plain[0], scaled[0]],
      [r.away_id, r.away, r.away_goals, r.home_goals, plain[1], scaled[1]],
    ];
    for (const [id, team, scored, conceded, xpts, scaledPoints] of sides) {
      const row = rows.get(id) || { team_id: id, team, matches: 0, points: 0, xpts: 0, chances: 0 };
      row.matches += 1;
      row.points += scored > conceded ? 3 : scored === conceded ? 1 : 0;
      row.xpts += xpts;
      row.chances += scaledPoints;
      rows.set(id, row);
    }
  }
  return [...rows.values()]
    .map((row) => ({ ...row, form: row.chances - row.xpts, above: row.points - row.xpts, gap: row.points - row.chances }))
    .sort((a, b) => b.gap - a.gap || a.team.localeCompare(b.team));
}

/* The trend luck is measured against: least squares on xG points a match over
   the counted club seasons (`a + b * xpts / matches`). Null with too few. */
function luckTrend(rows) {
  if (rows.length < 3) return null;
  const [xs, ys] = [rows.map((row) => row.xpts / row.matches), rows.map((row) => row.gap / row.matches)];
  const mean = (list) => list.reduce((sum, v) => sum + v, 0) / list.length;
  const [mx, my] = [mean(xs), mean(ys)];
  const sxx = xs.reduce((sum, v) => sum + (v - mx) ** 2, 0);
  const b = sxx ? xs.reduce((sum, v, i) => sum + (v - mx) * (ys[i] - my), 0) / sxx : 0;
  return { a: my - b * mx, b };
}

/* A club's luck: points against what such chances usually earn (`usual`:
   the scaled chances plus the trend over its matches, `trendPoints`). */
function withTrend(row, trend) {
  const trendPoints = trend ? row.matches * trend.a + trend.b * row.xpts : 0;
  const usual = row.chances + trendPoints;
  return { ...row, trendPoints, usual, luck: row.points - usual };
}

/* Sort club rows by 'luck' (default), 'table' (actual pos), or 'usual' (expected pts). */
function sortLuckRows(rows, mode = 'luck', placeMap = new Map()) {
  const copy = [...rows];
  if (mode === 'table') {
    return copy.sort((a, b) => (placeMap.get(a.team_id) ?? 99) - (placeMap.get(b.team_id) ?? 99) || b.luck - a.luck);
  }
  if (mode === 'usual') {
    return copy.sort((a, b) => b.usual - a.usual || a.team.localeCompare(b.team));
  }
  return copy.sort((a, b) => b.luck - a.luck || a.team.localeCompare(b.team));
}

/* Top lucky and unlucky single-match swings for one club in `results`. */
function clubMatchSwings(results, teamId, chances = new Map(), shotMap = null, trend = null, limit = 3) {
  const items = [];
  for (const r of results || []) {
    if (r.home_goals == null || !r.xg) continue;
    const isHome = String(r.home_id) === String(teamId);
    const isAway = String(r.away_id) === String(teamId);
    if (!isHome && !isAway) continue;
    const side = isHome ? 0 : 1;
    const shot = shotMap?.get(r.match_id);
    const plain = shot ? [shot[0], shot[1]] : xgPoints(r.xg[0], r.xg[1]);
    const scaled = shot ? [shot[2], shot[3]] : (chances.get(r.match_id) || plain);
    const gf = isHome ? r.home_goals : r.away_goals;
    const ga = isHome ? r.away_goals : r.home_goals;
    const pts = gf > ga ? 3 : gf === ga ? 1 : 0;
    const matchTrend = trend ? trend.a + trend.b * plain[side] : 0;
    const usual = scaled[side] + matchTrend;
    items.push({
      match_id: r.match_id,
      date: r.date || '',
      opp: isHome ? r.away : r.home,
      opp_id: isHome ? r.away_id : r.home_id,
      isHome,
      gf,
      ga,
      xgFor: r.xg[side],
      xgAgainst: r.xg[1 - side],
      pts,
      usual,
      luck: pts - usual,
    });
  }
  const lucky = items.filter((m) => m.luck > 0.05).sort((a, b) => b.luck - a.luck).slice(0, limit);
  const unlucky = items.filter((m) => m.luck < -0.05).sort((a, b) => a.luck - b.luck).slice(0, limit);
  return { lucky, unlucky };
}

/* Top lucky and unlucky individual shot swings for one club in `results`. */
function clubShotSwings(results, teamId, swingsMap = null, limit = 3) {
  if (!swingsMap || !swingsMap.size) return { lucky: [], unlucky: [] };
  const items = [];
  for (const r of results || []) {
    if (r.home_goals == null) continue;
    const isHome = String(r.home_id) === String(teamId);
    const isAway = String(r.away_id) === String(teamId);
    if (!isHome && !isAway) continue;
    const list = swingsMap.get(r.match_id);
    if (!list) continue;
    const wantSide = isHome ? 0 : 1;
    for (const [minute, benSide, xg, goal, ownGoal, swing] of list) {
      if (benSide !== wantSide) continue;
      items.push({
        match_id: r.match_id,
        date: r.date || '',
        opp: isHome ? r.away : r.home,
        opp_id: isHome ? r.away_id : r.home_id,
        isHome,
        gf: isHome ? r.home_goals : r.away_goals,
        ga: isHome ? r.away_goals : r.home_goals,
        minute,
        xg,
        goal: Boolean(goal),
        ownGoal: Boolean(ownGoal),
        swing,
      });
    }
  }
  const lucky = items.filter((s) => s.swing > 0).sort((a, b) => b.swing - a.swing).slice(0, limit);
  const unlucky = items.filter((s) => s.swing < 0).sort((a, b) => a.swing - b.swing).slice(0, limit);
  return { lucky, unlucky };
}

/* Season-wide biggest lucky & unlucky individual shots across `results`. */
function seasonTopSwings(results, swingsMap = null, limit = 3) {
  if (!swingsMap || !swingsMap.size) return { lucky: [], unlucky: [] };
  const items = [];
  for (const r of results || []) {
    if (r.home_goals == null) continue;
    const list = swingsMap.get(r.match_id);
    if (!list) continue;
    for (const [minute, benSide, xg, goal, ownGoal, swing] of list) {
      const isHome = benSide === 0;
      items.push({
        match_id: r.match_id,
        date: r.date || '',
        club: isHome ? r.home : r.away,
        club_id: isHome ? r.home_id : r.away_id,
        opp: isHome ? r.away : r.home,
        home: r.home,
        away: r.away,
        hg: r.home_goals,
        ag: r.away_goals,
        minute,
        xg,
        goal: Boolean(goal),
        ownGoal: Boolean(ownGoal),
        swing,
      });
    }
  }
  const lucky = items.filter((s) => s.swing > 0).sort((a, b) => b.swing - a.swing).slice(0, limit);
  const unlucky = items.filter((s) => s.swing < 0).sort((a, b) => a.swing - b.swing).slice(0, limit);
  return { lucky, unlucky };
}

/* One line under a club's luck: what its usual points are made of. */
const luckUsualText = (row) => t('luck.tipUsual', {
  xpts: num(row.xpts, 1), form: signed(row.form, 1), trend: signed(row.trendPoints, 1),
});

let luckToken = 0;
let luckShotsPromise = null;
let luckSort = 'luck';
let luckOpenClub = null;

function fetchLuckShots() {
  luckShotsPromise = luckShotsPromise || fetch('/data/luck-shots.json')
    .then((res) => (res.ok ? res.json() : null))
    .catch(() => null);
  return luckShotsPromise;
}

function shotKindLabel(shot) {
  if (shot.ownGoal) return t('luck.shot.og');
  return t(shot.goal ? 'luck.shot.goal' : 'luck.shot.miss');
}

function formatShortDate(iso) {
  if (!iso || iso.length < 10) return iso || '';
  const d = new Date(`${iso}T12:00:00Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(localeNumber(), { day: 'numeric', month: 'short' });
}

async function renderLuck(report, body) {
  const token = ++luckToken;
  const { slug, seasons = [] } = report.league;
  if (!body.querySelector('.luck')) body.replaceChildren(el('p', 'explore-empty', t('luck.all.loading')));
  const [summary, shotData] = await Promise.all([fetchSummary(), fetchLuckShots()]);
  const reports = await Promise.all(seasons.map((season) => summary?.seasons?.[season]?.[slug]
    || fetchedReport(reportUrl(season)).then((all) => applyShortNames(all)[slug]).catch(() => null)));
  if (token !== luckToken || state.activeView !== 'explore' || state.exploreItem !== 'luck') return;
  const loaded = reports.filter((r) => r && r.results);
  const shotMap = shotData?.matches ? new Map(Object.entries(shotData.matches)) : null;
  const swingsMap = shotData?.swings ? new Map(Object.entries(shotData.swings)) : null;
  const chances = luckChances(loaded);
  const history = luckSeasons(loaded, chances, shotMap);
  const trend = luckTrend(history.rows);
  history.rows = history.rows.map((row) => withTrend(row, trend));
  const rawRows = luckRows(report.results || [], chances, shotMap).map((row) => withTrend(row, trend));
  const placeMap = new Map((report.table || []).map((row) => [row.team_id, row.position]));
  const hasShots = Boolean(shotMap && (report.results || []).some((r) => r.home_goals != null && shotMap.has(r.match_id)));

  // Keep open drawer only if that club exists in this division/season.
  if (luckOpenClub && !rawRows.some((r) => String(r.team_id) === String(luckOpenClub))) {
    luckOpenClub = null;
  }

  const wrap = el('div', 'luck');
  body.replaceChildren(wrap);

  if (rawRows.length) {
    drawLuckSeasonView(report, wrap, {
      rows: rawRows,
      placeMap,
      chances,
      shotMap,
      swingsMap,
      trend,
      hasShots,
    });
  } else {
    wrap.appendChild(isPreseason(report) ? unplayedSeason(report) : el('p', 'explore-empty', t('luck.empty')));
  }

  const across = el('section', 'luck-all');
  wrap.appendChild(across);
  drawLuckSeasons(report, across, history, trend);

  wrap.appendChild(luckHow(trend, history, hasShots));
}

function drawLuckSeasonView(report, wrap, ctx) {
  const { rows, placeMap, chances, shotMap, swingsMap, trend, hasShots } = ctx;
  const played = (report.results || []).filter((r) => r.home_goals != null).length;
  const withXg = (report.results || []).filter((r) => r.home_goals != null && r.xg).length;
  const byLuck = sortLuckRows(rows, 'luck', placeMap);
  const [lucky, unlucky] = [byLuck[0], byLuck[byLuck.length - 1]];
  const bestChances = rows.reduce((best, row) => (row.xpts > best.xpts ? row : best));
  const leader = rows.find((row) => placeMap.get(row.team_id) === 1);

  // 1. Top meta & sort bar
  const topbar = el('div', 'luck-topbar');
  const meta = el('div', 'luck-meta');
  meta.append(
    el('span', `luck-mode-pill${hasShots ? ' luck-mode-pill--shots' : ''}`, t(hasShots ? 'luck.mode.shots' : 'luck.mode.xg')),
    el('span', 'luck-meta__item', t('luck.fact.coverageValue', { n: withXg, of: played })),
    el('span', 'luck-meta__hint', t('luck.hint')),
  );
  const sortGroup = el('div', 'luck-sort');
  sortGroup.setAttribute('role', 'group');
  sortGroup.setAttribute('aria-label', t('luck.sort.luck'));

  const tableHost = el('div', 'luck-table-host');
  const renderTable = () => {
    for (const btn of sortGroup.querySelectorAll('button')) {
      btn.setAttribute('aria-pressed', String(btn.dataset.sort === luckSort));
    }
    tableHost.replaceChildren(buildLuckTable(report, ctx, renderTable));
  };

  for (const mode of ['luck', 'table', 'usual']) {
    const btn = el('button', 'luck-sort__btn', t(`luck.sort.${mode}`));
    btn.type = 'button';
    btn.dataset.sort = mode;
    btn.setAttribute('aria-pressed', String(luckSort === mode));
    btn.addEventListener('click', () => {
      if (luckSort === mode) return;
      luckSort = mode;
      renderTable();
    });
    sortGroup.appendChild(btn);
  }
  topbar.append(meta, sortGroup);
  wrap.appendChild(topbar);

  // 2. 3-Card Display Hero Strip
  const hero = el('div', 'luck-hero');
  const openClubInTable = (teamId) => {
    luckOpenClub = String(teamId);
    renderTable();
    const tr = tableHost.querySelector(`tr[data-club="${CSS.escape(String(teamId))}"]`);
    if (tr) tr.scrollIntoView({ behavior: 'smooth', block: 'center' });
  };
  const makeHeroCard = ({ label, value, tone, club, teamId, detail }) => {
    const card = el('button', 'luck-hero-card');
    card.type = 'button';
    card.append(
      el('span', 'luck-hero-card__label', label),
      el('span', `luck-hero-card__value${tone ? ` luck-hero-card__value--${tone}` : ''}`, value),
    );
    const clubRow = el('span', 'luck-hero-card__club');
    const img = el('img');
    img.src = `/logos/${teamId}.webp`;
    img.alt = '';
    img.width = 20;
    img.height = 20;
    clubRow.append(img, el('span', null, shortName(club)));
    card.append(clubRow, el('span', 'luck-hero-card__detail', detail));
    card.addEventListener('click', () => openClubInTable(teamId));
    return card;
  };
  hero.append(
    makeHeroCard({
      label: t('luck.fact.lucky'),
      value: signed(lucky.luck, 1),
      tone: 'up',
      club: lucky.team,
      teamId: lucky.team_id,
      detail: t('luck.hero.detail', { points: lucky.points, usual: num(lucky.usual, 1) }),
    }),
    makeHeroCard({
      label: t('luck.fact.unlucky'),
      value: signed(unlucky.luck, 1),
      tone: 'down',
      club: unlucky.team,
      teamId: unlucky.team_id,
      detail: t('luck.hero.detail', { points: unlucky.points, usual: num(unlucky.usual, 1) }),
    }),
    makeHeroCard({
      label: t('luck.fact.chances'),
      value: num(bestChances.xpts, 1),
      tone: null,
      club: bestChances.team,
      teamId: bestChances.team_id,
      detail: !leader || leader === bestChances
        ? t('luck.fact.chancesLead', { xpts: num(bestChances.xpts, 1) })
        : t('luck.fact.chancesBehind', { xpts: num(bestChances.xpts, 1), team: shortName(leader.team), luck: signed(leader.luck, 1) }),
    }),
  );
  wrap.appendChild(hero);

  // 3. Main Luck Table
  renderTable();
  wrap.appendChild(tableHost);

  // 4. Season Shot Highlights (Eliteserien 2020+ when swings exist)
  const topSwings = seasonTopSwings(report.results || [], swingsMap, 3);
  if (topSwings.lucky.length || topSwings.unlucky.length) {
    wrap.appendChild(buildSeasonMoments(report, topSwings));
  }
}

function buildLuckTable(report, ctx, rerender) {
  const { rows, placeMap, chances, shotMap, swingsMap, trend } = ctx;
  const sorted = sortLuckRows(rows, luckSort, placeMap);
  const maxAbs = Math.max(3, ...rows.map((r) => Math.abs(r.luck)));

  const wrap = el('div', 'luck-table-wrap');
  const table = el('table', 'luck-table');
  const thead = el('thead');
  const headRow = el('tr');

  const cols = [
    { key: 'table', label: t('luck.col.pos'), cls: 'num luck-col--pos', sort: 'table' },
    { key: 'club', label: t('luck.col.club'), cls: 'luck-col--club' },
    { key: 'm', label: t('luck.col.m'), cls: 'num luck-col--m' },
    { key: 'pts', label: t('luck.col.pts'), cls: 'num luck-col--pts' },
    { key: 'usual', label: t('luck.col.exp'), cls: 'num luck-col--exp', sort: 'usual' },
    { key: 'luck', label: t('luck.col.luck'), cls: 'num luck-col--luck', sort: 'luck' },
    { key: 'chev', label: '', cls: 'luck-col--chev' },
  ];
  for (const col of cols) {
    const th = el('th', col.cls, col.label);
    th.scope = 'col';
    if (col.sort) {
      th.dataset.sort = col.sort;
      th.tabIndex = 0;
      if (luckSort === col.sort) th.setAttribute('aria-sort', col.sort === 'table' ? 'ascending' : 'descending');
      const activate = () => {
        luckSort = col.sort;
        rerender();
      };
      th.addEventListener('click', activate);
      th.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); activate(); }
      });
    }
    headRow.appendChild(th);
  }
  thead.appendChild(headRow);
  table.appendChild(thead);

  const tbody = el('tbody');
  for (const row of sorted) {
    const isFav = typeof isFavoriteClub === 'function' && isFavoriteClub(row.team_id);
    const isOpen = String(luckOpenClub) === String(row.team_id);
    const tr = el('tr', `luck-row${isFav ? ' is-fav' : ''}${isOpen ? ' is-open' : ''}`);
    tr.dataset.club = String(row.team_id);
    tr.tabIndex = 0;
    tr.setAttribute('aria-expanded', String(isOpen));

    const pos = placeMap.get(row.team_id) ?? '';
    tr.appendChild(el('td', 'num luck-col--pos', String(pos)));

    const tdClub = el('td', 'luck-col--club');
    const clubCell = el('span', 'luck-club-cell');
    const logo = el('img');
    logo.src = `/logos/${row.team_id}.webp`;
    logo.alt = '';
    logo.width = 20;
    logo.height = 20;
    clubCell.append(logo, el('span', 'luck-club-cell__name', shortName(row.team)));
    tdClub.appendChild(clubCell);
    tr.appendChild(tdClub);

    tr.appendChild(el('td', 'num luck-col--m', String(row.matches)));
    tr.appendChild(el('td', 'num luck-col--pts', String(row.points)));

    const tdExp = el('td', 'num luck-col--exp', num(row.usual, 1));
    attachTip(tdExp, `<b>${esc(row.team)}</b><br><span class="tooltip__muted">${luckUsualText(row)}</span>`);
    tr.appendChild(tdExp);

    const tdLuck = el('td', 'num luck-col--luck');
    const divbar = el('span', 'luck-divbar');
    const track = el('span', 'luck-divbar__track');
    track.setAttribute('aria-hidden', 'true');
    track.appendChild(el('span', 'luck-divbar__zero'));
    const pct = Math.min(50, (Math.abs(row.luck) / maxAbs) * 50);
    const fill = el('span', `luck-divbar__fill ${row.luck >= 0 ? 'luck-divbar__fill--up' : 'luck-divbar__fill--down'}`);
    if (row.luck >= 0) {
      fill.style.left = '50%';
      fill.style.width = `${pct.toFixed(1)}%`;
    } else {
      fill.style.right = '50%';
      fill.style.width = `${pct.toFixed(1)}%`;
    }
    track.appendChild(fill);
    const valEl = el('span', `luck-divbar__val ${row.luck >= 0 ? 'luck-pos' : 'luck-neg'}`, signed(row.luck, 1));
    divbar.append(track, valEl);
    tdLuck.appendChild(divbar);
    tr.appendChild(tdLuck);

    const tdChev = el('td', 'luck-col--chev');
    tdChev.appendChild(el('span', 'luck-chev', '›'));
    tr.appendChild(tdChev);

    const toggle = () => {
      luckOpenClub = isOpen ? null : String(row.team_id);
      rerender();
    };
    tr.addEventListener('click', toggle);
    tr.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); }
    });
    tbody.appendChild(tr);

    if (isOpen) {
      const drawerRow = el('tr', 'luck-drawer-row');
      const td = el('td');
      td.colSpan = cols.length;
      td.appendChild(buildClubDrawer(report, row, pos, { chances, shotMap, swingsMap, trend }));
      drawerRow.appendChild(td);
      tbody.appendChild(drawerRow);
    }
  }
  table.appendChild(tbody);
  wrap.appendChild(table);
  return wrap;
}

function buildClubDrawer(report, row, pos, { chances, shotMap, swingsMap, trend }) {
  const drawer = el('div', 'luck-drawer');

  // Header
  const head = el('div', 'luck-drawer__head');
  const title = el('div', 'luck-drawer__title');
  const logo = el('img');
  logo.src = `/logos/${row.team_id}.webp`;
  logo.alt = '';
  logo.width = 24;
  logo.height = 24;
  const titleText = el('div');
  titleText.append(
    el('h4', null, row.team),
    el('span', 'luck-drawer__sub', t('luck.hero.detail', { points: row.points, usual: num(row.usual, 1) })),
  );
  title.append(logo, titleText);

  const clubBtn = el('button', 'luck-drawer__link', t('luck.drawer.clubPage'));
  clubBtn.type = 'button';
  clubBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    openTeamView(row.team_id, row.team);
  });
  head.append(title, clubBtn);
  drawer.appendChild(head);

  // Formula breakdown chips
  const eq = el('div', 'luck-eq');
  const chip = (label, value, tone = '') => {
    const c = el('span', `luck-eq__chip${tone ? ` luck-eq__chip--${tone}` : ''}`);
    c.append(el('span', 'luck-eq__label', label), el('strong', 'luck-eq__val', value));
    return c;
  };
  eq.append(
    chip(t('luck.drawer.xg'), num(row.xpts, 1)),
    el('span', 'luck-eq__op', '+'),
    chip(t('luck.drawer.finishing'), signed(row.form, 1)),
    el('span', 'luck-eq__op', '+'),
    chip(t('luck.drawer.trend'), signed(row.trendPoints, 1)),
    el('span', 'luck-eq__op', '='),
    chip(t('luck.drawer.expected'), num(row.usual, 1)),
    el('span', 'luck-eq__op', '→'),
    chip(t('luck.drawer.luck'), signed(row.luck, 1), row.luck >= 0 ? 'up' : 'down'),
  );
  drawer.appendChild(eq);

  // Match swings & shot swings
  const matchSwings = clubMatchSwings(report.results || [], row.team_id, chances, shotMap, trend, 3);
  const shotSwings = clubShotSwings(report.results || [], row.team_id, swingsMap, 3);
  const hasClubShots = shotSwings.lucky.length > 0 || shotSwings.unlucky.length > 0;

  const grid = el('div', `luck-drawer__grid${hasClubShots ? '' : ' luck-drawer__grid--single'}`);

  // Left: Biggest match swings
  const matchBox = el('div', 'luck-drawer__col');
  matchBox.appendChild(el('h5', 'luck-drawer__col-title', t('luck.drawer.matchesTitle')));
  const matchList = el('div', 'luck-item-list');
  const combinedMatches = [...matchSwings.lucky.slice(0, 2), ...matchSwings.unlucky.slice(0, 2)]
    .sort((a, b) => Math.abs(b.luck) - Math.abs(a.luck));
  if (combinedMatches.length) {
    for (const m of combinedMatches) {
      const btn = el('button', 'luck-item');
      btn.type = 'button';
      const left = el('span', 'luck-item__text');
      const venue = m.isHome ? 'H' : 'B';
      left.append(
        el('strong', null, `${shortName(m.opp)} (${m.gf}–${m.ga})`),
        el('small', null, `${formatShortDate(m.date)} · ${venue} · xG ${num(m.xgFor, 2)}–${num(m.xgAgainst, 2)}`),
      );
      const val = el('span', `luck-item__val ${m.luck >= 0 ? 'luck-pos' : 'luck-neg'}`, signed(m.luck, 1));
      btn.append(left, val);
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (typeof openMatchView === 'function') openMatchView(m.match_id, btn, 'luck');
      });
      matchList.appendChild(btn);
    }
  } else {
    matchList.appendChild(el('p', 'luck-drawer__empty', t('luck.drawer.noMatches')));
  }
  matchBox.appendChild(matchList);
  grid.appendChild(matchBox);

  // Right: Biggest shot moments (Eliteserien 2020+)
  if (hasClubShots) {
    const shotBox = el('div', 'luck-drawer__col');
    shotBox.appendChild(el('h5', 'luck-drawer__col-title', t('luck.drawer.shotsTitle')));
    const shotList = el('div', 'luck-item-list');
    const combinedShots = [...shotSwings.lucky.slice(0, 2), ...shotSwings.unlucky.slice(0, 2)]
      .sort((a, b) => Math.abs(b.swing) - Math.abs(a.swing));
    for (const s of combinedShots) {
      const btn = el('button', 'luck-item');
      btn.type = 'button';
      const left = el('span', 'luck-item__text');
      const kind = shotKindLabel(s);
      left.append(
        el('strong', null, `${s.minute}' ${kind} · ${num(s.xg, 2)} xG`),
        el('small', null, `${formatShortDate(s.date)} · ${shortName(s.opp)} (${s.gf}–${s.ga})`),
      );
      const val = el('span', `luck-item__val ${s.swing >= 0 ? 'luck-pos' : 'luck-neg'}`, signed(s.swing, 2));
      btn.append(left, val);
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (typeof openMatchView === 'function') openMatchView(s.match_id, btn, 'luck');
      });
      shotList.appendChild(btn);
    }
    shotBox.appendChild(shotList);
    grid.appendChild(shotBox);
  }

  drawer.appendChild(grid);
  return drawer;
}

function buildSeasonMoments(report, topSwings) {
  const sec = el('section', 'luck-moments');
  sec.appendChild(el('h3', 'luck-moments__title', t('luck.moments.title', { season: report.league.season })));
  const grid = el('div', 'luck-moments__grid');
  const buildCard = (titleKey, list, tone) => {
    const card = el('div', 'luck-moments__card');
    card.appendChild(el('h4', 'luck-moments__card-title', t(titleKey)));
    const rows = el('div', 'luck-item-list');
    for (const s of list) {
      const btn = el('button', 'luck-item');
      btn.type = 'button';
      const logo = el('img', 'luck-item__logo');
      logo.src = `/logos/${s.club_id}.webp`;
      logo.alt = '';
      logo.width = 20;
      logo.height = 20;
      const text = el('span', 'luck-item__text');
      text.append(
        el('strong', null, `${shortName(s.club)} · ${s.minute}' ${shotKindLabel(s)} (${num(s.xg, 2)} xG)`),
        el('small', null, `${formatShortDate(s.date)} · ${shortName(s.home)} ${s.hg}–${s.ag} ${shortName(s.away)}`),
      );
      const val = el('span', `luck-item__val ${tone === 'up' ? 'luck-pos' : 'luck-neg'}`, signed(s.swing, 2));
      btn.append(logo, text, val);
      btn.addEventListener('click', () => {
        if (typeof openMatchView === 'function') openMatchView(s.match_id, btn, 'luck');
      });
      rows.appendChild(btn);
    }
    card.appendChild(rows);
    return card;
  };
  if (topSwings.lucky.length) grid.appendChild(buildCard('luck.moments.lucky', topSwings.lucky, 'up'));
  if (topSwings.unlucky.length) grid.appendChild(buildCard('luck.moments.unlucky', topSwings.unlucky, 'down'));
  sec.appendChild(grid);
  return sec;
}

/* Collapsed methodology accordion at the bottom of the view. */
function luckHow(trend, history, hasShots = false) {
  const box = el('details', 'luck-how');
  box.open = false;
  box.appendChild(el('summary', 'luck-how__title', t('luck.how.title')));
  const steps = el('ol', 'luck-how__steps');
  const list = seasonSpan(history.counted.map((c) => c.season));
  for (const text of [
    t(hasShots ? 'luck.how.chancesShots' : 'luck.how.chances'),
    t('luck.how.form'),
    trend ? t('luck.how.trend', { list }) : t('luck.how.noTrend'),
    t('luck.how.luck'),
  ]) {
    const [lead, ...rest] = text.split('. ');
    const item = el('li');
    item.append(el('b', null, `${lead}.`), ` ${rest.join('. ')}`);
    steps.appendChild(item);
  }
  box.appendChild(steps);
  return box;
}

/* A season counts across the seasons once it is over and expected goals
   cover this share of its matches (OBOS-ligaen 2023 has 221 of 240). */
const LUCK_XG_SHARE = 0.9;
/* The luck that "lasts": clubs with this many points of luck. */
const LUCK_CARRY = 5;

/* Every counted season of one division as club seasons (the luck table at
   the final whistle, with the final place), and the seasons counted. */
function luckSeasons(reports, chances = new Map(), shotMap = null) {
  const counted = [];
  const rows = [];
  for (const report of reports) {
    const played = report.results.filter((r) => r.home_goals != null);
    const withXg = played.filter((r) => r.xg).length;
    if (report.model.matches_remaining || !played.length || withXg < LUCK_XG_SHARE * played.length) continue;
    const { season } = report.league;
    const place = new Map(report.table.map((row) => [row.team_id, row.position]));
    counted.push({ season, matches: withXg, of: played.length });
    for (const row of luckRows(report.results, chances, shotMap)) rows.push({ ...row, season, place: place.get(row.team_id) });
  }
  return { counted, rows };
}

function luckSummary(rows, carry = LUCK_CARRY) {
  const bySeason = new Map();
  for (const row of rows) bySeason.set(row.season, [...(bySeason.get(row.season) || []), row]);
  const mean = (list) => list.reduce((sum, v) => sum + v, 0) / list.length;
  const [top, middle, bottom, champions] = [[], [], [], []];
  let quarter = 0;
  for (const list of bySeason.values()) {
    const ranked = [...list].sort((a, b) => b.xpts - a.xpts);
    quarter = Math.round(ranked.length / 4);
    ranked.forEach((row, i) => {
      (i < quarter ? top : i >= ranked.length - quarter ? bottom : middle).push(row);
      if (row.place === 1) champions.push({ ...row, mostChances: i === 0 });
    });
  }
  const byLuck = [...rows].sort((a, b) => b.luck - a.luck);
  const seasons = new Map(rows.map((row) => [`${row.team_id} ${row.season}`, row]));
  const carried = rows
    .filter((row) => row.luck >= carry && seasons.has(`${row.team_id} ${row.season + 1}`))
    .map((row) => [row.luck, seasons.get(`${row.team_id} ${row.season + 1}`).luck]);
  const aboveOf = (list) => mean(list.map((row) => row.above));
  return {
    champions,
    quarter,
    top: aboveOf(top),
    topSplit: Object.fromEntries(['form', 'trendPoints', 'luck'].map((part) => [part, mean(top.map((row) => row[part]))])),
    middle: aboveOf(middle),
    bottom: aboveOf(bottom),
    luckiest: byLuck[0],
    unluckiest: byLuck[byLuck.length - 1],
    carried: carried.length ? { n: carried.length, before: mean(carried.map(([a]) => a)), after: mean(carried.map(([, b]) => b)) } : null,
  };
}

/* Seasons as a short list: a run of years as a span, "2020–2025". */
function seasonSpan(seasons) {
  const runs = [];
  for (const season of seasons) {
    const last = runs[runs.length - 1];
    if (last && season === last[1] + 1) last[1] = season;
    else runs.push([season, season]);
  }
  return runs.map(([a, b]) => (a === b ? `${a}` : `${a}–${b}`)).join(', ');
}

/* Under the season's table: every counted season of the division at once. */
function drawLuckSeasons(report, section, { counted, rows }, trend) {
  const { slug, seasons = [] } = report.league;
  section.appendChild(el('h3', 'luck-all__title', t('luck.all.title')));
  const why = t(`luck.all.why.${slug}`);
  const list = new Intl.ListFormat(localeNumber(), { type: 'conjunction' });
  const lead = t('luck.all.seasons', { n: counted.length, list: seasonSpan(counted.map((c) => c.season)), clubs: rows.length });
  if (!trend) {
    section.append(el('p', 'explore-note explore-note--lead', `${t('luck.all.empty')} ${why === `luck.all.why.${slug}` ? t('luck.all.whyAny') : why}`));
    return;
  }
  const running = seasons.find((season) => season === report.league.current_season && !counted.some((c) => c.season === season));
  section.appendChild(el('p', 'explore-note explore-note--lead', running ? `${lead} ${t('luck.all.running', { season: running })}` : lead));

  // Compact visual legend
  const shown = report.league.season;
  const hasFavInHistory = typeof isFavoriteClub === 'function' && rows.some((r) => isFavoriteClub(r.team_id));
  const legend = el('div', 'luck-legend');
  const swatch = (cls, label) => {
    const item = el('span', 'luck-legend__item');
    item.append(el('span', `luck-legend__swatch ${cls}`), document.createTextNode(label));
    return item;
  };
  if (counted.some((c) => c.season === shown)) legend.appendChild(swatch('luck-legend__swatch--shown', t('luck.legend.shown', { season: shown })));
  legend.append(
    swatch('luck-legend__swatch--earlier', t('luck.legend.earlier')),
    swatch('luck-legend__swatch--champ', t('luck.legend.champion')),
    swatch('luck-legend__swatch--trend', t('luck.legend.trend')),
  );
  if (hasFavInHistory) legend.appendChild(swatch('luck-legend__swatch--fav', t('luck.legend.fav')));
  section.appendChild(legend);

  const svg = svgEl('svg', { class: 'chart', role: 'group', 'aria-label': t('luck.all.aria') });
  section.appendChild(svg);
  const box = section.getBoundingClientRect().width || 940;
  const narrow = box < SHAPE_NARROW;
  const width = narrow ? Math.round(box) : 940;
  const height = narrow ? 290 : 360;
  const pad = { top: 22, right: 16, bottom: 34, left: 36 };
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  const reachY = Math.max(5, Math.ceil(Math.max(...rows.map((row) => Math.abs(row.gap))) / 5) * 5);
  const [loX, hiX] = [Math.floor(Math.min(...rows.map((row) => row.xpts)) / 10) * 10, Math.ceil(Math.max(...rows.map((row) => row.xpts)) / 10) * 10];
  const x = (value) => pad.left + ((value - loX) / (hiX - loX || 1)) * (width - pad.left - pad.right);
  const y = (value) => pad.top + ((reachY - value) / (2 * reachY)) * (height - pad.top - pad.bottom);
  const text = (className, content, attrs) => {
    const node = svgEl('text', { class: className, ...attrs });
    node.textContent = content;
    svg.appendChild(node);
  };
  for (let v = -reachY; v <= reachY; v += 5) {
    svg.appendChild(svgEl('line', { class: v ? 'grid-line' : 'axis-line', x1: pad.left, x2: width - pad.right, y1: y(v), y2: y(v) }));
    text('tick', signed(v, 0), { x: pad.left - 6, y: y(v) + 3.5, 'text-anchor': 'end' });
  }
  for (let v = loX; v <= hiX; v += 10) {
    svg.appendChild(svgEl('line', { class: 'grid-line', x1: x(v), x2: x(v), y1: pad.top, y2: height - pad.bottom }));
    text('tick', num(v, 0), { x: x(v), y: height - pad.bottom + 14, 'text-anchor': 'middle' });
  }
  text('axis-title', t('luck.all.x'), { x: width - pad.right, y: height - 4, 'text-anchor': 'end' });
  text('axis-title', t('luck.all.y'), { x: pad.left, y: pad.top - 8 });

  const matches = rows.reduce((sum, row) => sum + row.matches, 0) / rows.length;
  const line = (xpts) => matches * trend.a + trend.b * xpts;
  svg.appendChild(svgEl('line', { class: 'luck-all__trend', x1: x(loX), y1: y(line(loX)), x2: x(hiX), y2: y(line(hiX)) }));
  text('luck-all__trend-label', t('luck.all.trend'), { x: x(hiX) - 4, y: y(line(hiX)) - 6, 'text-anchor': 'end' });

  const finish = (row) => (row.place === 1 ? t('luck.all.champion') : t('luck.all.finished', { place: row.place }));
  const isFavRow = (row) => typeof isFavoriteClub === 'function' && isFavoriteClub(row.team_id);
  const order = [...rows].sort((a, b) => (a.place === 1) - (b.place === 1) || (isFavRow(a) - isFavRow(b)) || (a.season === shown) - (b.season === shown));
  for (const row of order) {
    const champion = row.place === 1;
    const fav = isFavRow(row);
    const cls = `luck-all__dot${row.season === shown ? ' luck-all__dot--shown' : ''}${champion ? ' luck-all__dot--champion' : ''}${fav ? ' luck-all__dot--fav' : ''}`;
    const g = svgEl('g', { class: cls, tabindex: 0, role: 'button' });
    const [cx, cy] = [x(row.xpts), y(row.gap)];
    g.appendChild(svgEl('circle', { class: 'luck-all__hit', cx, cy, r: 11 }));
    const crest = narrow ? 12 : 16;
    g.appendChild(svgEl('circle', { class: 'luck-all__mark', cx, cy, r: champion ? crest / 2 + 3 : (fav ? 5.5 : 4) }));
    if (champion) g.appendChild(svgEl('image', { href: `/logos/${row.team_id}.webp`, x: cx - crest / 2, y: cy - crest / 2, width: crest, height: crest }));
    const tip = t('luck.all.tip', { season: row.season, points: row.points, usual: num(row.usual, 1), luck: signed(row.luck, 1), finish: finish(row) });
    const tipHtml = `<b>${esc(row.team)}</b> ${tip}<br><span class="tooltip__muted">${luckUsualText(row)}</span>`;
    g.setAttribute('aria-label', `${row.team} ${tip} ${luckUsualText(row)}`);
    attachTip(g, tipHtml);
    const openOrReadout = (event) => {
      if (typeof coarsePointer !== 'undefined' && coarsePointer.matches) {
        const key = `${row.team_id}-${row.season}`;
        if (svg.dataset.selectedDot !== key) {
          event.preventDefault();
          svg.dataset.selectedDot = key;
          // The readout stands above the chart: the dot stays under the finger when it comes or grows.
          holdSpot(g, () => {
            if (!svg._readout && typeof chartReadoutBar === 'function') {
              const bar = chartReadoutBar();
              svg.before(bar.el);
              svg._readout = bar;
            }
            svg._readout?.set(tipHtml, {
              actionLabel: t('chart.openClub'),
              onAction: () => openTeamView(row.team_id, row.team),
            });
          });
          return;
        }
      }
      openTeamView(row.team_id, row.team);
    };
    g.addEventListener('click', openOrReadout);
    g.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openTeamView(row.team_id, row.team); }
    });
    svg.appendChild(g);
  }

  const partial = counted.filter((c) => c.matches < c.of);
  if (partial.length) {
    section.appendChild(el('p', 'explore-note', t('luck.all.partial', {
      list: list.format(partial.map((c) => t('luck.all.partialSeason', { season: c.season, n: c.matches, of: c.of }))),
    })));
  }

  const summary = luckSummary(rows);
  const { champions, luckiest, unluckiest, carried } = summary;
  const behind = champions.filter((c) => !c.mostChances).sort((a, b) => a.season - b.season);
  const average = (part) => signed(champions.reduce((sum, c) => sum + c[part], 0) / champions.length, 1);
  const facts = [
    {
      value: t('luck.all.fact.championsValue', { n: champions.filter((c) => c.luck > 0).length, of: champions.length }),
      label: t('luck.all.fact.champions'),
      text: `${t('luck.all.fact.championsText', { luck: average('luck'), above: average('above') })} ${behind.length
        ? t('luck.all.fact.behind', { clubs: list.format(behind.map((c) => `${shortName(c.team)} ${c.season}`)) })
        : t('luck.all.fact.allAhead')}`,
    },
    {
      value: signed(summary.top, 1),
      label: t('luck.all.fact.top', { k: summary.quarter }),
      text: t('luck.all.fact.topText', {
        k: summary.quarter,
        middle: signed(summary.middle, 1),
        bottom: signed(summary.bottom, 1),
        form: signed(summary.topSplit.form, 1),
        trend: signed(summary.topSplit.trendPoints, 1),
        luck: signed(summary.topSplit.luck, 1),
      }),
    },
    ...[['luck.all.fact.luckiest', luckiest], ['luck.all.fact.unluckiest', unluckiest]].map(([label, row]) => ({
      value: `${shortName(row.team)} ${row.season}`,
      label: t(label),
      text: t('luck.all.fact.seasonText', { points: row.points, usual: num(row.usual, 1), luck: signed(row.luck, 1), finish: finish(row) }),
    })),
  ];
  if (carried && carried.n >= 5) {
    facts.push({
      value: signed(carried.after, 1),
      label: t('luck.all.fact.next'),
      text: t('luck.all.fact.nextText', { min: LUCK_CARRY, n: carried.n, before: signed(carried.before, 1), after: signed(carried.after, 1) }),
    });
  }
  const box2 = exploreFacts(facts);
  box2.querySelector('.explore-facts__title').textContent = t('luck.all.facts');
  section.appendChild(box2);
}

if (typeof module !== 'undefined') {
  module.exports = {
    LUCK_FINISHING, LUCK_XG_SHARE, LUCK_CARRY,
    xgPoints, luckChances, luckRows, luckTrend, withTrend, luckSeasons, luckSummary, seasonSpan,
    sortLuckRows, clubMatchSwings, clubShotSwings, seasonTopSwings,
  };
}
