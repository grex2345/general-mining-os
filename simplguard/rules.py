"""Deterministic rule engine for Morocco Law 69-21 (payment terms between traders).

Every constant below carries a source tag. Tags:
  [V]  verified against an official text or a DGI publication (see docs/simplguard/VALIDATION.md)
  [S]  stated by secondary sources only (law firms, press) - must be confirmed by a professional
  [A]  assumption made by SimplGuard - must be confirmed before a real filing

No float arithmetic: money uses decimal.Decimal throughout.
Not legal, tax or audit advice; binding determinations belong to an expert-comptable.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING

# --- Payment terms (art. 78-2 Code de commerce) ---------------------------------
LEGAL_DEADLINE_DAYS = 60            # [V] default when no term is agreed
MAX_CONTRACTUAL_DAYS = 120          # [V] ceiling for an agreed term
MAX_SECTORAL_DAYS = 180             # [V] only by decree after Competition Council opinion
# [V] A clause above 120 days is void: the 60-day legal term applies (NC 734 / press synthesis [S]).

# --- Fine (art. 78-3) -----------------------------------------------------------
MONTHLY_INCREMENT = Decimal("0.0085")  # [V] 0.85 % per additional started month
TURNOVER_THRESHOLD = Decimal("2000000")  # [V] HT, last closed fiscal year
MISSING_INVOICE_FINE = 5000              # [V] per missing or inaccurate invoice (art. 78-6)
SMALL_INVOICE_EXEMPT_TTC = Decimal("10000")  # [S] invoices issued before 2025-01-01 and <= 10 000 DH TTC
SMALL_INVOICE_EXEMPT_UNTIL = date(2025, 1, 1)

# BAM key rate in force, by effective date. Applied at the END of the first month of delay
# (DGI communiqué Dec 2024: delays starting 1 Dec 2024 -> 2.5 %). [V] BAM decision history.
FIRST_MONTH_RATES: tuple[tuple[date, Decimal], ...] = (
    (date(2023, 3, 23), Decimal("0.0300")),  # BAM decision 23/03/2023
    (date(2024, 6, 27), Decimal("0.0275")),  # BAM decision 27/06/2024
    (date(2024, 12, 19), Decimal("0.0250")), # BAM decision 19/12/2024 (effective per DGI communiqué)
    (date(2025, 3, 20), Decimal("0.0225")),  # BAM decision 20/03/2025 (effective 20/03/2025)
)
# [V] bkam.ma decision history lists 2.25 % up to 19/03/2026 (last decision we checked directly).
# Later decisions were NOT checked on bkam.ma. A secondary aggregator reported 2.25 % on 02/12/2026
# (unverified, not used as a source). Re-check bkam.ma before any filing.
RATE_VERIFIED_UNTIL = date(2026, 3, 19)

# --- Scope (phase-in by turnover, art. 78-1 / transitional provisions) ----------
# [V] Finaudit / CGEM / DGI guide: invoices issued from these dates.
SCOPE_EFFECTIVE: tuple[tuple[Decimal, date], ...] = (
    (Decimal("10000000"), date(2025, 1, 1)),       # 2M < CA <= 10M
    (Decimal("50000000"), date(2024, 1, 1)),       # 10M < CA <= 50M
    (Decimal("500000000000"), date(2023, 7, 1)),   # CA > 50M
)
LAW_EFFECTIVE_INVOICES_FROM = date(2023, 7, 1)  # [V] DGI guide: issue date cannot precede 01/07/2023

# --- Declaration (art. 78-4 / 78-6) ---------------------------------------------
# [V] Flat penalty per infraction on late/missing filing, by last-year turnover HT.
FILING_FINES: tuple[tuple[Decimal, int], ...] = (
    (Decimal("10000000"), 5000),
    (Decimal("50000000"), 12500),
    (Decimal("200000000"), 50000),
    (Decimal("500000000"), 125000),
)
FILING_FINE_TOP = 250000
# [V] Quarterly from 2026 for every company above 2 MDH HT (DGI guide, periodicity table).

# --- Holidays --------------------------------------------------------------------
# [V] Decree 2-04-426 (private sector) + decree 2-26-14 (31 Oct added from 2026).
# [S] 14 January: decree 2-23-1000 (private) cited by Juritheque; not re-checked on BO.
# [V] 1 January is a public-administration holiday only (decree 2-77-169), not private.
PRIVATE_FIXED_HOLIDAYS = (
    (1, 11), (1, 14), (5, 1), (7, 30), (8, 14), (8, 20), (8, 21), (11, 6), (11, 18),
)
PUBLIC_EXTRA_HOLIDAYS = ((1, 1),)
UNITY_DAY = (10, 31)  # added by decrees of 27/01/2026


def fixed_holidays(year: int, sector: str = "prive", extra: tuple[date, ...] = ()) -> set[date]:
    """Fixed-date holidays. Religious lunar holidays are NOT computed: pass them in `extra`."""
    fixed = list(PRIVATE_FIXED_HOLIDAYS)
    if sector == "public":
        fixed += list(PUBLIC_EXTRA_HOLIDAYS)
    if year >= 2026:
        fixed.append(UNITY_DAY)
    days = {date(year, m, d) for m, d in fixed}
    days |= {d for d in extra if d.year == year}
    return days


def is_business_day(d: date, holidays: set[date] | None = None, sector: str = "prive") -> bool:
    h = holidays if holidays is not None else fixed_holidays(d.year, sector)
    return d.weekday() < 5 and d not in h


def roll_to_business_day(d: date, sector: str = "prive", extra: tuple[date, ...] = ()) -> tuple[date, bool]:
    """Roll Sat/Sun/holiday to next business day. Returns (date, was_rolled). [V] art. 78-2 practice."""
    holidays = fixed_holidays(d.year, sector, extra) | fixed_holidays(d.year + 1, sector, extra)
    cur = d
    for _ in range(15):
        if is_business_day(cur, holidays):
            return cur, cur != d
        cur += timedelta(days=1)
    return d, False


def add_legal_days(issue: date, days: int = LEGAL_DEADLINE_DAYS, sector: str = "prive",
                   extra: tuple[date, ...] = ()) -> tuple[date, bool]:
    """Issue day counts as day 1: 17/07/2023 + 60 days -> 14/09/2023 (DGI example) [V]."""
    raw = issue + timedelta(days=days - 1)
    return roll_to_business_day(raw, sector, extra)


def month_end(d: date) -> date:
    nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def first_month_rate(on: date) -> Decimal:
    """BAM key rate in force on `on`. Call with the END of the first month of delay."""
    rate = FIRST_MONTH_RATES[0][1]
    for effective, value in FIRST_MONTH_RATES:
        if on >= effective:
            rate = value
    return rate


def delay_months(due: date, reference: date) -> list[date]:
    """Calendar months touched by the delay (DGI method [V]).

    Delay day 1 = due + 1. Due 14/09/2023, paid 10/11/2023 -> Sep, Oct, Nov = 3 months.
    Each entry is the 1st day of the month. Paying on the due date is not late.
    """
    if reference <= due:
        return []
    start = due + timedelta(days=1)
    months: list[date] = []
    year, month = start.year, start.month
    while (year, month) <= (reference.year, reference.month):
        months.append(date(year, month, 1))
        month += 1
        if month > 12:
            month = 1
            year += 1
    return months


def rate_for_months(months: list[date]) -> Decimal:
    """Total penalty rate: BAM rate at end of first delay month + 0.85 % per further month."""
    if not months:
        return Decimal("0")
    return first_month_rate(month_end(months[0])) + MONTHLY_INCREMENT * (len(months) - 1)


def fine_for_months(amount_ttc: Decimal, months: list[date]) -> Decimal:
    """Penalty = TTC x total rate, rounded UP to the dirham (art. 78-3 [V])."""
    if not months or amount_ttc <= 0:
        return Decimal("0")
    return (amount_ttc * rate_for_months(months)).quantize(Decimal("1"), rounding=ROUND_CEILING)


def quarter_of(d: date) -> tuple[int, int]:
    return (d.year, (d.month - 1) // 3 + 1)


def raw_penalty_by_quarter(amount_ttc: Decimal, months: list[date]) -> dict[tuple[int, int], Decimal]:
    """UNROUNDED penalty split by the quarter of each delay month [A] (A1).

    First month uses the BAM rate; each further month adds 0.85 %. The caller rounds
    once per invoice and quarter so that parts are not rounded separately.
    """
    result: dict[tuple[int, int], Decimal] = {}
    if not months or amount_ttc <= 0:
        return result
    first_rate = first_month_rate(month_end(months[0]))
    for idx, month_start in enumerate(months):
        rate = first_rate if idx == 0 else MONTHLY_INCREMENT
        key = quarter_of(month_start)
        result[key] = result.get(key, Decimal("0")) + amount_ttc * rate
    return result


def fine_by_quarter(amount_ttc: Decimal, months: list[date]) -> dict[tuple[int, int], Decimal]:
    """Rounded-up (per dirham) penalty per quarter for a single amount."""
    return {k: v.quantize(Decimal("1"), rounding=ROUND_CEILING)
            for k, v in raw_penalty_by_quarter(amount_ttc, months).items()}


def filing_deadline(year: int, quarter: int, sector: str = "prive") -> tuple[date, bool]:
    """Quarterly SIMPL deadline: end of month following the quarter, rolled to business day.

    [V] T3 2026 -> 2 Nov 2026 (31 Oct is a Saturday; Hespress/DGI 30/10/2026).
    [A] Roll-forward for weekend/holiday deadline assumed, consistent with that DGI date.
    """
    if quarter == 4:
        raw = date(year + 1, 1, 31)
    else:
        raw = month_end(date(year, quarter * 3 + 1, 1))
    return roll_to_business_day(raw, sector)


def filing_penalty(turnover_ht: Decimal) -> int:
    if turnover_ht <= TURNOVER_THRESHOLD:
        return 0
    for ceiling, amount in FILING_FINES:
        if turnover_ht <= ceiling:
            return amount
    return FILING_FINE_TOP


def scope_start(turnover_ht: Decimal) -> date | None:
    if turnover_ht <= TURNOVER_THRESHOLD:
        return None
    for ceiling, start in SCOPE_EFFECTIVE:
        if turnover_ht <= ceiling:
            return start
    return date(2023, 7, 1)


def quarter_label(year: int, quarter: int) -> str:
    return f"T{quarter} {year}"


# Assumptions that a professional must confirm before any real filing.
ASSUMPTIONS: tuple[tuple[str, str], ...] = (
    ("A1", "Répartition trimestrielle de l'amende : chaque mois de retard est rattaché au trimestre où il tombe. "
           "Interprétation de l'état DGI, non confirmée par écrit."),
    ("A2", "Encours impayé compté jusqu'à la date de référence de l'analyse (paramètre as_of), "
           "pas jusqu'à la fin du trimestre."),
    ("A3", "Une facture réglée sans montant payé renseigné est considérée comme payée intégralement "
           "à la date de règlement."),
    ("A4", "Arrondi de l'amende à l'unité supérieure par facture et par tranche trimestrielle "
           "(les sources secondaires évoquent aussi un arrondi au total trimestriel)."),
    ("A5", "Report de l'échéance au premier jour ouvrable (week-ends et jours fériés fixes) ; "
           "fêtes lunaires non calculées, à passer dans extra_holidays."),
    ("A6", "Le 1er janvier n'est pas férié pour une entreprise privée ; le 14 janvier l'est (décret 2-23-1000, [S])."),
    ("A7", "Une facture n'est pas en litige sauf si la colonne Litige l'indique ; litige = suspension de l'amende "
           "jusqu'au jugement définitif (art. 78-3)."),
    ("A8", "Le seuil de 2 000 000 DH et les tranches de chiffre d'affaires utilisent le CA HT du dernier exercice clos "
           "saisi par l'utilisateur."),
)


@dataclass(frozen=True)
class RuleInfo:
    code: str
    source: str


RULE_SOURCES = {
    "delay_day1": RuleInfo("due = issue + (N-1) days, day 1 = issue", "V: DGI example 17/07/2023 + 60 = 14/09/2023"),
    "months": RuleInfo("each calendar month touched counts in full", "V: DGI example Sep/Oct/Nov = 3"),
    "rate": RuleInfo("BAM rate at end of 1st month + 0.85 % per extra month", "V: art. 78-3, DGI communiqué 2024"),
    "rounding": RuleInfo("penalty rounded up to the dirham", "V: art. 78-3 / press synthesis"),
    "filing_fine": RuleInfo("5 000 / 12 500 / 50 000 / 125 000 / 250 000 DH", "V: art. 78-6, DGI guide"),
    "per_invoice": RuleInfo("5 000 DH per omitted or inaccurate invoice", "V: art. 78-6"),
}
