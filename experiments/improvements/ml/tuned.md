# A general model, then tuned to Norway, on the seasons that have the data

**Why.** The owner, 2026-12-31: "And how about a general model, then finetuned to Norway? Did you try that?" Yes, three times: general models with Norwegian matches weighing 6 times as much or a transformer trained on (nothing); half the model and half learners taught by every
league (2020-2024 -0.0042, 2025-2026 +0.0035; taught from 2015 on, xG or not); what 27 leagues teach about shots, xT and every statistic, put on Norway as it is or in one heap with Norway's matches (-0.0010 at best in Eliteserien; shots in OBOS-ligaen -0.0022, t -1.9). Never: taught abroad only by
seasons with xG, and then moved away from that only as far as Norway's own seasons with xG ask for. It bears on shots in OBOS-ligaen too, where the right seasons were too few to teach by themselves (`recheck.md`).

Written before any score. No odds. 2025-2026 has been scored in other rounds, so this is no clean test either.

## Rules

- **Taught by:** abroad 2021 on (matches with statistics, or with an xG history), before the season's first Norwegian match day; Norway's right seasons (Eliteserien 2021 on, OBOS-ligaen 2023 on). Abroad on `recheck.py`'s league baseline.
- **A. A correction** of the goal difference on v9.1 and on the leak-free model. Eliteserien: xT (13), every statistic (858). Both divisions: the 50 shot features. Ridge: abroad at 3 % as before, then Norway's own weights with a ridge towards those from abroad; how far they may move, as a share of the
  3 %: 0 (abroad as it is), 0.1, **0.3**, 1. Beside it Norway alone (from nothing, 3 %).
- **B. A whole model** of goal difference and total on the 75 ratings, form and rest features every league has: ridge, LightGBM, a network. Abroad; then tuned (ridge as above with 0.3; 40 more small trees on Norway's matches; the network trained on with a tenth of the step). Beside it Norway alone. Leaned on at 15, **30** and 50 %.
- **Main numbers, no choosing:** the bold settings, Eliteserien 2023-2026 (960) and OBOS-ligaen 2024-2026 (720). Everything else is printed. *Choice:* the lowest log loss on 2023-2024 in each division, scored on 2025-2026.
- **What tuning gives** is tuned against abroad as it is, the same matches.
- **Checks.** Noise in every result and xG from a season's first Norwegian match day on, at home and abroad, must change nothing predicted for it; a planted leak must be caught. Ten sets of made-up Norwegian results.
- It would be worth shipping by the relaxed bar if the main number is below 0 in a division and stays so on 2025-2026, on both baselines. Any use on the site needs the owner's yes and a new source (PitchAPI or NIFS each round), so a MAJOR version.

## Results

In `PROJECT_STATUS.md`, "A general model, then tuned to Norway". Whole models: no, and tuning adds nothing to them. Corrections: shots taught abroad help OBOS-ligaen 2024-2026 (main number -0.0036, t -2.4, on v9.1; -0.0049, t -2.4, on the leak-free model; 2025-2026 alone -0.0019 and -0.0017), nothing certain in Eliteserien.
Made-up Norwegian results: every setting loses 0.001 with the shot features and 0.001 to 0.003 with every statistic, so the test does not lean towards a gain. Added after the scores: `why`.
