"""Backend API for the EliteTracker site, on the standard library alone.

Reports are built on first request and held in memory, so page loads never
trigger a second simulation and never touch the network. ``--reload`` rebuilds
on every request instead, which is what you want while editing the model.

    python -m elitetracker.api.server --port 8000

It answers the same ``/data/*.json`` names ``build_site`` writes for Firebase,
so the frontend has one URL scheme and no idea which host is behind it. Anything
else is served from ``public/``.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from elitetracker.sources.europe import EUROPE_PATH
from elitetracker.europe_coefficient import coefficient_payload
from elitetracker.europe_view import COMPS, competition_payload, europe_payload, match_payloads, ratings_payload, with_places, with_ratings
from elitetracker.model.elo import MODEL_VERSION
from elitetracker.model.excitement import exciting_matches_payload
from elitetracker.model.luck import luck_shots_payload
from elitetracker.pipeline import (
    LEAGUE_SPECS,
    NORMALIZED_DIR,
    available_seasons,
    build_all_careers,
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
    reload_inputs,
    rewound_configs,
)
from elitetracker.public_ids import id_map, publish
from elitetracker.research import calibration_payload
from elitetracker.review import REVIEW_MIN_SEASON, review_payload
from elitetracker.slices import slice_payload

WEB_DIR = Path(__file__).resolve().parents[3] / "public"

# The filenames build_site writes: report.json, report-<season>.json and
# report-<season>-<date>.json.
_REPORT_NAME = re.compile(r"report(?:-(\d{4})(?:-(\d{4}-\d{2}-\d{2}))?)?\.json")


@functools.cache
def careers(root: Path) -> dict[str, Any]:
    return build_all_careers(root)


@functools.cache
def reports(root: Path, season: int, asof: str | None) -> dict[str, Any]:
    """Both leagues' reports of a view, built together: the leagues' play-offs meet,
    so each simulates its season once and the other's report reuses it."""
    simulation, history = rewound_configs(asof)
    share: dict[str, Any] = {}
    return {
        slug: build_report(
            slug, season, root=root,
            simulation=simulation, history=history, asof=asof, share=share,
        )
        for slug in LEAGUE_SPECS
    }


def report(root: Path, slug: str, season: int, asof: str | None) -> Any:
    return reports(root, season, asof)[slug]


@functools.cache
def calibration(root: Path) -> Any:
    return calibration_payload(root=root)


@functools.cache
def referees(root: Path) -> Any:
    return referees_payload(root)


@functools.cache
def performance(root: Path) -> Any:
    return performance_payload(root)


@functools.cache
def luck_shots(root: Path) -> Any:
    return luck_shots_payload(root)


@functools.cache
def exciting_matches(root: Path) -> Any:
    return exciting_matches_payload(root, reports_dir=WEB_DIR / "data")


@functools.cache
def european_competition(root: Path, comp: str) -> Any:
    return competition_payload(comp, root.parent)


def european_pages(root: Path) -> list[dict[str, Any]]:
    return [page for comp in COMPS if (page := european_competition(root, comp))]


@functools.cache
def european_ratings(root: Path) -> dict[str, Any] | None:
    return ratings_payload(root.parent, *(league_ratings(careers(root), league, root) for league in ("eliteserien", "obosligaen")))


@functools.cache
def european_matches(root: Path) -> dict[str, Any]:
    rated = european_ratings(root)
    return {match_id: match for page in european_pages(root) for match_id, match in match_payloads(page, root.parent, rated).items()}


def data_payload(root: Path, name: str) -> tuple[Any, int]:
    """What the static build would have written under /data/<name>, plus a status."""
    if name == "careers.json":
        return careers_payload(careers(root), root=root), 200
    if name == "h2h.json":
        return h2h_payload(root), 200
    if name == "referees.json":
        return referees(root), 200
    if name == "performance.json":
        return performance(root), 200
    if name == "luck-shots.json":
        return luck_shots(root), 200
    if name == "exciting-matches.json":
        return exciting_matches(root), 200
    if name == "europe.json":
        payload = europe_payload(root.parent / EUROPE_PATH.name)
        return (with_places(payload, european_pages(root)), 200) if payload is not None else ({"error": "not found"}, 404)
    if name == "uefa.json":
        payload = coefficient_payload(root.parent)
        return (payload, 200) if payload is not None else ({"error": "not found"}, 404)
    if name == "europe-ratings.json":
        payload = european_ratings(root)
        return (payload, 200) if payload is not None else ({"error": "not found"}, 404)
    if name.startswith("europe-") and name[len("europe-"):-len(".json")] in COMPS:
        payload = european_competition(root, name[len("europe-"):-len(".json")])
        return (with_ratings(payload, european_ratings(root)), 200) if payload is not None else ({"error": "not found"}, 404)
    if name.startswith("europe-match/"):
        match = european_matches(root).get(name[len("europe-match/"):-len(".json")])
        return (match, 200) if match is not None else ({"error": "not found"}, 404)
    if name == "calibration.json":
        return calibration(root), 200
    if name.startswith("review-") and name.endswith(".json"):
        season_str = name[len("review-"):-5]
        if season_str.isdigit():
            if int(season_str) < REVIEW_MIN_SEASON:
                return {"error": "not found"}, 404
            cached = WEB_DIR / "data" / name
            if cached.exists():
                return json.loads(cached.read_text(encoding="utf-8")), 200
            payload = review_payload(WEB_DIR / "data", int(season_str))
            return (payload, 200) if payload is not None else ({"error": "not found"}, 404)
    for prefix, builder in (
        ("match-extras-", match_extras_payload),
        ("lineups-", lineups_payload),
        ("players-", players_payload),
        ("squads-", squads_payload),
    ):
        if name.startswith(prefix) and name.endswith(".json"):
            season_str = name[len(prefix):-5]
            if season_str.isdigit():
                payload = builder(int(season_str), root)
                return (payload, 200) if payload is not None else ({"error": "not found"}, 404)
    match = _REPORT_NAME.fullmatch(name)
    if match is None:
        return {"error": "not found"}, 404
    season = int(match.group(1)) if match.group(1) else current_season(root)
    if season not in available_seasons(root):
        return {"error": f"no data for season {season}"}, 404
    return {
        slug: report(root, slug, season, match.group(2))
        for slug in LEAGUE_SPECS
        if (root / f"{slug}_{season}_matches.json").exists()
    }, 200


class Handler(SimpleHTTPRequestHandler):
    server_version = "EliteTracker"
    protocol_version = "HTTP/1.1"
    root: Path = NORMALIZED_DIR
    reload: bool = False

    # Quieter than the default one-line-per-asset logging.
    def log_message(self, format: str, *args: Any) -> None:
        if self.path.startswith("/data/"):
            super().log_message(format, *args)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self) -> None:  # noqa: N802 - name fixed by BaseHTTPRequestHandler
        path = self.path.split("?", 1)[0]
        if not path.startswith("/data/"):
            # The site's club and tool addresses (/klubb/viking/) are static
            # pages on Firebase; locally the same address opens the app, whose
            # query names the view.
            if "." not in path.rsplit("/", 1)[-1] and not Path(self.translate_path(path)).exists():
                self.path = "/index.html" + self.path[len(path):]
            return super().do_GET()
        if self.reload:
            reload_inputs()
            careers.cache_clear()
            calibration.cache_clear()
            referees.cache_clear()
            performance.cache_clear()
            luck_shots.cache_clear()
            exciting_matches.cache_clear()
            european_competition.cache_clear()
            european_ratings.cache_clear()
            european_matches.cache_clear()
            reports.cache_clear()
            id_map.cache_clear()
        try:
            name = path.removeprefix("/data/")
            payload, status = data_payload(self.root, name)
            if status == 404:
                # A page's slice of one of the files (slices.py), cut from the file with the site's ids in it.
                def whole(file: str) -> Any:
                    found, code = data_payload(self.root, file)
                    return publish(found, self.root) if code == 200 else None

                cut = slice_payload(name, whole)
                if cut is not None:
                    self._json(cut)
                    return
            self._json(publish(payload, self.root), status)
        except BrokenPipeError:
            pass  # the browser navigated away mid-response
        except Exception as exc:  # keep one bad request from killing the server
            self.log_error("%s", exc)
            self._json({"error": str(exc)}, 500)

    def _json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(host: str = "127.0.0.1", port: int = 8000, *, web_dir: Path = WEB_DIR) -> None:
    handler = partial(Handler, directory=str(web_dir))
    with ThreadingHTTPServer((host, port), handler) as httpd:
        print(f"EliteTracker [{MODEL_VERSION}] serving on http://{host}:{port}")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nstopped")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true", help="rebuild reports on every request")
    parser.add_argument("--root", type=Path, default=NORMALIZED_DIR)
    args = parser.parse_args(argv)

    Handler.root = args.root
    Handler.reload = args.reload
    print("replaying every season...")
    seasons = available_seasons(args.root)
    print(f"  {len(careers(args.root))} clubs across {seasons[0]}-{seasons[-1]}")
    print("building the current season...")
    data_payload(args.root, "report.json")
    print("ready -- older seasons are built on first view")

    serve(args.host, args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())