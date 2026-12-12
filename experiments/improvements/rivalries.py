"""Rivalry ratings 0-1 for Eliteserien pairs (2026-12-04), used by referee_card_derbies.py and mirrored in
public/app/explore-referees-data.js (RIVALRY; tests/frontend.test.js checks the two agree through
tests/fixtures/expected_cards.json). Sources and scale: see referee_card_derbies.py's docstring."""

N = {"Stabæk": "9918", "Odd": "7988", "Rosenborg": "8422", "Viking": "8478", "Aalesund": "8404", "Sarpsborg": "8509",
     "Start": "9919", "Haugesund": "8512", "Mjøndalen": "6541", "Molde": "9917", "Glimt": "8402", "Kristiansund": "8605",
     "Godset": "8180", "Vålerenga": "8007", "Sandefjord": "8609", "Brann": "8468", "Tromsø": "8608", "Lillestrøm": "8476",
     "HamKam": "8448", "Jerv": "2303", "Fredrikstad": "8417", "KFUM": "2305", "Bryne": "8531", "Sandnes Ulf": "8133"}
RIVALRY = {
    # Derbies (geography)
    ("Lillestrøm", "Vålerenga"): 1.0,        # "Norway's biggest derby" (Wikipedia, Life in Norway)
    ("Godset", "Mjøndalen"): 0.9,            # Drammen derby, across the river
    ("Glimt", "Tromsø"): 0.85,               # the Arctic derby
    ("Fredrikstad", "Sarpsborg"): 0.85,      # Østfold derby
    ("Start", "Jerv"): 0.8,                  # Sørlandet derby
    ("Viking", "Sandnes Ulf"): 0.8,          # Stavanger / Sandnes (owner, 2026-12-12)
    ("Molde", "Aalesund"): 0.75,             # Møre derby
    ("Viking", "Haugesund"): 0.7,            # Rogaland; Haugesund's main rival (Wikipedia)
    ("Viking", "Bryne"): 0.7,                # Rogaland (Jæren); Bryne's "erkerival" (Wikipedia)
    ("Vålerenga", "KFUM"): 0.6,              # Oslo
    ("Molde", "Kristiansund"): 0.6,          # Møre og Romsdal
    ("Aalesund", "Kristiansund"): 0.5,       # Møre og Romsdal
    ("Vålerenga", "Stabæk"): 0.5,            # Oslo / Bærum
    # Rivalries (a lasting sporting reason; the bar is high)
    ("Brann", "Viking"): 0.9,                # Vestlandets klassiker: Bergen v Stavanger
    ("Molde", "Rosenborg"): 0.85,            # "Marathon of the North"
    ("Viking", "Glimt"): 0.5,                # the 2025 title race, 71 v 70 (owner)
    ("Rosenborg", "Brann"): 0.5,             # historic big clubs (owner)
    ("Rosenborg", "Vålerenga"): 0.4,         # Trondheim v the capital (owner)
    ("Molde", "Glimt"): 0.4,                 # title races 2019-2022
    ("Brann", "Haugesund"): 0.4,             # "a lesser rival" of Haugesund's (Wikipedia)
}
# Removed 2026-12-12 (owner): Rosenborg-Glimt (never a title race together), and the pairs no source names as a
# derby or rivalry: Odd-Sandefjord, Bryne-Haugesund, HamKam-Lillestrøm, Rosenborg-Kristiansund, Rosenborg-Tromsø,
# Odd-Godset, Sandefjord-Godset, Stabæk-KFUM, Stabæk-Lillestrøm, KFUM-Lillestrøm, Godset-Vålerenga,
# HamKam-Vålerenga, Odd-Mjøndalen, Start-Odd.
R = {frozenset((N[a], N[b])): v for (a, b), v in RIVALRY.items()}
# The published files carry public slugs (public_ids.TEAM_SLUGS) since December 2026: key by those too.
from elitetracker.public_ids import TEAM_SLUGS as _SLUGS
R.update({frozenset(_SLUGS[i] for i in k): v for k, v in list(R.items())})
