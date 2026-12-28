/* ---------- answers: the race the followed club's season is about ------ */

/* The Overview's card for the followed club leads with one figure: its chance in the race its season is
   about, or what it has settled (clubStanding). Read from a report (and the report before the last round,
   `overviewBefore`), with no drawing here, so the tests read it. */

/* A chance this close to one is settled, to zero gone. */
const ANSWER_SETTLED = 0.9995;
/* A club's title chance leads its sentence from here up, before its closest race. */
const ANSWER_TITLE = 0.1;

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

/* How a club stands: its race's chance (`was` before the last round, `bad` when a rise is bad news), or in
   words (`text`) once the race is settled or there is none to follow. */
function clubStanding(row, report, before = null) {
  if (!row?.position_probabilities) return null;
  const slug = report.league.slug;
  const race = clubRace(row, report);
  if (!race) {
    const place = row.position_probabilities.indexOf(Math.max(...row.position_probabilities)) + 1;
    return { text: t('answer.club.place', { pos: num(place) }) };
  }
  if (race.chance > ANSWER_SETTLED) return { text: clubSettled(race.band, slug) };
  const was = isPreseason(report) ? null : rowIn(before, row);
  return {
    band: race.band,
    chance: race.chance,
    was: was ? bandChance(was, race.band, slug) : null,
    bad: race.band.tone === 'relegation',
    race: answerBandWord(race.band, slug),
  };
}

if (typeof module !== 'undefined') {
  module.exports = { clubStanding, clubRace };
}
