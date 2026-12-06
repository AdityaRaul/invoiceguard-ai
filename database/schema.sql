PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS vendors (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  vendor_name TEXT NOT NULL,
  normalized_name TEXT NOT NULL UNIQUE,
  vendor_address TEXT,
  vendor_email TEXT,
  vendor_tax_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invoices (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  vendor_id INTEGER REFERENCES vendors(id),
  source_filename TEXT NOT NULL,
  mime_type TEXT NOT NULL,
  document_data BLOB,
  invoice_number TEXT,
  normalized_invoice_number TEXT NOT NULL DEFAULT '',
  invoice_date TEXT,
  due_date TEXT,
  purchase_order TEXT,
  currency TEXT,
  subtotal TEXT,
  tax_amount TEXT,
  discount TEXT,
  grand_total TEXT,
  payment_terms TEXT,
  bank_details TEXT,
  extraction_confidence REAL,
  field_confidence_json TEXT NOT NULL DEFAULT '{}',
  missing_fields_json TEXT NOT NULL DEFAULT '[]',
  uncertain_fields_json TEXT NOT NULL DEFAULT '[]',
  extraction_mode TEXT NOT NULL,
  status TEXT NOT NULL,
  duplicate_of INTEGER REFERENCES invoices(id),
  processed_at TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_invoices_status ON invoices(status);
CREATE INDEX IF NOT EXISTS idx_invoices_dates ON invoices(invoice_date, due_date);
CREATE INDEX IF NOT EXISTS idx_invoices_number ON invoices(normalized_invoice_number);

CREATE TABLE IF NOT EXISTS invoice_line_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
  description TEXT,
  quantity TEXT,
  unit_price TEXT,
  tax_percentage TEXT,
  line_total TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_line_items_invoice ON invoice_line_items(invoice_id);

CREATE TABLE IF NOT EXISTS invoice_identity_claims (
  normalized_vendor TEXT NOT NULL,
  normalized_invoice_number TEXT NOT NULL,
  invoice_id INTEGER NOT NULL UNIQUE REFERENCES invoices(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  PRIMARY KEY (normalized_vendor, normalized_invoice_number)
);

CREATE TABLE IF NOT EXISTS verification_results (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
  status TEXT NOT NULL,
  checks_json TEXT NOT NULL,
  errors_json TEXT NOT NULL,
  warnings_json TEXT NOT NULL,
  duplicate_of INTEGER REFERENCES invoices(id),
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_verification_invoice_time ON verification_results(invoice_id, created_at);

CREATE TABLE IF NOT EXISTS review_decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
  decision TEXT NOT NULL,
  reason TEXT,
  reviewer TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_decisions_invoice ON review_decisions(invoice_id, created_at);
