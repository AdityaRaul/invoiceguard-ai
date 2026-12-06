# The Invoice That Almost Got Paid: Aditya Raul

## The problem, in my words

Accounts teams retype supplier invoice details by hand, so missing information, arithmetic errors, and duplicate invoices can slip through. InvoiceGuard AI lets a clerk upload an invoice, review AI-extracted fields beside the original document, and see independent checks before making a decision. It records approval, rejection, and human-review decisions; it does not initiate payments.

## Questions I asked (and the answers), and questions I'd still ask

I did not receive answers from the council, so the current build uses the assumptions below. Before using it with real council data, I would ask:

- Which file formats, languages, and scan quality levels must be supported? **Current answer/assumption:** PDF, JPG, JPEG, and PNG, up to 12 MB; English-language invoices are assumed.
- Which currencies and tax conventions are used? **Current answer/assumption:** preserve the invoice's stated currency; no currency conversion or council-specific tax rules are applied.
- Is there an authoritative supplier directory? **Current answer/assumption:** none is connected.
- What makes two invoices duplicates? **Current answer/assumption:** normalized vendor name plus normalized invoice number. Matching amounts alone do not count as a duplicate.
- What extraction reliability threshold is acceptable? **Current answer/assumption:** 0.75, using an application heuristic based on completeness and uncertainty; this is not a Gemini confidence score.
- What are the document privacy, data residency, and retention requirements? **Current answer/assumption:** not specified; this demo stores source documents in a local SQLite database and sends documents to Gemini when extraction is run.
- Who may edit, approve, reject, or review invoices? **Current answer/assumption:** a single local clerk; authentication and role permissions are not implemented.
- Which ERP or payment system should be integrated? **Current answer/assumption:** none for this demo; the app never initiates payment.
- Is Gemini an approved processor for council invoices, and what retention terms apply? **Current answer:** must be confirmed before sending real invoices.

More detail is in [Questions and Assumptions](documentation/QUESTIONS_AND_ASSUMPTIONS.md).

## Assumptions I made

- One invoice is processed per uploaded document.
- Extracted dates use ISO `YYYY-MM-DD` format. Financial arithmetic uses Python `Decimal` with a 0.02 tolerance.
- An invoice with missing required fields, inconsistent calculations, suspicious dates, uncertain or low-reliability extraction, or a duplicate identity needs human review or remains blocked.
- The reliability value shown is an application estimate from field completeness, line-item presence, and missing/uncertain markers. Gemini does not provide this score.
- The extraction prompt is layout-agnostic and asks Gemini to read every page, but no model can guarantee perfect extraction from every supplier format or poor scan. Clerks must compare results with the original; uncertain values stay in human review.
- The sample invoices contain fictional, hand-authored fixture values. They are test inputs, not claims of successful AI extraction.
- This is a local assignment/demo app. SQLite is used for simplicity; a local SQLite file on free hosted instances may be ephemeral.

## What I built and how to run it

The app is built with Streamlit, Google's `google-genai` SDK, Pydantic, PyMuPDF, Python `Decimal`, and SQLite. Gemini extracts a structured JSON representation; Pydantic validates its shape; Python independently checks required fields, totals, dates, and duplicates. The original invoice bytes and the clerk's decisions are saved with the invoice record.

### Setup

Requirements: Python 3.10 or newer and a Gemini API key for live extraction.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Add `GEMINI_API_KEY=your-key` to `.env`. Optionally set `GEMINI_MODEL` to a supported model. Do not commit `.env` or share the key.

Start the app from the repository root:

```powershell
streamlit run streamlit_app.py
```

Streamlit should open the app in your default browser automatically. If it does not, use the local URL printed in the terminal, usually `http://localhost:8501`.

Without an API key, invoice processing is disabled; the app does not substitute demo values. The database is `invoiceguard.db` by default. Set `INVOICEGUARD_DB_PATH` to use a different database file. The app does not preload sample invoices.

### Main workflow

1. Select **Upload Invoice**, choose a PDF or image, inspect its preview, and click **Process invoice**.
2. Review the extracted fields beside the original. Correct anything that is wrong or uncertain, then save and rerun verification.
3. Use the Dashboard, All Invoices, Review Queue, and Verification History to find and inspect records.
4. Approve only when verification allows it. Rejection requires a reason. **Delete** removes the selected invoice and its stored document after confirmation, allowing it to be uploaded again.

## How I checked it works

Run the automated checks from the project root:

```powershell
python -m unittest discover -s tests -v
```

The latest documented run passed 30 tests. The checks cover schema validation, malformed model output, required fields, decimal arithmetic, date checks, duplicate normalization, SQLite persistence, editing, review history, and approval/rejection rules. Streamlit AppTest also exercised page navigation and key invoice workflows. See the [Verification Log](documentation/VERIFICATION_LOG.md) for the detailed evidence and limitations.

The five PDF fixture scenarios are:

| Fixture | Scenario | Expected verification outcome |
| --- | --- | --- |
| `01-clean-invoice.pdf` | Complete invoice with consistent totals | Ready for approval in fixture checks |
| `02-duplicate-invoice.pdf` | Same vendor and invoice number as the clean fixture | Duplicate / blocked |
| `03-missing-information.pdf` | Missing invoice number | Needs human review |
| `04-incorrect-total.pdf` | Invoice total does not match subtotal plus tax | Needs human review |
| `05-messy-scan.pdf` | Low-reliability/uncertain fixture values | Needs human review |

These outcomes use labelled, hand-authored fixture values through the verification and database code. They are **not** five live Gemini extraction results. A user-provided screenshot documents one successful Gemini extraction attempt and another timeout; the live call was not reproduced during the documented test run.

## How I used AI tools

AI tools assisted with drafting and revising application code, UI, data models, validation rules, tests, and documentation. I reviewed the resulting code and ran the checks described above. At runtime, Gemini is called only when a key is configured and the clerk processes a document. Fixture values are restricted to test scenarios.

I did not track the AI-assisted time accurately, so I cannot give a reliable hour estimate.

## What I'd do next with more time

- Confirm the council's invoice, tax, supplier identity, privacy, residency, and retention rules, then test against representative documents with authorization.
- Add authentication, role-based permissions, and a stronger immutable audit trail.
- Improve extraction monitoring, timeout handling, and document-quality feedback.
- Move production documents and records to approved persistent storage, then integrate with the council's ERP only after requirements are confirmed.
- Deploy a demo and record a 3-5 minute walkthrough.

## Demo: 3-5 minute video link not available yet

There is no live demo link or recording yet. The app has not been deployed. See the [demo recording outline](documentation/DEMO_SCRIPT.md) for a suggested walkthrough. The README setup steps run the app locally. Streamlit Community Cloud may discard a local SQLite database on restart or redeployment, so that setup is for demonstration only, not council operations.
