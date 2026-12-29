#!/usr/bin/env python3
"""Recolector RSS conservador para noticias y jurisprudencia LEXFORUM.

Solo usa biblioteca estándar. No extrae páginas HTML ni descarga textos completos.
"""
from __future__ import annotations
import email.utils
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "data" / "intelligence_sources.json"
CATALOGUES = {"news": ROOT / "data" / "news.json", "jurisprudence": ROOT / "data" / "jurisprudence.json"}
MAX_BYTES = 4 * 1024 * 1024
TIMEOUT = 25
USER_AGENT = "LEXFORUM-FeedCollector/1.0 (+source attribution; contact: repository maintainer)"
ALLOWED_SCHEMES = {"https"}

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def clean(value: str | None, limit: int = 1200) -> str:
    value = re.sub(r"<[^>]*>", " ", value or "")
    value = re.sub(r"\s+", " ", value).strip()
    return value[:limit]

def parse_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    except (TypeError, ValueError, OverflowError):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        except ValueError:
            return None

def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()

def child_text(node: ET.Element, *names: str) -> str:
    wanted = {n.lower() for n in names}
    for child in node.iter():
        if child is node:
            continue
        if local_name(child.tag) in wanted and child.text:
            return clean(child.text)
    return ""

def entry_link(node: ET.Element) -> str:
    for child in node:
        if local_name(child.tag) == "link":
            href = child.attrib.get("href")
            if href:
                return href.strip()
            if child.text:
                return child.text.strip()
    return child_text(node, "guid", "id")

def fetch(url: str) -> bytes:
    if not url.startswith("https://"):
        raise ValueError("Solo se permiten URLs HTTPS.")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}")
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Feed supera el límite de 4 MiB.")
    return data

def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else default
    except (json.JSONDecodeError, OSError):
        raise RuntimeError(f"JSON inválido: {path.relative_to(ROOT)}")

def parse_feed(xml_data: bytes, source: dict[str, Any]) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_data)
    entries = [el for el in root.iter() if local_name(el.tag) in {"item", "entry"}]
    results = []
    for entry in entries:
        title = child_text(entry, "title")
        link = entry_link(entry)
        published_raw = child_text(entry, "pubdate", "published", "updated", "date")
        published = parse_date(published_raw)
        if not title or not link or not link.startswith("https://"):
            continue
        identity = child_text(entry, "guid", "id") or link
        uid = hashlib.sha256((source["id"] + "|" + identity).encode("utf-8")).hexdigest()
        results.append({
            "id": uid,
            "source_id": source["id"],
            "title": title,
            "date": published,
            "publisher": source.get("publisher") or source.get("name"),
            "source_url": link,
            "jurisdiction": source.get("jurisdiction"),
            "sectors": source.get("sectors", []),
            "summary": child_text(entry, "description", "summary", "content"),
            "record_type": source["kind"],
            "official_source": bool(source.get("official")),
            "date_status": "dated" if published else "date_unavailable",
            "retrieved_at": now_iso()
        })
    return results

def run() -> int:
    config = load_json(SOURCES, {"sources": []})
    if not isinstance(config.get("sources"), list):
        raise RuntimeError("intelligence_sources.json debe contener una lista sources.")
    previous = {kind: load_json(path, {"schema_version":1,"updated_at":None,"items":[],"sources":[],"errors":[]}) for kind, path in CATALOGUES.items()}
    merged = {kind: {item.get("id"): item for item in previous[kind].get("items", []) if isinstance(item, dict) and item.get("id")} for kind in CATALOGUES}
    statuses = {kind: [] for kind in CATALOGUES}
    failures = 0
    active = 0
    for source in config["sources"]:
        if not source.get("enabled"):
            continue
        kind = source.get("kind")
        if kind not in CATALOGUES:
            print(f"SKIP {source.get('id')}: kind no válido")
            continue
        active += 1
        try:
            items = parse_feed(fetch(source["feed_url"]), source)
            for item in items:
                merged[kind][item["id"]] = item
            statuses[kind].append({"id":source["id"],"name":source.get("name"),"status":"ok","items_received":len(items),"checked_at":now_iso()})
            print(f"OK {source['id']}: {len(items)} entradas")
        except Exception as exc:
            failures += 1
            statuses[kind].append({"id":source.get("id"),"name":source.get("name"),"status":"error","error":str(exc)[:300],"checked_at":now_iso()})
            print(f"ERROR {source.get('id')}: {exc}", file=sys.stderr)
    for kind, path in CATALOGUES.items():
        old = previous[kind]
        items = sorted(merged[kind].values(), key=lambda x: (x.get("date") or "", x.get("title") or ""), reverse=True)
        # Preservar catálogo anterior si todos los feeds activos de esta categoría fallan.
        category_status = statuses[kind]
        if category_status and all(x["status"] == "error" for x in category_status):
            items = old.get("items", [])
        output = {
            "schema_version": 1,
            "updated_at": now_iso() if any(x["status"] == "ok" for x in category_status) else old.get("updated_at"),
            "items": items,
            "sources": category_status or old.get("sources", []),
            "errors": [x for x in category_status if x["status"] == "error"],
            "notice": old.get("notice")
        }
        path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if active == 0:
        print("No hay fuentes activas. No se han realizado consultas.")
        return 0
    return 1 if failures == active else 0

if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        raise SystemExit(2)
