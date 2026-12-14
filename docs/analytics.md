# Analytics

Code: `public/app/gestures-analytics.js` (`pageView()`, `track()`).

## Umami Cloud (cookieless, no consent)

- Website `EliteTracker` in Umami Cloud, EU region, Hobby plan (free: 100K events a
  month, 6 months' retention). Website ID in `UMAMI_ID`.
- Loaded on `elitetracker.no` only, for every reader: it sets no cookie and stores
  nothing in the browser, so ekomloven § 3-15 does not ask for consent.
- `data-auto-track="false"`: page views come from `pageView()`, once per page, with
  the query kept and `?asof=` dropped. A route page is its path (`/klubb/viking/`,
  `/utforsk/hva-om/`, `/predict/`, `/obos-ligaen/`): the query holds only what the path
  cannot (season, lock, compare, ...). Before the December 2026 deploy the same pages
  also carried `?view=team&team=Viking` and the like; add both forms when comparing
  across it. Match pages changed id in the same deploy (fotmob's number to our hash).
- Events: every `track(name, params)` call, with `view` added.
- The owner's visits: `?intern=1` sets `umami.disabled`, Umami's own off switch; `?intern=` itself is left out of the tracked address.

**Why a hosted third-party script** (AGENTS.md, "Dependencies Need a Case"): GA needs
consent, so it only saw readers who said yes, a small share of a small audience.
A cookieless counter sees everyone. Writing our own would mean a server and a
database to run; Umami Cloud is free at this size. Cost: one deferred script
(about 2 KB) from cloud.umami.is, an account to keep, and a 6-month history.

## Predict funnel

- `predict_open` with `from`: which door into the game was used (`overview`, `overview_offseason`,
  `matches`, `match_who`, `match_crowd`, `club`, `nav`, `mobilebar`, `footer`). Set by `openPredict()` in
  `app.js`; every way into the game from the site goes through it. `match_who` is the Match View's
  "Uenig med modellen?" button.
- `sign_up` (method `anonymous`): a first tip, which makes the account (`predict.js`).
- `predict_pick`: every save of picks.

## Dommere

- `referee_open` with `from`: a referee's page (`/dommer/<navn>/`, referees with 10+ Eliteserien matches)
  opened from `/utforsk/dommere/` (`appointment`, `list`, `scatter`, `feisty`) or from the Match View's
  referee name (`match`), or from another referee's page, a dot in its strip of every referee (`referee_peers`).
  The page is a page view of its own as well; the event says where it came from.
  (Replaced `referee_profile`, the in-list profile, on 2026-12-06.)
- Returning players are not something a cookieless counter can see. The hourly job counts them instead:
  `data/predict/engagement.json` has, per round, how many tipped, how many for the first time and how
  many had tipped the division's previous round (counts only; the hashed ids behind them stay in
  `meta/sync`, which nobody can read).

## Google Analytics (removed 2026-11-29)

GA4 stream `G-RCMKSGYDSJ` ran behind a consent bar from 2026-10 to 2026-11-29. The
code, the consent bar and its texts are gone; `forgetGoogleAnalytics()` deletes the
`_ga` cookies and the stored consent answer in returning readers' browsers. The GA
property itself is kept as an archive until the owner deletes it.

## SEO baseline, 2026-12-04 deploy

Changes: OBOS-ligaen title leads with "odds", `/?league=obosligaen` redirects to
`/obos-ligaen/`, search titles for `/utforsk/dommere/` and `/utforsk/nedrykkskvalik/`,
WebSite `alternateName`. Indexing requested for those pages and `/` the same day.

Before (Search Console):
- OBOS query cluster, 28 days: about 160 impressions, 0 clicks; "odds" queries at
  position 45-50, the bare league name about 16.
- `/?league=obosligaen` 361 impressions at 26.9 vs `/obos-ligaen/` 21 at 34.5 (90 days).
- `/utforsk/dommere/`: 63 impressions at 5.7, 0 clicks (90 days).
- Site, 90 days: 17 clicks, 647 impressions, position 19.5.
- Non-indexed rows: `/i18n/` 404 (guessed folder), `http://elitetracker.no/` redirect,
  `/?view=grid` alternate canonical. None needs action.

Compare 2-4 weeks on: Performance > Compare, page `/obos-ligaen/`, query containing "obos".
If the "odds" queries are still past 30, the next lever is OBOS text and internal links.

## Dommere redo, 2026-12-06

Changes on `/utforsk/dommere/`: appointments for the coming round first (the last round between
rounds), a referee list with a profile behind each row and a search box ("Aktive 2026" by default), the
league's card level, style map, seasons and card-heaviest matches below; the appointments and the
season's referees in the page's `<noscript>` list; a new meta description naming "dommeroppsett"
(`explore.referees.desc`). Title, H1 and address unchanged. This overlaps the 2026-12-04 window above.

Before:
- Search Console, 28 days: 5 clicks, 89 impressions, position 5.4. "dommeroppsett eliteserien" 2 clicks
  at 6.6, "dommere eliteserien 2026" 1 click at 3.6.
- Umami, 30 days (data from 2026-11-28): 9 visitors, all from Google, 82 % bounce, 22 s a visit.

Compare in 2-4 weeks, with `referee_open` events and the `/dommer/` pages' views beside the bounce rate
(the in-list profile became a page per referee the same day, before release). Off season the appointments
block shows the last round of 2026, and nothing once 2027 has started but has no refereed result yet.

## Check-in, 2026-12-06 (Umami & Search Console)

- **Umami Cloud (live since 2026-11-28, 30d):** 40 visitors, 45 visits, 98 views, 64 % bounce (67 % in last 7d), 23 s avg visit duration (up from 14 s early baseline). Top pages: `/` (40 views, 50 % bounce, 22 s), `/utforsk/dommere/` (20 views, 69 % bounce, 42 s — down from 82 % / 22 s), `/predict/` (5 views, 75 % bounce, 14 s), `/klubb/*` (21 views across 9 clubs), `/dommer/*` (4 views on day 1). 82 % `google.com`, 57 % mobile.
- **Search Console (through 2026-12-04):** 90d: 23 clicks, 738 impressions, 3.1 % CTR, pos 18.4 (up from 17 clicks / 647 imp / pos 19.5). 28d: 16 clicks, 522 impressions, pos 17.1. Indexing (30 Nov): 44 indexed, 3 benign not-indexed.
- **Tracked events & routes added (2026-12-06):**
  - Clean static routes `/tabell/`, `/kamper/`, `/sammenlign/` (`pages.py` `VIEWS`, `app.js` `VIEW_SLUGS`) so Table, Matches, and Compare split out of `/` in Umami and have dedicated search entry pages.
  - `match_open` (`{ from }`) in `public/app/match.js`, `compare_clubs` swap/venue tracking in `compare.js` & `app.js`, and `set_favorite_club` (`{ club }`) in `helpers.js`.

## Sesongoppsummering (Season Review)

- `review_open` (`public/app/overview.js`): `{ from, league, club? }` from the Overview banner (`overview_banner` or `overview_club`).
- `review_start` (`public/app/review.js`): `{ mode, league, season, club? }` when a league or club story starts.
- `review_complete`: `{ mode, league, season, total_slides, club? }` once when reaching the finale slide.
- `review_exit`: `{ mode, league, season, slide, slide_index, total_slides, pct, club? }` when exiting before reaching the finale.
- `review_audio`: `{ on, mode, league, slide }` when toggling background music.
- `review_interact`: `{ widget, league, value?, mode? }` for `league_switch`, `scratch_reveal`, `player_tab`, and `mountain_tab`.
- `review_share`: `{ action, mode, league, variant?, format?, club? }` for finale `share`, `download`, and `copy_link`.
