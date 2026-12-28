
import os
import time
import logging
from datetime import datetime, timedelta, timezone

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

BASE = os.environ["SUPABASE_URL"].rstrip("/")
KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

DAYS = int(os.getenv("EURLEX_LOOKBACK_DAYS", "30"))
MAX_ITEMS = int(os.getenv("EURLEX_MAX_ITEMS", "100"))

ENDPOINT = "https://publications.europa.eu/webapi/rdf/sparql"
ENGLISH = "http://publications.europa.eu/resource/authority/language/ENG"

HEADERS = {
    "apikey": KEY,
    "Authorization": f"Bearer {KEY}",
    "Content-Type": "application/json",
    "Accept": "application/json"
}

retry = Retry(
    total=3,
    connect=3,
    read=2,
    backoff_factor=2,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET", "POST"]
)

HTTP = requests.Session()
HTTP.mount("https://", HTTPAdapter(max_retries=retry))


def db_get(table, params):
    r = requests.get(
        f"{BASE}/rest/v1/{table}",
        headers=HEADERS,
        params=params,
        timeout=30
    )
    r.raise_for_status()
    return r.json()


def db_insert(table, data):
    r = requests.post(
        f"{BASE}/rest/v1/{table}",
        headers={**HEADERS, "Prefer": "return=representation"},
        json=data,
        timeout=30
    )
    r.raise_for_status()
    return r.json()


def db_update(table, params, data):
    r = requests.patch(
        f"{BASE}/rest/v1/{table}",
        headers=HEADERS,
        params=params,
        json=data,
        timeout=30
    )
    r.raise_for_status()


def configuration():
    jurisdictions = db_get("jurisdictions", {
        "select": "id,name,country_code",
        "active": "eq.true"
    })

    sources = db_get("sources", {
        "select": "id,name,url,jurisdiction_id",
        "active": "eq.true"
    })

    eu = next(
        (
            x for x in jurisdictions
            if (x.get("country_code") or "").upper()
            in ("EU", "UE")
            or "unión europea" in (x.get("name") or "").lower()
            or "european union" in (x.get("name") or "").lower()
        ),
        None
    )

    source = next(
        (
            x for x in sources
            if "eur" in (x.get("name") or "").lower()
            and "lex" in (x.get("name") or "").lower()
        ),
        None
    )

    if not eu:
        raise RuntimeError(
            "No se encontró una jurisdicción UE activa. "
            f"Jurisdicciones disponibles: {jurisdictions}"
        )

    if not source:
        raise RuntimeError(
            "No se encontró una fuente EUR-Lex activa. "
            f"Fuentes disponibles: {sources}"
        )

    if source.get("jurisdiction_id") and source["jurisdiction_id"] != eu["id"]:
        raise RuntimeError(
            "La fuente EUR-Lex no está asociada a la jurisdicción UE."
        )

    logging.info("Jurisdicción UE: %s", eu["name"])
    logging.info("Fuente: %s", source["name"])

    return eu, source


def fetch_documents():
    cutoff = (
        datetime.now(timezone.utc).date()
        - timedelta(days=DAYS)
    ).isoformat()

    query = f"""
    PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
    PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

    SELECT DISTINCT ?work ?celex ?date ?title
    WHERE {{
        ?work cdm:resource_legal_id_celex ?celex ;
              cdm:work_date_document ?date .

        FILTER(?date >= "{cutoff}"^^xsd:date)

        OPTIONAL {{
            ?expression cdm:expression_belongs_to_work ?work ;
                cdm:expression_uses_language
                <{ENGLISH}> ;
                cdm:expression_title ?title .
        }}
    }}
    ORDER BY DESC(?date)
    LIMIT {MAX_ITEMS}
    """

    r = HTTP.post(
        ENDPOINT,
        data={"query": query},
        headers={
            "Accept": "application/sparql-results+json",
            "User-Agent": "LegalRadar/1.0"
        },
        timeout=(20, 90)
    )

    r.raise_for_status()
    payload = r.json()

    bindings = payload.get(
        "results", {}
    ).get("bindings", [])

    documents = {}

    for item in bindings:
        celex = item.get("celex", {}).get("value", "").strip()

        if not celex:
            continue

        documents[celex] = {
            "celex": celex,
            "date": item.get("date", {}).get("value", "")[:10],
            "title": item.get("title", {}).get("value", "").strip(),
            "uri": item.get("work", {}).get("value", "")
        }

    return list(documents.values())


def classify(title):
    t = title.lower()

    if any(x in t for x in ("repealing", "repeal", "derogating")):
        kind = "derogacion"
    elif any(x in t for x in ("amending", "amendment", "amends")):
        kind = "modificacion"
    elif any(x in t for x in ("regulation", "directive", "decision")):
        kind = "nueva_norma"
    else:
        kind = "otro"

    return {
        "update_type": kind,
        "department": "Por determinar",
        "sector": "General",
        "impact_level": "por_determinar",
        "explanation": (
            "Clasificación preliminar basada en metadatos oficiales. "
            "No se ha analizado el texto íntegro."
        ),
        "recommended_action": (
            "Consultar el texto oficial y comprobar el ámbito de aplicación, "
            "las obligaciones y las fechas de aplicación."
        )
    }


def process(item, eu, source):
    celex = item["celex"]

    existing = db_get("legal_updates", {
        "select": "id",
        "external_id": f"eq.{celex}",
        "limit": "1"
    })

    if existing:
        logging.info("Ya existe: %s", celex)
        return False

    title = item["title"] or f"Documento EUR-Lex {celex}"
    analysis = classify(title)

    official_url = (
        "https://eur-lex.europa.eu/legal-content/EN/TXT/"
        f"?uri=CELEX:{celex}"
    )

    record = {
        "external_id": celex,
        "title": title[:4000],
        "summary": (
            "Metadatos recuperados de EUR-Lex/CELLAR. "
            "El texto íntegro no ha sido analizado."
        ),
        "content": (
            f"CELEX: {celex}\n"
            f"Fecha del documento: {item['date']}\n"
            f"URI CELLAR: {item['uri']}\n"
            "Texto íntegro pendiente de análisis."
        ),
        "update_type": analysis["update_type"],
        "status": "publicado",
        "jurisdiction_id": eu["id"],
        "source_id": source["id"],
        "source_url": official_url,
        "publication_date": item["date"] or None,
        "ai_analysis": {
            "method": "official_metadata_only",
            "verified_full_text": False,
            "analysis_complete": False,
            "celex": celex,
            "cellar_uri": item["uri"]
        }
    }

    inserted = db_insert("legal_updates", record)

    if not inserted:
        raise RuntimeError(
            f"Supabase no confirmó el registro {celex}"
        )

    legal_id = inserted[0]["id"]

    db_insert("impact_assessments", {
        "legal_update_id": legal_id,
        "department": analysis["department"],
        "sector": analysis["sector"],
        "impact_level": analysis["impact_level"],
        "explanation": analysis["explanation"],
        "recommended_action": analysis["recommended_action"]
    })

    logging.info("CREADO: %s - %s", celex, title)
    return True


def main():
    eu, source = configuration()

    run = db_insert("ingestion_runs", {
        "source_id": source["id"],
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "running",
        "items_found": 0,
        "items_created": 0
    })[0]

    found = 0
    created = 0

    try:
        documents = fetch_documents()
        found = len(documents)

        logging.info("Documentos encontrados: %s", found)

        for item in documents:
            if process(item, eu, source):
                created += 1
            time.sleep(0.15)

        db_update(
            "ingestion_runs",
            {"id": f"eq.{run['id']}"},
            {
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "status": "success",
                "items_found": found,
                "items_created": created
            }
        )

        logging.info(
            "EUR-Lex finalizado. Encontrados: %s. Creados: %s",
            found,
            created
        )

    except Exception as error:
        logging.exception("Error en EUR-Lex")

        db_update(
            "ingestion_runs",
            {"id": f"eq.{run['id']}"},
            {
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "status": "error",
                "items_found": found,
                "items_created": created,
                "error_message": str(error)[:2000]
            }
        )

        raise


if __name__ == "__main__":
    main()
