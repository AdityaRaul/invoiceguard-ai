"""Gemini multimodal invoice extraction with strict Pydantic output validation."""
import json
import os
from io import BytesIO
import re

from pydantic import ValidationError

from models.invoice_schema import InvoiceExtraction

DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_UPLOAD_BYTES = 12 * 1024 * 1024
SUPPORTED_MIME_TYPES = {"application/pdf", "image/jpeg", "image/png"}

EXTRACTION_PROMPT = """Read every page of this supplier invoice. Invoice layouts and supplier names vary;
use the labels and table structure visible in this document rather than assuming a template.
Extract only information visibly present. Never guess, calculate, or invent values.
Capture every charge row once. If a row shows an amount but no separate quantity or unit price,
put the printed amount in line_total and use null for the unavailable quantity or unit price.
For tax, preserve the printed invoice tax amount and a line tax percentage only when it is
clearly shown for that line. Do not confuse taxable amount with subtotal or grand total.
Use null for unavailable values, [] only when no line items are present, and list missing
and uncertain fields. Keep currency and numeric values as printed. Dates must use ISO YYYY-MM-DD.
Return a JSON object with this shape:
{"vendor":{"name":null,"address":null,"email":null,"tax_id":null},
"invoice_number":null,"invoice_date":null,"due_date":null,"purchase_order":null,
"currency":null,"line_items":[{"description":null,"quantity":null,"unit_price":null,
"tax_percentage":null,"line_total":null}],"financial":{"subtotal":null,"tax_amount":null,
"discount":null,"grand_total":null},"payment_terms":null,"bank_details":null,
"missing_fields":[],"uncertain_fields":[]}.
Do not combine multiple invoices in one file; if more than one invoice is present, mark the
relevant fields uncertain so a clerk can separate and review them. Do not calculate or correct
values. The application independently checks arithmetic.
Do not provide a confidence score; the application will estimate extraction reliability
from required-field completeness and uncertainty indicators."""


def estimate_confidence(invoice):
    """Application heuristic, not a Gemini-provided confidence score."""
    required = [invoice.vendor.name, invoice.invoice_number, invoice.invoice_date,
                invoice.financial.grand_total]
    completeness = sum(value not in (None, "") for value in required) / len(required)
    score = 0.8 * completeness + (0.2 if invoice.line_items else 0.0)
    missing = review_relevant_markers(invoice, invoice.missing_fields)
    uncertain = review_relevant_markers(invoice, invoice.uncertain_fields)
    score -= min(0.5, 0.15 * len(missing) + 0.12 * len(uncertain))
    return round(max(0.0, min(1.0, score)), 2)


def _metadata_marker_is_optional(marker):
    """Return whether a missing/uncertain marker is for a non-blocking field."""
    key = re.sub(r"\s+", "_", str(marker or "").strip().casefold())
    aliases = {
        "vendor_name": "vendor.name", "vendor_address": "vendor.address",
        "vendor_email": "vendor.email", "vendor_tax_id": "vendor.tax_id",
        "invoice_number": "invoice_number", "invoice_date": "invoice_date",
        "due_date": "due_date", "grand_total": "financial.grand_total",
        "discount": "financial.discount", "purchase_order": "purchase_order",
        "payment_terms": "payment_terms", "bank_details": "bank_details",
        "currency": "currency",
    }
    key = aliases.get(key, key)
    optional = {
        "vendor.address", "vendor.email", "vendor.tax_id", "due_date",
        "purchase_order", "payment_terms", "bank_details", "currency",
        "financial.discount",
    }
    if key in optional:
        return True
    # These per-line fields can be absent when the invoice gives a line total;
    # verification separately checks whether each line's amount is usable.
    if re.fullmatch(r"line_items(?:\[\d+\])?\.(?:quantity|unit_price|tax_percentage|line_total)", key):
        return True
    return False


def review_relevant_markers(invoice, markers):
    """Keep markers that affect required fields, line descriptions, or calculations."""
    del invoice  # Kept in the interface so line-amount rules can evolve with the schema.
    return [marker for marker in (markers or []) if not _metadata_marker_is_optional(marker)]


def _strip_json(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    return text.strip()


def parse_extraction_response(text):
    """Decode and validate a model response independently of the network client."""
    try:
        payload=json.loads(_strip_json(text))
    except (TypeError,ValueError,json.JSONDecodeError) as exc:
        raise RuntimeError("Gemini returned invalid JSON. Try a clearer invoice or review the document manually.") from exc
    try:
        result=InvoiceExtraction.model_validate(payload)
    except ValidationError as exc:
        raise RuntimeError(f"Gemini output did not match the invoice schema: {exc}") from exc
    result.extraction_confidence=estimate_confidence(result)
    return result


def extract_invoice(file_data, mime_type, api_key, filename="invoice", model=None):
    if len(file_data) > MAX_UPLOAD_BYTES:
        raise ValueError("File exceeds the 12 MB limit")
    if mime_type not in SUPPORTED_MIME_TYPES:
        raise ValueError("Supported formats are PDF, JPG, JPEG and PNG")
    if not api_key:
        raise RuntimeError("Gemini is not configured. Add GEMINI_API_KEY to .env or Streamlit secrets. Use a supplied sample scenario to explore demo mode.")
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise RuntimeError("Install the google-genai dependency to enable Gemini extraction") from exc

    model = model or os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
    # Retry transient Gemini overload and deadline responses once. A client timeout
    # cannot extend Google's server deadline, but a retry can succeed on a healthy
    # backend.
    retry_options = types.HttpRetryOptions(
        attempts=2,
        initialDelay=1.0,
        maxDelay=3.0,
        expBase=2.0,
        jitter=0.2,
        httpStatusCodes=[429, 500, 502, 503, 504],
    )
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=120_000, retryOptions=retry_options),
    )
    uploaded = None
    try:
        if mime_type == "application/pdf":
            uploaded = client.files.upload(file=BytesIO(file_data), config=types.UploadFileConfig(mime_type=mime_type, display_name=filename))
            contents = [EXTRACTION_PROMPT, uploaded]
        else:
            contents = [EXTRACTION_PROMPT, types.Part.from_bytes(data=file_data, mime_type=mime_type)]
        response = client.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0),
        )
        result=parse_extraction_response(response.text)
        return result, f"Gemini · {model}"
    except RuntimeError:
        raise
    except Exception as exc:
        if "DEADLINE_EXCEEDED" in str(exc) or "504" in str(exc):
            raise RuntimeError(
                "Gemini took too long to process this invoice (504 timeout). "
                "Your upload is still available; wait a little and click Process invoice again. "
                "If it keeps timing out, try a smaller or clearer PDF, or change GEMINI_MODEL in .env."
            ) from exc
        raise RuntimeError(f"Gemini extraction failed: {exc}") from exc
    finally:
        if uploaded is not None:
            try: client.files.delete(name=uploaded.name)
            except Exception: pass
