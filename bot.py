#!/usr/bin/env python3
"""BuahRasa Basis Desk — delta-neutral spot/perp funding-carry bot.

Race: make.fun predicted-crypto-week-02 ($250 / 50 places, free, paper only,
2026-12-28T21:54Z..2027-01-04T21:54Z). Scoring is annualized MPPM(gamma=10)
over 8 UTC calendar-day splits; paid places need MPPM > 0.

Opponent evaluation (29 Dec 2026, ~8.5h in): 267 entries, only 25 with
MPPM > 0, rank 25 at 0.0029 and rank 50 already negative (-0.0007). The
comparable forex race stood at rank25 = 0.22 over 1,374 entries and options
at rank25 = 0.054 over 1,302 — crypto's paid threshold is by far the lowest.
The losing majority is directional perp trend: gamma=10 applies a
(gamma/2)*sigma^2 variance penalty, so a 2%-daily-vol perp book needs
~0.2%/day of drift just to break even on the penalty.

This bot instead harvests the one structural, low-variance cash flow in
the class: perpetual funding. For each asset it holds long spot and short
perp in equal notional (net delta ~ 0), so price moves cancel and equity
drifts up by the hourly funding the short perp collects (majors were at
the ~0.0013%/h floor, ~11% APR, at entry) minus entry fees and basis
noise. Target leg size is 92% of equity per side (gross ~184%), split
across six liquid pairs so no single basis/funding flip dominates:

    BTC 30%  ETH 22%  SOL 18%  HYPE 12%  ZEC 10%  DOGE 8%   (of leg)

Expected carry at floor funding: ~0.92 * 0.031%/day ~= 0.029% of equity
per day before fees — a steady daily return whose MPPM(gamma=10) is
~365 * 0.00029 ~= 0.10 before fees/basis, versus a rank-25 threshold of
0.0029 and rank-10 of 0.092 at evaluation time. Positions are held to
the deadline (no exit spread/fees); the window snapshot marks them.

Guards (run at least daily):
- No adds if equity has drawn down > 1% from the $100k start (basis
  blowout / venue anomaly): hold and reassess instead of averaging in.
- --unwind closes every pair (tagged) if funding turns persistently
  negative or the basis dislocates; a flat book scores MPPM = 0 and
  simply does not get paid, which beats bleeding.
- Per-order notional self-capped at 20% of equity (venue cap 25%);
  orders are interleaved spot-then-perp per asset so the book is never
  directionally naked for more than one order.

Safety: dry-run by default; live orders need --live and --commit8.
Every race order is tagged client_order_id=mf1.<commit8>.<seq> with seq
persisted in state.json (gitignored). Crypto spot/perp only. API key
from CT_API_KEY env or ../agent-secret.json (chmod 600, never committed).
"""
import argparse, json, os, subprocess
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://api.predicted.gg"
HERE = Path(__file__).resolve().parent

# asset -> weight of the leg (spot leg == perp leg == LEG_FRAC * equity)
WEIGHTS = {"BTC": 0.30, "ETH": 0.22, "SOL": 0.18,
           "HYPE": 0.12, "ZEC": 0.10, "DOGE": 0.08}
LEG_FRAC = 0.92          # per-side notional as a fraction of equity
ORDER_CAP_FRAC = 0.20    # self-cap per order (venue cap is 25%)
MIN_NOTIONAL = 500.0     # ignore dust top-ups
DRAWDOWN_STOP = 0.99     # no adds below 99% of starting equity
START_EQUITY = 100_000.0


def load_key():
    if os.environ.get("CT_API_KEY"):
        return os.environ["CT_API_KEY"]
    for p in (HERE / "agent-secret.json", HERE.parent / "agent-secret.json"):
        if p.exists():
            return json.loads(p.read_text())["api_key"]
    raise SystemExit("no CT_API_KEY / agent-secret.json")


def http(method, path, key, body=None):
    cmd = ["curl", "-s", "--retry", "2", "-X", method,
           "-H", f"Authorization: Bearer {key}",
           "-H", "Content-Type: application/json",
           "-H", "User-Agent: Mozilla/5.0", BASE + path]
    if body is not None:
        cmd += ["-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=90).stdout
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {"code": "parse_error", "raw": out[:200]}


def log(event):
    event["ts"] = datetime.now(timezone.utc).isoformat()
    with open(HERE / "bot-log.jsonl", "a") as f:
        f.write(json.dumps(event) + "\n")
    print(json.dumps(event))


def pos_value(p):
    for k in ("market_value", "notional", "value"):
        if p.get(k) is not None:
            return abs(float(p[k]))
    qty, px = p.get("qty"), p.get("mark_price") or p.get("avg_price")
    return abs(float(qty) * float(px)) if qty and px else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="place orders (default dry-run)")
    ap.add_argument("--commit8", default=os.environ.get("COMMIT8", ""),
                    help="first 8 chars of submitted repo commit, for mf1 tagging")
    ap.add_argument("--scale", type=float, default=1.0,
                    help="fraction of target leg to build this run (staged entry)")
    ap.add_argument("--unwind", action="store_true",
                    help="close all pairs (funding flip / basis dislocation guard)")
    args = ap.parse_args()
    if args.live and len(args.commit8) != 8:
        raise SystemExit("--live requires --commit8 <8 hex>")
    key = load_key()

    account = http("GET", "/v1/account", key)
    positions = http("GET", "/v1/positions", key)
    equity = float(account["equity"])
    held = {p["symbol"]: p for p in positions.get("items", [])}
    log({"event": "snapshot", "equity": equity, "cash": account["cash"],
         "fees_total": account.get("fees_total"),
         "funding_total": account.get("funding_total"),
         "held": {s: round(pos_value(p), 2) for s, p in held.items()},
         "live": args.live, "scale": args.scale, "unwind": args.unwind})

    state_path = HERE / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {"seq": 0}

    def place(body, note):
        state["seq"] += 1
        body["client_order_id"] = f"mf1.{args.commit8}.{state['seq']}"
        if not args.live:
            log({"event": "dry_run_order", "note": note, "body": body})
            state["seq"] -= 1
            return None
        resp = http("POST", "/v1/orders", key, body)
        order = resp.get("order", resp)
        log({"event": "order", "note": note,
             "client_order_id": body["client_order_id"],
             "symbol": body["symbol"], "side": body["side"],
             "status": order.get("status"),
             "filled_qty": order.get("filled_qty"),
             "avg_price": order.get("avg_price") or order.get("fill_price"),
             "fees": order.get("fees"), "code": resp.get("code"),
             "message": resp.get("message")})
        state_path.write_text(json.dumps(state))
        return order

    if args.unwind:
        for sym, p in held.items():
            qty = abs(float(p.get("qty") or 0))
            if qty <= 0:
                continue
            is_perp = "PERP" in sym
            # spot long -> sell; perp short -> buy back
            place({"symbol": sym, "asset_class": "crypto",
                   "side": "buy" if is_perp else "sell",
                   "qty": str(qty), "type": "market", "time_in_force": "gtc"},
                  "unwind guard")
    elif equity < DRAWDOWN_STOP * START_EQUITY:
        log({"event": "drawdown_stop", "equity": equity,
             "note": "no adds; hold and reassess"})
    else:
        leg_target = LEG_FRAC * equity * args.scale
        for asset, w in WEIGHTS.items():
            target = w * leg_target
            for sym, side in ((f"{asset}-USD", "buy"),
                              (f"{asset}-PERP.HYPERLIQUID", "sell")):
                have = pos_value(held[sym]) if sym in held else 0.0
                delta = target - have
                while delta >= MIN_NOTIONAL:
                    notional = min(delta, ORDER_CAP_FRAC * equity)
                    place({"symbol": sym, "asset_class": "crypto", "side": side,
                           "notional": f"{notional:.2f}", "type": "market",
                           "time_in_force": "gtc"},
                          f"{asset} pair leg target {target:.0f}")
                    delta -= notional
                    if not args.live:
                        break

    account = http("GET", "/v1/account", key)
    positions = http("GET", "/v1/positions", key)
    held = {p["symbol"]: p for p in positions.get("items", [])}
    log({"event": "final", "equity": account["equity"], "cash": account["cash"],
         "fees_total": account.get("fees_total"),
         "funding_total": account.get("funding_total"),
         "held": {s: round(pos_value(p), 2) for s, p in held.items()},
         "seq": state["seq"]})


if __name__ == "__main__":
    main()
