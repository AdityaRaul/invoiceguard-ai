# Demo recording outline (3–5 minutes)

The app has not been deployed and no recording is included yet. Use this outline to create the assignment demo after configuring a Gemini API key.

1. **0:00–0:30 — Problem and safeguards.** Introduce InvoiceGuard AI. Explain that AI extracts invoice fields, independent Python checks flag issues, and the app never sends payments.
2. **0:30–1:15 — Upload.** Open **Upload Invoice**, select `sample_invoices/01-clean-invoice.pdf`, show the preview, and click **Process invoice**. Explain that these sample PDFs contain fictional supplier data. Wait for Gemini to return; do not present fixture test records as AI results.
3. **1:15–2:15 — Inspect and correct.** Open the invoice details. Compare vendor, invoice number, dates, line items, and totals with the visible PDF. Show the independent verification checks and save a correction if appropriate.
4. **2:15–3:00 — Human review.** Upload `sample_invoices/04-incorrect-total.pdf` or `05-messy-scan.pdf`, process it, and show why the app routes it for review. Explain the limits of AI extraction and the confidence estimate.
5. **3:00–3:40 — Duplicate control and audit.** Upload `02-duplicate-invoice.pdf` after `01-clean-invoice.pdf` in the same database. Show the duplicate block, review queue, and verification history.
6. **3:40–4:00 — Limits and close.** State that the demo uses local SQLite, has no authentication or payment integration, and requires council approval of privacy, retention, roles, and supplier identity rules before production.

If Gemini times out or credentials are unavailable during recording, stop and label that portion as a UI walkthrough; do not claim that extraction succeeded. The test-only fixture results in `VERIFICATION_LOG.md` are not live Gemini results.
