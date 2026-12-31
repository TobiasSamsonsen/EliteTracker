# Seven ideas nobody had tested: the protocol (31 December 2026, written before any score)

The owner asked for features not tested yet and then: "Test all". Checked against the 2,436 names of `features.py`, the log and `gaps.md` first. Each is a family; side against side unless it says otherwise; everything is known at kick-off (the eleven an hour before).

1. **Who came and who went** (all models). How good every club was at the time, on the unified rating's scale, follows its players: the eleven's level at the clubs it has played for against the club's own; new men (180 days or less), from how good a club, and
   those with no club on file; the share of last year's starts by men who are gone (at another club, or unseen for 120 days), and to how good a club; new and gone again early in the season.
2. **Flanks** (Norway, Eliteserien 2021 on). Where a side's threat (xT by its players' places, xG by where shots are from) comes from, left, middle and right, against where the other side lets it in, as shares so that strength stays out; how one-sided a side is; a usual
   back missing on the side the other attacks.
3. **Out of position** (all). Men with 10 starts or more: outfielders in defence who hardly ever are, defenders further up, the share of the eleven in another line than usual, men on the other side of the pitch than usual.
4. **Takers missing** (Norway, Eliteserien). The share of the club's penalties, of its set-piece xG and of its free kicks by men who are not in the eleven.
5. **Age** (all): the eleven's mean, how many are 32 or more, 21 or less, old legs on 3 days' rest or less, in a crowded fortnight, late in the season. Height came with it, so also the mean and the five tallest. Birth dates from the open `transfermarkt-datasets` (CC0): 78 % of
   Eliteserien's starters, 84 % abroad.
6. **National teams** (all). The first match after a break for them (seen in the calendars of the ten biggest leagues) for the favourite; men who have been at a national-team tournament before, and those after a break; men who were at one in the last 60 days.
   Who was called up for an ordinary break is on no free source found, so it is a stand-in.
7. **Missing, known days ahead** (all): regulars who were not in the squad for the club's last match, and for the last three. Fotmob's injury reports are saved only since 12 December 2026, so they cannot be tested. How much of today's absences this knows, and what it
   gives against knowing today's squad.

## Questions, on N (and v9.1), U, L, R and S as in `gaps.md`

**A.** Does a family explain what the model missed, results alone, 2020-2024? Shuffled within league and season, Holm over the families of a model.
**B.** Odds: each family and all together, ridge (3 %) and LightGBM (60), 2020-2024. The lowest log loss of a model is scored once on 2025-2026, and so is every family with Holm below 0.05 in A, with its own better learner. A gain is one if its 95 % interval is below 0 there.
For L, R and S the same beside the load metric: does it add?
Leaks: noise for every squad, place, shot and level after a day must change nothing up to it, and a planted leak must be caught; made-up results must give no gain. No odds are read. 2025-2026 was opened before for other sets, not for these.

## Checks before any score

30,445 matches with both squads known to the features, 3,287 of them right after a national-team break (4 a year). Players matched to the open dataset by the matches both list them in; where a unique name could check it, it named the same man for 99.1 %, and fotmob's ages agree within a
year for 99.1 %. Tournaments: World Cups 2022 and 2026 from PitchAPI (`fetch_world_cups.py`), from 2024 the others from the dataset; Euro 2021 is missing. Noise for every squad, place, shot and level after a day changed nothing up to it, a planted leak was caught. A first build had the
tournaments in the wrong order, so nobody had been at one; found because the columns were empty, before any score. Made-up results: no family below Holm 0.05 and no gain on any model.

## What is scored on 2025-2026, written before it is

By the rule above, from 2020-2024 (the first of each is the model's lowest log loss, the others the families with Holm below 0.05, each with its better learner):
- **N:** age, LightGBM (-0.0003, t -1.0). No family stands out (Holm 1.00 for all seven). **U:** national teams, LightGBM (-0.0001, t -0.6; Holm 0.12). Both: about 0 is expected.
- **L:** missing days ahead, ridge (-0.0001, t -1.7); who came and went, LightGBM (+0.0000); age, LightGBM (-0.0001); national teams, ridge (-0.0001, t -1.7).
- **R:** all of them, ridge (-0.0010, t -5.1); who came and went, LightGBM (-0.0005, t -3.2); out of position, LightGBM (-0.0002); age, LightGBM (-0.0003); national teams, ridge (-0.0004, t -5.4); missing days ahead, LightGBM (-0.0004).
- **S:** all of them, ridge (-0.0008, t -4.3); who came and went, ridge (-0.0002); out of position, LightGBM (0.0000); age, LightGBM (-0.0001); national teams, ridge (-0.0003, t -4.9); missing days ahead, ridge (-0.0003, t -2.9).
Sixteen of the eighteen are R's, S's and L's; with that many, one 95 % interval below 0 by chance is to be expected, so R and S (the same matches) must agree for a family to count there.

## Thought of after 2025-2026 were opened, so a lead and no proof

Taken apart (`seven.py after`), two numbers point the same way in both periods: the share of last year's starts by men who are gone, early in the season (other leagues t -3.5 and -3.2, unified rating -4.1 and -4.4, Norway -2.2 and -1.1), and in UEFA's competitions men who have been at a
tournament, after a break (t +2.5 and +2.5). Each is now priced alone, one number with the ridge, on both periods, and the first by how far the season is. Only seasons to come can confirm them.

## Results

In `PROJECT_STATUS.md`, "Seven ideas nobody had tested". In short: nothing for Norway or UEFA. National teams (in fact: men good enough to have been at a tournament) hold in the other leagues (-0.0004, t -2.3) and on the unified rating (-0.0006, t -2.2), and nearly with its leagues put right
(-0.0004, t -1.7). Losing men costs goals early in the season, too little to price. The two leads priced alone gave nothing certain on 2025-2026.
