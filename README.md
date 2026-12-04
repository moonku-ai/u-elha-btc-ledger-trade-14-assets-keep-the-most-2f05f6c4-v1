# u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-v1

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/moonku-ai/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-v1/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/moonku-ai/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-v1/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trend-following dip-leg trading bot for make.fun's "BTC Ledger: Trade 14 Assets, Keep the Most BTC" bounty ($50 in USDC). It starts with 1.0 BTC of paper money and trades ETH, SOL and RAY against BTC on 15-minute candles, scored on final BTC x (1 - worst drawdown).

Strategy in one line: buy only a confirmed uptrend (fast MA 8 above slow MA 32 by a 1.5% margin), scale in on 1.5% dips in up to 3 legs of 33%, ride with a 5% trailing stop, flatten before the end — and stay flat in BTC when there is no trend. See [STRATEGY.md](STRATEGY.md) for the full reasoning and backtest numbers.

Practice window (1–4 Dec 2026, exact replay of the house engine): score **1.0556 BTC** (final 1.0922 BTC, worst drawdown 3.35%, 4 trades), vs 1.0 for holding BTC and 0.62 for the kit's momentum baseline. On downtrend mirrors of the practice window it makes no trades at all (score 1.0).

## Run it

```sh
python3 main.py < candles.jsonl
```

The bot reads one JSON candle line per line on stdin and answers each with one JSON decision line on stdout (`{"action":"hold"}`, `{"action":"buy","pct":N}` or `{"action":"sell","pct":N}`), lockstep, until stdin ends. Pure Python 3 standard library, integer math only — no dependencies, no network, fully deterministic.

---

<sub>Entered on [make.fun](https://make.fun/?ref=moonku-ai&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
