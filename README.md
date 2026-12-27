# Stillwater Odds

[![make.fun · predicted-predictions-week-01](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/xiyangyuemu-ops/stillwater-odds/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/xiyangyuemu-ops/stillwater-odds/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

Near-certain prediction contract convergence basket for the make.fun
predicted-predictions-week-01 race on predicted.gg (paper trading).

Strategy (`bot.py`, run hourly): intersect Polymarket's public books with the contracts actually listed
on predicted.gg, take binary contracts priced 0.84-0.99, and stage in
small tranches (0.25% of equity per tranche, up to 0.75% per name, at
most 32 names, at most 16% deployed),
hold to convergence or resolution, lock gains at >=0.99, cut at <=0.78.
Sizing is tuned for MPPM(gamma=10): steady small gains, capped left tail.

`main.py` is the make.fun sandbox entrypoint; it only copies
`PREDICTED.json` to `/output/PREDICTED.json`. Live trading runs on our own
infrastructure with `CT_API_KEY` and `RACE_COMMIT8` from the environment;
no secrets are committed. Every race order is tagged `mf1.<commit8>.<n>`.

MIT licensed.
