import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import eurlex_ingest as e

class EurLexTests(unittest.TestCase):
    def test_celex_regulation(self): self.assertEqual(e.classify_celex("32024R1234"),"reglamento")
    def test_celex_directive(self): self.assertEqual(e.classify_celex("32024L1234"),"directiva")
    def test_celex_decision(self): self.assertEqual(e.classify_celex("32024D1234"),"decision")
    def test_excludes_sector_six(self): self.assertIsNone(e.classify_celex("62024CJ0123"))
    def test_excludes_other_sector(self): self.assertIsNone(e.classify_celex("12024E001"))
    def test_no_publication_date_inference(self):
        self.assertIsNone(e.official_publication_date({"date":{"value":"2024-01-01"}}))
    def test_spanish_language_query(self): self.assertIn("language/SPA",e.build_query("2024-01-01",10))
    def test_query_does_not_select_oj_date(self): self.assertNotIn("ojPublicationDate",e.build_query("2024-01-01",10))
if __name__=="__main__": unittest.main()
