# PitchAPI UI audit and plan (2026-12-12)

Scope: what `feat/pitchapi-ui` added: the match page (Overview play style and momentum, Odds referee
card, Lineups, Stats), the team page (play style, key players), Compare (play style) and
Explore → Players with its season pop-up. Reviewed in Chrome at 390 px and at desktop width, on
HamKam 3–3 Sandefjord (2026, round 29).

## The diagnosis in one line

The new UI shows **what the data has**, not **what a fan wants to know**. Each card is a column of
numbers with jargon labels (PPDA, xT, VAEP, m/s, "/90", percentile). It never says what the numbers
mean, so the reader has to do the reading. On top of that, the same thing is shown two or three times.

## Principles for every fix

1. **Lead with the verdict, then the proof.** Each card opens with one plain sentence or a big label
   ("HamKam pressed high; Sandefjord sat deep"), and the chart backs it up. Numbers come second.
2. **Words over acronyms.** No PPDA, xT, VAEP, m/s or "/90" in a label. Use a plain name
   ("Pressing", "Danger created", "Player impact") and keep the technical name in a tooltip or an
   "i" sheet. xG is the one exception, since it is mainstream (still "xG (chance quality)" the first
   time).
3. **Show ranks as words or positions, not `#13` pills.** "High", "Average" or "Low" on a 3-tone
   scale, or "3rd of 16". A pill reading `#13` beside `13.9 PPDA` is two numbers that mean nothing.
4. **One home per fact.** Expected cards, ratings and player stats each get one place, plus links.
5. **Glanceable at phone width.** Every card shows its point in the first 200 px. Long lists fold
   ("Show all 22").
6. **Colour means one thing.** Team colours are for teams. Rating colours are a single scale, and it
   must not reuse the team colours.
7. Terse copy ([[terse-page-copy]]): one short line per card, with the detail behind a tap.

## Findings and fixes, by surface

### 1. Play style (match Overview, team Overview, Compare): top priority

Problems
- The six axes are model terms: Press (PPDA), Field tilt (Banedominans), Directness (m/s), Threat
  (xT), Box entries (Inn i boks), High turnovers (Høye brudd). A fan can't read "13.9 PPDA #13" or
  "2.26 m/s".
- Inverted axes: lower PPDA means more pressing, but the bar and value don't say which way is good.
- The radar is about 120 px across, with 9 px labels. The shapes overlap and you can't tell which
  team does what.
- The bars below repeat the radar, and the ranks then repeat the bars. That's three encodings of one
  fact.
- On the team page it's the **first** card, above position, next match and form, so the most
  technical thing greets the casual visitor.
- The same card appears on Compare, with the same issues.

Fix
- Replace the card with **"How they play"**: 3–4 plain **style tags** per team, chosen from the
  axes where the team is in the league's top or bottom third:
  - Press: "Presses high" / "Sits deep"
  - Field tilt: "Owns the ball in your half" / "Defends their own half"
  - Directness: "Goes direct" / "Patient build-up"
  - Threat + box entries: "Creates lots" / "Few chances"
  - High turnovers: "Wins it high"

  Each tag gets a small icon and a 3-step meter (low / mid / high). There are no raw numbers on the
  face of the card.
- Match view: the two teams' tags side by side, plus one generated **matchup line**, e.g. "HamKam's
  press meets a Sandefjord side that likes to build slowly".
- Keep the radar only behind a "Show the numbers" toggle (or drop it). When shown, make it at least
  260 px with 12 px labels, invert every axis so "out = more", and drop the second set of bars.
- Rank pills: become "3rd" ordinals in the details only.
- Team page: move it below Next match / Last 5 / table snippet.
- i18n: the plain names in both languages; the old names move to the "i" tooltip.

### 2. Momentum (match Overview)

Problems: the "Trykk minutt for minutt" header is fine, but the bars are thin, the goal icons
float with no team marker, and nothing explains which team dominated.
Fix: add a one-line verdict ("Sandefjord on top for the last 20 minutes") computed from the area
under each half of the curve. Give the goal icons the scorer's kit colour, and mark half-time more
clearly.

### 3. Referee card (match Overview + Odds)

Problems
- The expected-cards gauge appears twice (Overview and Odds), with different extras.
- "Poeng mot ventet med dommeren +0.96 / −0.43" with a shaded "could be chance" band is model
  output, not fan language.
- Factor chips "Hjemme −6 %, Disiplin −5 %, Provosert −12 %, Underdog +2 %" are model terms laid out
  as a list.
- "Streng og aktiv" is good: that's the right register.

Fix
- Overview: keep one compact line: referee name, the "Streng og aktiv" tag, "≈3 cards expected (got
  5)" with the pip row. Link to Odds.
- Odds: one gauge only. Turn the factor chips into at most two plain reasons ("Sandefjord's
  discipline pushes it up; HamKam at home pulls it down"), and put the full chips behind "Why?".
- "Points vs expected with this referee": hide by default. Show it only when the sample is big *and*
  outside the noise band, as a sentence ("HamKam have done well under Saggi: 5 wins in 7").

### 4. Lineups (match): busiest surface

Problems
- **Pitch is over-labelled**: on each player, a rating pill + shirt number + sub arrow with minute +
  goal/assist icons + card + captain C. At 390 px, the pills overlap the circles and each other
  (Nilsen, Potur, Pedersen).
- **Colour clash**: HamKam's kit is green and the "good rating" pill is also green, while
  Sandefjord's kit is blue and the "excellent" pill is blue. You can't tell team from rating at a
  glance.
- The 6.x orange pills read as "bad" when 6.5 is an average game; the scale is harsh.
- Desktop: a wing-back (Andresen) sits on the touchline, clipped at the top edge, so the position
  maths needs a margin.
- Rating / VAEP / xG toggle: VAEP is jargon to most people.
- **Triple listing**: the pitch, then the Substitutes list, then "All player stats" lists all 22
  again with ratings, plus Unused subs. That's a long scroll, as a wall of rows.
- "Banens beste" + "Høyest VAEP" is a good idea, but it's a text block.
- Tabs: "Lagoppstillinger" fills the bar, and "Statistikk" touches the edge at 390 px.

Fix
- Pitch shows **shirt circle + surname + rating** only. Events become a single small badge (the most
  important one: goal > assist > red > yellow > sub), and the full set is in the player sheet.
- Ratings on a neutral scale that isn't the team colours: e.g. grey < 6.0, white 6.0–6.9, gold
  7.0–7.9, gold with a star 8+. Or a monochrome intensity scale. Never green or blue.
- Clamp formation positions inside the pitch with an inset.
- Rename the toggle: "Rating · Impact · Chances (xG)".
- **Man of the match hero card** at the top of the tab: photo-less kit circle, big rating, 2–3 plain
  stat chips ("2 assists · 3 chances created"). The second-best "impact" player goes on a small line
  under it.
- Merge Substitutes + Unused + All player stats into **one list per team** with segment tabs
  (HamKam | Sandefjord). Show starters sorted by rating, and fold the subs and unused behind "Show
  bench".
- Tab labels: "Lag" or "Oppstilling" in NO to fit; check at 360 px.

### 5. Player pop-ups (match and season)

Problems
- The match sheet is a grid of about 20 tiles in 5 groups (Passing / Attack / Defence / Duels /
  Shots), with xG, xA, VAEP and xT in the very first row. The "=1 Sjanser 3" badge and "#5" heading
  are cryptic.
- The season sheet lists 11 percentile rows labelled "VAEP/90", "xT/90", "Brudd/90", and the header
  says "Persentil mot utespillere (450+ min)".

Fix
- Match sheet: a header (name, position, rating, events) + a **"Key numbers" strip of 4** chosen by
  position (forward: goals, shots, xG, dribbles; midfielder: chances created, passes, final third,
  duels; defender: tackles + interceptions, clearances, duels, aerials; keeper: saves, goals
  conceded, passes). Everything else goes behind "All stats". "#5" goes (or becomes "Best on pitch
  #5"), and the "=1" badge becomes "Most chances in match".
- Season sheet: the title becomes "Compared with other outfield players". Labels get plain names
  plus "per match" instead of "/90". Show the top 3 strengths and bottom 2 as words ("Elite
  dribbler – top 5 %"), and keep the full bar list folded. The form strip is good: keep it, but use
  the new rating colours.

### 6. Match Stats tab

Problems
- The shot map is small (pitch about 330×150), and its legend is said twice ("Størrelse = xG · ring =
  mål" in the header and "Sirkel = xG · ring = mål" in the footer).
- Inconsistent bars: possession is full-width split bars; the other rows are two half bars from the
  middle.
- The "Modell" group (xT, VAEP, PPDA) is jargon again.
- The winner pill is coloured by team, and for PPDA the lower number wins with no hint.

Fix
- Shot map: full card width, taller (half pitch per team, mirrored, or a vertical pitch on phones),
  one legend line. Tapping a shot shows player, minute and xG.
- One bar style for every row.
- Rename or move the model group: "Danger created", "Player impact" and "Pressing" with an "i", or
  drop it (it repeats the play style card).
- Put a "Big numbers" headline at the top: xG 2.0–1.2, shots 17–13, possession 48–52, as three
  large split figures.

### 7. Team page: key players

Problems: a plain 2-column text table; "Sterkest +0.10" has no unit or meaning; "Taklinger + brudd
55".
Fix: a horizontal row of **player cards** (kit circle, name, one big stat, a plain label: "Top scorer
8", "Most assists 4", "Chance creator 28", "Ball winner 55", "Best player rating 7.2 avg"). Drop
"Sterkest +0.10" in favour of the average rating, which fans read. Captain and cards can stay as a
small footer.

### 8. Explore → Players

Problems
- **Layout bug**: the search box, filters and table sit flush at x=0 at 390 px (no gutter), and the
  tab strip ("…programmet") starts cut off.
- Three stacked segmented controls (Alle/Utespillere/Keepere, Alle min/450+/900+, the stat groups)
  before any data.
- The table is clipped on the right ("Snitt" at the edge), and the "Disip…" tab is cut.
- The default sort is "Styrke +0.10" (a model number).
- The intro sentence lists "samlet styrke, VAEP, xT".

Fix: fix the gutters; fold position and minutes into one "Filter" sheet. Default the sort to average
rating, with columns Player · Club · Rating · Goals · Assists; the other groups go via the stat
picker. Plain intro: "The league's best players this season".

## Cross-cutting work

- **Glossary sheet**: one shared "i" bottom sheet component (term, one-line plain meaning, the
  technical name) used by every card above, instead of inline notes.
- **Rating colour scale**: one helper (`lineupRatingClass`) used in the pitch, the lists, the form
  strip and the pop-ups. Change it once.
- **i18n pass**: rename the labels in `public/i18n/no.js` / `en.js` together. Norwegian first, since
  that's most readers.
- **Card order on the match Overview**: score → odds → momentum (with verdict) → how they play →
  referee line → head-to-head → further. Stakes, excitement and "the teams" stay where they are, but
  check them on the live site: locally they sat on "Henter tabellen fra kvelden før …" (the
  day-before report is missing from local `public/data`, not a branch bug as far as I can tell).

## Suggested order

1. **Quick fixes** (an evening): the Explore → Players gutters, the touchline clamp, the duplicate
   shot map legend, the tab label fit, and moving play style down the team page.
2. **Play style → "How they play"** on match, team and Compare (the user's own example; biggest
   win).
3. **Lineups**: the rating colour scale, the slimmer pitch, the MOTM hero, the one merged list.
4. **Player pop-ups**: the key numbers strip, the plain season strengths.
5. **Referee card**: a single gauge, plain reasons.
6. **Stats tab**: big numbers, one bar style, bigger shot map.
7. **Key players cards** and the Explore → Players defaults.
8. Full visual pass at 390, 360 and desktop on a result, an upcoming match and a match without a
   PitchAPI lineup.

## Status (2026-12-12, uncommitted on `feat/pitchapi-ui`)

Done:
- Play style is now "How they play" on match, team and Compare: a matchup sentence, style tags, one spectrum per trait with the crests on it, and the numbers folded behind "Show the numbers". It sits lower on the team page.
- Lineups: a man-of-the-match card with 3 key numbers, a neutral rating scale (grey, white, pale gold, gold, orange), "Impact" instead of VAEP, players kept off the touchlines, and one player list with a team switch and the bench folded. The tab is "Oppstilling" in Norwegian.
- Player pop-up: 4 key numbers by position, plain "Most chances in the match" badges, and the model numbers under "All the numbers".
- Referee: Overview shows one line (expected cards, pips, what it got). Odds has the only gauge, at most two plain reasons per side, and over/under bars. Club records show only when they are beyond chance, as a sentence.
- Stats tab: three headline figures, one split-bar style, the model group dropped, a shots and xG summary over the shot map, and one legend line.
- Momentum: a one-line verdict per half.
- Team key players: tiles, with average rating in place of "Sterkest +0.10".
- Explore → Players: page gutters, a compact filter block, rating as the default sort, "/kamp" instead of "/90", and the season pop-up leading with strengths and weaknesses in words.

Changed from the plan: no shared "i" glossary sheet. Technical names live in the folded "numbers" sections instead, which kept each card to one short line.
