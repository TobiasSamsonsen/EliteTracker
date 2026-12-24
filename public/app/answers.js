/* ---------- answers: how the followed club stands, in a sentence ------ */

/* The Overview's card for the followed club says in words what its season is about, with what the last
   round did to it (clubAnswer). No other view opens on a sentence: it would only repeat what stands
   below it. The functions build plain text from a report (and the report before the last round,
   `overviewBefore`), so the tests read them; `answerNode` draws it: `main` in full ink, `more` muted. */

/* A chance this close to one is settled, to zero gone. */
const ANSWER_SETTLED = 0.9995;
/* A club's title chance leads its sentence from here up, before its closest race. */
const ANSWER_TITLE = 0.1;

function answerMove(now, before) {
  if (now == null || before == null) return '';
  const points = Math.round((now - before) * 100);
  if (!points) return '';
  return t(points > 0 ? 'answer.up' : 'answer.down', { n: num(Math.abs(points)) });
}

/* The race that heads a division: the title in Eliteserien, promotion in OBOS-ligaen. */
function answerTopBand(report) {
  const tone = report.league.slug === 'obosligaen' ? 'top' : 'champion';
  return report.league.bands.find((band) => band.tone === tone) || null;
}
const answerDownBand = (report) => report.league.bands.find((band) => band.tone === 'relegation') || null;

/* What a band is called inside a sentence. */
function answerBandWord(band, slug) {
  if (band.tone === 'champion') return t('answer.band.title');
  if (band.tone === 'relegation') return t('answer.band.down');
  if (band.tone === 'top' && slug === 'obosligaen') return t('answer.band.up');
  return bandEdgeName(band);
}

/* The race a club's season is about: the title from ANSWER_TITLE up, else its most open race. */
function clubRace(row, report) {
  const slug = report.league.slug;
  const races = report.league.bands
    .filter((band) => band.tone !== 'playoff' && !(slug === 'obosligaen' && band.tone === 'champion'))
    .map((band) => ({ band, chance: bandChance(row, band, slug) }));
  const title = races.find(({ band }) => band.tone === 'champion');
  if (title && title.chance >= ANSWER_TITLE) return title;
  return races.filter(({ chance }) => chance >= 0.02).sort((a, b) => Math.abs(a.chance - 0.5) - Math.abs(b.chance - 0.5))[0] || null;
}

/* What a club has settled, by the race's tone. */
function clubSettled(band, slug) {
  if (band.tone === 'relegation') return t('answer.club.relegated');
  const won = band.tone === 'champion' ? 'title' : band.tone === 'top' && slug === 'obosligaen' ? 'up' : null;
  return t('answer.club.settled', { race: won ? t(`answer.won.${won}`) : bandEdgeName(band) });
}

/* A club's answer. It stands under the club's name, so it does not say it. */
function clubAnswer(row, report, before = null) {
  if (!row?.position_probabilities) return null;
  const slug = report.league.slug;
  if (report.model.matches_remaining === 0) {
    const change = Math.round(row.rating_change || 0);
    const inBand = (band) => band && row.position >= band.first && row.position <= band.last;
    const fate = inBand(answerDownBand(report)) ? t('answer.fate.down')
      : slug === 'obosligaen' && inBand(answerTopBand(report)) ? t('answer.fate.up') : '';
    return {
      main: t(row.position === 1 ? 'answer.club.won' : 'answer.club.done', { pos: num(row.position), points: num(row.points), league: report.league.name, fate }),
      more: change ? t(change > 0 ? 'answer.club.rose' : 'answer.club.fell', { n: num(Math.abs(change)) }) : '',
    };
  }
  const race = clubRace(row, report);
  const was = race && !isPreseason(report) ? rowIn(before, row) : null;
  const [low, high] = row.points_range || [];
  const points = low != null && low !== high ? t('answer.club.range', { low: num(low), high: num(high) })
    : t('answer.club.points', { points: num(row.expected_points) });
  if (!race) {
    const place = row.position_probabilities.indexOf(Math.max(...row.position_probabilities)) + 1;
    return { main: t('answer.club.place', { pos: num(place) }), more: points };
  }
  return {
    main: race.chance > ANSWER_SETTLED ? clubSettled(race.band, slug)
      : t(race.band.tone === 'relegation' ? 'answer.club.risk' : 'answer.club.race', {
        p: pct(race.chance, 0), race: answerBandWord(race.band, slug),
        move: was ? answerMove(race.chance, bandChance(was, race.band, slug)) : '',
      }),
    more: points,
  };
}

function answerNode(answer, className = '') {
  if (!answer) return null;
  const node = el('p', `answer ${className}`.trim());
  node.appendChild(el('b', 'answer__main', answer.main));
  if (answer.more) node.append(' ', el('span', 'answer__more', answer.more));
  return node;
}

if (typeof module !== 'undefined') {
  module.exports = { clubAnswer, clubRace };
}
