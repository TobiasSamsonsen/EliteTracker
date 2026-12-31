# Machine learning beside the two models (31 December 2026, research only)

Results in `PROJECT_STATUS.md`, "Machine learning beside the models". Nothing on the site uses this.

`export_europe.py` (plain, then `final`) and `export_norway.py` run with the project's Python and write `data/raw/ml/`. The rest needs an
environment of its own, so that the project gets no new dependency: `pip install numpy scikit-learn lightgbm xgboost torch`. All from the repo root.

- `trees.py eu|no MODEL [final]`: LightGBM (`gbm`, `fix`), XGBoost (`xgb2`, `xgb3`, `xgb5`, `xgbfix`), random forest (`rf10`, `rf30`, `rf80`),
  extra trees (`trees`), logistic regression (`logit`) and a plain neural network (`mlp`). `fix` and `xgbfix` only correct the current model.
- `network.py SEED THREADS FIRST LAST EPOCHS MORE`: a network with ratings of its own for every club. It reads `all2.npz`: `all.npz` with
  OBOS-ligaen's matches from `no.npz` added.
- `blend.py TAG [final]`, `fixed.py`, `why.py`, `two_terms.py`: the blends, the fixed choice, what the trees use, and two plain terms instead.
