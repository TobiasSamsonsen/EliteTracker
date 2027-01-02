# Data

## What is in `data/`

| Path | What | Written by |
|---|---|---|
| `normalized/<league>_<season>_matches.json` | every fixture and result, canonical `Match` schema | `refresh` (hourly in CI) |
| `normalized/<league>_<season>_standings.json` | final tables (2014, 2015, 2025); 2014 seeds the ratings | by hand |
| `history_standings.json`, `raw/wikipedia_standings/` | final tables before 2016 from Wikipedia's rendered season pages (a table per season: top tier 1963-2015, second tier 1991-2015, in two groups of 12 for 1991-96; earlier second-tier seasons were split into groups and are not fetched): position, club, played, W/D/L, goals, points as 3 W + D. Research only, nothing in the model reads it. Gate: 2014 and 2015 reproduce the repo's own tables (77 of 78 rows; Lillestrom 2015 is 44 in the repo, 45 from W and D: a deduction). The raw pages are not in git (12 MB, the fetch script reproduces them); parsed by `experiments/improvements/parse_wikipedia_standings.py` | `experiments/improvements/fetch_wikipedia_standings.py`, a manual opt-in backfill (78 pages, one request at a time, a 4-8 s jittered wait, saved as it goes, stops at the first 403 or 429), 23 November 2026 |
| `normalized/playoff_fixtures.json` | every season's play-off matches as fotmob lists them (its "Eliteserien Qualification", league 60): OBOS-ligaen's bracket and the tie with Eliteserien's 14th, played and to come; played ones move the Elo ratings, and in the running season go as they went in every simulated run | `refresh` (the running season, only while the play-off is on); `research playoffs` (2015-2025, a manual backfill) |
| `normalized/survival_fixtures.json` | the running season's survival tie of OBOS-ligaen's 14th against the tier below, as fotmob lists it (league 9754, "OBOS-ligaen Qualification": a semi-final between third-tier clubs, then the final against the 14th, two legs); once decided the published chances show it as played | `refresh` (the running season, only while the tie is on) |
| `normalized/playoff_outcomes.json` | how each finished season's play-offs went (2015-2025): bracket winner, who went down; checked against the next season's membership | by hand, once a season |
| `normalized/uefa_ranks.json` | Norway's UEFA rank per season (the European places) | `refresh` |
| `xg.json` | xG per match: fotmob (Eliteserien, with xG on target, and from 2020 npxG and the first red card's minute: `[xg, xg, xgot, xgot, npxg, npxg, red_minute]`; npxG for 2020-2026 filled from the local shots by `experiments/improvements/npxg_from_extras.py`) and Sofascore (OBOS-ligaen, `[xg, xg]`). The model reads npxG to weight penalty xG (`elo.model_xg`, elo-v19.0) | `refresh`; `research xg-obos` |
| `red_cards.json` | every red card (a second yellow too) the goals model reads (elo-v19.0): `{match_id: [[minute, side], ...]}`, side 0 the home side's, only matches with a red. Eliteserien 2015 on, OBOS-ligaen 2015-2026; the hourly refresh adds new Eliteserien matches from the match details it already fetches for xG (0 extra requests). OBOS-ligaen matches after November 2026 have none (fotmob's details for them are not fetched), so they get no correction | `refresh`; built once by `experiments/improvements/build_red_cards.py` from the two raw card files below |
| `shots.json` | per-shot list for Eliteserien (2020 on) used by the Explore Luck table's shot-by-shot WPA calculation (`model/luck.py` → `public/data/luck-shots.json`; display only, the rating model does not read it): `{matches: {match_id: [[minute, side, xg, goal, own_goal], ...]}, none: []}`, side 0 home / 1 away | `refresh` (piggybacked on newly finished Eliteserien matches, 0 extra requests); `research shots --seed-extras` (seeded from `fotmob_match_extras.json` + manual opt-in polite backfill for missing matches) |
| `match_events.json` | goal order and cards for the matches without shot data (Eliteserien 2015-2019, OBOS-ligaen 2015 on): `{match_id: {"goals": [[minute, side], ...], "cards": [[minute, side, type], ...]}}`, side 0 home, FotMob's minutes (45+2 is 45.02), a goal's side read from the running score; `awarded` marks a walkover. Display only, for the excitement scoring | built once from `raw/nifs_goals.json` and `raw/fotmob_match_cards.json` (`experiments/improvements/build_match_events.py`); then `refresh` adds each newly played OBOS-ligaen match from its FotMob page (`fotmob.update_match_events`, one request a match) |
| `match_extras.json` | PitchAPI match extras for Eliteserien (2021 on; 2021-2024 backfilled on a one-month Pro plan, December 2026): minute-by-minute `momentum`, per-shot pitch coordinates & metadata (`shots`), curated team `stats` (possession, big chances, corners, saves, etc.) and event-derived `advanced` metrics (`xt`, `vaep`, `ppda`, `field_tilt`, `direct_speed`, `box_entries`, etc.). The goals model reads `advanced.xt` (`pipeline.threat_table`, elo-v20.0); the rest is display/research only | `refresh` (finished Eliteserien matches, when `PITCH_API_KEY` is set: `update_eliteserien_details`, then `update_match_extras` for any still without xT); `research pitchapi` |
| `lineups.json` | PitchAPI lineups for Eliteserien (2025 on): `{matches: {match_id: {home, away}}, none: []}`, a side `{formation, coach, confirmed, starters, subs}`, a player `[player id, name, position id, shirt, rating, minutes, goals, assists, xG, xA, VAEP, xT]` (position ids and ratings are FotMob's, row * 10 + column). Entries marked `"v": 2` add a 13th row element from `/lineups`, `/events` and `/players`: captain `c`, pitch position `xy`, goal/card minutes (`g`, `pen`, `og`, `y`, `r`), substitution `on`/`off` minutes with the swap partner `for`, and match stats `s` (passing, duels, defending, keeping; `pitchapi._PLAYER_STAT_KEYS`); `research pitchapi --lineups-only` fills older entries, and the match page shows them. 40 matches of 11 July - 9 August 2026, missing from PitchAPI, come from FotMob's match pages (`"source": "fotmob"` on the side; players under their PitchAPI id, matched by name in the club, else `fm_<fotmob id>`; minutes from substitutions and red cards; no xG, xA, VAEP or xT; manual polite backfill, 12 December 2026). The model reads the XIs, positions, ratings and minutes: the usual XIs and career ratings of the lineup term (v9.0, `model/lineup.py`) | `refresh` (`pitchapi.update_played_lineups`: each newly played match, `/lineups` and `/players`, asked again until the ratings are in, up to 3 days) |
| `lineups_archive.json` | Eliteserien 2021-2024 lineups in `lineups.json`'s format, backfilled on PitchAPI's Pro plan in December 2026 (960 matches). The lineup term's history (`pipeline.lineup_history`) and backtest | a one-off backfill |
| `lineups_confirmed.json` | the XIs of the Eliteserien matches about to kick off, once PitchAPI marks both confirmed: `{matches: {match_id: {home, away: {formation, starters: [[player id, name, position id, shirt]]}, checked}}}`. The model prices those fixtures with them (v9.0, `pipeline.fixture_lineups`); entries stay after the match | `refresh` (`pitchapi.update_confirmed_lineups`: matches kicking off within 90 minutes, asked every run until kick-off; a late change replaces the first) |
| `player_info.json` | PitchAPI `/v1/players/{id}` for every lineup player: `{player_id: [short_name, country_code]}`. The Players explorer shows the country; display only | `research pitchapi-players` (fetches only players not yet listed; run after a backfill) |
| `referees.json` | referee, cards, fouls and attendance (sold tickets / announced crowd from `infoBox`) per match from fotmob `matchDetails`, plus penalties taken per side (`penalties`, shots with situation "Penalty") and the cards' minutes (`cards_at`, `[minute, side, Y/R]`, kept only when every card has a minute); both missing on matches fetched before 2026-12-06 until `research referees --details` refetches them | `refresh` (piggybacked on newly finished Eliteserien matches, 0 extra requests); `research referees` (manual, opt-in polite backfill: 4-8 s jittered, saved after every match, stops on 403/429; `--details` refetches only stored matches without minutes or penalties) |
| `raw/fotmob_match_extras.json` | Eliteserien 2020-2026 (1,608 matches): each shot `[minute, side, xg, situation, own_goal, event]`, red cards `[minute, side, type]`, goals `[minute, side]`. **`side` is 1 for the home team in almost every match** (not 0); orient each match by its shots against `xg.json`, as `experiments/improvements/shots_local.py` does. Research only | a one-off fotmob pull (September 2026) |
| `raw/nifs_goals.json` | goal order and minute from NIFS (api.nifs.no) for Eliteserien 2015-2019 and OBOS-ligaen 2015-2026 (4,079 matches): `{match_id: [[minute, side], ...]}`, side 0 home, minute as NIFS gives it (minutes played: one lower than FotMob, 45 and 90 aside); 30 whose NIFS goals did not add up came from FotMob's match events instead (`fotmob`); `awarded` holds the one walkover (Sandnes Ulf - Strømmen 2019, 0-3). Test input for the excitement scoring of matches without shots | one-time backfill, December 2026 (`experiments/improvements/fetch_nifs_goals.py`) |
| `stadium_capacity.json` | spectator capacity per stadium (NIFS stadium id) and season, `{"stadiums": {sid: {"name", "confidence", "periods": [[from, to, capacity, note]], "sources"}}}`; replaces NIFS's listed capacity, which is today's and in places counts long-gone standing areas. For the crowd's fill in the excitement scoring | researched by hand, December 2026; add a row when a club moves or rebuilds |
| `venues.json` | each ground's name and address (`stadiums`, by NIFS stadium id) and each club's home ground (`clubs`, by public id), for the match pages' structured data (`pages.py`): a played match takes its own ground from `raw/nifs_crowds.json`, one to come its home club's; no ground, no event | from NIFS, December 2026; add a line when a club is new or moves (`tests/test_pages.py` names a missing club) |
| `raw/world_cup_squads.json` | who was in the squads at every match of the World Cups of 2022 and 2026: `{match: [day, [22 starters], [benches]]}`, PitchAPI's player ids. Research data, the model never reads it | one-time backfill, December 2026 (`experiments/improvements/fetch_world_cups.py`) |
| `raw/norway_weather.json` | the weather at every match of Eliteserien and OBOS-ligaen 2015-2026 (5,760), at the home club's usual ground: `{match_id: [temperature C, mm in the match, mm in the six hours before, wind km/h, gusts km/h, snow depth m, snowfall cm, humidity %]}`. Weather data by Open-Meteo.com (CC BY 4.0). Research data, the model never reads it | one-time backfill, December 2026 (`experiments/improvements/fetch_norway_weather.py`) |
| `raw/nifs_crowds.json` | attendance and stadium capacity from NIFS (api.nifs.no) for Eliteserien and OBOS-ligaen 2015-2026: `{"matches": {match_id: [attendance, stadium_id]}, "stadiums": {stadium_id: {"name", "seasons": {season: [capacity, seating, attendance_record]}}}}`, attendance null where NIFS has none; capacity read once per stadium and season. Test input for a crowd part in the excitement scoring | backfilled once, December 2026, at about 1 s a request (`experiments/improvements/fetch_nifs_crowds.py`); then `refresh` keeps the current season (`sources/nifs.update_crowds`): one season match list per league, only while a played match lacks its attendance (a blank one retried for a week), one match detail for a stadium new to the file |
| `raw/nifs_shots.json` | team shots and shots on target from NIFS (api.nifs.no) for Eliteserien and OBOS-ligaen 2015-2026 (5,746 matches): `{match_id: [[h_shots, h_on_target], [a_shots, a_on_target]]}`; `empty` (6) has no numbers, `suspect` (25) has on target above total. Against FotMob (Eliteserien 2020-): on target r 0.92, shots r 0.83 with NIFS counting about 3 fewer a side. Stand-in for xG in the excitement scoring of matches without shots | one-time backfill, December 2026 (`experiments/improvements/fetch_nifs_shots.py`) |
| `referees_upcoming.json` | the referee appointed to each Eliteserien match of the coming week, from fotmob's public match page (`match id -> {referee, checked}`); display only (the match view, via `referees.json`'s `upcoming`), the model never reads it | `refresh` (`update_upcoming_referees`: matches kicking off within 7 days, one page per match at most every 12 h until named, then daily, every 3 h in the last 12 h before kick-off, and once after kick-off for a late swap; kept until played or 6 h past kick-off; 4 s apart) |
| `europe.json` | the Norwegian clubs' matches in UEFA's club competitions this European season from the league phase on, kick-offs in UTC, `clubs` PitchAPI club id -> our club id (an opponent has no id); display only (`/data/europe.json`: the Overview and the club page), no odds, the model never reads it. The site's copy adds `clubs`: where each of ours stands and what it waits for (`standings`). `all`: every match of the three competitions, `[utc, home, away, home goals, away goals, match id]`, and `names`: id -> name and country code, for their own page (`europe_view.py` -> `/data/europe-cl.json`, `-el`, `-ecl`, and `/data/europe-match/<id>.json` per match). By hand, both optional: `draw` (competition -> the last 16's seeded clubs from the bracket's top down, for the days between the draw and PitchAPI listing the ties) and `champion` (competition -> club, a final settled on penalties, should `shootouts` lack it). `shootouts`: match id -> the club that went on after penalties. Country codes are by hand, and nothing shows them | `refresh` (`sources/europe.py`, `update_europe`: PitchAPI's list of a competition when a result of its own is due, 110 minutes to 12 hours after kick-off; at the 06 and 18 UTC checks all whose final is not played, and from 20 August the new season's; `update_shootouts`). PitchAPI has no qualifying rounds: the next file has them |
| `europe_qualifying.json` | every match of UEFA's three qualifying competitions this European season, `[utc, home, away, home goals, away goals, match id, round, end, out]` (rounds `q1`, `q2`, `q3`, `qpo`; `end` `aet` or `pen`; `out` the club a shoot-out knocked out), `names`: fotmob id -> name and crest file, `clubs`: the Norwegian ones. Display only, no odds. From July until PitchAPI lists the new season's league phases it is the newest season there is, and the site shows it alone (`europe_view._load`) | `refresh` (`sources/europe_qualifying.py`, `update_qualifying`: fotmob leagues 10611, 10613 and 10615, July to 15 September) |
| `europe/<id>.json` | one file per played match of the three competitions: referee, stadium, and the extras and line-ups in `match_extras.json`'s and `lineups.json`'s formats. Written once; a match without shots yet costs one request a run for a day, and one that still fails after a week is left alone. `ninety`: the score after 90 minutes of a match that went to extra time, which the ratings count. About 16 kB each, 324 files after the league phase's sixth round | `refresh` (`sources/europe_details.py`, `update_details`: nine PitchAPI requests a match, at most 40 matches a run) |
| `../public/logos/europe/<id>.webp` | the foreign clubs' crests, 150 px as PitchAPI has them, fetched once a club (`update_crests`; the qualifying's and those of the other clubs on the rating page from fotmob, `fetch_crests`); the site never links to theirs | `refresh` (`research europe-crests` gets the qualifying's at once) |
| `../public/logos/flags/<country>.webp` | the flags of the rating page's countries, 80 x 60, 25 kB together: made once (January 2027) from flag-icons (github.com/lipis/flag-icons, MIT, `LICENSE.txt` beside them). Images because Windows has no flag emoji; no library | by hand, when a country is new |
| `europe_history.json` | every match of 48 European top divisions (Eliteserien is in our own files), of ten second divisions (`ENG2` and so on: England and Germany from 2015, the others from 2024 or 2025, results alone; `experiments/improvements/europe_second.py`, once, January 2027) and of UEFA's three competitions with qualifying, 2015-2025 (103,866; `sources/europe_results.pack` for the layout), with xG where there is any and, since 2021, the touches in the box (`experiments/improvements/europe_touches.py`, once). The rating of every club in Europe starts from it (`model/europe_rating.py`); never changes | `experiments/improvements/europe_history.py`, once (December 2026), from the research data and 27 fotmob pages (`fetch_europe_joined.py`) |
| `europe_results.json` | the same from 2026 on, with what was `asked`, when the `next` match is due, PitchAPI's ids (`pitchapi`) and the matches still without xG (`waiting`) | `refresh` (`sources/europe_results.py`, `update_results`), last in a run. From PitchAPI the 27 top divisions it covers and the ten second divisions: a league's list when a match should be over, at most once in 20 hours, then two requests a new match for its xG and touches in the box (at most 150 matches a run; asked about for a week). UEFA's league phases and knockouts are read from `europe.json` and `europe/<id>.json`, no request (`update_proper`: 90 minutes). From fotmob, results alone: the other 21 leagues, a page a league at most every third day, 6 a run, 4 to 8 s apart, and UEFA's qualifying when a match should be over; and for the 27, who a new club is, and the results if PitchAPI has not answered for three days. A finished season weekly. A 401, 403 or 429 ends the round at that source |
| `europe_ratings.json` | made of the two: `clubs` (fotmob id -> name, country, strength) as of `asof`, `countries` (their league's name, null without one), `second`: the same two for the second divisions, which the page of Europe's clubs alone reads, and `matches`: each Norwegian club's European match with the gap in strength before it, which the goals model reads, and `rated`: each European match's two clubs' rating after it and the change. A gap is written once and never changes, whatever is learnt later | `refresh` (`update_ratings`), when a result has come in |
| `europe_strength.json` | what the European pages price with, as of `asof`: a strength per club of the three competitions (and its `pace`: more or fewer goals than usual in its matches), the goals model, `played`: each match that has begun, its two expected goals and the clubs' strengths as they stood before its day, written once (a match played by `asof` and not in `played` has no odds, since the strengths have seen its result), and `qualifying`: fotmob's match id -> expected goals and odds, kept the same way. The site shows everything: match odds, the forecast and the entertainment ratings, as the owner wants. With `"show": "places"` the page and the Overview have each club's chance of every place in the league phase and none of those; without the file, or with a club missing, there are no chances at all | `refresh` (`update_strengths`), when a result has come in, a match has begun or a draw is made |
| `uefa.json` | UEFA's ranking of the associations for the European season that ends in `season`: each one's rank, total, the five seasons in it, its clubs this season (`clubs`, `left` still in, `points` together), `clubs`: UEFA's ranking of every club, by name, and `history`: Norway's rank after each season since 2014/15 and what that season gave (the years before 2027 read once, January 2027). Display only (`europe_coefficient.py` -> `/data/uefa.json`) | `refresh` (`sources/uefa.py`, `update_coefficients`: two requests, in the twice-daily check and for a day after a European match) |
| `europe_model.json` | the weights those are made with (`model/europe_odds.Parts`) and `worth`: the log price of each club's squad from a day on, null where too few of its players have one | by hand, once a summer: `experiments/improvements/europe_strengths.py` |
| `europe_trees.json` | the trees that are 35 % of the qualifying's odds: `names` of the columns they read, a `start` for home win, draw and away win, and 600 trees as lists (`model/europe_odds.Trees`) | by hand with it: `experiments/improvements/ml/europe_qualifying.py`, the only place that needs xgboost |
| `squads.json` | each Eliteserien club's current squad from its fotmob team page (`fotmob team id -> {checked, players}`, a player `[name, shirt, line, injury, positions, value, age]`: line `gk`/`def`/`mid`/`fwd`, injury `null` when fit, else fotmob's expected return such as "Mid December 2026", "Doubtful" or "Out for season"; positions fotmob's position ids ("32,34,38", the lineups' numbering), value its transfer estimate in EUR). Players out on loan are not in it; fotmob's player ids are not kept. Display only: the club view's squad tab (who is still at the club, who is injured, the coverage card), via `public/data/squads-{season}.json` for the running season as `[name, shirt, line, injury, player id, quality, roles]` (`model/squad_depth.py`; value, age and positions are not published); the model never reads it | `refresh` (`fotmob.update_squads`: one page a club at most every 20 hours, a jittered 4-8 s apart, a 403 or 429 ends the round, a failed page keeps the club's last squad) |
| `raw/sofascore_obos_odds.json` | OBOS-ligaen run-in odds (rounds 25 on, 2015-2026; 479 matches): Sofascore's full-time 1X2, `{match_id: {"event", "open": [h, d, a], "close": [h, d, a]}}`, decimal. Research data for the table-stakes fit (`stakes_market.py`); the model does not read it | `experiments/improvements/fetch_obos_odds.py`, once (December 2026) |
| `raw/fotmob_match_cards.json` | card events `[minute, side, type]` (side 0 is home, from fotmob's `isHome`) for Eliteserien 2015-2019 and late 2026 and OBOS-ligaen 2015-2026; `none` lists matches with no event data. Research only | `experiments/improvements/fetch_red_cards.py` (manual, opt-in polite backfill), November 2026 |
| `market_values.json` | Transfermarkt squad value per club-season | `research market-values`, once a year |
| `odds_closing.json`, `odds_closing_prices.json`, `odds_closing_books.json` (the book each price came from) | football-data.co.uk closing odds, the benchmark | `research odds --refresh` |
| `odds_norsktipping.json` | Norsk Tipping's 1X2 prices before kick-off (`match id -> [home, draw, away]`), as FotMob shows them on the match page: 955 Eliteserien and 959 OBOS-ligaen matches (2023-2026; FotMob has none from November 2022 back), then every match of both divisions played since the refresh logs them. Measurement only, the model never reads it: `research norsk-tipping` (the model against them), the model view's section against the bookmakers (`research.track_record`, from `leak_free_odds.json`), `research bookmakers` (today's constants and staking: flattered, never published) and `experiments/improvements/norsk_tipping.py` | 119 by hand in the browser, 22 November 2026, and 836 with `research norsk-tipping-odds`, 25 December 2026; then `refresh` (`fotmob.update_match_odds`: one request a match once it is played, kept only when it is Norsk Tipping's and FotMob has settled it on our result; asked again on later runs until 3 days after kick-off) |
| `leak_free_odds.json` | the odds the model view's bookmaker section is scored on, none of which saw the result: `odds`, every constant refitted before each season on the seasons before (Eliteserien 2021-2026, OBOS-ligaen 2023-2026), and `published`, each match since 9 August 2026 priced by the code and data on main before its kick-off (the site's own log, `predict/locked_odds.json`, adds to these). `version` is the model tested | `experiments/improvements/market_oos.py export`, by hand after a season or a new model version (steps in `market_oos.md`) |
| `model_versions.json` | the model-accuracy view's history of versions | `experiments/improvements/version_history.py combine` |
| `raw/` | raw source payloads and the football-data CSV | the fetchers |

Reports read these through `pipeline.py` only ("the model's inputs"):
`xg.json` and `market_values.json` are found beside whichever normalized
directory a report is built from, so a test's temporary directory never
reads the working copy's data.

## Sources

- **PitchAPI**: primary source for Eliteserien results, xG/xGOT/npxG, shots,
  red cards, referees, Tier 1 extras (`match_extras.json`) and Tier 2 lineups
  (`lineups.json`) when `PITCH_API_KEY` is set (`sources/pitchapi.py`).
  Automatically falls back to fotmob on any error or missing fixture.
- **fotmob**: fixtures and results for OBOS-ligaen and play-offs/survival,
  initial season schedule skeleton, and automatic fallback for Eliteserien
  (`sources/fotmob.py`).
- **Sofascore**: OBOS-ligaen xG, which fotmob lacks (`sources/sofascore.py`).
  Run by hand (`research xg-obos`): every request from a GitHub Actions runner
  answers 403 (`sources/sofascore.py`).
- **Transfermarkt**: squad values for the goals model's offseason pull, and the Norwegian clubs' in the European odds
  (`sources/transfermarkt.py`). Its robots.txt bars AI agents by name (read 2027-01-01), so a person runs the command, not an agent.
- **football-data.co.uk**: Eliteserien closing odds, for the benchmark
  (`model/benchmark.py`).
- **UEFA**: Norway's association rank, and the whole rankings of the associations and the clubs (`sources/uefa.py`); the rank and the associations are one request while they are the same season's.

## Scraping rules

The project depends on free, polite access to fotmob, Sofascore and
Transfermarkt. A rate limit, an IP ban or a Cloudflare block would force it
onto paid APIs and break the site. So:

- Never add HTTP requests per match or per run to `refresh` or
  `research xg-obos`. The one exception, asked for in November 2026, is the
  play-off (`refresh.refresh_playoffs`): one fotmob page, only from
  OBOS-ligaen's last round until the tie is decided, and inside that window
  only the first time, after a kickoff still without a result, and at
  06 and 18 UTC (`PLAYOFF_CHECK_HOURS`); a failed fetch is skipped. The same
  window and rules cover OBOS-ligaen's 14th survival tie
  (`refresh.refresh_survival`, fotmob league 9754), one more page, asked for in
  November 2026.
  The squads (`fotmob.update_squads`), asked for in December 2026, are the third:
  one team page per Eliteserien club, at most once every 20 hours a club, a
  jittered 4-8 s apart, the round ending at the first 403 or 429. PitchAPI has no
  squad, injury or transfer endpoint, and NIFS gives the squad but injuries only
  as live-commentary prose, so fotmob is the one source for both.
  The European matches from the league phase on are PitchAPI's: one request a competition, twice a day until its final
  is played, and when a result of its own is due (115, 135 and 165 minutes after kick-off, then hourly for 12 hours);
  nothing from the final to 20 August. So are the 27 top divisions abroad it covers and ten second divisions, for the clubs' ratings (`europe_results.py`, January 2027): a list a
  league a day at most and two requests a match, about 1,600 a week (its free plan: 15,000 a day, this season and the last). fotmob is asked for the 21 it lacks, a page a league every third day at most. A list that has lost results or is no league phase is refused, a side not known yet is left out, and
  what the site's pages cannot be made of is put back (`refresh._europe_step`), each with a warning in the run's log. fotmob is asked for one thing PitchAPI does not have, who went on after a shoot-out
  (`europe.update_shootouts`, December 2026): one league page, only after a tie that ended level, in the runs of the first five
  hours after kick-off, then at the two checks for three days or until it is known.
  Their qualifying (`europe_qualifying.update_qualifying`), asked for in December 2026, is the sixth exception, since PitchAPI
  has none: one page per competition, only from 1 July to 15 September and only until every tie is settled. All three at the 06
  and 18 UTC checks, a jittered 4-8 s apart; between them only the page of a competition with a Norwegian club's match just
  over, at the same minutes after kick-off for at most 12 hours. The other clubs' results wait for the next check. No page per
  match, so a qualifying match has no line-ups or shots. A 403 or 429 ends the round.
  The crests of the clubs new in it (`fetch_crests`) come after everything else in the runs of the 06 and 18 UTC hours, in the same
  weeks: at most 15 images a run, 4-8 s apart, each once.
  The confirmed XIs (`refresh.update_fotmob_xis`), asked for in December 2026, are the fourth: one match page
  per Eliteserien match whose XI PitchAPI has not confirmed, only in the run booked five minutes before
  kick-off (inside `FOTMOB_XI_BEFORE`), once a match; a failed fetch is skipped. PitchAPI confirmed only four
  of eight XIs before round 30's kick-off in 2026. It is the same data the model already reads from PitchAPI,
  from another provider, so it takes no version bump (AGENTS.md, Model Versioning).
  Norsk Tipping's odds before kick-off (`fotmob.update_match_odds`), asked for in December 2026, are the fifth:
  one small request (3.5 kB, `api/data/matchOdds`, the address the match page loads them from) per played match
  of either division, about 1 s apart, asked again on later runs only while FotMob has not settled the odds and
  at most 3 days after kick-off; a match FotMob has no odds for is skipped, a 401, 403 or 429, or another bookmaker's odds, ends the round. They are not in
  the match page's own data, and PitchAPI has none.
  OBOS-ligaen's results (fotmob alone) are asked for at fixed minutes after kick-off: +114, +117, +120 and +130,
  then once an hour (`refresh.OBOS_PROBES`), one league page each, however many matches share the kick-off and
  however often the Eliteserien polling runs: at most four pages in a kick-off's full-time window.
- Never re-scrape past seasons in bulk from tests, CI or model sweeps, and
  never loop over extra endpoints (no Sofascore for Eliteserien, no extra
  fotmob endpoints).
- A new field must come from the payload already fetched for a newly finished
  match, or from files already in `data/`.
- If evaluating an idea would need a network backfill, do not scrape it
  automatically: write the parser for payloads already on disk, note it in
  `PROJECT_STATUS.md`, and if a backfill is ever needed, make it a manual,
  opt-in command: one request at a time, a jittered 4-8 s wait between
  requests, the file saved after every match, honest headers, and a stop at
  the first 403 or 429. `research xg`, `research market-values` and
  `research playoffs` follow this.

## Once a year, after the season

- **Squad values** for the new season, two pages:

  ```bash
  .venv/Scripts/python -m elitetracker.research market-values --season 2027 --dry-run   # check the join
  .venv/Scripts/python -m elitetracker.research market-values --season 2027             # write it
  ```

  Never from CI or the hourly refresh. A missing season only switches the
  value pull off for the next one.
- **Surfaces**: a line in `normalize/surfaces.py` for a club that changes
  ground or surface, or a promoted club on grass. The table's sources were
  checked ground by ground on 2026-10-16 (the module docstring).
- **UEFA rank**: stored by `refresh`; a season not yet ranked takes the newest
  rank known (`pipeline.bands_for`).

## FotMob match details: the public page (2026-12-02)

`fetch_match_payload` reads a match's details from the public match page
(`fotmob.com/match/<id>`, its `__NEXT_DATA__` pageProps). The `api/data/matchDetails` endpoint it used
to call answers HTTP 401 to every client since early December 2026: checked from a laptop, a phone on
mobile data and a GitHub runner, while the page is served as before and carries the same `general`,
`header` and `content` (shotmap, events, infoBox, stats). xG, red cards and referees for finished
matches come from it as before, one request per match. FotMob names a match's referee within the week
before kick-off (round 29 of 2026: all eight named two to four days out on 2 December; round 30, eleven
days out, none).
