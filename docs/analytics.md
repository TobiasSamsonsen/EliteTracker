# Analytics

Code: `public/app/gestures-analytics.js` (`pageView()`, `track()`).

## Umami Cloud (cookie-free, Art. 21 opt-out)

> **Pending review (2026-12-21):** Whether client-side Umami Cloud requires a prior consent banner under ekomloven § 3-15 (effective 2025-01-01) and EDPB Guidelines 2/2023 is temporarily paused while the owner evaluates options. See [privacy-lia.md](privacy-lia.md) for the Art. 6(1)(f) assessment and action items.

- Website `EliteTracker` in Umami Cloud, EU region, Hobby plan (free: 100K events a
  month, 6 months' retention). Website ID in `UMAMI_ID`.
- Loaded on `elitetracker.no` only, unless `umami.disabled` is `'1'` in `localStorage`.
  It sets no cookies. Raw IP addresses are not stored; Umami separates visits and
  sessions with rotating hashes (hourly visit hash, monthly session hash).
- `data-auto-track="false"`: page views come from `pageView()`, once per page, with
  the query kept and `?asof=` and `?intern=` dropped. A route page is its path (`/klubb/viking/`,
  `/utforsk/hva-om/`, `/predict/`, `/obos-ligaen/`): the query holds only what the path
  cannot (season, lock, compare, ...). Before the December 2026 deploy the same pages
  also carried `?view=team&team=Viking` and the like; add both forms when comparing
  across it. Match pages changed id in the same deploy (fotmob's number to our hash).
- Events: kept `track(name, params)` calls (`load_error`, `match_open`, `referee_open`,
  `predict_open`, `select_team_tab`, `share`, `compare_clubs`, `rewind`, `play_animation`,
  `grid_mode`, `set_table_view`, the Europe events (below), and Predict events `sign_up`, `predict_pick`, `predict_table`,
  `league_create`, `league_join`, `link_google`), and `search_open` and `search_open_result` (`type`: the kind of result,
  never what was typed), each with `view` added.
- Rewind deduplication uses an in-memory boolean (`rewindTrackedOnce` in
  `public/app/rewind-backdrop.js`), not `sessionStorage`.
- Opt-out and owner's visits: `/personvern.html` includes a GDPR Art. 21 toggle that
  sets/clears `umami.disabled` in `localStorage`. Visiting any page with `?intern=1`
  sets `umami.disabled = '1'` (`?intern=0` clears it). Normal visits never write to
  `localStorage` for analytics. When `umami.disabled === '1'`, `loadUmami()`, `pageView()`,
  and `track()` return early so `script.js` is not loaded at all.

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

## Europa

- `europe_open` with `from`: which door into `/europa/` was used (`overview` the card's heading, `overview_club` a club
  in it, `club` the club page, `nav`). A landing from a search is a page view only.
- `select_europe` (`comp`) and `select_europe_tab` (`comp`, `tab`): the competition and the tab picked there.
- `select_ratings` (`view` `clubs` or `leagues`, `sort` `mean`, `top` or `best`): a choice on the page of Europe's clubs and leagues (`/utforsk/europas-klubber/`).
- `europe_match_open` with `from`: the view a European match was opened from.
- A new event here goes in the list on `/personvern.html`, in both languages, in the same change.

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
code, the consent bar, its texts, and `forgetGoogleAnalytics()` (removed 2026-12-21)
are gone. Delete the archived GA property itself in Google Analytics to satisfy
storage limitation (GDPR Art. 5(1)(e)).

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
  - `match_open` (`{ from }`) in `public/app/match.js`, `compare_clubs` swap/venue tracking in `compare.js` & `app.js`, and `set_favorite_club` (`{ club }`) in `helpers.js` (`set_favorite_club`, `set_theme`, and `set_language` were removed on 2026-12-21 for data minimisation).

## Check-in, 2026-12-30 (Umami & Search Console)

- **Search Console, 28 days (1 to 28 December):** 62 clicks, 3,270 impressions, 1.9 % CTR, position 9.8 (16 / 522 / 17.1 on
  6 December). Top queries: "hvem rykker opp fra obos ligaen" (3 clicks, 400 impressions), "dommeroppsett eliteserien"
  (3, 34), "terminliste obos ligaen 2027" (2, 4): the fixture lists are found within days of going out.
- **Indexing (25 December):** 73 indexed, 4 not, none needs action: `/i18n/` 404, `http://` and `/?league=obosligaen`
  redirects, `/klubb/haugesund/` (indexed since).
- **Done:** the sitemap sent again (last read 28 December, before `/europa/` existed) and indexing asked for `/europa/`,
  which was unknown to Google. "Validate fix" started for the Events report's missing `location` and `startDate`
  (16 items on 8 match pages crawled 28 December; fixed in 105f42b, checked live). Its other rows are optional fields;
  `endDate`, `offers` and `image` are still left out.
- **Umami, 30 days:** 293 visitors, 328 visits, 539 views, 81 % bounce, 18 s. 54 % are from the United States, against 42 %
  Norway, while Google's readers are looking for Norwegian football: some of the total is probably crawlers.

## Fixture lists, 2026-12-31 deploy

Before (Search Console, 2 to 29 December; the lists were first shown on the 27th): 18 clicks, 383 impressions, 4.7 % CTR,
position 6.4, over 31 pages. OBOS-ligaen 6 clicks and 60 impressions at 5.4, Eliteserien 0 and 35 at 9.7, Rosenborg 2 and 49,
Bodø/Glimt 3 and 31. Readers type "terminliste obos 2027" (3 clicks, 28 impressions) or a club with "terminliste" or
"kamper"; "rosenborg kamper 2027", "rbk kamper 2027" and "bodø glimt kamper 2027" were shown at about 5 and never clicked.
"Kampoppsett" had one impression. Umami, 7 days to 31 December: 80 visitors, 81 % of the referred ones from google.com, and
six of the ten most visited pages are fixture lists.

Changes on `/terminliste/`, `/terminliste/obos-ligaen/` and `/terminliste/<club>/`: titles cut from 73 letters to about 60 and
with "kamper" in them ("Terminliste Eliteserien 2027: kamper og odds"), descriptions with the number of matches and the
next one or, before the season, when it starts ("når begynner obos ligaen 2027"), dates as `<time>`, link texts that name
the round or the season, and breadcrumb data without the `?league=` address. Addresses and H1 unchanged. No event data on
the lists: Google wants it on the match's own page, where it is. Compare in 2-4 weeks: the clicks on "<club> kamper 2027".

## The whole site, 2026-12-31

Before (Search Console, 2 to 29 December): 80 clicks, 3,700 impressions, 2.2 % CTR, position 9.4. 1,720 pages indexed (73 on
25 December), 10 crawled but not indexed; the Events report has no errors left. Too little traffic for Core Web Vitals.

| Pages | Clicks | Impressions | CTR | Position |
| --- | --- | --- | --- | --- |
| `/utforsk/dommere/` | 25 | 416 | 6.0 % | 5.8 |
| `/terminliste/...` | 18 | 383 | 4.7 % | 6.4 |
| `/dommer/<name>/` | 12 | 1,060 | 1.1 % | 7.9 |
| `/obos-ligaen/` | 10 | 723 | 1.4 % | 13.6 |
| `/utforsk/nedrykkskvalik/` | 5 | 423 | 1.2 % | 8.6 |
| `/` | 4 | 114 | 3.5 % | 13.2 |
| `/klubb/<club>/` | 3 | 397 | 0.8 % | 12.7 |
| `/kamp/...` | 1 | 55 | 1.8 % | 8.5 |
| `/model.html` | 0 | 62 | 0 % | 6.6 |
| `/tabell/` | 0 | 56 | 0 % | 16.5 |

- "hvem rykker opp fra obos ligaen" had 400 impressions at 7.0 and 3 clicks, shared by `/obos-ligaen/` and `/utforsk/nedrykkskvalik/`;
  with "til", "ned fra" and "rykket opp" over 500. The season was over and both pages still offered chances.
- Referees are searched by name ("hagenes dommer" 77 at 9.7, "higraff dommer" 69 at 10.4, "mohammad usman aslam" 60 at 7.2).
- "obos ligaen odds" and "obosligaen odds": 129 impressions at 37 and 45, no clicks. "eliteserien odds": 32 at 18.7.
- Umami, 30 days: 308 visitors, 80 % bounce, 24 s; 51 % from the United States, so some are probably crawlers.

Changes:
- A season that is over is told as it went, in the description and the page's own HTML: who went up and down, the play-off, the
  champion, a club's place and its next match (`_moves`, `_playoff_result`, `_podium`, `_club_copy` in `pages.py`). Until then the
  chances, as before. This turns round "no final results" in search copy (4 December); the question titles stay.
- Titles: "Tabell, odds og kvalik" for OBOS-ligaen, "odds, tabell og prognose" for the front page, and the words readers use for the
  tools ("Tabellkalkulator", "xG-tabell", "Restprogram", "Tabelltips"). The tools' have few impressions behind them. None over 65 letters.
- Match pages keep their own title and description once the app has started: it had put the division's one description on all 1,440.
- A match page names its referee with a link, and a referee's page links to the latest 20 matches and has the seasons in a table;
  the Dommere page links to every referee it lists. Referee and match pages have an H1. Event data names the match's picture.
- The sitemap's date counts the play-offs.
- OBOS-ligaen's overview opens with the division itself, who went up and down, and the European clubs come after it. On Eliteserien
  they still come first between seasons.
- OBOS-ligaen has a table page and a matches page, `/tabell/obos-ligaen/` and `/kamper/obos-ligaen/`. The old
  `?league=obosligaen` addresses open the same view and take the new address.
- Nine Explore tools had a heading and a line in their HTML (about 20 words). Each now has the figures its tool is about
  (`tool_figures.py`): 56 to 270 words.

Compare in 2-4 weeks: "hvem rykker opp fra obos ligaen", the `/dommer/` pages' position, CTR on `/klubb/`, impressions on the two new
OBOS-ligaen pages, and on `/utforsk/` outside the referees and the play-off.

## Europe and the pages that were missing, 2027-01-02

An audit of every page the build writes (1,196) found no dead links, no doubled titles or descriptions and a canonical, one H1
and structured data on all the route pages. What it found missing, and the changes:

- `/utforsk/dommere/`, the page with the most clicks, lost its list of referees at New Year (17 words left): it listed those with a
  match this season. It now keeps the last refereed season's until the new one has a match.
- The three competitions were one address, `/europa/`. Each has its own now, with the table, the coming round with odds and the
  last round's results (about 800 to 1,200 words). `?comp=` addresses lead there.
- The Norwegian clubs' European matches (50 this season) have a page each, in search as "<club>–<club>, <date>: odds og form", with
  event data where the ground is known. Before, they had no address a search engine could read.
- Raufoss and Åsane went down in 2026 and their indexed pages became 404. They have their history now, and so have the three others
  with five or more seasons since 2015: Mjøndalen, Ull/Kisa and Levanger.
- `/utforsk/europas-klubber/`: a shorter title, a description with the three best clubs and the best Norwegian one's place, and a
  table of the Norwegian clubs' places in Europe. The 850 or so foreign clubs get no page each: nothing to fill one with.
- `/kontakt.html` and `/personvern.html` are in the sitemap, with a canonical.

The sitemap goes from 1,193 to 1,253 addresses. Compare in 2-4 weeks: impressions on `/europa/...`, and the clicks on `/utforsk/dommere/`.

## Sesongoppsummering (Season Review)

Removed on 2026-12-21 for data minimisation (GDPR Art. 5(1)(c)): `review_open`, `review_start`, `review_complete`, `review_exit`, `review_audio`, `review_interact`, and `review_share`.
