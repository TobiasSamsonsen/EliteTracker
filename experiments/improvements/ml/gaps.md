# What the feature sets left out: the protocol (31 December 2026, written before any score)

The owner: "investigate if there are others to check. Team specific ones? Are some teams better in the rain? Do some teams cope better with higher load? A load metric? Etc.", as examples of what was
missed, and on every model: Norway's, UEFA's competitions, the other leagues, and the unified rating.

**What the 2,436 + 858 + 1,277 features have in common:** a condition means the same for every club. Gaps found by going through them:

1. **A club's own answer to a condition.** Tried before only for absences and the home edge (both no).
2. **Weather in Norway.** Not on file until now (`fetch_norway_weather.py`). In Europe only its average effect was tested.
3. **A load metric.** There were matches in 7/14/30 days and the eleven's minutes in 7/14/28. New: how much lately (half-life 5 days) against what a player is used to (28 days), for the club and for the eleven,
   with European matches in; the share of the eleven on its third start in eight days; the share without a start in three weeks.
4. **Conditions that meet a style:** rain and wind with passing or long-ball sides, load with pressing, with the plastic pitch, with the favourite. What weather a visitor is used to.

Not testable, no data: age (PitchAPI has no birth dates), injuries (wrong: line-ups with benches show them, `back.md`), call-ups, players' travel with national teams, training, the state of the pitch.

## Models (each on its own misses, walk-forward)

- **N** Norway: the leak-free model 2017-2026; the odds test also on v9.1. **U** UEFA: round five's walk-forward odds, 2018/19 on.
- **L** the other leagues: the ridge on goals, xG, form and rest, now for every league match from 2018. **R** the unified rating (`europe_state.py`): every match, league and Europe, from 2018, its gap turned into odds by the seasons before.

## Questions

**1. On average:** does a new family explain what the model missed? Shuffled within league and season, Holm over the new families of each model.
**2. Do clubs differ?** For each condition a slope for every club with 20 matches or more, in the club's misses, own level and the condition's average effect taken out. The spread of the slopes against 2,000 shuffles (1,000 for L and R; Holm over the conditions), also
with a slope for every club-season. Given as the true spread between clubs in goals per standard deviation of the condition, with its 95 % upper bound, so that "nothing found" says how much could be hiding.
**3. Does it price matches?** A club's slopes from its earlier matches alone, shrunk as if 100 average matches came first, with and without a half-life of 60 matches, times today's condition. Sets: load, weather, clubs' own answers, everything new. Learners: ridge
explaining 3 % and LightGBM with 60 trees. The lowest log loss on the seasons to 2024 is scored once on 2025 and 2026. A gain is called one if its 95 % interval over match days is below 0 there.

Leaks: noise in place of every result from a day on must change nothing up to that day; a planted leak must be caught; made-up results must give no gain. The weather is what it was, not what was forecast, so
its use before kick-off is flattered a little. No odds are read.

## Added after the development seasons of U, L and R, before 2025 and 2026

Load gained on the unified rating (-0.0011, t -6.3) and not on the league ridge, and clubs seemed to differ in how they do as underdogs. Both could be a league whose distances the baseline has wrong, not load and not clubs. So:
**S**, the unified rating with each league's own level and slope put right first (learnt on earlier seasons, held to 0 as by 300 matches), and question 2 again with each league's own level, slope and average effect taken out (`differ MODEL league`).
Two parts of load apart: the club's matches, and the eleven's own starts. S is scored on 2025 and 2026 beside R with R's choice.

## The load metric, and the choices for U, L, R and S, written before 2025 and 2026 are scored

On 2020-2024 load is two things that pull opposite ways. How often the eleven has been starting over the last month or so ("used to", half-life 28 days) is good for a side: t 9 (L) and 12 (S). What it has done in the last days, that being equal,
is bad, but weakly (t -1.9 and -2.8; about 0 on results alone). A European match in the four days before is bad by itself (t -3.3 to -3.9, about 0.1 goals). So **the load metric** is four numbers, side against side: used to, lately, the share of the
eleven without a start in three weeks, after Europe.

Lowest log loss to 2024, now scored once on 2025 and 2026:
- **U:** the load metric, ridge (+0.0003: nothing helped, so 0 or worse is expected).
- **L:** the load metric, ridge (-0.0003, t -2.7).
- **R:** load, LightGBM (-0.0011, t -6.3).
- **S:** the eleven's load, ridge (-0.0007, t -4.8). Beside it R's choice and the load metric with a ridge (-0.0007, t -4.4).
- **N** waits for the weather; its choice is made by the same rule before its last seasons are opened.

## The rating told who played (written before its score)

The unified rating moves by a result as if every eleven were the usual one. `unified_lineups.py` gives its league filter the load metric's `used to` and `after Europe` before each result, in the expected gap, so that a weakened side's defeat counts for less. The two weights are
fitted on 2020-2022 (what they explain of the misses there) and nothing else. Scored on 2023-2026, leagues and UEFA: told in the forecast only, in the update only, and in both. The question is "both" against "forecast only": does the rating itself get better?

## The choice for N, written before 2025 and 2026 are scored

**Weather, ridge**: the lowest log loss on 2020-2024 on the leak-free model (-0.0002, t -0.2), which is nothing. No family stands out (weather the nearest, Holm 0.51) and clubs differ in none of 35 conditions (Holm 1.00). Expected: about 0. The load metric is
scored beside it because the other models chose it.

## Results

In `PROJECT_STATUS.md`, "Clubs' own answers, a load metric and the weather, on four models". In short: load helps the unified rating (-0.0019, t -6.7; -0.0013, t -4.0 with the leagues put right), as a measure of who is playing more than of
tiredness; just short in the other leagues; nothing for Norway or UEFA. Clubs do not differ in rain or load by more than chance. They do against stronger and weaker sides, too loosely to price.
