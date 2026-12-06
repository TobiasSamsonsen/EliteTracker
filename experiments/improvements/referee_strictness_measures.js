/* Which per-referee strictness measure is a stable trait of the referee? Split-half reliability across
   referees with 20+ Eliteserien matches with fouls (PROJECT_STATUS.md, "Re-test 2026-12-06: fouls per card").
   Run: node experiments/improvements/referee_strictness_measures.js . */
const path = require('path');
const root = path.resolve(process.argv[2] || '.');
const D = require(path.join(root, 'public/app/explore-referees-data.js'));
const data = require(path.join(root, 'public/data/referees.json'));
const rows = D.expandReferees(data).filter((r) => r.league === 'eliteserien' && r.referee !== 'Unknown');
const series = D.expectedCardsSeries(rows, 'eliteserien');
const cards = (r) => r.home_yellow + r.away_yellow + r.home_red + r.away_red;
const fouled = rows.filter((r) => r.home_fouls != null && r.away_fouls != null && series.has(String(r.match_id)));
const fouls = (r) => r.home_fouls + r.away_fouls;
// League cards per foul by season, for "cards against what his fouls would bring".
const bySeason = new Map();
for (const r of fouled) { const s = bySeason.get(r.season) || [0, 0]; s[0] += cards(r); s[1] += fouls(r); bySeason.set(r.season, s); }
const cpfSeason = (r) => bySeason.get(r.season)[0] / bySeason.get(r.season)[1];
const exp = (r) => { const x = series.get(String(r.match_id)); return (x.home + x.away) / x.referee; };
const measures = {
  'cards per match (raw)': (ms) => mean(ms.map(cards)),
  'cards vs card model (page verdict)': (ms) => mean(ms.map((r) => cards(r) - exp(r))),
  'fouls per card': (ms) => sum(ms.map(fouls)) / Math.max(1, sum(ms.map(cards))),
  'cards per foul': (ms) => sum(ms.map(cards)) / sum(ms.map(fouls)),
  'cards vs his fouls x league rate': (ms) => mean(ms.map((r) => cards(r) - fouls(r) * cpfSeason(r))),
  'fouls per match (whistle)': (ms) => mean(ms.map(fouls)),
  'fouls vs teams (whistle, adj.)': null,
};
// Fouls expected from the two clubs' own foul rates (leave-match-in, simple): club committed + club drawn.
const clubF = new Map(); const clubD = new Map();
const addc = (m, k, v) => { const c = m.get(k) || [0, 0]; c[0] += v; c[1] += 1; m.set(k, c); };
for (const r of fouled) { addc(clubF, r.home_id, r.home_fouls); addc(clubF, r.away_id, r.away_fouls); addc(clubD, r.home_id, r.away_fouls); addc(clubD, r.away_id, r.home_fouls); }
const lf = sum(fouled.map(fouls)) / (2 * fouled.length);
const rate = (m, k) => m.get(k)[0] / m.get(k)[1];
const expF = (r) => (rate(clubF, r.home_id) * rate(clubD, r.away_id) + rate(clubF, r.away_id) * rate(clubD, r.home_id)) / lf;
measures['fouls vs teams (whistle, adj.)'] = (ms) => mean(ms.map((r) => fouls(r) - expF(r)));
measures['cards vs card model, fouls-matches only'] = (ms) => mean(ms.map((r) => cards(r) - exp(r)));
function sum(a) { return a.reduce((s, v) => s + v, 0); }
function mean(a) { return sum(a) / a.length; }
function corr(a, b) { const ma = mean(a), mb = mean(b); let n = 0, da = 0, db = 0; a.forEach((v, i) => { n += (v - ma) * (b[i] - mb); da += (v - ma) ** 2; db += (b[i] - mb) ** 2; }); return n / Math.sqrt(da * db); }
let seed = 7; const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
const byRef = new Map();
for (const r of fouled) { const a = byRef.get(r.referee) || []; a.push(r); byRef.set(r.referee, a); }
const refs = [...byRef].filter(([, ms]) => ms.length >= 20);
console.log(`${fouled.length} Eliteserien matches with fouls, seasons ${[...bySeason.keys()].sort().join(',')}; ${refs.length} referees with 20+`);
for (const [name, fn] of Object.entries(measures)) {
  const rs = [];
  for (let it = 0; it < 400; it += 1) {
    const A = [], B = [];
    for (const [, ms] of refs) { const sh = [...ms].sort(() => rnd() - 0.5); const h = sh.length >> 1; A.push(fn(sh.slice(0, h))); B.push(fn(sh.slice(h))); }
    rs.push(corr(A, B));
  }
  const r = mean(rs);
  // Time split: earlier half against later half of each referee's matches.
  const A = [], B = [];
  for (const [, ms] of refs) { const s = [...ms].sort((x, y) => (x.date < y.date ? -1 : 1)); const h = s.length >> 1; A.push(fn(s.slice(0, h))); B.push(fn(s.slice(h))); }
  console.log(`${name.padEnd(42)} random split r=${r.toFixed(2)} (full-sample ${(2 * r / (1 + r)).toFixed(2)})   early vs late r=${corr(A, B).toFixed(2)}`);
}
// How much do whistle rate and booking rate go together across referees?
const full = refs.map(([, ms]) => [measures['fouls per match (whistle)'](ms), measures['cards per foul'](ms), measures['cards vs card model (page verdict)'](ms)]);
console.log('across referees: corr(fouls/match, cards/foul) =', corr(full.map((x) => x[0]), full.map((x) => x[1])).toFixed(2),
  '; corr(fouls/match, cards vs model) =', corr(full.map((x) => x[0]), full.map((x) => x[2])).toFixed(2));
// Bootstrap over referees: the gap in split-half r between cards per foul and the page's measure.
{
  const fA = measures['cards per foul'], fB = measures['cards vs card model (page verdict)'];
  const halves = refs.map(([, ms]) => { const s = [...ms].sort(() => rnd() - 0.5); const h = s.length >> 1; return [s.slice(0, h), s.slice(h)]; });
  const vals = halves.map(([a, b]) => [fA(a), fA(b), fB(a), fB(b)]);
  const gaps = [];
  for (let it = 0; it < 4000; it += 1) {
    const pick = vals.map(() => vals[Math.floor(rnd() * vals.length)]);
    gaps.push(corr(pick.map((v) => v[0]), pick.map((v) => v[1])) - corr(pick.map((v) => v[2]), pick.map((v) => v[3])));
  }
  gaps.sort((a, b) => a - b);
  console.log(`gap (cards/foul - page) one split: ${(corr(vals.map(v=>v[0]),vals.map(v=>v[1]))-corr(vals.map(v=>v[2]),vals.map(v=>v[3]))).toFixed(2)}, 95% bootstrap ${gaps[100].toFixed(2)} to ${gaps[3900].toFixed(2)}`);
}
