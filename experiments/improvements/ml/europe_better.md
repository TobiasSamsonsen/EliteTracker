# Better ratings of Europe's leagues, and what they give the European odds

**Why.** The owner, 2027-01-01, on the findings from abroad that are in no model ("every statistic", xT): "Check it. Do we not get more accurate ratings of the European leagues that we do not publish gets more accurate odds?" The statistics were tried as corrections on
top of odds (`europe.md`), never inside the rating of every club. And recent play, the plain term that went into v10.0's odds (`v10.md`, "Shot form"), was never tried on the European odds.

Written before any score of either. No bookmaker's odds are read. 2025-2026 has been scored for other forms of the same statistics, so this is a check of the form and no clean test. Code: `europe_better.py`.

## A. The statistics inside the ratings

**How.** The leagues' own filter as released in v10.0 (`europe_home_2.json`, "home"). A match moves two clubs by its margin, a quarter goals and three quarters xG. Now parts of the xG are replaced by other counts, in goals: the count times the league's xG per count over its
matches before that day (half-life 120 matches, from 20 on). Counts: xT, touches in the box, shots, on target, big chances, shots inside the box, passes in the other half, corners. A match without a count keeps its xG for that part. Statistics are on file from 2021, for 27 leagues.

- **Reference:** the same filter, how much xG counts (`xg`) and how noisy a result is (`r`, `r_xg`) chosen again on league matches 2022-2024 without any other count, so that the gain is not theirs.
- **Candidate:** those and a share for each count (0, .1, .2, .3, .5; together at most 1), by coordinate descent on the same matches, from the reference.
- **Loss:** log loss of win, draw and loss in the next league match; the five numbers that make chances of a gap are fitted for each season on 2021 and the seasons after it before that one.
- **Main number:** candidate less reference on 2025-2026, the 27 leagues, scored once. Each count alone at its best share is printed beside it and decides nothing.
- **Better ratings** if the interval over match days is below 0.

## B. Do better ratings of the leagues give better European odds?

Both sets of ratings through `europe_state.run` with its constants as they are, and then the page's whole model (`europe_level.py`'s, line-ups and first legs out, as `europe_strengths.py` has it). European matches 2022-2024 and 2025-2026, competitions proper and qualifying apart.
Also with the same shares in the European matches' own xG, where they have the statistics (the competitions proper).

- **Goes to the owner as a change of the odds** if the page's model is better with them over 2022-2026 and in both halves. A gain under 0.003 cannot be told from noise on some 4,000 matches, and is said to be so.
- The page's model has the leagues' old constants today. v10.0's are tried in it beside them: the first step from the one to the other.

## C. Recent play on the European odds

Box share's formula (`plain_box.forms`), half-life 3, on shots and on touches in the box, from league matches alone. A club's number is taken against what its own rating in its league usually goes with (f - b * rating), so that a side which always has the ball in a weak league gets nothing for it. The coefficient is
taught by the 27 leagues' matches from 2021 to before each season, never by a European match, and counts 0.8 (`beta`, what a lead at home is worth in Europe). A club without the count is as usual: 0. So is one whose last league match is more than 60 days back, as in v10.0 (written before any score of C).

- **Main numbers:** shots and touches in the box, each whole, on the page's model, European matches 2022-2026. Two tries: the stricter bar is t -2.24.
- **Goes to the owner** if below 0 over all and in both halves. Half and one and a half, half-lives of 2, 5 and 8, and line-ups and first legs in the model, are printed and not chosen from.

## Checks

With every share at 0 the filter is v10.0's to the last bit. Noise in every result and count from 2025's first day on changes no rating and no term up to that day; a match's own count put in before it must change them. Made-up counts (dealt to other matches of the league and season) must not gain.

## Results

In `PROJECT_STATUS.md`, "Better ratings of Europe's leagues". In short: A yes, touches in the box for half of the xG, -0.0018 (t -3.8) on 2025-2026; B the touches give the European odds nothing (+0.0003), v10.0's league ratings in place of the old ones -0.0013 (t -1.2), below 0 in both halves; C no (+0.0002 and +0.0013).

Changed on the way: `r`'s grid went to 2.9 and the reference stood at its end, so 3.5 and 4.2 were added before the candidate was searched for. `live` (section 4 of the log) was thought of after B's scores.

# The release: one rating, odds that keep themselves up to date, and qualifying (2027-01-01)

The owner: "Go ahead. Also, more accurate League ratings gives us a more accurate rating of all the teams. So include that." Written before the scores below.

**R1. The leagues that have only results.** The candidate trusts a result less where there is no xG (2.9, v10.0: 2) and more where there is (2.9 x 0.3 = 0.87, v10.0: 1.0). Both numbers were chosen on the 27 leagues, whose matches from 2021 have xG. So: the 21 other leagues (Norway's apart), 2022-2024, with 2, 2.4, 2.9 and 3.5
for a result alone and 0.87 for one with xG; the best is used, if it is not worse on 2025-2026. The 27 leagues are then scored again with what is used: they must not lose more than 0.0002 on 2025-2026.

**R2. What the odds must be made of.** On the final ratings (touches in UEFA's own matches too), the page's model walked forward over European matches 2022-2026: with everything, and without each of dominance, squad value, form in Europe, turf and tempo. A part is left out if its absence is not worse over all (at or below +0.0002) and at most
+0.001 worse in either half: fewer parts to keep up to date. Those left out are left out together and that is scored too; if the whole is more than 0.0005 worse, the least harmful stays out alone. Turf is the owner's wish and stays. Tempo is judged on the goals as well (squared error of the match's goals), since the page shows expected goals.

**R3. Qualifying.** The trees again on the new odds, with what the site has days ahead (no line-ups, the first leg's result in second legs), each season taught by the ones before, qualifying only, 35 % of the trees: XGBoost alone (small enough to be read by the site's own code) and averaged with extra trees, as chosen before. Used if below 0
on 2018-2024 and on 2025-2026 (both seen before). XGBoost alone is used unless the two together are better by more than 0.001 over all.

### Results of R1-R3 (2027-01-01)

**R1.** The 21 leagues without xG, a result's weight 2.9 against 2: +0.0033 (t +6.8) on 2022-2024, +0.0025 (t +6.5) on 2025-2026 (2.4: +0.0015, +0.0011; 3.5: +0.0051, +0.0039). The 27 with it, 2 against 2.9: +0.00025 and 0.00000. Used: 2
alone, 0.87 (2 x 0.435) beside xG.

**R2.** On the final ratings 0.9358 over 2022-2026 (the page 0.9371). Left out: dominance +0.0011 (t +1.3), the squad's price +0.0028 (t +2.6), form in Europe -0.0003 (t -0.9), turf +0.0005, pace +0.0007 (goals' squared error
+0.0616, t +5.3). Used: all but form in Europe. From the site's own files and code 0.9355.

**R3.** `europe_qualifying.py`. First on R2's odds: XGBoost -0.0053 (t -4.2) on 2018-2024, -0.0058 (t -2.7) on 2025-2026; with extra trees -0.0053 and -0.0061, over all 0.0001 better, so XGBoost alone.

**After the protocol.** A lead from the first leg in the odds themselves: -0.0009 (t -2.3) over all 7,085 matches, kept; one number for qualifying and knockouts apart no better (-0.0008). On top of it the trees give -0.0051 (t -4.1)
and -0.0047 (t -2.2). A squad's last known price where there is none (400 or 800 days): 0.0000 and +0.0003 on 2018-2024, +0.0011 and +0.0012 (t +2.0) on 2025-2026, not used.

# R4. The squads' prices (2027-01-01)

The owner: "viking market values were updated a few weeks ago". True: `data/market_values.json` has Viking at 69.8 million euros on 31 December 2026. The odds read another source, the open dataset, whose last prices are from June 2026 and which has too few of Viking's players;
that Viking had no market price was wrong. Written before the scores below.

**R4a. Prices that stand still.** Every European match again with each player's price as it was on 1 July before the season (`fetch_europe_values.py --june`), squads as now, walked forward like the page's odds. Against prices of the day: all matches, the proper ones, and the proper ones from January on, 2018-2024 and 2025 (the last season with both).
Fresh prices are worth having if they are better on the proper matches from January on over 2018-2025.

**R4b. From a squad's total to the model's measure** (the log of the mean price of the 18 dearest). In the dataset: log total less that log mean, per club and season, its median and spread. Usable if the spread is below 0.15 (the prices beyond a club's strength spread 0.73).

**R4c. Is it fair to renew some clubs only?** The mean change in the measure from July to January over the clubs of the league phases, and over clubs from leagues that run by the calendar year. If fresh prices drift, a renewed club gains on the others for no reason, and the drift is taken off.

**Used from 1 January 2027 on, never for a match before**: for the Norwegian clubs in the league phases, if R4b holds. A club without a price gets one; a club with June's gets the new one if R4a says fresh is better.

### Results of R4 (2027-01-01)

**R4a.** July's prices with the weights taught on fresh ones (as the site has it this season), against fresh: all +0.0001 (t +0.4, 6,333), proper -0.0003 (t -0.5, 3,255), proper from January on +0.0004 (t +0.4, 999; 2018-2024 +0.0006, 2025 -0.0002), Norwegian clubs +0.0081 (t +1.2, 120). Better fresh by the rule, but by no more than noise. No prices at
all: +0.0011 (t +1.1) and, from January on, +0.0028 (t +1.0).

**R4b.** 580 squads, 2017-2025: median 2.961, spread 0.040 (under 150 million euros 2.973 and 0.046). Holds; 2.97 is used.

**R4c.** From July to a club's first match after New Year +0.087 (465 clubs, spread 0.161), above 0 in every season. Taken off.

**Used:** Viking, Bodø/Glimt, Brann and Lillestrøm.
