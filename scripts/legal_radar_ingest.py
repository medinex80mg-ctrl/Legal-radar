
import os
import json
import logging
import time
from datetime import datetime, timedelta, timezone

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BASE = os.environ["SUPABASE_URL"].rstrip("/")
KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
OPENAI_KEY = os.environ["OPENAI_API_KEY"]
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

H = {
    "apikey": KEY,
    "Authorization": f"Bearer {KEY}",
    "Content-Type": "application/json"
}
def db_get(table, params):
    r = requests.get(
        f"{BASE}/rest/v1/{table}",
        headers=H,
        params=params,
        timeout=30
    )

    if not r.ok:
        print("SUPABASE ERROR:", r.status_code, r.text[:2000])

    r.raise_for_status()
    return r.json()

    

def db_insert(table, data):
    r = requests.post(
        f"{BASE}/rest/v1/{table}",
        headers={**H, "Prefer": "return=representation"},
        json=data, timeout=30
    )
    r.raise_for_status()
    return r.json()

def db_update(table, params, data):
    r = requests.patch(
        f"{BASE}/rest/v1/{table}",
        headers=H, params=params, json=data, timeout=30
    )
    r.raise_for_status()
    return r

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

    es = next((x for x in jurisdictions
               if x["country_code"] == "ES"), None)
    boe = next((x for x in sources
                if "boe" in x["name"].lower()), None)

    if not es or not boe:
        raise RuntimeError("No se encuentra España o la fuente BOE en Supabase.")

    return es, boe

def fetch_boe(day):
    date_string = day.strftime("%Y%m%d")
    url = f"https://www.boe.es/datosabiertos/api/boe/sumario/{date_string}"

    r = requests.get(url, headers={"Accept": "application/json"}, timeout=45)

    if r.status_code == 404:
        return [], day.date().isoformat()

    r.raise_for_status()
    payload = r.json()

    if str(payload.get("status", {}).get("code")) != "200":
        raise RuntimeError("El BOE ha devuelto una respuesta no válida.")

    sumario = payload.get("data", {}).get("sumario", {})
    metadata = sumario.get("metadatos", {})
    published = metadata.get("fecha_publicacion", date_string)

    publication_date = datetime.strptime(
        published, "%Y%m%d"
    ).date().isoformat()

    found = []

    for diario in as_list(sumario.get("diario")):
        for section in as_list(diario.get("seccion")):
            section_name = section.get("nombre", "")

            for department in as_list(section.get("departamento")):
                department_name = department.get("nombre", "")

                for epigraph in as_list(department.get("epigrafe")):
                    for item in as_list(epigraph.get("item")):
                        external_id = item.get("identificador")
                        title = item.get("titulo")

                        if not external_id or not title:
                            continue

                        # Primera fase: disposiciones del BOE,
                        # no anuncios ni publicaciones BORME.
                        if not external_id.startswith("BOE-A-"):
                            continue

                        found.append({
                            "external_id": external_id,
                            "title": title,
                            "url": item.get("url_html", ""),
                            "section": section_name,
                            "department": department_name,
                            "publication_date": publication_date
                        })

                # Algunas entradas pueden estar directamente
                # dentro del departamento, sin epígrafe.
                for item in as_list(department.get("item")):
                    external_id = item.get("identificador")
                    title = item.get("titulo")

                    if external_id and title and external_id.startswith("BOE-A-"):
                        found.append({
                            "external_id": external_id,
                            "title": title,
                            "url": item.get("url_html", ""),
                            "section": section_name,
                            "department": department_name,
                            "publication_date": publication_date
                        })

    return found, publication_date

def analyse(item):
    prompt = f"""
Analiza esta publicación del Boletín Oficial del Estado.

Título: {item['title']}
Sección: {item['section']}
Departamento: {item['department']}
Fecha: {item['publication_date']}
Identificador: {item['external_id']}

Devuelve exclusivamente un JSON con:
summary, update_type, status, impact_level, department,
sector, explanation, recommended_action, priority, due_date.

update_type: nueva_norma, modificacion, derogacion u otro.
impact_level: alto, medio, bajo o por_determinar.
priority: critical, high, medium o low.
due_date: fecha YYYY-MM-DD o null.

No inventes obligaciones, fechas, modificaciones ni derogaciones.
Distingue entre lo que dice el título y lo que se ha comprobado
en el texto. Si falta información, indícalo.
No presentes el análisis como dictamen jurídico definitivo.
"""

    r = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENAI_KEY}",
            "Content-Type": "application/json"
        },
        json={
            "model": MODEL,
            "messages": [
                {"role": "system", "content": "Analista de inteligencia regulatoria."},
                {"role": "user", "content": prompt}
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.1
        },
        timeout=90
    )
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])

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

    analysis = analyse(item)

    record = {
        "external_id": item["external_id"],
        "title": item["title"][:4000],
        "summary": analysis.get("summary", ""),
        "content": "",
        "update_type": analysis.get("update_type", "otro"),
        "status": analysis.get("status", "publicado"),
        "jurisdiction_id": jurisdiction["id"],
        "source_id": source["id"],
        "source_url": item["url"] or source["url"],
        "publication_date": item["publication_date"],
        "ai_analysis": analysis
    }

    inserted = db_insert("legal_updates", record)
    legal_id = inserted[0]["id"]

    db_insert("impact_assessments", {
        "legal_update_id": legal_id,
        "department": analysis.get("department") or "Por determinar",
        "sector": analysis.get("sector") or "Por determinar",
        "impact_level": analysis.get("impact_level") or "por_determinar",
        "explanation": analysis.get("explanation", ""),
        "recommended_action": analysis.get("recommended_action", "")
    })

    priority = analysis.get("priority")
    due_date = analysis.get("due_date")

    if priority in ("critical", "high"):
        alert = {
            "legal_update_id": legal_id,
            "title": item["title"][:500],
            "message": analysis.get("explanation", ""),
            "priority": priority,
            "status": "open"
        }
        if due_date:
            alert["due_date"] = due_date
        db_insert("alerts", alert)

    return True

def main():
    jurisdiction, source = configuration()

    run = db_insert("ingestion_runs", {
        "source_id": source["id"],
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "running",
        "items_found": 0,
        "items_created": 0
    })[0]

    found_count = 0
    created_count = 0

    try:
        for offset in range(3):
            day = datetime.now(timezone.utc) - timedelta(days=offset)
            items, _ = fetch_boe(day)
            found_count += len(items)

            for item in items[:15]:
                if process(item, jurisdiction, source):
                    created_count += 1
                time.sleep(0.3)

        db_update("ingestion_runs", {"id": f"eq.{run['id']}"}, {
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "status": "success",
            "items_found": found_count,
            "items_created": created_count
        })

        db_update("sources", {"id": f"eq.{source['id']}"}, {
            "last_checked_at": datetime.now(timezone.utc).isoformat()
        })

        logging.info("Encontrados: %s. Creados: %s",
                     found_count, created_count)

    except Exception as error:
        logging.exception("Error en la ingesta")

        db_update("ingestion_runs", {"id": f"eq.{run['id']}"}, {
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "status": "error",
            "items_found": found_count,
            "items_created": created_count,
            "error_message": str(error)[:2000]
        })
        raise

if __name__ == "__main__":
    main()
