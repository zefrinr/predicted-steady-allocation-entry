#!/usr/bin/env python3
"""Padang Steady Allocation: a low-variance US equities paper bot.

Modes
-----
Grader mode (no PREDICTED_API_KEY in the environment): copy the
PREDICTED.json sitting next to this file to /output/PREDICTED.json.

Live mode (PREDICTED_API_KEY set): trade the predicted.gg paper arena
toward modest fixed target weights in broad index ETFs, keeping most
of the account in cash.

Why this shape: the race is scored by MPPM at gamma=10 over daily
splits, which punishes variance hard and only pays above cash par.
So the bot holds a small, diversified index allocation (about a
quarter of equity), builds it in tranches, rebalances only on wide
drift, and otherwise sits still. Positions are held overnight on
purpose: flattening every close would pay the per-fill fee twice a
day and forfeit the overnight drift, while a quarter-weight index
book bounds gap risk to a fraction of the index move. A downtrend
guard halves the targets when the broad market's recent momentum is
deeply negative, and a drawdown guard cuts them further. Paper only;
no real money moves.
"""
import http.client
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request

API = "https://api.predicted.gg"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                         "Chrome/131 Safari/537.36"}

# symbol -> target fraction of equity in normal conditions
TARGETS = {"SPY": 0.16, "QQQ": 0.10}
TRANCHE_USD = 2200.0        # max notional per order while building up
MIN_GAP_USD = 400.0         # ignore gaps smaller than this (fee drag)
REBALANCE_BAND = 0.02       # after build-up, trade only past 2pp drift
CYCLE_SECONDS = 300
DOWNTREND_MOMENTUM = -0.04  # 5-session SPY momentum below this: halve
DRAWDOWN_CUT = 0.025        # equity drawdown past this: targets / 3


def env(name, default=""):
    return os.environ.get(name, default)


def request_json(url, key=None, payload=None):
    headers = dict(HEADERS)
    if key:
        headers["Authorization"] = "Bearer " + key
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    last_error = None
    for attempt in range(4):
        req = urllib.request.Request(
            url, data=data, headers=headers,
            method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 502, 503, 504):
                raise
            last_error = exc
        except (ConnectionError, TimeoutError, http.client.IncompleteRead,
                urllib.error.URLError) as exc:
            last_error = exc
        time.sleep(5 * (attempt + 1))
    raise last_error


def daily_closes(symbol):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{symbol}?range=1mo&interval=1d")
    chart = request_json(url)["chart"]["result"][0]
    return [c for c in chart["indicators"]["quote"][0]["close"] if c]


def load_state(path):
    try:
        with open(path) as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        state = {}
    state.setdefault("counter", 0)
    state.setdefault("peak_equity", 0.0)
    return state


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh)
    os.replace(tmp, path)


class Bot:
    def __init__(self, key):
        self.key = key
        self.commit8 = env("STEADY_COMMIT8")
        self.state_path = env("STEADY_STATE", "steady-state.json")
        self.deadline = float(env("STEADY_DEADLINE", "0"))
        self.state = load_state(self.state_path)

    def order_id(self):
        # Persist the counter before sending so a restart can never
        # reuse an id the arena may already have accepted.
        self.state["counter"] += 1
        save_state(self.state_path, self.state)
        n = self.state["counter"]
        return f"mf1.{self.commit8}.{n}" if self.commit8 else f"steady-{n}"

    def place(self, symbol, side, qty):
        body = {
            "client_order_id": self.order_id(),
            "symbol": symbol,
            "asset_class": "stock",
            "side": side,
            "qty": f"{qty:.8f}".rstrip("0").rstrip(".") or "0",
            "type": "market",
            "time_in_force": "gtc",
        }
        return request_json(API + "/v1/orders", key=self.key, payload=body)

    def held_quantities(self):
        data = request_json(API + "/v1/positions", key=self.key)
        items = data.get("items") or data.get("positions") or []
        held = {}
        for pos in items:
            qty = float(pos.get("qty", 0))
            if qty > 0:
                held[pos["symbol"]] = qty
        return held

    def exposure_scale(self, equity):
        """1.0 normally; smaller when the tape or our equity says so."""
        self.state["peak_equity"] = max(self.state["peak_equity"], equity)
        peak = self.state["peak_equity"]
        if peak and equity < peak * (1 - DRAWDOWN_CUT):
            print(f"drawdown guard: equity {equity:.2f} vs peak {peak:.2f}, "
                  "targets cut to 1/3", flush=True)
            return 1.0 / 3.0
        try:
            closes = daily_closes("SPY")
            if len(closes) >= 6:
                momentum = closes[-1] / closes[-6] - 1
                if momentum < DOWNTREND_MOMENTUM:
                    print(f"downtrend guard: SPY 5-session momentum "
                          f"{momentum:.2%}, targets halved", flush=True)
                    return 0.5
        except Exception as exc:
            print(f"momentum check failed, keeping full targets: {exc}",
                  flush=True)
        return 1.0

    def cycle(self):
        account = request_json(API + "/v1/account", key=self.key)
        equity = float(account["equity"])
        held = self.held_quantities()
        scale = self.exposure_scale(equity)
        for symbol, weight in TARGETS.items():
            try:
                price = daily_closes(symbol)[-1]
            except Exception as exc:
                print(f"quote {symbol} failed: {exc}", flush=True)
                continue
            target_usd = equity * weight * scale
            current_usd = held.get(symbol, 0.0) * price
            gap = target_usd - current_usd
            building = current_usd < equity * weight * 0.9
            threshold = MIN_GAP_USD if building else equity * REBALANCE_BAND
            if abs(gap) < threshold:
                continue
            notional = min(abs(gap), TRANCHE_USD)
            side = "buy" if gap > 0 else "sell"
            qty = notional / price
            print(f"{side} {symbol} ~${notional:.0f} "
                  f"(held ${current_usd:.0f}, target ${target_usd:.0f}, "
                  f"scale {scale:.2f})", flush=True)
            try:
                self.place(symbol, side, qty)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:200]
                print(f"{side} {symbol} refused HTTP {exc.code}: {detail}",
                      flush=True)
                if exc.code == 422:
                    # Market closed; nothing else will fill this cycle.
                    return
            except Exception as exc:
                print(f"{side} {symbol} failed: {exc}", flush=True)
        save_state(self.state_path, self.state)
        print(f"cycle done equity={equity:.2f} scale={scale:.2f} "
              f"held={sorted(held)}", flush=True)

    def run(self):
        while True:
            try:
                self.cycle()
            except Exception as exc:
                print(f"cycle error: {exc}", flush=True)
            if self.deadline and time.time() > self.deadline:
                print("deadline reached, stopping", flush=True)
                return
            time.sleep(CYCLE_SECONDS)


def grader_mode():
    here = os.path.dirname(os.path.abspath(__file__))
    os.makedirs("/output", exist_ok=True)
    shutil.copyfile(os.path.join(here, "PREDICTED.json"),
                    "/output/PREDICTED.json")
    print("PREDICTED.json copied to /output/PREDICTED.json")


def main():
    key = env("PREDICTED_API_KEY")
    if not key:
        grader_mode()
        return 0
    Bot(key).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
