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
    const filters = { club: 'all', pos: 'all', minMins: 450, query: '', sort: 'composite', desc: true };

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

    const minSwitch = el('div', 'switch players-switch');
    for (const [val, lbl] of [[0, t('players.mins.all')], [450, '450+'], [900, '900+']]) {
      const b = el('button', '', lbl);
      b.type = 'button';
      b.setAttribute('aria-pressed', String(filters.minMins === val));
      b.addEventListener('click', () => {
        filters.minMins = val;
        for (const o of minSwitch.children) o.setAttribute('aria-pressed', String(o === b));
        draw();
      });
      minSwitch.appendChild(b);
    }

    bar.append(search, clubSel, posSwitch, minSwitch);
    const tableWrap = el('div', 'table-wrap players-table-wrap');
    wrap.append(bar, tableWrap);
    body.replaceChildren(wrap);

    const cols = [
      { key: 'composite', label: t('players.col.impact'), fmt: (v) => (v == null ? '–' : `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)}`) },
      { key: 'rating', label: t('players.col.rating'), fmt: (v) => (v == null ? '–' : Number(v).toFixed(2)) },
      { key: 'vaep', label: 'VAEP', fmt: (v) => (v == null ? '–' : `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)}`) },
      { key: 'vaep90', label: 'VAEP/90', fmt: (v) => (v == null ? '–' : `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)}`) },
      { key: 'xt90', label: 'xT/90', fmt: (v) => (v == null ? '–' : Number(v).toFixed(2)) },
      { key: 'goals', label: t('players.col.goals'), fmt: (v) => String(v ?? 0) },
      { key: 'assists', label: t('players.col.assists'), fmt: (v) => String(v ?? 0) },
      { key: 'xg', label: 'xG', fmt: (v) => (v == null ? '–' : Number(v).toFixed(2)) },
      { key: 'mins', label: t('players.col.mins'), fmt: (v) => String(v ?? 0) },
    ];

    function draw() {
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
      for (const c of cols) {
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
        const nameTd = el('td', 'players-name', p.name);
        if (p.is_gk) nameTd.appendChild(el('span', 'players-gk-tag', 'GK'));
        tr.appendChild(nameTd);

        const clubTd = el('td', 'players-club');
        const clubBtn = el('button', 'players-club-btn');
        clubBtn.type = 'button';
        const img = document.createElement('img');
        img.src = `/logos/${p.team_id}.webp`;
        img.alt = '';
        img.width = 18;
        img.height = 18;
        clubBtn.append(img, document.createTextNode(clubName(p.team_id)));
        clubBtn.addEventListener('click', () => openTeamView(p.team_id, teamNames.get(String(p.team_id)) || p.team_id));
        clubTd.appendChild(clubBtn);
        tr.appendChild(clubTd);

        for (const c of cols) {
          tr.appendChild(el('td', `num${c.key === filters.sort ? ' is-sorted' : ''}`, c.fmt(p[c.key])));
        }
        tbody.appendChild(tr);
      });
      tbl.appendChild(tbody);
      tableWrap.replaceChildren(shown.length ? tbl : el('p', 'explore-empty', t('players.noMatches')));
    }

    draw();
  });
}
