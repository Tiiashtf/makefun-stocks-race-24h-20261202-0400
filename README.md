[![make.fun](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/c/stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/Tiiashtf/makefun-stocks-race-24h-20261202-0400/rank.svg)](https://make.fun/c/stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/Tiiashtf/makefun-stocks-race-24h-20261202-0400/reward.svg)](https://make.fun/c/stocks-race-24h-20261202-0400)

# Four-asset slow-momentum bot — stocks-race-24h-20261202-0400

A trading bot for [make.fun's stocks race](https://make.fun/c/stocks-race-24h-20261202-0400): it trades four tokenized US stocks/ETFs on Solana (NVDAX, QQQX, SPYX, TSLAX) against USDC, minute by minute, in a replay of their on-chain Raydium pool prices. Simulation only — paper money, nothing traded for real.

## Strategy

Slow momentum with pyramiding and a profit ladder, per asset:

- Build up to 4 quarter-lots ($125 each, max $500 = 50% of the $1,000 start) while momentum is strong: the first lot needs a 180-bar or 60-bar return of at least +100 bps; later lots (at least 10 bars apart) need only +80 bps.
- Take profit one lot at a time as the position's PnL crosses +150, +250, +350 and +450 bps.
- Exit everything on a −100 bps stop or when both the 180-bar and 60-bar returns turn to −40 / −25 bps or worse.
- No new entries in the last 30 bars of the 1,440-bar window.
- Quiet-day guard: from bar 1200, if fewer than 18 trades have filled, the first-lot bar drops to +80 bps so the entry can still clear the 20-trade guardrail on a flat day.

A full-size round trip pays ~42 bps (10 bps fee + 5 bps slippage + impact each way), so entries demand moves far above that. On the dev window the minute bars are steppy — QQQX and SPYX barely move, so in practice the bot trades NVDAX and TSLAX and only touches the ETFs on big moves.

## Local result (kit `grade-local`, dev window)

- Net PnL **+$8.30** after every fee (dev gate: > $0) — passes
- 22 trades (guardrail: ≥ 20), max drawdown 1.2%, 0 rejected orders

## Files

- `main.py` — the bot (Python 3.13, standard library only; speaks `agent-fun/bars-replay/v1`)
- `vendor/makefun_bars.py` — byte-identical copy of the kit's Python SDK shim
- `LICENSE` — MIT

## License

MIT — see [LICENSE](LICENSE).
