
import os
import time
import logging
from datetime import datetime, timedelta, timezone

import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

BASE = os.environ["SUPABASE_URL"].rstrip("/")
KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
MAX_ITEMS = int(os.getenv("MAX_ITEMS_PER_DAY", "30"))

HEADERS = {
    "apikey": KEY,
    "Authorization": f"Bearer {KEY}",
    "Content-Type": "application/json",
    "Accept": "application/json"
}

BOE_HEADERS = {
    "Accept": "application/json",
    "User-Agent": "LegalRadar/1.0"
}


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
        headers={
            **HEADERS,
            "Prefer": "return=representation"
        },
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


def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def configuration():
    jurisdictions = db_get("jurisdictions", {
        "select": "id,country_code",
        "active": "eq.true"
    })

    sources = db_get("sources", {
        "select": "id,name,url,jurisdiction_id",
        "active": "eq.true"
    })

    spain = next(
        (
            x for x in jurisdictions
            if x.get("country_code") == "ES"
        ),
        None
    )

    boe = next(
        (
            x for x in sources
            if "boe" in x.get("name", "").lower()
        ),
        None
    )

    if not spain or not boe:
        raise RuntimeError(
            "No se encuentra España o BOE en Supabase."
        )

    return spain, boe


def fetch_boe(day):
    date_string = day.strftime("%Y%m%d")

    url = (
        "https://www.boe.es/datosabiertos/api/"
        f"boe/sumario/{date_string}"
    )

    r = requests.get(
        url,
        headers=BOE_HEADERS,
        timeout=45
    )

    if r.status_code == 404:
        return []

    r.raise_for_status()
    payload = r.json()

    if str(payload.get("status", {}).get("code")) != "200":
        raise RuntimeError(
            "Respuesta no válida del BOE."
        )

    sumario = payload.get(
        "data", {}
    ).get("sumario", {})

    metadata = sumario.get("metadatos", {})
    published = metadata.get(
        "fecha_publicacion",
        date_string
    )

    publication_date = datetime.strptime(
        published,
        "%Y%m%d"
    ).date().isoformat()

    found = {}

    for diario in as_list(sumario.get("diario")):
        for section in as_list(
            diario.get("seccion")
        ):
            section_name = section.get("nombre", "")

            for department in as_list(
                section.get("departamento")
            ):
                department_name = department.get(
                    "nombre", ""
                )

                entries = []

                for epigraph in as_list(
                    department.get("epigrafe")
                ):
                    entries.extend(
                        as_list(epigraph.get("item"))
                    )

                entries.extend(
                    as_list(department.get("item"))
                )

                for item in entries:
                    external_id = item.get("identificador")
                    title = item.get("titulo")

                    if not external_id or not title:
                        continue

                    if not external_id.startswith("BOE-A-"):
                        continue

                    found[external_id] = {
                        "external_id": external_id,
                        "title": title,
                        "url": item.get("url_html", ""),
                        "section": section_name,
                        "department": department_name,
                        "publication_date": publication_date
                    }

    return list(found.values())


def classify(item):
    title = item["title"]

    content = (
        title + " "
        + item.get("section", "") + " "
        + item.get("department", "")
    ).lower()

    if any(x in content for x in (
        "deroga",
        "derogación",
        "queda sin efecto"
    )):
        update_type = "derogacion"

    elif any(x in content for x in (
        "modifica",
        "modificación",
        "se modifica"
    )):
        update_type = "modificacion"

    elif any(x in content for x in (
        "ley ",
        "real decreto",
        "decreto",
        "orden ",
        "resolución"
    )):
        update_type = "nueva_norma"

    else:
        update_type = "otro"

    sector = "General"

    sectors = [
        (
            ("tribut", "impuesto", "fiscal", "hacienda"),
            "Fiscal y financiero"
        ),
        (
            ("laboral", "trabajo", "empleo", "seguridad social"),
            "Laboral y recursos humanos"
        ),
        (
            ("sanidad", "sanitario", "medicamento", "salud"),
            "Sanitario"
        ),
        (
            ("medio ambiente", "ambiental", "residuo", "energía"),
            "Medio ambiente y energía"
        ),
        (
            ("protección de datos", "datos personales", "digital"),
            "Digital y protección de datos"
        ),
        (
            ("contratación", "contrato público", "subvención"),
            "Contratación y sector público"
        )
    ]

    for keywords, label in sectors:
        if any(word in content for word in keywords):
            sector = label
            break

    return {
        "summary": (
            "Registro automático basado en metadatos y título oficial. "
            "No se ha analizado el texto íntegro."
        ),
        "update_type": update_type,
        "status": "publicado",
        "impact_level": "por_determinar",
        "department": (
            item.get("department") or "Por determinar"
        ),
        "sector": sector,
        "explanation": (
            "Clasificación preliminar por palabras clave. "
            "El impacto jurídico debe comprobarse en el texto oficial."
        ),
        "recommended_action": (
            "Consultar la publicación oficial, revisar su ámbito "
            "de aplicación y verificar las fechas de entrada en vigor."
        ),
        "priority": "medium",
        "due_date": None,
        "analysis_method": "rules_without_paid_ai",
        "verified_full_text": False
    }


def exists(external_id):
    rows = db_get("legal_updates", {
        "select": "id",
        "external_id": f"eq.{external_id}",
        "limit": "1"
    })

    return bool(rows)


def process(item, jurisdiction, source):
    if exists(item["external_id"]):
        return False

    analysis = classify(item)

    record = {
        "external_id": item["external_id"],
        "title": item["title"][:4000],
        "summary": analysis["summary"],
        "content": "",
        "update_type": analysis["update_type"],
        "status": analysis["status"],
        "jurisdiction_id": jurisdiction["id"],
        "source_id": source["id"],
        "source_url": item["url"] or source["url"],
        "publication_date": item["publication_date"],
        "ai_analysis": analysis
    }

    inserted = db_insert("legal_updates", record)

    if not inserted:
        raise RuntimeError(
            "Supabase no devolvió el registro insertado."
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

    return True


def main():
    jurisdiction, source = configuration()

    run = db_insert("ingestion_runs", {
        "source_id": source["id"],
        "started_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "status": "running",
        "items_found": 0,
        "items_created": 0
    })[0]

    found_count = 0
    created_count = 0

    try:
        for offset in range(3):
            day = (
                datetime.now(timezone.utc)
                - timedelta(days=offset)
            )

            items = fetch_boe(day)

            found_count += len(items)

            logging.info(
                "BOE %s: %s publicaciones",
                day.date().isoformat(),
                len(items)
            )

            for item in items[:MAX_ITEMS]:
                if process(item, jurisdiction, source):
                    created_count += 1

                time.sleep(0.15)

        db_update(
            "ingestion_runs",
            {"id": f"eq.{run['id']}"},
            {
                "finished_at": datetime.now(
                    timezone.utc
                ).isoformat(),
                "status": "success",
                "items_found": found_count,
                "items_created": created_count
            }
        )

        db_update(
            "sources",
            {"id": f"eq.{source['id']}"},
            {
                "last_checked_at": datetime.now(
                    timezone.utc
                ).isoformat()
            }
        )

        logging.info(
            "Finalizado. Encontrados: %s. Creados: %s",
            found_count,
            created_count
        )

    except Exception as error:
        logging.exception("Error en la ingesta")

        db_update(
            "ingestion_runs",
            {"id": f"eq.{run['id']}"},
            {
                "finished_at": datetime.now(
                    timezone.utc
                ).isoformat(),
                "status": "error",
                "items_found": found_count,
                "items_created": created_count,
                "error_message": str(error)[:2000]
            }
        )

        raise


if __name__ == "__main__":
    main()


        
