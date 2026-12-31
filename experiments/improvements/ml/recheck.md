# Recheck: taught only by the seasons that have the data

**Why.** The owner, 2026-12-31: much of the data does not exist before 2023, so training on the seasons before is training on the wrong data. An audit says that is right for part of the work:

| | xG in the baseline | line-ups | what the learners were taught by |
|---|---|---|---|
| Eliteserien | 2020 on | 2021 on (32 % of both divisions' matches, about 48 % from 2023) | 2016-2018 on |
| OBOS-ligaen | 2023 on | never | 2016-2018 on |
| UEFA | 2021 on, proper only | 2021 on, 23 % rising to 52 % | load, injury, seven ideas: 2018 on; every signal: 2021 on |
| other leagues | 2021 on, about 60 % of the matches; 21 leagues join in 2023 | 2021 on, 45 to 59 % | load, injury, seven ideas: 2018 on; every signal: matches with statistics, 2021 on |

Three ways it can go wrong: (1) before xG the baseline misses other things than it does today, and a feature known in every season is taught those; (2) the league baseline was itself taught from 2015 on with its xG columns empty, so it may lean
too much on goals, and shots, xT and team statistics then look good by mending that; (3) the choices were made on 2020-2024, where the first seasons had nothing to teach.

**This is a recheck, not a clean test:** 2025-2026 has been scored before. Written before any number below was computed. No odds anywhere.

## Rules

- **Right seasons.** Eliteserien 2021 on, OBOS-ligaen 2023 on, everything else 2021 on; of those only matches where the features are known (at least 80 % of the set's columns that the model ever has). A match where they are not known gets no correction.
  Features that learn from earlier matches themselves (clubs' answers) see the same seasons only. *Late seasons:* the same from 2023 on everywhere, scored on 2025-2026.
- **Old way** beside it: 2018 on, every match, to show that the code gives the logged numbers back.
- **The league baseline** is made again in two forms: `own`, matches with an xG history taught by such matches only and the rest by goals alone; `knows`, one ridge that may weigh everything differently where there is an xG history. The lowest log loss on 2023-2024 of
  old, `own` and `knows` is the baseline for everything about the other leagues.
- **The unified rating** reads xG from 2021 too, so each league's level and slope (S) are also put right by the seasons from 2021 on alone; the lower log loss on 2023-2024 is used. R itself stays as it was.
- **Choice** on 2023-2024 among every set of the three rounds (load, weather, clubs' answers, everything new, the club's load, the eleven's load, the load metric; time since return, load and return; the seven families and all of them) x ridge 3 % or LightGBM 60 trees, scored on
  2025-2026. The earlier choices are scored too. All sets are printed.
- **Every signal abroad:** xT, the 50 shot features, both, every statistic, on the old and the new baseline, the same matches, 2023-2026. **UEFA:** the logged choice taught and scored on matches with statistics only.
- **Shots in Norway** (the only gain recommended for the site): on v9.1 and on the leak-free model, taught by (a) all seasons as logged, (b) the right seasons, (c) only seasons without xG. Scored on seasons with xG behind them: OBOS-ligaen 2024-2026, Eliteserien 2022-2026.
- **Checks.** Noise in every result, xG and feature from a season's first day on must change nothing predicted from what was before; a planted leak must be caught. Twenty sets of made-up results, old way and right seasons, to see what learning from nothing costs.
- **A claim stands** if its 95 % interval on 2025-2026 (shots: the seasons above) stays below 0; it is **weakened** if it is below 0 with an interval that holds 0; it **falls** if it is at 0 or above.

## Results

In `PROJECT_STATUS.md`, "The learners rechecked on the seasons that have the data". In short, by the rule above:

- **Falls to weakened:** the shots correction for OBOS-ligaen (v9.1 -0.0050 to -0.0014, t -0.8; leak-free -0.0055 to -0.0033, t -1.3).
- **Stands:** the load metric and national teams in the other leagues; load, the load metric and all seven ideas on the unified rating; xT and every statistic abroad; clubs differ only against stronger or weaker sides.
- **Nothing before, nothing now:** Norway and UEFA, every set.
- **League baseline:** `knows` by a hair on 2023-2024 (0.97724; `own` 0.97725, old 0.97732), no better on 2025-2026. **Unified:** put right from the start on (level with 2021 on in 2023-2024, 0.0002 behind it in 2025-2026).

Added after the first numbers: `why` (is the shots lesson wrong, or are the right seasons too few? not settled here; `tuned.md` says too few) and `differ` (clubs' differences on the right seasons).
