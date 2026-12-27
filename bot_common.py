"""Shared predicted.gg client. HTTP via curl subprocess (stdlib only).

Env: CT_API_KEY, RACE_COMMIT8, BOT_STATE (state json path).
Every race order is tagged mf1.<commit8>.<n> with a persisted counter.
"""
import json
import os
import subprocess
import sys
import time

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "")
STATE_PATH = os.environ.get("BOT_STATE", "bot-state.json")


def http_json(url, payload=None, method=None, auth=False, timeout=40):
    cmd = ["curl", "-s", "-A", "curl/8.5.0", "--max-time", str(timeout)]
    if method:
        cmd += ["-X", method]
    if auth:
        cmd += ["-H", f"Authorization: Bearer {KEY}"]
    if payload is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(payload)]
    cmd.append(url)
    for attempt in range(3):
        r = subprocess.run(cmd, capture_output=True, text=True)
        try:
            return json.loads(r.stdout)
        except Exception:
            if attempt == 2:
                raise RuntimeError(f"bad response from {url}: {r.stdout[:200]} {r.stderr[:200]}")
            time.sleep(2 * (attempt + 1))


def api(path, payload=None, method=None):
    return http_json(API + path, payload=payload, method=method, auth=True)


def load_state():
    try:
        return json.load(open(STATE_PATH))
    except Exception:
        return {"seq": 0}


def save_state(st):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE_PATH)


def next_tag(st):
    st["seq"] = int(st.get("seq", 0)) + 1
    save_state(st)
    return f"mf1.{COMMIT8}.{st['seq']}"


def place(st, symbol, asset_class, side, qty=None, notional=None, otype="market",
          limit_price=None, stop_price=None, position_effect=None, tif="gtc"):
    body = {"client_order_id": next_tag(st), "symbol": symbol,
            "asset_class": asset_class, "side": side, "type": otype,
            "time_in_force": tif}
    if qty is not None:
        body["qty"] = str(qty)
    if notional is not None:
        body["notional"] = str(notional)
    if limit_price is not None:
        body["limit_price"] = str(limit_price)
    if stop_price is not None:
        body["stop_price"] = str(stop_price)
    if position_effect:
        body["position_effect"] = position_effect
    res = api("/v1/orders", payload=body)
    order = res.get("order", res)
    print(f"order {body['client_order_id']} {side} {symbol} qty={qty} notional={notional} "
          f"type={otype} -> status={order.get('status')} filled={order.get('filled_qty')} "
          f"avg={order.get('avg_fill_price') or order.get('fill_price')} err={res.get('code')}")
    return res


def account():
    return api("/v1/account")


def positions():
    return api("/v1/positions").get("items", [])


def open_orders():
    res = api("/v1/orders?status=open&limit=200")
    return res.get("items", res.get("orders", []))


def cancel(order_id):
    return api(f"/v1/orders/{order_id}", method="DELETE")


def log(msg):
    print(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), msg, flush=True)


def require_env():
    if not KEY or not COMMIT8:
        print("CT_API_KEY and RACE_COMMIT8 required", file=sys.stderr)
        raise SystemExit(2)
