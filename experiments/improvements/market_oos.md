# The model against the bookmakers, out of sample: the protocol

Written and committed on 31 December 2026, before any number below was computed. `market_oos.py` runs it.

**Why.** Every comparison with a bookmaker so far (PROJECT_STATUS.md, "Bookmaker benchmark", "Past Norsk Tipping odds", the model
view) replays today's model over seasons its constants were fitted on, so it flatters the model by an unknown amount. Two terms
were even fitted to the closing odds they are then compared with: the table stakes (v8.1) and the starting XIs (v9.0).

**Question.** Had the model been built each winter from what was known then, how would its odds have done against the bookmaker's?

## Arms

| arm | constants | what it is for |
|---|---|---|
| **full** (the test) | every constant of v9.1 refitted before each season S on results of seasons before S | the answer |
| core | the same, on Elo + goals model + xG only, no later additions | how much could come from terms *chosen* with hindsight |
| shipped | v9.1 as it is | the flattering number, for the difference |
| published | the code and data as committed before each kick-off, August-December 2026 | no hindsight of any kind, few matches |

## Rules against leakage

1. Constants for season S are fitted in a data set that physically holds nothing from season S on. Log loss on results, both
   divisions, from 2016 (2015 warms up). Starting values are textbook or neutral ones, never the shipped ones; two starts, the better past loss wins.
2. Every added term has an "off" value, where it starts. Leaving it costs 1 in summed log loss (AIC), so a term is in only if past seasons ask for it.
3. A day's matches are all priced before any of that day's results is learnt from.
4. No odds: `fit` and `predict` cannot open a file with "odds" in its name. Stakes and line-up weights are fitted to results.
5. The era switch at 2022 is hindsight: replaced by one step for matches with xG and one for those without. The role means of the
   line-up term (2026's in the shipped model) are taken from earlier seasons.
6. Squad values are read one season later than the model does (S-2 for season S), since a past page's date cannot be proved. S-1 is a side check.
7. **Scramble test:** for random days, every result, xG, xT, red card, line-up and squad value from that day on is replaced by noise; the
   day's odds must be bit-identical. The fit of a season likewise. A planted leak must be caught, or the test proves nothing.
8. Predictions are written and hashed before the scoring step, which alone reads odds.

## What is scored

- **Primary:** arm full, line-ups in (the close has seen them too), against the closing odds (Pinnacle, else the market average; margin out by the
  power method, the hardest of the three on us), Eliteserien 2021-2026, mean log loss difference. 95 % interval from 10,000 bootstrap draws of match days.
- **Verdict:** *behind* if the interval is above 0, *ahead* if below 0, *level* only if it lies inside +-0.005 (about 5 % of what the
  close knows beyond base rates), otherwise *not settled*.
- Secondary, reported whatever they say: Eliteserien 2018-2026; Norsk Tipping, Eliteserien and OBOS-ligaen 2023-2026; without line-ups;
  Brier and RPS; by season; the other two ways to take the margin out; arms core, shipped, published.
- **Does it know something the bookmaker does not?** A geometric mix of model and close, its weight picked on earlier test seasons only, against the close alone.
- **Bets:** one unit on the best edge of 3 % or more (the rule used before any was tuned) at the real prices, and the site's 6 % (tuned on these seasons, so flattered).

## Known limits, stated in advance

The list of candidate terms itself comes from work on all these seasons; core bounds that. xG and xT are the providers' numbers of today.
A difference under about 0.008 cannot be seen in 1,440 matches.

## Outcome (added after the scoring)

Behind: +0.0126 [+0.0038, +0.0210]. Numbers and what follows from them: PROJECT_STATUS.md, "The bookmakers, without leakage". Kept to the protocol, with
two additions: the closing odds of the last 64 matches of 2026 were fetched before scoring, and the other ways to fit (`strict`, `es`, `late`, `average`) were tried after the primary
result was known. In order: `identity`, `fit full 2018 2027`, `fit core 2018 2026`, `fit full 2018 2026 1`, `fit strict|es|late 2021 2026`,
`predict full core full-lag1 hindsight strict es late average`, `scramble 2021 2026`, `market_oos_published.py FOLDER`, `market_oos_score.py`, `export` (the file the model page reads): about five minutes in all.
