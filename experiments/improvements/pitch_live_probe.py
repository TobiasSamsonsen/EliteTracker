"""Watch one match day through PitchAPI's live stream (Pro), and time what we'd need
to update the site the moment a match ends.

For every Eliteserien match on DATE it holds `/v1/matches/{id}/live/stream` open
(one thread each), logs every snapshot (clock, score, status), and on the `end`
event polls `/stats`, `/shots` and `/advanced` every 30 s until each returns data,
so we learn how soon after full time the post-match stats exist.

Output: experiments/improvements/out/live_<DATE>.jsonl, one line per event:
  {"t": unix, "match": id, "kind": "snapshot"|"end"|"ready"|"error", ...}

Run (waits until 15 minutes before the first kickoff, ends when every match has
its stats or 4 hours after the last kickoff):
  PYTHONPATH=src python experiments/improvements/pitch_live_probe.py 2026-12-13
"""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from elitetracker.sources import pitchapi

POLL_SECONDS = 30
READY_PATHS = ("stats", "shots", "advanced")


class Log:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()

    def __call__(self, match: str, kind: str, **fields) -> None:
        row = {"t": round(time.time(), 1), "match": match, "kind": kind, **fields}
        with self.lock, self.path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(json.dumps(row, ensure_ascii=False)[:200], flush=True)


def stream(match: dict, key: str, log: Log, deadline: float) -> None:
    mid = match["id"]
    last = None
    while time.time() < deadline:
        req = urllib.request.Request(
            f"{pitchapi.BASE_URL}/v1/matches/{mid}/live/stream",
            headers={"X-API-KEY": key, "User-Agent": "elitetracker-live-probe", "Accept": "text/event-stream"},
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                event = None
                for raw in resp:
                    line = raw.decode("utf-8", "replace").rstrip("\n")
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:") and event:
                        doc = json.loads(line[5:]).get("data") or {}
                        if event == "end":
                            log(mid, "end", status=doc.get("status"), score=[doc.get("score_home"), doc.get("score_away")])
                            return
                        state = (doc.get("status"), doc.get("clock"), doc.get("score_home"), doc.get("score_away"),
                                 len(doc.get("events") or []))
                        if state != last:
                            last = state
                            log(mid, "snapshot", status=state[0], clock=state[1], score=list(state[2:4]),
                                events=state[4], age=doc.get("age_seconds"), stale=doc.get("stale"))
                    elif not line:
                        event = None
        except Exception as exc:  # reconnect: the docs say nothing about resume
            log(mid, "error", error=f"{type(exc).__name__}: {str(exc)[:160]}")
            time.sleep(10)


def wait_ready(mid: str, key: str, log: Log, deadline: float) -> None:
    ended = time.time()
    todo = set(READY_PATHS)
    while todo and time.time() < deadline:
        for path in sorted(todo):
            try:
                data = pitchapi._get(f"/v1/matches/{mid}/{path}", key=key)
            except pitchapi.PitchAPIError as exc:
                data = None
                note = exc.code or str(exc.status)
            else:
                note = "ok"
            if data:
                log(mid, "ready", path=path, after_end_s=round(time.time() - ended))
                todo.discard(path)
            else:
                log(mid, "pending", path=path, note=note)
        time.sleep(POLL_SECONDS)


def watch(match: dict, key: str, log: Log, deadline: float) -> None:
    stream(match, key, log, deadline)
    wait_ready(match["id"], key, log, deadline)


def main() -> int:
    day = sys.argv[1] if len(sys.argv) > 1 else datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = pitchapi.api_key()
    if not key:
        print("PITCH_API_KEY is not set")
        return 1
    matches = [m for m in pitchapi.fetch_season_matches(int(day[:4]), key=key) if m.get("date") == day]
    if not matches:
        print(f"no Eliteserien match on {day}")
        return 1
    kickoffs = [datetime.fromisoformat(m["time_utc"].replace("Z", "+00:00")).timestamp() for m in matches]
    start, deadline = min(kickoffs) - 15 * 60, max(kickoffs) + 4 * 3600
    out = Path("experiments/improvements/out")
    out.mkdir(parents=True, exist_ok=True)
    log = Log(out / f"live_{day}.jsonl")
    for m in matches:
        log(m["id"], "fixture", home=m["home_team"]["name"], away=m["away_team"]["name"], kickoff=m["time_utc"])
    if time.time() < start:
        print(f"waiting {round((start - time.time()) / 60)} min for the first kickoff", flush=True)
        time.sleep(start - time.time())
    threads = [threading.Thread(target=watch, args=(m, key, log, deadline), daemon=True) for m in matches]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
