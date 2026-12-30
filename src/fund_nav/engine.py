"""
Investment Fund NAV & Reconciliation Engine.

Independent portfolio project using synthetic data only. It demonstrates the
core mechanics of fund accounting: security master, trades, corporate actions,
prices/FX, cash ledger, fee/expense accruals, income, subscriptions and
redemptions, a daily NAV strike allocated across share classes/currencies,
swing-pricing note, and position/cash reconciliations against custodian and
bank statements with break detection, classification, ageing and tolerances.

Money is handled with Decimal and rounded to cents at reporting boundaries.
Base currency: EUR.
"""
from __future__ import annotations

import csv
import json
import random
import sqlite3
from dataclasses import dataclass, field, asdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

CENT = Decimal("0.01")
SHARE = Decimal("0.0001")


def D(x) -> Decimal:
    return Decimal(str(x))


def money(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


# --------------------------------------------------------------------------- #
# Reference / master data
# --------------------------------------------------------------------------- #
@dataclass
class Security:
    isin: str
    name: str
    asset_class: str          # Equity / Bond / ETF
    currency: str
    country: str


@dataclass
class ShareClass:
    code: str
    currency: str
    shares_outstanding: Decimal
    opening_nav_base: Decimal   # EUR, used for allocation weights
    management_fee_bps: int
    hedged: bool = False


@dataclass
class Trade:
    trade_date: date
    settle_date: date
    isin: str
    side: str                 # BUY / SELL
    quantity: Decimal
    price: Decimal            # in security currency
    currency: str
    broker: str


@dataclass
class CorporateAction:
    ex_date: date
    isin: str
    kind: str                 # DIVIDEND / SPLIT
    amount_per_share: Decimal = Decimal("0")   # dividend, security currency
    split_ratio: Decimal = Decimal("1")        # e.g. 2 for 2-for-1


@dataclass
class CashEntry:
    entry_date: date
    currency: str
    amount: Decimal           # signed, in entry currency
    description: str
    reference: str


@dataclass
class InvestorFlow:
    flow_date: date
    share_class: str
    kind: str                 # SUBSCRIPTION / REDEMPTION
    amount_base: Decimal      # EUR cash amount (positive)


@dataclass
class AuditEvent:
    when: str
    event: str
    detail: str


@dataclass
class Fund:
    name: str
    base_currency: str
    valuation_date: date
    securities: dict[str, Security]
    positions: dict[str, Decimal]          # isin -> quantity held (internal books)
    prices: dict[str, Decimal]             # isin -> price in security currency
    fx_to_base: dict[str, Decimal]         # currency -> EUR per 1 unit
    cash: list[CashEntry]
    trades: list[Trade]
    corporate_actions: list[CorporateAction]
    share_classes: list[ShareClass]
    flows: list[InvestorFlow]
    accrued_fees_base: Decimal = Decimal("0")
    accrued_expenses_base: Decimal = Decimal("0")
    income_receivable_base: Decimal = Decimal("0")
    payables_base: Decimal = Decimal("0")
    audit: list[AuditEvent] = field(default_factory=list)

    def log(self, event: str, detail: str) -> None:
        self.audit.append(AuditEvent(self.valuation_date.isoformat(), event, detail))

    def to_base(self, amount: Decimal, currency: str) -> Decimal:
        return amount * self.fx_to_base[currency]


# --------------------------------------------------------------------------- #
# Synthetic fund generator (seeded, deterministic)
# --------------------------------------------------------------------------- #
SECURITY_MASTER = [
    Security("IE00B4L5Y983", "iShares Core MSCI World UCITS ETF", "ETF", "USD", "IE"),
    Security("US0378331005", "Apple Inc", "Equity", "USD", "US"),
    Security("US5949181045", "Microsoft Corp", "Equity", "USD", "US"),
    Security("GB00B03MLX29", "Shell plc", "Equity", "GBP", "GB"),
    Security("DE0007164600", "SAP SE", "Equity", "EUR", "DE"),
    Security("FR0000120271", "TotalEnergies SE", "Equity", "EUR", "FR"),
    Security("IE00B3F81R35", "iShares Core Euro Govt Bond UCITS ETF", "Bond", "EUR", "IE"),
    Security("US912828ZT81", "US Treasury 4.25% 2031", "Bond", "USD", "US"),
    Security("CH0038863350", "Nestle SA", "Equity", "CHF", "CH"),
    Security("JP3633400001", "Toyota Motor Corp", "Equity", "JPY", "JP"),
]

BASE_PRICES = {
    "IE00B4L5Y983": "92.40", "US0378331005": "227.50", "US5949181045": "428.10",
    "GB00B03MLX29": "26.85", "DE0007164600": "238.60", "FR0000120271": "62.30",
    "IE00B3F81R35": "118.75", "US912828ZT81": "99.20", "CH0038863350": "88.40",
    "JP3633400001": "3120",
}

FX_TO_EUR = {  # EUR per 1 unit of currency
    "EUR": Decimal("1"), "USD": Decimal("0.92"), "GBP": Decimal("1.17"),
    "CHF": Decimal("1.05"), "JPY": Decimal("0.0061"),
}


def build_synthetic_fund(seed: int = 42, valuation_date: date = date(2026, 12, 30)) -> Fund:
    """Create a deterministic synthetic UCITS-style fund (~EUR 50m)."""
    rng = random.Random(seed)
    securities = {s.isin: s for s in SECURITY_MASTER}
    prices = {k: D(v) for k, v in BASE_PRICES.items()}

    # Positions sized to roughly EUR 46m of securities.
    target_weights = {
        "IE00B4L5Y983": 0.24, "US0378331005": 0.13, "US5949181045": 0.14,
        "GB00B03MLX29": 0.06, "DE0007164600": 0.08, "FR0000120271": 0.06,
        "IE00B3F81R35": 0.12, "US912828ZT81": 0.09, "CH0038863350": 0.05,
        "JP3633400001": 0.03,
    }
    securities_value_target = Decimal("46000000")
    positions: dict[str, Decimal] = {}
    for isin, w in target_weights.items():
        sec = securities[isin]
        price_base = prices[isin] * FX_TO_EUR[sec.currency]
        qty = (securities_value_target * D(w) / price_base).quantize(Decimal("1"))
        positions[isin] = qty

    # Recent trades (T+2 settlement); one unsettled buy creates a payable.
    trades = [
        Trade(valuation_date - timedelta(days=4), valuation_date - timedelta(days=2),
              "US0378331005", "BUY", Decimal("1200"), Decimal("224.10"), "USD", "Broker A"),
        Trade(valuation_date - timedelta(days=3), valuation_date - timedelta(days=1),
              "GB00B03MLX29", "SELL", Decimal("8000"), Decimal("26.40"), "GBP", "Broker B"),
        Trade(valuation_date - timedelta(days=1), valuation_date + timedelta(days=1),
              "DE0007164600", "BUY", Decimal("1500"), Decimal("236.90"), "EUR", "Broker A"),
    ]

    # Corporate actions: a dividend (income receivable) and a stock split.
    corporate_actions = [
        CorporateAction(valuation_date - timedelta(days=2), "FR0000120271",
                        "DIVIDEND", amount_per_share=Decimal("0.79")),
        CorporateAction(valuation_date - timedelta(days=6), "JP3633400001",
                        "SPLIT", split_ratio=Decimal("1")),  # recorded, no-op ratio in sample
    ]
    dividend_receivable = money(
        positions["FR0000120271"] * Decimal("0.79") * FX_TO_EUR["EUR"])

    # Cash ledger across currencies (~EUR 3.4m equivalent).
    cash = [
        CashEntry(valuation_date - timedelta(days=5), "EUR", Decimal("1850000"), "Opening cash", "CASH-EUR-001"),
        CashEntry(valuation_date - timedelta(days=2), "EUR", Decimal("420000"), "Subscription settlement", "SUB-1042"),
        CashEntry(valuation_date - timedelta(days=1), "USD", Decimal("860000"), "USD cash account", "CASH-USD-001"),
        CashEntry(valuation_date - timedelta(days=1), "GBP", Decimal("310000"), "GBP cash account", "CASH-GBP-001"),
        CashEntry(valuation_date, "EUR", Decimal("-18500"), "Audit fee payment", "EXP-221"),
        CashEntry(valuation_date, "EUR", Decimal("12600"), "Dividend received (SAP)", "DIV-SAP-07"),
    ]

    share_classes = [
        ShareClass("A", "EUR", Decimal("285000"), Decimal("28500000"), 75),
        ShareClass("B", "USD", Decimal("148500"), Decimal("14904000"), 75),
        ShareClass("C", "GBP", Decimal("52300"), Decimal("6318000"), 50, hedged=True),
    ]

    flows = [
        InvestorFlow(valuation_date, "A", "SUBSCRIPTION", Decimal("650000")),
        InvestorFlow(valuation_date, "B", "REDEMPTION", Decimal("210000")),
    ]

    # Unsettled buy payable (trade-date accounting: position recognised,
    # cash payable until settlement).
    unsettled = trades[-1]
    payable = money(unsettled.quantity * unsettled.price * FX_TO_EUR[unsettled.currency])

    fund = Fund(
        name="Synthetic Global Equity UCITS (portfolio project)",
        base_currency="EUR",
        valuation_date=valuation_date,
        securities=securities,
        positions=positions,
        prices=prices,
        fx_to_base=dict(FX_TO_EUR),
        cash=cash,
        trades=trades,
        corporate_actions=corporate_actions,
        share_classes=share_classes,
        flows=flows,
        accrued_fees_base=Decimal("0"),        # accrued in strike_nav
        accrued_expenses_base=Decimal("41250"),
        income_receivable_base=dividend_receivable,
        payables_base=payable,
    )
    fund.log("FUND_BUILT", f"Synthetic fund generated with seed {seed}; "
                           f"{len(positions)} positions, {len(share_classes)} share classes.")
    # Small deterministic price jitter record for audit realism.
    fund.log("PRICES_LOADED", f"Prices loaded for {len(prices)} securities; "
                              f"FX rates for {len(FX_TO_EUR)} currencies. "
                              f"(rng check {rng.random():.4f})")
    return fund


# --------------------------------------------------------------------------- #
# NAV strike
# --------------------------------------------------------------------------- #
@dataclass
class NavResult:
    valuation_date: str
    securities_value_base: Decimal
    cash_base: Decimal
    income_receivable_base: Decimal
    total_assets_base: Decimal
    accrued_fees_base: Decimal
    accrued_expenses_base: Decimal
    payables_base: Decimal
    total_liabilities_base: Decimal
    nav_base: Decimal
    class_results: list[dict]
    net_flow_base: Decimal
    swing_applied: bool
    swing_factor_bps: int
    notes: list[str]


def daily_fee_accrual(nav_before_fees: Decimal, fee_bps: int) -> Decimal:
    """One day of management-fee accrual: NAV * bps / 10,000 / 365."""
    return money(nav_before_fees * D(fee_bps) / Decimal("10000") / Decimal("365"))


def strike_nav(fund: Fund, swing_threshold_pct: Decimal = Decimal("0.01"),
               swing_factor_bps: int = 15) -> NavResult:
    """Strike the daily NAV and allocate it across share classes.

    Allocation: fund-level assets/liabilities are allocated to classes by
    opening-NAV weights; class-specific management fees accrue at each
    class's own rate. Class NAVs are then converted at spot FX into class
    currency and divided by shares outstanding.

    Swing pricing: if |net investor flow| exceeds the threshold (% of NAV),
    the dealing NAV per share is swung by the swing factor in the direction
    of the net flow (anti-dilution), and this is disclosed in the notes.
    """
    notes: list[str] = []

    securities_value = money(sum(
        (qty * fund.prices[isin] * fund.fx_to_base[fund.securities[isin].currency]
         for isin, qty in fund.positions.items()), Decimal("0")))
    cash_base = money(sum((fund.to_base(c.amount, c.currency) for c in fund.cash),
                          Decimal("0")))
    total_assets = money(securities_value + cash_base + fund.income_receivable_base)

    nav_before_fees = total_assets - fund.accrued_expenses_base - fund.payables_base

    opening_total = sum((sc.opening_nav_base for sc in fund.share_classes), Decimal("0"))
    class_results: list[dict] = []
    total_fees = Decimal("0")
    for sc in fund.share_classes:
        weight = sc.opening_nav_base / opening_total
        class_nav_before_fee = nav_before_fees * weight
        fee = daily_fee_accrual(class_nav_before_fee, sc.management_fee_bps)
        total_fees += fee
        class_nav_base = money(class_nav_before_fee - fee)
        class_nav_ccy = money(class_nav_base / fund.fx_to_base[sc.currency])
        nav_per_share = (class_nav_ccy / sc.shares_outstanding).quantize(
            SHARE, rounding=ROUND_HALF_UP)
        class_results.append({
            "share_class": sc.code,
            "currency": sc.currency,
            "hedged": sc.hedged,
            "allocation_weight_pct": float((weight * 100).quantize(CENT)),
            "management_fee_bps": sc.management_fee_bps,
            "daily_fee_accrual_base": str(fee),
            "class_nav_base_eur": str(class_nav_base),
            "class_nav_class_ccy": str(class_nav_ccy),
            "shares_outstanding": str(sc.shares_outstanding),
            "nav_per_share": str(nav_per_share),
        })

    total_liabilities = money(total_fees + fund.accrued_expenses_base + fund.payables_base)
    nav_base = money(total_assets - total_liabilities)

    # Investor flows and swing pricing.
    net_flow = sum((f.amount_base if f.kind == "SUBSCRIPTION" else -f.amount_base
                    for f in fund.flows), Decimal("0"))
    swing_applied = nav_base > 0 and abs(net_flow) > nav_base * swing_threshold_pct
    if swing_applied:
        direction = "up (net subscriptions)" if net_flow > 0 else "down (net redemptions)"
        notes.append(
            f"Swing pricing applied: net flow EUR {money(net_flow):,} exceeds "
            f"{swing_threshold_pct * 100}% of NAV; dealing NAV swung {direction} "
            f"by {swing_factor_bps} bps to protect existing investors from "
            f"transaction-cost dilution.")
        factor = Decimal("1") + (D(swing_factor_bps) / Decimal("10000")
                                  if net_flow > 0 else -D(swing_factor_bps) / Decimal("10000"))
        for cr in class_results:
            cr["dealing_nav_per_share_swung"] = str(
                (D(cr["nav_per_share"]) * factor).quantize(SHARE, rounding=ROUND_HALF_UP))
    else:
        notes.append(
            f"No swing: net flow EUR {money(net_flow):,} within "
            f"{swing_threshold_pct * 100}% of NAV threshold.")

    notes.append("Trade-date accounting: unsettled purchases recognised as "
                 "positions with a corresponding cash payable until settlement.")
    notes.append("Dividend income accrued as receivable from ex-date.")
    fund.log("NAV_STRUCK", f"NAV EUR {nav_base:,} on {fund.valuation_date}; "
                           f"swing_applied={swing_applied}.")

    return NavResult(
        valuation_date=fund.valuation_date.isoformat(),
        securities_value_base=securities_value,
        cash_base=cash_base,
        income_receivable_base=fund.income_receivable_base,
        total_assets_base=total_assets,
        accrued_fees_base=money(total_fees),
        accrued_expenses_base=fund.accrued_expenses_base,
        payables_base=fund.payables_base,
        total_liabilities_base=total_liabilities,
        nav_base=nav_base,
        class_results=class_results,
        net_flow_base=money(net_flow),
        swing_applied=swing_applied,
        swing_factor_bps=swing_factor_bps if swing_applied else 0,
        notes=notes,
    )


# --------------------------------------------------------------------------- #
# Reconciliations
# --------------------------------------------------------------------------- #
@dataclass
class Break:
    rec_type: str            # POSITION / CASH
    reference: str
    description: str
    internal: str
    external: str
    difference: str
    classification: str      # TIMING / QUANTITY / PRICE / MISSING_EXTERNAL / MISSING_INTERNAL / UNMATCHED_CASH
    age_days: int
    within_tolerance: bool
    action: str


def custodian_statement(fund: Fund) -> dict[str, Decimal]:
    """Simulated custodian holdings with deliberately injected breaks."""
    stmt = dict(fund.positions)
    # Break 1: custodian shows fewer Apple shares (unsettled / corporate action query).
    stmt["US0378331005"] = stmt["US0378331005"] - Decimal("1200")
    # Break 2: custodian missing the unsettled SAP buy (settlement timing).
    stmt["DE0007164600"] = stmt["DE0007164600"] - Decimal("1500")
    # Break 3: small rounding difference within tolerance on the bond ETF.
    stmt["IE00B3F81R35"] = stmt["IE00B3F81R35"] + Decimal("1")
    # Break 4: security on custodian statement not in internal books.
    stmt["NL0010273215"] = Decimal("4000")  # ASML, unknown to books
    return stmt


def reconcile_positions(fund: Fund, custodian: dict[str, Decimal],
                        qty_tolerance: Decimal = Decimal("1")) -> list[Break]:
    breaks: list[Break] = []
    for isin in sorted(set(fund.positions) | set(custodian)):
        internal = fund.positions.get(isin)
        external = custodian.get(isin)
        name = fund.securities[isin].name if isin in fund.securities else "Unknown security"
        if internal is not None and external is not None:
            diff = internal - external
            if diff == 0:
                continue
            within = abs(diff) <= qty_tolerance
            # Unsettled trade explains a difference equal to its quantity.
            unsettled = [t for t in fund.trades
                         if t.isin == isin and t.settle_date > fund.valuation_date]
            if unsettled and abs(diff) == unsettled[0].quantity:
                classification, age = "TIMING", (fund.valuation_date - unsettled[0].trade_date).days
                action = "Monitor to settlement date; no adjustment."
            elif within:
                classification, age = "QUANTITY", 0
                action = "Within tolerance; log and clear next cycle."
            else:
                classification, age = "QUANTITY", 3
                action = "Query custodian; check corporate actions and unsettled trades."
            breaks.append(Break("POSITION", isin, name, str(internal), str(external),
                                str(diff), classification, age, within, action))
        elif internal is not None:
            breaks.append(Break("POSITION", isin, name, str(internal), "—",
                                str(internal), "MISSING_EXTERNAL", 2, False,
                                "Confirm delivery with broker/custodian."))
        else:
            breaks.append(Break("POSITION", isin, name, "—", str(external),
                                str(-external), "MISSING_INTERNAL", 5, False,
                                "Investigate: possible unbooked trade or transfer-in; "
                                "do not adjust NAV until verified."))
    fund.log("POSITION_REC", f"{len(breaks)} position breaks identified.")
    return breaks


def bank_statement(fund: Fund) -> list[CashEntry]:
    """Simulated bank statement: most entries agree; two breaks injected."""
    stmt = [c for c in fund.cash if c.reference != "DIV-SAP-07"]  # dividend not yet on statement
    stmt.append(CashEntry(fund.valuation_date, "EUR", Decimal("-4200"),
                          "Bank charges", "BNK-CHG-99"))          # not in internal ledger
    return stmt


def reconcile_cash(fund: Fund, statement: list[CashEntry],
                   amount_tolerance: Decimal = Decimal("0.01")) -> list[Break]:
    breaks: list[Break] = []
    internal = {c.reference: c for c in fund.cash}
    external = {c.reference: c for c in statement}
    for ref in sorted(set(internal) | set(external)):
        i, e = internal.get(ref), external.get(ref)
        if i and e:
            diff = i.amount - e.amount
            if abs(diff) > amount_tolerance:
                breaks.append(Break("CASH", ref, i.description, f"{i.amount} {i.currency}",
                                    f"{e.amount} {e.currency}", str(diff),
                                    "UNMATCHED_CASH", 1, False,
                                    "Investigate amount difference with bank."))
        elif i:
            age = (fund.valuation_date - i.entry_date).days
            breaks.append(Break("CASH", ref, i.description, f"{i.amount} {i.currency}",
                                "—", str(i.amount), "TIMING", age, False,
                                "In books, not yet on statement; monitor ageing."))
        else:
            breaks.append(Break("CASH", ref, e.description, "—",
                                f"{e.amount} {e.currency}", str(-e.amount),
                                "UNMATCHED_CASH", 0, False,
                                "Book bank charges after verification."))
    fund.log("CASH_REC", f"{len(breaks)} cash breaks identified.")
    return breaks


# --------------------------------------------------------------------------- #
# Persistence (sqlite audit / NAV history) and reporting
# --------------------------------------------------------------------------- #
def persist_sqlite(fund: Fund, nav: NavResult, breaks: list[Break], db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS nav_history (
                valuation_date TEXT, share_class TEXT, currency TEXT,
                class_nav_base_eur TEXT, shares_outstanding TEXT, nav_per_share TEXT);
            CREATE TABLE IF NOT EXISTS rec_breaks (
                valuation_date TEXT, rec_type TEXT, reference TEXT, classification TEXT,
                difference TEXT, age_days INTEGER, within_tolerance INTEGER, action TEXT);
            CREATE TABLE IF NOT EXISTS audit_trail (
                valuation_date TEXT, event TEXT, detail TEXT);
        """)
        conn.executemany(
            "INSERT INTO nav_history VALUES (?,?,?,?,?,?)",
            [(nav.valuation_date, c["share_class"], c["currency"], c["class_nav_base_eur"],
              c["shares_outstanding"], c["nav_per_share"]) for c in nav.class_results])
        conn.executemany(
            "INSERT INTO rec_breaks VALUES (?,?,?,?,?,?,?,?)",
            [(nav.valuation_date, b.rec_type, b.reference, b.classification, b.difference,
              b.age_days, int(b.within_tolerance), b.action) for b in breaks])
        conn.executemany(
            "INSERT INTO audit_trail VALUES (?,?,?)",
            [(a.when, a.event, a.detail) for a in fund.audit])


def write_reports(fund: Fund, nav: NavResult, breaks: list[Break], out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    nav_pack = out_dir / "nav_pack.md"
    lines = [
        f"# Daily NAV Pack — {fund.name}",
        f"\nValuation date: **{nav.valuation_date}**  |  Base currency: **EUR**  |  "
        f"Synthetic data (independent portfolio project)\n",
        "## Fund-level NAV",
        f"| Item | EUR |\n|---|---:|",
        f"| Securities at market value | {nav.securities_value_base:,} |",
        f"| Cash (all currencies, at spot FX) | {nav.cash_base:,} |",
        f"| Income receivable (dividends) | {nav.income_receivable_base:,} |",
        f"| **Total assets** | **{nav.total_assets_base:,}** |",
        f"| Accrued management fees (daily accrual) | ({nav.accrued_fees_base:,}) |",
        f"| Accrued expenses | ({nav.accrued_expenses_base:,}) |",
        f"| Payables (unsettled purchases) | ({nav.payables_base:,}) |",
        f"| **Total liabilities** | **({nav.total_liabilities_base:,})** |",
        f"| **Net Asset Value** | **{nav.nav_base:,}** |",
        "\n## Share classes",
        "| Class | Ccy | Weight % | Class NAV (EUR) | Class NAV (ccy) | Shares | NAV/share |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for c in nav.class_results:
        lines.append(
            f"| {c['share_class']}{' (hedged)' if c['hedged'] else ''} | {c['currency']} | "
            f"{c['allocation_weight_pct']} | {D(c['class_nav_base_eur']):,} | "
            f"{D(c['class_nav_class_ccy']):,} | {D(c['shares_outstanding']):,} | "
            f"{c['nav_per_share']} |")
    lines += ["\n## Notes"] + [f"- {n}" for n in nav.notes]
    lines += ["\n## Audit trail"] + [f"- {a.when} — {a.event}: {a.detail}" for a in fund.audit]
    nav_pack.write_text("\n".join(lines) + "\n")
    paths["nav_pack"] = nav_pack

    rec = out_dir / "rec_summary.md"
    lines = [f"# Reconciliation Summary — {nav.valuation_date}\n",
             f"Total breaks: **{len(breaks)}** "
             f"({sum(1 for b in breaks if not b.within_tolerance)} outside tolerance)\n",
             "| Type | Reference | Description | Internal | External | Diff | Class | Age (d) | Tol? | Action |",
             "|---|---|---|---|---|---|---|---:|---|---|"]
    for b in breaks:
        lines.append(f"| {b.rec_type} | {b.reference} | {b.description} | {b.internal} | "
                     f"{b.external} | {b.difference} | {b.classification} | {b.age_days} | "
                     f"{'yes' if b.within_tolerance else 'NO'} | {b.action} |")
    rec.write_text("\n".join(lines) + "\n")
    paths["rec_summary"] = rec

    exc = out_dir / "exceptions.csv"
    with exc.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(asdict(breaks[0]).keys()) if breaks else
                                ["rec_type", "reference"])
        writer.writeheader()
        for b in breaks:
            writer.writerow(asdict(b))
    paths["exceptions"] = exc

    nav_json = out_dir / "nav.json"
    nav_json.write_text(json.dumps(
        {k: (str(v) if isinstance(v, Decimal) else v) for k, v in asdict(nav).items()},
        indent=2) + "\n")
    paths["nav_json"] = nav_json
    return paths


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    fund = build_synthetic_fund()
    nav = strike_nav(fund)
    breaks = reconcile_positions(fund, custodian_statement(fund)) + \
        reconcile_cash(fund, bank_statement(fund))
    paths = write_reports(fund, nav, breaks, root / "outputs")
    persist_sqlite(fund, nav, breaks, root / "data" / "fund_nav.db")
    print(f"Fund: {fund.name}")
    print(f"Valuation date: {nav.valuation_date}  NAV (EUR): {nav.nav_base:,}")
    for c in nav.class_results:
        print(f"  Class {c['share_class']} ({c['currency']}): NAV/share {c['nav_per_share']}"
              + (f"  swung {c['dealing_nav_per_share_swung']}"
                 if "dealing_nav_per_share_swung" in c else ""))
    print(f"Swing applied: {nav.swing_applied}  Net flow EUR: {nav.net_flow_base:,}")
    print(f"Reconciliation breaks: {len(breaks)} "
          f"({sum(1 for b in breaks if not b.within_tolerance)} outside tolerance)")
    for b in breaks:
        print(f"  [{b.rec_type}] {b.reference} {b.classification} diff={b.difference} "
              f"age={b.age_days}d tol={'yes' if b.within_tolerance else 'NO'}")
    print("Reports:", ", ".join(str(p.relative_to(root)) for p in paths.values()))


if __name__ == "__main__":
    main()
