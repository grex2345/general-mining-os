"""CLI and report writer for SimplGuard: offline Law 69-21 preparation & audit desk.

Output is always a DRAFT ("BROUILLON"). Nothing here is a filing, a visa or a legal opinion.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import date
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

from . import rules
from .engine import Config, analyze, fine_base, load_invoices, load_payments
from .io import safe_cell, write_table, write_xlsx

DECLARATION_HEADERS = [
    "N°", "Déclarant", "ICE déclarant", "IF", "RC", "Période",
    "N° facture", "Fournisseur", "ICE fournisseur", "Date émission",
    "Délai appliqué (j)", "Échéance (date prévue ou convenue)", "Montant TTC",
    "Montant payé hors délai", "Date règlement", "Mois de retard (payé)",
    "Montant non payé", "Mois de retard (non payé)", "Taux 1er mois",
    "Amende période (DH)", "Détail des paiements", "Observation",
]
REVIEW_HEADERS = ["Gravité", "Code", "Ligne", "Facture", "Fournisseur", "Détail"]
PRIORITY_HEADERS = ["Facture", "Fournisseur", "Échéance légale", "Jours restants", "TTC",
                    "Amende d'un mois supplémentaire (DH)"]


def _parse_quarter(text: str | None) -> tuple[int, int] | None:
    if not text:
        return None
    m = re.fullmatch(r"(?:T)?([1-4])\s*[- ]?\s*(\d{4})", text.strip(), re.IGNORECASE)
    if m:
        return (int(m.group(2)), int(m.group(1)))
    m = re.fullmatch(r"(\d{4})\s*Q([1-4])", text.strip(), re.IGNORECASE)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    raise ValueError(f"Trimestre invalide '{text}' (exemple : T4 2026 ou 2026Q4)")


def _qlabel(cfg: Config) -> str:
    return rules.quarter_label(*cfg.quarter) if cfg.quarter else "Toutes périodes"


def _extra_month_cost(inv, as_of: date) -> Decimal:
    """Marginal penalty if the invoice slips one more started month."""
    unpaid = fine_base(inv)
    if unpaid <= 0:
        return Decimal("0")
    if inv.due_date and inv.due_date < as_of:
        rate = rules.MONTHLY_INCREMENT  # already in delay: one more started month adds 0.85 %
    else:
        rate = rules.first_month_rate(rules.month_end(as_of.replace(day=1)))  # first delay month
    return (unpaid * rate).quantize(Decimal("1"), rounding=ROUND_CEILING)


def _late_detail(inv, as_of: date) -> str:
    """One line per late payment: its own date, amount and delay months (DGI: each payment is dated)."""
    parts = []
    for x in inv.late_parts:
        parts.append(f"paiement {x['date'].isoformat()} : {x['amount']} DH, {len(x['months'])} mois de retard")
    if inv.unpaid_amount > 0:
        parts.append(f"non payé {inv.unpaid_amount} DH, {len(inv.unpaid_months)} mois au {as_of.isoformat()}")
    return " | ".join(parts)


def _declaration_rows(result: dict) -> list[list[object]]:
    cfg: Config = result["config"]
    rows: list[list[object]] = []
    period = _qlabel(cfg)
    for n, inv in enumerate(result["declaration"], start=1):
        first_months = (inv.late_parts[0]["months"] if inv.late_parts else inv.unpaid_months)
        rate = rules.first_month_rate(rules.month_end(first_months[0])) if first_months else Decimal("0")
        obs = "; ".join(i for i in dict.fromkeys(inv.issues) if i not in ("DECLARABLE_LATE_INVOICE",))
        rows.append([
            n, cfg.company_name, cfg.ice, cfg.if_number, cfg.rc, period,
            inv.invoice_no, inv.supplier, inv.supplier_ice,
            inv.issue_date.isoformat() if inv.issue_date else "",
            inv.agreed_days or rules.LEGAL_DEADLINE_DAYS,
            inv.due_date.isoformat() if inv.due_date else "",
            inv.ttc,
            inv.paid_late,
            ", ".join(x["date"].isoformat() for x in inv.late_parts),
            ", ".join(str(len(x["months"])) for x in inv.late_parts),
            inv.unpaid_amount, len(inv.unpaid_months),
            f"{rate * 100:.2f}%",
            inv.fine_quarter,
            _late_detail(inv, cfg.as_of),
            obs,
        ])
    return rows


def _review_rows(result: dict) -> list[list[object]]:
    return [[r["severity"], r["code"], r["row"], r["invoice"], r["supplier"], r["detail"]]
            for r in result["review"]]


def _priority_rows(result: dict, as_of: date) -> list[list[object]]:
    return [[i.invoice_no, i.supplier, i.due_date, (i.due_date - as_of).days if i.due_date else "",
             i.ttc, _extra_month_cost(i, as_of)] for i in result["priority"]]


SEVERITY_ORDER = {"BLOQUANT": 0, "À VÉRIFIER": 1, "INFO": 2}


def _markdown(result: dict) -> str:
    cfg: Config = result["config"]
    s = result["summary"]
    lines = [
        f"# SimplGuard — préparation loi 69-21 — {cfg.company_name}",
        "",
        "> **BROUILLON — NON DÉPOSABLE.** Aide à la préparation, pas un avis juridique ou fiscal, "
        "pas un visa. Le fichier XML EDI n'est pas produit par cette version.",
        "",
        f"- CA HT (dernier exercice) : {cfg.turnover_ht:,.0f} DH",
        f"- Date d'analyse : {cfg.as_of.isoformat()}  ·  Période : {_qlabel(cfg)}",
        f"- Échéance SIMPL : {s['filing_deadline'][0].isoformat() if s['filing_deadline'] else 'n/a'}",
        "",
        "## Synthèse",
        "",
        f"- Factures lues : {s['invoices_read']} · à déclarer : {s['declarable_count']}",
        f"- Amende estimée sur la période : **{s['total_fine_quarter']:,} DH**",
        f"- Amende toutes périodes (indicatif) : {s['total_fine_all_periods']:,} DH",
        f"- Sanction forfaitaire si déclaration manquée : {s['filing_penalty_if_missed']:,} DH",
        f"- Points de revue : {s['review_items']} (dont bloquants : {s['blocking_items']})",
        "",
        "## Avertissements",
        "",
    ]
    lines += [f"- {w}" for w in result["warnings"]]
    lines += ["", "## Hypothèses à faire valider par l'expert-comptable", ""]
    lines += [f"- **{code}** — {text}" for code, text in result["assumptions"]]
    lines += ["", "## File de revue", "", "| Gravité | Code | Ligne | Facture | Détail |", "| --- | --- | ---: | --- | --- |"]
    for r in sorted(result["review"], key=lambda r: (SEVERITY_ORDER.get(r["severity"], 9), r["row"])):
        lines.append(f"| {r['severity']} | {r['code']} | {r['row']} | {r['invoice']} | {r['detail']} |")
    lines += ["", "## Priorités de paiement (factures ouvertes)", "",
              "| Facture | Fournisseur | Échéance | Jours restants | TTC | Amende 1 mois de plus (DH) |",
              "| --- | --- | --- | ---: | ---: | ---: |"]
    for row in _priority_rows(result, cfg.as_of)[:25]:
        lines.append(f"| {row[0]} | {row[1]} | {row[2]} | {row[3]} | {row[4]} | {row[5]} |")
    lines += ["", "## Checklist avant dépôt", ""] + [f"- {c}" for c in result["checklist"]] + [""]
    return "\n".join(lines)


_CSS = """
:root{--ink:#1b2430;--muted:#5b6675;--line:#dfe5ee;--bg:#f6f8fb;--accent:#1f4e79;
--warn:#8a5a00;--warnbg:#fff4df;--bad:#8b1d1d;--badbg:#fde8e8;--ok:#1d6b3a}
*{box-sizing:border-box}body{margin:0;font:14px/1.5 "Segoe UI",system-ui,sans-serif;color:var(--ink);background:var(--bg)}
header{background:var(--accent);color:#fff;padding:22px 32px}header h1{margin:0;font-size:20px}
header p{margin:4px 0 0;opacity:.85}
main{max-width:1280px;margin:0 auto;padding:24px 32px 48px}
.draft{background:var(--badbg);border:1px solid #efc2c2;color:var(--bad);padding:12px 16px;border-radius:8px;font-weight:600}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:14px;margin:20px 0}
.card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.card .k{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.card .v{font-size:24px;font-weight:700;margin-top:4px}.card.warn .v{color:var(--warn)}.card.bad .v{color:var(--bad)}
section{background:#fff;border:1px solid var(--line);border-radius:10px;padding:18px 20px;margin:18px 0}
section h2{font-size:16px;margin:0 0 12px;color:var(--accent)}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid var(--line);padding:7px 9px;text-align:left;vertical-align:top}
th{background:#f0f4fa;font-weight:600;white-space:nowrap}td.num,th.num{text-align:right;white-space:nowrap}
.tag{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:600}
.BLOQUANT{background:var(--badbg);color:var(--bad)}.AV{background:var(--warnbg);color:var(--warn)}
.INFO{background:#e8eef7;color:#2c4a6e}
ul.warn li{color:var(--warn)}ol li,ul li{margin:4px 0}
footer{color:var(--muted);font-size:12px;margin-top:24px}
@media print{body{background:#fff}main{padding:0}section,.card{break-inside:avoid}header{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""


def _html(result: dict) -> str:
    cfg: Config = result["config"]
    s = result["summary"]
    e = html.escape

    def money(v: object) -> str:
        return f"{Decimal(str(v)):,.0f}" if v not in (None, "") else "—"

    dec_head = "".join(f"<th>{e(h)}</th>" for h in DECLARATION_HEADERS)
    dec_body = []
    for row in _declaration_rows(result):
        cells = []
        for idx, v in enumerate(row):
            text = e(str(v)) if v not in (None, "") else "—"
            if idx in (12, 13, 17, 19):
                cells.append(f'<td class="num">{money(v)}</td>')
            else:
                cells.append(f"<td>{text}</td>")
        dec_body.append("<tr>" + "".join(cells) + "</tr>")
    dec_body_html = "".join(dec_body) or f'<tr><td colspan="{len(DECLARATION_HEADERS)}">Aucune facture à déclarer sur cette période.</td></tr>'

    review_sorted = sorted(result["review"], key=lambda r: (SEVERITY_ORDER.get(r["severity"], 9), r["row"]))
    tag_class = {"BLOQUANT": "BLOQUANT", "À VÉRIFIER": "AV", "INFO": "INFO"}
    rev_body = "".join(
        f'<tr><td><span class="tag {tag_class.get(r["severity"], "AV")}">{e(r["severity"])}</span></td>'
        f"<td>{e(r['code'])}</td><td>{r['row']}</td><td>{e(str(r['invoice']))}</td>"
        f"<td>{e(str(r['supplier']))}</td><td>{e(r['detail'])}</td></tr>"
        for r in review_sorted
    ) or '<tr><td colspan="6">Aucun point à vérifier.</td></tr>'

    pri_body = "".join(
        "<tr>" + "".join(f"<td>{e(str(v))}</td>" if i not in (4, 5) else f'<td class="num">{money(v)}</td>'
                         for i, v in enumerate(row)) + "</tr>"
        for row in _priority_rows(result, cfg.as_of)[:25]
    ) or '<tr><td colspan="6">Aucune facture ouverte.</td></tr>'

    warn_items = "".join(f"<li>{e(w)}</li>" for w in result["warnings"])
    assumption_items = "".join(f"<li><b>{e(code)}</b> — {e(text)}</li>" for code, text in result["assumptions"])
    checklist = "".join(f"<li>{e(c)}</li>" for c in result["checklist"])
    deadline = s["filing_deadline"][0].strftime("%d/%m/%Y") if s["filing_deadline"] else "—"

    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SimplGuard — {e(cfg.company_name)} — {e(_qlabel(cfg))}</title>
<style>{_CSS}</style></head><body>
<header><h1>SimplGuard · Préparation déclaration loi 69-21</h1>
<p>{e(cfg.company_name)} · CA HT {money(cfg.turnover_ht)} DH · Analyse au {cfg.as_of.strftime('%d/%m/%Y')} · Période {e(_qlabel(cfg))} · Calcul local, aucune donnée transmise</p></header>
<main>
<div class="draft">BROUILLON — NON DÉPOSABLE. Cette version ne produit pas le fichier XML EDI de la DGI et ne remplace ni le visa de l'expert-comptable ni la vérification des données.</div>
<div class="cards">
<div class="card"><div class="k">Factures lues</div><div class="v">{s['invoices_read']}</div></div>
<div class="card"><div class="k">À déclarer</div><div class="v">{s['declarable_count']}</div></div>
<div class="card warn"><div class="k">Amende période (estimée)</div><div class="v">{money(s['total_fine_quarter'])} DH</div></div>
<div class="card bad"><div class="k">Sanction si non déposée</div><div class="v">{money(s['filing_penalty_if_missed'])} DH</div></div>
<div class="card {'bad' if s['blocking_items'] else ''}"><div class="k">Points bloquants</div><div class="v">{s['blocking_items']}</div></div>
<div class="card"><div class="k">Échéance SIMPL</div><div class="v">{deadline}</div></div>
</div>
<section><h2>1. Avertissements</h2><ul class="warn">{warn_items}</ul></section>
<section><h2>2. État détaillé des factures à déclarer (structure du formulaire DGI)</h2>
<div class="scroll"><table><thead><tr>{dec_head}</tr></thead><tbody>{dec_body_html}</tbody></table></div></section>
<section><h2>3. File de revue humaine ({s['review_items']} points)</h2>
<div class="scroll"><table><thead><tr><th>Gravité</th><th>Code</th><th>Ligne</th><th>Facture</th><th>Fournisseur</th><th>Détail</th></tr></thead><tbody>{rev_body}</tbody></table></div></section>
<section><h2>4. Priorités de paiement (factures ouvertes)</h2>
<div class="scroll"><table><thead><tr><th>Facture</th><th>Fournisseur</th><th>Échéance</th><th class="num">Jours</th><th class="num">TTC</th><th class="num">Amende si +1 mois</th></tr></thead><tbody>{pri_body}</tbody></table></div></section>
<section><h2>5. Hypothèses à faire confirmer par un professionnel</h2><ul>{assumption_items}</ul></section>
<section><h2>6. Checklist avant tout dépôt</h2><ul>{checklist}</ul></section>
<footer>SimplGuard · outil déterministe hors ligne (aucune API payante, aucun modèle d'IA dans le calcul). Sources réglementaires et niveau de confiance : docs/simplguard/VALIDATION.md.</footer>
</main></body></html>"""


def run(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="simplguard",
                                 description="Offline Law 69-21 back-office desk (no APIs, stdlib Python)")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("audit", help="Ingest exports, reconcile, audit and prepare the declaration (DRAFT)")
    p.add_argument("--invoices", required=True, help="CSV or XLSX supplier invoices export")
    p.add_argument("--payments", help="CSV or XLSX bank payments export (optional)")
    p.add_argument("--config", help="JSON company config (turnover_ht, company_name, ice, extra_holidays, ...)")
    p.add_argument("--out", required=True, help="Output directory")
    p.add_argument("--turnover", help="Override CA HT (last closed fiscal year, in DH)")
    p.add_argument("--as-of", help="Override analysis date (YYYY-MM-DD)")
    p.add_argument("--quarter", help="Target quarter, e.g. 'T4 2026' or '2026Q4'")
    p.add_argument("--xlsx", action="store_true", help="Also write the accountant workbook (.xlsx)")
    p.add_argument("--html", action="store_true", help="Also write the standalone HTML report")
    args = ap.parse_args(argv)

    cfg_data: dict = {}
    if args.config:
        cfg_data = json.loads(Path(args.config).read_text(encoding="utf-8"))
    as_of = date.fromisoformat(args.as_of or str(cfg_data.get("as_of", date.today().isoformat())))
    quarter = _parse_quarter(args.quarter or cfg_data.get("quarter"))
    extra = tuple(date.fromisoformat(d) for d in cfg_data.get("extra_holidays", []))
    cfg = Config(
        company_name=str(cfg_data.get("company_name", "PME Maroc")),
        ice=str(cfg_data.get("ice", "")),
        if_number=str(cfg_data.get("if_number", "")),
        rc=str(cfg_data.get("rc", "")),
        turnover_ht=Decimal(str(args.turnover if args.turnover is not None else cfg_data.get("turnover_ht", "0"))),
        as_of=as_of,
        quarter=quarter,
        sector=str(cfg_data.get("sector", "prive")),
        extra_holidays=extra,
    )
    if cfg.sector not in ("prive", "public"):
        raise SystemExit("sector doit valoir 'prive' ou 'public'")
    invoices = load_invoices(args.invoices)
    payments = load_payments(args.payments)
    result = analyze(invoices, payments, cfg)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    qlabel = f"T{cfg.quarter[1]}_{cfg.quarter[0]}" if cfg.quarter else "toutes_periodes"
    dec_rows = _declaration_rows(result)
    rev_rows = _review_rows(result)
    write_table(str(out / f"declaration_{qlabel}.csv"), DECLARATION_HEADERS, dec_rows)
    write_table(str(out / "review_queue.csv"), REVIEW_HEADERS, rev_rows)
    write_table(str(out / "payment_priority.csv"), PRIORITY_HEADERS, _priority_rows(result, cfg.as_of))
    (out / "audit_report.md").write_text(_markdown(result), encoding="utf-8")
    if args.html:
        (out / "report.html").write_text(_html(result), encoding="utf-8")
    if args.xlsx:
        s = result["summary"]
        summary_rows = [
            ["STATUT", "BROUILLON — non déposable"],
            ["Déclarant", cfg.company_name], ["ICE", cfg.ice], ["IF", cfg.if_number],
            ["CA HT (DH)", cfg.turnover_ht], ["Période", _qlabel(cfg)],
            ["Factures à déclarer", s["declarable_count"]],
            ["Amende période estimée (DH)", s["total_fine_quarter"]],
            ["Amende toutes périodes (DH)", s["total_fine_all_periods"]],
            ["Sanction si non déposée (DH)", s["filing_penalty_if_missed"]],
            ["Échéance SIMPL", s["filing_deadline"][0].isoformat() if s["filing_deadline"] else ""],
            ["Points bloquants", s["blocking_items"]],
        ]
        write_xlsx(str(out / f"declaration_{qlabel}.xlsx"), {
            "Synthèse": [["Indicateur", "Valeur"]] + [[safe_cell(a), safe_cell(b)] for a, b in summary_rows],
            "État détaillé": [DECLARATION_HEADERS] + dec_rows,
            "File de revue": [REVIEW_HEADERS] + rev_rows,
            "Priorités": [PRIORITY_HEADERS] + _priority_rows(result, cfg.as_of),
            "Hypothèses": [["Code", "Hypothèse à valider"]] + [list(a) for a in result["assumptions"]],
        })

    s = result["summary"]
    print(f"SimplGuard | {cfg.company_name} | {_qlabel(cfg)} | BROUILLON")
    print(f"  factures lues={s['invoices_read']}  à déclarer={s['declarable_count']}  "
          f"amende période={s['total_fine_quarter']:,} DH  revue={s['review_items']} (bloquants={s['blocking_items']})")
    print(f"  sanction si déclaration manquée={s['filing_penalty_if_missed']:,} DH  "
          f"par facture omise={s['missing_invoice_fine']:,} DH")
    print(f"  sorties -> {out}")
    return 0


def main() -> None:
    sys.exit(run())
