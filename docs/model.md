# Model

The site publishes three things the model makes: **ratings** (one Elo rating
per club, `careers.json` and the table), **match odds** (fixtures, the compare
tool) and **season chances** (the finish grid, the bands, play-offs). The
version they carry is `MODEL_VERSION` in `model/elo.py`; the version table
and every tested idea are in `PROJECT_STATUS.md`.

## Ratings

One continuous replay of every season held, both divisions in one pool,
seeded once from the 2014 final tables (`model/career.py`,
`initial_ratings.py`). Each match moves the two ratings by the surprise of
the result blended with its xG (`model/elo.py`, `xg_alpha`); each offseason
pulls clubs toward their division (`season_regression`, and squad values for
clubs relegated into OBOS-ligaen). From `BOUNDARY_SEASON` on the modern
config applies (`era_config`).

## The goals model

Four ratings per club on the log-goals scale: attack, defence, finishing and
keeping (`model/attack_defence.py`, `ADConfig`). Learnt online from goals and
xG, with PitchAPI's expected threat (xT) as 0.3 of the shot signal for
Eliteserien from 2021 (`xt_weight`, `pipeline.threat_table`, elo-v20.0); the
offseason pull aims at the division average shifted by squad value.
Its rates make a Dixon-Coles score grid (0-8 goals a side).

## Pricing one match

`model/pricing.py` is the only place the recipe is written down:

1. **Elo side** (`elo_odds`): the home rating plus the prediction-time terms
   the ratings never carry -- the surface edge (Eliteserien only,
   `normalize/surfaces.py`) and the table stakes in the run-in
   (`model/stakes.py`, for a side's next match only: the table as it stands is that
   match's table) and, once both XIs are confirmed before kick-off, the
   lineups (`model/lineup.py`, v9.0: missing regulars and the rating gap to
   their stand-ins, against the club's usual rotation; through the stakes
   term, so on the goals too) -- into the three-way Elo odds
   (`model/probabilities.py`).
2. **Goals side**: the goals model's rates at the gap the Elo odds were priced
   at, with the stakes on the goals too, into the score grid.
3. **Blend** (`match_odds`): Elo odds and the grid's own, geometrically, at
   `OUTCOME_BLEND` on Elo; the scorelines take who-wins from the blend and
   how-many from a second grid, the match's level (half the two sides' summed
   attack - defence terms) stretched by `ADConfig.total_spread` 0.80 instead
   of `spread` 1.10 (`attack_defence.scoreline_rates`, elo-v19.1). The odds
   never read it; the season simulation draws its scorelines from it.

The goals side's `home_beta` and the blend's `blend_gamma` read the gap the
Elo odds were priced at, surface edge and stakes included; both are 0 today. The season simulation does steps 2-3 as
arrays (`simulation/season.py`, `_fixtures`) from `goal_rates` and
`blend_weight`.

## Season chances

`simulation/season.py` plays the remaining fixtures 50,000 times from the
live table, at each fixture's odds, with one strength shock per club per run
(`STRENGTH_SD`). The run-in's stakes come from each run's own table. Clubs
level on points, goal difference and goals scored finish in the order of today's
table (which carries the head-to-head tiebreak), as `public/season-sim.js`
ranks them. Play-offs
(`simulation/playoffs.py`) are played over each run's finish, against the other
division's simulated club: each division is simulated once per view (the other's
report reuses it) and the one tie both play (OBOS-ligaen's bracket winner against
Eliteserien's 14th) is drawn once, from its own random stream, so the two reports
agree on it run by run; the tie is published pairing by pairing (`relegation_playoff` in the report, for the Explore page). A finished season whose play-offs are in
`playoff_outcomes.json` takes them as they went. While the play-off is on,
`refresh` keeps its matches in `playoff_fixtures.json`: a played one goes as it
went in every run, and moves both clubs' Elo like a league match (in the
season's ratings and the career replay, so it carries into the next season;
the goals model leaves it out), which reprices the matches after it. `simulation/history.py` re-runs the
projection as it stood on earlier dates for the history charts.

## The European league phases

A model of its own (`simulation/europe.py`, `europe_view.py`), apart from everything above: the Norwegian ratings do not
read it, and `MODEL_VERSION` does not count it. A club's strength comes from its league's level in Europe, how far it
stands over that league (results and expected goals), its own European results and its squad's market value; Norwegian clubs on
artificial turf get something at home. It is fitted to results and goals, never to odds
(`experiments/improvements/europe_strengths.py`). The rest of the league phase is played 20,000 times by two Poissons on the
gap; the match odds also count how well the clubs are known and move the low scores and the draws. The site shows the chance of each place, the match
odds, the forecast of the knockouts and the entertainment ratings; the tests are in `PROJECT_STATUS.md`.

## Changing the model

1. Check `PROJECT_STATUS.md` for the idea. A logged rejection is a baseline,
   not a veto: re-test when the model, the data or the method has moved, and
   report the new numbers beside the old.
2. Test it walk-forward: `model/backtest.py` (`walk_forward`,
   `shipped_cards`), `python -m elitetracker.backtest_cli`, or the research
   harness in `experiments/improvements/harness.py`. Score log loss, Brier,
   RPS and calibration, with paired t-statistics, across both divisions and
   both halves of the period. The out-of-sample walk-forward decides; report
   the strict (|t| >= 2) and the relaxed reading.
3. Log the test in `PROJECT_STATUS.md` with its numbers, shipped or rejected.
4. Ship: bump `MODEL_VERSION` once per release (AGENTS.md, "Model
   Versioning"), add the row to the version table, and rebuild past seasons
   ([operations.md](operations.md), "Publishing past seasons").

## The browser's copies

Three pages redo some of the arithmetic in JavaScript: the compare tool
(`public/app.js`, "compare clubs"), the model page (`public/model.js`) and the
what-if page (`public/season-sim.js`: the season simulation of
`simulation/season.py` without the run-in stakes and play-offs, and the season's
Elo and attack/defence updates replayed with a result changed, from the report's
`rerate`, `pipeline.rerate_payload`).
Their golden numbers live in `tests/fixtures/match_odds.json`, which the
Python model writes and checks (`tests/test_pricing.py`) and the JS tests read
(`tests/frontend.test.js`). After a deliberate model change:

```bash
.venv/Scripts/python -m tests.test_pricing     # rewrite the golden file
node --test tests/frontend.test.js             # then bring the ports up to it
```

The report's `model` section carries the settings the compare tool needs;
`model.js` keeps its own copy of the shipped defaults (`DEFAULTS`).

The what-if re-rating has a golden file of its own, `tests/fixtures/rerate.json`
(`python -m tests.test_rerate`): a small season replayed by the Python model, as played
and with a result changed and a fixture taken as played, which `rerateSeason` must
reproduce to 1e-7. On the real 2026 and 2023 seasons it lands on the published ratings
(Elo to the 0.1 they are rounded to, the goals model to 5e-5) except one OBOS-ligaen
defence at 3e-4 log goals: a club still keeping against the other division reads that
division's window as it stood at kickoff. After a change to `elo.py`,
`attack_defence.py` or `career.replay`, rewrite the file and bring the port up to it.

The season simulation has no golden file: the page moves the published chances by the
difference of two runs on the same draws, so a term the port lacks (the run-in stakes,
which put its baseline 1.3 points from the published cells and a fixture's odds up to
4 off) cancels to first order. Re-check the gap after a change to `season.py`.
The finish grid's "how it happens" popup counts on the same runs (`record`), so its shares sit a little off the
grid's figure.
