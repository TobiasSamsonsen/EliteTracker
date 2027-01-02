# Project Status

Decision log and research notes. What the code does and how to run it lives in
`AGENTS.md`; this file records *why* the numbers are what they are and what was tried
and rejected, so nobody re-runs a dead experiment.

## ⚠️ Decisions worth knowing

**parse.bot is gone.** The original scraper 404s for every tournament with a valid key.
fotmob replaced it; on Eliteserien 2026 the two sources agreed on every played result and
fixture date before the switch. `API_KEY` / `.env` are unused.

**elo-v2 changes predictions.** Ratings used to be re-seeded from the previous season's
final table. They are now one continuous replay from 2014, which is what makes a rating
history meaningful. It also changes who the model favours: with 11 years of evidence
Bodø/Glimt (1850) lead Eliteserien 2026 ahead of Viking (1830), where the old
single-season seeding had Viking on top.

**Ratings are not capped at 1700.** The seed ladder range (currently 1670–1330, fit by
backtest) is honoured by the *initial* seeding; a free-running ELO then moves beyond it.
Bodø/Glimt's climb from 1508 in 2015 to 1850 today is the model working, not drifting.

**Season shape is sampled by date, not by round.** Rounds are not chronological — the
furthest round reached jumps from 4 on 11 April 2026 to 15 on 15 April — so a round axis
would show results before they happened.

**Abandoned fixtures are dropped.** Eliteserien 2024 lists both the abandoned Rosenborg v
Lillestrøm of 21 July and its replay on 21 August, so the raw feed has 241 rows for a
240-match season.

**Rating trend uses a weighted average of the last 6 matches.** The table and team focus
arrows no longer use the simple delta between the current rating and the rating five
matches ago. Instead, each of the last 6 rating changes is weighted linearly
([0.1, 0.2, 0.3, 0.4, 0.5, 0.6] from oldest to newest) and divided by the weight sum
(2.1), so the result stays on the same per-match scale as the old diff. Thresholds were
re-tuned on the full replay corpus (48 teams, 11,568 matches): >6 strong rise, >1.5 rise,
>=-1.5 steady, >=-6 fall, otherwise strong fall. This produced a balanced spread across
the five categories (roughly 15-27% each) instead of most teams landing on steady.
The weighting is deliberately flatter than an exponential decay — recent matches matter
more, but a single outlier result cannot dominate the arrow.

## 🏷️ Model versions

`MODEL_VERSION` (`model/elo.py`) is `vMAJOR.MINOR` (`MOD-v8.1` where space is short), one bump per release
(a deployed change set), never per working step; rejected or unreleased work
takes no number. A release takes the largest bump any of its changes needs:

- **MAJOR** -- the model reads new data: a new source, signal or field.
- **MINOR** -- any other change to what the model publishes: a model term, a
  refit constant, a simulation rule (tiebreak, play-offs, strength shock),
  the run count, the random stream.

Revised in December 2026 (owner's call): until then a new term or refit
constant that moved the ratings or match odds was MAJOR too, and versions were
named `elo-vN`. Every version was renumbered under the new rule (new data:
xG 2.0, OBOS-ligaen xG 3.0, squad values and surfaces 4.0, xG on target 5.0,
play-off fixtures 6.0, penalty xG 7.0, xT 8.0); the old name is in the first
column, and code comments, older log entries, archived reports and
`careers.json` keep it. The kind column is under the old rules.
- **none** -- nothing the model publishes changes: new fields derived from
  unchanged numbers, presentation, documentation, data parsed but not read.

Written down in October 2026. Every published version, from git, with the kind
of change it was under these rules; the numbers stay as published (archived
reports and `careers.json` carry them).

| version | released | commit | kind | what changed |
|---|---|---|---|---|
| v1.0 (elo-v1) | 2026-08-09 | 2132d1e | first | seeded from the final tables, Elo replay, match odds, season Monte Carlo |
| v1.1 (elo-v2) | 2026-08-09 | 32110a7 | major | one continuous replay from 2014 instead of re-seeding every season |
| v1.2 (elo-v3) | 2026-08-09 | 1d067ec | major | draw model refit, 0.22/250 -> 0.26/375 (ratings unchanged, odds changed) |
| -- | 2026-08-09 | e827d6b, b07ea7f | minor, not bumped | simulation runs 10,000 -> 200,000 -> 50,000 |
| -- (elo-v4) | -- | never committed | -- | squad strength (injuries, lineups): investigated and rejected, yet given a number |
| v1.3 (elo-v5) | 2026-08-27 | 7f27347 | major | home advantage 75 -> 60, cross-season regression, gap-conditioned scorelines |
| -- | 2026-08-28 | 5083ab8 | minor, not bumped | rewound views simulated at 10,000 runs |
| v1.4 (elo-v6) | 2026-08-29 | 9c4ce9f | major | regression per division; seed ladder and regression refit together |
| v2.0 (elo-v7) | 2026-09-11 | 601437e | major | attack/defence goals model on xG; odds blended 50/50; its grid for scorelines |
| v2.1 (elo-v8) | 2026-09-13 | 85196ea | major | xG-informed Elo update (alpha 0.45); blend refit to 25/75 |
| v2.2 (elo-v9) | 2026-09-13 | 64b2928 | major | season-level finishing quality |
| v2.3 (elo-v10) | 2026-09-16 | 5d77044 | major | era-switched Elo, K 35 and alpha 0.50 from 2022 |
| v3.0 (elo-v11) | 2026-09-16 | 5d6d5e3 | major | OBOS-ligaen xG from Sofascore; served ratings = the model's; era per match |
| v3.1 (elo-v11.1) | 2026-09-16 | 1b73aa0 | major, numbered minor | modern K 35 -> 30, alpha 0.50 -> 0.30: every rating moved |
| v3.2 (elo-v12.0) | 2026-09-25 | 9724223 | major | xG margin in the Elo update, goals-model spread 1.10, strength shock 0.15 |
| v3.3 (elo-v12.1) | 2026-10-11 | 8e7c30c | minor | head-to-head tiebreak in the table and the simulation |
| v3.4 (elo-v12.2) | 2026-10-13 | fbbc061 | minor | season simulation on NumPy (a new random stream) |
| v4.0 (elo-v13.0) | 2026-10-16 | 28e49b1 | major | xG margin signed by xG; exact xG-implied score; squad-value offseason pull; early-season step; strength shock 0.20; surface edge in Eliteserien; play-offs simulated |
| v5.0 (elo-v14.0) | 2026-10-16 | 3909841 | major | keeping (xG on target, a club's last 45 matches) as the goals model's fourth part, its chances learnt 90 % from xG; the offseason pull per division (OBOS-ligaen 0.75 / 0.3); surface edge 10 -> 20 |
| v5.1 (elo-v15.0) | 2026-10-17 | adc21db | major | a club relegated into OBOS-ligaen keeps half its distance from the division's mean, toward a target set by its squad value (Elo 75 points per log value, its first use of squad values; the goals model its own value pull) |
| v5.2 (elo-v16.0) | 2026-10-17 | b571718 | major | the xG margin unclamped and 0.10 -> 0.12; late-season table stakes on the prediction (`model.stakes`), the season simulation reading them from each run's own table |
| v5.3 (elo-v16.1) | 2026-10-27 | c3dae7e | minor | the prediction's expected points the median of the simulated seasons' points, the mean breaking ties in the order (ratings and match odds unchanged; the backtest is under "xPts and the expected place as medians") |
| v5.4 (elo-v17.0) | 2026-11-21 | f73c54f | major | batches 2 and 3 of the model and simulation audits (batch 3: one shared play-off tie, finished seasons' play-offs as played, displayed average rates, `era_config`, payloads): published run-in stakes only for a side's next match (the later fixtures' odds change); the simulation's last tiebreak favours the club higher in today's table (a MINOR change, so the release is MAJOR) |
| v6.0 (elo-v18.0) | 2026-11-22 | e3d7c86, 4d78f9f | major | the running season's play-off matches fetched by `refresh` (`playoff_fixtures.json`): a played ladder match, and the tie once both legs are played, go as they went in every run; a played play-off match moves both clubs' Elo (new data the ratings read); with the follow-up commit, every season's play-off matches 2015-2025 (`research playoffs`) in the replay too, so every season from 2016 starts from ratings that saw the play-off before it, and the backtest and the calibration view rate them. Absorbs the unreleased elo-v17.1 (the play-off results alone); deployed in two pushes the same evening, one version on the owner's call |
| v7.0 (elo-v19.0) | 2026-11-26 | 297a4a2 | major | penalty xG counts 1.5 times in the xG the model learns from (the Elo update and the goals model's observation; `elo.PENALTY_XG_WEIGHT`, `model_xg`), read from npxG, which `xg.json` now holds for Eliteserien 2020-2026 (filled from the local shots for 1,608 matches; new data the ratings read). Also a red card's man advantage in the goals model's update (`ADConfig.man_advantage` 0.25, `attack_defence.man_advantage`; the Elo ratings untouched), read from the new `data/red_cards.json` (Eliteserien 2015 on, OBOS-ligaen 2015-2026; the refresh adds Eliteserien's from the match details it already fetches). Both shipped on the owner's call below the out-of-sample bar: see "Penalty xG at 1.5" and "Red cards" |
| v7.1 (elo-v19.1) | 2026-12-04 | 19531ca | minor | the published scorelines take their own grid: the match's level (half the two sides' summed attack - defence terms) stretched by `ADConfig.total_spread` 0.80 instead of `spread` 1.10 (`attack_defence.scoreline_rates`), used by `pricing.match_odds`, the season simulation's scoreline tables and the browser ports (`compare.js` `scoreGrid`, the model page). Ratings and match odds identical to the bit; scorelines, expected goals and the simulation's goal difference move. Kind is MINOR by the letter of the rules (neither ratings nor odds change), though a model term was added: see "The total's own spread" |
| v8.0 (elo-v20.0) | 2026-12-11 | ae6f8cd | major | PitchAPI's expected threat (xT) in the goals model's shot signal: (1 - 0.3) * xG + 0.3 * xT, xT put in xG units by the ratio of the two over the matches before (`ADConfig.xt_weight`, `pipeline.threat_table`, from `data/match_extras.json`), Eliteserien 2021 on (PitchAPI backfilled 2021-2024). Elo untouched. Eliteserien 2021-2026 -0.00236 log loss (t -2.25) at 0.3, out-of-sample pick -0.00293 (t -1.36). Version history 2016-2025 (`data/model_versions.json`): -0.00055 (t -1.96) on all 4,800 matches, -0.00121 (t -1.93) on the xG seasons; Eliteserien xG matches 2021+ 0.96607 against the closing line's 0.96619 (t -0.03; 0.9684 under v19). See "Team stats as separate signals" |
| v8.1 | 2026-12-11 | c5f4e86 | minor | table stakes fitted to the closing line of both divisions: 31 Elo (was 30), x 2.33 (72 Elo) when a side has two or fewer matches left (`model.stakes`, `STAKES_LAST_BOOST`; the season simulation reads the same). First version under the revised numbering: a refit (the OBOS-ligaen odds are research data the model does not read) |
| v9.0 | 2026-12-12 | e063be1 | major | the starting XIs on the odds: once PitchAPI marks both lineups confirmed (about an hour before kick-off; `data/lineups_confirmed.json`, refresh every 15 minutes), each side's missing regulars against its usual XI (half-life 8 matches) and the career-rating gap to their stand-ins (shrunk 696 minutes), each against the club's own load (half-life 16), move the prediction through the stakes term: 7.8 Elo a regular, 12.9 a unit of gap (the closing market's weights x 1.5; `model/lineup.py`). Eliteserien from a side's 6th match. Ratings untouched. Eliteserien 2021-2026 shipped backtest -0.00250 log loss (t -2.31), Brier t -2.43, RPS t -2.47. See "v9.0: the starting XIs on the odds" |
| v9.1 | 2026-12-19 | 88ddcec | minor | the play-off tie's first leg, once played, stands in every run that pairs its two sides (`Playoffs.first_leg`, `pipeline.playoff_first_leg`): only the second leg is simulated, on the aggregate. Ratings and match odds unchanged |
| v10.0 | 2027-01-01 | 10724dd, part two 966328e | major | new data in three places: half of the xG the goals model learns from in OBOS-ligaen is NIFS's shots (`ADConfig.shots_weight`); the odds, the season simulation's too, read the clubs' share of the play lately, touches in the two boxes in Eliteserien and shots in OBOS-ligaen (`model.box_share`); a club's matches in Europe move its ratings by half of what a league match would, against opponents rated by one rating of every club in Europe (`model.europe_rating`), which has a page of its own. Part two, later the same day: touches in the box, read for 27 of Europe's leagues and UEFA's own matches, stand for half of a match's xG in that rating (`europe_rating.seen_play`); the odds of UEFA's matches, which the version does not count, rest on it, follow every round by themselves and cover the qualifying. See "v10.0" and "v10.0, part two" |
| v10.1 | 2027-01-02 | 067d57c, the one rating e41dd1f | minor | one rating for every club in Europe, at home and abroad: the filters of `model.europe_rating` replace the Elo update and its winter pull in the tables, the history, the odds' rating half, the season simulation and the what-if page (`Divisions`, `career.Ratings`), on a scale where 1500 is the average of Europe's leagues; a European match moves both clubs and their leagues' levels. In the goals model a match in Europe counts 0.75 of a league match (0.5 before, and still for those before 2020), and the winter pulls Eliteserien's clubs 3 % toward the division's mean (12 % before), from the winter into 2021, those that were in Europe the year before not at all, with the mean held (`career.spared`). Worked on first with the last two in the Elo as well, which the one rating replaced before release. See "One number everywhere" and "v10.1" |
| v10.2 | 2027-01-02 | ef1ba8d | minor | in the run behind the ratings the leagues' levels in Europe move twice as fast and start twice as far apart by UEFA's coefficients (`europe_rating.RATED_LEVELS`). The odds of UEFA's matches keep the old two. Today's ratings move by a few points, the older ones more. See "v10.2" |

Unbumped commits that only added output fields (`position_points`, projected
goals, high-stakes swings, the pre-season view) or touched presentation were
right not to bump. elo-v13.0 was worked on as "v13.0" and then "v13.1" in the
working tree before these rules existed; as one release it is one number.

**Every version on the same matches (October 2026).**
`experiments/improvements/version_history.py` replays each release with its
own `src` (a git worktree of the commit above) on today's data, walk-forward,
and scores all of them on the same 4,800 matches 2016-2025 (both divisions);
the result is `data/model_versions.json`, which `calibration_payload` passes
to the model accuracy view without its closing-odds figures
(rerun it after each release: `predict` once per
version, then `combine`). v1 is seeded each season from the season before's
table, v2-v6 run the careers (the production path), v7-v12 the Elo/goals blend
the way each version's `research.cmd_run` scored it, v13 on `shipped_cards`.
Better than base rates = 1 - log loss / 1.06202 (always the overall home/draw/away
shares; the xG seasons -- the 2,140 matches with xG, Eliteserien
from 2020 and OBOS-ligaen from 2023 -- 1.06251; Eliteserien 1.05915). The closing line (power method) on the same
2,400 Eliteserien matches: 0.98758, 6.8 % better than base rates.

| version | log loss, all | better than base rates | Eliteserien | xG seasons | step on the version before (t) |
|---|---|---|---|---|---|
| v1.0 (elo-v1) | 1.03505 | 2.5 % | 3.0 % | 3.8 % | -- |
| v1.1 (elo-v2) | 1.03235 | 2.8 % | 2.6 % | 3.5 % | -0.00270 (-1.21) |
| v1.2 (elo-v3) | 1.01294 | 4.6 % | 4.7 % | 5.2 % | -0.01941 (-6.88) |
| v1.3 (elo-v5) | 1.01020 | 4.9 % | 5.0 % | 5.7 % | -0.00274 (-2.82) |
| v1.4 (elo-v6) | 1.01019 | 4.9 % | 5.0 % | 5.7 % | -0.00001 (-0.03) |
| v2.0 (elo-v7) | 1.00570 | 5.3 % | 5.5 % | 6.6 % | -0.00449 (-4.47) |
| v2.1 (elo-v8) | 1.00554 | 5.3 % | 5.5 % | 6.8 % | -0.00017 (-0.29) |
| v2.2 (elo-v9) | 1.00514 | 5.4 % | 5.6 % | 6.9 % | -0.00040 (-1.03) |
| v2.3 (elo-v10) | 1.00476 | 5.4 % | 5.7 % | 7.0 % | -0.00037 (-2.31) |
| v3.0 (elo-v11) | 1.00476 | 5.4 % | 5.7 % | 7.0 % | +0.00000 (+0.00) |
| v3.1 (elo-v11.1) | 1.00483 | 5.4 % | 5.7 % | 7.0 % | +0.00007 (+1.07) |
| v3.2 (elo-v12.0) | 1.00386 | 5.5 % | 5.7 % | 7.1 % | -0.00097 (-3.12) |
| v4.0 (elo-v13.0) | 1.00252 | 5.6 % | 5.8 % | 7.2 % | -0.00135 (-3.64) |
| v5.0 (elo-v14.0) | 1.00062 | 5.8 % | 6.0 % | 7.4 % | -0.00190 (-3.99) |
| v5.1 (elo-v15.0) | 1.00030 | 5.8 % | 6.0 % | 7.3 % | -0.00032 (-1.60) |
| v5.2 (elo-v16.0) | 0.99966 | 5.9 % | 6.0 % | 7.4 % | -0.00064 (-2.60) |
| v5.4 (elo-v17.0) | 0.99966 | 5.9 % | 6.0 % | 7.4 % | 0.00000 (0.00) |
| v6.0 (elo-v18.0) | 0.99960 | 5.9 % | 6.0 % | 7.5 % | -0.00006 (-1.10) |
| v7.0 (elo-v19.0) | 0.99934 | 5.9 % | 6.1 % | 7.5 % | -0.00026 (-1.01) |
| v8.0 (elo-v20.0) | 0.99879 | 6.0 % | 6.2 % | 7.6 % | -0.00055 (-1.96) |
| v8.1 | 0.99842 | 6.0 % | 6.2 % | 7.6 % | -0.00037 (-1.87) |
| v9.0 | 0.99773 | 6.1 % | 6.4 % | 7.8 % | -0.00069 (-2.34) |
| v10.0 | 0.99620 | 6.2 % | 6.4 % | 8.1 % | -0.00153 (-3.17) |
| v10.1 | 0.99637 | 6.2 % | 6.5 % | 8.2 % | +0.00017 (+0.42) |
| v10.2 | 0.99639 | 6.2 % | 6.5 % | 8.2 % | +0.00002 (+1.59) |

v10.1's rating half is another method in every season, so all 4,800 matches move: on the xG seasons -0.00091 (t -1.5), 0.97544, and on Eliteserien's own 0.96348 (8.8 %); the
seasons on goals alone give it back. Before the one rating it was 0.99613, -0.00007 (t -0.64). Its v10.0 run (v10.0's `src`) reproduced the stored row to the last digit.

v10.0's new data starts in 2021 (box share) and 2023 (shots), so most of the 4,800 matches move only with the
matches in Europe. The v9.1 run (main's `src`) reproduced v9.0's stored row to the last digit.

v9.0 gains on Eliteserien 2021-2025 alone, the matches with lineups on file: Eliteserien 0.99301 -> 0.99164,
its xG seasons 0.96847 -> 0.96618, now below the closing line's 0.96821 on the same matches (v8.1 was 0.00026
above it). On the xG seasons -0.00154 (t -2.34). Its v8.1 run (main's `src`) reproduced the stored row (RPS
0.20720 against 0.20721, rounding).

elo-v19.0 gains mostly on Eliteserien (penalty xG weighted where npxG is
known, and the red cards' man advantage): Eliteserien 0.99525 -> 0.99467,
its xG seasons 0.97184 -> 0.97094. The penalty weight alone scored 0.99938
(-0.00023, t -1.01); the red cards (goals model only) add -0.00004 on these
4,800 matches (with an Elo shift as well it was -0.00002). Its elo-v18.0 run (today's `src` with the weight at 1)
reproduced the stored row to the last digit.

elo-v18.0 gains through the play-off matches in the Elo replay (every season's
opening ratings); its v17.0 run reproduced the stored row to the last digit.

elo-v17.0 scores exactly as elo-v16.0 here: its changes (stakes on the published odds of a side's next match only, the simulation's last tiebreak) touch the odds of unplayed fixtures and the season simulation, not the walk-forward odds of the 4,800 past matches. elo-v16.1 is not scored (the match odds are unchanged).

elo-v11 shows nothing because its gain was data (OBOS-ligaen xG), which every
version reads here; elo-v10 needed its era switch passed explicitly, as its
production did. From elo-v1 to elo-v16.0 the model closed
81 % of its gap to the closing line on Eliteserien.
The xG seasons gain the most (3.8 % -> 7.4 %; the jump at elo-v7, the goals
model on xG), and their line ends above the closing line's, but that line is
Eliteserien over every season. Like for like, on Eliteserien's
1,440 xG-season matches: elo-v16.0 8.0 % better than base rates, the
closing line 8.3 %; the gap there is about half the 2016-2025 one.
The chart pairs the lines that way: its xG line is Eliteserien's xG seasons
(no OBOS-ligaen odds here), each Eliteserien line with a dashed closing line
in its colour on the same matches; both divisions' xG seasons stay a key
figure.

## 🔬 elo-v3: what the backtest found

Fitted with `model/backtest.py` on 2019-2026 (3,623 scored matches, walk-forward, no
leakage). Baseline elo-v2 scored 1.01754 log loss against 1.06015 for a constant
base-rate predictor — a real but thin edge — while its calibration error was 0.0396
against the constant model's 0.0043. That pointed at the probability mapping, not the
ratings, and that is where the whole gain turned out to be.

**Shipped: the draw model, refitted.** `draw_base` 0.22 → 0.26, `draw_scale` 250 → 375.

| | log loss | Brier | hit | calibration |
|---|---|---|---|---|
| v1.1 (elo-v2) | 1.01754 | 0.60443 | 51.97% | 0.0396 |
| v1.2 (elo-v3) | **1.00173** | 0.59819 | 51.97% | **0.0154** |

−0.0158 log loss, paired t = −4.98, and it holds in both halves (−0.0202 on 2019-2022,
−0.0109 on 2023-2026). The hit rate does not move: every bit of the gain is calibration,
none is better discrimination. **Ratings are byte-identical to elo-v2** — this is a
probability-only version bump, so stored ratings and career histories are untouched.

The old constants came from eyeballing 255 matches of a single part-season, which made the
draw model far too narrow.

**Tested and rejected — each of these looked good until it was measured properly:**

- **Margin of victory** (538-style damped log, plain log, √, linear caps, over a 120-cell
  K grid). Every form was *worse* than the baseline at its own best K. Norwegian margins
  are mostly noise: of 5,543 matches, 1,323 were draws and 2,060 were one-goal games, with
  only 159 at 5+ goals.
- **Goals as repeated mini-contests.** Tested literally, 84 settings, including fixes for
  the 0-0 problem (a goalless draw otherwise produces *no update at all*) and both
  sequential and simultaneous variants. Best solo result −0.0036 at t = −1.56, and its own
  control showed ~87% of that was recalibration rather than the goal information. Stacked
  on the final config it is **+0.0018 worse**. Algebraically it reduces to a goal-difference
  ELO, and 8.3% of its updates move the match *winner* down.
- **Home advantage 75 → 50** and **inter-season regression to the mean (0.15)**. Both real
  against elo-v2 in isolation, but ~90% redundant with the draw fix: marginal t = −0.46 and
  −0.16 once the mapping is refitted, and the sign flips between halves.
- **The autocorrelation damper** was the clearest trap: worth −0.0030 alone, but
  **+0.0031 worse** inside the stack (t = +3.40). It is a duplicate of the calibration fix
  and overshoots into under-confidence.
- Also rejected: dynamic K, EWMA form, per-league / per-season / per-team home advantage
  (including a COVID-seasons term — even an oracle version hurt).

The lesson worth keeping: four of these looked like wins against elo-v2 alone, and three
of them were the same calibration fix in disguise. Anything proposed next has to be
measured *marginally*, with the mapping refitted on both sides.

## 🎲 How many simulations a season needs

Measured, not guessed. Monte Carlo error falls as 1/√N, so the question is where it stops
mattering — and that is set by the model's own accuracy, not by the arithmetic. elo-v3's
calibration error is **1.54 percentage points**; sampling error well under a fifth of that
is already invisible.

Worst single grid cell, against a 4,000,000-run reference (Eliteserien 2026, 111 fixtures
remaining, six seeds per row):

| simulations | RMS error | worst cell | title % error | time per league |
|---|---|---|---|---|
| 10,000 | 0.209 pp | 1.31 pp | 0.54 pp | 0.07 s |
| 50,000 | 0.096 pp | 0.50 pp | 0.40 pp | 0.37 s |
| **200,000** | **0.045 pp** | **0.23 pp** | **0.17 pp** | **1.43 s** |
| 1,000,000 | 0.022 pp | 0.11 pp | 0.07 pp | 7.2 s |
| 10,000,000 | ~0.007 pp | ~0.04 pp | ~0.02 pp | ~72 s |

**Settled on 50,000** for the live projection. Its worst cell is 0.50pp — a third of the
model's own error, and half of one displayed digit now that the table rounds to whole
percent. Past that, each halving of sampling error costs four times the wait and buys
precision beneath both the display and the model. 10,000,000 would be two orders of
magnitude finer than the model can justify, for two hundred times the wait.

Also set from the same curve: **10,000** per history snapshot (a trend line read off a
chart, ~20 per league). Rewound views cut both the history to 2,500 × 8 *and* the grid to
10,000 (see the note under "Monte Carlo error" above) — otherwise a rewound day costs six
seconds instead of one and a half. They are cached per date. Start-up is 5.1s; a rewound
day builds in ~1.8s at the old 50,000 grid, and faster now that the rewound grid is 10,000.

The simulation loop works on integer indices with a single packed sort key. Drawing a
scoreline per match (see `model/scorelines.py`) adds one RNG draw and a goal-difference
update per fixture, so throughput is now ~28k runs/second — 50,000 runs still finishes a
league in ~1.8s. Against a 1,000,000-run reference the worst grid cell at 50,000 is
**0.45pp**, a third of the model's 1.54pp calibration error, so the count is unchanged.

The table's title and relegation columns print **whole percent**. Sampling error at 50,000
is ±0.50pp and the model's calibration error is ±1.54pp, so a tenth of a percent there was
noise dressed as precision, and no achievable simulation count would have fixed it. The
em-dash threshold follows the precision, so a value that would round to a bare `0%` shows
as nothing instead.

**Update 2026-10-30:** every simulation is now 50,000 runs -- the live grid, the rewound
grid and each history snapshot. A league's grid takes ~0.14s at 50,000 (worst cell 0.63pp,
RMS 0.08pp against a 2,000,000-run reference; 10,000 was 1.36pp / 0.18pp), so the thinner
rewound grid (10,000) and history (10,000 live, 2,500 rewound) no longer saved enough to
justify their error. Rewound views take one history snapshot per matchweek (as the season mountain
reads them, `history.round_snapshot_dates`) instead of 20 sampled days; a late-season rewound
league report takes ~20s. The
figures in the older paragraphs and the CI table below are the earlier settings.
(See `pipeline.rewound_configs`.)

## 🩹 elo-v4: squad strength — investigated and rejected

The proposal: rate a club lower for a match when its best players are injured, suspended
or sold. Investigated properly — a full lineup corpus was fetched (**5,542 of 5,544
matches, both divisions, 2015–2026, 100% coverage of both starting elevens**) and three
formulations were backtested. All three failed, and a ceiling calculation says no version
of this could have worked on this data.

**The ceiling is the whole answer.** A squad-strength term shifts a club's effective
rating by some amount each match; the spread of that shift caps what it can buy. Injecting
a *random* shift of the same spread measures the cap directly, because a perfectly
informative adjustment gains at most what a random one of the same size loses:

| shift spread | ceiling on the gain | what it corresponds to |
|---|---|---|
| 5.5 Elo | 0.00018 | inferred player ability (ridge-APM) |
| 8.6 Elo | 0.00055 | the injury list — the deployable version |
| 13.8 Elo | 0.00161 | value of the starting XI, squad wealth removed |
| 17.0 Elo | 0.00252 | value of the XI, best case and leaky |
| — | **0.00635** | **minimum detectable effect (t = 2, n = 3,624)** |

Knowing the exact starting eleven of both sides, perfectly, is worth at most **0.0025**
log loss — about **40% of what it would take to distinguish from noise**, and a sixth of
what the elo-v3 draw refit was worth. The deployable version, knowing only who is unfit,
tops out at **0.00055**: 9% of the detection floor. The reason is that the scenario is
rare — 67% of team-sides have nobody from their top five missing, and only 1.4% have three
or more out.

**Measured results, all three negative:**

- **Inferred player ability** (ridge-regularised adjusted plus-minus over the corpus, no
  external data, no anachronism): honest walk-forward **+0.0050 worse**, in both halves,
  hit rate 0.5197 → 0.5124.
- **Market value of the XI**: a real, correctly-signed effect (t = +3.15) but only 17 Elo
  of spread on 22.5% coverage, best Δ = −0.0014 with a confidence interval spanning zero,
  and the sign flips between halves. Leaky by construction: fotmob serves one present-day
  value per player, so the anachronism premium can never be measured away.
- **Injury list**: holdout **+0.0028 worse**, and the feed is provably back-stamped —
  41.9% of `unavailable` entries name a player whose first appearance for that club comes
  a median **545 days later**. It is reconstructed after the fact, not as it stood.

**It is also unshippable regardless.** Upcoming fixtures return `lineupType: "unavailable"`
with an empty `starters` list — the eleven does not exist until about an hour before
kickoff. The site projects ~111 remaining fixtures, so the adjustment would be zero for
every one of them. (Re-tested in December 2026 with the XIs as they are named and repriced at lineup time,
and shipped: "v9.0: the starting XIs on the odds".)

**Re-tested on PitchAPI player ratings, VAEP/90 & xT/90 (2026-12-08, rejected).**
With PitchAPI `data/lineups.json` (432 Eliteserien matches across 2025–2026; 99.7–100%
starter coverage of minutes, FotMob rating, VAEP and xT), `model/player_strength.py`
and `experiments/improvements/starting_xi.py` ran a strict chronological, leak-free
re-test against `elo-v19.1` (warmed on 2025, mean starter prior 1,615 mins in 2026;
baseline 2026 `n = 192`: log loss `0.95903`, 2025 H2 + 2026 `n = 312`: `0.93500`).
The player tracker itself ranks real stars cleanly (Tripić `+1.157`, Hauge `+0.667`,
Sjøvold `+0.650`, Berg `+0.579`, Ceïde `+0.555`), yet **no starting-XI signal beat
`elo-v19.1` out of sample** (both `unseen_penalty = 0.0` and `0.5`, both club-delta
and raw XI):

| signal | 2026 best `k_elo` (Elo SD) | Δ log loss 2026 (`t`) | OOS fit 25H2 → 26 (`t`) | OOS fit 26 → 25H2 (`t`) |
|---|---|---|---|---|
| `composite` (delta, pen 0.5) | 0.0 (0.0) | `+0.00000` | `+0.00050` (`+0.54`) | `+0.00000` |
| `rating` (delta, pen 0.5) | 0.0 (0.0) | `+0.00000` | `+0.00273` (`+1.02`) | `+0.00000` |
| `vaep90` (delta, pen 0.5) | 0.0 (0.0) | `+0.00000` | `+0.00081` (`+0.44`) | `+0.00000` |
| `xt90` (delta, pen 0.5) | 400 (4.0) | `-0.00019` (`-0.25`) | `-0.00019` (`-0.25`) | `-0.00107` (`-1.22`) |
| `regularity` (8-match continuity) | 80 (10.9) | `-0.00039` (`-0.19`) | `-0.00039` (`-0.19`) | `-0.00038` (`-0.13`) |

This confirms `elo-v4`'s ceiling calculation: even with per-match VAEP/xT/rating data,
starting-XI variation adds at most `~0.0002–0.0004` log loss (far below noise and
`elo-v19.1` already captures club strength). `model/player_strength.py` is kept for
display/analytics (player leaderboards, MotM, rotation context) only, not the rating model.

**PitchAPI team signals & new-manager bounce (2026-12-08, exploratory on 2025–2026).**
Tested marginally against `elo-v19.1` (`experiments/improvements/pitchapi_signals.py`,
`data/match_extras.json` + `data/lineups.json`, 2026 `n = 192` baseline `0.95903`,
2025 H2 `n = 120` baseline `0.89654`, combined `n = 312` baseline `0.93500`):

- **Test A (rolling team EWMA as prediction-time shift) — rejected:** all 14 metrics
  (`xt`, `vaep`, `pv`, `field_tilt`, `box_entries`, `final_third_entries`,
  `progressive_passes`, `sca`, `xag`, `ppda`, `high_turnovers`, `big_chances`,
  `momentum`, `xg`) had `best26 k = 0.0` (every positive shift hurt 2026 log loss).
- **Test B (blending metric into the xG observation in Elo + Attack/Defence) — promising for `xT`:**
  scaling each metric on 2025 to match mean xG and blending `(1 - w) * xg + w * scaled_metric`
  gave a consistent gain in **both** halves for **Expected Threat (`xT`)**:
  - `xt` at `w = 0.10`: `Δ26 = -0.00158 (t = -1.50)`, `Δ25H2 = -0.00149 (t = -1.12)`, combined `-0.00155 (t = -1.87)`.
  - `xt` at `w = 0.20`: `Δ26 = -0.00298 (t = -1.41)`, `Δ25H2 = -0.00276 (t = -1.04)`, combined `-0.00290 (t = -1.76)`.
  - `xag` (`w = 0.10`: `-0.00094`, `t = -1.53`) and `big_chances` (`w = 0.10`: `-0.00113`, `t = -1.43`) were weaker.
  - Not shipped on 312 matches alone (needs a 2021–2024 Pro archive backfill to ~1,400 matches plus a variance-shrinkage control to confirm `xT` beats simple xG shrinkage).
- **Test C (new-manager bounce, 22 coaching changes in 2025–2026) — inconclusive:**
  `first 8 matches` (`n = 128` team-matches) showed `+0.214` xG residual (`t = +2.11`) and
  `+0.252` goal residual (`t = +1.60`), but `pts - xPts` was `+0.094 (t = +0.89)` and
  `first 5 matches` was `0.000` (likely regression-to-the-mean after a firing slump).

**Team stats as separate signals in the goals model (2026-12-11; xT shipped as elo-v20.0).**
This re-tests Test B of the 2026-12-08 PitchAPI team-signal test (blending a stat into the xG observation; logged with the PitchAPI UI work, not yet on main), with two changes: each stat is tried on its own, inside the attack/defence model only, and the weights are picked out of sample. Script: `experiments/improvements/team_stat_signals.py`; output in `experiments/improvements/out/`. Elo is untouched, and the baselines are the ones above.

Two ways in:
- **O** blends the stat into the xG observation at weight `w` from 0.1 to 1.0.
- **S** gives each club a second attack/defence pair, learnt from the stat (from xG before the stat exists), and adds `β·(att2 − def2)` to each side's log rate, β from 0.1 to 0.5.

Each stat is scaled to xG units using earlier matches only. `w` is picked on one half and scored on the other (both ways); "joined" means each half is scored at the other half's pick.

PitchAPI track, 12 chance and threat stats. Shares and style stats were left out: possession, field tilt, PPDA.
- **S, the separate ratings, hurts for every stat** (joined Δ log loss +0.002 to +0.010). Its xG control hurts too (+0.0018).
- **The shrink control** (O blended toward each side's mean xG) gives +0.0037. Smoothing the observation buys nothing.
- **Best O cells, joined out of sample (log loss, Brier and RPS t):**

  | stat | Δ log loss | Brier t | RPS t |
  |---|---|---|---|
  | `shots_inside_box` | −0.00720 (t −1.29) | −1.29 | −1.44 |
  | `xt` | −0.00632 (t −0.94) | −1.02 | −1.08 |
  | `xag` | −0.00583 (t −1.08) | −0.86 | −0.97 |
  | `big_chances` | −0.00448 (t −0.85) | | |

  `vaep_off` and `pv` are null. `box_entries`, `passes_into_box`, `shots_on_target` and `final_third_entries` flip sign between the halves.
- **Permutation null:** shuffling `shots_inside_box` within each season (20 draws) gives mean +0.0005, sd 0.0024. None of the draws reaches −0.0072.
- **But:** every winner picks `w` = 0.75–1.0, which means replacing fotmob's xG outright. **PitchAPI's own xG** (correlation 0.992 with fotmob's) at `w = 1` also gains −0.00225 (t −1.41). Part of the gain is a second provider's xG, not the stat.
- **On Test B:** xT's old in-sample −0.00155 (t −1.87, `w = 0.1`) becomes −0.00632 (t −0.94) once picked out of sample.

fotmob shot track: Eliteserien 2020–2026, scored on 2021–23 (`n = 720`) and 2024–26 (`n = 648`). Four stats were derived from the shot rows: shots, shots on target, open-play xG, and chances of xG ≥ 0.3.
- **Every O cell was worse:** +0.0006 to +0.0014, both halves positive.
- **Every S cell was null or worse;** the best was −0.00014, inside its permutation null.
- With five times the sample, these stats add nothing beyond xG.

Verdict:
- **Nothing ships.** The one candidate, PitchAPI's box-shot or xT picture in place of fotmob's xG, sits at t ≈ −1.3 on 312 matches.
- The PitchAPI archive before 2025 returns `403 PLAN_UPGRADE_REQUIRED` (checked with one request for 2023), so the backfill that could settle it needs a paid plan.
- Re-test when the 2027 season adds about 240 matches.

**The same test on 2021–2026 PitchAPI data (2026-12-11, a ship candidate).** A one-month Pro plan opened PitchAPI's archive, so `research pitchapi` backfilled 2021–2024. `match_extras.json` now covers 1,392 Eliteserien matches. Same script, track `PL`: halves 2021–23 (`n = 720`, baseline 0.97412) and 2024–26 (`n = 672`, baseline 0.96484); weights picked on one half and scored on the other.
- **Controls are null.**
  - Shrinking xG toward its running mean: +0.00004.
  - Second ratings learnt from xG: +0.00059.
  - **PitchAPI's own xG** blended in: +0.00016 (t +0.49).
  - So the 312-match gain that a second provider's xG also produced has gone. What remains is the stat itself.
- **O xt** (`w` picked 0.75 and 0.5): −0.00175 (t −0.53) on 2021–23, −0.00420 (t −1.55) on 2024–26.
  - Joined: **−0.00293 (t −1.36), Brier t −1.66, RPS t −1.83**.
  - In sample the curve peaks at `w = 0.5` (−0.00307) and falls back at 1.0 (−0.00186).
  - Shuffling xT within each season (20 draws): mean +0.00009, sd 0.00037. None reaches −0.0029.
- **The same family**, negative on every score in both halves:
  - `passes_into_box` −0.00255 (t −1.40);
  - `box_entries` −0.00214 (t −1.09);
  - `shots_inside_box` −0.00149 (t −1.01);
  - `sca` −0.00119 (t −0.84).
  - Averaging xT with PitchAPI's xG: −0.00300 (t −1.60), RPS t −2.00.
- **Null or worse:** `vaep_off`, `pv`, `xag`, `big_chances`, `shots_on_target`, `final_third_entries`, `touches_opp_box`.
- **Separate ratings (S):** null for every stat.
- **Verdict:** misses the |t| ≥ 2 bar. It is consistent on all three scores, in both halves and at the out-of-sample pick, so it is the owner's call. Shipping means the goals model reads PitchAPI's xT for Eliteserien.
  - The free plan covers the running season, so refresh keeps it fed.
  - OBOS-ligaen has no PitchAPI data and would be unchanged.
  - The weight would be about 0.4, shrunk from the 0.5–0.75 picks.
- **Downgraded the same day on a burn-in check.** xT first enters the ratings on 2021-06-24, once 60 earlier matches fix its scale.
  - Per season at `w = 0.25` / `0.5`:

    | season | w 0.25 | w 0.5 |
    |---|---|---|
    | 2021 | −0.00343 (t −2.44) | −0.00647 (t −2.31) |
    | **2022** | **+0.00228 (t +1.11)** | **+0.00553 (t +1.35)** |
    | 2023 | −0.00316 (t −1.42) | −0.00511 (t −1.15) |
    | 2024 | −0.00422 (t −1.76) | −0.00701 (t −1.48) |
    | 2025 | −0.00102 (t −0.47) | −0.00069 (t −0.16) |
    | 2026 | −0.00312 (t −1.22) | −0.00508 (t −1.00) |

    Five of six seasons are negative. 2021, the burn-in season, is the strongest, so burn-in did not weaken the first half; 2022 did.
  - Scored from 2022 at a fixed weight:
    - `w = 0.25`: −0.00180 (t −1.76), Brier t −2.00, RPS t −1.94.
    - `w = 0.5`: −0.00236 (t −1.17).
  - Picked out of sample on 2022–23 | 2024–26, joined: only **−0.00054 (t −0.27)**.
    - 2022–23 picks `w = 0.75` and is positive there.
    - The other stats in the family are null on this split too.
- **Full retune, Eliteserien 2021–2026 only (2026-12-11).** `experiments/improvements/full_retune.py` re-picks 27 knobs together by coordinate descent: the modern Elo config (from 2022, the era boundary), penalty xG, every outcome knob of the goals model, the Elo/grid blend, and xT's weight.
  - Tuned on one half, scored on the other; 1,310 runs. Every knob moves the score.
  - **Retuned without xT is worse than shipped out of sample:** +0.00121 (t +0.64). The halves disagree on the Elo step, `draw_scale`, both offseason regressions, `finishing_regression` and `early_boost`. On roughly 700 matches the full retune fits noise.
  - Knobs that agree in all four descents: Elo `draw_base` 0.22, goals `home` 0.26, `base` 0.30, `alpha` 1.0, `keeping_weight` 1.0, `man_advantage` 0.35. These are leads for a 2016+ re-test, not evidence.
  - **Retuned with xT:** both halves pick `w = 0.5`. Out of sample against shipped: −0.00135 (t −0.46), Brier t −0.82, RPS t −0.86. Against retuned-without-xT: −0.00256 (t −1.13), Brier t −1.38, RPS t −1.41.
  - In sample, tuned and scored on the same half, every row looks like a win (t −2.4 to −2.9). That is the overfit the out-of-sample rows remove.
- **Revised verdict:** not shipped as a clean candidate. In sample a small weight (0.2–0.25) still helps 2022–26, but the out-of-sample pick does not hold up once 2021 is left out. Re-test with 2027.
- **Shipped on the owner's call (2026-12-11):** xT at 0.3 on the shipped settings, Eliteserien only, as elo-v20.0 (`ADConfig.xt_weight`). At 0.3, Eliteserien 2021-2026: -0.00236 (t -2.25, in sample for the weight), Brier t -2.49, RPS t -2.63; it misses the out-of-sample bar, as penalty xG x1.5 did in elo-v19.0.


Sample size needed to detect the best (leaky) effect at t = 3: **n ≈ 12,950**. The entire
replayable history of both Norwegian divisions since 2015 is 5,542 matches.

By-product worth remembering: `https://www.fotmob.com/api/data/matchDetails?matchId=<id>`
returns the same content as the match page at 313 kB against 1.19 MB — roughly a quarter
the bytes, and far less gzipped. Nothing currently fetches match detail, but that is the
route if anything ever does.

**Squad coverage for the club view (2026-12-12, display only; no model change).** What a club loses when
a regular is out, for the squad tab's coverage card (`model/squad_depth.py`, `team.js` `teamDepth`).
Research in `experiments/improvements/squad_coverage.py` on 2025–2026 Eliteserien (432 matches, PitchAPI
lineups, fotmob npxG and today's fotmob squads with value, age and positions):

- *FotMob rating is a poor measure of a backup.* Odd/even matches within a player-season (`n = 544`):
  split-half `r = 0.46`, one 90-minute rating scatters `0.75` around a player's level against a `0.27`
  true spread, so a season rating is half signal at `696` minutes. It depends on role (2026 league means:
  keepers `6.71`, centre-backs `6.83`, full-backs `6.95`, strikers `7.11`, central midfield `7.15`, wide
  `7.17`) and on the club (`0.75` of a club's offset carries to its players).
- *Prior for a low-minute player* (2026 first half -> second half, prior weight 696 min): position mean RMSE
  `0.446` against replacement level (the old card's prior, 270 min) `0.495`; adding value and age lifts the
  correlation from `0.323` to `0.386`.
- *What moves a club's results within its season* (npxG difference; club strength from the pre-match Elo,
  each XI against the club's own usual XI so far, chronological, `n = 332`): coach's choice (start rate
  when in the matchday squad) `+0.121` per unit (`t 2.14`); usual starters missing `0.074` npxG each
  (`t 2.53`), about 12–15 Elo (100 Elo = `0.49` npxG); rating `-0.002` (`t -0.02`); market value
  `+0.025` (`t 0.34`, 2026 only, `n = 143`). Selection counted from alternate matches instead looked twice
  as strong (`t 3.6`, goals `t 6.3`): coaches drop players after bad results, so only earlier matches count.
- *Clubs do not measurably differ in what an absence costs.* Club-season slopes on missing regulars (32):
  SD `0.187` against a sampling SE `0.218`, true spread indistinguishable from zero; strong clubs lose no
  more per absence (`-0.018` npxG per 100 Elo, `t -0.77`); no depth measure predicted the loss (coach's-
  choice gap `-0.043`, `t -2.95`, the wrong way; rating gap `t -1.45`; backups with 450+ minutes `t 0.57`).
- *Usual starters missing per match:* 0: 2 %, 1: 12 %, 2: 26 %, 3: 25 %, 4: 19 %, 5: 12 %, 6+: 5 %;
  mean `3.05`. A full reserve side never happens, so the card measures one absence at a time.

Rejected for the card: the first version (backups' ratings on the league scale, 0–100, each player counted
in every line he could play; Molde top), coach's choice alone (Molde top again: it rotated most, while
Glimt's backups rarely start), raw or role-blind ratings (a striker came out as the best cover for a
centre-back), and a second version that ranked clubs by the loss itself (Glimt last while 60 Elo clear) and
gave each place the best-quality backup (Bjørdal for Tripić).

*Rework (same day): who the coach sends in, and the club's Elo after the loss*
(`experiments/improvements/squad_replacements.py`, walk-forward from each club's 6th match):

- *Usual XI half-life* (share of the starters h matches ahead it names): no recency `0.662 / 0.616 / 0.572`
  (h 1 / 4 / 8), 8 matches `0.714 / 0.641 / 0.588`, 3 matches `0.759 / 0.665 / 0.601`, 1 match
  `0.804 / 0.680 / 0.606`. Shipped 3: nearly as good eight ahead, and one rotated match does not flip it.
- *Stand-ins* (each match's missing regulars paired with its newcomers by role, 1788 pairs; scored on the
  newcomer): the coach's recent picks for that regular plus his trust in the role, top-1 `0.470`
  (log-lik `-2.430`); trust in the role only `0.420`; past picks only `0.327`; the old card's best-quality
  fit backup `0.394` even though it chose only from that day's matchday squad. History half-life 3 `0.470`,
  8 `0.421`, none `0.376`. Trust from neighbouring roles shared as a fixed 25 % tier `0.468` (`-2.466`)
  against `0.470` when weighed in with the role's own (0.35): the same accuracy, and a busy full-back no longer
  outweighs a centre-back's few old starts. Shipped: the tiered version.
- *Model signal:* missing regulars and the rating gap to their stand-ins, priced at lineup time, tested
  and shipped as v9.0 ("v9.0: the starting XIs on the odds", below).

Shipped card: quality = half role-adjusted rating, shrunk with 696 minutes toward a prior from club, value,
age and start share; half value for age; each in SDs within the role. The usual XI weighs recent matches
(half-life 3; an injured regular keeps his standing from his last start). Each place's stand-ins are the
coach's recent picks for that player plus one match's worth of trust in the role, a share per player; the
place loses the expected quality gap (0.5 SD more from a neighbouring role), scaled so the league's average
place loses 12 Elo, each stand-in capped at 40. The card shows the club's Elo with one out and its rank on
that, and a curve with 0–5 regulars out (a fixed-seed draw, no stand-in used twice) against the nearest
clubs. 2026, Elo with one out: Bodø/Glimt `1903` (`-19` per absence), Viking `1846` (`-14`), Rosenborg
`1728` (`-18`) ... Molde `1671` (`-8`), KFUM `1562` (`-7`). The spread between clubs comes from the quality
model; results cannot yet confirm it.

*On v9.0's weights (same day).* A stand-in now costs what the odds charge once the XIs are confirmed: 7.8 Elo
for the regular out plus 12.9 per point of career rating (FotMob rating against the role, shrunk 696 minutes;
`model/lineup.py`, carried on each squad row) the regular has over him; a place no one fits gets a newcomer
at the role's mean. The 12 Elo scale, the 40 cap and the off-role charge are gone, as the lineup term has
none; quality (rating and value) still picks the stand-ins. Why: the old 12 rested on one npxG fit (t 2.5),
the market's 5.2 per regular on t ~8, and the card and the lineup tag should agree. v9.0's formula over every
2021-2026 absence: mean 8.2 Elo (middle 80 % 4.2-12.3, max 20.6; keepers 7.0, centre-backs 8.7). The card's
176 places in 2026: quartiles 7.3 / 11.1, median 9.1, max 19.1, so the dots are blue under 7 and red over 11.
Elo with one out: Bodø/Glimt `1911` (`-10.1` per absence), Viking `1848` (`-11.6`), Rosenborg `1736`
(`-9.7`) ... Molde `1672` (`-7.1`), Start `1495` (`-8.8`); clubs now differ by 4.5 Elo per absence, not 12.

## 🧪 v9.0: the starting XIs on the odds (December 2026) - shipped

A re-test of elo-v4's squad strength, with the two things that sank it changed: the XI is now known before
kick-off (PitchAPI names it about an hour before, and the refresh reprices then), and the term is measured by
how the closing market, set after the lineups, reacts to it rather than inferred from ability alone.

- *First test, 2025-2026* (`lineups.json`, 347 matches, the shipped harness): pre-match Elo shifted by missing
  regulars against the club's own recent load. npxG per missing regular `+0.019` (t `0.62`) with a 3-match
  usual XI, `+0.049` (t `1.62`, about 10 Elo) with 8 matches; 1X2 log loss with the 8-match XI at 12 Elo per
  absence: 2025 `-0.0096` (t `-2.07`), 2026 `-0.0022` (t `-0.46`); fit 2025 -> 2026 `-0.0001`. Under the bar in
  2026; parked until odds could move at lineup time.
- *Re-test on 2021-2026.* PitchAPI's Pro plan backfilled 2021-2024 lineups into `data/lineups_archive.json`
  (960 matches). 1,129 matches with both sides 6+ played (usual XI half-life 3, load half-life 8):
  - *The closing market prices the XI* (market minus the walk-forward model, in Elo from home expected
    score, n 1,073): `5.4` Elo per missing regular (t `7.27`), positive every season (2021 `+7.4`, 2022
    `+2.8`, 2023 `+4.6`, 2024 `+3.3`, 2025 `+9.2`, 2026 `+3.6`); with the rating gap between the missing
    regulars and their stand-ins (career FotMob rating against the role, shrunk 696 minutes): `5.1` per
    regular (t `6.91`) and `7.6` per unit of gap (t `3.14`). The keeper alone adds nothing beyond the count
    (t `0.66`).
  - *npxG* (the model's Elo edge as the control): count `+0.030` (t `1.81`, about 6 Elo), gap `+0.163`
    (t `3.02`).
  - *1X2 log loss* (no xT; baseline `0.96470`): count at 6 Elo `-0.00168` (t `-1.92`), leave-one-season-out
    `-0.00045`; gap at 15 `-0.00109` (t `-1.58`); the market's weights as they are (nothing fitted on
    results) `-0.00206` (t `-2.38`), at half `-0.00114` (t `-2.62`); scale picked on five seasons, scored on
    the sixth, `-0.00278`.
- *Settings searched on the shipped model with xT* (`experiments/improvements/lineup_search.py`, one
  walk-forward pass for every variant, baseline `0.96231`). Grid: usual-XI half-life 2/3/5/8, load half-life
  4/8/16/none, prior 300/696/1500 minutes.
  - *Market regression* barely moves with the settings: `5.0`-`5.5` Elo per regular (t ~8) throughout, gap
    `4.4`-`11.7` (t `2.3`-`4.7`). Best R^2 at XI 8 / load 16-none (`0.082`-`0.083`; XI 8 / load 16 / prior 696:
    k `5.20` (t `8.04`), gap `8.59` (t `4.36`)); XI 3 / load 8 / prior 696 `0.072`.
  - *Log loss at the market's weights, scaled* (the scale is the one thing results pick): XI 8 / load 16 /
    prior 696 x1 `-0.00237` (t `-2.63`), **x1.5 `-0.00321` (t `-2.37`)**, x2 `-0.00381` (t `-2.12`); XI 3 /
    load 8 x1 `-0.00203` (t `-2.37`), x1.5 `-0.00273` (t `-2.13`). The best cells (XI 2 / load 4 / prior 300
    x3 `-0.00502`, t `-2.12`) win on 2021 and 2025 alone; past x1.5 the gain grows while t falls.
  - *Weights fitted on results* reach `-0.00528` in sample, but setting and weights picked on five seasons
    and scored on the sixth give `-0.00120` (t `-0.42`); the market's weights with a picked scale `-0.00256`
    (t `-1.08`). Fitting on results overfits; the market's own weights travel.
  - Shipped: the setting the market explains best (XI 8, load 16, prior 696) at its weights x 1.5 (7.8 Elo a
    regular, 12.9 a unit of gap): a regression on noisy features understates the market's reaction, and x1.5
    is the largest scale whose t stays over 2.
- *Shipped backtest* (`pipeline.prediction_shifts` in `shipped_cards`, the production code, against v8.1):
  Eliteserien 2021-2026 `0.96413 -> 0.96158`, **`-0.00255` (t `-2.39`)**, Brier t `-2.37`, RPS t `-2.46`; the
  1,111 matches with a shift `-0.00328`; by season 2021 `-0.0015`, 2022 `+0.0019`, 2023 `+0.0003`, 2024
  `-0.0054`, 2025 `-0.0090`, 2026 `-0.0015`. Mean |shift| 14.1 Elo (SD 17.6). Against elo-v4's ceiling (the
  exact XIs worth at most `0.0025` at a 17 Elo spread, both divisions): this reaches it on Eliteserien, as a
  spread of 17.6 Elo should, because the weights come from the market instead of from inferred ability.
- *Model view* (`research.calibration_payload`, Eliteserien xG matches 2021-2026, 1,376; v8.1 -> v9.0):
  log loss `0.96559 -> 0.96280` (the close, power method, `0.96619`; paired t against it `-0.15 -> -0.88`),
  Brier `0.57373 -> 0.57184`, RPS `0.2018 -> 0.20086`; calibration error `0.0072 -> 0.0100`. The value test
  (edges of 6 % or more): at the close 811 -> 793 bets, flat `+12.1 % -> +15.5 %`, Kelly `+15.9 % -> +19.0 %`
  on stakes, x6.13 -> x8.96, worst fall 44.9 % -> 45.7 %; edges 6-15 % flat `+2.8 % -> -1.1 %`, over 15 %
  `+18.9 % -> +31.4 %`. At Norsk Tipping's fitted prices 582 -> 568 bets, flat `+13.2 % -> +12.4 %`, Kelly
  `+13.9 % -> +14.7 %`, x3.24 -> x3.40. The close is set after the lineups, as v9.0's odds are.
- *Version history* (`data/model_versions.json`, 4,800 matches 2016-2025): `0.99842 -> 0.99773`, `-0.00069`
  (t `-2.34`); Eliteserien xG seasons `0.96847 -> 0.96618`, below the closing line's `0.96821`.
- *Live* (`refresh`): each played Eliteserien match's lineup with its ratings (`pitchapi.update_played_lineups`,
  into `lineups.json`), then `/lineups` for the matches kicking off within 90 minutes, kept only when PitchAPI
  marks both sides `confirmed` with eleven placed starters (`update_confirmed_lineups`, into
  `lineups_confirmed.json`; before that it serves `lineup_type: predicted`), asked again every run until
  kick-off. The fixture's odds, its card's tag ("Lineups for X: +N Elo") and the season simulation take the
  shift; the prediction game locks what is published at kick-off. A refresh that commits a confirmed XI
  restamps the live view (`pipeline.inputs_digest` hashes the coming fixtures' XIs and the lineups behind
  them), so the deploy reprices it, and Predict snapshots after every deploy. Checked on 12 December on
  matches elsewhere: PitchAPI serves `lineup_type: predicted` until the XIs are named and `standard`,
  `confirmed: true` once they are.
- *Data gap, filled from FotMob.* PitchAPI's 2026 Eliteserien list holds 200 of the 240 matches: nothing
  between 11 July and 9 August (40 matches; no paging or date filter finds them). PitchAPI's ratings and
  position ids are FotMob's (one match checked both ways: 23 players, mean difference `-0.009`, the rounding;
  every position id equal), so the 40 came from FotMob's match pages (41 requests, 4-8 s apart, 12 December),
  players under their PitchAPI id by name within the club (1,572 of 1,583 rows; the other 11 are five
  youngsters PitchAPI never listed, kept as `fm_<id>`). 2021-2025 were complete (two 2022-2023 matches lack
  an eleven). Re-scored: `0.96411 -> 0.96161`, **`-0.00250` (t `-2.31`)**, Brier t `-2.43`, RPS t `-2.47`;
  2026 `-0.0012` (t `-0.43`; was `-0.0015`), the others unchanged; 1,151 matches shifted, mean |shift|
  13.9 Elo (SD 17.5). The model view and version history above were measured before the fill (the version
  history ends in 2025, so it does not move).

## 🧪 2026-09 model research: goals models, ensembles, xG

Question: can more data beat elo-v6? Harness: `python -m elitetracker.research run`
(walk-forward, predict-then-reveal, per-match log loss so two models are compared
on exactly the same matches with a paired t-test; `|t| >= 2` is the bar).
Benchmark: Pinnacle/average closing odds from football-data.co.uk, overround-
normalised, joined to all 2,792 Eliteserien matches 2015–2026 (`data/odds_closing.json`).

| model (scored 2016+, n=5,120) | log loss | vs elo-v6 | t |
|---|---|---|---|
| v1.4 (elo-v6) | 1.00774 | — | — |
| closing odds (Eliteserien only, n=2,552) | 0.98468 | −0.0186 | −5.5 |
| Dixon-Coles, literature defaults (ξ=0.0065, 3-season window, ridge 0.05, weekly refit) | 1.01758 | +0.0098 | +3.9 |
| Dixon-Coles, tuned (ξ=0.01, 5-season window, ridge 1, refit every 3 days) | 1.01361 | +0.0059 | +2.5 |
| pi-ratings (λ=0.035, γ=0.7, draw model on the expected goal difference) | 1.02119 | +0.0135 | +5.2 |
| blend(elo-v6, tuned DC), weight refit per season from prior seasons | 1.00688 | −0.0009 | −2.6 |

On 2019+ (n=3,680): tuned DC +0.0037 (t +1.4, not distinguishable), blend −0.0012
(t −2.6), market gap +0.0189.

**Dixon-Coles — rejected as a replacement.** Every axis was swept (decay 0.002–0.025,
window 550–1800 days, ridge 0–4, refit cadence 3–14 days, promoted-club priors); the
best setting is still 0.6 pp of log loss behind elo-v6 on 2016+ and only level on the
recent window. Longer windows and heavier shrinkage helped, which says the goals
signal is noisy here — the same conclusion the margin-of-victory Elo tests reached:
Norwegian scorelines are mostly one-goal games and draws. `model/dixoncoles.py` was
deleted with this note; it is in git history if a later season warrants a re-test.

**pi-ratings — rejected.** Worse than DC at every learning rate (0.02–0.08) and
propagation (0.5–0.9); hit rate under 0.50. Deleted.

**Ensemble — measured, not shipped.** A geometric blend puts 75–95 % of the weight on
Elo (drifting toward DC over the years) and gains 0.09–0.12 pp with t ≈ −2.6 in
both windows and both halves. Real, but a tenth of what the elo-v3 draw refit was
worth, for the cost of a second live model (per-view Poisson fits in `build_site`,
a Poisson port in the browser for Compare Clubs, a second set of model-card
parameters). Not worth carrying.

**xG-informed Elo — measured, not shipped.** fotmob has per-shot xG for Eliteserien
from 2020 (nothing for OBOS-ligaen or earlier years); `python -m elitetracker.research xg`
scraped all 1,592 matches into `data/xg.json` (kept: 60 kB, and a re-scrape is 30
minutes of requests). The variant replaces the Elo result with
`(1−α)·result + α·xG-implied score` (P(win)+P(draw)/2 under Poisson goals at the two
xG values); α=0 reproduces elo-v6 to the bit. Pre-declared bar: −0.011 log loss
(the smallest effect n≈1,350 Eliteserien matches can detect at t=2).

| scored 2021+ | Eliteserien (n=1,352) | both divisions (n=2,720) |
|---|---|---|
| α=0.25, K=20 | −0.0013 (t −1.2) | — |
| α=0.5, K=20 | −0.0011 (t −0.5) | −0.0008 (t −0.7) |
| α=1.0, K=20 | +0.0036 (t +0.9) | — |
| K=28 alone | — | −0.0004 (t −0.4) |
| α=0.25, K=28 vs K=28 alone | — | −0.0018 (t −2.7) |
| α=0.5, K=28 vs elo-v6 | — | −0.0029 (t −2.5) |

xG on its own is worth about a tenth of a percentage point; with a faster K it reaches
0.3 pp, but K=28 is flat-to-worse on the long window (K 20–28 are within 0.001 on
2016+), so that combination is a post-hoc pairing chosen after seeing the numbers.
Below the bar, and it would add a fetch of match details to every refresh. Recorded,
not shipped; the model code is in git history.

**Squad market value — measured, not shipped.** Transfermarkt's season pages
(`/eliteserien/startseite/wettbewerb/NO1/saison_id/<season−1>`, likewise `NO2`; robots.txt
allows generic crawlers) list every club's total squad value *as it stood that season* —
checked on the 2017 Rosenborg squad, whose retired players show their 2017 values. All
24 league-seasons 2015–2026 joined to our team ids (`data/market_values.json`, 384
club-seasons, three name aliases). Within a division, log value correlates 0.51 with final
points over 20 league-seasons (0.48 using the previous season's page, so the same-season
values carry little end-of-season hindsight), so it looked like the missing prior for promoted clubs and for the
offseason pull. Walk-forward, three uses were tried on top of elo-v6:

| variant (scored 2016+, n=5,120) | vs elo-v6 | t |
|---|---|---|
| offseason pull toward `mean + β·z(log value)` instead of the flat mean, β=25–100 | −0.0002 to −0.0004 | −0.3 to −1.7 |
| same, using the previous season's values (leak-free) | −0.0004 to −0.0005 | −0.6 to −1.5 |
| promoted third-tier clubs seeded from value instead of the ladder floor | +0.0018 | +1.6 |
| in-season gap term γ·Δz(log value), γ=10 / 20 / 40 | −0.0001 / +0.0018 / +0.0112 | −0.2 / +1.4 / +4.4 |
| β=100 with a stronger pull (regression 0.8 / 0.7) | −0.0003 / +0.0001 | −0.3 / +0.1 |

Same picture on 2019+ (best −0.0007, t −0.8). The value signal is real but already
inside the carried rating: by the time a club's value has moved, its results have moved
its Elo. The one place it should have helped, clubs arriving from the third tier, it hurt
— the floor is the better prior. Recorded, not shipped; the experiment loop is
30 lines over `career.replay`'s logic and is described here well enough to redo.

**Attack/defence ratings — shipped for scorelines (elo-v7), not for outcomes.**
Two numbers per club on the log-goals scale, updated online after every match by
the goals scored above or below expectation (`model/attack_defence.py`: expected
goals `exp(base + home + attack − defence)`, Poisson grid with the Dixon-Coles
low-score correction). The step size is the only knob that matters; everything
else is flat within noise around home 0.22, cap 4, regression 0.88, ρ −0.05.

| scored 2016+ (n=5,120) | outcome log loss vs elo-v6 | exact scoreline −log p vs the empirical table |
|---|---|---|
| k=0.010 | +0.0059 (t +3.2) | −0.073 (t −9) |
| **k=0.015** | +0.0023 (t +1.5) | **−0.079 (t −10)**; total goals −0.019 (t −5), goal difference −0.024 (t −6) |
| k=0.020 | +0.0009 (t +0.6) | −0.077 (t −10) |
| k=0.025 | +0.0005 (t +0.3) | −0.075 (t −9) |
| k=0.06 (a typical Elo-like step) | +0.0109 (t +3.7) | −0.047 |

On 2019+ the hybrid's scoreline gain is −0.045 (t −6.7), in both halves and in both
divisions; top-4 coverage (the four scorelines the site shows) 37 % against 35 %.
The empirical table was rebuilt walk-forward from prior seasons only, so the comparison
is fair to it. A geometric blend of the two outcome models with weight 0.25 on Elo
(0.75 on the grid) was fitted by sweeping 0.0–1.0 in 0.05 steps; the grid carries
more weight because it is the better predictor. What ships is the hybrid:
P(scoreline) = P_elo(outcome) × P_ad(scoreline | outcome), in "Next up", in Compare
Clubs (computed in the browser from `report.model.attack_defence`) and in the Monte
Carlo's goal-difference tiebreaks. The table carries each club's expected goals for
and against per match versus an average side of its division.

**…and with xG, for outcomes too.** With fotmob's expected goals blended into the
observed goals (`alpha` 0.75; xG on target measured worse at every setting) and a
faster step for those matches (`k_shots` 0.05 against 0.015 for goals-only matches,
because the cleaner signal earns a bigger move), the attack/defence model on its own
beats elo-v6 on Eliteserien, and its geometric blend with the Elo odds (weight 0.25
on Elo, 0.75 on the grid, refit from 50/50) is the robust form. The scoreline model
gains nothing from xG (−0.002, within noise); the outcome model does:

| Eliteserien, outcome log loss vs elo-v6 | attack/defence alone | 50/50 blend with Elo |
|---|---|---|
| scored 2021+ (n=1,352) | −0.0088 (t −2.1) | **−0.0075 (t −3.6)**, both halves negative |
| scored 2022+ (n=1,112, one xG season of burn-in) | −0.0114 (t −2.5) | **−0.0087 (t −3.8)**, both halves negative |
| OBOS-ligaen 2021+ (no xG, goals-only step) | +0.0021 (t +0.7) | −0.0007 (t −0.5) |

Blend weight: 0.3 on Elo gives more log loss (−0.0105 on 2022+) with worse calibration,
0.7 less (−0.0059) with better; 0.25 was chosen before the sweep and stays. As shipped
(`python -m elitetracker.research run`): both divisions 2021+ −0.0041 vs Elo (t −3.2),
2019+ −0.0032 (t −3.0); on Eliteserien the gap to the closing line falls from +0.0189
to +0.0114 (2021+) and +0.0117 (2019+). The research CLI prints the shipped blend
beside Elo and the market. The refresh job tops up
`data/xg.json` for newly played Eliteserien matches (one request per match,
non-fatal), so the ratings keep moving on xG. Matches played within the last
2 days are re-fetched on every run because FotMob refines xG values after the
initial post-match scrape — older matches are cached permanently.

**Where the remaining gap is.** The closing line beats elo-v6 by 1.9 pp on both
windows, and the gap widens in the second half of each window (3 pp on 2024–2026).
Everything tried here uses only public results and shot data; the market's edge is
team news, motivation and money, none of which is in a results feed. A model that
consumes odds would close it, but only for matches that already have a market,
which is not the season-long simulation the site is for.

## 🧪 elo-v8: xG-informed Elo ratings + outcome blend refit

**xG-informed Elo ratings — shipped.** The Elo update's "actual" score blends the
binary match result with an xG-implied expected score: `actual = (1−α)·result +
α·xg_implied_score`, where `xg_implied_score = P(win) + 0.5·P(draw)` under
independent Poisson(home_xg) vs Poisson(away_xg). α=0.45 means a lucky win
(xG favoured the opponent) moves ratings 55% as much as a plain Elo update.
Where xG is unavailable (OBOS-ligaen, pre-2020), the binary result is used.

Fitted walk-forward on 2021–2026 (Eliteserien, where fotmob has xG), sweeping
α ∈ {0.0, 0.1, …, 1.0} × K ∈ {15, 18, 20, 22, 25, 28, 30, 35}, then a fine
grid around the sweet spot:

| α | K | log loss vs plain Elo | t |
|---|---|---|---|
| 0.00 | 20 | 0.00000 (baseline) | — |
| 0.25 | 20 | −0.00081 | −1.51 |
| 0.32 | 27 | −0.00248 | −2.89 |
| **0.45** | **20** | **−0.00235** | **−2.58** |
| 0.50 | 30 | −0.00316 | −2.47 |

The parameter landscape is flat α=0.30–0.50, K=25–31; α=0.45 with K=20 was
chosen for the smallest deviation from the existing K while clearing the |t|≥2
bar. The ratings themselves now carry the xG signal; the attack/defence layer
still adds its own on top for odds and scorelines.

**xG on target (xGoT) — investigated and rejected.** The xGoT/xG ratio was
proposed as a "shot effectiveness" metric: a team with a good striker converts
low-xG shots into dangerous on-target attempts (high xGoT/xG), while a team
with a bad striker wastes high-xG positions (low ratio). Measured:
- Per-match R²: xGoT predicts goals better than xG (0.59 vs 0.34), but this
  is already captured by the attack/defence model's xG blending.
- Year-to-year stability of the ratio: r = 0.060 (n=81) — essentially noise.
- Ratio predicts next-season overperformance: r = 0.021 — no signal.

The ratio is not a persistent team trait in Norwegian football; "finishing
skill" does not accumulate across seasons at this sample size.

**Outcome blend refit — shipped.** The geometric blend of Elo odds and the
attack/defence grid's odds was swept from 0.0 (pure grid) to 1.0 (pure Elo)
in 0.05 steps. Best at 0.25/0.75 (Elo/grid):

| elo weight | ad weight | log loss | vs 0.50 | t |
|---|---|---|---|---|
| 0.25 | 0.75 | 0.99515 | −0.00044 | −2.51 |
| 0.30 | 0.70 | 0.99515 | −0.00044 | −2.68 |
| **0.50** | **0.50** | **0.99559** | — | — |
| 0.70 | 0.30 | 0.99671 | +0.00112 | −4.07 |

The grid is the better predictor and should carry more weight. Same pattern
holds with plain Elo ratings (no xG in ratings), so it is not an interaction
with elo-v8.

**Combined improvement (2021+, vs plain Elo baseline):**

| model | log loss | vs elo | t |
|---|---|---|---|
| plain Elo (K=20) | 1.00055 | — | — |
| elo-v8 alone (α=0.45) | 0.99820 | −0.00235 | −2.58 |
| elo-v7 blend (50/50) | 0.99638 | −0.00417 | −3.19 |
| **elo-v8 + ad blend (25/75)** | **0.99475** | **−0.00580** | **−3.38** |
| Pinnacle closing line | 0.96695 | −0.03360 | — |

The combined model closes the gap to the market from +0.0189 (elo-v6) to
+0.0098 (2021+ Eliteserien). The remaining gap is team news, motivation and
money — none of which is in a results feed.

## 🧪 elo-v9: season-level finishing quality

**Season-level finishing — shipped.** Match-level goals/xG was too noisy to be
useful (every config made things worse); the season-level signal is clean and
persistent. Each team's cumulative `log(total goals / total xG)` over a full
season is stored and carried into the next season with regression (0.70 toward
the mean). The rating feeds into expected goals alongside the attack/defence
ratings:

    home: exp(base + home + attack[home] − defence[away] + finishing[home])
    away: exp(base + attack[away] − defence[home] + finishing[away])

Fitted walk-forward on Eliteserien 2021–2026 (where fotmob has xG):

| variant | log loss vs no finishing | t |
|---|---|---|
| no finishing (elo-v8 baseline) | 0.00000 | — |
| match-level log(goals/xG) | −0.00039 | −1.04 |
| **season-level log(goals/xG), reg=0.70** | **−0.00039** | **−1.04** |

The effect is strongest in the first season with xG data (2021:
d=−0.00320, t=−1.70); after that the attack/defence model captures the
signal through the blended observation. Year-to-year odd/even correlation
of the finishing rating: r=0.533 (n=81) — a real persistent trait, unlike the
xGoT/xG ratio which was noise (r=0.06).

The net improvement over elo-v8 is −0.00243 log loss vs Elo-only (t=−1.82),
modest but free: finishing is computed from data already in the refresh pipeline.
Combined with elo-v8's other gains, the total vs plain Elo is −0.00823
(t=−3.6). The model card and team focus page display the finishing stat.

**Match-sliding window — rejected (09-2026).** The shipped stat uses the
previous full season and never moves within it; a rolling window was proposed
to make finishing update gradually. A 30-round season makes a 30-match window
the season-level stat that slides match by match, blending last season's tail
with the current one. Measured walk-forward (whole sample plus the Eliteserien
xG matches 2021+ that the stat can actually move):

| variant | focused xG logloss | vs shipped |
|---|---|---|
| no finishing | 0.97628 | +0.00166 |
| **season-level reg=0.70 (shipped)** | **0.97462** | — |
| rolling 20 | 0.98976 | +0.01514 |
| rolling 30 | 0.98326 | +0.00864 |
| rolling 45 | 0.98130 | +0.00668 |

The window only ever approaches the season-level result as it grows
(20→30→45), never beats it; shipped vs rolling-20 is t=−4.81 on the whole
sample. A partial recent window (half last season, half this) is noisier than
the clean prior full season, and the attack/defence model already absorbs
in-season conversion changes through its blended xG observation.

## ❗ Known limits (also stated on the site)
- Ratings are held fixed for the rest of the season inside a simulation.
- Simulated matches draw a scoreline from the empirical distribution of real results
  (`model/scorelines.py`), conditioned on the win/draw/loss outcome *and* the pre-match
  rating gap, so a heavy favourite draws bigger scorelines than a slight one (real margins
  grow with the gap) and goal difference moves within a simulation. Tied finishes resolve on
  simulated goal difference, not today's. The rating-implied probabilities remain the sole
  driver of who wins.
- Clubs promoted from the third tier start at the ladder floor.

## 🧪 elo-v11: OBOS-ligaen xG from Sofascore — shipped

**The problem.** fotmob serves no shotmap for the second division, so
`fetch_match_xg` returned None for every OBOS match and both xG-driven parts of
the model — the attack/defence observation (0.75 xG + 0.25 goals, with the
faster `k_shots` step) and the xG-informed Elo update — were dead for sixteen of
the thirty-two clubs. Half the model ran on goals alone.

**Sofascore has it, from 2023.** Every finished OBOS fixture carries
`hasXg`, and the value is at
`GET /api/v1/event/<id>/statistics` under `key: "expectedGoals"`. Checked round
5 of every season: 2020–2022 report `hasXg: false` on all eight fixtures, 2023
onward on all of them. Coverage in the end: 2023 221/240, 2024 239/240, 2025
240/240, 2026 176/176 — **876 matches**, against 1,600 for Eliteserien.

**The 403 in the earlier note was stale.** Sofascore is reachable from plain
Python with a browser `User-Agent`; curl, urllib and the API all return 200. The
two-phase webfetch-and-cache workflow this file described is gone, along with
the `data/sofascore_cache/` tree and `scripts/sofascore_merge.py` it needed —
`sources/sofascore.py` fetches, joins and stores in one pass, and
`python -m elitetracker.research xg-obos` runs it in about eleven minutes.

**Joining the two feeds.** Sofascore knows nothing of fotmob's match ids, and
the club names differ ("Odds BK" / "Odds Ballklubb", "IK Start" / "Start",
"Aalesunds FK" / "Aalesund"). Dropping the club-type words (FK, IL, IK, BK, SK,
Fotball, Ballklubb, Oslo) and a trailing "s" makes every one of the 32 clubs
agree, and an ordered pair of clubs meets exactly once a season, so
`(home, away)` is a unique key. The stored score is then checked against the
event's, which is what catches a bad join: all 876 agreed. The four extra
"finished" events each season are promotion play-offs against third-tier sides
(Tromsdalen, Brattvåg); they match no fixture we hold and are skipped.

Entries are stored two values long, `[home_xg, away_xg]` — Sofascore publishes
no xG on target, and a zero there would be read as a real one by anything that
later prefers that signal. Sofascore's xG is on the same scale as fotmob's:
goals/xG per season runs 0.92–1.07 for OBOS against 0.93–1.20 for Eliteserien.

**What it is worth** (walk-forward, paired per-match log loss, shipped blend):

| scored | n | vs elo-v10 | t |
|---|---|---|---|
| OBOS 2023+ (the matches it touches) | 896 | **−0.01325** | −3.41 |
| both divisions 2016+ | 5,136 | **−0.00247** | −3.53 |
| OBOS 2016+ | 2,576 | −0.00461 | −3.40 |
| Eliteserien 2016+ (rating pool only) | 2,560 | −0.00031 | −0.96 |

Negative in all four OBOS seasons (2023 −0.0150 t−2.26, 2024 −0.0232 t−2.71,
2025 −0.0039 t−0.53, 2026 −0.0101 t−1.18) and in both halves. Five times what
xG bought on Eliteserien, because it replaces goals rather than refining them.
Most of it arrives through the goals model; the ratings alone are worth −0.0057
(t = −1.84) on OBOS 2023+.

**Also shipped: the served ratings are the model's own.** `build_report` brought
its season up to date with a second replay loop in `model/ratings.py` that
passed neither the shot table nor the era config, so the live table, the
fixtures' odds and the Monte Carlo ran on K=20 with no xG while the backtest
measured K=35 with it. The gap on 2026 was a mean of **12 Elo, up to 38** —
about five points of win probability on the worst club. That module now
delegates to `career.replay`, and the two agree to 0.07 Elo (rounding in the
stored career points). Nothing in the backtest could have caught this: it never
called the duplicate.

**And the era switch is per match.** `replay` chose one config per season from
`any(slice.league == "eliteserien")`, which meant OBOS matches from 2022 were
rated with the modern config despite elo-v10's note saying they were not. It is
now `era_config(league, season)`, passed to every replay as
`config_for(league, season)`, which also replaced three parameters
(`modern_config`, `boundary_season`, `boundary_league`) with one and is how each
sweep below varied a division on its own. The documented per-division rule was
then measured with the OBOS corpus in hand and is **worse**: +0.00027 log loss
on both divisions 2016+ (t = +2.11). The code was right and the comment was
wrong, so the comment changed.

### The refit: everything swept against the doubled corpus

Each knob varied alone, walk-forward, against the shipped model with the new
data; `|t| >= 2` and the same sign in both halves is the bar. **Nothing moved.**

| swept | range | best marginal | verdict |
|---|---|---|---|
| OBOS K × xG alpha | K 20–50, α 0–0.75 | K 50: −0.0004 (t −0.9) | flat 35–50; K=20 is worse (+0.0008, t +1.35). Keep 35/0.50 |
| Eliteserien K × alpha | K 25–45, α 0.40–0.60 | −0.0001 (t −0.6) | flat. Keep 35/0.50 |
| era boundary, per division | 2020–2024, never | −0.00008 (t −0.91) | noise. Keep 2022, both divisions |
| attack/defence `k_shots` × `alpha` | 0.03–0.07 × 0.55–1.0 | 0.07/0.85: −0.0003 (t −0.77) | 0.05/0.75 sits in the basin. Keep |
| outcome blend weight | 0.10–0.40 | 0.40: −0.00016 (t −0.59) | worse on both recent windows. Keep 0.25 |
| Elo home advantage | 50–120, and per division | 90: −0.00029 (t −0.86) | all of it in the early half, reverses in the late. Keep 60 |
| attack/defence home | 0.14–0.30 | 0.26: −0.00025 (t −0.79) | same early/late reversal. Keep 0.22 |
| draw model | base 0.22–0.30 × scale 300–450 | ±0.00007 | 0.26/375 is the optimum. Keep |
| draw model, OBOS only | base 0.24–0.30, scale 300–550 | ±0.00016 (t < 0.8) | the divisions draw at 0.236 and 0.241. One model |
| seed ladder × regression | spread 240–440, offset 8–20 | −0.00038 (t −1.89) | the 2014 seeds have washed out by 2016. Keep 340/14 |
| third-tier promotion floor | 1230–1480 | 1280: −0.00037 (t −2.17) | entirely early-half (14 of 17 such clubs arrived before 2021), exactly 0.00000 late. Keep 1330 |
| attack/defence newcomer / division gap | 0.05–0.30 / 0.15–0.35 | −0.0005 / −0.0002 | early-half only. Keep 0.15 / 0.25 |
| attack/defence `k`, `cap`, `rho`, `base` | 0.010–0.020, 2–∞, −0.12–0, 0.31–0.43 | ≤ 0.00006 | keep. `base` cancels out entirely — the ratings absorb it |
| finishing regression | 0.50–1.00 | −0.00001 (t −0.10) | keep 0.70. Turning it off costs +0.00063 |
| Elo rating scale (400) | 300–500 | 350: −0.00037 (t −2.65) | early-half only (late t −0.70). Keep 400 |

**Cross-season regression — the one live candidate, not shipped.** Removing the
offseason pull entirely (0.88 → 1.00) is worth −0.00023 log loss on both
divisions 2016+ (t = −2.04), negative in every window tried and in both halves
(early −0.00006 t −0.35, late −0.00041 t −2.54), with calibration error
0.00937 against 0.00985 and no rating drift (2026 spread sd 142 against 138). It
is not a season-start effect — rounds 1–3 show −0.00022 (t −0.44), the same as
the full season — which reads as eleven years of compounded shrinkage leaving
the ladder slightly too narrow rather than as the pull failing at the boundary.
Split by era and division, no part carries it: modern-only −0.00013, OBOS-only
−0.00007, legacy-only −0.00010.

Left at 0.88. The effect is 2% of the model's own calibration error and a tenth
of what OBOS xG bought, the first half is null, and `t` sits on the bar rather
than over it. One constant flips it if a later season sharpens the evidence.

### Keeping it current

`refresh` tops up both divisions: fotmob for Eliteserien, Sofascore for OBOS,
re-fetching anything played in the last two days because both sources revise xG
after the final whistle. A Sofascore failure prints and is skipped — the model
falls back to goals for a match without xG, so it must never block a refresh.

## 🎯 2026-09: the shipped model vs the market, and what could close the gap

How far the shipped elo-v11.1 (Elo + attack/defence blend, 25/75) is from the
Pinnacle closing line and *where* it loses. Everything here is the answer to
"can structure, not constants, close it?" — the constants are done (the sweeps
above found nothing worth shipping).

### The gap, current numbers

`python -m elitetracker.research run`, both windows (Eliteserien, where odds
exist):

| scored 2019+ (n=1,832) | log loss | vs market | t |
|---|---|---|---|
| Elo alone | 0.98931 | +0.01751 | +4.56 |
| **shipped Elo + AD** | **0.98039** | **+0.00880** | **+2.50** |
| Pinnacle closing | 0.97266 | — | — |

| scored 2022+ (n=1,112) | log loss | vs market | t |
|---|---|---|---|
| Elo alone | 0.97400 | +0.01640 | +3.31 |
| **shipped Elo + AD** | **0.96449** | **+0.00724** | **+1.59** |
| Pinnacle closing | 0.95889 | — | — |

The shipped model clears the |t|≥2 bar on 2019+ but not the recent window
overall; it clears on that window's late half (+0.0133, t +2.19). Elo alone is
behind the market everywhere.

### Where exactly the market wins

Bucket analyses over 2019+ (Eliteserien, 1,832 matches): **the model leaks
probability to the wrong side in three specific places.**

**1. Home wins.** Mean home probability: model 0.451, market 0.464, base rate
0.467. The model prices away wins at 0.312 against a 0.298 base; the market
0.296. On matches that end in a home win the model is on average +0.040 log
loss worse; on away wins it *beats* the market (−0.033). The home-away
calibration is a genuine, stable gap — per season the model's home mean sits
0.448–0.454 while the market runs 0.447–0.477 and tracks the actual rate.

**2. Big favourites.** Where the model's favourite has p≥0.7 it actually wins
83.5% of the time — an under-confidence of 7.9pp (market is also under-confident
there, 5.8pp, but by less). The market's edge concentrates in the extreme
buckets — model max-p in [0.6,0.7) costs +0.0158 vs the market, [0.7,1.0)
+0.0056, while the middle of the range runs +0.008 to +0.014. The market is
sharper exactly where homes and favourites overlap.

**3. Late-season matches.** The gap after midsummer (+0.0152/match) is more
than double the early-season one (+0.0068). The market has team news, form and
motivation; our ratings only move on goals and xG. The one season we beat the
market outright is 2022 (−0.0095) — noise, or a COVID restart stumping the
bookies; two-sided hindsight.

### What could close it — structure, not constants

All constants are at their measured optimum, so every idea below changes the
*inputs* a prediction is built from. None is shipped; each is a candidate with
its own honest test.

1. **Home advantage shaped by the rating gap.** The model's home mean is pinned
   at ~0.45 across every season while the market rides 0.447→0.477 and lands on
   the base rate. A single ×0.465 is a constant (already swept — flat). The
   untried version: the home term scales with how much better the favourite is,
   i.e. `home_advantage × (1 + β·fav_gap)`. Zero new data, one new knob, and it
   is exactly where the calibration gap concentrates.

2. **Favourite sharpening.** Under-confident at the top of the confidence range
   is a sharper-blend problem: currently one fixed blend weight (0.25) for every
   match. A weight that changes with the rating gap (more grid when the favourite
   is heavy) is the natural form. Risk: this is a tuned-at-the-margin parameter,
   the same trap as the K/α candidate — a forward split is mandatory.

3. **In-season team news through the calendar.** The late-season gap is money,
   motivation and rotation. fotmob already returns every kickoff date, so
   rest-days and congestion are computable now: days-since-last-match for both
   sides, plus the Thursday→Sunday pattern of European weeks (Norway's European
   sides are the big favourites this hypothesis applies to). Pure new data — the
   model currently ignores the calendar entirely.

4. **Populated from odds — closed and noted.** Consuming the closing line for
   matches that have one would mechanically close the measured gap, but the
   project's position is unchanged: that is not the season-long simulation the
   site is for. Recorded so nobody re-derives it.

**Bottom line.** The shipped model is within ~1pp of the closing line over the
long window (t +2.5) and ~0.7pp over the recent (t +1.6), it matches or beats
the market on away wins and near-even matches, and its remaining loss sits in
three buckets — home wins, big favourites, late-season — all consistent with
"the market prices information the model doesn't see". Three structural
candidates (shaped home term, gap-dependent blend, calendar-derived rest days)
are the honest shots at those buckets with data already in hand or one scrape
away. Nothing ships until a walk-forward says it does.

## 🧪 xPts and the expected place as medians (October 2026) -- shipped on request, evidence neutral

The prediction's expected final points (`expected_points`, the table's xPts and
the team view's tile) were the mean of the simulated seasons' points; they are
now the **median**, and the team view's expected place is the median place (the
first place whose cumulative chance reaches 50 %), where it would have been the
mean place. The owner expected the median to be the more accurate. Tested
before shipping, as the rules ask:

- **Method:** both servers on the same seed, so the same simulated runs, one
  returning the mean (the old code), one the median. Eliteserien 2019-2025, a
  report at about 25 %, 50 % and 75 % of each season (21 dates, 336 club
  forecasts), each scored against the club's actual final points and place.
- **Points:** mean MAE 4.578, RMSE 6.107, bias +0.069; median MAE 4.577, RMSE
  6.099, bias +0.006. By stage (MAE, mean / median): 25 % 6.077 / 6.054, 50 %
  4.521 / 4.509, 75 % 3.138 / 3.170. **No difference worth the name**: the
  distributions of a club's final points are close to symmetric, so the two
  agree; the median is a touch less biased.
- **Place:** mean MAE 1.760, RMSE 2.340; median MAE 1.717, RMSE 2.392. By stage
  (MAE): 25 % 2.259 / 2.196, 50 % 1.754 / 1.714, 75 % 1.268 / 1.241. The median
  place is a whole place, so it is nearer the truth on average (MAE -2.4 %) and
  a little worse on the large misses (RMSE +2.2 %): a trade, not a gain.
- **Verdict:** shipped as the owner asked, for the plainer reading (a total the
  club reaches in half the runs; a place it ends at or above half the time),
  not for accuracy, which the numbers do not show. Whole-number medians tie
  often, so the mean breaks ties in the predicted order.
- **Version:** the published xPts moved, so the release carrying this is a
  MINOR bump, elo-v16.1 (released with the team view redesign, 2026-10-27).
  The season mountain's "expected finish" facts still use the mean place.

## 🔧 Open items

**The European competitions' page (deployed 2026-12-30):** `/europa/`, the Champions League, Europa League
and Conference League from the league phase to the final (`simulation/europe.py`, `europe_view.py`, `europe.js`), one view per tab, the clubs'
own crests, and a page for every match (`europe-match.js`, `sources/europe_details.py`). Match odds, the forecast tab and the
entertainment rating ("Match value: the European matches") are on.

- [x] The bracket as one two-sided tree, the pages on a phone, and the clubs' card on the Overview, over the division between seasons
  (30 December 2026; no version, display only).
- [x] The bracket as one half until the last 16 is drawn: before it both sides of the two-sided tree were the same. After the draw the
  likeliest semi-finalists are each half's own; they were pooled over both (30 December 2026; no version, display only).
- [x] The chance of each place in the league phase, on the page and the Overview (30 December 2026, the owner's call: it says more than
  the place today). A model of its own, so no `MODEL_VERSION`; strengths as of 30 December, round two's model (log loss 0.9436 on
  the Norwegian clubs' matches; its stage chances of 2024/25 and 2025/26 said/was 0.37/0.40, 0.61/0.59, 0.83/0.84). The league phase
  ends on 28 January 2027; the results count until then, the strengths stay.
- [x] Match odds, the forecast tab and the entertainment rating (30 December 2026, the owner's call; numbers in "European matches,
  round two": 0.0229 log loss behind Norsk Tipping on 3,084 matches).
- [x] Round five's model on the page ("European matches: round five on the page").
- [x] The qualifying matches, on the page, the Overview and the club pages, and read by the refresh from July ("European qualifying on the page").
- [ ] July 2027: see that fotmob lists the first draws as this season's file has them, and how it writes a side not known yet (`parse_page` leaves
  out names that begin with Winner, Loser or TBD; not seen in a real list), and that fotmob serves the crests to the runner (not tried from there).
- [ ] The shots correction on v9.1, now for OBOS-ligaen alone (-0.0047 there; Eliteserien -0.0007 is noise, and shots add nothing to xT in 27 other leagues): ship it, or log it beside the model through 2027 first? The owner decides; it needs NIFS's shots after each round
  (one more request a match to an API the refresh already uses for attendance).
- [x] 35 % trees in the odds of the qualifying matches ("v10.0, part two").
- [x] The line-ups of the qualifying matches as a signal: tested 31 December 2026, no help ("The line-ups of the qualifying matches").
- [x] The strengths have a home in the refresh ("v10.0, part two").
- [ ] June 2027, before the first qualifying draw: the squads' prices, the weights and the trees for 2027/28 (`docs/operations.md`, "The European odds, once a summer"). Without it last season's go on.
- [ ] 26 February 2027: the last-16 draw; if PitchAPI is slow to list the ties, enter `draw`.

**The Norwegian clubs' European matches (deployed 2026-12-30):** fixtures and results on the
Overview and the club page, from PitchAPI (`sources/europe.py`), display only, no odds, no version. The qualifying is
fotmob's (PitchAPI lists the league phase and the knockouts only). A knockout tie settled on penalties shows the score alone, with who went on.
The odds are on the Europe page.

**Past Norsk Tipping odds (fetched 2026-12-25):** `research norsk-tipping-odds --seasons 2022-2026` added 836 matches to
`data/odds_norsktipping.json` (119 -> 955): Eliteserien 2023 238 of 240, 2024 238, 2025 239, 2026 all 240. FotMob has none
from November 2022 back, so that is all there is. The margins are steady (mean 6.9 %, 6.2-7.6 %), none of the 119 stored by hand
changed, and the fair chances are within 2 points of the closing line on average.
- [x] 1. The command, and the fetch.
- [x] 2. Read back. **Accuracy:** today's model replayed against Norsk Tipping on all 955: log loss 0.9513 against 0.9508
      (+0.0005, t +0.12): level. **The odds as published** (26 November on, 24 matches): 0.7997 against 0.7297 (t +3.95),
      Norsk Tipping clearly better. Not a logging fault: the replay on the same 24 gives 0.7843 (t +3.25), and the gap is spread
      over the last three rounds. About 1 % of the 24-match windows since 2023 are this bad. Worth a look at late-season
      information if it repeats in 2027.
      **The betting rules at the real prices** (891 matches with a closing price too, 2023-2026, flat units):

      | rule | bets | real prices | t | fitted prices | 2023 / 24 / 25 / 26, real |
      |---|---|---|---|---|---|
      | edge 6 % or more (shipped) | 364 | +14.7 % | +1.49 | +15.7 % | +29.6 / +9.2 / +8.8 / +6.0 |
      | 6-15 % | 243 | -4.8 % | -0.45 | -12.9 % | +0.0 / -9.7 / -4.1 / +2.2 |
      | 15 % or more | 143 | +36.8 % | +2.03 | +45.3 % | +23.6 / +20.2 / +6.9 / +1.9 |
      | 10 % or more | 241 | +21.7 % | +1.69 | +28.6 % | +21.1 / +24.1 / +6.3 / +1.0 |

      The fitted prices were a fair stand-in, a little kind to the larger edges. The 6 % rule's profit all comes from the edges
      of 15 % or more, and it falls every year (2023 is more than half of it). On all 955 matches, the last 64 of 2026
      included, the shipped rule has 357 bets at +16.1 % flat. The rule was picked on these seasons and the model's
      constants are fitted on them, so 2027's logged odds stay the real test. No rule changed. The past-only refits
      beside the shipped model were not run (they were on 31 December 2026: +0.013 behind, "The bookmakers, without leakage").
- [x] 3. OBOS-ligaen 2023-2026 (30 December 2026, `obos_market.py`): 959 of 960 matches priced, margin 8.8 %, now in the same file
      (955 -> 1,914). **Accuracy, v9.1 replayed:** log loss 0.9926 against Norsk Tipping's 0.9851 (+0.0074, t +1.49), RPS +0.0027
      (t +1.65). By season +0.0163 / +0.0032 / +0.0152 / -0.0050 (2023-2026, t between -0.5 and +1.8). Eliteserien on the same
      footing is level (+0.0005, t +0.12), so OBOS-ligaen is the weaker half, and the best mix there has 0.20 of the model (0.45 in
      Eliteserien). It is as far behind in rounds 1-8 (+0.0087) as after (+0.0070), so the start of the season is not the reason. Home
      wins and away wins are 1.2 and 1.4 points out, Norsk Tipping's 1.5 and 0.6.
      **The betting rule does not carry over:** an edge of 6 % or more, 360 bets, -9.9 % flat (t -1.24; -43 / -7 / -22 / +27 by
      season); 15 % or more, 172 bets, -21.5 % (t -1.79). In Eliteserien the same rule has +16.1 %. A large edge in OBOS-ligaen is
      a fault of ours more often than of theirs. The constants are fitted on these seasons too, so this is kind to the model.

**Live matchdays (planned 2026-12-23, not started; may not be possible cheaply):** live scores, odds that move with
each goal, and the live table with title and relegation chances. Today a result is first asked for 100 minutes after
kick-off (`KICKOFF_GRACE`), so the site is out of date while matches are played. The order below is a gate: stop at the
first step that fails.
- [ ] 1. The data. Find a source with live score, minute, goals and red cards for *both* divisions. Measure, over at least
      two full rounds, the delay from a goal to the feed (target: median under 60 s, worst under 3 min), missed or
      reversed goals (VAR), and the calls a round costs. Check the terms allow showing it. Candidates to measure:
      PitchAPI (already used; what its free plan gives during a match is not known), fotmob, Sofascore, NIFS.
- [ ] 2. The cost. Free or close to it, for up to eight matches at once, 30 rounds, two divisions. No such source: stop,
      and keep the site a before-and-after one.
- [ ] 3. The way out to the page. A deploy takes minutes, so the live state cannot be a static file: something has to poll
      on time (GitHub's schedule cannot) and publish a small document pages read. Count reads against Firestore's free
      quota with a busy round's visitors before choosing it.
- [ ] 4. The in-play model. Remaining goals from the pre-match rates scaled by time left, with red cards (elo-v19.0 has the
      man advantage). Tested on the goal minutes and red cards on disk (`match_events.json`, `shots.json`), by log loss at
      fixed minutes, against the pre-match odds and a score-and-minute table. Logged here like any model test.
- [ ] 5. The table and the season's chances: tonight's results so far on the table is simple; the title and relegation
      chances need the simulation, or `rival_watch`-style conditionals worked out before kick-off.

**Notifications (planned 2026-12-23, not started):** a reason to come back. Both kinds use one service worker and Web Push
(no app). On iPhone a site can only send them once it is added to the home screen, so the ask must explain that.
- [ ] Shared: a service worker (none today), the subscription stored with the choices made, opt-in only from a button the
      reader presses, one-tap off, and an entry in `personvern.html` and `docs/privacy-lia.md` (a push subscription is
      personal data; consent, not legitimate interest). Sending needs message encryption and a signing key: a dependency
      case (`pywebpush`), or FCM since the project already uses Firebase.
- [ ] Your club: the result with what it did to the chances ("Viking won 2-1. Title: 57 % to 68 %"), sent by the refresh
      that finds the result; the confirmed XI with the new odds before kick-off (Eliteserien). At most two a match.
- [ ] Predict: a round you have not finished closes soon (one, a few hours before the first kick-off), and the round is
      scored with your points and place. Sent by `predict.yml`'s job. This is phase 6 of `docs/predict-plan.md`.
- [ ] Order: Predict's deadline first (players already have an account and a reason), then the club's result.

**Merging `feat/pitchapi-ui` back (December 2026):** the branch was merged into main by mistake (184f9c3)
and reverted (4e09c40). Git still counts its commits as merged, so before merging the branch again, run
`git revert 4e09c40` on main. Otherwise the UI, lineups, player info and the PitchAPI lineup fixes stay
missing. The NIFS shot-count excitement commit is already on main (dae54b0).

**The site's own ids (December 2026):** the published JSON, the crest files and `?match=` carry our ids
(`public_ids.py`: club slugs from `TEAM_SLUGS`, matches as 8 base32 characters of a salted SHA-256), and
fotmob's stay inside. No model number moved (all 117 current-season files identical to a HEAD build once
mapped), so no version bump.
- [x] Before the deploy that ships it: run `past-seasons.yml` so the archive carries the new ids (the old
      archive's past seasons would show fotmob ids and miss their crests). Rebuilt since, last on 2026-12-24.
- [x] Predict writes the site's ids (2026-12-17): `predict/sync.py` swaps them in at the write (fixtures,
      reveals, table games, `meta/standings`) and keys by fotmob's inside; its first run rewrites the stored
      `fixtures/` (their digests change) and every season's `reveal/` docs once, static files included. Table
      picks are read back to fotmob's ids, old ones too (no 2026 table game was ever opened: Predict launched
      mid-season, so `locked_tables.json` does not exist). The git files stay keyed by fotmob's. No model number moves.
- [x] The legacy id map removed (2026-12-17, ahead of the planned 2026-12-27): `legacy-ids.json` is no longer
      written or served, and `migrateLegacyParams`, `legacyIds`/`publicTeamId` and their callers are gone. A link
      shared before the switch with a numeric `?match=` or `?lock=` id no longer resolves. Ship it only after the
      Predict switch above has run once in production (its reveal and fixture files must carry the new ids first).
- [x] The `[latency]` lines of round 30 (2026-12-13, eight matches at 16:00 UTC; 238 `refresh.yml` runs from
      12:00 that day to 2026-12-15 read), then the prints removed (2026-12-17):
      - Results: all eight via PitchAPI in the first run after full time (18:00, +121 min; the 17:45 run, before
        full time, found none at either source). No FotMob fallback. The 15-minute schedule is the limit, not PitchAPI.
      - Extras: `/shots`, `/momentum`, `/advanced` and `/lineups` were all ready in that first run, for all eight.
      - xG revisions: four of eight moved between +2 h and +5 h (largest +0.17, Lillestrøm-Tromsø 0.36-2.13 to
        0.47-2.30); none moved between +5 h and +26 h. The +3 h refetch earns its place; the +24 h one found nothing.
      - Confirmed lineups: none at -88, -74 or -58 min; four at -44 min; the other four still `predicted` at -14 min
        (PitchAPI's last check before kick-off). Only half the round had a confirmed XI before kick-off from PitchAPI.
      - Upcoming referees: all eight from PitchAPI from 13:30 (2.5 h ahead), no FotMob fallback.
      The two referee fallback messages stay as plain log lines.
- [x] Enrich `data/lineups.json` (format 2, 2026-12-10): captain, pitch position, goal/card minutes, exact
      substitutions with pairings, and per-player match stats (passing, duels, defending, keeping) from
      `/lineups`, `/events` and `/players`; shown on the match pitch, subs list, player modal and the Players
      explorer's stat views; the team overview's Key players card. Nationality and short name of 720 of 726
      lineup players in `data/player_info.json` (`research pitchapi-players`; the refresh tops up new players; 6 are
      refused by PitchAPI with PLAN_UPGRADE_REQUIRED). Display only: no model number moves, so no version bump.

**Adaptive refresh (December 2026, branch `feat/adaptive-refresh`):** round 30 of 2026 went from the final whistle to the
site in 6.6 to 12.2 minutes (average 8.8): 6.0 of it was the wait for the next 15-minute ping, which always fell at
kick-off +105 (before full time, +111 to +117) and +120. Now `refresh.yml` polls about once a minute in the full-time
window and each run books the next on cron-job.org (`refresh_schedule.py`; docs/operations.md, step 5).
- [x] Add the secrets `CRONJOB_API_KEY` and `CRONJOB_JOB_ID` (added 2026-12-18; the runs book the next one).
- [ ] On the first 2027 matchdays: measure whistle to site again (FotMob's `halfs.gameEnded` against the deploy), and
      PitchAPI's own delay from the polling runs' logs; check the PitchAPI daily quota against the polling.
- [ ] The Predict job's own cron-job.org ping (every 30 minutes) could follow the same booking.
- [x] Hardening (2026-12-18, `feat/adaptive-refresh-2`): PitchAPI's kick-off times applied on every run (one
      request; OBOS fixtures at the 06:02/18:02 checks), a confirmed XI dropped when its match moves, postponed
      and the like (PitchAPI's spellings not yet seen live) neither polled nor sent to fotmob, polls after the
      first results-only (a full refresh only when a result lands), fotmob's XI at −5 min when PitchAPI has none
      (mapped to PitchAPI's player ids by folded name; fotmob's "predicted" lineup type checked only on played
      pages), lineup runs at −60/−45/−30/−15/−5 instead of every 15 min from −105, the +26 h booking dropped,
      the job switched on with every booking, and a booking an hour on when working out the next run fails.
- [x] OBOS politeness (2026-12-18): OBOS-ligaen is no longer polled with Eliteserien (up to ~75 fotmob league
      pages a kick-off) but asked at +114, +117, +120 and +130, then hourly: four pages a kick-off. From round 30's
      whistles (+111 to +117) that is a wait of about 1.5 minutes on average, about 3 at most, for a match ending in
      regular stoppage time. The fotmob XI fallback takes no version bump: same data, another provider (AGENTS.md).

**Next, in rough order of expected value:**
- [x] Home advantage shaped by the rating gap — coded, measured, rejected.
       Flat surface (t=−0.24 at best β).  See "elo-v12 candidates" section.
- [x] Favourite sharpening — coded, measured, rejected.  γ=0.0 is best;
       every non-zero value is worse.  See "elo-v12 candidates" section.
- [x] Calendar-derived rest days and congested weeks — measured with every
       UEFA and cup fixture of our clubs, no signal. See "elo-v12.0".
- [x] Per-era K/α — rejected out of sample (walk-forward). See "elo-v12.0".
- [x] xG-margin Elo term — shipped in elo-v12.0 (γ 0.05).
- [x] Penalty-adjusted xG and red-card-aware updates — initially measured on
       Eliteserien 2020–2026 under elo-v12.0, later re-tested and shipped in
       `elo-v19.0` on the owner's call (penalty xG at 1.5×, red-card man advantage
       0.25 in the goals model). See "Penalty xG at 1.5" and "Penalties and red cards".
- [x] Check whether Sofascore backfills OBOS xG before 2023 — checked and closed:
      GitHub Actions (Azure) runner IPs return 403 at Varnish on every path
      (verified 2026-10-08, `sources/sofascore.py`), so CI cannot poll it, and
      Sofascore only carries OBOS xG from 2023 onward (`FIRST_XG_SEASON = 2023`;
      2020–2022 report `hasXg: false`). Only revisit manually (`research xg-obos
      --seasons 2020-2026`) if Sofascore ever backfills 2020–2022.
- [ ] Re-test the offseason pull (0.88 vs 1.00) after 2027, when the modern era has
      one more season in it. The case is written up under elo-v11.
- [x] Sofascore's Eliteserien xG against fotmob's — done and closed: the two feeds
      agree (886 matches with both, 3.17 against 3.08 a match, r 0.857) and averaging
      them in is worth nothing (+0.00010 / +0.00030). See elo-v13.0, "1.5 provider
      calibration". Not to be re-run.

- [x] Rebuild and re-upload the past-seasons archive: latest rebuild on `elo-v19.0`
      (`past-seasons.yml`, 2026-11-26; originally done on elo-v16.0). Rerun it
      after each model release (`docs/operations.md`, "Publishing past seasons").

**Ongoing:**
- [ ] Re-fit the draw model periodically as seasons accumulate.
- [ ] Re-run `backtest_cli` after each new season to keep K / home advantage / regression
      fitted (bump `MODEL_VERSION`).
- [x] Head-to-head tool — shipped in `f73c54f` (`elo-v17.0`): `h2h.json` is built
      server-side and fetched lazily by Compare Clubs (`public/app/compare.js`) to
      show the all-time head-to-head record between any two clubs.
- [x] "What if" (Explore, `?viz=whatif`): lock an exact score on any match, played or to
      come (or auto-fill every match with its likeliest score), and see the finishing
      chances move. The clubs are re-rated for the locks: the season's Elo and
      attack/defence updates are replayed in the browser from the report's `rerate`
      (a changed result keeps its xG; a locked fixture counts as played after the rest),
      the fixtures still to play are priced again (each only on the locked fixtures of earlier weeks, so a week's own odds stay as they were whatever is locked in it or later; a changed result counts for all), and the season is played 50,000 times
      in a worker, twice on the same draws, as it stands and with the locks. The published
      chances and the cards' odds move by the difference, so it fits the static host and
      an empty page matches the Table. The replay is held to the Python model by a golden
      file and lands on the published ratings (docs/model.md). The run-in stakes and the
      play-offs are left out of the browser run (its as-played run is 1.3 points from the
      published cells at 50,000 runs, both divisions; the paired difference cancels most
      of that). No `MODEL_VERSION` bump: nothing published changes, though every report
      now carries `rerate` (about 26 KB), so the site and the past-seasons archive need a
      rebuild before the page can re-rate their seasons (older reports fall back to
      today's ratings, with a note).
- [ ] Explore: **stakes calendar** (`viz=stakes`). Races down, dates across, each cell the largest swing a decisive match
      that day carries for that race, from `report.high_stakes` (`swing`, `band_label`, `date`); below it the busiest date,
      the biggest match and the count. Decisive matches are marked only in the last ten rounds, so a finished season shows
      its run-in as it stood with ten left (`runInStart`). Built in October 2026, never released; branch deleted 2026-12-29
      (`55a60d8`), to be built afresh in `public/app/`.
- [ ] Explore: **league-wide head-to-head grid** (`viz=h2h`). Points a match for the row club in every pairing of the
      division's clubs, from 2015 to the end of the season shown, shaded either side of 1.5; below it the most played, most
      one-sided and most drawn pairings (at least 6 matches for the last two). The meetings are in `h2h.json` now, not
      `careers.json`. Built in October 2026, never released; branch deleted 2026-12-29 (`1d6c824`), to be built afresh in
      `public/app/`.
- [ ] What-if follow-ups: a rating nudge ("what if this club were stronger"), and play-off
      chances in the browser run.
- [x] Switch analytics from Google Analytics (and the consent banner) to a cookieless
      provider — shipped in `44c7b3c` and `45a8174` (2026-11-28/29): switched to Umami
      Cloud Hobby (EU, cookieless), removed Google Analytics and the consent banner,
      updated `personvern.html`, and documented in `docs/analytics.md`.
- [x] **UI refresh** (`ui/editorial-overview`, merged 2026-12-02 in `af46a1f`):
      fronting the most important features (live standings, open races, club pages),
      making Explore tools and Predict easy to reach on desktop and mobile so
      visitors discover them and spend more time on the site, and removing
      AI-dashboard cues (neon glows, topographic backdrop, cards-within-cards)
      while keeping the dark navy palette, rounded corners, and pill controls.
      See "UI refresh" at the bottom.
- [ ] Left over from the frontend audit (batch 1, 2026-11-21), parked for later.
      Since completed: summary bundles (`bundles.py`), route pages (`pages.py`),
      Back button, copy links, tool links, footer date, grid two-tap, i18n, Compare URL,
      crest `alt` (named sites), tooltip escaping, `fetchedReport` cap (30), vendor cache,
      **bounded caches** (2026-12-25: `cacheSet` in `helpers.js`; the club page's season picker reads
      `fetchedReport`, `weekEves` keeps 30, `scenarioResults` 60), **crest `alt` text** (checked
      2026-12-25: every direct `<img>` crest sets `alt`, empty where the name is beside it),
      **Share image (PNG)** (`44a4bba`, `public/share.js`, canvas-drawn PNG cards in 4
      formats & both themes, zero dependencies), **Mobile bottom bar** (resolved:
      `#mobilebar` holds Overview, Table, Matches, Grid, More, with Explore and Ladder in
      the More sheet and Explore tiles on Overview), **Split `app.js` into modules**
      (`342708c`, 2026-11-27: split into `public/app/`, `public/styles/`, `public/i18n/`
      with lazy-loaded views and updated `tests/frontend.test.js`), and **CI workflows
      end to end** (`refresh.yml`, `deploy.yml`, `predict.yml`, `past-seasons.yml`,
      `tests.yml`, `predict-tests.yml` all running green on `main`). Still open:
      - **More CSS deduplication.** Overlapping responsive rules for `.season-row-compact`,
        `.played-card`, and `.compare__team` remain across `public/styles/mobile.css`,
        `views.css`, and `team.css`.
      - **Unchecked live-host checks**: Firebase `/vendor/**` header precedence (`curl -I`)
        and a real-phone check of the batch-1 UI items.

## 📜 Shipped, in order

- elo-v2: one continuous rating replay from the 2014 tables instead of per-season re-seeding.
- elo-v3: draw model refit (0.22/250 → 0.26/375); ratings unchanged.
- elo-v5: home advantage 75 → 60, cross-season regression added (fit by walk-forward backtest).
- elo-v6: regression per division; seed ladder (340 spread, offset 14) and regression
  factor 0.88 jointly re-fit by `model/fit_params.py`.
- Scorelines conditioned on outcome and pre-match rating gap (`model/scorelines.py`),
  so goal difference moves inside a simulation and "Next up" shows likely scorelines.
- Site: rewind slider, finish grid, sortable table, ladder (horizontal, vertical on phones),
  grid and ladder animation, played results by ISO week, compare clubs (odds computed in
  the browser from `report.model`), team focus page with pre-season vs live prediction,
  NO/EN localisation, static build + Firebase Hosting deploy, scheduled data refresh.
- 2026-09 research: Dixon-Coles, pi-ratings, an Elo/DC blend and xG-informed Elo were
  measured walk-forward against elo-v6 and the closing line; none cleared the bar,
  nor did Transfermarkt squad values as an offseason prior. Kept: the paired-scoring
  harness, the odds benchmark, the xG corpus, the value table.
- elo-v7: online attack/defence goals model, updated on xG where fotmob has it. Its odds
  are blended 50/50 with Elo's; its Poisson grid replaces the empirical scoreline table.
- elo-v8: xG-informed Elo ratings (α=0.45): lucky wins move ratings less than deserved
  ones. Outcome blend refit to 25/75 (Elo/attack-defence). Combined improvement
  −0.00580 log loss vs plain Elo (t=−3.38). xGoT/xG ratio investigated as shot
  effectiveness metric — rejected (year-to-year r=0.06, no predictive signal).
- 2026-09 audit: removed the standings fetch path, the raw-fetch cache, the ordered-logit
  switch, the config validators, the build progress bar, the custom compare picker and a
  set of duplicated frontend renderers; one rating replay serves careers, the backtest and
  the scoreline corpus.
- 2026-09 CI fix: PAT push URL used `x-access-token:` (GitHub App syntax) which prevented
  the `on: push` trigger from firing the deploy workflow; switched to bare `${PAT}`.
  Refresh cron reduced from every 30 min to hourly to avoid run bunching.
- elo-v9: season-level finishing quality in the attack/defence model. Each team's
  log(goals/xG) over a full season carried forward with regression 0.70. Modest
  improvement (−0.00243 vs Elo-only, t=−1.82); strongest in the first xG season.
  Frontend: model card shows finishing regression, team summary shows finishing stat.
- elo-v10: era-switched Elo config. Legacy (K=20, xg_alpha=0.45) for warmup seasons;
  modern (K=35, xg_alpha=0.50) from 2022, in both divisions (the note said Eliteserien
  only; the code never did, and elo-v11 measured the code as right). home_advantage=60,
  cross-season regression=0.88 per division. Committed 5d77044.
- elo-v11: expected goals for OBOS-ligaen from Sofascore, 876 matches 2023-2026, which
  switches on the attack/defence xG observation and the xG-informed Elo update for the
  second division: -0.01325 log loss on the matches it touches (t=-3.41), -0.00247
  across both divisions (t=-3.53). With it, two fixes the backtest could not see: the
  rating table a report serves is now `career.replay`'s, not a duplicate loop's that
  passed neither xG nor the era config (it sat a mean 12 Elo away), and the era switch
  is chosen per match by `era_config(league, season)`. Every other model constant was
  re-swept against the doubled corpus and none moved.
- elo-v11.1: re-sweep with xG data loaded in the backtest (the elo-v11 sweep never
  passed xG to walk_forward, so the xG-informed Elo update was never tested).
  K=30 and xg_alpha=0.30 beat the shipped 35/0.50 by -0.00073 log loss on the xG
  window (Elite 2020+, OBOS 2023+; t=-0.98, not yet significant at |t|>=2 but
  consistent across divisions).  Also fixed backtest_cli.py to load shot_table()
  so future sweeps test the actual shipped model.  Attack/defence k_shots and alpha
  were swept but showed zero effect on outcome log loss (the AD grid's win/draw/loss
  odds are flat when team ratings are close).
- elo-v12.0: xG margin in the Elo update, the goals model's `spread` 1.10, a
  per-run strength shock in the season Monte Carlo.
- elo-v12.1: head-to-head tiebreak in the table and the simulation.
- elo-v12.2: the season Monte Carlo on NumPy (same model, new random stream).
- elo-v13.0: the IMPROVEMENTS.md sweep. The xG margin signed by xG (it was
  signed by the scoreline and paid lucky winners most), the exact xG-implied
  score, the goals model's offseason pull toward a squad-value-shifted mean
  and a bigger step in a club's first matches, the strength shock 0.15 ->
  0.20. -0.00127 log loss on both divisions 2016+ (t -3.51), season RPS
  -0.00097 (t -2.48). Everything else in the plan measured and rejected. In the
  same release: the play-offs simulated in every run and counted in promotion
  and relegation chances, and a +10 Elo home edge on Eliteserien predictions
  when the two clubs play on different surfaces (-0.00031, t -2.98).
- elo-v14.0: keeping (goals let in against xG on target, a club's last 45
  matches) as the goals model's fourth part, its chances learnt 90 % from xG;
  the offseason pull per division (OBOS-ligaen 0.75 / 0.3); the surface edge
  10 -> 20.
- elo-v15.0: a club relegated into OBOS-ligaen keeps half its distance from
  the division's mean, toward a target set by its squad value (Elo 75 points
  per log value; the goals model its own value pull).
- elo-v16.0: the xG margin unclamped and 0.10 -> 0.12; late-season table
  stakes on the prediction (`model.stakes`), the season simulation reading
  them from each run's own table. See "IMPROVEMENTS2.md, phases 1 and 2".
- No version (2026-10-18): one module prices a match for every caller
  (`model/pricing.py`), the model's inputs read and digested in one place
  (`pipeline.py`), byte-identical reports. The model-accuracy view's Kelly
  drawdown no longer depends on hash order (0.9051, it moved between 0.903 and
  0.906 from run to run); the local server serves `calibration.json`.
- No version (2026-12-23), display only: each main view opens on its answer in
  a sentence with the last round's move; the Overview leads with the followed
  club and the results that would help it (`round_watch`: the coming round's
  matches that move one of its races by 2 points or more, three at most); the
  Explore tool *Points needed* (`model.place_points`, the simulated runs by
  finishing place and points total); the second half of the club, match and
  referee pages behind one fold; a picture per page for chats and feeds, and
  an address per match (`/kamp/<season>/<id>/`). Simulating a season on the
  page was proposed and turned down: *What if* covers it. `round_watch` leaves
  the relegation play-off out: more of that risk is not a result to cheer.
  The club page then lost its repeats (docs/frontend.md, *Club tabs*): gone are
  the tiles with place, points, goal difference and matches, the key players on
  the Overview, the discipline tiles, the venue filter, likeliest scores and
  match value in the club's fixture list, the paging of its most exciting
  matches, the fold, and the tool cards under Squad, History and Discipline.
  The Overview had the same pass (docs/frontend.md, *the overview*): a finished
  season is one card in place of the sentence, the review banner, the champion
  and the relegation and promotion cards; the table shows every club;
  five Explore tools chosen for the
  point of the season replace all eleven; Predict stands beside the table.

## 🧪 elo-v12 candidates: gap-dependent home advantage and favourite sharpening — measured, rejected

Two structural candidates were coded up (defaults 0.0, backward-compatible) and
swept walk-forward on 2022+ (Eliteserien, n=1,121 scored matches).  Both are
flat across their parameter ranges and fail |t|≥2.

### Gap-dependent home advantage (`home_advantage_beta`)

`effective_home = base × (1 + β × gap)` where gap = (home − away)/400.  Both
the Elo home_advantage (60 pts) and the AD home term (0.22 log goals) scale.

| β | log loss | paired d vs β=0 | t |
|---|---|---|---|
| 0.0 | 0.97454 | — | — |
| 0.1 | 0.97429 | −0.00002 | −0.31 |
| 0.2 | 0.97429 | −0.00003 | −0.27 |
| 0.3 | 0.97429 | −0.00005 | −0.24 |
| 0.4 | 0.97430 | +0.00001 | +0.02 |
| 0.5 | 0.97431 | +0.00002 | +0.03 |

Surface flat within 0.00005 across β=−0.5…0.5.  The model's home-win
calibration gap is real but appears to be structural to the Elo framework,
not fixable by scaling the constant with the gap.

**Re-test on elo-v19.0 (2026-12-02, `experiments/improvements/home_gap_sweep.py`), separately and together.**
Paired against the shipped model (beta 0), all16 n=5,262; walk-forward 2019+ n=3,822:

| Variant | best in-sample (LL, t, halves) | walk-forward 2019+ (LL, t) |
|---|---|---|
| Elo `home_advantage_beta` (-0.3 / +0.15 / +0.3 / +0.6) | +0.6: -0.00005 (t -0.95; -0.47/-0.88) | -0.00002 (t -0.39; picks 0.6 from 2020) |
| goals model `home_beta` | +0.3: -0.00020 (t -1.10; -0.99/-0.61), ECE 0.0043 -> 0.0029 | **+0.00016 (t +0.41), worse** |
| both, same beta | +0.3: -0.00021 (t -1.04; -0.89/-0.60) | **+0.00022 (t +0.49), worse** |

Finer Elo-only sweep (`home_gap_sweep_elo.py`, beta -0.2 to 1.0 in 0.1, then 1.2, 1.5): the blended
odds improve a hair per step all the way to 1.5 (-0.00010, t -0.77; halves -0.35/-0.75) with t falling as
beta grows; walk-forward picks the grid's edge (1.5) from 2020 and gives -0.00007 (t -0.52; halves
-1.51/+0.61, they disagree). Elo's own odds peak at beta 0.2-0.3 (-0.00003) and get worse past 0.6
(+0.00043 at 1.5), so the blend's drift at large beta is the goals model compensating, not Elo's home
edge fitting better. Rejected: no value reaches |t| 1, none is stable across the halves.

A negative beta (less home edge for a home favourite) hurts everywhere (t +2.1 for the goals model and
both). Positive betas lean the right way in-sample, the goals model's most, but nothing reaches |t| 2,
and walk-forward the goals model and the pair come out worse than the constant. **Rejected again**:
the constant home advantage stays in both halves. Third test, same answer as the first and sweep 1.11.

### Favourite sharpening (`blend_gamma`)

`weight = clamp(0.25 − γ × |gap|, 0.05, 0.50)` — more grid weight for heavy
favourites.  Forward-split: fit on <2023, test on 2023+.

| γ | train ll | test ll | vs γ=0 | t |
|---|---|---|---|---|
| 0.0 | 0.97477 | 0.97128 | — | — |
| 0.3 | 0.97679 | 0.97167 | +0.00039 | +0.82 |
| 0.6 | 0.97799 | 0.97217 | +0.00089 | +0.66 |
| 1.0 | 0.97818 | 0.97248 | +0.00120 | +0.58 |

γ=0.0 (constant blend) is the best; every non-zero value is worse.  The
under-confidence on heavy favourites is a real gap to the market but is
not addressable by shifting the blend weight with the rating gap.

### Combined sweep

| β | γ | log loss | vs elo | t |
|---|---|---|---|---|
| 0.0 | 0.0 | 0.97202 | −0.00252 | −0.72 |
| 0.2 | 0.0 | 0.97147 | −0.00303 | −0.88 |
| 0.4 | 0.0 | 0.97101 | −0.00348 | −1.02 |
| 0.4 | 0.3 | 0.97152 | −0.00297 | −0.79 |

No combination clears |t|≥2.  The code stays in the repo (defaults 0.0,
backward-compatible) but is not shipped; the model version stays at
elo-v11.1.  `MatchProbabilities.rating_gap` is kept as a useful carry
field for future candidates.

## 🧪 Post-elo-v11.1 knob sweeps (September 2026)

Full walk-forward on the xG-availability window (Eliteserien 2020+, OBOS-ligaen
2023+; n=2,640 scored, n=2,496 with xG). All sweeps use `backtest.paired()` with
the shipped elo-v11.1 model as the baseline. |t|≥2 and the same sign in both
halves is the bar.

### Cross-season regression

`season_regression` 0.80–1.00 by 0.02 (coarse) and 0.85–1.00 by 0.01 (fine)
on three windows:

| window | n | best | log loss | t |
|---|---|---|---|---|
| Eliteserien 2022+ | 1,120 | 0.88 or 1.00 | 0.9949 | −0.8 |
| both divisions 2016+ | 5,136 | 0.88 or 0.90 | 1.0033 | −0.7 |
| xG window (both divs) | 2,496 | 1.00 (no regression) | 0.9939 | −1.2 |

The surface is flat across every window; 0.88 and 1.00 (no regression) are
within 0.0001 of each other. 0.88 was kept because removing regression entirely
(t=−2.04 on the full 2016+ window) showed a tiny but consistent benefit in
the elo-v11 refit, and the current value sits in the flat basin. **No change.**

### Per-era K / xg_alpha (corrected boundary)

The era boundary was corrected from calendar-2022 to xG-availability:
Eliteserien 2020+ (xG present), OBOS-ligaen 2023+ (xG present). The legacy era
uses plain binary results; the modern era uses xG-informed Elo updates.

Coarse grid (K=30–100, α=0.30–1.00) then fine grid (K=55–90, α=0.50–0.80)
on n=2,640 (full xG window):

| K | α | log loss | vs shipped (30/0.30) | t |
|---|---|---|---|---|
| 30 | 0.30 | 0.9943 | — (baseline) | — |
| 70 | 0.70 | 0.9889 | −0.0054 | −2.2 |
| 75 | 0.75 | 0.9889 | −0.0054 | −2.4 |
| 80 | 0.75 | 0.9889 | −0.0054 | −2.6 |
| 85 | 0.75 | 0.9889 | −0.0054 | −2.5 |
| 90 | 0.75 | 0.9890 | −0.0053 | −2.3 |

Winner region: K=70–90, α=0.70–0.80. Per-season: 9/11 better, but gains
concentrate in Eliteserien 2022 (−0.025) and OBOS 2023/24 (−0.010/+0.005).
Per-league: Eliteserien t=−1.45, OBOS t=−1.74.

Holdout (split-half):
- forward (fit 2020–2022, test 2023–2026): d=−0.0026, t=−0.75 — not significant
- reverse (fit 2023–2026, test 2020–2022): d=−0.0021, t=−1.99 — borderline

**Verdict: direction robust but not significant at |t|≥2 on holdout.** The
legacy era (pre-xG) is fine: shipped K=20/α=0.45 vs best K=18/α=0.0 shows
t=−1.63 and the split shows gain only pre-2020. **Not shipped — needs 2027
holdout to confirm.**

### xG margin of victory in the Elo update (`xg_margin`) — measured, parked

The elo-v3 rejection of margin-of-victory used **goals** margin; the xG form was
never tested. The scored term gets the 538-style damped-log bonus on the side
that won, symmetrically on both ratings:

    scored = (1−α)·result + α·xg_implied_score + sign · γ · ln(1 + |ln(home_xg/away_xg)|)

clamped to [0,1] (zero on draws), only where xG exists. Walk-forward on the
shipped blend card, restricted to matches that actually carry xG (Eliteserien
2020+, OBOS-ligaen 2023+; n=2,479):

| γ | logloss | d vs γ=0 | t | early (t) | late (t) |
|---|---|---|---|---|---|
| 0.00 | 0.98546 | — | — | — | — |
| 0.05 | 0.98522 | −0.00023 | −2.69 | −1.91 | −2.31 |
| 0.10 | 0.98514 | −0.00031 | −2.36 | −1.72 | −1.97 |
| 0.15 | 0.98510 | −0.00036 | −2.29 | −1.77 | −1.83 |
| 0.20 | 0.98508 | −0.00038 | −2.13 | −1.84 | −1.62 |
| 0.25–0.30 | 0.98507 | −0.00038 | ~−1.9 | ~−1.9 | < −1.5 |

Signal real and monotone (negative on both halves at every γ), best head-to-head
t at γ=0.05 (−2.69) — but the early half never clears −2, so the same-split
independence bar is not met. The optimum is flat γ=0.05–0.30 around −0.0004,
the same order as elo-v9's finishing quality.

**Stacked on the K=80/α=0.75 candidate** (the per-era winner region above), the
two effects add. K=80/α=0.75/γ=0.10 is the best absolute model measured to date
(−0.00106 log loss vs shipped on the xG window, t=−1.60), but the entire gain
rides the late half (early t≈−1.8) — the same independence failure that kept
K=80 out. Nothing clears |t|≥2 on both halves, so nothing ships.

Two side notes worth keeping:
- The margin bonus is a *rating* change, not a prediction change directly — but
  it did not move the matchup against the (already-shipped) K=70–90 candidate's
  prediction blend, which is why it works additively rather than redundantly.
- It does not serve the "smaller upset awards" intuition: a 2.6xG-favoured away
  win like Rosenborg's 3-1 @ Kristiansund gets a *bigger* move, not a smaller
  one; the blend-expected Elo update (expected = 25/75 Elo×AD odds, which would
  shrink it to K·(1−0.663)=10.1 at K=30) was also measured and is worse on every
  window (t=+2.5 on elite 2019+) — the classic calibration-fix-in-disguise trap.

**Verdict: parked with the K=70–90 case — re-check both on 2027 as holdout.**

### Blend weight (OUTCOME_BLEND)

Swept `OUTCOME_BLEND` 0.0–1.0 (weight on Elo odds; 1.0−w on the AD grid) for
both the shipped config (K=30/0.30) and the candidate (K=80/0.75):

| w (Elo) | AD (1−w) | log loss | vs w=0.25 | t |
|---|---|---|---|---|
| 0.00 | 1.00 | 0.9879 | −0.0010 | −1.1 |
| 0.25 | 0.75 | 0.9889 | — (baseline) | — |
| 0.50 | 0.50 | 0.9910 | +0.0021 | +2.3 |
| 0.75 | 0.25 | 0.9932 | +0.0043 | +3.8 |
| 1.00 | 0.00 | 0.9979 | +0.0090 | +5.2 |

Grid alone (w=0) beats Elo alone (w=1) significantly in both leagues
(Eliteserien t=−2.42, OBOS t=−2.11). Blend weight 0.25 sits on flat ground
— any w=0–0.30 is within 0.0003, |t|<1.1. The same pattern holds for the
candidate Elo config. **No change to OUTCOME_BLEND=0.25.**

### Attack/defence model knobs

Swept k, k_shots, alpha, home, rho, base, cap, season_regression,
finishing_regression. Coarse grid: 16,464 configs (k 0.005–0.025,
k_shots 0.03–0.07, alpha 0.50–1.00, home 0.14–0.30, rho −0.12–0.00).
Fine grid: 17,745 configs around the winner.

| parameter | shipped | best | surface |
|---|---|---|---|
| k (goals step) | 0.015 | 0.019 | flat 0.012–0.022 |
| k_shots (xG step) | 0.05 | 0.055 | flat 0.04–0.06 |
| alpha (xG weight) | 0.75 | 0.80 | flat 0.65–0.90 |
| home (log goals) | 0.22 | 0.235 | flat 0.18–0.28 |
| rho (Dixon-Coles) | −0.05 | −0.03 | flat −0.10–0.00 |
| cap | 4.0 | 4.0 | flat 3–8 |
| base | 0.37 | 0.37 | cancels out entirely |
| season_regression | 0.88 | 0.88 | flat 0.85–0.95 |
| finishing_regression | 0.70 | 0.70 | flat 0.50–0.95 |

Winner: k=0.019, k_shots=0.055, alpha=0.80, home=0.235, rho=−0.03,
logloss=0.98458 vs baseline 0.98495 (d=−0.00037, t=−0.78). Per-season:
5/7 Eliteserien, 2/4 OBOS better (max |t|=1.67). The surface is extremely
flat — every shipped value sits in the basin. **All AD values stay.**

Secondary knobs (finishing_regression, cap, season_regression): all flat
within 0.0001 across the tested ranges. No change warranted.

- Frontend quick wins: CSS dedup (3 dead rules removed), pred-box gradient fix
  (undefined --cell-bg/--accent/--band-europa replaced with --panel and
  --outcome-good), season animation button hidden when <2 matchdays, careers.json
  fetch errors propagated instead of silently swallowed, back button in team focus
  view, head-to-head section in Compare Clubs (current-season record from
  report.results), mobile header reworked — theme and language toggles moved into
  the More sheet to free a row in the masthead grid (3 columns → 2).

## 🎨 Threshold dividers in standings table

**Removed 2026-12-25 (owner's call):** "Poengkravet" (`explore-points.js`) now says what a place takes, and says it
better: the total that was enough in three simulated seasons of four, not the median. The zone is still the stripe at
the left of each row. What follows is how the lines were.

The standings table now shows clear zone-separator rows with the expected points
threshold for each band (Champion, CL, EQ, Rel playoff, Relegation). Each
divider sits **one team below the threshold position** so the gap reads as
"above this line = in the zone":

- Champion: between 2nd–3rd
- CL: between 3rd–4th
- EQ: between 5th–6th
- Rel playoff: between 14th–15th
- Relegation: between 15th–16th

Format: `======== Expected CL Threshold: 67p ========` with zone-colored lines
extending to the table edges, large vertical gaps (1.25rem), and small
horizontal gaps (0.2rem). Implemented as dedicated `tr.zone-divider` rows with
`colSpan=15` so lines span all columns.

## 🧪 Frontend: Current/Prediction table toggle

The table now has a Current/Prediction toggle in the panel header. The toggle
persists to `localStorage` under `elitetracker-table-view`. Column membership is
encoded with `data-table-view="current"`, `"prediction"`, or `"current prediction"`.

- Current view: position, club, P/W/D/L, GF/GA/GD, Pts, rating, form.
- Prediction view: position, club, rating, xPts, fixture difficulty, form,
  title probability, relegation probability.
- Fixture difficulty shows as a green/amber/red pill: expected points per
  remaining match for a league-average team (rating 1500) against each team's
  upcoming opponents; higher = easier fixtures.

**Render-order fix:** `toggleTableView()` was called inside `renderStandings()`
after `body.replaceChildren()` but before rows were built, so the visibility
toggle ran against an empty table and had no effect. Moved the call to the end
of `renderStandings()`, after `body.appendChild(tr)`, so all `<td>` cells exist
when the toggle runs.

**Actual root cause of the disappearing table:** `state.activeView` defaults to
`grid` and controls which `[data-section]` panel is visible, while the
Current/Prediction buttons only changed the separate `state.tableView` value.
The table section therefore stayed hidden. `toggleTableView()` now also sets
`state.activeView = 'table'`, making the section visible before applying column
visibility.

## 🔧 build_site parallelism: BrokenProcessPool at high worker counts

**Problem.** `python -m elitetracker.build_site` crashes with
`BrokenProcessPool` when `--jobs` exceeds ~12 on a 20-core Windows machine.
The error means a worker process was terminated mid-task by the OS. 8 workers
completes in ~35s; 12 in ~29s; 14+ dies partway through (non-deterministic,
sometimes 3/79 views, sometimes 48/79). The user reports ~15 GB free RAM.

**Root cause (confirmed).** `ProcessPoolExecutor` on Windows uses the `spawn`
start method: each worker is a fresh process. Two redundant computations
amplified the memory spike:

1. **`_init_worker` called `build_all_careers()` independently per worker.**
   With N workers, N full Elo replays (24 JSON file reads + 11-season replay
   of ~5,760 matches) ran concurrently at startup. Each replay creates ~7 MB
   of transient Python objects (Match instances, lists) that must be allocated
   and freed before the GC can reclaim them.

2. **`prior_attack_defence()` was called ~2x per view with no caching.**
   Each call re-read all 24 match JSON files via `load_slices()` and replayed
   all prior seasons. For a single-season build (79 views) that is ~158 calls
   across all workers, each loading ~1.7 MB of JSON and creating ~7 MB of
   Python objects.

3. **`load_slices()` had no caching** — every call to `prior_attack_defence`
   or `build_all_careers` re-read all 24 match files from disk.

The aggregate memory spike from N concurrent processes each doing heavy
allocation is what Windows kills. The failure is non-deterministic because it
depends on timing: which workers are mid-allocation when the commit charge
hits the system limit.

**Fixes shipped (complete):**

1. **`@functools.cache` on `prior_attack_defence`** (pipeline.py). Callers
   always `.copy()` before mutating, so the cached `AttackDefence` is safe.
   Reduces calls from ~158 to ~1 per season per worker (the cache is
   per-process).

2. **`@functools.cache` on `load_slices`** (pipeline.py). Avoids re-reading
   24 JSON files on every call. The returned `list[SeasonSlice]` is read-only
   by all callers (`SeasonSlice` and `Match` are `frozen=True`).

3. **Precompute careers once in the main process** (build_site.py).
   `build_all_careers()` is now called once before the pool starts, and the
   result is passed to workers as an initarg (0.3 MB pickled, ~48 teams).
   Workers receive the careers dict directly instead of recomputing.

4. **Switch to `multiprocessing.Pool` with `maxtasksperchild`** (build_site.py).
   Workers are recycled after 2 tasks at high concurrency (≥physical cores)
   or 5 tasks at lower counts, preventing memory growth from accumulated garbage.

5. **Adaptive worker cap at physical cores** (build_site.py). Windows `spawn`
   mode hits a kernel resource limit (commit charge / process handle table) at
   `physical_cores + 1` concurrent processes, causing BSOD. The cap now uses
   `psutil.cpu_count(logical=False)` to detect physical cores (14 on this
   machine) and caps workers there. Logical cores (hyperthreads) share the
   same physical resources and don't help CPU-bound simulation work.
   Per-process memory is only ~35 MB RSS; the crash is a system-level limit,
   not Python memory exhaustion.

**Test results (final):**
- 269 tests pass.
- 8 workers: 35s single / ~7 min full. ✅
- 12 workers: 29s single / 387s full. ✅
- 14 workers (physical cores): 29s single / 359s full. ✅
- 16 workers: single OK, full build unstable. ❌
- 20 workers (logical cores): BSOD. ❌

**Correction (2026-09-25): the blue screens are the CPU, not the build.** A full
elo-v12.0 build at the default 14 workers blue-screened with bugcheck **0x101
CLOCK_WATCHDOG_TIMEOUT** (a core stopped answering the clock interrupt; minidump
`C:\Windows\Minidumps\092526-9906-01.dmp`). The machine is an i5-14600KF on a
December 2023 BIOS, which predates Intel's 0x129/0x12B microcode for the Raptor
Lake Vmin instability; 0x101 under sustained all-core load is that fault's
signature, and Python in user mode cannot cause a bugcheck on its own. The
physical-core cap and psutil are gone: `build_site` now defaults to
`min(8, cpu_count)` workers, measured stable. The real fix is a BIOS update
with 0x12B or later microcode (and Intel's default power profile).

**Simulation count analysis (for GitHub Actions context):**

The CI pipeline runs two workflows:
- **refresh.yml** — every 30 min, pulls new results; only commits if data changed
- **deploy.yml** — on push, builds *only the current season* (79 views: 1 live + 78 rewound)

| View | Grid | History (per snapshot × snapshots) | Total per view | Time (2 leagues) |
|------|------|-----------------------------------|----------------|------------------|
| Live | 50,000 | 10,000 × 20 = 200,000 | 250,000 | ~3.5s |
| Rewound | 10,000 | 2,500 × 8 = 20,000 | 30,000 | ~0.4s |

Total per deploy: 1 × 250K + 78 × 30K ≈ **2.6M simulations** → **29s at 14 workers, 35s at 8 workers**.

**Why current counts are optimal (no change needed):**

- Model calibration error: **1.54 pp** (elo-v11.1)
- 50,000 grid → **0.50 pp** worst-cell sampling error (⅓ of model error)
- 10,000 history → **1.31 pp** worst band (below 1 pp display resolution)
- 2,500 rewound history → **~2.6 pp** (acceptable for trend lines)

Increasing to 200,000 grid would cost **4× time** (1.43s → 5.7s per league) for only **2× accuracy** (0.50 pp → 0.23 pp) — invisible on the 1 pp display. The current 50K/10K/2.5K choices sit exactly at the diminishing-returns knee.

**GitHub Actions impact:** CI runners have 2–4 cores. At 2 cores the deploy takes ~2.3 min; at 4 cores ~1.2 min. The 30-min refresh cadence means most runs skip the deploy entirely (no data change). No CI optimization needed.

## 🎯 Prediction table enhancements — shipped

The Prediction view of the table now:

- **Sorts itself on switch:** Prediction opens on xPts ↓, Current on position ↑.
  A sort picked inside a view is remembered for that view (in memory) and
  restored on switching back. `?sort=` still overrides on load.
- **Adds xG / xGA / xGD** (1 decimal, xGD signed): the attack/defence ratings
  read as goals per match against an average side of the division
  (`row.attack` / `row.defence`), sortable as `attack`, `defence`, `xg_diff`.
  *Replaced (September 2026):* the columns are now projected final **GF / GA /
  GD** -- goals so far plus the simulated rest, averaged over the runs
  (`expected_goals_for` / `expected_goals_against`). Labelled like the Current
  view's goal columns rather than "xG", which on this site means the match
  statistic from FotMob/Sofascore.
- **Drops Form**, which is now Current-only.
- **Shows Fixture Difficulty with 2 decimals** (`pipeline` rounds it to 2 now)
  as a pill centred on the **league's mean run-in**, not 1.50. With draws, an
  average side against average opponents earns about (3 − P(draw))/2 ≈ 1.37
  points a match, so a 1.50 neutral painted nearly every club red. Within
  ±0.02 of the mean the pill is transparent with a border. Below the mean it is
  red (harder), above it green (easier), reaching full colour at ±0.15, which
  is about the real spread.

`toggleTableView` (button handler: sort + re-render) is split from
`applyTableView` (visibility only, called at the end of `renderStandings`). The
stored plan had the handler call `renderStandings`, which already called the
handler, and that recursed.

## 🧪 elo-v12.0: sharper goals model, xG margin, and season odds with a strength shock (September 2026)

Scored with the **ranked probability score** alongside log loss and Brier: RPS
over home/draw/away for single matches, and RPS over the sixteen finishing
positions for season odds, where the order of the outcomes is the whole point.
Match-level comparisons are paired per match; season-level ones are
clustered by season-league (the sixteen clubs of one table are not
independent), so t has 20 clusters behind it, not 1,280 rows.

### Shipped: a strength shock in the Monte Carlo

The simulation held every club's strength fixed for the rest of the season, so
each run replayed the same odds and the finishing grid was too sure of itself.
Each run now draws one shock per club, N(0, 0.15) in log-odds of win against
loss, held for that run (`simulation/season.py`, `STRENGTH_SD`). Single-match
odds are untouched.

Backtest: every finished season 2016–2025, both divisions, simulated from the
start, a quarter, half and three quarters in, 10,000 runs each, scored against
the final table:

| sd | RPS (positions) | t | log loss of actual position | t | Brier | t |
|---|---|---|---|---|---|---|
| 0.05 | −0.00008 | −1.2 | +0.0019 | +0.9 | +0.0002 | +0.6 |
| 0.10 | −0.00049 | −3.0 | −0.0113 | −2.9 | −0.0008 | −1.3 |
| **0.15** | **−0.00084** | **−2.7** | **−0.0183** | **−3.0** | −0.0011 | −1.0 |
| 0.20 | −0.00105 | −2.3 | −0.0205 | −2.3 | −0.0005 | −0.3 |
| 0.25 | −0.00098 | −1.6 | −0.0178 | −1.6 | +0.0007 | +0.3 |

Negative in both divisions and both halves (2016–2020 small, 2021–2025
t ≈ −3.9 at 0.15, where K is faster and ratings move more). Re-measured through
the shipped `simulate_season`: RPS −0.00093 (t −3.1), log loss −0.016 (t −2.9).
Cost: about 45 % more CPU per simulation.

### Measured and rejected (match odds)

Baseline for all of these: the shipped blend, scored 2016+ (n=5,152): log loss
1.00178, Brier 0.59837, RPS 0.20926; −0.0039 / −0.0027 / −0.0012 against Elo
alone (t −2.8 / −2.7 / −2.5). Market gap on Eliteserien (n=2,552): +0.0114 log
loss, +0.0038 RPS.

- **Calendar: rest days, European and cup congestion — dead.** All UEFA
  competitions (qualifiers included, fotmob ids 10611/42/10613/73/10615/10216)
  and the NM Cup (206), 2014/15–2026/27, were pulled into
  `data/raw/fotmob_other_matches.json` (1,578 matches involving our clubs, ~85
  page requests). The shipped model's residual (actual points share minus the
  predicted one) against rest days of either side, rest-day difference, a
  European match within 4 days before or after, a cup match within 4 days
  before: every bucket |t| < 1.7, most < 1, no monotone pattern. The late-season
  and August market gap is not congestion.
- **Cup matches as extra rating updates — null.** 213 cup ties between two
  league clubs of that season, at K×0.5/K×1, with and without the attack/defence
  update, home or neutral: every variant within ±0.0001 log loss (|t| < 1).
- **Recalibration layers fitted walk-forward** (on all prior seasons, applied
  to the next): temperature on the blend settles at 1.09–1.12 and is worth
  −0.0010 (t −1.4); temperature + outcome biases −0.0006 (t −0.6); biases alone
  +0.0005; a multinomial stack of log Elo and log grid −0.0003. The home-bias
  that the market analysis found does not survive out of sample.
- **Multi-timescale ensembles** (attack/defence at ×0.5/×2/×3 the step,
  blended 50/50 with the shipped one; Elo at K 15 or 60 alongside): +0.0012 to
  −0.0002, nothing past |t| 1.1.
- **Offseason pull toward each club's own long-run level** (EWMA of its
  end-of-season deviation from the division mean) instead of the division
  mean, in Elo, attack/defence or both: best −0.0002 (t −1.8), and worse for
  Elo on its own.

### The ship rule, revised

`|t| >= 2` on a paired in-sample test was the bar for everything. At n ≈ 5,000
it has little power for effects of 0.0005 log loss, so small but consistent
gains (the spread below, the xG margin, each negative in every half) were parked
season after season, while the one thing it does not guard against, picking
the best of many sweeps, went unaddressed. For **cheap one-knob changes** the
bar is now:

1. the gain **out of sample** (the value chosen walk-forward from prior
   seasons only, scored on the next) is negative on log loss, Brier and RPS;
2. same sign in both date halves;
3. t ≤ −1 on that out-of-sample test;
4. ship a value shrunk toward "no change", not the sweep's best;

`|t| >= 2` stays for anything that adds complexity or a new data dependency.

### Shipped: de-shrinking the goals model (`ADConfig.spread` 1.10)

The grid is under-confident on favourites: where it prices the home side at
0.60–0.70 they win 0.72, at 0.70+ they win 0.81 (Elo: 0.67 / 0.77). Stretching
each side's attack − defence + finishing by s at prediction time (the online
update still learns against the unstretched rates, so the ratings are
unchanged):

| s, fixed, 2016+ | log loss | t | Brier | t | RPS | t |
|---|---|---|---|---|---|---|
| 1.05 | −0.00046 | −3.2 | −0.00026 | −2.8 | −0.00011 | −2.6 |
| 1.10 | −0.00080 | −2.8 | −0.00045 | −2.4 | −0.00019 | −2.2 |
| 1.15 | −0.00104 | −2.4 | −0.00056 | −2.0 | −0.00024 | −1.8 |

It survives refitting the blend weight on both sides (the best weight at s=1.0
gains only −0.00007) and is the same size at every stage of the season, so it
is not the offseason pull; it reads as the lag of a fixed-step online update.
**Walk-forward** from {1.0, 1.05, 1.10}: 1.10 is picked in every season
2019–2026, and out of sample it is worth −0.0011 log loss (t −3.0), Brier
t −2.6, RPS t −2.3; halves −0.0012 (t −2.7) / −0.0009 (t −1.7). With the grid
open to 1.20 the pick drifts to 1.20 and the out-of-sample gain is no larger
(−0.0014, t −2.1), so 1.10 is the shrunk value. Ported to the browser
(`scoreGrid`, `report.model.attack_defence.spread`).

### Shipped: xG margin of victory in the Elo update (`EloConfig.xg_margin` 0.05)

The term parked under "Post-elo-v11.1 knob sweeps", judged this time on Elo's
own odds, since what it changes is the displayed rating. Walk-forward from
{0, 0.05, 0.10}: −0.0007 log loss out of sample (t −2.0), Brier t −1.8,
RPS t −1.7, halves t −1.5 / −1.4. In-sample, γ 0.05 keeps 90 % of 0.10's gain
at a better t (−0.00055, t −3.2 against −0.00062, t −2.4). On top of the
spread its contribution to the blend is small (−0.00006), the reason it ships
is the ratings.

### Rejected out of sample: per-era K / α (K 50–80, α 0.5–0.75)

Walk-forward over K {30, 50, 80} × α {0.3, 0.5, 0.75}: the blend is +0.0002
*worse* out of sample, and Elo alone −0.0008 with the first half +0.0005.
The full-window sweep that found K=70–90 was selection, not signal. Closed.

### elo-v12.0 against elo-v11.1, all together

| scored 2016+ (n=5,152) | log loss | t | Brier | t | RPS | t |
|---|---|---|---|---|---|---|
| shipped odds (blend) | −0.00087 | −2.8 | −0.00048 | −2.3 | −0.00021 | −2.1 |
| Elo alone (the ratings) | −0.00055 | −3.2 | −0.00036 | −3.1 | −0.00016 | −3.0 |

Gap to the Eliteserien closing line: +0.0114 → +0.0107 log loss. The season
shock re-measured on top of the new match odds: sd 0.15 is worth RPS −0.0012
(t −3.7), log loss −0.023 (t −3.4) over the positions; 0.10 and 0.20 bracket it.

### Why are the favourites under-priced? Regression and lag, measured

The obvious suspect for compressed ratings is the offseason pull toward the
division mean. Swept jointly, Elo pull × attack/defence pull {0.80, 0.88, 0.94,
1.00} × finishing pull {0.50, 0.70, 0.85, 1.00} × spread {1.00–1.20}, against
elo-v12.0 (0.88/0.88/0.70, spread 1.10):

- No pull in the goals model (1.00) makes every metric worse (+0.0005 log loss)
  and still wants a spread of 1.10–1.15. A *stronger* pull (0.80) wants a
  *larger* spread (1.20). The compression is not the pull.
- Elo alone: 0.88 is still the best pull (0.80 +0.0002, 0.94 +0.0001, 1.00
  +0.0006).
- Walk-forward over the pulls at spread 1.10: +0.00015 (worse); with the
  spread free as well: −0.0004 (t −1.1), first half t −0.6. Nothing to change.
- A faster attack/defence step (×1.5, ×2) does not remove the need for the
  spread either; it is worse at every spread (×2: +0.0022, t +2.2).

So the stretch stays a prediction-time correction; its cause is not the pull
and not simple lag.

Also measured against elo-v12.0 and left alone:
- **Elo-side spread** (the rating gap × c at prediction): in-sample −0.0003
  (t −2.4) at c 1.10, and walk-forward picks 1.10 every season, but out of
  sample the gain is entirely in the first half (t −3.4); the second half is
  flat on log loss and slightly positive on Brier and RPS. Fails rule 2.
- **Draw model** (0.24–0.28 × 300–450), **ρ** (−0.12 to 0), **blend weight**
  (0.20–0.35) with the spread in place: all within |t| < 1.6.
- **Spread per division**, walk-forward (OBOS picks 1.20, Eliteserien
  1.00–1.20): +0.00005 against the single 1.10.

### Momentum, re-tested on the xG-era model — rejected again

The elo-v3 rejections (EWMA form, the autocorrelation damper) were on plain
Elo. The spread finding (ratings too close together) reopened the question: a
rating trailing a club that is still rising would look exactly like that. Three
readings, all at prediction time on top of elo-v12.0, scored 2016+:

- **Residual xG form** (EWMA of a club's recent xG difference above what the
  model expected, as a log-odds shift): worse in both directions at every
  weight (+0.2: +0.0086, t +4.0; −0.2: +0.015, t +7.0). Once the ratings have
  absorbed a result, nothing of recent form is left to add.
- **Attack/defence trend** (extrapolate the last 3/5/8 matches' change): flat
  or worse, up to +0.0028 (t +2.5).
- **Elo trend** (rating + β × its change over the last n matches): the one
  with a sign, consistently small gains in-sample (n 8, β 0.25–1.0: −0.00014
  to −0.00032, t −0.9 to −1.6) and mean reversion clearly worse (β −0.5:
  +0.0004, t +2.3). Walk-forward over n {5, 8, 12} × β {0–1} × within/across
  seasons: −0.00005 (t −0.1) out of sample, first half −0.0005 (t −2.1),
  second half +0.0004. The pick wanders (n 5→12→8, β 0→1). Rejected.

### Penalties and red cards — measured; the red cards' man advantage shipped in elo-v19.0 on the owner's call

fotmob's match details for every Eliteserien match 2020–2026 (1,608) are in
`data/raw/fotmob_match_extras.json`: each shot's minute, side, xG and situation
(penalty or not), red-card minutes and goal minutes. Pulled at one request
started every 1.75 s. xG rebuilt from the shots reproduces the stored values to
+0.00002 log loss (fotmob revises recent matches). Against elo-v12.0, both the
Elo xG update and the attack/defence observation switched together:

| variant | log loss | t | Brier | t | RPS | t | halves (log loss t) |
|---|---|---|---|---|---|---|---|
| penalty xG ×0 (non-penalty xG) | +0.00089 | +2.4 | +0.00057 | +2.2 | +0.00021 | +1.8 | +1.7 / +1.8 |
| penalty xG ×0.5 | +0.00035 | +1.9 | +0.00022 | +1.7 | +0.00007 | +1.3 | +1.5 / +1.4 |
| penalty xG ×1.5 | −0.00016 | −0.9 | −0.00008 | −0.7 | −0.00002 | −0.3 | −1.0 / −0.5 |
| half step after a red before 70' (106 matches) | −0.00002 | −0.1 | −0.00005 | −0.4 | −0.00003 | −0.5 | **+2.7** / −1.2 |
| same, before 60' | +0.00003 | +0.2 | −0.00002 | −0.1 | −0.00001 | −0.2 | +2.1 / −0.7 |
| no update after a red before 70' | +0.00020 | +0.5 | +0.00006 | +0.2 | +0.00001 | +0.1 | +2.9 / −0.7 |
| xG only up to the red, scaled to 90' | +0.00043 | +1.4 | +0.00022 | +1.0 | +0.00010 | +0.9 | +1.9 / +0.8 |

Penalties are signal, not noise: a side that wins them dominates the box, and
taking them out costs in both halves. Weighting them up is picked every season
walk-forward and is worth −0.00005 (t −0.2) out of sample, with Brier and RPS
slightly positive — nothing. Red cards flip sign between the halves; walk-forward
keeps the plain update every season. Both closed. (The script behind this table
was never committed, so whether its penalty rows read the extras' sides the
right way round cannot be checked; the red-card rows do not depend on the
side, and the penalties were re-measured with the sides corrected in
"fotmob's shot sides" below, with the same verdict.)

**Re-tested on elo-v18.0 (2026-11-26, `experiments/improvements/red_cards_v18.py`).**
Same extras (1,608 matches, 185 with a red, 82 with the first before 60'), scored
on those matches paired against the shipped model, with walk-forward selection from 2021.
Three new angles: a *bigger* step after an early red ("oversampling" the
match), a side-aware correction (each side judged against an expectation that
knows about the man advantage), and the suspension in the next match (pre-match
information). A lone red before 80' moves xG a minute ×2.12 for the side a man up, ×0.64 for
the side a man down, so the effect in the match is large.

| variant | log loss | t | Brier t | RPS t | halves (log loss t) |
|---|---|---|---|---|---|
| early-red step ×0.5 | +0.00052 | +0.64 | +0.40 | +0.30 | +0.95 / −0.01 |
| early-red step ×1.5 | +0.00110 | +1.57 | +1.60 | +1.69 | −0.04 / +2.14 |
| early-red step ×2.0 | +0.00230 | +1.88 | +1.96 | +2.04 | +0.16 / +2.35 |
| early-red step ×3.0 | +0.00635 | +2.69 | +2.78 | +2.82 | +0.79 / +2.87 |
| man advantage, Elo 300 pts × share of match | −0.00012 | −0.84 | −1.07 | −1.16 | −0.83 / −0.44 |
| man advantage, goals obs × e^∓0.2·share | −0.00015 | −0.51 | −0.75 | −0.93 | −0.16 / −0.52 |
| both (Elo 300, goals 0.2) | −0.00021 | −0.50 | −0.74 | −0.90 | −0.30 / −0.40 |
| suspended next match, Elo −20 | +0.00002 | +0.17 | +0.35 | +0.37 | +0.00 / +0.22 |
| suspended next match, goals ×(1∓0.03) | +0.00008 | +0.29 | +0.47 | +0.51 | +0.05 / +0.34 |

The extras' `side` is 1 for the home team (shots and cards alike; see
`shots_local.py`). A first run read side 0 as home and logged the man-advantage
and suspension rows with their sign flipped (+0.00012 … +0.00104); the rows
above are the corrected run, with each match oriented by its shots against
the stored xG. The step rows do not depend on the side.

Walk-forward from 2021: the step keeps the plain model from 2022 (OOS
+0.00176, t +1.98); the man advantage picks Elo 300 every season (with goals
0.2–0.35 from 2023), OOS −0.00017 (t −0.35, Brier −0.58, RPS −0.78; halves
−0.62 / +0.08); the suspension is never picked. Up-weighting gets worse the
bigger it is: no. The man-advantage correction points the right way on every
metric but is far from the bar on 1,608 matches, so a card backfill
(`fetch_red_cards.py`: Eliteserien 2015–2019 and late 2026, OBOS-ligaen
2015–2026, 4,128 matches, `data/raw/fotmob_match_cards.json`; 4,127 stored,
1 without events, no 403/429) re-tested it on 3.6× the matches.

**On all the card data (5,735 matches, 592 with a red; 5,255 scored 2016+),
elo-v19.0's penalty weight underneath.** `red_cards_v18.py` and
`man_advantage_fine.py` (Elo 0–4,800 points × goals 0–0.4).

- Early-red step: worse the bigger it is, now significantly (an earlier
  partial run on 4,083: ×1.5 +0.00083, t +2.36; ×2 t +2.93; ×3 t +4.04, both
  divisions). A red-card match says *less* about strength, not more. Rejected.
- Suspension in the next match: worse on every setting, never picked. Rejected.
- Man advantage: flat at about −0.00013 log loss across a wide ridge
  (Elo 1,600 / goals 0.15 to Elo 200 / goals 0.3), t −0.5 to −0.6. The
  divisions disagree: Eliteserien 2020+ gains more the bigger the Elo setting
  (−0.00047 at 2,000 / 0.15, t −0.82), OBOS-ligaen nothing anywhere and worse
  from about 600 points with goals 0.2. Walk-forward from 2017 −0.00000
  (t −0.02); from 2020 −0.00005 (t −0.18; halves −1.16 / +0.67).

The referee view's red-card cost is real (a side sent off alone: −0.58 points
and −6.1 rating points against expectation on 185 sides) but it is the match
itself, which no pre-match model can see. What the update can fix is a
~6-point mislearning in about 12 % of matches, which later results correct
anyway: worth about 0.0001 at most. Part of the cost is the side playing
worse (outplayed sides collect reds), which the rating should keep.

**Shipped in elo-v19.0 on the owner's call** ("I still want to keep it"). First
at Elo 300 / goals 0.25 (the best Brier and RPS t of the ridge and the least
calibration cost; Elo 1,600 / 0.2 takes it from 0.0041 to 0.0071):

| Elo 300 / goals 0.25 vs no correction | log loss | t | Brier t | RPS t | halves t | calibration error |
|---|---|---|---|---|---|---|
| all 2016+ | −0.00013 | −0.64 | −0.75 | −0.81 | +0.07 / −0.74 | 0.0040 → 0.0046 |
| Eliteserien | −0.00024 | −0.71 | −0.86 | −0.97 | +0.54 / −1.03 | 0.0056 → 0.0072 |
| OBOS-ligaen | −0.00002 | −0.09 | −0.10 | −0.06 | −0.60 / +0.20 | 0.0069 → 0.0069 |
| xG matches | −0.00022 | −0.58 | −0.70 | −0.79 | +0.17 / −0.96 | 0.0088 → 0.0073 |

then, before release, **the goals model's 0.25 alone** (below): the Elo shift
made Elo's own odds worse (+0.00008 on all 2016+, worse still the bigger it
is), so the ratings on the site are left as they were and only the goals
model learns differently from a red-card match. It misses both bars (|t| ≥ 2;
and the small-upgrade bar: the first half is positive and the walk-forward is
null). How it works: `attack_defence.man_advantage(reds)` is the home side's
net man advantage as a share of the match (each away red +(90 − minute)/90,
each home red the negative), and the goals model's observation is ×e^∓0.25×it
(`AttackDefence.observed`). Post-match information: no prediction moves except
through the goals model's ratings. The red cards are `data/red_cards.json`
(`{match_id: [[minute, side]]}`, side 0 home), built by `build_red_cards.py`
from the two raw card files and topped up by the hourly refresh from the
Eliteserien match details it already fetches (`fotmob.parse_match_reds`, 0
extra requests). OBOS-ligaen matches from December 2026 have none (fotmob's
details for them are never fetched), so they get no correction; its gain was
nil anyway. The harness reads the same file (`harness.REDS`; identity
7.8e-16); the research scripts switch it off to measure against the model
without it. The version history: elo-v19.0 0.99934 (−0.00026 against
elo-v18.0, t −1.01).

**The xG seasons alone (`man_advantage_fine.py --xg`, 2,596 matches:
Eliteserien 2020+, OBOS-ligaen 2023+).** They want a far stronger Elo
correction, still rising at 4,800 points and flat from 16,000 (where a red
makes the side a man up an expected win): Elo 16,000 / goals 0.1 −0.00045
(t −1.04), Brier t −1.07, RPS t −1.00, halves −0.31 / −1.14, calibration
0.0088 → 0.0064; the shipped 300 / 0.25 gets −0.00022 (t −0.58) there.
Walk-forward picks 4,800–32,000 every season: Elo alone from 2021 −0.00033
(t −0.91, halves −0.02 / −1.28), from 2022 −0.00040 (t −1.03, +0.18 / −1.71).
Everywhere, 16,000 / 0.1 is worse than shipped (+0.00003; OBOS-ligaen +0.00008):
the goals-only seasons do not want it. A split, scored on all 5,255 matches:

| variant | vs no correction | vs shipped | halves t vs none | calibration |
|---|---|---|---|---|
| shipped: 300 / 0.25 everywhere | −0.00013 (t −0.64) | — | +0.07 / −0.74 | 0.0046 |
| xG matches 16,000 / 0.1, others 300 / 0.25 | −0.00022 (t −1.02; Brier −1.06, RPS −0.99) | −0.00009 (t −0.94; halves −1.93 / −0.54) | −0.40 / −0.93 | 0.0052 |
| xG matches 16,000 / 0.1, others none | −0.00018 (t −0.90) | −0.00005 (t −0.41) | −0.15 / −0.89 | 0.0057 |
| xG matches 4,800 / 0.15, others 300 / 0.25 | −0.00020 (t −0.84) | −0.00007 (t −0.81) | −0.30 / −0.78 | 0.0055 |

(no correction 0.0039.) The split is negative on every score and both halves
against no correction and against shipped; its walk-forward is not run (four
numbers on the same matches). Not shipped: the owner's call.

**Is the big Elo number undoing xG the red inflated? (`red_xg_part.py`.)**
Correcting the xG the Elo update reads instead (home xG × e^(−b·f), away
× e^(b·f), result part alone) helps the Elo update's own odds a little; the shift on the
expectation makes them *worse*: Elo's own odds against no correction —

| Elo variant | all 2016+ | Eliteserien | OBOS-ligaen | xG matches |
|---|---|---|---|---|
| shipped: 300 on the expectation | +0.00008 (t +0.31) | −0.00006 | +0.00022 | +0.00008 |
| 16,000 on xG matches, 300 others | +0.00055 (t +0.82) | +0.00005 | +0.00104 | +0.00098 |
| xG corrected b 1.0, others none | −0.00006 (t −0.31) | −0.00026 (t −0.84) | +0.00015 | −0.00016 |

So the 16,000 setting's gain lives only in the blend with the goals model
(its own odds worse, calibration 0.0046 → 0.0088 on xG matches): not better
ratings, an interaction. Most of the shipped gain is the goals model's 0.25
(goals alone −0.00011 of the −0.00013). In the blend the xG correction reaches
−0.00027 on xG matches at b 2.0 / goals 0.25 (t −0.61, grid edge; −0.00015
on all 2016+, about the shipped −0.00013, +0.00007 against the split);
walk-forward from 2021 −0.00016 (t −0.51). It explains part of the xG
seasons' appetite, not all of it. Brann 0–2 Viking (2026-10-09, Viking down to
ten from 39', Brann won the xG 2.33–1.39): Brann's rating change −2.5 with no
correction, −9.7 shipped, −22.5 at 16,000 (three-quarters of K), −9.0 with
the xG corrected at b 1.0.

**The goals model's correction alone (Elo untouched), on 5,255 matches:**

| goals a | log loss vs none | Brier t | RPS t | halves t | vs shipped | calibration (none 0.0039) |
|---|---|---|---|---|---|---|
| 0.1 | −0.00006 (t −0.99) | −1.13 | −1.19 | +0.10 / −1.13 | +0.00007 | 0.0041 |
| 0.2 | −0.00010 (t −0.84) | −0.98 | −1.03 | +0.12 / −0.97 | +0.00003 | 0.0045 |
| 0.25 | −0.00011 (t −0.75) | −0.89 | −0.95 | +0.15 / −0.89 | +0.00002 | 0.0042 |
| 0.3 | −0.00012 (t −0.67) | −0.81 | −0.87 | +0.17 / −0.81 | +0.00001 | 0.0041 |

Eliteserien −0.00020 at 0.25 (t −0.79), OBOS-ligaen −0.00003; walk-forward
(goals only) from 2017 −0.00004 (t −0.22), from 2020 −0.00007 (t −0.25).
Nearly all of the Elo 300 / goals 0.25 gain, with the Elo ratings left as they
are (the Elo ratings never read the goals model: its odds only go into the
published blend and the season simulation). **Shipped this way in elo-v19.0.**

### Data sources, for the record

Sofascore now answers 403 from this machine on every endpoint (the OBOS xG
refresh included); FBref sits behind Cloudflare (403). Neither was retried.
fotmob's match details carry shot counts, shots on target and big chances for
Eliteserien back to at least 2017, but nothing for OBOS-ligaen before 2023.

## 🎯 Trend arrow on xG form (September 2026) — shipped

The arrow beside a rating (table and team view) was a weighted average of the
last 6 actual rating changes. Those are mostly result luck: an Elo change is the
surprise in a result, and surprises do not persist. Measured on 3,738
club-season windows with xG (Eliteserien 2020→, OBOS 2023→), correlation of the
arrow's value with the next 3 matches:

| window | signal | next 3 by xG | next 3 by rating Δ | mean age | label flips |
|---|---|---|---|---|---|
| linear 0.1…0.6, last 6 (old) | rating Δ | −0.01 | 0.06 | 13 d | 53 % |
| **linear 0.1…0.6, last 6 (shipped)** | **xG form** | **0.17** | **0.15** | **13 d** | 47 % |
| equal, last 6 | xG form | 0.17 | 0.16 | 19 d | 39 % |
| equal, last 3 | xG form | 0.14 | 0.13 | 8 d | 55 % |
| decay, half-life 21 days | xG form | 0.17 | 0.15 | 20 d | 46 % |

xG form per match is `K · (xG-implied score − expected score)`: the rating change
the chances alone would have produced (`pipeline.xg_form`, served per result as
`xg_form: [home, away]`). With it the window barely matters; the linear weights
keep the most recent information (the last three matches carry 71 %) at full
signal. Cut-offs ±1 / ±4 per match keep the old mix of arrows (the signal's sd is
2.9 against 4.3). Clubs or seasons without six xG matches fall back to the old
rating-change arrow and wording. Display only: no prediction changes, no
`MODEL_VERSION` bump.

## 🎨 Site pass: rewind/season bugs, projected goals, UI consistency (September 2026) — shipped

Display and data-payload changes only; predictions are untouched, `MODEL_VERSION`
stays elo-v12.0.

**New data in the report**
- `results[].xg` (`[home, away]`) printed under every played score, so a rating
  move can be read against the chances. `results[].xg_form` feeds the trend arrow
  (section above).
- `table[].expected_goals_for` / `expected_goals_against`: season totals averaged
  over the simulations -- goals so far plus the simulated scorelines. The Monte
  Carlo already drew them for the tiebreak; it now sums them. No extra random
  draws, so every probability is bit-identical. Shown in the Prediction table as
  projected **GF / GA / GD** (not "xG", which on this site means the match
  statistic); older reports without the fields show a dash.
- `careers.json` is no longer thinned to 400 points per club: Played Results and
  the arrows read each match's rating change by date, and the longest career
  (364 points) would have crossed the cap in 2027.

**Rewind and season-switch bugs fixed**
- Slider sat on matchday 1 after switching division while rewound (the divisions
  play on different dates): now the last matchday on or before the rewound date.
- Out-of-order responses: rewinds and season loads share one request counter, so
  a slow earlier fetch can no longer paint over a newer one; a pending slider
  fetch and the animation are stopped by every season change; a season load that
  fails keeps `state.asof` describing the page still on screen.
- `?season=` / `?asof=` are written back to the URL, so a reload or shared link
  lands where the reader was.
- Team view follows a promoted/relegated club into its division when the season
  changes, instead of showing today's rating and no matches.
- Finished seasons show "—" for fixture difficulty (no run-in) rather than a blank.
- Short club names (HamKam, Odd, ...) also applied to head-to-head meetings and to
  the matchday reports the finish-grid/ladder animation prefetches.
- Status line: a careers failure stays visible; a later successful season load
  clears an earlier error.

**UI**
- One pagination control (`pageNav`) everywhere, modelled on Played Results: Next
  Up is paged by ISO week, the team page and Compare head-to-head by page.
- Animation controls: labelled Play/Stop button, a bar under the panel head with
  the date on show, a progress bar and a 1×/2×/4× segmented speed control.
- Team view: tile strips for position/points/GD/played and for attack/defence as
  ± % against the division average (defence inverted, + is better), with a
  diverging bar; a quieter back button; form removed.
- Phones: rewind slider keeps its place above the view (it jumped mid-drag);
  Played Results and Next Up show crests only, larger.
- Model card: the modern era's xG weight is *lower* (30 %) than the legacy 45 %.

## 🎨 Team view mobile consistency (September 2026)

The "Played Results" and "Next Up" tabs already showed crests only (no team names) on mobile, with 40px crests and invisible-but-accessible name buttons overlaid. The team view's match cards used the same render functions but rendered inside `#team-content` instead of the main tab containers, so the mobile-only CSS selector missed them.

Extended the CSS selector from `:is(#played-results, #fixtures)` to `:is(#played-results, #fixtures, #team-content)` so the team view now matches the main tabs exactly: 40px crests, hidden names, accessible overlay. No JS changes needed — the existing `sideBlock`/`buildFixtureCard`/`playedCard` output already had the right classes.

## 🎨 Standings attack/defence columns and pill ramps (October 2026) — shipped

Frontend-only pass over the Table view (no `MODEL_VERSION` bump; `elo-v12.0` unchanged).

**Attack/defence columns.** `rateRow` already carried `attack`/`defence` as
`rates_against_average` (expected goals per match vs an average side); the table
now renders them as ±% vs the division average (`attack_pct`, `defence_pct` —
defence inverted so higher is always better) in red→gray→blue diverging pills
(`makePctPill`), sortable. The `Math.abs()` sign bug on the saturation term is
fixed (extremes now reach ~85 %/92 %), contrast verified AA at both ends
(5.01 / 5.65). i18n gained `th.attack.desc`/`th.defence.desc` (team-view hints
reused as `title=` tooltips).

**Fixture-difficulty pill.** The coarse three-step chip became a granular
monotone red→gray→green ramp (hue 0/135, flat background) scaled by the
league's own max |gap|, so the run-in reads as one axis rather than three
buckets — the extreme is now the league's hardest/easiest run-in, not an
arbitrary cutoff.

**Form.** Reverted to the git-history design (`9ebf7b5~1`): five W/D/L blocks
blue/gray/red, whole-form tooltip from new `form.tooltip` i18n key
(EN `{w}W {d}D {l}L`, NO `{w}S {d}U {l}T`). The column still sorts by the last
five's points (`formPoints`, out of 15). Form stays Current-view only — the
Prediction toggle drops it.

**Copy.** `Kamptakt` → `Kampprogram` in NO/EN.

**Validation.** `node --test tests/frontend.test.js` 13/13, `pytest` 276,
`build_site --only-season 2026` 79 views — all green after the final CSS change.

**Docs.** README audited line-by-line against the code and corrected: data
sources (Sofascore/football-data/Transfermarkt), era config applies to both
divisions from 2022 with xG weight *lower* not higher, 7 nav tabs + Team Focus,
Finish Grid dark-mode ramp/bands, the new Current/Prediction table columns,
ladder phone list, played-card xG, three Compare blocks incl. real head-to-head,
Model Card strength-shock row, team-view summary bullets, and a rewritten
"Key stats explained" (xPts = simulation mean, attack/defence = ±% display of
the rates, xG-form trend thresholds).

## 🧪 elo-v13.0: the IMPROVEMENTS.md sweep (October 2026) - shipped

Every model item in `IMPROVEMENTS.md` was measured one at a time against
elo-v12.2, then the survivors together, then the dormant hooks and the main
constants re-swept on top of them. Old rejections were re-run on the current
model rather than taken from this log (some came back different). Harness:
`experiments/improvements/harness.py`, a replay that reproduces the shipped
model to 2e-16 over all 5,663 played matches; each item's script and its
output are beside it (`out/*.txt`). The scripts import the model from `src`,
so they measured against elo-v12.2 when they ran; to reproduce them exactly,
put a worktree of `ed7b2b0`'s `src` first on `PYTHONPATH`.

Scoring as in elo-v12.0: log loss, Brier and RPS over home/draw/away, paired
per match; `all16` is both divisions scored 2016+ (n = 5,183), the xG window
the matches that carry xG (Eliteserien 2020+, OBOS-ligaen 2023+, n = 2,523).
"Out of sample" (OOS) means each season scored with the value that did best on
the seasons before it, 2019 onward (n = 3,743; 2021 onward for xG-only
changes), the ship rule for one-knob changes. Baseline elo-v12.2, all16: log
loss 1.00047, Brier 0.59760, RPS 0.20881, calibration 0.0084.

### Shipped

| change | what | out of sample |
|---|---|---|
| xG margin signed by xG (`EloConfig.xg_margin` 0.10, `xg_margin_smoothing` 0.25) | 1.1: a bug fix, below | Elo's own odds -0.00105 (t -2.91), Brier t -2.95, RPS t -2.79 |
| `xg_implied_score` by recurrence to 12 goals, normalised | 1.3 | neutral (Elo -0.000004, t -1.3); a correctness fix |
| offseason pull toward a value-shifted mean (`ADConfig.value_pull` 0.2) | 1.7 | -0.00127 (t -2.84), Brier t -2.74, RPS t -2.62 |
| early-season step (`ADConfig.early_boost` 0.5, `early_tau` 3) | 1.8 | -0.00080 (t -1.54), Brier t -1.32, RPS t -1.30 |
| strength shock 0.15 -> 0.20 (`simulation.season.STRENGTH_SD`) | season odds, below | RPS over places t -3.2 against 0.15 on the same model |

**All together against elo-v12.2**, all16: log loss -0.00127 (t -3.51), Brier
-0.00086 (t -3.41), RPS -0.00040 (t -3.34), halves t -2.44 / -2.53; OBOS
-0.00210 (t -4.00), Eliteserien -0.00043 (t -0.86), xG window -0.00079
(t -1.61). Elo's own odds (the displayed ratings): -0.00065 (t -3.10), on the
xG window -0.00132 (t -3.09). New figures: log loss 0.99920, Brier 0.59674,
RPS 0.20841, calibration 0.0095. Each part on top of the other two: value pull
-0.00078 (t -3.08), early step -0.00039 (t -1.80), margin -0.00003 on the
blend (its value is Elo's own odds).

**1.1, the xG margin was signed by the scoreline.** elo-v12.0's term added
`winner * gamma * ln(1 + |ln(home_xg / away_xg)|)`, `winner` from the goals:
a 1-0 win on 0.25 xG to 2.50 got the *largest* bonus, for being outplayed the
most, and draws and 0.0 xG were skipped. Variants, judged OOS on Elo's own
odds like elo-v12.0 judged the original:

| variant | Elo, all16 2019+ | t | halves t | blend |
|---|---|---|---|---|
| old form, gamma re-swept 0-0.12 | +0.00004 | +0.24 | +0.19 / +0.17 | -0.00000 |
| A1: signed by the xG winner, decided matches only | -0.00074 | -2.67 | -0.95 / -2.50 | -0.00006 |
| A2: zero when goals and xG disagree | -0.00045 | -2.41 | -1.15 / -2.12 | -0.00004 |
| **B: signed by ln((xg_h + c) / (xg_a + c)), every xG match** | **-0.00105** | **-2.91** | -1.63 / -2.46 | -0.00008 |

B picks gamma 0.12 and c 0.15 from 2021 on, the edge of the planned grid
(0.03-0.12 x 0.15-0.35). Widened to 0.4 the gain keeps growing (gamma 0.4:
-0.0026 in-sample) but the per-match t peaks at gamma 0.05-0.12 (-3.2) and the
OOS pick drifts to 0.3-0.4 at t -1.85, which reads as the margin standing in for
a larger xG weight. Shipped at 0.10 with c 0.25: c 0.05-0.25 are within
0.00015 and the larger c is the safer one at 0.0 xG.

**1.2, a logistic of a goal/xG margin instead of the result: rejected.**
S = 1 / (1 + 10^(-dy / c)), dy = w (xG_h - xG_a) + (1 - w)(G_h - G_a), w
0.5-1.0, c 1.5-4. Alone OOS -0.00105 (t -1.21) with the first half flat; blended
50/50 with the shipped observation -0.00124 (t -2.54) but the first half
positive (+0.77); for the matches without xG (a goal margin, rejected in elo-v3)
-0.00046 (t -0.37) and calibration worse (0.0142 against 0.0119). None of the
three moves the blended odds (+0.00018, +0.00004, 0).

**1.3.** The double loop stopped at 9 goals unnormalised: 5.0 v 0.3 xG scored
0.957 against 0.989. The recurrence is within 1e-6 of the untruncated sum at
ordinary xG and 2e-4 at 4+ a side. Effect on the odds: none to measure.

**1.7, squad market values: shipped in the goals model, not in Elo.** The
2026-09 test above put the pull on the Elo ratings only. Re-run, with
leak-free values (each season's target from the *previous* season's page;
91.5 % of club-seasons have one, the rest are up from the third tier) and with
the same-season page as a check:

| variant (all16) | in-sample | OOS 2019+ |
|---|---|---|
| goals model pulled toward mean + beta * v, beta 0.05 / 0.1 / 0.2 / 0.3 | -0.00025 (t -3.70) / -0.00047 (t -3.53) / -0.00085 (t -3.17) / -0.00113 (t -2.81) | picks 0.3 every season: **-0.00127 (t -2.84)**, halves t -2.87 / -0.80 |
| same, with the pull at 0.80 | beta 0.4: -0.00178 (t -2.29) | picks (0.4, 0.80): -0.00194 (t -2.53), OBOS only |
| same-season page (possible hindsight) | beta 0.05: -0.00022 (t -3.29) | -0.00097 (t -2.21) |
| Elo pulled the same way, beta 25-150 | Elo's own odds -0.00021 (t -2.16) at 25 | Elo -0.00031 (t -0.63); blend -0.00049 (t -2.83), halves -2.95 / -0.97 |
| Elo pull on top of the goals-model pull | | -0.00029 (t -1.68), xG window -0.00001 |
| newcomers seeded from value (Elo) | +0.00020 / +0.00097 at beta 50 / 100 | |
| in-season covariate gamma * dv in the rates | gamma 0.05: -0.00076 (t -2.44) | picks 0.1: -0.00120 (t -1.62), halves -1.95 / -0.41 |

Where it lands: OBOS-ligaen -0.00426 OOS (t -3.59), Eliteserien +0.00042; the
xG window -0.00021 (t -0.50); 2023+ Eliteserien +0.00004, OBOS -0.00067
(t -0.96). It is the prior that helps where results alone are noisy, so its
value now that OBOS has xG is small. Shipped at 0.2 (the pick is 0.3-0.4, and
a value pull clears |t| >= 2 as a new data dependency). The displayed Elo
ratings stay free of market values. The yearly data step is in docs/data.md.

**1.8, an early-season step: shipped.** Step k * (1 + g exp(-n / tau)), n the
club's matches so far that season, per club in the goals model (the zero-sum
Elo update uses the pair's mean n):

| g x tau | goals model, all16 | Elo | OOS |
|---|---|---|---|
| 0.2 x 3 | -0.00021 (t -2.42) | -0.00017 (t -1.47) | |
| 0.5 x 3 | -0.00045 (t -2.10) | -0.00030 (t -1.04) | |
| 1.0 x 3 | -0.00065 (t -1.58) | -0.00019 (t -0.34) | goals model picks it every season: -0.00080 (t -1.54), halves -1.08 / -1.11; Elo -0.00029 (t -0.62) |

Wider (g to 2.0) the pick wanders 1.0-2.0 and OOS falls to -0.00063
(t -0.97); re-sweeping the spread alongside (1.0-1.15) gives -0.00061 (t -1.47),
so `spread` stays 1.10. 2023+: Eliteserien -0.00044, OBOS -0.00079 (t -1.21).
Shipped at g 0.5 (half the pick), tau 3, goals model only.

**Season odds and the strength shock.** Every finished season 2016-2025, both
divisions, simulated from pre-season, a quarter, half and three quarters in
(10,000 runs) and scored on the final table, t clustered by season-league
(`experiments/improvements/season_check.py`):

| against | RPS over places | t | log loss of the place | t |
|---|---|---|---|---|
| elo-v13.0 at sd 0.15 vs elo-v12.2 | -0.00046 | -1.12 | +0.00268 | +0.54 |
| the margin change alone | +0.00001 | +0.43 | +0.00146 | +2.81 |
| elo-v13.0: 0.20 vs 0.15 | -0.00051 | -3.22 | -0.0125 | -2.58 |
| 0.25 vs 0.15 | -0.00077 | -2.44 | -0.0177 | -2.20 |
| 0.30 vs 0.15 | -0.00071 | -1.52 | -0.0127 | -1.24 |
| elo-v12.2: 0.20 vs 0.15 | -0.00040 | -2.60 | -0.0071 | -2.19 |
| **elo-v13.0 at 0.20 vs elo-v12.2 as shipped** | **-0.00097** | **-2.48** | **-0.0098** | **-2.58** |

The correctly signed margin spreads the ratings a little, so with the old shock
the season odds came out slightly too sure (Eliteserien place log loss
+0.0124, t +1.82). 0.20 beat 0.15 on elo-v12.2 as well, so part of the move is
the seasons added since elo-v12.0. The whole change is negative in both halves
(RPS 2016-2020 t -1.32, 2021-2025 t -2.12) and both divisions (OBOS RPS t -2.76).

### Rejected (or re-rejected)

- **1.4 xG/xGOT blend** in the goals model's observation, beta 0.15-0.5:
  +0.00002 to +0.00026, OOS +0.00027 (t +1.13); in the Elo update within
  ±0.00004. The xGOT signal stays out (as pure xGOT did in elo-v7).
- **1.5 provider calibration.** Goals per xG: FotMob (Eliteserien) 1.025 over
  1,616 matches (0.94-1.20 a season), Sofascore (OBOS) 0.987 over 907
  (0.92-1.07): no offset beyond season noise. A scalar on OBOS xG: x1.03
  -0.00044 (t -1.50) in-sample, OOS (picks 1.06) -0.00022 (t -0.53), second half
  +0.01. Sofascore's Eliteserien xG (886 matches with both, 3.17 a match against
  FotMob's 3.08, r 0.857) averaged in at 0.25 / 0.5: +0.00010 / +0.00030
  (matches the S4 result in experiments/LOG.md).
  Re-tested 2026-12-04 on elo-v19.1 as one gain g on every xG the model reads
  (Elo update, goals-model observation, finishing; xGOT untouched;
  `experiments/improvements/xg_gain.py`). Goals per stored xG 1.011 over 2,605
  matches (Eliteserien 1.029, 0.97-1.20 a season, only 2022 far off; OBOS
  0.981); per the model's xG (penalties x1.5) 0.986. On xG matches: x1.03
  -0.00025 (t -1.29), x1.06 -0.00039 (t -1.03), x1.10 -0.00044 (t -0.70),
  x0.95 +0.00065 (t +2.00); all of it in the goals model (Elo part -0.00002).
  Walk-forward picks jump 0.95-1.10 by season; OOS 2021+ +0.00016 (t +0.32),
  2022+ +0.00002. No gain: the attack/defence levels learn the scoring rate.
- **1.6A finishing in the learning rates.** The 0.75 xG + 0.25 goals
  observation does pull a good finisher's attack down against a target that
  includes all of its finishing; weighting finishing by 1 - alpha there (or the
  exact mixture) is worse: +0.00023 / +0.00024, OOS +0.00128 (t +1.86), Brier
  t +2.10, RPS t +2.45. The "contamination" works as shrinkage of the finishing
  term and stays.
- **1.6B centring the attack - defence level.** The opposite drift of mean
  attack and mean defence is the model learning the scoring rate (`base`
  cancels, see elo-v11): predicted goals a match track actual within about 0.1
  most seasons (worst: Eliteserien 2022, 2.88 against 3.25). Re-centring at
  each season start (x0.25 / 0.5 / 1) leaves outcomes flat (+0.00002 to
  +0.00010) and hurts scorelines (exact score +0.00388, t +2.98; over/under 2.5
  +0.00305, t +2.89, at full).
- **1.6C a tempo interaction** exp(tau e_h e_a), e = attack - defence against
  the division: outcomes within ±0.0001 (tau -1 to 2), exact scorelines worse
  for every tau > 0 (tau 1: +0.00202, t +3.15). The log-linear form is enough.
- **1.9 rest days and UEFA congestion, again.** Rest-day difference (64 % of
  matches equal), any competition or league only, as a shift on home advantage
  in either model: in-sample |t| < 1.9, OOS -0.00004 (t -0.44) and -0.00013
  (t -0.64). A UEFA match in the 4 days before (115 home, 122 away cases): OOS
  +0.00029 (t +1.87). Same verdict as elo-v12.0.
- **1.10 pitch surface: parked here, shipped in the second part** once the
  table was checked and the Eliteserien-only form found (see "elo-v13.0, second
  part"). Grass from Wikipedia's list of Eliteserien
  venues (Rosenborg, Brann, Lillestrøm, Haugesund, Bryne throughout; Viking to
  2017, Vålerenga to 2016, Stabæk to July 2023, Sandefjord to 2023; a few
  second-tier grounds guessed, since checked: normalize/surfaces.py). Both mismatch directions point
  the same way (the home side on its own surface does better), and one term
  for any mismatch, +10 Elo points, is -0.00017 in-sample (t -2.33) but all of
  it 2016-2020 (halves -2.52 / -0.83); OOS -0.00024 (t -0.55), Eliteserien
  alone -0.00093 (t -1.53), Elo's own odds worse (+0.00059). Fails the |t| >= 2
  bar a maintained table needs.
- **1.11 the dormant hooks and the constants, on the bundle.** OOS:
  `OUTCOME_BLEND` (picks 0.3-0.4) +0.00019; `blend_gamma` 0.1-0.6 never picked;
  `rho` -0.11 to 0 +0.00004; `ADConfig.home_beta` -0.00022 (t -0.56, second half
  +); `home_advantage_beta` +0.00001; `spread` +0.00033; Elo home advantage
  -0.00024 (t -0.92, second half +); goals-model home -0.00014 (t -0.26); modern
  K x alpha, Elo's own odds -0.00146 (t -2.06) but all of it from 2023 (picks
  K 45, alpha 0.6; first half 0.00) and the blend +0.00011, the K=70-90 trap
  again. Nothing moves.
- **1.12 refitted IPF instead of the online learner.** A time-decayed,
  opponent-adjusted multiplicative fit with empirical-Bayes shrinkage (tau0
  pseudo-matches at the mean), refit every matchday on everything before it,
  same observation and grid: half-life 120-730 days x tau0 3-12, every one
  +0.012 to +0.021 log loss against the online grid (t +5.5 to +7.7). The online
  learner stays. The synthetic shot-volume xG for matches without xG cannot be
  built from local data: the only shot counts on disk are FotMob's match extras
  for Eliteserien 2020-2026, which already have xG, and football-data's
  Norwegian CSV has no shots. Not scraped.

### Bookmaker benchmark (1.13)

`model/benchmark.py` keeps the raw closing prices beside the probabilities
(`data/odds_closing_prices.json`, from the same CSV) and de-vigs three ways.
Eliteserien 2016+, n = 2,576:

| | log loss | Brier | RPS | calibration | elo-v13.0 vs it |
|---|---|---|---|---|---|
| v4.0 (elo-v13.0) | 0.99475 | 0.59378 | 0.20649 | 0.0134 | |
| close, proportional | 0.98472 | 0.58670 | 0.20295 | 0.0089 | +0.01003 (t +3.37) |
| close, power | 0.98390 | 0.58632 | 0.20280 | 0.0078 | +0.01084 (t +3.53) |
| close, Shin | 0.98416 | 0.58643 | 0.20284 | 0.0076 | +0.01059 (t +3.48) |

Removing the favourite-longshot bias makes the market better, so the honest
gap is about 0.0108, not 0.0100. Quarter-Kelly on the model's edges at the
closing price (cap 2.5 % a bet, edge >= 3 %): 1,947 bets, 30 % won, ROI -1.5 %,
bankroll x0.31 (Elo alone -6.8 %). Closing-line value needs pre-closing prices,
which the CSV does not carry. `python -m elitetracker.backtest_cli --market`
(or `research run`) prints all of it; `--calibration` writes the Explore view's
file, which `build_site` also writes every build.

**xG era only (re-run November 2026 on elo-v17.0, `--score-from 2021`).** xG
starts in 2020, so 2021 is the first season with a full year of xG behind the
ratings. Eliteserien 2021-2026, n = 1,376 priced: the shipped odds are +0.00299
log loss behind the power de-vigged close (t +0.70; first half -0.00510, second
half +0.00998), against +0.00835 (t +2.77) from 2016. Elo alone +0.00978 behind
the proportional close (t +2.19). Quarter-Kelly, edge >= 3 %: 994 bets, 34.9 %
won, ROI +12.1 % stake-weighted, bankroll x4.53, max drawdown 50.5 % (2016+:
ROI +0.8 %, x0.62, drawdown 90.5 %); Elo alone +1.7 %, x0.96. Flat stakes
+8.0 % (se 5.5 %, t +1.44; bootstrap 95 % CI -2.4 % to +19.3 %). By season
(flat): 2021 -4.0 %, 2022 +17.5 %, 2023 +18.2 %, 2024 +5.7 %, 2025 +13.8 %,
2026 -13.7 %. At Pinnacle's price +11.6 % (885 bets, t +1.92); at the market
average -21.1 % (109). Away bets +10.0 % (619), home +2.8 %, draws +9.3 %
(108). The profit sits in edges over 20 % (+22.8 %, 323 bets); 3-20 % edges
return about 0. The average claimed edge is 17.7 % against 8 % realised, and
bets fire on 72 % of matches: the model is still over-confident against the
close, and the result is not yet significant.

**At Norsk Tipping's margin.** Oddsen's 1X2 margin on the one pre-match
Eliteserien price open on 22 November 2026 (Sarpsborg 08 - Lillestrøm, 2.05 /
4.10 / 2.95) is 7.1 %, against Pinnacle's 3.25 % mean closing margin 2021+.
The 2021+ closing prices recut to a 7.1 % margin (same fair line, margin spread
proportionally / by the power method): edge >= 3 % gives 820 / 798 bets, flat
ROI +5.1 % / +5.6 % (t +0.84 / +0.94), Kelly ROI +10.2 % / +8.7 %, bankroll
x2.69 / x2.27; edge >= 10 % flat +11.9 % / +8.1 % (t +1.39 / +1.00). At 9 %:
edge >= 3 % flat +4.4 % / +2.1 %. This assumes Oddsen's line sits on the
close's; Oddsen's own prices were not recorded, so the test of the real thing
is still to come.

**Norsk Tipping's prices from FotMob (22 November 2026, 20 matches).** FotMob's
match page shows Norsk Tipping's 1X2 prices under the score, still there after
full time. Read by hand in the browser for 20 Eliteserien matches (HamKam -
Viking, round 1, and the 19 latest up to Tromsø - Viking on 21 November), one
page at a time 4-7 s apart; nothing scraped into `data/`. Margin 6.84 % mean
(6.5-7.2 %), so the 7.1 % above holds. Log loss on the 20: model 0.9509, Oddsen
power de-vigged 0.9372. Quarter-Kelly's rule (edge >= 3 %) picks 9 bets at
Oddsen's price: 3 won, -2.00 units flat (-22 %). The model sits within about
3 points of Oddsen on most matches; the big gaps were Lillestrøm - Aalesund
(home 68 % against 55 %), Tromsø - Bodø/Glimt (home 18 % against 12 %) and
Molde - Bodø/Glimt (29 % against 24 %). Twenty matches settle nothing (a flat
bet's se is about 0.4 units); football-data's CSV had only round 1 of 2026
priced, so the close could not be set beside them.

**Norsk Tipping against Pinnacle, 2024 (99 matches).** A random 100 of 2024's
240 (seed 2024) read the same way from FotMob, the date in each page's heading
checked against the match; one (Odd - HamKam) showed no odds. Margin 6.91 %
against Pinnacle's 3.59 % on the same matches. The fair lines agree closely:
power de-vigged, NT minus Pinnacle +0.12 / -0.35 / +0.23 pp (home / draw /
away), sd 2.3 / 1.0 / 2.0 pp, largest gap 8.6 pp. The extra margin falls on
outsiders: NT's price over Pinnacle's is 0.907 under 15 % fair probability,
0.95-0.96 at 15-35 %, 0.98-0.99 above 35 %. Fitted per outcome, NT implied =
a + b x Pinnacle fair (H +0.038 + 0.971, D +0.046 + 0.888, A +0.032 + 0.976).
Log loss on the 99: model 1.0089, Pinnacle 1.0197, NT 1.0277.

At NT's real prices (these 99 plus the 20 from 2026, 119 matches): edge >= 3 %,
63 bets, flat -16.6 % (t -0.89), Kelly +24.9 %; edge 3-15 %, 50 bets, flat
-27.2 % (t -1.30), Kelly -14.1 %. The full 2021+ backtest (1,376 matches) with
the close re-priced to NT's fitted shape: edge >= 3 % flat +3.8 % (t +0.66),
Kelly +8.1 %, x2.14; **edge 3-15 % flat -5.0 % (t -0.81), Kelly +0.8 %,
x0.99**; edge >= 15 % flat +14.5 % (t +1.34), Kelly +14.2 %, x1.94. At the
Pinnacle close itself the 3-15 % band is flat -0.1 % (679 bets) and >= 15 %
+17.8 % (t +1.83). By season (NT-shaped, 3-15 %): -5.7 / -10.0 / +3.2 / +6.4 /
-20.7 / -3.1 %. Small edges are worth nothing even at Pinnacle and lose at NT's
margin; whatever profit there is sits in edges over 15 %, a cut picked after
seeing these results, so it needs a season out of sample before it means
anything. The 119 prices are in `data/odds_norsktipping.json`;
`experiments/improvements/norsk_tipping.py` prints all of the above.

**In the model view (November 2026).** The calibration view's betting fact
now stakes from 2021 (`research.BETTING_FROM`) instead of 2016, adds what one
unit returned on edges of 3-15 % and over 15 %, and a second fact gives the
same at Norsk Tipping's fitted prices (`benchmark.norsk_tipping_shape`,
`reprice`); the scores against the close keep 2016+. Nothing the model
publishes changes, so no version bump.

**Norsk Tipping betting rules, full sweep (11 December 2026, elo-v20.0; no change).**
Which edges to back at NT's fitted prices (the close recut to NT's shape, as
the value test), Eliteserien xG matches 2021-2026 (1,376), flat units, one bet
a match (the best edge inside the rule). 11,550 rules: the model's chance
shrunk toward the market's (lam 1 / 0.75 / 0.5 / 0.35 / 0.25), minimum edge
0-30 %, maximum edge 5 %-none, the outcomes allowed (all seven subsets of
H/D/A) and a price band; a rule must bet 15 times a season.
`experiments/improvements/nt_strategy.py [family]` prints all of this.
- Under v20 the site's rules: edge >= 3 % 743 bets, flat +4.3 % (t +0.72),
  Kelly x2.60; 3-15 % -6.5 % (t -1.05); >= 15 % +24.2 % (t +1.98) (v19: +3.8 /
  -5.0 / +14.5 %).
- In sample the best rule is +92 units (+29.7 %, t +3.11): lam 0.5, edge
  0-10 %, away only. The top ten all back outsiders (away or draw+away, price
  2-7); home-only and draw-only rules never earn. The best per knob: lam 0.5-1
  alike, minimum edge 0-8 % alike, outcomes A / DA / HA / HDA alike, prices
  under 2.5 bad.
- **Out of sample the full grid adds nothing.** Walk-forward (pick on the
  seasons before, bet the next, 2022-26): +2.8 % (t +0.39), +13 units, against
  the site rule's +7.6 % (+46 units) on the same seasons; the pick changes
  every season. Leave one season out: +7.2 % (t +0.91) against +4.3 %.
- Smaller families, the same two checks (walk-forward / leave-one-out, site
  rule +46.3 / +31.6 units):
  minimum edge only +48.2 / +62.8 units (+8.8 % t +1.22 / +11.9 % t +1.60);
  edge band +21.4 / +56.9; minimum edge + outcomes +38.2 / +55.7; minimum edge
  + lam +23.5 / +57.0; minimum edge + price +29.7 / +52.0. Only the minimum
  edge picks steadily (6-8 % in every leave-one-out split, 2025-26
  walk-forward); nothing reaches t 2.
- Real NT prices (119 matches): edge >= 3 % 52 bets -6.5 %; edge >= 15 % 21
  bets +24.5 % (t +0.65); the in-sample best 19 bets -56.1 %.
- **Verdict:** no betting rule beats "back the best edge above a few percent"
  out of sample. A minimum edge of 6-8 % instead of 3 % is the one cut that
  holds in both checks (+12 to +17 units over 2022-26) but not at t 2; the
  outsider tilt is the in-sample story and does not carry.
- **Owner's call (same day): the site's value test backs edges of 6 % or more**
  (`research.MIN_EDGE`, in `calibration.json` as `min_edge`; bands 6-15 % and
  over 15 %). At the close: 811 bets, flat +12.3 %, Kelly +15.8 % on stakes,
  x6.11, worst fall 45 % (3 %: 982 bets, +14.2 %); at NT's fitted prices 581
  bets, flat +13.6 %, x3.16. Nothing the model publishes changes, so no bump.

### Scrapers (phase 2): nothing added (passive parsing came later: see "IMPROVEMENTS.md, checked item by item")

Re-tested on elo-v13.0 with the local match extras (Eliteserien 2020-2026,
1,608 matches, 503 penalties, 185 red cards): penalty xG x0 / x0.5 / x1.5
+0.00058 / 0.00000 / +0.00078, OOS +0.00045 (t +0.87) (these penalty numbers
moved the wrong side's penalties: the extras' `side` is 1 for home; corrected
in "fotmob's shot sides" below, verdict unchanged); a step down-weighted by
an early red card (r = 1 - s (90 - minute) / 90, s 0.35 / 0.65) +0.00040 /
+0.00055 and never picked OOS. Neither is used, so neither gets a parser.
Lineup values: elo-v4 above (even a perfect starting XI is worth at most 0.0025;
upcoming lineups do not exist before kickoff; FotMob serves present-day
values). Odds in a payload already fetched: `refresh` asks FotMob's match
details for Eliteserien only (football-data covers those) and Sofascore's
statistics endpoint for OBOS-ligaen, which has no odds, so there is nothing to
piggyback on. No request was added anywhere; the one network call in this pass
was football-data's CSV, once, to store the raw prices.

### Pipeline (3.1)

Already done in elo-v12.2: the season-shape snapshots run with
`tally_conditionals=False` (`simulation/history.py`), which is where the
+32 % in "High-stakes matches" came from.

## 🧪 elo-v13.0, second part: play-offs in the simulation, the surface edge (October 2026) - shipped

The owner's answers to the first part's questions, in the same release (worked
on as "elo-v13.1" before the version rules; see "Model versions").

**Play-offs (`simulation/playoffs.py`).** The table's promotion and relegation
chances used to stop at the places: OBOS-ligaen's top two and both divisions'
15th-16th. Each Monte Carlo run now plays the ties after the last round, in
the format of that season (NFF, checked against Wikipedia's play-off articles):

- OBOS-ligaen 3rd-6th, single matches at the higher-placed club: from 2019 a
  ladder (5th v 6th, the winner away at 4th, then away at 3rd); 2015-2018 3rd v
  6th and 4th v 5th, the winners meeting at the higher-placed one's ground.
- The bracket winner v Eliteserien's 14th over two legs: promotion for one,
  relegation for the other.
- OBOS-ligaen's 14th v a second-tier side over two legs to stay up. That side is
  outside the data, so it is rated the way the model rates any club arriving
  from that tier: the Elo ladder floor (1330), its division's attack and defence
  less `newcomer`.
- A tie level after 90 (or 180) minutes: extra time settles half (30 minutes at
  Norwegian scoring rates leave it level about half the time), in proportion to
  the two sides' win odds; the rest is a coin on penalties.

Each match is drawn like a season fixture (the blended odds, the run's strength
shocks, a scoreline from the goals model for the two-legged ties), on a random
stream of its own, so the finishing chances are exactly what they were. A tie
with the other division takes its side run by run from a simulation of that
division at the same seed (the same tables its own report draws), with the
strength it finished there with. Reports carry `promotion_probability` (OBOS),
`relegation_probability` and `playoff_win_probability` per club; the table's
up/down columns and the team view's Outlook read them (older reports fall back
to the places). The season-shape snapshots and the race lines stay on places.

On 2026 (14 October, 50,000 runs): Aalesund, 14th in 29 % of runs, goes down
through the play-off in about 35 % of those (relegation 48 % against 38 % from
15th-16th alone); OBOS-ligaen's bracket winner wins the final 35-40 % of the
time; OBOS-ligaen's 14th loses to the second tier about 39 % of the time. For
comparison, Eliteserien's 14th went down 5 times in 2014-2024. Cost: one
preliminary simulation of the other division per report (history snapshots
skip it): a full build of every season went from 421 s to 554 s on 8 workers.

**The surface edge (`normalize/surfaces.py`).** IMPROVEMENTS 1.10 pursued with a
checked table (the Eliteserien venue list, then Nye Høddvoll, Melløs, Øster Hus
Arena, Nammo stadion and Bislett one by one: Hødd and Raufoss turned out to be
on turf, Sandnes Ulf on grass only until 2019). On elo-v13.0, both divisions
2016+, the mismatch edge (home side on a different surface from its visitor):

| form (all on Eliteserien unless said) | in-sample | out of sample 2019+ |
|---|---|---|
| any mismatch, Elo, both divisions | | -0.00021 (t -0.90); Eliteserien -0.00065 (t -1.77), OBOS +0.00022 |
| same, goals model / both models | | Eliteserien -0.00113 (t -1.25) / -0.00080 (t -0.71); OBOS worse |
| grass hosting turf / turf hosting grass, Elo | | Eliteserien -0.00032 (t -1.72) / -0.00038 (t -2.06) |
| Eliteserien only, Elo, in the rating update too, +10 | -0.00031 (t -2.91), halves -1.96 / -2.16 | grid 10-80 picks 80: -0.00116 (t -1.19) |
| **Eliteserien only, the prediction only, +10** | **-0.00031 (t -2.98), halves -2.13 / -2.08** | grid 0-20: **-0.00045 (t -1.88)**, Brier and RPS too, both halves |

Familiarity rather than one surface being harder: both directions point the
same way. It lives in Eliteserien (45 % of its matches are mismatched, 24 % of
OBOS-ligaen's, where it is slightly worse). Shipped as the prediction-only
Eliteserien form at +10 Elo points, the value shrunk from walk-forward's 20-60:
it clears |t| >= 2 in-sample as a new data dependency and the out-of-sample
rule. The ratings and their history never see it; the backtest, the fixture
odds, the season simulation, the season-shape snapshots and the compare tool
(`report.model.surface`) all do. The table needs a line when a club changes
surface or a grass club comes up.

The gap to the Eliteserien closing line (2016+, n = 2,576, proportional
de-vig) across the pass: +0.0107 log loss on elo-v12.2, +0.0100 after the
first part, +0.0097 with the second (t +3.29). All matches 2016+: 1.00047 ->
0.99920 -> 0.99905.

**Market values, fetched politely.** `python -m elitetracker.research
market-values --season YYYY [--dry-run]` (`sources/transfermarkt.py`): two
Transfermarkt competition pages a season, 4-8 s apart, a browser fingerprint,
stop at the first 403/429, joined to our clubs by folded name (the Sofascore
stems plus Transfermarkt's "FF", aliases for HamKam, KFUM-Kameratene, Lyn 1896,
Ullensaker/Kisa, then a unique containment), saved per league. Season S is
stored from saison_id S - 1, the file's own convention (the stored 2026 values
are saison_id 2025's). Checked with one dry run for 2026: 32 of 32 clubs joined,
values within a few percent of September's. Run it once a year after the
season; never from `refresh` or CI.

**Explore views, all ten candidates.** Added `races` (race lines from the season
shape, a race picker), `lift` ("Heisen": both divisions as lanes, promotions blue
and relegations red), `river` (every club's rating since 2015, the division's
clubs in colour), `h2h` (all-time points a match for every pairing in the
division), `scorelines` (each scoreline's share against the model's average
chance, from a new block in `calibration.json`) and `stakes` (the run-in's
decisive matches by race and date). The scoreline check over 5,183 matches: 1-1
11.4 % against 10.9 % expected, 0-0 5.0 % against 5.8 %, 2-2 6.1 % against
5.5 %. Which views stay is the owner's call after seeing them (seven kept;
they wait on `explore/*` branches -- see "Explore: which views stay").

## 🔁 The play-off from fotmob (elo-v18.0, November 2026) - shipped

The play-off was simulated whole until `playoff_outcomes.json` got the season
by hand, so a ladder match already played was still a coin. `refresh` now
reads fotmob's "Eliteserien Qualification" (league 60) into
`playoff_fixtures.json` (`refresh_playoffs`): one page, only from OBOS-ligaen's
last round until the tie is decided, and then only at first sight, after a
kickoff still without a result, and at 06 and 18 UTC (the scraping rules'
one exception, `docs/data.md`). A played ladder match is known by its host
(5th, 4th, 3rd, once the table is final) and its winner goes through in every
run; the tie (the pairing that meets twice) settles promotion and relegation
once both legs are played, by fotmob's `eliminatedTeamId` or the aggregate.
The draws are taken either way, so the random streams stay as they were.
The page shows each match's score, or its kickoff. Not done: OBOS-ligaen's 14th's
tie with the tier below. (A first leg's score carried into the second: done
in v9.1, `Playoffs.first_leg`.)

2026 on 22 November: Odd 1-0 Bryne (5th v 6th). Odd's 51 % for that match is
now 100 %, Stabæk - Odd (29 November, 14:30) is the certain second match
(Stabæk 73 %), and the tie's pairings move a little (Kristiansund - Stabæk 18.0 %
-> 19.5 % of the runs).

**The play-off moves the Elo ratings.** A played play-off match is rated like a
league match (OBOS-ligaen's config, goals only: these matches have no xG on
disk), in kickoff order, in both the season's ratings (`build_rating_table`) and
the career replay (`career.replay`'s `playoffs`), so it reprices the play-off's
later matches and carries into next season's seeds; it joins no table and no
division's offseason pull. The goals model leaves it out. Odd 1-0 Bryne: Odd
1406.7 -> 1420.5, Bryne 1437.7 -> 1423.9; Stabæk - Odd's home win 73.1 % ->
72.7 %. Play-off results are also stamped in `inputs_digest` now (before this,
a new result would not have rebuilt a cached view).

A MAJOR bump (new data the ratings read), which absorbs the unreleased
elo-v17.1. The first push carried 2026's play-off only, which no earlier
season's ratings can see.

**The backfill, and the test (same release).** `research playoffs` read fotmob's
league 60 for 2015-2025 (11 pages, 4-8 s apart): 49 matches, 54 with 2026's.
Every club was already in the data, and the tie's winner agrees with
`playoff_outcomes.json` in all eight two-legged seasons; 2019 was level on
aggregate (Start through on away goals, which fotmob does not mark), and in
2020 and 2021 the tie was one match. The replay (`career.replay`'s
`playoffs`) now rates them every season, so each season's opening ratings move;
the backtest rates them without scoring them (`walk_forward`'s `playoffs`).
`experiments/improvements/playoff_elo.py`, with against without, every league
match 2016+ (5,255):

| | log loss | Brier | RPS |
|---|---|---|---|
| shipped, all | -0.00006 (t -1.10) | -0.00004 (t -1.06) | -0.00002 (t -1.05) |
| shipped, 2016-2020 / 2021+ | -0.00004 (t -0.68) / -0.00007 (t -0.87) | | |
| shipped, Eliteserien / OBOS-ligaen | -0.00003 (t -0.72) / -0.00008 (t -0.87) | | |
| Elo alone, all | -0.00011 (t -0.55) | -0.00007 (t -0.49) | -0.00003 (t -0.49) |

Better in both halves and both divisions, on every score: shipped under the
small-change bar (both halves, no knob to fit). Too small to show in the model
view's version history (0.006 points of skill), so `model_versions.json` was
not rerun for it.

## 🧪 Penalty xG at 1.5 (elo-v19.0, November 2026) - shipped on the owner's call

The penalty weight, swept finer on elo-v18.0 with the sides corrected
(`experiments/improvements/penalty_weight_fine.py`; as Rank 5: the weighted xG
feeds the Elo update and the goals model's observation, not rescaled;
finishing and keeping read the stored xG). Paired against elo-v18.0,
Eliteserien 2016+ (2,616 matches; only the 1,608 with shots change directly):

| penalty xG | log loss | t | Brier t | RPS t | halves (log loss t) |
|---|---|---|---|---|---|
| x1.1 | -0.00016 | -1.81 | -1.58 | -1.38 | -1.21 / -1.40 |
| x1.2 | -0.00029 | -1.68 | -1.45 | -1.26 | -1.14 / -1.28 |
| x1.3 | -0.00040 | -1.55 | -1.32 | -1.13 | -1.08 / -1.17 |
| x1.4 | -0.00049 | -1.42 | -1.19 | -1.00 | -1.01 / -1.06 |
| **x1.5** | **-0.00056** | **-1.29** | -1.06 | -0.88 | -0.94 / -0.96 |
| x1.6 | -0.00060 | -1.16 | -0.93 | -0.75 | -0.87 / -0.85 |
| x1.7 | -0.00063 | -1.03 | -0.80 | -0.63 | -0.81 / -0.74 |
| x1.8 | -0.00062 | -0.90 | -0.66 | -0.50 | -0.72 / -0.63 |
| x2.0 | -0.00054 | -0.63 | -0.39 | -0.23 | -0.55 / -0.42 |
| x2.25 | -0.00030 | -0.28 | -0.04 | +0.11 | -0.32 / -0.15 |
| x2.5 | +0.00003 | +0.03 | +0.27 | +0.41 | -0.14 / +0.11 |
| x3.0 | +0.00108 | +0.65 | +0.89 | +1.01 | +0.18 / +0.64 |

Log loss bottoms out at 1.7-1.8, Brier at 1.6-1.7 and RPS at 1.5-1.6;
between 1.5 and 1.7 the difference (0.00007) is a tenth of its standard
error. Walk-forward (each season the weight that did best before it) picks
1.7-2.5 and loses: from 2021 +0.00029 (t +0.22; 2021 picked 2.5), from 2022
-0.00055 (t -0.42) with RPS +0.00004. Chasing the log-loss optimum
overshoots, so the value is 1.5, where all three scores gain in both halves.
It fails the small-upgrade bar (out of sample, both halves) and the |t| >= 2
bar for new data the model reads; shipped on the owner's call ("push out
every bit of accuracy").

Shipped as `model_xg`: npxG + 1.5 (xG - npxG) where npxG is known, the
stored pair elsewhere (OBOS-ligaen from Sofascore has no npxG). npxG was
filled into `xg.json` for the 1,608 Eliteserien matches 2020-2026 from the
local shots (`npxg_from_extras.py`: the stored xG less the side's penalty
xG, sides oriented; the 15 September 2026 matches fotmob revised after the
pull keep their revised xG, a penalty's xG being a fixed 0.79); `refresh`
has written npxG since October 2026. 8 Eliteserien 2026 matches between the
two still have none and read at weight 1 until fetched. Against elo-v18.0
with the shipped code: Eliteserien 2016+ -0.00051 (t -1.16), Brier -0.00027,
RPS -0.00010, calibration error 0.0077 -> 0.0055, halves -0.94 / -0.81; every
match 2016+ -0.00025 (t -1.14).

## 🔎 IMPROVEMENTS.md, checked item by item (October 2026)

A read-through of the plan against what was done found five tests the first
pass had left out and one instruction it had skipped. All on elo-v13.0 as released
(`experiments/improvements/audit_gaps.py`, out-of-sample = walk-forward pick
from prior seasons, 2019+):

| item | test | result |
|---|---|---|
| 1.5 | separate `alpha` x `k_shots` for Sofascore's xG (OBOS-ligaen), 0.6-0.9 x 0.035-0.065 | OOS 2024+ -0.00044 (t -0.25); in-sample best -0.00115 (t -0.75). Rejected |
| 1.6B | online centring of the attack - defence level after every match (0.5-5 % a match) | never picked OOS; over/under 2.5 worse as it grows (+0.0033, t +1.5 at 5 %). Rejected |
| 1.7 | goals-model newcomers seeded from squad value (same-season page, beta 0.1-0.3) | OOS -0.00012 (t -0.42), xG window +0.00021. Rejected (as in Elo) |
| 1.7 | the shipped value pull by stage | rounds 1-10 -0.00136 (t -2.33), rounds 11+ -0.00049 (t -2.02): it is the early-season prior it was meant to be. Season odds from pre-season, elo-v13.0 against elo-v12.2: RPS over places -0.00179 (t -2.15), log loss of the place -0.0151 (t -2.02); a quarter in -0.00124 (t -2.31), three quarters -0.00030 (t -1.91) |
| 1.11 | the dormant hooks and the constants re-swept after the surface edge | nothing moves: `OUTCOME_BLEND` +0.00015, `blend_gamma` never picked, `rho` +0.00004, `home_beta` -0.00022 (t -0.56, second half +), `home_advantage_beta` -0.00005, `spread` +0.00036, `early_boost` -0.00013 (t -0.52); `value_pull` still wants 0.3-0.4 (-0.00057, t -2.02, second half -0.40), so 0.2 stays the shrunk value |
| 1.12 | an offseason IPF anchor: at each season start, blend the online ratings toward an IPF fit of everything before (half-life 365 days, tau0 6) | worse at every weight (0.15: +0.00030; 0.5: +0.00166, t +2.53); never picked OOS. Rejected |

**2.1, passive parsing, added.** The plan asks to record npxG and the first red
card's minute from the payload already fetched, even though neither feeds the
model. `sources/fotmob.parse_match_details` now takes both from the same
match-details response `refresh` has always read: entries in `data/xg.json`
grow from `[xg, xg, xgot, xgot]` to `[..., npxg, npxg, red_minute]` (90 when
there was no red card) for every match fetched from now on; 2- and 4-value
entries stay valid, and every reader takes the first two (xGOT the next two
where there are four or more). No request was added. Older seasons only get
them through the manual backfill, `research xg --refresh --seasons ...`, which
now follows the scraping rules: a 4-8 s jittered wait, the file saved after
every match, a stop at the first 403 or 429 (it used to retry with backoff at
1 s). Checked on one payload (match 5104878, fetched once): xG and xGOT equal
the stored values, npxG removes the two 0.79 penalties, the red card at 39'.

What the payload has besides (2.1.3 and 2.1.4): finished matches' lineups carry
each starter's `marketValue` and match rating and the team's
`totalStarterMarketValue` -- the present-day values elo-v4 found leaky, for
lineups that do not exist before kickoff (see elo-v4); and `matchFacts.poll`
is FotMob's fan poll ("Who will win?"), not bookmaker prices. Sofascore's
statistics response (OBOS-ligaen) could not be checked for penalties: Sofascore
answers 403 from this machine.

**Model version.** The plan asked for one bump at the end. The working tree
carried two (v13.0, then v13.1, when the owner's answers added the play-offs and
the surface edge) until the version rules were written down ("Model versions"):
nothing between them was released, so the whole pass is one release, elo-v13.0.
The passive parsing changes no output and needs no bump.

## 🧪 Keeping and finishing from xG on target, in the goals model (October 2026) - elo-v14.0

The owner's idea: rate shooting (xG to xGoT) and keeping (xGoT to goals
conceded) and match them up, so a good finisher against a poor keeper is
expected to score more. In log goals the parts add: a side's rate gets
`shoot + beat - keep[opponent]` on top of attack - defence, each a
season-level term from last season (as elo-v9's finishing), measured against
its division that season and shrunk to w of itself:
`shoot = log(xGoT / xG)`, `beat = log(goals / xGoT)`,
`keep = log(xGoT faced / goals conceded)`. FotMob's xGoT, so Eliteserien from
2020 only; a club without xGoT last season keeps the shipped finishing. In the
predicted rates and the learning rates alike (the way finishing is), scored as
the shipped grid/Elo blend, paired against the shipped model;
`experiments/improvements/keeping.py` (identity to the shipped model: 0.0).

| variant | Eliteserien 2021+ LL (t) | all 2016+ LL (t) |
|---|---|---|
| keeping on top of finishing, w 0.25 | -0.00013 (-0.44) | -0.00004 (-0.40) |
| keeping, w 0.5 | -0.00013 (-0.22) | -0.00003 (-0.14) |
| keeping, w 1.0 | +0.00024 (+0.21) | +0.00013 (+0.36) |
| keeping, walk-forward pick | -0.00005 (-0.20) | +0.00000 (+0.00) |
| split, shooting 0.7 / beating 0.35 | +0.00022 (+0.41) | -0.00001 (-0.04) |
| split, shooting 0.35 / beating 0.7 | +0.00062 (+1.08) | +0.00031 (+1.64) |
| split, shooting 0 / beating 0.7 | +0.00140 (+1.59) | +0.00067 (+2.35) |
| split, walk-forward pick | -0.00007 (-0.17) | -0.00001 (-0.03) |
| full: shooting 0.7, beating 0.7, keeping 0.5 | -0.00012 (-0.17) | -0.00002 (-0.11) |
| full: shooting 0.35, beating 0.7, keeping 0.5 | +0.00049 (+0.63) | +0.00027 (+1.10) |
| full, walk-forward pick | +0.00045 (+1.23) | +0.00028 (+1.14) |
| keeping 0.5, predictions only (not learnt) | +0.00148 (+1.23) | +0.00066 (+1.90) |
| shipped finishing centred on its division, w 0.9 | -0.00052 (-0.79) | +0.00004 (+0.15) |
| centred, walk-forward pick | -0.00039 (-0.61) | +0.00026 (+0.55) |

Nothing beats the shipped model. Keeping adds nothing on top of finishing at
any weight. Splitting finishing does not help either: shrinking the shooting
part harder than the rest makes it worse (to t +2.35), so xG to xGoT carries
as much of the lasting signal as xGoT to goals, which is what the single
log(goals / xG) term already uses. Measuring finishing against the division
(so 2022's league-wide goals over xG is not carried into 2023) leans the right
way on Eliteserien (-0.0004 walk-forward) but is noise (t -0.6). The same
answer as the luck view's points test (Explore, "Luck: can finishing and
goalkeeping take the trend out?"): last season's keeping does not predict this
season. Club-level keeping mixes keepers, who change between seasons; a
keeper-level rating would need line-ups, which the data does not have. No
version bump.

**Re-test over a rolling window (the owner: squads change between seasons).**
Each term over the club's last N matches with the data, across season
boundaries, against its division's last ~240 such matches, shrunk to w, from
`max(5, N/2)` matches on; `experiments/improvements/keeping_rolling.py`
(identity 0.0). elo-v9 had rejected a rolling finishing window unshrunk
(rolling 20: +0.015); these are shrunk.

| variant | all 2016+ LL (t) | Eliteserien 2021+ LL (t) |
|---|---|---|
| keeping, N 15, w 1.0 | +0.00226 (+2.74) | +0.00735 (+2.59) |
| keeping, N 20, w 0.5 | +0.00048 (+1.48) | +0.00173 (+1.57) |
| keeping, N 30, w 0.25 | -0.00006 (-0.51) | -0.00008 (-0.20) |
| **keeping, N 45, w 0.25** | **-0.00014 (-1.77)** | **-0.00034 (-1.31)** |
| keeping, N 45, w 0.5 | -0.00025 (-1.54) | -0.00058 (-1.11) |
| keeping, N 60, w 0.25 | -0.00008 (-1.18) | -0.00035 (-1.46) |
| keeping, N 90, w 0.5 | -0.00003 (-0.30) | -0.00026 (-0.65) |
| keeping, N 120, w 0.5 | +0.00003 (+0.36) | -0.00014 (-0.51) |
| keeping, walk-forward pick (N 45, w 1.0 every season) | -0.00037 (-0.68) | -0.00074 (-0.71) |
| finishing in place of the season-level term, N 45, w 0.25 | +0.00084 (+2.20) | +0.00259 (+2.53) |
| finishing, N 15, w 1.0 | +0.00899 (+6.76) | +0.02114 (+6.01) |
| split, N 45, shooting 0.5 / beating 0.25 | +0.00069 (+2.15) | +0.00245 (+2.34) |
| full, N 45, s 0.5 / b 0.5 / k 1.0 | +0.00057 (+1.23) | +0.00259 (+1.71) |

Rolling finishing, split or not, is worse than the season-level term at every
window and weight (t +2 to +7), and the shorter the worse: the attack rating
already learns this season's goals (a quarter of its observation), so a
window over the same matches counts them twice; last season's finishing does
not overlap. Rolling keeping is the first keeping term to lean the right way:
short windows hurt, it turns at about 30 matches, peaks at 45-60 (a season
and a half to two) and fades by 90-120. At N 45, w 0.25 it is negative on log
loss, Brier (t -1.55) and RPS (t -1.74) and in both halves (t -1.46/-1.19),
but -0.00014 overall, short of the |t| 2 bar, and the walk-forward pick is
t -0.7. Not shipped; worth re-testing at N 45-60 once 2026 is over, with a
seventh season of xGoT.

**A finishing / chances / defence / keeping model (the owner's idea).** The
luck view gained from rolling finishing and keeping (Explore, "Luck:
finishing and keeping in the chances"), so the goals model was rebuilt the
same way: attack and defence learn chances (alpha, the xG share of the
observation, up from 0.75; at 1.0 against rates without finishing and
keeping), and rolling finishing (N, w) and keeping (M, w) carry the goals;
`experiments/improvements/fcdk.py` (identity 0.0). Paired against the shipped
model; Eliteserien 2021+ is where xGoT exists.

| variant | all 2016+ LL (t) | Eliteserien 2021+ LL (t) |
|---|---|---|
| alpha 0.9, nothing else | -0.00019 (-0.68) | -0.00118 (-1.60) |
| alpha 1.0, nothing else | -0.00009 (-0.20) | -0.00156 (-1.27) |
| f/c/d/k grid, best (alpha 0.9, finishing 45 x 0.5, keeping 45 x 0.5) | +0.00046 (+0.98) | +0.00105 (+0.84) |
| f/c/d/k grid, walk-forward pick | +0.00160 (+2.16) | +0.00192 (+1.45) |
| alpha 0.9, finishing 90 x 0.25 | +0.00058 (+1.07) | +0.00102 (+0.72) |
| alpha 0.9, keeping 45 x 0.5, season-level finishing kept | -0.00055 (-1.92) | -0.00221 (-2.92) |
| **alpha 0.9, keeping 45 x 0.75, season-level finishing kept** | **-0.00068 (-2.06)** | **-0.00256 (-2.86)** |
| alpha 0.9, keeping 45 x 1.0 | -0.00076 (-1.98) | -0.00281 (-2.58) |
| alpha 0.95, keeping 60 x 0.75 | -0.00048 (-1.26) | -0.00290 (-2.93) |
| alpha / keeping, walk-forward pick (keeping 45 x 0.75 every season; alpha 0.75 -> 0.95) | -0.00090 (-1.46) | -0.00199 (-2.15) |

Rolling finishing hurts the model in every form (every window, weight and
alpha in the grid, t up to +3), even with chances learnt from xG alone: the
season-level term stays. The luck view gains from it because it has no
ratings, only the match's own xG; the model's ratings already carry a club's
level. Keeping is the part that transfers: a club's keeping over its last 45
matches, with the chances learnt mostly from xG (so goals let in are not
already in the defence rating), is the first goals-model change from xGoT to
clear the bar on Eliteserien: Brier (t -2.75) and RPS (t -3.02) agree, both
halves of the walk-forward pick are negative (t -1.48/-1.58), OBOS-ligaen
(no xGoT, so alpha only) +0.0007 (t +0.4). The weight's t peaks at 0.75; the
step for xG matches (k_shots) stays best at 0.05. Candidate for elo-v14.0
(alpha 0.9, keeping 45 matches x 0.75); not shipped yet.

**Every setting re-swept on 2021-2026 (October 2026, the owner's request).**
`experiments/improvements/sweep2021.py`: each setting moved alone around the
elo-v14.0 candidate, scored on every match 2021-2026 and per division,
paired, with a walk-forward pick (seasons from 2016 before each); then the
movers together (`sweep2021_joint.py`), the offseason pull per division
(`sweep2021_division.py`, identity 0.0 at today's values) and the lot
(`sweep2021_final.py`). The Elo settings swept are the modern era's (2022 on).

Flat, kept (best single move, all 2021+ LL, t; walk-forward): goals-model
k (-0.00009, -0.32; +0.00026), k_shots (-0.00006; +0.00037), alpha (0.95:
-0.00013, -0.79; 1.0 +0.00168, t +2.24), home, base, cap, division_gap,
newcomer, rho, finishing_regression (0.6-0.9 flat; 1.0 = off +0.00146),
early_boost, early_tau, keeping window (45 picked every season) and weight
(1.0: -0.00009, -0.66); Elo k_factor, home_advantage, xg_alpha, xg_margin,
draw_base (0.22-0.24: -0.0002, t -0.6/-0.9), draw_scale, season_regression;
the Elo weight in the blend (0.20-0.25). spread 1.15-1.2 leans better
(-0.00024, t -1.08; walk-forward -0.00017, t -0.40): kept at 1.10.

Movers:
- **The goals model's offseason pull, per division.** One season regression
  and value pull for both divisions could not serve both: lower regression
  and a stronger pull helped OBOS-ligaen (t -3) and cost Eliteserien a little.
  Per division, Eliteserien flat over regression 0.84-0.92 x pull 0.1-0.3
  (within ±0.0001); OBOS-ligaen better in every cell of 0.70-0.88 x 0.2-0.5
  (t -2 to -3, Brier and RPS too), walk-forward 0.70 / 0.4 every season,
  -0.00174 all 2021+ (t -2.40). Kept at **OBOS-ligaen (0.75, 0.3)**, the
  highest t (-0.00227 on OBOS-ligaen 2021+, t -3.00), Eliteserien (0.88, 0.2).
  Squads turn over more there between seasons, and the squad value says more.
- **The surface edge, 20 Elo points.** Better all the way to 40 (20: -0.00014,
  t -2.08; 40: -0.00039, t -1.91), walk-forward 20 then 40 every season.
  elo-v13.0 shipped 10 as the shrunk value of a walk-forward pick of 20-60; a
  second, later look asks for 20-40 again.

| final (candidate + per-division pull + edge 20) vs shipped | LL (t) | Brier t | RPS t | halves t |
|---|---|---|---|---|
| all 2021+ | -0.00262 (-3.74) | -3.69 | -3.73 | -3.82 / -1.62 |
| Eliteserien 2021+ | -0.00289 (-3.16) | -3.05 | -3.29 | -2.86 / -1.65 |
| OBOS-ligaen 2021+ | -0.00236 (-2.23) | -2.25 | -2.14 | -2.60 / -0.72 |
| all 2016+ | -0.00190 (-4.05) | -4.08 | -3.99 | -2.48 / -3.20 |

Final vs the candidate alone: -0.00130 on all 2021+ (t -3.34), -0.00122 on
2016+ (t -3.73). A walk-forward pick among shipped, candidate and final picks
final in every season 2021-2026. Candidate for elo-v14.0: the goals model's
alpha 0.9, keeping over the last 45 matches x 0.75 (xGoT), the offseason pull
per division (Eliteserien 0.88 / 0.2, OBOS-ligaen 0.75 / 0.3), the surface
edge 20. Shipped as elo-v14.0 (below).

Rolling finishing re-tested on the final model (in place of last season's;
the owner asked whether the full F/C/D/K had been tried): worse at every
setting, more clearly than on the candidate. All 2021+: 20 matches x 0.5
+0.00427 (t +3.81), x 1.0 +0.00925 (t +4.90); 45 x 0.5 +0.00210 (t +2.98);
90 x 0.25 +0.00150 (t +1.93); Eliteserien worst throughout (20 x 1.0
+0.01507, t +5.47). So the four parts stay as: chances (attack/defence, 90 %
from xG), last season's finishing, the defence, and keeping over the last 45
matches.

Recent matches weighted more (the owner: a match a season and a half ago
should count less), on the final model, `experiments/improvements/fcdk_decay.py`
(identity 0.0 for the flat window through the same hooks):
- Keeping as a decayed average (each match's weight halving every h
  matches), h 10-60 x w 0.5-1.0: worse than the flat 45 x 0.75 at every
  setting, all 2021+ +0.00058 to +0.00163 (t +1.8 to +2.1), 2016+ t +2.6 to
  +2.9; the walk-forward picks the flat window every season. Long half-lives
  lose too, so what the flat window has is its cut-off: a keeper from two
  seasons ago drops out entirely, where a decayed average keeps a long tail.
- Keeping tapered inside a window (newest 1, the window's oldest 1 / N, older
  none), N 45-120: no better either, +0.00016 (t +0.41) at 90 x 1.0 to
  +0.00056 (t +1.26) at 45 x 1.0.
- Finishing as a decayed average in place of last season's, h 10-90 x
  0.25-0.5: worse throughout, +0.00179 (t +2.38) at best.
The flat 45-match keeping window stays.

Finishing and keeping learnt online, the way attack and defence are (the
owner, on elo-v15.0, October 2026), `experiments/improvements/fcdk_online.py`
(the subclass with both off is the shipped model to 0.0): each a rating of
its own that takes a step after every match with the data, k times the
Poisson surprise -- finishing F += k (goals - xG x the division's goals per
xG x e^F), keeping K += k (xGoT faced x the division's goals per xGoT x e^-K
- let in), the surprise capped like attack/defence's -- with w x the rating
in the predicted and learning rates. Online F replaces last season's
finishing (with and without the 0.7 offseason pull), online K the flat
window. k 0.005-0.08 (roughly a memory of 200 down to 10 matches) x w
0.25-1.0, paired against elo-v15.0:

| variant | all 2016+ LL (t) | Brier t | RPS t | all 2021+ LL (t) | Eliteserien 2021+ LL (t) |
|---|---|---|---|---|---|
| K, best (k 0.005, w 0.25) | +0.00046 (+1.93) | +1.70 | +1.82 | +0.00060 (+1.50) | +0.00141 (+1.84) |
| K, worst (k 0.08, w 1.0) | +0.00282 (+3.59) | +3.70 | +3.57 | +0.00405 (+3.04) | +0.00840 (+3.25) |
| F, no pull, best (k 0.005, w 0.25) | +0.00079 (+1.99) | +1.79 | +1.65 | +0.00152 (+2.05) | +0.00249 (+2.26) |
| F, pull 0.7, best (k 0.005, w 0.25) | +0.00081 (+2.02) | +1.82 | +1.68 | +0.00155 (+2.08) | +0.00255 (+2.29) |
| F, worst (k 0.08, w 1.0) | +0.00708 (+5.31) | +5.09 | +4.84 | +0.01364 (+5.76) | +0.02015 (+5.60) |
| F and K, best (k 0.01, w 0.5) | +0.00144 (+3.13) | +2.81 | +2.70 | +0.00257 (+3.09) | +0.00468 (+3.59) |

Worse at every speed and weight; the best settings are the slowest and
lightest, that is the part switched off, and they cost about what the shipped
part is worth (season-level finishing off was +0.00146 in the elo-v14.0
sweep). The walk-forward keeps the shipped model in every season but one
(2021, where it is worse: t +4 to +5). Same verdict as the decayed averages
above: finishing is best as last season's whole-season figure and keeping as
a flat window with a hard cut-off; a rating that keeps learning from every
match carries a club's old finishing and old keeper too long, and reacts to
single matches too much once it learns fast enough to forget them.

**Shipped as elo-v14.0.** `ADConfig.alpha` 0.9, `keeping_window` 45,
`keeping_weight` 0.75 (`AttackDefence.keeping`, in the predicted and the
learning rates, and in `rates_against_average`'s goals against),
`obos_season_regression` 0.75 and `obos_value_pull` 0.3 (`ADConfig.offseason`),
`normalize.surfaces.SURFACE_EDGE` 20. The report carries each club's keeping
as the fourth number in `model.attack_defence.teams`, so the compare tool
prices a fictional match the same way, and `results[].xgot` for the luck
table. Checked against the sweep: with elo-v14.0's `src` the harness's
shipped model is the experiment's final model to 2e-16 (Elo odds exact), and
`harness.identity()` holds.

## 🧪 Recalibration re-tested on elo-v14.0: a lookup table for the favourites (October 2026) - rejected

The owner's question, from the model accuracy view's 5 % bins: heavy
favourites win more often than priced, so would a lookup table (or similar)
on the predicted chances help? Re-test of the elo-v12 recalibration layers
(temperature −0.0010, t −1.4; temperature + biases −0.0006) with new ones.
`experiments/improvements/recalibration.py`: the shipped odds (the same as
`calibration.json`), each layer fitted on every scored season before the one
it scores (2016 on), scored 2018–2026, both divisions, 4,223 matches, paired
against the shipped odds:

| layer | log loss | t | Brier | t | RPS | t | halves (log loss) | favourites ≥ 70 %: n, priced, won |
|---|---|---|---|---|---|---|---|---|
| shipped | | | | | | | | 296, 76.3 %, 81.1 % |
| temperature (picks 0.99–1.06) | −0.00004 | −0.13 | +0.00003 | +0.17 | +0.00002 | +0.20 | +0.00028 / −0.00036 | 365, 76.4 %, 79.2 % |
| temperature + outcome biases | +0.00048 | +0.65 | +0.00043 | +0.95 | +0.00017 | +0.80 | −0.00053 / +0.00150 | 383, 76.5 %, 79.6 % |
| LUT, 5 % bins, shrunk with 50 pseudo-matches | +0.00166 | +1.85 | +0.00098 | +1.76 | +0.00035 | +1.37 | −0.00074 / +0.00405 | 424, 75.9 %, 78.8 % |
| LUT, 5 % bins, 200 pseudo-matches | +0.00073 | +1.20 | +0.00043 | +1.14 | +0.00014 | +0.81 | −0.00120 / +0.00266 | 386, 75.7 %, 78.5 % |
| LUT, 10 % bins, 50 pseudo-matches | +0.00114 | +1.44 | +0.00070 | +1.44 | +0.00025 | +1.12 | −0.00051 / +0.00279 | 402, 76.3 %, 78.1 % |
| isotonic per outcome | +0.00852 | +2.90 | +0.00230 | +2.24 | +0.00078 | +1.83 | +0.00582 / +0.01122 | 502, 80.5 %, 76.9 % |
| favourite's log-odds × s from 60 % (s 0.90–1.34) | −0.00019 | −0.34 | +0.00002 | +0.05 | −0.00001 | −0.10 | −0.00017 / −0.00022 | 430, 77.8 %, 77.9 % |
| favourite's log-odds × s from 70 % (s 0.90–1.22) | −0.00022 | −0.95 | −0.00009 | −0.71 | −0.00004 | −0.84 | +0.00017 / −0.00060 | 268, 78.3 %, 82.5 % |

Every layer fails the one-knob rule (no t ≤ −1, halves disagree, Brier and
RPS not both negative); the lookup tables are worse out of sample, more so
the freer they are. The temperature the elo-v12 test found (1.09–1.12) is
down to about 1.05: the spread (1.10) took most of it. A layer that sharpens
the top moves more matches into the ≥ 70 % bin, and the newcomers win less
often than the old ones.

Why it does not transfer: the favourites' gap is not a fixed curve. Priced
70 %+, they won 72.1 % against 74.9 % in 2016–2020 (86 matches, se 4.7 pp)
and 82.9 % against 76.7 % in 2021–2026 (234, se 2.7 pp). Half of the recent
excess is one club: Bodø/Glimt won 49 of 53 at 78.7 % priced (+7.3 wins of
+14.6 for all clubs); Brann +2.6, Vålerenga +2.4, Viking +1.8, Molde −0.4.
Earlier, Rosenborg −2.8. So it reads as the ratings of a dominant club
running behind it, not as odds that are too flat. The lead, if it is taken
up: a club-level ceiling or the top of the rating scale, not a probability
mapping.

**The offseason pull toward each club's own level, re-tested on elo-v14.0 -
rejected again.** elo-v12 era: −0.0002 (t −1.8). `experiments/improvements/own_level.py`
(harness, identity to the bit): the target is mean + w × L, L an EWMA (memory
λ, from 0) of the club's pre-pull deviation from its division mean, reset when
it changes division; in Elo, in the goals model (attack and defence each,
on top of the squad-value shift), or both. λ {0.5, 0.7, 0.85} × w {0.5, 1}, 2016+:

| where | best in-sample | walk-forward 2019+ (all / ES / OBOS) |
|---|---|---|
| Elo | −0.00001 (t −0.15) | +0.00005 (t +1.14) / +0.00006 / +0.00003 |
| goals model | +0.00001 (λ 0.85, w 0.5) | +0.00016 (t +1.53) / −0.00001 / +0.00033 (t +1.75) |
| both | +0.00002 | +0.00014 (t +1.52) / +0.00003 / +0.00025 |

Elo is flat at every setting (2021+ at best −0.00005, t −0.35); the goals
model is worse the more it leans on the club's own level (w 1, λ 0.5:
+0.00031, t +1.02), OBOS-ligaen most. The favourites priced 70 %+ since 2021
do not move (234 → 236 matches, won 82.9 % → 83.1 %). The elo-v12-era hint
has gone; a likely reason, not tested, is the squad-value pull (elo-v13.0),
which already moves the goals model's target by a club's resources. So the
dominant clubs' excess is not the offseason pull either, and stays open.

**The gap between the divisions set by squad value - rejected.** The
owner's idea: base the difference between Eliteserien and OBOS-ligaen on
their clubs' average or median squad value. Today that gap is seeded once
(the 2014 ladder; `division_gap` 0.25) and carried: the pull is per division
and no match crosses, so only the clubs going up and down move it.
`experiments/improvements/division_value_gap.py` (a new optional `offseason`
hook in the harness's Elo replay; identity to the bit): each offseason,
after the pull, last season's OBOS-ligaen clubs move a fraction k of the way
to a value-implied gap -- the run's own mean gap of the seasons before,
scaled by this season's log median (or mean) value gap over theirs; for the
goals model also 0.2 × the value gap, the value pull's own rule.

The carried gap has grown while the value gap shrank: Elo 162 → 206 points
2016 → 2025 (216 in 2026), the defence gap 0.23 → 0.46, the median value gap
1.45 → 1.19. So the idea narrows the gap, and the results disagree. 2016+,
all 5,183 matches / the 2,192 with a club new to its division:

| variant | all | new to the division |
|---|---|---|
| Elo, k 0.25 / 0.5 / 1 | +0.00007 / +0.00014 / +0.00029 (t +1.69) | +0.00015 / +0.00032 / +0.00065 |
| goals model, k 0.25 / 0.5 / 1 | +0.00002 / +0.00009 / +0.00025 | +0.00013 / +0.00039 / +0.00092 |
| both, k 0.25 / 0.5 / 1 | +0.00012 / +0.00034 / +0.00079 (t +1.48) | +0.00036 / +0.00094 / +0.00216 (t +1.76) |
| both, k 0.5, mean value | −0.00000 | +0.00014 |
| goals model, absolute 0.2, k 0.5 / 1 | +0.00009 / +0.00032 | +0.00036 / +0.00102 |

Every first half worse (t +1.5 to +3.4 on the new-to-the-division matches),
second halves flat. Walk-forward 2019+: Elo never picks it; goals model
+0.00029 (t +1.94; OBOS-ligaen +0.00057, t +2.64); both +0.00033 (t +2.40).
Squad values understate how far apart the divisions have grown, whether
because OBOS-ligaen squads are valued generously for how they play or
because Eliteserien's top has pulled away (not tested).

**Clubs changing division placed by their own squad value - relegated
clubs shipped as elo-v15.0.** The owner's follow-up: not the whole gap, but each promoted or
relegated club placed more by its value against its new division. Today
such a club is pulled like any other: toward its new division's mean,
keeping 0.88 of its distance (goals model: 0.88 Eliteserien / 0.75
OBOS-ligaen, target moved by `value_pull` 0.2 / 0.3 × log value against the
division's); Elo has no value term. `experiments/improvements/value_crossers.py`
(identity to the bit, and the hooks at shipped settings give the shipped odds
back): for clubs whose division changed, keep r_c of the distance, and move
the target by c Elo points (Elo) or m × `value_pull` (goals model) per log
value. 1,503 matches 2016+ have such a club. 2016+, all matches:

| variant | log loss | t | Brier t | RPS t | halves t |
|---|---|---|---|---|---|
| Elo, keep 0.5, no value (control) | −0.00002 | −0.19 | −0.20 | −0.40 | −0.50 / +0.26 |
| Elo, keep shipped, c 75 | −0.00003 | −1.38 | −1.53 | −1.41 | −0.55 / −1.51 |
| Elo, keep 0.5, c 75 | −0.00019 | −2.57 | −2.74 | −2.83 | −2.28 / −1.42 |
| Elo, keep 0.25, c 150 | −0.00045 | −2.25 | −2.46 | −2.42 | −1.49 / −1.71 |
| Elo, keep 0, c 150 | −0.00057 | −2.13 | −2.34 | −2.31 | −1.47 / −1.56 |
| goals model, keep 0.5, ×1 | −0.00053 | −2.18 | −2.37 | −2.47 | −2.11 / −0.86 |
| goals model, keep 0.25, ×1 | −0.00079 | −1.81 | −2.01 | −2.11 | −1.82 / −0.63 |
| goals model, keep 0.25, ×2 | +0.00069 | +0.60 | +0.22 | +0.29 | +0.66 / +0.07 |
| both, keep 0.5, ×1, c 75 | −0.00066 | −2.22 | −2.41 | −2.50 | −2.16 / −0.91 |
| relegated clubs only, keep 0.5, ×1, c 75 | −0.00047 | −2.43 | −2.67 | −2.71 | −1.83 / −1.60 |
| promoted clubs only, keep 0.5, ×1, c 75 | −0.00019 | −0.82 | −0.88 | −0.97 | −1.29 / +0.28 |

The value is what helps: a stronger pull alone does nothing (Elo keep 0.5 or
0.25 with c 0: t −0.2 / +0.03). Walk-forward 2019+ (each season the
setting that did best on the seasons before): Elo −0.00053 (t −1.86; Brier
t −1.87, RPS t −2.13; halves −2.34 / −0.63; picks keep 0, c 150 mostly);
relegated clubs, both models −0.00094 (t −1.75; halves −1.69 / −0.69);
both directions, both models −0.00071 (t −1.30); the goals model alone
+0.00004 (it picks keep 0 from 2020, which overshoots: fragile); promoted
clubs only −0.00003. So it is the relegated clubs: a club coming down is
better placed by what its squad is worth than by the Eliteserien rating it
brings (which clubs gain was not broken down). It adds a value term to Elo
and a second pull for one group of clubs, so the |t| >= 2 bar applies: met
in-sample (relegated only, t −2.43, both halves negative on all three
metrics), not out of sample (t −1.75). If it is taken up, the cleanest form
is relegated clubs only, keep 0.5, the goals model's own value shift, Elo
75 points per log value.

Shipped as elo-v15.0 on the owner's call (2026-10-17), without a forward
split: `EloConfig.relegated_regression` 0.5 and `relegated_value_pull` 75
(the Elo replay reads squad values for the first time: `career.replay`,
`build_careers`, `walk_forward` take `values`), `ADConfig.relegated_regression`
0.5. The harness carries it (identity to the bit). Against elo-v14.0, the
same matches:

| window | log loss | t | Brier t | RPS t | halves t |
|---|---|---|---|---|---|
| all 2016+ (5,183) | −0.00046 | −2.32 | −2.57 | −2.61 | −1.84 / −1.42 |
| Eliteserien | +0.00005 | +0.45 | +0.37 | +0.29 | +0.55 / −0.05 |
| OBOS-ligaen | −0.00095 | −2.51 | −2.76 | −2.79 | −2.12 / −1.42 |
| 2021+ (2,783) | −0.00042 | −1.57 | −1.60 | −1.82 | −1.10 / −1.12 |
| matches with a relegated club (757) | −0.00348 | −2.72 | −2.98 | −3.02 | −2.61 / −1.19 |

## 🧪 IMPROVEMENTS2.md, phases 1 and 2, on elo-v15.0 (October 2026) - shipped as elo-v16.0

The plan written after elo-v15.0 (`IMPROVEMENTS2.md`): phase 1's three suspected
bugs in the goals model, and phase 2's model items that need no scraping (Ranks
1, 3, 5, 6, 8). Each on the harness against elo-v15.0 (identity: Elo 0.0, blend
2.2e-16 over 5,663 matches). `experiments/improvements/rules.py` adds the plan's
windows (Eliteserien and OBOS-ligaen 2021+; `fav70`, the 331 matches 2016+
where the shipped odds price the favourite at 70 %+) and its two rules; each
item's script and output sit beside it (`out/*.txt`). Baseline elo-v15.0,
all16: log loss 0.99669, Brier 0.59493, RPS 0.20756; the gap to the
Eliteserien closing line (power de-vig, 2,576 matches) +0.00903.

**The bar.** Section 0: the walk-forward pick (each season 2019+ scored with
the value that did best before it) negative on log loss, Brier and RPS,
negative in both date halves, t <= -1, and in-sample |t| >= 2; for new data or
a structural term |t| >= 2 and a closing line no worse. The owner relaxed it
for this pass (2026-10-17: "you may implement changes that have a t <= 2, as
we need to find all the improvements possible"): **relaxed** is the
out-of-sample part alone. Both verdicts below.

| item | what | out of sample, all16 2019+ (t) | strict | relaxed |
|---|---|---|---|---|
| 1.0 A | finishing regressed toward 0 (centred, or r x f) instead of the division's mean | +0.00017 (+1.82) | fail | fail |
| 1.0 B | a club without xG last season: stale finishing reset or halved | -0.00000 (-0.02) | fail | fail |
| 1.0 C | `rates_against_average` without `start_season` | no odds change; reports unaffected | -- | fix (no output change) |
| Rank 1A | the xG margin's [0, 1] clamp taken out (margin 0.10) | blend -0.00010 (-1.86); Elo's own odds -0.00067 (-2.95) | **pass** | **pass** |
| Rank 1A | margin 0.10 -> 0.12 with no clamp (pick 0.15) | blend -0.00010 (-1.25); Elo -0.00053 (-1.61) | fail | **pass** |
| Rank 1B | the margin as a step multiplier where xG agrees with the surprise | blend -0.00047 (-0.90); on top of 1A, Elo -0.00078 (-0.62) | fail | fail |
| Rank 1C | Pearson-residual step in the goals model, nu x k_shots | +0.00029 (+0.80) | fail | fail |
| Rank 3 | game-state xG, the planned weights (leading side up, trailing down) | worse at every setting | fail | fail |
| Rank 3 | late damper (two-goal margin from 75') | Eliteserien -0.00042 (-1.08); widened grid +0.00012 | fail | fail (fragile) |
| Rank 5 | set-piece xG weighted 0.5-0.8 | Eliteserien +0.00036 (+0.75) | fail | fail |
| Rank 5 | penalties x1.5 (sides corrected) | Eliteserien -0.00040 (-0.73), first half + | fail | fail |
| Rank 6 | table stakes, Elo prediction (gamma 10-45) | -0.00027 (-2.57) | **pass** | **pass** |
| Rank 6 | table stakes, both models (gamma 0-80 x kappa 0-0.15) | -0.00070 (-1.88) | fail | **pass** |
| Rank 8 | log travel distance / derby damper on the home advantage | +0.00011 / +0.00001 | fail | fail |

**1.0 A, finishing toward the division's mean: not a bug to fix.** The comment
says toward 0; the code pulls toward the division's mean finishing, so a
league-wide year carries over (Eliteserien starts 2023 at +0.156, 2022's goals
over xG). Taking it out is worse:

| variant (r = 0.70 unless said) | all16 log loss (t) | Brier (t) | RPS (t) | OBOS-ligaen 2021+ | exact score / over-under 2.5 |
|---|---|---|---|---|---|
| centred, r (f - mean) | +0.00020 (+1.69) | +0.00013 (+1.67) | +0.00005 (+1.64) | +0.00076 (+2.13) | -0.00009 (-0.17) / -0.00024 (-0.65) |
| toward zero, r f | +0.00005 (+1.39) | +0.00003 (+1.38) | +0.00001 (+1.36) | +0.00020 (+1.90) | -0.00013 (-0.91) / -0.00017 (-1.52) |
| walk-forward over both x r 0.5 / 0.7 / 0.85 | +0.00017 (+1.82) | +0.00012 (+1.87) | +0.00006 (+1.93) | | |

The scorelines lean the other way (t up to -1.5), the outcomes do not. The
shipped pull stays; only its comment is wrong.

**1.0 B, stale finishing.** 37 club-seasons carry finishing from a season with
xG into one without (relegated into OBOS-ligaen before 2023, back from the third
tier). Reset: all16 -0.00001 (t -0.06), Eliteserien 2021+ -0.00015 (t -0.77);
halved: -0.00003 (t -0.37); walk-forward -0.00000, first half 0. Nothing.

**1.0 C.** Called before `start_season`, `rates_against_average` reads the
un-pulled ratings: up to 0.55 goals a match off pre-season (2026), 0.23-0.48 in
other seasons. `build_report` calls `ad.start_season(season)` first
(pipeline.py), so no published number is affected; the one-line guard changes
no output.

**Rank 1A, the clamp.** On the 2,523 xG matches the observed score plus the
margin passes 1 in 14.9 % and 0 in 5.9 %; the cut where it binds averages 0.042
(at most 0.137, so any widening past 0.15 is the same as none). The planned
grid, cap 0-0.25 or none x gamma 0.05-0.15, walk-forward picks (none, 0.15)
every season from 2021. The clamp taken out, gamma left at 0.10:

| no clamp, margin 0.10 | log loss (t) | Brier (t) | RPS (t) | halves (t) |
|---|---|---|---|---|
| Elo's own odds, all16 | -0.00060 (-3.60) | -0.00041 (-3.62) | -0.00019 (-3.56) | -3.07 / -3.00 |
| Elo's own odds, xG matches | -0.00122 (-3.58) | -0.00083 (-3.59) | -0.00038 (-3.54) | -2.48 / -2.60 |
| Elo's own odds, fav70 | -0.00425 (-3.68) | -0.00226 (-3.22) | -0.00098 (-3.53) | -2.62 / -3.06 |
| Elo's own odds, walk-forward 2019+ | -0.00067 (-2.95) | -0.00045 (-2.94) | -0.00020 (-2.88) | -1.17 / -2.72 |
| blend, all16 | -0.00009 (-2.30) | -0.00006 (-2.04) | -0.00002 (-1.92) | -1.59 / -2.01 |
| blend, walk-forward 2019+ | -0.00010 (-1.86) | -0.00006 (-1.61) | -0.00003 (-1.47) | -0.60 / -1.77 |

With no clamp the margin is re-swept 0.05-0.15: 0.15 picked every season,
blend -0.00010 OOS (t -1.25), Elo -0.00053 (t -1.61); 0.12, the shrunk value,
in-sample blend -0.00004 (t -1.50). The bigger move is on the displayed
ratings; the blend gains little, and the 70 %+ favourites it prices do not
move (priced 0.762, won 0.799 against 0.798).

**Rank 1B, a step multiplier** (K (1 + m ln(1 + |r|)) where the xG ratio r
agrees with the surprise, m 0.25-2, margin kept or not): large in-sample on
Elo (m 1.0, no margin, xG matches -0.00426, t -3.52), but the pick runs to the
grid's edge (m 2.0) and out of sample the blend is -0.00047 (t -0.90), on top
of 1A Elo -0.00078 (t -0.62). A bigger K on xG-backed surprises: the K = 70-90
trap of elo-v12.0 again. Rejected.

**Rank 1C, a Pearson-residual step** (surprise / max(rate, 0.40)^nu, nu
0.15-0.5 x k_shots 0.04-0.06, as planned and normalised by exp(base)): best
in-sample -0.00018 (t -1.06, nu 0.25, k_shots 0.06), walk-forward +0.00029
(t +0.80); normalised at k_shots 0.05 +0.00005. The favourites priced 70 %+
win 0.79-0.80 in every variant. Rejected.

**fotmob's shot sides.** In `data/raw/fotmob_match_extras.json` a shot's
`side` is 1 for the home side, not 0: summed by side the shots match the
stored xG the other way round (1,606 of 1,608 matches nearer that way), and
read so their goals give the final score in 1,605. elo-v13.0's penalty re-test (`extras.py`) read 0 as home and
moved the wrong side's penalties; `shots_local.py` orients each match and is
what Ranks 3 and 5 read. Corrected (no rescaling, as elo-v12.0), Eliteserien
2016+: penalty xG x0 +0.00302 (t +3.33), x0.5 +0.00119 (t +2.67), x1.5
-0.00061 (t -1.41); walk-forward picks 1.5 from 2021, -0.00040 (t -0.73) with
the first half positive. elo-v12.0's verdict (penalties are signal) stands,
more strongly; x1.5 fails.

**Rank 3, game-state xG** (`rank3_gamestate_xg.py`, `followups_v15.py`; each
shot weighted by the score when it was taken, each side's stored xG rescaled by
its weighted share, one constant keeping the corpus's total; the signal of the
Elo update and the goals model's observation, finishing and keeping on the
stored xG; Eliteserien 2020-2026). The side ahead takes 30.2 % of the xG at
0.130 a shot, level 42.7 % at 0.110, behind 27.1 % at 0.105-0.106: the side
ahead creates better chances, it does not sit back. The planned weights (ahead
x(1 + d_lead), behind by one x(1 - d_trail / 2), by two x(1 - d_trail)) are
worse at every setting, on the 1,608 matches with shots up to +0.00223
(t +1.72) at (0.15, 0.30), and the reverse leans the right way only to -0.00019
(t -0.51), walk-forward +0.00007. The one form that helps damps garbage time,
shots at a two-goal margin from the 75th minute:

| late damper | matches with shots, log loss (t) | walk-forward, Eliteserien 2019+ (t) |
|---|---|---|
| x0.75 / x0.5 | -0.00037 (-1.57) / -0.00065 (-1.35) | planned grid: -0.00042 (-1.08), halves -1.81 / -0.21 |
| strength 0.25-1 x from 60/70/75/80' x margin 2/3 | best (1.0, 80', 2) -0.00124 (-1.40) | the pick wanders: +0.00012 (+0.14) |
| strength only, from 75', margin 2 | | -0.00043 (-0.55), second half +0.00041 |

It passes only on the planned grid and fails as soon as its own strength is
free; not shipped. In the stack below it adds -0.00018 (t -1.17), both halves;
worth a re-test once 2026 is in, and it would need a parsed field per match
(OBOS-ligaen has no shots).

**Rank 5, set pieces** (`rank5_openplay_xg.py`). Open play is the more
persistent across clubs, as planned (xG a match, r season to season / between
a season's odd and even matches): open play for 0.72 / 0.62, against 0.46 /
0.50; set pieces for 0.50 / 0.44, against 0.27 / 0.30; penalties for 0.36,
against 0.04. But weighting set pieces down does not help the model:
Eliteserien 2016+ x0.5 +0.00012 (t +0.25), x0.65 +0.00002, x0.8 -0.00002
(t -0.12), x1.2 +0.00009; walk-forward +0.00036 (t +0.75). The online ratings
already average the noise out. Rejected.

**Rank 6, table stakes** (`rank6_tablestakes.py`, `followups_v15.py`). The
run-in: 968 matches 2016+ where both sides have played 24 of 30. From the table
before the match's date, each side's distance d in points to the nearest line
of its season's bands (title, European or promotion places, promotion
play-off, relegation play-off, relegation), to the first club across it, and
its pressure P = exp(-max(0, d - 1) / (tau r)), r its matches left. The shipped
odds miss the way the plan says: where the away side is under more pressure
(P_home - P_away < -0.3, 219 matches) the home side takes 0.064 of a point
share less than expected (t -2.31); about even -0.007; home under more
pressure +0.030 (t +1.12). On the prediction only, as the surface edge:

| form | all16 log loss (t) | run-in (t) | walk-forward 2019+ (t) | halves OOS | closing line |
|---|---|---|---|---|---|
| Elo + 30 (P_h - P_a), tau 0.8 | -0.00016 (-2.41) | -0.00086 (-2.41) | planned grid (10-45 x tau 0.5-1.2, picks 45): -0.00027 (-2.57) | -0.00015 / -0.00040 | -0.00030 (t -1.97) at 45 |
| Elo + 45 / 80 / 130 | -0.00023 (-2.32) / -0.00038 (-2.12) / -0.00053 (-1.84) | | 0-130, picks 130: -0.00066 (-2.17) | -0.00032 / -0.00101 | |
| goals model, rates x exp(+-0.05 / 0.10 / 0.15 x (P_h - P_a)) | -0.00033 (-2.13) / -0.00053 (-1.73) / -0.00061 (-1.33) | | -0.00074 (-1.90) | -0.00025 / -0.00122 | |
| **both, gamma 30, kappa 0.05** | **-0.00043 (-1.97)**, Brier t -1.98, RPS t -2.05 | -0.00233 (-1.98) | over gamma 0-80 x kappa 0-0.15: -0.00070 (-1.88) | -0.00028 / -0.00113 | -0.00055 (t -1.74) |

tau is flat (0.5-1.2 within 0.00003). The gain grows past where t peaks (Elo
30, goals model 0.05): the pick is 45-130 and 0.10-0.15. The candidate is one
pressure term in both models at the t-peak values, gamma 30 and kappa 0.05,
tau 0.8; Eliteserien 2021+ -0.00081 (t -1.97), OBOS-ligaen 2021+ -0.00025
(t -0.67). It reads as the market's late-season edge ("Where exactly the
market wins") being motivation, which rest days were not.

**Stakes in the last rounds, re-checked (11 December 2026, elo-v20.0;
`stakes_final_round.py`, `--scaled`).** The owner asked whether the term
overrates sides at the season's end. It does not: both divisions 2016+,
shipped against the term off, by matches left: 3-6 left 615 matches -0.00127
(t -0.81), second last 156 -0.00434 (t -1.47), last round 150 -0.00764
(t -2.25); the favoured side took 0.502 of the points in the last round, the
odds gave it 0.472 (0.461 without the term), and where the gap is 0.7+ (46)
0.594 against 0.490. Scaling the gap in the last round alone by 0-3 lowers
log loss all the way (x3 -0.01743, t -1.73) and moves toward the close (the
favoured side's share 0.500 at x1, 0.518 at x3, the close 0.541); the second
last the same. Value bets (edge >= 6 %, NT-shaped close, |gap| >= 0.5) in the
last two rounds: with the pressured side 6 bets +73 %, against it 27 bets
-66 % (t -3.65). So a big edge against a side with something to play for in
the last rounds is the model underrating motivation.

**Stakes from what is still possible (11 December 2026; `stakes_possible.py`,
`--table`, `--fit`; rejected).** The shipped pressure counts points only. Two
goal-aware forms, each side against the first club across each line, every
remaining match drawn from the league's goal margins (2016+), level on points
by goal difference, then goals scored: *leverage*, P(ahead | win this match) -
P(ahead | loss); *uncertainty*, 4 p (1 - p) with p = P(ahead at the end).
Both give 0 to impossible and decided lines; uncertainty ranks 1 point behind
with GD +10 (0.88) over GD -20 (0.72), leverage cannot (both 0.62: they differ
only on a draw). Both divisions 2016+, the gap scaled by k (Elo and goals
model together), against the term off, all / last two rounds (322):
shipped k 1 -0.00049 (t -2.20) / -0.00566, k 2 -0.00072 (t -1.60) / -0.00969;
leverage k 1 -0.00022 (t -2.17), k 3 -0.00051 / -0.00828; uncertainty k 1
-0.00038 (t -1.64), k 2 -0.00048 / -0.00991. Walk-forward over k (2019+):
shipped -0.00091 (t -2.17, picks 1-2), leverage -0.00045 (t -1.26), uncertainty
-0.00044 (t -1.33). Against the shipped form at k 1: leverage +0.00027
(t +1.78), uncertainty +0.00011 (t +1.27). The more correct table logic does
not predict better: the cases it fixes (goal-difference cushions, out-of-reach
lines) are rare and small, and the shipped exponential already sends them near
0. Kept the shipped form; what the data do support is a stronger term (the
walk-forward picks x1.5-2, 45-60 Elo), as in the original fit.

**A stronger and steeper stakes term, head to head (11 December 2026;
`stakes_stronger.py`; shipped as v8.1).** P = exp(-max(0, d - 1) / (tau r^a)),
tau 0.3 / 0.5 / 0.8, a 1 / 0.5 (lower when many matches are left), the gap
x k 1-3 (Elo and goals model together), each against the shipped term (tau
0.8, a 1, k 1); 1,041 run-in matches (344 in the last two rounds). Nothing
reaches t 2 on all matches. Stronger at the shipped shape: k 1.5 -0.00015
(t -1.30), last two -0.00208 (t -2.09), 3+ left -0.00008; k 2 -0.00022
(t -1.00). Steeper and lower early: tau 0.3, a 0.5, k 1.5 -0.00030 (t -1.36),
k 2 -0.00038 (t -1.13, the largest gain), last two -0.00226, 3+ left -0.00175;
tau 0.8, a 0.5, k 1.5 -0.00022 (t -1.43, the highest t). Every cell with k >= 1.5
gains; the last two rounds want more strength (k 3 at tau 0.8: -0.00602),
earlier rounds a steeper, flatter-in-time curve. Walk-forward (2019+): strength
only -0.00030 (t -1.44), picks 1 -> 2.5; whole grid -0.00042 (t -1.50), picks
settle on tau 0.3, a 0.5, k 1.5-2 from 2021. Candidate for the owner: tau 0.3,
a 0.5, k 2 (60 Elo, goals 0.10), below the t-2 bar.

Finer sweep (`--fine`, `--combine`): tau 0.15 / 0.2 / 0.3 / 0.4, a 0.25 / 0.4 /
0.5 / 0.65, k 1.5-2.5 in steps of 0.25. A flat plateau: every cell with tau <=
0.3 and k 2-2.25 within 0.00001 of the best, -0.00042 (t -1.00 to -1.15),
last two rounds about -0.0023, 3+ left about -0.0021. By knob, lower tau and
lower a always help a little (tau 0.15 -0.00039 ... 0.8 -0.00029; a 0.25
-0.00038 ... 0.65 -0.00032), k peaks at 2-2.25. At tau 0.2 the curve is close
to a step: 1 within a point of a line, 0.007 at two points with one match
left, 0.04 at two points with six left. Walk-forward over the fine grid
(2019+) -0.00055 (t -1.63); picks tau 0.15, a 0.25, k 1.5 -> 2.25 from 2021.
**Owner's call: shipped as v8.1**, tau 0.2, a 0.25, k 2 (60 Elo, goals
0.10: -0.00041, t -1.15, the higher t of the two strengths). This round:
Sandefjord - Valerenga 41/23/36 -> 45/23/32, Start - Kristiansund 39/26/36 ->
35/26/39; Viking and Bodo/Glimt lose their small pressure. Season chances
move by up to 3-4 points in the bottom places (Kristiansund 14th 67.0 ->
64.1 %, Hamarkameratene 14th 18.2 -> 21.2 %).

Value bets under both (`stakes_value_bets.py`; edge >= 6 % at NT-shaped
prices, 2016+, matches grouped by v8.0's gap). Last two rounds, gap >= 0.5 (47
matches): v8.0 47 bets -9.5 units (with the pressured side 6 bets +4.4,
against it 27 bets -17.7, t -3.65), v8.1 42 bets -16.1 units (with 11 bets
-0.6, against 20 bets -12.6, t -2.75). The whole run-in: v8.0 +19.5 units,
v8.1 +7.5. v8.1 trims the losing bets against the pressured side but adds
bets on it that lose; every cell is a few dozen bets (|t| < 2 except the
against-pressure rows), so the betting check neither confirms nor clearly
refutes the log-loss gain.

**Stakes fitted to the closing line; rivals; the draw (11 December 2026;
`stakes_market.py`, `--diagnose`, `--candidates`, `--draw`).** Results cannot
tell shapes apart, so the target is the close: Eliteserien 2016+, 478 run-in
matches, de-vigged P(home) - P(away) minus the model's with the term off, in
Elo points (slope 0.00279 a point). Per-side features from the table before
the date. One coefficient on v8.0's gap: 51 Elo (t 12.0, R2 0.26); on v8.1's
steep gap 32 (t 7.8, R2 0.12): the market prices the gentle curve, not the
step. Home and away apart: +51 / -51, no asymmetry. With last two rounds: 37 +
37 more (t 4.1). A side that can no longer cross any line ("dead", points
only): -24 Elo for it beyond its pressure (t -5.7). Residual by distance, last
two rounds: a side 0-1 point from a line against one 4+ away +89 Elo (se 12),
4+ against 0-1 -45 (se 14). **Rivals** (owner's idea; `excitement.RIVALRY`,
about 60 matches each way): spoil (a rival of a side under pressure, denying
it) -18 / -34 Elo home / away (t -0.9 / -1.9; x (1 - own pressure) t -1.4 /
-2.5), the wrong sign at home; soft (going easy against the club racing one's
rival) +15 / -4 (t 0.9 / -0.2): nothing; in the combined fit spoil +6 (t 0.3).
**Draw:** market minus model P(draw) where a draw is enough for both in the
last round +0.013 (n 7, se 0.011); both under pressure +0.0025: nothing.
**Diagnosis** of v8.1's last-two-round bets: the losers are bets on a side 4+
points from any line against one 0-1 away (14 bets -7.8 u) and bets with both
sides alive (15 bets -7.0 u).

Candidates fitted on the close (Elo per unit of the v8.0 gap), scored on
results (both divisions 2016+) and the value bets (edge >= 6 %, NT prices):

| term | vs v8.0 (t) | vs v8.1 (t) | bets last two | bets run-in |
|---|---|---|---|---|
| v8.0 (30) | 0 | +0.00041 (+1.15) | 127, +3.2 u | 271, +19.5 u |
| v8.1 (60, steep) | -0.00041 (-1.15) | 0 | 121, -2.4 u | 285, +7.5 u |
| A: 51 | -0.00019 (-1.18) | +0.00023 | 114, +2.4 u | 248, +23.5 u |
| **B: 37, 74 in the last two rounds** | **-0.00040 (-1.98)** | +0.00002 | 112, +1.3 u | 254, +22.4 u |
| C: 36 + dead -24 | -0.00018 (-0.82) | +0.00023 | 101, -5.4 u | 239, +11.9 u |
| D: 28, 56 last two, dead -21 | -0.00034 (-1.39) | +0.00008 | 97, -0.3 u | 234, +17.9 u |
| E: D + spoil | -0.00034 (-1.38) | +0.00008 | 97, -0.3 u | 233, +18.9 u |

B, fitted without the results, scores as well as v8.1 on them and keeps
v8.0's betting; the dead flag fits the market but not the results.

**With OBOS-ligaen's close (`fetch_obos_odds.py`, `--refit`).** Sofascore's
full-time 1X2, opening and last price, rounds 25 on of 2015-2026, fetched
once (one request at a time, 1.2-2.2 s apart): 479 matches stored
(`data/raw/sofascore_obos_odds.json`), 427 in the fit (100 unmatched, mostly
renamed clubs: Nest-Sotra, Ullensaker/Kisa). OBOS-ligaen alone: 24 (t 3.5) +
46 in the last two (t 4.5). Pooled with a division intercept, 905 matches:
**31 (t 8.0) + 41 in the last two (t 6.0)**; OBOS x pressure -10 (t -1.6),
not kept. Dead -18 / +22 (t -4.1 / 5.0) again; rivals with about 130 matches
each way: spoil -24 / -14 (t -1.1 / -0.9), soft +14 / -4 (t 0.9 / -0.3):
nothing. On results (both divisions 2016+), built into `model.stakes`
(B = `STAKES_LAST_BOOST` when either side has two or fewer matches left):
B 37 x 2 -0.00040 (t -1.99), bets last two 113 +0.3 u, run-in 255 +21.4 u;
**pooled 31 x 2.33 -0.00039 (t -2.07)**, 113 +0.3 u, 257 +17.0 u (v8.0 127
+3.2 u, 271 +19.5 u). **Shipped as v8.1 in place of the steep curve: tau 0.8,
matches left ^ 1, 31 Elo, goals 0.0517, x 2.33 in the last two rounds.**

**Silver and bronze as stakes lines (12 December 2026; `stakes_medals.py`; not shipped).** The owner
asked for medal places in the pressure: the lines 1|2, 2|3 and 3|4 added to the band edges (one new line
in most seasons, the other two were already band edges), against v8.1, both divisions 2016+.
Eliteserien only: +0.00004 log loss (t +0.30; Brier t +0.35, RPS t +0.46), the 71 changed matches
+0.00307 (t +0.29). Both divisions: +0.00011 (t +0.61), 148 changed +0.00401 (t +0.61). Slightly worse
and far from t 2. Blended (`--blend`): each side takes max(P to the band edges, w x P to a medal
line), w 0.25 / 0.5 / 0.75 / 1. Eliteserien +0.00001 / +0.00002 / +0.00001 / +0.00004 (t +0.52 / +0.28 /
+0.13 / +0.30); both divisions +0.00002 / +0.00003 / +0.00005 / +0.00011 (t +0.55 / +0.41 / +0.37 / +0.61).
No weight gains on results.
On the close (`--market`, `stakes_market.py`'s target, Elo points, M = pressure to a medal line that is
not a band edge, v8.1's curve): Eliteserien (478, 87 near a medal line) M +7 (t 1.3), x last two +12
(t 1.0), band P 36; OBOS-ligaen (427, 84; the new line is 3|4, play-off seeding) M +19 (t 3.1), P 21;
pooled with a division intercept (905) M +13 (t 3.2), +12 more in the last two (t 1.3), P 29: R2 0.221 ->
0.235. The market prices a medal race at about 0.45 of a band line (0.2 in Eliteserien), the results do
not reward it (w 0.5 both divisions +0.00003, t +0.41).
Checks (`--checks`): a placebo line at 9|10 on the close is -7 (t -1.9) alone and -3 (t -0.8) beside M,
which rises to +16 (t 3.9; Eliteserien +10, t 1.7; OBOS-ligaen +23, t 3.9), so M is not a lean toward
top clubs. OBOS-ligaen play-off seeding (the ladder from 2019: 5th v 6th, away at 4th, away at 3rd): 3|4
alone +24 (t 4.2, n 330), 3|4 and 4|5 together +16 (t 3.5); 2015-18 (3 v 6, 4 v 5) +3 (t 0.3, n 97). On
results, only the OBOS-ligaen gaps changed: 3|4 at w 0.5 / 0.9 +0.00002 / +0.00006 (t +0.29 / +0.52),
3|4 and 4|5 +0.00005 / +0.00012 (t +0.55 / +0.68). The market prices the 3|4 seeding line, results do not.
**Shipped instead in the excitement rating (display only, no version bump):** Eliteserien's Silver (2nd)
and Bronze (3rd) as excitement-only bands (`pipeline.MEDAL_BANDS`, tone weights 0.55 / 0.50 under
Europe's 0.70). Each report carries `medal_stakes` (`_next_stakes` on those bands; the site does not
show it), which the excitement rating reads beside next and high stakes; the table-pressure fallback
gets the medal lines too. Built for 2026 only locally: 8 matches move, Kristiansund 4-0 Lillestrom and
Valerenga 3-3 Rosenborg +0.05. The six-pointer bonus now counts any band both sides race for, not only
each side's biggest (Rosenborg 2-1 Molde, both racing for Europe, Rosenborg's biggest race bronze, had lost
it: -0.007, now +0.005); that rule alone moves 2 matches of all seasons (+0.012, +0.006). Past seasons
move when the full build rebuilds their reports.

**Rivalry table cut to derbies and real rivalries (12 December 2026; `rivalries.py`, the owner's rule).**
The table had grown to 33 pairs, many only nearby clubs, and Bodo/Glimt - Rosenborg as "recent title
rivals" though Rosenborg never finished within 5 points of a Glimt title. Now 20 pairs, each a derby
(geography, 13) or a rivalry (a lasting sporting reason, 7), `excitement.DERBIES` / `helpers.js`
`DERBIES` telling them apart (the match view's chip says Derby or Rivals). Added Viking - Sandnes Ulf
(derby) and Viking - Glimt (the 2025 title race, 71 v 70). Removed Rosenborg - Glimt and every pair no
source names (Odd - Sandefjord, Bryne - Haugesund, HamKam - Lillestrom checked on the clubs' Wikipedia
pages; Brann - Haugesund kept as a rivalry, "a lesser rival"). The referee card model's fit
(`referee_card_derbies.py`, which had found no pairs since the public slugs, fixed): rivalry x closeness
-12.5 deviance (t -2.49) with the old table, -14.2 (t -2.45) with the new; refit b0 0.3878, away 0.1261,
underdog 0.0636, club 0.8591, drawn 0.6311, referee 1.3674, derby 0.4682 (was 0.4294). Display only.

**Rank 8, travel distance** (`rank8_distance.py`, each club's ground from known
locations, great circle; median trip 310 km, 204 matches under 35 km). The
shipped odds' miss by distance band is flat (|t| < 1.5, no slope); log distance
on the Elo home advantage (beta -10 to 20 points, prediction only or in the
update too) |t| < 0.65, walk-forward +0.00011; a derby damper (15-35 points
under 35 km) -0.00003 on all16, walk-forward +0.00001; the goals model's home
term by log distance walk-forward +0.00017. Rejected, like per-club home
advantage in elo-v3.

**Stacked** (`bundle_v16.py`), against elo-v15.0:

| bundle | all16 log loss (t) | Brier t | RPS t | halves | OOS 2019+ (t) | Elo's own odds, all16 (t) | closing line |
|---|---|---|---|---|---|---|---|
| no clamp + stakes | -0.00053 (-2.35) | -2.29 | -2.33 | -0.00033 / -0.00073 | -0.00067 (-2.70) | -0.00114 (-3.58) | +0.00838 |
| **no clamp + margin 0.12 + stakes** | **-0.00056 (-2.44)** | -2.36 | -2.38 | -0.00033 / -0.00079 | -0.00072 (-2.79) | -0.00136 (-3.64) | +0.00835 |
| the same + late damper | -0.00074 (-2.71) | -2.66 | -2.66 | -0.00053 / -0.00095 | -0.00097 (-2.94) | -0.00137 (-3.58) | +0.00793 |

Each part taken out of the candidate again: stakes -0.00043 (t -1.97), the
clamp -0.00009 (t -2.28), margin 0.12 -0.00003 (t -1.48); all negative in both
halves, so none is redundant. The candidate by window: Eliteserien -0.00068
(t -2.00), OBOS-ligaen -0.00044 (t -1.43), Eliteserien 2021+ -0.00097 (t -2.06),
OBOS-ligaen 2021+ -0.00049 (t -1.25), xG matches -0.00086 (t -2.59), fav70
-0.00129 (t -1.55), the run-in -0.00257 (t -2.15). The favourites priced 70 %+
by the blend still win more than priced (0.763 against 0.795): the ceiling is
in the goals model, which neither part touches outside the run-in.

**Shipped as elo-v16.0** (2026-10-17, the owner's go): the clamp taken out of
`elo.updated_pair`, `EloConfig.xg_margin` 0.12, and the table stakes as
`model.stakes` (`STAKES_ELO` 30, `STAKES_GOALS` 0.05, `STAKES_TAU` 0.8, from
24 played) on every prediction: the backtest (`walk_forward` and
`shipped_cards` take `stakes`, `pipeline.stakes_table`), the published fixture
odds (from the table as it stands, each side's matches played by then counted
from the schedule) and the season simulation, which reads it from each run's
own table: the fixtures outside the run-in are decided as before, then the
run-in a date at a time, each run's table built from its results so far, its
odds interpolated between the exact odds at 21 pressure differences
(-1 to 1), the strength shock on top and the same random draws. The play-off
ties go without. `src`'s shipped cards are the tested candidate to 4e-16, and
`harness.py` now carries elo-v16.0 as its shipped model (both parts switch
themselves off on an older `src`).

| elo-v16.0 against elo-v15.0 | log loss | Brier | RPS |
|---|---|---|---|
| all 2016+ (5,183), harness | -0.00056 (t -2.44) | -0.00039 (t -2.36) | -0.00019 (t -2.38) |
| the same, walk-forward between the two, 2019+ | -0.00072 (t -2.79) | -0.00051 (t -2.76) | -0.00024 (t -2.71) |
| Elo's own odds (the displayed ratings), all 2016+ | -0.00136 (t -3.64) | | |
| closing line, Eliteserien 2016+ (2,576), power de-vig | +0.00903 -> +0.00835 (t +2.77) | +0.00625 -> +0.00580 | +0.00308 -> +0.00287 |
| the same, proportional / Shin | +0.00821 -> +0.00753 / +0.00878 -> +0.00809 | | |

The second half of the 2016+ window is now +0.00397 behind the closing line
(t +0.89; +0.00503 on elo-v15.0). Calibration error, all 2016+, 0.0077 ->
0.0062. Quarter-Kelly at the closing price, edge >= 3 %: ROI +0.8 % (+0.7 %).

**Season odds** (`season_check.py`, every finished season 2016-2025 from
pre-season, a quarter, half and three quarters in, 10,000 runs, t over the 20
season-leagues):

| | RPS over places | log loss of the place |
|---|---|---|
| elo-v16.0 against elo-v15.0 | -0.00001 (t -0.32) | +0.00039 (t +0.38) |
| the per-run stakes (elo-v16.0 against it without them) | -0.00002 (t -0.79); half-way t -1.22 | -0.00026 (t -0.35) |
| the margin change alone (unclamped, 0.12; the simulation without the stakes, against elo-v15.0) | +0.00000 (t +0.12); Eliteserien +0.00005 | +0.00065 (t +0.83); Eliteserien +0.00175 (t +1.20) |
| strength shock 0.15 / 0.225 / 0.25 / 0.30 against 0.20 | +0.00052 (t +3.11) / -0.00016 (t -1.90) / -0.00026 (t -1.56) / -0.00019 (t -0.59) | +0.01214 / -0.00222 / -0.00318 / +0.00253 |
| the shock walk-forward over 0.15-0.30 (`season_sd_oos.py`), 2019+ | -0.00013 (t -1.16), 2019-2021 +0.00010 | -0.00148 (t -0.88), 2019-2021 +0.00100 |

The season odds hold: the unclamped margin spreads the ratings and makes
Eliteserien's a little surer (as the signed margin did in elo-v13.0), and the
stakes take part of that back. A larger shock is better in-sample again
(0.225-0.25, Eliteserien log loss t -2.3), but walk-forward the pick wanders
between 0.20 and 0.25 and the first half is positive, so `STRENGTH_SD` stays
0.20; worth a re-test once 2026 is in.

**Cost.** The per-run stakes take a report from 2.3 s to 4.1 s late in a
season (most of it the 20 season-shape snapshots' run-ins) and 1.9 s to 2.5 s
before it; the first cut ran at 5.1 s, vectorised to the same output to the
bit. A deploy only rebuilds the views that changed.

**Also in the release, changing nothing published.** 1.0 C:
`rates_against_average` runs the offseason pull itself. 1.0 A: the comment on
finishing's offseason pull says what the code does (toward the division's
mean). 1.1, the two scraper findings of the audit above: Sofascore's `Origin`
header is `https://www.sofascore.com`; and `update_xg` follows Sofascore's
pending rule: a FotMob match is fetched when first seen and once more after
its settle window (`fotmob.SETTLE_HOURS`, 48, the two days the old rule
re-fetched for), recorded under xg.json's `pending`, so the hourly job asks
about a match twice instead of up to 48 times. The other 1.1 items (a shared
curl_cffi session for FotMob, browser headers on its requests) are not
needed: FotMob serves plain requests from both this machine and CI.

## 🔭 Explore: which views stay, and a season in each (October 2026) - most released; stakes calendar and h2h grid planned, three shelved views on a branch

The owner kept seven of the ten new views -- race lines, prediction scorecard,
luck table, run-in heatmap, stakes calendar, head to head, match-odds
calibration -- beside the attack map and the season mountain. The lift, the
rating river and the scorelines are stored in `experiments/explore-later/`
(code, styles, strings, tests, and what each needs before it returns).

*Update (November 2026):* `races` (`93ed2cc`) and `runin` (`5b26f80`) have since
shipped on `main` alongside `whatif` (`afb059a`), `playoff` (`7a01142`), and
`referees` (`297a4a2`), and cross-season head-to-head shipped inside Compare Clubs
(`f73c54f`). The three shelved views remain on `explore/later`. The stakes calendar
and the league-wide head-to-head grid are planned ("Open items"); their branches,
`explore/stakes` and `explore/h2h`, were deleted unreleased on 2026-12-29.

The prediction scorecard and the match-odds calibration became one view on
2026-10-17, **Model accuracy** (`viz=accuracy`, branch `explore/accuracy`,
which merged both branches): every look at how accurate the model is in one
place, before the season (the scorecard) and match by match (the
calibration), one section each with its own key figures. The hero offers the
division, which the first part follows; the second pools both divisions.
On 2026-10-17 it gained a third part (every model version on the same
matches), the parts were put in reverse order, and the owner moved it out of
Explore into the model card, as a panel under the settings ("How accurate is
the model?", `#model-accuracy`, drawn by `renderModelCard`); the model card's
hero offers only the season, so the scorecard has a division switch of its
own (`state.accuracyLeague`). Released 2026-10-17 with elo-v16.0 in its
version history (`explore/accuracy` merged into `main`).

The luck table was the first released (2026-10-16, after elo-v14.0), which
brought `explore/base` to `main`. Each of the other six waits on a branch of
its own, `explore/<id>`, off `explore/base`, which holds what they share (the hero
rules for a season per view, `EXPLORE_REWIND`, `fetchedReport`,
`renderTimeAxis` and `runInStart`, `.explore-note`, the two browser checks). A
view reaches the site when its branch is merged into `main`; the first one
brings `explore/base` with it. The stored three are on `explore/later`.
HANDOFF.md has the workflow.

The season, where it means something, through the same control the attack map
already used: the hero's title, slimmed to its two pickers (division and
season), and the rewind slider below it -- but only for the views read off one
day. The views with time along an axis of their own lost the slider the same
day (the owner: it only cut short what the chart already shows over time).

| view | division / season | rewind | why |
|---|---|---|---|
| luck table | both | yes | one season's results and expected goals, up to the date |
| race lines | both | no | time runs along the chart; the lines always run the whole season so far |
| run-in heatmap, stakes calendar | both | no | the fixtures ahead in date order; a finished season shows them as they stood with ten rounds left, where the stakes start (`runInStart`; a line above says so) |
| head to head | both | no | the season sets the clubs; the record now runs from 2015 to the end of that season |
| model accuracy | division | no | the scorecard spans every season; the calibration pools both divisions and every season |
| season mountain | -- | no | the mountain has pickers of its own |

`EXPLORE_REWIND` in `app.js` lists the views that follow the slider (attack,
luck); the time-axis views read the season's latest report even when the URL
carries a rewind (`renderTimeAxis`). The hero rules sit in `styles.css` beside
the other views'. Checked in a browser on 2019
(`experiments/improvements/explore_seasons.py`, on `explore/base`): each view on a past season,
the race lines ignoring a rewind, 2019's run-in and stakes from ten rounds out
and 2026's run-in from today, the hero and slider where the table says, and a season change through the hero's own picker re-drawing the
luck table (2024: Viking, Fredrikstad, Brann; 2021: Viking, Bodø/Glimt, Molde).

## Site pass before 2027 (branch `ui/reach-2027`, 25 December 2026) - built, not deployed

From a full audit of the site; the owner picked items 2-6, 11-13 and 16-18, a commit each (2-4 and 11-12 together).
Display only, so no model version.

- **Pages with their own HTML (2, 3, 4):** a fixture list per division and club, a page per round, and match pages open to Google.
- **Faster first visit (5):** one minified script and stylesheet a page on deploy (esbuild). Front page on simulated slow 4G:
  largest paint 4.95 -> 2.4 s, 58 -> 27 requests, first paint 1.8 -> 2.3 s (local HTTP/1.1 server).
- **Predict (6)** opens on next season's table tip between seasons.
- **Navigation (11, 12):** the table's five views are tabs in one place, and Explore is in the phone bar: six buttons, no label
  cut from 320 px up (53 px a button there). The owner chose six; the way back to five is in `docs/frontend.md`.
- **Search (13)**, all seasons since 2015 (match id and round added to `h2h.json`; no season rebuilt), **contact form and the model page at v9.1 (17)**, **phone clean-up (18)**.
- **Track record (16):** a section of the model view (`/?view=model#accuracy-record`), the model against the closing odds (1376 matches, 2021-2026) and Norsk Tipping
  (955, 2023-2026) by season, the odds as published since 26 November 2026, and the worst misses. It shows no betting
  returns on purpose, and says that the model's settings were chosen on the same seasons. The score is the typical
  (geometric mean) chance given to what happened, exp(-log loss): 38.2 % against the closing odds' 38.1 %, t -0.89.
  It was a page of its own first; the owner wanted it beside the other accuracy figures.

## Contact form - live since 25 December 2026

`public/kontakt.html` (`contact.js`), linked from the footer, the More sheet and the model page. A
message is written straight to Firestore's `feedback` collection over REST: no form service, no
function, no address in the page and no account. The rules let anyone create one message document of
a fixed shape and nobody read, list, change or delete any; a hidden field stops the simplest bots.
The owner reads them with `python -m elitetracker.predict_sync --feedback`; the job's weekly sweep
deletes them after 12 months, as `personvern.html` says. Checked in the emulators (rules tests and a
real submission from a browser).

A new message is announced by a GitHub issue assigned to the owner (the last step of `predict.yml`), with the
number of messages only.

The rules were deployed the same day (`firebase deploy --only firestore:rules`; pushing does not do it).
Nothing limits how many messages one sender can leave, and they
share the free plan's daily writes with Predict; if it is ever abused, close it in the rules.

## Explore / Utforsk: other ways to look at the data (October 2026) - shipped

`?view=explore` is a gallery of cards (thumbnail, name, short description; two
across, one on phones) that each open a visualisation in the same panel, with
`?viz=` for links. Adding one = an id in `EXPLORE_ITEMS`, a thumbnail in
`exploreThumb`, a render function and its `explore.<id>.*` strings. On the
site: attack vs defence, the season mountain and the luck table; the views
below that name a branch wait on it (see "Explore: which views stay").

- **Attack vs defence** (`viz=attack`): crests placed by `table[].attack`
  against `defence` (fewest at the top). These are the model's ratings as
  expected goals per match against an average side, not season xG (attack
  includes finishing), so they carry over between seasons and allow for
  opponent and venue; the labels say so here and on the team page. A
  best-fit trend line (orthogonal regression, since neither axis is the
  outcome of the other) splits "better defence than their level suggests"
  from "better attack", with direction guides on both axes; each tooltip
  says by how much. The slope pools the day's clubs with the division's
  earlier seasons (`attack_trend` in the report holds their sums, each season
  centred on its own mean, so a division's scoring level stays out of it) and
  the line runs through this season's average club. Earlier seasons alone were
  tried first and dropped: OBOS-ligaen 2016 then took 2015's -6.3 whole; with
  its own clubs added, -1.73. Early in a season the day's clubs sit close
  together and weigh little, so the line hardly moves on the slider. Only
  seasons rated the same way pool: from a division's first season with xG
  for 90% of its matches (Eliteserien 2020, OBOS-ligaen 2023 at 92%) only xG
  seasons, before it only goals-only ones (`first_xg_seasons`). The two are
  not one measure: Eliteserien's goals-only seasons pool to -0.86 to -1.01,
  its xG seasons to -0.55 to -0.72 (2026: -0.70, against -0.73 pooled over
  all). A fixed rolling window was considered instead: five seasons back
  from 2026 would still take OBOS-ligaen's goals-only 2021-22. The first xG
  season fits its own (OBOS-ligaen 2023: -1.72). One season's own fit
  was noise: end-of-season slopes ran -0.42 to -1.29 in Eliteserien and -0.46
  to -1.83 in OBOS-ligaen (2015: -6.0), with bootstrap spreads as wide as that
  range, and OBOS-ligaen 2026's went flat (r near 0) from May to August, when
  the "attack-led" labels just ranked attack. Pooled over 2015-2026: -0.68
  (r -0.58) and -0.82 (r -0.54). OBOS-ligaen 2026's high level (mean 1.96 for,
  1.92 against) is real, not a data fault: 1.91 goals and 2.01 xG per club per
  match, against 1.4-1.6 before, no duplicate matches, and the NFF table
  agrees (Haugesund 78-40 after 26). Tried and dropped: an average crosshair with quadrant
  labels, the y = x line with +/-0.5 bands, and a fixed-slope equal-total
  line. A 15-match rolling window for early season was considered and
  rejected: the ratings already carry over and adjust for opponents, and a
  separate number would disagree with the rest of the site. Follows the
  rewind slider; a click opens the club.
- **Season mountain** (`viz=mountain`): the prototype below, ported into
  `app.js`. Layers come from files the site already has: the pre-season view
  (see "Pre-season view") as flat ground tiles with no height, then one
  rewound matchday report per "~ round k" standing on it (cached per URL; both
  leagues are in each file), then "now". Meshed as a voxel surface (only faces
  open to the air) with baked per-corner ambient occlusion (`MOUNTAIN_AO`);
  layers 0.3 high; club names printed flat on the floor so they never swing
  into each other. three.js r147 is vendored in `public/vendor/three/` and
  fetched only when the mountain opens. Controls: division and season pickers
  (through the hero's own switches; on phones they replace the hero row), row
  order (predicted finish
  by default / pre-season / table; "Sluttabell" and no table button once a
  season is over), build-up slider with play, cut-off (0.5 % by default),
  vertical cut to one club and/or one place. The camera glides to the middle
  of the wall a cut leaves (its blocks' bounding box) and moves in to fit it.
  On desktop, opening it (from the gallery or a fresh link, not a reload)
  glides the page down to it; on phones it fills the screen between the bars
  with the page locked and the extras hidden (`fitMountain`).
- **Key figures** under each visualisation (`exploreFacts`): a number, a
  title and one sentence on reading it, recomputed with league, season and
  rewind. Attack: trend slope, correlation, most attack-led and defence-led
  club. Mountain (bottom layer vs the top one built, whole division, cut
  ignored): possible places per club (>= 5 %), the pre-season favourite's
  title chance then and now, biggest climber and faller by expected finish,
  surest outcome. When the top layer is a finished season's final table they
  become a scorecard for the pre-season prediction: hit rate (finished within
  two places of the expected finish), favourite's chance -> final place,
  climber and faller as predicted -> finished, and the biggest surprise (the
  final place with the smallest pre-season chance). The mountain's ⓘ button
  opens them in a `<dialog>`; the phone layout has no other way to them.
- **Prediction scorecard** (candidate #1; since 2026-10-17 the first part of model accuracy, in the model card, released 2026-10-17): every finished
  club-season of the division, the place the pre-season view called (the
  order of the expected finishes) against its final place, one circle a cell
  sized by its count, the y = x line and the two-place band the hit rate
  counts. Fetches each season's live report and pre-season view (the
  mountain's cache); an archive built before the pre-season view falls back
  to the season shape's first snapshot when that predates the first match.
  A strip of seasons (hit rate, last season's table's as a tick) picks one
  season's clubs out by name. Facts: hit rate, last season's table as a
  benchmark, average miss in places, best and hardest season, biggest over-
  and under-achiever.
  **The call is the order, not the average (October 2026).** The first
  version counted hits against the expected finish itself. An average bunches
  towards the middle (no club expected better than about 1.3 or worse than
  14.5), so the clubs at the ends missed by more than the model did, and the
  view showed the model losing to last season's table. 2016-2025, elo-v13.0
  data, within two places / Spearman rank correlation per season:

  | call | Eliteserien | OBOS-ligaen |
  |---|---|---|
  | expected finish | 39 % / 0.55 | 31 % / 0.50 |
  | the model's order | 52 % / 0.55 | 49 % / 0.50 |
  | last season's table (clubs coming down first, up last) | 48 % / 0.49 | 48 % / 0.46 |

  The view now calls by the order, and shows last season's table beside it.
- **Luck table** (`viz=luck`, #3; released 2026-10-16): per club, points against the points its
  matches' xG would have earned on average (both sides Poisson at their xG,
  the same sum as `xg_implied_score`), as a diverging bar; follows the rewind
  slider; only matches with xG count on both sides. Facts: luckiest,
  unluckiest, the club with the most xG points against the table leader,
  coverage. Under it, every club season of the finished xG seasons
  (`luckSeasons`: over, and xG for at least 90 % of the matches; the note
  names the seasons, why the earlier ones are missing and the matches left
  out). What it shows (October 2026, elo-v13.0 data): good teams do beat
  their chances. Eliteserien 2020-2025 (96 club seasons): every champion,
  6 of 6, above its xG points, +12.9 on average; Molde 2022 (+19.2) and
  Viking 2025 (+15.7, third on xG points) won without the most; the top four
  by xG points +5.6 a season, the middle -2.0, the bottom four -1.9; luck
  against xG points per match r 0.42, against the pre-season rating 0.29. It
  mostly does not last: the 19 clubs 5+ above their chances were +9.8, the
  season after +2.8 (year-to-year r 0.14). OBOS-ligaen 2023-2025 (48): 3 of
  3 champions, +13.9; top four +4.2, bottom four -3.3. Each club's luck
  splits in three in points (`luckRows`: its own match xG scaled by its
  season's goals/xG, then the xG against by goals against/xG against, the
  rest left over), in the tooltips and the top-four fact; see "Luck: can
  finishing and goalkeeping take the trend out?" below.

  **Luck: can finishing and goalkeeping take the trend out? (October 2026)**
  The owner's idea: track finishing (goals vs xG, tried before as elo-v9's
  season-level stat) and goalkeeping (goals against vs xG on target against,
  FotMob, so Eliteserien only) to take the "good teams have more luck" trend
  out of the luck. Eliteserien 2020-2025, 96 club seasons; scripts in the
  session scratchpad, not kept.
  - xG points themselves are calibrated: every match side 2020-2025 (2,140
    matches, both divisions) binned by xG points, actual minus expected is
    within ±0.13 points in every bin, favourites included. So the trend is
    not the Poisson-on-match-xG method, as first guessed above.
  - In points, top four by xG points: luck +5.6 = finishing +2.5, on-target
    against (xG to xGoT) +0.7, keeping (xGoT to goals against) -1.3, the
    rest +3.7. Middle -2.0, bottom four -1.9; keeping is about -1.3 to -1.7
    everywhere (own goals carry no xGoT). OBOS-ligaen (no xGoT, so keeping
    and defending together): top four +4.2 = finishing +1.7, conceding
    +1.5, rest +1.1.
  - Correlation with quality (xG points a match): luck +0.42, finishing
    +0.32, keeping -0.03, on target -0.07, rest +0.46. Keeping explains a
    lot of a single season's luck (r +0.42 with it) but none of the trend.
    Luck minus finishing: r +0.31; minus finishing and keeping: +0.39.
  - Year to year, same club, per match (n 81, se ~0.11): finishing +0.26,
    keeping +0.25, on target -0.08, rest +0.02, luck +0.20.
  - Out of sample, 2021-2025 (80 club seasons): each match's xG scaled by
    last season's finishing and keeping relative to the league, weighted w
    toward 1, then the luck recounted. Finishing helps: w 0.25, mean squared
    luck -3.5 (t -2.6), w 0.5 -5.7 (t -2.3), quality trend r 0.38 to 0.33;
    w 1.0, r 0.21 but t -1.5. Keeping hurts at every weight (w 0.5 +1.8,
    t +1.1; w 1.0 +6.9, t +2.0) and adds nothing on top of finishing.
  - Verdict: finishing is a real, lasting part of the edge (about 45 % of
    it, in both divisions) and the view now shows it. Goalkeeping by xGoT is
    not the answer: unrelated to how good a side is, and last season's does
    not predict this season's points. The largest part, the rest, goes with
    quality within a season but not with the club from one season to the
    next. No model change follows; a goalkeeping term in the attack/defence
    model was not backtested, as the out-of-sample points test above
    already finds no carry-over to use.

  **Luck against the trend (October 2026, the owner's idea).** Since better
  sides beat their xG points, luck is now measured against the trend:
  `luckTrend` fits the gap a match on xG points a match over the counted
  club seasons, least squares (Eliteserien: -0.476 + 0.340 x xG points a
  match; OBOS-ligaen -0.616 + 0.433), and a club's luck is its points minus
  its xG points minus that over its matches (`withTrend`). Eliteserien
  2020-2025: luck against quality r 0.42 to 0.00, spread 7.40 to 6.70;
  fitted without the season itself, 6.76 and -0.01, so the in-sample fit
  stands. Year to year r 0.17 to 0.05; clubs 5+ above it were +8.7, the
  season after -0.9 (against xG points alone +9.8 to +2.8). All 6 champions
  are still above the trend, +7.5 on average (+12.9 above xG points);
  OBOS-ligaen 3 of 3, +7.7. Without a finished xG season the view falls back
  to xG points alone and says so.

  **Luck: finishing and keeping in the chances (October 2026, the owner's
  idea).** Before each match its xG is scaled by each side's finishing over
  its last N matches (log goals / xG) and the other side's keeping over its
  last M (log xGoT faced / goals let in), each against the division's last 240
  club matches, shrunk to w, from N/2 matches on; luck is then points minus
  the xG points of those chances minus the trend (refitted on them). Scored on
  Eliteserien club seasons 2021-2025 (80): the change in mean squared gap a
  club season, paired, against the plain xG points; and a leave-one-season-out
  pick against overfitting the grid.
  - Last season's terms first (w 0.7 finishing, as elo-v9): -6.85 (t -2.02);
    keeping on top (45 matches, 0.25) adds little: -7.61 (t -2.22).
  - Finishing alone, N 10-120 x w 0.25-1.0: flat at N 10-30 (w 1.0: -9.3,
    t -1.9), fading from 45 (-7.3) to 120 (-0.9); leave-one-season-out -7.22
    (t -1.42).
  - Finishing + keeping, N and M 10-90, w and keeping weight swept: keeping
    over the last 10 is best and adds -8.0 on top of finishing (t -2.28;
    15: -7.1, 20: -6.7, 30: -4.5, 45: -2.0, 90: -0.2). Best fin 10 + keep 10
    -17.31 (t -3.03), fin 20 + keep 10 -17.30 (t -3.01); leave-one-season-out
    -15.61 (t -2.61), keep 10 picked every season. Shipped: finishing 20,
    keeping 10, both at full weight (the edge of the grid); 20 for a steadier
    finishing at no cost. Unlike the goals model (keeping.py,
    keeping_rolling.py), short windows work here: the luck view has no rating
    that already learns this season's goals, so nothing is counted twice.
  - With the shipped finishing 20 + keeping 10: the trend slope 0.287 to
    0.248 (finishing 20 alone: 0.196; keeping is unrelated to quality), luck
    sd 6.59 to 5.29; with 20 + 20, year-to-year r of luck -0.09 to -0.07
    (still none). The browser's scaled xG points match this Python to 0.052 a
    club season over Eliteserien 2020-2026 (the report rounds xG to 2
    decimals).
  - OBOS-ligaen has no xGoT, so finishing only; 2024-2025 (32 club seasons),
    finishing 20: -5.67 (t -0.93), 10: -11.91 (t -1.96). The same rule in
    both divisions, so luck means the same thing; the view says keeping is
    left out there.
  - Data: `results[].xgot` in the report (pipeline.py, fotmob's xGoT where the
    shot table has it). No model change, no version bump.
  - What it moves (2026 so far, fin 20 + keep 20 against the trend):
    Viking +7.1 to +1.0, Sarpsborg 08 -4.6 to +0.3, Fredrikstad +8.4 to +4.9;
    Bodø/Glimt 2021 +6.2 to +1.7, Viking 2025 +11.9 to +8.1, Molde 2022 +14.4
    to +13.0.
  The view opens with "How luck is measured" (chances, finishing and keeping,
  the trend, luck), and the tooltip splits a club's usual points into xG
  points, finishing and keeping, and the trend.

  **Luck: more signals, and the measure re-tested (October 2026, the owner's
  idea).** `experiments/improvements/luck_signals.py`, out in
  `out/luck_signals.txt`; Eliteserien, fitted on 2020-2025 (96 club seasons),
  scored on 2021-2025 (80). The shipped luck reproduces at sd 5.30 (logged
  5.29; plain xG points 6.61, logged 6.59), and -15.7 (t -2.9) in mean
  squared luck against the plain xG points (logged -17.3; the gap is the
  trend fitted on 96 club seasons here).
  - **The mean squared luck rewards soaking up luck.** In a no-skill world
    (the same matches, goals drawn Poisson from the xG, xG on target the
    division's share, 20 runs), where all of it is luck, the shipped
    finishing 20 + keeping 10 still takes the mean square from 41.5 to 25.6,
    as much as it does on the real data; its luck correlates only +0.70
    with the true luck, and the halves of a season -0.21 (real -0.15; plain
    +0.05). A form over this season's matches follows its luck: a lucky
    spell raises the usual points after it, and the luck after it cancels
    the luck before. The grid that shipped 20 + 10 (keeping 10, the
    shortest window, best) measured this, not finishing or keeping.
  - **Scored match by match instead** (log loss of each result under its
    own scaled chances, 1,200 matches; the form is read from the matches
    before, so nothing can be soaked up): the shipped form +0.0329 against
    the plain xG (t +4.58; the no-skill world +0.0546). Rolling finishing
    20 x 1.0 +0.0141 (t +3.05), 45 x 0.25 -0.0008 (t -0.96), 90 x 0.25
    -0.0002; rolling keeping hurts at every window and weight (10 x 1.0
    +0.0210, t +3.73; 45 x 0.25 +0.0005).
  - **Last season's finishing is the signal.** Each club's goals / xG over
    last season against the division's, fixed before the season: per match
    w 0.25 -0.0027 (t -3.16), w 0.5 -0.0045 (t -2.62), w 0.7 -0.0053
    (t -2.18), w 1.0 -0.0053 (t -1.53); mean squared luck w 0.5 -3.0
    (t -1.67); halves of a season +0.03 (nothing soaked up); in the no-skill
    world it costs (+3.8, +0.0033), so the gain is real. Last season's
    keeping adds nothing (w 0.25 on top of finishing 0.5: +0.0004).
  - **Other signals, against the shipped luck** (mean squared luck a club
    season; per match against the plain xG where run):
    shots one by one instead of a Poisson on the total -0.9 (t -1.4);
    same-minute rebounds as one chance -1.3 (t -1.6), per match -0.0004
    (t -0.1): the total's Poisson loses nothing measurable.
    Penalties at the division's rate (being given one as luck) +4.0
    (t +2.2): a penalty won is a chance, not luck.
    The closing market's expected points as the trend's quality: +0.4
    (t +0.4); beside the xG trend -0.03 (market coefficient 0.05): the
    market knows nothing about who beats their xG that the xG points a
    match do not. Blending the market into the usual points hurts at every
    weight (0.1 +0.5, 0.5 +5.9).
    A curved trend -0.3 (t -0.4). Finishing from xG on target (shooting)
    instead of goals +4.5 (t +1.9).
    Red cards: a side whose opponent alone was sent off takes +0.18 points
    a match over its chances (t +1.7; its opponent -0.18, t -1.9), 132
    matches; as a term -0.4 (t -1.3), about a third of a point a club
    season. Not a signal worth its rule.
    Game state left out: a side leads because it scored, so weighting xG by
    the score hands the scorer's luck back to it.
  - Verdict: the in-season finishing and keeping in the luck view take luck
    out, not skill; last season's finishing (w 0.5) is the one term that
    separates skill, and shots, penalties, the market, red cards and a
    curved trend add nothing. Proposed: the view's chances from last
    season's finishing x 0.5 in place of the rolling 20 + 10. Not changed
    yet (the owner's call). No model change, no version bump.

  **Luck: which signals take out the skill (October 2026, the owner's
  question).** `experiments/improvements/luck_skill.py`, out in
  `out/luck_skill.txt`. Every term is fixed before the season or read off
  this season's xG, never its goals. Scored per match out of sample (each
  season's weights fitted on the other seasons; Eliteserien 2021-2026, 1,379
  matches), by the skill left in a club season's luck (2021-2025, 80: the
  spread of the clubs' mean luck a match beyond its noise, within each
  season, in points squared a club season, bootstrap se), and in a no-skill
  world (goals Poisson from the xG, 20 runs) where it should find nothing.
  - **How much skill there is.** Points minus xG points: mean square 50.6 a
    club season, of which 13.3 (se 9.0) is skill and the rest luck (the
    no-skill world: -0.1). The se is what 80 club seasons allow; no method
    is placed closer than about ±7.
  - **What carries skill.** The trend on this season's xG points a match:
    per match -0.0138 points squared (t -2.13), the same from each club's
    other matches only (-0.0144, t -2.18), skill left 5.8 (56 % taken).
    Last season's finishing: x 0.5 -0.0049 log loss (t -3.02), every weight
    0.1-1.0 helps, the weight picked out of sample 0.7-1.0 (-0.0053, t
    -1.97). Both, x 0.5 then the trend: -0.0338 (t -2.97), skill left 2.7
    (se 7.0, 80 % taken), against 4.1 for the same rule in the no-skill
    world (a prior's own noise): no skill left that the data can find. Its
    luck correlates +0.01 with the pre-season rating, +0.05 between halves
    of a season (the no-skill level is +0.02 to +0.05), -0.10 year to year.
  - **The shipped rolling 20 + 10 takes out luck** (as above): skill left
    -13.5 (202 % taken), -18.0 in the no-skill world. It shrinks the
    luckiest and unluckiest seasons most, against the trend alone:
    Lillestrøm 2022 +10.8 to +2.8, Brann 2021 -18.9 to -8.6, Kristiansund
    2022 -12.2 to -4.3 (the proposed: +11.5, -16.6, -10.3).
  - **Shots one by one, re-tested without the trend.** Goals from many
    shots spread less than a Poisson on their total, so strong sides win
    more than plain xG points say with no skill at all: in a shot world (the
    real shots, each in with its xG, 30 runs) plain luck correlates +0.16
    with xG points a match and +0.12 with the pre-season rating, the shots
    one by one -0.01. On the real data alone: skill left 8.1 (39 % taken),
    r with xG points +0.38 to +0.24, per match -0.0053 (t -0.48). So about
    40 % of "good sides beat their xG" is the Poisson, not skill; the trend
    takes it out as well (with finishing and the trend: 2.2, 83 %).
  - **Shot by shot** (each shot's goal minus xG times the expected points it
    moves at its minute and score, a clock at the match's own xG; a sum
    that averages zero for any club whatever the score did, so it hands no
    scorer's luck back, and a shot at 3-0 counts for little): alone 6.7
    (49 %); with finishing x 0.5 1.9 (86 %, no trend); with the trend too
    1.3 (90 %), mean square 35.8, the lowest; r 0.965 with the true luck in
    the shot world. Within noise of the plain rule, and it needs every shot
    in the report; OBOS-ligaen has none.
  - **Game state is weak here.** xG a minute by the shooting side's lead
    -2, -1, 0, +1, +2: 0.98, 1.06, 0.97, 0.99, 1.06 of its season's
    average. A clock that answers the score moves shot by shot 6.7 to 6.4.
  - **What does not carry skill** (per match against the plain; skill
    left): squad value as the trend's quality -0.0006 (t -0.20), 13.2; the
    pre-season rating -0.0102 (t -1.54), 9.7; the closing market's points
    a match -0.0188 (t -2.42), 4.2, the best single trend, but the market
    moves with results and no world here can check that, so not taken (the
    last entry's market tests were on the mean square). Finishing over two
    or three seasons (-0.0031, -0.0029 log loss) is weaker than one;
    non-penalty, or shrunk by 20 or 40 xG, the same as raw; promoted clubs'
    OBOS-ligaen finishing -0.0051 against -0.0053 without; shooting (xG on
    target / xG) -0.0022; last season's keeping +0.0002, conceding (goals
    against / xG against) picked at 0; last season's whole gap +0.0097
    (t +1.09); a home term +0.0009; beside the trend, xG a shot +0.0028
    (t +2.01), xG a shot against and shot share nothing.
  - **OBOS-ligaen** (2024-2026, 686 matches, Sofascore xG): the trend
    -0.0187 (t -1.47); last season's finishing there x 0.5 +0.0001 log loss
    (t +0.05), nothing; relegated clubs bringing their Eliteserien
    finishing +0.0031 (t +1.43), x 1.0 +0.0095 (t +2.18). Finishing year to
    year, same club and division: Eliteserien r +0.26 (n 81), OBOS-ligaen
    -0.06 (n 33).
  - **A champion is lucky with no skill at all**: in the shot world the
    club that finishes first is +5.3 (sd 4.9) above its usual points,
    because finishing first picks the lucky. The real champions 2021-2025
    on average: points minus xG points +11.7, the trend alone +7.7, shipped
    +4.3 (below the no-skill level), proposed +6.5, shot by shot +5.7.
  - Verdict: two signals carry skill, the trend on this season's xG points
    (partly the Poisson's bias, partly finishing) and last season's
    finishing in Eliteserien; together they leave none the data can find.
    Nothing else tested helps. The proposal stands, now with its edge:
    last season's finishing x 0.5 in place of the rolling 20 + 10, read in
    the same division only (a club new to it gets 0, so OBOS-ligaen's
    neither gains nor loses), the trend kept. Made on the owner's call,
    2026-10-19: `luckChances` reads each club's finishing from the season
    before (`LUCK_FINISHING` 0.5), keeping is gone from the view and its
    copy; the browser's scaled chances match this Python to 0.041 a club
    season (the report rounds xG to 2 decimals), and finishing moves a club
    season's usual points by sd 1.5 (Eliteserien 2021-2025, -3.2 to +4.1).
    Shot by shot is the one later step worth having (the trend mostly
    explained instead of fitted), at the cost of the shots in the report.
    No model change, no version bump.
- **Run-in heatmap** (`viz=runin`, #4; branch `explore/runin`): clubs down, their remaining fixtures
  across in date order, each cell the opponent's crest, H/A and the club's win
  chance on the `--seq` ramp; rows by points a match the odds are worth,
  hardest first (the Fix Diff column, match by match). Scrolls sideways on
  phones with the club column pinned. Facts: hardest and easiest run-in, the
  gap between them, the surest win left.
- **Match-odds calibration** (#10; since 2026-10-17 the second part of model accuracy, in the model card, released 2026-10-17): a reliability diagram of
  the shipped odds over every match since 2016 (home, draw, away, in 5 % bins since 2026-10-17, a band through the bins' 95 % Wilson intervals (error bars first,
  the owner preferred a band); one panel per outcome zoomed to
  its own range, bins under 50 matches left out; dot size by count), the scores against the closing line three ways
  de-vigged, and facts (calibration error, favourites priced 70 %+, the gap to
  the market, the quarter-Kelly bankroll -- not the return per stake, which
  can be positive while the bankroll falls: +0.7 % on stakes, bankroll 60 % on
  elo-v15.0). Data: `public/data/calibration.json`, written
  by `build_site` from a walk-forward run (`research.calibration_payload`, about
  a second).

Original prototype notes:

A possible future view where users explore the model's output in less
conventional visualisations. First candidate, built as a one-off prototype:
the **season mountain** (`experiments/season_mountain/`). The floor is the
site's position grid (team rows, places 1-16 across, bands along the top
edge); each round stacks another layer of position probabilities on top, from
a rewound pre-season report to the final table. Unlikely cells fade along the
site's `--seq` ramp (blended smoothly between the `HEAT_STOPS`) and cells under
a cut-off are dropped, so the stack narrows into the final table. Controls:
season (2015 to now), league, rows by pre-season prediction or final table,
build-up slider with play, cut-off, layer height, colour by probability or
team, full or probability-sized blocks. three.js from jsDelivr, one
self-contained page:
`python experiments/season_mountain/build.py` -> `build/season-mountain.html`
(needs `public/data` built).

Layer k is the first matchday with 8k matches played, so it is "about round
k": a postponed match counts when it was played, teams within a layer can have
games in hand, and a busy weekend can overshoot the count. Kept as is; if this
ships, label layers by matches played (or "~ round k") rather than as rounds.
Not wired into the site; it would need the per-round layers from the build
rather than its own extraction, and a lighter payload (1.2 MB for all seasons).
(Shipped since without either: the site version fetches the per-round rewound
reports it needs and caches them.)

## Pre-season view (October 2026) - shipped

Every season has a view dated the day before either division's first match
(`pipeline.preseason_date`, carried as `league.preseason` in every report):
the prediction before a ball was kicked, built by `build_site` like any other
rewound date. It is the rewind slider's first stop ("Spådom før sesongen"),
so the grid and ladder playback start from it; the hero then reads "Før
første kamp gjør modellen X til favoritt" instead of naming an alphabetical
"leader" on 0 points; and it is the season mountain's ground. No
`MODEL_VERSION` bump (no prediction changed, there is one more view), but the
pipeline source changed, so every view's stamp did: the next full build
rebuilds everything. Past seasons get the view when the `past-seasons`
workflow is rerun; until then a build without the field simply has no
pre-season stop.

## Explore: candidate visualisations - ideas

(All ten built in October 2026. Most are released; 7 and 9 are planned, see "Open
items"; three are stored on `explore/later`. See "Explore: which views stay".)

Each is buildable from data the site already ships (a report per matchday,
`careers.json`), so none needs a pipeline change unless noted. Rough order of
value for effort.

1. **Prediction scorecard across seasons.** Pre-season expected finish
   against final place for every club and season 2015-2026, one dot each, a
   y = x line, and per season the hit rate the mountain already computes. Data:
   the pre-season view and the final table per season (needs the past-seasons
   rerun for the pre-season views). Answers "how good is the model before a
   ball is kicked", which the model card only states in log loss.
2. **Race lines.** A club's chance of each race (title, Europe, promotion,
   relegation) over the season as lines, one per club in the race, from the
   pre-season stop to now. Data: the per-matchday rewound reports the mountain
   and the grid playback already fetch. The race-over-time view the grid
   playback shows frame by frame, in one picture.
3. **Luck table (points vs xPts from xG).** Actual points against the points
   each club's per-match xG would have earned on average (Poisson on
   `results[].xg`, computed in the browser), as a diverging bar per club.
   Shows who is riding finishing or goalkeeping, the thing xG form hints at.
4. **Run-in heatmap.** Clubs down, remaining fixtures across, each cell the
   club's win chance (`fixtures[].home_win / away_win`), sorted by fixture
   difficulty. Makes the Fix Diff column visible match by match.
5. **The lift between the divisions ("Heisen").** Every club's division each
   season 2015-2026 as lanes, with promotions and relegations as flows between
   them (a small Sankey or a lane chart). Data: `careers.json` seasons
   (league per season). Cheap and very Norwegian-football.
6. **Rating river / bump chart.** All clubs' Elo since 2015 on one axis (both
   divisions, as the ladder does), ranks swapping over time; hover a club to
   lift its line out. Data: `careers.json` points.
7. **Head-to-head matrix.** All-time results between every pair of clubs as a
   grid (cell = points per match for the row club), from
   `careers.head_to_head` (773 pairs). Compare Clubs shows one pair; this
   shows bogey teams across the league.
8. **Scorelines: predicted vs actual.** The league's most likely scorelines
   summed over `fixtures[].scorelines` next to how often each scoreline has
   actually happened in `results`. A calibration check readers can see.
9. **Stakes calendar.** Remaining rounds across, races down, each cell how
   much the decisive matches that round swing the race (`high_stakes`
   `swing`). Shows when a season will be decided. Small data, late-season
   only.
10. **Match-odds calibration.** A reliability diagram of pre-match odds
    against outcomes across all seasons. Needs a small export from the
    backtest (`backtest_cli`), since reports do not keep pre-match odds for
    played matches; the only idea here that touches the Python side.


## ?? Matches view; team view rows; readable charts (October 2026) - shipped

**Matches.** Next Up and Played Results are one view: a week a page on one
timeline, Prev back in time and Next forward (as on FotMob), opening on the
week of the next fixture. A part-played week shows its results and the matches
still to play under their own headings. `?view=next-up` / `?view=played` links
land on it. The freed phone-bar slot holds Ladder.

**Team view rows.** Fixtures and results are compact rows from the club's
side (date, H/A, opponent, then win/draw/loss odds or W/D/L, score, xG and
rating change) instead of the league-wide cards that repeated the club's own
name and rating each row. The decisive dot is a shared `stakeDot`.

**Charts.** Season shape colours each place by its band (the table markers'
colours, fading within a band, neutral mid-table) with a legend underneath;
the dashed edge lines and their colliding labels are gone, and month labels
skip one that would overlap. The rating history gets a phone-width viewBox
(100-point ticks, '16 labels) like the season shape. The jsdom smoke test
(`tests/season-shape.dom.js`) checks colours and legend instead of edges.

## elo-v12.2: the season simulation on NumPy (October 2026) - shipped

The Monte Carlo in `simulation.season` was ~98% of building a report (profiled:
12.8 s of 13.0 s for a rewound view under cProfile). It now runs a chunk of
1,000 runs at a time as arrays: strength shocks per run and club, outcome rolls
per run and fixture, scorelines drawn from Walker alias tables (two lookups
per draw; built for every fixture's three tables at once, padded to one width
of 36), per-club points and goals by a matrix
product with a fixture-club incidence matrix (float, so it runs on BLAS; the
integer product was half the time), one sort per run on the same packed key,
and the tallies by `bincount`. The scoring grids (`_fixtures`) are arrays too:
every fixture's Poisson grid with the Dixon-Coles correction, blend and
per-outcome tables at once (the 9x9 grid splits into the same 36 home-win, 9
draw and 36 away-win cells for every fixture, so the tables need no padding).
The season-shape snapshots skip the per-fixture
branch tallies (`tally_conditionals=False`), which only the high-stakes swings
read. `build_site` pins BLAS to one thread per worker.

Same model and same draws per run, different random stream: at 200,000 runs
against the pure-Python loop the worst of 256 cells differed by 0.34 pp
(median 0.01 pp) in Eliteserien and 0.30 pp in OBOS-ligaen, expected points by
at most 0.10, i.e. Monte Carlo noise. Hence the version bump with no model
change. Speed, on an 8-core/16-thread Ryzen AI 7 350:

| | pure Python | NumPy |
|---|---|---|
| rewound view, one process | 6.5 s | 1.0 s |
| 200,000 runs, one league | 9.5 s | 1.7 s |
| season 2025 (96 views), 16 workers | 91 s | 45 s |
| same, 8 workers | | 38 s |

The parallel gain is smaller than the single-process one because the second
hardware thread per core helped the interpreter loop and does nothing for
array code; `--jobs 8` is the better setting on this machine. With every core
busy a view costs about 2.5x what it does alone (clocks drop, memory bandwidth
is shared); recycling workers less often (25 views instead of 2) changed
nothing, so it stays. The alias tables took a quarter off a single view
(1.3 s -> 1.0 s) but not off this parallel build, for the same reason; on
fewer cores (CI) the single-view gain is what counts.

NumPy is the first dependency added under the new rule that each one is
justified where it is declared (`pyproject.toml`; see AGENTS.md).

## ?? elo-v12.1: head-to-head tiebreak; team view pass (October 2026) - shipped

**Tiebreak.** Eliteserien ranks on points, goal difference, goals scored, then
head-to-head. `model.table` broke the last tie on team name, so Bodø/Glimt led
Viking on identical lines (17-2-3, 56-20) although Viking won their meeting 5-0.
Level clubs are now ordered by a mini-table of their meetings (points, GD,
goals). The simulation's final tiebreak follows the live table's order, hence
the version bump; ratings and match odds are unchanged.

**Trend arrow.** Back to rating change (it had become xG form): the total over
the last 5 matches, steady within ±8, fast beyond ±20. Window tested on every
club-season since 2015: 5 agrees best with the table's 5-match form column
(r 0.85; 3: 0.65, 8: 0.73) and flips rise<->fall between matches 2.5% of the
time. xG form stays in the team view as its own labelled line (the signal that
looks ahead, r ~0.17).

**Team view.** League hero reduced to its pickers; an Outlook row (likeliest
finish, expected points, chance of each race >= 1%, pre-season call as one line)
replaces the Prediction card; stake lines read "Title 31% -> 35% with a win vs X
· 16% with a loss", decisive ones dated; season list has column headings and a
"now" marker; team pagers say Older/Newer and Earlier/Later. Site-wide: hero
vitals hidden on phones; Next Up legend explains the decisive dots; dots and
team-view readouts work on touch (tap raises, next tap elsewhere clears).

## ?? European places from Norway's UEFA rank (October 2026) - shipped

Audited `_ELITESERIEN_EUROPE` against every season's final table (Wikipedia
table notes). Convention: league places only; a cup spot passed down the table
(cup winner already qualified) is left out. 2016 and 2018 broke it (Rosenborg
doubles, 4th in via the cup) and are now EL 2-3, like 2015 and 2021. 2020 keeps
ECL 2-4: no cup that year.

From 2023 the places are derived, not hand-written: `_europe_by_rank(rank)`
encodes the access list in force since 2024-25 (ranks 7-12: CL 1-2, EL 3,
ECL 4; 13-15: CL 1-2, ECL 3-4; 16-50: CL 1, ECL 2-3), checked against 2023
(rank 16), 2024 (14), 2025 (11) and 2026 (14). Season S uses UEFA's ranking at
the end of the European season ending in S (`seasonYear=S` in UEFA's keyless
coefficients API), provisional until June. `refresh` stores it hourly in
`data/normalized/uefa_ranks.json` until a stored rank reaches August, then stops
asking; failures and unmodelled ranks are non-fatal (newest known rank is
used). The build stamp includes the bands, so a rank change rebuilds views.
Manual step left: when UEFA changes the access list, update `_europe_by_rank`.

## ?? Season shape: all threshold edges, short labels, per-league colours (October 2026) - shipped

The season-shape chart drew one European edge only (the lowest europe band,
so only "Conference League qualification" showed) with the full i18n band
name and the generic good/bad colours. Frontend-only (`public/app.js`,
`i18n.js`, `styles.css`; no `MODEL_VERSION` bump).

- **Every threshold now draws**: all `tone === "europe"` bands plus the
  `tone === "top"` band (CL for Eliteserien, direct Promotion for OBOS), then
  Relegation as before - same `edge = band.last` / `band.first - 1` maths and
  the same `<0.1`/`>0.9` drop rule. Handles 1-3 European bands per season
  (2026 is CL + Conference only; 2025 adds Europa). OBOS is unchanged:
  Promotion + Relegation.
- **Short line labels**: new `band.edge.CL/EL/ECL` keys - EN "CL quali" /
  "EL quali" / "ECL quali", NO "CL-kvalik" / "EL-kvalik" / "ECL-kvalik" -
  via `bandEdgeName()`; tooltips and aria keep the full `bandName`. Promotion
  and Relegation keep their (already short) full names.
- **Colours**: CL = `--outcome-good` blue, EL = orange (`#e07b1f` light /
  `#f09c3a` dark), ECL = green (`#1e8a49` light / `#4ade80` dark) as
  `--edge-*` tokens; all ≥4.5:1 as label text on the chart surface in both
  themes. `--good`/`--bad` remain for OBOS promotion/relegation.
- **Label collisions**: good-edge labels stack with a 10px min gap
  (CL/EL/ECL/Promotion order), no text measuring.

Validation: node 13/13, pytest 276, build_site 80 views.

## ?? High-stakes matches: swing-based decisive fixtures (October 2026) - shipped

For each club that genuinely contests a band (title, qualification spot, or
relegation), the report now exposes the single remaining fixture whose result
swings that club's band probability the most — the "deciding match". Shipped
across backend (`src/elitetracker/simulation/season.py`, `src/elitetracker/pipeline.py`)
and frontend (`public/app.js`, `i18n.js`, `styles.css`).

**Statistic.** For club C, remaining fixture f, target band B:
- `p_favourable` = P(C finishes inside B | C wins f) for getting-in bands
  (champion, top, europe, playoff), or P(C finishes inside B | C loses f) for
  the relegation band (where a loss brings it closer).
- `p_unfavourable` = the opposite outcome.
- **swing** = p_favourable − p_unfavourable (always positive = the favourable
  outcome helps).

Only clubs with unconditional `P(in band) ≥ 0.10` are considered contenders.
A minimum branch count of 500 runs per outcome (1% of the 50k runs) guards
against Monte Carlo noise.

**Pairing collapse.** Norwegian leagues play a double round-robin; the two legs
of a pairing carry identical points and near-identical win probability. Their
swings differ by a median of 0.015 — 70% of pairings sit within 0.02. The
higher-swing leg is chosen as the headline match; both legs' dates and IDs are
recorded.

**Threshold.** `MIN_SWING = 0.25` (25 pp), and badges only in the run-in
(`RUN_IN_ROUNDS = 10`: no entries while more than ten rounds of fixtures
remain). See "Threshold tuning" below.

**Output.** Top-level `report.high_stakes` array (sorted by swing desc) and
per-club `high_stakes_match_ids` in the table payload. Each entry carries:
`team_id`, `team`, `band_label`, `band_tone`, `band_first/last`, the chosen
`match_id` + both `leg_match_ids`, `date`, `opponent`, `home_id/away_id`,
`p_baseline`, `p_favourable`, `p_unfavourable`, `swing` (all 4dp).

**Frontend.** Three surfaces:
- **Next Up / team fixtures**: a `stake-flag` badge on the fixture card showing
  a tone dot and "Decisive for Club (Band)" — merged when multiple clubs share
  a fixture.
- **Team view**: one line per own stake — tone dot + consequence sentence
  ("Win vs X and the Title chance is 92% / Lose and it falls to 31%") + both
  leg dates.
- **Model Card**: honest explanation — "Even a large swing is only the gap
  between two simulated chances, not a guarantee; the two legs count almost the
  same, so the more decisive leg is the one named."

**Band labels.** Badges use `bandEdgeName()`: CL/EL/ECL quali, Title (for the
champion band), Relegation — never the generic "Europe".

**Relegation orientation.** The favourable outcome is a *loss*; the badge reads
"Lose vs X and the Relegation chance is 78% / Win and it falls to 31%".
Orientation is explicit in the payload: `p_favourable` is always P(inside band |
favourable outcome), with favourable = loss for `relegation` tone.

**Threshold tuning (revised October 2026).** Backtested on 2015-2025, both
leagues, 490 rewound snapshots (every other matchday from a third of the season
in, 10k runs). Ground truth per candidate: holding every other real result,
would winning 1-0 vs losing 0-1 have changed the club's band? The swing is
calibrated against that from ~0.25 up (0.34 -> 34% decisive, 0.44 -> 45%), so
the threshold is the minimum chance a badged match really decides the band.
- F1-optimal T is 0.15 (stable leave-one-season-out) but useless: ~7 badges a
  week at 19% precision against a 17% base rate.
- Before ~10 rounds remain, nothing is knowably decisive: badged next-week
  fixtures were decisive no more often than any other (lift <= 1.0x), and the
  swing ranks fixtures no better than chance (AUC ~0.5 within a week).
- With <= 5 rounds left the week's top fixture is decisive 45% vs 27%.
- Rejected: "match of the week" top-k (alive all season but noise early),
  swing relative to the club's own average (near-dead, weak), and removing the
  strength-shock confound from the conditionals (real but small: +2-3 pp
  precision, no ranking gain, costs a second simulation pass).
- Chosen: T=0.25 gated to the last 10 rounds. Run-in weeks with a badge
  72% -> 86%, precision 43% -> 38% (1.6x lift); removes the early-season badges
  (7% of weeks, 16% precision = noise).

**Next-match line.** `report.next_stakes`: per club, its next fixture (by date)
and the contended band it moves most, same entry shape as `high_stakes`, shown
all season in the team view above the decisive list (skipped below a 5 pp swing
or when the same match/band is already listed as decisive). It claims only the
two conditional chances, not decisiveness, so it needs no backtest gate.

**Tests.** 11 new pytest tests (`tests/test_high_stakes.py`): orientation
(getting-in vs relegation), pairing collapse (higher-swing leg chosen),
MIN_BAND_P filter, MIN_BRANCH guard, determinism, branch-sum invariant
(three outcome branches sum exactly to run count). All 331 Python + 25
frontend tests pass.

**Performance.** 50k runs: +27.7% live state (1.58s → 2.02s), +39.3% full
season (4.21s → 5.87s). End-to-end `build_report` +32% (13.1s → 17.4s)
because the 20 history snapshots (10k runs each) also pay the tally cost.
A skip flag for callers that don't need conditionals would recover most of
this if the "always compute" pin is revisited.

**No MODEL_VERSION bump.** The simulation's position probabilities are
byte-identical; the feature is a derived view on existing Monte Carlo runs.

**Files.** `src/elitetracker/simulation/season.py`, `src/elitetracker/pipeline.py`,
`tests/test_high_stakes.py` (new), `public/app.js`, `public/i18n.js`,
`public/styles.css`, `tests/frontend.test.js`.

## Model and simulation audit, batch 2 (November 2026) - elo-v17.0

Source: an outside read of `stakes.py`, `season.py`, `probabilities.py` and
`benchmark.py` (`elitetracker_model_simulation_audit_batch_2.md`). Every claim
was checked against the code; two were real bugs, three were fixes of
presentation or plumbing, two were left as notes.

**1. Published run-in stakes for a side's next match only (match odds change,
MAJOR).** `fixture_gaps` priced every unplayed fixture of a side with 24 played
by its date from **today's** points gaps with the matches left that date would
bring: a fixture three months out got July's gap against October's `r`. The
backtest and the simulation always used the table before the match's date, so
the published numbers were a third quantity nothing had measured. Now a fixture
is priced only when it is both sides' next match (no unplayed fixture of either
dated before it), where today's table is the table before its date and
`season_gaps`' arithmetic applies; later fixtures keep the plain odds until they
come up. The simulation (each run's own table) is untouched. The backtest is
unchanged, so no new scores: a deliberate fix to what is published, not a model
term. Rejected for now: averaging the stakes-adjusted odds over the runs (the
audit's option B) -- a run-averaged price nothing has measured, and plumbing from
the simulation into the fixture payload for the same number on the next round.
Effect on the real data (Eliteserien and OBOS-ligaen 2026 rewound to 20 Sep and
11 Oct, 50,000 runs): 38 of 72, 42 of 65, 39 of 56 and 29 of 41 published
fixtures change, the largest move in any outcome 2.8, 2.8, 4.1 and 4.4 pp.

**2. The simulation's last tiebreak was inverted (MINOR).** Clubs level on
simulated points, goal difference and goals scored were separated by today's
table index, but the descending sort gave the *lower-placed* club the win;
`public/season-sim.js` and the scenario copy (`scenario.tableLevelIndex`) say the
other way, and elo-v12.1 meant it so (today's table carries the head-to-head
tiebreak). One term: `count - 1 - club_index`. A random permutation was
rejected: it contradicts that copy and the table's head-to-head. Effect, same
seed: no club's finishing chance moves more than 0.08 pp, expected points not at
all (a three-way tie on points, goal difference and goals scored is rare).

**3. `conditionals` is `fixtures x 3 x 2 x clubs`, not `x clubs x clubs`.** A
fixture only ever tallied its own two clubs, so 14 of 16 club slices were zero.
The axis is now the side (0 home, 1 away): 8x fewer cells to `bincount` and
`tolist()` at 16 clubs. `high_stakes` and `next_stakes` are deep-equal before and
after on all four rewound builds above (built with the tiebreak held at the old
rule, so the tally change is isolated). The audit's alternative, a "Rival Watch" view of the matches
that move *other* clubs' chances, was then built beside it (item 3b below)
rather than instead of it.

**3b. Rival Watch (`rival_watch`).** Tallying every club's position per
fixture is what the old tensor did and what 3 removed, so this tallies the
chance of each *band* instead, for all clubs, as one matrix product a chunk of
the runs' outcome indicators with their band indicators
(`simulate_season(rival_bands=...)`, `SeasonProjection.rivals`): a 50,000-run
Eliteserien build stays at 18 s (it was 17 s). `_rival_watch` lists, per club, up
to three matches between *other* clubs that move a band it has at least 10 %
of by at least 3 pp (`MIN_RIVAL_SWING`, a judgement, not a fitted value;
smaller than the decisive matches' 25 pp since no decisiveness is claimed): the
result that helps it, the one that hurts it, and its chance after each, the drop
read the other way round. The team view's forecast tab shows them as "Other
matches that matter", both languages, each drawn with the decisive matches' track
(the club's chance of the race after the match's home win, draw and away win, in the odds
bars' blue, grey and red, with the same legend and tick for where it stands now). For the clubs playing, the band tally
equals the position tally summed over the band, a test. Eliteserien 2026 at 11
Oct: 33 entries for 11 clubs, 12 KB. Output field only, finishing odds
unchanged, so no version number.

**4. What if and xPts.** `expected_points` stays the median (the owner's
call, elo-v16.1); the report now also carries `mean_points` (1 decimal). The
what-if page added a difference of *means* to the median; it now starts from the
mean and shows it with a decimal, with a line in its note that the points are
the average over the runs and Tabell's xPts the median. (First tried as whole
points: at zero locks the rounded mean then differed from Tabell's median for
2-6 of 16 clubs on the four rewound builds, the contradiction the audit set out
to remove, hence the decimal and the note.) Tabell keeps the median and shows
the mean in the xPts cell's tooltip. Reports from before the field fall back to
the median. The audit's second point, the what-if bands omitting play-offs, is already stated on the page
("Play-offs are left out", `whatif.note`) and the browser simulation has none,
so the bands stay the places.

**5. Fixture cards name the terms that moved the odds.** The fixtures payload
carries `surface_elo` and `stakes_elo` (Elo points for the home side, absent
when under half a point), shown as muted tags on the Matches cards in both
languages. Presentation only.

**6. `benchmark.py`.** An exact folded name now beats a substring hit, and
several hits warn (`Odd` sits inside `Hødd`; either in the file used to drop both).
Rebuilt on today's football-data CSV into scratch paths: the 2,816 stored joins
are all there with identical prices (32 newer matches on top, 1 unmatched).
The market average is no single tradable price, and it is 243 of the 2,848
joined matches (8.5 %; Pinnacle 2,605, Bet365 none; 211 of the 2,816 stored, and
Pinnacle prices 91.8 % of the 2,400 matches Kelly scores), too many to wave away:
`build_odds` now records the book of each join (`data/odds_closing_books.json`,
written here for the 2,816 stored ones from that rebuild; the stored odds and
prices are unchanged) and the Kelly sentence on the Accuracy card states the
Pinnacle share of the matches priced once `research` has put it in the payload.
`kelly()` is not restricted to Pinnacle: that would cut the sample by a tenth
and change the published bankroll for a purity the disclosure already covers.
`kelly()` also returns `flat_roi` (one unit on each bet), shown beside the
compounded figures. Neither number is in the served payload until the next
`research` run.

**7a. Strength shock in the goal margins: bounded, not shipped.** The shock moves
win odds but the scoreline is drawn from the baseline table, so margins are a
little under-dispersed; that matters only where goal difference breaks a tie on
points. Upper bound on what it could move: the same seed with the goal-difference
and goals-scored tiebreaks removed altogether (ties go to today's table) moves
the finishing chances by 0.47-0.55 pp on average per club and place and by
6.0-8.0 pp at most (Eliteserien and OBOS-ligaen 2026 at 20 Sep and 11 Oct). A
variance correction is a fraction of that, there is no ground truth to calibrate
it on (no history of simulated against realised goal difference), and a
hand-made margin tilt would be a free parameter fitted to nothing. Not built; a
baseline for a re-test if goal-difference calibration is ever measured.

**7b. 70 %+ favourites: where the compression sits.** Walk-forward 2016+, both
divisions, matches where a side is priced at 70 % or more (predicted -> realised):
Elo alone, home 75.9 % -> 78.0 % (n 359) and away 73.9 % -> 67.9 % (n 28), pooled
75.8 % -> 77.3 %; the shipped blend, home 76.4 % -> 79.7 % (n 315) and away
75.8 % -> 79.5 % (n 39), pooled 76.3 % -> 79.7 % (+3.3 pp, about 1.6 standard
errors). Elo's own curve is within noise (+1.5 pp, 0.7 se); the gap is wider after
the blend, so the compression, if real, enters with the goals model (its grid or
the blend weight `blend_gamma`), not with the Elo scale or the draw curve. Not
distinguishable further without a fit; no change made.

**Not rerun.** `data/model_versions.json` (every version on the same matches)
needs the release commit, so it is run at release, as the notes above say; the
backtest is unchanged, so elo-v17.0 should repeat elo-v16.1's scores.

**Model card and model page.** The model card (the hero's settings grid) gains
three rows (stakes on published odds: next match of both sides; the simulation's
tie order; expected points: median of the runs). `model.html` is brought to
elo-v17.0 (it still said v16.0) with: stakes on published fixtures for a side's
next match only and the match-card tags (section 8), the simulation's tie order
and the median xPts (9), Rival Watch beside the decisive matches (10) and the
closing price's book (11), in both languages; `model.js`'s `PAGE_VERSION` is
v17.0, and the version-history strings exist for v16.1 and v17.0 for when
`data/model_versions.json` is rerun at release.

**Open, to investigate later: the strength shock in the goal margins (7.1).**
Not built, on purpose: the model has no statement of how a club's per-run shock
should change its goal rates (it moves win odds only), and nothing to fit one
on. What a test would need: a history of simulated against realised goal
difference to calibrate the margins on (the season-shape history snapshots keep
only finishing chances), then a candidate (for instance scoreline weights tilted
by the run's shock, constrained to leave the outcome odds exactly as they are)
scored on that. Baseline for the re-test: the whole goal-difference tiebreak
moves finishing chances 0.5 pp on average, 6-8 pp at most (7a). 7b is the other
open diagnostic: the 70 %+ favourite gap (+3.3 pp, 1.6 se) sits after the
blend, so look at the goals grid and `blend_gamma`.

**Deferred.** The shipped payloads (`flat_roi`, `pinnacle_share`) wait for a
`research` run.

## Engine, play-offs and payload audit, batch 3 (November 2026) - elo-v17.0

Source: `elitetracker_engine_play_offs_payload_audit_batch_3.md`. The version stays
elo-v17.0 (nothing is released); what moves published numbers is folded into its row.

**4. The 70 %+ favourites, re-tested (nothing ships).** `experiments/improvements/
favourites_batch3.py` and `recalibration.py`, elo-v17.0, both divisions 2016+
(4,800 matches), shipped odds log loss 0.99490; priced 70 %+ is 354 matches, 76.3 %
priced, 79.7 % won. Paired against the shipped odds (change in log loss, t; walk-forward
2018+ picks the value on the seasons before):

| candidate | fixed value, best | walk-forward 2018+ | >= 70 % bin |
|---|---|---|---|
| `spread` 1.00-1.30 (the audit's grid cap) | 1.15: -0.00013 (t -0.84), 1.20: -0.00013 (t -0.42), 1.30: +0.00025 | +0.00013 (t +0.53), picks 1.00-1.20 | 392 at 76.6 %, won 79.1 % (1.15) |
| `blend_gamma` 0-0.40 | 0.05: -0.00000; 0.40: +0.00012 | +0.00000, picks 0 / 0.05 | unchanged |
| Davidson draw model (nu 0.6-0.8, theta scale 0.9-1.2) | worse at every setting: +0.00039 (nu 0.7, scale 1.2, t +2.32) to +0.00154 | +0.00048 (t +1.70), second half t +2.33 | 305 at 76.1 %, won 80.0 % |
| temperature (`recalibration.py`) | picks 0.99-1.06 | +0.00003 (t +0.11) | 391 at 76.6 %, won 78.8 % |
| favourite stretch 70 %+, lookup table, isotonic | -0.00020 (t -0.95); +0.00071..+0.00159; +0.01079 | | |

The spread's old cap is not binding: its optimum is flat from 1.10 to 1.25 (the 1.15-1.20
gain is -0.00013 with t below 1), and it was swept to 1.20 before (1.10-1.15 wanted, `spread`
+0.00036 in 1.11). Davidson's draw layer is worse everywhere. Nothing clears the ship bar
(out of sample, both halves); the +3.3 pp gap stays as 7b describes it.

**5. `inputs_digest` scoped to the season.** Reports of 2016 and 2018 built from a root
holding only the files up to 2018 are identical to the full-root ones but for
`league.seasons` and `league.current_season`, so a season's digest now leaves out later
seasons' matches and xG and stamps the seasons on offer instead: a 2026 weekend no longer
restamps 2015-2025.

**6. `era_config`, `rerate_payload`.** `era_config(season, base)` returned the fixed
`MODERN_CONFIG` from 2022 and so dropped a setting changed on `base` (`build_site
--regression`); it is now `base` with the modern K and xG weight (the defaults give
`MODERN_CONFIG` exactly; an explicit `modern` still wins). `rerate_payload` seats a club
missing from the careers at the ladder floor, as the rating replay does.

**7.1 The average club's rates.** `rates_against_average` took the division's mean
defence and not its mean finishing or keeping, so the average side's scoring and
conceding rates did not match. Both means are in now (display only: the table's attack and
defence columns and the attack trend, the odds untouched). League-average goals scored /
conceded, Eliteserien 2026: 1.644 / 1.472 -> 1.525 / 1.517; OBOS-ligaen 1.923 / 1.911 ->
1.923 / 1.926 (the rest is the exponential of a mean).

**7.2 The tier-below side in the survival tie.** Simulated against the record (the 2026
simulation; 2015-2025 results from the play-off files below): OBOS-ligaen's 14th loses 33.9 %
of the time, 6 of 11 did (P(6 or more) 0.13 at 33.9 %); Eliteserien's 14th goes down in 36.8 %,
5 of 11 did (P 0.38). Both inside binomial noise: no change.

**7.3 `table_from_matches`.** A call takes 0.12 ms, so the three repeats in `build_report`
read one `live_table` and nothing else changes (no speed claimed).

**7.4 Extra time at the second leg's host.** Not changed: the leg order is not constant
(2015 final: Jerv at home first and Start second; 2018 relegation play-off: KFUM at home
first, Aasane second; 2022 and 2024: OBOS-ligaen's 14th at home first), so there is no
rule to encode; the tie keeps the neutral average.

**3 and 7.2's data. Finished seasons' play-offs as they went.** `data/normalized/
playoff_outcomes.json` (2015-2025): who won OBOS-ligaen's bracket, whether it beat
Eliteserien's 14th, and whether each 14th went down. Five seasons (2017, 2019, 2021, 2023,
2025) are read off the next season's membership, the six where Eliteserien's 14th stayed
up (2015, 2016, 2018, 2020, 2022, 2024) have their bracket winner from the season's English
Wikipedia articles (Jerv, Jerv, Aalesund, Sogndal, Kongsvinger, Moss; the 2022 and 2024
Eliteserien finals' own pages do not exist, but the winner is whoever is not in Eliteserien
next season); every flag is checked against the membership (`tests/test_playoffs.py`).
A view of a finished season with every match played takes these as 1 or 0 instead of
simulating them (a rewound view of the same season is simulated again); 2026 is not in
the file.

**2. One play-off tie, played the same in both divisions.** OBOS-ligaen's promotion final
and Eliteserien's survival tie were two draws of the same tie (different pairing order and
random numbers), and each report re-simulated the other division. Now each division is
simulated once per view (the other's report reuses it, `share`), its runs are kept
(`keep_runs`), and the play-offs are played over them: the bracket on stream [seed, 1], the
inter-division tie on its own stream [seed, 3] with the OBOS-ligaen club at home first in
both views, OBOS-ligaen's survival tie on [seed, 4]. Eliteserien's play-off relegations
and OBOS-ligaen's play-off promotions are then the same runs and add up to the same number:
2026 live 0.3676 and 0.3676 (before 0.3632 and 0.3625; 2019 mid-season 0.4914 and 0.4905,
now 0.4937 and 0.4937). Position probabilities, everything but the play-off columns, are
unchanged on 2026 (live and 11 Oct), 2019 and 2016 (the old bracket format); the play-off
columns move by at most 0.55 pp (new random streams). Timing, both leagues, 2026 live: 29.2
s against 28.5 s before: the audit's "2x faster" does not hold (the simulation is a small
part of a view, and the other division's simulation was already the cheaper one without
its tallies); the gain is consistency.

**1. Payloads.** `xgot` is out of the results (nothing read it; the what-if page has its
own in `rerate`). The head-to-head meetings left `careers.json` for a file of their own,
`h2h.json`, in compact rows with the club names as indexes, fetched when Compare first asks:
`careers.json` 1,129,086 -> 339,183 bytes (-70 %), `h2h.json` 261,473 (793,416 as objects). Not
done: `rerate` (22.8 and 18.8 KB) and `history` (39.3 and 38.7 KB) in every rewound report, about 40 % of each league's
report. `rerate` is read synchronously by the what-if page and `history` by many views from the
rewound report itself (a rewound view's snapshots are by round, not the live ones), so
splitting them needs asynchronous loading and a browser check this pass did not have.

**Fixed: What if did not show 100 % for a club whose finish the locks settle.** Reproduced
in Node with the page's own code (`whatIfRows` over `season-sim.js`'s two runs, the 2026
Eliteserien report, Bodø/Glimt winning every match they have left and Viking losing theirs): the
locked run has Bodø/Glimt champion in 50,000 of 50,000 runs, the page showed 99.26 %. The cause
was the one suspected: a club's chance after a lock is the published chance plus the difference
between the locked and the as-played run, and the published chances and the browser's
as-played run are two different simulations (the browser's leave out the run-in stakes and the
play-offs and use their own random stream: 77.5 % of runs against 76.8 % published), so what the
published figures held in places the lock rules out stayed behind after the floor at 0 and the
renormalisation. `shiftedChances` now takes what a lock decides from the locked run: a place
every locked run gives the club (that the as-played run did not already) is its finish for sure
(100 %, the rest 0), and a place the as-played run gave it and the locked run never does is out;
the shift stands everywhere else. The same case now reads 100.00 %; with nothing locked the
published chances still come back untouched. Two tests (`tests/frontend.test.js`).

**The model page.** The match-by-match figure prices a pair that is a published next
match with its table stakes (`stakes_elo`, and the goals tilt `tiltForStakes`, held to the
Python model by a golden case) so its odds are the published ones, and says whether the
published odds carry stakes. The other figures read the report and need no change; the
version-history chart (`data/model_versions.json`) is unchanged: elo-v16.1 and elo-v17.0
leave the backtest's odds alone (v17.0 changes only what is published for later fixtures and
the play-off columns), so by the chart's own rule they are not scored, and its rerun
waits for the release commit as above.


## 🧪 Shocks, rebounds and a Markov chain over results (November 2026) - nothing to ship, one small lead parked

The owner's theory: after a match a club far above or below what the model expected
there is a chance it bounces back harder (or fades), a Markov chain over such "states"
could say how, and the same shape holds across seasons (Brann, Viking, Lillestrøm: a
bad year, a promotion, a good year after). Tested as a signal first, then as a model
change. Everything is scored against the shipped elo-v18.0 blend's own pre-match odds
(5,255 scored matches 2016+, 3,815 walk-forward from 2019, 384 club-seasons). A positive
next-match residual after a state means the model under-reacts to that state, negative
means it over-reacts. Scripts: `experiments/improvements/markov_*.py` (common pieces in
`markov_common.py`; local files only, no `src` edits, no version bump). Prior art, kept as
the baseline: EWMA form and the autocorrelation damper (elo-v3), residual xG form
(+0.0086 / +0.015, t +4.0 / +7.0), attack/defence trend and Elo trend (walk-forward
-0.00005, t -0.1), all in "Momentum, re-tested on the xG-era model".

**Signals** (each signed so that positive is better than expected): points residual and its
standardised form, goal difference, goals for, goals against, xG, xGA, xGD, xG points
against the model's expected points, "luck" (result points above xG points), finishing
(goals above xG), keeping (xGA above goals conceded), and, per club-season, mean points
residual, mean xGD residual, table-place percentile and its change from the season before,
division moves (relegated, promoted, promoted as a top-two side, a bounce back), and the
share of the last four seasons in Eliteserien.

| step | what | result |
|---|---|---|
| 1. state -> next match | 12 signals x 4 targets (points, goal difference, xGD, xG points) x lags 1-3 x five quantile states (<5 %, 5-30, 30-70, 70-95, >95 %) plus a piecewise slope with tails past 1.5 sd, cluster t by club-season | no coherent pattern: signs flip between lags and targets. The largest single cells are the worst-5 % states at lag 1 (after a bottom-5 % xG-points match the next match's points residual -0.194, t -2.6; gone at lags 2 and 3) among more than a thousand cells (bins and tail slopes) |
| 2. fitted tilt sweep | prediction-time tilt on the blend (home minus away of a club's state features, fitted on the seasons before, 2019+ scored); 363 feature sets (linear, tails, state flags, two shocks in a row, rebound after a shock, 2/3/5-match means and tails, EWMA 0.2-0.7) x 11 signals x ridge 1 and 100 = 726 configs | best log loss -0.00072 out of sample (best t -2.36); 23 % of configs below zero, mean +0.00029; worst +0.0029 (t +4.6, finishing). **Permutation null**: the same sweep on 40 shuffles of the state features among clubs in a season gives a best-of-726 of t -2.18 on average (min -2.65), and 30 % of shuffles beat the real best. Indistinguishable from selection |
| 3. Markov chain test | 11 signals x 3 or 5 states x lags 1-3, transition table against independence, 1,000 shuffles within each club-season and side | 66 tests: p < 0.05 in 4 (3.3 by chance), p < 0.01 in 1 (xGD, 5 states, lag 1, p 0.010: bottom state repeats less than chance, 0.183 against 0.200). A first version (shuffle within club-season only) gave p 0.002 for the points z at lag 2; that was home/away alternation (two matches apart are mostly the same side) and is gone with a side-matched null |
| 4a. shock-sized Elo step | step x (1 + a) where \|scored - expected\| > c; a -0.75..+2.0, c 0.25-0.9, 42 cells | best -0.00012 (t -0.36), 33 % of cells below zero; walk-forward picks +0.00102 (t +2.14), worse than shipped; a < 0 is worse (+0.0011, t +1.9) |
| 4b. shock-sized goals-model step | the same on the goals model's surprise in goals (all, up only, down only), a -0.6..+2.0, c 0.5-1.8 goals, 72 cells, identity checked | best -0.00016 (t -0.37), 7 % of cells below zero; walk-forward picks +0.00043 (t +0.90), xG matches +0.00069 |
| 5. across seasons | next season's mean points residual on this season's, 292 consecutive pairs, cluster by club | all -0.016 per sd (t -1.25), same division -0.007 (t -0.62), changed division -0.046 (t -1.29), xGD residual -0.029 (t -1.12), place change -0.020 (t -1.24), "a bad year" tail -0.027 (t -2.13), "a big year" -0.014 (t -0.94), relegated flag +0.019 (t +1.55), ES share of last four seasons +0.007 (t +0.48) |
| 6. season-level tilt | 12 club-season features (and five sets of them) x ridge 1, 30, 300 = 57 configs, walk-forward 2019+ | best log loss -0.00058 (t -1.49, both halves -0.00058 / -0.00057; relegated x last season's residual), best t -2.37 (the same feature, ridge 300); "a bad year" (residual below -0.15 a match) -0.00036 (t -1.34, halves -0.00015 / -0.00058); most others within +-0.0001; 39 % below zero. **Permutation null** (40 shuffles of whole club-season feature vectors among clubs of the same season, the same 57 configs): best t averages -1.02 (min -1.78), 0 of 40 reach -2.37; best log loss averages -0.00022, 1 of 40 reaches -0.00058. The fitted sign is a rebound: a club with a bad year (or relegated after one) does better than the blend (beta -0.64 on "bad year", -0.77 on relegated x last residual, all seasons). Survives its null, small: see step 9 |
| 7. within a season | first-half residual against second-half, 384 club-seasons | points +0.030 (t +0.64), xGD -0.147 (t -1.72): no persistence, if anything a little reversal |
| 9. the rebound as a model change | after the offseason pull, a club's last season (points residual a match against the blend, known when the season starts) lifts its Elo rating (10-150 points per 1.0 of residual) and its goals-model attack and defence (0.03-0.45 log goals), for a bad year (threshold 0, 0.1, 0.2, 0.3 a match), both directions (a good year fades), linear, relegated only, promoted only, Eliteserien only, OBOS-ligaen only; Elo alone, goals model alone, both; 231 cells, identity at 0 checked | 84 % of the 231 cells are below zero on 2016+ (92 % in the compact 8-spec family the null uses, against 35 % on average in the shuffles, max 77 % in 14; the cells are heavily correlated, the same feature at seven sizes, and the bad-year forms lift ratings on net, so this is a description, not extra evidence). Best in sample, log loss -0.00054 (t -1.4; Elo alone -0.00035 t -1.58, goals model alone -0.00054, both -0.00053 t -1.10; both models, a bad year past 0.1 a match, Elo 100 and goals model 0.3: Brier -0.00046, RPS -0.00018, halves t -0.48 / -1.23). **Walk-forward** (each season's value picked from earlier seasons; the pick settles on "a bad year past 0.1, 100 points, 0.3" from 2024): all families -0.00025 (t -0.51); both models, all clubs -0.00035 (t -0.83), Brier -0.00030 (t -1.02), RPS -0.00014 (t -0.97), halves t -0.53 / -0.67; xG matches only -0.00013 (t -0.30). **Null** (14 shuffles of the residual table among clubs of a season, a compact 8-spec family): best log loss -0.00020 on average (min -0.00044), t -1.3 on average (min -2.23); 0 of 14 reach the real -0.00054 / t -2.40 (p about 0.07 at best from 14 shuffles) |
| 10. the existing relegation knobs, re-tuned | the rebound's likeliest home: elo-v15.0's `relegated_regression` (Elo and goals model, 0.2-1.0) and Elo's `relegated_value_pull` (0-150), 320 cells, identity at the shipped 0.5 / 75 / 0.5 checked | 42 % of cells below zero. Best in sample (Elo 0.2 / 150, goals model 0.2): log loss -0.00034 (t -0.99), Brier -0.00029, RPS -0.00014, halves t -0.79 / -0.59; the optimum sat on the grid's edge (0.2 and 150), so the grid was widened (below). Walk-forward, one model at a time: log loss -0.00022 (t -1.01), Brier t -0.96, RPS -0.00009 (t -1.27), halves t -0.99 / -0.35 (the pick is the goals model's 0.2 in 2020-2022, Elo's 0.2 / 150 after); whole grid -0.00019 (t -0.55), halves -0.99 / +0.42. **On the xG matches 2019+ it is nothing**: -0.00004 (t -0.18) one model at a time, +0.00016 (t +0.49) whole grid; the gain is in the matches without xG. **Widened** (Elo and goals model \`relegated_regression\` 0-0.5, \`relegated_value_pull\` 75-300, 180 cells): 95 % of cells below zero, a plateau at about -0.00038 (t -1.0 to -1.2) for regression 0-0.1 and pull 150-200 (goals model 0.3-0.5); **walk-forward over it loses**: +0.00026 (t +0.49), Brier +0.00017, RPS +0.00005, halves t +0.35 / +0.35 (Eliteserien +0.00009, OBOS-ligaen +0.00043, xG matches +0.00033), the pick wandering between (0.0, 200, 0.5), (0.0, 300, 0.5), (0.2, 300, 0.5) and (0.0, 75, 0.0). For elo-v15.0's own numbers see "Clubs changing division placed by their own squad value" (-0.00047, t -2.43, 2016+). The rebound term on top of the best re-tuned setting still adds, walk-forward -0.00027 (t -0.98), Brier t -1.12, RPS t -1.13, halves t -0.87 / -0.48, xG matches -0.00009 (t -0.33): the term is not the knob in disguise |
| 11. replace, not add (`markov_j_replace.py`) | the rebound term in place of the overlapping offseason machinery: each removal scored alone, then with the term (4 forms x 5 sizes), walk-forward over the term, all against the shipped blend, 2019+ | **No relegation special-casing** (elo-v15.0's two knobs): alone +0.00046 (t +2.32, 2016+); with the term -0.00004 (t -0.07): parity. **Weaker offseason regression** (0.94 / 0.85): alone +0.00043 (t +2.16); with the term +0.00002 (t +0.04): parity. **No squad-value pull**: alone +0.00283 (t +3.70); with the term +0.00173 (t +2.08): worse, the term cannot stand in. **No regression at all**: alone +0.00171 (t +2.60); with the term +0.00173 (t +1.91): worse. **All three removed**: alone +0.00227 (t +3.71); with the term +0.00150 (t +2.16): worse. For reference, the term added on top of everything shipped: -0.00046 (t -1.15), Brier t -1.32, RPS t -1.29 |
| 8. shock by division | season odds (RPS and log loss of the place, as `season_check.py`), shock sd 0.10-0.40 per division, 2016-2025 | Eliteserien wants 0.25 (RPS -0.00030, t -1.8), OBOS-ligaen 0.20-0.25 (-0.00019, t -0.6): the opposite of "a wider shock for the division with more persistent spread". Per-division walk-forward -0.00008 (t -0.45); one shared walk-forward pick -0.00030 (t -1.90), log loss -0.0033 (t -1.19), Eliteserien's per-division pick is 0.25 from 2020; the shared pick is 0.20 until 2023 and 0.25 in 2024 and 2025 |

**The bounce-back clubs.** 24 clubs came down into OBOS-ligaen (2016-2025) and 24 came up.
Against the blend's odds, which already carry the squad-value placement of elo-v15.0:

| cohort | points residual per match |
|---|---|
| relegated, first OBOS season (n 24) | +0.060 (t +1.21) |
| promoted, first Eliteserien season (n 24) | +0.040 (t +0.75) |
| 13 clubs down, up and back (2016-2025): their OBOS year | +0.180 (t +4.42): selection, they were promoted because they did well |
| the same 13 back in Eliteserien | +0.029 (se 0.057, t +0.51); promoted as a top-two side (11): +0.047 |
| relegated and kept down: their first OBOS season, the year they failed to go up (8) | -0.123 (t -2.24): the other side of the same selection |
| the same 8, their second OBOS season | -0.048 (se 0.122, t -0.39) |

The three named clubs each did beat the model the season they came back, Viking 2019
+0.24, Lillestrøm 2021 +0.24, Brann 2023 +0.30 per match (Brann 2023: 61 points against 51.9
expected, second), but the other ten returners average -0.04 (range -0.41 to +0.15):
the remembered cases are the hits. Lillestrøm also came back again in 2026 (+0.12 over 26
matches, xGD -0.34 a match: the process was not there). The persistent part of a
club-season's mean residual (the spread beyond match sampling) is small: sd 0.05 points a
match for Eliteserien clubs staying up, 0.10 for OBOS-ligaen clubs staying, 0.14 for
promoted and 0.10 for relegated clubs, but those last two come from 24 club-seasons each
and their spread differs from Eliteserien's by about one standard error.

**Verdict.** Match to match there is no state-dependent rebound or fade that the model has not
already absorbed: the ratings take a result's information within one match (K 30 with the xG
margin) and the next match carries no systematic remainder, for any of the signals, at any
lag, for big shocks or all, over or under (steps 1-4 against a permutation null; the strength
shock in the match step, 4a/4b, is worse than shipped walk-forward). Within a season nothing
persists beyond a constant per run (step 7), and a division- or cohort-specific strength shock
has no support (step 8), so the simulation's shock stays 0.20 for every club.

**One lead, between seasons, and it points the way the owner's theory does.** After a bad
season (a points residual below about -0.1 a match against the blend, relegated clubs
especially) a club does a little better than its offseason rating says the next season;
after a good one nothing reliable. It is one signal measured twice (steps 6 and 9 use the same
residuals on the same matches), and it beat its permutation null both times (0 of 40 shuffles reach
the real t in step 6, 0 of 14 in step 9, so p is about 0.07 by the second alone). It is small: walk-forward -0.00035
log loss (t -0.83), Brier t -1.02, RPS t -0.97, both halves negative, against the owner's
relaxed bar for a cheap one-knob change (out of sample negative on log loss and RPS, same sign
in both halves, t about -1 or better, value shrunk) it is just short on t, and it adds a
term (last season's residual, carried through the replay) so the |t| >= 2 bar applies:
**not shipped, no `MODEL_VERSION` change**. It would be a MAJOR bump (it moves ratings and
match odds). Replacing instead of adding (step 11) shows it is largely the same information as machinery the model has: the term recovers exactly what removing the relegation special-casing, or weakening the general offseason regression, costs (back to parity with shipped, -0.00004 and +0.00002), and it cannot stand in for the squad-value pull or for regression altogether. So the gain it shows when added (-0.0005) is mostly the existing offseason pulls being a little too uniform across clubs, not a new source, and as a swap it is a tie that costs a carried residual per club. The existing relegation knobs do not
explain it on their own (step 10: the term still adds on top of the re-tuned setting). They have a small
in-sample gain of their own (-0.00038 on a plateau, `relegated_regression` 0-0.3 and Elo's
`relegated_value_pull` 150-200), but walk-forward it is unstable and loses on the wider grid
(+0.00026, t +0.49) and is nothing on the xG matches, so the knobs stay at elo-v15.0's.
Next step, if wanted: re-run steps 9 and 10 once 2026 is final (one more season for the
walk-forward); the rebound term is the only thing here with a consistent sign.

**Caveats.** The sweeps are many, so every claim is against the permutation null above, not
a single t. Power: a real effect of 0.0007 log loss on the 3,815 scored matches shows at t
of about 2; smaller is not excluded. Season-level samples are 24 clubs a cohort, 13 for the
full cycle. Signals depend on xG only where it exists (Eliteserien 2020+, OBOS-ligaen 2023+;
2,595 matches).


## 🧪 A club's own "home level": big clubs rebound (November 2026) - a signal, not shippable

The owner's idea: most clubs belong somewhere; big clubs (Rosenborg) turn a bad spell around, clubs
that cannot sustain a peak have nothing to bring them back. Prior art, the baseline: the offseason
pull toward each club's own EWMA level instead of the division mean was -0.0002 (t -1.8) in the
elo-v12 era and nothing on elo-v14.0 (Elo +0.00005, goals model +0.00016 walk-forward;
"The offseason pull toward each club's own level, re-tested on elo-v14.0 - rejected again",
`own_level.py`). That version was symmetric, reset a club's level when it changed division (so it
could not see a division comeback) and had no big-club asymmetry. Tested here:
`markov_k_anchor.py` (signal), `markov_l_anchor_model.py` (model change). Anchor = EWMA (memory 0.5,
0.7, 0.85) of the club's earlier end-of-season ratings on the one cross-division Elo ladder, seeded from
the 2014 ladder, no reset on a change of division, the last season excluded; gap = last end rating
minus anchor (negative = below where it belongs); level = anchor minus the division's mean anchor
(how big a club it is).

| step | what | result |
|---|---|---|
| 1. tilt on the blend's odds, walk-forward 2019+ | 3 memories x 7 feature sets (gap; gap below / above; level; gap and level; the four-way split; below-gap x level) x ridge 1, 30 = 42 configs | 17 % of configs below zero: **only the one the idea predicts** (below-anchor x level): -0.00040 log loss (t -1.14), Brier -0.00026, RPS -0.00012, halves -0.00024 / -0.00055, xG matches -0.00045 (t -0.96); the same cell at memory 0.7 and 0.85: -0.00039, -0.00035. Gap alone, above-anchor, level alone, the symmetric forms: 0 (+0.00006 to +0.00054). Fitted beta -0.138 on below-gap x level: a club below its anchor does better than the blend, more the bigger the club. **Permutation null** (40 shuffles of whole club-season vectors among clubs of a season and division, the same 42 configs): best log loss averages +0.00001 (min -0.00051), best t +0.09 (min -1.17); 1 of 40 is at least as good as the real best (p about 0.03) |
| 2. model change, on top of shipped (A) | after the pull, Elo + g x (-gap/100) x (level/100) for gap < 0, the goals model's attack and defence the same, anchors from the variant's own Elo replay; g 10-70 points / 0.02-0.15 log goals, memory 0.5 / 0.7, identity at 0 checked | 80 % of cells below zero; in sample -0.00049 (t -1.17, halves t -0.32 / -1.20); walk-forward -0.00028 (t -0.58), Brier t -0.57, RPS t -0.59, xG matches -0.00025 (t -0.53), all of it in OBOS-ligaen (-0.00056, t -0.63; Eliteserien 0.00000) |
| 3. in place of the relegation special-casing (B) | elo-v15.0's two knobs removed (cost alone +0.00046, t +2.32), the anchor term in their place | -0.00008 (t -0.13): parity, as the step-9 term was (-0.00004) |
| 4. against and with the step-9 rebound term | the same walk-forward form | step 9 alone -0.00061 (t -1.28), the anchor alone -0.00028 (t -0.58), **together -0.00049 (t -0.81)**: not additive, the anchor adds nothing the last-season residual does not carry |

Named clubs (memory 0.7, gap in rating points, then that season's points residual a match against the
blend). Rosenborg fits, after a negative gap: 2020 (-24) +0.12, 2021 (-35) -0.10, 2022 (-52) +0.15,
2024 (-90) +0.28, 2026 (-56) +0.31; after a positive gap: 2023 (+11) -0.17, 2025 (+31) -0.20. Misses,
big clubs that did not rebound: Molde 2025 (-27) -0.27 and 2026 (-107) -0.02, Odd 2025 in OBOS-ligaen
(-135) -0.26; Stromsgodset 2019 (-88) -0.20 and 2020 (-70) -0.30 (a once-big club with no way back, as the
idea says), then 2026 in OBOS-ligaen (-107) +0.17. Brann 2023 (+77) +0.30 and Lillestrom 2025 in
OBOS-ligaen (-100) +0.58 are rebounds from the cohort table; Brann 2026 (+73) -0.22.

**Verdict.** The theory's shape is supported where it was tested head on: a below-anchor gap alone
does nothing, the same gap times how big the club is does, and it survives its null (p about 0.03) and the
xG matches. It is the same information as the step 9 rebound ("a bad year, then better than the blend")
seen through bigness: they overlap (not additive), the anchor is the weaker of the two as a model change
(-0.00028 against -0.00061 walk-forward), and like it, it can stand in for the relegation special-casing
at parity but not beat it. Not shipped; no `MODEL_VERSION` change. Not done: a per-club rebound
history as the "belongs" measure (12 seasons a club is too short to separate a club's own tendency from
noise; the level stands in for it), and anchors from squad value history (the value pull already
takes that, and removing it costs +0.0028). A MAJOR bump if ever shipped; re-run steps 1-4 of this section
and steps 9-11 of the one above once 2026 is final.

### The anchor from a deeper history (standings back to 1963) - no better than the 2014 seed

The owner's point: Rosenborg has been the biggest club for forty years, and an anchor seeded from the 2014
ladder cannot know it. Source: Wikipedia's rendered season pages (one API request a page, the repo's
manual backfill rules; `fetch_wikipedia_standings.py`, `parse_wikipedia_standings.py`,
`data/history_standings.json`; top tier 1963-2015, second tier 1991-2015, 78 pages; the identity gate
reproduces the repo's 2014 and 2015 tables, 77 of 78 rows, the one a Lillestrom point deduction;
Rosenborg's 23 titles to 2015 and Viking's 7 reproduce). There are no matches before 2015, only
tables, so the anchor is built from one ladder for every season: score = 1 - rank / (N1 + N2 + 16),
rank = place in the top tier, N1 + place in the second tier, or a floor rank for a club in neither (the
floor is informative); 2016+ from the matches. EWMA memory 0.8 / 0.9 / 0.95 over every season to the
one before the last; gap and level as above; the same 7 feature sets x ridge 1, 30 (42 configs), the same
walk-forward 2019+ and 40-shuffle null (`markov_m_history.py`).

| | best config | null |
|---|---|---|
| anchor from the 2014 Elo ladder (above) | below-gap x level: -0.00040 (t -1.14), halves -0.00024 / -0.00055, xG -0.00045 | 1 of 40 as good (p about 0.03) |
| anchor from standings back to 1963 | below-gap x level, memory 0.95: -0.00055 (t -1.01), Brier -0.00043, RPS -0.00020, halves -0.00060 / -0.00050, xG -0.00041 (t -0.59); memory 0.9 -0.00033 with halves -0.00096 / +0.00031; memory 0.8, gap alone (both signs) -0.00049 (t -0.74); 29 % of configs below zero | best of 42 averages -0.00007 on 40 shuffles (min -0.00076); 7 % of shuffles at least as good on log loss, 10 % on t: **weaker than the comparator** |

Without a club (its matches out of the fit and the score; memory 0.95, below-gap x level): Rosenborg out
-0.00046 (t -0.82), Start -0.00046, Lillestrom -0.00032, Molde -0.00066 (t -1.05), Brann -0.00045, Sogndal
-0.00066, Rosenborg and Start -0.00037: no single club carries it, Rosenborg least of all. Rosenborg's
score stays 0.92-0.98 until 2022 and its level is +2.0 to +2.7 (x10) throughout; its gap is negative from
2020 (-0.2, -0.4, -0.6, -0.1, -1.3, -0.2, -0.8), the years it was below its own history.

**Verdict.** A deeper history makes the feature better informed (the level now sees forty years) but
not the test stronger: the scored seasons are still 2019 onward and the number of rebound events is the
same. The best log loss moves from -0.00040 to -0.00055 but the null gets worse (p 0.03 -> 0.07-0.10), the
benefit depends on the longest memory, and the fitted effect is small (beta -0.038 against -0.138). By the
agreed order, a model change is only built if the deeper history beats the 2014-seeded anchor and its null;
it does not, so none was built. Nothing shipped, no `MODEL_VERSION` change. What the longer source is good
for: it is on disk (`data/history_standings.json`), so the next idea about long-run strength (a club's
all-time level as a prior for a newly promoted club, say) can start from it without another fetch.

### Clubs that change division, from their long-run level (`markov_n_promoted.py`)

The one new idea from the history file: a prior for a club's first season after a move from its all-time
level (ladder score back to 1963, EWMA memory 0.9, 0.95, minus the division's mean, through last season).
Club-season points residual a match against the blend, first season after the move, 2016-2025:

| group | n | mean residual | per sd of level | note |
|---|---|---|---|---|
| promoted OBOS-ligaen -> Eliteserien | 24 | +0.040 | -0.006 (cluster t -0.12) | nothing: the high-level ones (Brann +0.56, Viking +0.24, Lillestrom +0.24, Valerenga +0.08) and the low-level ones (Kristiansund +0.26, Ranheim +0.37, Fredrikstad +0.33; Mjondalen -0.15, KFUM -0.01, Bryne -0.09) scatter alike |
| relegated Eliteserien -> OBOS-ligaen | 24 | +0.060 | **+0.091** (corr +0.38) | the bigger the club, the better it does in OBOS-ligaen than the blend says; **permutation p 0.062** (20,000 shuffles of the level among the 24; the cluster t of 4.3 over 16 clubs is too generous); leave one club out +0.069 to +0.106; memory 0.8 / 0.95 +0.088 / +0.095 |
| up from outside the two divisions | 24 | +0.019 | +0.061 (t +1.70) | |
| clubs that did not move | 248 | | -0.008 (corr -0.04) | the level says nothing for them |

Walk-forward tilt, 16 configs (level x mover flag; promoted, relegated, both, all movers; memory 0.9 / 0.95;
ridge 1, 30), 2019+: relegated x level -0.00051 log loss (t -1.03), Brier -0.00029, RPS -0.00016, halves
-0.00069 / -0.00032 (memory 0.9), -0.00050 at 0.95; both groups together -0.00027 (t -0.53); promoted alone
+0.00031 at worst; 75 % of configs below zero. Null (40 shuffles of the level among club-seasons of the same
kind over all seasons): best of 16 averages -0.00023 (min -0.00081); 10 % of shuffles as good on log loss,
5 % on t.

**Verdict.** Promoted clubs: nothing, so no prior from all-time level (the squad value placement and the plain
mean already do what the data allow). Relegated clubs: the same direction as every other lead in this
section (big clubs hold up better than the blend after a bad spell), at p about 0.06 on 24 club-seasons, and the
shipped relegation placement (half the distance, squad value, elo-v15.0) does not use club history. It is
the third angle on one signal, not independent of steps 6, 9 and 11 above. Not shipped. The test to run
when a season is added (2026 relegations, 2027): the relegated club's level on one frozen definition
(memory 0.9), residual in its first OBOS-ligaen season; 2026's relegated clubs (Odds Ballklubb and the
others from 2025) are the first out-of-sample cases, and with 3 a year the result takes years.

### Frozen checks, defined 23 November 2026 (`frozen_checks.py`), first numbers

What the section's recommendation came to: no model change, and three checks whose definitions are fixed now
so a later season can be run against them without retuning (the file's docstring is the pre-registration;
`markov_history_common.py` holds the shared ladder and level code). A: relegated clubs' first OBOS-ligaen
season, long-run level (memory 0.9) against the club-season residual, hypothesis slope above zero. B: the
step-9 term at one setting (100 Elo points, 0.3 log goals per 1.0 of residual past 0.1), scored against the
shipped blend, hypothesis log loss, Brier and RPS all below zero. C (by hand, once Eliteserien 2026 is final):
`season_check.py` at `--sd 0.20` and `0.25` and `season_sd_oos.py`, the shock stays 0.20 unless 0.25 is better
on both measures. Rerun: `.venv/Scripts/python -X utf8 experiments/improvements/frozen_checks.py CACHE FIRST`
(CACHE = the `rows.npz` cache `markov_common.build` writes; any path works), append the numbers here.

First run, on 2026 (OBOS-ligaen finished, Eliteserien 215 of 240 played on 22 November; 2026 was already
in the walk-forwards above, so it is not clean; 2027 will be):

| check | 2026 | before (2016-2025) |
|---|---|---|
| A. relegated, level vs residual | 3 clubs: Stromsgodset (level +3.17) +0.17, Haugesund (+1.01) +0.46, Bryne (+0.02) -0.16; mean +0.158; the order of the level matches the order of the residual for two of three, n too small for a slope | slope +0.091 per sd (n 24); pooled with 2026 +0.077 (n 27) |
| B. step-9 term, frozen | 455 matches: log loss -0.00084 (t -0.62), Brier -0.00083 (t -0.86), RPS -0.00035 (t -0.76), halves t -0.72 / +0.29 | in sample -0.00053 (t -1.10), Brier t -1.34, RPS t -1.11 |
| C. strength shock | waits for the last three Eliteserien rounds | 0.25 against 0.20: RPS -0.00030 (t -1.90) walk-forward |

Same sign and about the same size in 2026 for B, which proves nothing yet (3 clubs for A, 455 matches
for B, both partly seen); the point of the file is that 2027 can be checked without a new sweep.

## 🧪 A pairing's own goal tendency in the goals model (2026-12-04) - rejected; one lead on totals

The idea: some pairings usually see many goals and some few, so the grid's expected total
could lean toward what the two clubs' earlier meetings produced. Tested on elo-v19.0
(`experiments/improvements/pairing_goals.py`, output in `out/pairing_goals.txt`; harness identity
0.0). Prediction only: both rates scaled by exp(d), so the ratings learn as shipped and the
home/away split stays as it is. With the split fixed, the exact-score log loss moves exactly as the
total-goals one does, so it is not reported separately. Main form: d = log((G + s) / (E + s)) over
the pair's earlier meetings, with G the goals scored and E the grid's expected total before each
match. This is a Gamma-Poisson posterior with prior strength s goals. 2016+, n 5,264 (4,731 with an
earlier meeting, 1,684 with 8 or more).

**No persistence beyond the model.** Correlation between a pairing's earlier residual (goals minus
expected) and the next meeting's: -0.016 (1+ meetings), -0.027 (4+), -0.015 (8+), all inside 2 SE.
Pairings in the top third of earlier residual (+0.66 goals a match) score -0.04 against the grid
next time; the bottom third (-0.68) score +0.03.

| variant (s = 80, the mildest) | total goals LL (t) | O/U 2.5 LL (t) | 1X2 blend LL (t) | walk-forward pick |
|---|---|---|---|---|
| unordered pair | +0.00306 (+3.31) | +0.00185 (+2.54) | +0.00006 (+0.36) | never (base every season) |
| half-life 3 y | +0.00171 (+2.73) | +0.00092 (+1.87) | -0.00004 (-0.37) | never |
| last 5 y only | +0.00294 (+3.33) | +0.00166 (+2.42) | -0.00005 (-0.31) | never |
| same home side | +0.00117 (+1.57) | +0.00075 (+1.30) | +0.00001 (+0.06) | never |
| xG of the meetings, not goals | +0.00038 (+0.96) | +0.00003 (+0.09) | -0.00001 (-0.11) | never |

Smaller s is worse at every step: unordered s = 5 gives total +0.0526 (t +11.6). Nothing is picked
out of sample on any goal score.

**The literal form**, pulling the expected total toward the pair's raw goals per meeting with weight
a·n/(n+4), looks helpful (a 0.1: total -0.00116, t -3.30; halves +0.34/-4.57). The control shows
why. The same pull toward the **league's** goals per match over the last 365 days does better:
-0.00185 (t -8.75, both halves). The pair's own average is worse than the league's (+0.00069,
t +2.14). Any gain comes from pulling toward a typical total, not from the pairing.

**Lead (tested below): the grid's totals are too spread.** Pulling every match's expected
total toward the league mean (weight a, home/away split kept) improves totals in both leagues and
both halves:

| a | total LL (t) | O/U 2.5 LL (t) | 1X2 blend LL (t) |
|---|---|---|---|
| 0.25 | -0.00663 (-7.52) | -0.00413 (-5.95) | |
| 0.5 | -0.00930 (-5.31) | -0.00596 (-4.35) | +0.00050 (+1.71) |
| 0.75 | -0.00795 (-3.02) | -0.00547 (-2.69) | +0.00094 (+2.17) |

Walk-forward with a picked from {0.1, 0.25, 0.5}: total -0.01083 (t -4.74, halves -3.42/-3.39). The
spread of the grid's expected total (sd 0.51 goals) is wider than the data supports. The likely
source is `ADConfig.spread` 1.10, which de-shrinks both sides for the 1X2. The same pull costs the
1X2 a little, since it moves the draw. A fix would therefore shrink the total and leave the outcome
odds alone. It would matter for the scoreline grid, the expected goals shown and Predict's
scorelines, not for the published odds. `MODEL_VERSION` unchanged (nothing shipped).

### The total's own spread, tested (2026-12-04, `experiments/improvements/spread_split.py`)

Each side's rating sum splits into S = (home_side + away_side)/2 (how many goals) and D = (home_side -
away_side)/2 (who scores them). The shipped model stretches both by `spread` 1.10. Here S takes its
own `spread_s` and D keeps 1.10, so log lam = base + home + spread_s·S + 1.10·D and log mu = base +
spread_s·S - 1.10·D. Prediction only: a replay through `rates_hook` matches the re-pricing to 9e-16.
Shipped calibration by quintile of expected total (2016+): 2.49 -> 2.84 scored, 2.80 -> 2.88,
3.00 -> 3.03, 3.24 -> 3.30, 3.85 -> 3.39. High totals are over-called and low ones under-called.

| spread_s | total LL (t; halves) | O/U 2.5 (t) | exact score (t) | 1X2 LL (t) | 1X2 Brier | 1X2 RPS |
|---|---|---|---|---|---|---|
| 0.5 | -0.00793 (-3.55; -0.88/-3.95) | -0.00580 (-3.27) | -0.00794 (-3.55) | +0.00048 (+1.22) | +0.00021 | -0.00000 |
| 0.7 | -0.00827 (-5.53; -2.20/-5.43) | -0.00564 (-4.78) | -0.00828 (-5.53) | +0.00023 (+0.89) | +0.00009 | -0.00001 |
| 0.8 | -0.00731 (-6.50; -2.84/-6.15) | -0.00489 (-5.52) | -0.00731 (-6.50) | +0.00014 (+0.72) | +0.00004 | -0.00002 |
| 0.9 | -0.00560 (-7.45; -3.48/-6.86) | -0.00369 (-6.25) | -0.00561 (-7.46) | +0.00007 (+0.55) | +0.00002 | -0.00001 |
| 1.0 | -0.00316 (-8.39; -4.10/-7.56) | -0.00206 (-6.96) | -0.00317 (-8.40) | +0.00003 (+0.38) | +0.00000 | -0.00001 |

Walk-forward (picked on total-goals LL from prior seasons: 0.8, 0.8, 0.7, 0.7, 0.6, 0.7, 0.7, 0.6),
2019+, n 3,824: total -0.01048 (t -5.60, halves -5.12/-3.41), O/U -0.00735 (t -5.02), exact -0.01049
(t -5.60). The 1X2 blend is level: LL +0.00022 (t +0.69), Brier +0.00009, RPS -0.00001.

Both leagues gain at 0.8: Eliteserien total -0.0074 (t -4.6), OBOS-ligaen -0.0060 (t -4.2). At 0.8
the quintiles read 2.68 -> 2.83 up to 3.72 -> 3.43, with sd(E) 0.51 -> 0.39.

Scored as published (the grid scaled per outcome to the odds, `conditional_scorelines`), the gain is
the same whether the odds come from the new grid (coupled) or stay the shipped ones (decoupled, 1X2
identical to the bit). At 0.8: coupled total -0.00699 (t -6.30), decoupled -0.00667 (t -6.20).
Decoupled walk-forward: total -0.00962 (t -5.36), exact -0.01053 (t -5.74).

Variants not better: shrinking only S's deviation from the division's own level (walk-forward total
-0.01050, t -4.16, with a worse 1X2 at +0.00079, t +1.87); re-tuning D's spread at the same time
(1.0 or 1.3 hurt the 1X2; 1.2 is level).

Finer sweep (0.05 steps): the in-sample optimum is flat between 0.60 and 0.70 (total -0.00848 at 0.60,
-0.00847 at 0.65). Walk-forward picks 0.80, 0.80, 0.75, 0.70, 0.65, 0.65, 0.65, 0.65, and the gain is
the 0.1 grid's (total -0.01056, t -5.73). Held fixed over 2019+: 0.7 -0.01069, 0.8 -0.00919.
Per season, 0.8 is better in 10 of 11 (2018 +0.0001). By season the best value runs from 0.50 to 0.95.

A Poisson fit of goals on log expected total gives a slope of 1 when calibrated. Shipped: 0.51 (se
0.05); at 0.8: 0.69. The slope is the same in both leagues (0.48 / 0.53), with and without a
newcomer to the division (0.53 / 0.50), and is not worse late in the season (both sides with 8+
matches: 0.53). The over-spread is global, not early-season rating noise, so a global knob fits.

Verdict: the goals forecasts (total, over/under, exact score) clearly gain from a one-knob change.
Coupled, the 1X2 log loss is worse at every value (walk-forward +0.00022, t +0.69), so coupled fails
the cheap-change rule on the published odds. Decoupled (odds bit-identical, `spread_s` only in the
scoreline grid) passes on its own scores. The advisor's call (2026-12-04): decoupled at 0.8, if the
second rate pair goes through one shared function in a few lines; otherwise hold.

**Implemented as elo-v19.1 (2026-12-04, decoupled, `total_spread` 0.80).** `attack_defence.scoreline_rates`
is the one shared function. `pricing.match_odds` blends the odds from the `spread` grid and returns the
scoreline grid as `Priced.grid`; `simulation.season._fixtures` draws scorelines from that grid. The
browser ports follow (`compare.js` `scoreGrid`, with `forOdds` for `blendOdds`; `model.js`
`scorelineRates`). The report carries `attack_defence.total_spread`; older reports without it keep
the single grid. Checked through the production path (`walk_forward` + `match_odds`, 2016+, n
5,264): odds identical on every match; as published, total goals -0.00667 (t -6.20), over/under 2.5
-0.00438 (t -5.45), exact score -0.00732 (t -6.66). That is the experiment's decoupled 0.8 to the
digit.

## 🧪 Rivalry as a signal for results (2026-12-04) - no signal, rejected

The 0-1 rivalry ratings set for the referee cards' derby term (`experiments/improvements/rivalries.py`)
were tested against goals and outcomes (`experiments/improvements/rivalry_signal.py`, output in
`out/rivalry_signal.txt`). Baseline: the published blend and the elo-v19.1 scoreline grid scaled to the
odds. 2016+: 435 matches with a rated pair (409 in Eliteserien), 126 rated 0.7 or more. The earlier
derby test by distance (Rank 8, under 35 km) was rejected too, at +0.00001 walk-forward.

Observed minus predicted, by band (±2 SE):

| rivalry | n | goals | home win | draw | favourite's points |
|---|---|---|---|---|---|
| none | 4,829 | -0.05 ± 0.05 | +0.010 ± 0.014 | +0.001 ± 0.012 | +0.03 ± 0.04 |
| 0.3-0.5 | 273 | +0.02 ± 0.20 | -0.013 ± 0.056 | +0.030 ± 0.053 | +0.09 ± 0.15 |
| 0.6-0.75 | 68 | -0.25 ± 0.41 | +0.036 ± 0.113 | -0.031 ± 0.093 | -0.15 ± 0.30 |
| 0.8-1.0 | 94 | -0.15 ± 0.35 | +0.013 ± 0.100 | -0.024 ± 0.084 | +0.09 ± 0.27 |

Slopes per unit of rivalry over all matches: goals -0.10 (t -0.65), home win -0.015 (t -0.38), draw
+0.007 (t +0.20), favourite's points +0.007 (t +0.07). Derbies are neither calmer, more even, nor
higher-scoring than the model already says. The home side does not lose its edge, and the underdog
does no better.

One-knob variants, scored on the rated matches and picked walk-forward (2019+, n 327):

| family | best in-sample (t) | walk-forward |
|---|---|---|
| goals: both scoreline rates × e^(g·r) | g -0.05: total -0.00115 (-0.52) | total +0.00622 (+1.26) |
| home damper: home × e^(-c·r), away × e^(c·r) | c -0.1: LL +0.00081 (+0.35) | LL +0.00115 (+0.61) |
| draw lift: draw × e^(d·r) | d 0.1: LL -0.00002 (-0.02) | LL +0.00277 (+1.25) |
| tempering toward even: p^(1 - k·r) | k -0.1: LL +0.00004 (+0.04) | LL +0.00238 (+1.01) |

Every walk-forward is worse than the shipped model. One cell stands out: in the 0.8-1.0 derbies, xG
runs 0.44 below the expected total (±0.28, n 58). The goals scored do not follow it (-0.15 ± 0.35), and
it is one cell of about 25 read, so it is noted, not pursued. Rivalry stays in the referee cards only.
`MODEL_VERSION` unchanged.

## 🎮 Predict, the prediction game (2026-11-23): shipped (`1385be3`), no model change

`docs/predict.md` has what exists; `docs/predict-plan.md` the reasoning. `MODEL_VERSION` is
unchanged (no model or published odds change): the crowd does not touch any published number, and there is no crowd term in
`pricing.py`. What is built is the data collection and its shadow computation (`model/crowd.py`,
stage 1: the precision-weighted mean of each player's deviation from the locked model odds, shrunk
toward zero; `TAU`, `R0`, `Q` are untuned placeholders, and the signal is 0 below 30 players).
**Nothing has been tested against results yet**: there are no players. The plan's stage 1 test
(walk-forward, model vs model + crowd on RPS, Brier and log loss with `backtest.paired`, both
halves, both divisions) is due after about ten rounds of a live season and is logged here
whatever it shows; adopting it would be a MAJOR bump and has to clear the small-upgrade bar.

### Predict audit — fixes implemented (2026-11-24)

Full findings and line references are in `docs/predict-audit.md`. `MODEL_VERSION` remains unchanged (no model or published odds change). Merged to `main` in `1385be3`, rules and indexes deployed, and `predict.yml` is syncing live. Verified: the Python suite (523 passed on a clean copy of the tracked and untracked files; the emulator and browser tests skip without the emulators), the node tests, the rules, end-to-end, sync and browser tests against the Firebase emulators (`tests/test_predict_browser.py` drives the page in Chromium), the main site's More menu and sheet link to `/predict/` at 360 and 1280 px, and `experiments/mobile-audit/check.py` over all five `/predict/` views at 360, 375, 390, 430 and 1280 px (0 findings).

#### P0 — Fix before launch (`predict` -> `main`)
- [x] `resetLocal({ keepSession })` keeps the session (under the project's own key) after a Google sign-in, and clears every in-memory field.
- [x] `flushSave` drops slots that have locked (`splitDraft`), and a `live` or `partial` round flushes its open drafts too.
- [x] Mini-league boards: the job finds leagues joined since its last run with one collection-group query on `members.joined` (marker `meta/sync.joins`) and builds only those boards; the created invite code stays on screen with a copy-link button.
- [x] A "Sign in with Google" button on the signed-out Me tab (`signInBlock`).
- [x] A case-only nickname change is one merge of `nick`: no new claim, no new `nickAt`, and the 30-day guard is skipped. (The page also used a stale `profile` in its handler: fixed.)
- [x] Calibration reads the same settled rows as the playing-style analysis (one load, one cache); the `predict.cal.*` cache is gone.
- [x] Collapsing Fine-tune is only visual; "Reset to 1.0×" is a button.
- [x] Deleting an account re-renders; `CREDENTIAL_TOO_OLD_LOGIN_AGAIN` is its own error (`reauth`): the data request is already in, so this device signs out and says what is left to do.
- [x] `ensureAccount` shares one in-flight sign-up; `S.profile.club` is updated on save.
- [x] The nickname filter matches the long words anywhere and the short ones (`hore`, `cunt`, `pikk`, `nazi`, `fitte`, `faen`) only as a whole word, in Python and JS, with shared vectors for Thore, Håkon_Thore, Scunthorpe, Hore_99, h0re, h_o_r_e, Pikkolo and Nazir.

#### P1 — Backend reliability, scoring & quota hardening
- [x] `SNAPSHOT_AHEAD` is 48 h; the latest published odds are kept until kick-off (the file is rewritten only when they change), and `locked_odds.json` is saved before the Firestore commit. If the live `report.json` cannot be read the job uses `public/data/report.json` from the checkout and warns (a match with no odds is unscorable for good).
- [x] A shadow crowd snapshot in the last hour before kick-off (`data/predict/shadow.json`, one entry read of the round per run in that window), kept apart from the final aggregate in `crowd.json`. Costs one extra collection-group read of a round's entries per distinct kick-off.
- [x] ~~Streaks per division~~ Removed in November 2026: a freeze every fifth round was arbitrary, and the leaderboard weighs points and accuracy. `settled` stays in `meta/rounds` for the round list.
- [x] `meta/rounds` carries each round's distinct kick-offs (`ks`), so a round with a gap (one match played early or put off) is `partial` ("Matches left"), not `live`. `currentRoundIndex` lands on the round with the earliest kick-off still ahead (a match on now first, the lower round on a tie), so a round with one match put off for weeks does not hold the page while the next round is days away; without `ks` (an older index) it is the first round not over.
- [x] `client.list()` follows `nextPageToken` (20 pages at most); history and calibration share one loader.
- [x] Reports are `reports/{nickKey}_{uid}` (the rules check the id, so a repeat is an update and is refused: the page says "already reported"); `users/{uid}.leagues` lists a player's mini-leagues and `purge_user` deletes only those memberships; drafts are keyed by `uid` and move to the account when it is made; `crowd.json` percentages round by the largest remainder and add to 100.0; `predict_sync` also runs the season before (`publish=False`) when the job has played it, so its last rounds and its table game are not skipped at the rollover; `beatShare` is exact up to 101 players and one function in the page.
- [x] `personvern.html`: the 24-month paragraph now says what the job does (game data deleted; the Firebase Authentication record is not removed by the sweep, only when the player deletes from the game or asks), and that mini-league members see a name that is off the public lists. The two `[CHECK]` comments are resolved with notes: the Google script is added only in the button's click handler (checked in the code), and 13 is Norway's age for consent to an information society service (§ 5, GDPR art. 8); neither is legal advice and the owner can still change the wording. The sweep still does not delete Auth records (needs an Auth admin role on `predict-sync`; not granted): see "Optional IAM" in `docs/predict.md`.

#### P2 — UI, UX & accessibility improvements
- [x] **Match cards & recap:** Clear pick; a finger on an untouched card needs a sideways drag before it counts as a pick (a mouse click still does); a compact H/D/A line on every card; a round picker; Enter or Space confirms 37/26/37; the recap uses the round's real size, shows the round's accuracy and the best call in the share text; separate waiting texts for no update yet, fewer than five players and no median. "Share as picture" draws a square recap card on a canvas of its own (not `share.js`, which needs `app.js`'s helpers) and hands it to the share sheet as a file, or downloads it.
- [x] **Table game:** the scored result and `boards/tables_{key}` are shown once the season is over; while it runs, "your table against the table now" from `meta/standings` (one small public document the job keeps current); order drafts persist; focus stays on the arrow pressed; a closed game says "you did not enter" or shows your saved order.
- [x] **Boards & mini-leagues:** sortable columns (`aria-sort`), "Jump to my row", every column reachable on a phone (the table scrolls sideways), the right empty copy, a note that the rank counts the Model and the Average, a confirmed report button with a 44 px target, mini-leagues on the profile (follow a sign-in), copy invite link and `?join=CODE`, Leave, a season picker (four seasons) and a board for every round the job has scored (`round_{season}_{league}_{n}`).
- [x] **Side panel, Me & polish:** the side panel's extras are a `<details>` (a tap on a phone, open on a wide screen); Sign out for Google accounts; calibration with axes, ticks and a tap/hover reading; a season filter in the playing-style analysis and a tip that refreshes when more matches settle; Predict in the main site's More menu and sheet; a theme toggle; the language is written to `users/{uid}.locale`; English percentages without a space; duplicate CSS rules merged.

#### P3 — QA & CI
- [x] `experiments/mobile-audit/check.py` covers `/predict/` (tip, table, boards, me, how) with Firestore answered from a small fixture, so no real project is touched; phone targets are 44 px.
- [x] `.github/workflows/predict-tests.yml` runs the rules, the end-to-end loop and the browser test against the emulators, then the rest of the suite and the node tests; the case for `firebase-tools` and Java is written in the file.

## 🧑‍⚖️ Referee tracker & walk-forward test (2026-11-25)

Added polite referee, card, and foul extraction from FotMob's `matchDetails` payload (`sources/fotmob.py`, piggybacked at 0 extra HTTP requests in `refresh` and exposed via the manual opt-in `research referees` CLI), `/data/referees.json` (actual vs pre-match model expected points, cards, fouls), and the Explore "Referees" + Team-view "Referees" views.

**Backfill & walk-forward model test — rejected for `elo-v18.0` (`experiments/improvements/referees.py`):**
Backfilled Eliteserien 2020–2026: **1,593 of 1,656** played matches with referee and fouls (63 without; 42 unique referees, median 29.0 / max 133 matches; 573 `(referee, club)` pairs, median 4.0 / max 25; 1,450 `(referee, home, away)` triples, median 1.0 / max 4). Evaluated walk-forward (`shift_in_update=False`) against the `elo-v18.0` shipped blend on `n=1,593` (`es16`, OOS 2021+ `n=1,416`):

| variant | in-sample best LL (t) | halves t | OOS 2021+ LL (t) | verdict |
|---|---|---|---|---|
| Referee home-advantage tilt (`prior` 15–60, `scale` 20–80) | +0.00002 to +0.00020 (+3.52 to +3.88) | +3.36/+1.92 | +0.00000 (0.00, all `base`) | Rejected — hurts in every cell |
| Referee × club independent (`prior` 10–50, `scale` 20–100) | −0.00021 to −0.00001 (−1.46 to −1.66) | +0.84/−2.53 | −0.00002 (−0.16, halves +1.04/−1.20) | Rejected — flips sign between halves, OOS indistinguishable from noise |
| Referee × club × opponent (`prior` 5–30, `scale` 20–100) | −0.00000 (−0.10 to −0.22) | +0.69/−0.55 | +0.00002 (+0.59, halves +0.65/+0.26) | Rejected — median 1 match per triple, worse OOS |

`MODEL_VERSION` remains `elo-v18.0`.

### Referee bias in decisions, not results (2026-12-02)

Re-test of the referee question on the referee's own decisions (cards, fouls) rather than results
(`experiments/improvements/referee_bias.py`, `referee_bias_controls.py`; Eliteserien 2020–2026, 1,599
matches with referee and fouls; p-values from 2,000 within-season referee shuffles).

| Hypothesis | Result |
|---|---|
| H1 league-wide: away sides carded more for the same fouls | **Yes.** Fouls equal (11.0 a side a match), cards home 1.48, away 1.76; cards per foul +0.026 away (z 6.2). Every season positive (2020–2026; six of seven z > 2), 18 of 19 referees with 15+ matches (binomial p < 0.0001). |
| H1 controlled: Poisson regression of a side's cards on log fouls, away, underdog (xP gap), overdispersion-corrected | **Away +10 % cards (rate ratio 1.10, z 3.1)** for the same fouls and strength; **underdog +10 % per xP of gap (z 6.9)**. Part of the raw gap is strength (when the away side is the favourite the home side gets slightly more cards per foul, −0.016, z −1.8). |
| H2 per-referee home bias in cards (away−home gap differs between referees) | No (p 0.72) |
| H3 per-referee home bias in results (rating change vs expected) | No (p 0.88); agrees with the walk-forward rejection above |
| H4 per-referee favourite bias in cards per foul | No (p 0.70) |
| H5 referee × club card bias (Poisson deviance vs club rate × referee rate) | No (p 0.999) |

Reading: a referee bias exists and is measurable, but it is **systematic**, shared by nearly all referees:
away sides, and weaker sides, are carded more per foul. No individual referee is detectably more biased
than his colleagues, and no referee-club pairing beats chance. The away effect survives controlling for
strength and is within club (each club plays home and away), so it is not a club's style; the 2020 season
with empty stands still shows it (+0.028, z 2.9), so crowd pressure is not the whole story. Game state
(trailing sides fouling cynically) is not in the data and may explain part of the underdog effect. Not a
model change (cards are not a model input); a display candidate: the referee card and the Dommere tool
could show the league-wide away tilt as context.

**Re-test 2026-12-06: referee × club in decisions, three measures** (`experiments/improvements/referee_club_bias_v2.py`;
1,604 matches, 3,196 sides, every measure walk-forward by day; for the referee pages). Fixed before running:
A the club's cards minus its expected cards (the shipped expected-cards model, which already holds club,
opponent, venue, strength, derby and the referee's own rate); B the club's cards minus its fouls × the
referee's own cards per foul × the away tilt; C the club's share of the match's fouls minus its usual share.
Judged on persistence, against a null that shuffles referees among the matches of the same ISO week (500
runs; H5's within-season shuffle ignored who was working when).

| Measure | Pairings 5+ | Spread that is chance | Spread vs null | Year split r (2020–23 vs 2024–26, 72 pairings) | Walk-forward r (t) |
|---|---|---|---|---|---|
| A card residual | 271 | 100 % (τ 0) | below the null, p 0.98 | −0.14 (null +0.02, p 0.93) | −0.028 (t −1.27, p 0.94) |
| B cards per foul | 271 | 100 % (τ 0) | below the null, p 0.99 | −0.06 (null +0.06, p 0.89) | −0.012 (t −0.55, p 0.95) |
| C foul share | 271 | 84 % (τ 0.016) | p 0.14 | −0.13 (null −0.07, p 0.67) | +0.033 (t +1.46, p 0.14) |

Against the old numbers (H5 p 0.999, split-half r +0.05 / +0.13, walk-forward t +0.6 to +1.07): the same
answer on decisions. Cards per foul is as steady as it looks, but per referee, not per pairing: once the
referee's own rate and the club's are in, what is left between pairings is no larger than chance (A and B
spread a little less than the shuffles, as H5 did). Foul share keeps a trace (τ 0.016, 1.6 points of share)
that neither the year split nor the null backs. **No pairing measure ships as a finding.** The referee pages
show the card residual per club as a funnel against its Poisson band, with the share of chance stated, and
name no pairing as biased.

**Re-test 2026-12-06: referee × club in results** (`experiments/improvements/referee_results_bias.py`; 1,604
matches, 3,208 sides; the same week-shuffle null, 500 runs). Re-run because the week null is new (the
log-loss test above and H3 had weaker nulls), penalties per side are now in the data, and a structural
hypothesis needs one coefficient instead of 573 free pairings. Fixed before running, all three reported:
R1 points minus the model's pre-match expected points; R2 what the whistle decided (penalties taken for
minus against and the opponent's reds minus the side's own, valued in points by one fit over every side,
+0.44 a penalty and +0.50 an opponent's red, minus the same expected walk-forward from both clubs' and the
referee's own rates; 2,990 sides); R3 the club's fouls committed (z) × the referee's card rate (z) against
R1, predicted negative. Bar: p < 0.05/3 against the null, and for R1/R2 holding in both year split and
walk-forward.

| Measure | Spread that is chance | Spread vs null | Year split r (null mean, p) | Walk-forward r, t (p) |
|---|---|---|---|---|
| R1 points vs expected | 84 % (τ 0.18 points) | p 0.028 | +0.158 on 72 pairings (−0.002, p 0.062) | +0.025, t +1.12 (p 0.118) |
| R2 whistle decisions | 100 % (τ 0) | p 0.83 | +0.101 on 67 (−0.007, p 0.20) | −0.006, t −0.25 (p 0.56) |
| R3 physical × strict | – | – | – | r −0.011, t −0.60 (one-sided p 0.28) |

Power (R1, ±δ points a match planted on 5 % of the 179 pairings with 8+ matches, 40 plants each; detected
= both year split and walk-forward past the null's 98.3 % point): δ 0.2 and 0.3 never, 0.5 12 %, 0.75 52 %,
1.0 92 %. Against the old numbers (LL OOS t −0.16, halves +1.04/−1.20; H3 p 0.88; split-half r +0.05/+0.13,
walk-forward t +0.6 to +1.07): R1 now leans the same way in all three checks, but none passes the bar, so
**a trace, not a finding**; R2, what a referee controls directly, is pure chance, and the style
interaction is nothing. The data could only have shown large pairing effects (about ¾ point a match).
Across the 23 referee pages 27 club pairings sit outside the 95 % band where chance gives about 19 (24 once
each club's own level against the model is taken out).

Added on the owner's request after the fixed three had run: **R4 rating change minus expected rating change**
(rows 17/18, the referee tool's old measure). 93 % of the pairing spread is chance (τ 0.88 rating points,
σ 9.34 a side), spread vs null p 0.24, year split r +0.100 on 72 pairings (null +0.004, p 0.19), walk-forward
r +0.037, t +1.66 (p 0.050): the same trace as R1, not a finding. **Mean, not median** (the owner's
suggestion was the median, to stop favourites outperforming against weak sides; the data says the
reverse). By the side's pre-match expected points, the mean of change minus expected is −0.34 / +0.33 /
−0.32 / +0.25 / −0.25 / +0.33 from big underdog to big favourite, about zero in every bucket, since the
expected change is itself a mean. The median is −3.31 / −1.26 / −1.62 / +1.51 / +1.70 / +3.24, and the share
above zero 32 % to 68 %: a favourite usually gains a little and now and then loses a lot, so its typical
match is positive. A median would build in the strength bias the measure exists to remove.

Shown on the referee pages as "Resultatene", on the owner's call between the two: points against expected
points (mean per match), since readers need no explanation of points and it keeps a little more of the
spread than rating change (84 % chance against 93 %; neither passes). Won-drawn-lost in the tooltip and the
raw table, the band from the spread of a side's points against expected over the league (1.22), the noise
sentence first, the mean-not-median reason in a note, no pairing named. Across the 23 pages 27 pairings sit
outside the 95 % band where chance gives 19.4 (rating change would put 18 there). Found on the way: the penalty backfill read
the extras file's side 0 as home, where side 1 is (its goals match the home score in 1,123 of 1,153
decided matches); `referee_details_from_extras.py` now swaps them and rewrote the 1,545 matches. The live
parser reads `isHome` and was right.

**Re-test 2026-12-06: fouls per card as the strictness measure** (`experiments/improvements/referee_strictness_measures.js`;
1,598 Eliteserien matches with fouls, 2020–2026; 19 referees with 20+). The question: is a referee's fouls per card (or
cards per foul) a truer strictness than his cards against the card model, since teams that defend more foul more?
Reliability across referees, his matches split at random into halves (400 splits, mean r) and earlier against later:

| measure | random split r | early vs late r |
|---|---|---|
| cards per match, raw | 0.56 | 0.52 |
| cards against the card model (the page's verdict) | 0.57 | 0.56 |
| fouls per card | 0.63 | 0.54 |
| cards per foul | 0.62 | 0.61 |
| cards against his fouls × the season's cards per foul | 0.57 | 0.58 |
| fouls per match (how much he whistles) | 0.70 | 0.50 |
| fouls per match against the two clubs' foul rates | 0.67 | 0.49 |

Cards per foul against the page's measure, paired bootstrap over referees: −0.04 on one split, 95 % −0.18 to
+0.11: no difference the data can see. Fouls are the referee's own call more than the teams': his fouls per match is
the most stable trait of all, and taking the clubs out barely moves it (0.70 → 0.67). So dividing by fouls mixes two of
his choices: one who whistles everything looks mild per foul (across referees, fouls per match against cards per foul
r −0.26). The team-style worry is already met by the card model (each club's own and drawn card rates, home or away,
strength gap, derby), and referees meet every club, so raw and adjusted cards rank alike (0.56 against 0.57). Kept:
the verdict reads cards against the card model; how much he whistles stays its own figure (the fouls tile, the style
pill). Rejected as the headline measure.

**Follow-up: predicting a match's card split before kick-off** (`experiments/improvements/referee_card_forecast.py`;
fit 2020–2024, 1,137 matches; scored on 2025–2026, 462 matches; Poisson deviance, lower is better):
league average 1013.6; each club's own card rate 998.3 (more-carded side right 56.6 %); **+ away and
underdog effects 976.4 (58.5 %)**; + the referee's card rate (shrunk, 20 matches) 982.1 (58.5 %). Home/away
and the strength gap carry over to unseen seasons; the referee's own card rate does not add to them.
Fitted on top of club rates the away effect is +4 % and the underdog effect +8 % per xP of gap.

**Follow-up: does the referee's own card rate sharpen the match view's expected cards?**
(`experiments/improvements/referee_card_rate.py`; tilt fitted on 2020–2024, scored walk-forward on
2025–2026, 462 matches; the referee's rate from matches before each one, shrunk towards the league as if
he had S more average matches). Deviance per side, home advantage + strength alone 981.4; with the
referee's rate: S 1 +10.9, S 5 +6.2, S 10 +3.7, S 20 +1.3, S 40 −0.8, S 80 −2.1, S 160 −2.3. It only
helps when shrunk so hard it barely moves the estimate, and −2.3 on one added term is within chance
(about p 0.13). **Not added**: a referee's past card rate does not predict his next matches' cards
beyond home advantage and strength.

**Re-test with the teams' own stats, walk-forward (2026-12-04, `experiments/improvements/referee_team_card_forecast.py`).**
The two follow-ups above used a fixed club rate from the fit seasons and tested the referee only on top of
strength. Here every rate is built from matches before the scored one (club rates decayed, half-life 38
club matches, shrunk 15 matches to the league; referee rate half-life 60, shrunk 40). The terms are
combined in one Poisson regression (log factors against the league), refitted before each scored season.
Eliteserien, scored 2022–2026, 1,182 matches; deviance per side against the shipped tilt (away + gap)
2437.4; t from per-match differences:

| Added to away + gap | Deviance per side Δ (t) | Match total Δ (t) | Seasons better (of 5) |
|---|---|---|---|
| Referee's rate | −22.1 (−2.05) | −22.0 (−2.04) | 4 (2025 +7.1) |
| Club's own cards rate | −25.6 (−3.79) | −11.4 (−2.11) | 5 |
| + opponent's cards-drawn rate | −51.8 (−4.68) | −43.2 (−4.75) | 5 |
| Club and opponent fouls rates (instead of cards) | −22.5 (−1.78) | −23.9 (−2.36) | 4 |
| **Club cards + opponent cards drawn + referee** | **−71.4 (−4.53)** | **−61.8 (−4.27)** | **5** |
| All team terms (cards + fouls) + referee | −57.2 (−3.09) | −58.9 (−3.62) | 4 |

Coefficients (last fit): club cards 0.66, opponent cards drawn 0.77, referee 1.33, away +0.11, underdog
+0.06 per xP. Half-lives 19 / 76 give the same order; no decay is weaker (−45 for the full model).
Reading: what predicts a side's cards is its own discipline and how much the opponent provokes, and once
those are in, the referee's rate adds about −20 more in every season. On top of the strength tilt alone
the referee was mixed (2025 worse, as the earlier 2025–2026 test found). Fouls add nothing once cards
are in. Cards are not a model input, so this needs no MODEL_VERSION bump.

**Fine sweep** (`experiments/improvements/referee_card_sweep.py`; 600 settings: club half-life 19–114,
club shrink 5–40, referee half-life 30–∞, referee shrink 10–160; tuned walk-forward on 2022–2024, then
scored on 2025–2026, held out, 462 matches). The surface is flat. The best setting (19 / 25 / ∞ / 10) is
only −2.0 in tuning against the first pass (38 / 15 / 60 / 40) and +0.9 (t +0.37) on the held-out seasons.
On the held-out seasons both beat away + gap alone: −28.2 (t −2.52) for the first pass, −27.3 for the
best. The first-pass constants stay.

**Shipped as display (2026-12-04):** the match view's referee card ("Expected cards") now shows each
side's expected cards from this model, refitted on all of Eliteserien 2020–2026 (b0 0.4030, away 0.1261,
underdog 0.0604 per xP, club 0.8415, opponent drawn 0.6834, referee 1.3567). It also shows the match total
against the league, the actual count for a played match, and a ×-factor breakdown (referee, own
discipline, opponent provokes, venue + strength). `expectedCards` in `public/app/explore-referees-data.js`
is checked against `referee_card_fixtures.py` (`tests/fixtures/expected_cards.json`). OBOS-ligaen has
no referee rows, so it keeps the shared tilt.

**Referee rates weighted to recent matches (display, 2026-12-04).** The match view's cards and fouls tiles
and style word, and the Dommere view's style map and table, now weigh recent matches up: a decayed
average over the referee's own matches, unshrunk (`refereeOverview(rows, { half })`, `REF_DISPLAY_HALF`).
The alternative was a rolling window of seasons, rejected: a whole season drops out at once, and early in a
season there is little to go on. A first pass used the model's half-life of 60. That was too slow for a
display: Kringstad (2023–24 2.59/2.80 cards a match, 2025–26 4.19 over 32, as FotMob's 4.1) read 3.54,
because 60 of his matches is almost four seasons. Re-test of shorter half-lives, walk-forward 2022–2026
(`experiments/improvements/referee_display_half.py`; club 38/15). Columns: the unshrunk rate's squared error against the next
match's total cards (1,074 matches with 10+ earlier for the referee); the expected-cards deviance per side
against half-life 60, shrink 40 (t):

| Half-life | Kringstad | Next-match error | Expected cards Δ (t) |
|---|---|---|---|
| 8 | – | 3.349 | −6.4 (−1.08) |
| 12 | 4.20 | 3.330 | −4.6 (−1.08) |
| 17 | 3.99 | 3.324 | −3.1 (−1.04) |
| **25** | **3.80** | **3.322** | −1.7 (−0.99) |
| 34 | 3.68 | 3.322 | −0.9 (−0.95) |
| 60 | 3.54 | 3.323 | 0 |
| ∞ | 3.39 | 3.325 | +1.1 (+0.83) |

**Display ships at 25**: it ties 34 as the best predictor of the next match and follows a change of style
twice as fast as 60. Every half-life from 17 to 60 is within noise. The expected cards keep 60: shorter is
never significant (|t| ≤ 1.1), most of its gain is from 2025, and changing it would mean refitting the model.
Fouls take the same half-life, one rule for the page. Their next-match error by half-life: 8 28.66, 12 28.64,
17 28.77, 25 28.97, 34 29.13, 60 29.34, ∞ 29.68. Fouls drift faster and 12 is best, but 25 is within 1 % of
it and clearly ahead of 60 or a plain average.
The match view's tiles now read only matches before the one shown (they included the match itself and
later ones). The Dommere overview has dropped its season switch (all seasons / this season); Klubber and
the team view keep theirs. No MODEL_VERSION bump (display only).

**Table stakes on top of the shipped expected cards — rejected (2026-12-04,
`experiments/improvements/referee_card_stakes.py`).** Standings were rebuilt before each match day from the
referee rows. The boundaries tested were title 1/2, Europe 3/4, play-off 13/14 and relegation 14/15. Scored
walk-forward on 2022–2026, 1,182 matches; the base deviance is 2366.0. Terms, per side and for the opponent:
season progress; live (within a third of the points left of a boundary; 88 % of sides); dead (cannot cross
or be caught at any boundary; 4 %); continuous pressure; six-pointer (both live at the same boundary,
within 3 points; 23 % of matches). Best: opponent live −3.6 (t −1.18). Every other term was between −2.7
and +6.9, |t| ≤ 1.42, and none was better in more than 3 of the 5 seasons. Rejected: once club and referee
rates are in, the table situation says nothing more about cards.

**Derbies and match closeness on top of the shipped expected cards (2026-12-04,
`experiments/improvements/referee_card_derbies.py`).** Rivalries are rated 0–1, set before scoring from
web sources and geography. Lillestrøm–Vålerenga is 1.0. Brann–Viking and Strømsgodset–Mjøndalen are 0.9.
Molde–Rosenborg, Glimt–Tromsø and Fredrikstad–Sarpsborg are 0.85. Start–Jerv 0.8, Molde–Aalesund 0.75,
Viking–Haugesund/Bryne 0.7, regional pairs 0.3–0.6, the rest 0; the full table is in the script.
Unmodelled card averages per match: no rivalry 3.17, 0.3–0.5 3.37, 0.6–0.75 3.79, 0.8–1.0 3.96. By
|xP gap| quartile: 3.32, 3.31, 3.37 and 2.94 (only lopsided matches are calmer). Even derbies average
4.08 against 3.70 for lopsided ones; for non-derbies it is 3.28 against 3.13. Walk-forward on 2022–2026,
1,182 matches (182 with any rivalry, 56 rated ≥ 0.7), base 2366.0:

| Added term | Δ deviance (t) | Seasons better (of 5) | Coefficient |
|---|---|---|---|
| Rivalry (0–1) | −11.0 (−2.23) | 5 | +0.21 (a 1.0 derby ×1.23 per side) |
| Derby indicator (≥ 0.7) | −6.4 (−1.37) | 5 | +0.16 |
| Closeness exp(−\|gap\|) | −5.7 (−1.03) | 3 (2026 +4.9) | +0.23 |
| Rivalry + closeness | −16.7 (−2.28) | 4 | +0.21 / +0.22 |
| **Rivalry × closeness** | **−13.3 (−2.66)** | **5** | +0.42 (an even 1.0 derby ×1.53) |
| Rivalry + closeness + interaction | −14.3 (−1.95) | 4 | |

Reading: derbies carry more cards than club and referee rates explain, and passing the |t| ≥ 2 bar is
consistent across all five seasons. Even derbies are the most heated. Closeness alone is not reliable
outside derbies. Caveat: the ratings are a judgement call, and the interaction was picked from 7 variants.
**Implemented (2026-12-04, not yet pushed):** rivalry × closeness is in the match view's expected cards. The
constants were refitted on all of 2020–2026: b0 0.3839, away 0.1253, underdog 0.0624, club 0.8556, opponent
drawn 0.6554, referee 1.3278, derby 0.4294. A "Derby" row is shown in the breakdown when the pair has a
rating. The referee card was reworked to read at a glance (2026-12-04): a big total on a gauge
against the league with a "got" marker, card pips per side with the biggest one or two reasons as
±% chips, and the factor table folded under "How it is worked out", with no paragraphs. The ratings are in `experiments/improvements/rivalries.py`, mirrored as `RIVALRY` in
`explore-referees-data.js` and checked by the node test.

### Multi-section Referee & Discipline UI plan & status (2026-11-26)

- **Implemented & verified** ([app.js](public/app.js), [i18n.js](public/i18n.js), [styles.css](public/styles.css), [frontend.test.js](tests/frontend.test.js)):
  - Pure aggregations: `refereePairings`, `clubDisciplineRows` (including home/away card rates and `netReds`), `seasonDisciplineRows` (including `redMatchPct`), `refereePairingMatches`, `redCardImpact`, `varEraComparison`, `feistiestMatches`, and `refereeScatterLabels`.
  - **Explore → Referees** split into 3 clean, focused sections (`.ref-topbar`: `Referees`, `Clubs`, `Club × Ref`) with a single `2020–2026` / `2026` scope switch in the top bar and contextual controls inside each section:
    1. **Referees (`overview`)**: 3-card display-typography hero strip (Cards/m, Red-card point swing `−0.59 / +0.63`, VAR red-card surge `9.4 % → 13.8 %` or single-season away tilt), Style Map distinguishing active (`2026`) vs earlier-season referees, unified sortable table with inline micro-bars and neutral/amber Away−Home diverging bars, and a side-by-side bottom row of Season Trends (dual-axis `Cards/m` + `Reds/m`) and Card-Heaviest Matches.
    2. **Clubs (`clubs`)**: 3 clickable hero cards (Cleanest club, Draws most cards, Best red-card balance), crest scatter plot, and a unified ranking section toggling between Chart (`Net cards/m`, `Net fouls/m`, `Red card diff`) and Full Table.
    3. **Club × Ref (`pairings`)**: interactive pairing explorer (`By referee` or `By club`, `Per match` / `Total`, `5+` / `10+` / `All`), inline **Pairing Match Log** drawer (`Pts (xPts)`, `Diff`, club-labelled card pills, fouls), 10+ match **Notable pairings**, and collapsed methodology box.
  - **Team view → Referees tab**: single top scope switch, 4-card display-typography **Club discipline profile** (including Home/Away card rates), **Record by referee** bar chart with inline **Pairing Match Log** drawer, Best/Toughest referee summary, and automatic Eliteserien fallback for OBOS-ligaen clubs with historical Eliteserien data.
- **Verification (2026-11-26):**
  - [x] Full Python & Node test suites pass (`542 passed, 37 skipped` in `pytest`; `188 passed, 0 failed` across `frontend.test.js`, `predict.test.js`, `predict-ui.test.js`).
  - [x] Playwright mobile/desktop audit (`experiments/mobile-audit/check.py --views explore,explore:referees,team`) passes with `0 finding(s)` across all 5 viewports (`360x800`–`1280x800`).
  - [x] Playwright E2E interaction & visual screenshot check across all 3 Explore sections, Team → Referees (`Bodø/Glimt`, `KFUM`), OBOS-ligaen fallback, light & dark themes, desktop & `360x800` mobile.
  - [x] Static route pages rebuilt (`python -m elitetracker.pages`).

### Referee view metric: points vs expected, or rating change vs expected? (2026-11-26)

Asked whether the referee view should show rating change against the expected rating change instead of points against expected points, since points come only as 0, 1 or 3 and a win always beats the expectation. Tested in `experiments/improvements/referee_metric.py` on the 1,593 Eliteserien matches with a referee (3,186 team-matches), five per-match measures:

| measure | per-match r with points | strength bias, strong favourites / underdogs (SD) | ref × club split-half r, 10+ (95 % range) | 6+ | club control r, 60+ | walk-forward t (→ next pts−xPts) |
|---|---|---|---|---|---|---|
| points − expected points (shipped) | 1 | +0.03 / −0.02 | +0.05 (−0.09, +0.19) | +0.12 | +0.07 | +1.07 |
| rating change vs Elo's own E | 0.92 | **+0.11 / −0.11** | +0.13 (0.00, +0.25) | +0.09 | +0.36 | +0.80 |
| result score vs published odds (S − Pw − Pd/2) | 0.99 | +0.02 / −0.02 | +0.07 | +0.10 | +0.10 | +0.80 |
| rating change vs site-expected change (xG part plugged in from the goal rates) | 0.93 | −0.06 / +0.06 | +0.09 | +0.07 | −0.10 | +0.68 |
| same, xG part calibrated | 0.93 | +0.03 / −0.03 | +0.10 (−0.01, +0.23) | +0.07 | +0.10 | +0.63 |
| rating change vs site-**median** change (result simulated from the odds, xG part drawn from real matches with that result) | 0.89 | **−0.32 / +0.32** | +0.13 (+0.01, +0.26) | +0.10 | +0.27 | +0.65 |

- A win always scores above its expectation in every measure (strong favourites' wins: +0.61 SD in points, +0.62 in rating change); losses and draws cancel it, and points minus expected points stays unbiased across strength bands. Rating change against Elo's own expectation does not: favourites gain and underdogs lose on average, and that leak is where its higher "club control" reliability comes from. Taking the expectation from the site's model removes the leak once the xG part is calibrated.
- No measure finds a referee effect that lasts: referee × club split-half reliability is 0.1–0.2 at best, referee home tilt is negative in all five, and no walk-forward predictor reaches |t| 1.6 against any target. The five agree with each other per match at r ≥ 0.92.
- The median expectation is badly skewed: a favourite's typical result is a win, so the median expects a win's change and every draw or loss counts heavily against it; its higher club-control reliability is that skew leaking strength. The expectation is the mean.
- **Decision (owner, 2026-11-26):** the view shows **performance = actual rating change − the rating change the published model expected** (the calibrated row): as unbiased as points, as stable, and it reads the whole match the rating reads, so a win the other side out-created can score below zero. `referees.json` carries the home side's rating change and expected change (`pipeline._expected_rating_change`; result part at the published odds, xG part at the grid's expected goals through a line refit each build, `xg_score_part` shared with `elo.updated_pair`) plus the xG. Bars, match log (expected → actual dumbbell per match), notable pairings, red-card cost and team facts are in rating points; a "How performance is scored" box shows the formula as chips and two real matches from the selection (a win below zero, a loss above it). The 95 % chance band and the club's own level stay. `MODEL_VERSION` unchanged (display only: no rating or odds moves).

### Club history: performance against expectation (2026-11-26)

- The club page's History tab shows the same measure as the referee view (actual rating change minus the change the published model expected) for every match of the club's last three seasons up to the season shown: a faint bar per match, a trailing 5-match average line over the club's whole history (so the first match shown has one), season dividers (OBOS-ligaen seasons labelled), and the last 5 matches, this season and last season per match above it.
- `pipeline.match_performance` now computes the measure once for every scored match (both divisions, 2015 on; the xG calibration line is fitted over every match with xG, not only the referee matches) and feeds both `referees.json` and the new `performance.json` (5,736 matches, ~280 KB, fetched only by a club's history; stamped with the careers inputs). Display only: `MODEL_VERSION` unchanged.

## 🎨 UI refresh: fronting key features & cleaner visual hierarchy (2026-12-01) — merged 2026-12-02

- **Main purpose:** Make it effortless for visitors to find the most important football data immediately (live standings, open races, club pages — club pages drove 75 % of early Umami interactions while overall bounce was 50 % and average visit duration 14 s), surface Explore tools and Predict on both desktop and mobile so readers actually discover them and spend more time on the site, and remove "AI-dashboard" visual cues (neon glows, topographic contour backdrop, cards nested inside cards) while keeping the dark navy palette, rounded corners (`14px`/`8px`), and pill controls.
- **Branch & review rule:** All UI work stays on a separate branch (`ui/editorial-overview`), with reviewable artifacts and a local server preview (`python -m elitetracker.api.server --port 8000`) before merging to `main`. Display/UX only: `MODEL_VERSION` unchanged.
- **Done on `ui/editorial-overview` (`0bddf91`, `6a6e94c`, `460aa13`):**
  - Removed all neon glows (`--glow`, `--glow-ring`, `--glow-hover`, top radial wash, masthead bottom laser line) and the topographic contour backdrop (`#backdrop`, `contours.svg`).
  - Flattened Overview (removed outer `.panel` wrapper and nested sub-cards inside Predict and Your Club) while keeping rounded cards and pill controls.
  - Added inline `Eliteserien | OBOS-ligaen` division switcher and 1-click "Følg en klubb…" picker in the Overview top bar.
  - Balanced Overview card grid with zero vertical gaps across live and finished seasons: full-width equal-height race rows (`1`/`2`/`3`/`2×2`), `Tabell · Topp og bunn` flush beside `Ukens kamp` + `Klatrer og faller` when live, and a full-width 2-column final table (`1–8` / `9–16`) when finished.
  - Moved the Predict newcomer invite below the division (de-bannered, no `NYTT` pill) and surfaced the Explore strip on both desktop (4×2 grid) and mobile (horizontal snap-scroll).
  - Updated navigation: `Utforsk` and `Predict` prioritized ahead of `Sluttabell` on desktop; `Utforsk` moved into the mobile bottom bar with `Predict` #1 in `Mer`.
  - Verified: `554` Python tests, `205` JS tests, `0` mobile-audit findings (`360px`–`1280px`).
- **Done in pass 2 on `ui/editorial-overview`:**
  - **Overview:** Added a data-written 1-line editorial lead (leader/champion + Elo & `50 000` simulations) and an alphabetical 16-club quick-pick crest strip at the top for all visitors (1-click club access, starred-club badge, horizontal snap-scroll on mobile); removed the raw `<select>` club picker and fixed `.share-sheet__panel` `border-radius: 999px` → `var(--radius)`.
  - **Club page (Team):** Hybrid-flattened outer `.panel` and lifted sections/stat tiles directly onto `--panel` cards on `--paper` (removed `--panel-sunk` wells); added a `Compare` quick-action beside Follow & Share (`openCompareWith` pre-loaded against closest rival), a `Keep exploring [Club]` footer hub (`Compare`, `Race lines`, `Luck`, `What if`, `Predict`), and a plain-language tooltip on the Elo rating.
  - **Table:** Kept the framed `.panel` for dense standings, moved `Explore further` (`Flaks`, `Innspurt`, `Stigen`) into a slim 230 px right-hand side rail at `>= 1100px` so both sit above the fold; added visible hover/tap tooltips (`attachTip`) on `Rating`, `Attack`, `Defence`, `xPts`, `xG +/-`, `Fix Diff`, and `How it ends`; highlighted the user's starred club (`is-own` + `★`).
  - **Matches:** Hybrid-flattened outer `.panel` so match cards sit cleanly on `--paper`, replaced the tucked header thumbnail with a quiet round action bar (`Tip this round in Predict →` / `Test scenarios in What if →`), softened scoreline pills, and highlighted the starred club's matches.
  - **Pill & eyebrow diet:** Softened repetitive uppercase `.label` eyebrows on Overview, Team, Matches, and Explore-further into sentence-case headings and converted secondary navigation buttons (`.team-mini__full`) to understated accent-ink links.
- **Done in full-site swarm polish pass on `ui/editorial-overview`:**
  - **Finish Grid:** Fixed blank/faded cells by removing opacity-0 load stagger so all 16×16 cells render immediately; moved `.tool-links` below the heatmap so the grid sits above the fold.
  - **Team (mobile & desktop):** Restructured mobile header into 3 clean rows so club names never break mid-word (`Bodø/Glimt`), tightened `Hjemme og borte` right-edge spacing, left-aligned `Siste 5 kamper` pills, balanced `.team-hub__links` into a 3-column desktop grid, and unified `Hele tabellen →` / `Full table →`.
  - **Overview, shell & animations:** Made mobile Gullkampen deltas symmetric on both sides at `<= 480px`, softened double-bordered thumbnail wells, fixed `thumbs.js` under `prefers-reduced-motion: reduce`, added inset focus-visible rings on `.mobilebar__item`, and tightened mobile footer spacing.
  - **Matches, Compare, Explore & Predict:** Refined Matches odds-bar/legend alignment, replaced Compare's nested `--panel-sunk` wells with hairlines, normalized `Stigen` SVG thumbnail vertical fill, kept narrow What-if odds bar labels readable, and stripped remaining glows, decorative gradients, and nested wells in `predict.css` (plus quiet text-link `.ptut__skip`).
- **Done in FotMob-inspired structural redesign on `ui/editorial-overview`:**
  - **Surface system & masthead:** Shifted dark neutrals from blue-navy wireframe boxes to calm charcoal-slate (`#0c0e12` / `#15181f` / `rgb(255 255 255 / 0.08)` hairlines) and light mode to `#f2f4f7` / `#ffffff`; replaced masthead blue pill-blobs with full-height underline tabs (`2.5px` `--accent` bottom bar); replaced 260 px floating heroes on Table/Grid/Matches with compact ~56 px inline summary bars.
  - **Overview:** Combined Title Race and Open Races into a single balanced 3-column bento row (`.overview__top-row`) eliminating the 600 px dead void in `Gullkampen`; aligned division switch + single-line lead; optically balanced the 16-club crest strip.
  - **Team:** Unified header + integrated underline tabs inside one `.team-header` card with consistent 36 px `--radius-sm` action buttons and clean Elo rating (no dotted underline); replaced crooked `grid-template-areas` with two independent vertical column stacks (`.team-col-main` / `.team-col-side`) and 5 full-width mini-tiles for `Siste 5 kamper`.
  - **Matches:** Built a FotMob-style 1-column match list (`~820px` left) with unified week bar and grouped `Resultater`/`Kommende` cards + sticky `320px` right sidebar holding `Ukens kamp` and `Predict`/`Hva om` shortcuts.
  - **Table & Explore:** Softened Attack/Defence and Fix Diff badges (`6px` radius), flattened Explore gallery onto `--paper`, and upgraded `whatif` and `referees` SVG thumbnails to crisp minimal data-viz previews.
- **Done in audit-driven polish pass on `ui/editorial-overview` (2026-12-02):**
  - **Mobile:** Table club names restored (a `display:flex` on `td.club` collapsed the name column to zero); Matches no longer duplicates Ukens kamp under the hero, week nav fits 390 px, upcoming rows show names under crests; club page shows its three latest results instead of an empty card, the content no longer overruns the right gutter, and "Utforsk videre" is a snap-scroll row; Overview and club page keep the 16 px gutter (the edge-to-edge panel rule now skips their flattened panels).
  - **Desktop:** Table's Klatrer/Faller cards replaced by one slim summary line (leader and gap, matches left, climber, faller); flattened "Siste 5 kamper", "Utforsk videre" and Matches' "Spill og simuler" (no cards inside cards); finished results in Matches wash in the winner's club colour from its side, as Ukens kamp does; regenerated stale `/klubb/*` and `/predict/` pages (`build_site --only-season 2026`).
- **Done: dedicated Match View on `ui/editorial-overview` (2026-12-02):** `?view=match&match=<id>` (`public/app/match.js`, `styles/match.css`), layout B from the mockup artifact (one scroll, club-colour header wash, full 6x6 grid capped at 300 px wide). Header with Elo and its change; model odds (a fixture's own; a result's rebuilt from both pre-match ratings via `blendOdds`); xG against goals; the 0-5 scoreline grid (`scoreGrid` scaled per outcome to the odds, result outlined); rating/attack/defence/points/form side by side; stakes (live report for fixtures, eve report before → after for results); last five meetings from `h2h.json`; links to Predict, Hva om, Compare and both clubs. Opened from Matches result and fixture cards, Overview's Ukens kamp and club-page rows; the history key now includes the match. Display only: `MODEL_VERSION` unchanged.
- **Done: calmer table (2026-12-02):** after a FotMob comparison (mockup artifact), Current keeps to plain counts (#, club, K V U T, goals, MF, P, form); rating, attack and defence are the Strength tab's at every width (it was phone-only). No row or zone lines (the left stripe marks the zone), goal difference in ink, larger form chips with gaps and the latest underlined (win stays blue); a phone shows the last three.
- **Done: saturation audit pass (2026-12-02):** scripted sweep of 23 views at 390/800/1024/1440 px, dark and light, both languages (overflow, out-of-card elements, clipped text, tap targets, raw ISO dates, decimal commas, Norwegian left in English), plus a visual review. Fixed: Predict invite's accent rail; Explore gallery gutter and one-card list on phones; key-figure cards as a hairline list on phones; Sluttabellen phone controls and the empty strip under the masthead; Compare chart legend well; Stigen's centred lone tool card; Modellkort step cards and the accuracy section's misaligned left edges; readable dates in Restprogrammet and Dommere; the stray dash and oversized note in the Matches hero on phones; club page at 761-1199 px (one-letter names in the side table, clipped opponent, orphaned hub card); last-five names on phones; small Kappløpene button; Ukens kamp on Matches (sidebar and phone hero) now opens the match view. Remaining known: local-only 404s for bundles the dev server does not build (timeline, seasons summary, Predict rounds).
- **Done: new tool thumbnails (2026-12-02):** picked from three option artifacts. Predict: the draw handle being dragged on one odds bar; Hva om: a 1-1 forking into the set 2-1 and the real 1-1; Flakstabellen: two dice (a blue six, a red one); Dommere: yellow and red cards with a whistle; Nedrykkskvalik: Eliteserien's club in the final's top slot; Stigen: the page's rating axis with Eliteserien on stems above and OBOS-ligaen below. Kappløpene, Angrep mot forsvar, Sesongfjellet and Restprogrammet kept (all theme-token colours, checked in both themes).
- **Done: Predict engagement, as a side activity (2026-12-02):** the agreed plan (2, 3, 4, 5, 7 of the deep dive; tipping on stats pages dropped, the calendar reminder parked): `predict_open` with its source and per-round retention counts from the job (`engagement.json`); deadline countdowns inside the existing Overview card and Matches sidebar row; Predict's crowd as one line under a played match's odds (static reveal file, from 5 tips); the season share card on the last round's recap; the table game as the off-season card copy. See `docs/predict.md`, "Predict on the rest of the site".
- **Done: referee card in the Match View (2026-12-02):** played matches only (referees.json): the referee, his style in the Dommere scatter's words (cards and fouls per match against his division's average, from 10 matches), the two figures, this match's cards and fouls, and each club's plain record and cards with him before this match. No referee-club performance figure (logged as chance). Loads `explore-referees-data.js` and `referees.json` on demand. Upcoming matches need the scraper to fetch appointed referees: FotMob names them within the week before (all of round 29 on 2 Dec, two to four days out; none of round 30, eleven days out), on the public match page; its `matchDetails` API answered HTTP 401 on 2 Dec for every match, which also matters for the refresh's xG.
- **Done: FotMob match details from the public page, appointed referees (2026-12-02):** `matchDetails` answers 401 everywhere (laptop, mobile data, CI), so `fetch_match_payload` reads the match page's `__NEXT_DATA__` (same data; xG 3.271-0.522 for Rosenborg-Molde as stored). The refresh also keeps `data/referees_upcoming.json` (coming week, rechecked 12 h / 24 h) and `referees.json` carries it as `upcoming`, so the match view's referee card shows the appointed referee before kick-off. The card's club section shows rating change against expected with the Dommere tool's 95 % chance band and the club's own level as a tick. Data only: `MODEL_VERSION` unchanged.
- **Done: expected referee bias, Club x referee hidden (2026-12-02):** the match view's referee card replaces "how the clubs play with him" with "Forventet dommerskjevhet": each side's expected cards from the shared tilt (base 1.54 cards for an evenly matched home side, away x1.087, underdog x1.115 per expected point of gap; Poisson fit on Eliteserien 2020-2026) and the match's pre-match odds, with a line saying it rests on home advantage and strength, not on the referee. The Dommere tool's Club x referee section is hidden (no referee-club pairing beats chance); referees there are no longer clickable (the dossier lived in that section) and old links land on the overview.
- **Next steps to continue on `ui/editorial-overview`:**
  - Re-check Umami stats (bounce rate, visit duration, Explore/Predict discovery) once merged and deployed.

- **Done: Umami & GSC check-in + SEO, analytics, deep-landing, Favorite Club & Predict friction pass (2026-12-06):**
  - **Umami (28 Nov – 6 Dec):** 40 visitors, 98 views, 64 % bounce (50 % on `/`), avg visit duration 14 s → 23 s; `/utforsk/dommere/` 82 % → 69 % bounce and 22 s → 42 s; 82 % Google Search, 57 % mobile. **GSC (through 4 Dec):** 90d 17 → 23 clicks, 647 → 738 impressions, pos 19.5 → 18.4.
  - **SEO & routes:** Added clean static routes `/tabell/`, `/kamper/`, `/sammenlign/` (`pages.py`, `app.js`, `sitemap.xml`, footer links); enriched `<noscript>` content for `/obos-ligaen/`, `/klubb/*`, and `/utforsk/nedrykkskvalik/`; stripped `league=obosligaen` in `index.html`'s inline OBOS redirect.
  - **Analytics:** Added `match_open` (`{ from }`), `compare_clubs` swap/venue tracking, and `set_favorite_club`.
  - **Deep-landing UX:** Made `/dommer/*` upcoming and past-season match rows clearly clickable with chevrons (opening Match View, including past seasons via `openMeeting`); moved Next Match + Last 5 higher on mobile `/klubb/*` (`order: 2`) with a "Compare vs [next opponent]" link.
  - **Favorite Club ("Din klubb") rework:** Follow/Following SVG button on club pages, club picker in Settings & mobile More sheet, compact top-bar shortcut pill + club-strip dot on Overview, restrained `--fav-bg` / `--fav-border` highlighting across Table, Matches (with "Only [Club]" season filter), Finish Grid, and Ladder.
  - **Predict first-screen mobile friction:** Removed the blocking full-screen tutorial wall on normal first visits to `/predict/` (kept for invite links and on-demand "Slik spiller du"), replacing it with a compact dismissible inline hint banner (`.pintro`) above the live round bar. Display/UX/SEO/analytics only: `MODEL_VERSION` unchanged.
- **Done: Shot-by-shot (WPA) Luck table for Eliteserien (2026-12-06):**
  - Added `parse_match_shots` / `load_shots` / `save_shots` in `sources/fotmob.py`, piggybacking `data/shots.json` on `update_xg` (0 extra HTTP requests) and committing it in `refresh.yml`; added `research shots --seed-extras` (goal-count-first orientation fixing the `5105007`/`5105016` xG-drift flips in `fotmob_match_extras.json`, plus polite backfill for late-2026 matches).
  - Implemented `model/luck.py` (`shot_clock`, `ep_tables`, `wpa_usual_points`, `luck_shots_payload`) using on-pitch points from the shot sequence's final goal difference `d` (`pitch_points - wpa_luck`), fixing awarded match `4695581` (2025-11-22 Vålerenga vs Kristiansund, `3–3` on pitch → `3–0` NFF award) so usual points stay in `[0, 3]` and the awarded points swing remains in luck.
  - Precomputed both unscaled and finishing-scaled shot-by-shot usual points into `public/data/luck-shots.json` (`build_site.py` + `api/server.py`, mapped through `public_ids.publish`), keeping `form = scaled - plain` purely last season's finishing. Wired `explore-luck.js` + `i18n` (`luck.how.chancesShots`) with seamless match-total xG fallback for OBOS-ligaen. Display-only: `MODEL_VERSION` unchanged.
  - **Luck view deep polish:** Added notable per-match shot swings (`|swing| >= 0.45`, top 3/match) to `luck-shots.json`; replaced the 26 px SVG bar list with a 3-card display-typography hero strip, sortable semantic HTML diverging-bar table with Favorite Club highlighting, inline expandable club breakdown drawers (formula chips, clickable biggest match swings & shot moments opening Match View), a season biggest-moments strip, favorite-club highlighting + visual legend + mobile tap readout on the historical scatter, and a collapsed methodology accordion at the bottom.
- **Done: Match of the Week V2, Team Exciting Matches & Fixture Entertainment Sort (2026-12-07):**
  - **MOTW V2 (`hero-model.js`, `overview.js`, `helpers.js`, `pipeline.py`):** Replaced draw-biased `(0.4 - odds[outcome]) / 0.3` with draw-neutral upset shock + damped favourite thrashing + 7+ goal freak tail; fixed `scoreResult` lookahead by reading exact pre-match odds from `eve.fixtures` and `eve.model`; added tone-weighted stakes with `1.15×` six-pointer bonus, non-redundant `rival_watch` (bands not already covered by participants), realized band shift, season-ramped pre-match weights, mutual goal threat (`sqrt(egH * egA)`), division-normalised Elo quality, shared `RIVALRY` derby ratings, card drama (`cards`), WPA `moment` (`0.06` from `max(|swing|)`), multi-component `comeback` (`0.06` from equalisers, lead turns, and largest deficit overcome), and low-xG `screamer` (`0.03` for non-OG goals `< 0.08 xG`), with automatic weight renormalisation when cards/shots are absent. Aligned `overviewKeyMatch` with `matchesTimeline`.
  - **Team View (`team.js`, `team-charts.js`, `model/excitement.py`):** Added `/data/exciting-matches.json` (`build_site.py` + `api/server.py`) scoring all played matches since 2015; added "Most exciting matches" to Team History with a Neutral / For `<Club>` positive perspective toggle (excluding losses and dropped-point favourite draws) opening Match View across seasons; added Date / Most exciting sort + All / Home / Away venue filter to Team Forecast upcoming fixtures. Display-only: `MODEL_VERSION` unchanged.
  - **Match Excitement V3 (`model/excitement.py`, `pipeline.py`, `hero-model.js`, 2026-12-08):** Added live-score-weighted PitchAPI `momentum_drama_score` (3-min smoothed `±20` hysteresis wave reversals `0.45`, live volatility `0.30`, live late siege `m >= 75` within 1 goal `0.25`, sterile low-xG `0–0` dampener) with margin-aware missing baselines (`0.45` for `0–0`, `0.55` for `margin <= 1`, `0.36` for `margin == 2`, `0.20` for `margin >= 3`; ES 2020–2024 vs 2025–2026 era gap `-0.0008`), upgraded post-match `chances` to a 50/50 total + mutual xG (`(sqrt(xgH*xgA) - 0.90) / 1.25`) blend, reweighted V3 (`stakes 0.11`, `impact 0.09`, `shock 0.11`, `drama 0.10`, `tight 0.10`, `comeback 0.10`, `momentum 0.08`, `moment 0.08`, `quality 0.06`, `derby 0.05`, `cards 0.05`, `chances 0.05`, `screamer 0.02`), and recalibrated `EXCITEMENT_CALIBRATION.post` (`med 0.275`, `floor 0.065`, `t10 0.730`, `a 2.8`). Display-only: `MODEL_VERSION` unchanged.
  - **Excitement for matches without the data (2026-12-11; shipped on `exp/excitement-missing`).** Only Eliteserien 2022-2026 has every V3 input (912 matches); 760 lack momentum, OBOS 2023-26 has xG only (940), and Eliteserien 2015-19 and OBOS 2015-24 have the score only (3,140). On the full-data matches with a tier's data hidden, each season held out (`experiments/improvements/excitement_missing.py`): the shipped baselines keep the order (rho 0.987 / 0.907 / 0.887 for no momentum / xG only / score only) but squeeze the spread: "great" (raw >= 0.380) 18.2 / 10.1 / 8.6 % and "elite" (>= 0.478) 4.5 / 1.4 / 0.3 % against 19.5 / 4.5 % with all the data. Filling each missing part with its expected value given what the tier has (ridge on the scoreline cell, total goals, and the tier's xG / card / shot parts): rho 0.988 / 0.920 / 0.889, great 18.9 / 18.1 / 16.3 %, elite 4.7 / 4.4 / 3.3 %. A quantile map on top matches the spread exactly in the test, but on the real matches it either extends past the full-data maximum (0.718 against 0.639, with its ends extended) or piles the top on one value (capped), so it is not worth it. On the real matches the fill-in takes the all-time top 50 from 47 Eliteserien 2020-26 / 5 others to 29 / 21; the "great" share of Eliteserien 2015-19 goes 5.2 -> 13.0 %, of OBOS score-only 6.6 -> 17.5 %, of OBOS xG-only 10.5 -> 21.1 %. **With goal times and cards:** NIFS (api.nifs.no, one-time backfill, `experiments/improvements/fetch_nifs_goals.py`, about 4,080 requests at 0.7-1.4 s) gave the goal order for 4,049 of the 4,080 matches without shots (Eliteserien 2015-19, OBOS 2015-26; 31 whose goals did not add up filled from FotMob's match events, 30 of them; the 31st, Sandnes Ulf - Strømmen 2019, was a walkover with no goals; none unmatched; `data/raw/nifs_goals.json`). Goals and their order agree with FotMob's on 8 of 8 Eliteserien 2022 matches checked; NIFS minutes run one lower (minutes played), 45 and 90 aside. The cards of those matches were already in `data/raw/fotmob_match_cards.json` (unused so far; yellows less second yellows match `referees.json` on the 48 matches both have). Held out as before: score + cards rho 0.904, + goal order 0.923 (great 18.9 %, elite 3.9 %); OBOS xG + goals + cards 0.956 (18.8 / 4.9 %). On the real matches, all-time top 50: 25 Eliteserien 2022-26 full data, 7 no momentum, 5 Eliteserien 2015-19, 8 OBOS score-era, 12 OBOS xG era; the risers are true comebacks (Aalesund - Strømsgodset 2017, 2-3 at 88' to 4-3; Strømsgodset - Ranheim 2026, 0-3 to 5-4). For new matches: `data/match_events.json` (goal order and cards, FotMob minutes) is built once from the two backfills, and `refresh` adds each newly played OBOS-ligaen match from its FotMob page; three OBOS 2026 matches refetched live gave the same goal order and cards as the backfill (one goal a minute apart, NIFS's rounding). **Shipped:** a part a match lacks is now its expected value given the parts it has (`excitement.missing_fill`, table `model/excitement_fill.json` from `excitement_missing.py --export`), fitted as a ridge with a free bias, a smooth scoreline trend (total goals, the losing side's goals, margin, draw) and scoreline cells as corrections at lambda 10, so rare scorelines (3-3, 4-4) fall back on the trend instead of shrinking toward zero (held out it also orders better: score only rho 0.898, cards + goals 0.928, xG + cards + goals 0.958). The all-time payload and the season reports read the goal order and cards from `match_events.json` for matches without shots; report rows carry `fill`, which the browser's scorer (`hero-model.js`) uses in place of its fixed baselines (checked: the browser's score moves by exactly the formula's amount on 12 OBOS 2026 matches). No quantile map. Display only: no `MODEL_VERSION` bump.
  - **Excitement fill-ins with NIFS shot counts (2026-12-11).** NIFS (api.nifs.no, one-time backfill, `experiments/improvements/fetch_nifs_shots.py`, 5,752 requests at 0.35-0.7 s, no blocks) has team shots and shots on target for 5,746 Eliteserien and OBOS-ligaen 2015-2026 matches (6 without numbers, 25 with on target above total; `data/raw/nifs_shots.json`). Against FotMob's stats: on target r 0.92 (2,782 team-matches, 56 % exact), shots r 0.83 with NIFS about 3 fewer a side; against FotMob xG, NIFS shots r 0.65, on target 0.66, FotMob shots 0.70. NIFS counts about a third more shots from 2026 (26.6 a match in Eliteserien, 24.6 in OBOS, against 19-21 before), so the counts are scaled to 20 a match per league season. Not turned into an expected xG: the counts are three more inputs to the existing fill-in ridge (total, mutual sqrt(h*a), evenness), giving the tiers without a shot list their own weights. Held out by season on the full-data matches: score + cards + goal order rho 0.926 -> 0.934, score + cards 0.909 -> 0.916, score only 0.898 -> 0.903, xG + cards + goal order 0.956 -> 0.957, xG only 0.924 -> 0.924; spread unchanged (great 16.1 -> 16.6 %, elite 3.6 -> 3.4 % on the main old-match tier). Shots on target on top add nothing (within 0.001 in every tier), so they are left out. On the real matches the count tiers move medians by about 0.001 and p99 by up to 0.01; all-time top 50: 19 Eliteserien with shot list, 7 Eliteserien 2015-19, 24 OBOS. **Shipped:** tiers `cards+count+goals(+xg)`, `count(+xg)` in `excitement_fill.json`; the all-time payload and the season reports pass the scaled counts (`excitement.nifs_shot_counts`) for matches without a shot list (checked: the OBOS 2026 report fills equal the count-aware fill on 240 of 240). New matches after the backfill have no NIFS counts and keep the tiers without them. Display only: no `MODEL_VERSION` bump.
  - **Planned next:** Discover / Explore view for "Most entertaining matches of all time" built on `/data/exciting-matches.json` (`docs/ui-ideas.md` #15), aggregate stats on **most exciting seasons and most exciting teams** (`docs/ui-ideas.md` #17, built on the same payload), and polite FotMob backfill for OBOS-ligaen / pre-2020 cards & shots plus historical match attendance (captured live on new matches via `parse_match_referee` from 2026-12-07) to feed an optional atmosphere signal (`docs/ui-ideas.md` #16).

## Match value: the European matches (2026-12-30): display only, no version

**Why.** The owner's request: the entertainment rating on the Champions League, Europa League and Conference League too, adjusted to
each. `europe_excitement.py` feeds the Norwegian scorer (`score_historical_match`) and the before-match formula of `hero-model.js`, on
the same 1-10 scale, so an 8.0 means the same everywhere. What differs:
- stakes: each club's chance of the top 24 (weighed as relegation, 0.70) and the top 8 (as silver, 0.55), simulated from the round's
  eve with the strengths the clubs had then (`simulation.europe.league_stakes`); in a tie, the chance of going through over both legs;
- a league phase of 6 or 8 matches moves chances further per match than a season of 30, so a swing counts for `SWING_SHARE` 0.60 and the
  matches left are counted in a season's (`SEASON` 30);
- per competition: stakes 1.00 / 0.90 / 0.80, strength 1.00 / 0.95 / 0.90 (OBOS-ligaen has 0.80 and 0.90); strength against the
  competition's own two best, over the 5th percentile of all 108 clubs;
- per round of the knockouts: 0.40 play-off, 0.50, 0.65, 0.80, 1.00 final;
- no attendance from PitchAPI (the typical crowd), and no derbies.
The weights are judgement, set against the spread below, not fitted. They need `data/europe_strength.json`: no odds, no rating.

| 2026/27, league phase | rated / played | before: median, 8+ / 9+ | after: median, 8+ / 9+ |
|---|---|---|---|
| Champions League | 144 / 108 | 6.7, 13 % / 1 % | 6.5, 26 % / 4 % |
| Europa League | 144 / 108 | 6.5, 6 % / 1 % | 6.3, 14 % / 2 % |
| Conference League | 108 / 108 | 5.2, 5 % / 0 % | 5.7, 11 % / 2 % |
| Eliteserien and OBOS-ligaen 2015-2026, for scale | 5,760 | | 6.0, 12 % / 2 % |

Highest after the match: Roma - Real Madrid 3-4 and Ajax - Getafe 1-2, both 9.3, and Liverpool - Porto 1-2 and Bournemouth - Viktoria
Plzeň 2-3, both 9.2. **Trials** of the swing's share (after the match, 8+ in the three competitions): 1.0 with the rounds as they are
40 / 34 / 26 %, 1.0 on a season's rounds 34 / 26 / 19 %, 0.7 29 / 15 / 13 %, 0.5 23 / 11 / 9 %, 0.4 21 / 11 / 8 %. Knockout weights of
0.80-1.00 put an even play-off leg at 9.6, beside a semi-final's 9.7; now 8.7, 9.6 and a final 9.9 in the Champions League, and a second leg
three goals down 5.4. No knockout match has been played yet, so those are made-up ties.

## Match value: goal minutes, goal fests, awarded matches and a scale without a kink (2026-12-24): display only, no version

**Why.** A review of the whole score on the 5,760 matches (the site's 1,201 reports).

**Change.**
- **Awarded matches score as they were played** (`normalize.matches.on_pitch`, as the ratings already did): Vålerenga - Kristiansund 2025 is a 3-3 (7.6 -> 9.0; it was a 3-0 with the comeback of the 3-3), and the walkover Sandnes Ulf - Strømmen 2019 is out of the file (it had 4.2). 5,759 matches. `played_score` in the results tells the browser.
- **Goal minutes** (`excitement.goal_moment`): 4,080 matches have no shots, so their biggest moment was guessed from the scoreline, blind to a 90th-minute winner though the minutes are known. Each goal's swing in expected points, from the minutes alone, is now a feature of the fill-ins (`excitement_fill.json` refit).
- **Goal fests**: from 7 goals a match earns closeness by its goals, max(tight, (goals - 6) / 3). 8-0 and 9-1 were under the median 1-0.
- **Scale**: the curve under the median has its own `b`, solved to be as steep at 6.0 as the curve above it. It was 40 % steeper, which left a dip at 5.5-6.0 that the raw scores do not have, and put 935 matches under 4.
- **The browser's score** reads the crowd (`crowd` in the results, stamped in `inputs_digest`). With the typical crowd it was up to 0.6 off and picked another best match in 10 of 180 rounds; now at most 0.2 off, and another pick in 1 of 300 (five seasons).
- The pre-match label "Forventet" / "Expected" is now "Før kampen" / "Before the match": the pre-match score's rank correlation with the football that followed is 0.03 (0.32 with the whole post-match score, through the stakes).

| share of variance explained, held-out seasons | before | with goal minutes |
|---|---|---|
| moment, goals and cards known | 0.27 | **0.50** |
| moment, xG too | 0.39 | **0.62** |
| momentum, goals and cards known | 0.41 | 0.43 |

| goal fest from - full at (all on their own scale) | none | **6 - 9** | 6 - 8 | 5 - 8 |
|---|---|---|---|---|
| Vålerenga 8-0 Sandnes Ulf | 4.0 | **5.5** | 6.3 | 6.2 |
| Kongsvinger 9-1 Raufoss | 5.1 | **7.3** | 7.3 | 7.3 |
| median, 7 goals and a margin of 3+ | 6.1 | **6.5** | 6.9 | 7.2 |
| median, 7+ goals and close | 8.7 | **8.8** | 8.9 | 9.0 |

**Scale**, refit once with everything in (`excitement_scale.py`, same rule; the ceiling is the fictional 5-4, 0.911): post med 0.246, floor 0.079, t10 0.811, a 3.9, b 0.53; pre med 0.269, floor 0.099, t10 0.924, a 5.6 as before, b 1.03.

| post | 6+ | 7+ | 8+ | 9+ | 10.0 | under 4 | under 3 |
|---|---|---|---|---|---|---|---|
| before | 2,921 | 1,819 | 759 | 132 | 0 | 935 | 142 |
| after | 2,915 | 1,830 | 727 | 137 | 0 | 570 | 58 |

635 matches move by 0.5 or more (562 up), the most Kongsvinger 9-1 Raufoss 4.8 -> 7.3; the largest fall is 0.7. Medians stay 6.2 / 5.8, 46 of the top 50 stay, and the best is still Aalesund 4-3 Strømsgodset 2017 (9.9). The 513 late deciders without shots: median 7.1 -> 7.4.

**Left as it is.** Tension and impact overlap (correlation 0.62), so a decider is partly paid twice; 28 of the 759 matches at 8+ had football under the median. League balance, derby, crowd and quality looked right.

**Next: the weights.** All of them are judgement. The owner's call: ask people for the best match they have seen (since 2015) and the club they support, and compare each named match with that club's other matches, by the club's own score. Picking the better of two matches was dropped: most people have seen only their own club's, and do not remember how the others were.

## Match value: relegation weighs 0.70 (2026-12-24): display only, no version

**Change.** The owner's call: relegation a little less. `STAKE_TONE_WEIGHT` relegation 0.78 -> 0.70, level with Europe, before and after the match. No match falls by more than 0.5; the largest drops are late matches with one club in danger (Kristiansund - Jerv 2022 before the match 8.0 -> 7.5).

**Trials** (all 5,760 matches on the scale of the section below, not refit; each match's stored swing moved by the ratio of its report's own stake entries at the two weights, as the site's reports carry 0.78):

| relegation weight | 0.78 | 0.74 | **0.70** | 0.65 | 0.60 |
|---|---|---|---|---|---|
| largest drop, post / pre | | 0.2 / 0.2 | **0.5 / 0.5** | 0.9 / 0.9 | 0.9 / 1.1 |
| relegation matches at 8+, post / pre | 368 / 206 | 354 / 188 | **338 / 175** | 310 / 153 | 302 / 138 |
| relegation matches at 9+, post / pre | 59 / 54 | 56 / 49 | **52 / 45** | 50 / 39 | 49 / 36 |

The biggest last-round deciders hardly move at any of these: a swing of 0.30 is already full tension, and theirs is 0.3-0.4 (Aalesund 4-3 Strømsgodset 2017 stays 9.9, the fictional derby with the loser relegated 10.0).

**Scale.** Refit by the same rule, for the slightly lower median: post med 0.245, t10 0.792 (a 3.9); pre med 0.269, a 5.6 (t10 0.924); floors as they were. 8+ 759 / 642, 9+ 132 / 158, no 10.0. Checked with `excitement_scale.py` on the reports rebuilt with the new weight: the same constants and counts.

## Match value: 10.0 set by a fictional match again (2026-12-24): display only, no version

**Why.** Two played matches showed 10.0 on the site: Aalesund 4-3 Strømsgodset 2017 (post 0.712, 10.0 from 0.709) and Brann - Viking 2024 before the match (0.889, from 0.850). The first scale (8 December) put 10.0 below a realistic ceiling, 76 % of the way from the median to 0.900 (pre 91 % to 0.977). Later refits anchored on the best match played at 9.8-9.9 instead, which leaves no room for the scores to move; the last one was fitted on local reports older than the site's (there 0.704 and 0.845).

**The check.** `experiments/improvements/excitement_scale.py` writes out matches as goals, shots, cards and stakes and scores them with the real scorer, so parts that cannot go together do not (a 0-3 comeback lowers the momentum part). Fitted on the site's own 1,201 reports; the rebuilt post scores equal the site's for all 5,760 matches.

| fictional match | post | | pre | |
|---|---|---|---|---|
| title decider, last round, rivals, outsider at home wins 5-4 | **0.889** | 10.0 | 0.896 | 9.9 |
| title decider, rivals, 4-3 from 0-3 down | 0.847 | 10.0 | **0.958** | 10.0 |
| title decider, rivals, 4-3 from 0-2 down | 0.842 | 10.0 | 0.958 | 10.0 |
| the same without a rivalry | 0.803 | 10.0 | 0.886 | 9.9 |
| derby 4-3, the loser relegated | 0.842 | 10.0 | 0.857 | 9.9 |
| OBOS-ligaen 4-3, the winner promoted | 0.720 | 9.9 | 0.708 | 9.9 |
| title decider, 2-1 in the 94th minute | 0.668 | 9.8 | 0.958 | 10.0 |
| title decider, dull 0-0 | 0.388 | 8.6 | 0.958 | 10.0 |
| the 4-3 between the two best in round 5 | 0.617 | 9.7 | 0.474 | 9.3 |
| the 4-3 in mid-table, nothing on it | 0.496 | 9.4 | 0.267 | 5.9 |
| mid-table 2-1 / 0-0, nothing on it | 0.259 / 0.097 | 6.3 / 2.6 | 0.267 / 0.238 | 5.9 / 4.8 |

**Scale.** 10.0 at 85 % of the way from the median to the ceiling (pre 95 %: no luck in it, so near-perfect comes more often). Median, floor and the counts at 9+ (135 / 159) by the same rule as before. Post: med 0.247, floor 0.080, t10 0.793, a 3.9. Pre: med 0.271, floor 0.099, t10 0.924, a 5.5.

| on the site's scores | 6+ | 7+ | 8+ | 9+ | 9.9 | 10.0 |
|---|---|---|---|---|---|---|
| post, before | 2,941 | 1,840 | 771 | 143 | 0 | 1 |
| post, after | 2,917 | 1,814 | 764 | 135 | 1 | 0 |
| pre, before | 3,844 | 2,425 | 919 | 215 | 21 | 1 |
| pre, after | 3,435 | 1,934 | 641 | 157 | 14 | 0 |

**Trials.** Shares of 80 / 91 % (t10 0.761 / 0.896: pre only 0.007 above the best match played) and 90 / 90 % (0.825 / 0.889: Brann - Viking 2024 still 10.0). An exponential tail over the best 1 % gives a post-match 10.0 about once in 250 seasons, a pre-match one in 8 (a long way past 12 seasons of data, so rough). `EXCITING_FORMAT` stays 12: the file holds raw scores.

**Open.** 14 matches share 9.9 before the match (raw 0.698-0.889): holding 159 at 9+ makes the curve steep and then flat.

## Match value: strength against the league's two best, and stakes for every match (2026-12-24): display only, no version

**Strength.** The top mark is now the mean rating of the league's two best on the day (`top_mark`), so those two meeting is always 1.00, in place of the fixed 1865 below. It ran 1662-1891 in Eliteserien and 1455-1605 in OBOS-ligaen over 2015-2026. The floor stays 1320 for both. OBOS-ligaen's is times 0.90 (`LEAGUE_QUALITY_WEIGHT`), the owner's call: its two best meeting is a little short of Eliteserien's. Trial: Eliteserien's top two as the mark for both divisions gave OBOS-ligaen's median match 0.18 for strength against 0.40, and pre 8+ 509 / 152 against 385 / 265.

**Stakes.** Each fixture carries `swing`, from the runs the stakes already use (`_add_swings`, `excitement.expected_swing`). Before, only each club's next match and the big ones of the last ten rounds had known stakes, so before a season round 1 alone had tension. The dead-match cut now reads the match's own place in the season, not the report's day.

- Seen ahead against on the eve, 2026, both divisions: from 13 March the mean swing is 0.071-0.074 at every stage of the season, against 0.071-0.086 on the eve (480 matches). From 8 November it is too high for the last three rounds (0.078 against 0.057; 33 matches left in all).
- Next matches, new figure against the old: 65 matches in 7 reports, mean difference 0.0005, 3 above 0.01, largest 0.021.
- Scales refit by the same rule as the tension refit (median at 6.0, pre its 41st percentile, best match 9.9, `a` for the number at 9+), aimed at the last released counts, 135 post and 159 pre; the steps in between had let them slip to 126 and 149. Post: med 0.246, floor 0.080, t10 0.709, a 3.2 (medians 6.2 / 5.7, 8+ 740, 9+ 137; released 6.3 / 5.7, 778, 135). Pre: med 0.262, floor 0.081, t10 0.850, a 5.4 (medians 6.6 / 6.2, 8+ 712, 9+ 159; released 7.0 / 5.8, 792, 159). The divisions sit closer before a match because strength is now against each league's own best. Fitted on reports without `swing`; with it, 65 next matches differ by 0.2 at most, mean 0.002.
- Trials: the older rule (`a` kept at 2.8, best match 9.8) leaves 465 / 49 matches at 8+ / 9+ post and 154 / 38 pre; fitting the whole curve to the released one gives 755 / 142 and 768 / 184.
- `EXCITING_FORMAT` 12.

## Match value: a stricter team strength (2026-12-24): display only, no version

**Why.** Tromsø (1708) - Viking (1839) had full marks for strength, as every match with a mean rating from 1720 up had. The owner's anchor: 1.00 is Viking - Bodø/Glimt (mean 1867).

**Change.** `QUALITY_ELO` (1320, 1720) -> (1320, 1865). Tromsø - Viking 0.83, Brann - Viking 0.78, Molde - Rosenborg 0.72 (0.98 before); the median Eliteserien match 0.51 (0.70). `EXCITING_FORMAT` 10. Scales refit: post med 0.241, floor 0.079, t10 0.704, a 3.1; pre med 0.243, floor 0.079, t10 0.832, a 5.2. Medians post 6.2 / 5.7, pre 6.7 / 6.0 (Eliteserien / OBOS-ligaen); post 8+ 426 / 268, 9+ 130; pre 8+ 435 / 174 (491 / 144 before).

**Trials** (pre-match): a floor of 1400, and powers 1.5 and 2 on the range. All leave Tromsø - Viking at 8.9-9.0 and first in 2027 (strength 0.80, 0.76, 0.69), and the powers lift OBOS-ligaen (8+ 188 and 207).

**Open.** Strength is not what puts Tromsø - Viking first. Before a season only each club's next match has known stakes, so round 1 alone has tension. With no match's stakes counted it is 17th of 240 at 7.8.

## Match page: silver and bronze in "What is at stake" (2026-12-24)

`race_stakes` holds one race per club, so bronze was gone wherever Europe weighed more (Rosenborg - Molde, November 2026). The medal races are a list of their own again, `medal_stakes`, by the same rule (`medal_bands`): the match value reads it beside `race_stakes`, and the match page shows it after the places ("Sølv", "Bronse", in Predict's medal colours), before the match and after. In 2025 3rd was the Europa League place, so that is what the card shows. `EXCITING_FORMAT` 9.

## Match value: stakes and tension one part (2026-12-24): display only, no version

**Why.** Both parts read the same expected swing; stakes only left out when it came. Tromsø - Viking in round 1 of 2027 had 17 % of its pre-match score from stakes, for a swing nobody feels with 29 matches to go.

**Change.** Replaces the stakes part and the tension part below, before and after the match:
- tension = min(1, swing / 0.30) x (0.15 + 0.85 / sqrt(matches left)): 0.30 in the first round, 0.38 with 14 left, 1 in the last. The floor keeps a big match in July worth something;
- post-match `TENSION_WEIGHT` 0.20 (stakes 0.11 and tension 0.10 before), in the neutral and both clubs' scores; impact, what the result did, stays a part of its own (0.09 among the rest);
- pre-match `PRE_TENSION_WEIGHT` 0.50 in place of the ramp 0.22 -> 0.48;
- the ramp had a second job: without it a dead match in the last three rounds rose from 3.73 to 5.16. The football half now counts for up to `DEAD_MATCH_CUT` 0.40 less, by the same season factor and by how little is on the match, read from the report's day (a match far ahead has no known stakes, which is not the same as none). At 0.25 / 0.50 dead matches were 4.22 / 3.46.

**Scale.** Each kind has its own curve `a`, fitted to hold the number of matches at 9 or more with the best at 9.9. Post: med 0.244, floor 0.080, t10 0.710, a 3.1. Pre: med 0.255, floor 0.090, t10 0.859, a 5.1. `EXCITING_FORMAT` 8.

| mean rating, all 5,760 matches | original | stakes and tension | one part |
|---|---|---|---|
| post: swing 0.12+, last round / 2-3 left | 7.63 / 7.26 | 8.28 / 7.63 | 8.36 / 7.51 |
| post: swing 0.12+, 11-20 / 21-30 left | 6.80 / 6.66 | 6.83 / 6.65 | 6.48 / 6.24 |
| post: next to no swing, last three rounds | 4.83 | 4.71 | 4.98 |
| post: 8+ / 9+ | 778 / 135 | 715 / 133 | 708 / 128 |
| pre: swing 0.12+, last round / 2-3 left | 8.69 / 8.23 | 8.94 / 8.35 | 9.41 / 8.61 |
| pre: swing 0.12+, 11-20 / 21-30 left | 7.84 / 7.97 | 7.78 / 7.88 | 7.60 / 7.62 |
| pre: next to no swing, last three rounds | 3.75 | 3.73 | 3.68 |
| pre: 8+ / 9+ | 792 / 159 | 680 / 150 | 635 / 146 |

Post-match medians 6.3 / 5.6; 16 of the top 50 from the last three rounds (8 originally). Tromsø - Viking 2027 9.3 -> 9.2 -> 8.9, still the season's highest before the match: even odds, two of the best clubs, goals at both ends. Bronze (0.20) now lifts Vålerenga - Rosenborg 6.2 -> 7.7, Rosenborg - KFUM 3.1 -> 4.6, Lillestrøm - Tromsø 4.5 -> 5.8, Kristiansund - Lillestrøm 9.4 -> 9.5.

## Match value: silver and bronze before the match, and the order of the races (2026-12-24): display only, no version

**Why.** The medal races reached the post-match score only. The owner's order: the title always first; two clubs fighting for 2nd are fighting for the Champions League place where 2nd leads there, and for the silver only in seasons when 2nd and 3rd share a band.

**Change.**
- `pipeline.medal_bands(slug, bands)`: a medal is a race of its own only where its place and the one below share a band. Silver 2015-2023; bronze 2020, 2024 and 2026; neither in 2025.
- The report's new `race_stakes`: each club's next match on the race that weighs most, swing times `STAKE_TONE_WEIGHT` (title 1.0, Champions League place 0.85, relegation 0.78, Europe 0.70, play-off 0.65, silver 0.55, bronze 0.20). `next_stakes` keeps the biggest swing alone, so a slightly larger Champions League swing could hide the title; it is unchanged, as the site shows it.
- `hero-model.js` scores `race_stakes` (never shown) in the pre-match value and its own post-match one, and counts a six-pointer when both clubs race for one band, as Python does. `EXCITING_FORMAT` 7.

**Numbers.** Twelve reports built again (2027 and 11 dates of 2026 from September on): at bronze 0.50, 6 of 119 next matches moved, all up, all bronze, and too far (the owner's call), so bronze went down to 0.20, before and after the match alike:

| pre-match value | no bronze | 0.50 | 0.35 | 0.25 | **0.20** | 0.15 |
|---|---|---|---|---|---|---|
| Vålerenga - Rosenborg | 5.2 | 8.4 | 7.7 | 7.2 | **6.8** | 6.4 |
| Rosenborg - KFUM (last round) | 3.5 | 6.7 | 5.5 | 4.8 | **4.5** | 4.2 |
| Lillestrøm - Tromsø (last round) | 4.8 | 6.9 | 6.3 | 5.8 | **5.6** | 5.4 |
| Kristiansund - Lillestrøm | 9.2 | 9.7 | 9.6 | 9.5 | **9.4** | 9.4 |

Silver stays at 0.55, not yet seen on a rebuilt report. Scales not refit (too few matches move). Past seasons get their medal races when their reports are rebuilt.

## Match value: tension late in the season (2026-12-24): display only, no version

**Why.** The owner's point: a match that decides something at the end of the season carries more electricity than the same swing in spring, because there is less left to put it right. The score did not see that: median raw 0.276 with 25-30 matches left, 0.271 in the last round, and the stakes part averaged 0.27-0.30 all season. Its cap was the other half: every expected swing from 0.22 up counted alike, though the last round's deciders run to 0.3-0.8.

**Change.** A new part, `excitement.tension_score` = min(1, swing / 0.30) / sqrt(matches left):
- swing: the tone-weighted expected band-chance swing the stakes part reads (six-pointer bonus and rival matches included), before its cap. 0.30 is about one club's whole season on one result;
- matches left: for the club with fewest, this match included. The gap a club can still close grows with the square root of the matches left, so there is no fitted curve;
- no swing, no tension: a dead match in November gains nothing. OBOS-ligaen at 0.8, as for the stakes;
- `TENSION_WEIGHT` 0.10, everything else scaled 0.90, in the neutral and both clubs' scores, and in the pre-match score. The browser mirrors it (`hero-model.js`); matches left agree on 5,760 of 5,760.

**Trials** (all 5,760 matches; each at its own provisional scale, best match held at 9.8; mean rating with a swing of 0.12 or more, last round / rounds 2-3 from the end / 21-30 left): today 7.63 / 7.26 / 6.66; weight 0.06 7.94 / 7.41 / 6.61; **0.10 8.09 / 7.47 / 6.55**; 0.14 8.24 / 7.55 / 6.52 (last three rounds 20 of the top 50, against 7 today and 13 at 0.10); full at 0.40 instead of 0.30 8.02 / 7.43 / 6.58; 1 / matches left instead of the root 8.14 / 7.36 / 6.49 (gone too soon before the last round).

**Scale.** Post: med 0.284 -> 0.262, floor 0.089 -> 0.080, t10 0.743 -> 0.710 (max 0.707 -> 9.9). Pre: moved with its own median (0.445 -> 0.406), not refit: med 0.429 -> 0.390, floor 0.080 -> 0.072, t10 0.930 -> 0.900. `EXCITING_FORMAT` 6.

| post-match rating | before | after |
|---|---|---|
| swing 0.12+, last round | 7.63 | 8.28 |
| swing 0.12+, 2-3 left | 7.26 | 7.63 |
| swing 0.12+, 21-30 left | 6.66 | 6.65 |
| next to no swing (< 0.02), last three rounds | 4.83 | 4.71 |
| 8+ (Eliteserien / OBOS-ligaen) | 495 / 283 | 451 / 264 |
| 9+ | 135 | 133 |

Medians stay 6.3 / 5.7. Kristiansund 1-3 Tromsø 2025 (last round) 6.3 -> 7.7, Vålerenga 0-0 Stabæk 2023 6.2 -> 7.3; the top match stays Aalesund 4-3 Strømsgodset 2017. Pre-match: 8+ 792 -> 680, 9+ 158 -> 149.

The numbers above are before the medal change in the next section up, and without the medal races for 2015-2025 (those reports did not carry them).

## Match value: stricter dream goals, derby tag, scale refit (2026-12-13): display only, no version

**Dream goals.** Every goal under 0.08 xG counted as a screamer, so 49.0 % of the 1,672 matches with shots carried the "Drømmemål" tag (1,191 of 5,077 goals). Goal xG quantiles: 1 % 0.017, 5 % 0.033, 10 % 0.045. Now:
- the screamer part counts goals under 0.05 xG (`SCREAMER_XG`), each rising linearly to full credit at 0.015 (`SCREAMER_FULL_XG`; was full at 0.02, zero at 0.08). Mean screamer part over matches with a goal 0.336 → 0.168, so `MISSING_SCREAMER_BASELINE` 0.10 → 0.05;
- the tag needs a goal under 0.03 xG (`DREAM_GOAL_XG`): 192 of 1,672 matches (11.5 %), about one goal in 25. Payload field 17 is now that count (`dream_goals`, was every goal under 0.08);
- `excitement_fill.json` refit (`excitement_missing.py --export`); its screamer fill-ins and, through the screamer input, some card and momentum ones moved.

**Derby tag.** The tag and the Derby filter (Best matches, a club's exciting matches) now need a derby by geography (`DERBIES`); rivalries in `RIVALRY` (Brann-Viking, Molde-Rosenborg, ...) keep their weight in the score but no tag.

**Scale.** `EXCITEMENT_CALIBRATION.post` re-anchored on the 5,752 scored matches (2015-2026, both divisions; built as the live server builds it). The V3 fit had drifted: before this change set the median raw was 0.296 (season medians 0.287-0.311), not 0.275, so 61.8 % of matches showed 6.0 or more. After the screamer change: `med 0.292` (was 0.275), `floor 0.071` (the lowest match; was 0.065), `t10 0.730` and `a 2.8` kept (best match 0.670, 9.8).

| | old scale | new |
|---|---|---|
| 6.0 or more | 61.8 % | 51.1 % |
| 7.0 or more | 2,325 | 1,859 |
| 8.0 or more | 1,064 | 842 |
| 9.0 or more | 210 | 163 |
| range | 2.5-9.9 | 2.4-9.8 |

The pre-match scale (`pre`) is not refitted: its raw scores are not in the payload. Display only: `MODEL_VERSION` unchanged.

## Match value: researched stadium capacities (2026-12-13): display only, no version

NIFS lists today's capacity, in places with long-gone standing areas: Bryne stadion 10,000 (largest crowd since 2015: 5,500), Melløs 9,410 (3,200), Bislett 15,400 (7,012), Briskeby 8,068; 12 grounds drew more than their NIFS figure. `data/stadium_capacity.json` holds a capacity per stadium and season for all 60 grounds, with confidence and sources (3 high, 20 medium, 37 low: the low ones keep NIFS's figure or an estimate from crowds). Changes over time: Bryne 4,000 to 2024 and 5,000 from 2025; Briskeby 6,384 to 2021 and 7,800 from 2022; Nye Nadderud 8,000 from 2026. NIFS's figure stays for a stadium not in the table; a ground without a figure (5 temporary venues, 6 matches with attendance) takes the median fill part `MISSING_FILL` 0.30 instead of size alone. `MISSING_CROWD_BASELINE` 0.36 → 0.37 (median 0.369). `EXCITING_FORMAT` 5; scale med 0.284, floor 0.089, t10 0.743.

Effect is small: the largest top-150 move is Stjørdals Blink 3-2 Stabæk 2022, rank 87 → 76 (Sandskogan now 1,027, 58 % full); Bryne 3-3 Egersund 2026 rank 113 → 110 (fill 15 % → 30 %); Ull/Kisa 2-3 Kristiansund 2016 rank 107 → 99 (Jessheim 3,500 → 1,750). Median rating Eliteserien 6.3, OBOS-ligaen 5.7; 8+ 482/285; top 50: 40 Eliteserien.

## Match value: on-pitch refit, crowd from refresh (2026-12-13): display only, no version

**Why.** After the crowd, the median match was 6.6 in Eliteserien against 5.4 in OBOS-ligaen. Mean parts by league: every on-pitch part alike (tight 0.466/0.468, drama 0.381/0.395, chances 0.373/0.405, shock 0.202/0.201, cards 0.249/0.249, moment 0.276/0.270, comeback 0.089/0.093, screamer 0.159/0.165, momentum 0.467/0.472); the gap is quality 0.713/0.199 and crowd 0.543/0.188 (stakes 0.285/0.298 after the 0.8).

**Trials** (re-anchored each time; median gap, 8+ ES/OBOS, top 50 ES): current 1.2, 562/208, 44; quality 0.04 crowd 0.04: 0.9, 517/257, 42; quality 0.03 crowd 0.04: 0.8, 496/280, 40; **quality 0.03 crowd 0.03: 0.6, 487/288, 40**; quality 0.02 crowd 0.03: 0.6, 471/311, 38.

**Shipped.** `QUALITY_WEIGHT` 0.06 → 0.03, its share to the on-pitch parts (`PITCH_SCALE` 0.72/0.69); `CROWD_WEIGHT` 0.05 → 0.03. Post scale med 0.283, floor 0.078, t10 0.743. Median rating Eliteserien 6.3, OBOS-ligaen 5.7; 8+ 487/288; 9+ 94/44; top 50: 40 Eliteserien; the top three unchanged. All: 50.9 % at 6+, 1,818 at 7+, 775 at 8+, 138 at 9+.

**Refresh.** `sources/nifs.update_crowds` keeps the current season's attendance: one NIFS season list per league, only while a played match lacks attendance (a blank retried for 7 days), one match detail for a stadium new to the file. A run with nothing outstanding sends no request.

## Match value: the crowd (2026-12-13): display only, no version

Owner's choice after the trial below: a blend of size and fill, the same in the neutral score whoever wins, full for the home club's own score and half for the away club's.
- `crowd_score`: 0.5 x size (log scale, 0 at 1,000, 1 at 15,000) + 0.5 x fill (0 at 25 %, 1 at 95 %), from `data/raw/nifs_crowds.json` with today's capacity for every season; size alone where a ground has no capacity. 2020-2021 (COVID limits) and matches without attendance take `MISSING_CROWD_BASELINE` 0.36 (median of the 4,787 known, 0.355; 965 missing).
- Weight `CROWD_WEIGHT` 0.05, the other parts scaled 0.95; `AWAY_CROWD_SHARE` 0.5 in the away club's score. The browser's own scoring (matches not yet in the built file) takes the baseline. The build stamp reads the crowd file; `EXCITING_FORMAT` 4.
- Post scale re-anchored: med 0.289, floor 0.078, t10 0.742 (max 0.679 -> 9.8).

Numbers: median rating Eliteserien 6.4 -> 6.5, OBOS-ligaen 5.7 -> 5.4; 8+ 566 against 209; 9+ 114 against 29; top 50: 44 Eliteserien (was 41); 9 of the top 10 unchanged. All: 50.5 % at 6+, 1,829 at 7+, 775 at 8+, 143 at 9+. Club scores, median: home wins 0.272, away wins 0.298 (the upset credit outweighs the half crowd).

## Crowd fill for match value: data fetched, trial (2026-12-13)

**Data.** `data/raw/nifs_crowds.json` from NIFS, 423 requests at about 1 s: attendance for 5,712 of 5,752 league matches 2015-2026 (blanks mostly 2020-2021), 60 stadiums, 52 with a capacity. NIFS gives a stadium's current capacity only: one lookup per stadium and season returned the same number every season for all 60, and 27 matches drew more than today's capacity.

**Trial (not shipped).** Fill = attendance / capacity, 2020-2021 left out (COVID limits; Eliteserien median 200 and 2000). Median fill Eliteserien 0.54-0.66, OBOS-ligaen 0.26-0.35. Correlation with the current raw score 0.19 (4,670 matches), so it is mostly new information. A crowd part at weight 0.05, clamp((fill - 0.25) / 0.70), the other parts scaled 0.95, missing at the median part 0.27: median raw Eliteserien 0.301 → 0.309, OBOS-ligaen 0.274 → 0.267; top 50 Eliteserien 41 → 43. Waiting on the owner's choice of measure and weight.

## Match value: second-tier stakes at 0.8, one quality range (2026-12-13): display only, no version

**Why.** OBOS-ligaen rated higher than Eliteserien: median raw 0.301 against 0.283 (rating 6.2 against 5.7). Split by part over all 5,752 matches, the gap (+0.018) was 90 % stakes: expected stakes 0.372 against 0.285 (+0.0096 weighted), realised impact 0.310 against 0.238 (+0.0065), in every season 2015-2026. Without stakes, impact and derby the medians were 0.233 against 0.228. Club quality was normalised within each league, so OBOS-ligaen's top two counted as Eliteserien's.

**Change.**
- `LEAGUE_STAKES_WEIGHT = {obosligaen: 0.80}` scales both stakes parts (Python payload and `matchStakes` in `hero-model.js`, so the pre-match rating follows).
- `QUALITY_ELO = (1320, 1720)`: one Elo range for both divisions. Pre-match Elo is on one scale (pooled 6th-94th percentile 1326-1710; per season Eliteserien median 1582-1621, OBOS-ligaen 1366-1413), so a fixed range replaces the per-league percentiles, and the browser needs no second division.
- Post scale re-anchored: med 0.292 → 0.285, floor 0.071, t10 0.730 → 0.751 (max 0.686 → 9.8). `EXCITING_FORMAT` 3. The pre-match anchors are not refit.

**Numbers.** Median rating Eliteserien 5.7 → 6.4, OBOS-ligaen 6.2 → 5.7. 8+: 497 against 254; 9+: 90 against 37; top 50: 41 Eliteserien, 9 OBOS-ligaen. All matches: 50.8 % at 6+, 1,828 at 7+, 751 at 8+, 127 at 9+.

## Awarded results rated as played (2026-12-11): data fix, no version
- Vålerenga - Kristiansund 2025 (`4695581`) ended 3-3 on the pitch and was awarded 3-0. The ratings read it as a 3-0 home win. Sandnes Ulf - Strømmen 2019 (`2948710`, OBOS-ligaen) was a walkover, awarded 0-3, and the ratings rated it as a match. Now `normalize.matches.AWARDED_ON_PITCH` holds the on-pitch score (or none, for a walkover). Elo (`career.replay`) and the goals model (`AttackDefence.observe`) read that score, or skip a walkover. The table, points and positional odds keep the official result.
- Effect today: Elo Kristiansund +2.7, Vålerenga −2.6, Strømmen −0.4; every other club within ±0.2. Goals model, right after the match: Kristiansund attack 0.019 -> 0.032. By the end of 2026 the three goals sit in Kristiansund's finishing (−0.108 -> −0.048), so its attack is lower (0.044 -> −0.006) and attack plus finishing higher. Vålerenga's defence goes 0.004 -> 0.032. The ratings were reading a result that was not played, so this is a fix to the data and not a model change: no `MODEL_VERSION` bump.


## 🧪 More calibration data: other leagues' xG seasons, or older Norwegian seasons? (October 2026) - measured, neither worth fetching

The question: with every Norwegian xG season in hand, would the constants fit
better on other leagues' xG seasons, or the non-xG parts on Eliteserien and
OBOS-ligaen before 2015? Neither is on disk (the scraping rules forbid a
speculative backfill), so `experiments/improvements/data_volume.py` measured,
on elo-v16.0, what the 18 fitted constants gain from the data already here.

**Learning curve.** Each knob over a grid, per-match log loss of the blend, cut
into season-division blocks 2016-2026 (22; 11 with xG). A held-out block is
scored with the value picked on m random other blocks; g(m) = g_inf + c / m
fitted, so the shipped constants' estimation regret is about c / M and
doubling the blocks is worth c / (2M). That assumes the new blocks behave like
the old ones, so it is a ceiling for either source.

| knob group | blocks | doubling the blocks is worth (per match, on those blocks) |
|---|---|---|
| xG-only knobs (modern K, xG alpha, xG margin, k_shots, xG weight, finishing, keeping) | 11 | -0.00030 (k_shots -0.00023 of it; the rest within ±0.00008) |
| non-xG-only knobs (legacy K, goals-model k) | 11 | -0.00004 |
| shared knobs (home ×2, draw, rho, regression ×2, value pull, spread, blend) | 22 | -0.00029 (AD spread -0.00014, AD home -0.00012) |

The in-sample best value on all of 2016+ beats the shipped one by at most
0.00031 for any knob (keeping weight), 0.00024 for Elo home, under 0.0002 for
the rest: the constants already sit at the optimum on what we have.

**Does older data help at all?** Walk-forward from 2019, each season scored
with the value picked on its last 1 / 2 / 3 seasons or all since 2016, summed
over the 18 knobs against the shipped values: +0.00143 for the last three,
+0.00183 for all. The full history is no better than the last three seasons
(home advantage and value pull prefer the long window; spread, AD home and
the regressions the short one). Seasons further back would carry the same drift.

**Read.** Doubling the data, at best -0.0003 log loss overall (about 0.03 pp of
"better than base rates"), and only if the new seasons behaved like Norway's
2016-2026. Older Norwegian seasons: the only knobs they alone inform gain
-0.00004; the legacy-era constants do not price a single 2026 match (modern
config from 2022) and the 2014 seeds have washed out by 2016; the shared knobs
show drift, not a shortage of data. Other leagues: only the xG-structural
knobs could plausibly transfer (home advantage, draw rate and parity are
league-specific), and those are worth -0.0003 on xG matches at most, mostly
k_shots, the noisiest curve. For comparison, the data that moved the model fed
the *ratings* per match: OBOS-ligaen xG, -0.0025 overall and -0.0133 on the
matches it touched. The per-match candidates already logged are all measured
(second xG provider, cup ties as rating updates, rest days, lineups), so the
next data worth a scrape is new per-match information about these clubs, not
more seasons for calibration.


## 🧪 The re-tests parked for "once 2026 is in" (2026-12-17) - nothing ships, no version

Eliteserien 2026 finished on 13 December, so every check deferred until then was run on the full season
(5,280 matches 2015-2026 in the harness; `v9.0`). `harness.py` now reads the `vMAJOR.MINOR` numbering (it
crashed parsing `v9.0`; every such version postdates elo-v16.0). Verdicts: strict = |t| >= 2; relaxed =
walk-forward pick negative on log loss, Brier and RPS, both halves negative, OOS t <= -1.

**C. Strength shock 0.20 vs 0.25 (frozen check C; `season_check.py`, `season_sd_oos.py` now 2016-2026).**
Season odds, 10,000 runs from pre-season and each quarter, both divisions, 22 season-leagues:

| sd vs 0.20 | RPS over places (t) | log loss of the place (t) |
|---|---|---|
| 0.225 | -0.00013 (-1.65) | |
| 0.25 | -0.00019 (-1.24); Eliteserien -0.00018 (-1.06), OBOS-ligaen -0.00020 (-0.76); at mid-season -0.00027 (-2.06) | -0.00037 (-0.13) |
| 0.30 | -0.00007 (-0.23) | |
| 2026 alone, 0.25 | Eliteserien +0.00052 (worse), OBOS-ligaen -0.00020 | |
| walk-forward {0.20, 0.25}, 2019-2026 | -0.00016 (-0.94); 2019-2021 +0.00022, 2022-2026 -0.00039 | -0.00021 (-0.07); +0.00436 / -0.00295 |
| walk-forward {0.20, 0.225, 0.25, 0.30} | -0.00010 (-0.86) | -0.00039 (-0.21) |

Picks: 0.25 in 2019, 0.20 in 2020-2023, 0.25 in 2024-2026. Before (2016-2025): walk-forward RPS -0.00030
(t -1.90). Adding 2026 halved it: the one new Eliteserien season went the other way. The basin is flat from
0.20 to 0.25. The frozen rule ("stays 0.20 unless 0.25 is better on both measures") holds on the means,
both negative, but the walk-forward log loss is t -0.07 and the early half is positive, so the relaxed bar
fails. `STRENGTH_SD` stays 0.20. Re-check on 2027.

**Relegation and the rebound (frozen checks A and B; steps 9 and 10 of "Shocks, rebounds and a Markov
chain over results", `markov_h_offseason.py`, `markov_i_relknob.py`, cache rebuilt on the final 2026).**

- *A, relegated clubs' first OBOS-ligaen season.* Strømsgodset (level +3.17) residual +0.16, Haugesund
  (+1.01) +0.47, Bryne (+0.02) -0.16; mean +0.160. Slope before 2026 +0.094 per sd (n 24; +0.091 on
  23 November, the blend has moved since), pooled +0.079 (n 27). Three clubs: no test yet.
- *B, the frozen rebound term on 2026.* 480 matches: log loss -0.00071 (t -0.56), Brier -0.00071 (t -0.78),
  RPS -0.00031 (t -0.69), halves t -0.84 / +1.00. On 22 November (455 matches): -0.00084 (t -0.62). In
  sample 2016+ -0.00054 (t -1.13; was -0.00053, t -1.10).
- *Step 9, the rebound re-swept.* 231 cells, 85 % below zero; best in sample Elo-only, relegated clubs,
  150 points: -0.00027 (t -2.11), halves t -1.56 / -1.44. Walk-forward, both models, all clubs: log loss
  -0.00041 (t -0.96), Brier -0.00035 (t -1.14), RPS -0.00016 (t -1.11), halves t -0.67 / -0.70; xG matches
  -0.00018 (t -0.40). Over every family: -0.00027 (t -0.56), halves -0.81 / +0.29. Relaxed bar: misses
  by the log-loss t alone (-0.96 against -1). Still the one term here with the same sign in every cut.
- *Step 10, the relegation knobs re-tuned.* 320 cells, 42 % below zero; best in sample (Elo 0.2 / 150,
  goals 0.2) -0.00035 (t -1.02; was -0.00034, t -0.99). Walk-forward -0.00021 (t -0.60), halves
  -1.03 / +0.40, xG matches +0.00014 (was +0.00026, t +0.49, on the wider grid). Picks settle on
  (0.2, 150, 0.2-0.4) from 2020. The rebound on top of the re-tuned knobs, walk-forward: -0.00022 (t -0.72).

Nothing ships. The rebound is closest; with 2027 it gets its first fully clean season (B is frozen).

**Keeping, re-swept (`keeping_2026.py`).** The note under "Re-test over a rolling window" (re-test at
N 45-60 once 2026 is over) predates elo-v14.0, which shipped the term (window 45, weight 0.75);
`keeping_rolling.py` replaces the shipped rates and no longer passes its identity check on this model,
so the shipped knobs were swept instead: window 30 / 45 / 60 / 90 x weight 0.5 / 0.75 / 1.0, against shipped.

| setting | all 2016+ LL (t) | Eliteserien 2021+ LL (t) | Eliteserien 2026 LL |
|---|---|---|---|
| no keeping (weight 0) | +0.00050 (+1.99) | +0.00148 (+1.89) | +0.00011 |
| 45, 0.5 | +0.00012 (+1.50) | +0.00038 (+1.47) | -0.00008 |
| **45, 1.0** | **-0.00008 (-1.01)** | **-0.00027 (-1.05)** | +0.00020 |
| 60, 0.75 | +0.00019 (+0.95) | +0.00009 (+0.15) | -0.00076 |
| 60, 1.0 | +0.00015 (+0.65) | -0.00018 (-0.26) | -0.00087 |
| 30, 0.75 | +0.00036 (+1.29) | +0.00109 (+1.19) | -0.00093 |
| 90, 1.0 | +0.00031 (+1.16) | +0.00030 (+0.34) | -0.00129 |
| walk-forward from 2021 (45, 1.0 every season) | -0.00009 (-0.67), halves -0.65 / -0.29 | -0.00027 (-1.05), Brier t -0.97, RPS t -1.22 | |

The term earns its place (removing it is t +1.99). Window 45 is still best; a larger weight (the full
retune's 1.0 lead) gains -0.00009 out of sample, t -0.67 overall and Brier t -0.97 on Eliteserien, short of
the relaxed bar, and 2026 alone prefers 0.75. Longer windows only win on 2026's 240 matches. No change.

**The late damper (Rank 3, game-state xG; `late_damper_2026.py`).** Shots at a margin of two or more goals
from the 75th minute count x(1 - d) in the xG the Elo update and the goals model learn from (each side's
stored xG and npxG scaled by its damped share, one constant keeping the corpus total). Eliteserien
2020-2026, 1,680 matches with shots: the October dump (`data/raw/fotmob_match_extras.json`) stops at 168 of
2026's 240, so `shots_local.py` now takes the other 72 from `data/shots.json` (1,674 of 1,680 give the
final score). Two fixes to `shots_local.py` on the way, without which the grid did not run: its goals-model
hook was a hand copy of `observed` that missed the man advantage, `model_xg` and xT (0.059 off the
shipped model with no damper), and now goes through the shipped `observed`; and `reweigh` now scales npxG
with xG (a damped side's penalty part went negative).

| | before (elo-v15.0, 2020-2026 part-season) | now (v9.0, 2026 complete) |
|---|---|---|
| 0.5 from 75', two goals, shots matches | -0.00065 (t -1.35) | -0.00059 (t -1.15), Brier t -1.16, RPS t -1.26, halves t -1.51 / -0.20 |
| the same, all matches 2016+ | | -0.00015 (t -0.94) |
| walk-forward, planned grid (0.25 / 0.5) | -0.00042 (t -1.08), halves t -1.81 / -0.21 | -0.00035 (t -0.86), halves -1.77 / +0.05 |
| walk-forward, strength, minute, margin free | +0.00012 (t +0.14) | +0.00046 (t +0.54), halves -1.21 / +1.38 |
| walk-forward, strength only (75', two goals) | -0.00043 (t -0.55), second half +0.00041 | -0.00032 (t -0.40), second half +0.00071 |
| 2026 alone, 0.5 from 75', two goals | | -0.00037 (t -0.26) |

Two-goal margins help at every strength from 70' on; three-goal margins and from 60' do not, and 2026 alone
is worse for every three-goal or 60' cell. The walk-forward picks drift to full strength (1.0) as the
seasons add up, and the gain lives in 2020-2022: the second half is flat or positive in every family.
Strict and relaxed fail; not shipped. The parsed field the pipeline would need is not worth building on this.


## Norsk Tipping's odds logged after every match (2026-12-24): measurement only, no version

The owner's ask: a record of how the model does against odds that can actually be bet at. `refresh` now logs
Norsk Tipping's 1X2 prices before kick-off for every newly played match of both divisions into
`data/odds_norsktipping.json` (`fotmob.update_match_odds`, rules in docs/data.md). They come from
`api/data/matchOdds`, which the match page loads on its own; the page's `__NEXT_DATA__` has no odds. Checked:
the address gives the hand-read price of 2024's 4385398 (1.67 / 3.95 / 4.60) and what the page shows for
Bodø/Glimt - Vålerenga (1.13 / 9.00 / 13.50), and it has OBOS-ligaen. A price is kept only when the answer
names Norsk Tipping and FotMob has settled the market on our result, so live odds are never logged. A GitHub
runner in the US gets the same prices (checked 2026-12-24, three matches: the country is in the address). Should
that change, the refresh log says "Norsk Tipping odds stopped" and a local `refresh` within 3 days fills the gap.

`python -m elitetracker.research norsk-tipping` reads it back: log loss against Norsk Tipping and the value
test's bets at the real prices, for today's model replayed and for the odds published at kick-off
(`predict/locked_odds.json`).


## xG form against the expected chances (2026-12-28): display only, no version

The team view's xG form was K x (xG-implied score - Elo's expected score). The owner asked whether it should
use the History tab's measure (rating change minus the change the model expected). Tested on 4,008 windows
(176 club-seasons, 5 matches with xG inside a season, weights 0.2..0.6), against the mean of the next 3;
95 % ranges from a bootstrap over club-seasons:

| signal | mean per match, favourites by more than 1 expected point | r, next rating changes | r, next points - expected points | window SD |
|---|---|---|---|---|
| xG form before | **-1.21** (underdogs +1.21) | +0.115 (+0.058, +0.168) | +0.021 (-0.034, +0.076) | 3.08 |
| History measure, result included | +0.03 | +0.040 (-0.014, +0.086) | +0.017 (-0.035, +0.062) | 4.68 |
| **xG part - expected xG part (shipped)** | -0.03 | +0.100 (+0.042, +0.150) | +0.032 (-0.022, +0.082) | 1.59 |

- The old baseline marked favourites down: a side that created exactly what the model expected of a strong
  favourite passed the -1 cut-off. The new one removes that and keeps nearly all of the link to the next rating changes.
- The History measure holds the result, so it would not be xG form, and it repeats that tab's last-5 figure.
- None of the three says anything about the next matches beyond the published odds (last r column), so the
  site no longer calls xG form the signal that looks ahead.
- The expected xG part goes through a fixed line (`XG_FORM_LINE`, 0.042 + 0.777x, 2,620 matches) where
  `match_performance` refits its own each build: a rewound report may not move with later results. The fit by
  season end was 0.76-0.79 in slope from 2022 on.
- Cut-offs +-0.5 / +-2 (were +-1 / +-4): 23 % steady and 22 % strong, against 26 % and 19 % before.


## European matches: can they be priced? (2026-12-29) - research, nothing shipped, no version

The owner's idea: a club's strength from how dominant it is in its league plus the league's UEFA coefficient. Tested on
the UEFA club matches (qualifying included), walk-forward: each season 2023/24 to 2026/27 priced with weights fitted on
the seasons before it. Ordered logit on the difference in ln association coefficient, home Elo (an Elo on league matches
only, every league's mean 1500, K 20) and what earlier European results showed beyond those (club and country terms).
Scripts `fetch_europe*.py`, `europe_odds.py`, `europe_odds_checks.py`. Results from fotmob, and from PitchAPI for RUS, SCO,
SWE, SUI and TUR; xG from PitchAPI (2,601 matches). The clubs are joined through the European matches both hold.

| 3,012 matches | log loss | against coefficient + European results |
|---|---|---|
| the same odds for every match | 1.0371 | +0.0892 (t +12.3) |
| coefficient | 0.9629 | +0.0149 (t +4.0) |
| coefficient + European results | 0.9479 | |
| coefficient + table (goal difference) | 0.9522 | +0.0043 (t +1.1) |
| coefficient + home Elo | 0.9477 | -0.0002 (t -0.1) |
| **coefficient + home Elo + European results** | **0.9383** | **-0.0097 (t -4.7)** |
| the same, European results half xG | 0.9371 | -0.0108 (t -4.6) |

- The first three European matches of a club: 0.9336 against 0.9632 without its league (t -4.1). No worse than the rest.
  A club's very first (n 132): 1.0201, 0.073 better than the same odds for all (t -1.9; the rest 0.10 to 0.16).
- Uncovered leagues: 0.9160 against 0.9261 (t -2.9). Countries with no league data take the coefficient alone.
- **Norway's clubs: not shown to work.** 1.0105 (n 160), 0.014 better than the same odds for all (t -0.45), where the other
  countries with 120 or more matches gain 0.06 to 0.15. Points said 0.505, were 0.525; at home said 0.58, were 0.66
  (t +1.5), away 0.43 and 0.40. Bodø/Glimt said 0.52, were 0.61 (n 54).
- Home Elo K 10 to 40 is flat (0.9251 to 0.9258). xG in the domestic Elo not tested. No bookmaker odds to compare with.
- Extra-time matches (292) are left out: the page has no score after 90 minutes. All in as draws: 0.9550, Norway t -0.44.


## European matches, round two (2026-12-30): eleven seasons, our own ratings, turf, one scale - research, nothing published

Round one (above) had 160 Norwegian matches and could not tell its odds from the same odds for all. The data now goes back
to 2015 (nine more past leagues from PitchAPI, the rest from fotmob, coefficients from 2015): 8,559 matches after extra time
and penalties are left out, 6,619 tested walk-forward from 2018/19, 315 of them Norwegian. Rule set beforehand: beat the simple version over all
European matches, clearly beat the same odds for all on the Norwegian ones, and no longer price Norwegian home sides too low.

| `europe_odds2.py`, `europe_odds2_checks.py` | all 6,619 | against simple (t) | Norway 315 | against the same odds for all (t) | against simple (t) |
|---|---|---|---|---|---|
| the same odds for all | 1.0429 | | 1.0142 | | |
| simple home Elo (round one's best) | 0.9365 | | 0.9563 | -0.0579 (-2.7) | |
| the site's own ratings for Norway | 0.9367 | +0.0002 (+1.8) | 0.9601 | -0.0541 (-2.5) | +0.0038 (+1.9) |
| every league scaled to the same width | 0.9362 | -0.0003 (-0.5) | 0.9537 | -0.0605 (-2.8) | -0.0025 (-1.1) |
| simple + Norwegian artificial turf | 0.9359 | -0.0007 (-2.3) | 0.9430 | -0.0712 (-3.3) | -0.0133 (-2.3) |
| **width + turf** | **0.9358** | -0.0007 (-1.2) | **0.9397** | **-0.0745 (-3.4)** | -0.0165 (-2.8) |

**This season's played matches (2026-12-30, `europe_strengths.py`, `played`):** priced as they stood before kick-off, weights and goals
model from the seasons before. All 324 league-phase matches to round six: log loss 0.9145 against 1.0356 for flat odds. For the match pages.

- **Our ratings (step 2): no gain.** They are no better than a plain Elo on Norwegian results here, and a slope of their own for
  Norway changes nothing (0.9602).
- **One scale (the owner's idea): right, and it is a shift and a squeeze.** 100 points between two Norwegian clubs are worth 46 against
  Europe. With the average Eliteserien club at the site's 1650: England 1854, Spain 1808, Italy 1804, Germany 1802, France 1775, Portugal
  1749, Belgium 1733, Netherlands 1714, Denmark 1662, Sweden 1576. OBOS-ligaen's mean is 268 below at home and lands on 1526,
  by arithmetic only: its clubs hardly play in Europe.
- **Home advantage (step 3): turf, and only turf.** On artificial turf Norwegian home sides took 0.722 of the points (n 108) and were
  given 0.598, now 0.652; on grass 0.559 (n 51) against 0.585. It holds without Bodø/Glimt (0.669 against 0.583, n 62; log loss t -1.4) and in both
  halves (t -2.5 to 2021, -1.2 after). A bonus for every Norwegian home match is worse (0.9503). Rejected: the league's own home edge
  (+0.0002, t +1.7), distance (0.0), how much further north the ground is (+0.0002, t +2.1; November to March t +0.3), a home advantage
  learnt per country (+0.0005, t +2.1).
- **Breaks (step 4): rejected.** After a break +0.0002 (t +0.8), the rating counting for less after one +0.0003 (t +0.6), league matches
  in the last 60 days -0.0001 (t -0.3).
- **The page's odds** (`europe_goals.py`): two Poissons from the strength gap, refitted before each season, beat the ordered logit: 0.9335
  against 0.9349 over all; on Norway they are level (0.9435 and 0.9428). Stage chances of the six competitions of 2024/25 and 2025/26 from 5 January, said/was:
  0.17/0.15, 0.37/0.40, 0.61/0.59, 0.83/0.84, 0.94/0.94. A shock to the strengths of 0 to 0.6 moves their log loss little (the last 16
  0.338-0.341); 0.2 stands.
- **Against the rule:** the first two parts are met, the third in part (Norwegian home sides said 0.629, were 0.670).
  From 2022 on Norway beats the same odds for all by 0.033 at t -1.2 only, and Bodø/Glimt's own matches by 0.021 (t -0.4): much of the
  Norwegian gain is from before 2022 and from the others. Turf was one of 13 variants tried, so its t is flattering.
- **Known fault, not fixed:** strong home favourites are priced too low (said 0.65, were 0.69; said 0.75, were 0.80; said 0.84, were 0.90)
  and draws too high (0.228, were 0.206). First thing to try next, before bookmakers' odds as the last test.


## European matches, round three (2026-12-30): a model tuned for Europe? - research, nothing published

Question: the European odds (round two's width + turf through two Poissons) have a shape of their own, but constants copied
from the Norwegian model, and are scored mostly on qualifying. `europe_tuning.py`, walk-forward from 2018/19, 6,619 matches,
3,507 of them in the competitions proper (what the page shows), 1,360 of those in the format from 2024. Log loss of the page's model:
0.9335 all, 0.9424 proper, 0.9386 proper from 2024, 0.9436 Norway (n 315). Change against it (t):

| | all | proper | proper 2024+ | Norway |
|---|---|---|---|---|
| league Elo K 10 / 40 (20) | -0.0006 (-1.8) / +0.0012 (+3.1) | -0.0001 / +0.0005 | +0.0011 / -0.0006 | -0.0016 / +0.0026 |
| league Elo home edge 40-100, carry-over 0.7-1.0 | within 0.0003 | within 0.0002 | within 0.0003 | within 0.0002 |
| xG in the update 0 / 0.75 / 1 (0.5) | +0.0017 (+3.1) / -0.0001 / +0.0004 | +0.0023 / +0.0001 / +0.0010 | +0.0023 / +0.0008 / +0.0030 | +0.0022 / -0.0006 / -0.0007 |
| memory a season 0.55 / 0.85 (0.7) | +0.0003 / +0.0008 | +0.0010 / 0.0000 | +0.0009 / -0.0005 | -0.0012 / +0.0025 |
| club step 0.15 / 0.28 (0.2) | -0.0005 (-1.4) / +0.0021 (+4.3) | -0.0010 (-1.8) / +0.0029 | -0.0016 (-1.9) / +0.0033 | -0.0044 (-2.5) / +0.0069 |
| goals steeper with the gap (gap x its size) | -0.0010 (-3.1) | -0.0015 (-3.3) | -0.0015 (-1.5) | +0.0012 (+0.8) |
| fewer low draws, rho 0.08 | -0.0009 (-1.8) | -0.0013 (-1.9) | -0.0032 (-2.9) | -0.0026 (-1.1) |
| temperature on the odds, fitted before each season | -0.0012 (-3.0) | -0.0014 (-2.7) | -0.0024 (-1.9) | +0.0027 (+1.3) |
| goals fitted on the competitions proper alone | -0.0003 (-0.6) | -0.0005 (-0.9) | 0.0000 | -0.0003 |
| **steeper, club step 0.15** | -0.0017 (-3.6) | -0.0029 (-4.3) | -0.0033 (-2.7) | -0.0032 (-1.5) |
| **steeper, club step 0.15, rho 0.08** | **-0.0026 (-3.6)** | **-0.0041 (-4.1)** | **-0.0064 (-3.8)** | -0.0057 (-1.7) |

- **The copied constants stand.** None of K, home edge, carry-over, xG share, memory or country step gains when picked walk-forward.
- **The shape does not.** Favourites want a steeper curve, a club's own European results a smaller step. Both halves gain (the bold last row
  -0.0022 / -0.0029, t -2.0 / -3.1; seven of nine seasons). Picked each season from 2021 among all 18 joint settings, on the seasons
  before: all -0.0013 (t -1.3), proper -0.0025 to -0.0037 (t -1.8 to -2.6), proper 2024+ -0.0060 to -0.0063 (t -3.3). So a good part
  of the in-sample gain survives, not all.
- Said/was in the competitions proper, before and after: draws 0.231 and 0.212, were 0.205; home sides given 0.65: 0.68 both times; given 0.84:
  were 0.89, now 0.83 and 0.88. The favourites' fault is smaller, not gone.
- **Against Norsk Tipping** (`europe_market.py`, `europe_market_shape.py`; all the odds in, 30 December 2026): 3,084 matches from
  February 2023, margin 9.3 %. Norsk Tipping 0.9042, page 0.9271 (+0.0229, t +5.3), tuned 0.9234 (+0.0193, t +4.5). In the competitions
  proper (1,822): 0.9146, 0.9420, 0.9365; tuned less page -0.0055 (t -3.8). Norwegian clubs (162): 0.9695, 0.9994, 0.9969
  (tuned +0.027 on Norsk Tipping, t +1.3); their points said 0.511, Norsk Tipping 0.501, were 0.522. The best mix has 0.15 (page) or
  0.20 (tuned) of our model. For scale, Eliteserien is level with Norsk Tipping and OBOS-ligaen +0.007 behind.
- **The rho part holds.** On top of steeper goals and the club step of 0.15, rho 0.08 gives -0.0023 in the competitions proper; by season
  2022-24 / 2024/25 / 2025/26 / 2026/27: +0.0001 / -0.0026 / -0.0040 / -0.0022. Draws were fewer than Norsk Tipping said too, every
  season (by 1.9 / 3.9 / 5.5 / 2.9 points; page 1.6 / 3.8 / 5.0 / 3.7, tuned -0.3 / 1.8 / 3.1 / 1.8). 0.12 is a hair better (-0.0004)
  and worse in the oldest seasons, so 0.08 stands. These matches are among those the shape was picked on.
- **Verdict:** tune the shape, not the constants, and only for Europe: steeper goals, the club step of 0.15 and rho 0.08. It takes a sixth
  of the gap to Norsk Tipping, no more. The page's chances of each place (shown since 30 December 2026) would take it as it is; match
  odds would stand 0.02 behind the bookmaker's, nearly three times OBOS-ligaen's gap, and showing them stays the owner's call.


## European matches, round four (2026-12-30): level with Norsk Tipping? - research, nothing published

Goal, the owner's: level with the bookmaker. **Not reached on football data alone; about reached if the model may read the bookmaker's odds
on earlier matches**, which this project's model does not do. That choice is the owner's. `europe_level.py` (model in `europe_state.py`), 2025/26
and 2026/27 each priced from the seasons before, 1,516 matches from July 2025 with odds. Log loss, and the distance to Norsk Tipping with its
margin taken out by the power method (its proportional odds in brackets):

| | all 1,516 | competitions proper 833 | 2025/26 proper 516 | 2026/27 proper 317 | qualifying 683 | Norwegian clubs 84 |
|---|---|---|---|---|---|---|
| Norsk Tipping | 0.9058 | 0.9030 | 0.9222 | 0.8717 | 0.9093 | 1.0299 |
| the page | +0.0247 (t +3.5) | +0.0274 (t +3.3) | +0.0160 (t +1.6) | +0.0458 (t +3.2) | +0.0215 (t +1.8) | +0.0276 (t +0.9) |
| **round four** | **+0.0160 (t +3.0)** [+0.0130] | **+0.0108 (t +1.8)** [+0.0077] | +0.0027 (t +0.3) | +0.0241 (t +2.4) | +0.0223 (t +2.4) | +0.0272 (t +1.2) |
| ... reading earlier odds | +0.0073 (t +1.6) [+0.0043] | +0.0018 (t +0.4) [-0.0014] | -0.0041 (t -0.6) | +0.0113 (t +1.4) | +0.0141 (t +1.7) | +0.0408 (t +1.7) |

Against the page: round four -0.0087 (t -1.9) over all, -0.0165 (t -2.8) in the competitions proper; with earlier odds -0.0174 (t -3.0) and
-0.0256 (t -3.4). Not telling two models apart is not the same as level: with earlier odds the 95 % range is -0.002 to +0.016 over all and
-0.007 to +0.011 in the competitions proper.

**What is new.** (1) Two Kalman filters instead of an Elo, a coefficient and a fixed step: each league by itself, then what a club is in Europe
beyond that and each league's level, every part with how well it is known. (2) xG in the league matches of 26 countries
(`fetch_europe_home_xg.py`, 30,534 matches from 2021). (3) The first leg's lead (-0.05 a goal: the side ahead eases off) and the share of its
usual starters a side sends out (weight 0.39; `fetch_europe_lineups.py`, 33,135 matches; competitions proper only, PitchAPI has no
qualifying). (4) A level of goals per competition and club. The settings and the weights in (3) are fitted to Norsk Tipping's chances on earlier seasons,
as v8.1's and v9.0's weights were to closing odds; goals and draws to results. No odds are read when a match is priced.

- **The draws (the owner's question).** Matches that went to extra time were left out of every round before this. Their 90 minutes follow from the first
  leg; 417 are back in, and draws in second legs go from 20.0 to 22.4 %. So part of round three's rho 0.08 was fitted to missing matches.
  The rest is real: league phase from 2024 (n 1,116) 18.8 % draws, page 22.5, Norsk Tipping 21.4 (z -3.0); Champions League 15.4 / 22.2 / 20.2, with
  goals up from 3.09 to 3.42 a match; Conference League 21.0 / 21.4 / 21.3. Now said 20.7, were 18.1 (from July 2025, proper).
  FotMob has no odds for the extra-time matches, so a comparison on second legs with odds is skewed; on all other matches +0.0145 (t +2.4), and +0.0053 (t +1.1) with earlier odds.
- **Added one at a time**, all / proper: filters and goal level 0.9241 / 0.9185, draws in the competitions proper 0.9239 / 0.9183, first leg
  0.9241 / 0.9178, line-ups 0.9217 / 0.9135. The line-up is known an hour before kick-off, so odds shown days ahead stand at the third figure.
- **What the bookmaker knows beyond this:** about 29 % of what is left is a club's level over a season. It rates Real Madrid, Manchester City, the Turkish
  clubs and Celtic higher, Omonia, Pafos and Viking lower. Reading earlier odds gives us that part. Its noise at 0.05 and 0.12 gives the same within 0.0003.
- **Rejected, change in log loss on the test matches:** squad value beyond the club's strength +0.0004 over all (t +0.4) and +0.0010 proper, value of the eleven +0.0010
  and +0.0014 (the open CC0 dataset `transfermarkt-datasets`, which stopped in June 2026, so nothing for 2026/27; no Transfermarkt requests); the starters' earlier clubs
  +0.0001; idle weeks, the strength of the home ground, a club's long record in Europe: nothing. Turf for the Norwegian home sides: worth 0.33 before
  2025/26 and 0.00 before 2026/27, +0.0003, not used.
- **Not decided:** a fifth of round three's odds mixed in, the weight from 2024/25's results: -0.0019 (t -2.1) over all, -0.0043 (t -2.3) in qualifying,
  -0.0005 proper. By the distance to the bookmaker the weight is 0, and the idea came from the test matches.
- **Weak points.** The test matches were looked at again and again while this was built, so the gains flatter; the settings themselves were picked on
  matches to June 2025, but the rule for clubs of a lower division came from Torreense in autumn 2026. 2026/27 is clearly worse than 2025/26 beside the bookmaker, and no
  data fault was found that explains it. Norwegian clubs gained nothing (n 84): they lost 0.011 in the step that added the
  Norwegian leagues' xG and the lower-division rule and settled the numbers again, and which of the three did it was not tested.
  The rejected tests were run from throwaway scripts; the two above are what is kept.
- **Verdict:** better than the page's odds, most clearly in the competitions proper, and it can ship by the relaxed bar. Level with Norsk Tipping needs either its earlier odds
  or something as current as them about each squad.


## European matches, round five (2026-12-31): independent of the odds, and every signal asked for - research, nothing published

**The owner's rule (30 December 2026):** odds may be a starting point, no more; the model stays independent. So round four's version that reads earlier
odds is dropped and its code removed (commit c588631 has it), and every weight is now fitted to results, from plain starts. The strengths' own numbers began at round
four's (settled by the distance to the odds to June 2025) and were moved from there by results. Everything was chosen on 2018/19 to 2024/25 (5,372 matches), then
2025/26 and 2026/27 were looked at once with this model (rounds three and four had looked at them before). `europe_level.py`, with `final` for the last two seasons.

| against Norsk Tipping, power [proportional] | all | competitions proper | qualifying | Norwegian clubs |
|---|---|---|---|---|
| Feb 2023 to June 2025: the page | +0.0305 (t +4.7) [+0.0240] | +0.0333 (t +4.6) | +0.0256 (t +2.1) | +0.0298 (n 78) |
| **round five** | **+0.0119 (t +2.4) [+0.0055]** | +0.0127 (t +2.4) [+0.0095] | +0.0106 (t +1.0) | +0.0401 (t +1.3) |
| From July 2025 (n 1,516): the page | +0.0247 (t +3.5) [+0.0217] | +0.0274 (t +3.3) | +0.0215 (t +1.8) | +0.0276 (n 84) |
| **round five** | **+0.0151 (t +2.9) [+0.0121]** | **+0.0107 (t +1.9) [+0.0076]** | +0.0204 (t +2.2) | +0.0197 (t +0.8) |

Against the page: -0.0123 (t -4.7, n 5,002) on the seasons it was chosen on, -0.0088 (t -1.9, n 1,617) on the last two; competitions proper -0.0139 (t -3.7) and
-0.0164 (t -2.6); qualifying -0.0105 (t -2.9) and -0.0005 (t -0.1). Proper in 2025/26 +0.0091 (t +1.2) and 2026/27 +0.0133 (t +1.5) behind Norsk Tipping. **Not level.**

**In** (log loss without it, all / proper, seasons chosen on; then the last two):
- What the eleven are worth: a ridge on all 33,097 line-ups since 2021, league and Europe at once, 20,702 players, their clubs and leagues; a player who changes club ties the leagues
  together. +0.0003 / +0.0006 (only 2022 on has line-ups; -0.0025 proper in 2023-25 when first tried, t -2.0, the same way in 28 settings); +0.0014 / +0.0026.
- Squad price beyond the club's strength (`fetch_europe_values.py`, the CC0 dataset; squads of 2026/27 from PitchAPI's match squads at June's prices): +0.0004 / +0.0008; +0.0007 / +0.0022.
- A lead at home says more in a strong league: +0.0005 / +0.0007; -0.0001 / -0.0013, so not confirmed.
- Goals beyond expected in the club's last European matches: +0.0002 / -0.0001; -0.0004 / -0.0002, not confirmed.
- The first leg's lead +0.0003 and usual starters +0.0002; +0.0015 and +0.0013. From a start at zero, results find the weights the odds had given (0.31 for 0.39, -0.03 for -0.05).
- Artificial turf for Norwegian home sides: +0.0007; +0.0005. Said 0.614, were 0.735 (n 66).

**Out**, change in log loss on 2018/19-2024/25 when added (none reaches -0.0003 with |t| 2):
- **Weather at kick-off** (Open-Meteo, `fetch_europe_weather.py`): temperature, frost, heat above 25, rain and wind, on the home edge, the goals and the favourite: -0.0001 to +0.0003.
  Goals beyond expected and rain r +0.027 (t +1.9), temperature t +0.7, wind t +0.1.
- **Climate:** a visitor from a warmer or colder place, that month or over the year, or beside the day's own temperature: 0.0000 to +0.0002. Height above the sea: 0.0000 to +0.0001.
- **Time of year:** home edge in July-August, November-February and March-May, clubs of summer leagues in each part of the year: -0.0003 to +0.0002.
- **Rest:** days since the last match, 3 or fewer, none for 14 or 28 days, matches in 14, 30 and 60 days, a league match within 3 days after: -0.0003 to +0.0005.
- **Travel and ground** (`fetch_europe_clubs.py`, 591 clubs): distance -0.0003 (t -0.6; -0.0012 to 2021, +0.0007 after), time zones, latitude, ground size, turf outside Norway
  (0.0000, 369 matches): nothing. **A new coach** since last season +0.0001 (t +0.5).
- Second legs, knockouts and the season without crowds on the home edge; form in the league (-0.0006, t -1.0); finishing beyond xG; a faster, a slower, an xG-only and a goals-only
  rating beside this one: nothing. A fifth of round three's odds mixed in: -0.0008 (t -1.6).
- **Weak points.** Norwegian clubs are 0.011 worse than the page on the older seasons (t +0.8, n 231) and 0.008 better on the last two (n 84): bolder on favourites, no lean for or
  against them. Squad prices stop in June 2026. The eleven is known an hour before kick-off, so odds shown earlier lose the players and the usual starters. PitchAPI has no line-ups for qualifying,
  where the last two seasons gained nothing on the page.

## European matches: round five on the page (2026-12-31)

**Change.** `europe_strengths.py` makes `data/europe_strength.json` from round five's model, and `simulation/europe.py` takes its
parts: a pace per club (its matches have more or fewer goals), the doubt about the clubs in each match's odds and not only in the
forecast (`shock`), and the low scores and the draws moved to what the competitions have (`rho`, `draws`). A file without them
gives plain Poissons over the shock. No odds are read. No `MODEL_VERSION`: a model of its own.

**Left out:** the two line-up signals (usual starters, player ratings), not known days ahead, and the first leg's lead, which
belongs to one tie. Competitions proper, log loss against Norsk Tipping (power) and against the old page:

| | n | Norsk Tipping | the old page |
|---|---|---|---|
| 2022/23-2024/25, all of round five | 989 | +0.0127 (t 2.4) | -0.0206 (t -3.7) |
| the same, what the page can have | 989 | +0.0162 (t 2.8) | -0.0171 (t -3.2) |
| 2025/26-2026/27, all of round five | 833 | +0.0107 (t 1.9) | -0.0167 (t -2.6) |
| the same, what the page can have | 833 | +0.0170 (t 2.5) | -0.0104 (t -1.7) |

So the line-ups are worth 0.006 on the last two seasons, and the page is 0.017 behind Norsk Tipping where it was 0.027.

**The goals.** Fitted to results alone the model said 2.2 goals a match (2018-2024) where 2.9 were scored: results hardly say how
many goals there are, and the page shows them. The level and the pace are now fitted to the goals, the rest to the results, in
turn. The odds do not move: competitions proper -0.0003 (t -0.9) on 2019/20-2024/25 and -0.0000 (t -0.1) on the last two seasons;
with qualifying -0.0006 (t -1.6) and +0.0007 (t +1.9). Said against scored: 2.78 / 2.89 in 2025/26, 2.93 / 3.24 in 2026/27.

**This season's played matches, as they stood, old -> new:** Champions League 0.9072 -> 0.8625, Europa League 0.9692 -> 0.9503,
Conference League 0.8665 -> 0.8637 (108 each).

**The forecast's spread** (`shock`) follows from the model's own doubt, not from a fit to places. Checked on the league phases of
2024/25 and 2025/26 played out from 5 January (288 chances of the top 24 and the top 8): log loss 0.2316, against 0.2377 without it and
0.2267 with 1.4 times as much. Kept at 1. (Run before the goals were refitted.)

**What moved:** Viking's top 24 57.6 -> 47.4 %, Bodø/Glimt's 44.0 -> 38.1 %, Brann's last 16 39.9 -> 36.1 %, Lillestrøm's top 24 0.4 -> 0.3 %.
Bodø/Glimt - Atlético Madrid 45.7 / 24.9 / 29.3 -> 39.2 / 26.5 / 34.3 %. The entertainment ratings stay close to what they were
(correlation 0.90, 0.84 and 0.95 in the three competitions).

## The bookmakers, without leakage (2026-12-31) - measurement only, no version

**Behind, by about 0.011 to 0.013 log loss.** The owner asked for a proper test with no leakage. Every comparison before this one replays
constants over the seasons they were fitted on; two terms (stakes v8.1, starting XIs v9.0) were even fitted to the close. Here every constant of
v9.1 is refitted before each season on results of earlier seasons only. Protocol `experiments/improvements/market_oos.md`, committed before any number
(4c27bee), code and the hashes of the odds before scoring (85e16b4). Scripts `market_oos.py`, `market_oos_published.py`, `market_oos_score.py`.

Log loss against the closing odds (power), Eliteserien 2021-2026, n 1,440, 95 % range over match days:

| | log loss | against the close (0.9639) | |
|---|---|---|---|
| **rebuilt each winter from the past (the test)** | 0.9764 | **+0.0126 [+0.0038, +0.0210], t +2.8** | behind |
| the same without line-ups | 0.9765 | +0.0126 [+0.0039, +0.0210] | behind |
| Elo, goals model and xG only | 0.9831 | +0.0192 [+0.0102, +0.0283] | behind |
| v9.1 as it is (seen these seasons) | 0.9615 | -0.0023 [-0.0100, +0.0051] | flattered |
| the test's own fit, let loose on the test seasons | 0.9558 | -0.0081 [-0.0162, -0.0001] | flattered |

- **Hindsight is worth more than the gap.** The same engine and fit go from "ahead at t -2.0" to "behind at t +2.8" when the test seasons are taken away:
  0.021. v9.1 is 0.0149 better than the honest rebuild; how much of that is hindsight and how much its more careful constants cannot be split on old matches.
- Behind in all nine seasons 2018-2026 (+0.005 to +0.038; 2018-2026 together +0.0143, t +4.0). It still gets 86 % of what the close gains on the same odds for every match (1.0541).
- **Norsk Tipping 2023-2026:** Eliteserien +0.0132 [+0.0025, +0.0238] (n 955; v9.1 replayed +0.0005), OBOS-ligaen +0.0176 [+0.0064, +0.0285] (n 959; +0.0074).
  Norsk Tipping and the close are level with each other (+0.0002).
- **It adds nothing to the bookmaker.** The weight on the model beside the close, picked on earlier test seasons, is 0 every season, and 0 beside Norsk Tipping in both
  divisions. The 0.45 and 0.20 found before were hindsight.
- **No betting profit shown.** Edge 3 % or more, flat: closing prices +1.8 % [-8, +12] (v9.1 replayed +14.1 %), Norsk Tipping Eliteserien +2.1 % [-10, +15] (+12.8 %),
  OBOS-ligaen -12.6 % [-24, -1]. The 6 % rule at Norsk Tipping: +1.8 % [-13, +17] (replayed +16.1 %).
- **As committed at the time** (each match since 9 August 2026 priced by the code and data on main at its kick-off, 69 commits; the 24 the site logged itself agree within 0.005):
  Eliteserien +0.0271 on the close [-0.0001, +0.0556] (n 113), OBOS-ligaen -0.0141 on Norsk Tipping [-0.0545, +0.0215] (n 111); both on Norsk Tipping +0.0063 [-0.0153, +0.0285]. Too few to settle anything.
- **Not the fitting's fault** (tried afterwards, all blind to the season they price): a term must earn 4 instead of 1 +0.0199, Eliteserien alone +0.0159, recent seasons
  weighted up +0.0135, the mean of all eight fits +0.0108 [+0.0021, +0.0193]. Squad values of the season before instead of two before: +0.0129.
- **The proof of no leakage:** on 54 random days everything from that day on was replaced by noise: 0 of 235,014 odds up to the day moved. Two planted leaks were caught. At v9.1's settings the
  engine is the shipped model to 5e-16.
- **What past seasons asked for:** xG only from 2023 (in 2024 through Elo alone), xT from 2025, line-ups from 2026. The offseason pull on Elo, the keeper, red cards, penalties at 1.5 and the 1.10 spread were never picked.
- **Limits.** The list of terms comes from work on all these seasons (at most the 0.007 between the test and the plain model). xG and xT are the providers' numbers of today. The surface table and the
  European places were not scrambled. One season (480 matches) has a standard error of about 0.008, so 2027 alone will not settle a gap of 0.012.
- **Found on the way.** (1) `benchmark` scores Vålerenga - Kristiansund 2025 as the awarded 3-0; odds are settled on the 3-3 played, as here. (2) The line-up replay learns match by match, so a sold
  regular's rating from the same day can reach his old club's odds: 80 matches, at most 0.0016, history only. (3) `harness.py` lacks the play-offs in the Elo replay (v6.0) and fails its own identity check (0.03), so tests run
  on it since then compared with a slightly different model. None fixed here.

**Closer over time? Not in Eliteserien** (looked at afterwards). The gap to the close moved -0.0004 a season over 2018-2026 [-0.0031, +0.0024]; 2021-2023 +0.0126,
2024-2026 +0.0125. OBOS-ligaen on Norsk Tipping -0.0086 a season [-0.0178, +0.0006]: +0.022, +0.032, +0.017, -0.001. What the added terms give over the plain
model grew by 0.0022 a season [0.0004, 0.0040], from nothing in 2018-2021 to 0.017 in 2026.

**On the page again.** The owner took the bookmakers off the model view on 30 December and asked for them back with these figures. `research.track_record` reads
`data/leak_free_odds.json` only: season tables, bets, the odds as they stood at kick-off, two key figures. Left off because they rest on the replay: the closing
odds in the calibration table, their line in the version chart, "gap closed since v1" and the Kelly bankroll.

**Rule from now on:** a claim about a bookmaker comes from `market_oos.py` or from odds logged before kick-off, never from a replay of the shipped constants.


## European qualifying on the page (2026-12-31): display only, no version

**Change.** `sources/europe_qualifying.py` reads UEFA's three qualifying competitions from fotmob into `data/europe_qualifying.json`: 214 ties, 428
matches and 195 clubs in 2026/27. The rounds stand before round 1 under Matches, every match has a page (result, other leg, the clubs' matches
before it), and a Norwegian club has its way through on its card. One knocked out in qualifying has a card of its own. From July the new season
opens on its qualifying alone. It replaces the 20 matches typed into `europe.json`, which agree with it to the last goal.

**Checked.** Who goes on (the total, or the club fotmob says a shoot-out knocked out) and where a club knocked out goes next (from the Champions
League's to the Europa League's, from there to the Conference League's) puts all 66 clubs that came through in the league phase they are in, and
none of the other 129 in one (`test_the_seasons_file_agrees_with_the_league_phases`).

**Not in it.** Odds: `europe_strength.json` has the league phases' clubs alone, and the odds wait for the trees (open item). Line-ups, shots and
statistics: a fotmob page per match, against the scraping rules.

## Everything European in the scheduled refresh, and no more than needed (2026-12-31): display only, no version

**By itself now.** The crests of the qualifying's clubs (a command before) and who went on after a shoot-out (by hand before: PitchAPI has it
neither in the list, the match, the events nor the shots; fotmob's league page has, checked on Liverpool - Paris Saint-Germain 2025).

**Asked less.** A result just over reads its own competition's list, not all three; one missing after 12 hours waits for the 06 and 18 UTC checks, as the
Norwegian leagues' do (it was every run for two days); a competition whose final is played, and the new season before 20 August, are not asked
about; a match without shots yet costs one request a run, not nine; one whose pages still fail after a week is let go (it was asked for ever).
Booked run by run: 19 to 22 January 2027, 54 matches, 27 list requests against 39 before and no result missed; two July days 0 against 12.

**Fixed on the way.** A season without a Norwegian club in a league phase would have kept last season's page. A side not known yet, a
qualifying round or a bad kick-off in PitchAPI's list would have stopped the site's build, and every deploy with it; a list cut short would have
taken the results with it. Such lists are now refused or cleaned, what the pages cannot be made of is put back, an error in a European step does
not stop the Norwegian leagues, and with fotmob down the European matches (and what else came before) are still stored and pushed.

**Still by hand.** `europe_strength.json`: a new season's clubs, and strengths newer than `asof`, need the research data and `europe_strengths.py`. Until then
the page has no odds for them.

## The line-ups of the qualifying matches (2026-12-31) - not shipped

PitchAPI has no line-ups for qualifying, so round five knew the usual starters and the player ratings there only from the clubs' other matches.
Fotmob's match pages have them: 2,489 matches since 2021 asked for, 128 without line-ups, 2,307 joined to ours, 94 % of the players matched
to PitchAPI's by name. `europe_qualifying_lineups.py` adds them to the two line-up signals, refitted on the past as before. Log loss against round
five, in the qualifying matches that have line-ups:

| | to 2024 (1,449) | 2025-2026 (858) | Norsk Tipping, 2025-2026 (683) |
|---|---|---|---|
| now | 0.9388 | 0.9619 | +0.0204 |
| with the usual starters | +0.0010 (t +1.5) | -0.0006 (t -0.5) | +0.0203 |
| with the player ratings | +0.0006 (t +0.6) | -0.0000 (t -0.0) | +0.0200 |
| with both | +0.0017 (t +1.4) | -0.0004 (t -0.2) | +0.0201 |

The competitions proper do not gain either (both: +0.0007 to 2024, +0.0002 after). **No.** Even with these line-ups both
clubs' usual starters are known in only 1,420 of the 2,307 matches. The 2025-2026 matches were looked at once with a
sixth of the line-ups in, before the earlier seasons; nothing was chosen on it. Even a gain would have come an hour before kick-off, too late for
odds shown days ahead.

## v10.2: the leagues' levels in the ratings, faster and further apart from the start (2027-01-02)

**Shipped** on the owner's go-ahead from the test below: `Q_LEVEL` and `LEVEL_COEFFICIENT` doubled, **in the ratings' run alone** (`RATED_LEVELS`).

- **Why not in the odds of UEFA's matches.** The test below scored their gap by itself. Made as the site makes them (`europe_strengths.py`'s walk forward: every season's weights from the six before it, squad prices, turf, first legs), the new levels give
  +0.00026 (t +0.6) on 2022/23-2026/27 (4,278 matches; proper -0.00005, qualifying +0.00059) and +0.00005 (t +0.1) on 2018/19-2021/22: the fitted weights had made up for it already. Norwegian clubs -0.00424 (t -2.2, n 212), one of several
  groups looked at. So the odds, their weights and trees stand, and `data/europe_strength.json` is the same to the byte.
- **The ratings:** -0.00053 log loss on the judging seasons (t -1.2), -0.00234 (t -2.5) on the choosing ones. Strict: not proven. Relaxed: ships.
- **The Norwegian odds** on the version table's 4,800 matches +0.00002 (t +1.6), on the xG seasons +0.00001: nothing.
- **What moves:** Bodø/Glimt 1934 -> 1938, Viking 1842 -> 1846, Rosenborg 1764 -> 1767, Bayern München 2124 -> 2129, Sabah FK 1769 -> 1765; the largest of all clubs 40. Norway's level early in 2016 +37 -> +43, in 2022 +96 -> +104, in 2026 +128 -> +135.
- `europe_goal_share.py`, `europe_level_speed.py` and `rating_drift.py` start from v10.1's run: use commit 6a1436d. `europe_strengths.py` and `europe_qualifying.py` do not start since v10.1, which took `xg_implied_score` out of
  `model/elo.py` (`europe_odds.py` imports it); here it was run with a stand-in for that name. To be mended before next summer's weights.

## Leagues' levels in Europe: faster, or further apart from the start? (2027-01-02) - tested, a small gain, shipped in v10.2 for the ratings

**Asked.** The owner, after the section below: the stronger leagues' clubs still beat the others by more than expected. Code, and the rule written before the scores: `experiments/improvements/europe_level_speed.py`. `Q_LEVEL` times 1 to 32 and
`LEVEL_COEFFICIENT` times 1 to 3, 24 settings, every UEFA match with the qualifying. Chosen on 2016/17-2021/22 (4,184), judged on 2022/23-2026/27 (4,278). Log loss against live:

| speed, start | ratings, chosen on | ratings, judged on | the odds' run, chosen on | the odds' run, judged on |
|---|---|---|---|---|
| x1, x2 (the odds' pick) | -0.00222 (t -2.4) | -0.00031 (t -1.1) | -0.00221 (t -2.5) | -0.00026 (t -0.9) |
| x2, x1 | -0.00028 (t -0.8) | -0.00035 (t -0.9) | -0.00014 (t -0.4) | -0.00010 (t -0.3) |
| **x2, x2 (the ratings' pick)** | **-0.00234 (t -2.5)** | **-0.00053 (t -1.2)** | -0.00216 (t -2.4) | -0.00025 (t -0.6) |
| x4, x2 | -0.00173 (t -1.5) | +0.00007 (t +0.1) | -0.00135 (t -1.2) | +0.00056 (t +0.7) |
| x8, x2 | +0.00008 (t +0.1) | +0.00165 (t +1.3) | +0.00066 (t +0.4) | +0.00232 (t +1.9) |

- **Twice as fast is the most it takes;** from four times on it is no better, from eight worse.
- **The wider start is the surer half,** and mostly about the first years: -0.0073 in 2016/17 and -0.0031 in 2017/18. The pick is better in nine of eleven seasons, 2018/19 and 2025/26 the other way.
- **The surplus** of the 28 leagues against the others (`europe_level_surplus.py`, after the scores), goals a match: 2015-2018 +0.16 -> -0.01, 2019-2022 +0.14 -> +0.07, 2023-2026 +0.18 -> +0.13 (+-0.05 to 0.06). The early gap is gone, two
  thirds of today's is left: that one is not the levels' speed.
- **Today's ratings** barely move: Bodø/Glimt 1934 -> 1938, Viking 1842 -> 1846, Bayern München 2124 -> 2129, Sabah FK 1769 -> 1765. Norway's level 137 -> 143. It is the history that changes.
- **The Norwegian odds,** 2021 on: +0.00001 (t +0.2) in Eliteserien, +0.000003 in OBOS-ligaen: the same.
- **Verdict.** Better on the judging seasons in the ratings and in the odds' run; by the letter the Norwegian odds are a hair on the wrong side, which is nothing. Strict: not proven (t -1.2). Relaxed: may ship, MINOR. The owner's call.

## Do rating changes that are not zero-sum move the ratings over the years? (2027-01-02) - measured, nothing changed

**Asked.** The owner, on v10.1, where a match moves its two clubs by different amounts (this season in Europe: 8.5 points a club on average, the two 3.5 apart; over 752 matches the changes add up to +124). Code: `experiments/improvements/rating_drift.py`,
the live filters on made-up worlds where no club ever gets better or worse, and on the results since 2015.

| made-up worlds, 60 seasons | mean rating against the truth, year 5 to 60 | spread, ratings / true, year 60 | error of one club, year 10 / 60 |
|---|---|---|---|
| Norway, first division (40 worlds) | +12 points, +0.29 a year (t +10) | 94 / 93 | 17 / 20 |
| Norway, second division | +14, +0.30 a year (t +9) | 70 / 65 | 17 / 18 |
| Europe, twenty leagues (10 worlds; no promotion) | 0.0 | 164 / 160 | 34 / 33 |

- **No runaway.** What one club gains beyond what the other loses is taken from the rest: the countries' levels add up to the same whatever happens (on the real results a mean of -33 to -34 points in every year 2015-2026). The winter pulls the form at home, and the
  clubs' own ratings in Europe, towards the mean. Norway's 0.3 points a year comes from the clubs that go up and down.
- **But the numbers have risen.** The 28 leagues with results in every year went from a mean of 1569 to 1661, Eliteserien from 1545 to 1669, its league's level +43 to +137. The other 26 countries went from -131 to -197: the gap opened, the total stood still.
- **The results ask for it.** The 28 leagues' clubs beat the others by more than expected in every period: +0.19 +-0.06 goals a match 2015-2018, +0.16 +-0.06 2019-2022, +0.18 +-0.05 2023-2026. So the levels began too close together and move too
  slowly; some 30 points of gap are still missing, and the strong leagues' ratings will go on up for that reason alone. Norway against all: +0.12 +-0.14, nothing sure.
- **What it means.** Clubs on the same day compare well. A rating of 2015 against one of 2026 does not quite: part of the rise is the scale finding its place. Not tested: faster levels (`Q_LEVEL`) or a wider start (`LEVEL_COEFFICIENT`).

## Should goals count more in a European match's rating change? (2027-01-02) - tested, nothing changed

**Asked.** The owner, on Viking - Bayern München 3-3 (xG 0.6-3.5), which moved Viking by 0.0 and Bayern by +0.4: it looks wrong. Live, a match in Europe shows 34 % goals and 66 % xG (`europe_rating.E_XG`). Code, and the rule written
before the scores: `experiments/improvements/europe_goal_share.py`. Seven shares, each at five sizes of the noise, through the live run over every club in Europe; log loss of the next matches in the league phases and knockouts, the seasons
with xG. Chosen on 2021/22-2023/24 (1,218 matches), judged on 2024/25-2026/27 (1,386). Against live, at the live noise:

| goals' share | chosen on | judged on | qualifying, 2021 on (2,489) | Viking, Bayern after the 3-3 |
|---|---|---|---|---|
| 20 % | -0.00007 (t -0.2) | +0.00085 (t +1.8) | +0.00003 | -3.4, +2.9 |
| **34 %, live** | 0 | 0 | 0 | 0.0, +0.4 |
| 45 % | +0.00019 (t +0.7) | -0.00044 (t -1.3) | 0.00000 | +2.6, -1.4 |
| 55 % | +0.00047 (t +0.9) | -0.00068 (t -1.0) | +0.00004 | +5.0, -3.2 |
| 65 % | +0.00085 (t +1.1) | -0.00076 (t -0.8) | +0.00011 | +7.3, -4.9 |
| 80 % | +0.00156 (t +1.3) | -0.00058 (t -0.4) | +0.00022 | +10.8, -7.4 |
| 100 % | +0.00252 (t +1.6) | -0.00003 (t 0.0) | +0.00047 | +15.4, -10.8 |

- **No, by the rule.** The choosing seasons pick fewer goals, not more (20 % with half the noise: -0.00114, t -1.1), and that fails on the judging seasons (+0.00091, t +0.9). The two halves pull in opposite directions, so 34 % stands.
- **But it is flat.** From 34 to 55 % nothing can be told apart: over all 2,604 matches 45 % and 55 % are each about 0.0001 better. More goals is not shown to help, nor to hurt, up to about 55 %.
- **Norway,** 2021 on: the published odds within 0.00001 for every share at the live noise, in both divisions; the rating's own odds in Eliteserien +0.00003 (t +0.3) at 45 %, +0.00007 (t +0.4) at 55 %, +0.00028 (t +0.6) on goals alone.
- **Checks.** The live constants give the committed standings exactly; matches before 2021 are the same for every share.
- **Seen on the way:** the change shown beside a match is the club's over the whole day, its league's level in it, so other matches that day are in it too.

## One number everywhere: the European list's method as the site's rating (2027-01-02) - shipped in v10.1

**Asked.** The list and the table now show a club two numbers (Bodø/Glimt 1879 and 1964), and the owner asked whether one scale is not possible. Tested: the filters of `europe_rating`, a club's whole lead at home counted (BETA 1, not 0.8) and its own rating in Europe with it, in
place of the site's Elo. Nothing fitted: 257 points a unit, and the site's home advantage, draws, surface, stakes, goals model and blend as they are. Code, and the rule written before the scores: `experiments/improvements/one_number.py`. The form is `joint`, one filter over both divisions.

| log loss against v10.1 | matches | the published odds | the rating's own odds |
|---|---|---|---|
| **both divisions, seasons with xG (the rule's)** | 2,160 | **+0.00001 (t 0.0)** | -0.00466 (t -1.8) |
| Eliteserien 2021-2026 | 1,440 | -0.00031 (t -0.4) | -0.00677 (t -2.1) |
| Eliteserien 2024-2026, after the seasons the filters' constants were chosen on | 720 | -0.00101 (t -1.0) | -0.00971 (t -2.0) |
| OBOS-ligaen 2024-2026 | 720 | +0.00066 (t +0.7) | -0.00045 (t -0.1) |
| OBOS-ligaen 2021-2023, goals alone (shown, not counted) | 720 | +0.00183 (t +1.6) | +0.00388 (t +0.8) |
| abroad, league matches 2024/25 on, by the gap alone | 14,691 | | -0.00547 (t -3.9), 23 of 27 leagues |

- **It passes:** the published odds are the same, and the rating itself is better, in Eliteserien and abroad. The blend hides it: the published odds are a quarter the rating and three quarters the goals model, which knows most of the same. OBOS-ligaen leans the other way in the odds, and nothing there is sure.
- **The other form** (Eliteserien by its own filter) is the same within 0.0001 in the odds and a little worse by itself; without the clubs' own rating in Europe +0.00015 in the odds.
- **The scale holds:** 100 points are worth 102 +-7 in Eliteserien, 121 +-13 in OBOS-ligaen, 102 +-2 abroad (the site's Elo there 86 +-1).
- **In Europe** the whole lead costs: +0.00147 (t +2.6), or +0.00107 (t +1.6) with the levels three times as fast. The odds in Europe have their own model and can go on counting 80 %, so this is the number shown and no odds.
- **The numbers it would give** (site / list now / one number): Bodø/Glimt 1964 / 1879 / 1919 (no. 32), Viking 1893 / 1797 / 1827, Rosenborg 1755 / 1727 / 1746, Molde 1678 / 1698 / 1711, Brann 1659 / 1685 / 1693, Tromsø 1714 / 1679 / 1691, Lillestrøm 1643 / 1601 / 1597; OBOS-ligaen's clubs 20 to 90 over the site's.
- **The three things the Elo reads and the filter did not** (`one_number_extras.py`, rule written first; against the filter without, with the clubs' forms from both divisions in the run that places them in Europe):

| | published odds, xG seasons (2,160) | 2016 on (5,280) | 2015 (480) | the rating's own, 2016 on | taken |
|---|---|---|---|---|---|
| play-off matches, as OBOS-ligaen's | -0.00004 (t -1.5) | -0.00002 (t -0.8) | 0 | -0.00010 (t -1.0) | yes |
| a start from the 2014 tables | +0.00002 (t +1.6) | -0.00011 (t -1.8) | -0.00644 (t -4.3) | -0.00041 (t -1.7) | yes |
| a relegated club pulled to its squad's value, keeps 0.75 / 0.5 | +0.00003 / +0.00007 | +0.00002 / +0.00004 | 0 | +0.00007 / +0.00030 | no: worse in OBOS-ligaen 2021-2026 (+0.00015, +0.00034) |

  With the two taken, against v10.1: +0.00002 (t 0.0) in the published odds over the xG seasons, +0.00027 (t +0.7) from 2016, -0.00001 in 2015, OBOS-ligaen 2021-2026 +0.00117 (t +1.6), Eliteserien -0.00023 (t -0.3); the rating's own odds -0.00459 (t -1.8), -0.00174 (t -1.1), -0.00578, +0.00136, -0.00645 (t -2.0).
- **Built** (e41dd1f, 8fa079f), on the owner's go-ahead, and the released code scored against v10.1 as it stood before: the published odds +0.00003 (t 0.0) over the xG seasons, Eliteserien 2024-2026 -0.00101 (t -1.0), OBOS-ligaen 2021-2026 +0.00118 (t +1.6); the rating's own odds -0.00463 (t -1.8). Strict: no gain in the odds, and OBOS-ligaen leans worse. Relaxed: one comparable number for every club at no cost. The calibration error is 0.92 % on 2,620 matches with xG.
  - **The scale's zero** is fixed at 1500 for the average of Europe's leagues, not at Eliteserien's mean, so the numbers are about 15 over those above: after 2026 Eliteserien runs from 1556 (Start) to 1943 (Bodø/Glimt), mean 1671, and OBOS-ligaen from 1275 (Raufoss) to 1631 (Strømsgodset), mean 1452.
  - **A goal beyond the expected** is worth about 11 points in April and 6 in November in Eliteserien, about half without xG. The largest single change is 90.6 (a newcomer to OBOS-ligaen early in a season).
  - **Arrows.** The cut-offs of the xG-form arrow were set again for the new steps, 1.2 and 5 points (0.5 and 2 before); the rating trend's 8 and 20 still split the clubs as before (31 % and 32 %).
  - **Gone:** the Elo update, its winter pull, `fit_params.py` and the backtest's `--regression`. Blend, home advantage and draws were not refitted.
  - **Not rerun:** the comparison with the bookmakers (`data/leak_free_odds.json`), which is v9.1's and was not for v10.0 either.
  - The site now says "rating" where it said "Elo", except about old versions.
- **What it took:** the rating history since 2015, the what-if page's copy of the Elo in the browser (`season-sim.js`), the model page, and v10.1's winter and share for the Elo half, which would go; the goals model keeps them.

## Europe's list, one rule for all (2027-01-02) - shipped in v10.1

**Asked.** The list of Europe's clubs had the foreign clubs by the filters of `europe_rating` and the Norwegian ones by the site's rating. v10.1 raised the site's alone, and Bodø/Glimt stood 77 points over what the filters say. The owner: make the lists fair. Code, and the rules written
before the scores: `experiments/improvements/europe_fair.py`, `europe_fair_obos.py`. Seasons with xG, 2021/22 on.

**A. The filters tell matches in Europe better than the site's engine, and v10.1's engine is the worst.** One club's number in each match swapped for the engine's, log loss against the filters' (abroad the site's Elo run in 27 leagues; Norway the site's own code):

| | v10.0's rules | v10.1's rules | v10.1 against v10.0 |
|---|---|---|---|
| abroad, 2021/22-2023/24 (2,179) | +0.00463 (t +2.1) | +0.00656 (t +2.5) | +0.00193 (t +2.2) |
| abroad, 2024/25 on (3,462) | +0.00708 (t +3.0) | +0.01506 (t +4.9) | +0.00798 (t +7.7) |
| Norwegian clubs, all (244) | +0.00486 (t +0.6) | +0.00954 (t +0.9) | +0.00467 (t +1.1) |

What v10.1 gained, it gained in league matches, which is what the site's rating is for; no odds of a match in Europe reads that rating. Norwegian clubs took 0.063 a match less than v10.1's ratings foretold (t -2.4), 0.012 less than the filters (t -0.5).

**B. The filters keep their winter.** Sparing the clubs in Europe there too (keep 1 and not 0.97): +0.00010 and +0.00022 (t +1.8) in Europe, worse in both periods. Pulling them more (0.94): -0.00018 (t -1.5) in Europe where judged, +0.00013 (t +2.9) in the league. What a club keeps of its own rating in Europe
(0.778): 0.92 was best on 2021-2023 and +0.00160 (t +1.5) after. **A lead, not taken:** 0.94 for every club and not 0.97 is a little better in all four sets (Europe -0.00019, -0.00042 (t -2.7); league matches -0.00021 (t -3.1), -0.00008). It was there for comparison and not a candidate, and the odds in Europe are fitted on top of 0.97.

**C. The owner's proposal:** a starting point for each league, every league by itself, and the matches in Europe move the leagues and nothing else. The filters are nearly that. Two things differ: a club has a rating of its own in Europe besides its league's (it takes about 60 % of a surprise, its league the rest), and
80 % of a lead at home counts. Without the two, the levels three times as fast (chosen on 2021-2023), log loss against today's:

| | chosen on (2,425) | judged on (2,668) | both | Norwegian clubs' (244) |
|---|---|---|---|---|
| **the proposal, on the filters** | +0.00539 (t +2.8) | +0.00293 (t +1.4) | +0.00410 (t +2.9) | -0.00932 (t -1.4) |
| the same, 80 % of a lead | +0.00499 (t +2.7) | +0.00207 (t +1.0) | +0.00346 (t +2.4) | -0.00953 (t -1.4) |
| all of a lead, with the clubs' own rating | +0.00050 (t +0.5) | +0.00159 (t +1.8) | +0.00107 (t +1.6) | -0.00074 (t -0.3) |
| the proposal, on the site's Elo in every league | +0.00856 (t +2.7) | +0.00739 (t +2.3) | +0.00795 (t +3.5) | -0.00609 (t -0.6) |

- **It can be done,** and by the rule written first (not worse by t 2 where judged) it could be the list's. Over both periods it is worse by t 2.9, so it was not taken; the list would hardly differ (Glimt 1904 and not 1887, both without the second divisions).
- **Why:** 100 points between two clubs are worth 104 in their own league, 77 +-5 in Europe when they come from the league form and 97 +-3 when they come from the leagues' levels. What stands between two clubs at home does not hold in full abroad.

**OBOS-ligaen.** The site has it 210 points under Eliteserien where the two have met in the cup, the filters of the second divisions 134. The 67 ties of 2019 and 2021-2026 (fotmob; neither has read them) say the site's is 48 +-38 too much, the filters' 23 +-36 too little: nearer, so OBOS-ligaen goes by
the filters as the ten abroad. Few ties, and the cup is where Eliteserien's clubs rest players. The 22 play-off matches say nothing (37 +-67, 44 +-68 too little).

**What changed.** `ratings_payload` gives every club zero + 257 x strength, Eliteserien's mean still the site's; `world` takes OBOS-ligaen's matches as Norway's second division; the pages of matches in Europe show the same number and place. Site -> list: Bodø/Glimt 1964 -> 1879 (no. 39), Viking 1893 -> 1797 (no. 99),
Rosenborg 1755 -> 1727, Molde 1678 -> 1698, Brann 1659 -> 1685, Tromsø 1714 -> 1679, Lillestrøm 1643 -> 1602. OBOS-ligaen's mean 1380 -> 1479. The clubs abroad 8 points down, as the two promoted now count in Eliteserien's mean. Ratings, tables and odds elsewhere: nothing.

## v10.1: matches in Europe count more, and a lighter winter (2027-01-02)

**Shipped** from the three tests below, on the owner's call: a match in Europe at 0.75, no winter pull for Eliteserien's clubs that were in Europe, and for the others "0 to 6 %, whatever looks best for Eliteserien". Both engines. OBOS-ligaen's pulls stand.

**How large the others' pull should be.** Log loss x 100,000 against v10.0, with the other two changes in:

| the others' pull | 0 | 1 % | 2 % | **3 %** | 4 % | 5 % | 6 % |
|---|---|---|---|---|---|---|---|
| Eliteserien 2021-2026, xG (1,440) | -17.2 | -17.2 | -17.1 | **-16.9 (t -0.4)** | -16.5 | -16.1 | -15.6 |
| Eliteserien 2022-2025, xG + xT (960) | -19.6 | -20.0 | -20.3 | **-20.5 (t -0.4)** | -20.6 | -20.6 | -20.4 |
| the same rule in every year: Eliteserien 2016-2020, goals alone (1,200) | +76.7 | +70.4 | +64.3 | +58.3 (t +1.2) | +52.5 | +46.9 | +41.4 |

- **3 %:** the two rows pull in different directions, and it is within 0.000003 of the best in both. It is flat, so this is a choice and not a finding.
- **Only from the winter into 2021,** the first after a season with xG (`elo.EASED_FROM`), as tested. In the years with goals alone the old 12 % is better. For the same reason the matches in Europe before 2020 stay at 0.5 (0.75 there: +0.00021, t +1.1). Every rating and every odds before 2020 is v10.0's.
- **How sure.** The sparing rests on the leagues abroad (t -2 to -3 there); in Eliteserien alone nothing here can be told from 0. On the version table's 4,800 matches -0.00007 (t -0.6), Eliteserien 0.99106 -> 0.99093, its xG seasons 0.96501 -> 0.96478.
- **What moves.** Bodø/Glimt 1904 -> 1964, Viking 1849 -> 1893, Rosenborg 1744 -> 1755, Tromsø 1705 -> 1714, Brann 1651 -> 1659, Molde 1676 -> 1679, Lillestrøm 1647 -> 1643; the nine below them 8 to 16 down. OBOS-ligaen's clubs 0 to 4 down. The season's median points move by at most 2.

**Checks.** The shipped code gives the tested odds to 9e-16 on all 5,280 matches. The golden file of the what-if page was written again and the browser's port meets it. `europe_weight.py`, `europe_weight_xg.py` and `winter_pull.py` stretch v10.0's pulls: run them on commit f1d4b94.

## The same on the xG seasons, and on those with xT (2027-01-02) - tested, shipped in v10.1

**Asked.** The owner: test it on the xG seasons only, perhaps those with xG and xT, as that is what the model works with. The section below had mostly leagues and years with goals alone. Code, and the rules written before the scores:
`experiments/improvements/europe_weight_xg.py`. A league's year counts if nine in ten of its matches have xG, and as many the year before; the earlier years only warm the ratings up, as live. Abroad, chosen on 2022-2024 (12,775 matches, 15 leagues), judged on
2025-2026 (10,349, 27 leagues); with xT in both years too 11,308 matches, nearly all of 2025-2026, so mostly the same ones. Eliteserien 2021-2026 with xG (1,440), 2022-2025 with xT (960; 2026 has it in 200 of 240).

**The share: 0.75 rather than 0.5.** Log loss against 0.5, abroad on the matches with a club from Europe:

| share | chosen on | judged on | xG + xT | Eliteserien xG | Eliteserien xG + xT |
|---|---|---|---|---|---|
| 0 | +0.00070 (t +2.3) | +0.00080 (t +2.5) | +0.00096 (t +2.9) | +0.00021 (t +0.6) | +0.00041 (t +0.8) |
| 0.25 | +0.00026 (t +1.7) | +0.00032 (t +1.9) | +0.00038 (t +2.3) | +0.00008 (t +0.5) | +0.00017 (t +0.7) |
| **0.75** | **-0.00007 (t -0.4)** | **-0.00015 (t -0.9)** | **-0.00018 (t -1.1)** | -0.00003 (t -0.2) | -0.00012 (t -0.5) |
| 1 | +0.00005 (t +0.2) | -0.00013 (t -0.4) | -0.00016 (t -0.5) | -0.00002 (t -0.1) | -0.00018 (t -0.4) |
| 1.5 | +0.00085 (t +1.4) | +0.00040 (t +0.6) | +0.00047 (t +0.7) | +0.00015 (t +0.2) | -0.00013 (t -0.1) |

Lowest point 0.77 [0.51, 1.03] over every xG season, 0.85 [0.55, 1.22] with xT. By the rule 0.75 takes over: 2022-2024 picks it and it is below 0.5 in both others. The step from 0.5 is small and not proven (|t| about 1); that it counts for something is.

**The pull.** Log loss against live (12 % for all):

| | chosen on | judged on | xG + xT | Eliteserien xG | Eliteserien xG + xT |
|---|---|---|---|---|---|
| **none for the clubs in Europe** | -0.00021 (t -1.6) | **-0.00034 (t -2.1)** | **-0.00037 (t -2.5)** | -0.00006 (t -0.2) | -0.00004 (t -0.1) |
| half for them | -0.00013 (t -2.1) | -0.00020 (t -2.5) | -0.00021 (t -2.9) | -0.00004 (t -0.3) | -0.00003 (t -0.2) |
| none for good clubs that were not there | +0.00002 (t +0.5) | +0.00007 (t +1.1) | +0.00011 (t +2.0) | -0.00007 (t -0.4) | +0.00001 (t 0.0) |
| none for them, 6 % for the others | -0.00033 | -0.00038 | -0.00046 | -0.00011 | -0.00006 |
| none for anybody in the top division | -0.00041 (t -2.2) | -0.00037 (t -1.5) | -0.00050 (t -2.3) | -0.00013 (t -0.3) | -0.00005 (t -0.1) |

- **The proposal stands** by its rule: below 0 abroad in both judging sets (20 and 21 of 27 leagues better), not above 0 in Eliteserien. The gain is a little smaller than with the older seasons in, and it is still Europe and not good clubs.
- **The others' pull** could be weaker, 0 to 6 %. Beyond sparing the clubs in Europe that is worth 0.00003 to 0.00020, and nothing that can be seen in Eliteserien. The older seasons there, goals alone, had asked for 18 to 25 %.
- **OBOS-ligaen,** 2024-2026: the goals model's pull is flat (18 to 50 % within 0.0001). 25 % stays, and the lead in the section below is gone.
- **Together,** share 0.75 and no pull for the clubs in Europe, the matches with one: -0.00046 (t -1.8), -0.00075 (t -2.3), with xT -0.00081 (t -2.8); Eliteserien -0.00010 (t -0.3) and -0.00017 (t -0.4).
- **Proposed now:** both of these, every other constant as it is. A MINOR version.

## What a match in Europe should count, and the pull with and without the clubs in Europe (2027-01-02) - tested, nothing changed yet

**Asked.** The owner did not believe `EUROPE_SHARE` 0.5, and wanted a sweep of the pull with and without the clubs that were in Europe. The doubt was fair: 0.5 was the best of five values abroad, but in a Kalman filter where a share divides
the noise, and was carried over to Elo's K and the goals model's step without a test. Now the live engine itself is run on 48 top divisions abroad (66,663 matches, 14,238 club matches in Europe, 1,408 close seasons after one) and on Norway.
Code, and the rules written before the scores: `experiments/improvements/europe_weight.py`, its second part (`after`) added after the first scores. Chosen on 2018-2022, judged on 2023-2026. Negative is better.

**The share: 0.5 stands.** Log loss against 0.5, abroad, matches with a club from Europe:

| share | 2018-2022 | 2023-2026 | Eliteserien 2016-2026 |
|---|---|---|---|
| 0 | +0.00037 (t +2.3) | +0.00069 (t +3.6) | -0.00002 (t -0.1) |
| 0.25 | +0.00012 (t +1.5) | +0.00026 (t +2.6) | -0.00003 (t -0.3) |
| 0.75 | +0.00001 (t +0.1) | -0.00007 (t -0.8) | +0.00008 (t +0.6) |
| 1 | +0.00014 (t +0.9) | +0.00003 (t +0.2) | +0.00021 (t +0.8) |
| 1.5 | +0.00079 (t +2.5) | +0.00079 (t +2.0) | +0.00060 (t +1.2) |
| 2 | +0.00195 (t +4.0) | +0.00227 (t +3.9) | +0.00118 (t +1.5) |

The lowest point is 0.68 [0.46, 0.90] abroad; Norway's own matches say 0.19 [0.00, 1.21], which is to say nothing. 0.67 in place of 0.5: -0.00004 (t -0.9) abroad, +0.00005 (t +0.6) in Eliteserien. Elo alone would have a little more, the goals model is best at 0.5 to 0.75.

**The pull, log loss x 100,000 against live (12 % for all), clubs from Europe across, the others down:**

| | abroad 2023-2026: same | 0 % | 12 % | 25 % | Eliteserien 2016-2026: same | 0 % | 12 % | 25 % |
|---|---|---|---|---|---|---|---|---|
| 0 % | -51 | -51 | -24 | +51 | +18 | +18 | +25 | +44 |
| 6 % | -39 | -51 | -16 | +65 | +5 | +2 | +10 | +30 |
| 12 % | 0 | -42 | 0 | +86 | 0 | -9 | 0 | +21 |
| 18 % | +61 | -25 | +23 | +114 | +3 | -15 | -6 | +15 |
| 25 % | +155 | +3 | +58 | +155 | +14 | -17 | -7 | +14 |
| 50 % | +660 | +176 | +250 | +364 | +125 | +20 | +31 | +54 |

- **No pull for the clubs that were in Europe** is best in every row, abroad in both periods and in Eliteserien. Alone, all else as live: abroad -0.00059 (t -3.6) and -0.00042 (t -3.6), their own matches -0.00095 (t -5.5), 31 of 48 leagues;
  Eliteserien -0.00009 (t -0.4), 7 of 11 seasons, 2023 on +0.00008 (t +0.2). Half the pull gives about two thirds of it.
- **It is Europe and not good clubs:** clubs above their league's mean that were not there, without the pull: abroad +0.00001 and +0.00005 (t +1.4), Eliteserien +0.00005.
- **12 % for the others stands.** Abroad less is better (0 to 6 %), in Eliteserien 6 to 18 % are within 0.00005 of it. Picked each season on those before, Eliteserien is worse: +0.00098 (t +2.0) with one pull, +0.00131 (t +2.1) with two, since 2016-2018 asked for 50 %.
- **OBOS-ligaen:** Elo's pull does not matter (0 to 50 % within 0.0001). The goals model's would be 35 to 40 % rather than 25 %: -0.00023 (t -0.8), 2021 on -0.00053 (t -1.6), but it is the season 2021 that does it, and picked each season +0.00003 (t +0.1). No change.
- **Against the section below,** which left the clubs in Europe as they are: Norway's 50 winters could not tell, 1,408 abroad can. **Proposed:** no pull for a club with a match in Europe since the last one, Eliteserien's mean held, in both engines; share 0.5 and every other pull as they are. A MINOR version.
- **Limits.** Abroad the close season is the summer and the constants are Norway's. No squad values there, which in the goals model are part of the pull.

## The winter's pull again, with matches in Europe in the ratings (2027-01-02) - tested, nothing changed

**Asked.** The owner: should the season regression be looked at again, now that there is one rating for all of Europe and matches there move our clubs between seasons?
Code and the rules written before the scores: `experiments/improvements/winter_pull.py`. A variant multiplies a club's whole winter move, in Elo and the goals model, by `s` (0 none, 1 as shipped);
log loss of the published odds against s = 1, 2016-2026 (n 5,280). Negative is better.

| no pull (s = 0) for | club-winters | all matches | 2021 on | the first six of a season, their own | s picked each season on those before, 2019-2026 |
|---|---|---|---|---|---|
| every club | 355 | **+0.00122 (t +2.7)** | +0.00107 (t +2.0) | +0.00349 (t +2.5) | -0.00013 (t -0.7), by picking 1.5 |
| Eliteserien | 192 | +0.00010 (t +0.6) | -0.00008 (t -0.4) | +0.00008 (t +0.1) | +0.00025 (t +1.9) |
| OBOS-ligaen | 163 | +0.00111 (t +2.6) | +0.00115 (t +2.4) | +0.00700 (t +2.7) | +0.00010 (t +0.6) |
| in Europe the autumn before | 50 | -0.00004 (t -0.4) | +0.00001 (t 0.0) | -0.00139 (t -0.9) | -0.00004 (t -0.3) |
| the same, Eliteserien's mean held | 50 | -0.00005 (t -0.5) | -0.00005 (t -0.4) | -0.00117 (t -0.7) | -0.00005 (t -0.4) |
| a match from January to March, mean held | 10 | -0.00002 (t -0.3) | -0.00004 (t -0.5) | -0.00140 (t -0.5) | +0.00003 (t +0.6) |
| good clubs that were not in Europe, mean held | 42 | +0.00003 (t +0.6) | -0.00010 (t -1.3) | -0.00012 (t -0.1) | +0.00013 (t +2.1) |

- **The pull is needed, more clearly than before.** On the old model taking it away was worth -0.00023 (t -2.0, "Cross-season regression"); now it costs 0.0012. It is OBOS-ligaen that needs it (its move includes the one toward squad value); in Eliteserien it hardly matters.
- **Half as much again** (s = 1.5) for everybody: -0.00016 (t -0.7), -0.00013 (t -0.7) picked each season. Too little to move a constant for.
- **Europe does not carry a league through the winter.** 38 matches from January to March since 2016, by ten club-winters. The other clubs have none.
- **The clubs in Europe may be pulled too hard, and it cannot be shown yet.** They do a little better without the pull in nearly every cut, and good clubs outside Europe do not; but it is 0.00005 a match. From January to March they scored
  0.127 a match more than Europe's own rating expected, which has no pull at New Year (t +1.7, n 38; from July to December -0.017), so nothing says they fall back. The pull has taken 18 points from them on average.
- **Verdict:** as it is. The one to try again, when the matches of January to March 2027 are in, is no pull for the clubs that were in Europe in the autumn, with Eliteserien's mean held. The good-clubs row, the held mean and the points were added after the first scores.

## v10.0, part two: touches in Europe's ratings, European odds that follow every round, and odds for the qualifying (2027-01-01)

Made as v11.0, since it reads new data; the owner had it released as v10.0, where it should have been from the start. Where v10.0 is a yardstick in this section, it is v10.0 as it first went live (10724dd).

The owner, on the findings below ("Better ratings of Europe's leagues"): go ahead, and more accurate league ratings give a more accurate
rating of all the teams, so include that. Protocol and every number: `experiments/improvements/ml/europe_better.md`, R1-R3.

**1. The rating of every club.** In the filters of `model/europe_rating.py` a match's touches in the box stand for half of its xG, at the league's own xG a touch over the
days before (half-life 120 days, from 20 matches on). Every number of the site's own code equals the research's (9,153 gaps, largest difference 9e-16).

- **A result alone keeps its weight of 2** (home and away goals), and 0.87 beside xG. The 2.9 chosen with touches was no good for the 21 leagues without xG: +0.0033 (t +6.8) on 2022-2024, +0.0025 (t +6.5) on 2025-2026.
- **New matches' touches** (from PitchAPI since the same day, next section) come from the list fotmob's league page links to, one more request a page. It has each club's total, so a new match's are what both totals grew by (`new_touches`). Season 2025/26
  played again with a visit every 3 to 6 days: both sides found for 6,437 of 7,043 matches (91 %), all of them right, but with totals summed from our own matches. fotmob's differ a little from that sum: England's 20 clubs after 18 rounds +2.8 on average (spread 4.6, of 464), its xG -0.15 (spread 0.47). What grows between
  two reads of fotmob's has only a round's share of it. So totals are never made from our own matches: the ones first put in that way gave England's last round 4.6 touches wrong a side, and were taken out the same day, before any was used. The first visit to a league stores its totals, and that round goes by xG alone. A match without touches does too. UEFA's are on the matches' own pages.
- **21 league matches of 29 and 30 December without xG** (England 10, Scotland 6, Israel 3, Portugal 2: played just before the first totals were stored) have theirs and their touches from PitchAPI (52 requests; the refresh does it itself since, next section). 35 clubs moved half a point or more, 5 at most. Seven older ones are not there either: PitchAPI has no
  shots for three and does not list four.
- **The scale stands:** 258 points a unit of strength fits now (+-7), 257 is used.
- **The Norwegian leagues' odds do not move:** +0.00001 (t +1.2) on the version table's 4,800 matches, the largest move of one chance 0.7 points.

**2. The odds of UEFA's matches rest on those ratings and follow every round.** Before, the strengths were a file made by hand on the leagues' older constants. Now the refresh works
them out whenever a result comes in (`europe_results.update_strengths`), and each match that has begun keeps the odds it had before its day. What is left by hand, once a summer: the weights and the squads' prices (`data/europe_model.json`).

| log loss, every season priced by the six before it | n | the page's parts until now | now | |
|---|---|---|---|---|
| competitions proper 2018-2026 | 3,579 | | | **-0.0037 [-0.0065, -0.0010] (t -2.7)** |
| the league phases played this season | 324 | 0.8922 | 0.8820 | -0.0102 (t -2.0) |
| against Norsk Tipping, proper | 1,822 | +0.0164 | +0.0148 | still behind |

- **What the odds are made of** (left out one at a time, 2022-2026): the squad's price -0.0028 (t -2.6) and dominance -0.0011 (t -1.3) stay, turf -0.0005 and pace -0.0007 (the goals: t -5.3) too. Form in Europe made
  them worse by 0.0003 (t +0.9) and is gone: a club's own results there are in the rating.
- **A lead from the first leg (tried after the protocol):** the side ahead gets 0.088 less of the gap per goal, three at most, in the second leg. -0.0009 (t -2.3) on all 7,085; second legs in the qualifying -0.0010 and
  -0.0068 (2018-2024, 2025-2026), in the knockouts -0.0040 and -0.0161. Every sign the same. The season's simulation plays its second legs with it too.
- **A squad without a price** (46 % of the sides) counts as what its results say. Its last known price instead, up to 400 days old: 0.0000 on 2018-2024, +0.0011 (t +2.0) on 2025-2026. No.
  Norwegian clubs alone -0.0038 (t -1.4, 335 matches), which is too few to go by.
- **The Norwegian clubs' prices are December's, for matches from 1 January 2027 on** (the owner: "viking market values were updated a few weeks ago"). The open dataset stops in June 2026 and has 7 of the 26 players in Viking's squads, and nothing for Lillestrøm, so both counted as unpriced although
  `data/market_values.json` had them (Viking 69.8 million euros on 31 December). A total is 2.97 above the model's measure in logs (580 squads, spread 0.04), less 0.087, what prices rise from July to January and the other clubs have not been given. Viking - PSV 55 -> 51 % home: the squad is worth
  less than what is usual for a club with those results. Bodø/Glimt - Atlético 43 -> 44 %.
- **What prices that stand still since July cost** (`ml/europe_prices.py`, 2018-2025): +0.0001 (t +0.4) over all 6,333; the proper matches from January on +0.0004 (t +0.4, 999), Norwegian clubs +0.0081 (t +1.2, 120). No price at all: +0.0011 (t +1.1), +0.0028 (t +1.0). Little, so the other clubs' June prices can stand.
  32 of the 108 clubs in the league phases still have none (Slavia Prague, Salzburg, Ferencváros, Sunderland, ...).

**3. The qualifying has odds.** 35 % of XGBoost's trees on what the site knows days ahead, taught on every European match of the seasons before:

| qualifying | n | without trees | with | |
|---|---|---|---|---|
| 2018-2024 | 2,648 | 0.9405 | 0.9354 | -0.0051 (t -4.1) |
| 2025-2026 | 858 | 0.9607 | 0.9560 | -0.0047 (t -2.2) |
| Norwegian clubs | 191 | 0.9429 | 0.9331 | -0.0098 (t -1.7) |
| against Norsk Tipping | 1,262 | +0.0148 | +0.0100 (t +1.6) | |

Better in 8 of 9 seasons (2020, one-legged ties, +0.0029). With extra trees averaged in -0.0050 over all against -0.0050, so XGBoost alone is used; two other seeds -0.0048 and -0.0052. The site reads the 600 trees itself with numpy
(`europe_odds.Trees`, 165 kB, equal to xgboost's answer to 2e-7), so nothing is installed for it. The odds are on the matches' pages, this summer's as they stood, and from July on the ties still to be played.

**Checks.** The page's arithmetic (one home edge, one spread) against the model's own: between -0.0003 and +0.0001 a season, 2023-2026. The file's 324 played matches equal the research's to the fourth decimal. What is said of a
match does not change with its own result (tests). The weights and trees of a season have seen only the seasons before it; the choice of parts has been looked at on all of them.


## Second divisions among Europe's clubs (2027-01-02) - on the page alone, no version

**Question.** The owner: "we might need to add some second leagues to the ranking, at least championship". PitchAPI has ten in Europe with xG and touches (England and Germany from 2015 or before, the others from 2024 or 2025; not Norway's). All ten are in, and OBOS-ligaen at the site's own ratings.

**How far apart are two divisions?** One filter over both, where a club keeps its rating when it moves. Cup ties between the divisions (fotmob, 2019-2026), which that filter never sees, in log goals:

| ties | n | the filter | the cups |
|---|---|---|---|
| EFL Cup | 92 | 0.65 | 1.00 +- 0.16 |
| FA Cup | 122 | 0.65 | 0.70 +- 0.13 |
| DFB-Pokal | 114 | 0.57 | 0.62 +- 0.14 |

All three together about 0.75, so a country starts from 0.7 +- 0.15 (about 145 points) and its own clubs move it. The doubt left is about 0.13 to 0.15: some 30 points for a whole division.

**Should the first divisions' ratings read the second's?** No. Log loss on promoted clubs' first seasons, a promoted club's rating from below against today's start of -0.3: England +0.0045 (1,111 matches, t +2.1, worse), Germany +0.0016 (729, t +0.7), the Netherlands +0.0029, Turkey +0.0019, Denmark +0.0039 (93 to 143 each, t 0.2 to 1.1). So they stand apart: no rating of a Norwegian club and no odds reads a second division, and a test holds it.

## Europe's leagues from PitchAPI (2027-01-01) - the same data from another provider, no version

The owner: "Are we not using pitchapi for everything we can? Why are you using different providers than pitchapi, for the same data
pitchapi provides?" No good reason: fotmob was first because it has all 48 leagues, and xG and touches were then read from its season totals.

- **From PitchAPI now:** results, xG and touches of the 27 leagues it covers, each match's own, and UEFA's league phases and knockouts from the files the
  European pages already have (no request). The reading of season totals is gone. **fotmob still:** the 21 leagues PitchAPI lacks, UEFA's qualifying, who a club new to a league is, and
  the 27's results if PitchAPI is silent for three days.
- **The two sources agree.** 2025 and 2026, 10,880 matches both have: no score and no day differs. PitchAPI lacks 10 that we hold (kept), and had 8 we did not (one this season, seven of them last season's play-offs and last rounds).
  Every one of the 463 clubs is told by its matches, none ambiguous; about 90 are spelt differently, so names are no key.
- **Played again:** the 110 matches since 20 December taken out and fetched anew: all results, xG and touches as they were (237 requests, a minute). UEFA's pages made anew: identical.
  Ratings and odds worked out by the old code and the new: the same files, byte for byte.
- **Extra time.** PitchAPI's score is the one after it; its goals give the one after 90 minutes (`pitchapi.after_ninety`), which matched ours in seven of last season's eight. The eighth, Fiorentina - Jagiellonia on
  26 February 2026, was 0-3 after 90 by the goals; ours said 1-4, worked out from the two legs, and is corrected in `data/europe_history.json` (the same margin, so no rating and no odds move). The touches of such a match are of 120 minutes and are left out; before, they would have counted.
- **Cost:** about 700 requests a week. The free plan allows 15,000 a day.

## v10.0: shots, box share, European matches, and one rating for every club in Europe (2026-12-31)

**Changed the day after:** OBOS-ligaen's odds got recent shots too, and box share's memory went from 8 matches to 3 and holds for 60 days. See "The last look before the release" below; the figures before it are from before that.

**Asked.** The owner: "Add both together, and rating changes from Uefa matches with unified ratings, as that could make for a good team rating page of all European teams, and Leagues. Find out if we should move the scale so that the numbers
don't go too high for the best teams." The three signals come from "The most promising signals as plain terms" and "Should UEFA's competitions move a club's rating?" below. Protocols, each committed before its scores, and what was added after looking:
`experiments/improvements/ml/v10.md`. Code: `v10.py`, `v10_season.py`, `europe_home.py`, `europe_scale.py`.

**What went in.** (1) OBOS-ligaen: half of the xG the goals model learns from is NIFS's shots, in goals at the division's rate over the last matches (`ADConfig.shots_weight` 0.5). (2) Eliteserien: the clubs' share of the touches in the two boxes
lately moves the odds, half of what it is worth in 40 leagues abroad (`model/box_share.py`). (3) A match in Europe moves the club's Elo, attack and defence by half of what a league match would, from what it showed beyond the expected
(`model/europe_rating.py`, `EUROPE_SHARE`). Every other constant is v9.1's.

| log loss against v9.1, 2023-2026, every constant fitted again each winter on the seasons before, n 1,680 | all | Eliteserien | OBOS-ligaen |
|---|---|---|---|
| all three | **-0.0049 [-0.0084, -0.0015] (t -2.9)** | -0.0071 (t -2.6) | -0.0021 (t -1.4) |
| shots and box share only | -0.0050 (t -3.3) | | |
| all three against the two | +0.0001 (t +0.2) | | |

- **The best of the fits' starting places instead of their mean:** -0.0027 (t -1.5). 2025-2026 alone -0.0038 (t -2.1).
- **European matches neither help nor hurt here** (0.0001). Norway's 415 cannot tell; abroad they gave -0.0010 (t -6.9). They are in because the owner asked and because the page's rating and the club's own then learn from the same matches.
- **The release's fit moved 12 constants; they were not used.** Fitted each winter and tried on the season after, the moved ones are +0.0028 worse than v9.1's own with the same three additions (t +1.5), and +0.0024 worse than v9.1 (t +1.2).
- **As shipped, honest: -0.0004 (t -0.8)** against v9.1, 2023-2026, with v9.1's constants and only the three amounts picked each winter (Eliteserien -0.0007, OBOS-ligaen 0.0000). That is the number to expect; strict bar no, relaxed bar yes.
  With the seasons in view (v9.1's constants have them in view too): **-0.0023 [-0.0046, -0.0002] (t -2.1)**, Eliteserien -0.0015 (t -1.1), OBOS-ligaen -0.0035 (t -1.9), 2025-2026 -0.0027 (t -1.9). By part: shots -0.0011 (t -1.5),
  box share -0.0009 (t -1.2), European matches -0.0003 (t -0.8). On the version table's 4,800 matches 2016-2025, most of them older than the data, -0.0004 (t -0.9); its xG seasons -0.0009 (t -1.1).
- **Goals per shot forgets** (half-life 60 matches): NIFS counts about a third more shots from 2026 on. OBOS-ligaen -0.0035 (t -2.0) with it; the rate since 2015 gave less.
- **Box share holds for later matches too,** so the season simulation uses it whole: 1-14 days ahead -0.0018 (t -1.6), 15-30 -0.0022 (t -2.0), 31-60 -0.0015 (t -1.4), 61-100 -0.0003, 101-150 -0.0003, 151-300 -0.0004.
- **The season's chances** (`v10_season.py`, 2021-2026, four dates a season, 12 league seasons) against the same code without the three: RPS over places -0.0008 (t -1.6), log loss of the final place -0.012 (t -1.7), better in both divisions and at all four
  dates. **The strength shock stays at 0.20:** the final place's spread in the forecast is 0.0839 where 0.0833 is right (0.15: 0.0881, 0.25: 0.0798). 0.25 is a little better on RPS (-0.0004, t -2.0) and not on log loss (t -0.7); the same reading as twice before.

**The rating of every club.** 49 top divisions and UEFA's three competitions with qualifying, 104,000 matches since 2015, results and xG only.

- **The leagues' own filter had to be fitted again.** Its constants had been chosen on European matches, where hardly any promoted club plays, and started such a club 0.55 above its league's mean. Chosen on 35,975 league matches 2018/19-2022/23 and
  judged once on the 40,940 since: **-0.0139 (t -17.1)**, 45 of 49 leagues better, matches with a new club -0.032. A promoted club starts 0.3 below.
- **European matches with it:** since 2023/24 -0.0002 (t -0.2), the Norwegian clubs' -0.0006; 2018/19-2022/23 +0.0016 (t +1.4). Europe's own constants chosen again on top of it: +0.0052 (t +3.1) where they were not chosen, dropped.
  **A departure from the written rule:** for this case it said to change only the promoted clubs' start. The whole new filter is used, since the old constants had been tuned on those same European results through 2024/25, so level with them is no loss.

**Should the scale move? No.** (`europe_scale.py`)

- A unit of strength is worth 257 points (+-7; 258 and 255 in the two halves), on 7,085 European matches. So 100 points between two clubs mean the same in Europe (100, +-3) as in Eliteserien. Any squeeze would break that, or would have to
  move Eliteserien's own numbers, which are the ones people know.
- The numbers do not run away: Barcelona 2137, Real Madrid 2121, Paris Saint-Germain 2080, Arsenal 2079, Bayern 2068; 9 of 696 clubs above 2000, the median 1532, the lowest 965. Eliteserien's mean is 1647, 11th of the leagues (England 1944). The highest
  a Norwegian club has been is Bodo/Glimt's 1941.
- **What does not fit:** the Norwegian clubs' 297 European matches since 2019, seen the day before each: they score 0.041 less a match than the page's gap says (t -1.7), so they stand about 28 points too high beside clubs from elsewhere, and 100 points of
  theirs are worth 73 (+-12), which misses the bar set. It is not the site's own rating that does it: by their strength alone 74 (+-13). Tried afterwards: every club's lead at home counted in full. That takes the 0.041 to 0.010, but tells every
  European match a little worse (squared error 0.1522 against 0.1510) and puts the best at 2206. Not used.

**The last look before the release (2027-01-01).** The owner: are you certain that there are no other improvements to bring to v10.0? No: one lead in this log had never been tried on top of v10.0, and it helps. Reading the code again also found three faults, none of them in a number published so far. The faults:

- **The foreign leagues' new matches had no xG.** The ratings were tested with it (27 leagues, 58 % of this season's matches), but the refresh stored the score alone. On 26,204 league matches since summer 2022, without xG +0.0035 (t +5.6) on the next match; none from January 2026 on +0.0032 (t +3.9) and the clubs off by 16 points (sd) today; on
  European matches since 2022/23 +0.0011 (t +1.0) without either kind. Now a match's xG is what the clubs' xG in the league's table, on the page already asked for, has grown by since the last visit: no request more. Played again on 2025/26 with a visit every third to sixth day it finds 98 to 100 % of the matches, off by 0.002 on
  average with one in ten corrected afterwards. Eighteen leagues have the table. Nine that had xG do not (Croatia, Czechia, Finland, Iceland, Israel, Latvia, Romania, Serbia, Slovakia) and go by goals: what is left of the loss is +0.0012. UEFA's matches get theirs from their own pages here (324 of 324 the same as held).
- **Norwegian clubs stood on the page as their last match left them,** so from New Year last season's rating beside a table that has this one's (Bodo/Glimt 1939 and 1904). A club that had played in Europe since would have changed over alone: with a made-up 3-0 over Arsenal on 19 January Glimt's went down, to 1916. Now the table's own.
- **A tie that goes past 90 minutes** would have had extra time's and the shoot-out's shots in a Norwegian club's xG beside the score after 90. The first 90 only now.

**The lead: recent shots in OBOS-ligaen.** The corrections taught abroad ("A general model, then tuned to Norway") had been measured on v9.1. On v10.0, OBOS-ligaen 2024-2026 (720), with 50 shot features: -0.0044 (t -2.9) as they come from abroad, -0.0032 (t -2.3)
tuned. Eliteserien's three: -0.0005 to -0.0007 (t -0.4 to -1.0), not added. Most of its weight lay on the shots of the last few matches, so that was tried as one plain term, box share's own formula on shots with a half-life of 3 matches, its worth learnt on 27 leagues
abroad before each season (protocols committed before the scores, `v10.md`; `v10_on_top.py`, `v10_shot_form.py`, `v10_live.py`):

| log loss on top of v10.0 | n | all | by season | 2025-2026 |
|---|---|---|---|---|
| OBOS-ligaen, shots, half-life 3 (the one named before) | 720 | **-0.0045 [-0.0071, -0.0018] (t -2.9)** | -0.0076, -0.0049, -0.0009 | -0.0029 (t -1.9) |
| half-life 2 / 5 / 8 | 720 | -0.0051 / -0.0033 / -0.0022 | | -0.0036 / -0.0018 / -0.0009 |
| Eliteserien, shots, half-life 3 | 960 | +0.0011 (t +0.7) | | +0.0003 |
| Eliteserien, box share, half-life 3 instead of 8 (against none) | 960 | -0.0018 (t -1.8), was -0.0014 (t -1.2) | | -0.0017, was -0.0002 |

- **In:** shots in OBOS-ligaen with the whole of their worth abroad; box share's half-life 3, still half of its worth. The ratings are untouched.
- **Not a clean test of OBOS-ligaen:** the half-life was read off weights taught abroad, but only after the correction had been seen to help there. The gain shrinks by season and was 0.001 in 2026, so expect less than 0.0045.
- **For 60 days only.** Priced 1-60 days ahead it helps in both divisions (1-7 days: -0.0040 and -0.0036), later not (Eliteserien +0.0001 and +0.0009). In the season's chances, the next 60 days alone against every match left: RPS -0.0001, log loss of the final place -0.0015 (t -0.6 both),
  which the rule written before asked for. The chances themselves are level with what they were (+0.0001, t +0.2): it is the match odds that gain.
- **After a winter** last season's form is worth little in the opening round (abroad, shots +0.2 of the usual +2.1 goals a unit, t +0.2; touches +0.9 of +2.3), but letting it fade faster told the first six matches no better (t -0.6 to +1.2 where it was chosen, -0.8 to +0.3 after). Left as it is: 0.8.
- **v10.0 against v9.1 now,** 2023-2026 (1,920), the seasons in view: **-0.0049 [-0.0076, -0.0024] (t -3.7)**, was -0.0019. Eliteserien -0.0018 (t -1.5), OBOS-ligaen -0.0081 (t -3.4), 2025-2026 -0.0052 (t -2.8). On the version table's 4,800 matches -0.0015 (t -3.2).

**Limits.** Five countries (Andorra, Gibraltar, Kosovo, Malta, San Marino) have clubs from Europe but no league. Russia's level rests on European matches before 2022. No cup matches. The top divisions only, so a club that goes down leaves the page.
The trend arrow and the movers count league matches only.

## Machine learning beside the models (2026-12-31) - research, nothing published

**Later the same day:** the Norwegian "no" was measured against a flattered replay. Scored again without it, these models help in 2022-2024 and not in
2025-2026, so it stands. See "Machine learning again, with every signal on file as a feature".

**Question.** Can a different kind of model, trained on what we have, add something in a blend with the Norwegian model (v9.1) or the
European one (round five, line-ups included)? `experiments/improvements/ml/`. Every season is predicted from the seasons before it. Settings
were judged on 2018-2024, and the last two seasons (2025, 2026) scored with a choice fixed before. Log loss against the current model.

**Tried:** XGBoost, LightGBM, random forest, extra trees, logistic regression and a plain neural network on everything known before the match
(ratings, form, xG, rest, squad values, stakes, turf, matches seen); trees that only correct the current model; and a network that builds
ratings of its own for every club from 117,000 matches in order. A free one (GRU, 16-48 numbers a club) learnt the past by heart: 0.93-1.78 in
qualifying where the current model has 0.88. One with attack, defence, league levels and learnt steps did not (`network.py`).

| 2018-2024, alone / 25 % / 50 % of it | Norwegian (3,360) | European, proper (2,724) | European, qualifying (2,648) |
|---|---|---|---|
| XGBoost, depth 3 | +0.0144 / +0.0011 / +0.0039 | +0.0091 / -0.0006 / +0.0006 | +0.0003 / -0.0033 / -0.0044 (t -2.6) |
| random forest, leaf 30 | +0.0105 / +0.0009 / +0.0029 | +0.0068 / -0.0006 / +0.0003 | +0.0025 / -0.0022 / -0.0025 |
| extra trees | +0.0123 / +0.0014 / +0.0039 | +0.0065 / -0.0004 / +0.0004 | -0.0012 / -0.0031 / -0.0045 (t -2.8) |
| LightGBM | +0.0207 / +0.0017 / +0.0057 | +0.0121 / -0.0005 / +0.0012 | +0.0040 / -0.0032 / -0.0037 |
| plain neural network | +0.0130 / +0.0013 / +0.0039 | +0.0168 / -0.0002 / +0.0024 | +0.0087 / -0.0026 / -0.0022 |

The network with its own ratings, alone / 30 % / 50 %: Eliteserien +0.0095 / +0.0009 / +0.0025, OBOS-ligaen +0.0156 / +0.0022 / +0.0049,
European proper +0.0082 / -0.0009 / +0.0001, qualifying +0.0034 / -0.0026 / -0.0027.

**The Norwegian model: no.** Everything is worse alone (t 3 or more) and in every blend, and the weight that did best on the seasons before is 0
for all of them. The trees that only correct it find nothing (-0.0001 at 25 %, t -0.4). The last two seasons say the same. The
constants of v9.1 are fitted on some of these seasons, which helps it a little here.

**European competitions proper: no.** No blend is better by more than its noise, and the last two seasons are +-0.0005 at 25-30 %.

**European qualifying: yes.** The choice fixed on 2018-2024, 35 % of XGBoost and extra trees averaged:

| | n | current | blend | | against Norsk Tipping |
|---|---|---|---|---|---|
| 2018-2024 | 2,648 | 0.9390 | 0.9349 | -0.0041 (t -3.7) | +0.0106 -> +0.0070 (n 579) |
| 2025-2026 | 858 | 0.9619 | 0.9562 | -0.0056 (t -2.9) | +0.0204 -> +0.0134 (n 683) |

Better in 8 of 9 seasons (2020 worse, +0.0064, one-legged ties without crowds). Norwegian clubs -0.0065 (t -1.3, n 191).

**What they see.** No single thing. With only what the current model reads, 35 % of XGBoost gives -0.0019; with how many matches the clubs have
behind them -0.0038. The model also says too few home wins in qualifying, at nearly every gap (51 % where 55 % were won). As two plain terms
in the current model (home edge in qualifying, log of European matches played) that is worth -0.0011 (t -0.9), and the trees add as much on
top as before.

**Use.** The page shows no qualifying, so there is nowhere to put it before July 2027. Then the blend can be worked out where the strengths are
made (`europe_strengths.py`), and the site itself needs no new dependency.

## One general model from every league (2026-12-31) - research, nothing published

**Later the same day:** the Norwegian "no" was measured against a flattered replay. Scored again without it, these models help in 2022-2024 and not in
2025-2026, so it stands. See "Machine learning again, with every signal on file as a feature".

**Question.** The models above learnt from Norwegian or European matches alone. Does one trained on every league at once, with xG, and then leaned
towards Eliteserien or the European matches, do better? 116,929 matches, 35,664 with xG. Each season is predicted by a model that has seen
nothing after its first day. Kinds and settings were compared on 2022-2024; a few went on to 2025 and 2026. Log loss against the current model
(v9.1; for Europe round five with line-ups), so plus is worse. `experiments/improvements/ml/`, "General models".

**Only the seasons with xG first** (`xg_seasons.py`, XGBoost trained on Norwegian or European matches, 50 % of it, 2023-2026): all seasons / xG
seasons only / all seasons with more made of the xG: Eliteserien +0.0043 / +0.0064 / +0.0070, OBOS-ligaen +0.0024 / +0.0035 / +0.0024, European
proper +0.0009 / +0.0052 / +0.0018, qualifying -0.0062 / -0.0036 / -0.0065. Fewer matches cost more than the xG gives.

**What they were given.** First goals, xG, form, rest and ratings of their own. Then, for every league, what the current models know
(`export_rich.py`): the club ratings and how certain they are, missing regulars and player ratings from the line-ups (Eliteserien from 2021, none
in OBOS-ligaen), squad values, points, position, last season's finish, promoted clubs, busy weeks, European matches just before, and the league's home
edge and goals. Not given, since only Norway has them: xT, red cards, artificial turf, table stakes. Norwegian matches are 6 to 9 % of the training.

| Full data, 2022-2024, leaned on nothing | Eliteserien (720): alone / 15 % | OBOS-ligaen (720): alone / 15 % |
|---|---|---|
| Poisson, a handful of numbers, xG matches | +0.0125 / +0.0002 | +0.0108 / +0.0001 |
| Poisson, everything | +0.0129 / +0.0006 | +0.0049 / -0.0001 |
| logistic regression | +0.0153 / +0.0007 | +0.0087 / +0.0003 |
| neural network | +0.0155 / +0.0007 | +0.0064 / +0.0000 |
| transformer | +0.0149 / +0.0004 | +0.0078 / +0.0000 |
| LightGBM | +0.0149 / +0.0007 | +0.0082 / -0.0000 |
| extra trees | +0.0171 / +0.0011 | +0.0125 / +0.0002 |
| random forest | +0.0177 / +0.0011 | +0.0073 / -0.0002 |
| CatBoost | +0.0148 / +0.0007 | +0.0049 / -0.0003 |
| logistic regression on curves | +0.0150 / +0.0007 | +0.0087 / +0.0000 |

(All matches unless it says xG.) The added data did not help in Eliteserien: before it, Poisson had +0.0113, extra trees +0.0133, LightGBM +0.0134.
Without line-ups the results are the same within 0.003. Nearest neighbours and a kernel model were tried on the first data only (+0.0151 and
+0.0149); a factorisation machine did not finish in its time and has no result.

**Eliteserien: no.** Every kind is worse alone and none helps in a blend. Leaning on Norwegian matches (6 times the weight, or fine-tuning) makes
nearly all of them worse. 2025-2026 say so more clearly: 15 % costs 0.0016 (Poisson), 0.0020 (LightGBM, neural network), 0.0024 (CatBoost), t 1.7 to 2.8.
v9.1's constants are fitted on some of these seasons, which helps it a little.

**OBOS-ligaen: no.** The best on 2022-2024 were LightGBM and CatBoost on xG matches, 30 % -0.0019 to -0.0044 (t -1.5 at most) out of some 60
tries. Neither held in 2025-2026: LightGBM +0.0011 to +0.0018, CatBoost +0.0021 to +0.0030. The neural network is level (-0.0003 to -0.0008 at 30 %).

**European competitions proper: no.** Between -0.0013 and +0.0023 at 30 %, all within noise.

**European qualifying: they help, but not more than the trees above.** Same matches for all rows:

| | 2022-2024 (1,220) | 2025-2026 (858) | Norsk Tipping, 2025-2026 (683) |
|---|---|---|---|
| current | 0.9353 | 0.9619 | +0.0204 |
| 35 % trees, the choice above | -0.0046 (t -3.1) | -0.0056 (t -2.9) | +0.0134 |
| 35 % of six general models averaged | -0.0053 (t -3.3) | -0.0036 (t -1.8) | +0.0156 |
| 35 % trees and 20 % of the six | -0.0067 (t -3.0) | -0.0068 (t -2.4) | +0.0116 |

The last row beats the trees alone by 0.0021 (t -2.3) and then by 0.0012 (t -1.0). These blends were put together after 2025-2026 had been seen for each
model, so it is no clean test. The choice stays at 35 % trees, which needs less upkeep. Qualifying is where the current model is weakest, and that
quite different models all help there says it is the model that lacks something, not that one kind is special.

## Machine learning again, with every signal on file as a feature (2026-12-31) - research, nothing published

**Question.** The owner asked for the learners again, with real feature engineering, so that every signal is tested. The rounds above measured against v9.1
replayed over seasons its constants were fitted on, which flatters it by 0.015. Here the baseline is the leak-free model of "The bookmakers, without
leakage". Protocol `experiments/improvements/ml/features.md`, committed before any score (65289a8); the choice and its hashed odds before 2025-2026 was opened (e1a802f).

**What was built.** 115 numbers a side and match (results, goal timing, shots, xG, kinds of chance, team play, momentum, shot places, cards, players), then
2,436 features in 37 families: form at several memories, home and away, against expectation, 22 ratings of other kinds, the eleven and who is missing, coach,
formation, rest, travel, turf, crowd, calendar, table, squad value, own meetings, referee, style against style. Noise from 14 random days on moved 0 of 137 million values up to the day; planted leaks were caught.

**1. Which signals say something the model misses?** Results only, home against away, 2017-2026, n 4,799; 5,000 shuffles, Holm over the families.

- **Yes:** ratings of other kinds (0.007), shots (0.007; share of the shots, last 8, t +6.2), xG (0.007), the favourite in context (0.007), kinds of chance (0.033), table and season (0.038),
  against expectation (0.043). Just outside: xG on target (0.054), results (0.075), who is missing (0.106).
- **With xG and goal ratings taken out too, 2023-2026:** shots (p 0.005), who is missing (0.007) and the eleven's ability (0.019) remain. xG, team play, momentum, cards, squad value and crowd do not.
- **Nothing** (unadjusted p over 0.15): rest and schedule, coach, formation, turf, referee, runs, own meetings, calendar, momentum, travel, kind of opponent, moving between divisions, style against style over all seasons.
- Draws: nothing (p 0.195). Goals in the match: a signal (p 0.009), but used in the odds it gives nothing (`totals.py`, -0.0007 to +0.0015).

**2. Does a learner improve the odds?** Log loss against the leak-free model. Some 120 variants were compared on 2020-2024: ridge, elastic net, Gaussian process, XGBoost,
LightGBM, extra trees, random forest, networks. The kind of learner hardly matters (shots on top of the anchor: -0.003 to -0.005 at the best of three settings each); what it is given does. Shots alone beat all
features with every kind, and a network given everything learns noise (+0.038 or worse).

| | 2020-2024 (2,400) | 2025-2026 (960), opened once |
|---|---|---|
| half the model, half learners taught on every league | -0.0042 (t -2.8) | +0.0035 (t +1.2) |
| **the choice: that plus 50 shot features** | **-0.0086 (t -4.5)** | **-0.0015 [-0.0076, +0.0048] (t -0.5)** |
| the model plus the shot features, no other leagues | -0.0033 (t -3.0) | -0.0030 (t -1.5) |
| other leagues plus six families | -0.0076 (t -4.4) | -0.0032 (t -1.1) |
| other leagues plus every family | -0.0050 (t -3.2) | +0.0014 (t +0.5) |

**The choice did not hold up**: a sixth of its gain was left. The part learnt from other leagues turned round. The shots part kept its size.

**3. Shots on v9.1 itself** (`on_shipped.py`, looked at afterwards). Taught only by Norway's seasons with xG it gives OBOS-ligaen -0.0014 (t -0.8); taught abroad by seasons with xG -0.0044 (t -2.8), see "A general model, then tuned to Norway". A ridge on the 50 shot features that corrects the expected goal difference, learnt on earlier seasons only:

| | 2020-2024 | 2025-2026 | 2020-2026 | Eliteserien / OBOS-ligaen |
|---|---|---|---|---|
| on v9.1 as published | -0.0025 (t -2.7) | -0.0032 (t -1.9) | **-0.0027 (t -3.3)** | -0.0007 / -0.0047 |
| on the leak-free model | -0.0033 (t -3.0) | -0.0030 (t -1.5) | -0.0032 (t -3.3) | -0.0011 / -0.0053 |
| on the mean of eight fits | -0.0036 (t -3.6) | -0.0027 (t -1.4) | -0.0034 (t -3.7) | -0.0013 / -0.0055 |

On v9.1 better in all seven seasons, Brier and RPS t -3.3. Mostly OBOS-ligaen, where xG starts in 2023. Relaxed bar: passes. Strict: passes on 2020-2026, but the shots
family was picked with those seasons in view, and the one clean test (2025-2026) has t -1.5 to -1.9. NIFS's shots are a source the model does not read, so shipping it would be a MAJOR version.

**Shots inside the engine instead** (`shots_model.py`: a share of each match's observation, all constants refitted each winter) is less good: 2021-2026 -0.0027 (t -1.5), Eliteserien
+0.0004, OBOS-ligaen -0.0058 (t -2.4). With v9.1's constants kept and only the shot weight picked on the past: +0.0004 (2019-2026). A correction on top is the better form. (Weights taught only by seasons with xG do as well as a correction: "The most promising signals as plain terms".)

**4. Against the bookmakers** (`close.py`). The choice is still behind the close, Eliteserien 2021-2026: +0.0082 [+0.0006, +0.0157] where the model has +0.0126; the model plus shots +0.0112.
Norsk Tipping 2023-2026: Eliteserien +0.0090 (from +0.0132), OBOS-ligaen +0.0063 (from +0.0176); with shots alone +0.0108 and +0.0118. Most of these seasons were used to choose, so
the gains are flattered; on 2025-2026 the choice has +0.0105 on the close (from +0.0116). Beside the bookmaker it adds nothing (+0.0001 and -0.0010).

**What the bookmaker knows** (`bookmaker.py`, never fed back). Where it parts from the model it leans on the same things: ratings, shots, xG, table, and in Eliteserien the eleven's
ability and team play. Rest, calendar and division are silent there in both divisions, and the referee in Eliteserien (Holm 0.46 or more), so they can be called empty.

**The "no" of the two rounds above stands, on better grounds** (`rescore.py`). At 30 % beside the leak-free model their predictions do help in 2022-2024 (the general models about -0.003 to -0.004 in
Eliteserien, -0.005 to -0.007 in OBOS-ligaen), where v9.1's replay had shown nothing. In 2025-2026 the eight models scored there give -0.0010 to +0.0028 and -0.0028 to +0.0013, none past t 1.3.

**Limits.** Weather was not on file for Norway here (tested later the same day, nothing: "Clubs' own answers, a load metric and the weather"). The family tests used 2017-2026, so shots were not found blind to 2025-2026, though they
come first on 2020-2024 alone too. The NIFS shots are a one-time backfill: using them live needs a fetch after each round, which the refresh does not do.

## Every signal in Europe's leagues and competitions, with xT (2026-12-31) - research, nothing published

**Question.** The owner: "Try on European leagues as well", and whether xT was fetched there (it was not). Do the signals and learners of the section above hold outside Norway, and does what
they learn there help here? Protocol and every addition to it, each committed before its own score: `experiments/improvements/ml/europe.md`. Code: `europe_signals.py`, `europe_learn.py`.

**Data.** PitchAPI's team statistics for 31,944 league matches (27 top divisions and 1,440 of Eliteserien) and 3,707 of UEFA's competitions proper (none for qualifying), 2021 on, and xT, VAEP, box entries, pressing and pace for 27,088 (nearly
all from 2024; 33-62 % of the league matches in 2021-2023; about 30 % of UEFA's then). 858 features a league match, 1,277 a UEFA match. Noise from five days on moved 0 of some 33 million values up to the day; a planted
leak was caught; made-up statistics gave no gain. Norway is in none of the training.

**1. The leagues.** Log loss on top of a ridge on goals, xG, form and rest (0.9813); minus is better.

| | matches | | leagues better |
|---|---|---|---|
| the 50 shot features as locked for Norway, 2022-2026 | 32,149 | +0.0003 [-0.0001, +0.0006] | 14 of 27 |
| **xT alone (13), 2023-2026** | 19,929 | **-0.0009 [-0.0013, -0.0005] (t -4.4)** | 22 of 27 |
| shots alone, the same matches | 19,929 | -0.0006 [-0.0011, -0.0002] (t -2.6) | 21 of 27 |
| shots and xT, the same matches | 19,929 | -0.0008 (t -3.1); over xT alone +0.0002 (t +1.0) | 20 of 27 |
| **every statistic, ridge, 2023-2026** | 25,052 | **-0.0014 [-0.0020, -0.0008] (t -4.7)** | 23 of 27 |
| the same, neural network | 25,052 | -0.0012 (t -3.5) | 22 of 27 |
| the same, LightGBM / XGBoost / extra trees | 25,052 | -0.0010 (t -3.8 to -4.8), each behind the ridge (t +2.0 to +2.2) | 21-23 of 27 |
| the same, the five averaged | 25,052 | -0.0013 (t -5.2) | 24 of 27 |

- **xT is real.** The first test of it on matches that had no part in choosing it. v8.0 shipped it on -0.0024 (t -2.25) in sample. With xT in, shots add nothing.
- **Shots are a stand-in for better numbers.** With xG in the baseline they fail the test set for them (2022 +0.0017, 2023-2025 about 0, 2026 -0.0024). On the matches with an xT history they do give -0.0006, but nothing xT does not. With xG
  hidden (`europe_why.py`, thought of afterwards) they give -0.0030 (t -7.4), 22 of 27.
- **The plain ridge is the best learner,** with 32,000 matches too. The gain is linear; trees and networks find no more in it.
- **Families, 2022-2024, results only** (Holm over 11): all but luck (goals beyond xG, 0.89) say something the baseline misses. By mean t2: xT 19, where the shots come from 16, territory 14, how the team plays 12, shots 11;
  VAEP and shot creation 6, xG 5, cards 4. The strongest single feature is the share of the match's touches in the box, last 8 matches (t +8.1).

**2. Norway.**

| learnt abroad, put on | Eliteserien | OBOS-ligaen |
|---|---|---|
| shots, on v9.1, 2022-2026 | +0.0010 (t +0.7) | -0.0022 (t -1.9); learnt in Norway -0.0053 (t -3.8) |
| every statistic, on the leak-free model (1,200) | -0.0009 [-0.0041, +0.0024] (t -0.5) | not in PitchAPI |
| every statistic, on v9.1 | -0.0010 (t -0.6) | |
| xT, on the leak-free model / v9.1, which have it | -0.0000 / -0.0010 (t -1.0) | |

The gain in Eliteserien is about the size of the one abroad, and five seasons are far too few to see it: a gain of 0.0009 with this spread needs some 16,000 matches to reach t 2. Not shipped.

**The shots correction is now a case for OBOS-ligaen alone** (2024-2026: -0.0014, t -0.8, taught by Norway's seasons with xG only; -0.0044, t -2.8, taught abroad; see "A general model, then tuned to Norway"). Eliteserien 2020-2026 -0.0007 (t -0.6). OBOS-ligaen 2020-2023 -0.0045 (t -3.2), and with xG on file, 2024-2026, still -0.0050 (t -2.7);
corrections made from its xG give nothing there (`obos_xg.py`, afterwards).

**3. UEFA's competitions.** Learnt on the misses of round five's odds. 45 combinations of learner and features on 2022/23-2024/25; the lowest log loss was written down and scored once.

| | 2022/23-2024/25 (2,565) | 2025/26-2026/27 (1,713) | proper (855) | qualifying (858) |
|---|---|---|---|---|
| **the choice: LightGBM, everything, 60 trees** | -0.0004 (t -0.4) | **-0.0012 [-0.0028, +0.0003] (t -1.4)** | -0.0009 | -0.0016 (t -1.2) |
| ridge 3 %, shots | +0.0002 | -0.0002 | -0.0009 | +0.0005 |
| ridge 3 %, everything | -0.0000 | -0.0008 (t -1.2) | -0.0016 (t -1.3) | -0.0000 |
| ratings over all of Europe alone (afterwards) | -0.0021 (t -2.6) | -0.0004 (t -0.5) | -0.0012 | +0.0004 |

- **No.** 36 of the 45 were worse than nothing on the first span, networks by up to 0.027. xT says nothing here (p 0.52 to 0.98). Ratings of territory, defending and shot places over all of Europe at once did stand out
  on 2021/22-2024/25 (Holm 0.009 each) and did not hold in the seasons after.
- **Qualifying keeps the 35 % trees:** -0.0056 against -0.0016 for the choice, which is worse than them by 0.0040 (t +2.2) and adds -0.0007 (t -0.8) under them.
- **Norsk Tipping, last:** proper +0.0099 (from +0.0107), qualifying +0.0175 (from +0.0204; the trees +0.0134). Still behind.

**Limits.** The league baseline is simpler than v9.1, so part of what the statistics give there is in v9.1 already. 2026 gives the most of every gain (-0.0043 of the ridge's), a half season in most leagues. The final UEFA
seasons had been looked at in earlier rounds.

## Better ratings of Europe's leagues, and do they give better European odds? (2027-01-01) - research, nothing published

**Question.** The owner, on the findings from abroad that are in no model: "Check it. Do we not get more accurate ratings of the European leagues that we do not publish gets more accurate odds?" Protocol, committed before the scores: `experiments/improvements/ml/europe_better.md`; code
`europe_better.py`. No odds are read. 2025-2026 had been scored before for other forms of the same statistics.

**1. Better ratings of the leagues: yes, with touches in the box.** In the filter that rates every club (v10.0), parts of a match's xG are replaced by other counts, in goals at the league's rate. Shares chosen on 27 leagues 2022-2024 (21,281 matches), scored once on 2025-2026 (10,868), against the same
filter with how much xG counts and how noisy a result is chosen again on the same seasons:

| log loss of the next league match | chosen share | 2022-2024 | 2025-2026 | leagues better |
|---|---|---|---|---|
| **the choice: touches in the box for half of the xG, results trusted more** | .5 | -0.0007 (t -2.5) | **-0.0018 [-0.0027, -0.0009] (t -3.8)** | 17 of 27 |
| touches in the box alone | .5 | -0.0005 (t -1.7) | -0.0015 (t -3.2) | 19 |
| shots inside the box | .3 | -0.0003 (t -1.8) | -0.0008 (t -3.3) | 19 |
| xT | .2 | -0.0001 (t -0.6) | -0.0006 (t -3.1) | 20 |
| passes in the other half / shots / corners / on target / big chances | .1 / .2 / .1 / .1 / .1 | -0.0001 to +0.0001 | -0.0006 / -0.0005 / -0.0004 / -0.0003 / +0.0000 | 13 to 19 |

Nothing was worth adding beside the touches. xT helps less here than on top of odds (-0.0011), and is on file for about half of the matches with xG before 2024. The noise a result has beside its xG (0.3) stands at the end of its grid.

**2. Better European odds from them: no.** The page's whole model (`europe_strengths.py`, walked forward) on the European matches 2022/23 to 2026/27:

| | all (4,278) | 2022-2024 | 2025-2026 | proper | qualifying |
|---|---|---|---|---|---|
| **with the touches, against the same ratings without** | **+0.0003 [-0.0002, +0.0009] (t +1.1)** | +0.0004 | +0.0003 | +0.0004 | +0.0003 |
| ... both clubs from the 27 leagues (2,158) | +0.0010 (t +2.0) | +0.0010 | +0.0010 | | |
| **v10.0's league ratings in place of the ones the page's odds use** | **-0.0013 [-0.0034, +0.0009] (t -1.2)** | -0.0004 | -0.0027 (t -1.6) | -0.0016 | -0.0010 |
| v10.0's with the touches, in UEFA's own matches too, against the page | -0.0013 (t -1.2) | -0.0006 | -0.0025 (t -1.5) | -0.0018 | -0.0009 |

- **What the touches know does not travel.** The interval leaves no room for a gain of the size they have at home, and it is not that clubs lack the count: where both have it, it is no better. Why is not settled.
- **The page's odds still stand on the leagues' old constants** (until v10.0's part two, which the owner asked for after this). v10.0's are a little better in both halves, which the rule written before asked for, but the gain is from two seasons (2022 -0.0028, 2026 -0.0060; 2023-2025 +0.0014, 0.0000, -0.0001) and not certain.

**3. Recent play on the European odds: no.** The term v10.0 has in Norway (half-life 3), a club's number taken against what its rating at home goes with: shots +0.0002 (t +0.3; 2022-2024 +0.0003, 2025-2026 0.0000), touches in the box +0.0013 (t +1.8; +0.0022, -0.0001). Competitions proper -0.0011 (t -1.2) and +0.0006,
qualifying +0.0016 (t +2.4) and +0.0020 (t +2.3). Half of it -0.0001 and +0.0003; half-lives of 2, 5 and 8 +0.0001, +0.0004, +0.0007 for shots and +0.0009, +0.0014, +0.0018 for touches. In the leagues that taught it, the same term is worth t +14 and +17.

**4. From what the site keeps up to date by itself (thought of afterwards).** The page's strengths are a file made by hand (open item). On v10.0's live ratings with every part -0.0013 as above; without squad values +0.0014 (t +0.9; 2022-2024 +0.0036, t +1.8), the ratings alone +0.0019 (t +1.1). So the squad values,
which change twice a year, should stay.

**Checks.** With every share at 0 the filter is v10.0's to the last bit. Noise from 2025's first day on changed 0 of 10,060 gaps and 0 of 3,708 numbers of recent play up to it. Touches dealt to other matches of the league and season: +0.0081. The home side's next result hidden in them: -0.0023, so a leak shows.

**Verdict.** Touches in the box make the ratings of every club better and the European odds no better. Fotmob lists them by club for a season (`touches_in_opp_box_team`), so they can be had as the xG is, by what has been added since the last visit: one request more a league. Nothing is changed yet; the owner decides.

## Should UEFA's competitions move a club's rating? (2026-12-31) - research, nothing published

**Question.** The owner: "Also check if we should use Uefa leagues for rating changes". Today a league rating moves on league matches alone; European results are read only by the European odds (-0.0097 there, t -4.7). Never tested before: do they say anything about the club's next *league* matches?
(Cup ties between two league clubs as rating updates: nothing, logged above.) Protocol, committed before the scores, and three additions, each before its own: `experiments/improvements/ml/europe_rating.md`. Code: `europe_rating.py`.

**How.** `europe_state.py` says what to expect of each European match from what was known; what the match shows beyond that moves the club's Elo and attack/defence by a share (0 to 1) of what a league match would. 415 matches of Norwegian clubs since 2015.
A share of 0 is `market_oos.py` to the last bit; noise in European scores changes no earlier odds (a planted leak was caught in one of its two cases on each baseline).

| Eliteserien 2019-2026, n 1,920 | v9.1 | leak-free | 2025-2026 (v9.1 / leak-free) |
|---|---|---|---|
| **share picked on the seasons before** (0 in 14 of 16) | +0.0000 | +0.0000 | +0.0000 / +0.0000 |
| always 0.5 | -0.0003 (t -0.9) | -0.0004 (t -1.5) | -0.0001 / +0.0001 |
| always 1 | -0.0004 (t -0.5) | -0.0007 (t -1.3) | +0.0002 / +0.0004 |
| always 0.5, the 912 matches with a club in Europe the year before | -0.0005 (t -0.7) | -0.0008 (t -1.3) | |

**Every other league on file** (2018/19-2026/27, 42,666 matches with such a club): a share of 0.5 gives **-0.0010 (t -6.9)**, better in 34 of 48 leagues, 2025-2026 -0.0009 (t -3.6); 0.25: -0.0006 (t -8.6); picked on the seasons before -0.0009 (t -3.1); a share of 2 is worse.
It is the result itself: the same surprises dealt to random clubs in Europe that year are worse in six of six deals (+0.0002 to +0.0009), and the real ones beat them by 0.0015 (t -9.3).
Not clean: matches of neither club get 0.0003 worse (t +3.5), also with the odds curve kept. It took three forms to get there (first a fault of mine that moved whole leagues, +0.0003 at 0.5; then the club against its league's mean, -0.0004, t -3.1; last only the club itself, as in Norway's engine).

**Verdict: true, but too small to matter in Norway.** By the rule set beforehand it does not go on (0.0000 picked, and 2025-2026 is not below 0 on both), so no full refit was made. A fixed share of 0.5 would be worth about 0.0004 in Eliteserien, a tenth of the plain terms below. It reads new data, so it would be a MAJOR version by itself.

## The most promising signals as plain terms (2026-12-31) - research, nothing published

**Question.** The owner: "Check if we can gain anything from just adding the most promising signals to our model normally, not using machine learning". Protocol, committed before the scores, with each addition before its own: `experiments/improvements/ml/plain.md`. Code: `plain_terms.py`, `plain.py`, `plain_box.py`.

**Two plain forms.** A *weight*, as xT has: a share of a match's xG replaced by another count at its worth in goals. A *term*, as missing regulars have: one number a match times one coefficient (for form: what a side has beyond what a side that good usually has, taught by 27 leagues abroad from 2021).
Taught and picked only on seasons that have the data. Eliteserien 2023-2026 (960) and OBOS-ligaen 2024-2026 (720). Everything off is `market_oos.py` to the last bit; noise in results changes no earlier coefficient.

| constants kept, all matches it is known for | v9.1 | leak-free | 2025-2026 (v9.1 / leak-free) |
|---|---|---|---|
| term: **box share** (share of the touches in the box, last 8; Eliteserien) | -0.0017 (t -0.6) | -0.0058 (t -2.0) | -0.0001 / -0.0026 |
| term: shot share | +0.0007 | -0.0009 | +0.0012 / +0.0005 |
| term: on target | +0.0001 | -0.0020 | +0.0008 / -0.0002 |
| term: xG form (is it only form?) | +0.0013 | -0.0011 | +0.0036 / +0.0021 |
| term: xT form (Eliteserien) | +0.0003 | -0.0025 | +0.0011 / +0.0003 |
| term: territory (Eliteserien) | +0.0001 | -0.0026 | +0.0008 / -0.0002 |
| term: regular eleven / under 22 (Eliteserien) | +0.0017 / +0.0001 | +0.0008 / +0.0002 | +0.0013, -0.0017 / +0.0009, -0.0017 |
| term: first start back / tournament men (Eliteserien) | +0.0002 / +0.0003 | +0.0003 / -0.0000 | +0.0003, +0.0005 / +0.0004, +0.0001 |
| term: heat | -0.0002 | -0.0004 | +0.0001 / -0.0000 |
| weight: **shots** | -0.0006 (t -1.5) | -0.0022 (t -2.4) | -0.0010 / -0.0023 |
| weight: on target | -0.0002 | -0.0005 | -0.0005 / -0.0004 |
| weight: touches in the box (Eliteserien) | -0.0009 | +0.0002 | -0.0018 / +0.0004 |

**All constants refitted each winter on the past**, with the signal against without it. The first try was wrong: it gave shots -0.0051 with a weight of 0 picked in 2023 and 2024, because the search for constants had stopped in a poor place for the reference. The second, from shared starts, still had a reference short of its best in 2026.
The last one is nested (a signal at 0 is the reference) and also averaged over 7 to 16 starts a season, which takes the search's luck out:

| mean over the starts | all 1,680 | Eliteserien | OBOS-ligaen | 2025-2026 |
|---|---|---|---|---|
| box share | -0.0025 [-0.0047, -0.0002] (t -2.2) | **-0.0045 (t -2.4)** | +0.0002 | -0.0023 (t -1.4) |
| shots | -0.0018 [-0.0035, -0.0001] (t -1.9) | -0.0000 | **-0.0041 (t -3.0)** | -0.0022 (t -1.5) |
| **both** | **-0.0035 [-0.0063, -0.0007] (t -2.6)** | -0.0037 (t -1.8) | -0.0033 (t -2.2) | -0.0041 (t -2.0) |
| both, best place found | -0.0040 (t -2.8) | -0.0038 (t -1.8) | -0.0043 (t -2.2) | -0.0053 (t -2.2) |

By season, both: -0.0001, -0.0040, -0.0048, -0.0035. Box share alone in 2026: -0.0004. Box share dealt to random matches of the season does as well in 56 of 2,000 on v9.1 and 0 of 500 on the leak-free model.

**Verdict.** Two are worth adding, one a division: **box share in Eliteserien and shots in OBOS-ligaen**. Relaxed bar: both pass. Strict: no, with 14 signals tried (Holm) nothing is past it, and they were picked because they had done well on these seasons.
For shots one plain weight does as well as the machine-learned correction (-0.0044 on v9.1, -0.0036 tuned) and is simpler. The old in-engine try (all matches 2021-2026 -0.0027, OBOS-ligaen -0.0058; v9.1's constants kept +0.0004) had picked its weight on seasons without xG too.
On v9.1's own constants the gains are much smaller: those were chosen with these seasons in view, so a release would refit all of them. The rest of the signals say nothing as plain terms.

**What it would take.** Box share is in `match_extras.json` already, which the refresh fills after each Eliteserien match; written anew from that file it is the same number in every match of 2021-2025, and noise in later matches changes nothing. The file lacks the 40 matches of 2026 that PitchAPI does not list (11 July to 9 August); the research file used here has their touches, so they can be filled from it. Shots need a fetch from NIFS after each round of OBOS-ligaen. Either is new data to the model: MAJOR.

## A general model, then tuned to Norway (2026-12-31) - research, nothing published

**Question.** The owner: "And how about a general model, then finetuned to Norway? Did you try that?" Three times, none as it should be: "General models" above (6 times the weight on Norway, or a transformer trained on: nothing), half the model and half learners of every league (-0.0042, then +0.0035;
taught from 2015 on, xG or not), and what 27 leagues teach put on Norway as it is. Now taught abroad only by 2021 on with an xG history, then moved only as far as Norway's right seasons ask for. Protocol and code before any score: `experiments/improvements/ml/tuned.md`, `tuned.py`. Main numbers were fixed beforehand
(tuned at 0.3; whole models at 30 %). Noise from a season's first match day on, at home and abroad, changed 0 predictions; a planted leak was caught. 2025-2026 had been scored in other rounds.

**1. A whole model: no.** 75 ratings, form and rest features; abroad, then tuned. Eliteserien 2023-2026 (958), OBOS-ligaen 2024-2026 (716), 30 % of it:

| | Eliteserien, v9.1 / leak-free | OBOS-ligaen, v9.1 / leak-free | leak-free, 2025-2026 alone |
|---|---|---|---|
| ridge | +0.0031 (t +2.6) / -0.0011 (t -0.8) | +0.0020 / -0.0023 (t -1.1) | +0.0008 / +0.0024 |
| LightGBM | +0.0033 (t +2.7) / -0.0011 (t -0.7) | +0.0013 / -0.0035 (t -1.6) | +0.0002 / +0.0022 |
| network | +0.0031 (t +2.7) / -0.0011 (t -0.8) | +0.0019 / -0.0025 (t -1.2) | +0.0010 / +0.0022 |

What it gives beside the leak-free model comes from 2023-2024. **Tuning adds nothing** to the model as it comes from abroad: -0.0004 to +0.0004 in all twelve.

**2. Corrections taught abroad: shots in OBOS-ligaen, yes.** Ridge, on top of the model:

| | | as it comes from abroad | **tuned (main)** | Norway alone | tuned, 2025-2026 |
|---|---|---|---|---|---|
| **OBOS-ligaen (720), 50 shot features** | v9.1 | **-0.0044 [-0.0074, -0.0014] (t -2.8)** | **-0.0036 [-0.0067, -0.0005] (t -2.4)** | -0.0014 (t -0.9) | -0.0019 (t -1.0) |
| | leak-free | -0.0043 (t -2.6) | -0.0049 [-0.0091, -0.0006] (t -2.4) | -0.0034 (t -1.4) | -0.0017 (t -0.7) |
| Eliteserien (960), 50 shot features | v9.1 / leak-free | -0.0005 / -0.0002 | -0.0013 (t -0.8) / -0.0024 (t -1.2) | -0.0022 (t -1.8) / -0.0041 (t -1.9) | -0.0017 / -0.0021 |
| Eliteserien, xT | v9.1 / leak-free | -0.0012 / -0.0001 | -0.0005 / -0.0005 | +0.0008 / +0.0001 | -0.0003 / +0.0003 |
| Eliteserien, every statistic | v9.1 / leak-free | -0.0017 (t -0.9) / -0.0010 | -0.0014 (t -0.9) / -0.0019 (t -1.0) | 0.0000 / -0.0016 | -0.0030 (t -1.3) / -0.0024 |

- **This answers what the recheck below left open:** the lesson was right, Norway's own seasons with xG were too few to teach it. Here no match without xG taught it, and as it comes from abroad no Norwegian result either. By season on v9.1: -0.0062, -0.0043, -0.0027. Brier t -2.8, RPS t -3.0.
- Afterwards (`why`): the correction is about the right size (1.48, se 0.56, better for each goal added; leak-free 1.21), and dealt to random matches of the season it did as well in 3 of 2,000 (leak-free 2). The -0.0022 logged before for 2022-2026 was held down by 2022 (+0.0046), taught by one season abroad.
- **Against it:** shots were singled out with these seasons in view; 2025-2026 alone is -0.0035 (t -1.9) as it comes from abroad and -0.0019 (t -1.0) tuned; the gain has shrunk each season. The choice on 2023-2024 (moved furthest) got -0.0015 (t -0.6).
- Tuned or not makes no certain difference anywhere (OBOS-ligaen +0.0008, t +0.8, and -0.0005, t -0.3).

**Verdict.** A whole general model: no, tuned or not. The shots correction for OBOS-ligaen is again the best candidate, now taught abroad: passes the relaxed bar set beforehand (below 0, also on 2025-2026, on both baselines), not the strict one. It would need NIFS's shots after each round and be a MAJOR version. Not built; the owner decides.

## The learners rechecked on the seasons that have the data (2026-12-31) - research, nothing published

**Question.** The owner: "Are you certain that you've done everything correctly? Much of the data is not available until 2023, so training on data before that would be training on the wrong data." Right for much of it. The load, injury and
seven-ideas rounds were taught by 2018 on and Norway's feature round by 2016-2017 on, though Eliteserien has xG from 2020 and line-ups from 2021, OBOS-ligaen xG from 2023 and the rest of Europe both from 2021. "Every signal in Europe's
leagues" was taught by 2021 on, but the league baseline under it by 2015 on, with its xG columns empty. Protocol, committed before any number: `experiments/improvements/ml/recheck.md`; code `recheck.py`. A recheck, not a clean test: 2025-2026 had been scored before.

**Now:** taught by Eliteserien 2021 on, OBOS-ligaen 2023 on, the others 2021 on, and only by matches where the features are known; chosen on 2023-2024. Run the old way the code gives the logged numbers back. Noise from a season's first day on
changed 0 predictions of it; a planted leak was caught.

**1. The shots correction for OBOS-ligaen does not stand when Norway's own seasons with xG teach it: the one gain that had been put forward for the site.** (Later the same day: taught abroad by seasons with xG it does, -0.0044, t -2.8; see "A general model, then tuned to Norway".) 50 shot features, OBOS-ligaen 2024-2026 (720 matches, all with xG behind them):

| taught by | on v9.1 | on the leak-free model |
|---|---|---|
| all seasons, as logged | -0.0050 [-0.0088, -0.0013] (t -2.7) | -0.0055 (t -2.4) |
| **the right seasons** | **-0.0014 [-0.0047, +0.0019] (t -0.8)** | **-0.0033 [-0.0088, +0.0020] (t -1.3)** |
| only seasons without xG | -0.0054 (t -2.5) | -0.0032 (t -1.3) |

- By season, right seasons on v9.1: -0.0034, -0.0019, +0.0011. The gain comes from what was learnt before the division had xG. Eliteserien 2022-2026: -0.0003 before, -0.0005 (t -0.4) now.
- Wrong lesson or too few matches? (`why`, thought of afterwards.) Not settled here; too few, by "A general model, then tuned to Norway". As few matches drawn from the seasons without xG teach v9.1 more than the right seasons do in 39 draws of 40, and the leak-free model less in 39 of 40. What the two spans teach hardly agrees (r 0.24 and 0.15).
- The -0.0047 over 2020-2026 counted 2020-2023, when OBOS-ligaen's baseline had no xG or no history of it. **Not to be shipped on this.**

**2. The other rounds.** Log loss on 2025-2026, each taught the old and the right way:

| | logged | right seasons | |
|---|---|---|---|
| Norway: the choice (weather / age / time since return, before; everything new, LightGBM, now) | +0.0010 / +0.0001 / -0.0002 | +0.0012 (t +0.7); before that -0.0019 on 2023-2024 | still nothing: 0 of 34 sets have an interval below 0 |
| UEFA: the choice (load metric / national teams, before; time since return, now) | +0.0002 / -0.0010 | -0.0005 (t -0.5) | still nothing: 0 of 30 |
| UEFA proper, every signal, LightGBM | -0.0009 (t -0.7) | -0.0003 (t -0.3), taught by matches with statistics | weaker still |
| other leagues, the load metric | -0.0005 (t -1.9) | **-0.0006 [-0.0011, -0.0000] (t -2.1)** | stands, just |
| other leagues, national teams | -0.0004 (t -2.3) | **-0.0004 [-0.0008, -0.0001] (t -2.4)**; 2023-2024 -0.0004 (t -3.7) | stands |
| other leagues, the choice now: all seven ideas | | -0.0005 [-0.0010, +0.0001] (t -1.7) | weak |
| unified rating, load, LightGBM | -0.0019 (t -6.7) | **-0.0018 [-0.0024, -0.0012] (t -6.0)** | stands |
| ... each league put right, the eleven's load / load metric | -0.0013 / -0.0012 | **-0.0013 (t -3.9) / -0.0012 (t -3.5)** | stands |
| ... all seven ideas (the choice now) | -0.0008 (t -2.0) | **-0.0010 [-0.0016, -0.0004] (t -2.9)**; beside the load metric -0.0002 (t -0.5) | stands, alone |
| time since return, beside the load metric | 0.0000 to +0.0001 | +0.0001 | still nothing |

From 2023 on alone the same picture: the load metric in the other leagues -0.0007 (t -2.7), unified -0.0014 (t -4.0).

**3. xT and the statistics abroad stand, and are a little stronger.** 27 leagues, 2023-2026, on a baseline that may weigh goals and xG afresh where there is an xG history:

| | old baseline | new baseline |
|---|---|---|
| xT (19,929) | -0.0009 (t -4.4) | **-0.0011 [-0.0016, -0.0006] (t -4.4)**, 22 of 27 leagues |
| 50 shot features, the same matches | -0.0006 (t -2.6) | -0.0009 (t -3.3); beside xT nothing more |
| every statistic, ridge (21,755 with statistics) | -0.0016 (t -4.6) | **-0.0022 [-0.0029, -0.0015] (t -6.0)**, 22 of 27 |

The baseline itself hardly moved: -0.0001 on 2023-2024, +0.0002 (t +1.4) on 2025-2026. So the statistics were not mending a baseline taught on empty columns. (The logged -0.0014 for every statistic also counted 3,297 matches without any.)

**4. Do clubs differ?** On the right seasons the same: other leagues only against stronger or weaker sides (0.06, Holm 0.027; before 0.06, 0.027), Norway nothing (heat nearest, Holm 0.97; rain p 0.96, matches in 14 days p 0.98).

**What the old way did.** With LightGBM on UEFA's competitions every one of 13 sets looked like a gain on 2025-2026 (-0.0003 to -0.0023), useless ones too; on the right seasons they run from -0.0015 to +0.0006 with none past t -1.5. The trees had learnt
the level of seasons without xG. For a ridge on line-up features it made little difference: those are empty before 2021 and an empty column teaches nothing. Made-up results cost the same both ways (Norway, 20 sets: time since return +0.0011 where line-ups are known), so the +0.0066 of one set in the injury round was mostly bad luck.

**Verdict.** Nothing for v9.1 from these rounds as they were taught. Abroad the findings hold. **Rule from now on:** a learner is taught only by seasons in which the baseline and the features had what they have today.

## Seven ideas nobody had tested (2026-12-31) - research, nothing published

**Question.** The owner: are there features not tested yet; then "Test all". Checked first against the 2,436 names of the feature round and this log. Protocol, data checks and what was to be scored, each committed before its score: `experiments/improvements/ml/seven.md`; code `seven_data.py`, `seven.py`.

New data: every club's level at the time on one scale, following its players; birth dates and heights from the open `transfermarkt-datasets` (CC0, nothing asked of Transfermarkt; 78 % of Eliteserien's starters, 84 % abroad; names and matches agree on the man for 99.1 %); the World Cup squads of 2022
and 2026 (PitchAPI, 168 requests). Wikidata was left alone: its robots.txt bars scripts. Noise after a day changed nothing up to it, a planted leak was caught, made-up results gave no gain.

**Odds.** Ridge or LightGBM, whichever was better on 2020-2024, scored once on 2025-2026 (minus is better); "known" matches only from 2021. N: 2,400 and 960 matches; UEFA 3,916 and 1,713; other leagues 43,854 and 17,674; unified rating 50,170 and 20,347, and with each league put right (S).

| | Norway, leak-free, 2020-2024 | UEFA 2020-2024 | other leagues 2025-2026 | unified rating 2025-2026 | S 2025-2026 |
|---|---|---|---|---|---|
| who came and who went | -0.0003 (t -0.9) | +0.0001 | -0.0002 (t -1.5) | -0.0010 (t -3.7) | 0.0000 |
| flanks | +0.0003 (t +1.0) | no data | no data | no data | no data |
| out of position | -0.0001 (t -0.5) | -0.0001 | -0.0000 (dev) | -0.0007 (t -2.8) | 0.0000 |
| takers missing | -0.0001 (t -0.3) | no data | no data | no data | no data |
| age and height | -0.0003 (t -1.0), chosen: **+0.0001** on 2025-2026, v9.1 +0.0009 (t +0.8) | +0.0001 | -0.0001 | -0.0006 (t -2.9) | -0.0001 |
| national teams | -0.0001 (t -0.5) | -0.0001, chosen: -0.0010 (t -1.4) on 2025-2026 | **-0.0004 [-0.0007, -0.0001] (t -2.3)** | -0.0006 (t -2.2) | -0.0004 (t -1.7) |
| missing, known days ahead | +0.0003 (t +0.9) | +0.0000 | +0.0000 | -0.0008 (t -3.1) | -0.0003 (t -1.4) |
| all | +0.0001 | +0.0001 | -0.0001 (dev) | -0.0011 (t -2.5) | -0.0008 (t -2.0) |

Beside the load metric none adds for certain: national teams -0.0002 to -0.0004 (t -1.4 to -1.8), all of them -0.0004 to -0.0005 (t -1.1 to -1.4). Much of what R gains is its leagues' scale, as before: S gains less.

**What the ideas are worth in goals** (each alone; other leagues, 2020-2024 then 2025-2026):
- **Who went:** a tenth of last year's starts gone costs 0.06 and 0.04 goals in the first five matches (t -2.3, -2.0; unified rating 0.09 and 0.06, t -3.5, -3.1), half of that later. Eliteserien 0.15 and 0.11 (t -1.7, -1.0; 103 and 73 matches), where a side has 24 to 29 % gone. By itself, thought of after the last seasons were opened, it
  gives the odds nothing (Norway +0.0004 and +0.0006; other leagues -0.0001 both).
- **Who came:** a new man from a better club helps (+0.03, +0.02 per unit of level, t +3.0, +2.2); one from no club on file costs 0.03 and 0.01.
- **Out of position:** a defender further up -0.03 and -0.09 (t -1.2, -3.5); a man on his other side -0.02 and -0.05. Norway unclear.
- **Age:** the eleven's mean says nothing (t +1.7, -1.0). A man under 22 -0.03, then -0.01. Old legs on short rest or in a crowded fortnight: nothing (t -0.8, -1.2; -0.2, -0.1). Height: nothing.
- **National teams:** each starter who has been at a tournament +0.03 (t +3.6, +3.7; UEFA +0.04, t +2.0, +1.9): quality the rating lacks. The first match after a break is no worse for sides with many of them; in UEFA's competitions they do better (+0.07, +0.08, t +2.5 both), not planned for and so only a lead.
- **Missing:** a regular out today -0.04 and -0.03 (t -9.9, -6.3). Who was out of the last squad says most of it (r 0.77), but gave only about 40 % of the gain in the odds on 2020-2024, and neither gained in the leagues on 2025-2026.
- **Flanks and takers** (Eliteserien only, 826 and 460 matches): no sign, and the ridge made the odds worse with flanks (+0.0009, t +2.5).

**Limits.** Who was called up for an ordinary break is on no free source found, so tournament men stand in; Norway has almost none of them. Fotmob's injury reports are saved only since 12 December 2026: test them after a season. Euro 2021 and tournaments before 2022 are not in. Norway's 460 last matches with squads cannot show a gain under about 0.003.

**Verdict.** Nothing for v9.1 or UEFA. For the other leagues, if they are ever priced: tournament men beside the load metric. (Taught by 2018 on, before the data began; the verdict held in "The learners rechecked on the seasons that have the data".)

## Time since injury when on the pitch (2026-12-31) - research, nothing published

**Question.** The owner: "Time since injury when on pitch?" The section below called injuries untestable, wrongly: line-ups with benches show them. Protocol, committed before any score, and the choices before 2025-2026: `experiments/improvements/ml/back.md`; code `back.py`.

**A comeback:** a regular in neither the eleven nor on the bench for 3 club matches or more and 21 days or more, then in the same club's squad again. 11,834 of them in 34,534 matches since 2021, 368 with a start in Eliteserien. It fits: of 15
regulars fotmob reported hurt on 12 December 2026, 12 were out by this definition; of 207 not reported, 8. Checks: noise in later line-ups changed nothing before them, a planted leak was caught, made-up results gave no gain.

**1. The player himself** (Eliteserien 2021-2026, 31,636 starts, against his own other starts in the same kind of match):

| start since coming back | minutes | fotmob rating | the same, minutes held equal | VAEP per 90 |
|---|---|---|---|---|
| first | **-7.0 (t -9.7)** | -0.155 (t -4.6) | -0.055 (t -1.6) | -0.022 (t -0.9) |
| second and third | -1.3 (-2.5) | -0.047 (-1.7) | -0.026 (-1.0) | -0.013 (-0.7) |
| fourth to sixth | -0.8 (-1.7) | -0.044 (-1.7) | -0.033 (-1.3) | -0.025 (-1.3) |
| seventh to eleventh | -1.1 (-2.2) | -0.032 (-1.3) | -0.019 (-0.8) | -0.002 (-0.1) |

He is taken off earlier on his first start; most of the lower rating is that (this reading was thought of afterwards). For the minutes he plays he is about as good as before. A long absence (8 matches or more) is no worse than a short one.

**2. The side**, goals per starter on his first start back, with the load metric and the regulars still out beside it: other leagues +0.01 (2020-2024) and -0.03 (2025-2026, t -1.5); unified rating -0.01 and -0.05 (t -2.2); UEFA -0.19 (t -2.7) and -0.10 (t -1.5), the same
way but too few matches (1,255 and 770) to be sure; Norway +0.06 and +0.11 (t +1.1). Later starts: nothing that held (Norway's seventh to eleventh, +0.16 with t +3.2, was -0.07 on 2025-2026).

**3. The odds**, the choice of 2020-2024 scored once on 2025-2026:

| | choice (ridge) | 2020-2024 | 2025-2026 | what it adds to the load metric there |
|---|---|---|---|---|
| Norway, leak-free (960) | time since return | -0.0001 (t -0.2) | -0.0002 (t -0.2); v9.1 -0.0003 (t -0.3) | |
| UEFA (1,713) | time since return | -0.0004 (t -1.0) | -0.0005 [-0.0022, +0.0013] (t -0.5) | |
| other leagues (17,674) | load and return | -0.0003 (t -2.3) | -0.0004 (t -1.4) | +0.0001 (t +0.7) |
| unified rating (20,347) | load and return | -0.0009 (t -4.9) | -0.0014 (t -3.6) | +0.0000 (t +0.2) |
| the same, leagues put right | load and return | -0.0008 (t -4.5) | -0.0012 (t -3.2) | +0.0000 (t +0.2) |

**Limits.** An absence is not a diagnosis: suspensions, quarrels and national-team tournaments are in it, and a first match back in a domestic cup is not seen. A Norwegian side has a starter on his first start back in few matches, so a small effect could hide.

**Verdict.** Not for v9.1: the load metric already holds what there is to know. Worth another look for UEFA's competitions when more seasons have line-ups. (Taught by 2018 on, before the data began; the verdict held in "The learners rechecked on the seasons that have the data".)

## Clubs' own answers, a load metric and the weather, on four models (2026-12-31) - research, nothing published

**Question.** The owner: are there features left out, such as clubs that are better in the rain or cope better with load, and a load metric; on the Norwegian model, UEFA's, the other leagues' and the unified
rating (`europe_state.py`, every club in Europe on one scale). Protocol, with each addition committed before its own score: `experiments/improvements/ml/gaps.md`. Code: `gaps.py`, `export_unified.py`, `unified_lineups.py`.

**What was missing.** In the 2,436 + 858 + 1,277 features of the two sections above a condition meant the same for every club; Norway had no weather; load was matches and minutes in the last days. New: the weather at all 5,760
Norwegian matches (`fetch_norway_weather.py`); for the club and for its eleven, starts lately (half-life 5 days) and what they are used to (28 days), UEFA's matches in; a slope of its own for every club in up to 43 conditions;
conditions that meet a style. Not testable then: age (tested since: "Seven ideas nobody had tested"), call-ups (no data), injuries (read off the line-ups: "Time since injury").
Checks: noise from a day on moved 0 values up to it (two leaks were found this way and mended before any score), a planted leak was caught, and 40 sets of made-up results gave a mean t2 of 0.8 to 1.2 on all four models (chance 1).

**1. Odds.** Lowest log loss on 2020-2024 of load, weather, clubs' own answers and everything new, with a ridge and LightGBM; that one scored once on 2025-2026.

| | choice | 2020-2024 | 2025-2026 |
|---|---|---|---|
| Norway, leak-free (2,400 / 960) | weather, ridge | -0.0002 (t -0.2) | +0.0010 (t +0.6); on v9.1 +0.0027 (t +1.8) |
| UEFA, round five (3,916 / 1,713) | the load metric, ridge | +0.0003 (t +1.1) | +0.0002 (t +0.9) |
| other leagues, ridge on goals and xG (43,854 / 17,674) | the load metric, ridge | -0.0003 (t -2.7) | -0.0005 [-0.0010, +0.0000] (t -1.9) |
| **unified rating** (50,170 / 20,347) | load, LightGBM | -0.0011 (t -6.3) | **-0.0019 [-0.0025, -0.0014] (t -6.7)**: leagues -0.0021, UEFA +0.0004 |
| **the same, each league's level and slope put right first** | the eleven's load, ridge | -0.0007 (t -4.8) | **-0.0013 [-0.0021, -0.0006] (t -4.0)**: leagues -0.0014, UEFA -0.0004 |

- **The load metric** is four numbers: how often the eleven has been starting over a month, how much in the last days, the share without a start in three weeks, and a UEFA match in the four days before. On 2020-2024 the first carries it (t 9 to 12):
  it says how much of the usual side is playing. **Tiredness is weak:** starts in the last days, that being equal, t -1.9 to -2.8, and about 0 on results alone. After a UEFA match a side does about 0.1 goals worse than its
  rating (t -3.3 to -3.9), which Norway's 205 such sides did not show (+0.11, t +1.1).
- Norway's and UEFA's models know the line-up already (v9.0, round five), which would explain why it gives nothing there: Norway -0.0002 to +0.0011.
- **Each league put right** gives the unified rating -0.0009 and -0.0017 (t -3.5) in the leagues, and is worse in UEFA's competitions (+0.0013, t +2.6; +0.0003).
- **Telling the rating who played before it learns from a result: no** (`unified_lineups.py`, 2023-2026). In the forecast -0.0007 (t -2.6) in the leagues; in the update +0.0004 (t +5.4), worse; UEFA +0.0003 to +0.0029.

**2. Do clubs differ?** The true spread between clubs in goals a match for one standard deviation of the condition, each league's own slope out, Holm over the conditions.

| | other leagues (989 clubs) | Norway (45 clubs, 2017-2026) |
|---|---|---|
| matches in 14 days, 30 days, lately against used to | none (p 0.15 to 0.72), under 0.045 | none (p 0.43 to 0.75), under 0.065 |
| 3 days' rest or fewer | none (p 0.27), under 0.03 | none (p 0.68), under 0.04 |
| rain | not on file; UEFA none (p 0.78) | none (p 0.998: less spread than chance gives) |
| cold, heat, wind, snow | UEFA none (heat nearest, p 0.06) | none (p 0.15 to 0.8), under 0.065 |
| turf, travel, evening, derby, referee | | none (p 0.19 to 0.7) |
| **against stronger or weaker sides** | **0.06 (Holm 0.027)** | none (p 0.81) |
| late in the season; home edge | 0.04 (0.10); 0.035 (0.15) | none (p 0.12; 0.79) |

- **Rain, by club:** the furthest out of 42 are Aalesund +0.40 goals a match (t +2.1) and Fredrikstad -0.49 (t -1.9); two past t 2 are expected by chance, one was found, and mean t2 is 0.84 where chance gives 1.
  Busy weeks: Molde -0.84 with four matches or more in 14 days (t -2.6, 22 matches), Rosenborg +0.23, Bodo/Glimt -0.15; too few clubs to tell (5).
- **Such traits hardly last.** A club's slope in 2018-2021 against 2022-2026, 334 clubs: home edge r 0.13 (p 0.009), stronger or weaker sides 0.09 (0.07), matches in 14 days 0.07 (0.11), after a UEFA match -0.20. So they price nothing:
  worse on all four models' development seasons with a ridge (+0.0001 to +0.0013). LightGBM gained 0.0007 with them on the unified rating, and 0.0001 (t -1.0) once each league was put right.

**3. On average.** Norway: no new family (weather nearest, Holm 0.51: favourites a little weaker in heat, t -2.7). UEFA: none (Holm 1.00). A condition that meets a style looked strong in the leagues (Holm 0.002), but the products were centred
a little off and so held possession itself; put right, t 0.3 to 1.6.

**Limits.** The weather is a reanalysis of what it was at the home club's usual ground, on a grid of 9 to 25 km, not a forecast. No cup matches outside Norway, no line-ups in qualifying. A spread between Norwegian clubs under about 0.06 goals cannot be seen. A league's
line-up is known about an hour before kick-off.

**Verdict.** Nothing for v9.1 or the European odds. If the site ever prices other leagues' matches, the unified rating should be given each league's own slope and how regular the eleven is. (Taught by 2018 on, before the data began; the verdict held in "The learners rechecked on the seasons that have the data".)

## Rest days and European weeks, a third time (2026-12-30) - nothing shipped, no version

Asked again now that the European matches are on file. `rest_days.py` on v9.1, Eliteserien 2016-2026 (2,640 matches), calendar with
UEFA matches (qualifying in) to 17 December 2026 and the cup. New since the two tests before (elo-v12.0, 1.9): xG, the closing line's distance
from the model, and a control for "this club plays in Europe this season", so that a club rated wrongly all year does not read as tired.
Slope for the side with the feature (t), beside that control:

| | sides | points x100 | goal diff x100 | xG diff x100 | close less model, Elo |
|---|---|---|---|---|---|
| UEFA match 1-4 days before | 226 | +0.3 (+0.1) | +3.1 (+0.2) | +0.9 (+0.1) | **-11.9 (-3.5)** |
| ... an away trip | 110 | -2.1 (-0.6) | +3.4 (+0.2) | +0.2 (0.0) | **-13.4 (-3.3)** |
| UEFA match 1-4 days after | 193 | +2.6 (+0.9) | +17.0 (+1.2) | -3.5 (-0.4) | -5.7 (-1.6) |
| 3 days' rest or fewer | 722 | -0.4 (-0.2) | +0.4 (0.0) | +0.3 (0.0) | -7.2 (-3.0) |
| rest, per day to 10 | all | +0.2 (+0.5) | +0.7 (+0.4) | -1.5 (-1.0) | +1.4 (+3.0) |
| matches in the last 14 days, each | all | -0.7 (-0.6) | +0.2 (0.0) | +2.1 (+0.6) | -4.3 (-3.8) |

- **The market believes in it, the results do not show it.** The close marks a club down after a European match in ten of eleven
  seasons; its points, goals and xG are those of its other matches. 226 sides cannot tell 12 Elo from none by results (standard error about 18 Elo).
- **From 2021 the market's part is the line-up.** Before the XIs the close stands 5.7 Elo below the model (t -1.4), with v9.0's
  line-up term 1.5 (t -0.4). The rotation is priced already. A club with Europe *ahead* is then 8.9 Elo above the model (t +2.0):
  one of five looked at, worth a look when the line-up term is next refitted.
- **As a term, walk-forward from 2019:** worse in all six forms, before and with the line-ups: +0.0001 to +0.0007 log loss (t +0.5 to +3.1). A
  fixed -6 to -24 Elo on the 218 matches it touches: +0.0004 to +0.0032 (t +0.4 to +0.8).
- **Verdict:** same as before, with a reason now. Old numbers: residuals |t| < 1.7; 1.9's term +0.0003 (t +1.9). The cup of 2021 is not on file.
