import json
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import collect_intelligence_feeds as collector

class FeedCollectorTests(unittest.TestCase):
    def test_parse_rss_item(self):
        xml = b"""<?xml version='1.0'?><rss><channel><item>
        <title>Norma de prueba</title><link>https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-1</link>
        <guid>BOE-A-2026-1</guid><pubDate>Tue, 29 Dec 2026 08:00:00 +0000</pubDate>
        <description>Resumen oficial</description></item></channel></rss>"""
        source = {"id":"test","kind":"news","publisher":"BOE","sectors":["general"],"jurisdiction":"España","official":True}
        items = collector.parse_feed(xml, source)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Norma de prueba")
        self.assertTrue(items[0]["source_url"].startswith("https://"))
        self.assertEqual(items[0]["date_status"], "dated")

    def test_rejects_non_https_links(self):
        xml = b"<rss><channel><item><title>X</title><link>http://example.org/x</link><pubDate>Tue, 29 Dec 2026 08:00:00 +0000</pubDate></item></channel></rss>"
        source = {"id":"test","kind":"news"}
        self.assertEqual(collector.parse_feed(xml, source), [])

    def test_atom_link_and_updated(self):
        xml = b"""<feed xmlns='http://www.w3.org/2005/Atom'><entry>
        <title>Resolucion</title><id>tag:example,2026:1</id>
        <link href='https://example.org/resolucion'/><updated>2026-12-29T10:00:00Z</updated>
        </entry></feed>"""
        source = {"id":"atom","kind":"jurisprudence"}
        items = collector.parse_feed(xml, source)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["record_type"], "jurisprudence")

    def test_date_parser_rejects_unknown(self):
        self.assertIsNone(collector.parse_date("fecha no válida"))

    def test_source_configuration_has_expected_types(self):
        config = json.loads((ROOT / "data" / "intelligence_sources.json").read_text(encoding="utf-8"))
        self.assertTrue(all(x["kind"] in {"news","jurisprudence"} for x in config["sources"]))

if __name__ == "__main__":
    unittest.main()
