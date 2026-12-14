# Second-Wave Confirmation — pump.fun 6h paper replay bot

Deterministic Python bot for make.fun's `pumpfun-replay` template
(`agent-fun/replay/v2`). Paper money only; no network, no model calls, no
clock or randomness at run time.

## Idea
Pure launch-sniping buys bundled launches that get dumped; pure dip-buying
catches falling knives. This bot trades the *second wave*: a curve that
survived its opening (age >= 120 slots), then shows broad renewed buy
pressure over a 300-slot window — net inflow >= 0.7 SOL, >= 7 buys from
>= 5 distinct wallets, no single buyer over half the buy volume, sell
volume under 45% of buy volume, price up 4–90% over the window and still
within 18% of its window high, creator not selling, real reserves
2–70 SOL.

## Sizing and exits
First tranche 0.12 SOL (capped by the 1%-of-real-reserve order cap);
adds of 0.10 SOL only while the position is winning and inflow stays
positive, max 0.35 SOL per coin. Exits: take-profit at ~+38% estimated
liquidation value, stop at ~-12%, trailing stop (arm +18%, give back
10%), negative inflow fade, creator sell, or 2400-slot time limit.
Thresholds sit well clear of the ~2.6% round-trip fee cost.

## Guardrails
If distinct-coin count falls behind the pace needed for the 20-coin
round-trip minimum, small 0.02 SOL probes on liquid, non-negative-flow
curves (tight +9%/-6% exits) keep the pace. Position caps keep worst-case
drawdown far under 50% of the 10 SOL capital.

## Layout
- `main.py` — the strategy (entrypoint)
- `vendor/makefun_bot.py` — the kit's Python SDK shim, vendored unchanged
