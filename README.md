# Second-Wave Confirmation — pump.fun 6h paper replay bot

[![make.fun · u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/gregorionainggolan8-tech/makefun-u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/gregorionainggolan8-tech/makefun-u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)

Deterministic Python bot for make.fun's `pumpfun-replay` template
(`agent-fun/replay/v2`). Paper money only; no network, no model calls, no
clock or randomness at run time.

## Idea
Pure launch-sniping buys bundled launches that get dumped; pure dip-buying
catches falling knives. This bot trades the *second wave*: a curve that
survived its opening (age >= 300 slots), then shows broad renewed buy
pressure over a 300-slot window — net inflow >= 2 SOL, >= 14 buys from
>= 9 distinct wallets, no single buyer over half the buy volume, sell
volume under 32% of buy volume, price up 10–65% over the window and still
within 10% of its window high, creator not selling, real reserves
5–45 SOL.

## Sizing and exits
First tranche 0.25 SOL (capped by the 1%-of-real-reserve order cap);
adds of 0.15 SOL only while the position is winning and inflow stays
positive, max 0.6 SOL per coin. Exits: take-profit at ~+50% estimated
liquidation value, stop at ~-10%, trailing stop (arm +18%, give back
10%), negative inflow fade, creator sell, or 3600-slot time limit.
Thresholds sit well clear of the ~2.6% round-trip fee cost.

## Guardrails
If distinct-coin count falls behind the pace needed for the 20-coin
round-trip minimum, small 0.02 SOL probes on liquid, non-negative-flow
curves (tight +9%/-6% exits) keep the pace. Position caps keep worst-case
drawdown far under 50% of the 10 SOL capital.

## Layout
- `main.py` — the strategy (entrypoint)
- `vendor/makefun_bot.py` — the kit's Python SDK shim, vendored unchanged
