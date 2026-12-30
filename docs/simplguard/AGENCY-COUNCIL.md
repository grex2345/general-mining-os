# Agency Council — Back-office assistant for Moroccan SMEs

**Constraint:** zero paid AI APIs, offline-first, deterministic where accuracy matters.
**Date:** 2026-12-30. Specialist personas used from `.claude/agents/` (The Agency, `msitarzewski/agency-agents`).

## 1. Business Strategist — challenge the idea first

> "Strategy is a choice about what NOT to do. Start with the problem, not the solution."

**What I killed:**
- ❌ *Generic "AI back-office assistant"* — too vague, no buyer, competes with Odoo/Zoho/QuickBooks and with the accountant's own workflow.
- ❌ *LLM for invoices/fines* — in accounting a plausible wrong digit creates a legal fine; probabilistic generation on exact numbers is the wrong tool.
- ❌ *A Law 69-21 fine calculator* — **already free and browser-only** at [deadline.ma](https://deadline.ma/outils/declaration-delais-de-paiement) ([6](https://deadline.ma/outils/declaration-delais-de-paiement)), with the 22-column accountant Excel model; also `xmlsimpl.ma`, `billora.ma`, `aube.ma`. Building a me-too calculator is not a business.

**What survives the challenge:** the *upstream* problem nobody's free calculator solves — **turning a real SME's messy accounting exports into a complete, reconcilable, audit-ready SIMPL declaration, before a 5,000 DH/invoice omission penalty hits**. The calculator assumes you already have clean per-invoice due dates, payment dates and complete data. SMEs don't.

**Chosen wedge:** `SimplGuard` — offline deterministic ingestion → payment reconciliation → legal due-date & penalty engine → anomaly/completeness audit → accountant-ready declaration + review queue + payment-priority list. Optional local LLM only for drafting human-readable French/Arabic reminder messages, behind an approval gate, never for numbers.

**Why now (timing is a real asset):** T4 2026 declaration due **1 Feb 2027** (31 Jan is a Sunday) — ~1 month from today; every company >2,000,000 DH HT turnover must file quarterly in 2026 even with zero late invoices ([2](https://www.indicac.ma/articles/delai-paiement-maroc), [6](https://deadline.ma/outils/declaration-delais-de-paiement)).

## 2. Feedback Synthesizer & Sales Discovery — the pain being bought

Sourced pain points (Moroccan accounting/finance sources, not invented):
- **Fear of omission fines:** 5,000 DH *per missing or inaccurate invoice* on a filed declaration; flat 5,000–250,000 DH for missing/late filing by turnover bracket ([3](https://aube.ma/blog/declaration-delais-paiement-maroc-loi-69-21), [7](https://www.maliya.ma/guides/delais-paiement-maroc)).
- **Rules changed recently:** only the **debtor (buyer)** declares supplier invoices; 60-day default from *invoice issue date* (not delivery), 120-day written cap; no more 10,000 DH exemption since 2025; quarterly since 2026 for all >2 MDH; accountant/commissaire visa required even for a nil declaration ([6](https://deadline.ma/outils/declaration-delais-de-paiement), [10](https://www.nizam.ma/ressources/rapport-delais-de-paiement-maroc-2026)).
- **Arithmetic traps:** BAM first-month rate (2.25% since Mar 2025, maintained Dec 2026) + 0.85% per additional started month, on TTC unpaid amount, non-deductible, paid to Treasury; weekend/holiday due-date rollover; lunar religious holidays not computable by fixed rule ([6](https://deadline.ma/outils/declaration-delais-de-paiement), [9](https://billora.ma/en/blog/delais-de-paiement-maroc-loi-69-21)).
- **Cash-flow pain:** suppliers/payment teams need to know which invoices to pay before they cross the legal deadline; separate but adjacent receivables follow-up uses email + **WhatsApp** in Morocco ([1](https://marocsaas.com/en/blog/relancer-factures-impayees/)).

**Buyer:** finance/admin manager or the *expert-comptable* serving 10–50 SMEs. The accountant is the distribution channel: they need clean input to sign the visa, and they hate receiving spreadsheets with missing references.

## 3. Product Manager — press release before PRD

> **SimplGuard — press release (one paragraph)**
> *For Moroccan SMEs above 2 MDH turnover and the accountants who certify their SIMPL filings, SimplGuard is an offline desktop-ready tool that turns raw invoice and bank-payment exports into an audit-ready Law 69-21 declaration in minutes. Unlike a manual spreadsheet or a generic fine calculator, it reconciles payments against invoices, applies the exact DGI deadline and penalty rules, and flags missing or contradictory invoices before the DGI charges 5,000 DH each. No cloud upload, no API key, no subscription to run the core.*

**What we explicitly will NOT build in v1:** OCR, chat UI, LLM classification, bank-API integrations, automatic filing to DGI. Each adds failure modes without solving the top pain.

## 4. Multi-Agent Systems Architect — contracts & failure modes

> "Demos lie; production tells the truth."

Deterministic pipeline, not an agent mesh:

```
CSV / XLSX exports  →  Parse (strict Decimal)  →  Normalize & validate
      →  Payment matching (exact → reviewed fuzzy)  →  Legal date & fine engine
      →  Anomaly / completeness audit  →  [HUMAN REVIEW GATE]
      →  Declaration CSV/XLSX + audit report + review queue + priority list
```

| Failure | Handling |
| --- | --- |
| Bad amount / date / encoding | Reject row into review queue with reason; never coerce silently |
| Ambiguous payment match | Mark `NEEDS_REVIEW`; do not auto-apply; human decides |
| Duplicate invoice reference | Block from declaration; flag `DUPLICATE_INVOICE` |
| Missing payment date on "paid" invoice | Treat as unpaid-with-warning, not as paid |
| Lunar holiday on due date | Flag `CHECK_LUNAR_HOLIDAY`; due date stays editable |
| Out-of-scope / non-resident / before effective date | Exclude from penalty scope with reason, not silently |
| Turnover ≤ 2 MDH | Report "not subject", still produce cash-flow priority list |
| Missing / malformed input file | Fail closed with a clear message, no partial declaration |

**Gate:** no output is labeled final until a human checks the review queue and signs the checklist in the report (mirrors the accountant's visa requirement).

## 5. Chief Financial Officer — unit economics

- **Build cost:** 0 DH in paid APIs/models; stdlib Python only; runs on any laptop (3.8 GiB RAM / 2 vCPU sandbox is enough).
- **Buyer economics:** one avoided omission = **5,000 DH**; one avoided late filing = **5,000 DH** (2–10 MDH bracket); one avoided month of late payment on a 100,000 DH TTC invoice = **2,250 DH**.
- **Pricing test (not yet validated):** 1,500–3,000 DH / company / quarter (or 500 DH/month) is <1/3 of a single avoided fine; for an accountant with 20 clients, a 3,000–5,000 DH/month license is plausible — **must be tested with 5 real accountants before claiming PMF**.
- **Honest downside:** free competitor `deadline.ma` exists, so we cannot charge for the calculator. We charge (if anyone does) for **data preparation, reconciliation and auditability** — or we use it as a lead-gen tool for accountant services.

## 6. Security Architect — data trust boundary

Accounting exports contain supplier names, IBANs and amounts. Core promise: **100% local processing, no network calls, no telemetry, no upload**. Any future local-LLM feature must be opt-in and explicitly disclose what leaves the process (Ollama on localhost). Treat all input cells as untrusted data; no formula evaluation, no `eval`, no shell execution from input.

## 7. Go / No-Go criteria (before writing any marketing)

1. Engine reproduces **both official DGI examples** in automated tests and passes ≥25 rule/edge-case tests.
2. A real Moroccan accountant or SME admin can feed an actual CSV/XLSX export and get a declaration they recognize, in <30 min including review.
3. At least **5 interviews** confirm the omission/reconciliation pain and a price they'd actually pay (or confirm it belongs bundled in accountant services instead).
4. If (2) or (3) fails, pivot to the accountant-services channel or drop the idea — no sunk-cost fallacy.

## 8. Re-run after validation (2026-12-30)

Input: `docs/simplguard/VALIDATION.md` (rule check, 63 tests, bugs B1–B14) and
`docs/simplguard/MARKET-EVIDENCE.md` (competitors and candidate firms, sourced).

| Specialist | Verdict after validation |
|------------|--------------------------|
| **Business Strategist** | The market is **already served**: OMAG covers SIMPL delays, bank reconciliation and XML; XMLSimpl sells the file at 690 MAD/year; Sahl Compta claims the same. A standalone SimplGuard has no clear wedge. Options left: accountant second-check (a), accountant-channel service (b), or drop (c). |
| **Feedback Synthesizer** | No user feedback exists yet. Public signals are macro (BAM 98 days, 24 246 declarants with late invoices) and one regulatory fact: the accountant does not search for missing invoices (OEC directive). That gap is real, but it is not a customer complaint. |
| **Product Manager** | Do not add features. The product is not usable end-to-end: no EDI XML, no real export tested, output needs an accountant to read it. Next step is interviews, not code. |
| **Multi-Agent Systems Architect** | Architecture is sound for what it is: deterministic, no LLM in numbers, every rule tagged. An LLM adds nothing here. Keep it that way; OCR stays deferred until a real export shows the need. |
| **CFO** | Competitor prices (590 to 1 300 MAD/month; 690 MAD/year) set the ceiling. Avoided cost per invoice (5 000 DH) is real, but nobody has shown a buyer paying for it. Break-even cannot be estimated without a quote. |
| **Security Architect** | Formula injection and file-limit bugs found and fixed (B8, B13 partly). Open: ZIP decompression limit is weak (B13), `as_of` defaults to today (B14). Not a security audit. |
| **Sales Discovery** | Five candidate firms identified from public pages (NEXORA, LEMBRA, MANIS, Quantis, CHY). No contact made. No SME with the problem was named in any source. Discovery is still unrun. |

**Council verdict:** the market exists, but it is served. Do not continue SimplGuard as a
standalone product. Run the 5 accountant interviews (MARKET-EVIDENCE.md §5) before any
further build. If fewer than 3 firms confirm both the pain and a price, choose option (c)
and drop the product. Keep the engine and tests as a reference.

**Go/No-Go after re-run:** (1) **met**. (2) **not met** (no real export, no EDI).
(3) **not met** (no interview). Production-ready status: **not validated**.

*Not legal, tax or audit advice. Binding determinations must go to a qualified expert-comptable / DGI.*
