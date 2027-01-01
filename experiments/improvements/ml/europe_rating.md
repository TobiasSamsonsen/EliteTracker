# Should matches in UEFA's competitions move a club's rating?

**Why.** The owner, 2026-12-31: "Also check if we should use Uefa leagues for rating changes". Today a Norwegian club's league rating moves on league matches alone. European results are read only by the European odds (worth -0.0097 there, t -4.7, round one).
Never tested: whether they say anything about the club's next *league* matches. Cup ties between two league clubs were tried as rating updates once (213, nothing).

Written before any score. No odds. 415 matches of Norwegian clubs since 2015, so every season has the data and teaches.

## How

Before every European match `europe_state.py` says what to expect (every club in Europe on one scale, known results alone, the club's own European ones too). What the match shows beyond that moves the club's rating:

    Elo:     rating  += share * K * (score - expected score)
    goals:   attack  += share * step * (goals for - expected), defence the same way (xG in it where the match has it)

K and the steps are the league's own; `share` is one number, 0 to 1: 0 is today, 1 counts a European match as much as a league match. It is applied before the next league day; a match in January to March after the winter's pull to the mean.

- **Norway** (`norway`): inside `market_oos.py`'s engine, on v9.1 and on the leak-free model. Share of 0, 0.1, 0.25, 0.5, 1, the best on all seasons before (from 2016). **Main number:** Eliteserien 2019-2026. Beside it 2023-2026, 2025-2026, the matches with a club that played in Europe in the year before, Elo alone, goals alone, and each share fixed.
- **Abroad** (`abroad`), for the numbers Norway lacks: the same question in every other league on file, about 100,000 matches. Each league's filter (`europe_state.home`) gets its clubs' European matches as observations, their noise divided by the share (0, 0.25, 0.5, 1, 2). The share picked on the seasons before, 2018/19 on; the step from strengths to odds fitted for each share on the seasons before.

## Rules

- **Goes on** if below 0 in Eliteserien 2019-2026 on both baselines and on 2025-2026 alone. Then every constant is refitted with it, nested and averaged over the starts as in `plain.md`.
- **Worth proposing** if the full refit is below 0 too. The strict bar (|t| 2) is reported beside it. What abroad says is evidence for or against, not the decision.
- **Checks:** a share of 0 is `market_oos.py` to the last bit. Noise in the European scores from a day on changes no odds up to that day. If something goes on: the surprises dealt to random European matches of the same year, 200 times.
- **Known weakness:** the constants of `europe_state.py` were chosen on European matches to 2024/25. They set what was expected of a European match, never what followed in the league.

## A fault in the part abroad (found in its first scores)

The first run picked a share of 0 in every season; fixed shares gave +0.0001 to +0.0033 with a club from Europe, and +0.0008 to +0.0045 (t +12) in matches where *neither* club had been there. A European result cannot say anything about those: the fault was mine.
A European match was read as news of the club's absolute strength. In these filters the whole league then moves along, and promoted clubs, which come in at a fixed height, are put wrong. How strong the league is belongs to `run`'s own level.
Fixed: the match is read as news of the club *against the mean of its league that season*. Nothing else is changed. The matches of neither club should then come out near 0; if they do not, the part abroad is not used. In Norway's engine only the club itself moves, so that part stands.

Second run, against the league's mean: with a club from Europe -0.0003 at a share of 0.25 (t -4.6) and -0.0004 at 0.5 (t -3.1), but neither club +0.0002 (t +3.4) and +0.0004 (t +4.1). Not near 0, so by the line above it is not used as it stands: every other club of the league is still moved a little by each European match.
Third and last form: **only the club itself moves**, by the same gain, and the filter's doubts stay as they were. That is what Norway's engine does. Same rule for the matches of neither club. All three runs are reported.

Third run: with a club from Europe -0.0010 at a share of 0.5 (t -6.9), picked -0.0009 (t -3.1), better in 34 and 30 of 48 leagues; neither club still +0.0003 (t +3.5). Two questions before it is believed, asked after these scores:
1. **The curve.** The step from strengths to odds is refitted for each share and moves every match. With the curve of a share of 0 kept, the matches of neither club should be near 0.
2. **Which result it was.** The same with the surprises of a calendar year dealt to random club matches in Europe that year (six deals): the general push of clubs in Europe stays, the news in the result goes. What is left of the gain is the push.
