"""Second-wave confirmation bot for the pump.fun 6h paper replay.

Idea (chosen over pure launch-sniping and pure dip-buying): most fresh
pump.fun curves are bundled launches that get dumped within slots, and most
sharp dips keep falling. The tradable middle is the *second wave*: a curve
that survived its opening, then shows renewed, broad-based buy pressure --
net SOL inflow over a short window, many distinct buyers (not one wallet),
price rising but not vertical, still near its window high, and the creator
not selling. We buy a first tranche there, add only while price and inflow
confirm, and leave fast on take-profit, stop-loss, a trailing stop, inflow
fading negative, a creator sell, or a time limit.

Fees are ~1.25% per side plus a fixed tx fee, so every exit threshold is set
well clear of the ~2.6% round-trip cost, and position size is capped far
below the 10 SOL capital so a handful of rugs cannot breach the 50%
drawdown guardrail. A small "pace probe" (0.02 SOL, tight exits) is used
only if distinct-coin count falls behind the pace needed for the
20-coin round-trip guardrail; probes prefer liquid curves with
non-negative recent flow and never reuse a coin already counted.

Deterministic: pure function of the batch stream. No clock, no randomness,
no network, no model calls. Iteration is over insertion-ordered dicts and
explicitly sorted candidate lists.

Revision note: thresholds were tightened after local grading showed a
looser signal set losing to fees; the shipped configuration is the one
that stayed positive on the dev window with guardrails met.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry signal (window in slots; ~2.5 slots/sec, so 300 slots ~ 2 min) ---
WINDOW = 300
MIN_AGE = 300 # skip the bundled-launch opening
MAX_AGE = 9000 # stale curves rarely restart inside 6h
MIN_REAL = 5 * SOL # curve must hold real SOL (also sets the 1% cap)
MAX_REAL = 45 * SOL # near completion the remaining upside is thin
MIN_NET_FLOW = 2_000_000_000 # 2 SOL net inflow over the window
MIN_BUYS = 14 
MIN_BUYERS = 9 # distinct wallets: breadth, not one whale
MAX_BUYER_SHARE = 0.40 # largest buyer <= 40% of window buy SOL
MIN_PRICE_UP = 0.10 # price vs window start
MAX_PRICE_UP = 0.65 # already vertical: late, skip
NEAR_HIGH = 0.90 # price >= 90% of window high
MAX_SELL_RATIO = 0.32 # window sell SOL / buy SOL

# --- sizing ---
FIRST_TRANCHE = 250_000_000
ADD_TRANCHE = 150_000_000 # 0.15 SOL
MAX_POSITION = 600_000_000
MAX_ADDS = 3
ADD_DELAY = 60                  # slots between tranches
MIN_BUY = 15_000_000            # 0.015 SOL: below this fees dominate
BUY_SLIPPAGE_BPS = 800
SELL_SLIPPAGE_BPS = 10_000

# --- exits (ratios of estimated liquidation value to cost) ---
TAKE_PROFIT = 1.50 
STOP_LOSS = 0.90 
TRAIL_ARM = 1.18
TRAIL_GIVEBACK = 0.10       # exit if value falls 10% from peak once armed
MAX_HOLD = 3600 # slots (~24 min)
FADE_WINDOW = 200
FADE_NET = -500_000_000     # net outflow worse than -0.5 SOL: leave
COOLDOWN = 4000 # slots before the same coin may be re-entered
MAX_ENTRIES_PER_COIN = 1 

# --- guardrail pace probes ---
PROBE_SIZE = 20_000_000 # 0.02 SOL (>= 0.01 SOL round-trip minimum)
PROBE_MIN_REAL = 5 * SOL
PROBE_TP = 1.09 
PROBE_SL = 0.94 
PROBE_HOLD = 700 
PACE_START = 6000 # slots before pace is judged
PACE_SLOTS_PER_COIN = 2000  # 20 coins by ~40k slots, inside a 6h window

tape = {}          # mint -> list of (slot, is_buy, sol, user, price)
creator_of = {}    # mint -> creator wallet
creator_sold = {}  # mint -> slot of latest creator sell
meta = {}          # mint -> position bookkeeping dict
cooldown_until = {}
entries_per_coin = {}
counted_coins = set()   # mints with a decided buy >= 0.01 SOL (guardrail)
first_slot = None


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def liquidation_ratio(state, mint):
    """Estimated sell proceeds (after ~1.25% curve fees) over cost."""
    holding = state.positions.get(mint)
    curve = state.curves.get(mint)
    if holding is None or curve is None or holding.cost_lamports <= 0:
        return None
    tokens = holding.token_amount
    vt = curve.virtual_token_reserves
    vq = curve.virtual_quote_reserves
    if tokens <= 0 or vt <= 0 or vq <= 0:
        return None
    gross = vq * tokens / (vt + tokens)
    return gross * 0.9875 / holding.cost_lamports


def window_stats(mint, slot, window):
    rows = [r for r in tape.get(mint, ()) if r[0] > slot - window]
    buy_sol = sum(r[2] for r in rows if r[1])
    sell_sol = sum(r[2] for r in rows if not r[1])
    buys = [r for r in rows if r[1]]
    buyers = {}
    for r in buys:
        buyers[r[3]] = buyers.get(r[3], 0) + r[2]
    return rows, buy_sol, sell_sol, buys, buyers


def signal(state, mint, slot):
    """Return a score if the second-wave signal fires, else None."""
    curve = state.curves.get(mint)
    if curve is None or curve.complete:
        return None
    if curve.created_slot is None:
        return None
    age = slot - curve.created_slot
    if age < MIN_AGE or age > MAX_AGE:
        return None
    if not (MIN_REAL <= curve.real_quote_reserves <= MAX_REAL):
        return None
    if slot < cooldown_until.get(mint, -1):
        return None
    if entries_per_coin.get(mint, 0) >= MAX_ENTRIES_PER_COIN:
        return None
    sold_at = creator_sold.get(mint)
    if sold_at is not None and slot - sold_at <= WINDOW:
        return None
    rows, buy_sol, sell_sol, buys, buyers = window_stats(mint, slot, WINDOW)
    if len(buys) < MIN_BUYS or len(buyers) < MIN_BUYERS:
        return None
    net = buy_sol - sell_sol
    if net < MIN_NET_FLOW:
        return None
    if buy_sol <= 0 or sell_sol / buy_sol > MAX_SELL_RATIO:
        return None
    if max(buyers.values()) / buy_sol > MAX_BUYER_SHARE:
        return None
    prices = [r[4] for r in rows if r[4] > 0]
    if len(prices) < 3:
        return None
    now = price_of(curve)
    if now <= 0:
        return None
    up = now / prices[0] - 1.0
    if up < MIN_PRICE_UP or up > MAX_PRICE_UP:
        return None
    if now < NEAR_HIGH * max(prices):
        return None
    # Score: breadth and net flow, mildly preferring earlier (cheaper) curves.
    return net / SOL + 0.15 * len(buyers) - curve.real_quote_reserves / (50 * SOL)


def probe_candidate(state, mint, slot):
    curve = state.curves.get(mint)
    if curve is None or curve.complete or mint in counted_coins:
        return False
    if curve.real_quote_reserves < PROBE_MIN_REAL:
        return False
    if curve.created_slot is not None and slot - curve.created_slot < 50:
        return False
    if slot < cooldown_until.get(mint, -1):
        return False
    rows, buy_sol, sell_sol, buys, buyers = window_stats(mint, slot, WINDOW)
    return len(buys) >= 3 and buy_sol - sell_sol >= 0


def pending_mints(state, side):
    return {p.order["mint"] for p in state.pending.values() if p.order["side"] == side}


def on_batch(state, batch):
    global first_slot
    slot = batch["slot"]
    if first_slot is None:
        first_slot = slot
    touched = []
    seen = set()
    for e in batch["events"]:
        mint = e["mint"]
        if mint not in seen:
            seen.add(mint)
            touched.append(mint)
        if e["event"] == "CreateEvent":
            creator_of[mint] = e.get("creator") or e.get("user")
        elif e["event"] == "TradeEvent":
            curve = state.curves.get(mint)
            rows = tape.setdefault(mint, [])
            rows.append((e["slot"], bool(e["is_buy"]), int(e["sol_amount"]),
                         e["user"], price_of(curve)))
            if len(rows) > 400:
                del rows[: len(rows) - 400]
            creator = creator_of.get(mint) or e.get("creator")
            if creator and not e["is_buy"] and e["user"] == creator:
                creator_sold[mint] = e["slot"]
    # Prune tapes for coins neither held nor recently active (memory bound).
    if len(tape) > 4000:
        for mint in list(tape):
            if mint not in state.positions and (not tape[mint] or tape[mint][-1][0] < slot - 3000):
                del tape[mint]

    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    orders = []
    max_orders = caps["max_orders_per_batch"]
    selling = pending_mints(state, "sell")
    buying = pending_mints(state, "buy")

    # ---- exits first: freeing a slot matters more than a new entry ----
    for mint in list(state.positions):
        if mint in selling or len(orders) >= max_orders:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        m = meta.setdefault(mint, {"entry_slot": slot, "peak": 1.0, "probe": False,
                                   "spent": 0, "adds": 0, "last_buy": slot})
        ratio = liquidation_ratio(state, mint)
        if ratio is None:
            continue
        m["peak"] = max(m["peak"], ratio)
        held = slot - m["entry_slot"]
        tp = PROBE_TP if m["probe"] else TAKE_PROFIT
        sl = PROBE_SL if m["probe"] else STOP_LOSS
        hold_limit = PROBE_HOLD if m["probe"] else MAX_HOLD
        creator_exit = creator_sold.get(mint, -1) >= m["entry_slot"]
        _, fb, fs, _, _ = window_stats(mint, slot, FADE_WINDOW)
        fade = (fb - fs) < FADE_NET and held >= 120
        trail = (not m["probe"] and m["peak"] >= TRAIL_ARM
                 and ratio <= m["peak"] * (1.0 - TRAIL_GIVEBACK))
        if ratio >= tp or ratio <= sl or trail or fade or creator_exit or held >= hold_limit:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": state.positions[mint].token_amount,
                           "max_slippage_bps": SELL_SLIPPAGE_BPS})
            selling.add(mint)
            cooldown_until[mint] = slot + COOLDOWN
            meta.pop(mint, None)

    slots_free = caps["max_open_positions"] - state.committed_position_count()

    # ---- adds: pyramid only into confirmed strength ----
    for mint in list(state.positions):
        if len(orders) >= max_orders or mint in selling or mint in buying:
            continue
        m = meta.get(mint)
        if m is None or m["probe"] or m["adds"] >= MAX_ADDS:
            continue
        if slot - m["last_buy"] < ADD_DELAY or m["spent"] >= MAX_POSITION:
            continue
        ratio = liquidation_ratio(state, mint)
        if ratio is None or ratio < 1.03:   # only add while winning
            continue
        _, fb, fs, _, _ = window_stats(mint, slot, FADE_WINDOW)
        if fb - fs <= 0:
            continue
        amount = min(ADD_TRANCHE, MAX_POSITION - m["spent"],
                     state.max_buy_lamports(mint))
        if amount < MIN_BUY or free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": BUY_SLIPPAGE_BPS})
        buying.add(mint)
        free -= amount + tx
        m["spent"] += amount
        m["adds"] += 1
        m["last_buy"] = slot

    # ---- new entries, best signal first ----
    if slots_free > 0 and len(orders) < max_orders:
        scored = []
        for mint in touched:
            if mint in state.positions or mint in buying or mint in selling:
                continue
            s = signal(state, mint, slot)
            if s is not None:
                scored.append((-s, mint))
        scored.sort()
        for _, mint in scored:
            if slots_free <= 0 or len(orders) >= max_orders:
                break
            amount = min(FIRST_TRANCHE, state.max_buy_lamports(mint))
            if amount < MIN_BUY or free < amount + tx:
                continue
            orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                           "max_slippage_bps": BUY_SLIPPAGE_BPS})
            buying.add(mint)
            free -= amount + tx
            slots_free -= 1
            counted_coins.add(mint)
            entries_per_coin[mint] = entries_per_coin.get(mint, 0) + 1
            meta[mint] = {"entry_slot": slot, "peak": 1.0, "probe": False,
                          "spent": amount, "adds": 0, "last_buy": slot}

    # ---- pace probes for the 20-coin guardrail ----
    elapsed = slot - first_slot
    behind = elapsed >= PACE_START and len(counted_coins) < elapsed // PACE_SLOTS_PER_COIN
    if behind and slots_free > 0 and len(orders) < max_orders:
        for mint in touched:
            if slots_free <= 0 or len(orders) >= max_orders:
                break
            if mint in state.positions or mint in buying or mint in selling:
                continue
            if not probe_candidate(state, mint, slot):
                continue
            amount = min(PROBE_SIZE, state.max_buy_lamports(mint))
            if amount < 10_000_000 or free < amount + tx:  # >= 0.01 SOL round trip
                continue
            orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                           "max_slippage_bps": BUY_SLIPPAGE_BPS})
            buying.add(mint)
            free -= amount + tx
            slots_free -= 1
            counted_coins.add(mint)
            entries_per_coin[mint] = entries_per_coin.get(mint, 0) + 1
            meta[mint] = {"entry_slot": slot, "peak": 1.0, "probe": True,
                          "spent": amount, "adds": 0, "last_buy": slot}
            break  # one probe per batch is plenty

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
