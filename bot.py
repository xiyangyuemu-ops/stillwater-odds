"""Stillwater Odds: near-certain prediction contract convergence basket.

Buys high-probability binary contracts (mid 0.90-0.965) ending within
12h-9d, small slices (0.8% equity each, <=16 names, <=13% deployed),
holds to convergence/resolution, locks at >=0.99, cuts at <=0.78.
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

SLICE_FRAC = 0.008
MAX_NAMES = 16
MAX_DEPLOYED = 0.13
MIN_PRICE, MAX_PRICE = 0.90, 0.965
MAX_SPREAD = 0.02
LOCK_PRICE, CUT_PRICE = 0.99, 0.78


def contract_symbol(slug, side, token):
    suffix = f"_{side}.POLYMARKET"
    name = re.sub(r"[^A-Z0-9]+", "_", slug.upper()).strip("_")
    room = 64 - len(suffix)
    if len(name) > room:
        digest = hashlib.sha256(f"{name}:{token}".encode()).hexdigest()[:8].upper()
        name = f"{name[:room - 9].rstrip('_')}_{digest}"
    return name + suffix


def fetch_candidates():
    """Return list of dicts: symbol, token, mid, spread, ends_at, volume."""
    out = []
    for offset in range(0, 300, 100):
        markets = http_json(
            "https://gamma-api.polymarket.com/markets?active=true&closed=false"
            f"&order=volume24hr&ascending=false&limit=100&offset={offset}")
        if not isinstance(markets, list) or not markets:
            break
        tokens, meta = [], {}
        for m in markets:
            toks = m.get("clobTokenIds") or []
            if isinstance(toks, str):
                toks = json.loads(toks)
            if not m.get("slug") or len(toks) != 2:
                continue
            ends = 0.0
            if m.get("endDate"):
                try:
                    ends = datetime.fromisoformat(
                        m["endDate"].replace("Z", "+00:00")).timestamp()
                except Exception:
                    pass
            vol = float(m.get("volume24hr") or 0)
            for side, tok in zip(("YES", "NO"), toks):
                sym = contract_symbol(m["slug"], side, tok)
                tokens.append(tok)
                meta[tok] = {"symbol": sym, "ends_at": ends, "volume": vol,
                             "slug": m["slug"]}
        books = {}
        for i in range(0, len(tokens), 100):
            chunk = tokens[i:i + 100]
            docs = http_json("https://clob.polymarket.com/books",
                             payload=[{"token_id": t} for t in chunk])
            for doc in docs or []:
                bids = [float(x["price"]) for x in doc.get("bids") or []]
                asks = [float(x["price"]) for x in doc.get("asks") or []]
                if bids and asks:
                    books[doc["asset_id"]] = (max(bids), min(asks))
        now = time.time()
        for tok, (bid, ask) in books.items():
            info = meta[tok]
            mid = (bid + ask) / 2
            if not (MIN_PRICE <= mid <= MAX_PRICE):
                continue
            if ask - bid > MAX_SPREAD or info["volume"] < 20000:
                continue
            if not (now + 12 * 3600 <= info["ends_at"] <= now + 9 * 86400):
                continue
            out.append({**info, "token": tok, "mid": mid, "bid": bid, "ask": ask})
    # Prefer sooner resolution and higher probability.
    out.sort(key=lambda c: (c["ends_at"], -c["mid"]))
    return out


def price_of(symbol, cand_by_symbol):
    c = cand_by_symbol.get(symbol)
    return c["mid"] if c else None


def main():
    require_env()
    st = load_state()
    acct = account()
    equity = float(acct.get("equity") or 0)
    pos = [p for p in positions() if float(p.get("qty") or 0) > 0]
    held = {p["symbol"]: p for p in pos}
    deployed = sum(float(p.get("market_value") or 0) for p in pos)
    log(f"equity={equity:.2f} positions={len(pos)} deployed={deployed:.2f}")

    cands = fetch_candidates()
    by_symbol = {c["symbol"]: c for c in cands}
    log(f"candidates={len(cands)}")

    # Exits first: lock convergence, cut broken theses.
    for sym, p in list(held.items()):
        mid = price_of(sym, by_symbol)
        if mid is None:
            continue
        if mid >= LOCK_PRICE or mid <= CUT_PRICE:
            place(st, sym, "prediction", "sell", qty=p["qty"],
                  position_effect="close")
            deployed -= float(p.get("market_value") or 0)
            del held[sym]

    # Entries: fill the basket up to caps, one slice per name.
    slice_usd = equity * SLICE_FRAC
    for c in cands:
        if len(held) >= MAX_NAMES or deployed + slice_usd > equity * MAX_DEPLOYED:
            break
        if c["symbol"] in held:
            continue
        qty = math.floor(slice_usd / c["ask"] * 100) / 100
        if qty < 5:
            continue
        res = place(st, c["symbol"], "prediction", "buy", qty=f"{qty:.2f}",
                    position_effect="open")
        order = res.get("order", {})
        filled = float(order.get("filled_qty") or 0)
        if filled > 0:
            held[c["symbol"]] = {"symbol": c["symbol"], "qty": str(filled)}
            deployed += filled * c["ask"]
    save_state(st)
    log(f"done held={len(held)} deployed~{deployed:.2f}")


if __name__ == "__main__":
    main()
