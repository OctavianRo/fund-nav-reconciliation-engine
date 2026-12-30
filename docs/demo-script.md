# Demo script (5 minutes)

1. `python3 run.py` — point out NAV €49,055,126.02, three class NAVs/share,
   no swing (net flow €440k < 1% of NAV), 6 rec breaks.
2. Open `outputs/nav_pack.md` — walk assets → liabilities → NAV, then the
   share-class table and notes (trade-date accounting, dividend receivable).
3. Open `outputs/rec_summary.md` — classify each break out loud: Apple quantity,
   SAP timing (unsettled), bond-ETF rounding within tolerance, ASML
   missing-internal, bank charges unmatched, dividend timing.
4. `python3 -m unittest discover -s tests -v` — 11 tests: NAV identity,
   allocation sums, NAV/share identity, fee accrual, swing trigger, break
   detection/classification, clean rec = no breaks.
5. Close with limitations and extensions (multi-day series, hedge overlay,
   performance fees) — see README.
