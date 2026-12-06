import tempfile
import unittest
from pathlib import Path
from decimal import Decimal
from unittest.mock import patch

from database import db
from tests.test_verification import clean_invoice


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/"test.db";db.initialize_database(self.path)

    def tearDown(self):self.temp.cleanup()

    def test_insert_statistics_history_and_review_queue(self):
        invoice=clean_invoice();invoice.extraction_confidence=0.4;invoice.uncertain_fields=["low quality"]
        invoice_id,result=db.insert_invoice(invoice,"test.pdf","application/pdf","TEST",self.path,b"doc")
        self.assertEqual(result["status"],"NEEDS HUMAN REVIEW")
        saved=db.get_invoice_by_id(invoice_id,self.path)
        self.assertEqual(saved["document_data"],b"doc")
        self.assertEqual(db.get_dashboard_statistics(self.path)["total"],1)
        self.assertEqual(len(db.get_review_queue(self.path)),1)
        self.assertGreaterEqual(len(db.get_verification_history(self.path)),1)
        self.assertEqual(db.get_invoices("Northstar",path=self.path)[0]["id"],invoice_id)

    def test_approval_blocked_until_verification_passes(self):
        invoice=clean_invoice();invoice.extraction_confidence=0.3
        invoice_id,_=db.insert_invoice(invoice,"test.pdf","application/pdf","TEST",self.path)
        with self.assertRaisesRegex(ValueError,"Approval blocked"):
            db.save_review_decision(invoice_id,"APPROVED",path=self.path)

    def test_valid_invoice_can_be_approved_and_audited(self):
        invoice_id,result=db.insert_invoice(clean_invoice(),"test.pdf","application/pdf","TEST",self.path)
        self.assertEqual(result["status"],"READY FOR APPROVAL")
        db.save_review_decision(invoice_id,"APPROVED",reviewer="Tester",path=self.path)
        saved=db.get_invoice_by_id(invoice_id,self.path)
        self.assertEqual(saved["status"],"APPROVED")
        self.assertEqual(saved["review_decisions"][0]["reviewer"],"Tester")

    def test_rejection_requires_reason(self):
        invoice_id,_=db.insert_invoice(clean_invoice(),"test.pdf","application/pdf","TEST",self.path)
        with self.assertRaisesRegex(ValueError,"reason"):
            db.save_review_decision(invoice_id,"REJECTED",path=self.path)

    def test_blank_database_path_uses_default_database_file(self):
        with patch.dict("os.environ",{"INVOICEGUARD_DB_PATH":"  "}):
            self.assertEqual(db.database_path(),db.ROOT / "invoiceguard.db")

    def test_cleanup_removes_only_explicit_sample_records(self):
        sample_id,_=db.insert_invoice(clean_invoice(),"fixture.pdf","application/pdf","SAMPLE DATA — clean fixture",self.path)
        real_id,_=db.insert_invoice(clean_invoice(),"uploaded.pdf","application/pdf","Gemini · gemini-3.8-flash",self.path)
        removed=db.remove_sample_invoices(self.path)
        self.assertEqual(removed,1)
        self.assertIsNone(db.get_invoice_by_id(sample_id,self.path))
        self.assertIsNotNone(db.get_invoice_by_id(real_id,self.path))

    def test_delete_invoice_removes_stored_document_and_related_rows(self):
        invoice_id,_=db.insert_invoice(clean_invoice(),"uploaded.pdf","application/pdf","Gemini",self.path,b"private-document-bytes")
        self.assertTrue(db.delete_invoice(invoice_id,self.path))
        self.assertIsNone(db.get_invoice_by_id(invoice_id,self.path))
        self.assertFalse(db.delete_invoice(invoice_id,self.path))

    def test_edit_saves_values_and_reruns_verification(self):
        invoice_id,_=db.insert_invoice(clean_invoice(),"test.pdf","application/pdf","TEST",self.path)
        corrected=clean_invoice();corrected.financial.grand_total=Decimal("99.00")
        result=db.update_invoice(invoice_id,corrected,self.path)
        saved=db.get_invoice_by_id(invoice_id,self.path)
        self.assertEqual(saved["grand_total"],"99.00")
        self.assertEqual(result["status"],"NEEDS HUMAN REVIEW")

    def test_reverification_recomputes_heuristic_without_changing_invoice_amounts(self):
        invoice=clean_invoice()
        invoice.extraction_confidence=0.5
        invoice.missing_fields=["vendor.email","financial.discount"]
        invoice.uncertain_fields=["vendor.address"]
        invoice_id,_=db.insert_invoice(invoice,"test.pdf","application/pdf","TEST",self.path)
        result=db.update_invoice(invoice_id,invoice,self.path)
        saved=db.get_invoice_by_id(invoice_id,self.path)
        self.assertEqual(saved["extraction_confidence"],1.0)
        self.assertEqual(saved["subtotal"],"100.00")
        self.assertEqual(saved["tax_amount"],"10.00")
        self.assertEqual(saved["grand_total"],"110.00")
        self.assertEqual(saved["line_items"][0]["line_total"],"100.00")
        self.assertEqual(result["status"],"READY FOR APPROVAL")


if __name__=="__main__":unittest.main()
