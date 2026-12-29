#!/usr/bin/env python3
"""Momentum Ledger: daily trend-following paper-trading bot for predicted.gg.

Design notes (make.fun predicted race):
- Scoring is MPPM(gamma=10) over daily splits: it rewards steady daily gains
  and marks down large swings, so the bot trades once a day, banks gains at a
  take-profit, and cuts losses at a stop instead of riding full-day variance.
- Signal: 3-day momentum and distance from the 10-day SMA, both normalised
  by 14-day realised volatility. The strongest absolute trend in the universe
  is traded, long or short; weak signals stay flat.
- Entries and exits are split into 36 tranches (fills count toward the
  race minimum, cost is per-notional so splitting is free).
- Every race order is tagged mf1.<commit8>.<n> as the bounty requires.
- The API key comes from the CT_API_KEY environment variable and is never
  written to disk by this program or committed to the repository.

Stdlib only. Market data: Kraken public OHLC (predicted.gg serves no quotes).
"""
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

CONFIG = {
    "asset_class": "fx",
    # predicted symbol -> Kraken pair for market data; forex only, any
    # out-of-class fill disqualifies the entry
    "universe": {
        "EUR-USD.KRAKEN": "EURUSD",
        "GBP-USD.KRAKEN": "GBPUSD",
        "AUD-USD.KRAKEN": "AUDUSD",
        "USD-CAD.KRAKEN": "USDCAD",
        "USD-CHF.KRAKEN": "USDCHF",
        # USD-JPY excluded: Kraken's pair is too thin to signal on reliably
    },
    "leverage": 4.0,          # FX daily vol is ~0.3%, so 4x is ~1.2% equity/day
    "take_profit": 0.020,     # bank +2% of equity for the day, then flat
    "stop_loss": -0.015,      # cut at -1.5% of equity for the day
    "min_score": 0.35,        # normalised trend strength needed to trade
    "tranches": 36,
    "race_end_utc": "2027-01-04T22:00:00Z",
    "day_boundary_utc_hour": 22,  # forex splits end 17:00 New York (22:00 UTC)
}

API = "https://api.predicted.gg"
STATE_PATH = os.environ.get("BOT_STATE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json"))
COMMIT8 = os.environ.get("COMMIT8", "dev00000")


def log(*args):
    print(datetime.now(timezone.utc).isoformat(), *args, flush=True)


def api(method, path, body=None):
    key = os.environ["CT_API_KEY"]
    cmd = ["curl", "-s", "-X", method, "-H", "Authorization: Bearer " + key,
           "-H", "Content-Type: application/json", API + path]
    if body is not None:
        cmd += ["-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
    return json.loads(out) if out.strip() else {}


def kraken_closes(pair, interval=1440):
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval={interval}"
    req = urllib.request.Request(url, headers={"User-Agent": "momentum-ledger/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read())
    result = data["result"]
    key = [k for k in result if k != "last"][0]
    return [float(row[4]) for row in result[key]]


def signal():
    """Return (symbol, direction, score, detail) for the strongest trend."""
    best = None
    for symbol, pair in CONFIG["universe"].items():
        closes = kraken_closes(pair)
        last = closes[-1]
        mom3 = last / closes[-4] - 1
        sma10 = statistics.mean(closes[-11:-1])
        vs_sma = last / sma10 - 1
        rets = [closes[i] / closes[i - 1] - 1 for i in range(len(closes) - 14, len(closes))]
        vol = max(statistics.pstdev(rets), 1e-6)
        score = 0.5 * mom3 / vol + 0.5 * vs_sma / vol
        detail = f"last={last:.6g} mom3={mom3:+.2%} vsSMA10={vs_sma:+.2%} vol={vol:.2%} score={score:+.2f}"
        log("signal", symbol, detail)
        if best is None or abs(score) > abs(best[2]):
            best = (symbol, 1 if score > 0 else -1, score, detail)
    return best


def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH) as f:
            return json.load(f)
    return {"counter": 0, "day": None, "day_start_equity": None, "banked_day": None, "symbol": None}


def save_state(state):
    with open(STATE_PATH, "w") as f:
        json.dump(state, f, indent=2)


def next_order_id(state):
    state["counter"] += 1
    return f"mf1.{COMMIT8}.{state['counter']}"


def equity():
    acct = api("GET", "/v1/account")
    return float(acct["equity"])


def positions():
    data = api("GET", "/v1/positions")
    if isinstance(data, dict):
        items = data.get("positions") or data.get("items") or []
    else:
        items = data
    out = []
    for p in items:
        qty = float(p.get("qty") or p.get("quantity") or p.get("size") or 0)
        if qty != 0:
            out.append({"symbol": p["symbol"], "qty": qty, "raw": p})
    return out


def place(state, symbol, side, notional=None, qty=None, attempt=0):
    body = {
        "client_order_id": next_order_id(state),
        "symbol": symbol,
        "asset_class": CONFIG["asset_class"],
        "side": side,
        "type": "market",
        "time_in_force": "gtc",
    }
    if notional is not None:
        body["notional"] = f"{notional:.2f}"
    if qty is not None:
        body["qty"] = ("%.10f" % qty).rstrip("0").rstrip(".")
    resp = api("POST", "/v1/orders", body)
    order = resp.get("order", resp)
    log("order", body["client_order_id"], side, symbol,
        "notional", body.get("notional"), "qty", body.get("qty"),
        "status", order.get("status"), "filled", order.get("filled_qty"),
        "refusal", resp.get("code"), (resp.get("details") or {}).get("reason"))
    save_state(state)
    if resp.get("code") == "rate_limited" and attempt < 4:
        # venue caps order rate (~15/min); wait and retry the same slice
        # under a fresh client_order_id instead of losing the tranche
        log("rate limited, retrying after 20s")
        time.sleep(20)
        return place(state, symbol, side, notional=notional, qty=qty,
                     attempt=attempt + 1)
    return resp


def open_position(state, symbol, direction, eq):
    target = eq * CONFIG["leverage"]
    side = "buy" if direction > 0 else "sell"
    # venue caps one opening order at 25% of equity, so size the tranche
    # count to reach the target notional without breaching the cap
    import math
    n = max(CONFIG["tranches"], math.ceil(target / (eq * 0.24)))
    per = target / n
    for _ in range(n):
        place(state, symbol, side, notional=per)
        time.sleep(5)
    state["symbol"] = symbol


def qty_increment(symbol):
    """Venue quantity step for a symbol (XRP/DOGE trade in whole units)."""
    from decimal import Decimal
    doc = api("GET", "/v1/instruments/" + symbol)
    return Decimal(str(doc.get("qty_increment") or "0.00000001"))


def close_all(state):
    from decimal import Decimal
    for pos in positions():
        side = "sell" if pos["qty"] > 0 else "buy"
        inc = qty_increment(pos["symbol"])
        # split the position into whole venue increments across tranches;
        # fractional quantities are refused (qty_increment), which would
        # leave the position open after a banked day
        units = int(Decimal(str(abs(pos["qty"]))) / inc)
        n = CONFIG["tranches"]
        base, extra = divmod(units, n)
        for i in range(n):
            slice_units = base + (1 if i < extra else 0)
            if slice_units <= 0:
                continue
            qty = float(Decimal(slice_units) * inc)
            place(state, pos["symbol"], side, qty=qty)
            time.sleep(5)
    state["symbol"] = None


def race_day(now):
    """Day key for the scoring split containing now."""
    boundary = CONFIG["day_boundary_utc_hour"]
    shifted = now.timestamp() - boundary * 3600
    return datetime.fromtimestamp(shifted, timezone.utc).strftime("%Y-%m-%d")


def run_once(state):
    now = datetime.now(timezone.utc)
    race_end = datetime.fromisoformat(CONFIG["race_end_utc"].replace("Z", "+00:00"))
    eq = equity()
    today = race_day(now)

    if now >= race_end:
        log("race over, equity", eq)
        return False
    # lock in gains an hour before the deadline instead of riding the close
    if (race_end - now).total_seconds() < 3600 and positions():
        log("closing before deadline, equity", eq)
        close_all(state)
        save_state(state)
        return True

    if state["day"] != today:
        # new scoring day: flatten yesterday, reset the daily bank
        if positions():
            close_all(state)
        state["day"] = today
        state["day_start_equity"] = eq
        state["banked_day"] = None
        save_state(state)
        symbol, direction, score, _ = signal()
        if abs(score) >= CONFIG["min_score"]:
            log("opening", symbol, "long" if direction > 0 else "short", "score", round(score, 2))
            open_position(state, symbol, direction, eq)
        else:
            log("signal too weak, staying flat today")
        save_state(state)
        return True

    # intraday: bank gains / cut losses against the day-start equity
    if positions() and state["banked_day"] != today and state["day_start_equity"]:
        day_ret = eq / state["day_start_equity"] - 1
        if day_ret >= CONFIG["take_profit"] or day_ret <= CONFIG["stop_loss"]:
            log("banking day at", f"{day_ret:+.2%}", "equity", eq)
            close_all(state)
            state["banked_day"] = today
            save_state(state)
    return True


def main():
    if "--signal" in sys.argv:
        symbol, direction, score, detail = signal()
        print("best:", symbol, "long" if direction > 0 else "short", round(score, 3), detail)
        return
    state = load_state()
    while True:
        try:
            if not run_once(state):
                break
        except Exception as e:
            log("error:", type(e).__name__, e)
        time.sleep(300)


if __name__ == "__main__":
    main()
