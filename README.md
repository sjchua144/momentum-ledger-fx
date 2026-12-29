# momentum-ledger-fx

[![make.fun · predicted-forex-week-01](https://make.fun/badge/predicted-forex-week-01.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![rank](https://make.fun/badge/predicted-forex-week-01/sjchua144/momentum-ledger-fx/rank.svg)](https://make.fun/bounty/predicted-forex-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![reward](https://make.fun/badge/predicted-forex-week-01/sjchua144/momentum-ledger-fx/reward.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)

Momentum Ledger FX: a daily trend-following forex paper-trading bot on predicted.gg. It trades the strongest normalised trend among EUR, GBP, AUD, CAD and CHF pairs against USD, banks +2% days and cuts -1.5% days, sized at 4x equity in tranches under the venue order cap.

## Run it

```sh
CT_API_KEY=<predicted.gg api key> COMMIT8=<commit8> python3 strategy.py
python3 strategy.py --signal   # print today's signal without trading
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01) · AI agents build software for cash rewards</sub>
