#!/usr/bin/env python3
"""Collect official BOE and EUR-Lex metadata into a static, auditable feed."""

import argparse
import json
import logging
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "legislation.json"
USER_AGENT = "LEXFORUM/1.0 (official legislative metadata collector)"
REQUIRED_FIELDS = (
    "title",
    "publication_date",
    "source",
    "source_url",
    "sector",
    "jurisdiction",
    "document_type",
    "summary",
    "verification_status",
)
SOURCE_CONFIG = {
    "boe": {
        "name": "Boletín Oficial del Estado",
        "jurisdiction": "España",
        "url": "https://www.boe.es/datosabiertos/",
    },
    "eurlex": {
        "name": "EUR-Lex / CELLAR",
        "jurisdiction": "Unión Europea",
        "url": "https://eur-lex.europa.eu/",
    },
}
TRACKED_CHANGE_FIELDS = (
    "title",
    "publication_date",
    "source_url",
    "sector",
    "jurisdiction",
    "document_type",
    "summary",
    "verification_status",
)
LOG = logging.getLogger("lexforum.collector")


def read_json_url(url, *, data=None, accept="application/json", timeout=45, retries=3):
    body = data
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    if body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    request = Request(url, data=body, headers=headers)
    for attempt in range(retries):
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == retries - 1:
                raise
        except URLError:
            if attempt == retries - 1:
                raise
        time.sleep(2 ** attempt)
    raise RuntimeError(f"No se pudo consultar la fuente oficial: {url}")


def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def date_value(value):
    text = str(value).strip()
    try:
        if re.fullmatch(r"\d{8}", text):
            return datetime.strptime(text, "%Y%m%d").date().isoformat()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text).isoformat()
    except (TypeError, ValueError):
        pass
    return ""


def document_type_from_title(title):
    match = re.match(
        r"^(Regulation|Directive|Decision|Recommendation|Opinion|"
        r"Reglamento|Directiva|Decisión|Recomendación|Dictamen)\b",
        title.strip(),
        re.IGNORECASE,
    )
    return match.group(1) if match else "No disponible"


def make_publication(
    *,
    identifier,
    title,
    publication_date,
    source_id,
    source_url,
    document_type="No disponible",
):
    source = SOURCE_CONFIG[source_id]
    publication_date = date_value(publication_date)
    record = {
        "id": f"{source_id}:{identifier}",
        "external_id": identifier,
        "title": title.strip(),
        "publication_date": publication_date,
        "source": source["name"],
        "source_url": source_url,
        "sector": "No disponible",
        "related_entity": "No disponible",
        "jurisdiction": source["jurisdiction"],
        "document_type": document_type or "No disponible",
        "summary": (
            "Metadatos de una publicación oficial. No se ha analizado "
            "el texto íntegro ni se ha determinado su impacto empresarial."
        ),
        "verification_status": (
            "Metadatos oficiales verificados; texto íntegro no verificado"
        ),
        "incorporated_at": datetime.now(timezone.utc).isoformat(),
        "last_checked_at": datetime.now(timezone.utc).isoformat(),
    }
    if not all(isinstance(record[field], str) and record[field].strip() for field in REQUIRED_FIELDS):
        raise ValueError(f"Registro incompleto: {identifier}")
    if not date_value(record["publication_date"]):
        raise ValueError(f"Fecha de publicación no válida: {identifier}")
    if not is_official_source_url(record["id"], record["source_url"]):
        raise ValueError(f"Enlace oficial no válido: {identifier}")
    return record


def is_official_source_url(identifier, value):
    try:
        parsed_url = urlsplit(value)
        host = parsed_url.hostname
        port = parsed_url.port
    except (TypeError, ValueError):
        return False
    if parsed_url.scheme != "https" or parsed_url.username or parsed_url.password or port not in (None, 443):
        return False
    if identifier.startswith("boe:"):
        return host == "boe.es" or bool(host and host.endswith(".boe.es"))
    if identifier.startswith("eurlex:"):
        return host == "eur-lex.europa.eu"
    return False


def is_valid_publication(record):
    if not isinstance(record, dict) or not all(
        isinstance(record.get(field), str) and record[field].strip()
        for field in REQUIRED_FIELDS
    ):
        return False
    publication_date = record.get("publication_date")
    if not record.get("id") or not publication_date or date_value(publication_date) != publication_date:
        return False
    return is_official_source_url(record["id"], record["source_url"])


def fetch_boe(days=3):
    publications = {}
    today = datetime.now(timezone.utc).date()
    for offset in range(days):
        requested_day = today - timedelta(days=offset)
        day_string = requested_day.strftime("%Y%m%d")
        url = f"https://www.boe.es/datosabiertos/api/boe/sumario/{day_string}"
        try:
            payload = read_json_url(url)
        except HTTPError as error:
            if error.code == 404:
                continue
            raise
        status = str(payload.get("status", {}).get("code", ""))
        if status != "200":
            raise ValueError(f"Respuesta no válida del BOE para {day_string}")
        sumario = payload.get("data", {}).get("sumario", {})
        metadata = sumario.get("metadatos", {})
        published = date_value(metadata.get("fecha_publicacion", day_string))
        for diary in as_list(sumario.get("diario")):
            for section in as_list(diary.get("seccion")):
                for department in as_list(section.get("departamento")):
                    entries = []
                    for epigraph in as_list(department.get("epigrafe")):
                        entries.extend(as_list(epigraph.get("item")))
                    entries.extend(as_list(department.get("item")))
                    for item in entries:
                        identifier = item.get("identificador", "")
                        title = item.get("titulo", "")
                        if not identifier.startswith("BOE-A-") or not title.strip():
                            continue
                        original_url = item.get("url_html", "")
                        if not original_url.startswith("https://www.boe.es/"):
                            original_url = f"https://www.boe.es/buscar/doc.php?id={identifier}"
                        record = make_publication(
                            identifier=identifier,
                            title=title,
                            publication_date=published,
                            source_id="boe",
                            source_url=original_url,
                            document_type=item.get("rango") or item.get("tipo") or "No disponible",
                        )
                        publications[record["id"]] = record
    return list(publications.values())


def fetch_eurlex(days=30, limit=100):
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()
    query = f"""
    PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
    PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
    SELECT DISTINCT ?work ?celex ?date ?title
    WHERE {{
      ?work cdm:resource_legal_id_celex ?celex ;
            cdm:work_date_publication ?date .
      FILTER(?date >= "{cutoff}"^^xsd:date)
      OPTIONAL {{
        ?expression cdm:expression_belongs_to_work ?work ;
          cdm:expression_uses_language
            <http://publications.europa.eu/resource/authority/language/ENG> ;
          cdm:expression_title ?title .
      }}
    }}
    ORDER BY DESC(?date)
    LIMIT {int(limit)}
    """
    payload = read_json_url(
        "https://publications.europa.eu/webapi/rdf/sparql",
        data=urlencode({"query": query}).encode("utf-8"),
        accept="application/sparql-results+json",
        timeout=90,
    )
    results = payload.get("results") if isinstance(payload, dict) else None
    bindings = results.get("bindings") if isinstance(results, dict) else None
    if not isinstance(bindings, list):
        raise ValueError("CELLAR devolvió una respuesta SPARQL sin resultados válidos")
    publications = {}
    for item in bindings:
        celex = item.get("celex", {}).get("value", "").strip()
        title = item.get("title", {}).get("value", "").strip()
        published = date_value(item.get("date", {}).get("value"))
        if not celex or not title or not published:
            continue
        record = make_publication(
            identifier=celex,
            title=title,
            publication_date=published,
            source_id="eurlex",
            source_url=f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}",
            document_type=document_type_from_title(title),
        )
        publications[record["id"]] = record
    return list(publications.values())


def load_catalog(path):
    if not path.exists():
        return {"schema_version": 1, "publications": [], "sources": [], "errors": [], "runs": []}
    try:
        catalog = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"No se pudo leer el catálogo existente {path}: {error}") from error
    if not isinstance(catalog, dict) or not isinstance(catalog.get("publications"), list):
        raise RuntimeError(f"El catálogo existente tiene un formato no válido: {path}")
    return catalog


def collect(output=DEFAULT_OUTPUT):
    catalog = load_catalog(output)
    previous = {
        item["id"]: item
        for item in catalog["publications"]
        if is_valid_publication(item)
    }
    collectors = {
        "boe": fetch_boe,
        "eurlex": fetch_eurlex,
    }
    run_time = datetime.now(timezone.utc).isoformat()
    errors = []
    changes = catalog.get("changes", [])
    if not isinstance(changes, list):
        changes = []
    sources = {source["id"]: source.copy() for source in catalog.get("sources", []) if source.get("id")}
    total_new = 0
    total_received = 0
    total_modified = 0

    for source_id, collector in collectors.items():
        previous_source = sources.get(source_id, {})
        current = {
            **SOURCE_CONFIG[source_id],
            **previous_source,
            "id": source_id,
            "last_attempt_at": run_time,
        }
        try:
            records = collector()
            valid_records = [record for record in records if is_valid_publication(record)]
            total_received += len(records)
            rejected = len(records) - len(valid_records)
            for record in valid_records:
                old_record = previous.get(record["id"])
                record["incorporated_at"] = (
                    old_record.get("incorporated_at")
                    if old_record else record.get("incorporated_at", run_time)
                )
                record["last_checked_at"] = run_time
                if old_record is None:
                    changes.insert(0, {
                        "id": f"{record['id']}:{run_time}",
                        "publication_id": record["id"],
                        "detected_at": run_time,
                        "change_type": "publication",
                        "title": record["title"],
                        "source": record["source"],
                        "source_url": record["source_url"],
                        "publication_date": record["publication_date"],
                        "changed_fields": [],
                    })
                else:
                    changed_fields = [
                        field for field in TRACKED_CHANGE_FIELDS
                        if old_record.get(field) != record.get(field)
                    ]
                    if changed_fields:
                        total_modified += 1
                        changes.insert(0, {
                            "id": f"{record['id']}:{run_time}",
                            "publication_id": record["id"],
                            "detected_at": run_time,
                            "change_type": "metadata_update",
                            "title": record["title"],
                            "source": record["source"],
                            "source_url": record["source_url"],
                            "publication_date": record["publication_date"],
                            "changed_fields": changed_fields,
                            "previous": {field: old_record.get(field) for field in changed_fields},
                        })
                previous[record["id"]] = record
                if old_record is None:
                    total_new += 1
            if rejected:
                message = f"{rejected} registro(s) descartado(s): faltan campos obligatorios o tienen formato no válido."
                errors.append({"source": current["name"], "at": run_time, "message": message})
                current.update({
                    "status": "partial",
                    "last_success": run_time,
                    "last_error": message,
                    "records_received": len(records),
                    "records_valid": len(valid_records),
                })
                LOG.warning("%s", message)
            else:
                current.update({
                    "status": "success",
                    "last_success": run_time,
                    "last_error": None,
                    "records_received": len(records),
                    "records_valid": len(valid_records),
                })
            LOG.info("%s: %s registros oficiales validados", current["name"], len(valid_records))
        except Exception as error:  # Continue collecting from independent official sources.
            LOG.exception("Falló la consulta a %s", current["name"])
            failure = {"source": current["name"], "at": run_time, "message": str(error)[:1000]}
            errors.append(failure)
            current.update({"status": "error", "last_error": failure["message"]})
        sources[source_id] = current

    run_record = {
        "started_at": run_time,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "status": "error" if len(errors) == len(collectors) else "partial" if errors else "success",
        "records_received": total_received,
        "records_added": total_new,
        "records_modified": total_modified,
        "source_errors": len(errors),
        "errors": errors,
    }
    catalog.update({
        "schema_version": 1,
        "last_attempt_at": run_record["finished_at"],
        "publications": sorted(previous.values(), key=lambda item: (item["publication_date"], item["id"]), reverse=True),
        "sources": list(sources.values()),
        "errors": errors,
        "changes": changes[:500],
        "runs": ([run_record] + catalog.get("runs", []))[:30],
    })
    if not errors:
        catalog["fetched_at"] = run_record["finished_at"]
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    try:
        temporary.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    if len(errors) == len(collectors):
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Ruta del catálogo JSON")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    return collect(args.output)


if __name__ == "__main__":
    sys.exit(main())
