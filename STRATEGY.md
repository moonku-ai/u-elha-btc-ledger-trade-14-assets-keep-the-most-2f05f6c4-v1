# STRATEGY.md — BTC Ledger bot (v1)

## The game

The bot starts with 1.0 BTC of paper money and trades ETH, SOL and RAY
against BTC on 15-minute candles. Every trade pays a 0.3% fee, every trade
is at least 20% of total holdings, fills happen at the next candle's open.
Score = final BTC x (1 - worst drawdown). The final window (11–14 Dec 2026)
is recorded after entries close, so the strategy must work on a window it
has never seen: it is tuned for robustness across regimes, not for the
practice window alone.

## How the bot decides

1. **Regime filter (the core).** Per asset, the bot buys only when the fast
   moving average (8 closes) exceeds the slow moving average (32 closes)
   by a **1.5% margin** (`margin_bps = 150`). A plain MA cross fires on
   noise; the margin demands a real trend. In a downtrend the bot stays in
   BTC (score 1.0), which beats losing money in alts.
2. **Legs (DP leg schedule, the rank-1 pattern).** Leg 1 buys 33% of total
   holdings on the trend signal. If the price dips a further 1.5% below the
   last buy, another 33% leg is added, up to 3 legs. Buying dips inside a
   confirmed uptrend is what the dev leaderboard's leaders do ("DP leg
   schedule", "foresight legs with a trailing guard").
3. **Trailing guard.** The bot sells everything when the close falls 5%
   below the peak close since entry. Wide on purpose: with 0.3% fees per
   side, tight stops whipsaw (the kit's momentum baseline loses ~38% on
   the practice window by churning 440 trades).
4. **Flatten before the end.** From step 285 on, no new buys and every
   position is sold, so the final forced sale cannot eat the score.
   (285, not 284: a one-at-a-time sweep on 5 Dec showed the sell filling
   at step 286's open gains +0.6% on the practice window with the same
   4 trades, same 3.35% drawdown and identical half/mirror scores, while
   still leaving 2 steps of buffer before the end.)
5. **Own-ledger simulation.** The bot replays the house engine's rules on
   its own decisions (fills at next open, 0.3% fee, pending orders), so it
   always knows its exact BTC balance, positions and total holdings. No
   floats, no randomness, no time, no network: two runs are byte-identical.

## What it does NOT do

- No take-profit target (letting winners run beat every target tested).
- No MA cross-down exit and no portfolio drawdown guard in this version:
  both were tested and hurt the practice score (they exit on uptrend
  pullbacks and miss the recovery). The 5% trailing stop is the exit.
- No trading in a downtrend: the margin filter keeps it flat.

## Backtest (practice window, 1–4 Dec 2026, 288 steps)

Exact integer replay of the house engine (verified byte-identical to
`makefun grade-local` on the kit's momentum baseline: score 620892344722):

| Check | Score (pBTC) | Notes |
|---|---|---|
| This bot, practice window | **1,061,978,443,994** | final 1,098,800,141,743; worst DD 3.35%; 4 trades |
| Hold 1 BTC (no trades) | 1,000,000,000,000 | baseline; not prize-eligible (0 trades) |
| Kit momentum baseline | 620,892,344,722 | 440 trades, whipsawed by fees |
| Buy-and-hold ETH 100% | 1,068,900,000,000 approx. | directional bet; loses in a downtrend |

Robustness (same bot, no retuning):

| Window | Score |
|---|---|
| Practice first half (steps 0–143) | 0.9900 (one leg entered just before the move; fee + noise) |
| Practice second half (steps 144–287) | 1.0412 |
| Time-reversed practice (downtrend mirror) | 1.0000 (no trades — stays flat in BTC) |
| Sign-flipped returns (downtrend mirror) | 1.0000 (no trades — stays flat in BTC) |

The final window is unknown; the bot is built to win an uptrend like the
practice window and to lose nothing in a downtrend.
