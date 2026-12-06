import tempfile
import unittest
from pathlib import Path

from database import db
from tests.fixtures import load_sample_invoices


class SampleFixtureWorkflowTests(unittest.TestCase):
    def test_five_test_fixtures_produce_expected_workflow_statuses(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"fixtures.db"
            db.initialize_database(path)
            outcomes=load_sample_invoices(path)
            self.assertEqual([status for _,_,status in outcomes],[
                "READY FOR APPROVAL","DUPLICATE / BLOCKED","NEEDS HUMAN REVIEW",
                "NEEDS HUMAN REVIEW","NEEDS HUMAN REVIEW"])
            self.assertEqual(db.get_dashboard_statistics(path)["total"],5)


if __name__=="__main__":unittest.main()
