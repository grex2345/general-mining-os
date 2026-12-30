"""Deterministic rule engine for Morocco Law 69-21 payment terms.

Sources (verified 2026-12-30):
  - DGI Guide SIMPL - Délais de paiement (tax.gov.ma)
  - Circular note NC 734, art. 78-1 to 78-6 of the Code de commerce
  - References documented in docs/simplguard/AGENCY-COUNCIL.md

No float arithmetic: money uses decimal.Decimal throughout.
Not legal, tax or audit advice; route binding determinations to an expert-comptable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING

LEGAL_DEADLINE_DAYS = 60
MAX_CONTRACTUAL_DAYS = 120
MAX_SECTORAL_DAYS = 180
MONTHLY_INCREMENT = Decimal("0.0085")
TURNOVER_THRESHOLD = Decimal("2000000")
MISSING_INVOICE_FINE = 5000

# First-month rate by the date the delay starts (BAM key rate at end of first month
# of delay). 2.25% since 2025-03-01, maintained by BAM on 2026-09-22 / 2026-12-15.
FIRST_MONTH_RATES: tuple[tuple[date, Decimal], ...] = (
    (date(1900, 1, 1), Decimal("0.0300")),
    (date(2024, 6, 1), Decimal("0.0275")),
    (date(2024, 12, 1), Decimal("0.0250")),
    (date(2025, 3, 1), Decimal("0.0225")),
)

# Scope entry by annual turnover HT (last closed fiscal year).
# Upper bound of each turnover bracket -> date from which invoices enter scope
SCOPE_EFFECTIVE: tuple[tuple[Decimal, date], ...] = (
    (Decimal("10000000"), date(2025, 1, 1)),       # 2M < CA <= 10M
    (Decimal("50000000"), date(2024, 1, 1)),       # 10M < CA <= 50M
    (Decimal("500000000000"), date(2023, 7, 1)),   # CA > 50M
)

# Flat penalty for late / missing / unpaid declaration (per infraction).
FILING_FINES: tuple[tuple[Decimal, int], ...] = (
    (Decimal("10000000"), 5000),
    (Decimal("50000000"), 12500),
    (Decimal("200000000"), 50000),
    (Decimal("500000000"), 125000),
)

# Fixed Moroccan public holidays (Gregorian only). Religious lunar holidays are
# NOT computable here and are flagged for human review.
FIXED_HOLIDAYS = (
    (1, 1),   # New Year
    (1, 11),  # Independence Manifesto
    (1, 14),  # Amazigh New Year
    (5, 1),   # Labour Day
    (7, 30),  # Throne Day
    (8, 14),  # Oued Ed-Dahab
    (8, 20),  # Revolution of King and People
    (8, 21),  # Youth Day
    (10, 31), # Unity Day (from 2026)
    (11, 6),  # Green March
    (11, 18), # Independence Day
)


def fixed_holidays(year: int) -> set[date]:
    return {date(year, m, d) for m, d in FIXED_HOLIDAYS if not (m == 10 and d == 31 and year < 2026)}


def is_business_day(d: date, holidays: set[date] | None = None) -> bool:
    h = holidays if holidays is not None else fixed_holidays(d.year)
    return d.weekday() < 5 and d not in h


def roll_to_business_day(d: date) -> tuple[date, bool]:
    """Roll Sat/Sun/fixed holiday to next business day. Returns (date, was_rolled)."""
    holidays = fixed_holidays(d.year)
    cur = d
    for _ in range(15):
        if is_business_day(cur, holidays):
            return cur, cur != d
        cur += timedelta(days=1)
    return d, False


def add_legal_days(issue: date, days: int = LEGAL_DEADLINE_DAYS) -> tuple[date, bool]:
    """Issue day counts as day 1 (DGI circular NC 734): 17/07/2023 + 60 -> 14/09/2023."""
    raw = issue + timedelta(days=days - 1)
    return roll_to_business_day(raw)


def first_month_rate(delay_start: date) -> Decimal:
    """BAM rate applicable at the end of the first month of delay."""
    rate = FIRST_MONTH_RATES[0][1]
    for effective, value in FIRST_MONTH_RATES:
        if delay_start >= effective:
            rate = value
    return rate


def delay_months(due: date, reference: date) -> list[date]:
    """Return the calendar months counted as delay months (DGI method).

    Day 1 of delay is due + 1 day. Every calendar month touched by the delay
    counts as a full month (DGI example: due 14/09, paid 10/11 -> Sep, Oct, Nov = 3).
    Each entry is the 1st of that month.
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


def fine_for_months(ttc: Decimal, months: list[date]) -> Decimal:
    """Penalty = TTC * [first-month rate + 0.85% * (N - 1)], rounded up to 1 DH."""
    if not months:
        return Decimal("0")
    rate = first_month_rate(months[0]) + MONTHLY_INCREMENT * (len(months) - 1)
    return (ttc * rate).quantize(Decimal("1"), rounding=ROUND_CEILING)


def quarter_of(d: date) -> tuple[int, int]:
    return (d.year, (d.month - 1) // 3 + 1)


def fine_by_quarter(ttc: Decimal, months: list[date]) -> dict[tuple[int, int], Decimal]:
    """Split penalty across quarters: first delay month takes BAM rate, others 0.85%."""
    result: dict[tuple[int, int], Decimal] = {}
    if not months:
        return result
    base_rate = first_month_rate(months[0])
    for idx, month_start in enumerate(months):
        rate = base_rate if idx == 0 else MONTHLY_INCREMENT
        amount = (ttc * rate).quantize(Decimal("1"), rounding=ROUND_CEILING)
        key = quarter_of(month_start)
        result[key] = result.get(key, Decimal("0")) + amount
    return result


def filing_deadline(year: int, quarter: int) -> tuple[date, bool]:
    """SIMPL quarterly deadline: end of month following the quarter, rolled to business day."""
    if quarter == 4:
        raw = date(year + 1, 1, 31)
    else:
        raw = date(year, quarter * 3 + 2, 1) - timedelta(days=1)
    return roll_to_business_day(raw)


def filing_penalty(turnover_ht: Decimal) -> int:
    if turnover_ht <= TURNOVER_THRESHOLD:
        return 0
    for ceiling, amount in FILING_FINES:
        if turnover_ht <= ceiling:
            return amount
    return 250000


def scope_start(turnover_ht: Decimal) -> date | None:
    if turnover_ht <= TURNOVER_THRESHOLD:
        return None
    for ceiling, start in SCOPE_EFFECTIVE:
        if turnover_ht <= ceiling:
            return start
    return date(2023, 7, 1)


@dataclass(frozen=True)
class QuarterKey:
    year: int
    quarter: int

    @property
    def label(self) -> str:
        return f"T{self.quarter} {self.year}"


def quarter_label(year: int, quarter: int) -> str:
    return f"T{quarter} {year}"
