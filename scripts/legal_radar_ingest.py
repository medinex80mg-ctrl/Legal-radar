
import os
import json
import time
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
OPENAI_KEY = os.environ["OPENAI_API_KEY"]
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json"
}

def db_get(table, params):
    r = requests.get(
        f"{SUPABASE_URL}/rest/v1/{table}",
        headers=HEADERS,
        params=params,
        timeout=30
    )
    r.raise_for_status()
    return r.json()

def db_insert(table, data):
    r = requests.post(
        f"{SUPABASE_URL}/rest/v1/{table}",
        headers={**HEADERS, "Prefer": "return=representation"},
        json=data,
        timeout=30
    )
    r.raise_for_status()
    return r.json()

def get_configuration():
    jurisdictions = db_get(
        "jurisdictions",
        {"select": "id,country_code", "active": "eq.true"}
    )
    sources = db_get(
        "sources",
        {"select": "id,name,url,jurisdiction_id", "active": "eq.true"}
    )

    es = next(
        (x for x in jurisdictions if x["country_code"] == "ES"),
        None
    )
    boe = next(
        (x for x in sources if "boe" in x["name"].lower()),
        None
    )

    if not es or not boe:
        raise RuntimeError(
            "No se encuentra la jurisdicción ES o la fuente BOE en Supabase."
        )

    return es, boe

def extract_items(node, section="", department=""):
    found = []

    if isinstance(node, dict):
        if "nombre" in node and "seccion" in str(node.get("nombre", "")).lower():
            section = node.get("nombre", section)

        if "departamento" in node and isinstance(node["departamento"], dict):
            department = node["departamento"].get("nombre", department)

        if "identificador" in node and "titulo" in node:
            found.append({
                "external_id": str(node["identificador"]),
                "title": str(node["titulo"]),
                "url": node.get("url_html", ""),
                "section": section,
                "department": department
            })

        for key, value in node.items():
            if key == "seccion" and isinstance(value, list):
                for section_item in value:
                    current_section = section_item.get("nombre", section)
                    found.extend(
                        extract_items(section_item, current_section, department)
                    )
            elif key == "departamento":
                if isinstance(value, list):
                    for dep in value:
                        current_department = dep.get("nombre", department)
                        found.extend(
                            extract_items(dep, section, current_department)
                        )
                elif isinstance(value, dict):
                    current_department = value.get("nombre", department)
                    found.extend(
                        extract_items(value, section, current_department)
                    )
            elif key not in ("seccion", "departamento"):
                found.extend(extract_items(value, section, department))

    elif isinstance(node, list):
        for item in node:
            found.extend(extract_items(item, section, department))

    return found

def fetch_boe(date_value):
    url = (
        "https://www.boe.es/datosabiertos/api/boe/sumario/"
        + date_value.strftime("%Y%m%d")
    )
    r = requests.get(
        url,
        headers={"Accept": "application/json"},
        timeout=45
    )

    if r.status_code == 404:
        logging.info("No hay sumario BOE para %s", date_value.date())
        return []

    r.raise_for_status()
    payload = r.json()

    if str(payload.get("status", {}).get("code", "")) != "200":
        raise RuntimeError("Respuesta BOE no válida")

    return extract_items(payload.get("data", {}))

def analyse_with_ai(item):
    prompt = f"""
Analiza esta publicación legislativa oficial.

Título: {item['title']}
Sección: {item.get('section', '')}
Departamento: {item.get('department', '')}
Identificador: {item['external_id']}

Devuelve JSON con estas claves:
summary: resumen objetivo en español.
update_type: nueva_norma, modificacion, derogacion u otro.
status: publicado.
impact_level: alto, medio o bajo.
department: departamento empresarial afectado.
sector: sector económico afectado.
explanation: explicación del posible impacto.
recommended_action: acción de seguimiento recomendada.
priority: critical, high, medium o low.
due_date: fecha YYYY-MM-DD o null.

No inventes obligaciones, fechas ni efectos jurídicos.
Si no hay información suficiente, indícalo expresamente.
No presentes el análisis como asesoramiento jurídico definitivo.
"""

    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENAI_KEY}",
            "Content-Type": "application/json"
        },
        json={
            "model": OPENAI_MODEL,
            "messages": [
                {
                    "role": "system",
                    "content": "Eres un analista de inteligencia regulatoria."
                },
                {"role": "user", "content": prompt}
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.1
        },
        timeout=90
    )
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    return json.loads(content)

def already_exists(external_id):
    rows = db_get(
        "legal_updates",
        {
            "select": "id",
            "external_id": f"eq.{external_id}",
            "limit": "1"
        }
    )
    return bool(rows)

def process_item(item, jurisdiction, source):
    external_id = item["external_id"]

    if not external_id or already_exists(external_id):
        return False

    analysis = analyse_with_ai(item)

    legal_record = {
        "external_id": external_id,
        "title": item["title"][:4000],
        "summary": analysis.get("summary", ""),
        "content": "",
        "update_type": analysis.get("update_type", "otro"),
        "status": analysis.get("status", "publicado"),
        "jurisdiction_id": jurisdiction["id"],
        "source_id": source["id"],
        "source_url": item.get("url") or source["url"],
        "publication_date": datetime.now(timezone.utc).date().isoformat(),
        "ai_analysis": analysis
    }

    inserted = db_insert("legal_updates", legal_record)
    legal_id = inserted[0]["id"]

    db_insert("impact_assessments", {
        "legal_update_id": legal_id,
        "department": analysis.get("department", "Por determinar"),
        "sector": analysis.get("sector", "Por determinar"),
        "impact_level": analysis.get("impact_level", "medio"),
        "explanation": analysis.get("explanation", ""),
        "recommended_action": analysis.get("recommended_action", "")
    })

    priority = analysis.get("priority", "medium")
    if priority in ("critical", "high"):
        db_insert("alerts", {
            "legal_update_id": legal_id,
            "title": item["title"][:500],
            "message": analysis.get("explanation", ""),
            "priority": priority,
            "due_date": analysis.get("due_date"),
            "status": "open"
        })

    return True

def main():
    jurisdiction, source = get_configuration()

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
        # Revisar los últimos tres días para recuperar publicaciones
        # que pudieran no haberse procesado en una ejecución anterior.
        for days_ago in range(3):
            date_value = datetime.now(timezone.utc) - timedelta(days=days_ago)
            items = fetch_boe(date_value)
            found += len(items)

            # Primera fase: limitar el análisis por ejecución.
            for item in items[:15]:
                if process_item(item, jurisdiction, source):
                    created += 1
                time.sleep(0.3)

        db_insert("ingestion_runs", {
            "id": run["id"],
            "source_id": source["id"],
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "status": "success",
            "items_found": found,
            "items_created": created
        })

        logging.info("Finalizado. Encontrados: %s. Creados: %s", found, created)

    except Exception as error:
        logging.exception("Error durante la ingesta")
        requests.patch(
            f"{SUPABASE_URL}/rest/v1/ingestion_runs",
            headers=HEADERS,
            params={"id": f"eq.{run['id']}"},
            json={
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "status": "error",
                "items_found": found,
                "items_created": created,
                "error_message": str(error)[:2000]
            },
            timeout=30
        )
        raise

if __name__ == "__main__":
    main()
