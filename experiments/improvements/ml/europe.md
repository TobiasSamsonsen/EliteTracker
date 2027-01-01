# Every signal on Europe's leagues and competitions: the protocol (31 December 2026, written before any score)

The owner: "Try on European leagues as well." After `features.md`, whose one finding was that shots help v9.1 in Norway (-0.0027, t -3.3), found partly on the seasons it was tested on.

Data: 45 team statistics a side (`fetch_europe_stats.py`, PitchAPI: shots by kind and place, big chances, xG by kind, box touches, passes, possession, duels, cards) for about
30,500 matches of 27 top divisions and 4,500 of UEFA's competitions with qualifying, 2021 on. Goals from 2014 (`all2.npz`). Rules against leakage as in `features.md`: day by day, everything learnt from
seasons before the one priced, noise in place of the future must change nothing, planted leaks must be caught, no odds before the predictions are written and hashed.

## A. Do shots help elsewhere? (nothing to choose)

Baseline: `leagues.py`'s 75 goals, xG, form and rest features in a ridge over all leagues, each season learnt from the ones before. On top: **the 50 shot features and the ridge explaining 3 % exactly as
locked for Norway**, learnt on earlier seasons' misses in these leagues. Norway is not in it. All seasons 2022-2026 count, since nothing is picked. Primary: log loss with and without, 95 % over match days.
Also by season, by league, Brier, RPS, and with every family instead. "Shots are real" needs an interval below 0. Then the families (question 1 of `features.md`) on 2022-2024, with Holm.

## B. Does what these leagues teach about shots help Norway?

The same correction learnt on the 27 leagues alone, put on Norway's leak-free model and on v9.1, 2022-2026, beside the one learnt in Norway. Norway's seasons have all been seen, so this
supports or weakens the finding and is no clean test. Shots are counted by NIFS there and by PitchAPI here; both are standardised in their own league.

## C. The European competitions

Baseline: round five's walk-forward odds (`export_europe.py`). Its settings were chosen on 2018/19-2024/25 by results, so those seasons flatter it. Features for each club from its league matches, its European matches, and
ratings of every club in Europe on one scale for each statistic. Families are tested on 2021/22-2024/25 only. Learners are compared on 2022/23-2024/25: ridge explaining 1, 3 or 8 % and LightGBM, on shots, shots
and chances, every statistic, or everything. The one with the lowest log loss over all matches is written down and scored **once** on 2025/26-2026/27 (1,713 matches; 855 in the competitions
proper). Also proper, qualifying and Norwegian clubs apart, against the 35 % trees already chosen for qualifying, and against Norsk Tipping last.

Known limits: 2025/26 and 2026/27 were looked at in rounds three to five and by the first trees. Three seasons of statistics is little to learn from in C. A gain under 0.005 there cannot be told from noise.

## Added before any score: xT (the owner's question, 31 December 2026)

xT was shipped in v8.0 at 0.3 of the shot signal in Eliteserien (-0.00236, t -2.25, in sample; it missed the out-of-sample bar). The `stats` endpoint does not have it; `advanced` does
(`fetch_europe_advanced.py`), for most matches from 2023 on, some of 2021 and few of 2022. With it come VAEP, box entries, field tilt, pressing, pace and more, as families of their own.

**A2, xT in the leagues.** Same baseline (goals and xG), same ridge at 3 %, on the matches where both sides have an xT history (its 20-match form is known), learnt on earlier seasons' matches of the same kind:
xT's 13 features alone; the 50 shot features alone; both. Two questions, both with nothing to choose: does xT help a goals-and-xG model outside Norway, and do shots still help once xT is in?
In C, xT joins as a set of its own ("shots, chances and xT") beside those named, and is part of "every statistic".

## Added before parts A3 and C were scored: more kinds of learner (31 December 2026)

Part A's shot test and the exploration after it are known at this point; nothing with "every statistic" beyond a ridge, nothing with xT and nothing in C is.

**A3, the learners on 27 leagues.** Every statistic with xT, on the goals-and-xG baseline, seasons 2023-2026, each learnt from the seasons before: ridge (3 %), LightGBM (150 trees), XGBoost (150), extra trees (leaf 60)
and a neural network (16 nets of 24 units averaged, decay 3), all at the settings `kinds.py` had for Norway, and the plain mean of the five. No setting is picked. Is any of them better than the ridge?

**C** gets the same kinds beside those named: XGBoost, extra trees and the network, at the same settings, and the mean of the five on each set of features. The choice is still the lowest log loss on 2022/23-2024/25.

## Choice for C, written before 2025/26-2026/27 is scored

**LightGBM, everything, 60 trees**: the lowest log loss of the 45 on 2022/23-2024/25, at -0.0004 (t -0.4) against the odds without it (proper -0.0003, qualifying -0.0005, 2,565 matches). That is no gain worth the name, the best of 45
is flattered by having been picked, and 36 of the 45 were worse than nothing. The expectation is therefore about 0 on the final seasons. It is scored once, with ridges at 3 % on shots and on everything beside it as named in the script.

From the families on 2021/22-2024/25 (results only): ratings of a statistic over all of Europe at once carry something the odds lack (territory, defending, where the shots come from; Holm 0.009 each), form in the league and xT in any form do not.

## Two more, written after A2, A3 and C were scored and before these were

**B2, what 27 leagues teach put on Eliteserien.** A3's ridge on every statistic was the best learner abroad (-0.0014, t -4.7). Learnt there on the seasons before (3 %, no Norwegian match in it) and added to Eliteserien's odds, 2022-2026
(1,200 matches; PitchAPI has no OBOS-ligaen). Norwegian matches before each season are used for the scale of a statistic only. Primary: every statistic on the leak-free model. Beside it: xT alone, the same on v9.1, and "learnt from both".
**C2, the ratings over all of Europe alone** (families "..., all of Europe", ridge at 3 %), on 2022/23-2024/25 and on 2025/26-2026/27. Exploratory: the families were chosen on the first span and the second has been opened for C.

## Results

In `PROJECT_STATUS.md`, "Every signal in Europe's leagues and competitions, with xT". In short: A shots no, where xG is on file; A2 xT yes (-0.0009, t -4.4) and shots add nothing to it; A3 the ridge is best (-0.0014, t -4.7);
B and B2 nothing that can be seen in Eliteserien, a little in OBOS-ligaen; C -0.0012 (t -1.4) on the final seasons, so no; C2 did not hold.
