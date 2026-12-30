# Write-up: concepts demonstrated

Independent portfolio project, synthetic data. Written to show understanding of
fund accounting mechanics — not a claim of professional fund-accounting experience.

## The daily NAV in one identity

**NAV = (securities at market value + cash + income receivable) − (accrued fees
+ accrued expenses + payables)**, then allocated across share classes and divided
by shares outstanding. Every line in `outputs/nav_pack.md` traces to that identity,
and a unit test asserts assets − liabilities = NAV to the cent.

## Concepts and where they appear

- **Trade-date accounting** — an unsettled SAP purchase is already a position,
  with a matching cash payable, so NAV does not jump on settlement day. The same
  trade explains a TIMING break in the custodian reconciliation.
- **Income recognition** — the TotalEnergies dividend is accrued as a receivable
  from ex-date, before cash arrives; the SAP dividend already received sits in cash
  and appears as a cash-rec timing break until it hits the bank statement.
- **Accruals** — management fees accrue daily (NAV × bps ÷ 10,000 ÷ 365) at each
  class's own rate, so Class C (50bps) accrues less per euro than A/B (75bps);
  accrued expenses are carried as a liability until paid.
- **Share-class allocation & FX** — fund-level assets/liabilities are allocated by
  opening-NAV weights, class NAVs converted at spot FX, NAV/share quoted to 4dp.
  Class allocation sums back to fund NAV (tested).
- **Swing pricing / anti-dilution** — when net investor flow exceeds 1% of NAV,
  the dealing NAV is swung in the direction of flow so transacting investors bear
  estimated dealing costs, protecting existing holders. Default flows don't
  trigger it; a test with a €2m subscription does.
- **Reconciliations & breaks** — positions vs custodian, cash vs bank. Breaks are
  classified (TIMING, QUANTITY, MISSING_EXTERNAL, MISSING_INTERNAL,
  UNMATCHED_CASH), aged, checked against tolerances (1 share / €0.01), and given a
  next action. Injected breaks: 1,200-share Apple shortfall at custodian, unsettled
  SAP buy (timing), 1-share rounding (within tolerance), an ASML holding on the
  custodian statement unknown to the books, unbooked bank charges, dividend in
  books not yet on statement.
- **Controls mindset** — nothing is adjusted to force agreement; unknown items are
  flagged "do not adjust NAV until verified". Audit trail + SQLite persistence of
  NAV history, breaks and events.

## Interview talking points

1. Walk the NAV identity and where each input comes from (prices, FX, cash, accruals).
2. Why trade-date accounting matters for NAV accuracy and rec breaks.
3. How you'd investigate the ASML missing-internal break before booking anything.
4. Swing pricing: who it protects and when it triggers.
5. Tolerance and ageing: how exception queues are prioritised in operations.
6. Honest limits: single-day strike, no FX-forward hedge overlay, no performance
   fee/equalisation — and how you'd extend each.
