# Model

The site publishes three things the model makes: **ratings** (one
per club, `careers.json` and the table), **match odds** (fixtures, the compare
tool) and **season chances** (the finish grid, the bands, play-offs). The
version they carry is `MODEL_VERSION` in `model/elo.py`; the version table
and every tested idea are in `PROJECT_STATUS.md`.

## Ratings

One number per club, the same everywhere on the site, for every club in Europe (v10.1, `model/europe_rating.py`): 1500 plus
`POINTS_PER_STRENGTH` 257 times its strength, which is three parts added: its form at home, its league's level in Europe, and what it
is in Europe beyond that. 1500 is a club as good as the average of Europe's leagues (`RATING_ZERO`). Two Kalman filters follow them:

- **Form at home.** Eliteserien and OBOS-ligaen in one filter (`Divisions`, run by `career.Ratings`), seeded from the 2014 tables
  (`initial_ratings.py`); each of 48 top divisions abroad by itself (`league_forms`). The expected goal difference is `2 g sinh(d / 2)`, d the
  gap with the home edge; g and the edge follow each division's matches. What the match showed is a quarter goals and three quarters xG
  (a penalty's as any other; only the goals model counts it 1.5 times, `elo.model_xg`), half of the xG by the touches in the box where they are known
  (`seen_play`), goals alone without xG. The surprise, cut at `CAP` times its noise, moves the two clubs by how unsure the filter is of each.
  A club's doubt grows with every week and winter. The winter keeps `KEEP` 97 % of the distance to the division's mean in both divisions. A club up from below OBOS-ligaen
  starts under that division's mean. Play-off matches count as OBOS-ligaen's. No squad values.
- **In Europe** (`europe`). From UEFA's competitions with qualifying: each league's level, and what a club is there beyond its form at home,
  which keeps 78 % over a summer. The form at home is given; what surprises is shared between the club and the league, so a good evening moves the club
  most and its league's other clubs a little. The levels start from UEFA's country coefficients; here they start twice as far apart and move twice as fast
  as in the odds' run below (`RATED_LEVELS`, v10.2). Each European match has both clubs' rating after it and the change (`data/europe_ratings.json`, `rated`).

League matches alone never move a division's level in Europe, and the two Norwegian divisions' distance follows the clubs that go up and down.
257 is what fits 7,085 European matches, so 100 points mean the same everywhere. A country without a league there (Andorra, Gibraltar, Kosovo, Malta,
San Marino) has its clubs in Europe only.

The page of every club and league is `/data/europe-ratings.json` (`europe_view.ratings_payload`). Ten second divisions abroad are on it too, and nowhere else:
`second_forms` runs one filter over a country's two divisions, from a start of `APART` 0.7 (about 180 points). See PROJECT_STATUS.md, "Second divisions".

The goals model still learns from a club's own European matches, by `EUROPE_SHARE` 0.75 (0.5 before 2020) of what a league match would, from what each showed
beyond the gap in strength before it. That gap is fixed once it is written (`matches` in `data/europe_ratings.json`), so a replay gives the same again.

## The goals model

Four ratings per club on the log-goals scale: attack, defence, finishing and
keeping (`model/attack_defence.py`, `ADConfig`). Learnt online from goals and
xG, with PitchAPI's expected threat (xT) as 0.3 of the shot signal for
Eliteserien from 2021 (`xt_weight`, `pipeline.threat_table`, elo-v20.0) and
the shots, in goals at the division's recent rate, as 0.5 of it for OBOS-ligaen from
2023 (`shots_weight`, `pipeline.shot_count_table`, v10.0); the
offseason pull aims at the division average shifted by squad value (Eliteserien 3 %, its clubs in Europe
none, OBOS-ligaen 25 %).
Its rates make a Dixon-Coles score grid (0-8 goals a side).

## Pricing one match

`model/pricing.py` is the only place the recipe is written down:

1. **Rating side** (`elo_odds`): the home rating plus the prediction-time terms
   the ratings never carry -- the surface edge (Eliteserien only,
   `normalize/surfaces.py`) and the table stakes in the run-in
   (`model/stakes.py`, for a side's next match only: the table as it stands is that
   match's table) and, once both XIs are confirmed before kick-off, the
   lineups (`model/lineup.py`, v9.0: missing regulars and the rating gap to
   their stand-ins, against the club's usual rotation; through the stakes
   term, so on the goals too) and the clubs' share of the play lately
   (`model/box_share.py`, v10.0: the touches in the two boxes in Eliteserien,
   the shots in OBOS-ligaen, beyond what the expected goal difference implies;
   on the goals too, for the matches of the next 60 days, so in the season
   simulation as well) -- into the
   three-way odds (`model/probabilities.py`).
2. **Goals side**: the goals model's rates at the gap the rating's odds were priced
   at, with the stakes on the goals too, into the score grid.
3. **Blend** (`match_odds`): the rating's odds and the grid's own, geometrically, at
   `OUTCOME_BLEND` on the rating; the scorelines take who-wins from the blend and
   how-many from a second grid, the match's level (half the two sides' summed
   attack - defence terms) stretched by `ADConfig.total_spread` 0.80 instead
   of `spread` 1.10 (`attack_defence.scoreline_rates`, elo-v19.1). The odds
   never read it; the season simulation draws its scorelines from it.

The goals side's `home_beta` and the blend's `blend_gamma` read the gap the
rating's odds were priced at, surface edge and stakes included; both are 0 today. The season simulation does steps 2-3 as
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
went in every run, and moves both clubs' ratings like an OBOS-ligaen match (in the
season's ratings and the career replay, so it carries into the next season;
the goals model leaves it out), which reprices the matches after it. `simulation/history.py` re-runs the
projection as it stood on earlier dates for the history charts.

## The European league phases

A model of its own (`simulation/europe.py`, `europe_view.py`), apart from everything above: the ratings do not
read it, `MODEL_VERSION` does not count it. A club's strength is made as the rating above, with 80 % of a club's lead at home counted (`BETA`), the leagues' levels slower and closer together from the start (`Q_LEVEL`, `LEVEL_COEFFICIENT`) and two things added: a lead at home says more in a strong league, and its
squad can be dearer than its results so far (`model/europe_odds.py`). Norwegian clubs on
artificial turf get something at home, and a lead from the first leg takes some of the gap in the second. The refresh works the strengths out again after every
round. The weights are fitted to results and goals, never to odds, each season's to the six before it
(`experiments/improvements/europe_strengths.py`). In the qualifying 35 % of the odds are trees taught on the European matches of earlier seasons (`europe_odds.Trees`). The rest of the league phase is played 20,000 times by two Poissons on the
gap; the match odds also count how well the clubs are known and move the low scores and the draws. The site shows the chance of each place, the match
odds, the forecast of the knockouts and the entertainment ratings; the tests are in `PROJECT_STATUS.md`.

The same runs give where Norway ends in UEFA's ranking of the associations (`europe_coefficient.py`): each run's results are turned into
coefficient points by UEFA's regulations (annex D) for every association with a club left, over its number of clubs, cut at the
thousandth, and added to the four seasons before. The matches played so far are counted the same way from our own files; on 2 January 2027 that gave
UEFA's own figure for every one of the 55. The competitions are simulated apart, so their runs are shuffled before they are added.
The simulated results are the match odds': for the 72 league-phase matches left that day the two were at most 0.5 percentage points apart.
The same runs place every Norwegian club in UEFA's ranking of the clubs: five seasons' points without the qualifying, at least 2.5 (Conference League), 3
or 6 for a league phase, never less than a fifth of the association's total, and level clubs by their newest season, which gives UEFA's own place for each of its 415 clubs.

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
rating and attack/defence updates replayed with a result changed, from the report's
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
(the rating to the 0.1 they are rounded to, the goals model to 5e-5) except one OBOS-ligaen
defence at 3e-4 log goals: a club still keeping against the other division reads that
division's window as it stood at kickoff. After a change to `elo.py`,
`attack_defence.py` or `career.replay`, rewrite the file and bring the port up to it.

The season simulation has no golden file: the page moves the published chances by the
difference of two runs on the same draws, so a term the port lacks (the run-in stakes,
which put its baseline 1.3 points from the published cells and a fixture's odds up to
4 off) cancels to first order. Re-check the gap after a change to `season.py`.
The finish grid's "how it happens" popup counts on the same runs (`record`), so its shares sit a little off the
grid's figure.
