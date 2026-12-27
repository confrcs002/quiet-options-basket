# Quiet Options Basket

[![make.fun](https://make.fun/badge/predicted-options-all-week-01.svg)](https://make.fun/bounty/predicted-options-all-week-01)
[![rank](https://make.fun/badge/predicted-options-all-week-01/confrcs002/quiet-options-basket/rank.svg)](https://make.fun/bounty/predicted-options-all-week-01)
[![reward](https://make.fun/badge/predicted-options-all-week-01/confrcs002/quiet-options-basket/reward.svg)](https://make.fun/bounty/predicted-options-all-week-01)

A small, defined-risk options basket for the predicted.gg race week.

The idea is deliberately quiet: buy a handful of long calls and long puts on
BTC and ETH (Deribit USDC contracts, far January expiry), keep the total
premium near one percent of the paper account, and let the two sides offset
each other's direction. Nothing is ever sold short, so the worst case is the
premium already paid plus fees.

`trade.py` is the live driver with four modes:

- `status` prints account equity and open positions.
- `open` checks live Deribit quotes, skips anything with a wide spread, and
  buys the basket once (it refuses to double up if positions already exist).
- `check` trims winners: at +0.3% equity it sells 70% of each long, at
  -0.5% it sells half, otherwise it holds.
- `final` closes everything if equity is above the 100,000 start, else holds.

Every race order is tagged `mf1.<commit8>.<n>`. The API key is read from the
`CT_API_KEY` environment variable or a local secret file outside this repo;
no secret is committed here.

`main.py` is the sandbox entrypoint: it copies `PREDICTED.json` to
`/output/PREDICTED.json`.

See `STRATEGY.md` for the reasoning and the risk limits.
