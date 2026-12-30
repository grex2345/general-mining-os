# SimplGuard — Offline back-office desk for Moroccan SMEs (Law 69-21)

**Zero paid APIs. Zero model downloads. Zero network calls. Python standard library only.**

This is a working tool, not a pitch. It turns raw supplier-invoice and bank-payment
exports (CSV or XLSX) into an audit-ready Law 69-21 payment-deadline declaration,
a human review queue, and a cash-flow payment-priority list.

## Why this and not an "AI assistant"

We investigated the market first (`docs/simplguard/AGENCY-COUNCIL.md`,
`docs/simplguard/MARKET-EVIDENCE.md`). Two facts drove the design:

1. **A fine calculator is already free** (deadline.ma, xmlsimpl.ma, billora.ma).
   Charging for one is not a business.
2. **In accounting, a plausible wrong digit creates a legal penalty.** All
   arithmetic here is `decimal.Decimal` with named, tested rules — no LLM touches
   a number. The hard part is upstream: reconciling messy real exports and
   catching missing/contradictory invoices *before* the DGI charges **5,000 DH
   per omitted or inaccurate invoice**.

Optional local models (Ollama + Qwen etc.) or OCR (Docling / Tesseract) can be
added *later* for unstructured scans or drafting French/Arabic follow-up messages,
strictly behind a human approval gate. They are deliberately not in v1.

## What it does

- Reads French/English CSV or `.xlsx` exports (built-in stdlib XLSX reader/writer)
- Applies Law 69-21 / art. 78-1..78-6:
  - scope (>2,000,000 DH HT, bracket phase-in dates, non-resident exclusion)
  - 60-day default from **invoice issue date**, written contractual term up to 120 days
    (a clause >120 days is void → 60), weekend/fixed-holiday rollover
  - BAM first-month rate history (3.00% → 2.75% → 2.50% → 2.25%) + 0.85% per
    started month, on TTC paid late or still unpaid, rounded up to 1 DH
  - penalty split by quarter (DGI circular example 1 reproduced in tests)
  - quarterly SIMPL deadline rolled to next business day (T4 2026 → 1 Feb 2027)
  - flat filing sanction by turnover bracket (5,000–250,000 DH)
- Reconciles bank payments: exact reference match, or unambiguous supplier+amount
  fuzzy match **flagged for human review**; ambiguous cases are never auto-applied
- Audits: duplicates, missing invoice numbers, invalid/negative amounts, date
  inversions, over-120 clauses, overdue-unpaid, unmatched bank lines, judicial
  disputes, non-resident, pre-scope invoices, lunar-holiday caution
- Writes: `declaration_T4_2026.csv`, `.xlsx` (Synthèse + État détaillé + File de
  revue), `review_queue.csv`, `payment_priority.csv`, `audit_report.md`, `report.html`

## Run it on the included synthetic sample

```bash
python3 -m simplguard audit \
  --invoices simplguard/samples/factures_fournisseurs.csv \
  --payments simplguard/samples/reglements_banque.csv \
  --config simplguard/samples/config.json \
  --out /tmp/simplguard-demo --xlsx --html
```

Sample result (fictional Atlas Distribution SARL, CA 5.4 MDH, T4 2026):
15 invoices read → 6 to declare → **8,889 DH** estimated penalty, **8** human-review
items, **5,000 DH** flat sanction if the declaration is missed, **5,000 DH** per
omitted invoice, SIMPL deadline **2027-02-01**.

## Use it on real data

```bash
python3 -m simplguard audit \
  --invoices /path/export_factures.xlsx \
  --payments /path/releve_banque.csv \
  --turnover 5400000 \
  --quarter "T4 2026" \
  --as-of 2026-12-30 \
  --out ./declaration --xlsx --html
```

Accepted column names are French or English, accented or not; see `ALIASES` in
`simplguard/io.py`. Minimum needed: `N° facture`, `Fournisseur`, `Date émission`,
`Montant TTC`, `Date règlement` (or a matching bank-payment file).
Optional: `Délai conventionnel (j)`, `Mois de livraison`, `Litige`, `Non résident`,
`ICE fournisseur`.

## Verify

```bash
python3 -m unittest discover -s simplguard/tests -v    # 36 tests, all offline
```

Tests include both official DGI circular examples (due-date arithmetic, month
counting, quarter split), BAM rate history, holiday rollovers, all sanction
brackets, XLSX round-trip, reconciliation edge cases, and a CLI end-to-end run.

## Honest limits

- Lunar religious holidays are not computable by a fixed rule → flagged for manual check.
- Partial payments spread across multiple dates are simplified to one settlement date.
- Sectoral 180-day decrees, special regimes and EDI XML generation are not included.
- Output is a **preparation aid**, never a filing or legal/tax opinion. A human must
  clear the review queue and obtain the accountant's visa before SIMPL submission.
- No claims of product-market fit yet: see the 4 go/no-go criteria in
  `docs/simplguard/AGENCY-COUNCIL.md`.
