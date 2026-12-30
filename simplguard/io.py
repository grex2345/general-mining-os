"""Zero-dependency CSV / XLSX I/O with strict Decimal parsing.

.xlsx is just a zip of XML parts, so both reading and writing are done with the
standard library only. No pandas, no openpyxl, no network, no formula evaluation.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

# Canonical field -> accepted column headers (accent-insensitive, lowercase, punctuation stripped)
ALIASES: dict[str, tuple[str, ...]] = {
    "invoice_no": ("numerofacture", "numerodocument", "numero", "nfacture", "ref", "reference", "invoiceno", "invoiceid", "facture"),
    "supplier": ("fournisseur", "raisonsocialefournisseur", "nomfournisseur", "tiers", "supplier", "vendor", "creancier"),
    "supplier_ice": ("icefournisseur", "ice", "identifiantcommunentreprise"),
    "issue_date": ("dateemission", "datefacture", "facturedu", "date", "issuedate", "invoicedate"),
    "delivery_month": ("moisdelivraison", "moisexecution", "deliverymonth", "periodedelivraison"),
    "agreed_days": ("delaiconventionnel", "delaiconventionnelj", "delaiconventionneljours", "delai", "delaij", "delaillegal", "termecompte", "agreeddays", "paymenttermsdays"),
    "ttc": ("montantttc", "ttc", "totalttc", "montant", "amountttc", "total"),
    "paid_amount": ("montantpaye", "montantregle", "paye", "regle", "paidamount"),
    "settlement_date": ("datereglement", "datepaiement", "payeele", "reglele", "settlementdate", "paymentdate", "dateencaissement"),
    "status": ("statut", "etat", "status"),
    "disputed": ("litige", "enlitige", "disputed", "contentieux"),
    "non_resident": ("nonresident", "etranger", "nonresident"),
    "payment_ref": ("referencepaiement", "refpaiement", "referencevirement", "reftx", "paymentref", "bankref"),
    "invoice_ref": ("referencefacture", "reffacture", "invoiceref", "facturereference", "numerofacture", "invoicenumber", "facturerefe"),
    "payment_date": ("datepaiement", "dateoperation", "datevaleur", "paymentdate", "date"),
    "amount": ("montant", "montantttc", "amount", "debit", "credit", "valeur"),
    "counterparty": ("beneficiaire", "fournisseur", "tiers", "libelle", "counterparty", "payee"),
    "monthly": ("contratmensuel", "periodicitemensuelle", "mensuel", "monthlycontract"),
}

# Hard limits against hostile or corrupted files (zip bombs, huge CSVs).
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_ROWS = 200_000

# Characters that make spreadsheet apps evaluate a cell as a formula (CSV/Excel injection).
_FORMULA_PREFIX = re.compile(r"^[=+\-@\t\r]")
_NUMERIC = re.compile(r"^-?\d+(\.\d+)?$")


def safe_cell(value: object) -> object:
    """Neutralise formula injection in exported text. Numbers are returned unchanged."""
    if isinstance(value, str) and _FORMULA_PREFIX.match(value) and not _NUMERIC.match(value):
        return "'" + value
    return value


def norm_header(value: str) -> str:
    s = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]", "", s.lower())


def canonical_headers(header_row: list[str]) -> dict[str, int]:
    normalized = [norm_header(h) for h in header_row]
    mapping: dict[str, int] = {}
    for canonical, aliases in ALIASES.items():
        for idx, h in enumerate(normalized):
            if h in aliases and canonical not in mapping:
                mapping[canonical] = idx
                break
    return mapping


def parse_decimal(raw: object) -> Decimal | None:
    """Strict money parsing; returns None on blank or invalid input. Never uses float."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    # Strip spaces / nbsp used as thousands separators
    s = s.replace("\u00a0", "").replace(" ", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    s = re.sub(r"^(MAD|DH|EUR|USD)", "", s, flags=re.IGNORECASE)
    s = re.sub(r"(MAD|DH|EUR|USD)$", "", s, flags=re.IGNORECASE)
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def parse_date(raw: object, excel_serial: bool = False) -> date | None:
    """Parse ISO / DD-MM-YYYY / DD/MM/YYYY / DD.MM.YYYY, or Excel serial date."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    if excel_serial or re.fullmatch(r"\d{5}(\.\d+)?", s):
        try:
            n = int(Decimal(s))
            if 1 <= n <= 2958465:
                return date(1899, 12, 30) + timedelta(days=n)
        except (InvalidOperation, ValueError, OverflowError):
            return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            from datetime import datetime
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def read_table(path: str) -> tuple[list[dict[str, str]], list[str]]:
    """Read CSV or XLSX into list of raw dicts keyed by canonical field names."""
    import os
    if os.path.getsize(path) > MAX_FILE_BYTES:
        raise ValueError(f"fichier trop volumineux (> {MAX_FILE_BYTES // (1024 * 1024)} Mo) : {path}")
    if path.lower().endswith(".xlsx"):
        rows = _read_xlsx(path)
    else:
        rows = _read_csv(path)
    if not rows:
        return [], []
    if len(rows) > MAX_ROWS:
        raise ValueError(f"trop de lignes ({len(rows)} > {MAX_ROWS})")
    headers = rows[0]
    mapping = canonical_headers(headers)
    records: list[dict[str, str]] = []
    for row in rows[1:]:
        if not any(str(c).strip() for c in row):
            continue
        rec = {k: (str(row[i]).strip() if i < len(row) else "") for k, i in mapping.items()}
        records.append(rec)
    return records, headers


def _read_csv(path: str) -> list[list[str]]:
    with open(path, "rb") as fh:
        raw = fh.read()
    # Accountant exports are often Windows-1252 (Excel "CSV"), sometimes UTF-8 with BOM.
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover - cp1252 accepts all bytes except 5 undefined ones
        raise ValueError("encodage non reconnu (attendu UTF-8 ou Windows-1252)")
    sample = text[:4096]
    delimiter = ";"
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        pass
    return [row for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)]


def _col_letters(ref: str) -> int:
    letters = re.match(r"([A-Z]+)", ref.upper())
    if not letters:
        return 0
    idx = 0
    for ch in letters.group(1):
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _read_xlsx(path: str) -> list[list[str]]:
    if not zipfile.is_zipfile(path):
        raise ValueError("fichier .xlsx invalide (archive ZIP attendue)")
    with zipfile.ZipFile(path) as zf:
        total = sum(info.file_size for info in zf.infolist())
        if total > MAX_UNCOMPRESSED_BYTES:
            raise ValueError("fichier .xlsx refusé : contenu décompressé trop volumineux")
        names = zf.namelist()
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall(f"{{{MAIN_NS}}}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{MAIN_NS}}}t")))
        sheet_name = next((n for n in sorted(names) if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)), None)
        if sheet_name is None:
            raise ValueError("XLSX has no readable worksheet")
        if "xl/sharedStrings.xml" in names and len(zf.read("xl/sharedStrings.xml")) > MAX_UNCOMPRESSED_BYTES:
            raise ValueError("sharedStrings trop volumineux")
        root = ET.fromstring(zf.read(sheet_name))
        rows: list[list[str]] = []
        for row in root.findall(f".//{{{MAIN_NS}}}sheetData/{{{MAIN_NS}}}row"):
            cells: dict[int, str] = {}
            for c in row.findall(f"{{{MAIN_NS}}}c"):
                idx = _col_letters(c.get("r", ""))
                ctype = c.get("t")
                if ctype == "inlineStr":
                    value = "".join(t.text or "" for t in c.iter(f"{{{MAIN_NS}}}t"))
                else:
                    v = c.find(f"{{{MAIN_NS}}}v")
                    value = v.text or "" if v is not None else ""
                    if ctype == "s" and value:
                        value = shared[int(value)]
                cells[idx] = value
            if cells:
                width = max(cells) + 1
                rows.append([cells.get(i, "") for i in range(width)])
        return rows


def write_table(path: str, headers: list[str], rows: list[list[object]], columns: int | None = None) -> None:
    """Write CSV or a valid multi-part XLSX (stdlib only)."""
    if path.lower().endswith(".xlsx"):
        _write_xlsx(path, {"Feuille1": [headers] + rows})
    else:
        with open(path, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, delimiter=";")
            writer.writerow([safe_cell(h) for h in headers])
            for row in rows:
                writer.writerow(["" if v is None else str(safe_cell(v)) for v in row])


def _cell(ref: str, value: object) -> str:
    if value is None or value == "":
        return ""
    value = safe_cell(value)
    if isinstance(value, (int, Decimal)):
        return f'<c r="{ref}"><v>{value}</v></c>'
    if isinstance(value, float):  # only for non-money metadata; callers should pass Decimal
        return f'<c r="{ref}"><v>{value}</v></c>'
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(str(value))}</t></is></c>'


def _col_name(idx: int) -> str:
    name = ""
    idx += 1
    while idx:
        idx, rem = divmod(idx - 1, 26)
        name = chr(65 + rem) + name
    return name


def write_xlsx(path: str, sheets: dict[str, list[list[object]]]) -> None:
    _write_xlsx(path, sheets)


def _write_xlsx(path: str, sheets: dict[str, list[list[object]]]) -> None:
    content_types = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
    ]
    wb_sheets = []
    wb_rels = []
    parts: dict[str, str] = {}
    for i, (name, grid) in enumerate(sheets.items(), start=1):
        sheet_path = f"xl/worksheets/sheet{i}.xml"
        content_types.append(
            f'<Override PartName="/{sheet_path}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
        wb_sheets.append(f'<sheet name="{escape(name[:31])}" sheetId="{i}" r:id="rId{i}"/>')
        wb_rels.append(
            f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
        )
        lines = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                 f'<worksheet xmlns="{MAIN_NS}"><sheetData>']
        for r_idx, row in enumerate(grid, start=1):
            cells = "".join(_cell(f"{_col_name(c_idx)}{r_idx}", val) for c_idx, val in enumerate(row))
            lines.append(f'<row r="{r_idx}">{cells}</row>')
        lines.append("</sheetData></worksheet>")
        parts[sheet_path] = "".join(lines)
    content_types.append("</Types>")
    parts["[Content_Types].xml"] = "".join(content_types)
    parts["_rels/.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    parts["xl/workbook.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{MAIN_NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{''.join(wb_sheets)}</sheets></workbook>"
    )
    parts["xl/_rels/workbook.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{''.join(wb_rels)}</Relationships>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in parts.items():
            zf.writestr(name, data)
