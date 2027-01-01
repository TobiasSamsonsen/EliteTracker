"""Shots inside the model itself: `market_oos.py`'s engine with one more observation, every constant refitted before each season on the past alone.
Tried after 2025-2026 had been scored (features.md), because the shots family was what held up. Project environment.

    PYTHONPATH=src python experiments/improvements/ml/shots_model.py fit 2018 2027
    PYTHONPATH=src python experiments/improvements/ml/shots_model.py predict        # out/ml/shots/odds_free_full.pred, hashed
    PYTHONPATH=src python experiments/improvements/ml/shots_model.py scramble 2021 2026
    PYTHONPATH=src python experiments/improvements/ml/shots_model.py replay         # v9.1's own constants with the shot weight on top

NIFS's team shots (`data/raw/nifs_shots.json`), both divisions from 2015, turned into goals by the division's own goals per shot so far.
New constants, all 0 = off: `sh` their share of the observation where a match has xG, `sh0` where it has none, `sot` how much of the shots' picture is
those on target, `esh` a share of the Elo update."""
import json
import math
import random
import sys
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
import market_oos as mo  # noqa: E402
from elitetracker.model.elo import xg_implied_score  # noqa: E402

RAW = Path("C:/Users/tobia/documents/projects/elitetracker/data/raw/nifs_shots.json") if not Path("data/raw/nifs_shots.json").exists() else Path("data/raw/nifs_shots.json")
BASE = mo.World
MIN = 60                             # matches before a division's goals per shot are trusted


@dataclass
class World(BASE):
    nshots: dict = field(default_factory=dict)

    def _keep(self, last):
        w = super()._keep(last)
        ids = {m.match_id for s in w.slices for m in s.matches}
        return replace(w, nshots={k: v for k, v in self.nshots.items() if k in ids})

    def digest(self):
        return super().digest() + mo.hashlib.sha256(repr(sorted(self.nshots.items())).encode()).hexdigest()[:16]

    def scrambled(self, day, seed, known):
        w = super().scrambled(day, seed, known)
        rng = random.Random(seed + 1)
        late = {m.match_id for s in self.slices for m in s.matches if m.date >= day}
        noise = lambda: [rng.randint(1, 25), rng.randint(0, 12)]
        # xG without penalties never exceeds xG; noise drawn apart can, and a penalty weight of 2 then asks for the log of a negative number
        w = replace(w, shots={k: (max(v[0], v[4]), max(v[1], v[5]), *v[2:4], min(v[0], v[4]), min(v[1], v[5]), *v[6:]) if k in late and len(v) >= 6 else v
                              for k, v in w.shots.items()})
        return replace(w, nshots={k: [noise(), noise()] if k in late else v for k, v in self.nshots.items()})


def load_world():
    w = BASE_LOAD()
    d = json.loads(RAW.read_text(encoding="utf-8"))
    bad = set(map(str, d["suspect"])) | set(map(str, d["empty"]))
    return replace(w, nshots={k: v for k, v in d["matches"].items() if k not in bad})


class Engine(mo.Engine):
    def shot_goals(self, sot):
        """Match -> the two sides' shots as goals, at what a shot (and one on target) had been worth in the division before that day."""
        def make():
            out, sums, i = {}, {}, 0
            n = len(self.order)
            while i < n:
                j = i
                while j < n and self.order[j][0].date == self.order[i][0].date:
                    j += 1
                for z in range(i, j):
                    mid, lg = self.ids[z], self.league[z]
                    v, s = self.world.nshots.get(mid), sums.get(lg)
                    if v and s and s[3] >= MIN:
                        out[mid] = tuple((1 - sot) * q[0] * s[2] / s[0] + sot * q[1] * s[2] / s[1] for q in v)
                for z in range(i, j):
                    mid, lg, m = self.ids[z], self.league[z], mo.on_pitch(self.order[z][0])
                    v = self.world.nshots.get(mid)
                    if v and m is not None:
                        s = sums.setdefault(lg, [0.0, 0.0, 0.0, 0])
                        s[0] += v[0][0] + v[1][0]; s[1] += v[0][1] + v[1][1]; s[2] += m.home_goals + m.away_goals; s[3] += 1
                i = j
            return out
        return self._cached(("shotgoals", sot), make)

    def elo(self, p):
        if not p["esh"]:
            return super().elo(p)
        names = ("k", "k_xg", "home", "reg", "relreg", "relpull", "xg_alpha", "xg_margin", "xg_smooth", "pen_w", "seed_spread", "seed_offset", "esh", "sot")
        return self._cached(("elo", *(p[n] for n in names)), lambda: self._elo(p))

    def _elo(self, p):
        if not p["esh"]:
            return super()._elo(p)
        shots, own = self.shot_goals(p["sot"]), mo.actual_score
        # the result every match is scored with becomes part result, part what its shots were worth
        table = {}
        for mid, v in shots.items():
            table[mid] = xg_implied_score(*v)
        days, self.days = self.days, {s: [[(i, h, a, None if g is None else _Goals(g, table.get(mid)), mid) for i, h, a, g, mid in d] for d in ds] for s, ds in self.days.items()}
        mo.actual_score = lambda *g: own(*g[:2]) if len(g) < 3 or g[2] is None else (1 - p["esh"]) * own(*g[:2]) + p["esh"] * g[2]
        try:
            return super()._elo(p)
        finally:
            mo.actual_score, self.days = own, days

    def goals(self, p):
        if not p["sh"] and not p["sh0"]:
            return super().goals(p)
        names = ("ak", "ak_xg", "ahome", "base", "cap", "areg", "areg_obos", "arelreg", "vpull", "vpull_obos", "divgap", "newcomer", "alpha", "fin", "boost", "btau", "keep_w", "keep_n", "man", "xt", "pen_w", "sh", "sh0", "sot")
        return self._cached(("goals", *(p[n] for n in names)), lambda: self._goals_shots(p))

    def _goals_shots(self, p):
        """`_goals` on a world whose observation is part shots: goals stay goals for finishing and keeping."""
        extra = self.shot_goals(p["sot"])
        self._mix = (p["sh"], p["sh0"], extra)
        try:
            return self._goals(p)
        finally:
            self._mix = None


class _Goals(tuple):
    def __new__(cls, g, s):
        return super().__new__(cls, (*g, s))


# `Engine._goals` with the shots let in at the one place a match is observed: the source is edited, so everything else stays market_oos.py's own.
import inspect  # noqa: E402
import textwrap  # noqa: E402

_src = textwrap.dedent(inspect.getsource(mo.Engine._goals))
_a = "                            obs_h, obs_a = (1 - alpha) * obs_h + alpha * s[0], (1 - alpha) * obs_a + alpha * s[1]\n"
_b = "                        f = reds.get(mid, 0.0)\n"
assert _src.count(_a[4:]) == 1 and _src.count(_b[4:]) == 1
_src = _src.replace(_b[4:], "                    if self._mix and mid in self._mix[2]:\n                        z = self._mix[0] if xg else self._mix[1]\n"
                    "                        obs_h, obs_a = (1 - z) * obs_h + z * self._mix[2][mid][0], (1 - z) * obs_a + z * self._mix[2][mid][1]\n" + _b[4:])
_ns = dict(mo.__dict__)
exec(_src, _ns)
Engine._goals = _ns["_goals"]
Engine._mix = None

BASE_LOAD = mo.load_world if not hasattr(mo, "_plain_load") else mo._plain_load
mo._plain_load = BASE_LOAD
mo.World, mo.Engine, mo.load_world = World, Engine, load_world
mo.SPACE |= {"sh": ((0, .15, .3, .5, .7), 0, .3, 0, False, None), "sh0": ((0, .25, .5, .7, .85, 1), 0, .5, 0, False, None),
             "sot": ((0, .5, 1), 0, 0, mo.FREE, False, "sh sh0 esh"), "esh": ((0, .15, .3, .45, .6), 0, 0, 0, False, None)}
OFF = {"sh": 0, "sh0": 0, "sot": 0, "esh": 0}
PLAIN = mo.OUT
mo.OUT = Path("experiments/improvements/out/ml/shots")

if __name__ == "__main__":
    what = sys.argv[1]
    if what == "check":                                                    # with the shots off this is market_oos.py to the last bit
        w = load_world()
        fit = json.loads((PLAIN / "fit_full_2026_1.json").read_text())["constants"]
        plain = _plain = type("P", (), {})
        e = Engine(w)
        a = e.odds({**fit, **OFF})
        b = json.loads((PLAIN / "odds_free_full.pred").read_text())
        best = mo.OUT
        mo.OUT = PLAIN
        c = {**mo.constants("full", 2026)["constants"], **OFF}
        a = e.odds(c)
        i = [k for k in range(len(e.ids)) if e.season[k] == 2026 and e.y[k] >= 0]
        print("largest difference with every shot constant off:", max(abs(a[k] - np.array(b[e.ids[k]])).max() for k in i))
        g1, g2 = e.goals({**c, "sh": 1e-12}), e.goals(c)
        print("and as the weight goes to nothing:", abs(g1[0] - g2[0]).max(), "; with sh .3 the goals model moves by", abs(e.goals({**c, "sh": .3})[0] - g2[0]).mean().round(4))
    elif what == "fit":
        mo.cmd_fit("full", int(sys.argv[2]), int(sys.argv[3]))
    elif what == "predict":
        mo.cmd_predict(["full"])
    elif what == "scramble":
        mo.cmd_scramble(int(sys.argv[2]), int(sys.argv[3]), "full", 4)
    elif what == "replay":
        w = load_world()
        e = Engine(w, vlag=1, shipped=True)
        keep = e.y >= 0
        ll = lambda p: -np.log(e.odds(p)[np.arange(len(e.y)), np.maximum(e.y, 0)])
        base = ll({**mo.SHIPPED, **OFF})
        grid = [(s, z, t) for s in (0, .15, .3, .5) for z in (0, .5, .85) for t in (0, .5) if s or z]
        L = {g: ll({**mo.SHIPPED, "sh": g[0], "sh0": g[1], "sot": g[2], "esh": 0}) - base for g in grid}
        es = e.league == "eliteserien"
        t = lambda v: v.mean() / (v.std(ddof=1) / len(v) ** .5)
        for g, v in L.items():
            k = keep & (e.season >= 2017)
            late = keep & (e.season >= 2023)
            print(g, f"2017-2026 {v[k].mean():+.5f} (t {t(v[k]):+.1f}) ES {v[k & es].mean():+.5f} OB {v[k & ~es].mean():+.5f} | 2023-2026 {v[late].mean():+.5f} (t {t(v[late]):+.1f}) ES {v[late & es].mean():+.5f} OB {v[late & ~es].mean():+.5f}")
        pick = np.zeros(len(e.y)); chosen = {}
        for T in range(2019, 2027):
            past = keep & (e.season >= 2016) & (e.season < T)
            g = min(L, key=lambda q: L[q][past].sum()); g = g if L[g][past].sum() < 0 else None
            chosen[T] = g
            if g:
                pick[e.season == T] = L[g][e.season == T]
        k = keep & (e.season >= 2019)
        print("weights picked on the seasons before:", chosen); print(f"2019-2026 {pick[k].mean():+.5f} (t {t(pick[k]):+.1f}) ES {pick[k & es].mean():+.5f} (t {t(pick[k & es]):+.1f}) OB {pick[k & ~es].mean():+.5f} (t {t(pick[k & ~es]):+.1f}); "
              + " ".join(f"{T}: {pick[keep & (e.season == T)].mean():+.4f}" for T in range(2019, 2027)))
