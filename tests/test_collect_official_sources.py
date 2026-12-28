import json
from io import BytesIO
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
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
        self.assertEqual(record["related_entity"], "No disponible")
        self.assertTrue(record["incorporated_at"])
        self.assertTrue(record["last_checked_at"])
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

    def test_date_parser_rejects_impossible_calendar_date(self):
        with self.assertRaises(ValueError):
            collector.make_publication(
                identifier="bad-date",
                title="Norma oficial",
                publication_date="2026-02-31",
                source_id="boe",
                source_url="https://www.boe.es/",
            )
        with self.assertRaises(ValueError):
            collector.make_publication(
                identifier="bad-date",
                title="Norma oficial",
                publication_date="2026-12-28-extra",
                source_id="boe",
                source_url="https://www.boe.es/",
            )

    def test_publication_rejects_official_looking_url_with_userinfo_or_nonstandard_port(self):
        for url in ("https://attacker@www.boe.es/document", "https://www.boe.es:8443/document"):
            with self.assertRaises(ValueError):
                collector.make_publication(
                    identifier="BOE-A-2026-1",
                    title="Norma oficial",
                    publication_date="2026-12-28",
                    source_id="boe",
                    source_url=url,
                )

    def test_eurlex_document_type_is_only_extracted_from_explicit_title(self):
        self.assertEqual(collector.document_type_from_title("Regulation (EU) 2024/1"), "Regulation")
        self.assertEqual(collector.document_type_from_title("Official publication"), "No disponible")


class CollectionTests(unittest.TestCase):
    def test_boe_official_sumario_is_normalized_and_deduplicated(self):
        entry = {
            "identificador": "BOE-A-2026-1",
            "titulo": "Real Decreto 1/2026",
            "url_html": "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-1",
            "rango": "Real Decreto",
        }
        payload = {
            "status": {"code": "200"},
            "data": {"sumario": {
                "metadatos": {"fecha_publicacion": "20261228"},
                "diario": {"seccion": {"departamento": {
                    "epigrafe": {"item": [entry, entry]},
                }}},
            }},
        }
        with patch.object(collector, "read_json_url", return_value=payload):
            records = collector.fetch_boe(days=1)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["external_id"], "BOE-A-2026-1")
        self.assertEqual(records[0]["publication_date"], "2026-12-28")
        self.assertEqual(records[0]["source_url"], entry["url_html"])

    def test_cellar_sparql_metadata_is_normalized(self):
        payload = {"results": {"bindings": [{
            "work": {"value": "http://publications.europa.eu/resource/celex/32024R1689"},
            "celex": {"value": "32024R1689"},
            "date": {"value": "2024-07-12"},
            "title": {"value": "Regulation (EU) 2024/1689"},
        }]}}
        with patch.object(collector, "read_json_url", return_value=payload):
            records = collector.fetch_eurlex()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["external_id"], "32024R1689")
        self.assertEqual(records[0]["document_type"], "Regulation")
        self.assertEqual(records[0]["source_url"], "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32024R1689")

    def test_duplicate_official_identifiers_are_stored_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "feed.json"
            duplicate = publication()
            with patch.object(collector, "fetch_boe", return_value=[duplicate, duplicate]), patch.object(
                collector, "fetch_eurlex", return_value=[]
            ):
                result = collector.collect(path)
            feed = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(result, 0)
        self.assertEqual(len(feed["publications"]), 1)
        self.assertEqual(feed["runs"][0]["records_added"], 1)
        self.assertEqual(feed["runs"][0]["records_received"], 2)

    def test_transient_source_failure_retries_before_success(self):
        response = BytesIO(b'{"ok": true}')
        with patch.object(collector, "urlopen", side_effect=[URLError("temporary"), response]) as open_url, patch.object(
            collector.time, "sleep"
        ) as sleep:
            self.assertEqual(collector.read_json_url("https://www.boe.es/api"), {"ok": True})
        self.assertEqual(open_url.call_count, 2)
        sleep.assert_called_once_with(1)

    def test_permanent_http_failure_is_not_retried(self):
        failure = HTTPError("https://www.boe.es/api", 404, "Not found", {}, None)
        with patch.object(collector, "urlopen", side_effect=failure) as open_url, patch.object(collector.time, "sleep") as sleep:
            with self.assertRaises(HTTPError):
                collector.read_json_url("https://www.boe.es/api")
        open_url.assert_called_once()
        sleep.assert_not_called()

    def test_eurlex_rejects_malformed_sparql_response(self):
        with patch.object(collector, "read_json_url", return_value={"unexpected": []}):
            with self.assertRaisesRegex(ValueError, "SPARQL"):
                collector.fetch_eurlex()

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
            self.assertEqual(feed["runs"][0]["records_received"], 0)
            self.assertNotIn("fetched_at", feed)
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
            self.assertIsNone(feed.get("fetched_at"))
            self.assertTrue(feed["last_attempt_at"])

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
            self.assertEqual(feed["runs"][0]["records_added"], 1)
            self.assertEqual(feed["runs"][0]["records_modified"], 1)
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

    def test_success_updates_check_timestamp_without_changing_first_seen(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "feed.json"
            existing = publication()
            existing["incorporated_at"] = "2026-01-01T00:00:00+00:00"
            existing["last_checked_at"] = "2026-01-02T00:00:00+00:00"
            path.write_text(json.dumps({"publications": [existing], "sources": [], "runs": [], "changes": []}), encoding="utf-8")
            with patch.object(collector, "fetch_boe", return_value=[existing]), patch.object(collector, "fetch_eurlex", return_value=[]):
                result = collector.collect(path)
            feed = json.loads(path.read_text(encoding="utf-8"))
            record = feed["publications"][0]
            self.assertEqual(result, 0)
            self.assertEqual(record["incorporated_at"], "2026-01-01T00:00:00+00:00")
            self.assertNotEqual(record["last_checked_at"], "2026-01-02T00:00:00+00:00")


class OptionalAIProviderTests(unittest.TestCase):
    def test_ai_is_disabled_without_credentials_by_default(self):
        self.assertIsNone(create_provider({}))

    def test_enabled_provider_requires_server_credentials(self):
        with self.assertRaisesRegex(ValueError, "AI_API_KEY"):
            create_provider({"AI_PROVIDER": "openai-compatible", "AI_API_URL": "https://ai.example", "AI_MODEL": "model"})


if __name__ == "__main__":
    unittest.main()
