"""Independent invoice checks; Gemini is never used to decide approval safety."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import os

from services.duplicate_detection import find_duplicate
from services.gemini_extractor import review_relevant_markers

TOLERANCE = Decimal("0.02")


def _decimal(value):
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _iso_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value) if value else None


def verify_invoice(invoice, conn=None, duplicate=None, today=None, tolerance=None):
    """Return persisted-ready checks, warnings and a primary workflow status."""
    today = today or date.today()
    if tolerance is None:
        try:tolerance=Decimal(os.getenv("INVOICE_ROUNDING_TOLERANCE",str(TOLERANCE)))
        except InvalidOperation:tolerance=TOLERANCE
    if not tolerance.is_finite() or tolerance < 0:tolerance=TOLERANCE
    try:confidence_threshold=float(os.getenv("EXTRACTION_CONFIDENCE_THRESHOLD","0.75"))
    except ValueError:confidence_threshold=0.75
    if not 0 <= confidence_threshold <= 1:confidence_threshold=0.75
    vendor = invoice.get("vendor") or {}
    vendor_name = vendor.get("name") if isinstance(vendor, dict) else getattr(vendor, "name", None)
    required = {"Vendor name": vendor_name, "Invoice number": invoice.get("invoice_number"),
                "Invoice date": invoice.get("invoice_date"),
                "Grand total": ((invoice.get("financial") or {}).get("grand_total") if isinstance(invoice.get("financial"), dict) else getattr(invoice.get("financial"), "grand_total", None))}
    errors, warnings, checks = [], [], []
    missing = [label for label, value in required.items() if value in (None, "")]
    if missing:
        errors.extend(f"Missing required field: {label}" for label in missing)
    checks.append({"name": "Required fields", "passed": not missing,
                   "detail": "Required fields present" if not missing else ", ".join(missing)})

    financial = invoice.get("financial") or {}
    financial = financial if isinstance(financial, dict) else financial.model_dump()
    lines = invoice.get("line_items") or []
    arithmetic_ok, line_sum = True, Decimal("0")
    line_sum_complete = True
    for index, raw_line in enumerate(lines, 1):
        line = raw_line if isinstance(raw_line, dict) else raw_line.model_dump()
        qty, price, total = (_decimal(line.get(k)) for k in ("quantity", "unit_price", "line_total"))
        calculated = None
        for label, raw, parsed in (("quantity", line.get("quantity"), qty), ("unit price", line.get("unit_price"), price), ("line total", line.get("line_total"), total)):
            if raw not in (None, "") and parsed is None:
                warnings.append(f"Line {index} has an invalid {label}"); arithmetic_ok = False
        if any(value is not None and value < 0 for value in (qty, price, total)):
            warnings.append(f"Line {index} contains a negative value"); arithmetic_ok = False
        if qty is not None and price is not None:
            calculated = (qty * price).quantize(Decimal("0.01"))
            if total is not None and abs(calculated - total) > tolerance:
                warnings.append(f"Line {index} quantity × unit price does not match line total"); arithmetic_ok = False
        contribution = total if total is not None else calculated
        if contribution is None:
            line_sum_complete = False
            warnings.append(f"Line {index} has no usable line total and lacks both quantity and unit price; its amount cannot be checked.")
            arithmetic_ok = False
        else:
            # A stated line total is enough for subtotal reconciliation even when quantity and unit price are absent.
            line_sum += contribution

    amounts = {key: _decimal(financial.get(key)) for key in ("subtotal", "tax_amount", "discount", "grand_total")}
    for key, parsed in amounts.items():
        if financial.get(key) not in (None, "") and parsed is None:
            warnings.append(f"{key.replace('_',' ').capitalize()} is not a valid amount"); arithmetic_ok = False
        if parsed is not None and parsed < 0:
            warnings.append(f"{key.replace('_',' ').capitalize()} is negative"); arithmetic_ok = False
    subtotal_value = amounts["subtotal"]
    if subtotal_value is not None and not lines:
        warnings.append(f"No line items were extracted, so subtotal {subtotal_value:.2f} cannot be reconciled to line amounts.")
        arithmetic_ok = False
    elif subtotal_value is not None and lines and not line_sum_complete:
        warnings.append(f"Subtotal {subtotal_value:.2f} could not be compared because one or more line amounts are incomplete.")
        arithmetic_ok = False
    elif subtotal_value is not None and lines:
        difference = abs(line_sum - subtotal_value)
        if difference > tolerance:
            warnings.append(f"Line-item sum {line_sum:.2f} differs from subtotal {subtotal_value:.2f} by {difference:.2f} (tolerance {tolerance:.2f}).")
            arithmetic_ok = False
    subtotal, tax, discount, grand = (amounts[k] for k in ("subtotal", "tax_amount", "discount", "grand_total"))
    if subtotal is not None and grand is not None:
        expected_grand = subtotal + (tax or Decimal("0")) - (discount or Decimal("0"))
        if abs(expected_grand - grand) > tolerance:
            warnings.append(f"Subtotal plus tax minus discount is {expected_grand:.2f}, but stated grand total is {grand:.2f} (tolerance {tolerance:.2f}).")
            arithmetic_ok = False
    if arithmetic_ok:
        financial_details = []
        if subtotal is not None and lines:
            financial_details.append(f"Line-item sum {line_sum:.2f} matches subtotal {subtotal:.2f}.")
        if subtotal is not None and grand is not None:
            calculated_grand = subtotal + (tax or Decimal("0")) - (discount or Decimal("0"))
            financial_details.append(f"Subtotal + tax - discount = {calculated_grand:.2f}; grand total = {grand:.2f}.")
        financial_detail = " ".join(financial_details) or "No arithmetic inconsistencies found in the available amounts."
    else:
        financial_detail = " ".join(warnings) or "Financial values need review."
    checks.append({"name": "Financial calculations", "passed": arithmetic_ok, "detail": financial_detail})

    dates_ok = True
    try:
        inv_date, due_date = _iso_date(invoice.get("invoice_date")), _iso_date(invoice.get("due_date"))
        if inv_date and (inv_date - today).days > 31:
            warnings.append("Invoice date is unusually far in the future"); dates_ok = False
        if due_date and inv_date and due_date < inv_date:
            warnings.append("Due date is earlier than invoice date"); dates_ok = False
    except (ValueError, TypeError):
        warnings.append("Invoice or due date is invalid"); dates_ok = False
    checks.append({"name": "Dates", "passed": dates_ok, "detail": "Dates look valid" if dates_ok else "Date needs review"})

    confidence = invoice.get("extraction_confidence")
    try: confidence = float(confidence) if confidence is not None else None
    except (ValueError, TypeError): confidence = None
    confidence_ok = confidence is not None and confidence >= confidence_threshold
    raw_missing = invoice.get("missing_fields") or []
    raw_uncertain = invoice.get("uncertain_fields") or []
    missing_metadata = review_relevant_markers(invoice, raw_missing)
    uncertain_metadata = review_relevant_markers(invoice, raw_uncertain)
    if missing_metadata:
        warnings.append("Required or calculation-relevant fields marked missing: " + ", ".join(missing_metadata) + ".")
    if uncertain_metadata:
        warnings.append("Required or calculation-relevant fields marked uncertain: " + ", ".join(uncertain_metadata) + ".")
    if not confidence_ok:
        warnings.append(
            f"Application-estimated extraction reliability {confidence if confidence is not None else 'unavailable'} "
            f"is below the approval threshold {confidence_threshold:.2f}."
        )
    detail_parts = [
        f"Application-estimated reliability {confidence if confidence is not None else 'unavailable'}; approval threshold {confidence_threshold:.2f}."
    ]
    if missing_metadata:
        detail_parts.append("Missing: " + ", ".join(missing_metadata) + ".")
    if uncertain_metadata:
        detail_parts.append("Uncertain: " + ", ".join(uncertain_metadata) + ".")
    optional_count = len(raw_missing) + len(raw_uncertain) - len(missing_metadata) - len(uncertain_metadata)
    if optional_count:
        detail_parts.append(f"{optional_count} optional-field marker(s) did not lower the score.")
    checks.append({"name": "Extraction reliability",
                   "passed": confidence_ok and not missing_metadata and not uncertain_metadata,
                   "detail": " ".join(detail_parts)})

    if duplicate is None and conn is not None:
        duplicate = find_duplicate(conn, vendor_name, invoice.get("invoice_number"), invoice.get("id"))
    duplicate = dict(duplicate) if duplicate else None
    checks.append({"name": "Duplicate check", "passed": not duplicate,
                   "detail": f"Matches invoice #{duplicate['id']}" if duplicate else "No matching invoice found"})
    status = "DUPLICATE / BLOCKED" if duplicate else ("NEEDS HUMAN REVIEW" if errors or warnings else "READY FOR APPROVAL")
    return {"status": status, "checks": checks, "errors": errors, "warnings": warnings, "duplicate": duplicate}
