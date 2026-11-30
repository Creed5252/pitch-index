# 0011 — Leave-one-out SoS, rating uncertainty, and a weekly backtest

Date: 2026-11-29 · Decided by: Creed (C-437, first release of the strength-of-schedule plan)

## Context
SoS was the plain mean of opponents' ratings, and each opponent's rating already included its game
against the team being measured. Beating an opponent badly lowered that opponent's rating and so
lowered your own SoS; losing to it raised your SoS. The page also gave no sense of how settled each
rank is, and nothing showed whether the ratings actually predict results.

## Decision
1. **SoS is leave-one-out.** For each team, every opponent is re-rated with all of that team's games
   removed (exact Woodbury update of the full solve). `sos` is the new number; `sos_full` keeps the
   old one for comparison during 1.6.
2. **Rating uncertainty.** Each team gets `rating_se` (σ·√diag of the ridge inverse, plus the bridge
   error for a placed conference) and `rank_band` (its rank at rating ± 1.96 SE, others fixed). Teams
   whose games alone leave SE above 0.6·σ are flagged `provisional` (about three games or fewer).
   Nobody is hidden, so decision 0006 stands. Each table carries `margin_sd` (σ).
3. **Result model and backtest.** `rate.result_probs` turns a predicted margin into win/draw/loss
   chances (ordered probit with a draw zone). `model/backtest.py` scores each week's games against
   the prior cutoff's ratings, with the result model fitted only on earlier weeks, and writes
   `runs/<week>/backtest.json`. The season fit goes to `params.json` `result_model` for the playoff
   simulations in a later release.

## Effect (re-run of the week of Nov 23, 2026)
- Ratings and ranks: unchanged for all 14,445 ranked teams.
- SoS: median change 0.09 goals, 95th percentile 0.41. Within a table, the median team moves about
  5% of the table in SoS order; the 95th percentile moves 39% (mostly teams with lopsided results
  against a few opponents). EA Boys U14: Total Futbol Academy OC SoS 0.53 → 0.59.
- Provisional: 646 teams.
- Backtest, ten scored weeks (Sep 14 to Nov 16, 50,668 games): log loss 0.80 vs 1.00 for a
  base-rate baseline; the most likely result happened 66.5% of the time. Fitted result model:
  draw zone ±0.56 goals, spread 2.34.

## Consequences
- Methodology 1.6.0. Weekly run adds `python model/backtest.py --week <cutoff>` after `rate.py`.
- The rankings page does not show `rank_band` or `provisional` yet, and the methodology page on
  pitchnetwork.org needs the 1.6 text; both ship with Creed's go on the site change.
- Rank bands are wide in deep tables (a top-3 team often spans ranks 1–11), which is honest:
  neighboring teams sit within one SE of each other.
- Next in the plan: recency weighting (half-life in `stability_variants`), then remaining-schedule
  SoS and playoff odds.
