import tempfile
import unittest
from pathlib import Path

from database import db
from tests.test_verification import clean_invoice


class DuplicateDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/"test.db";db.initialize_database(self.path)

    def tearDown(self):self.temp.cleanup()

    def test_same_vendor_and_normalized_number_is_blocked(self):
        first=clean_invoice();db.insert_invoice(first,"first.pdf","application/pdf","TEST",self.path,b"pdf1")
        second=clean_invoice();second.vendor.name=" northstar office-supplies ";second.invoice_number="inv 4401"
        _,result=db.insert_invoice(second,"second.pdf","application/pdf","TEST",self.path,b"pdf2")
        self.assertEqual(result["status"],"DUPLICATE / BLOCKED")
        self.assertEqual(result["duplicate"]["id"],1)

    def test_equal_amount_different_invoice_is_not_duplicate(self):
        first=clean_invoice();db.insert_invoice(first,"first.pdf","application/pdf","TEST",self.path,b"pdf1")
        second=clean_invoice();second.invoice_number="INV-4402"
        _,result=db.insert_invoice(second,"second.pdf","application/pdf","TEST",self.path,b"pdf2")
        self.assertIsNone(result["duplicate"])

    def test_sending_duplicate_to_review_does_not_unblock_approval(self):
        db.insert_invoice(clean_invoice(),"first.pdf","application/pdf","TEST",self.path)
        duplicate=clean_invoice();invoice_id,result=db.insert_invoice(duplicate,"second.pdf","application/pdf","TEST",self.path)
        self.assertEqual(result["status"],"DUPLICATE / BLOCKED")
        queued=next(row for row in db.get_review_queue(self.path) if row["id"]==invoice_id)
        self.assertEqual(queued["duplicate_of"],1)
        self.assertTrue(queued["processed_at"])
        db.send_for_review(invoice_id,path=self.path)
        self.assertEqual(db.get_invoice_by_id(invoice_id,self.path)["status"],"DUPLICATE / BLOCKED")
        with self.assertRaisesRegex(ValueError,"Approval blocked"):
            db.save_review_decision(invoice_id,"APPROVED",path=self.path)


if __name__=="__main__":unittest.main()
