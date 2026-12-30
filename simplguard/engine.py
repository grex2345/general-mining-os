"""Deterministic ingestion, reconciliation, audit and declaration preparation.

No LLM, no probabilistic extraction, no network. Every number is traceable to a
source row and a named rule in rules.py. Ambiguity is queued for human review and
never silently resolved.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal
from typing import Any

from . import rules
from .io import parse_date, parse_decimal, read_table

ZERO = Decimal("0")

# Severity used in the review queue (what the accountant must do).
SEVERITY: dict[str, str] = {
    "MISSING_INVOICE_NO": "BLOQUANT", "INVALID_TTC": "BLOQUANT", "MISSING_ISSUE_DATE": "BLOQUANT",
    "DATE_INVERSION": "BLOQUANT", "PAID_EXCEEDS_TTC": "BLOQUANT", "DUPLICATE_INVOICE": "BLOQUANT",
    "FUTURE_ISSUE_DATE": "BLOQUANT", "FUTURE_SETTLEMENT": "BLOQUANT", "ICE_INVALID": "BLOQUANT",
    "DELIVERY_MONTH_UNPARSEABLE": "BLOQUANT", "CLAUSE_OVER_120_NULL": "BLOQUANT",
    "AMBIGUOUS_PAYMENT": "À VÉRIFIER", "FUZZY_PAYMENT_MATCH": "À VÉRIFIER", "PAYMENT_SOURCE_CONFLICT": "À VÉRIFIER",
    "SPLIT_PAYMENT": "INFO",
    "UNMATCHED_PAYMENT": "À VÉRIFIER", "PARTIAL_PAYMENT": "À VÉRIFIER",
    "PAID_AMOUNT_ASSUMED_FULL": "À VÉRIFIER", "OVERDUE_STILL_UNPAID": "À VÉRIFIER",
    "DUE_DATE_ROLLED": "INFO", "EXEMPT_PRE_2025_SMALL": "INFO", "JUDICIAL_DISPUTE_SUSPENDED": "INFO",
    "NON_RESIDENT_OUT_OF_SCOPE": "INFO", "OUT_OF_SCOPE_TURNOVER": "INFO",
    "BEFORE_SCOPE_EFFECTIVE_DATE": "INFO", "BEFORE_LAW_EFFECTIVE": "INFO",
    "EXCLUDED_AS_DUPLICATE": "INFO", "DECLARABLE_LATE_INVOICE": "INFO",
    "CONTRACT_MONTHLY": "INFO",
}

NON_REVIEW_CODES = {
    "DECLARABLE_LATE_INVOICE", "DUE_DATE_ROLLED", "OUT_OF_SCOPE_TURNOVER", "BEFORE_SCOPE_EFFECTIVE_DATE",
    "NON_RESIDENT_OUT_OF_SCOPE", "JUDICIAL_DISPUTE_SUSPENDED", "EXCLUDED_AS_DUPLICATE", "CONTRACT_MONTHLY",
}


@dataclass
class Config:
    company_name: str = "PME Maroc"
    ice: str = ""
    if_number: str = ""
    rc: str = ""
    turnover_ht: Decimal = ZERO
    as_of: date = field(default_factory=date.today)
    quarter: tuple[int, int] | None = None  # (year, quarter) for the declaration period
    sector: str = "prive"                    # 'prive' or 'public' (holiday calendar)
    extra_holidays: tuple[date, ...] = ()    # lunar/religious holidays the user supplies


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
    monthly: bool = False
    raw: dict[str, str] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)
    due_date: date | None = None
    due_rolled: bool = False
    # Each payment is a (date, amount) pair; penalties are computed payment by payment.
    payments: list[tuple[date, Decimal]] = field(default_factory=list)
    late_parts: list[dict] = field(default_factory=list)  # {"date", "amount", "months"} per late payment
    paid_late: Decimal = ZERO                             # sum of late-paid parts
    paid_late_months: list[date] = field(default_factory=list)  # months of the last late part (display)
    unpaid_amount: Decimal = ZERO
    unpaid_months: list[date] = field(default_factory=list)
    fine_total: Decimal = ZERO
    fine_by_q: dict[tuple[int, int], Decimal] = field(default_factory=dict)
    fine_quarter: Decimal = ZERO
    match_note: str = ""

    @property
    def delay_months(self) -> list[date]:
        """Months of delay of the unpaid part (or the late-paid part if fully settled late)."""
        return self.unpaid_months or self.paid_late_months


@dataclass
class Payment:
    row_no: int
    payment_ref: str
    invoice_ref: str
    counterparty: str
    payment_date: date | None
    amount: Decimal | None
    used: bool = False
    suggested: bool = False  # proposed to the reviewer, not applied


def norm_ref(value: str) -> str:
    s = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Z0-9]", "", s.upper())


# Legal forms and generic words must never create a supplier match on their own.
_GENERIC_NAME_WORDS = {
    "SARL", "SA", "SAS", "SARLAU", "STE", "SOCIETE", "ETS", "ETABLISSEMENT", "FOURNISSEUR", "SUPPLIER",
    "LTD", "LLC", "INC", "SCI", "CIE", "MAROC", "MOROCCO", "GROUPE", "GROUP", "AND", "ETRANGER",
}


def norm_name(value: str) -> set[str]:
    s = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii").upper()
    return {w for w in re.findall(r"[A-Z0-9]+", s) if len(w) > 2 and w not in _GENERIC_NAME_WORDS}


def _bool(raw: object) -> bool:
    return str(raw or "").strip().lower() in ("1", "oui", "yes", "true", "y", "o", "x")


def _valid_ice(value: str) -> bool:
    return bool(re.fullmatch(r"\d{15}", value.strip()))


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
                monthly=_bool(rec.get("monthly")),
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


def _start_date(inv: Invoice) -> date | None:
    """Start of the legal term (art. 78-2).

    - Invoice issued later than the last day of the delivery month -> end of that month.
    - Monthly-periodicity contracts (water, power, rent...) -> first day of the following month.
    """
    if inv.issue_date is None:
        return None
    base = inv.issue_date
    if inv.delivery_month:
        try:
            year_s, month_s = inv.delivery_month[:7].split("-")
            last = date(int(year_s), int(month_s), calendar.monthrange(int(year_s), int(month_s))[1])
            if inv.issue_date > last:
                base = last
        except (ValueError, TypeError):
            inv.issues.append("DELIVERY_MONTH_UNPARSEABLE")
    if inv.monthly:
        return rules.month_end(base) + timedelta(days=1)
    return base


def _match_payments(invoices: list[Invoice], payments: list[Payment]) -> list[dict[str, Any]]:
    """Attach bank payments to invoices.

    - Exact invoice reference: applied (bank statement is the stronger source). If the invoice
      export already carries a settlement date that differs, a PAYMENT_SOURCE_CONFLICT is raised.
    - Supplier name + exact amount, no reference: NEVER applied automatically. Shown as a review
      suggestion; the invoice stays unpaid in the calculation (conservative until confirmed).
    - Several candidates: AMBIGUOUS_PAYMENT, nothing applied.
    """
    review: list[dict[str, Any]] = []
    by_ref: dict[str, list[Payment]] = {}
    for p in payments:
        if p.invoice_ref:
            by_ref.setdefault(norm_ref(p.invoice_ref), []).append(p)
    for inv in invoices:
        if inv.ttc is None:
            continue
        key = norm_ref(inv.invoice_no)
        exact = [p for p in by_ref.get(key, []) if not p.used and p.payment_date and p.amount is not None]
        if exact:
            if inv.settlement_date is not None and inv.settlement_date != max(p.payment_date for p in exact):
                inv.issues.append("PAYMENT_SOURCE_CONFLICT")
            for p in exact:
                p.used = True
            inv.payments = [(p.payment_date, p.amount or ZERO) for p in exact]
            inv.paid_amount = sum((a for _, a in inv.payments), ZERO)
            inv.settlement_date = max(d for d, _ in inv.payments)
            inv.match_note = "exact_ref"
            continue
        if inv.settlement_date is not None:
            continue
        cands: list[Payment] = []
        sup_words = norm_name(inv.supplier)
        for p in payments:
            if p.used or p.invoice_ref or p.payment_date is None or p.amount is None:
                continue
            if inv.issue_date and p.payment_date < inv.issue_date:
                continue
            if abs(p.amount - inv.ttc) > Decimal("0.01"):
                continue
            if not sup_words or not (sup_words & norm_name(p.counterparty)):
                continue
            cands.append(p)
        if len(cands) == 1:
            p = cands[0]
            p.suggested = True
            inv.issues.append("FUZZY_PAYMENT_MATCH")
            inv.match_note = (f"suggestion non appliquée : virement {p.payment_ref or 'sans réf.'} du {p.payment_date} "
                              f"({p.amount} DH, {p.counterparty}) ; facture gardée impayée tant que non confirmée")
        elif len(cands) > 1:
            inv.issues.append("AMBIGUOUS_PAYMENT")
            review.append({
                "code": "AMBIGUOUS_PAYMENT", "row": inv.row_no,
                "invoice": inv.invoice_no, "supplier": inv.supplier,
                "detail": f"{len(cands)} lignes bancaires pourraient correspondre ; aucune appliquée",
            })
    for p in payments:
        if not p.used and not p.suggested:
            review.append({
                "code": "UNMATCHED_PAYMENT", "row": p.row_no,
                "invoice": p.invoice_ref or "(sans référence)", "supplier": p.counterparty,
                "detail": f"virement {p.payment_ref or '?'} de {p.amount} DH le {p.payment_date} non rattaché à une facture",
            })
    return review


def fine_base(inv: Invoice) -> Decimal:
    """Amount subject to penalty: late-paid part + still-unpaid part (never above TTC)."""
    return min(inv.ttc or ZERO, inv.paid_late + inv.unpaid_amount)


def _check_integrity(inv: Invoice, cfg: Config, seen: dict[tuple[str, str], int]) -> None:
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
    if inv.supplier_ice and not _valid_ice(inv.supplier_ice):
        inv.issues.append("ICE_INVALID")
    key = (norm_ref(inv.supplier), norm_ref(inv.invoice_no))
    if inv.invoice_no and key in seen:
        inv.issues.append("DUPLICATE_INVOICE")
        inv.issues.append("EXCLUDED_AS_DUPLICATE")
    elif inv.invoice_no:
        seen[key] = inv.row_no


def _penalty(inv: Invoice, cfg: Config, scope_start: date | None) -> None:
    if inv.due_date is None or inv.ttc is None or inv.ttc <= 0:
        return
    if inv.disputed:
        inv.issues.append("JUDICIAL_DISPUTE_SUSPENDED")
        return
    if scope_start is None:
        inv.issues.append("OUT_OF_SCOPE_TURNOVER")
        return
    if inv.non_resident:
        inv.issues.append("NON_RESIDENT_OUT_OF_SCOPE")
        return
    if inv.issue_date and inv.issue_date < scope_start:
        inv.issues.append("BEFORE_SCOPE_EFFECTIVE_DATE")
        return
    if inv.issue_date and inv.issue_date < rules.LAW_EFFECTIVE_INVOICES_FROM:
        inv.issues.append("BEFORE_LAW_EFFECTIVE")
        return
    if (inv.issue_date and inv.issue_date < rules.SMALL_INVOICE_EXEMPT_UNTIL
            and inv.ttc <= rules.SMALL_INVOICE_EXEMPT_TTC):
        inv.issues.append("EXEMPT_PRE_2025_SMALL")
        return

    due = inv.due_date
    pays = sorted(inv.payments, key=lambda x: x[0])
    if not pays and inv.settlement_date is not None:
        if inv.settlement_date > cfg.as_of:
            # A future settlement is not a payment yet: never presume it.
            inv.issues.append("FUTURE_SETTLEMENT")
        elif inv.paid_amount > 0:
            pays = [(inv.settlement_date, inv.paid_amount)]
        else:
            # Date without amount: assume full settlement (assumption A3), flagged for review.
            pays = [(inv.settlement_date, inv.ttc)]
            inv.issues.append("PAID_AMOUNT_ASSUMED_FULL")
    future = [x for x in pays if x[0] > cfg.as_of]
    if future:
        inv.issues.append("FUTURE_SETTLEMENT")
        pays = [x for x in pays if x[0] <= cfg.as_of]
    if len(pays) > 1:
        inv.issues.append("SPLIT_PAYMENT")

    paid_total = min(sum((a for _, a in pays), ZERO), inv.ttc)
    if 0 < paid_total < inv.ttc:
        inv.issues.append("PARTIAL_PAYMENT")
    inv.settlement_date = pays[-1][0] if pays else None

    # Each payment strictly after the due date is late on its own amount and its own months.
    inv.late_parts = []
    for d, amt in pays:
        if d > due and amt > 0:
            inv.late_parts.append({"date": d, "amount": amt, "months": rules.delay_months(due, d)})
    inv.paid_late = sum((x["amount"] for x in inv.late_parts), ZERO)
    inv.paid_late_months = inv.late_parts[-1]["months"] if inv.late_parts else []

    inv.unpaid_amount = inv.ttc - paid_total
    inv.unpaid_months = rules.delay_months(due, cfg.as_of) if inv.unpaid_amount > 0 else []
    if inv.unpaid_amount > 0 and inv.unpaid_months:
        inv.issues.append("OVERDUE_STILL_UNPAID")

    raw_q: dict[tuple[int, int], Decimal] = {}
    parts = [(x["amount"], x["months"]) for x in inv.late_parts]
    parts.append((inv.unpaid_amount, inv.unpaid_months))
    for amount, months in parts:
        for q, v in rules.raw_penalty_by_quarter(amount, months).items():
            raw_q[q] = raw_q.get(q, ZERO) + v
    # Rounding: each invoice and quarter is rounded UP to the dirham once (A4).
    inv.fine_by_q = {q: v.quantize(Decimal("1"), rounding=ROUND_CEILING) for q, v in raw_q.items()}
    inv.fine_total = sum(raw_q.values(), ZERO).quantize(Decimal("1"), rounding=ROUND_CEILING) if raw_q else ZERO
    if cfg.quarter:
        inv.fine_quarter = inv.fine_by_q.get(cfg.quarter, ZERO)
        if inv.fine_quarter > 0:
            inv.issues.append("DECLARABLE_LATE_INVOICE")


def analyze(invoices: list[Invoice], payments: list[Payment], cfg: Config) -> dict[str, Any]:
    scope_start = rules.scope_start(cfg.turnover_ht)
    review: list[dict[str, Any]] = _match_payments(invoices, payments)
    seen: dict[tuple[str, str], int] = {}
    holidays_extra = tuple(cfg.extra_holidays)

    for inv in invoices:
        _check_integrity(inv, cfg, seen)
        days = rules.LEGAL_DEADLINE_DAYS
        if inv.agreed_days is not None and inv.agreed_days > rules.MAX_CONTRACTUAL_DAYS:
            inv.issues.append("CLAUSE_OVER_120_NULL")
        elif inv.agreed_days is not None and inv.agreed_days > 0:
            days = inv.agreed_days
        start = _start_date(inv)
        if start is not None:
            inv.due_date, inv.due_rolled = rules.add_legal_days(start, days, cfg.sector, holidays_extra)
            if inv.due_rolled:
                inv.issues.append("DUE_DATE_ROLLED")
        if inv.monthly:
            inv.issues.append("CONTRACT_MONTHLY")
        _penalty(inv, cfg, scope_start)

        for code in dict.fromkeys(inv.issues):  # dedupe, keep order
            if code in NON_REVIEW_CODES:
                continue
            detail = (inv.match_note if code == "FUZZY_PAYMENT_MATCH" else
                      f"TTC={inv.ttc}, émission={inv.issue_date}, échéance={inv.due_date}, règlement={inv.settlement_date}")
            review.append({
                "code": code, "severity": SEVERITY.get(code, "À VÉRIFIER"), "row": inv.row_no,
                "invoice": inv.invoice_no or f"(ligne {inv.row_no})",
                "supplier": inv.supplier, "detail": detail,
            })
    for item in review:
        item.setdefault("severity", SEVERITY.get(item["code"], "À VÉRIFIER"))

    declaration = [i for i in invoices if i.fine_quarter > 0 and "EXCLUDED_AS_DUPLICATE" not in i.issues]
    declaration.sort(key=lambda i: (i.due_date or date.min, i.invoice_no))

    priority_exclusions = {
        "EXCLUDED_AS_DUPLICATE", "OUT_OF_SCOPE_TURNOVER", "BEFORE_SCOPE_EFFECTIVE_DATE", "BEFORE_LAW_EFFECTIVE",
        "NON_RESIDENT_OUT_OF_SCOPE", "JUDICIAL_DISPUTE_SUSPENDED", "INVALID_TTC", "EXEMPT_PRE_2025_SMALL",
        "FUTURE_ISSUE_DATE",
    }
    priority = [
        i for i in invoices
        if i.due_date and i.settlement_date is None and i.ttc and i.ttc > 0
        and not (set(i.issues) & priority_exclusions)
    ]
    priority.sort(key=lambda i: i.due_date)  # type: ignore[arg-type,return-value]

    counted = [i for i in invoices if "EXCLUDED_AS_DUPLICATE" not in i.issues]
    total_fine_q = sum((i.fine_quarter for i in declaration), ZERO)
    total_fine_all = sum((i.fine_total for i in counted), ZERO)

    warnings: list[str] = []
    if cfg.as_of > rules.RATE_VERIFIED_UNTIL:
        warnings.append(f"Taux BAM : vérification officielle limitée au {rules.RATE_VERIFIED_UNTIL.isoformat()} ; "
                        "contrôler le taux en vigueur sur bkam.ma avant dépôt.")
    if cfg.sector == "prive":
        warnings.append("Calendrier : secteur privé (1er janvier non férié). Les fêtes lunaires doivent être "
                        "ajoutées dans extra_holidays, sinon l'échéance peut être fausse.")
    if cfg.turnover_ht and cfg.turnover_ht > rules.TURNOVER_THRESHOLD and cfg.quarter is None:
        warnings.append("Aucune période choisie : l'amende par trimestre n'est pas calculée.")
    warnings.append("Fichier EDI XML non généré : ce fichier ne peut pas être déposé tel quel sur SIMPL.")

    checklist = [
        "[ ] Toutes les factures fournisseurs de la période sont présentes (rapprocher les totaux du grand livre)",
        "[ ] Tous les points BLOQUANT et À VÉRIFIER de la file de revue sont résolus ou justifiés",
        "[ ] Règlements rapprochés des relevés bancaires (date d'encaissement retenue)",
        "[ ] Tout délai conventionnel > 60 jours appuyé par un écrit antérieur à la facture, <= 120 jours",
        "[ ] Échéances tombant sur des fêtes lunaires vérifiées (extra_holidays renseigné)",
        "[ ] Litiges judiciaires documentés (amende suspendue jusqu'au jugement définitif)",
        "[ ] Hypothèses A1 à A8 (rapport) validées par l'expert-comptable",
        "[ ] Visa de l'état : expert-comptable / comptable agréé (CAC si CA >= 50 MDH), attestation jointe",
        "[ ] Fichier XML EDI généré et validé contre le cahier des charges DGI (non inclus dans SimplGuard v0)",
        "[ ] Cet outil est une aide à la préparation, pas un avis juridique ou fiscal",
    ]

    return {
        "config": cfg,
        "declaration": declaration,
        "review": review,
        "priority": priority,
        "warnings": warnings,
        "summary": {
            "invoices_read": len(invoices),
            "payments_read": len(payments),
            "declarable_count": len(declaration),
            "total_fine_quarter": total_fine_q,
            "total_fine_all_periods": total_fine_all,
            "filing_penalty_if_missed": rules.filing_penalty(cfg.turnover_ht),
            "review_items": len(review),
            "blocking_items": sum(1 for r in review if r["severity"] == "BLOQUANT"),
            "scope_start": scope_start,
            "filing_deadline": rules.filing_deadline(*cfg.quarter, sector=cfg.sector) if cfg.quarter else None,
            "missing_invoice_fine": rules.MISSING_INVOICE_FINE,
        },
        "checklist": checklist,
        "assumptions": rules.ASSUMPTIONS,
    }
