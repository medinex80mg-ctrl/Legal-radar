import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import collect_official_sources as collector
from scripts.ai_provider import create_provider


def publication(source="boe", identifier="BOE-A-2026-1", title="Norma oficial"):
    source_url = (
        f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{identifier}"
        if source == "eurlex"
        else f"https://www.boe.es/buscar/doc.php?id={identifier}"
    )
    return collector.make_publication(
        identifier=identifier,
        title=title,
        publication_date="2026-12-28",
        source_id=source,
        source_url=source_url,
    )


class PublicationValidationTests(unittest.TestCase):
    def test_publication_has_required_provenance_and_unknown_impact(self):
        record = publication()
        self.assertTrue(all(record.get(field) for field in collector.REQUIRED_FIELDS))
        self.assertEqual(record["sector"], "No disponible")
        self.assertIn("texto íntegro no verificado", record["verification_status"])

    def test_invalid_date_is_rejected(self):
        with self.assertRaises(ValueError):
            collector.make_publication(
                identifier="bad-date",
                title="Norma oficial",
                publication_date="desconocida",
                source_id="boe",
                source_url="https://www.boe.es/",
            )

    def test_catalog_rejects_invalid_existing_records(self):
        record = publication()
        record["publication_date"] = "2026-99-99"
        self.assertFalse(collector.is_valid_publication(record))
        record["publication_date"] = "2026-12-28"
        record["source_url"] = "http://www.boe.es/"
        self.assertFalse(collector.is_valid_publication(record))
        record["source_url"] = "https://www.boe.es.attacker.invalid/document"
        self.assertFalse(collector.is_valid_publication(record))

    def test_eurlex_document_type_is_only_extracted_from_explicit_title(self):
        self.assertEqual(collector.document_type_from_title("Regulation (EU) 2024/1"), "Regulation")
        self.assertEqual(collector.document_type_from_title("Official publication"), "No disponible")


class CollectionTests(unittest.TestCase):
    def test_source_failure_keeps_existing_records_and_continues_other_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "feed.json"
            existing = publication()
            path.write_text(json.dumps({"publications": [existing], "sources": [], "runs": []}), encoding="utf-8")
            with patch.object(collector, "fetch_boe", side_effect=RuntimeError("BOE offline")), patch.object(
                collector, "fetch_eurlex", return_value=[]
            ):
                result = collector.collect(path)
            feed = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(result, 0)
            self.assertEqual(feed["publications"][0]["id"], existing["id"])
            self.assertEqual(feed["runs"][0]["status"], "partial")
            self.assertEqual(len(feed["errors"]), 1)
            self.assertEqual({source["id"]: source["status"] for source in feed["sources"]}, {"boe": "error", "eurlex": "success"})

    def test_all_source_failures_preserve_last_good_data_and_return_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "feed.json"
            existing = publication()
            path.write_text(json.dumps({"publications": [existing], "sources": [], "runs": []}), encoding="utf-8")
            with patch.object(collector, "fetch_boe", side_effect=RuntimeError("BOE offline")), patch.object(
                collector, "fetch_eurlex", side_effect=RuntimeError("EUR-Lex offline")
            ):
                result = collector.collect(path)
            feed = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(result, 1)
            self.assertEqual(feed["publications"], [existing])
            self.assertEqual(feed["runs"][0]["status"], "error")

    def test_new_publications_and_metadata_changes_are_audited(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "feed.json"
            existing = publication()
            path.write_text(json.dumps({"publications": [existing], "sources": [], "runs": [], "changes": []}), encoding="utf-8")
            changed = {**existing, "title": "Título oficial actualizado"}
            with patch.object(collector, "fetch_boe", return_value=[changed]), patch.object(
                collector, "fetch_eurlex", return_value=[publication("eurlex", "32026R0001", "Regulation (EU) 2026/1")]
            ):
                result = collector.collect(path)
            feed = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(result, 0)
            self.assertEqual(len(feed["changes"]), 2)
            update = next(change for change in feed["changes"] if change["change_type"] == "metadata_update")
            self.assertEqual(update["changed_fields"], ["title"])
            self.assertEqual(update["previous"]["title"], existing["title"])
            self.assertEqual(sum(change["change_type"] == "publication" for change in feed["changes"]), 1)

    def test_invalid_records_are_reported_without_replacing_existing_record(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "feed.json"
            existing = publication()
            path.write_text(json.dumps({"publications": [existing], "sources": [], "runs": [], "changes": []}), encoding="utf-8")
            incomplete = {**existing, "title": ""}
            with patch.object(collector, "fetch_boe", return_value=[incomplete]), patch.object(
                collector, "fetch_eurlex", return_value=[]
            ):
                result = collector.collect(path)
            feed = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(result, 0)
            self.assertEqual(feed["publications"], [existing])
            self.assertEqual(feed["sources"][0]["status"], "partial")
            self.assertEqual(feed["errors"][0]["source"], "Boletín Oficial del Estado")


class OptionalAIProviderTests(unittest.TestCase):
    def test_ai_is_disabled_without_credentials_by_default(self):
        self.assertIsNone(create_provider({}))

    def test_enabled_provider_requires_server_credentials(self):
        with self.assertRaisesRegex(ValueError, "AI_API_KEY"):
            create_provider({"AI_PROVIDER": "openai-compatible", "AI_API_URL": "https://ai.example", "AI_MODEL": "model"})


if __name__ == "__main__":
    unittest.main()
