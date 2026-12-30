# Market evidence — Law 69-21 payment-deadline declarations (Morocco)

Research date: 2026-12-30. Sources were read for information only. Every row below has a
source URL, or is marked as not sourced. Nothing here is a customer statement or a
complaint unless a source says so.

**Bottom line (honest):** the declaration itself is already sold by at least three paid
vendors, and the DGI offers a free form. A standalone SimplGuard would compete against
products that already cover its scope. The only open question is whether accountants will
pay for a second, independent check. No one has been interviewed yet.

---

## 1. Legal facts used (see VALIDATION.md for tags)

- Law 69-21: default 60 days, up to 120 days if agreed, from the invoice issue date.
  Quarterly declaration on SIMPL "Délais de paiement", even with no late invoices.
  Penalty = TTC × (BAM rate + 0.85 % per extra started month). Sanctions 5 000 to 250 000 DH; 5 000 DH per omitted invoice.
  Sources: DGI SIMPL guide (tax.gov.ma, PDF "Guide SIMPL_Délais de paiement");
  [XMLSimpl](https://xmlsimpl.ma/delais-de-paiement-loi-69-21);
  [Quantis Partners](https://quantispartners.ma/delais_de_paiement_maroc/).
- BAM key rate history: 3.00 % (23/03/2023), 2.75 % (27/06/2024), 2.50 % (19/12/2024), 2.25 % (20/03/2025), maintained 19/03/2026 (bkam.ma decisions page, consulted on 2026-12-30).
- Phase-in: >50 MDH from 01/07/2023; 10–50 MDH from 01/01/2024; 2–10 MDH from 01/01/2025 (DGI guide table; [OMAG docs](https://docs.omag.ma/fiscalite/delais-paiement/)).
- Pre-2025 invoices ≤ 10 000 DH TTC excluded ([S]: [OMAG aide](https://docs.omag.ma/fiscalite/delais-paiement/), [Quantis](https://quantispartners.ma/delais_de_paiement_maroc/)).
- Visa for the état: expert-comptable or comptable agréé below 50 MDH; CAC at 50 MDH and above ([DGI guide](https://www.tax.gov.ma/wps/wcm/connect/ed4fcb09-def8-4b5f-b260-7e40e0e1ceff/Guide+SIMPL_D%C3%A9lais+de+paiement.pdf)).
- **Accountant's duty** (OEC directive, approved 11/03/2025, summarised by [chy.ma](https://chy.ma/delais-paiement-maroc-loi-69-21-directives-oec/)): the accountant checks that the état matches the unpaid invoices and their supporting documents. The directive says the accountant does **not** have to search for other unpaid invoices. The client must provide the complete list. This is the real pain point, and it is a gap SimplGuard could fill.

---

## 2. Competitors — verified from their public pages

| Product | Type / access | Price (as published) | Covers SIMPL delays? | Bank reconciliation? | Source |
|---------|---------------|----------------------|----------------------|----------------------|--------|
| **OMAG** (accounting + tax) | Web SaaS | Free invoicing (100/month); Compta from **590 DH/month** (annual payment); PME from **1 290 DH/month** | **Yes**: generates late invoices from purchases or journal entries, estimated penalty, 3 screens, XML ZIP for SIMPL, one deadline type per invoice | **Yes**: "concordance entre écritures et relevé bancaire" (import, rapprochement, état) | [tarifs](https://omag.ma/tarifs/), [docs délais](https://docs.omag.ma/fiscalite/delais-paiement/), [docs compta](https://docs.omag.ma/comptabilite/) |
| **XMLSimpl** | Web XML generator | Essentiel 79 MAD/month or **690 MAD/year** (1 file); Cabinet 189/month or 1 690/year (25 files); Cabinet illimité 299/month or 2 690/year | Yes: EDI XML, XSD check, 31 tags per invoice, Sage/Odoo/Ciel import | No (import only) | [site](https://xmlsimpl.ma/delais-de-paiement-loi-69-21), [CGV](https://xmlsimpl.ma/cgv) |
| **Sahl Compta** (accounting) | Web SaaS | free tier, then **100–1 300 MAD/month** (vendor page, 25/07/2026) | Vendor claims "suivi et déclaration des délais de paiement" and EDI SIMPL | Not stated | [sahlcompta.ma](https://sahlcompta.ma/logiciel-comptabilite-maroc) |
| **deadline.ma** | Free calculator and 22-column Excel | 0 DH | Calculator, no SIMPL file | No | [deadline.ma](https://deadline.ma/outils/declaration-delais-de-paiement) (verified 2026-12-19 in earlier session) |
| Billora, Nizam, Facturo | Invoicing / sales software | Varies (Billora prices differ across its pages: 99/199 vs 99/249 MAD, not resolved) | **No** SIMPL declaration module found | No | pages checked in earlier session |
| Accounting firms (NEXORA, LEMBRA CONSEIL, MANIS CONSULTING, Quantis Partners) | Service | Not published | Yes, as a service: identification, controls, declaration, visa | Not stated | [NEXORA](https://nexora-expertise.ma/articles/declaration-delais-de-paiement-maroc-guide-complet-2026), [LEMBRA](https://lembra-conseil.com/loi-69-21-delais-de-paiement-maroc/), [MANIS](https://manisconsulting.ma/services/comptabilite/), [Quantis](https://quantispartners.ma/delais_de_paiement_maroc/) |

**Reading:** SimplGuard v0 features (declaration calculation, quarterly state, review queue,
bank matching) all exist in OMAG, and the file generation exists in XMLSimpl. An offline,
no-account angle is possible, but it is not visible as a claim in any of these products.
That is not evidence of demand.

**Error seen in a competitor's public page:** OMAG's aide still states a 3 % first-month
rate, while BAM's decisions history gives 2.25 % since 20/03/2025. This is evidence that
published tools are not always current. It does not prove that OMAG's engine is wrong.

---

## 3. Willingness to pay — what the data actually says

- **Ceiling set by the market:** XMLSimpl (690 MAD/year entry) and OMAG (590 MAD/month for
  the accounting module that includes SIMPL) are the reference prices. A standalone tool
  priced above those needs a clear reason. Nothing we found supports one yet.
- **Accountant visa fee:** not published. OEC directive says fees are set by time spent
  (chy.ma). Without a real quote, the fee cannot be estimated.
- **Avoided cost (legal, verified):** 5 000 DH per omitted invoice, 5 000 DH for a missed
  filing (2–10 MDH bracket), 2 250 DH for one month on 100 000 DH TTC at today's 2.25 % rate (`bkam.ma`). These are costs avoided, not prices people pay.
- **Conclusion:** no source shows a company paying for SimplGuard-type software. The fine
  is a real reason to pay for *some* compliance tool, but it is already covered by products
  that cost 590 to 1 300 MAD/month.

---

## 4. Demand signals (macro, secondary; URLs not stored in this session, re-check before use)

- BAM 2026 report: average customer payment delay 98 days of turnover in 2024 (125 in 2023); TPE 100 days (reported by laquotidienne.ma and lesEco.ma).
- DGI 2025 declarations: 56 041 declarants; 24 246 (43.3 %) declared late invoices; 53.2 bn DH late (reported by le360.ma and lesEco.ma).
- CGEM: 60 complaints under the AJAL procedure from 30 suppliers in 2025, 8.91 M DH, 95 % from PME and TPE (reported by press).

These figures show that the **problem is large**. They do **not** show that a buyer will pay
for SimplGuard. There is no named company in our sources that says it wants this tool.
The search for forum or practitioner complaints about SIMPL turned up **no named complaint**
about a tool of this type (earlier session).

---

## 5. Who could be a real customer — candidates to contact (NOT validated)

These are firms that publish on Law 69-21 and sell the declaration as a service. They are
**candidates**, not confirmed customers or confirmed pain. No contact has been made.
The user must approve each contact.

1. **NEXORA Expertise Comptable, Audit et Conseils** — [nexora-expertise.ma](https://nexora-expertise.ma)
2. **LEMBRA CONSEIL** (Casablanca, expert-comptable and CAC) — [lembra-conseil.com](https://lembra-conseil.com)
3. **MANIS CONSULTING** (Agadir and Casablanca) — [manisconsulting.ma](https://manisconsulting.ma)
4. **Quantis Partners** (cabinet d'expertise comptable et d'audit) — [quantispartners.ma](https://quantispartners.ma)
5. **CHY** (publishes on the OEC directive) — [chy.ma](https://chy.ma)

Gap: **no SME (company) with a named problem was found** in public sources. Five SME
interviews are still needed. They must be arranged by the user, for example through
the accountants above or through their own network. Invented names are not allowed.

### Interview guide (for the user or for the interviewer)

- How many clients are above 2 MDH HT? Who prepares the état today, and how many hours does it take?
- Where does the list of unpaid invoices come from? Is the bank reconciled by hand?
- Have you ever had a missing or wrong invoice in the état? What was the cost (fine, time, client)?
- What do you pay today for the tool (OMAG, XMLSimpl, Sahl, Excel)? What would you pay per client per year for a check that runs offline?
- Would you use a tool that does not hold your data in the cloud? Is that a requirement or a preference?

**Go condition (from AGENCY-COUNCIL.md):** at least 3 of 5 interviewees confirm the pain
*and* name a price they would pay. Otherwise: drop the product.

---

## 6. Recommendation (not a decision — the user decides)

1. **Do not build more standalone features.** The declaration feature set is already in OMAG.
2. **Option (a)**: keep SimplGuard as an offline second-check tool for accountants. It compares a client's state against bank lines and the DGI rules, then reports differences. Test it in the 5 interviews above. Price test is needed. Risk: OMAG already has bank reconciliation.
3. **Option (b)**: an accountant-channel offer, sold as a service. This means a firm pays per client file. Needs a real pilot.
4. **Option (c)**: drop SimplGuard as a product. Keep the repository as a verified reference engine with its test suite.

Stop-loss: if the interviews confirm no paid need, choose (c) and do not argue for it.

---

## 7. What is not proven

- No real export has been processed end-to-end. No EDI XML is produced, so the 30-minute
  criterion cannot be measured.
- No accountant has reviewed the output.
- No interview has taken place.
- Prices of accounting firms are not published and are not known.
- Competitor prices change; re-check on the vendor pages before any decision.
