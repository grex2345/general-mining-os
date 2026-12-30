"""Offline test suite for SimplGuard (stdlib unittest only, >= 30 cases)."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from simplguard import rules
from simplguard.cli import run as cli_run
from simplguard.engine import Config, Invoice, Payment, analyze, load_invoices, load_payments
from simplguard.io import canonical_headers, parse_date, parse_decimal, read_table, write_table, write_xlsx


class RuleEngineTests(unittest.TestCase):
    def test_dgi_example_1_due_date(self):
        due, rolled = rules.add_legal_days(date(2023, 7, 17), 60)
        self.assertEqual(due, date(2023, 9, 14))
        self.assertFalse(rolled)

    def test_dgi_example_2_contractual_90_days(self):
        due, _ = rules.add_legal_days(date(2023, 8, 23), 90)
        self.assertEqual(due, date(2023, 11, 20))

    def test_dgi_example_1_months_and_fines(self):
        # DGI circular example 1: due 14/09, paid 10/11 -> 3 months (Sep, Oct, Nov)
        months = rules.delay_months(date(2023, 9, 14), date(2023, 11, 10))
        self.assertEqual(len(months), 3)
        # First-month rate at that time was 3.00% -> 120000 * (3% + 2*0.85%) = 5640
        self.assertEqual(rules.fine_for_months(Decimal("120000"), months), Decimal("5640"))
        per_q = rules.fine_by_quarter(Decimal("120000"), months)
        self.assertEqual(per_q[(2023, 3)], Decimal("3600"))  # 3.00%
        self.assertEqual(per_q[(2023, 4)], Decimal("2040"))  # 2 x 0.85%

    def test_dgi_example_2_fine(self):
        months = rules.delay_months(date(2023, 11, 20), date(2023, 12, 10))
        self.assertEqual(len(months), 2)
        self.assertEqual(rules.fine_for_months(Decimal("100000"), months), Decimal("3850"))  # 3% + 0.85%

    def test_current_rate_fines_2026(self):
        months3 = rules.delay_months(date(2026, 9, 14), date(2026, 11, 10))
        self.assertEqual(rules.fine_for_months(Decimal("120000"), months3), Decimal("4740"))  # 2.25% + 2x0.85%
        months2 = rules.delay_months(date(2026, 11, 20), date(2026, 12, 10))
        self.assertEqual(rules.fine_for_months(Decimal("100000"), months2), Decimal("3100"))  # 2.25% + 0.85%

    def test_round_up_to_dirham(self):
        self.assertEqual(rules.fine_for_months(Decimal("10001"), [date(2026, 12, 1)]), Decimal("226"))

    def test_no_delay_no_fine(self):
        self.assertEqual(rules.delay_months(date(2026, 12, 20), date(2026, 12, 20)), [])
        self.assertEqual(rules.fine_for_months(Decimal("50000"), []), Decimal("0"))

    def test_first_month_bam_rate_history(self):
        self.assertEqual(rules.first_month_rate(date(2024, 5, 1)), Decimal("0.0300"))
        self.assertEqual(rules.first_month_rate(date(2024, 7, 1)), Decimal("0.0275"))
        self.assertEqual(rules.first_month_rate(date(2025, 1, 1)), Decimal("0.0250"))
        self.assertEqual(rules.first_month_rate(date(2026, 12, 1)), Decimal("0.0225"))

    def test_weekend_rollover(self):
        due, rolled = rules.add_legal_days(date(2026, 9, 10), 60)
        self.assertEqual(due, date(2026, 11, 9))  # 8 Nov is Sunday
        self.assertTrue(rolled)

    def test_fixed_holiday_rollover(self):
        self.assertFalse(rules.is_business_day(date(2026, 11, 6)))  # Green March (Friday)
        self.assertEqual(rules.roll_to_business_day(date(2026, 11, 6))[0], date(2026, 11, 9))

    def test_filing_deadlines_2026(self):
        self.assertEqual(rules.filing_deadline(2026, 1)[0], date(2026, 4, 30))
        self.assertEqual(rules.filing_deadline(2026, 2)[0], date(2026, 7, 31))
        self.assertEqual(rules.filing_deadline(2026, 3)[0], date(2026, 11, 2))  # 31 Oct 2026 = Sat
        self.assertEqual(rules.filing_deadline(2026, 4)[0], date(2027, 2, 1))   # 31 Jan 2027 = Sun

    def test_filing_penalty_brackets(self):
        self.assertEqual(rules.filing_penalty(Decimal("2000000")), 0)
        self.assertEqual(rules.filing_penalty(Decimal("2000001")), 5000)
        self.assertEqual(rules.filing_penalty(Decimal("10000000")), 5000)
        self.assertEqual(rules.filing_penalty(Decimal("10000001")), 12500)
        self.assertEqual(rules.filing_penalty(Decimal("50000001")), 50000)
        self.assertEqual(rules.filing_penalty(Decimal("600000000")), 250000)

    def test_scope_effective_dates(self):
        self.assertIsNone(rules.scope_start(Decimal("2000000")))
        self.assertEqual(rules.scope_start(Decimal("5000000")), date(2025, 1, 1))
        self.assertEqual(rules.scope_start(Decimal("20000000")), date(2024, 1, 1))
        self.assertEqual(rules.scope_start(Decimal("80000000")), date(2023, 7, 1))


class IoTests(unittest.TestCase):
    def test_decimal_french_and_us_formats(self):
        self.assertEqual(parse_decimal("1 234,56"), Decimal("1234.56"))
        self.assertEqual(parse_decimal("1,234.56"), Decimal("1234.56"))
        self.assertEqual(parse_decimal("45 000,00 DH"), Decimal("45000.00"))
        self.assertIsNone(parse_decimal("abc"))
        self.assertIsNone(parse_decimal(""))

    def test_date_formats(self):
        self.assertEqual(parse_date("2026-12-30"), date(2026, 12, 30))
        self.assertEqual(parse_date("30/12/2026"), date(2026, 12, 30))
        self.assertEqual(parse_date("30-12-2026"), date(2026, 12, 30))
        self.assertEqual(parse_date("44925", excel_serial=True), date(2022, 12, 30))
        self.assertIsNone(parse_date("not a date"))

    def test_canonical_headers_french(self):
        m = canonical_headers(["Numéro facture", "Fournisseur", "Date émission", "Montant TTC", "Délai conventionnel (j)"])
        self.assertEqual(m["invoice_no"], 0)
        self.assertEqual(m["supplier"], 1)
        self.assertEqual(m["issue_date"], 2)
        self.assertEqual(m["ttc"], 3)
        self.assertEqual(m["agreed_days"], 4)

    def test_xlsx_roundtrip_stdlib(self):
        with tempfile.TemporaryDirectory() as d:
            p = str(Path(d) / "test.xlsx")
            write_table(p, ["N° facture", "Montant TTC"], [["hello <xml>", Decimal("123.45")]])
            rows, headers = read_table(p)
            self.assertEqual(headers, ["N° facture", "Montant TTC"])
            self.assertEqual(rows[0]["invoice_no"], "hello <xml>")
            self.assertEqual(parse_decimal(rows[0]["ttc"]), Decimal("123.45"))

    def test_multi_sheet_xlsx(self):
        with tempfile.TemporaryDirectory() as d:
            p = str(Path(d) / "two.xlsx")
            write_xlsx(p, {"Synthèse": [["N° facture", "Montant TTC"], ["Amende", 2040]],
                           "Détail": [["N° facture"], ["FAC-1"]]})
            rows, _ = read_table(p)
            self.assertEqual(rows[0]["invoice_no"], "Amende")
            self.assertEqual(parse_decimal(rows[0]["ttc"]), Decimal("2040"))


def inv(**kw) -> Invoice:
    base = dict(row_no=2, invoice_no="F-1", supplier="Fournisseur A", supplier_ice="",
                issue_date=date(2026, 10, 1), agreed_days=None, ttc=Decimal("100000"),
                paid_amount=Decimal("0"), settlement_date=None, status="", disputed=False,
                non_resident=False, delivery_month="", raw={}, issues=[], due_date=None,
                due_rolled=False, fine_total=Decimal("0"), fine_quarter=Decimal("0"))
    base.update(kw)
    return Invoice(**base)


class EngineTests(unittest.TestCase):
    def cfg(self, **kw):
        base = dict(company_name="Test SARL", turnover_ht=Decimal("5000000"),
                    as_of=date(2026, 12, 30), quarter=(2026, 4))
        base.update(kw)
        return Config(**base)

    def test_paid_late_fine_base(self):
        r = analyze([inv(settlement_date=date(2026, 12, 20), paid_amount=Decimal("100000"))], [], self.cfg())
        i = r["declaration"][0]
        self.assertEqual(i.due_date, date(2026, 11, 30))
        self.assertEqual(i.fine_quarter, Decimal("2250"))  # 100000 * 2.25%

    def test_paid_on_time_no_fine(self):
        r = analyze([inv(settlement_date=date(2026, 11, 30), paid_amount=Decimal("100000"))], [], self.cfg())
        self.assertEqual(r["declaration"], [])
        self.assertEqual(r["summary"]["total_fine_quarter"], Decimal("0"))

    def test_duplicate_excluded(self):
        a = inv(row_no=2, invoice_no="F-1")
        b = inv(row_no=3, invoice_no="f 1")
        r = analyze([a, b], [], self.cfg())
        self.assertIn("DUPLICATE_INVOICE", b.issues)
        self.assertEqual(len([i for i in r["declaration"] if "EXCLUDED_AS_DUPLICATE" not in i.issues]), 1)

    def test_contractual_over_120_is_void(self):
        r = analyze([inv(agreed_days=150, settlement_date=date(2026, 12, 20), paid_amount=Decimal("100000"))], [], self.cfg())
        i = r["declaration"][0]
        self.assertIn("CLAUSE_OVER_120_NULL", i.issues)
        self.assertEqual(i.due_date, date(2026, 11, 30))  # 60 days, not 150

    def test_contractual_120_applied(self):
        i = inv(agreed_days=120, settlement_date=date(2026, 12, 20), paid_amount=Decimal("100000"))
        r = analyze([i], [], self.cfg())
        self.assertEqual(r["declaration"], [])
        self.assertEqual(r["summary"]["total_fine_quarter"], Decimal("0"))
        self.assertNotIn("CLAUSE_OVER_120_NULL", i.issues)
        self.assertGreater(i.due_date, date(2027, 1, 1))

    def test_out_of_scope_turnover(self):
        i = inv()
        r = analyze([i], [], self.cfg(turnover_ht=Decimal("1500000")))
        self.assertEqual(r["summary"]["total_fine_quarter"], Decimal("0"))
        self.assertEqual(r["summary"]["filing_penalty_if_missed"], 0)
        self.assertIn("OUT_OF_SCOPE_TURNOVER", i.issues)

    def test_non_resident_and_dispute_suspended(self):
        a = inv(non_resident=True)
        b = inv(disputed=True, invoice_no="F-2")
        r = analyze([a, b], [], self.cfg())
        self.assertEqual(r["summary"]["total_fine_quarter"], Decimal("0"))
        self.assertIn("NON_RESIDENT_OUT_OF_SCOPE", a.issues)
        self.assertIn("JUDICIAL_DISPUTE_SUSPENDED", b.issues)

    def test_exact_payment_match(self):
        i = inv(invoice_no="FAC-77")
        p = Payment(row_no=2, payment_ref="VIR-1", invoice_ref="fac 77",
                    counterparty="Autre", payment_date=date(2026, 12, 20), amount=Decimal("100000"))
        r = analyze([i], [p], self.cfg())
        self.assertEqual(i.settlement_date, date(2026, 12, 20))
        self.assertEqual(i.match_note, "exact_ref")
        self.assertEqual(r["review"], [])

    def test_fuzzy_payment_suggested_not_applied(self):
        # Conservative policy: a name+amount match is only a suggestion; the invoice stays unpaid.
        i = inv(invoice_no="FAC-77", supplier="SOTEX Textile SA")
        p = Payment(row_no=2, payment_ref="VIR-1", invoice_ref="",
                    counterparty="SOTEX Textile", payment_date=date(2026, 12, 20), amount=Decimal("100000"))
        r = analyze([i], [p], self.cfg())
        self.assertIn("FUZZY_PAYMENT_MATCH", i.issues)
        self.assertIsNone(i.settlement_date)
        self.assertEqual(i.unpaid_amount, Decimal("100000"))
        self.assertEqual([x["code"] for x in r["review"] if x["code"] != "OVERDUE_STILL_UNPAID"], ["FUZZY_PAYMENT_MATCH"])
        self.assertNotIn("UNMATCHED_PAYMENT", [x["code"] for x in r["review"]])

    def test_ambiguous_payment_not_auto_applied(self):
        i = inv(invoice_no="FAC-77", supplier="SOTEX Textile SA")
        p1 = Payment(2, "V1", "", "SOTEX", date(2026, 12, 10), Decimal("100000"))
        p2 = Payment(3, "V2", "", "SOTEX", date(2026, 12, 20), Decimal("100000"))
        r = analyze([i], [p1, p2], self.cfg())
        self.assertIn("AMBIGUOUS_PAYMENT", i.issues)
        self.assertIsNone(i.settlement_date)

    def test_unmatched_payment_reported(self):
        p = Payment(2, "V1", "FAC-999", "X", date(2026, 12, 10), Decimal("500"))
        r = analyze([], [p], self.cfg())
        self.assertEqual([x["code"] for x in r["review"]], ["UNMATCHED_PAYMENT"])

    def test_invalid_amount_and_missing_number(self):
        a = inv(invoice_no="", ttc=Decimal("-10"))
        r = analyze([a], [], self.cfg())
        self.assertIn("MISSING_INVOICE_NO", a.issues)
        self.assertIn("INVALID_TTC", a.issues)
        self.assertNotIn("PAID_EXCEEDS_TTC", a.issues)

    def test_date_inversion_flagged(self):
        i = inv(settlement_date=date(2026, 9, 1))
        analyze([i], [], self.cfg())
        self.assertIn("DATE_INVERSION", i.issues)

    def test_delivery_month_after_invoice_shifts_start(self):
        i = inv(issue_date=date(2026, 11, 3), delivery_month="2026-10")
        analyze([i], [], self.cfg())
        self.assertEqual(i.due_date, date(2026, 12, 29))  # 31 Oct + 59 days

    def test_priority_excludes_out_of_scope(self):
        a = inv(invoice_no="F1", non_resident=True)
        b = inv(invoice_no="F2")
        r = analyze([a, b], [], self.cfg())
        self.assertEqual([i.invoice_no for i in r["priority"]], ["F2"])

    def test_sample_dataset_end_to_end(self):
        cfg = self.cfg(company_name="Atlas", as_of=date(2026, 12, 30), quarter=(2026, 4))
        invs = load_invoices(str(ROOT / "simplguard/samples/factures_fournisseurs.csv"))
        pays = load_payments(str(ROOT / "simplguard/samples/reglements_banque.csv"))
        r = analyze(invs, pays, cfg)
        self.assertEqual(len(invs), 15)
        self.assertEqual(r["summary"]["declarable_count"], 6)
        # FAC-2026-041: DGI example 1 split -> T4 = 2040
        f41 = next(i for i in r["declaration"] if i.invoice_no == "FAC-2026-041")
        self.assertEqual(f41.fine_quarter, Decimal("2040"))
        self.assertEqual(f41.fine_total, Decimal("4740"))
        # FAC-2026-058: 90 days agreed -> 3100
        f58 = next(i for i in r["declaration"] if i.invoice_no == "FAC-2026-058")
        self.assertEqual(f58.fine_quarter, Decimal("3100"))
        self.assertEqual(r["summary"]["filing_deadline"][0], date(2027, 2, 1))
        self.assertGreaterEqual(len(r["checklist"]), 8)
        self.assertEqual(r["summary"]["total_fine_quarter"], Decimal("8888"))


class EdgeCaseTests(unittest.TestCase):
    """Hand-computed expectations for samples/cas_limites_*.csv (13 invoices, 9 bank lines)."""

    def cfg(self, **kw):
        base = dict(company_name="Test SARL", turnover_ht=Decimal("5000000"),
                    as_of=date(2026, 12, 30), quarter=(2026, 4))
        base.update(kw)
        return Config(**base)

    @classmethod
    def setUpClass(cls):
        cfg = Config(company_name="CL", turnover_ht=Decimal("5400000"), as_of=date(2026, 12, 30), quarter=(2026, 4))
        cls.invs = load_invoices(str(ROOT / "simplguard/samples/cas_limites_factures.csv"))
        cls.pays = load_payments(str(ROOT / "simplguard/samples/cas_limites_reglements.csv"))
        cls.r = analyze(cls.invs, cls.pays, cfg)
        cls.by = {i.invoice_no: i for i in cls.invs}

    def test_split_late_payments_each_dated(self):
        i = self.by["CL-01"]  # 2 x 50 000, paid 15/09 and 20/11, due 31/08 (30/08 Sunday)
        self.assertEqual(i.due_date, date(2026, 8, 31))
        self.assertEqual(len(i.late_parts), 2)
        self.assertEqual(i.fine_by_q[(2026, 3)], Decimal("2250"))  # 1 125 (Sep, 15/09) + 1 125 (Sep, 20/11)
        self.assertEqual(i.fine_by_q[(2026, 4)], Decimal("850"))   # Oct + Nov on the second payment
        self.assertEqual(i.fine_total, Decimal("3100"))
        self.assertEqual(i.fine_quarter, Decimal("850"))

    def test_late_partial_then_unpaid_combined(self):
        i = inv(invoice_no="P-1", ttc=Decimal("100000"), issue_date=date(2026, 10, 1),
                payments=[(date(2026, 12, 5), Decimal("60000"))])
        i.paid_amount = Decimal("60000")
        r = analyze([i], [], self.cfg())
        self.assertEqual(i.due_date, date(2026, 11, 30))
        self.assertEqual(i.paid_late, Decimal("60000"))
        self.assertEqual(i.unpaid_amount, Decimal("40000"))
        self.assertEqual(i.fine_total, Decimal("2250"))  # 60 000 x 2.25 % (Dec) + 40 000 x 2.25 % (Dec)
        self.assertLessEqual(i.paid_late + i.unpaid_amount, i.ttc)

    def test_quarter_boundary_split(self):
        i = self.by["CL-03"]  # due 20/03, paid 05/05 -> Mar (T1), Apr + May (T2)
        self.assertEqual(i.fine_by_q[(2026, 1)], Decimal("900"))
        self.assertEqual(i.fine_by_q[(2026, 2)], Decimal("680"))
        self.assertEqual(i.fine_total, Decimal("1580"))
        self.assertNotIn((2026, 4), i.fine_by_q)

    def test_holiday_roll_labour_day_paid_on_time(self):
        i = self.by["CL-04"]  # 01/05 (Labour Day) rolls to Monday 04/05
        self.assertEqual(i.due_date, date(2026, 5, 4))
        self.assertTrue(i.due_rolled)
        self.assertEqual(i.fine_total, Decimal("0"))

    def test_throne_day_roll(self):
        i = self.by["CL-07"]  # 150-day clause void -> 60 days -> 30/07 (Throne Day) -> 31/07
        self.assertIn("CLAUSE_OVER_120_NULL", i.issues)
        self.assertEqual(i.due_date, date(2026, 7, 31))
        self.assertEqual(i.fine_by_q[(2026, 3)], Decimal("310"))   # Aug + Sep at 2.25 % + 0.85 %
        self.assertEqual(i.fine_by_q[(2026, 4)], Decimal("255"))   # Oct, Nov, Dec at 2.55 %

    def test_contract_90_days(self):
        i = self.by["CL-05"]
        self.assertEqual(i.due_date, date(2026, 10, 29))
        self.assertEqual(i.fine_quarter, Decimal("1860"))  # 60 000 x (2.25 % + 0.85 %)

    def test_contract_120_days_split_quarters(self):
        i = self.by["CL-06"]
        self.assertEqual(i.due_date, date(2026, 9, 28))
        self.assertEqual(i.fine_by_q[(2026, 3)], Decimal("563"))   # 562.50 rounded up
        self.assertEqual(i.fine_by_q[(2026, 4)], Decimal("638"))   # 637.50 rounded up
        self.assertEqual(i.fine_total, Decimal("1200"))

    def test_future_settlement_not_counted(self):
        i = self.by["CL-09"]  # payment dated 2027-01-05, after the analysis date
        self.assertIn("FUTURE_SETTLEMENT", i.issues)
        self.assertNotIn("PAID_AMOUNT_ASSUMED_FULL", i.issues)
        self.assertEqual(i.paid_amount, Decimal("0"))
        self.assertEqual(i.fine_quarter, Decimal("593"))  # Oct 30 due: Oct, Nov, Dec at 3.95 %

    def test_paid_exceeds_ttc_blocks_and_caps(self):
        i = self.by["CL-10"]
        self.assertIn("PAID_EXCEEDS_TTC", i.issues)
        self.assertEqual(i.unpaid_amount, Decimal("0"))
        self.assertEqual(i.fine_total, Decimal("0"))
        self.assertTrue(any(x["code"] == "PAID_EXCEEDS_TTC" and x["severity"] == "BLOQUANT" for x in self.r["review"]))

    def test_monthly_contract_starts_next_month(self):
        i = self.by["CL-11"]  # issued 05/09, monthly contract -> starts 01/10, due 29/11 (Sunday) -> 30/11
        self.assertIn("CONTRACT_MONTHLY", i.issues)
        self.assertEqual(i.due_date, date(2026, 11, 30))
        self.assertEqual(i.fine_quarter, Decimal("180"))

    def test_invalid_ice_is_blocking(self):
        i = self.by["CL-12"]
        self.assertIn("ICE_INVALID", i.issues)
        self.assertTrue(any(x["code"] == "ICE_INVALID" and x["severity"] == "BLOQUANT" for x in self.r["review"]))

    def test_on_time_payment_no_fine(self):
        self.assertEqual(self.by["CL-13"].fine_total, Decimal("0"))

    def test_judicial_dispute_and_non_resident_no_fine(self):
        self.assertEqual(self.by["CL-02"].fine_total, Decimal("0"))
        self.assertEqual(self.by["CL-08"].fine_total, Decimal("0"))

    def test_bank_wins_over_invoice_date_with_conflict_flag(self):
        i = inv(invoice_no="FAC-88", settlement_date=date(2026, 12, 1))
        p = Payment(2, "VIR-9", "FAC-88", "Autre", date(2026, 12, 20), Decimal("100000"))
        analyze([i], [p], self.cfg())
        self.assertIn("PAYMENT_SOURCE_CONFLICT", i.issues)
        self.assertEqual(i.settlement_date, date(2026, 12, 20))

    def test_generic_words_do_not_create_match(self):
        i = inv(invoice_no="FAC-90", supplier="Fournisseur Alpha SARL")
        p = Payment(2, "V", "", "Fournisseur Beta SARL", date(2026, 12, 20), Decimal("100000"))
        analyze([i], [p], self.cfg())
        self.assertNotIn("FUZZY_PAYMENT_MATCH", i.issues)
        self.assertIsNone(i.settlement_date)

    def test_pre_2025_small_invoice_exemption(self):
        big = self.cfg(turnover_ht=Decimal("60000000"))
        small = inv(invoice_no="OLD-1", issue_date=date(2024, 6, 1), ttc=Decimal("9000"))
        analyze([small], [], big)
        self.assertIn("EXEMPT_PRE_2025_SMALL", small.issues)
        self.assertEqual(small.fine_total, Decimal("0"))
        large = inv(invoice_no="OLD-2", issue_date=date(2024, 6, 1), ttc=Decimal("12000"))
        analyze([large], [], big)
        self.assertNotIn("EXEMPT_PRE_2025_SMALL", large.issues)
        self.assertGreater(large.fine_total, Decimal("0"))

    def test_no_quarter_selected_still_reports_all_periods(self):
        i = inv(invoice_no="NQ-1", settlement_date=date(2026, 12, 20), paid_amount=Decimal("100000"))
        r = analyze([i], [], self.cfg(quarter=None))
        self.assertEqual(r["summary"]["total_fine_quarter"], Decimal("0"))
        self.assertEqual(r["summary"]["total_fine_all_periods"], Decimal("2250"))

    def test_scope_and_bam_boundaries(self):
        self.assertEqual(rules.scope_start(Decimal("10000000")), date(2025, 1, 1))
        self.assertEqual(rules.scope_start(Decimal("10000001")), date(2024, 1, 1))
        self.assertEqual(rules.first_month_rate(date(2025, 3, 19)), Decimal("0.0250"))
        self.assertEqual(rules.first_month_rate(date(2025, 3, 20)), Decimal("0.0225"))

    def test_labour_day_roll_2026(self):
        self.assertEqual(rules.add_legal_days(date(2026, 3, 3), 60), (date(2026, 5, 4), True))


class DgiExamplesEndToEndTests(unittest.TestCase):
    """Both DGI guide examples through the full engine (not only the rule functions)."""

    def cfg(self):
        return Config(company_name="DGI", turnover_ht=Decimal("60000000"), as_of=date(2024, 6, 1), quarter=(2023, 4))

    def test_dgi_example_1_full_engine(self):
        # Issue 17/07/2023, 60 days -> due 14/09/2023, paid 10/11/2023, 120 000 DH TTC, rate 3.00 %
        i = inv(invoice_no="DGI-1", issue_date=date(2023, 7, 17), ttc=Decimal("120000"),
                payments=[(date(2023, 11, 10), Decimal("120000"))])
        i.paid_amount = Decimal("120000")
        i.settlement_date = date(2023, 11, 10)
        analyze([i], [], self.cfg())
        self.assertEqual(i.due_date, date(2023, 9, 14))
        self.assertEqual(i.fine_total, Decimal("5640"))
        self.assertEqual(i.fine_by_q[(2023, 3)], Decimal("3600"))
        self.assertEqual(i.fine_by_q[(2023, 4)], Decimal("2040"))

    def test_dgi_example_2_full_engine(self):
        # Issue 23/08/2023, 90 days agreed -> due 20/11/2023, paid 10/12/2023, 100 000 DH TTC
        i = inv(invoice_no="DGI-2", issue_date=date(2023, 8, 23), agreed_days=90, ttc=Decimal("100000"),
                payments=[(date(2023, 12, 10), Decimal("100000"))])
        i.paid_amount = Decimal("100000")
        i.settlement_date = date(2023, 12, 10)
        analyze([i], [], self.cfg())
        self.assertEqual(i.due_date, date(2023, 11, 20))
        self.assertEqual(i.fine_total, Decimal("3850"))


class SecurityAndEncodingTests(unittest.TestCase):
    def test_formula_injection_neutralised_in_csv(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "out.csv"
            write_table(str(p), ["Fournisseur"], [["=HYPERLINK(\"http://x\")"], ["+33 6 12"], ["@SUM(A1)"], ["-5"], ["Normal"]])
            with open(p, encoding="utf-8", newline="") as fh:
                cells = [r[0] for r in csv.reader(fh, delimiter=";")][1:]
            self.assertEqual(cells[0], '\'=HYPERLINK("http://x")')
            self.assertEqual(cells[1], "'+33 6 12")
            self.assertEqual(cells[2], "'@SUM(A1)")
            self.assertEqual(cells[3], "-5")          # plain negative number is data, not a formula
            self.assertEqual(cells[4], "Normal")

    def test_formula_injection_neutralised_in_xlsx(self):
        with tempfile.TemporaryDirectory() as d:
            p = str(Path(d) / "x.xlsx")
            write_xlsx(p, {"S": [["Fournisseur"], ["=cmd|' /C calc'!A0"]]})
            rows, _ = read_table(p)
            self.assertEqual(rows[0]["supplier"], "'=cmd|' /C calc'!A0")

    def test_cp1252_export_read(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "excel.csv"
            p.write_bytes("Numéro facture;Fournisseur;Montant TTC\nFAC-1;Société Électro;1 000,00\n".encode("cp1252"))
            rows, _ = read_table(str(p))
            self.assertEqual(rows[0]["supplier"], "Société Électro")

    def test_invalid_xlsx_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "fake.xlsx"
            p.write_bytes(b"not a zip")
            with self.assertRaises(ValueError):
                read_table(str(p))

    def test_payment_invoice_ref_alias(self):
        m = canonical_headers(["Référence virement", "Référence facture", "Bénéficiaire", "Date paiement", "Montant"])
        self.assertEqual(m["invoice_ref"], 1)
        self.assertEqual(m["payment_ref"], 0)
        self.assertEqual(m["amount"], 4)


class CliTests(unittest.TestCase):
    def test_cli_writes_all_artifacts(self):
        with tempfile.TemporaryDirectory() as d:
            rc = cli_run([
                "audit",
                "--invoices", str(ROOT / "simplguard/samples/factures_fournisseurs.csv"),
                "--payments", str(ROOT / "simplguard/samples/reglements_banque.csv"),
                "--config", str(ROOT / "simplguard/samples/config.json"),
                "--out", d, "--xlsx", "--html",
            ])
            self.assertEqual(rc, 0)
            for name in ("declaration_T4_2026.csv", "declaration_T4_2026.xlsx",
                         "review_queue.csv", "payment_priority.csv", "audit_report.md", "report.html"):
                self.assertTrue((Path(d) / name).exists(), name)
            rows, _ = read_table(str(Path(d) / "declaration_T4_2026.xlsx"))
            self.assertGreater(len(rows), 1)

    def test_cli_edge_dataset(self):
        with tempfile.TemporaryDirectory() as d:
            rc = cli_run(["audit", "--invoices", str(ROOT / "simplguard/samples/cas_limites_factures.csv"),
                          "--payments", str(ROOT / "simplguard/samples/cas_limites_reglements.csv"),
                          "--turnover", "5400000", "--as-of", "2026-12-30", "--quarter", "T4 2026",
                          "--out", d, "--html"])
            self.assertEqual(rc, 0)
            html_text = (Path(d) / "report.html").read_text(encoding="utf-8")
            self.assertIn("BROUILLON", html_text)
            self.assertIn("CL-07", html_text)

    def test_module_entry_help(self):
        out = subprocess.run([sys.executable, "-m", "simplguard", "audit", "--help"],
                             capture_output=True, text=True, cwd=str(ROOT))
        self.assertEqual(out.returncode, 0)
        self.assertIn("--invoices", out.stdout)


if __name__ == "__main__":
    unittest.main()
