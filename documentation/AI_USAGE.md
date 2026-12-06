# AI usage

AI tools assisted with drafting and revising application code, the Streamlit layout, Pydantic models, SQL schema, verification rules, tests, and assignment documentation. Code and test outcomes are recorded honestly in `VERIFICATION_LOG.md`.

At runtime, `services/gemini_extractor.py` sends the invoice PDF or image to Gemini using the configured model and asks for a constrained JSON shape. Pydantic validates the response before database insertion. The app calculates its own extraction-reliability estimate from field completeness and uncertainty metadata; Gemini is not asked for or credited with that score. Python verification independently checks amounts, dates, required fields, and duplicates.

If no API key is configured, uploaded invoices are not represented as analyzed and processing remains disabled. The five hand-authored scenarios and PDF fixtures are test-only; they are not inserted into a fresh application database. A real Gemini extraction run requires an authorized API key and has not been claimed unless its result is logged.
