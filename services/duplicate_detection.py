"""Stable normalization and duplicate lookup helpers."""
import re
import unicodedata


def normalize_identity(value):
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def find_duplicate(conn, vendor_name, invoice_number, exclude_invoice_id=None):
    vendor_key, invoice_key = normalize_identity(vendor_name), normalize_identity(invoice_number)
    if not vendor_key or not invoice_key:
        return None
    sql = """SELECT i.id, i.invoice_number, i.status, i.grand_total, i.currency, v.vendor_name
             FROM invoice_identity_claims c
             JOIN invoices i ON i.id=c.invoice_id
             LEFT JOIN vendors v ON v.id=i.vendor_id
             WHERE c.normalized_vendor=? AND c.normalized_invoice_number=?"""
    params = [vendor_key, invoice_key]
    if exclude_invoice_id is not None:
        sql += " AND c.invoice_id<>?"
        params.append(exclude_invoice_id)
    return conn.execute(sql, params).fetchone()
