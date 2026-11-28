# Analytics

Code: `public/app/gestures-analytics.js` (`pageView()`, `track()`, consent).

## Umami Cloud (cookieless, no consent)

- Website `EliteTracker` in Umami Cloud, EU region, Hobby plan (free: 100K events a
  month, 6 months' retention). Website ID in `UMAMI_ID`.
- Loaded on `elitetracker.no` only, for every reader: it sets no cookie and stores
  nothing in the browser, so ekomloven § 3-15 does not ask for consent.
- `data-auto-track="false"`: page views come from `pageView()`, once per page, with
  the query kept (each `?view=` is its own page) and `?asof=` dropped.
- Events: every `track(name, params)` call, with `view` added.
- The owner's visits: `?intern=1` sets `umami.disabled`, Umami's own off switch.

**Why a hosted third-party script** (AGENTS.md, "Dependencies Need a Case"): GA needs
consent, so it only saw readers who said yes, a small share of a small audience.
A cookieless counter sees everyone. Writing our own would mean a server and a
database to run; Umami Cloud is free at this size. Cost: one deferred script
(about 2 KB) from cloud.umami.is, an account to keep, and a 6-month history.

## Google Analytics (consent only, being phased out)

GA4 stream `G-RCMKSGYDSJ`, loaded only after a yes in the consent bar. It runs beside
Umami from 2026-11-29 for a comparison period; then GA, the consent bar and its
re-consent rule (`CONSENT_TERMS_FROM`) are removed, and `personvern.html` updated.
