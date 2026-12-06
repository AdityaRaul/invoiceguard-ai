import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from pydantic import ValidationError

from models.invoice_schema import InvoiceExtraction
from services.duplicate_detection import normalize_identity
from services.verification import verify_invoice
from services.gemini_extractor import estimate_confidence, extract_invoice, parse_extraction_response


def clean_invoice():
    return InvoiceExtraction.model_validate({
        "vendor":{"name":"Northstar Office Supplies"},"invoice_number":"INV-4401",
        "invoice_date":"2025-02-01","due_date":"2025-03-01","currency":"USD",
        "line_items":[{"description":"Office chair","quantity":"2","unit_price":"50.00","line_total":"100.00"}],
        "financial":{"subtotal":"100.00","tax_amount":"10.00","discount":"0.00","grand_total":"110.00"},
        "extraction_confidence":0.98})


def template_invoice():
    return InvoiceExtraction.model_validate({
        "vendor":{"name":"Company Name"},"invoice_number":"[123456]",
        "invoice_date":"2019-12-09","due_date":"2020-01-08","currency":"USD",
        "line_items":[
            {"description":"[Service Fee]","line_total":"230.00"},
            {"description":"[Labor: 5 hours at $75/hr]","line_total":"375.00"},
            {"description":"[Parts]","line_total":"345.00"},
        ],
        "financial":{"subtotal":"950.00","tax_amount":"21.56","grand_total":"971.56"},
        "missing_fields":[
            "vendor.email","vendor.tax_id","purchase_order","bank_details",
            "line_items[0].quantity","line_items[0].unit_price","line_items[0].tax_percentage",
            "line_items[1].quantity","line_items[1].unit_price","line_items[1].tax_percentage",
            "line_items[2].quantity","line_items[2].unit_price","line_items[2].tax_percentage",
            "financial.discount",
        ],
        "uncertain_fields":["vendor.name","vendor.address","invoice_number"],
        "extraction_confidence":0.5,
    })


class PydanticAndVerificationTests(unittest.TestCase):
    def test_clean_invoice_is_ready(self):
        result=verify_invoice(clean_invoice().model_dump(mode="json"),today=date(2025,2,2))
        self.assertEqual(result["status"],"READY FOR APPROVAL")

    def test_missing_required_field_needs_review(self):
        invoice=clean_invoice().model_dump(mode="json");invoice["invoice_number"]=None
        self.assertEqual(verify_invoice(invoice)["status"],"NEEDS HUMAN REVIEW")

    def test_total_discrepancy_needs_review(self):
        invoice=clean_invoice().model_dump(mode="json");invoice["financial"]["grand_total"]="99.00"
        self.assertIn("Subtotal plus tax", " ".join(verify_invoice(invoice)["warnings"]))

    def test_template_invoice_stated_line_totals_reconcile_without_quantity_or_price(self):
        invoice=template_invoice()
        calculated_tax=(Decimal("345") * Decimal("6.25") / Decimal("100")).quantize(Decimal("0.01"))
        self.assertEqual(calculated_tax,Decimal("21.56"))
        score=estimate_confidence(invoice)
        self.assertEqual(score,0.76)
        invoice.extraction_confidence=score
        result=verify_invoice(invoice.model_dump(mode="json"),today=date(2019,12,10))
        financial=next(check for check in result["checks"] if check["name"]=="Financial calculations")
        reliability=next(check for check in result["checks"] if check["name"]=="Extraction reliability")
        self.assertTrue(financial["passed"])
        self.assertIn("Line-item sum 950.00 matches subtotal 950.00",financial["detail"])
        self.assertIn("Subtotal + tax - discount = 971.56",financial["detail"])
        self.assertFalse(reliability["passed"])
        self.assertIn("Uncertain: vendor.name, invoice_number",reliability["detail"])
        self.assertIn("15 optional-field marker(s) did not lower the score",reliability["detail"])
        self.assertEqual(result["status"],"NEEDS HUMAN REVIEW")

    def test_missing_line_items_are_not_skipped_in_subtotal_check(self):
        invoice=clean_invoice().model_dump(mode="json");invoice["line_items"]=[]
        result=verify_invoice(invoice)
        financial=next(check for check in result["checks"] if check["name"]=="Financial calculations")
        self.assertFalse(financial["passed"])
        self.assertIn("No line items were extracted",financial["detail"])

    def test_line_without_total_or_quantity_and_price_is_not_ignored(self):
        invoice=clean_invoice().model_dump(mode="json")
        invoice["line_items"]=[{"description":"Service"}]
        result=verify_invoice(invoice)
        financial=next(check for check in result["checks"] if check["name"]=="Financial calculations")
        self.assertFalse(financial["passed"])
        self.assertIn("no usable line total",financial["detail"])

    def test_optional_missing_fields_do_not_reduce_estimated_reliability(self):
        baseline=clean_invoice()
        optional=clean_invoice()
        optional.missing_fields=["vendor.email","vendor.tax_id","purchase_order","financial.discount"]
        optional.uncertain_fields=["vendor.address"]
        self.assertEqual(estimate_confidence(optional),estimate_confidence(baseline))

    def test_duplicate_blocks(self):
        result=verify_invoice(clean_invoice().model_dump(mode="json"),duplicate={"id":22,"invoice_number":"INV-4401"})
        self.assertEqual(result["status"],"DUPLICATE / BLOCKED")
        self.assertEqual(result["duplicate"]["id"],22)

    def test_normalization_ignores_case_spacing_punctuation(self):
        self.assertEqual(normalize_identity(" North-Star / Office, Inc. "),"northstarofficeinc")
        self.assertEqual(normalize_identity("INV- 44/01"),"inv4401")

    def test_invalid_confidence_rejected_by_schema(self):
        with self.assertRaises(ValidationError):InvoiceExtraction(extraction_confidence=1.3)

    def test_invalid_date_rejected_by_schema(self):
        with self.assertRaises(ValidationError):InvoiceExtraction(invoice_date="not-a-date")

    def test_non_finite_money_rejected(self):
        with self.assertRaises(ValidationError):InvoiceExtraction(financial={"grand_total":"NaN"})

    def test_gemini_missing_key_is_a_clear_error(self):
        with patch.dict("os.environ",{"GEMINI_API_KEY":""}):
            with self.assertRaisesRegex(RuntimeError,"Gemini is not configured"):
                extract_invoice(b"sample","application/pdf","")

    def test_unsupported_document_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"Supported formats"):
            extract_invoice(b"x","text/plain","key")

    def test_malformed_gemini_json_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError,"invalid JSON"):
            parse_extraction_response("not json")

    def test_gemini_response_is_pydantic_validated(self):
        with self.assertRaisesRegex(RuntimeError,"invoice schema"):
            parse_extraction_response('{"invoice_date":"not-a-date"}')

    def test_future_and_due_date_rules(self):
        invoice=clean_invoice().model_dump(mode="json");invoice["due_date"]="2025-01-01"
        result=verify_invoice(invoice,today=date(2025,2,2))
        self.assertTrue(any("Due date" in warning for warning in result["warnings"]))
        invoice["invoice_date"]="2027-01-01";invoice["due_date"]="2027-02-01"
        self.assertTrue(any("future" in warning for warning in verify_invoice(invoice,today=date(2025,2,2))["warnings"]))


if __name__=="__main__":unittest.main()
