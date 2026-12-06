"""Test-only invoice fixtures. Nothing here is loaded by the running app."""
from pathlib import Path

from database.db import insert_invoice
from models.invoice_schema import InvoiceExtraction

SAMPLE_DIR=Path(__file__).resolve().parents[1]/"sample_invoices"


def load_sample_invoices(db_path):
    records=[
        ("01-clean-invoice.pdf",InvoiceExtraction.model_validate({
            "vendor":{"name":"Northstar Office Supplies","address":"14 River Road, Riverton","email":"billing@northstar.example"},
            "invoice_number":"INV-4401","invoice_date":"2025-02-01","due_date":"2025-03-01","currency":"USD",
            "line_items":[{"description":"Office chair","quantity":"2","unit_price":"50.00","line_total":"100.00"}],
            "financial":{"subtotal":"100.00","tax_amount":"10.00","discount":"0.00","grand_total":"110.00"},
            "extraction_confidence":0.98})),
        ("02-duplicate-invoice.pdf",InvoiceExtraction.model_validate({
            "vendor":{"name":"Northstar Office Supplies"},"invoice_number":"INV-4401","invoice_date":"2025-02-01","currency":"USD",
            "line_items":[{"description":"Office chair","quantity":"2","unit_price":"50.00","line_total":"100.00"}],
            "financial":{"subtotal":"100.00","tax_amount":"10.00","grand_total":"110.00"},"extraction_confidence":0.98})),
        ("03-missing-information.pdf",InvoiceExtraction.model_validate({
            "vendor":{"name":"Acme Paper Co"},"invoice_date":"2025-03-10","currency":"USD",
            "financial":{"grand_total":"100.00"},"missing_fields":["invoice_number","line items"],
            "uncertain_fields":["invoice number absent from fixture"],"extraction_confidence":0.35})),
        ("04-incorrect-total.pdf",InvoiceExtraction.model_validate({
            "vendor":{"name":"Brighton Maintenance"},"invoice_number":"BM-902","invoice_date":"2025-01-16","currency":"USD",
            "line_items":[{"description":"Repair service","quantity":"2","unit_price":"80.00","line_total":"160.00"}],
            "financial":{"subtotal":"160.00","tax_amount":"16.00","grand_total":"150.00"},"extraction_confidence":0.98})),
        ("05-messy-scan.pdf",InvoiceExtraction.model_validate({
            "vendor":{"name":"Riverton Stationery"},"invoice_number":"RS-82B","invoice_date":"2025-03-14","currency":"USD",
            "financial":{"subtotal":"50.00","grand_total":"50.00"},"uncertain_fields":["line items and scan text need manual confirmation"],
            "extraction_confidence":0.4})),
    ]
    outcomes=[]
    for filename,invoice in records:
        document=(SAMPLE_DIR/filename).read_bytes()
        invoice_id,result=insert_invoice(invoice,filename,"application/pdf","SAMPLE DATA — test fixture",db_path,document)
        outcomes.append((filename,invoice_id,result["status"]))
    return outcomes
