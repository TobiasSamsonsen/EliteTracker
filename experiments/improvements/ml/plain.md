# The most promising signals as plain terms in the model

**Why.** The owner, 2026-12-31: "Check if we can gain anything from just adding the most promising signals to our model normally, not using machine learning". xT came in that way in v8.0: one weight. Shots were tried so once (`shots_model.py`): every constant refitted, 2021-2026 -0.0027 (t -1.5), OBOS-ligaen -0.0058 (t -2.4);
v9.1's constants kept, +0.0004. Those weights were picked on seasons without xG too, and only let shots into the slow ratings, not as recent form. Some of the replay's figures for 2023-2026 were seen there (shots at 0.3: -0.0008, t -1.0).

Written before any score. No odds. 2023-2026 has been scored for other forms of these signals, and the signals were picked because they did well then: a check of the form, not a clean test.

## Two plain forms

- **Weight:** the goals model learns from a match's xG and xT; a share z of that is replaced by the signal, in goals, at what one of it had been worth in the division before (as xT is). Only where the match has xG. Shots, shots on target (both divisions), touches in the box (Eliteserien).
- **Term:** one number a match, home less away, times one coefficient, added like missing regulars are (Elo points, 210 to a goal). For form it is what a side has *more than a side that good usually has*: x - (a + b * the model's goal difference). One coefficient and a, b by plain least squares.

| term | x | where | coefficient from |
|---|---|---|---|
| shot share | share of the shots, last 8 matches (half-life) | both | 27 leagues abroad |
| on target | shots on target for less against, last 8 | both | abroad |
| xG form | xG for less against, last 8: is it only form? | both | abroad |
| box share | share of the touches in the box, last 8 | Eliteserien | abroad |
| xT form | xT for less against, last 8 | Eliteserien | abroad |
| territory | field tilt, last 8 | Eliteserien | abroad |
| regular eleven | how often the eleven has been starting, over a month | Eliteserien | abroad |
| under 22 | starters under 22 | Eliteserien | abroad |
| first start back | starters on their first start after a long absence | Eliteserien | abroad |
| tournament men | starters who have been at a tournament | Eliteserien | abroad |
| heat | heat x the model's goal difference | both | Norway's right seasons |

## Rules

- **Right seasons** (`recheck.md`): abroad 2021 on, before the season's first Norwegian match; Norway's own picks from Eliteserien 2021 on and OBOS-ligaen 2023 on. A term is 0 outside them.
- **Scored:** Eliteserien 2023-2026 (960) and OBOS-ligaen 2024-2026 (720), together and apart, inside the engine of `market_oos.py`: on v9.1 as it is, and on the leak-free model (constants of each season fitted on the seasons before).
- **Main numbers.** Term: the coefficient as it comes, no picking in Norway. Weight: z of 0, 0.1, 0.2, 0.3, 0.5, the best on the right seasons before. Beside the term: how much of it Norway's own right seasons would have picked (0, 0.5, 1, 1.5, 2).
- **Goes on** if below 0 on both baselines, and on 2025-2026 alone. What goes on is refitted in full: every constant of the model and the new one together, each winter on the past alone (two starts, the better on the past), against the same without it. Several at once if several go on.
- **Worth proposing** if the full refit is below 0 too. The strict bar (t past 2, Holm over the 14) is reported beside it.
- **Checks.** With everything off, `market_oos.py` to the last bit. Noise in all results from a season's first day on changes no coefficient. What goes on is also dealt to random matches of the season, 2,000 times.

## What goes on (after the first scores, before any refit)

By the rule: the weights of shots, shots on target and touches in the box, and the term box share. The rest does not: shot share, on target and xG form as terms are above 0 on v9.1; xT form, territory, regular eleven, under 22 and first start back are too; tournament men and heat are not below 0 on 2025-2026.
Refitted: each of the four alone, and *both*, one weight for touches in the box in Eliteserien and shots in OBOS-ligaen (PitchAPI has no OBOS-ligaen). Touches in the box are on file for 52 matches before 2023, so a weight for them can hardly be picked before 2025.
