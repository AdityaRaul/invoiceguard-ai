"""Parameterized SQLite persistence functions and transactional workflows."""
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import sqlite3

from services.duplicate_detection import normalize_identity, find_duplicate
from services.gemini_extractor import estimate_confidence
from services.verification import verify_invoice
from models.invoice_schema import InvoiceExtraction

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = Path(__file__).with_name("schema.sql")


def database_path():
    configured = os.getenv("INVOICEGUARD_DB_PATH", "").strip()
    return Path(configured) if configured else ROOT / "invoiceguard.db"


def get_connection(path=None):
    db_path = Path(path) if path else database_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def initialize_database(path=None):
    conn = get_connection(path)
    try:
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _json(value):
    return json.dumps(value, ensure_ascii=False, default=str)


def _as_dict(row):
    return dict(row) if row else None


def _to_model_dict(extracted):
    if hasattr(extracted, "model_dump"):
        return extracted.model_dump(mode="json")
    return extracted


def insert_vendor(conn, vendor, now=None):
    vendor = vendor or {}
    name = vendor.get("name")
    if not name:
        return None
    now = now or _now()
    normalized = normalize_identity(name)
    conn.execute("""INSERT INTO vendors(vendor_name,normalized_name,vendor_address,vendor_email,vendor_tax_id,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?) ON CONFLICT(normalized_name) DO UPDATE SET
                    vendor_name=excluded.vendor_name,vendor_address=COALESCE(excluded.vendor_address,vendors.vendor_address),
                    vendor_email=COALESCE(excluded.vendor_email,vendors.vendor_email),vendor_tax_id=COALESCE(excluded.vendor_tax_id,vendors.vendor_tax_id),updated_at=excluded.updated_at""",
                 (name, normalized, vendor.get("address"), vendor.get("email"), vendor.get("tax_id"), now, now))
    return conn.execute("SELECT id FROM vendors WHERE normalized_name=?", (normalized,)).fetchone()["id"]


def _insert_lines(conn, invoice_id, lines, now):
    for line in lines or []:
        line = line if isinstance(line, dict) else line.model_dump(mode="json")
        conn.execute("""INSERT INTO invoice_line_items(invoice_id,description,quantity,unit_price,tax_percentage,line_total,created_at)
                        VALUES(?,?,?,?,?,?,?)""",
                     (invoice_id, line.get("description"), str(line["quantity"]) if line.get("quantity") is not None else None,
                      str(line["unit_price"]) if line.get("unit_price") is not None else None,
                      str(line["tax_percentage"]) if line.get("tax_percentage") is not None else None,
                      str(line["line_total"]) if line.get("line_total") is not None else None, now))


def _invoice_row_data(invoice):
    financial = invoice.get("financial") or {}
    vendor = invoice.get("vendor") or {}
    if not isinstance(financial, dict): financial = financial.model_dump(mode="json")
    if not isinstance(vendor, dict): vendor = vendor.model_dump(mode="json")
    def val(key):
        value = financial.get(key)
        return str(value) if value is not None else None
    inv_date, due_date = invoice.get("invoice_date"), invoice.get("due_date")
    return vendor, {"invoice_number": invoice.get("invoice_number"),
                    "normalized_invoice_number": normalize_identity(invoice.get("invoice_number")),
                    "invoice_date": str(inv_date) if inv_date else None,
                    "due_date": str(due_date) if due_date else None,
                    "purchase_order": invoice.get("purchase_order"), "currency": invoice.get("currency"),
                    "subtotal": val("subtotal"), "tax_amount": val("tax_amount"), "discount": val("discount"),
                    "grand_total": val("grand_total"), "payment_terms": invoice.get("payment_terms"),
                    "bank_details": invoice.get("bank_details"),
                    "extraction_confidence": invoice.get("extraction_confidence"),
                    "field_confidence_json": _json(invoice.get("field_confidence") or {}),
                    "missing_fields_json": _json(invoice.get("missing_fields") or []),
                    "uncertain_fields_json": _json(invoice.get("uncertain_fields") or []),
                    "line_items": invoice.get("line_items") or []}


def _save_result(conn, invoice_id, result, now):
    conn.execute("UPDATE invoices SET status=?,duplicate_of=?,updated_at=? WHERE id=?",
                 (result["status"], result.get("duplicate", {}).get("id") if result.get("duplicate") else None, now, invoice_id))
    conn.execute("""INSERT INTO verification_results(invoice_id,status,checks_json,errors_json,warnings_json,duplicate_of,created_at)
                    VALUES(?,?,?,?,?,?,?)""", (invoice_id, result["status"], _json(result["checks"]),
                    _json(result["errors"]), _json(result["warnings"]),
                    result.get("duplicate", {}).get("id") if result.get("duplicate") else None, now))


def insert_invoice(extracted, source_filename, mime_type, extraction_mode="Gemini", path=None, document_data=None):
    invoice = _to_model_dict(extracted)
    now = _now()
    conn = get_connection(path)
    try:
        with conn:
            vendor_id = insert_vendor(conn, invoice.get("vendor"), now)
            vendor_name = (invoice.get("vendor") or {}).get("name")
            data = _invoice_row_data(invoice)[1]
            cur = conn.execute("""INSERT INTO invoices(vendor_id,source_filename,mime_type,document_data,invoice_number,normalized_invoice_number,invoice_date,due_date,purchase_order,currency,subtotal,tax_amount,discount,grand_total,payment_terms,bank_details,extraction_confidence,field_confidence_json,missing_fields_json,uncertain_fields_json,extraction_mode,status,processed_at,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (vendor_id, source_filename, mime_type, document_data, data["invoice_number"], data["normalized_invoice_number"], data["invoice_date"], data["due_date"], data["purchase_order"], data["currency"], data["subtotal"], data["tax_amount"], data["discount"], data["grand_total"], data["payment_terms"], data["bank_details"], data["extraction_confidence"], data["field_confidence_json"], data["missing_fields_json"], data["uncertain_fields_json"], extraction_mode, "NEEDS HUMAN REVIEW", now, now, now))
            invoice_id = cur.lastrowid
            _insert_lines(conn, invoice_id, data["line_items"], now)
            normalized_vendor, normalized_number = normalize_identity(vendor_name), data["normalized_invoice_number"]
            duplicate = None
            if normalized_vendor and normalized_number:
                conn.execute("INSERT OR IGNORE INTO invoice_identity_claims(normalized_vendor,normalized_invoice_number,invoice_id,created_at) VALUES(?,?,?,?)", (normalized_vendor, normalized_number, invoice_id, now))
                if conn.execute("SELECT changes()").fetchone()[0] == 0:
                    duplicate = _as_dict(find_duplicate(conn, vendor_name, data["invoice_number"], invoice_id))
            verify_input = {**invoice, "id": invoice_id}
            result = verify_invoice(verify_input, duplicate=duplicate)
            _save_result(conn, invoice_id, result, now)
            return invoice_id, result
    finally:
        conn.close()


def get_invoices(search="", status=None, sort="created_at", limit=100, offset=0, path=None):
    allowed = {"created_at": "i.created_at", "invoice_date": "i.invoice_date", "grand_total": "CAST(i.grand_total AS NUMERIC)"}
    order = allowed.get(sort, allowed["created_at"])
    conn = get_connection(path)
    try:
        sql = "SELECT i.*,v.vendor_name FROM invoices i LEFT JOIN vendors v ON v.id=i.vendor_id WHERE (COALESCE(v.vendor_name,'') LIKE ? OR COALESCE(i.invoice_number,'') LIKE ?)"
        params = [f"%{search}%", f"%{search}%"]
        if status:
            sql += " AND i.status=?"; params.append(status)
        sql += f" ORDER BY {order} DESC LIMIT ? OFFSET ?"
        params.extend([max(1, min(int(limit), 500)), max(0, int(offset))])
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally: conn.close()


def get_invoice_by_id(invoice_id, path=None):
    conn = get_connection(path)
    try:
        row = conn.execute("SELECT i.*,v.vendor_name,v.vendor_address,v.vendor_email,v.vendor_tax_id FROM invoices i LEFT JOIN vendors v ON v.id=i.vendor_id WHERE i.id=?", (invoice_id,)).fetchone()
        if not row: return None
        invoice = dict(row)
        invoice["line_items"] = [dict(x) for x in conn.execute("SELECT * FROM invoice_line_items WHERE invoice_id=? ORDER BY id", (invoice_id,)).fetchall()]
        for key, table in (("verification_results", "verification_results"), ("review_decisions", "review_decisions")):
            invoice[key] = [dict(x) for x in conn.execute(f"SELECT * FROM {table} WHERE invoice_id=? ORDER BY created_at DESC,id DESC", (invoice_id,)).fetchall()]
        for key in ("field_confidence_json", "missing_fields_json", "uncertain_fields_json"):
            invoice[key.removesuffix("_json")] = json.loads(invoice[key])
        for row in invoice["verification_results"]:
            for key in ("checks_json", "errors_json", "warnings_json"):
                row[key.removesuffix("_json")] = json.loads(row.pop(key))
        return invoice
    finally: conn.close()


def save_line_items(invoice_id, line_items, conn=None):
    own = conn is None
    conn = conn or get_connection()
    try:
        with conn:
            conn.execute("DELETE FROM invoice_line_items WHERE invoice_id=?", (invoice_id,))
            _insert_lines(conn, invoice_id, line_items, _now())
    finally:
        if own: conn.close()


def save_verification_results(invoice_id, result, path=None):
    conn = get_connection(path)
    try:
        with conn:
            if not conn.execute("SELECT id FROM invoices WHERE id=?", (invoice_id,)).fetchone():
                raise ValueError("Invoice not found")
            _save_result(conn, invoice_id, result, _now())
    finally: conn.close()


def update_invoice(invoice_id, extracted, path=None):
    invoice = InvoiceExtraction.model_validate(_to_model_dict(extracted))
    # This is a deterministic application heuristic, recalculated after edits
    # or a verification rerun so stored scores use the current scoring rules.
    invoice.extraction_confidence = estimate_confidence(invoice)
    invoice, now = invoice.model_dump(mode="json"), _now()
    conn = get_connection(path)
    try:
        with conn:
            existing = conn.execute("SELECT * FROM invoices WHERE id=?", (invoice_id,)).fetchone()
            if not existing: raise ValueError("Invoice not found")
            vendor = invoice.get("vendor") or {}
            duplicate = _as_dict(find_duplicate(conn, vendor.get("name"), invoice.get("invoice_number"), invoice_id))
            vendor_id = insert_vendor(conn, vendor, now)
            data = _invoice_row_data(invoice)[1]
            conn.execute("DELETE FROM invoice_identity_claims WHERE invoice_id=?", (invoice_id,))
            conn.execute("""UPDATE invoices SET vendor_id=?,invoice_number=?,normalized_invoice_number=?,invoice_date=?,due_date=?,purchase_order=?,currency=?,subtotal=?,tax_amount=?,discount=?,grand_total=?,payment_terms=?,bank_details=?,extraction_confidence=?,field_confidence_json=?,missing_fields_json=?,uncertain_fields_json=?,updated_at=? WHERE id=?""",
                         (vendor_id,data["invoice_number"],data["normalized_invoice_number"],data["invoice_date"],data["due_date"],data["purchase_order"],data["currency"],data["subtotal"],data["tax_amount"],data["discount"],data["grand_total"],data["payment_terms"],data["bank_details"],data["extraction_confidence"],data["field_confidence_json"],data["missing_fields_json"],data["uncertain_fields_json"],now,invoice_id))
            conn.execute("DELETE FROM invoice_line_items WHERE invoice_id=?", (invoice_id,))
            _insert_lines(conn, invoice_id, data["line_items"], now)
            normalized_vendor = normalize_identity(vendor.get("name"))
            if not duplicate and normalized_vendor and data["normalized_invoice_number"]:
                conn.execute("INSERT OR IGNORE INTO invoice_identity_claims(normalized_vendor,normalized_invoice_number,invoice_id,created_at) VALUES(?,?,?,?)", (normalized_vendor,data["normalized_invoice_number"],invoice_id,now))
                if conn.execute("SELECT changes()").fetchone()[0] == 0:
                    duplicate = _as_dict(find_duplicate(conn,vendor.get("name"),data["invoice_number"],invoice_id))
            result = verify_invoice({**invoice,"id":invoice_id},duplicate=duplicate)
            _save_result(conn,invoice_id,result,now)
            return result
    finally: conn.close()


def save_review_decision(invoice_id, decision, reason="", reviewer="Accounts clerk", path=None):
    conn = get_connection(path)
    try:
        with conn:
            invoice = conn.execute("SELECT status FROM invoices WHERE id=?", (invoice_id,)).fetchone()
            if not invoice: raise ValueError("Invoice not found")
            if decision == "APPROVED" and invoice["status"] != "READY FOR APPROVAL":
                raise ValueError("Approval blocked: invoice must pass verification first")
            if decision == "REJECTED" and not reason.strip():
                raise ValueError("A rejection reason is required")
            now = _now()
            conn.execute("INSERT INTO review_decisions(invoice_id,decision,reason,reviewer,created_at) VALUES(?,?,?,?,?)", (invoice_id,decision,reason or None,reviewer,now))
            conn.execute("UPDATE invoices SET status=?,updated_at=? WHERE id=?", (decision,now,invoice_id))
    finally: conn.close()


def send_for_review(invoice_id, reason="Sent for human review", reviewer="Accounts clerk", path=None):
    conn = get_connection(path)
    try:
        with conn:
            invoice=conn.execute("SELECT id,status,duplicate_of FROM invoices WHERE id=?", (invoice_id,)).fetchone()
            if not invoice:
                raise ValueError("Invoice not found")
            now = _now()
            conn.execute("INSERT INTO review_decisions(invoice_id,decision,reason,reviewer,created_at) VALUES(?,?,?,?,?)", (invoice_id,"SENT FOR REVIEW",reason,reviewer,now))
            # A duplicate stays blocked even when a clerk adds a review note.
            status="DUPLICATE / BLOCKED" if invoice["duplicate_of"] else "NEEDS HUMAN REVIEW"
            conn.execute("UPDATE invoices SET status=?,updated_at=? WHERE id=?", (status,now,invoice_id))
    finally: conn.close()


def get_dashboard_statistics(path=None):
    conn = get_connection(path)
    try:
        row = conn.execute("SELECT COUNT(*) total,SUM(status='READY FOR APPROVAL') ready,SUM(status='NEEDS HUMAN REVIEW') review,SUM(status='DUPLICATE / BLOCKED') duplicates FROM invoices").fetchone()
        values = conn.execute("SELECT currency,COALESCE(SUM(CAST(grand_total AS NUMERIC)),0) total FROM invoices WHERE grand_total IS NOT NULL GROUP BY currency ORDER BY currency").fetchall()
        recent = conn.execute("SELECT i.id,i.invoice_number,i.invoice_date,i.grand_total,i.currency,i.status,i.processed_at,v.vendor_name FROM invoices i LEFT JOIN vendors v ON v.id=i.vendor_id ORDER BY i.created_at DESC LIMIT 8").fetchall()
        by_status = conn.execute("SELECT status,COUNT(*) count FROM invoices GROUP BY status").fetchall()
        return {**dict(row), "total": row["total"] or 0, "ready": row["ready"] or 0,
                "review": row["review"] or 0, "duplicates": row["duplicates"] or 0,
                "value_by_currency": {r["currency"] or "Unknown": r["total"] for r in values},
                "recent": [dict(x) for x in recent], "by_status": [dict(x) for x in by_status]}
    finally: conn.close()


def get_review_queue(path=None):
    conn = get_connection(path)
    try:
        rows = conn.execute("""SELECT i.id,i.invoice_number,i.grand_total,i.currency,i.status,i.extraction_confidence,
                            i.duplicate_of,i.processed_at,
                            v.vendor_name,vr.errors_json,vr.warnings_json FROM invoices i
                            LEFT JOIN vendors v ON v.id=i.vendor_id LEFT JOIN verification_results vr ON vr.id=(
                            SELECT MAX(id) FROM verification_results WHERE invoice_id=i.id)
                            WHERE i.status IN ('NEEDS HUMAN REVIEW','DUPLICATE / BLOCKED') ORDER BY i.created_at DESC""").fetchall()
        result=[]
        for row in rows:
            item=dict(row)
            item["errors"]=json.loads(item.pop("errors_json") or "[]")
            item["warnings"]=json.loads(item.pop("warnings_json") or "[]")
            result.append(item)
        return result
    finally: conn.close()


def get_verification_history(path=None, limit=200):
    conn = get_connection(path)
    try:
        rows=conn.execute("SELECT vr.*,i.invoice_number,v.vendor_name FROM verification_results vr JOIN invoices i ON i.id=vr.invoice_id LEFT JOIN vendors v ON v.id=i.vendor_id ORDER BY vr.created_at DESC,vr.id DESC LIMIT ?", (limit,)).fetchall()
        result=[]
        for row in rows:
            item=dict(row)
            for key in ("checks_json","errors_json","warnings_json"):
                item[key.removesuffix("_json")]=json.loads(item.pop(key))
            result.append(item)
        return result
    finally: conn.close()


def remove_sample_invoices(path=None):
    """Remove explicitly labelled fixture rows while preserving uploaded invoices."""
    conn=get_connection(path)
    try:
        with conn:
            ids=[row["id"] for row in conn.execute("SELECT id FROM invoices WHERE extraction_mode LIKE 'SAMPLE DATA%'").fetchall()]
            if not ids:return 0
            marks=','.join('?' for _ in ids)
            # Clear references first, then remove fixture-owned records and orphans.
            conn.execute(f"UPDATE invoices SET duplicate_of=NULL WHERE duplicate_of IN ({marks})",ids)
            conn.execute(f"UPDATE verification_results SET duplicate_of=NULL WHERE duplicate_of IN ({marks})",ids)
            conn.execute(f"DELETE FROM invoice_identity_claims WHERE invoice_id IN ({marks})",ids)
            conn.execute(f"DELETE FROM verification_results WHERE invoice_id IN ({marks})",ids)
            conn.execute(f"DELETE FROM review_decisions WHERE invoice_id IN ({marks})",ids)
            conn.execute(f"DELETE FROM invoice_line_items WHERE invoice_id IN ({marks})",ids)
            conn.execute(f"DELETE FROM invoices WHERE id IN ({marks})",ids)
            conn.execute("DELETE FROM vendors WHERE NOT EXISTS (SELECT 1 FROM invoices WHERE invoices.vendor_id=vendors.id)")
            return len(ids)
    finally:conn.close()


def delete_invoice(invoice_id, path=None):
    """Permanently remove one uploaded invoice and its stored source bytes."""
    conn=get_connection(path)
    try:
        with conn:
            exists=conn.execute("SELECT id FROM invoices WHERE id=?",(invoice_id,)).fetchone()
            if not exists:return False
            conn.execute("UPDATE invoices SET duplicate_of=NULL WHERE duplicate_of=?",(invoice_id,))
            conn.execute("UPDATE verification_results SET duplicate_of=NULL WHERE duplicate_of=?",(invoice_id,))
            conn.execute("DELETE FROM invoices WHERE id=?",(invoice_id,))
            conn.execute("DELETE FROM vendors WHERE NOT EXISTS (SELECT 1 FROM invoices WHERE invoices.vendor_id=vendors.id)")
            return True
    finally:conn.close()
