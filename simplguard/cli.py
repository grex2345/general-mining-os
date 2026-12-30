"""CLI for SimplGuard — offline Law 69-21 preparation & audit desk."""

from __future__ import annotations

import argparse
import html
import json
import sys
from datetime import date
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

from . import rules
from .engine import Config, analyze, fine_base, load_invoices, load_payments
from .io import write_table, write_xlsx

DECLARATION_HEADERS = [
    "N°", "Déclarant", "ICE déclarant", "IF", "RC", "Trimestre",
    "N° facture", "Fournisseur", "ICE fournisseur", "Date émission",
    "Délai appliqué (j)", "Date échéance légale", "Montant TTC",
    "Base amende TTC (impayé ou payé hors délai)", "Date règlement", "Mois de retard",
    "Taux 1er mois", "Amende due (DH)", "Observation",
]


def _parse_quarter(text: str | None) -> tuple[int, int] | None:
    if not text:
        return None
    import re
    m = re.fullmatch(r"(?:T)?([1-4])\s*[- ]?\s*(\d{4})", text.strip(), re.IGNORECASE)
    if m:
        return (int(m.group(2)), int(m.group(1)))
    m = re.fullmatch(r"(\d{4})\s*Q([1-4])", text.strip(), re.IGNORECASE)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    raise ValueError(f"Invalid quarter '{text}' (use T4 2026 or 2026Q4)")


def _declaration_rows(result: dict) -> list[list[object]]:
    cfg: Config = result["config"]
    rows: list[list[object]] = []
    for n, inv in enumerate(result["declaration"], start=1):
        unpaid = fine_base(inv)
        months = len(inv.delay_months)
        rate = rules.first_month_rate(inv.delay_months[0]) if inv.delay_months else Decimal("0")
        rows.append([
            n, cfg.company_name, cfg.ice, cfg.if_number, cfg.rc,
            f"T{cfg.quarter[1]} {cfg.quarter[0]}" if cfg.quarter else "",
            inv.invoice_no, inv.supplier, inv.supplier_ice,
            inv.issue_date.isoformat() if inv.issue_date else "",
            inv.agreed_days or rules.LEGAL_DEADLINE_DAYS,
            inv.due_date.isoformat() if inv.due_date else "",
            inv.ttc, unpaid,
            inv.settlement_date.isoformat() if inv.settlement_date else "NON PAYÉE",
            months, f"{rate * 100:.2f}%", inv.fine_quarter,
            "; ".join(i for i in inv.issues if i != "DECLARABLE_LATE_INVOICE"),
        ])
    return rows


def _extra_month_cost(inv, as_of: date) -> Decimal:
    """Marginal penalty of one more started month of delay (or first month if not late yet)."""
    unpaid = fine_base(inv)
    if unpaid <= 0:
        return Decimal("0")
    if inv.due_date and inv.due_date < as_of:
        rate = rules.MONTHLY_INCREMENT
    else:
        rate = rules.first_month_rate(as_of.replace(day=1))
    return (unpaid * rate).quantize(Decimal("1"), rounding=ROUND_CEILING)


def _markdown(result: dict) -> str:
    cfg: Config = result["config"]
    s = result["summary"]
    qlabel = f"T{cfg.quarter[1]} {cfg.quarter[0]}" if cfg.quarter else "toutes périodes"
    lines = [
        "# SimplGuard — Rapport de préparation (loi 69-21)",
        "",
        f"**Déclarant :** {cfg.company_name} | **ICE :** {cfg.ice or '—'} | **IF :** {cfg.if_number or '—'}",
        f"**CA HT :** {cfg.turnover_ht:,.0f} DH | **Date d'analyse :** {cfg.as_of.isoformat()} | **Période :** {qlabel}",
        "",
        "## Synthèse",
        "",
        f"- Factures lues : **{s['invoices_read']}** | Lignes bancaires lues : **{s['payments_read']}**",
        f"- Factures à déclarer ({qlabel}) : **{s['declarable_count']}**",
        f"- **Amende estimée pour {qlabel} : {s['total_fine_quarter']:,.0f} DH** (arrondie au DH supérieur par facture)",
        f"- Amende cumulée sur toutes les périodes : {s['total_fine_all_periods']:,.0f} DH",
        f"- Sanction forfaitaire si déclaration absente/en retard : **{s['filing_penalty_if_missed']:,.0f} DH**",
        f"- Amende par facture omise ou inexacte : **{s['missing_invoice_fine']:,} DH**",
    ]
    if s["filing_deadline"]:
        lines.append(f"- Échéance SIMPL ({qlabel}) : **{s['filing_deadline'][0].isoformat()}**"
                     + (" (reportée au jour ouvré)" if s["filing_deadline"][1] else ""))
    if s["scope_start"]:
        lines.append(f"- Champ d'application : factures émises à partir du **{s['scope_start'].isoformat()}**")
    else:
        lines.append("- **Hors champ loi 69-21** (CA HT ≤ 2 000 000 DH) : les listes de priorités restent utiles pour la trésorerie.")
    lines += ["", f"- Points à vérifier par un humain : **{s['review_items']}**", "",
              "## ⚠️ File de revue humaine (aucune décision automatique sur ces lignes)", ""]
    if result["review"]:
        lines.append("| Code | Ligne | Facture | Fournisseur | Détail |")
        lines.append("| --- | ---: | --- | --- | --- |")
        for r in result["review"][:200]:
            clean = lambda v: str(v).replace("|", "/").replace("\n", " ")
            lines.append(f"| {clean(r['code'])} | {r['row']} | {clean(r['invoice'])} | {clean(r['supplier'])} | {clean(r['detail'])} |")
    else:
        lines.append("Aucun point bloquant détecté.")
    lines += ["", "## Prochaines échéances à payer en priorité", "",
              "| Facture | Fournisseur | Échéance | Jours restants | TTC | Amende d'un mois supplémentaire |",
              "| --- | --- | --- | ---: | ---: | ---: |"]
    for inv in result["priority"][:25]:
        days_left = (inv.due_date - cfg.as_of).days  # type: ignore[operator]
        cost = _extra_month_cost(inv, cfg.as_of)
        lines.append(f"| {inv.invoice_no} | {inv.supplier} | {inv.due_date} | {days_left} | {inv.ttc} | {cost} DH |")
    lines += ["", "## Checklist avant dépôt SIMPL (validation humaine obligatoire)", ""]
    lines += result["checklist"]
    lines += ["", "## Avertissement", "",
              "Outil de préparation déterministe, hors ligne, à titre indicatif. Ne remplace ni l'avis de l'expert-comptable ni les vérifications auprès de la DGI. Aucun fichier n'est transmis sur Internet."]
    return "\n".join(lines) + "\n"


def _html(result: dict) -> str:
    cfg: Config = result["config"]
    s = result["summary"]
    qlabel = f"T{cfg.quarter[1]} {cfg.quarter[0]}" if cfg.quarter else "Toutes périodes"
    esc = html.escape
    dec_rows = "".join(
        "<tr>" + "".join(f"<td>{esc(str(v))}</td>" for v in row) + "</tr>"
        for row in _declaration_rows(result)
    ) or '<tr><td colspan="19">Aucune facture à déclarer sur cette période</td></tr>'
    rev_rows = "".join(
        "<tr><td>" + "</td><td>".join(esc(str(r[k])) for k in ("code", "row", "invoice", "supplier", "detail")) + "</td></tr>"
        for r in result["review"]
    ) or '<tr><td colspan="5">Aucun point à vérifier</td></tr>'
    checklist = "".join(f"<li>{esc(item)}</li>" for item in result["checklist"])
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SimplGuard — {esc(cfg.company_name)}</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;margin:2rem auto;max-width:1200px;padding:0 1rem;color:#16202a}}
h1{{margin-bottom:.2rem}} .meta{{color:#556}} .cards{{display:flex;flex-wrap:wrap;gap:1rem;margin:1.5rem 0}}
.card{{background:#f3f6fa;border:1px solid #dde4ee;border-radius:10px;padding:1rem;min-width:180px}}
.card b{{display:block;font-size:1.5rem;margin-top:.3rem}} .warn{{background:#fff6e8;border-color:#f2d5a8}}
table{{border-collapse:collapse;width:100%;font-size:13px;margin:1rem 0}} th,td{{border:1px solid #dde4ee;padding:.45rem;text-align:left}}
th{{background:#eef2f8}} .scroll{{overflow-x:auto}} footer{{margin-top:2rem;color:#667;font-size:13px}}</style></head><body>
<h1>SimplGuard — Préparation déclaration loi 69-21</h1>
<p class="meta">{esc(cfg.company_name)} · CA HT {cfg.turnover_ht:,.0f} DH · Analyse au {cfg.as_of} · Période {esc(qlabel)} · 100 % local, aucune donnée envoyée</p>
<div class="cards">
<div class="card">Factures lues<b>{s['invoices_read']}</b></div>
<div class="card">À déclarer<b>{s['declarable_count']}</b></div>
<div class="card warn">Amende estimée ({esc(qlabel)})<b>{s['total_fine_quarter']:,.0f} DH</b></div>
<div class="card warn">Si déclaration oubliée<b>{s['filing_penalty_if_missed']:,.0f} DH</b></div>
<div class="card">Points à vérifier<b>{s['review_items']}</b></div>
</div>
<h2>État détaillé des factures à déclarer</h2><div class="scroll"><table><thead><tr>
{''.join(f'<th>{esc(h)}</th>' for h in DECLARATION_HEADERS)}
</tr></thead><tbody>{dec_rows}</tbody></table></div>
<h2>File de revue humaine</h2><div class="scroll"><table><thead><tr><th>Code</th><th>Ligne</th><th>Facture</th><th>Fournisseur</th><th>Détail</th></tr></thead><tbody>{rev_rows}</tbody></table></div>
<h2>Checklist avant dépôt SIMPL</h2><ul>{checklist}</ul>
<footer>Outil de préparation déterministe et hors ligne, à titre indicatif. Ne remplace pas l'avis d'un expert-comptable ni les vérifications DGI. Aucun appel à une API payante, aucun envoi de données.</footer>
</body></html>"""


def run(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="simplguard", description="Offline Law 69-21 back-office desk (no APIs, stdlib Python)")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("audit", help="Ingest exports, reconcile, audit and prepare the declaration")
    p.add_argument("--invoices", required=True, help="CSV or XLSX supplier invoices export")
    p.add_argument("--payments", help="CSV or XLSX bank payments export (optional)")
    p.add_argument("--config", help="JSON company config (turnover_ht, company_name, ice, ...)")
    p.add_argument("--out", required=True, help="Output directory")
    p.add_argument("--turnover", help="Override CA HT (last closed fiscal year, in DH)")
    p.add_argument("--as-of", help="Override analysis date (YYYY-MM-DD)")
    p.add_argument("--quarter", help="Target quarter, e.g. 'T4 2026' or '2026Q4'")
    p.add_argument("--xlsx", action="store_true", help="Also write the accountant-ready .xlsx workbook")
    p.add_argument("--html", action="store_true", help="Also write a standalone HTML report")
    args = ap.parse_args(argv)

    cfg_data: dict = {}
    if args.config:
        cfg_data = json.loads(Path(args.config).read_text(encoding="utf-8"))
    quarter = _parse_quarter(args.quarter or cfg_data.get("quarter"))
    if quarter is None:
        as_of = date.fromisoformat(args.as_of) if args.as_of else date.fromisoformat(str(cfg_data.get("as_of", date.today())))
        quarter = rules.quarter_of(as_of)
    cfg = Config(
        company_name=str(cfg_data.get("company_name", "PME Maroc")),
        ice=str(cfg_data.get("ice", "")),
        if_number=str(cfg_data.get("if_number", "")),
        rc=str(cfg_data.get("rc", "")),
        turnover_ht=Decimal(str(args.turnover if args.turnover is not None else cfg_data.get("turnover_ht", "0"))),
        as_of=date.fromisoformat(args.as_of) if args.as_of else date.fromisoformat(str(cfg_data.get("as_of", date.today()))),
        quarter=quarter,
    )
    invoices = load_invoices(args.invoices)
    payments = load_payments(args.payments)
    result = analyze(invoices, payments, cfg)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    qlabel = f"T{quarter[1]}_{quarter[0]}"
    dec_rows = _declaration_rows(result)
    write_table(str(out / f"declaration_{qlabel}.csv"), DECLARATION_HEADERS, dec_rows)
    write_table(str(out / "review_queue.csv"),
                ["Code", "Ligne", "Facture", "Fournisseur", "Détail"],
                [[r["code"], r["row"], r["invoice"], r["supplier"], r["detail"]] for r in result["review"]])
    write_table(str(out / "payment_priority.csv"),
                ["Facture", "Fournisseur", "Échéance légale", "Jours restants", "TTC", "Amende d'un mois supplémentaire (DH)"],
                [[i.invoice_no, i.supplier, i.due_date,
                  (i.due_date - cfg.as_of).days if i.due_date else "",
                  i.ttc,
                  _extra_month_cost(i, cfg.as_of)]
                 for i in result["priority"]])
    (out / "audit_report.md").write_text(_markdown(result), encoding="utf-8")
    if args.html:
        (out / "report.html").write_text(_html(result), encoding="utf-8")
    if args.xlsx:
        summary_rows = [
            ["Déclarant", cfg.company_name], ["ICE", cfg.ice], ["IF", cfg.if_number],
            ["CA HT", cfg.turnover_ht], ["Période", qlabel],
            ["Factures à déclarer", result["summary"]["declarable_count"]],
            ["Amende estimée (DH)", result["summary"]["total_fine_quarter"]],
            ["Sanction si défaut de déclaration (DH)", result["summary"]["filing_penalty_if_missed"]],
            ["Échéance SIMPL", result["summary"]["filing_deadline"][0].isoformat() if result["summary"]["filing_deadline"] else ""],
            ["Points à vérifier", result["summary"]["review_items"]],
        ]
        write_xlsx(str(out / f"declaration_{qlabel}.xlsx"), {
            "Synthèse": [["Indicateur", "Valeur"]] + summary_rows,
            "État détaillé": [DECLARATION_HEADERS] + dec_rows,
            "File de revue": [["Code", "Ligne", "Facture", "Fournisseur", "Détail"]]
                             + [[r["code"], r["row"], r["invoice"], r["supplier"], r["detail"]] for r in result["review"]],
        })

    s = result["summary"]
    print(f"SimplGuard | {cfg.company_name} | {qlabel}")
    print(f"  factures lues={s['invoices_read']}  à déclarer={s['declarable_count']}  "
          f"amende={s['total_fine_quarter']:,.0f} DH  revue={s['review_items']}")
    print(f"  sanction si déclaration manquée={s['filing_penalty_if_missed']:,} DH  "
          f"par facture omise={s['missing_invoice_fine']:,} DH")
    print(f"  sorties -> {out}")
    return 0


def main() -> None:
    sys.exit(run())
