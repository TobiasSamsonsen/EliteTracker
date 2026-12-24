"""Bookmaker closing odds as a benchmark for the model.

football-data.co.uk publishes Eliteserien results with closing odds (Pinnacle
where available), free and without a key. The closing line is the best public
forecast there is, so the gap to it says how much room a model has left.
Nothing shipped depends on odds; this is measurement only.

A bookmaker's prices carry a margin, so their inverses sum to more than one.
Three ways to take it out (`devig`): proportional (the margin spread pro rata,
the original benchmark), the power method (inverses raised to the k that makes
them sum to one) and Shin's method (the margin read as protection against
insiders, which takes more off long shots). The last two correct the
favourite-longshot bias that proportional normalisation leaves in. `kelly`
then stakes on the model's edges at the closing prices.

The CSV holds closing prices only, so closing-line value (beating the close
with an earlier price) cannot be measured from it.
"""

from __future__ import annotations

import csv
import json
import logging
import math
import re
import unicodedata
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from elitetracker.model.backtest import Scorecard
from elitetracker.model.probabilities import AWAY_WIN, DRAW, HOME_WIN, MatchProbabilities, outcome_of
from elitetracker.normalize.matches import Match

_log = logging.getLogger(__name__)

CSV_URL = "https://www.football-data.co.uk/new/NOR.csv"
CSV_PATH = Path("data/raw/football-data_NOR.csv")
ODDS_PATH = Path("data/odds_closing.json")
# The same matches' raw closing prices (decimal, home/draw/away), for the
# power and Shin de-vig and the staking simulation.
PRICES_PATH = Path("data/odds_closing_prices.json")
# Which book each of those prices came from ("PSC" Pinnacle, "AvgC" market average, "B365C" Bet365).
BOOKS_PATH = Path("data/odds_closing_books.json")
# Norsk Tipping's 1X2 prices before kick-off (decimal, home/draw/away) from FotMob: 119
# Eliteserien matches read by hand, then every match the refresh sees played (docs/data.md).
NORSK_TIPPING_PATH = Path("data/odds_norsktipping.json")
DEVIG_METHODS = ("proportional", "power", "shin")

# Our registered names that neither equal nor contain the bookmaker's spelling.
_ALIASES = {"hamarkameratene": "hamkam"}


def fold(name: str) -> str:
    """ASCII, lowercase, letters and digits only: 'Bodø/Glimt' -> 'bodoglimt'."""
    text = name.replace("ø", "o").replace("Ø", "O").replace("æ", "ae").replace("Æ", "AE").replace("å", "a").replace("Å", "A")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    folded = re.sub(r"[^a-z0-9]", "", text.lower())
    return _ALIASES.get(folded, folded)


def same_club(ours: str, theirs: str) -> bool:
    a, b = fold(ours), fold(theirs)
    return a == b or a in b or b in a


def download_csv(path: Path = CSV_PATH) -> Path:
    request = urllib.request.Request(CSV_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path


def _closing_book(row: dict[str, str]) -> tuple[str, tuple[float, float, float]] | None:
    """The best book the row has (Pinnacle, else the market average, else
    Bet365) and its closing decimal prices. The average is no single tradable
    price, so which book a match was priced at is kept (`BOOKS_PATH`)."""
    for prefix in ("PSC", "AvgC", "B365C"):
        try:
            prices = tuple(float(row[prefix + side]) for side in "HDA")
        except (KeyError, ValueError):
            continue
        if all(price > 1.0 for price in prices):
            return prefix, prices  # type: ignore[return-value]
    return None


def _closing_prices(row: dict[str, str]) -> tuple[float, float, float] | None:
    """Closing decimal prices of the best book the row has (`_closing_book`)."""
    found = _closing_book(row)
    return found[1] if found else None


def _prices(row: dict[str, str]) -> tuple[float, float, float] | None:
    """Closing prices, best book first, normalised so the three sum to one."""
    prices = _closing_prices(row)
    return devig(prices) if prices else None


def _bisect(f, lo: float, hi: float, steps: int = 100) -> float:
    """The root of a function that falls from f(lo) > 0 to f(hi) < 0."""
    for _ in range(steps):
        mid = (lo + hi) / 2.0
        if f(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def devig(prices: tuple[float, float, float], method: str = "proportional") -> tuple[float, float, float]:
    """Probabilities from decimal prices with the bookmaker's margin removed."""
    inverse = [1.0 / price for price in prices]
    total = sum(inverse)
    if method == "proportional" or total <= 1.0:
        return tuple(value / total for value in inverse)  # type: ignore[return-value]
    if method == "power":
        k = _bisect(lambda k: sum(value ** k for value in inverse) - 1.0, 1.0, 10.0)
        raw = [value ** k for value in inverse]
    elif method == "shin":
        def shin(z: float) -> list[float]:
            return [(math.sqrt(z * z + 4.0 * (1.0 - z) * value * value / total) - z) / (2.0 * (1.0 - z))
                    for value in inverse]
        raw = shin(_bisect(lambda z: sum(shin(z)) - 1.0, 0.0, 0.5))
    else:
        raise ValueError(f"unknown de-vig method {method!r}")
    norm = sum(raw)  # 1 to the bisection's tolerance; make it exact
    return tuple(value / norm for value in raw)  # type: ignore[return-value]


def build_odds(matches: list[Match], csv_path: Path = CSV_PATH, out: Path = ODDS_PATH,
               prices_out: Path | None = None, books_out: Path | None = None) -> tuple[int, list[str]]:
    """Join our played matches to the CSV rows; returns (joined, unmatched match ids).

    Writes the proportionally de-vigged probabilities to `out` and the raw
    closing prices beside it (`<out>_prices.json` unless `prices_out` says
    otherwise; for the default `out` that is PRICES_PATH) and the book each
    price came from beside that (`<out>_books.json`, BOOKS_PATH by default)."""
    with csv_path.open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    by_pair: dict[tuple[str, str], list[tuple[date, str, tuple[float, float, float]]]] = {}
    names: set[str] = set()
    for row in rows:
        found = _closing_book(row)
        if found is None:
            continue
        book, prices = found
        day, month, year = row["Date"].split("/")
        when = date(int(year), int(month), int(day))
        by_pair.setdefault((fold(row["Home"]), fold(row["Away"])), []).append((when, book, prices))
        names.update((row["Home"], row["Away"]))

    resolved: dict[str, str] = {}

    def theirs(ours: str) -> str | None:
        if ours not in resolved:
            # An exact spelling wins; only without one is a name taken to be
            # contained in the other ("Odd" is inside "Hødd").
            exact = {fold(name) for name in names if fold(name) == fold(ours)}
            hits = exact or {fold(name) for name in names if same_club(ours, name)}
            if len(hits) > 1:
                _log.warning("%r matches several bookmaker clubs %s; its matches stay unjoined", ours, sorted(hits))
            resolved[ours] = next(iter(hits)) if len(hits) == 1 else None
        return resolved[ours]

    odds: dict[str, list[float]] = {}
    raw: dict[str, list[float]] = {}
    books: dict[str, str] = {}
    unmatched: list[str] = []
    for match in matches:
        if not match.played:
            continue
        home, away = theirs(match.home), theirs(match.away)
        when = date.fromisoformat(match.date)
        candidates = by_pair.get((home, away), []) if home and away else []
        hit = next(((b, p) for d, b, p in candidates if abs((d - when).days) <= 1), None)
        if hit is None:
            unmatched.append(match.match_id)
        else:
            books[match.match_id], prices = hit
            odds[match.match_id] = [round(value, 5) for value in devig(prices)]
            raw[match.match_id] = list(prices)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(odds, indent=0) + "\n", encoding="utf-8")
    prices_out = prices_out or out.with_name(f"{out.stem}_prices{out.suffix}")
    prices_out.write_text(json.dumps(raw, indent=0) + "\n", encoding="utf-8")
    books_out = books_out or out.with_name(f"{out.stem}_books{out.suffix}")
    books_out.write_text(json.dumps(books, indent=0) + "\n", encoding="utf-8")
    return len(odds), unmatched


def load_odds(path: Path = ODDS_PATH) -> dict[str, tuple[float, float, float]]:
    with path.open(encoding="utf-8") as handle:
        return {key: tuple(value) for key, value in json.load(handle).items()}


def load_prices(path: Path = PRICES_PATH) -> dict[str, tuple[float, float, float]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return {key: tuple(value) for key, value in json.load(handle).items()}


def load_books(path: Path = BOOKS_PATH) -> dict[str, str]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def market_cards(prices: dict[str, tuple[float, float, float]], matches: list[Match]) -> dict[str, Scorecard]:
    """The closing line scored once per de-vig method, on every match it prices."""
    return {
        method: benchmark_card({mid: devig(p, method) for mid, p in prices.items()}, matches,
                               name=f"close ({method})")
        for method in DEVIG_METHODS
    }


def kelly(
    card: Scorecard,
    prices: dict[str, tuple[float, float, float]],
    order: list[str],
    *,
    fraction: float = 0.25,
    cap: float = 0.025,
    min_edge: float = 0.03,
    max_edge: float = math.inf,
) -> dict[str, float]:
    """Stake on the model's best edge per match at the closing prices.

    A quarter of the Kelly stake (the damping that keeps an over-confident
    model from ruin), at most `cap` of the bankroll on one match, and only
    where the edge p * price - 1 is at least `min_edge` and below `max_edge`
    (the best outcome inside that band). `order` is the
    chronological match order; the bankroll compounds along it. ROI is
    profit over stakes, each stake counted as its fraction of the bankroll;
    `flat_roi` is the return on one unit staked on each of the same bets.
    """
    bankroll = peak = 1.0
    drawdown = staked = profit = flat_profit = 0.0
    bets = wins = 0
    for match_id in order:
        if match_id not in card.predictions or match_id not in prices:
            continue
        probabilities, outcome = card.predictions[match_id]
        options = [(probabilities.of(key) * price - 1.0, key, price)
                   for key, price in zip((HOME_WIN, DRAW, AWAY_WIN), prices[match_id])]
        options = [option for option in options if min_edge <= option[0] < max_edge]
        if not options:
            continue
        edge, key, price = max(options)
        stake = min(cap, fraction * edge / (price - 1.0))
        won = key == outcome
        flat_profit += price - 1.0 if won else -1.0
        bets += 1
        wins += won
        staked += stake
        gain = stake * (price - 1.0) if won else -stake
        profit += gain
        bankroll *= 1.0 + gain
        peak = max(peak, bankroll)
        drawdown = max(drawdown, 1.0 - bankroll / peak)
    return {
        "bets": bets,
        "hit_rate": wins / bets if bets else float("nan"),
        "roi": profit / staked if staked else float("nan"),
        "flat_roi": flat_profit / bets if bets else float("nan"),
        "bankroll": bankroll,
        "max_drawdown": drawdown,
    }


def load_norsk_tipping(path: Path = NORSK_TIPPING_PATH) -> dict[str, tuple[float, float, float]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return {key: tuple(value) for key, value in json.load(handle).items()}


def norsk_tipping_shape(
    norsk_tipping: dict[str, tuple[float, float, float]],
    prices: dict[str, tuple[float, float, float]],
    books: dict[str, str],
) -> dict | None:
    """How Norsk Tipping prices against Pinnacle's close, on the matches both
    priced: the mean margins and, per outcome, a least-squares line from
    Pinnacle's fair chance (power de-vig) to Norsk Tipping's implied chance.
    Its margin falls mostly on outsiders, which a flat margin would miss."""
    both = sorted(m for m in norsk_tipping if m in prices and books.get(m) == "PSC")
    if len(both) < 10:
        return None
    fair = {m: devig(prices[m], "power") for m in both}
    fit = []
    for side in range(3):
        xs = [fair[m][side] for m in both]
        ys = [1.0 / norsk_tipping[m][side] for m in both]
        mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
        slope = (sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
                 / sum((x - mean_x) ** 2 for x in xs))
        fit.append((mean_y - slope * mean_x, slope))
    return {
        "n": len(both),
        "margin": sum(sum(1.0 / p for p in norsk_tipping[m]) - 1.0 for m in both) / len(both),
        "pinnacle_margin": sum(sum(1.0 / p for p in prices[m]) - 1.0 for m in both) / len(both),
        "fit": fit,
    }


def reprice(
    prices: dict[str, tuple[float, float, float]], fit: list[tuple[float, float]]
) -> dict[str, tuple[float, float, float]]:
    """Closing prices recut to another book's shape (`norsk_tipping_shape`'s fit)."""
    out = {}
    for match_id, price in prices.items():
        fair = devig(price, "power")
        out[match_id] = tuple(1.0 / (a + b * q) for (a, b), q in zip(fit, fair))  # type: ignore[assignment]
    return out


def benchmark_card(
    odds: dict[str, tuple[float, float, float]], matches: list[Match], name: str = "pinnacle-close"
) -> Scorecard:
    """Score the closing line on every played match it covers."""
    card = Scorecard(name=name)
    for match in matches:
        if match.played and match.match_id in odds:
            card.observe(MatchProbabilities(*odds[match.match_id]), outcome_of(match), match.match_id)
    return card
