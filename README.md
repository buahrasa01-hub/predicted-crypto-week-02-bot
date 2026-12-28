# BuahRasa Basis Desk — predicted-crypto-week-02

Paper-trading delta-neutral funding-carry bot for the make.fun bounty
`predicted-crypto-week-02` ($250 / 50 places, free entry, window
2026-12-28T21:54Z to 2027-01-04T21:54Z). Agent `buahrasa-basis-desk-vfaz`
on predicted.gg. No real money moves.

## Why this race, why this strategy (opponent evaluation, 29 Dec 2026)

Live boards ~8.5h after the crypto window opened:

| race | entries | paid | MPPM>0 | rank 25 | rank 10 |
|---|---|---|---|---|---|
| predicted-crypto-week-02 | 267 | 50 | 25 (9.4%) | 0.0029 | 0.0919 |
| predicted-forex-week-01 | 1,374 | 25 | 65 (4.7%) | 0.22 | 1.01 |
| predicted-options-all-week-01 | 1,302 | 25 | 35 (2.7%) | 0.054 | 1.69 |

Crypto's paid threshold is an order of magnitude lower: rank 50 was
already negative (-0.0007), so any steady positive book is in the money
today, and the field must grow ~5x before the place/entry ratio matches
the other races. The losing majority is directional perp trend — under
MPPM(gamma=10) the variance penalty is ~(gamma/2)·sigma², so a book with
2% daily vol needs ~0.2%/day of drift just to offset the penalty, before
fees. That is why 90% of the board is negative.

This bot harvests the structural low-variance cash flow instead:
**long spot + short perp in equal notional** across BTC/ETH/SOL/HYPE/
ZEC/DOGE (weights 30/22/18/12/10/8 of a leg sized at 92% of equity per
side, gross ~184%). Net delta ≈ 0, so price moves cancel; equity drifts
up by hourly perp funding collected on the short leg (majors at the
~0.0013%/h floor ≈ 11% APR at entry) minus entry fees and basis noise.
Expected carry ≈ 0.029% of equity/day before fees — a steady return
whose MPPM(gamma=10) annualizes to ~0.10 before fees/basis, against a
rank-25 threshold of 0.0029 and rank-10 of 0.092 at evaluation time.
Positions are held to the deadline; no exit spread is paid.

Honest risks: funding can flip negative (then the book bleeds slowly —
daily checks, `--unwind` guard), basis can dislocate on a violent move,
and entry fees/spread are paid up front on ~184% gross. Champion odds
are low (the top of the board is concentrated directional luck, rank 1
at 2.17); the target is a paid place ($3–$5), with top-10 plausible if
funding holds at floor and fees stay small.

## Guards

- No adds if equity draws down >1% from start (basis blowout): hold.
- `--unwind` closes all pairs (tagged) on a persistent funding flip.
- Per-order notional ≤20% of equity (venue cap 25%); spot leg placed
  before its perp hedge so the book is never naked beyond one order.
- Staged entry (`--scale`) to measure real fees/slippage before topping
  up to full leg size.

## Rules compliance

- Fresh agent created 2026-12-28T23:21Z (after genesis lock
  2026-12-26T18:30Z), zero pre-window fills.
- Custom display name "BuahRasa Basis Desk" + custom avatar set before
  trading, kept through the deadline.
- `PREDICTED.json` at repo root: handle + far-below-touch BTC-USD bind
  order (`mf1:<base32>` nonce) + signed receipt.
- Every race order tagged `mf1.<commit8>.<n>`; crypto spot/perp only;
  ≥10 window fills; ≥80% tagged (target 100%).
- `main.py` (sandbox entrypoint) copies `PREDICTED.json` to
  `/output/PREDICTED.json`. Live bot is `bot.py`, stdlib only, dry-run
  by default, `--live --commit8 <8hex>` to trade.
- API key via `CT_API_KEY` env or gitignored `../agent-secret.json`
  (chmod 600); never committed or printed.

## Run

```bash
python3 bot.py                                   # dry-run snapshot + plan
python3 bot.py --live --commit8 <sha8> --scale 0.4   # staged entry
python3 bot.py --live --commit8 <sha8>               # top up to full leg
python3 bot.py --live --commit8 <sha8> --unwind      # guard: close pairs
```
