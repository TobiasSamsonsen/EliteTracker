/* ---------- Explore: attack against defence ------------------------------ */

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
