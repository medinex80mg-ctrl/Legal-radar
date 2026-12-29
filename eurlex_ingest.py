"""Fail-closed EUR-Lex ingestion. Dry-run is the default; publication date is mandatory."""
import argparse, logging, os, re, time
from datetime import datetime, timedelta, timezone
import requests

ENDPOINT = "https://publications.europa.eu/webapi/rdf/sparql"
SPANISH = "http://publications.europa.eu/resource/authority/language/SPA"
HEADERS = {"User-Agent": "LEXUTORY/1.0", "Accept": "application/sparql-results+json"}
LOG = logging.getLogger("lexutory.eurlex")

def classify_celex(celex):
    m = re.match(r"^3(\d{4})([RLD])(\d+)$", (celex or "").strip(), re.I)
    if not m:
        return None
    return {"R": "reglamento", "L": "directiva", "D": "decision"}[m.group(2).upper()]

def official_publication_date(_binding):
    """No CELEX→OJ-act relationship has been validated; never infer from work_date_document."""
    return None

def build_query(cutoff, limit):
    return f"""
PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT DISTINCT ?work ?celex ?date ?title
WHERE {{
 ?work cdm:resource_legal_id_celex ?celex ;
       cdm:work_date_document ?date .
 FILTER(?date >= "{cutoff}"^^xsd:date)
 OPTIONAL {{
  ?expression cdm:expression_belongs_to_work ?work ;
    cdm:expression_uses_language <{SPANISH}> ;
    cdm:expression_title ?title .
 }}
}}
ORDER BY DESC(?date)
LIMIT {int(limit)}
"""

def fetch_documents(days=30, limit=100, session=requests):
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()
    response = session.post(ENDPOINT, data={"query": build_query(cutoff, limit)},
        headers=HEADERS, timeout=(20, 90))
    response.raise_for_status()
    bindings = response.json().get("results", {}).get("bindings", [])
    out, seen = [], set()
    for b in bindings:
        celex = b.get("celex", {}).get("value", "").strip()
        if not celex or celex in seen:
            continue
        seen.add(celex)
        out.append({
            "celex": celex,
            "document_date": b.get("date", {}).get("value", "")[:10],
            "title": b.get("title", {}).get("value", "").strip(),
            "uri": b.get("work", {}).get("value", ""),
            "document_type": classify_celex(celex),
            "publication_date": official_publication_date(b),
        })
    return out

def db_get(base, key, table, params):
    r = requests.get(f"{base}/rest/v1/{table}",
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Accept": "application/json"},
        params=params, timeout=30)
    r.raise_for_status()
    return r.json()

def db_insert(base, key, table, data):
    r = requests.post(f"{base}/rest/v1/{table}",
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "Prefer": "return=representation"},
        json=data, timeout=30)
    r.raise_for_status()
    return r.json()

def run(mode="dry-run", days=30, limit=100):
    base = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not base or not key:
        raise RuntimeError("Faltan SUPABASE_URL o SUPABASE_SERVICE_ROLE_KEY.")
    jurisdictions = db_get(base,key,"jurisdictions",{"select":"id,name,country_code","active":"eq.true"})
    sources = db_get(base,key,"sources",{"select":"id,name,url,jurisdiction_id","active":"eq.true"})
    eu = next((x for x in jurisdictions if (x.get("country_code") or "").upper() in ("EU","UE")
               or "unión europea" in (x.get("name") or "").lower()
               or "european union" in (x.get("name") or "").lower()), None)
    source = next((x for x in sources if "eur" in (x.get("name") or "").lower()
                   and "lex" in (x.get("name") or "").lower()), None)
    if not eu or not source:
        raise RuntimeError("No se encontró jurisdicción UE o fuente EUR-Lex activa.")
    items = fetch_documents(days, limit)
    created = rejected = 0
    for item in items:
        kind = item["document_type"]
        pubdate = item["publication_date"]
        if not kind or not pubdate:
            rejected += 1
            LOG.warning("RECHAZADO %s: clasificación CELEX no legislativa o fecha DOUE no acreditada", item["celex"])
            continue
        existing = db_get(base,key,"legal_updates",{"select":"id","external_id":f"eq.{item['celex']}","limit":"1"})
        if existing:
            continue
        if mode == "dry-run":
            LOG.info("DRY-RUN %s | %s | %s", item["celex"], pubdate, item["title"])
            continue
        record = {
            "external_id": item["celex"], "title": item["title"][:4000],
            "summary": "Metadatos oficiales EUR-Lex; texto íntegro no analizado.",
            "content": f"CELEX: {item['celex']}\\nFecha de documento (solo filtro): {item['document_date']}",
            "update_type": "nueva_norma", "status": "publicado",
            "jurisdiction_id": eu["id"], "source_id": source["id"],
            "source_url": f"https://eur-lex.europa.eu/legal-content/ES/TXT/?uri=CELEX:{item['celex']}",
            "publication_date": pubdate,
            "ai_analysis": {"method":"official_metadata_only","verified_full_text":False,
                            "celex":item["celex"],"document_type":kind}
        }
        db_insert(base,key,"legal_updates",record)
        created += 1
        time.sleep(0.15)
    LOG.info("EUR-Lex: encontrados=%d creados=%d rechazados=%d modo=%s",len(items),created,rejected,mode)
    return {"found":len(items),"created":created,"rejected":rejected}

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--mode",choices=("dry-run","write"),default=os.getenv("EURLEX_MODE","dry-run"))
    p.add_argument("--days",type=int,default=int(os.getenv("EURLEX_LOOKBACK_DAYS","30")))
    p.add_argument("--limit",type=int,default=int(os.getenv("EURLEX_MAX_ITEMS","100")))
    a=p.parse_args()
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    run(a.mode,a.days,a.limit)
