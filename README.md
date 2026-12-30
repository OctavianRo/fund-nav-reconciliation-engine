# Investment Fund NAV & Reconciliation Engine

Independent portfolio project by **Octavian Rosca** — synthetic data only. Built to
demonstrate fund-accounting mechanics (daily NAV production and reconciliations)
ahead of fund-servicing roles. **This is not professional fund-accounting
experience** and makes no such claim; it is a working model of the concepts.

## What it does

A seeded synthetic UCITS-style fund (~€49m, base currency EUR) with:

- **Security master** — 10 securities (equities, bonds, ETFs) across EUR/USD/GBP/CHF/JPY
- **Trades & settlement** — T+2, trade-date accounting (unsettled buys recognised
  as positions with a cash payable)
- **Corporate actions** — dividend accrued as income receivable from ex-date; split handling
- **Prices & FX** — valuation at market price × spot FX into base currency
- **Cash ledger** — multi-currency cash, converted at spot
- **Accruals** — daily management-fee accrual per share class (own bps rate),
  accrued expenses, income receivable, payables
- **Share classes** — A (EUR), B (USD), C (GBP hedged); fund NAV allocated by
  opening-NAV weights, converted at spot, NAV per share to 4dp
- **Investor flows & swing pricing** — subscriptions/redemptions; dealing NAV
  swung ±15bps when net flow exceeds 1% of NAV (anti-dilution), disclosed in notes
- **Reconciliations** — positions vs custodian statement and cash vs bank
  statement, with break detection, classification
  (TIMING / QUANTITY / MISSING_EXTERNAL / MISSING_INTERNAL / UNMATCHED_CASH),
  ageing, quantity/amount tolerances and next actions
- **Audit trail & persistence** — every step logged; NAV history, breaks and
  audit trail persisted to SQLite (`data/fund_nav.db`)
- **Reports** — daily NAV pack, reconciliation summary, exceptions CSV, NAV JSON

## Architecture

```
src/fund_nav/engine.py   generator + NAV strike + reconciliations + reporting
run.py                   entry point: build fund, strike NAV, reconcile, report
tests/                   11 unit tests (identities, breaks, swing, accruals)
outputs/                 sample NAV pack / rec summary / exceptions / nav.json
docs/write-up.md         concepts demonstrated + interview talking points
docs/demo-script.md      5-minute walkthrough
```

Money uses `Decimal` throughout, rounded to cents at reporting boundaries;
NAV per share is quoted to 4 decimal places. Python standard library only.

## Run it

```bash
python3 run.py                              # NAV strike + recs + reports
python3 -m unittest discover -s tests -v    # 11 tests
# or: make run / make test
```

Sample output (30 Dec 2026 valuation): NAV **€49,055,126.02**;
Class A €98.6587, Class B $107.6277, Class C £101.8663 per share;
6 reconciliation breaks (5 outside tolerance), each classified with an action.

## Skills evidenced

Fund NAV production end-to-end (assets − liabilities, share-class allocation,
multi-currency conversion), accruals, trade-date vs settlement-date accounting,
income recognition, swing pricing, custodian/bank reconciliations with break
classification and ageing, tolerance-based exception management, audit trails,
Decimal money handling, deterministic synthetic-data generation, unit testing.

## Honest CV bullet (use only as written)

> Independent project: built a Python fund NAV & reconciliation engine modelling
> a multi-currency UCITS fund — daily NAV strike across three share classes,
> fee accruals, swing pricing, and custodian/cash reconciliations with break
> classification and ageing (synthetic data; 11 unit tests).

## Limitations / next steps

Single valuation day (no NAV history series yet), hedged class modelled without
FX-forward overlay, no performance fees, tax, or equalisation. Natural
extensions: multi-day NAV series with price/FX moves, realised/unrealised P&L,
forward FX hedging for Class C, and a tolerance-escalation workflow.
