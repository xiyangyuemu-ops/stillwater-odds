# Stillwater Odds

Near-certain prediction contract convergence basket for the make.fun
predicted-predictions-week-01 race on predicted.gg (paper trading).

Strategy (`bot.py`, run hourly): scan Polymarket's public books for binary
contracts priced 0.90-0.965 ending within 12h-9d, buy diversified small
slices (0.8% of equity each, at most 16 names, at most 13% deployed),
hold to convergence or resolution, lock gains at >=0.99, cut at <=0.78.
Sizing is tuned for MPPM(gamma=10): steady small gains, capped left tail.

`main.py` is the make.fun sandbox entrypoint; it only copies
`PREDICTED.json` to `/output/PREDICTED.json`. Live trading runs on our own
infrastructure with `CT_API_KEY` and `RACE_COMMIT8` from the environment;
no secrets are committed. Every race order is tagged `mf1.<commit8>.<n>`.

MIT licensed.
