# Questions and assumptions

Questions to resolve with the council:

- Which invoice file formats, languages, and scan quality levels occur in practice? This build accepts PDF, JPG, JPEG, and PNG up to 12 MB.
- Which currencies and tax conventions are supported? The app preserves the stated currency; there is no conversion.
- Is there an authoritative supplier database? No external supplier system is connected.
- How should invoice duplicates be identified? Current identity is normalized vendor name plus normalized invoice number; equal amounts alone are not duplicates.
- What extraction confidence threshold is acceptable? The initial application estimate threshold is 0.75. It is a local completeness/uncertainty heuristic, not a Gemini confidence output.
- What should happen when required information is missing? The invoice goes to human review; it cannot be approved.
- What are document privacy, residency, retention, and deletion requirements? Not specified; the demo stores original documents as SQLite BLOBs locally.
- Who may edit, approve, reject, or send invoices for review? Authentication and authorization are not included in this assignment build.
- Is there an ERP or payment service to integrate? None is integrated, and the app never initiates payment.
- Can Gemini receive council documents, and what retention terms apply? Confirm this before sending real invoices to the API.

## Assumptions

This is a local assignment/demo app, not a production council workflow. Human review is required whenever core data is missing, uncertain, confidence is low, arithmetic is inconsistent, a date is suspicious, or an identity duplicates an existing invoice. Monetary comparisons use Decimal and a 0.02 tolerance. SQLite is the required simple database; its local file is not durable storage on Streamlit Community Cloud.
