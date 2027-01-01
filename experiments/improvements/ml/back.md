# Time since injury when on the pitch: the protocol (31 December 2026, written before any score)

The owner: "Time since injury when on pitch?" Injuries were called untestable in `gaps.md`; that was too quick. No source on file dates them (fotmob's list was found filled in afterwards, "elo-v4"), but line-ups with benches do show it.

**A comeback:** a regular (started at least half of his last 10 matches in the squad, 5 at least) who was in neither the eleven nor on the bench for 3 club matches or more in a row and 21 days or more (400 at most), and is then in the squad of the same club
again without having been in another club's in between. It is mostly injuries, with some long suspensions, quarrels, leave and national-team tournaments. How well it fits real injury reports is checked on `data/squads.json`.
Time since: his starts since coming back (first, second and third, fourth to sixth, seventh to eleventh) and days (fading, half-life 21).

## Questions

**1. The player himself** (Eliteserien 2021-2026: fotmob rating, minutes, VAEP and xT per 90 when starting). Against his own other starts, the side's level in that match taken out (player and side-match effects), standard errors by player. Also his three starts
before he went out, and by length (3-7 matches missed; 8 or more).
**2. The side:** goals and xG against the model's expectation per starter in each stage, 2020-2024, each league-season's level and slope out; alone, and with the load metric and the number of regulars still out beside it.
A returning regular makes the side better than its rating, which was formed without him, and rust makes it worse: only question 1 tells them apart.
**3. The odds** on N (and v9.1), U, L, R and S as in `gaps.md`. Features, side against side: starters in each of the four stages, the fading sum, the fading sum for 8 or more matches missed, comebacks only on the bench, regulars still out.
Two sets, "time since return" and "the load metric and time since return", each with a ridge (3 %) and LightGBM (60). The lowest log loss on 2020-2024 is scored once on 2025-2026, and beside it the load metric alone with the same learner: does it add?
A gain is one if its 95 % interval is below 0 there. Those two seasons were opened for other sets before, not for this one.

Leaks: noise for every line-up after a day must change nothing up to it, a planted leak must be caught, made-up results must give no gain. The eleven is known about an hour before kick-off. No odds are read.

## Checks before any score

11,834 comebacks in 34,534 matches (May 2021 on), 368 with a start in Eliteserien; half were out for 28 to 96 days and 3 to 8 matches. Against fotmob's injury reports of 12 December 2026: 12 of the 15 regulars reported hurt were out by this definition, and 8 of the 207
who were not. Noise for every line-up after a day changed nothing up to it, a planted leak was caught. Made-up results: no gain on any model (Norway's ridge loses 0.002, too few matches for it); the same comebacks put at other starts of the same players: no stage beyond t 1.9.

## The choices, written before 2025 and 2026 are scored for this

Lowest log loss on 2020-2024: **N** time since return, ridge (-0.0001, t -0.2); **U** the same (-0.0004, t -1.0); **L** load and return, ridge (-0.0003, t -2.3); **R** the same (-0.0009, t -4.9); **S** the same (-0.0008, t -4.5). Added to the load metric it gave
-0.0006 to +0.0004, none past t 1.7: about 0 is expected.
Question 2's two stages that stand out of 16 must show again on 2025-2026 to count: UEFA, a starter on his first start back, -0.19 goals (t -2.7); Norway, seventh to eleventh start, +0.16 (t +3.2), which nobody would have guessed.
Thought of after question 1: the first start back is 7 minutes shorter, and a short match alone lowers fotmob's rating, so the rating is also read with the minutes held equal.

## Results

In `PROJECT_STATUS.md`, "Time since injury when on the pitch". In short: on his first start back a player gets 7 minutes less (t -9.7) and for those he plays is about as good as before; nothing is added to the load metric on any model; UEFA's sides look weaker with a man on
his first start back (-0.19, then -0.10 goals), not certain.
