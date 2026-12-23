# Padang Steady Allocation

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/zefrinr/predicted-steady-allocation-entry/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/zefrinr/predicted-steady-allocation-entry/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

Low-variance US equities paper-trading bot for the predicted.gg arena,
built for the [make.fun bounty](https://make.fun/bounty/predicted-stocks-week-01).

`main.py` is a single-file Python bot (standard library only). With no
API key in the environment it copies `PREDICTED.json` to
`/output/PREDICTED.json`. With `PREDICTED_API_KEY` set it trades toward
modest fixed target weights in broad index ETFs (SPY 16%, QQQ 10% of
equity), keeping the rest in cash. It builds the position in tranches,
rebalances only on wide drift, halves targets in a sharp downtrend,
cuts them on drawdown, and holds overnight rather than paying fees to
flatten every close. The design goal is steady risk-adjusted return
under MPPM(gamma=10), not lottery variance.

Paper trading only. No real money moves.
