"""Rivalry ratings 0-1 for Eliteserien pairs (2026-12-04), used by referee_card_derbies.py and mirrored in
public/app/explore-referees-data.js (RIVALRY; tests/frontend.test.js checks the two agree through
tests/fixtures/expected_cards.json). Sources and scale: see referee_card_derbies.py's docstring."""

N = {"Stabæk": "9918", "Odd": "7988", "Rosenborg": "8422", "Viking": "8478", "Aalesund": "8404", "Sarpsborg": "8509",
     "Start": "9919", "Haugesund": "8512", "Mjøndalen": "6541", "Molde": "9917", "Glimt": "8402", "Kristiansund": "8605",
     "Godset": "8180", "Vålerenga": "8007", "Sandefjord": "8609", "Brann": "8468", "Tromsø": "8608", "Lillestrøm": "8476",
     "HamKam": "8448", "Jerv": "2303", "Fredrikstad": "8417", "KFUM": "2305", "Bryne": "8531"}
RIVALRY = {
    ("Lillestrøm", "Vålerenga"): 1.0,        # "Norway's biggest derby" (Wikipedia, Life in Norway)
    ("Brann", "Viking"): 0.9,                # Vestlandets klassiker: Bergen v Stavanger
    ("Godset", "Mjøndalen"): 0.9,            # Drammen derby, across the river
    ("Molde", "Rosenborg"): 0.85,            # "Marathon of the North"
    ("Glimt", "Tromsø"): 0.85,               # the Arctic derby
    ("Fredrikstad", "Sarpsborg"): 0.85,      # Østfold derby
    ("Start", "Jerv"): 0.8,                  # Sørlandet derby
    ("Molde", "Aalesund"): 0.75,             # Møre derby
    ("Viking", "Haugesund"): 0.7,            # Rogaland
    ("Viking", "Bryne"): 0.7,                # Rogaland (Jæren)
    ("Vålerenga", "KFUM"): 0.6,              # Oslo
    ("Molde", "Kristiansund"): 0.6,          # Møre og Romsdal
    ("Odd", "Sandefjord"): 0.6,              # Telemark / Vestfold neighbours
    ("Aalesund", "Kristiansund"): 0.5,
    ("Haugesund", "Bryne"): 0.5,
    ("Vålerenga", "Stabæk"): 0.5,            # Oslo / Bærum
    ("HamKam", "Lillestrøm"): 0.5,
    ("Rosenborg", "Brann"): 0.5,             # historic big clubs
    ("Rosenborg", "Glimt"): 0.5,             # recent title rivals
    ("Odd", "Godset"): 0.4, ("Sandefjord", "Godset"): 0.4, ("Brann", "Haugesund"): 0.4,
    ("Stabæk", "KFUM"): 0.4, ("Rosenborg", "Vålerenga"): 0.4, ("Molde", "Glimt"): 0.4, ("Rosenborg", "Kristiansund"): 0.4,
    ("Stabæk", "Lillestrøm"): 0.3, ("KFUM", "Lillestrøm"): 0.3, ("Godset", "Vålerenga"): 0.3, ("HamKam", "Vålerenga"): 0.3,
    ("Odd", "Mjøndalen"): 0.3, ("Start", "Odd"): 0.3, ("Rosenborg", "Tromsø"): 0.3,
}
R = {frozenset((N[a], N[b])): v for (a, b), v in RIVALRY.items()}
