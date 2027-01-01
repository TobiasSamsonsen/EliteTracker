# Machine learning beside the two models (31 December 2026, research only)

Results in `PROJECT_STATUS.md`, "Machine learning beside the models". Nothing on the site uses this but the trees in the odds of UEFA's qualifying (last in this file).

`export_europe.py` (plain, then `final`) and `export_norway.py` run with the project's Python and write `data/raw/ml/`. The rest needs an
environment of its own, so that the project gets no new dependency: `pip install numpy scikit-learn lightgbm xgboost torch`. All from the repo root.

- `trees.py eu|no MODEL [final]`: LightGBM (`gbm`, `fix`), XGBoost (`xgb2`, `xgb3`, `xgb5`, `xgbfix`), random forest (`rf10`, `rf30`, `rf80`),
  extra trees (`trees`), logistic regression (`logit`) and a plain neural network (`mlp`). `fix` and `xgbfix` only correct the current model.
- `network.py SEED THREADS FIRST LAST EPOCHS MORE`: a network with ratings of its own for every club. It reads `all2.npz`: `all.npz` with
  OBOS-ligaen's matches from `no.npz` added.
- `blend.py TAG [final]`, `fixed.py`, `why.py`, `two_terms.py`: the blends, the fixed choice, what the trees use, and two plain terms instead.

General models, trained on every league at once and then leaned towards Norway (`no`) or the European matches (`eu`):

- `xg_seasons.py eu|no`: the trees trained only on the seasons with xG, and with more made of the xG.
- `fetch_europe_values.py FOLDER data/raw/ml/vals_all.json`, then `export_rich.py` (both with the project's Python): what the current models know,
  for every match of every league as it stood before kick-off, in `data/raw/ml/rich.npz`.
- `general.py KIND SEED no|eu xg|all`: `lgbm catboost forest extra poisson linear curves kernel neighbours mlp` and three on a handful of numbers (`few
  fewgoals fewmlp`). `RICH=full` or `RICH=days` (without line-ups) in the environment adds `rich.npz`; `YEARS="range(2022,2025)"` picks the seasons.
- `general_network.py TAG SEED 48 1 8 no|eu xg|all`: a transformer over each club's last 24 matches, on the graphics card, then fine-tuned.
- `general_score.py TAG no|eu xg|all [final]` scores them beside the current models, `general_qualifying.py` beside the trees in qualifying.
  They also need `pip install catboost`.

Every signal on file as a feature (`features.md` is the protocol, results in `PROJECT_STATUS.md`, "Machine learning again"). Output in `out/ml/`, not in git. P = the project's Python
with `PYTHONPATH=src`, M = the environment above. In this order:

- `signals.py` (read by the next), `features.py` M, `base.py` P: what each match gave, the features, and the leak-free baseline (needs `market_oos.py fit full|strict|late|es`).
- `families.py`, `beyond.py` M: which families explain what the baseline missed. `bookmaker.py` M: the same for the bookmaker, after `close.py`.
- `leagues.py build`, then `learn dev|final` M: ratings for every league's matches and learners taught on them (needs `all2.npz`, `no.npz` in `out/ml/general/`).
- `learn.py`, `blocks.py`, `kinds.py`, `compact.py`, `pooled_score.py` M: the comparisons on 2020-2024. `totals.py` M: goals in the match.
- `final.py predict`, then `score` M: the locked choice. `close.py` P: the bookmakers. `on_shipped.py` P: shots on v9.1. `shots_model.py` P: shots inside the engine.
- `rescore.py FOLDER` M: the earlier rounds' predictions against the leak-free model.

The same for Europe's leagues and competitions (`europe.md` is the protocol; results in `PROJECT_STATUS.md`, "Every signal in Europe's leagues"). Output in `out/ml/europe/`:

- `fetch_europe_stats.py`, `fetch_europe_advanced.py` (xT and the rest made from every action), `fetch_eliteserien_stats.py`, one folder up, P: PitchAPI, one request a match, resumable, into `data/raw/` (not in git).
- `europe_signals.py join FOLDER` P, then `build` and `scramble` M: the statistics on our matches, the features, and the test for leaks.
- `europe_learn.py` M: `leagues` (A), `threat` (A2), `kinds` (A3), `norway` (B), `eliteserien` (B2), `families A|C`, `europe dev`, `europe final KIND SET STRENGTH` (C), `ratings` (C2).
- `europe_against.py` M: C beside the 35 % trees and Norsk Tipping. `europe_why.py`, `obos_xg.py` M: why shots help where they do.

Clubs' own answers, load and weather on four models (`gaps.md`; results in `PROJECT_STATUS.md`, "Clubs' own answers"). Output in `out/ml/gaps/`:

- `fetch_norway_weather.py`, one folder up, P: the weather at every Norwegian match. `export_unified.py FOLDER` P: the unified rating before every match in Europe, and who started.
- `gaps.py` M: `build`, `scramble`, `differ N|U|L|R [league] [null]`, `learn N|U|L|R|S dev|final [SET LEARNER] [null]` (S: the unified rating with each league put right).
- `unified_lineups.py extra` M, `rate FOLDER` P, `score` M: the rating told who played.

Time since a player came back from a long absence (`back.md`; results in `PROJECT_STATUS.md`, "Time since injury when on the pitch"). `back.py`: `squads FOLDER` P, `build` M, `scramble` M, `check` P, `player [null]` M, `side [FIRST LAST]` M,
`odds N|U|L|R|S dev|final [null]` M.

Seven ideas nobody had tested (`seven.md`; results in `PROJECT_STATUS.md`, "Seven ideas nobody had tested"), after `back.py squads`: `fetch_world_cups.py ENV_FILE`, one folder up, P; `seven_data.py FOLDER DATASET` P; `seven.py` M: `build`, `scramble DAY PLANTED`, `ahead`,
`dev MODEL [null]`, `final MODEL`, `after MODEL`.

All of the above taught only by the seasons that have the data (`recheck.md`; results in `PROJECT_STATUS.md`, "The learners rechecked on the seasons that have the data"). `recheck.py`, M: `base` first, then `sets N|U|L|R|S [ridge|lightgbm]`, `europe old|new`, `cups`,
`shots shipped|full`, `why shipped|full`, `differ N|L`, `nothing N|U FIRST LAST`, `check [N|U|L]`.

A general model taught abroad by seasons with xG, then tuned to Norway (`tuned.md`; results in `PROJECT_STATUS.md`, "A general model, then tuned to Norway"). `tuned.py`, M, after `recheck.py base`: `correct shipped|full`, `whole ridge|lightgbm|network`, `why`, `nothing`, `check`.

The most promising signals as plain terms, no machine learning (`plain.md`; results in `PROJECT_STATUS.md`, "The most promising signals as plain terms"). `plain_terms.py build`, M, after `recheck.py base`; then P: `plain.py identity`, `terms`, `weights [both]`, `fit`, `fair` and `fair_score`, `nested` and `nested_score`, `luck`. `plain_box.py`, P: box share from the site's own file.

European matches as rating changes (`europe_rating.md`; results in `PROJECT_STATUS.md`, "Should UEFA's competitions move a club's rating?"). `europe_rating.py`, P: `surprises FOLDER`, `check`, `norway v9.1|leak-free`, `filter FOLDER SHARE`, `abroad`, `filter FOLDER .5 - DEAL`, `why`.

The statistics inside the ratings of Europe's leagues, and what they and recent play give the European odds (`europe_better.md`; results in `PROJECT_STATUS.md`, "Better ratings of Europe's leagues"). `europe_better.py`, P: `build FOLDER`, `check`, `choose`, `leagues`, `europe`, `recent`, `rest`, `live`; about a minute each. `build` needs `general/all2.npz`, `europe/stats.npz` and `v10/europe_home_2.json`.

The trees on the site (`data/europe_trees.json`, v10.0; `docs/operations.md`, "The European odds, once a summer"):

- `europe_qualifying.py export FOLDER` P, then `score` and `write` M.
