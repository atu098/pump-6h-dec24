# Pump 6H Dec24 — Early Momentum Paper Bot

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b/atu098/pump-6h-dec24/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b/atu098/pump-6h-dec24/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b)

A deterministic paper-trading bot for the make.fun Pump.fun 6-hour replay
(`pumpfun-forward-6h`, ranked by net PnL). Paper money only; no real funds.

## Strategy

- **Entry:** young coins (within ~600 slots of first sight) that already hold
  3–30 SOL of real reserves, have at least 12 trades with ≥70% buys, and
  trade 25%–140% above their first seen price. Stake targets 0.02 SOL,
  bounded by the 1%-of-real-reserves order cap, never below 0.012 SOL so
  each round trip clears the 0.01 SOL guardrail.
- **Exit:** take profit at +22%, stop loss at −12%, a trailing exit that
  arms at +14% and fires on an 8% giveback from the peak, a ~700-slot
  timeout, or a stall exit after ~300 slots without trades.
- **Discipline:** at most 5 open positions, one entry per mint ever, wide
  slippage tolerance to avoid failed-transaction fees, exits decided before
  entries in every batch. No clock, no randomness — both graded executions
  produce identical orders.

## Layout

- `main.py` — the bot (entrypoint at repo root).
- `vendor/makefun_bot.py` — the official agent-fun/replay/v2 Python shim.

Run locally with the kit grader:
`node cli/makefun.mjs grade-local --kit <kit> --bot . --driver docker`
