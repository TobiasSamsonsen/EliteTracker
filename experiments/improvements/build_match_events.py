"""Build data/match_events.json (goal order and cards, display only) once from
the December 2026 backfills: data/raw/nifs_goals.json (goal order, NIFS; 30
matches from FotMob) and data/raw/fotmob_match_cards.json (cards, FotMob), for
Eliteserien 2015-2019 and OBOS-ligaen 2015-2026. From then on the refresh adds
each newly played OBOS-ligaen match from its FotMob page
(`sources.fotmob.update_match_events`).

Minutes are FotMob's: NIFS counts minutes played, one lower, so its minutes
move up one except 45 and 90 and stoppage time (checked on 8 Eliteserien 2022
matches against FotMob: same goals, same order, NIFS one lower).

    PYTHONPATH=src python experiments/improvements/build_match_events.py
"""
import json
from pathlib import Path

from elitetracker.sources.fotmob import MATCH_EVENTS_PATH, load_match_events, save_match_events

NIFS = Path("data/raw/nifs_goals.json")
CARDS = Path("data/raw/fotmob_match_cards.json")


def fotmob_minute(nifs: float) -> float:
    whole = int(nifs)
    if nifs != whole or whole in (45, 90) or whole > 90:
        return nifs
    return float(whole + 1)


def main() -> int:
    goals = json.loads(NIFS.read_text(encoding="utf-8"))
    cards = json.loads(CARDS.read_text(encoding="utf-8"))["matches"]
    data = load_match_events(MATCH_EVENTS_PATH)
    for mid, gs in goals["matches"].items():
        card_list = cards.get(mid, {}).get("cards")
        data["matches"][mid] = {
            "goals": [[fotmob_minute(m), s] for m, s in gs],
            "cards": [[float(m), s, t] for m, s, t in card_list] if card_list is not None else None,
        }
    for mid in goals.get("awarded", []):
        data["matches"][mid] = {"goals": [], "cards": [], "awarded": True}
    save_match_events(data, MATCH_EVENTS_PATH)
    print(f"{len(data['matches'])} matches, {sum(e['cards'] is None for e in data['matches'].values())} without cards")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
