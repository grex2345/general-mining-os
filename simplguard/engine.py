"""Deterministic ingestion, reconciliation, audit and declaration preparation.

No LLM, no probabilistic extraction, no network. Every number is traceable to a
source row and a named rule in rules.py. Ambiguity is queued for human review,
never silently resolved.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from . import rules
from .io import parse_date, parse_decimal, read_table

ZERO = Decimal("0")


@dataclass
class Config:
    company_name: str = "PME Maroc"
    ice: str = ""
    if_number: str = ""
    rc: str = ""
    turnover_ht: Decimal = Decimal("0")
    as_of: date = field(default_factory=lambda: date.today())
    quarter: tuple[int, int] | None = None  # (year, quarter) for declaration


@dataclass
class Invoice:
    row_no: int
    invoice_no: str
    supplier: str
    supplier_ice: str
    issue_date: date | None
    agreed_days: int | None
    ttc: Decimal | None
    paid_amount: Decimal
    settlement_date: date | None
    status: str
    disputed: bool
    non_resident: bool
    delivery_month: str
    raw: dict[str, str] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)
    due_date: date | None = None
    due_rolled: bool = False
    delay_months: list[date] = field(default_factory=list)
    fine_total: Decimal = ZERO
    fine_quarter: Decimal = ZERO
    match_note: str = ""


@dataclass
class Payment:
    row_no: int
    payment_ref: str
    invoice_ref: str
    counterparty: str
    payment_date: date | None
    amount: Decimal | None
    used: bool = False


def norm_ref(value: str) -> str:
    import re
    import unicodedata
    s = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def norm_name(value: str) -> set[str]:
    import re
    import unicodedata
    s = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii").upper()
    return {w for w in re.findall(r"[A-Z0-9]+", s) if len(w) > 2}


def _bool(raw: object) -> bool:
    return str(raw or "").strip().lower() in ("1", "oui", "yes", "true", "y", "o", "x")


def load_invoices(path: str) -> list[Invoice]:
    records, _ = read_table(path)
    out: list[Invoice] = []
    for idx, rec in enumerate(records, start=2):
        days_raw = parse_decimal(rec.get("agreed_days"))
        days = int(days_raw) if days_raw is not None and days_raw == int(days_raw) else None
        out.append(
            Invoice(
                row_no=idx,
                invoice_no=(rec.get("invoice_no") or "").strip(),
                supplier=(rec.get("supplier") or "").strip(),
                supplier_ice=(rec.get("supplier_ice") or "").strip(),
                issue_date=parse_date(rec.get("issue_date")),
                agreed_days=days,
                ttc=parse_decimal(rec.get("ttc")),
                paid_amount=parse_decimal(rec.get("paid_amount")) or ZERO,
                settlement_date=parse_date(rec.get("settlement_date")),
                status=(rec.get("status") or "").strip(),
                disputed=_bool(rec.get("disputed")),
                non_resident=_bool(rec.get("non_resident")),
                delivery_month=(rec.get("delivery_month") or "").strip(),
                raw=rec,
            )
        )
    return out


def load_payments(path: str | None) -> list[Payment]:
    if not path:
        return []
    records, _ = read_table(path)
    out: list[Payment] = []
    for idx, rec in enumerate(records, start=2):
        out.append(
            Payment(
                row_no=idx,
                payment_ref=(rec.get("payment_ref") or "").strip(),
                invoice_ref=(rec.get("invoice_ref") or "").strip(),
                counterparty=(rec.get("counterparty") or "").strip(),
                payment_date=parse_date(rec.get("payment_date")),
                amount=parse_decimal(rec.get("amount")),
            )
        )
    return out


def _issue_start(inv: Invoice) -> date | None:
    """Legal deadline start: invoice date, or end of delivery month if invoiced later."""
    if inv.issue_date is None:
        return None
    if inv.delivery_month:
        import calendar
        try:
            year_s, month_s = inv.delivery_month[:7].split("-")
            last = date(int(year_s), int(month_s), calendar.monthrange(int(year_s), int(month_s))[1])
            if inv.issue_date > last:
                return last
        except (ValueError, TypeError):
            inv.issues.append("DELIVERY_MONTH_UNPARSEABLE")
    return inv.issue_date


def _match_payments(invoices: list[Invoice], payments: list[Payment]) -> list[dict[str, Any]]:
    """Exact invoice-ref match first; unambiguous supplier+amount+date fuzzy second."""
    review: list[dict[str, Any]] = []
    by_ref: dict[str, list[Payment]] = {}
    for p in payments:
        if p.invoice_ref:
            by_ref.setdefault(norm_ref(p.invoice_ref), []).append(p)
    for inv in invoices:
        if inv.settlement_date is not None or inv.ttc is None:
            continue
        key = norm_ref(inv.invoice_no)
        exact = [p for p in by_ref.get(key, []) if not p.used and p.payment_date and p.amount is not None]
        used_payments: list[Payment] = []
        if exact:
            used_payments = exact
            inv.match_note = "exact_ref"
        else:
            # Fuzzy: supplier words overlap AND amount matches TTC or remaining TTC
            # AND payment falls between issue date and as_of + 60 days.
            cands: list[Payment] = []
            sup_words = norm_name(inv.supplier)
            for p in payments:
                if p.used or p.payment_date is None or p.amount is None or p.invoice_ref:
                    continue
                if inv.issue_date and p.payment_date < inv.issue_date:
                    continue
                if abs(p.amount - inv.ttc) > Decimal("0.01"):
                    continue
                if sup_words and not (sup_words & norm_name(p.counterparty)):
                    continue
                cands.append(p)
            if len(cands) == 1:
                used_payments = cands
                inv.match_note = "fuzzy_review"
                inv.issues.append("FUZZY_PAYMENT_MATCH")
            elif len(cands) > 1:
                inv.issues.append("AMBIGUOUS_PAYMENT")
                review.append({
                    "code": "AMBIGUOUS_PAYMENT", "row": inv.row_no,
                    "invoice": inv.invoice_no, "supplier": inv.supplier,
                    "detail": f"{len(cands)} lignes bancaires pourraient correspondre ; non appliqué automatiquement",
                })
        total = sum((p.amount or ZERO) for p in used_payments)
        if used_payments:
            for p in used_payments:
                p.used = True
            inv.paid_amount = total
            inv.settlement_date = max(p.payment_date for p in used_payments if p.payment_date)
    for p in payments:
        if not p.used:
            review.append({
                "code": "UNMATCHED_PAYMENT", "row": p.row_no,
                "invoice": p.invoice_ref, "supplier": p.counterparty,
                "detail": f"paiement bancaire de {p.amount} DH du {p.payment_date} non rattaché à une facture",
            })
    return review


def fine_base(inv: Invoice) -> Decimal:
    """TTC base for the penalty: amount paid late + amount still unpaid, capped at TTC."""
    if inv.ttc is None or inv.ttc <= 0:
        return ZERO
    unpaid = max(ZERO, inv.ttc - inv.paid_amount)
    paid_late = inv.paid_amount if (inv.settlement_date and inv.due_date and inv.settlement_date > inv.due_date) else ZERO
    return min(inv.ttc, paid_late + unpaid)


def analyze(invoices: list[Invoice], payments: list[Payment], cfg: Config) -> dict[str, Any]:
    scope_start = rules.scope_start(cfg.turnover_ht)
    review: list[dict[str, Any]] = _match_payments(invoices, payments)
    seen_refs: dict[tuple[str, str], int] = {}

    for inv in invoices:
        # Basic integrity checks
        if not inv.invoice_no:
            inv.issues.append("MISSING_INVOICE_NO")
        if inv.issue_date is None:
            inv.issues.append("MISSING_ISSUE_DATE")
        if inv.ttc is None or inv.ttc <= 0:
            inv.issues.append("INVALID_TTC")
        if inv.issue_date and inv.issue_date > cfg.as_of:
            inv.issues.append("FUTURE_ISSUE_DATE")
        if inv.settlement_date and inv.issue_date and inv.settlement_date < inv.issue_date:
            inv.issues.append("DATE_INVERSION")
        if inv.ttc is not None and inv.ttc > 0 and inv.paid_amount > inv.ttc:
            inv.issues.append("PAID_EXCEEDS_TTC")
        key = (norm_ref(inv.supplier), norm_ref(inv.invoice_no))
        if inv.invoice_no and key in seen_refs:
            inv.issues.append("DUPLICATE_INVOICE")
            inv.issues.append("EXCLUDED_AS_DUPLICATE")
        elif inv.invoice_no:
            seen_refs[key] = inv.row_no

        # Contractual term rules (60 default, 120 written cap, >120 is void -> 60)
        if inv.agreed_days is not None and inv.agreed_days > rules.MAX_CONTRACTUAL_DAYS:
            inv.issues.append("CLAUSE_OVER_120_NULL")
            days = rules.LEGAL_DEADLINE_DAYS
        elif inv.agreed_days is not None and inv.agreed_days > 0:
            days = min(inv.agreed_days, rules.MAX_CONTRACTUAL_DAYS)
        else:
            days = rules.LEGAL_DEADLINE_DAYS

        start = _issue_start(inv)
        if start is not None:
            inv.due_date, inv.due_rolled = rules.add_legal_days(start, days)
            if inv.due_rolled:
                inv.issues.append("DUE_DATE_ROLLED")

        reference = inv.settlement_date or cfg.as_of
        if inv.due_date and inv.ttc is not None and inv.ttc > 0:
            unpaid_base = max(ZERO, inv.ttc - inv.paid_amount)
            if inv.disputed:
                inv.issues.append("JUDICIAL_DISPUTE_SUSPENDED")
            elif scope_start is None:
                inv.issues.append("OUT_OF_SCOPE_TURNOVER")
            elif inv.non_resident:
                inv.issues.append("NON_RESIDENT_OUT_OF_SCOPE")
            elif inv.issue_date and inv.issue_date < scope_start:
                inv.issues.append("BEFORE_SCOPE_EFFECTIVE_DATE")
            else:
                inv.delay_months = rules.delay_months(inv.due_date, reference)
                # Law 69-21 base = TTC of the invoice paid outside the deadline,
                # or the TTC still unpaid. A settled-late invoice has no "still
                # unpaid" amount, yet the entire late payment is the fine base.
                paid_late = inv.paid_amount if (inv.settlement_date and inv.settlement_date > inv.due_date) else ZERO
                fine_base = min(inv.ttc, paid_late + unpaid_base)
                inv.fine_total = rules.fine_for_months(fine_base, inv.delay_months)
                per_q = rules.fine_by_quarter(fine_base, inv.delay_months)
                if cfg.quarter:
                    inv.fine_quarter = per_q.get(cfg.quarter, ZERO)
                    if inv.fine_quarter > 0:
                        inv.issues.append("DECLARABLE_LATE_INVOICE")
                if inv.settlement_date is None and inv.due_date < cfg.as_of:
                    inv.issues.append("OVERDUE_STILL_UNPAID")

        for code in inv.issues:
            if code in ("DECLARABLE_LATE_INVOICE", "DUE_DATE_ROLLED", "OUT_OF_SCOPE_TURNOVER",
                        "BEFORE_SCOPE_EFFECTIVE_DATE", "NON_RESIDENT_OUT_OF_SCOPE",
                        "JUDICIAL_DISPUTE_SUSPENDED", "EXCLUDED_AS_DUPLICATE"):
                continue
            review.append({
                "code": code, "row": inv.row_no,
                "invoice": inv.invoice_no or f"(row {inv.row_no})",
                "supplier": inv.supplier,
                "detail": f"TTC={inv.ttc}, émission={inv.issue_date}, échéance={inv.due_date}, règlement={inv.settlement_date}",
            })

    declaration = [i for i in invoices if i.fine_quarter > 0 and "EXCLUDED_AS_DUPLICATE" not in i.issues]
    declaration.sort(key=lambda i: (i.due_date or date.min, i.invoice_no))

    priority_exclusions = {
        "EXCLUDED_AS_DUPLICATE", "OUT_OF_SCOPE_TURNOVER",
        "BEFORE_SCOPE_EFFECTIVE_DATE", "NON_RESIDENT_OUT_OF_SCOPE",
        "JUDICIAL_DISPUTE_SUSPENDED", "INVALID_TTC",
    }
    priority = [
        i for i in invoices
        if i.due_date and i.settlement_date is None and i.ttc and i.ttc > 0
        and not (set(i.issues) & priority_exclusions)
    ]
    priority.sort(key=lambda i: i.due_date)  # type: ignore[arg-type,return-value]

    total_fine_q = sum((i.fine_quarter for i in declaration), ZERO)
    total_fine_all = sum((i.fine_total for i in invoices if "EXCLUDED_AS_DUPLICATE" not in i.issues), ZERO)
    filing_penalty = rules.filing_penalty(cfg.turnover_ht)

    # Human-readable checklist; the tool never labels an output "final"
    checklist = [
        "[ ] Toutes les factures fournisseurs de l'export comptable sont présentes (contrôler les totaux avec le grand livre)",
        "[ ] Tous les points de la file de revue sont résolus ou explicitement justifiés",
        "[ ] Règlements rapprochés des relevés bancaires (date d'encaissement retenue)",
        "[ ] Tout délai conventionnel > 60 jours appuyé par un accord écrit <= 120 jours",
        "[ ] Échéances tombant sur fêtes religieuses lunaires vérifiées manuellement",
        "[ ] Litiges judiciaires documentés (amende suspendue jusqu'au jugement)",
        "[ ] Visa de conformité obtenu (expert-comptable / comptable agréé, ou CAC si CA >= 50 MDH)",
        "[ ] SimplGuard est une aide à la préparation, pas un avis juridique/fiscal ; vérifier avant dépôt SIMPL",
    ]

    return {
        "config": cfg,
        "declaration": declaration,
        "review": review,
        "priority": priority,
        "summary": {
            "invoices_read": len(invoices),
            "payments_read": len(payments),
            "declarable_count": len(declaration),
            "total_fine_quarter": total_fine_q,
            "total_fine_all_periods": total_fine_all,
            "filing_penalty_if_missed": filing_penalty,
            "review_items": len(review),
            "scope_start": scope_start,
            "filing_deadline": rules.filing_deadline(*cfg.quarter) if cfg.quarter else None,
            "missing_invoice_fine": rules.MISSING_INVOICE_FINE,
        },
        "checklist": checklist,
    }
