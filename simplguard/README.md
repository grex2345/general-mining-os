# SimplGuard — Law 69-21 payment-deadline preparation desk (offline)

**Status: NOT VALIDATED FOR PRODUCTION. Output is a DRAFT, never a filing.**
Read `docs/simplguard/VALIDATION.md` (rule check, bugs, assumptions) and
`docs/simplguard/MARKET-EVIDENCE.md` (competitors and demand) before using it.

Zero paid APIs. Zero network calls. Python standard library only. No AI in the numeric path.

## What it does

Reads a supplier-invoice export and an optional bank-payment export (CSV or XLSX, French or English
headers, Windows-1252 or UTF-8), then produces:

- `declaration_T4_2026.csv` / `.xlsx` — state of late invoices, in the order of the DGI form,
  with one line per invoice and the detail of each late payment (its own date, amount and months)
- `review_queue.csv` — points to check, graded BLOQUANT / À VÉRIFIER / INFO
- `payment_priority.csv` — open invoices with the extra penalty if they slip one more month
- `audit_report.md` and `report.html` — accountant-style report, marked BROUILLON
- Checklist before any filing (the visa, the EDI file and the human review are still required)

## Rules implemented (summary; tags and sources in VALIDATION.md)

- 60 days by default, up to 120 days if agreed, from the issue date. A longer clause is void.
  Day of issue counts as day 1 (DGI example: 17/07/2023 + 60 = 14/09/2023).
- Penalty = TTC × (BAM rate at end of first delay month + 0.85 % per extra started month),
  rounded up to 1 DH per invoice and quarter. BAM rate table verified to 19/03/2026.
- **Each payment is judged on its own date and amount.** Two late partial payments are
  two penalty parts. An unpaid remainder is penalised up to `as_of`.
- Weekend and fixed-holiday roll-forward. Lunar holidays are **not** computed: pass them in
  `extra_holidays` in the config.
- Scope by turnover (2 MDH HT threshold, phase-in by bracket), non-resident and judicial
  dispute exclusions, pre-2025 invoices ≤ 10 000 DH TTC excluded (secondary sources).
- Quarterly SIMPL deadlines, filing sanction by turnover bracket, 5 000 DH per omitted invoice.

## Bank reconciliation (conservative)

- **Exact invoice reference** in the bank file: applied. If the invoice file already has a
  different settlement date, a `PAYMENT_SOURCE_CONFLICT` review item is raised and the bank wins.
- **Supplier name + exact amount, no reference**: never applied. It appears as a suggestion,
  and the invoice stays unpaid in the calculation until someone confirms it.
- Several candidates: nothing applied, `AMBIGUOUS_PAYMENT`.
- Overpaid invoice: `PAID_EXCEEDS_TTC` (blocking), paid amount capped at TTC.

## Run it on the included synthetic samples (fictional companies)

```bash
# Atlas Distribution SARL — 15 invoices, reference case
python3 -m simplguard audit \
  --invoices simplguard/samples/factures_fournisseurs.csv \
  --payments simplguard/samples/reglements_banque.csv \
  --config simplguard/samples/config.json \
  --out /tmp/simplguard-demo --xlsx --html

# Edge cases — 13 invoices (split payments, quarter boundary, holiday roll, 90/120/150-day clauses, dispute, non-resident, future settlement, overpayment, monthly contract, bad ICE)
python3 -m simplguard audit \
  --invoices simplguard/samples/cas_limites_factures.csv \
  --payments simplguard/samples/cas_limites_reglements.csv \
  --turnover 5400000 --as-of 2026-12-30 --quarter "T4 2026" \
  --out /tmp/simplguard-edge --xlsx --html
```

Expected results: Atlas — 6 invoices to declare, **8 888 DH** for T4 2026.
Edge cases — 7 invoices, **4 489 DH** for T4 2026, 4 blocking items. Every value was calculated by
hand first (table in VALIDATION.md §5).

Sample reports (static copies): `samples/demo_report.html`, `samples/cas_limites_report.html`.

## Use it on real data (only after reading the honest limits)

```bash
python3 -m simplguard audit \
  --invoices /path/export_factures.xlsx \
  --payments /path/releve_banque.csv \
  --turnover 5400000 --as-of 2026-12-30 --quarter "T4 2026" \
  --out ./declaration --xlsx --html
```

Always pass `--as-of` for a filing. Otherwise the analysis date is today and results change.
Accepted headers are listed in `ALIASES` in `simplguard/io.py`. Minimum: `N° facture`,
`Fournisseur`, `Date émission`, `Montant TTC`, plus `Date règlement` or a bank file with
`Référence facture`. Optional: `Délai conventionnel (j)`, `Mois de livraison`,
`Contrat mensuel`, `Litige`, `Non résident`, `ICE fournisseur`.

## Verify

```bash
python3 -m unittest discover -s simplguard/tests -v     # 63 tests, offline
```

Tests include: both DGI examples at rule level and end-to-end; split late payments; quarter
boundary; holiday roll; 90/120/150-day clauses; dispute; non-resident; future settlement;
overpayment; bank-reference alias; generic-word false matches; formula injection in CSV and
XLSX; Windows-1252 input; invalid XLSX; the CLI on both datasets.

## Honest limits

- **Not a filing tool.** No EDI XML is produced, so the output cannot be uploaded to SIMPL.
- **Not a visa.** The accountant (or CAC) must review and sign. The checklist is a reminder only.
- Lunar holidays, sectoral 180-day regimes and special regimes are not computed.
- Per-payment declaration in the EDI format is unconfirmed (assumption A-list in `rules.py`).
- Quarterly split of a fine (A1) and rounding granularity (A4) are interpretations.
- Only stdlib-written XLSX was tested. Files from Excel or Sage are untested.
- The HTML report was checked for structure, not in a browser.
- The ZIP size check trusts the ZIP header; a crafted archive can still expand.
- Not a security audit.
- No market claim. The desk is not a product until interviews confirm a need (see MARKET-EVIDENCE.md).
