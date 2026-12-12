/* ---------- explore: Eliteserien player impact leaderboard ---------- */

let playersExploreToken = 0;

function renderExplorePlayers(report, body) {
  const season = Number(report?.league?.season);
  const isEliteserien = report?.league?.slug === 'eliteserien';
  if (!isEliteserien || season < 2025 || typeof fetchSeasonPlayers !== 'function') {
    body.replaceChildren(el('p', 'explore-empty', t('players.unavailable')));
    return;
  }

  const token = ++playersExploreToken;
  body.replaceChildren(el('p', 'explore-empty', t('match.loading')));

  fetchSeasonPlayers(season).then((doc) => {
    if (token !== playersExploreToken || state.activeView !== 'explore' || state.exploreItem !== 'players') return;
    const allPlayers = doc?.players || [];
    if (!allPlayers.length) {
      body.replaceChildren(el('p', 'explore-empty', t('players.unavailable')));
      return;
    }

    const wrap = el('div', 'players-explore');
    const presetClub = state.playersClub && allPlayers.some((p) => String(p.team_id) === state.playersClub) ? state.playersClub : 'all';
    state.playersClub = null;
    const filters = { club: presetClub, pos: 'all', minMins: 450, query: '', sort: 'rating', desc: true, view: 'impact' };
    for (const p of allPlayers) Object.assign(p, playerDerivedStats(p));
    const hasExt = allPlayers.some((p) => p.ext);

    const teamNames = new Map();
    for (const r of report.table || []) teamNames.set(String(r.team_id), r.team);
    const clubName = (tid) => {
      const raw = teamNames.get(String(tid)) || String(tid);
      return typeof shortName === 'function' ? shortName(raw) : raw;
    };

    const bar = el('div', 'players-controls');
    const search = document.createElement('input');
    search.type = 'search';
    search.className = 'players-search';
    search.placeholder = t('players.search');
    search.addEventListener('input', () => { filters.query = search.value.trim().toLowerCase(); draw(); });

    const clubSel = document.createElement('select');
    clubSel.className = 'players-select';
    clubSel.setAttribute('aria-label', t('players.club'));
    clubSel.appendChild(new Option(t('players.allClubs'), 'all'));
    const clubIds = [...new Set(allPlayers.map((p) => String(p.team_id)))].sort((a, b) => clubName(a).localeCompare(clubName(b)));
    for (const cid of clubIds) clubSel.appendChild(new Option(clubName(cid), cid));
    clubSel.value = filters.club;
    clubSel.addEventListener('change', () => { filters.club = clubSel.value; draw(); });

    const posSwitch = el('div', 'switch players-switch');
    for (const [val, lbl] of [['all', t('players.pos.all')], ['out', t('players.pos.outfield')], ['gk', t('players.pos.gk')]]) {
      const b = el('button', '', lbl);
      b.type = 'button';
      b.setAttribute('aria-pressed', String(filters.pos === val));
      b.addEventListener('click', () => {
        filters.pos = val;
        for (const o of posSwitch.children) o.setAttribute('aria-pressed', String(o === b));
        draw();
      });
      posSwitch.appendChild(b);
    }

    const minSel = document.createElement('select');
    minSel.className = 'players-select';
    minSel.setAttribute('aria-label', t('players.mins.label'));
    for (const [val, lbl] of [[0, t('players.mins.all')], [450, t('players.mins.n', { n: 450 })], [900, t('players.mins.n', { n: 900 })]]) {
      minSel.appendChild(new Option(lbl, String(val)));
    }
    minSel.value = String(filters.minMins);
    minSel.addEventListener('change', () => { filters.minMins = Number(minSel.value); draw(); });

    const viewSwitch = el('div', 'switch players-switch players-views');
    viewSwitch.setAttribute('role', 'group');
    viewSwitch.setAttribute('aria-label', t('players.views'));
    const viewKeys = hasExt ? ['impact', 'attack', 'passing', 'defence', 'discipline', 'keeping'] : [];
    for (const val of viewKeys) {
      const b = el('button', '', t(`players.view.${val}`));
      b.type = 'button';
      b.setAttribute('aria-pressed', String(filters.view === val));
      b.addEventListener('click', () => {
        filters.view = val;
        for (const o of viewSwitch.children) o.setAttribute('aria-pressed', String(o === b));
        const first = viewCols[val][0];
        filters.sort = first.key;
        filters.desc = !first.asc;
        if (val === 'keeping' && filters.pos !== 'gk') posSwitch.children[2].click();
        else if (val !== 'keeping' && val !== 'impact' && filters.pos === 'gk') posSwitch.children[1].click();
        else draw();
      });
      viewSwitch.appendChild(b);
    }

    // Search on its own line; club, minutes and position on one row; the stat views as a strip.
    const selects = el('div', 'players-controls__row');
    selects.append(clubSel, minSel);
    bar.append(search, selects, posSwitch);
    const tableWrap = el('div', 'table-wrap players-table-wrap');
    wrap.append(bar);
    if (viewKeys.length) wrap.appendChild(viewSwitch);
    wrap.appendChild(tableWrap);
    body.replaceChildren(wrap);

    const f2 = (v) => (v == null ? '–' : Number(v).toFixed(2));
    const f1 = (v) => (v == null ? '–' : Number(v).toFixed(1));
    const fpct = (v) => (v == null ? '–' : `${Math.round(v)} %`);
    const fint = (v) => (v == null ? '–' : String(v));
    const viewCols = {
      attack: [
        { key: 'kp90', label: t('players.col.kp90'), fmt: f2 },
        { key: 'sh90', label: t('players.col.sh90'), fmt: f2 },
        { key: 'drb90', label: t('players.col.drb90'), fmt: f2 },
        { key: 'box90', label: t('players.col.box90'), fmt: f1 },
        { key: 'goals', label: t('players.col.goals'), fmt: fint },
        { key: 'xg', label: 'xG', fmt: f2 },
        { key: 'assists', label: t('players.col.assists'), fmt: fint },
        { key: 'xa', label: 'xA', fmt: f2 },
        { key: 'mins', label: t('players.col.mins'), fmt: fint },
      ],
      passing: [
        { key: 'pasPct', label: t('players.col.pasPct'), fmt: fpct },
        { key: 'kp90', label: t('players.col.kp90'), fmt: f2 },
        { key: 'ft90', label: t('players.col.ft90'), fmt: f1 },
        { key: 'lbPct', label: t('players.col.lbPct'), fmt: fpct },
        { key: 'mins', label: t('players.col.mins'), fmt: fint },
      ],
      defence: [
        { key: 'tkl90', label: t('players.col.tkl90'), fmt: f2 },
        { key: 'int90', label: t('players.col.int90'), fmt: f2 },
        { key: 'rec90', label: t('players.col.rec90'), fmt: f2 },
        { key: 'duelPct', label: t('players.col.duelPct'), fmt: fpct },
        { key: 'aerPct', label: t('players.col.aerPct'), fmt: fpct },
        { key: 'mins', label: t('players.col.mins'), fmt: fint },
      ],
      discipline: [
        { key: 'yc', label: t('players.col.yc'), fmt: fint },
        { key: 'rc', label: t('players.col.rc'), fmt: fint },
        { key: 'fls', label: t('players.col.fls'), fmt: fint },
        { key: 'fld', label: t('players.col.fld'), fmt: fint },
        { key: 'capt', label: t('players.col.capt'), fmt: fint },
        { key: 'mins', label: t('players.col.mins'), fmt: fint },
      ],
      keeping: [
        { key: 'gpr', label: t('players.col.gpr'), fmt: (v) => (v == null ? '–' : `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)}`) },
        { key: 'savePct', label: t('players.col.savePct'), fmt: fpct },
        { key: 'sav90', label: t('players.col.sav90'), fmt: f2 },
        { key: 'pasPct', label: t('players.col.pasPct'), fmt: fpct },
        { key: 'mins', label: t('players.col.mins'), fmt: fint },
      ],
    };
    // The default view: what fans read first. Average match rating as a pill, then goals, assists, minutes.
    const ratingPill = (v) => {
      if (v == null) return '–';
      return el('span', `lineup-row__rating players-rating ${lineupRatingClass(v)}`, Number(v).toFixed(1));
    };
    const cols = [
      { key: 'rating', label: t('players.col.rating'), fmt: ratingPill },
      { key: 'goals', label: t('players.col.goals'), fmt: (v) => String(v ?? 0) },
      { key: 'assists', label: t('players.col.assists'), fmt: (v) => String(v ?? 0) },
      { key: 'mins', label: t('players.col.mins'), fmt: (v) => String(v ?? 0) },
    ];
    viewCols.impact = cols;

    function draw() {
      const activeCols = viewCols[filters.view] || cols;
      const shown = allPlayers
        .filter((p) => {
          if (filters.club !== 'all' && String(p.team_id) !== filters.club) return false;
          if (filters.pos === 'gk' && !p.is_gk) return false;
          if (filters.pos === 'out' && p.is_gk) return false;
          if ((p.mins || 0) < filters.minMins) return false;
          if (filters.query && !String(p.name || '').toLowerCase().includes(filters.query)) return false;
          return true;
        })
        .sort((a, b) => {
          const av = a[filters.sort] ?? -999;
          const bv = b[filters.sort] ?? -999;
          return filters.desc ? bv - av : av - bv;
        })
        .slice(0, 100);

      const tbl = el('table', 'players-table');
      const thead = el('thead');
      const hr = el('tr');
      hr.append(el('th', 'num', '#'), el('th', '', t('players.col.player')), el('th', '', t('players.col.club')));
      for (const c of activeCols) {
        const th = el('th', `num is-sortable${filters.sort === c.key ? ' is-sorted' : ''}`);
        const btn = el('button', 'players-sort-btn', `${c.label}${filters.sort === c.key ? (filters.desc ? ' ↓' : ' ↑') : ''}`);
        btn.type = 'button';
        btn.addEventListener('click', () => {
          if (filters.sort === c.key) filters.desc = !filters.desc;
          else { filters.sort = c.key; filters.desc = true; }
          draw();
        });
        th.appendChild(btn);
        hr.appendChild(th);
      }
      thead.appendChild(hr);
      tbl.appendChild(thead);

      const tbody = el('tbody');
      shown.forEach((p, idx) => {
        const tr = el('tr');
        tr.appendChild(el('td', 'num players-rank', String(idx + 1)));
        const nameTd = el('td', 'players-name');
        // Phones show the club as a crest beside the name; wider screens keep the club column.
        const crest = document.createElement('img');
        crest.className = 'players-name-crest';
        crest.src = `/logos/${p.team_id}.webp`;
        crest.alt = '';
        crest.width = 16;
        crest.height = 16;
        nameTd.appendChild(crest);
        const nameBtn = el('button', 'players-name-btn', p.name);
        nameBtn.type = 'button';
        nameBtn.addEventListener('click', () => openPlayerSeasonModal(p, allPlayers, { clubName: clubName(p.team_id) }));
        nameTd.appendChild(nameBtn);
        if (p.is_gk) nameTd.appendChild(el('span', 'players-gk-tag', 'GK'));
        if (p.nat && p.nat !== 'NOR') nameTd.appendChild(el('span', 'players-nat', p.nat));
        tr.appendChild(nameTd);

        const clubTd = el('td', 'players-club');
        const clubBtn = el('button', 'players-club-btn');
        clubBtn.type = 'button';
        const img = document.createElement('img');
        img.src = `/logos/${p.team_id}.webp`;
        img.alt = '';
        img.width = 18;
        img.height = 18;
        clubBtn.append(img, el('span', 'players-club-name', clubName(p.team_id)));
        clubBtn.title = clubName(p.team_id);
        clubBtn.addEventListener('click', () => openTeamView(p.team_id, teamNames.get(String(p.team_id)) || p.team_id));
        clubTd.appendChild(clubBtn);
        tr.appendChild(clubTd);

        for (const c of activeCols) {
          const v = c.fmt(p[c.key]);
          const td = el('td', `num${c.key === filters.sort ? ' is-sorted' : ''}`);
          if (v instanceof Node) td.appendChild(v); else td.textContent = v;
          tr.appendChild(td);
        }
        tbody.appendChild(tr);
      });
      tbl.appendChild(tbody);
      tableWrap.replaceChildren(shown.length ? tbl : el('p', 'explore-empty', t('players.noMatches')));
    }

    draw();
  });
}
