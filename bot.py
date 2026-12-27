"""Stillwater Odds: near-certain prediction contract convergence basket.

Buys high-probability binary contracts (mid 0.84-0.99) that are actually
listed on predicted.gg, staged in small tranches (0.25% of equity per
tranche, up to 0.75% per name, <=32 names, <=16% deployed), holds to
convergence/resolution, locks at >=0.99, cuts at <=0.78.
Staged entries average the entry print and cap single-print slippage.
Designed for MPPM(gamma=10): steady small gains, capped left tail.
Run hourly from cron; idempotent.
"""
import hashlib
import json
import math
import re
import time
from datetime import datetime, timezone

from bot_common import (account, api, http_json, load_state, log, place,
                        positions, require_env, save_state)

TRANCHE_FRAC = 0.0025
TARGET_FRAC = 0.0075
MAX_NAMES = 32
MAX_DEPLOYED = 0.16
MIN_PRICE, MAX_PRICE = 0.84, 0.99
MAX_SPREAD = 0.02
LOCK_PRICE, CUT_PRICE = 0.99, 0.78
TRANCHE_GAP_SEC = 3 * 3600


def contract_symbol(slug, side, token):
    suffix = f"_{side}.POLYMARKET"
    name = re.sub(r"[^A-Z0-9]+", "_", slug.upper()).strip("_")
    room = 64 - len(suffix)
    if len(name) > room:
        digest = hashlib.sha256(f"{name}:{token}".encode()).hexdigest()[:8].upper()
        name = f"{name[:room - 9].rstrip('_')}_{digest}"
    return name + suffix


def listed_symbols():
    """Symbols actually tradable on predicted.gg (the orderable universe)."""
    res = api("/v1/instruments?asset_class=prediction"
              "&resolution_status=open&limit=500")
    items = res.get("items", res.get("instruments", []))
    return {i["symbol"] for i in items
            if i.get("tradable") and not i.get("close_only")}


def fetch_market(listed):
    """Scan Polymarket gamma; keep only listed symbols.

    Returns (candidates, price_by_symbol): candidates pass the entry
    filters; price_by_symbol covers every listed contract seen, so exit
    checks work even after a contract leaves the entry price band.
    """
    cands = []
    prices = {}
    now = time.time()
    for offset in range(0, 1000, 100):
        markets = http_json(
            "https://gamma-api.polymarket.com/markets?active=true&closed=false"
            f"&order=volume24hr&ascending=false&limit=100&offset={offset}")
        if not isinstance(markets, list) or not markets:
            break
        for m in markets:
            toks = m.get("clobTokenIds") or []
            outcome_prices = m.get("outcomePrices") or []
            if isinstance(toks, str):
                toks = json.loads(toks)
            if isinstance(outcome_prices, str):
                outcome_prices = json.loads(outcome_prices)
            if not m.get("slug") or len(toks) != 2 or len(outcome_prices) != 2:
                continue
            ends = 0.0
            if m.get("endDate"):
                try:
                    ends = datetime.fromisoformat(
                        m["endDate"].replace("Z", "+00:00")).timestamp()
                except Exception:
                    pass
            vol = float(m.get("volume24hr") or 0)
            spread = float(m.get("spread") or 0.01)
            for side, tok, p in zip(("YES", "NO"), toks, outcome_prices):
                symbol = contract_symbol(m["slug"], side, tok)
                if symbol not in listed:
                    continue
                mid = float(p)
                prices[symbol] = mid
                if vol < 20000 or spread > MAX_SPREAD:
                    continue
                if not (now + 6 * 3600 <= ends <= now + 400 * 86400):
                    continue
                if MIN_PRICE <= mid <= MAX_PRICE:
                    cands.append({"symbol": symbol, "token": tok, "mid": mid,
                                  "ask": min(0.999, mid + spread / 2),
                                  "ends_at": ends, "volume": vol,
                                  "slug": m["slug"]})
    cands.sort(key=lambda c: (c["ends_at"], -c["mid"]))
    return cands, prices


def main():
    require_env()
    st = load_state()
    last_add = st.setdefault("last_add", {})
    acct = account()
    equity = float(acct.get("equity") or 0)
    pos = [p for p in positions() if float(p.get("qty") or 0) > 0]
    held = {p["symbol"]: p for p in pos}
    deployed = sum(float(p.get("market_value") or 0) for p in pos)
    log(f"equity={equity:.2f} positions={len(pos)} deployed={deployed:.2f}")

    listed = listed_symbols()
    cands, prices = fetch_market(listed)
    log(f"listed={len(listed)} candidates={len(cands)}")

    # Exits first: lock convergence, cut broken theses. Price from the
    # unfiltered listed-symbol map, falling back to the position mark.
    for sym, p in list(held.items()):
        mid = prices.get(sym)
        if mid is None and p.get("mark_price"):
            mid = float(p["mark_price"])
        if mid is None:
            continue
        avg_cost = float(p.get("avg_cost") or 0)
        if (mid >= LOCK_PRICE and avg_cost <= 0.985) or mid <= CUT_PRICE:
            place(st, sym, "prediction", "sell", qty=p["qty"],
                  position_effect="close")
            deployed -= float(p.get("market_value") or 0)
            del held[sym]
            last_add.pop(sym, None)

    # Entries: staged tranches toward the per-name target, at most one
    # tranche per name per gap window, only while still in the band.
    tranche_usd = equity * TRANCHE_FRAC
    target_usd = equity * TARGET_FRAC
    now = time.time()
    for c in cands:
        if deployed + tranche_usd > equity * MAX_DEPLOYED:
            break
        sym = c["symbol"]
        current = float(held[sym].get("market_value") or 0) if sym in held else 0.0
        if sym not in held and len(held) >= MAX_NAMES:
            continue
        if current >= target_usd * 0.92:
            continue
        if now - float(last_add.get(sym) or 0) < TRANCHE_GAP_SEC:
            continue
        qty = math.floor(tranche_usd / c["ask"] * 100) / 100
        if qty < 5:
            continue
        res = place(st, sym, "prediction", "buy", qty=f"{qty:.2f}",
                    position_effect="open")
        order = res.get("order", {})
        filled = float(order.get("filled_qty") or 0)
        # predicted.gg settles orders asynchronously: place() routinely
        # returns status="accepted" with filled_qty=0. An accepted order
        # must still start the tranche-gap clock, otherwise the next run
        # re-adds the same name immediately and staging collapses.
        accepted = order.get("status") in ("accepted", "filled",
                                           "partially_filled")
        if accepted or filled > 0:
            booked_qty = filled if filled > 0 else qty
            last_add[sym] = now
            # Book the full tranche at the ask estimate until the async
            # fill lands in positions(); next run reconciles from venue
            # state, so this only bounds intra-run exposure and pacing.
            est_cost = booked_qty * c["ask"]
            if sym in held:
                held_qty = float(held[sym].get("qty") or 0)
                held[sym]["qty"] = str(held_qty + booked_qty)
                held[sym]["market_value"] = str(current + est_cost)
            else:
                held[sym] = {"symbol": sym, "qty": str(booked_qty),
                             "market_value": str(est_cost)}
            deployed += est_cost
            log(f"add {sym} qty={booked_qty:.2f} status={order.get('status')} "
                f"filled={filled:.2f} est_cost={est_cost:.2f}")
    save_state(st)
    log(f"done held={len(held)} deployed~{deployed:.2f}")


if __name__ == "__main__":
    main()
