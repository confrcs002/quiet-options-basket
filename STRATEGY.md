# Strategy notes

## Why this shape

The race scores MPPM with gamma 10, which punishes volatility hard. A big
directional options bet can win a lot or bleed premium fast; both outcomes
hurt a gamma-10 score. So this basket trades size for calm:

- Long options only. A long call or put can lose at most its premium, which
  caps the damage from any single contract.
- Both sides at once. Calls and puts on the same underlying partly cancel
  directional exposure, leaving a mild long-volatility tilt instead of a
  coin flip on price direction.
- Far expiry (late January). A contract with a month left decays far more
  slowly over a one-week race than a weekly contract does.
- Small total premium, about 1% of the 100,000 paper account spread over
  twelve orders. Even a total premium loss is a roughly 1% drawdown, while a
  sharp move in either coin can still pay several times the premium on the
  winning side.

## Contract choice

At open time the driver reads live Deribit book summaries for the January
BTC_USDC and ETH_USDC chains, keeps only contracts whose quoted spread is at
most 5% of mid (wider spreads pay a penalty on fill and are refused past
10%), and picks three strikes either side of spot for each coin: one slightly
in the money, one near the money, one slightly out. Quantities are sized so
each order costs roughly 60 to 140 dollars of premium: 0.03 BTC contracts
and 0.5 ETH contracts at the quotes seen when this was written, adjusted by
the live ask so no single order grows past its budget.

## Managing the week

- Daily check: if equity is up at least 0.3%, sell 70% of every long to lock
  most of the gain in; if equity is down at least 0.5%, sell half to slow
  the bleed; otherwise hold and let time pass.
- Final check near the deadline: close everything if equity is above the
  100,000 start so a paper gain becomes a realised one; if underwater, hold,
  because closing only crystallises the loss while the contracts still have
  weeks of life left.
- Sells are rounded down to the venue step (0.01 BTC, 0.1 ETH, whole US
  contracts). Only the final close may sell a minimum step when the rounded
  fraction would be zero.

## Hard limits

- No naked shorts, ever. The only sells are fractions of longs already held.
- No order larger than a small premium budget; far below the 25%-of-equity
  venue cap.
- Options only: the single non-option order in the account is the far-below
  -touch bind order recorded in `PREDICTED.json`, which never fills.
- The open step is idempotent: if positions already exist it does nothing.
