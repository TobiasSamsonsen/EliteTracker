/* ---------- flags: a club's country at a glance --------------------------------------------------------- */

/* Drawn here, simplified for 16 by 12 pixels, so no picture is fetched and no crest is borrowed. The keys are the
   three-letter codes football uses (ENG, GER, SUI). v: upright stripes, h: lying ones, n: a Nordic cross
   [ground, cross, inner]; `on` draws on top. A country not here shows its letters. */
const FLAGS = {
  ALB: { h: ['#d8202a'], on: '<path d="M8 2.2l1 1.3 2.6-.7-.6 2.2 1 .5-2.2 1.4.5 1.2L8.6 7.9 8 10l-.6-2.1L5.7 8.1l.5-1.2L4 5.5l1-.5-.6-2.2L7 3.5z" fill="#111"/>' },
  AND: { v: ['#10069f', '#fedd00', '#d50032'], on: '<rect x="6.8" y="4" width="2.4" height="3.6" rx=".5" fill="#c7884c"/>' },
  ARM: { h: ['#d90012', '#0033a0', '#f2a800'] },
  AUT: { h: ['#c8102e', '#fff', '#c8102e'] },
  AZE: { h: ['#00a3dd', '#ef3340', '#3f9c35'], on: '<circle cx="7.6" cy="6" r="1.6" fill="#fff"/><circle cx="8.2" cy="6" r="1.3" fill="#ef3340"/>' },
  BEL: { v: ['#111', '#fdda24', '#ef3340'] },
  BIH: { h: ['#002f6c'], on: '<path d="M5 0h8v12z" fill="#fecb00"/>' },
  BLR: { h: ['#c8313e', '#c8313e', '#4aa657'] },
  BUL: { h: ['#fff', '#00966e', '#d62612'] },
  CRO: { h: ['#e2001a', '#fff', '#171796'], on: '<path d="M6 3h4v4.5L8 9 6 7.5z" fill="#fff"/><path d="M6 3h1.3v1.5H6zM8.7 3H10v1.5H8.7zM7.3 4.5h1.4V6H7.3zM6 6h1.3v1.5H6zM8.7 6H10v1.5H8.7z" fill="#e2001a"/>' },
  CYP: { h: ['#fff'], on: '<path d="M4 6.5c1-2.5 3-2.3 4.5-3L12 2.8 10 5.5 7.5 7z" fill="#d57800"/><path d="M5 9c2 1 4 1 6 0" stroke="#4e5b31" fill="none"/>' },
  CZE: { h: ['#fff', '#d7141a'], on: '<path d="M0 0l8 6-8 6z" fill="#11457e"/>' },
  DEN: { n: ['#c8102e', '#fff'] },
  ENG: { h: ['#fff'], on: '<path d="M6.7 0h2.6v12H6.7zM0 4.7h16v2.6H0z" fill="#ce1124"/>' },
  ESP: { h: ['#aa151b', '#f1bf00', '#f1bf00', '#aa151b'], on: '<rect x="4" y="4.5" width="2" height="3" fill="#aa151b"/>' },
  EST: { h: ['#0072ce', '#111', '#fff'] },
  FIN: { n: ['#fff', '#002f6c'] },
  FRA: { v: ['#002395', '#fff', '#ed2939'] },
  FRO: { n: ['#fff', '#0065bd', '#ed2939'] },
  GEO: { h: ['#fff'], on: '<path d="M7 0h2v12H7zM0 5h16v2H0z" fill="#f00"/><path d="M3 2h1v1H3zM12 2h1v1h-1zM3 9h1v1H3zM12 9h1v1h-1z" stroke="#f00" fill="#f00"/>' },
  GER: { h: ['#111', '#d00', '#ffce00'] },
  GIB: { h: ['#fff', '#fff', '#da000c'], on: '<path d="M4 7.5V4h1.5v1.2H7V2.5h2v2.7h1.5V4H12v3.5z" fill="#da000c"/>' },
  GRE: { h: ['#0d5eaf', '#fff', '#0d5eaf', '#fff', '#0d5eaf', '#fff', '#0d5eaf', '#fff', '#0d5eaf'], on: '<path d="M0 0h6.67v6.67H0z" fill="#0d5eaf"/><path d="M2.67 0H4v6.67H2.67zM0 2.67h6.67V4H0z" fill="#fff"/>' },
  HUN: { h: ['#ce2939', '#fff', '#477050'] },
  IRL: { v: ['#169b62', '#fff', '#ff883e'] },
  ISL: { n: ['#02529c', '#fff', '#dc1e35'] },
  ISR: { h: ['#fff'], on: '<path d="M0 1.2h16v1.7H0zM0 9.1h16v1.7H0z" fill="#0038b8"/><path d="M8 3.9l1.9 3.2H6.1zM8 8.1L6.1 4.9h3.8z" stroke="#0038b8" stroke-width=".6" fill="none"/>' },
  ITA: { v: ['#009246', '#fff', '#ce2b37'] },
  KAZ: { h: ['#00abc2'], on: '<circle cx="8" cy="5" r="2.1" fill="#ffec2d"/><path d="M4.5 8c2 1.5 5 1.5 7 0" stroke="#ffec2d" fill="none"/>' },
  KOS: { h: ['#244aa5'], on: '<path d="M6 5l2.5-1.5L11 6 8.5 9.5 6.5 7.5z" fill="#d0a650"/><path d="M4 2.5h8" stroke="#fff" stroke-dasharray="1 .8"/>' },
  LIE: { h: ['#002b7f', '#ce1126'] },
  LTU: { h: ['#fdb913', '#006a44', '#c1272d'] },
  LUX: { h: ['#ef3340', '#fff', '#00a3e0'] },
  LVA: { h: ['#9d2235', '#9d2235', '#fff', '#9d2235', '#9d2235'] },
  MDA: { v: ['#0046ae', '#ffd200', '#cc092f'] },
  MKD: { h: ['#d20000'], on: '<path d="M8 6L0 0h3zM8 6l5-6h3zM8 6l8 6h-3zM8 6l-5 6H0zM7 0h2L8 6zM7 12h2L8 6zM0 5v2l8-1zM16 5v2L8 6z" fill="#ffe600"/><circle cx="8" cy="6" r="1.9" fill="#ffe600" stroke="#d20000" stroke-width=".6"/>' },
  MLT: { v: ['#fff', '#cf142b'] },
  MNE: { h: ['#d3ae3b'], on: '<path d="M1 1h14v10H1z" fill="#c40308"/><path d="M8 3l3 1-1.5 4L8 9.2 6.5 8 5 4z" fill="#d3ae3b"/>' },
  NED: { h: ['#ae1c28', '#fff', '#21468b'] },
  NOR: { n: ['#ba0c2f', '#fff', '#00205b'] },
  POL: { h: ['#fff', '#dc143c'] },
  POR: { v: ['#046a38', '#046a38', '#da291c', '#da291c', '#da291c'], on: '<circle cx="6.4" cy="6" r="2.2" fill="#ffe900"/><path d="M5.4 4.8h2v1.6l-1 1-1-1z" fill="#da291c"/>' },
  ROU: { v: ['#002b7f', '#fcd116', '#ce1126'] },
  SCO: { h: ['#005eb8'], on: '<path d="M0 0l16 12M16 0L0 12" stroke="#fff" stroke-width="2.2"/>' },
  SMR: { h: ['#fff', '#5eb6e4'] },
  SRB: { h: ['#c6363c', '#0c4076', '#fff'], on: '<path d="M4 3h3v3.5L5.5 8 4 6.5z" fill="#fff"/><path d="M4.5 3.5h2v2.7l-1 1-1-1z" fill="#c6363c"/>' },
  SUI: { h: ['#da291c'], on: '<path d="M6.9 2.5h2.2v2.4h2.4v2.2H9.1v2.4H6.9V7.1H4.5V4.9h2.4z" fill="#fff"/>' },
  SVK: { h: ['#fff', '#0b4ea2', '#ee1c25'], on: '<path d="M3 2.5h5v4.5L5.5 9.5 3 7z" fill="#fff"/><path d="M3.5 3h4v3.8L5.5 8.8l-2-2z" fill="#ee1c25"/><path d="M5.2 3.8h.7v3.4h-.7zM4.4 4.8h2.3v.6H4.4z" fill="#fff"/>' },
  SVN: { h: ['#fff', '#005da4', '#ed1c24'], on: '<path d="M3 2h3v3L4.5 6.5 3 5z" fill="#005da4" stroke="#ed1c24" stroke-width=".4"/>' },
  SWE: { n: ['#006aa7', '#fecc02'] },
  TUR: { h: ['#e30a17'], on: '<circle cx="6" cy="6" r="3" fill="#fff"/><circle cx="6.8" cy="6" r="2.4" fill="#e30a17"/><path d="M9.2 6l2.4-.8-1.5 2V4.8l1.5 2z" fill="#fff"/>' },
  UKR: { h: ['#0057b7', '#ffd700'] },
};

/* Football's codes for the countries whose own two letters differ from the first two. Those with a nation's name of their
   own (England, Scotland ...) are worded in the i18n files. */
const FLAG_REGION = {
  ALB: 'AL', AND: 'AD', ARM: 'AM', AUT: 'AT', AZE: 'AZ', BEL: 'BE', BIH: 'BA', BLR: 'BY', BUL: 'BG', CRO: 'HR', CYP: 'CY', CZE: 'CZ', DEN: 'DK', ESP: 'ES',
  EST: 'EE', FIN: 'FI', FRA: 'FR', FRO: 'FO', GEO: 'GE', GER: 'DE', GIB: 'GI', GRE: 'GR', HUN: 'HU', IRL: 'IE', ISL: 'IS', ISR: 'IL', ITA: 'IT', KAZ: 'KZ', KOS: 'XK',
  LIE: 'LI', LTU: 'LT', LUX: 'LU', LVA: 'LV', MDA: 'MD', MKD: 'MK', MLT: 'MT', MNE: 'ME', NED: 'NL', NOR: 'NO', POL: 'PL', POR: 'PT', ROU: 'RO', SMR: 'SM',
  SRB: 'RS', SUI: 'CH', SVK: 'SK', SVN: 'SI', SWE: 'SE', TUR: 'TR', UKR: 'UA',
};

function countryName(code) {
  const region = FLAG_REGION[code];
  if (!region) return ['ENG', 'SCO', 'WAL', 'NIR'].includes(code) ? t(`europe.nation.${code}`) : code;
  try { return new Intl.DisplayNames([currentLang === 'no' ? 'nb' : 'en'], { type: 'region' }).of(region); } catch { return code; }
}

function flagSvg(code) {
  const flag = FLAGS[code];
  if (!flag) return null;
  const stripes = flag.h || flag.v;
  let inside = '';
  if (stripes) {
    stripes.forEach((colour, i) => {
      const [size, at] = [(flag.h ? 12 : 16) / stripes.length, i * ((flag.h ? 12 : 16) / stripes.length)];
      inside += flag.h ? `<path d="M0 ${at}h16v${size + 0.05}H0z" fill="${colour}"/>` : `<path d="M${at} 0h${size + 0.05}v12H${at}z" fill="${colour}"/>`;
    });
  } else {
    const [ground, cross, inner] = flag.n;
    inside = `<path d="M0 0h16v12H0z" fill="${ground}"/><path d="M4 0h3v12H4zM0 4.5h16v3H0z" fill="${cross}"/>`;
    if (inner) inside += `<path d="M4.9 0h1.2v12H4.9zM0 5.4h16v1.2H0z" fill="${inner}"/>`;
  }
  return `<svg viewBox="0 0 16 12" aria-hidden="true" focusable="false">${inside}${flag.on || ''}</svg>`;
}

/* The flag, named for a screen reader and on hover; the letters where none is drawn. */
function flagEl(code) {
  const node = el('span', 'flag');
  const svg = flagSvg(code);
  const name = countryName(code);
  node.title = name;
  if (svg) {
    node.innerHTML = svg;
    node.setAttribute('role', 'img');
    node.setAttribute('aria-label', name);
  } else node.textContent = code || '';
  return node;
}

if (typeof module !== 'undefined') module.exports = { FLAGS, FLAG_REGION, flagSvg };
