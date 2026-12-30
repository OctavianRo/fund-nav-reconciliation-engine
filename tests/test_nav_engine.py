import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fund_nav.engine import (
    D, bank_statement, build_synthetic_fund, custodian_statement,
    daily_fee_accrual, reconcile_cash, reconcile_positions, strike_nav,
)


class TestNavEngine(unittest.TestCase):
    def setUp(self):
        self.fund = build_synthetic_fund()
        self.nav = strike_nav(self.fund)

    def test_deterministic_generator(self):
        again = build_synthetic_fund()
        self.assertEqual(self.fund.positions, again.positions)
        self.assertEqual(self.fund.cash, again.cash)

    def test_nav_identity_assets_minus_liabilities(self):
        self.assertEqual(self.nav.total_assets_base - self.nav.total_liabilities_base,
                         self.nav.nav_base)

    def test_share_class_allocation_sums_to_nav(self):
        total = sum(D(c["class_nav_base_eur"]) for c in self.nav.class_results)
        # Rounding to cents per class allows a few cents of difference.
        self.assertLessEqual(abs(total - self.nav.nav_base), Decimal("0.05"))

    def test_nav_per_share_identity(self):
        for c in self.nav.class_results:
            implied = D(c["nav_per_share"]) * D(c["shares_outstanding"])
            self.assertLessEqual(abs(implied - D(c["class_nav_class_ccy"])),
                                 D(c["shares_outstanding"]) * Decimal("0.0001"))

    def test_daily_fee_accrual(self):
        # EUR 36.5m at 100bps for one day = 36.5m * 1% / 365 = EUR 1,000.
        self.assertEqual(daily_fee_accrual(Decimal("36500000"), 100), Decimal("1000.00"))

    def test_swing_pricing_triggered_by_large_net_flow(self):
        # Default flows: +650k subscription, -210k redemption = +440k net,
        # below 1% of ~EUR 49m NAV, so no swing by default...
        self.assertFalse(self.nav.swing_applied)
        # ...but a large subscription swings the dealing NAV up.
        from fund_nav.engine import InvestorFlow
        self.fund.flows.append(InvestorFlow(date(2026, 12, 30), "A",
                                            "SUBSCRIPTION", Decimal("2000000")))
        swung = strike_nav(self.fund)
        self.assertTrue(swung.swing_applied)
        for c in swung.class_results:
            self.assertGreater(D(c["dealing_nav_per_share_swung"]), D(c["nav_per_share"]))

    def test_position_breaks_detected_and_classified(self):
        breaks = reconcile_positions(self.fund, custodian_statement(self.fund))
        by_ref = {b.reference: b for b in breaks}
        self.assertEqual(by_ref["US0378331005"].classification, "QUANTITY")
        self.assertFalse(by_ref["US0378331005"].within_tolerance)
        self.assertEqual(by_ref["DE0007164600"].classification, "TIMING")  # unsettled buy
        self.assertTrue(by_ref["IE00B3F81R35"].within_tolerance)            # 1 share
        self.assertEqual(by_ref["NL0010273215"].classification, "MISSING_INTERNAL")

    def test_cash_breaks_detected(self):
        breaks = reconcile_cash(self.fund, bank_statement(self.fund))
        by_ref = {b.reference: b for b in breaks}
        self.assertEqual(by_ref["DIV-SAP-07"].classification, "TIMING")
        self.assertEqual(by_ref["BNK-CHG-99"].classification, "UNMATCHED_CASH")

    def test_clean_reconciliation_has_no_breaks(self):
        self.assertEqual(reconcile_positions(self.fund, dict(self.fund.positions)), [])
        self.assertEqual(reconcile_cash(self.fund, list(self.fund.cash)), [])

    def test_income_receivable_and_payable_recognised(self):
        self.assertGreater(self.nav.income_receivable_base, 0)   # dividend ex-date accrual
        self.assertGreater(self.nav.payables_base, 0)            # unsettled purchase

    def test_audit_trail_recorded(self):
        events = [a.event for a in self.fund.audit]
        self.assertIn("NAV_STRUCK", events)


if __name__ == "__main__":
    unittest.main()
