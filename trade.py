"""Live driver for the Quiet Options Basket.

Modes:
  status  print equity, cash and open positions
  open    buy the long call/put basket once (refuses if already holding)
  check   trim 70% at +0.3% equity, trim 50% at -0.5%, otherwise hold
  final   close everything if equity beats the 100000 start, else hold

Defined risk only: this file never opens a short. The only sells are
fractions of long option positions the account already holds.
"""

import json
import math
import os
import subprocess
import sys

API = "https://api.predicted.gg/v1"
DERIBIT_BOOK = (
    "https://www.deribit.com/api/v2/public/"
    "get_book_summary_by_currency?currency=USDC&kind=option"
)
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.path.join(HERE, "..", "state")
START_EQUITY = 100000.0
EXPIRY_TAG = "29JAN27"
MAX_SPREAD = 0.05          # skip contracts quoted wider than 5% of mid
TARGET_PREMIUM = 110.0     # dollars of premium aimed at per order
MAX_PREMIUM = 180.0        # hard ceiling per order after step rounding

# coin -> (predicted underlying, quantity step, min qty, max qty)
COINS = {
    "BTC": ("BTC-USD", 0.01, 0.01, 0.05),
    "ETH": ("ETH-USD", 0.1, 0.1, 0.5),
}
STRIKE_OFFSETS = (-0.04, 0.0, 0.04)


def load_key():
    key = os.environ.get("CT_API_KEY", "").strip()
    if key:
        return key
    path = os.path.join(STATE_DIR, "agent-secret.json")
    with open(path, "r", encoding="utf-8") as handle:
        secret = json.load(handle)
    return secret["api_key"]


def load_commit8():
    path = os.path.join(STATE_DIR, "commit8.txt")
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read().strip()


def api(method, path, body=None):
    # curl rather than urllib: the instrument list is a large chunked
    # response and some proxies truncate it for Python's http client,
    # while curl reads it whole. The key travels only in the header.
    command = ["curl", "-sS", "-m", "60", "-w", "\n%{http_code}",
               "-X", method, "-H", "Authorization: Bearer " + load_key()]
    if body is not None:
        command += ["-H", "Content-Type: application/json",
                    "--data", json.dumps(body)]
    command.append(API + path)
    output = subprocess.check_output(command, text=True)
    text, _, code = output.rpartition("\n")
    try:
        return int(code), json.loads(text) if text.strip() else {}
    except json.JSONDecodeError:
        return int(code), {"raw": text[:300]}


def next_tag():
    """Return the next mf1.<commit8>.<n> client order id, persisted locally."""
    counter_path = os.path.join(STATE_DIR, "order-counter.txt")
    try:
        with open(counter_path, "r", encoding="utf-8") as handle:
            number = int(handle.read().strip() or "0")
    except (OSError, ValueError):
        number = 0
    number += 1
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(counter_path, "w", encoding="utf-8") as handle:
        handle.write(str(number))
    return f"mf1.{load_commit8()}.{number}"


def account():
    status, payload = api("GET", "/account")
    if status != 200:
        raise SystemExit(f"account read failed: {status} {payload}")
    return payload


def positions():
    status, payload = api("GET", "/positions")
    if status != 200:
        raise SystemExit(f"positions read failed: {status} {payload}")
    items = payload.get("items", []) if isinstance(payload, dict) else payload
    result = []
    for item in items or []:
        qty = 0.0
        for field in ("qty", "quantity", "size", "net_qty", "amount"):
            if item.get(field) is not None:
                qty = float(item[field])
                break
        if qty != 0:
            result.append({"symbol": item.get("symbol", "?"), "qty": qty,
                           "raw": item})
    return result


def fmt_qty(qty):
    text = f"{qty:.8f}".rstrip("0").rstrip(".")
    return text or "0"


def place(symbol, side, qty):
    order = {
        "client_order_id": next_tag(),
        "symbol": symbol,
        "asset_class": "option",
        "side": side,
        "type": "market",
        "qty": fmt_qty(qty),
        "time_in_force": "gtc",
    }
    status, payload = api("POST", "/orders", order)
    filled = ""
    if isinstance(payload, dict) and isinstance(payload.get("order"), dict):
        filled = payload["order"].get("filled_qty", "")
    print(f"{side} {fmt_qty(qty)} {symbol} tag={order['client_order_id']} "
          f"-> HTTP {status} filled_qty={filled}")
    if status >= 300:
        print("  refused:", json.dumps(payload)[:300])
    return status


def deribit_quotes():
    output = subprocess.check_output(
        ["curl", "-sS", "-m", "60", DERIBIT_BOOK], text=True)
    payload = json.loads(output)
    quotes = {}
    for row in payload.get("result", []):
        name = row.get("instrument_name", "")
        if EXPIRY_TAG not in name:
            continue
        bid, ask = row.get("bid_price"), row.get("ask_price")
        if not bid or not ask or ask <= bid:
            continue
        mid = (bid + ask) / 2.0
        quotes[name] = {
            "bid": float(bid), "ask": float(ask),
            "spread": (ask - bid) / mid,
            "spot": float(row.get("underlying_price") or 0),
        }
    return quotes


def listed_symbols(underlying):
    status, payload = api(
        "GET", f"/instruments?underlying={underlying}&asset_class=option&limit=500")
    if status != 200:
        raise SystemExit(f"instruments read failed: {status} {payload}")
    return {item["symbol"] for item in payload.get("items", [])}


def pick_contract(quotes, listed, coin, option_type, target_strike):
    """Nearest listed strike to the target with a tight enough spread."""
    best = None
    prefix = f"{coin}_USDC-{EXPIRY_TAG}-"
    for symbol, quote in quotes.items():
        if not symbol.startswith(prefix) or not symbol.endswith("-" + option_type):
            continue
        if symbol not in listed or quote["spread"] > MAX_SPREAD:
            continue
        strike = float(symbol[len(prefix):-2])
        distance = abs(strike - target_strike)
        if best is None or distance < best[0]:
            best = (distance, symbol, strike, quote)
    return best


def sized_qty(ask, step, low, high):
    qty = round((TARGET_PREMIUM / ask) / step) * step
    qty = max(low, min(high, qty))
    while qty > low and ask * qty > MAX_PREMIUM:
        qty = round(qty - step, 8)
    return round(qty, 8)


def mode_open():
    held = positions()
    if held:
        print(f"already holding {len(held)} position(s); open is a no-op")
        for pos in held:
            print(f"  {pos['symbol']} qty={fmt_qty(pos['qty'])}")
        return 0
    quotes = deribit_quotes()
    plan = []
    for coin, (underlying, step, low, high) in COINS.items():
        listed = listed_symbols(underlying)
        spots = [q["spot"] for name, q in quotes.items()
                 if name.startswith(coin + "_USDC-") and q["spot"] > 0]
        if not spots:
            print(f"no live quotes for {coin}; skipping coin")
            continue
        spot = sorted(spots)[len(spots) // 2]
        print(f"{coin} spot about {spot:.0f}")
        for option_type in ("C", "P"):
            for offset in STRIKE_OFFSETS:
                picked = pick_contract(
                    quotes, listed, coin, option_type, spot * (1 + offset))
                if picked is None:
                    print(f"  no tight {coin} {option_type} near "
                          f"{spot * (1 + offset):.0f}; skipped")
                    continue
                _, symbol, _, quote = picked
                if any(symbol == chosen for chosen, _, _ in plan):
                    # Two offsets can land on the same strike when the chain
                    # is coarse; buying it twice would double one leg and
                    # waste a fill slot, so keep only the first pick.
                    print(f"  {symbol} already in basket; duplicate skipped")
                    continue
                qty = sized_qty(quote["ask"], step, low, high)
                plan.append((symbol, qty, quote))
    total = sum(qty * quote["ask"] for _, qty, quote in plan)
    if total > 0.02 * START_EQUITY:
        # The whole point is a quiet basket: if live asks have ballooned
        # past 2% of the account, refuse rather than chase expensive vol.
        print(f"premium ${total:.0f} exceeds the 2% basket cap; not opening")
        return 1
    print(f"basket: {len(plan)} orders, about ${total:.0f} premium "
          f"({total / START_EQUITY * 100:.2f}% of account)")
    for symbol, qty, quote in plan:
        print(f"  {symbol} qty={fmt_qty(qty)} ask={quote['ask']} "
              f"spread={quote['spread'] * 100:.1f}% "
              f"premium~${qty * quote['ask']:.0f}")
    if len(plan) < 10:
        print("fewer than 10 tight contracts; not opening a thin basket")
        return 1
    for symbol, qty, _ in plan:
        place(symbol, "buy", qty)
    return 0


def step_for(symbol):
    if symbol.startswith("BTC_USDC-"):
        return 0.01
    if symbol.startswith("ETH_USDC-"):
        return 0.1
    return 1.0  # US listed options trade in whole contracts


def trim(fraction, allow_min_step):
    held = [pos for pos in positions() if pos["qty"] > 0]
    if not held:
        print("no long positions to trim")
        return 0
    for pos in held:
        step = step_for(pos["symbol"])
        qty = math.floor((pos["qty"] * fraction) / step) * step
        qty = round(qty, 8)
        if qty <= 0 and allow_min_step:
            qty = min(step, pos["qty"])
        if qty <= 0:
            print(f"  {pos['symbol']}: fraction rounds to zero, held")
            continue
        place(pos["symbol"], "sell", qty)
    return 0


def mode_check():
    equity = float(account()["equity"])
    change = equity / START_EQUITY - 1.0
    print(f"equity {equity:.2f} ({change * 100:+.3f}% vs start)")
    if change >= 0.003:
        print("up at least 0.3%: selling 70% of each long")
        return trim(0.70, allow_min_step=False)
    if change <= -0.005:
        print("down at least 0.5%: selling half of each long")
        return trim(0.50, allow_min_step=False)
    print("inside the band: holding")
    return 0


def mode_final():
    equity = float(account()["equity"])
    print(f"equity {equity:.2f} vs start {START_EQUITY:.0f}")
    if equity > START_EQUITY:
        print("above start: closing every long")
        return trim(1.0, allow_min_step=True)
    print("at or below start: holding the remaining contracts")
    return 0


def mode_status():
    info = account()
    print(f"equity {info.get('equity')} cash {info.get('cash')} "
          f"realized {info.get('realized_pnl')} "
          f"unrealized {info.get('unrealized_pnl')} fees {info.get('fees_total')}")
    held = positions()
    print(f"positions: {len(held)}")
    for pos in held:
        print(f"  {pos['symbol']} qty={fmt_qty(pos['qty'])} "
              f"{json.dumps(pos['raw'])[:240]}")
    return 0


MODES = {"status": mode_status, "open": mode_open,
         "check": mode_check, "final": mode_final}


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in MODES:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(MODES[sys.argv[1]]())
