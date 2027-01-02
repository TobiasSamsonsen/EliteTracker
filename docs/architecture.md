# Architecture

## The flow

```
fotmob / Sofascore / Transfermarkt / football-data / UEFA
        │  sources/            fetch (refresh hourly in CI; the rest by hand)
        ▼
data/raw, data/xg.json, data/market_values.json, data/odds_*.json
        │  normalize/ + validation/   one canonical Match schema, checked
        ▼
data/normalized/<league>_<season>_matches.json, *_standings.json, uefa_ranks.json
        │  pipeline.py (the model's inputs: load_slices, shot_table, market_values, ...)
        ▼
model/      ratings (career replay), goals model, match odds (pricing.py)
simulation/ the remaining season, play-offs, the season's history
        │  pipeline.build_report  ->  one report payload per league
        ▼
build_site.py  -> public/data/*.json (static, Firebase)      api/server.py -> the same names, live
        │
        ▼
public/  app.js + i18n.js (the site), model.js (/model.html)
```

Nothing below `pipeline.py` touches the network, and nothing in `model/` or
`simulation/` touches the disk except `model/benchmark.py`, which reads the
closing odds.

The prediction game (Predict, [predict.md](predict.md)) sits beside this flow and
feeds nothing into it yet:

```
browser /predict/ ──REST──▶ Firestore (rules: owner-only, locked at kick-off)
                                 ▲   │
 predict.yml (manual) ── predict/sync.py ── sources/firestore.py
        reads data/normalized + the live report.json; writes fixtures, scores,
        boards, data/predict/{locked_odds,crowd}.json
```

`sources/firestore.py` is the second network module beside the fetchers, so the
rule above still holds for everything under `pipeline.py`. `model/crowd.py` is a
shadow computation: `pricing.py` has no crowd term.

## Modules and what they own

| Module | Owns |
|---|---|
| `sources/fotmob.py` | fixtures and results for both divisions, Eliteserien xG (`data/xg.json`) |
| `sources/sofascore.py` | OBOS-ligaen xG (by hand: `research xg-obos`) |
| `sources/transfermarkt.py` | squad values (`research market-values`, once a year) |
| `sources/europe_results.py` | the results of Europe's top divisions and UEFA's competitions, the ratings made of them, and what the European odds are made of (`europe_results.json`, `europe_ratings.json`, `europe_strength.json`) |
| `sources/uefa.py` | Norway's UEFA rank (stored by `refresh` as `uefa_ranks.json`) and the rankings of every association and club (`data/uefa.json`) |
| `europe_coefficient.py` | `/data/uefa.json`: that ranking round Norway, each Norwegian club's points and place in the clubs' ranking, and how all of it ends in June |
| `normalize/` | the canonical `Match` and standings schemas; `surfaces.py` the grass table and the surface edge |
| `validation/` | consistency checks; `refresh` stops on any error |
| `refresh.py` | the one command after a round: fetch, normalize, validate, replace |
| `model/elo.py` | `EloConfig` (the rating's odds: home advantage, draws), a penalty's weight in the goals model's xG, `MODEL_VERSION` |
| `model/career.py`, `ratings.py`, `initial_ratings.py` | one continuous rating replay from the 2014 tables, both divisions in one pool |
| `model/attack_defence.py` | the goals model: attack, defence, finishing, keeping; the score grid; the blend |
| `model/probabilities.py` | the rating's three-way odds with the draw model |
| `model/stakes.py` | the run-in's table-stakes term |
| `model/box_share.py` | the clubs' share of the play lately, on the odds: touches in the box in Eliteserien, shots in OBOS-ligaen |
| `model/europe_rating.py` | **the rating**, one for every club in Europe; what a Norwegian club's European match showed, for the goals model |
| `model/pricing.py` | **how one match is priced**, for every caller (see [model.md](model.md)) |
| `model/backtest.py`, `benchmark.py` | walk-forward scoring, the closing line |
| `simulation/season.py` | Monte Carlo of the remaining season (vectorised, NumPy) |
| `simulation/playoffs.py`, `history.py` | the post-season ties; the projection as it stood on each date |
| `pipeline.py` | league specs and bands, the model's inputs, `build_report` and every payload section |
| `build_site.py` | every view as static JSON, with the incremental-rebuild stamps |
| `bundles.py` | `timeline-<season>.json` and `seasons-summary.json`: compact aggregates of the reports on disk |
| `pages.py` | the route pages (`/klubb/<slug>/`, `/utforsk/<slug>/`, `/kamp/<season>/<id>/`, `/obos-ligaen/`, `/terminliste/`, the rounds) and `sitemap.xml` |
| `publish.py` | the deploy's last step: the front page's HTML, minified and bundled code |
| `static_html.py` | the tables, match lists and links in those pages' own HTML |
| `tool_figures.py` | the figures in the Explore tools' pages, added last in the build because they read files built beside the pages |
| `share_cards.py` | the picture a chat shows for a link to each route page (Pillow, `public/og/`) |
| `api/server.py` | the same `/data/*.json` names, built on request |
| `research.py`, `backtest_cli.py` | research commands: odds, xG backfills, market values, calibration |

## Seams worth knowing

- **Public ids** (`public_ids.py`). Inside, clubs and matches keep fotmob's ids;
  every payload the site publishes goes through `publish` (`build_site.write_payload`,
  `bundles`, the local server), which swaps in club slugs (`TEAM_SLUGS`, also the
  crest file names) and hashed match ids. A club new to either division needs a
  line in `TEAM_SLUGS`, or the build fails.

- **Match odds** (`model/pricing.py`). The published fixtures, the season
  simulation, the play-offs and the backtest price a match through it:
  `elo_odds` for the rating's side, `match_odds` for the published odds. Add a
  prediction-time term there, once.
- **The model's inputs** (`pipeline.py`, "the model's inputs"). Every file
  the model reads sits under one data directory: `load_slices`, `shot_table`,
  `market_values`, `stakes_table`, `prior_attack_defence`, each cached per
  root. `reload_inputs()` drops them all (the server's `--reload`);
  `inputs_digest(root, season, asof)` hashes them afresh for the build stamp.
  A new input goes in both, side by side.
- **The report payload** (`pipeline.build_report`). One dict per league:
  `league`, `model` (also the compare tool's ingredients), `table`,
  `fixtures`, `results`, `rerate` (the season's start state and played matches,
  for the what-if page's re-rating), `high_stakes`, `next_stakes`, each fixture's `swing` (how far the match is expected to move the clubs' band chances, for every match left; the excitement rating's tension), `race_stakes` (each club's next match on its weightiest race; read by the excitement rating and the match page), `medal_stakes` (its silver or bronze race, Eliteserien, where no band line sits there; the excitement rating and the match page), `rival_watch` (other clubs' matches that move a club's
  race, from the simulation's per-fixture band tally), `history`. The
  frontend reads only this, `careers.json`, `h2h.json` (every played match by
  pair of clubs, fetched when Compare, a match page or the search asks) and `calibration.json`.
- **Two hosts, one URL scheme.** `build_site` writes `report.json`,
  `report-<season>.json`, `report-<season>-<date>.json`, `careers.json`, `h2h.json` and
  `calibration.json`; `api/server.data_payload` answers the same names live
  (`tests/test_server.py` holds it to that). The derived `timeline-<season>.json`
  and `seasons-summary.json` are static-only: the frontend falls back to the
  reports when they are missing.
- **Rewind.** `asof` rewinds a report once, on the fixture list; everything
  downstream follows. Rewound views run the same 50,000
  simulations but take one history snapshot per matchweek (`pipeline.rewound_configs`).

## Decisions not to re-litigate

Each is explained where it lives:

- The browser prices the compare tool itself rather than shipping every
  pairing (`app.js`, "compare clubs").
- The season simulation is vectorised (about 30x; `season.py`), and play-offs
  draw from their own random stream so finishing chances do not move with them.
- A rewound view's stamp masks results after its date, so it is built once
  (`pipeline.inputs_digest`, `build_site.py` "Incremental rebuild").
- One BLAS thread per build worker and recycled workers are measured choices
  (`build_site.py`).
- Short names are applied once on load and joins use `team_id` (`app.js`).
- The experiment harness replays older `src` from git worktrees with a
  bit-identity check (`experiments/improvements/harness.py`).
