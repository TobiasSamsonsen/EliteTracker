# Legitimate Interest Assessment (GDPR Art. 6(1)(f))

Accountability record (GDPR Art. 5(2)) for processing on EliteTracker that relies on legitimate interest (`Art. 6(1)(f)`). Reviewed **2026-12-21**.

> **Open follow-up (ekomloven § 3-15):** Whether client-side Umami Cloud requires a prior consent banner under Norway's revised ekomloven § 3-15 (effective 2025-01-01) and EDPB Guidelines 2/2023 is temporarily paused while the owner evaluates options (consent bar vs. server-side/Search Console only). Until resolved, the measures below minimise collection and honour GDPR Art. 21 opt-out.

## 1. Umami Cloud EU Web Analytics

- **Purpose:** Understand which pages, divisions, tools, and Predict game flows are used and detect client-side data load errors so the site can be maintained and improved.
- **Necessity & Data Minimisation (Art. 5(1)(c)):**
  - Only essential page views, load errors, navigation/tool usage, and Predict game funnel events are kept.
  - Dropped events (2026-12-21): `set_favorite_club`, `set_theme`, `set_language`, and all Season Review sub-events (`review_open`, `review_start`, `review_complete`, `review_exit`, `review_audio`, `review_interact`, `review_share`).
  - No raw IP address is stored; visits/sessions are distinguished with rotating hashes (hourly visit hash, monthly session hash) and no cookies are set.
  - `elitetracker-rewind-tracked` was moved from `sessionStorage` to in-memory only; `forgetGoogleAnalytics()` was removed.
- **Balancing Test:** Minimal impact on visitors (no advertising, no cross-site tracking, no user profiling, 6-month retention, EU data storage). Benefit is proportional for a free, non-commercial football statistics site.
- **Safeguards:**
  - GDPR Art. 21 opt-out toggle on `/personvern.html` setting `umami.disabled = '1'`, which stops `script.js` from loading at all on that browser.
  - Normal visits never write to `localStorage` for analytics.
  - Processor: **Umami Software, Inc.** (San Francisco, USA), EU data region, governed by Umami's Data Processing Agreement (`umami.is/dpa`) and EU SCCs for subprocessors.
  - **Owner action items:**
    1. Confirm acceptance of Umami's DPA in the Umami Cloud account.
    2. Delete the archived Google Analytics property `G-RCMKSGYDSJ` (GDPR Art. 5(1)(e) storage limitation).
    3. Finalise the ekomloven § 3-15 consent-banner decision.

## 2. Firebase Hosting Server Access Logs

- **Purpose:** Deliver the static site reliably, diagnose outages, and defend against abuse/DDoS.
- **Necessity:** Standard web server request logging (including IP address) cannot be avoided without losing operational security and abuse protection.
- **Balancing Test:** Expected by visitors using any website; processed by Google Ireland Limited (Finland/EU hosting; Google LLC certified under EU–US Data Privacy Framework) for a limited retention period.
- **Safeguards:** No secondary use, no marketing or profiling, disclosed in `/personvern.html`.

## 3. Predict: Aggregate Odds, Anti-Abuse, and Leaderboard History

- **Purpose:**
  1. Combine anonymous match predictions into aggregate crowd odds (shadow testing / Match View summary).
  2. Prevent abuse, impersonation, and manipulation of leaderboards and nickname reports.
  3. Preserve past seasons' total scores and ranks under player nicknames as game history.
- **Necessity:** Core fairness and integrity of the prediction game; combined averages contain no personal identifiers and cannot be used to single out a player's picks when aggregated.
- **Balancing Test:** Low impact — email is kept strictly in Firebase Auth and never displayed; players may opt out of public leaderboards (`hidden`), delete their account at any time, or object via contact email. Inactive accounts have game data purged after 24 months.
- **Safeguards:** Firestore security rules enforce per-owner reads/writes, EU (`europe-north1`, Finland) storage, and documented deletion/objection paths in `/personvern.html`.

## Review Schedule

Re-review annually or whenever a new analytics event, third-party processor, or consent mechanism changes.
