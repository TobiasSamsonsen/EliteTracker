# Every signal on file, against the leak-free model: the protocol

Written and committed on 31 December 2026, before any feature below was scored.

**Why again.** The first two rounds ("Machine learning beside the models", "One general model from every league") measured every learner against
v9.1 replayed over the seasons its constants were fitted on. The leak-free test the same day put that replay 0.0149 log loss ahead of an honest
rebuild in Eliteserien 2021-2026, about what the learners were "worse" by. Rescored on the odds of `market_oos.py` (seen before this protocol was
written, and the reason for it): nearly all of some 40 general models with ratings of their own help in a blend, in both divisions, 2022-2024. The
features they had were rolling goals, xG, form and rest; most of what is on file was never offered.

**Questions.** (1) Does anything we hold, and the model does not read, say something about results beyond the leak-free model? (2) Does a learner
given all of it improve the leak-free odds? (3) How much of the 0.0126 to the closing line does that close?

## Data and baseline

- Eliteserien and OBOS-ligaen 2015-2026 (5,760 matches), and the 117,000 matches of every league for the general models. No new fetching.
- Baseline: arm `full` of `market_oos.py`, every constant refitted before each season on the seasons before (2017-2026), line-ups in. Second
  baseline: arm `average` (2018-2026), the mean of its eight fits, since a blend must beat plain averaging to be worth anything.
- v9.1's replay is not a baseline here, and no feature may come from it: ratings among the features use textbook constants, fixed in advance.

## Features

`features.py` writes one row a match: every per-match number we hold for a club (results, goals by minute, shots, xG and its parts, PitchAPI's team
stats, momentum, cards, player stats), for and against, as weighted means over several memories; ratings of several kinds; venue, opponent, schedule,
travel, turf, crowd, table, squad value, head-to-head, referee, coach, formation, and the eleven (ability by line, changes, minutes in the legs,
cohesion, bench, who is missing). In families, so that "nothing here" can be said of a whole kind of signal.

## Rules against leakage

1. A day's matches all get their features before any of that day's results is learnt from. Known at kick-off and allowed: the fixture, the referee, the two
   elevens with positions, coach and formation. Not allowed: the match's own crowd, stats or ratings.
2. Squad values two seasons back, as in `market_oos.md`.
3. **Scramble test:** for random days, everything that happened from that day on is replaced by noise; every feature of every match up to and including the
   day must be bit-identical. A planted leak must be caught.
4. Everything learnt (scaling, filling gaps, weights, settings, which features) for season T comes from seasons before T.
5. No odds: the feature, learning and selection steps cannot open a file of odds (`no_odds`). Only the last step does, after predictions are written and hashed.

## Tests

- **Families** (question 1). Per match, what the baseline missed in the home-away direction, from result, goal difference and xG difference together
  (weights from their noise). A family's statistic is the mean squared correlation of its features with that; its null is 1,000 shuffles of the misses
  within season and division, so that correlated features do not count twice. The largest single |t| against the shuffles' largest. The
  same for draws and totals. 2017-2026. Holm over the families.
- **Learners** (question 2). Settings and kinds are compared on 2020-2024 ("development"). The chosen one, written down first, is scored once on
  2025-2026 ("final", 960 matches). Primary: mean log loss against arm `full`, both divisions, 95 % range over match days (10,000 draws). Also each
  division, Brier, RPS, by season, and against `average`.
- **Close** (question 3). The final model and the closing line, Eliteserien 2021-2026, and Norsk Tipping in both divisions.
- **What the bookmaker knows** (after everything else is locked, never fed back): which families explain the difference between the close and the baseline.
  Far more sensitive than results, so a family that is silent there too can be called empty.

## Known limits, stated in advance

2022-2024 has been seen by the general models, and 2025-2026 by the first round's trees. The list of ideas comes from work on all these seasons. A gain
under about 0.004 cannot be told from noise in the final 960 matches; 2027 is the real test.

## The choice, locked before 2025-2026 was scored

Development seasons 2020-2024 (2,400 matches), log loss against arm `full`; t in brackets.

| | both | Eliteserien | OBOS-ligaen |
|---|---|---|---|
| anchor: half the leak-free model, half learners taught on every league (`leagues.py`) | -0.0042 (-2.8) | -0.0048 | -0.0037 |
| **anchor + the shots family, ridge explaining 3 % (the choice)** | **-0.0086 (-4.5)** | **-0.0063** | **-0.0109** |
| the leak-free model + the shots family, no other leagues | -0.0033 (-3.0) | -0.0008 | -0.0058 |
| anchor + six families (shots, ratings, table, the elevens), same ridge | -0.0076 (-4.4) | -0.0063 | -0.0089 |
| anchor + all 37 families, same ridge | -0.0050 (-3.2) | -0.0049 | -0.0051 |

The middle of three strengths, not the best (8 % had -0.0093). Tried on the way: about 20 variants of blocks and ridges and 45 of `kinds.py` (ridge, Gaussian process,
elastic net, XGBoost, LightGBM; everything, six families, shots). Primary: the bold row on 2025-2026, 960 matches, once. The other rows are reported beside it whatever they say.
A departure from the protocol to be read with the result: the family tests used all seasons 2017-2026, so that shots matter was not found blind to 2025-2026. On 2020-2024
alone the same family comes out first.

## Result

2025-2026, opened once: -0.0015 [-0.0076, +0.0048], t -0.5. **Not confirmed.** The companions: anchor +0.0035, shots without other leagues -0.0030 (t -1.5), six families
-0.0032 (t -1.1), every family +0.0014. Done after this and labelled so: `shots_model.py`, `on_shipped.py`, `totals.py`, and the forests and networks of `kinds.py`.
