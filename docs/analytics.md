# Analytics

Code: `public/app/gestures-analytics.js` (`pageView()`, `track()`).

## Umami Cloud (cookieless, no consent)

- Website `EliteTracker` in Umami Cloud, EU region, Hobby plan (free: 100K events a
  month, 6 months' retention). Website ID in `UMAMI_ID`.
- Loaded on `elitetracker.no` only, for every reader: it sets no cookie and stores
  nothing in the browser, so ekomloven § 3-15 does not ask for consent.
- `data-auto-track="false"`: page views come from `pageView()`, once per page, with
  the query kept (each `?view=` is its own page) and `?asof=` dropped.
- Events: every `track(name, params)` call, with `view` added.
- The owner's visits: `?intern=1` sets `umami.disabled`, Umami's own off switch; `?intern=` itself is left out of the tracked address.

**Why a hosted third-party script** (AGENTS.md, "Dependencies Need a Case"): GA needs
consent, so it only saw readers who said yes, a small share of a small audience.
A cookieless counter sees everyone. Writing our own would mean a server and a
database to run; Umami Cloud is free at this size. Cost: one deferred script
(about 2 KB) from cloud.umami.is, an account to keep, and a 6-month history.

## Google Analytics (removed 2026-11-29)

GA4 stream `G-RCMKSGYDSJ` ran behind a consent bar from 2026-10 to 2026-11-29. The
code, the consent bar and its texts are gone; `forgetGoogleAnalytics()` deletes the
`_ga` cookies and the stored consent answer in returning readers' browsers. The GA
property itself is kept as an archive until the owner deletes it.
