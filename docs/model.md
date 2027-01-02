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
pulls clubs toward their division (`EloConfig.offseason`: 12 %, Eliteserien 3 % from
2021 on; squad values for clubs relegated into OBOS-ligaen). Eliteserien's clubs that were in
Europe the year before are not pulled (`career.spared`, v10.1), and the division's mean is held. From `BOUNDARY_SEASON` on the modern
config applies (`era_config`).

A club's matches in UEFA's competitions move its ratings too (v10.0), the Elo
and the goals model's, by `EUROPE_SHARE` 0.75 (0.5 before 2020) of what a league match would, from
what the match showed beyond the expected. Only the Norwegian club moves; how
good the opponent is comes from the rating of every club in Europe, below.
Each match's gap is fixed once it is written (`data/europe_ratings.json`), so a
replay gives the same ratings again.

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

1. **Elo side** (`elo_odds`): the home rating plus the prediction-time terms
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
   three-way Elo odds (`model/probabilities.py`).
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

## One rating for every club in Europe

`model/europe_rating.py`, from results, xG and touches in the box, which stand for half of the xG where both are known (v10.0), at what a touch has
been worth in that league. Two Kalman filters: one follows each of 49 top divisions by itself, each
club against its league's mean; the other follows, from UEFA's competitions, each league's level and what a club is there beyond its
form at home. The three together are a club's strength. It has two uses: how good the Norwegian clubs' opponents are (above), and
the page of every club and league (`/data/europe-ratings.json`, `europe_view.ratings_payload`), where a strength is put on the site's
own scale: `POINTS_PER_STRENGTH` 257 points each, Eliteserien's mean where the site's ratings have it. The Norwegian clubs are rated there as every other club
is, so their number differs from the table's (Bodø/Glimt 1879 and 1964 in January 2027): the site's rating tells matches in Europe worse, and two methods in
one list are not comparable (PROJECT_STATUS.md, "Europe's list, one rule for all").
257 is what fits 7,085 European matches, so 100 points between two clubs mean the same as in Eliteserien, and the best clubs come out
around 2100; the scale was not moved (PROJECT_STATUS.md, "v10.0"). A country without a league there (Andorra, Gibraltar, Kosovo, Malta,
San Marino) has its clubs in Europe only.

Eleven second divisions are on that page too (Norway, England, Germany, Spain, Italy, France, the Netherlands, Belgium, Denmark, Switzerland, Turkey), and nowhere else:
`second_forms` runs one filter over a country's two divisions, and the clubs that go up and down tell how far apart they are, from a start of `APART` 0.7
(about 145 points). Nothing that moves a Norwegian club's rating or makes an odds reads them (`World.second`). OBOS-ligaen's
matches are the site's own; a club up from below it has the site's rating, moved as far as the rest of its division.
See PROJECT_STATUS.md, "Second divisions".

## The European league phases

A model of its own (`simulation/europe.py`, `europe_view.py`), apart from everything above: the Norwegian ratings do not
read it, `MODEL_VERSION` does not count it. A club's strength is the rating above with two things added: a lead at home says more in a strong league, and its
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
