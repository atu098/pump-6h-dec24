"""Six-hour Pump.fun paper sprint bot: early momentum, fast exits.

The hello message fixes capital and caps; every batch carries events for one
slot, and the reply is a list of orders for that slot. Strategy in one line:
buy young coins that already attracted real SOL and mostly-buy flow, then
leave quickly on profit, loss, a fading peak, or a timeout.
"""

# Draft notes (kept from my working draft, pump-6h-dec24):
# 1. Capital is 10 SOL but the order cap is 1% of real reserves, so position
#    size is decided by the coin's own liquidity, not by my bankroll.
# 2. A 0.01 SOL round trip needs real reserves of at least 1 SOL at entry;
#    below that the buy is too small to count toward the 20-coin guardrail.
# 3. Most new coins die within minutes with almost no real SOL in the curve,
#    so waiting for reserves to show up filters out the stillborn majority.
# 4. Buy-share of flow matters more than raw trade count: a coin with many
#    trades but half sells is already being distributed, not accumulated.
# 5. Price versus first seen price is my momentum gauge; entering after a
#    modest rise beats catching the create slot blind.
# 6. Entering after a huge vertical move means paying the top of the curve,
#    so I cap how far above the first price I am willing to chase.
# 7. Fees are about 1.25% each way plus a fixed tx fee, so tiny scalps lose;
#    the take-profit must clear roughly 3% just to break even after slippage.
# 8. Latency is 2 slots, so exit triggers must be evaluated on stale prices
#    and given room: tight stops would fire on noise I cannot react to.
# 9. A trailing exit after a real peak locks in part of a spike without
#    needing to guess the exact top of a bonding-curve run.
# 10. Timeout exits free one of only five position slots for fresher coins;
#     in a 6-hour window a dead position is an opportunity cost.
# 11. One entry per mint, ever: re-entering the same coin does not help the
#     distinct-coin count and usually means chasing my own exit.
# 12. Slippage tolerance is wide on purpose; a failed transaction still
#     costs a percentage fee, which is worse than a slightly worse fill.
# 13. Everything is deterministic: dicts in insertion order, no clock, no
#     randomness, so both graded executions produce identical orders.
# 14. Sell orders use the full token balance from state, never a computed
#     amount, so rounding can never leave dust blocking a slot.
# 15. If cash runs low I simply stop buying; sells keep working because
#     they need only the tx fee, which the free-cash check reserves.
# 16. Coins first seen mid-window (no CreateEvent in my batches) get their
#     first-seen slot as a birthday, keeping the age filter honest.
# 17. Peak price is tracked per held coin from curve reserves each batch,
#     not from trade prints, so quiet batches still update the trail.
# 18. The stall exit covers coins that stop trading entirely: no prints
#     for a long stretch means the exit liquidity is only getting worse.

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL
STAKE = SOL // 50                # aim for 0.02 SOL per coin
MIN_BUY = 12_000_000             # 0.012 SOL: above the 0.01 round-trip floor
MIN_REAL = 3 * SOL               # need 3 SOL real reserves before entry
MAX_REAL = 30 * SOL              # beyond this the early move is over
MAX_AGE_SLOTS = 600              # enter only within ~4 minutes of birth
MIN_TRADES = 12
MIN_BUY_SHARE = 0.70
MIN_RISE = 1.25                 # price at least +25% from first seen
MAX_RISE = 2.4                  # but do not chase a vertical candle
TAKE_PROFIT = 1.22
STOP_LOSS = 0.88
TRAIL_ARM = 1.14                # trailing exit arms after +14%
TRAIL_GIVEBACK = 0.92           # exit if price falls 8% below the peak
HOLD_SLOTS = 700                 # ~5 minutes maximum hold
STALL_SLOTS = 300                # no trades for ~2 minutes while held
BUY_SLIPPAGE_BPS = 3000
SELL_SLIPPAGE_BPS = 4000


class Coin:
    """Per-mint memory built from batch events."""

    __slots__ = ("born", "trades", "buys", "sells", "first_price",
                 "last_trade_slot", "entered", "entry_slot", "entry_price",
                 "peak_price", "sell_sent")

    def __init__(self, slot):
        self.born = slot
        self.trades = 0
        self.buys = 0
        self.sells = 0
        self.first_price = None
        self.last_trade_slot = slot
        self.entered = False
        self.entry_slot = None
        self.entry_price = None
        self.peak_price = 0.0
        self.sell_sent = False


coins = {}
recent = []  # mints in first-seen order; entry scan only walks young coins


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def note_events(state, batch):
    """Fold this batch's events into per-coin memory before deciding."""
    slot = batch["slot"]
    for event in batch["events"]:
        mint = event["mint"]
        coin = coins.get(mint)
        if coin is None:
            coin = Coin(slot)
            coins[mint] = coin
            recent.append(mint)
        if event["event"] == "TradeEvent":
            coin.trades += 1
            coin.last_trade_slot = slot
            if event.get("is_buy"):
                coin.buys += 1
            else:
                coin.sells += 1
        if coin.first_price is None:
            seen = price_of(state.curves.get(mint))
            if seen:
                coin.first_price = seen


def exit_orders(state, batch, budget):
    """Sell held coins that hit profit, loss, trail, stall, or timeout."""
    slot = batch["slot"]
    orders = []
    for mint, holding in list(state.positions.items()):
        if len(orders) >= budget:
            break
        coin = coins.get(mint)
        curve = state.curves.get(mint)
        if coin is None or curve is None or curve.complete or coin.sell_sent:
            continue
        price = price_of(curve)
        if price is None or not coin.entry_price:
            continue
        coin.peak_price = max(coin.peak_price, price)
        ratio = price / coin.entry_price
        peak_ratio = coin.peak_price / coin.entry_price
        reason = (
            ratio >= TAKE_PROFIT
            or ratio <= STOP_LOSS
            or (peak_ratio >= TRAIL_ARM and price <= coin.peak_price * TRAIL_GIVEBACK)
            or slot - coin.entry_slot >= HOLD_SLOTS
            or slot - coin.last_trade_slot >= STALL_SLOTS
        )
        if reason:
            coin.sell_sent = True
            orders.append({
                "side": "sell",
                "mint": mint,
                "token_amount": holding.token_amount,
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            })
    return orders


def entry_orders(state, batch, budget, slots_free):
    """Buy young, liquid, mostly-bought coins that are already rising."""
    slot = batch["slot"]
    caps = state.hello["caps"]
    tx_fee = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    orders = []
    while recent and slot - coins[recent[0]].born > MAX_AGE_SLOTS:
        recent.pop(0)
    for mint in list(recent):
        coin = coins[mint]
        if len(orders) >= budget or slots_free <= 0:
            break
        if coin.entered:
            continue
        if coin.trades < MIN_TRADES or coin.first_price is None:
            continue
        flow = coin.buys + coin.sells
        if flow == 0 or coin.buys / flow < MIN_BUY_SHARE:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        if not MIN_REAL <= curve.real_quote_reserves <= MAX_REAL:
            continue
        price = price_of(curve)
        if price is None:
            continue
        rise = price / coin.first_price
        if not MIN_RISE <= rise <= MAX_RISE:
            continue
        amount = min(STAKE, state.max_buy_lamports(mint))
        if amount < MIN_BUY or free < amount + tx_fee:
            continue
        coin.entered = True
        coin.entry_slot = slot
        coin.entry_price = price
        coin.peak_price = price
        orders.append({
            "side": "buy",
            "mint": mint,
            "quote_lamports": amount,
            "max_slippage_bps": BUY_SLIPPAGE_BPS,
        })
        free -= amount + tx_fee
        slots_free -= 1
        if len(orders) >= caps["max_orders_per_batch"]:
            break
    return orders


def on_batch(state, batch):
    """One reply per batch: exits first, then entries with leftover room."""
    note_events(state, batch)
    cap = state.hello["caps"]["max_orders_per_batch"]
    orders = exit_orders(state, batch, cap)
    slots_free = state.hello["caps"]["max_open_positions"] - state.committed_position_count()
    # A sell sent this slot frees its position only after it fills, so new
    # buys still respect the committed count from hello caps.
    orders += entry_orders(state, batch, cap - len(orders), slots_free)
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
