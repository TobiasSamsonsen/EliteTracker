# Handoff: the Explore views still on branches

Most of the Explore views the owner kept are on the site. Two are not, and
three more are stored as code only. The owner decides what each one needs next.

## The branches

```
main                    the site
├─ explore/stakes       stakes calendar: not released, on the owner's computer only
├─ explore/h2h          the league-wide head-to-head grid: not released, on the owner's computer only
│                       (head to head between two clubs shipped in Compare clubs, f73c54f)
└─ explore/later        the lift, rating river and scorelines: stored code, not wired in; also on GitHub
```

Released, and their branches deleted (2026-12-25): the shared groundwork
(`explore/base`), model accuracy (with the calibration and the scorecard), the
luck table, the race lines (rebuilt on the round layers the season mountain
uses) and the run-in heatmap.

## Releasing a view

`explore/stakes` and `explore/h2h` are one commit each on `explore/base` from
2026-10-16, before the frontend was split into modules. They touch
`public/app.js`, `public/i18n.js` and `public/styles.css`, whose Explore parts have
moved since, so carry the view over by hand instead of merging the branch:

1. Start a branch from `main` and read the view with
   `git diff main...explore/<id>`.
2. Put each part where it lives now: the view in a file of its own,
   `public/app/explore-<id>.js`, loaded like the other Explore views; its id in
   `EXPLORE_ITEMS`, its thumbnail in `exploreThumb` and its route in
   `renderExplore` (`public/app/explore.js`); its strings in both languages under
   `public/i18n/`; its styles under `public/styles/`; its tests at the end of
   `tests/frontend.test.js`. docs/frontend.md describes the modules.
3. Run the tests (AGENTS.md, "Verification") and look at the view in a browser.
4. Merge to `main`; a push deploys. A view-only change needs no version bump.
5. In PROJECT_STATUS.md, mark the view as released: the "Explore: which views
   stay" section and the view's line in "Explore / Utforsk". Then delete the
   old branch.

## Where each view stands

| view | season controls | known limits |
|---|---|---|
| accuracy (model card, released) | season (hero), division (its own switch) | the scorecard: every finished season at once, archives before the pre-season view fall back to the first season-shape snapshot; the calibration pools both divisions and every season since 2016 |
| luck (released) | division, season, rewind | xG only from 2020 (Eliteserien) and 2023 (OBOS-ligaen); earlier seasons say so; keeping only where there is xG on target (Eliteserien) |
| runin (released) | division, season | a finished season shows the run-in as it stood with ten rounds left |
| races (released) | division, season | the snapshots count places only, so promotion and relegation leave out the play-offs (the note says so) |
| stakes | division, season | decisive matches are marked only in the last ten rounds |
| h2h | division, season | the record runs from 2015 to the end of the season shown |

The three stored views, and what each needs before it comes back, are in
`experiments/explore-later/README.md` on `explore/later`.

## The luck measure: last season's finishing (changed 2026-10-19)

The luck table (`public/app.js`: `LUCK_FINISHING` and `luckChances` at line
~2575, `luckRows`, `luckTrend`, `withTrend`, `renderLuck`, `luckSeasons`)
now scales each match's xG by each side's finishing last season (goals
against xG, against the division, x 0.5; 0 for a club new to the division),
then measures luck against the Poisson xG points of those chances plus the
trend on xG points a match. That replaced the rolling finishing 20 + keeping
10 on the owner's call. Frontend only, no model change or version bump:
`luckChances` takes the division's season reports; keeping and
`luck.how.formNoKeeping` are gone; the copy in both languages, the tests,
README and PROJECT_STATUS.md follow. Both test suites and `explore_smoke.py`
pass. The tooltip names it "last season's finishing".

The record is PROJECT_STATUS.md, "Luck: more signals, and the measure
re-tested" and "Luck: which signals take out the skill"; read them before
changing the measure again. What led here, from the first re-test:

- **The shipped finishing 20 + keeping 10 takes out luck, not skill.** It was
  picked on the mean squared luck of a club season (-17.3, t -3.0), and that
  measure rewards any term that follows this season's luck: a lucky spell
  raises the usual points after it, and the later luck cancels the earlier.
  On simulated seasons with no skill at all (goals drawn Poisson from the
  xG), the shipped method still cuts the mean square from 41.5 to 25.6, as
  much as on the real data. Its luck correlates +0.70 with the true luck,
  and the two halves of a season -0.21 (real -0.15, plain xG +0.05).
- **The honest measure is per match**: log loss of each result under its own
  scaled chances, with the form read from earlier matches. On it the shipped
  form is +0.0329 against plain xG (t +4.58), and every rolling keeping
  window hurts. Use this measure (and the no-skill world as a check) for any
  further test; the season mean square is only a secondary figure.
- **The one real signal is last season's finishing** (club goals / xG over
  last season against the division's, fixed before the season): per match
  w 0.5 -0.0045 (t -2.62), w 0.25 -0.0027 (t -3.16); in the no-skill world it
  costs (+0.0033), and halves stay at +0.03. Last season's keeping adds
  nothing.
- No other signal helped: shots one by one or with same-minute rebounds as
  one chance, penalties at the division's rate, the closing market as the
  trend's quality or blended into the usual points, a curved trend,
  finishing from xG on target, red cards (+0.18 a match for the side a man
  up, too small to matter). Game-state weighting was not tested on purpose
  (the score is the scorer's luck).

**Re-tested for every signal on 2026-10-19** (`luck_skill.py`, out in
`out/luck_skill.txt`; PROJECT_STATUS.md, "Luck: which signals take out the
skill"). Points minus xG points hold about 13 points squared of skill a club
season (se 9) beside about 37 of luck. Last season's finishing x 0.5 plus the
trend takes out 80 % of that skill, and the rest is no more than a prior's
own noise. The shipped rolling form takes out 202 %: luck too. The only other
signal with skill in it is shot-level. Shots one by one explain about 40 % of
the trend as the Poisson's bias. Shot by shot (each shot's luck weighted by
what the match hung on it) reaches 90 %, but it needs every shot in the
report and Eliteserien only. Squad value, the pre-season rating, keeping,
several seasons of finishing, game state and chance quality add nothing. In
OBOS-ligaen last season's finishing neither helps nor hurts, and it hurts if
relegated clubs bring their Eliteserien finishing. So read it from the same
division only.

Settled with it: OBOS-ligaen takes the same rule (it costs nothing there:
+0.0001 log loss, t +0.05); promoted clubs keep 0 (their OBOS-ligaen
finishing is no better); the weight picked out of sample is 0.7-1.0, while
w 0.5 has the best t (-0.0049 log loss, t -3.02), so 0.5 is a judgement. The
browser's chances match `luck_skill.py` to 0.041 a club season.

Shipped (2026-12-06): shot by shot is now live for Eliteserien (`data/shots.json` -> `model/luck.py` -> `public/data/luck-shots.json`, OBOS-ligaen falls back to match-total Poisson xG).

Reproduce (the output in `out/` is git-ignored):

```bash
.venv/Scripts/python -W ignore experiments/improvements/luck_signals.py > experiments/improvements/out/luck_signals.txt
PYTHONIOENCODING=utf-8 .venv/Scripts/python -W ignore experiments/improvements/luck_skill.py > experiments/improvements/out/luck_skill.txt
```

`luck_signals.py` reimplements the old rolling luck in Python (it matches
the logged sd 5.29 / 6.59) and holds the first re-test: `per_match`,
`per_match_null`, `null_world`, `prior_test`, `prior_scales`.
`luck_skill.py` (about 90 seconds) holds the second: the per-match tests,
the skill left in a club season, both no-skill worlds, shot by shot,
OBOS-ligaen and the champions.

Committed with it: the decisive-match dot outside the rating on fixture
cards, stacked one above the other when a club has a stake in more than one
band (`.stake-dots`); shorter tooltips everywhere (`public/app.js`,
`i18n.js`, `styles.css`, `index.html`); and `p_draw` in the report's
`high_stakes` / `next_stakes` (`pipeline.py`, so the dot's tooltip reads
W/D/L). Promotion has its own colour since (`bandColor`: the blue
`--outcome-good`, where it shared the champions' yellow), so a club decisive for
both shows two different dots, and OBOS-ligaen's promotion place and line are
blue across the site.

## Other open items

- Shelved (2026-10-19): installed from Chrome on the owner's Android phone,
  the system navigation bar stays white in the dark theme. Tried: a
  `manifest.webmanifest` (standalone, `theme_color` and `background_color`
  `#0b1116`, PNG icons in `public/icons/`), live and installable, reinstalled
  on the phone; no change. The page paints dark (`color-scheme: dark`, dark
  body). Next time, start from the phone's Android and Chrome versions,
  whether the phone or only the site is in dark mode, and `chrome://webapks`.
  Reports disagree on what Chrome colours that bar from. Also `/` is cached
  an hour (the no-cache rule in firebase.json matches `*.html`, not `/`).

- Past seasons: rebuilt on elo-v16.0 (`past-seasons.yml`, 2026-10-17). Rerun
  it after the next model release (docs/operations.md, "Publishing past seasons").
- The contact-form service (PROJECT_STATUS.md, "Contact form - planned").
- Next season: `research market-values --season 2027` once 2027 is over, and a
  line in `normalize/surfaces.py` for any club changing surface or a grass club
  coming up.

## Working notes

- Run everything from the repo root with `.venv/Scripts/python`.
- In the Bash tool, heredocs holding `'''` strings broke; write edit scripts to
  a file and run them instead.
