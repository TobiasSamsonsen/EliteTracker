/* Pure data helpers, slide builders and formatting for Season Review ("Wrapped").
   Every top-level identifier is prefixed with review / REVIEW_ to avoid clashes
   across EliteTracker's classic browser scripts. */

const REVIEW_FALLBACK_ACCENT = '#1f5eff';
const REVIEW_GOLD_ACCENT = '#f5c518';
const REVIEW_CYAN_ACCENT = '#22d3ee';
const REVIEW_RED_ACCENT = '#ff3b46';
const REVIEW_GREEN_ACCENT = '#10b981';
const REVIEW_VIOLET_ACCENT = '#a855f7';

const REVIEW_ARCHETYPE_ICONS = {
  pressing: 'bolt',
  possession: 'target',
  direct: 'rocket',
  threat: 'flame',
  xg_thief: 'sparkle',
  unlucky: 'compass',
  fortress: 'shield',
  rollercoaster: 'flame',
  entertainers: 'sparkle',
  wall: 'shield',
  steady: 'compass',
};

function reviewHexToRgb(hex) {
  const clean = String(hex || '').replace('#', '').trim();
  if (!/^[0-9a-f]{6}$/i.test(clean)) return { r: 31, g: 94, b: 255 };
  return {
    r: parseInt(clean.slice(0, 2), 16),
    g: parseInt(clean.slice(2, 4), 16),
    b: parseInt(clean.slice(4, 6), 16),
  };
}

function reviewReadableAccent(hex) {
  const { r, g, b } = reviewHexToRgb(hex);
  const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  if (lum > 0.86) return '#e8be3a';
  if (lum < 0.14) return '#4f86ff';
  return hex;
}

function reviewContrastInk(hex) {
  const { r, g, b } = reviewHexToRgb(hex);
  const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  return lum > 0.52 ? '#08101f' : '#ffffff';
}

function reviewAccentColor(teamId) {
  if (!teamId) return REVIEW_FALLBACK_ACCENT;
  const raw = typeof clubAccent === 'function' ? clubAccent(teamId) : null;
  return reviewReadableAccent(raw || REVIEW_FALLBACK_ACCENT);
}

/* Convert raw excitement score (0..1) into EliteTracker's calibrated 1..10 scale. */
function reviewExcitementScale(raw) {
  if (raw == null || Number.isNaN(Number(raw))) return null;
  const n = Number(raw);
  if (typeof excitementRating === 'function') return excitementRating(n, 'post');
  if (n > 1.5) return Math.min(10, Math.max(1, n));
  const u = Math.max(0, (n - 0.32) / 0.32);
  return Math.min(9.9, Math.max(4.0, 6.0 + 3.95 * (1 - Math.exp(-1.55 * u)) / (1 - Math.exp(-1.55))));
}

/* Decimal point everywhere (AGENTS.md): '0.26', '69.2 %'.
   Thousands: space in Norwegian for 5+ digits ('50 000', none at 4 digits),
   comma in English ('50,000'). */
function reviewFormatNum(value, decimals = 0, lang = 'no') {
  if (value == null || Number.isNaN(Number(value))) return '–';
  const n = Number(value);
  const neg = n < 0;
  const fixed = Math.abs(n).toFixed(decimals);
  const [intPart, fracPart] = fixed.split('.');
  let grouped = intPart;
  if (lang === 'en' && intPart.length >= 4) {
    grouped = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  } else if (lang !== 'en' && intPart.length >= 5) {
    grouped = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  }
  const body = fracPart !== undefined ? `${grouped}.${fracPart}` : grouped;
  return neg ? `−${body}` : body;
}

function reviewFormatSigned(value, decimals = 1, lang = 'no') {
  if (value == null || Number.isNaN(Number(value))) return '–';
  const n = Number(value);
  if (n > 0) return `+${reviewFormatNum(n, decimals, lang)}`;
  return reviewFormatNum(n, decimals, lang);
}

function reviewFormatPct(prob, decimals = 1, lang = 'no') {
  if (prob == null || Number.isNaN(Number(prob))) return '–';
  const suffix = lang === 'en' ? '%' : ' %';
  return `${reviewFormatNum(Number(prob) * 100, decimals, lang)}${suffix}`;
}

function reviewReadPredictSummary() {
  try {
    if (typeof sessionStorage === 'undefined') return null;
    const raw = sessionStorage.getItem('predict.card');
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return null;
    if (parsed.at && Date.now() - Number(parsed.at) > 24 * 60 * 60 * 1000) return null;
    const score = parsed.total ?? parsed.score ?? parsed.points ?? parsed.last?.score ?? null;
    const rank = parsed.rank ?? parsed.position ?? null;
    const rounds = parsed.rounds ?? parsed.played ?? null;
    if (score == null && rank == null && !parsed.nick) return null;
    return {
      nick: parsed.nick || null,
      score: score != null ? Number(score) : null,
      rank: rank != null ? Number(rank) : null,
      rounds: rounds != null ? Number(rounds) : null,
    };
  } catch {
    return null;
  }
}

function reviewBuildLeagueSlides(leagueData, predictSummary = null) {
  if (!leagueData || !leagueData.meta) return [];
  const slides = [];
  const champAccent = leagueData.champion ? reviewAccentColor(leagueData.champion.team_id) : REVIEW_GOLD_ACCENT;

  slides.push({ id: 'opener', type: 'opener', world: 'midnight', durationMs: 4500, interactive: false, accent: REVIEW_FALLBACK_ACCENT, data: leagueData });

  if (leagueData.totals) {
    slides.push({ id: 'intro', type: 'intro', world: 'cobalt', durationMs: 9000, interactive: false, accent: '#fde047', data: leagueData.totals });
  }
  if (leagueData.eras?.length) {
    slides.push({ id: 'eras', type: 'eras', world: 'paper', surface: 'light', durationMs: 9000, interactive: false, accent: '#1f5eff', data: leagueData.eras });
  }
  if (leagueData.overachievers?.quiz_choices?.length >= 2) {
    slides.push({ id: 'quiz_odds', type: 'quiz_odds', world: 'teal', durationMs: 0, interactive: true, accent: '#2dd4bf', data: leagueData.overachievers });
  }
  if (leagueData.mountain?.layers?.length || leagueData.title_race?.series?.length >= 2) {
    slides.push({ id: 'season_mountain', type: 'season_mountain', world: 'midnight', durationMs: 0, interactive: true, accent: REVIEW_CYAN_ACCENT, data: leagueData.title_race });
  }
  if (leagueData.title_race?.series?.length >= 2) {
    slides.push({ id: 'title_race', type: 'title_race', world: 'midnight', durationMs: 0, interactive: true, accent: REVIEW_GOLD_ACCENT, data: leagueData.title_race });
  }
  if (leagueData.champion) {
    slides.push({ id: 'champion', type: 'champion', world: 'gold', durationMs: 10800, interactive: false, accent: champAccent, data: leagueData.champion });
  }
  if (leagueData.streaks) {
    slides.push({ id: 'streaks', type: 'streaks', world: 'midnight', durationMs: 9000, interactive: false, accent: REVIEW_CYAN_ACCENT, data: leagueData.streaks });
  }
  if (leagueData.movers?.riser && leagueData.movers?.faller) {
    slides.push({ id: 'movers', type: 'movers', world: 'midnight', durationMs: 9000, interactive: false, accent: REVIEW_GREEN_ACCENT, data: { ...leagueData.movers, upset: leagueData.drama?.upset || null } });
  }
  if (leagueData.luck?.table?.top?.length) {
    slides.push({ id: 'luck_table', type: 'luck_table', world: 'paper', surface: 'light', durationMs: 0, interactive: true, accent: REVIEW_GREEN_ACCENT, data: leagueData.luck.table });
  }
  if (leagueData.luck?.heist) {
    slides.push({ id: 'luck_heist', type: 'luck_heist', world: 'crimson', durationMs: 0, interactive: true, accent: REVIEW_RED_ACCENT, data: leagueData.luck });
  }
  if (leagueData.drama?.wildest) {
    slides.push({ id: 'match_replay', type: 'match_replay', world: 'crimson', durationMs: 0, interactive: true, accent: REVIEW_RED_ACCENT, data: leagueData.drama });
  }
  if (leagueData.styles?.awards?.length) {
    slides.push({ id: 'styles', type: 'styles', world: 'pitch', durationMs: 0, interactive: true, accent: REVIEW_GREEN_ACCENT, data: leagueData.styles });
  }
  if (leagueData.players?.mvp_quiz?.length >= 2) {
    slides.push({ id: 'quiz_mvp', type: 'quiz_mvp', world: 'holo', durationMs: 0, interactive: true, accent: REVIEW_VIOLET_ACCENT, data: leagueData.players });
  }
  if (leagueData.players?.awards?.length) {
    slides.push({ id: 'players', type: 'players', world: 'holo', durationMs: 0, interactive: true, accent: REVIEW_GOLD_ACCENT, data: leagueData.players });
  }
  if (leagueData.referees?.strictest) {
    slides.push({ id: 'referees', type: 'referees', world: 'cardyellow', surface: 'light', durationMs: 8500, interactive: false, accent: '#dc2626', data: leagueData.referees });
  }
  if (leagueData.bottom?.relegated?.length) {
    slides.push({ id: 'bottom', type: 'bottom', world: 'crimson', durationMs: 8500, interactive: false, accent: REVIEW_RED_ACCENT, data: leagueData.bottom });
  }
  slides.push({ id: 'predict', type: 'predict', world: 'midnight', durationMs: 0, interactive: true, accent: REVIEW_FALLBACK_ACCENT, data: predictSummary });
  slides.push({ id: 'finale', type: 'finale', world: 'gold', durationMs: 0, interactive: true, accent: champAccent, data: leagueData });

  return slides;
}

function reviewBuildClubSlides(leagueData, teamId) {
  const club = leagueData?.clubs?.[String(teamId)];
  if (!club) return [];
  const accent = reviewAccentColor(club.team_id);
  const slides = [];

  slides.push({ id: 'club_intro', type: 'club_intro', world: 'club', durationMs: 9200, interactive: false, accent, data: club });
  slides.push({ id: 'club_archetype', type: 'club_archetype', world: 'club', durationMs: 9600, interactive: false, accent, data: club });
  if (club.eras?.length) {
    slides.push({ id: 'club_eras', type: 'club_eras', world: 'paper', surface: 'light', durationMs: 8500, interactive: false, accent, data: club });
  }
  if (club.quiz_choices?.length >= 2) {
    slides.push({ id: 'club_quiz', type: 'club_quiz', world: 'club', durationMs: 0, interactive: true, accent, data: club });
  }
  if (club.trajectory?.length >= 2) {
    slides.push({ id: 'club_mountain', type: 'club_mountain', world: 'midnight', durationMs: 0, interactive: true, accent, data: club });
  }
  if (club.radar?.length === 5) {
    slides.push({ id: 'club_radar', type: 'club_radar', world: 'pitch', durationMs: 0, interactive: true, accent, data: club });
  }
  if (club.best_win || club.worst_robbery || club.wildest_match) {
    slides.push({ id: 'club_highs_lows', type: 'club_highs_lows', world: 'crimson', durationMs: 8500, interactive: false, accent, data: club });
  }
  if (club.top_players?.length) {
    slides.push({ id: 'club_players', type: 'club_players', world: 'holo', durationMs: 0, interactive: true, accent, data: club });
  }
  if (club.luck) {
    slides.push({ id: 'club_luck', type: 'club_luck', world: 'club', durationMs: 8500, interactive: false, accent, data: club });
  }
  slides.push({ id: 'club_finale', type: 'club_finale', world: 'club', durationMs: 0, interactive: true, accent, data: club });

  return slides;
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {
    REVIEW_FALLBACK_ACCENT,
    REVIEW_ARCHETYPE_ICONS,
    reviewHexToRgb,
    reviewReadableAccent,
    reviewContrastInk,
    reviewAccentColor,
    reviewExcitementScale,
    reviewFormatNum,
    reviewFormatSigned,
    reviewFormatPct,
    reviewReadPredictSummary,
    reviewBuildLeagueSlides,
    reviewBuildClubSlides,
  };
}
