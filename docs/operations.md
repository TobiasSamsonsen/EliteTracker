# Operations

Run everything from the repo root with the venv's Python
(`.venv/Scripts/python` on Windows, `.venv/bin/python` elsewhere).

## Locally

```bash
python -m venv .venv && .venv/Scripts/pip install -e '.[dev]'
.venv/Scripts/python -m elitetracker.refresh                   # latest results (--force skips the guard)
.venv/Scripts/python -m elitetracker.research xg-obos          # OBOS-ligaen xG, by hand only
.venv/Scripts/python -m elitetracker.api.server                # live at :8000; --reload rereads the data per request
.venv/Scripts/python -m elitetracker.build_site --only-season 2026   # the static build into public/data
```

## Tests

```bash
.venv/Scripts/python -m pytest -q && node --test tests/frontend.test.js tests/predict.test.js tests/predict-ui.test.js
```

The Predict tests that need the Firestore emulator skip by default; to run them
start the emulators and set `FIRESTORE_EMULATOR_HOST=127.0.0.1:8085` (see
[predict.md](predict.md), "Running it locally"). Java 21 is needed for the emulator.

Bare `pytest` cannot import the `tests` package. `tests/season-shape.dom.js`
is a dev-only jsdom smoke test of the team view (`npm i jsdom`, then
`node tests/season-shape.dom.js`; it reads the built `public/data`). The
mobile check drives the built site in Playwright's Chromium at four phone
widths and a desktop (`.venv/Scripts/python experiments/mobile-audit/check.py`,
`--only 360x800 --views grid,table --shots` to narrow it and keep
screenshots); `tests/test_mobile_audit.py` runs it at 360 and 375px when
`ELITETRACKER_MOBILE_AUDIT=1` is set. CI does not run any of these: run them
before pushing.

## CI (`.github/workflows/`)

- **`refresh.yml`**, by the outside scheduler below at the time the run before booked (`elitetracker.refresh_schedule`: around each match, every few hours otherwise), and by its own (unreliable) cron once a day as the net: `elitetracker.refresh`, repeated about once a minute while a match is in its full-time window (kick-off +100 to +150 minutes), each time followed by a commit of
  `data/normalized` and `data/xg.json` if anything changed (and
  `data/match_extras.json`: PitchAPI's xT for each newly played Eliteserien
  match, which the goals model reads from elo-v20.0; it needs the
  `PITCH_API_KEY` repository secret, PitchAPI's free plan, and without it the
  model reads plain xG for those matches; and `data/match_events.json`: the
  goal order and cards of each newly played OBOS-ligaen match from its FotMob
  page, for the excitement scoring). The refresh guard
  skips a league with no unplayed match whose result is due: 100 minutes after
  kick-off (`KICKOFF_GRACE`), so the pings of a match's first hour and a half
  cost fotmob nothing, and from then on at every run until the result is in. A
  match still without one 12 hours later was most likely put off and is asked
  about only at 06 and 18 UTC. Quiet hours cost nothing. The clubs' squad pages,
  about two minutes once a day, are asked for after the results are pushed
  (`--no-squads`, then `--squads-only`), and left for a later run when the next
  refresh is due within five minutes.
  PitchAPI's speed was measured on round 30 of 2026 with temporary `[latency]` log lines, since removed
  (results and match-end stats in the first run after full time; `PROJECT_STATUS.md`, Open items).
  `data/europe_results.json` and `data/europe_ratings.json` (v10.0): the results of Europe's leagues and
  UEFA's competitions and the clubs' ratings from them, which the Norwegian clubs' own ratings read. A European match night
  asks for UEFA's page as soon as the matches should be over; the leagues are asked for in the squads' step, 6 a run.
  `data/europe_strength.json` (v10.0): the European pages' odds, worked out again with them.
  `data/raw/nifs_crowds.json` is committed too: the current season's attendance from NIFS.
- **`deploy.yml`**, on every push to `main` (the refresh's commits too) and
  on pull requests (a preview channel): unpacks the `past-seasons` and
  `current` release assets into `public/data`, builds the current season
  only, deploys to Firebase, and on a push re-uploads the current season as
  the `current` asset. The Firebase CLI is pinned (`FIREBASE_TOOLS` in the
  workflow; raise it by hand) and cached, with the file hashes it keeps in
  `.firebase/`: it knows an unchanged file by its modification time, so whatever
  packs the assets must keep those (`cp -p`). The same build writes the route pages and the
  sitemap, and fills in any `timeline-<season>.json` the archive lacks (see
  below). Firebase Hosting keeps only the latest releases (Hosting, Release
  history, Release storage settings; set 2026-11-21). Unlimited, it kept every
  deploy: a matchday adds a few MB, but a model release changes every report
  (~330 MB), and the copies reached 9.7 of the project's 10 GB.
- **`predict.yml`**: the Predict job, with a keyless Workload Identity login as `predict-sync`.
  It runs after every successful deploy of a refresh's commit (new results arrive that way; a deploy of code
  starts nothing), at the times it books itself (step 6 below), on a schedule as the net, and by hand: a manual run is a dry run unless "live" is ticked. `deploy.yml` ignores pushes
  that touch only `data/predict/**`. See [predict.md](predict.md), "When the job runs".

GitHub's `schedule` is best effort: `refresh.yml`'s "hourly" cron ran about 4 times a day in November
2026 (median gap 6.5 hours), so both workflows' own schedules are now a once-a-day net (06:07 and 06:37 UTC), and
cron-job.org starts them on time: see the next section.

- **`past-seasons.yml`**, by hand: rebuilds every past season, one job each,
  replaces the `past-seasons` asset and starts a deploy.

## Starting the refresh on time (cron-job.org)

Why: [predict.md](predict.md), "When the job runs". A workflow started through the API
(`workflow_dispatch`) is not delayed or dropped the way a scheduled one is. `refresh.yml` takes about 20 seconds
and its guard skips quiet hours, so asking every 15 minutes costs next to nothing. A refresh that finds new
results pushes to `main`, the push deploys, and the deploy starts the Predict job, so one ping serves the
site and the game. The workflows' own `schedule:` stays as a once-a-day net.

Do this **after `predict` is merged**: the API starts the workflow file that is on `main`.

**1. A token that can start workflows and nothing else.** GitHub, Settings, Developer settings, Personal access
tokens, Fine-grained tokens, Generate new token:

- Token name `cron-job.org dispatch`; Resource owner your account; Expiration the longest offered (up to a year).
- Repository access: Only select repositories, `EliteTracker`.
- Permissions, Repository permissions: **Actions: Read and write** (Metadata: Read-only is added by itself).
  Nothing else. It is not `REFRESH_PAT` (that one can push code); do not reuse it.
- Generate, and copy it once (it starts with `github_pat_`).

**2. Try it from a terminal** (Git Bash; the token never goes in a file):

```bash
read -rs TOKEN                      # paste the token, Enter
curl -i -X POST https://api.github.com/repos/TobiasSamsonsen/EliteTracker/actions/workflows/refresh.yml/dispatches   -H "Authorization: Bearer $TOKEN" -H "Accept: application/vnd.github+json"   -H "X-GitHub-Api-Version: 2022-11-28" -d '{"ref":"main"}'
```

`HTTP/2 204` means a run was queued: it shows under Actions, "Scheduled data refresh", event `workflow_dispatch`.
`401` is a wrong or expired token, `403` a missing Actions permission, `404` the wrong repository or a token
that cannot see it, `422` a workflow without `workflow_dispatch` or a `ref` that is not a branch.

**3. The job at [cron-job.org](https://cron-job.org)** (a free account; Create cronjob):

| Field | Value |
|---|---|
| Title | `EliteTracker refresh` |
| URL | `https://api.github.com/repos/TobiasSamsonsen/EliteTracker/actions/workflows/refresh.yml/dispatches` |
| Execution schedule | every 15 minutes (until step 5 hands it to the refresh) |
| Advanced, Request method | `POST` |
| Advanced, Request body | `{"ref":"main"}` |
| Advanced, Headers | `Authorization: Bearer <the token>`, `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`, `Content-Type: application/json`, `User-Agent: cron-job.org` (GitHub refuses a request without one) |
| Expected response | the default (any 2xx is a success; GitHub answers `204`) |
| Notifications | on failure, and again when it recovers |

Save, then "Test run": the history shows `204` and a refresh run appears in Actions. The token sits in the job's headers
at cron-job.org, so use a password of its own there and turn on two-factor sign-in.

**4. A second job for the Predict job itself** (titled `EliteTracker predict job`; a clone of the first, same token): the same,
with the URL ending `.../workflows/predict.yml/dispatches` and the body `{"ref":"main","inputs":{"live":"true"}}`, every 30 minutes
(until step 6 hands it to the job itself).
A deploy starts the Predict job only when new results changed the data; this one keeps the reveal after kick-off, the odds
snapshots, deletions and new mini-league boards on time when nothing did. (Without `live` the run is a dry run that writes nothing.)

**5. Let the refresh book its own runs.** Each run sets the job's schedule to the next moment it is needed
(`refresh_schedule.py`, which lists them): 2 hours before a kick-off, then 60, 45, 30, 15 and 5 minutes before
(the XIs; none once a match's XI is stored, and the run at −5 asks fotmob for an XI PitchAPI has not confirmed),
kick-off +100 (that run polls about every 30 seconds, results only, until the results are in, to +150), the first
xG revision 5 hours after kick-off, 06:02 and 18:02 UTC (every league's fixtures fetched, so a moved or added
match is seen), and otherwise 6 hours on. A match PitchAPI marks postponed or the like is not polled for.
Only Eliteserien is polled: OBOS-ligaen, whose results come from fotmob alone, is asked at +114, +117, +120 and
+130, then hourly (one league page each, `refresh.OBOS_PROBES`), and those minutes are booked too.
Off-season that is four runs a day instead of 96. Every run also reads Eliteserien's fixtures from PitchAPI (one
request), so a moved kick-off is applied at once and a confirmed XI for the old time is dropped. It needs:

- An API key: cron-job.org Console, Settings, API, create a key (no IP restriction: GitHub's runners have no fixed address).
- The job's id: the number in the job's address in the Console (`.../jobs/<id>`).
- Both as repository secrets, `CRONJOB_API_KEY` and `CRONJOB_JOB_ID` (Settings, Secrets and variables, Actions).

Without them the run prints the time it wanted and books nothing, and the job keeps its fixed schedule. The API allows
100 requests a day on a default account; a run makes one (about 35 on a busy matchday). A booked time fires once (the
schedule names month, day, hour and minute). A booking that fails is retried twice and then turns the run red, and
the chain would then wait for the next start from elsewhere; so keep **a second job** (a clone of the first, titled
`EliteTracker refresh net`) on a fixed schedule every 3 hours. It costs no API requests and bounds a lost chain to
3 hours; GitHub's daily cron at 06:07 UTC is the last net.

**6. Let the Predict job book its own runs.** The same way (`predict/schedule.py`): 5 minutes before each kick-off (the
last odds, and the crowd for the shadow test), 1 minute after it (the reveal), and otherwise an hour on from a week
before the season's first match until it is over, three hours on outside that, which is the longest a deletion, a
notice of a contact message or a new mini-league's board waits. It needs `CRONJOB_API_KEY` from step 5 and the job's
own id as the repository secret `CRONJOB_PREDICT_JOB_ID`; until that is there, the job keeps its 30 minutes. A run a
deploy started books nothing, since the time booked before it still stands: with the refresh's bookings that keeps a
busy matchday at about 80 of the 100 API requests. **Before adding the secret, make a net**: a clone of the Predict job
titled `EliteTracker predict net`, every 6 hours (GitHub's cron at 06:37 UTC is the last one).

**Upkeep.**

- The token expires: put the date in a calendar. When it does, the job starts failing, the notification arrives, and the
  workflows fall back to their own, slower, schedules. Make a new token and edit the header at cron-job.org.
- A suspended or locked GitHub account (the student pack renewal did it once, probably) kills the token the same way;
  nothing else needs doing when the account is back, only the token if it was revoked.
- To stop it: disable the job at cron-job.org and revoke the token under Developer settings.
- GitHub queues one run of a workflow per `concurrency` group, so a ping while a refresh is running waits; they never pile up.

## The incremental build

`build_site` stamps every view with a digest of the code, its settings and
the data it reads (`build-manifest.json`), and reuses a view whose stamp has
not moved. A rewound view counts only the results up to its date, so later
results never rebuild it. A change to the code behind the reports rebuilds every
view: `report_sources` follows the imports from the pipeline, so a new module
counts by being imported, and a change to the route pages, the refresh or Predict
rebuilds nothing.

The files over every season (`careers.json`, `h2h.json`, `performance.json`,
`referees.json`, `luck-shots.json`, `exciting-matches.json`) are kept in the
`current` asset too. Their stamps count every data file, and for the match ratings
the rewound reports they read, so only a push that moves neither data nor report
code reuses them. The slow ones and the route pages are written side by side.

## Publishing past seasons

Only after a model change or a change to what a report carries, never for
ordinary results (they touch the current season alone). Either run the
workflow:

```bash
gh workflow run past-seasons.yml
```

or build on your machine and upload the asset:

```bash
python -m elitetracker.build_site          # every season
CURRENT=$(python -c 'from elitetracker.pipeline import current_season; print(current_season())')
tar -czf past-seasons.tar.gz -C public/data $(cd public/data && ls report-*.json timeline-*.json | grep -v "^report-$CURRENT" | grep -v "^timeline-$CURRENT")
gh release upload past-seasons past-seasons.tar.gz --clobber
gh release edit past-seasons --notes "Prebuilt past-season reports. Built for season $CURRENT."
```

The notes name the season the archive was built for; `refresh.yml` reads them (below).

The deploy unpacks it into `public/data/`, then builds the current season
over it. Without the asset it still deploys, with only the current season
browsable.

## New Year: the site moves on to the next season

`current_season` is the newest season on disk whose year has begun in Norway, so nothing is changed by hand. A refresh is
booked for midnight in Oslo (`refresh_schedule.next_run`). It finds an archive built for the season before and starts
two things: `deploy.yml`, which puts the new season on the front within a few minutes, and `past-seasons.yml`, which takes the
finished season into the archive and deploys again. If the archive fails, the next refresh starts it again. A new
season whose fixtures come after New Year turns when they arrive.

Between that and the first match the overview has the review of the season before (`reviewBeforeSeason`, `overview.js`), and
the Explore tools' own HTML has that season's figures (`tool_figures.py`).

## The European odds, once a summer

The refresh keeps the strengths and every match's odds going by itself. The weights, the squads' prices and the qualifying's trees are for one season,
made by hand before its first qualifying draw (June); if nobody does, last season's go on. They need the research data in
`data/raw/europe_*.json` (not in git) and, for the trees, xgboost in an environment of its own. From the repo root, with `SEASON` in `europe_strengths.py` set to
the year the new season begins in:

```bash
PYTHONPATH=src python experiments/improvements/fetch_europe_values.py FOLDER            # the squads' prices, with the newest of the open dataset (its docstring)
PYTHONPATH=src python experiments/improvements/europe_strengths.py . write              # data/europe_model.json
PYTHONPATH=src python experiments/improvements/ml/europe_qualifying.py export .         # what the trees read
python experiments/improvements/ml/europe_qualifying.py write                           # data/europe_trees.json, with the environment that has xgboost
```

The open dataset has too few players of Norway's clubs, and its prices can be months old. So `europe_strengths.py . write` gives the Norwegian clubs in the league phases the totals in `data/market_values.json` for SEASON, from the day `RENEWED` says (the day after they were read; `None`: not).
It ends by naming the league phases' clubs that have no price: those are judged by their results alone.

`europe_strengths.py .` and `europe_qualifying.py score` walk every season forward first, which says whether the new weights and trees are as good as the old. A match that has begun keeps its odds
through all of it; to make a season's again from the start, delete `data/europe_strength.json` before the next refresh.

## Bundles, route pages and caching

Three kinds of file are derived from the reports rather than simulated, each
written by the `build_site` run:

- `timeline-<season>.json` (`bundles.py`): every matchday's club rows
  (position, rating, finish chances), read by *Play season* and the *Season
  mountain* in place of ~70 report fetches. A past season's comes in the
  `past-seasons` asset (`past-seasons.yml` uploads it); one the asset lacks
  is built from the unpacked reports during the deploy (about ten seconds for
  all twelve seasons), so the archive does not need rebuilding for it.
- `seasons-summary.json` (`bundles.py`): the slice of every season's live
  report the *Luck table* and the prediction scorecard read. Rewritten on every
  build, since the current season's part moves with each result.
- the route pages and `sitemap.xml` (`pages.py`), beside `index.html`:
  `/obos-ligaen/`, `/klubb/<slug>/` for every club in the current season,
  `/utforsk/<slug>/` for each Explore tool, `/dommer/<slug>/`, the fixture lists
  (`/terminliste/`, `/terminliste/obos-ligaen/`, `/terminliste/<club>/`), every
  round (`/eliteserien/2027/runde-1/`) and every match (`/kamp/<season>/<id>/`)
  of last season, this one and the next: about 1700 pages in 15 seconds. Each is a
  copy of `index.html` with its own title, description, canonical address, social
  card and HTML content (`static_html.py`), and all of them are in the sitemap.
  The Explore tools' figures (`tool_figures.py`) go in as the build's last step.
  All git-ignored; CI writes them. A match older than that has no file, and the
  `/kamp/**` rewrite in `firebase.json` gives it the app. The fixture lists move on
  to the next season once this one has no matches left. A played round shows the odds
  as they stood the evening before, read from the rewound reports. `/europa/` has the Norwegian clubs, their matches and
  each competition's table from `europe.json` and `europe-<comp>.json`, which are therefore written before the pages.
  Each competition has a page (`/europa/champions-league/`, `/europa/europaligaen/`, `/europa/conference-league/`), and so
  has each European match of a Norwegian club this season (`/europa/kamp/<id>/`, from `europe-match/<id>.json`). Matches
  between two foreign clubs have none, and neither have the foreign clubs: the app has no view of one, so a page would
  hold a name and a number. A club that has left the two divisions keeps its `/klubb/<slug>/` for a year, and for good
  with five seasons in them since 2015 (`_former_pages`); the ladder page links to them. `/kontakt.html` and
  `/personvern.html` are in the sitemap too.
- the pictures in `public/og/` (`share_cards.py`), one per route page, about
  50 KB each: 800 pictures and 720 match pages take some five seconds. A
  picture's address carries its content's hash, so a chat fetches a changed
  one; the front page's, `/og/forside.jpg`, does not, as `index.html` names it.

- the slices (`slices.py`): the part of a season's file one page reads, cut last from the whole files:
  `match/<season>/<id>.json`, `club/<id>.json`, `h2h/<id>.json`, `styles-<season>.json`,
  `lineups-<season>-brief.json`, `exciting-<season>.json`, `next-<season>.json` and `careers-recent.json`; and `more/<report name>`,
  the two thirds of a report that only What if reads. The dev server cuts them on demand.

After the build the deploy runs `python -m elitetracker.publish public` on its own checkout: the front page gets
its table and matches in the HTML, esbuild minifies every script and stylesheet, each page's deferred scripts become
one file under `/assets/`, and the scripts a view brings itself get a copy there too, all named by content and cached
for good. No stylesheet holds up the first paint: a page has the rules its own HTML needs in it, and names a sheet per
view with the rules that view's scripts can ask for and one with all of them, which follows when the page is idle
(`css_split.py`; a rule is left out only when its class is written nowhere in those scripts, so a class put together
from parts needs a written beginning of three letters or more). The pages themselves
are never kept by a browser without asking (`firebase.json`; route pages had an hour until December 2026): they hold
the odds, and name bundles that the next deploy takes away. On a simulated slow
4G phone the front page's main content came at 2.4 s instead of 4.9 s, with 27 requests instead of 58
(2026-12-25). Nothing of this happens locally; to try it, run it with `--yes` on a copy of `public/`.

The frontend falls back to the per-date and per-season reports wherever a
bundle is missing (an older archive, the local server, which does not serve
them), so none of these is required to run.

Firebase caches `/vendor/**` for 30 days. A browser asks again for `/data/**`, `.js`, `.css` and the pages
at every visit (`max-age=0, must-revalidate`; mostly 304s), but Firebase's edge servers keep them until the next
deploy, which clears them (`s-maxage`): as `no-cache` every one of those requests went to the origin, 75 to 300 ms
instead of about 13 from Oslo (measured 2026-12-25). A rewound report
must not be marked immutable: a model release re-rates old reports under the
same file name. After changing a vendored file, check the header on a preview
channel (`curl -I`), since `/vendor/**` also matches the `.js` rule above it.
