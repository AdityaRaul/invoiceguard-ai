# Verification log

## Automated checks

Executed 2026-12-06 with Python 3.12 and the repository virtual environment: **25 tests passed** using `python -m unittest discover -s tests -v`. The tests cover Pydantic validation, malformed Gemini responses, required fields, Decimal arithmetic, date checks, normalization, identity duplicates, SQLite persistence and default-path handling, review queue/history, editing, and approval/rejection rules.

Python compilation completed for all project `.py` files. Streamlit `AppTest` rendered the dashboard and navigated Upload Invoice, All Invoices, Review Queue, Verification History, Settings, Invoice details, and Dashboard with no app exceptions. A live local Streamlit server returned HTTP 200 for both `/` and `/_stcore/health`. A new temporary database displayed zero invoices and zero totals, contained no sample-loader buttons, and its upload action navigated correctly.

After the user's request to start clean, the local database was cleared of the five labelled fixture records and the prior uploaded PwC test invoice (including its stored PDF bytes). A final check confirmed zero invoices and zero stored documents. Sample PDFs remain in the repository for assignment testing, but the app does not load them.

A follow-up interaction regression test changed the sidebar selection to Invoice details, rendered the PDF preview, clicked **Recalculate saved line totals**, clicked **Approve invoice**, confirmed the persisted status became `APPROVED`, and changed the sidebar to Review Queue. All actions completed without app exceptions. The regression was caused by syncing the sidebar radio state before applying the user's new selection; a Streamlit `on_change` callback now applies it before rerun.

The five supplied fixture scenarios were inserted into a temporary SQLite database and checked through the same invoice persistence and verification functions used by the app:

| Fixture | Expected | Actual fixture values / checks | Final status |
|---|---|---|---|
| `01-clean-invoice.pdf` | Ready for approval | Northstar Office Supplies · INV-4401 · 2025-02-01 · subtotal 100.00 · tax 10.00 · total 110.00; required, arithmetic, dates, confidence checks passed | READY FOR APPROVAL |
| `02-duplicate-invoice.pdf` | Duplicate / blocked | Northstar Office Supplies · INV-4401 · total 110.00; identity claim matched invoice #1. This is a labelled sample fixture, not a Gemini extraction. | DUPLICATE / BLOCKED |
| `03-missing-information.pdf` | Needs human review | Acme Paper Co · invoice number absent · total 100.00; required-field check failed | NEEDS HUMAN REVIEW |
| `04-incorrect-total.pdf` | Needs human review | Brighton Maintenance · BM-902 · subtotal 160.00 + tax 16.00 vs total 150.00; arithmetic check failed | NEEDS HUMAN REVIEW |
| `05-messy-scan.pdf` | Needs human review | Riverton Stationery sample values are explicitly uncertain; confidence 0.40. No OCR or AI result is claimed. | NEEDS HUMAN REVIEW |

The fixture records are hand-authored test-only data saved with the actual corresponding PDFs; the running app no longer inserts or displays preloaded scenarios. They do not count as actual Gemini extraction results. The duplicate test was exercised in SQLite. A missing-key error and unsupported MIME rejection were tested.

The user supplied screenshots from a local run showing one successful Gemini extraction of `01-clean-invoice.pdf` (Northstar Office Supplies, invoice `INV-4401`, total USD 110.00) and one earlier Gemini 504 timeout. The successful result was still marked **NEEDS HUMAN REVIEW** because the app's estimated extraction reliability was 0.5, below the configured 0.75 threshold. This is useful manual evidence, but the API call was not reproducibly rerun in this verification session; further real-document and latency testing is needed.

## Latest regression verification (2026-12-06)

After correcting the invoice detail form and review-queue navigation, reran the 25-test unittest suite; all 25 passed. Python compilation of the app, services, models, database code, and tests also passed.

Streamlit `AppTest` interactions against temporary SQLite databases confirmed:

- Saving an invoice whose optional line-item `tax_percentage` is blank stores it as `null`; no validation error or app exception occurred.
- Clicking **Open review queue** for an invoice already in `NEEDS HUMAN REVIEW` navigates to the queue, shows the “already in the review queue” confirmation, and raises no app exception.
- Clicking the dashboard **Open review queue** quick action navigates to a populated queue; clicking **Review invoice** opens that invoice's details. Both transitions completed with no app exceptions. Dashboard navigation used to be overwritten by the sidebar's prior selection; all page-changing buttons now sync both states through callbacks.
- A PDF-backed invoice renders as a 3× PyMuPDF page image in the normal and full-width preview modes without a Streamlit app exception. A sample page rendered at 1836 × 2376 pixels and was visually inspected; vector text is crisp at that resolution. Multi-page PDFs have a page selector, and the original file remains downloadable. Raster scans are still limited by the quality of the uploaded scan.
- The always-visible horizontal application navigation opens Review Queue and invoice details even if the blue sidebar is collapsed.
- Navigation now uses the native expanded Streamlit sidebar with navy styling and a full-width main workspace; Streamlit `AppTest` confirmed the dashboard and populated review queue render without exceptions and that the queue links to all three current review records.
- Rejection is disabled until a reason is entered. With a reason, the UI saves `REJECTED`, records the decision in history, displays a confirmation, and raises no app exception.
- Against the current local database, selecting Review Queue displayed both queued records (one `NEEDS HUMAN REVIEW`, one `DUPLICATE / BLOCKED`) with two **Review invoice** buttons and no app exceptions.

These UI checks do not make a live Gemini API call. The user-provided screenshots record a live upload attempt and a successful extraction, but that result was not reproduced during this verification session.

## UI redesign verification (2026-12-06)

The full 25-test suite and Python compilation passed after the SaaS layout update. `Streamlit AppTest` rendered Dashboard, Upload Invoice, All Invoices, Review Queue, Verification History, Settings, and Invoice Details with no app exceptions against five fixture records in an isolated temporary SQLite database. The upload view exposed the file uploader; searching All Invoices for "Acme" returned one row; Review Queue showed four items; Verification History showed five entries.

An invoice detail UI interaction saved corrections while preserving its missing-field metadata, then rejected the invoice with a supplied reason. The record changed to `REJECTED`, displayed the confirmation, and raised no app exception. The existing workspace database was read before and after the redesign; its three invoice records (IDs 7, 8, and 9) remained present. The review queue now includes the stored `duplicate_of` value and processed timestamp, fixing the previous `Duplicate of invoice #None` display.

These are automated UI and database checks; browser screenshots at 1366, 1440, and 1920 pixel widths were not captured in this environment. Gemini was not called during this verification.

## Known integration gaps

- The successful Gemini extraction is based on a user-provided screenshot; repeated API latency, different invoice layouts, and failure recovery still need testing.
- Streamlit UI smoke tests and the user's browser screenshots cover rendering and upload, but broader hands-on review across browsers and real council documents remains outstanding.
- Community Cloud deployment has not been attempted.

## Financial and extraction reliability regression (2026-12-06)

Inspected the saved invoice record `excel-invoice-template.png` without modifying it. The stored extracted line totals were 230.00, 375.00, and 345.00; `quantity` and `unit_price` were null for all three lines. Stored totals were subtotal 950.00, tax 21.56, and grand total 971.56.

The line-item bug was an indentation error in `services/verification.py`: line totals were added to `line_sum` only inside the branch requiring both quantity and unit price. With those fields missing, the sum stayed 0.00 and was compared to the valid subtotal of 950.00. Verification now uses a stated line total when available, otherwise derives a line amount only when both quantity and unit price are present. If there are no line items or a line amount cannot be established, the check fails with an explicit reason instead of skipping the subtotal comparison. It continues to use `Decimal` and does not change extracted monetary values.

The 0.50 application estimate came from `services/gemini_extractor.py:estimate_confidence`. All four required fields were populated and line items were present, giving a base score of 1.00. The estimator then counted 14 optional missing-field markers and three uncertainty markers (including optional vendor address); its 0.50 maximum deduction produced 0.50. The estimator now excludes recognized optional markers. The two uncertain required fields, `vendor.name` and `invoice_number`, still reduce the estimate to 0.76; the configured 0.75 threshold is unchanged. The invoice remains in human review because those required fields are explicitly marked uncertain. Editing or rerunning verification recalculates this deterministic application heuristic; it does not invent a Gemini confidence value or alter extracted invoice fields.

Read-only recalculation of the saved values produced:

- Financial calculations: **PASS** — line-item sum 950.00 matches subtotal 950.00; subtotal plus tax minus discount is 971.56, matching the stated grand total.
- Extraction reliability: **REVIEW** — application estimate 0.76 against threshold 0.75, but vendor name and invoice number are marked uncertain. Fifteen optional-field markers do not lower the score.
- Overall status: **NEEDS HUMAN REVIEW**, appropriately, because the supplier name and invoice number in this template are placeholders/uncertain.

The arithmetic `345 × 6.25% = 21.5625`, rounded to 21.56, is covered in the regression test. The current extraction schema does not store a separate taxable base or invoice-level tax rate; the application verifies line subtotals and subtotal + tax - discount = grand total, but does not independently reconstruct that rate calculation from the document.

Added regression coverage for the stated line totals with missing quantities/prices, absent or unusable line items, optional-field scoring, recalculation of the estimate on save, and preservation of invoice amounts. The full suite now passes **30 tests**, and Python compilation passes. The existing database record was only read for this investigation; use **Run verification again** on that invoice to persist the updated calculation and estimate.

The extraction prompt was also clarified to handle all pages and varying supplier layouts, preserve printed line totals when quantity/unit price are absent, avoid combining multiple invoices, and mark unclear data for review. A Streamlit AppTest using a temporary copy of the saved invoice and its valid source image clicked **Run verification again**: the score updated from 0.50 to 0.76, the financial check passed, the overall invoice remained in human review, and no app exceptions occurred. This confirms the UI flow without modifying the user's local database or making another Gemini API call. It does not guarantee accurate extraction for every real-world layout; broader live tests with council-authorized documents remain necessary.
