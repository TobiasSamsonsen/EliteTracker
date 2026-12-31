# Machine learning beside the two models (31 December 2026, research only)

Results in `PROJECT_STATUS.md`, "Machine learning beside the models". Nothing on the site uses this.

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
