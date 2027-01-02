"""Prebuild the whole site as static JSON for Firebase Hosting.

The local API server computes reports on request; a static host cannot run it.
This module runs the same pipeline offline and writes the full set of report
payloads into a directory that Firebase Hosting serves as plain files.

Files written for every season:

    report.json                     current season, both leagues
    report-<season>.json            live view of that season
    report-<season>-<date>.json     rewound to a matchday (both leagues)
    timeline-<season>.json          every matchday's club rows in one file
    seasons-summary.json            what Luck and the scorecard read, every season
                                    (both from bundles.py)
    more/<report name>              the parts of a report only What if reads
    match/, club/, h2h/, ...        what one page reads of a season's file (slices.py)

and, beside index.html, the route pages and sitemap.xml (pages.py).

plus careers.json and h2h.json. Rewound reports use exactly the same config the server
applies to a rewound request (see pipeline.rewound_configs), so the static
site shows the same numbers the local one would.

The unit of work is one *view* -- both leagues for a (season, date) -- and the
worker writes its own file, so a 270 MB build moves no report payloads between
processes. Every view for every season is queued in one go; the expensive live
reports go in first, since a long task started late is what sets the finishing
time.
"""

from __future__ import annotations

import argparse
import ast
import functools
import hashlib
import json
import os
import time
from multiprocessing import Pool
from pathlib import Path
from typing import Any

# One BLAS thread per worker: the pool already runs a worker per core, and
# NumPy's own threads on top of that only contend (measured: 72 s -> 63 s for
# a season). Set before numpy is first imported, below; the spawned workers
# inherit the environment.
for _threads in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_threads, "1")


from elitetracker.bundles import write_reviews, write_summary, write_timelines
from elitetracker.model.elo import MODEL_VERSION, EloConfig
from elitetracker.model.excitement import exciting_matches_payload
from elitetracker.model.luck import luck_shots_payload
from elitetracker.public_ids import publish
from elitetracker.europe_coefficient import coefficient_payload
from elitetracker.europe_view import COMPS, competition_payload, europe_payload, match_payloads, ratings_payload, with_places
from elitetracker.pages import build_pages
from elitetracker.tool_figures import add_tool_figures
from elitetracker.sources.europe import EUROPE_PATH
from elitetracker.pipeline import (
    LEAGUE_SPECS,
    NORMALIZED_DIR,
    available_seasons,
    build_all_careers,
    build_history_snapshot,
    build_report,
    careers_payload,
    league_ratings,
    h2h_payload,
    lineups_payload,
    match_extras_payload,
    performance_payload,
    players_payload,
    squads_payload,
    referees_payload,
    current_season,
    inputs_digest,
    load_matches,
    preseason_date,
    rewound_configs,
)
from elitetracker.research import calibration_payload
from elitetracker.sources.fotmob import MATCH_EVENTS_PATH, REFEREES_PATH, SHOTS_PATH
from elitetracker.sources.pitchapi import MATCH_EXTRAS_PATH
from elitetracker.slices import split_report, write_slices
from elitetracker.simulation.history import (
    HistoryConfig,
    as_of_date,
    round_snapshot_dates,
    snapshot_dates,
)

MANIFEST_NAME = "build-manifest.json"

# The package's own source. Hashing what the reports are built from means any
# change to the model, the pipeline or the simulation invalidates every view; a
# push that touches the frontend, the route pages, the scrapers' schedule or the
# prediction game does not.
_PACKAGE_DIR = Path(__file__).resolve().parent
# Where the reports and the stamped payloads are made. What these import, directly
# or not, counts with them (`report_sources`).
_REPORT_ROOTS = ("pipeline.py", "public_ids.py", "slices.py", "model/excitement.py", "model/luck.py")


def matchday_dates(root: Path, season: int) -> list[str]:
    """Every day either league played on, in order.

    The rewind slider steps one date at a time, and a rewound report always
    carries both leagues, so the union of the two fixture lists is the set of
    dates worth prebuilding.
    """
    dates: set[str] = set()
    for slug in LEAGUE_SPECS:
        path = root / f"{slug}_{season}_matches.json"
        if not path.exists():
            continue
        matches = load_matches(path)
        dates.update(match.date for match in matches if match.played)
    return sorted(dates)


def write_payload(path: Path, payload: Any, root: Path = NORMALIZED_DIR) -> int:
    """Write `payload` as compact JSON, with the site's own ids in place of the
    sources' (public_ids.py); returns the bytes written."""
    blob = json.dumps(publish(payload, root), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(blob)
    return len(blob)


# --------------------------------------------------------------------------
# Incremental rebuild
#
# A rewound report is a pure function of the results played *on or before* its
# rewind date, so once written it is immutable and never needs rebuilding
# again -- a new result on Sunday cannot change what the site said on the 1st.
# Each view therefore carries its own stamp over its own date prefix, and is
# reused when that stamp is unchanged. A single global stamp would not do:
# any new result would invalidate every view and rebuild the whole season on
# every matchday, which is exactly the cost this avoids.
# --------------------------------------------------------------------------

# A stamp is the code, the settings and the data a view reads. The data's part
# is `pipeline.inputs_digest`, next to the loaders it digests, so an input the
# model starts reading is stamped without touching this file. Every part is
# stable across runs and Python versions -- the manifest is compared across
# CI runs.
def _digest(extras: list[str]) -> str:
    return hashlib.sha256("\n".join(extras).encode("utf-8")).hexdigest()


def _imported(source: Path, package: Path) -> set[Path]:
    """The package's own files that `source` imports, anywhere in it (a function's own imports too)."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source.read_bytes())):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                raise ValueError(f"{source}: a relative import, which report_sources does not follow")
            names.add(node.module or "")
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    found: set[Path] = set()
    for name in names:
        first, *parts = name.split(".")
        if first != package.name:
            continue
        # Importing a.b.c runs a/__init__.py and a/b/__init__.py too.
        steps = [package.joinpath(*parts[:n], "__init__.py") for n in range(len(parts) + 1)]
        found.update(path for path in (*steps, package.joinpath(*parts).with_suffix(".py")) if path.is_file())
    return found


def report_sources(package: Path = _PACKAGE_DIR) -> list[Path]:
    """Every source file that can change a report: this one, `_REPORT_ROOTS`, all they import, and the
    package's own data files (model/*.json)."""
    seen: set[Path] = set()
    todo = [package / name for name in _REPORT_ROOTS]
    while todo:
        source = todo.pop()
        if source not in seen:
            seen.add(source)
            todo += _imported(source, package)
    return sorted({*seen, package / "build_site.py", *package.rglob("*.json")})


@functools.cache
def _source_hashes() -> tuple[str, ...]:
    """The source the reports are built from, read once a build."""
    return tuple(hashlib.sha256(source.read_bytes()).hexdigest() for source in report_sources())


def _files_digest(paths: list[Path]) -> str:
    """The names and contents of `paths`."""
    return _digest([f"{path.name}:{hashlib.sha256(path.read_bytes()).hexdigest()}" for path in paths])


def data_digest(root: Path) -> str:
    """Every data file there is, whether a payload reads it or not. The payloads below are kept from one
    deploy to the next, so a file left out here would leave one of them out of date."""
    root = Path(root)
    return _files_digest([path for folder in (root, root.parent, root.parent / "raw") for path in sorted(folder.glob("*.json"))])


def view_stamp(
    root: Path,
    season: int,
    asof: str | None,
    *,
    season_regression: float,
) -> str:
    """A digest of everything that can affect the view for (season, asof).
    Its data's part (`pipeline.inputs_digest`) counts only the results played
    on or before `asof`, which is what makes a rewound view reusable."""
    return _digest([
        MODEL_VERSION, str(season), str(asof), str(season_regression), *_source_hashes(),
        repr(rewound_configs(asof)),  # simulation settings differ live vs rewound
        inputs_digest(root, season, asof),
    ])


def careers_stamp(root: Path, *, season_regression: float) -> str:
    """Digest for careers.json, which spans every season and every input."""
    return _digest([MODEL_VERSION, str(season_regression), *_source_hashes(), inputs_digest(root), data_digest(root)])


def referees_stamp(root: Path, *, season_regression: float) -> str:
    """Digest for referees.json, combining careers inputs and data/referees.json."""
    ref_path = Path(root).parent / REFEREES_PATH.name
    ref_hash = hashlib.sha256(ref_path.read_bytes()).hexdigest() if ref_path.exists() else ""
    up_path = Path(root).parent / "referees_upcoming.json"
    up_hash = hashlib.sha256(up_path.read_bytes()).hexdigest() if up_path.exists() else ""
    return _digest([careers_stamp(root, season_regression=season_regression), ref_hash, up_hash])


def luck_shots_stamp(root: Path, *, season_regression: float) -> str:
    """Digest for luck-shots.json, combining careers inputs and data/shots.json."""
    shots_path = Path(root).parent / SHOTS_PATH.name
    shots_hash = hashlib.sha256(shots_path.read_bytes()).hexdigest() if shots_path.exists() else ""
    return _digest([careers_stamp(root, season_regression=season_regression), shots_hash])


def exciting_matches_stamp(root: Path, *, season_regression: float, reports_dir: Path | None = None) -> str:
    """Digest for exciting-matches.json, combining careers, referees, shots, PitchAPI extras,
    the goal order and cards of the matches without shots (match_events.json), the crowds, and the
    rewound reports in `reports_dir`, whose stakes it reads (a new past-seasons archive changes them)."""
    from elitetracker.model.excitement import CAPACITY_PATH, CROWDS_PATH, EXCITING_FORMAT

    hashes = [hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""
              for path in (Path(root).parent / MATCH_EXTRAS_PATH.name, Path(root).parent / MATCH_EVENTS_PATH.name,
                           CROWDS_PATH, CAPACITY_PATH)]

    return _digest([
        referees_stamp(root, season_regression=season_regression),
        luck_shots_stamp(root, season_regression=season_regression),
        *hashes,
        _files_digest(sorted(reports_dir.glob("report-*-*.json"))) if reports_dir else "",
        f"format-{EXCITING_FORMAT}",
    ])


def reusable(names: list[str], stamp: str, previous: dict[str, str], out_dir: Path) -> bool:
    """True when every one of these files is already on disk and unchanged.

    Both conditions are required. A stamp without its file would let a wiped or
    partially-extracted out_dir ship an empty view, which is the one failure
    mode that must never happen.
    """
    return all(previous.get(name) == stamp and (out_dir / name).exists() for name in names)


def _read_manifest(out_dir: Path) -> dict[str, str]:
    """Previously written stamps. A missing or corrupt manifest just means
    nothing can be trusted yet, so everything is rebuilt."""
    try:
        loaded = json.loads((out_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _write_manifest(out_dir: Path, stamps: dict[str, str]) -> None:
    path = out_dir / MANIFEST_NAME
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(stamps, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


# Per-process state, set once by the pool initializer.
_ROOT = Path()
_OUT = Path()
_ELO = EloConfig()
_CAREERS: dict[str, Any] = {}
_HISTORY: dict[tuple[int, str], dict[tuple[str, int, int], Any]] = {}


def _init_worker(
    root: str,
    out_dir: str,
    season_regression: float,
    careers: dict[str, Any],
    history: dict[tuple[int, str], dict[tuple[str, int, int], Any]] | None = None,
) -> None:
    global _ROOT, _OUT, _ELO, _CAREERS, _HISTORY
    _ROOT, _OUT = Path(root), Path(out_dir)
    _ELO = EloConfig(season_regression=season_regression)
    _CAREERS = careers
    _HISTORY = history or {}


def _history_snapshot_specs(
    root: Path,
    specs: list[tuple[int, str | None, bool]],
) -> list[tuple[int, str, str, int, int]]:
    """Unique `(season, slug, date, simulations, seed)` snapshots needed by `specs`."""
    by_season: dict[int, list[str | None]] = {}
    for season, asof, _ in specs:
        by_season.setdefault(season, []).append(asof)
    needed: set[tuple[int, str, str, int, int]] = set()
    for season, asofs in by_season.items():
        for slug in LEAGUE_SPECS:
            path = root / f"{slug}_{season}_matches.json"
            if not path.exists():
                continue
            full = load_matches(path)
            for asof in asofs:
                _, hist_cfg = rewound_configs(asof)
                matches = as_of_date(full, asof) if asof else full
                dates = (
                    round_snapshot_dates(matches)
                    if hist_cfg.by_round
                    else snapshot_dates(matches, hist_cfg.max_snapshots)
                )
                for on in dates:
                    needed.add((season, slug, on, hist_cfg.simulations, hist_cfg.seed))
    return sorted(needed, key=lambda item: (item[0], item[2], item[1], item[3], item[4]))


def _build_snapshot(spec: tuple[int, str, str, int, int]) -> tuple[int, str, str, int, int, Any]:
    """Compute one history snapshot in a worker process."""
    season, slug, on, simulations, seed = spec
    snap = build_history_snapshot(
        slug,
        season,
        on,
        root=_ROOT,
        careers=_CAREERS,
        elo_config=_ELO,
        config=HistoryConfig(simulations=simulations, seed=seed),
    )
    return season, slug, on, simulations, seed, snap


def _build_view(spec: tuple[int, str | None, bool]) -> str:
    """Both leagues for one view, written to disk. Runs in a worker process."""
    season, asof, is_default = spec
    simulation, history = rewound_configs(asof)
    # The two leagues' play-offs meet (Eliteserien's 14th, OBOS-ligaen's bracket
    # winner): each simulates its season once and the other report reuses it.
    share: dict[str, Any] = {}
    report = {
        slug: build_report(
            slug, season, root=_ROOT, careers=_CAREERS, elo_config=_ELO,
            simulation=simulation, history=history, asof=asof, share=share,
            history_cache=_HISTORY.get((season, slug)),
        )
        for slug in LEAGUE_SPECS
        if (_ROOT / f"{slug}_{season}_matches.json").exists()
    }
    name = f"report-{season}-{asof}.json" if asof else f"report-{season}.json"
    lite, more = split_report(report)
    write_payload(_OUT / name, lite, _ROOT)
    write_payload(_OUT / "more" / name, more, _ROOT)
    if is_default:
        # The frontend's first request asks for a fixed name, so the current
        # season is written twice rather than redirected.
        write_payload(_OUT / "report.json", lite, _ROOT)
        write_payload(_OUT / "more" / "report.json", more, _ROOT)
    return name


def _build_payload(task: tuple[str, str, str]) -> tuple[str, int]:
    """One of the slow files that need the finished reports but not each other. Runs in a worker
    process; returns the task's name and, for the route pages, how many."""
    name, root_name, out_name = task
    root, out_dir = Path(root_name), Path(out_name)
    if name == "pages":
        # One entry page per club, tool and division, and the sitemap, next to
        # index.html (skipped where there is none, e.g. a build into a scratch dir).
        return name, len(build_pages(out_dir.parent, out_dir))
    payload = {
        # Every match's rating change against expectation, which only a club's history reads.
        "performance.json": lambda: performance_payload(root),
        "luck-shots.json": lambda: luck_shots_payload(root),
        "exciting-matches.json": lambda: exciting_matches_payload(root, reports_dir=out_dir),
        # The Explore view's match-odds calibration: one walk-forward over every
        # season (about a second), so it is simply rewritten each build.
        "calibration.json": lambda: calibration_payload(root=root),
    }[name]()
    write_payload(out_dir / name, payload, root)
    return name, 1


def build_site(
    root: Path = NORMALIZED_DIR,
    out_dir: Path = Path("public/data"),
    jobs: int | None = None,
    season_regression: float = EloConfig.season_regression,
    only_season: int | None = None,
) -> None:
    """Write every season's live and rewound reports as static JSON.

    With ``only_season`` set, only that season's views are written (careers.json
    is still built, since the current view needs it). That is what the deploy
    workflow runs: past seasons come from the published archive instead.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    # Use all available CPU cores. BIOS update (0x12B microcode) fixed the
    # Raptor Lake CLOCK_WATCHDOG_TIMEOUT instability under sustained all-core load.
    # --jobs still overrides.
    jobs = jobs or (os.cpu_count() or 1)

    all_seasons = available_seasons(root)
    if not all_seasons:
        raise FileNotFoundError(f"no normalized match data in {root}")
    current = current_season(root)
    if only_season is not None:
        if only_season not in all_seasons:
            raise ValueError(f"no normalized match data for season {only_season}")
        # When building the fronted season (e.g. 2026 in December), also build
        # any upcoming season whose fixtures are already on disk (e.g. 2027) so
        # visitors can preview next season's predictions on the live site.
        seasons = [only_season] + ([s for s in all_seasons if s > current] if only_season == current else [])
    else:
        seasons = all_seasons

    # Live views first: at 50,000 simulations each is worth about five rewinds,
    # and the pool finishes when its longest straggler does.
    candidates: list[tuple[int, str | None, bool]] = [
        (season, None, season == current) for season in seasons
    ]
    # Each season's pre-season view (the slider's first stop), then a view
    # for every matchday.
    candidates += [
        (season, asof, False)
        for season in seasons
        for asof in [preseason_date(season, root), *matchday_dates(root, season)]
        if asof
    ]

    # Drop the views whose inputs have not moved since they were last written.
    # The output must still be on disk: a stamp without its file means a wiped
    # or partial out_dir, and rebuilding is the only safe answer.
    previous = _read_manifest(out_dir)
    specs: list[tuple[int, str | None, bool]] = []
    # Reused views keep the stamp they were written under. Recording only the
    # views built now would drop the rest from the manifest, and the run after
    # next would rebuild all of them again.
    stamps: dict[str, str] = dict(previous)
    for spec in candidates:
        season, asof, is_default = spec
        stamp = view_stamp(root, season, asof, season_regression=season_regression)
        name = f"report-{season}-{asof}.json" if asof else f"report-{season}.json"
        names = [name, f"more/{name}"]
        if is_default:
            names += ["report.json", "more/report.json"]
        if reusable(names, stamp, previous, out_dir):
            continue  # unchanged since it was written; keep what is there
        specs.append(spec)
        for name in names:
            stamps[name] = stamp

    reused = len(candidates) - len(specs)
    if reused:
        print(f"reusing {reused}/{len(candidates)} unchanged views", flush=True)

    print(f"building {len(specs)} views across {len(seasons)} season(s) on {jobs} workers", flush=True)
    started = time.perf_counter()

    elo = EloConfig(season_regression=season_regression)
    careers = build_all_careers(root, elo_config=elo)

    snapshot_specs = _history_snapshot_specs(root, specs)
    history_cache: dict[tuple[int, str], dict[tuple[str, int, int], Any]] = {}
    if snapshot_specs:
        print(f"precomputing {len(snapshot_specs)} history snapshots on {jobs} workers", flush=True)
        with Pool(
            processes=jobs,
            initializer=_init_worker,
            initargs=(str(root), str(out_dir), season_regression, careers),
        ) as pool:
            for season, slug, on, simulations, seed, snap in pool.imap_unordered(_build_snapshot, snapshot_specs):
                if snap is not None:
                    history_cache.setdefault((season, slug), {})[(on, simulations, seed)] = snap

    # Use multiprocessing.Pool with maxtasksperchild to recycle workers and
    # prevent unbounded memory growth from accumulated garbage in long-running
    # simulation tasks. Each worker is replaced after 2 views at high concurrency
    # (>=16) to keep memory bounded; 5 at lower counts.
    max_tasks = 2 if jobs >= 16 else 5
    if specs:
        with Pool(
            processes=jobs,
            initializer=_init_worker,
            initargs=(str(root), str(out_dir), season_regression, careers, history_cache),
            maxtasksperchild=max_tasks,
        ) as pool:
            for done, name in enumerate(pool.imap_unordered(_build_view, specs), 1):
                print(f"  {done}/{len(specs)} {name}", flush=True)

    # The files over every season are stamped on their own inputs rather than on any
    # view's date prefix, and kept while those have not moved.
    def outdated(name: str, stamp: str) -> bool:
        stamps[name] = stamp
        return not reusable([name], stamp, previous, out_dir)

    careers_digest = careers_stamp(root, season_regression=season_regression)
    if outdated("careers.json", careers_digest):
        write_payload(out_dir / "careers.json", careers_payload(careers, root=root), root)
    # The all-time meetings, which Compare, a match page and the search read: a file of
    # their own, fetched when one of them wants it, so they stay off the careers every page loads.
    if outdated("h2h.json", careers_digest):
        write_payload(out_dir / "h2h.json", h2h_payload(root), root)
    if outdated("referees.json", referees_stamp(root, season_regression=season_regression)):
        write_payload(out_dir / "referees.json", referees_payload(root), root)

    competitions = [page for comp in COMPS if (page := competition_payload(comp, root.parent))]
    europe = europe_payload(root.parent / EUROPE_PATH.name)
    if europe is not None:
        write_payload(out_dir / "europe.json", with_places(europe, competitions), root)
    if (rated := ratings_payload(root.parent, *(league_ratings(careers, league, root) for league in ("eliteserien", "obosligaen")))) is not None:
        write_payload(out_dir / "europe-ratings.json", rated, root)
    if (ranking := coefficient_payload(root.parent)) is not None:
        write_payload(out_dir / "uefa.json", ranking, root)
    for page in competitions:
        write_payload(out_dir / f"europe-{page['comp']}.json", page, root)
        for match_id, match in match_payloads(page, root.parent, rated).items():
            write_payload(out_dir / "europe-match" / f"{match_id}.json", match, root)

    # The slow ones side by side, the longest first; meanwhile this process writes the
    # small files none of them reads. (The route pages read referees.json and Europe's files, above.)
    tasks = [name for name, stamp in (
        ("exciting-matches.json", exciting_matches_stamp(root, season_regression=season_regression, reports_dir=out_dir)),
        ("performance.json", careers_digest),
        ("luck-shots.json", luck_shots_stamp(root, season_regression=season_regression)),
    ) if outdated(name, stamp)]
    tasks[1:1] = ["pages"]
    tasks.append("calibration.json")
    # The timelines and reviews are written again when their own code has moved, too.
    bundles_digest = _digest([*_source_hashes(), _files_digest([_PACKAGE_DIR / "bundles.py", _PACKAGE_DIR / "review.py"])])
    rebuilt = {spec[0] for spec in specs} | (set() if previous.get("bundles") == bundles_digest else set(seasons))
    stamps["bundles"] = bundles_digest
    with Pool(processes=min(jobs, len(tasks))) as pool:
        running = pool.imap_unordered(_build_payload, [(name, str(root), str(out_dir)) for name in tasks])

        # Per-season PitchAPI lazy payloads (Eliteserien 2025+): match extras + play styles,
        # lineups, and player impact leaderboards. Every season's, whichever is built: they come from data/, not from
        # the archives, and the last season's review reads them. Two seconds for all.
        for season in available_seasons(root):
            for prefix, builder in (
                ("match-extras", match_extras_payload),
                ("lineups", lineups_payload),
                ("players", players_payload),
                ("squads", squads_payload),
            ):
                payload = builder(season, root)
                if payload is not None:
                    write_payload(out_dir / f"{prefix}-{season}.json", payload, root)

        # The compact per-season timelines the animation and the mountain read.
        # Built from the report files on disk, for the seasons just rebuilt and for
        # any season (a past one from the archive) that has none yet.
        written = write_timelines(out_dir, rebuilt, root)
        if written:
            print(f"wrote {len(written)} timeline(s)", flush=True)
        # The Luck table's and the scorecard's slice of every season, rewritten each
        # build: the current season's part changes with every result.
        write_summary(out_dir, root)

        for name, count in running:
            if name == "pages" and count:
                print(f"wrote {count} route page(s)", flush=True)

    # Compact per-season "Wrapped" review bundles, built from the reports and the files above.
    review_written = write_reviews(out_dir, rebuilt, root)
    if review_written:
        print(f"wrote {len(review_written)} review(s)", flush=True)

    # The Explore tools' pages show figures from those files, too: after them, over the pages already written.
    if tools := add_tool_figures(out_dir.parent, out_dir):
        print(f"wrote the figures of {tools} tool page(s)", flush=True)

    # What one page reads of the files above, cut last.
    print(f"wrote {write_slices(out_dir)} slice(s)", flush=True)

    # Only written once the build succeeded: a manifest that claimed a view was
    # written when it was not would let the next run skip a missing file.
    _write_manifest(out_dir, stamps)
    print(f"built {len(specs)} views in {time.perf_counter() - started:.0f}s", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=NORMALIZED_DIR)
    parser.add_argument("--out", type=Path, default=Path("public/data"))
    parser.add_argument("--jobs", type=int, help="worker processes (default: min(8, CPU count))")
    parser.add_argument("--regression", type=float, default=EloConfig.season_regression,
                        help="cross-season mean reversion, OBOS-ligaen and the years before xG (1.0 = none)")
    parser.add_argument("--only-season", type=int, default=None,
                        help="rebuild just this season (default: all seasons)")
    args = parser.parse_args(argv)

    build_site(
        args.root,
        args.out,
        jobs=args.jobs,
        season_regression=args.regression,
        only_season=args.only_season,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
