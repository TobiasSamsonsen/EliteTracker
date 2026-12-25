/* ---------- season rewind ------------------------------------------
   The slider moves the entire page, not just one panel: the server rebuilds
   the report from only the results known on the chosen day, so the grid, the
   table, the ratings and the fixtures all agree with each other. */

function matchdays(report) {
  return report.league.matchdays || [];
}

/* A rewound payload carries only the matchdays played by the day it
   was built for, so a range read from it shrinks as you rewind and
   the slider could no longer slide forward. The live report -- the
   one boot and the season picker load, which never carries an asof --
   spans the whole season; keep its matchdays per league (the divisions
   play on different days) and read the slider's range from those. */
let liveMatchdays = {};

function rememberLiveMatchdays(reports) {
  liveMatchdays = {};
  for (const [league, report] of Object.entries(reports)) {
    const days = matchdays(report);
    // The pre-season view goes first: the prediction before a ball was
    // kicked (dated the day before either division's first match).
    const preseason = report.league.preseason;
    liveMatchdays[league] = preseason && days.length
      ? [{ date: preseason, matches_played: 0, preseason: true }, ...days]
      : days;
  }
}

/* The pre-season stop has no matchday to name, so it reads as what it is. */
function dayLabel(day) {
  return day.preseason ? t('timeline.preseason') : whenDate(day.date);
}

function dayText(day, key) {
  return day.preseason ? t('timeline.preseason') : t(key, { when: whenDate(day.date) });
}

function dayShort(day) {
  return day.preseason ? t('mountain.preseason') : formatDate(day.date);
}

function liveMatchdaysFor(league) {
  return liveMatchdays[league] || [];
}

/* Where the slider sits in the live matchdays: at live, on the last
   one; rewound, on the last matchday on or before the date -- the
   divisions play on different days, so the date may not be one of
   this league's own. A range that has not loaded yet has no index,
   which leaves the slider hidden. */
function matchdayIndex(days, asof) {
  if (!days.length) return null;
  if (!asof) return days.length - 1;
  return Math.max(0, days.findLastIndex((day) => day.date <= asof));
}

function renderTimeline(report) {
  const panel = $('#timeline');
  const days = liveMatchdaysFor(state.league);
  const range = $('#timeline-range');

  // A season with nothing played has nothing to rewind through.
  panel.hidden = days.length < 2;
  if (panel.hidden) return;

  if (Number(range.max) !== days.length - 1) {
    range.max = String(days.length - 1);
    range.step = '1';
  }

  const index = matchdayIndex(days, state.asof);
  range.value = String(index);

  const day = days[index];
  const live = !state.asof || index === days.length - 1;
  panel.classList.toggle('is-past', !live);
  // Folded away on the current season, where the live page is what most
  // come for; open on a past one, which is mostly visited to look back
  // through. Decided when the season changes, then left to the reader.
  const season = report.league.season;
  if (state.timelineSeason !== season) {
    state.timelineSeason = season;
    setTimelineOpen(season !== report.league.current_season);
  }
  // A rewound page always shows its slider, so the way back stays in reach.
  if (!live) setTimelineOpen(true);
  $('#timeline-now').hidden = live;

  range.setAttribute('aria-valuetext', live ? t('timeline.scrubLive') : dayLabel(day));
  const total = report.model.matches_played + report.model.matches_remaining;
  $('#timeline-when').textContent = live ? t('timeline.liveCount', { n: day.matches_played })
    : day.preseason ? t('timeline.preseason')
      : t('timeline.asOf', { when: whenDate(day.date), n: day.matches_played, total });

  $('#timeline-back').disabled = index <= 0;
  $('#timeline-forward').disabled = index >= days.length - 1;

  const scale = $('#timeline-scale');
  scale.replaceChildren();
  const first = new Date(`${days[0].date}T12:00:00Z`);
  const last = new Date(`${days[days.length - 1].date}T12:00:00Z`);
  const month = (d) => dateText(d, { month: 'short', year: 'numeric' });
  scale.appendChild(el('span', '', month(first)));
  scale.appendChild(el('span', '', t('timeline.matchdays', { n: days.filter((day) => !day.preseason).length })));
  scale.appendChild(el('span', '', month(last)));
}

/* The rewind panel shows only when its button in the card's heading has
   opened it (or the season, or a rewound page, has: renderTimeline). */
function setTimelineOpen(open) {
  $('#timeline').classList.toggle('is-open', open);
  $('#timeline-toggle').setAttribute('aria-expanded', String(open));
}

/* The rewind lives in the open view's card: the panel under its heading,
   its button among the heading's tools. Hidden, both, on a view that does
   not follow it or a season with nothing to rewind through. */
function placeTimeline(shown) {
  const timeline = $('#timeline');
  const toggle = $('#timeline-toggle');
  const head = document.querySelector(`[data-section="${state.activeView}"] .panel > .panel__head`);
  const tools = head?.querySelector('.panel__tools');
  if (shown && tools) {
    // Before the heading's share button, which stays last.
    if (toggle.parentElement !== tools) tools.insertBefore(toggle, tools.querySelector(':scope > .share-btn'));
    if (timeline.previousElementSibling !== head) head.after(timeline);
  }
  timeline.hidden = !(shown && tools);
  toggle.hidden = timeline.hidden;
}

/* Dragging fires continuously; only the value you settle on is worth a fetch. */
function onTimelineInput(event) {
  const days = liveMatchdaysFor(state.league);
  const index = Number(event.target.value);
  const day = days[index];
  if (!day) return;

  // If animating, scrub within prefetched data instead of fetching
  if (anim.playing) {
    anim.matchdayIndex = index;
    anim.lastTick = performance.now();
    animFrame(0);
    $('#timeline-when').textContent = dayText(day, 'timeline.paused');
    $(`#${animView()}-anim-when`).textContent = dayShort(day);
    return;
  }

  const live = index === days.length - 1;
  event.target.setAttribute('aria-valuetext', live ? t('timeline.scrubLive') : dayLabel(day));
  $('#timeline-when').textContent = live ? t('timeline.scrubLive') : dayText(day, 'timeline.scrubAsOf');
  $('#timeline').classList.toggle('is-past', !live);
  const nowBtn = $('#timeline-now');
  if (nowBtn) nowBtn.hidden = live;
  const backBtn = $('#timeline-back');
  const fwdBtn = $('#timeline-forward');
  if (backBtn) backBtn.disabled = index <= 0;
  if (fwdBtn) fwdBtn.disabled = live;

  clearTimeout(state.rewindTimer);
  state.rewindTimer = setTimeout(() => rewindTo(live ? null : day.date), 220);
}

/* Rewinds and season loads share one counter: only the latest request may
   paint. Without it a slow response for an earlier date (or the previous
   season) could land after a newer one and leave the page showing data the
   slider no longer points at. */
let latestLoad = 0;
// The date last asked for, which is ahead of state.asof while a fetch is out.
let requestedAsof = null;
let seasonLoading = false;

let rewindTrackedOnce = false;
function rewindTracked() {
  if (rewindTrackedOnce) return true;
  rewindTrackedOnce = true;
  return false;
}

async function rewindTo(asof) {
  // A new season's timeline replaces this one; the slider waits for it.
  if (seasonLoading || asof === requestedAsof) return;
  requestedAsof = asof;
  // The reader's own rewinds; boot replaying a shared ?asof= link is not one.
  // Once per session: GA should count readers who rewind, not slider steps.
  if (booted && !rewindTracked()) track('rewind', { asof: asof || 'live' });
  const token = ++latestLoad; // retires any rewind still in flight
  const season = state.season;
  const content = $('#content');
  content.classList.add('is-rewinding');
  content.setAttribute('aria-busy', 'true');
  try {
    const response = await fetch(reportUrl(season, asof));
    if (!response.ok) throw new Error(`server returned ${response.status}`);
    const reports = applyShortNames(await response.json());
    if (token !== latestLoad) return;
    state.reports = reports;
    state.asof = asof;
    render();
  } catch (error) {
    if (token !== latestLoad) return;
    requestedAsof = state.asof; // so the same date can be tried again
    $('#timeline-when').textContent = t('status.couldNotRewind', { error: error.message });
  } finally {
    if (token === latestLoad) {
      content.classList.remove('is-rewinding');
      content.removeAttribute('aria-busy');
    }
  }
}

if (typeof module !== 'undefined') {
  module.exports = { matchdayIndex };
}
