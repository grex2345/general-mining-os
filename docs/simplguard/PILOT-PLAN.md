# SimplGuard — pilot plan with 5 accounting firms (option a, conditional)

**Decision record (2026-12-30):** the user chose option (a) provisionally: SimplGuard as an
offline second-check tool for accountants. Condition: test the product with **5 real
accounting firms** before any further investment. Until then, no new features are built.
Status stays **NOT VALIDATED**.

## 1. Gate (stop rules, decided in advance)

| Gate | Pass condition | If failed |
|------|----------------|-----------|
| G1 Pain | At least 3 of 5 firms confirm they check état vs. invoices/bank by hand and that errors or time cost matter | Drop (option c) |
| G2 Fit | At least 3 of 5 firms say the output is useful for their visa work (not just a nice demo) | Drop |
| G3 Speed | Real export → reviewed state in under 30 min, measured by the firm, not by us | Fix, retest once with the same firm |
| G4 Price | At least 3 firms name a monthly or per-file price they would pay, below the reference prices (OMAG 590 MAD/month; XMLSimpl 690 MAD/year) | Drop or change model |
| G5 Accuracy | No wrong amount or date found by the firm on its own file, after its own check | Stop; do not pilot further |

Decision rule: **all of G1–G5 pass → continue to a paid pilot.** Anything else → option (c).
I will not argue for a failed gate.

## 2. Pilot protocol (per firm)

1. Firm signs a short written consent for the pilot. Data use, retention and deletion are agreed in writing first.
2. Firm sends **an anonymised or fictional export** if real client data cannot leave their office. Real data stays on their machine; we run the tool there if they agree.
3. Firm states the time it would normally take for the état on the same file.
4. Run the tool (`python3 -m simplguard audit ...`) with the `--as-of` and `--quarter` the firm chooses.
5. Firm compares the output to its own état line by line. Record each difference: missing invoice, wrong date, wrong amount, wrong rule, or wrong review item.
6. Firm answers the price and usefulness questions (below). Record the answers verbatim, with the date.
7. Delete any copy of client data as agreed in step 1, and record that it was done.

Questions for each firm:
- How many clients are above 2 MDH HT? How many do you visa each quarter?
- How do you get the list of unpaid invoices today? Who does it?
- Last time an invoice was missing or wrong in an état: what happened, and what did it cost?
- What do you use today (OMAG, XMLSimpl, Sahl Compta, Excel, own process)? What does it cost?
- Would you pay for this check? How much, per client or per file, per month or per year?
- What would stop you from using it? (Data hosting, EDI missing, your visa rules, anything.)

## 3. Outreach — DRAFT only, not sent

Each message goes only after the user approves the specific firm. Draft (French):

> Bonjour [nom], je développe un outil hors ligne de préparation de l'état des délais de paiement (loi 69-21). Il tourne sur votre poste, sans envoi de données. Je cherche 30 minutes pour tester un fichier fictif ou anonymisé avec vous, et savoir si cela vous aide pour votre visa. Pas de vente à ce stade. Seriez-vous disponible ? — [nom, contact]

No invented names, figures or quotes may be added to this message.

## 4. Candidate firms (from public pages; NOT contacted)

Listed in MARKET-EVIDENCE.md §5: NEXORA, LEMBRA CONSEIL, MANIS CONSULTING, Quantis Partners, CHY.
The user must confirm which 5 to contact. Replace any of them if the user has better contacts.

## 5. Tracking table (fill only with real results)

| # | Firm | Consent signed (date) | Export type (real/anonymised/fictional) | Time manual (min) | Time with tool (min) | Differences found | G1 | G2 | G3 | G4 | G5 | Notes (verbatim) |
|---|------|-----------------------|------------------------------------------|-------------------|----------------------|-------------------|----|----|----|----|----|------------------|
| 1 | — | — | — | — | — | — | — | — | — | — | — | not contacted |
| 2 | — | — | — | — | — | — | — | — | — | — | — | not contacted |
| 3 | — | — | — | — | — | — | — | — | — | — | — | not contacted |
| 4 | — | — | — | — | — | — | — | — | — | — | — | not contacted |
| 5 | — | — | — | — | — | — | — | — | — | — | — | not contacted |

## 6. Known limits that the pilot must respect

- No EDI XML: the firm cannot file the output. The pilot tests **review and preparation** only.
- Lunar holidays must be entered by the firm (`extra_holidays`).
- Open rule points (A1 quarterly split, A4 rounding, per-payment declaration format) must be confirmed by the firm's own expert-comptable, not by us.
- Output is a draft. The firm's visa remains the only accepted sign-off.
