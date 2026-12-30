# Market evidence — Law 69-21 SME back office (Morocco)

Research performed 2026-12-30. All facts below are from public sources; untrusted
web content was read for information only.

## 1. The legal obligation (verified across official DGI guide + multiple firms)

- **Law 69-21** amends the Code de commerce (art. 78-1..78-6). Applies to commercial
  companies with annual revenue **> 2,000,000 DH HT**; ≤2 MDH is exempt
  ([7](https://www.maliya.ma/guides/delais-paiement-maroc), [10](https://www.nizam.ma/ressources/rapport-delais-de-paiement-maroc-2026)).
- Phase-in by turnover: >50 MDH from Jul 2023, 10–50 MDH from Jan 2024, 2–10 MDH
  from Jan 2025; since 1 Jan 2025 **no minimum invoice amount** (the 10,000 DH
  exemption was removed) ([4](https://www.upsilon-consulting.com/loi-69-21-delais-paiement/), [8](https://devstation.org/delais-de-paiement-maroc-loi-69-21/)).
- **Only the debtor (buyer) declares** supplier invoices paid late or still unpaid;
  a supplier does not declare its receivables ([6](https://deadline.ma/outils/declaration-delais-de-paiement)).
- **Deadlines:** 60 days from *invoice issue date* by default, ≤120 days by written
  agreement, up to 180 by sectoral decree; due date rolling to next business day
  ([2](https://www.indicac.ma/articles/delai-paiement-maroc), [6](https://deadline.ma/outils/declaration-delais-de-paiement)).
- **Quarterly electronic filing** on DGI **SIMPL – Délais de paiement** in 2026 for
  everyone >2 MDH, **even with zero late invoices** (nil declaration mandatory).
  Deadlines: 30 Apr, 31 Jul, 31 Oct, 31 Jan (rolled to business day) — **T4 2026
  due Monday 1 Feb 2027** ([1](https://www.tax.gov.ma/wps/wcm/connect/ed4fcb09-def8-4b5f-b260-7e40e0e1ceff/Guide+SIMPL_D%C3%A9lais+de+paiement.pdf?MOD=AJPERES&CACHEID=ROOTWORKSPACE-ed4fcb09-def8-4b5f-b260-7e40e0e1ceff-oIk0yiG), [6](https://deadline.ma/outils/declaration-delais-de-paiement)).
- **Fine:** TTC amount paid late/unpaid × [BAM key rate at end of first delay month
  (2.25% since Mar 2025, maintained Dec 2026) + 0.85% per additional started month],
  paid to the Treasury, non-deductible. Judicial disputes suspended until judgment
  ([9](https://billora.ma/en/blog/delais-de-paiement-maroc-loi-69-21), [7](https://www.maliya.ma/guides/delais-paiement-maroc)).
- **Sanctions:** late/missing filing 5,000 / 12,500 / 50,000 / 125,000 / 250,000 DH
  by turnover bracket; **5,000 DH per missing or inaccurate invoice** in a filed
  statement; statement must be visaed by expert-comptable / comptable agréé (CAC
  if CA ≥ 50 MDH) even for nil declarations ([3](https://aube.ma/blog/declaration-delais-paiement-maroc-loi-69-21), [5](https://codename.ma/en/blog/law-69-21-on-payment-deadlines-obligations-fines-and-automated-invoice-tracking)).

## 2. Competitive check — why we did NOT build "another calculator"

| Existing | What it offers | Gap we address |
| --- | --- | --- |
| [deadline.ma](https://deadline.ma/outils/declaration-delais-de-paiement) | **Free, no signup**, browser-only fine calculator + 22-column Excel statement; detailed rule documentation | Manual per-invoice entry; no ingestion of accounting/bank exports, no payment reconciliation, no completeness/duplicate audit |
| `xmlsimpl.ma`, `billora.ma`, `aube.ma`, `codename.ma` | EDI XML tooling, accounting/billing SaaS, guides | Target users already have accounting software; none is an offline reconciliation + audit gate for raw exports |

**Honest conclusion:** the *calculation* is commoditized and free. The *dangerous*
part is data completeness and reconciliation — that's where the 5,000 DH/invoice
penalty comes from, and that's what SimplGuard targets.

## 3. Open-source / local model check (no paid APIs)

Environment check: no GPU, 3.8 GiB RAM, 2 vCPU, no Ollama/Tesseract/pandas/openpyxl
installed. Public 2026 references confirm:
- **Docling** (MIT, LF AI & Data), **Tesseract** (Apache-2.0, CPU), **RapidOCR /
  PaddleOCR** (Apache-2.0) are the free local OCR/document-parsing options; VLM OCR
  (GLM-OCR 0.9B MIT, LightOnOCR, olmOCR-2 7B Apache-2.0, granite-docling 258M)
  usually wants a GPU and can silently drop or misplace table rows
  ([11](https://www.llamaindex.ai/insights/7-best-open-source-ocr-tools), [12](https://holofin.ai/guides/best-open-source-ocr-engines/)).
- Even a perfect OCR engine doesn't validate arithmetic or bank reconciliation;
  "opening balance + transactions = closing balance" still needs deterministic checks.

**Decision:** start with structured exports (CSV/XLSX) and deterministic rules —
100% correct on what it handles, install-free, works today. Add optional local
OCR/LLM only after real customer exports prove the need.

## 4. Adjacent cash-flow pain (future module, validated direction)

Moroccan payment-follow-up practice pairs a J+3 courteous email with a **WhatsApp**
reminder, then a J+30 phone call and written payment plan
([13](https://marocsaas.com/en/blog/relancer-factures-impayees/)). SimplGuard's
`payment_priority.csv` already surfaces which supplier invoices to pay first to
avoid new penalties; for *receivables* (money owed to the SME), a separate
deterministic reminder-drafting module can be added once the core is validated.

## 5. Validation still required (not yet done)

No real customer interview or real accounting export has been processed yet.
Go/no-go requires 5 interviews with Moroccan SME finance staff / accountants, one
real export run, and a stated willingness to pay — otherwise the tool stays a free
lead-gen / accountant-productivity asset rather than a standalone paid product.
