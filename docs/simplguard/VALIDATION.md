# SimplGuard — validation report (2026-12-30)

**Status: NOT VALIDATED FOR PRODUCTION.** The engine is tested against hand-computed
cases and the two official DGI examples. It has never processed a real company export,
no accountant has reviewed its output, and no customer has confirmed the need.

Run everything offline:

```bash
python3 -m unittest discover -s simplguard/tests -v     # 63 tests, all pass
```

Tags used below: **[V]** verified against an official or directly fetched source
(DGI guide, Law 69-21 text, bkam.ma), **[S]** secondary source only (2+ concordant
firms, not confirmed by DGI text), **[A]** assumption that a professional must confirm.

---

## 1. Rule-by-rule check (DGI / BAM / Law 69-21)

| # | Rule | Implementation | Source | Status |
|---|------|----------------|--------|--------|
| R1 | Default term 60 days from invoice issue date; day of issue counts as day 1 | `add_legal_days`: issue + (N−1) | [V] DGI example 17/07/2023 + 60 = 14/09/2023 | Reproduced (test) |
| R2 | Agreed term up to 120 days; a clause above 120 is void → 60 days | `MAX_CONTRACTUAL_DAYS`, flag `CLAUSE_OVER_120_NULL` (BLOQUANT) | [V] art. 78-2 via DGI guide and firm summaries | Tested |
| R3 | Example 2: 90 days agreed, issue 23/08/2023 → due 20/11/2023 | engine end-to-end | [V] DGI guide example | Reproduced (test) |
| R4 | Start = issue date; if issued after the delivery month, start = end of delivery month | `_start_date` | [V] art. 78-2 (issue by last day of delivery month) | Tested |
| R5 | Monthly-period contracts start on the 1st of the next month | `monthly` flag | [S] OMAG docs, Quantis; not seen in DGI text fetched | Tested, flagged `CONTRACT_MONTHLY` |
| R6 | Weekend / fixed holiday → next business day | `roll_to_business_day` | [V] principle; list in `rules.py` | Tested |
| R7 | Lunar religious holidays | **not computed** | — | Open: user must pass `extra_holidays` |
| R8 | Delay months: every calendar month touched counts in full; paid on due date = not late | `delay_months` | [V] DGI example Sep/Oct/Nov = 3 months | Reproduced (test) |
| R9 | Penalty = TTC × (BAM rate at end of 1st delay month + 0.85 % × extra months) | `rate_for_months` | [V] art. 78-3 and DGI example 1 (3 % → 5 640 DH) | Reproduced (test) |
| R10 | BAM key rate history: 3.00 % (23/03/2023), 2.75 % (27/06/2024), 2.50 % (19/12/2024), 2.25 % (20/03/2025), maintained 19/03/2026 | `FIRST_MONTH_RATES` | [V] bkam.ma decisions page, fetched | Tested (boundary 19/03 vs 20/03/2025) |
| R11 | Rate after 19/03/2026 | not verified | — | **Open**: re-check bkam.ma; the tool prints a warning after 19/03/2026 |
| R12 | Penalty rounded up to the dirham | `ROUND_CEILING` once per invoice and quarter | [V] art. 78-3 "arrondi"; granularity [A] A4 | Tested; granularity open |
| R13 | Penalty base = unpaid TTC and late-paid TTC; not tax-deductible | base = min(TTC, late-paid + unpaid) | [V] DGI/OMAG; deductibility [S] | Tested (cap) |
| R14 | Late payments declared with their own dates (split payments) | per-payment `late_parts` | [V] OMAG docs describe per-invoice dates; per-payment declaration in EDI [A] | Fixed and tested (bug found this session) |
| R15 | Quarterly declaration deadlines: 30/04, 31/07, 31/10, 31/01 (rolled) | `filing_deadline` | [V] DGI table, XMLSimpl table | Tested; T3 2026 = 2 Nov (31/10 Sat) |
| R16 | Scope: >50 MDH from 01/07/2023; 10–50 MDH from 01/01/2024; 2–10 MDH from 01/01/2025 | `SCOPE_EFFECTIVE` | [V] DGI guide phase-in table | Tested |
| R17 | Filing sanction by turnover: 5 000 / 12 500 / 50 000 / 125 000 / 250 000 DH | `FILING_FINES` | [V] DGI guide, art. 78-6 | Tested |
| R18 | 5 000 DH per omitted or inaccurate invoice | `MISSING_INVOICE_FINE` | [V] art. 78-6 | Reported, not auto-computed |
| R19 | Visa: CAC if CA ≥ 50 MDH; expert-comptable or comptable agréé below | checklist text only | [V] DGI guide, firm summaries | Not enforced (no signature flow) |
| R20 | Declaration required even with no late invoices | output is always a draft; nil case not generated as a filing | [V] DGI guide | Partly (summary only) |
| R21 | Judicial dispute suspends the fine | `disputed` → no penalty, flagged | [V] art. 78-3 per firm summaries; practice [A] A7 | Tested |
| R22 | Non-resident supplier out of scope | `non_resident` → no penalty | [S] firm summaries | Tested; the rule's exact wording is not confirmed |
| R23 | Pre-2025 invoices ≤ 10 000 DH TTC excluded | `EXEMPT_PRE_2025_SMALL` | [S] OMAG aide and Quantis (both say the franchise ends for 2025 invoices) | Implemented and tested; not confirmed in DGI text |
| R24 | Paid amount over TTC is an error | `PAID_EXCEEDS_TTC` (BLOQUANT), paid capped at TTC | logic [A] | Tested |

**Verified-only summary:** R1, R3, R8, R9, R10 (to 19/03/2026), R15, R16, R17 are reproduced
against official material. Everything else is [S] or [A].

---

## 2. Assumptions to confirm with an expert-comptable (A1–A8 in `rules.py`)

| ID | Assumption | Risk if wrong |
|----|-----------|---------------|
| A1 | Each delay month is attributed to the quarter it falls in; a single invoice can appear in two quarters | Quarter amounts wrong for invoices late across quarter ends |
| A2 | Unpaid balance counted up to `as_of`, not to quarter end | Amount for the declared quarter may be overstated or understated |
| A3 | Settlement date with no paid amount = fully paid on that date (flag `PAID_AMOUNT_ASSUMED_FULL`) | Hides an unpaid remainder |
| A4 | Rounding up per invoice and per quarter (sources also mention per quarter total) | ±1 DH per invoice per quarter |
| A5 | Due date rolls to the next business day | One-day error at boundaries |
| A6 | 1 January is not a holiday for private companies; 14 January is ([S] decree 2-23-1000) | Due-date error around New Year |
| A7 | Dispute suspends the fine until final judgement (art. 78-3) | Fine wrongly suspended or wrongly charged |
| A8 | Turnover and brackets use the last closed fiscal year HT entered by the user | Wrong scope or sanction bracket |

Additional open points: whether split payments are declared per payment or per invoice
in the EDI specification (the EDI XML is not generated here); whether the quarterly
split of a fine follows the state layout exactly.

---

## 3. Bugs found and their status

| # | Bug | Severity | Status |
|---|-----|----------|--------|
| B1 | Partial / split payments: one settlement date for the whole invoice, so an early partial payment could be treated as late | High | **Fixed** (per-payment penalty) + test `test_split_late_payments_each_dated` |
| B2 | Bank file column "Référence facture" not mapped, so **no exact-reference payment ever attached** on that format | **Critical** (silent miss → understated/overstated fine) | **Fixed** (`invoice_ref` alias) + test |
| B3 | Name+amount fuzzy match **applied automatically**, letting a wrong payment hide a fine | High | **Fixed**: suggestion only, invoice stays unpaid; test |
| B4 | Generic words (SARL, FOURNISSEUR…) created false supplier matches | High | **Fixed** (stop-words) + test |
| B5 | A future settlement date was presumed "paid" when no amount was given | High | **Fixed** + test |
| B6 | Excess payment not flagged | Medium | **Fixed** (`PAID_EXCEEDS_TTC`, blocking) |
| B7 | Bank line and invoice-file date disagree: silently overwritten | Medium | **Fixed** (`PAYMENT_SOURCE_CONFLICT` review item; bank wins) |
| B8 | Formula injection (CSV/XLSX cells starting with `= + - @`) in outputs | High (accountant opens file in Excel) | **Fixed** (`safe_cell` on all text outputs) + tests |
| B9 | Same column can satisfy two fields (e.g. "Date paiement" → settlement and payment date) | Low (works for the current formats) | **Open**: alias map should be per file type |
| B10 | Rate table flagged as verified until 2026-12-02 (unsourced) | Medium | **Fixed**: now 19/03/2026 (last checked decision) |
| B11 | Quarter split of a fine: per-quarter rounding made the sample total 8 889 vs 8 888 | Low | **Fixed** (single rounding per invoice-quarter); total now 8 888 |
| B12 | Non-UTF-8 exports (Excel "CSV" in Windows-1252) would crash or garble | Medium | **Fixed** (UTF-8 then cp1252) + test |
| B13 | Huge or corrupt XLSX could exhaust memory | Medium | **Partly fixed**: size and row limits, ZIP check. The uncompressed-size check trusts the ZIP header, so a crafted archive can still expand. Streaming limit still needed |
| B14 | `as_of` defaults to today: reruns on other days change results | Low | **Open**: always pass `--as-of` for a filing |

---

## 4. Security review (short)

- No network, no telemetry, no model, no `eval`, no shell from input. Only stdlib (`csv`, `zipfile`, `xml.etree`).
- Formula injection neutralised on output (B8). Input is read as text only.
- File size limit 20 MB, row limit 200 000, ZIP check. Known gap: decompression limit (B13).
- XLSX XML parsed with `xml.etree` (no DTD fetch). Billion-laughs resistance **not tested** in this session.
- Personal data (supplier names, ICE, bank references) stays on the local disk. Outputs in `--out` must be handled as confidential.
- Not a security audit. A pen test or code review by a second person is still needed before any real data is used.

---

## 5. Edge-case datasets

Two datasets are included. Expected values were calculated by hand before the run.

- `simplguard/samples/factures_fournisseurs.csv` + `reglements_banque.csv` — fictional Atlas Distribution SARL (15 invoices). Expected: 6 to declare in T4 2026, **8 888 DH**. Matches (the DGI example 1 split: T4 part 2 040).
- `simplguard/samples/cas_limites_factures.csv` + `cas_limites_reglements.csv` — 13 invoices built for edge cases (CA 5.4 MDH, T4 2026, as_of 30/12/2026).

| Invoice | Case | Hand calculation | Engine |
|---------|------|------------------|--------|
| CL-01 | Two late partial payments, each with its own date (due 31/08 after Sunday roll) | 50k paid 15/09 → Sep 1 125; 50k paid 20/11 → Sep 1 125, Oct+Nov 850 | T3 2 250, T4 850, total 3 100 ✓ |
| CL-02 | Judicial dispute | suspended | 0 ✓ |
| CL-03 | Quarter boundary: due 20/03, paid 05/05 | Mar 2.25 % (T1) = 900; Apr+May 1.70 % (T2) = 680 | T1 900, T2 680 ✓ |
| CL-04 | Holiday roll 01/05 → 04/05, paid on the rolled date | not late | 0 ✓ |
| CL-05 | 90-day clause, due 29/10, paid 05/11 | Oct 2.25 % + Nov 0.85 % × 60 000 | 1 860 ✓ |
| CL-06 | 120-day clause, due 28/09, unpaid | Sep 2.25 % (563) + Oct–Dec 2.55 % (638) | 563 / 638, total 1 200 ✓ |
| CL-07 | 150-day clause void → 60 days; due 30/07 = Throne Day → 31/07 | Aug+Sep 3.10 % (310); Oct–Dec 2.55 % (255) | 310 / 255 ✓ |
| CL-08 | Non-resident | out of scope | 0 ✓ |
| CL-09 | Settlement dated 05/01/2027 (after as_of) | not paid yet; Oct–Dec 3.95 % | 593 ✓ |
| CL-10 | Two transfers totalling more than TTC | blocked, paid capped at TTC | `PAID_EXCEEDS_TTC`, 0 ✓ |
| CL-11 | Monthly contract issued 05/09, delivered Sep | start 01/10, due 29/11 Sun → 30/11, Dec 2.25 % | 180 ✓ |
| CL-12 | ICE with 13 digits | flagged | `ICE_INVALID` blocking ✓ |
| CL-13 | Paid before due date | not late | 0 ✓ |
| Bank | Transfer with no reference, supplier unknown | unmatched | `UNMATCHED_PAYMENT` ✓ |

Not yet covered by a dataset: lunar holidays (not computed), 180-day sectoral clause,
an invoice issued before 01/07/2023, multi-year backlogs, Windows-1252 bank files
from a real bank, and XLSX files produced by Excel/Sage (only stdlib-written XLSX
was tested).

---

## 6. Accountant-grade output (what it is and is not)

- `report.html`: one standalone page, print CSS, status banner "BROUILLON — NON DÉPOSABLE", cards for key figures, full state table with the fields of the DGI form, review queue sorted by severity, payment priorities, assumptions, checklist. Tag structure checked programmatically; **not visually tested in a browser** (no browser in this sandbox).
- `declaration_T4_2026.xlsx`: four sheets (Synthèse, État détaillé, File de revue, Priorités, Hypothèses) plus formula-safe cells.
- Not produced: the EDI XML file required by SIMPL. A user cannot file the output as is. Hence the **30-minute criterion cannot be measured yet** on the real filing path.

---

## 7. Go / No-Go status

| Criterion | Status |
|-----------|--------|
| (1) Both official DGI examples reproduced + ≥ 25 tests | **Met**: both examples reproduced at rule level and end-to-end; 63 tests pass |
| (2) Real export → recognised declaration in < 30 min including review | **Not met**: no real export tested; no EDI output |
| (3) 5 interviews confirm pain and price | **Not met**: no interview done (see MARKET-EVIDENCE.md) |

Production-ready status: **not validated**. Do not describe SimplGuard as production-ready
or as a filing tool.
