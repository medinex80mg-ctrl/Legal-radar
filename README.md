# LEXFORUM

LEXFORUM is a static legislative-monitoring application backed by a scheduled collector for BOE and EUR-Lex metadata. Desktop and mobile browsers open the complete Web workspace, including all modules; its mobile section menu keeps every Web view available. The five-tab App remains a separate experience and can be opened from the mobile Web header or by installing the PWA. Both use the same official catalogue. Records retain source links, official identifiers, incorporation/check timestamps, and explicit verification status; summaries describe metadata only and do not claim to be legal advice or full-text analysis.

## Run locally

Serve the repository root over HTTP so the service worker and catalog can load:

```sh
python -m http.server 8000
```

Open `http://localhost:8000`. No paid AI, API key, or JavaScript package is required. Favorites and sector preferences stay in local browser storage.

## Official catalogue

Run `python scripts/collect_official_sources.py` to query the BOE Open Data API and the EU Publications Office CELLAR SPARQL endpoint. The collector updates `data/legislation.json`, validates required provenance fields and source hosts, retries transient HTTP/network errors, deduplicates by official identifier, detects new publications and metadata changes, records per-source attempts/results, and keeps prior valid records when a source is unavailable. The catalogue's `fetched_at` advances only after a fully successful run; `last_attempt_at` and per-source `last_success` distinguish attempts from successful updates. It exits unsuccessfully only when every source query fails. Run its offline tests with:

```sh
python -m unittest discover -s tests -v
```

GitHub Actions runs the collector daily and commits changes to the catalogue; the Pages and catalogue workflows run the offline test suite before publishing or collecting. The `Refresh official legislation catalogue` workflow needs `contents: write`, which is declared in the workflow. The existing Supabase ingestion workflow is separate and still requires `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` repository secrets.

## GitHub Pages and PWA

The Pages workflow publishes the repository root. App assets, catalog paths, manifest scope, and service-worker registration are relative, so they work from a project subpath as well as a domain root. Configure GitHub Pages to use GitHub Actions. The service worker caches the application shell and serves the last successful response when a later fetch fails. In the mobile browser, Web is the default; the header switches to the independent App experience. Installing the PWA starts in App mode (`?product=app`); App includes a switch back to Web. This PWA is not a native Android APK. Browser installation and notifications depend on browser support and secure-context hosting; push delivery is not configured.

## Jurisprudencia española

The Jurisprudencia module links directly to the official CENDOJ/Poder Judicial and Tribunal Constitucional search portals. These are outbound links: LEXFORUM does not scrape, cache, or claim to search or index court decisions. Users perform the query and review the source document on the official portal.

## Optional AI provider

`scripts/ai_provider.py` provides an optional server-side adapter for OpenAI-compatible chat APIs. It is disabled unless `AI_PROVIDER=openai-compatible` and `AI_API_URL`, `AI_API_KEY`, and `AI_MODEL` are configured in a trusted server environment. The static browser app never receives the API key, does not call the adapter, and works without AI. AI results are labeled automated and not legal advice; the provider must still be independently evaluated before production use.

## Optional Supabase

Apply `supabase/migrations/202612280001_initial_schema.sql` to a Supabase project before using the existing database ingestion workflow. It creates the data model, seeds Spain/BOE and EU/EUR-Lex, enables row-level security, and restricts personal records to their owner. Never expose the service-role key to the browser. The public static app does not currently use Supabase authentication or synchronization.

## Current boundaries

BOE and EUR-Lex are the only automated collectors implemented. CENDOJ and the Tribunal Constitucional are official outbound search links, not synchronized jurisprudence integrations. Other jurisdictions, regional gazettes, company profiles, synchronized alerts, subscriptions, production AI analysis, and native Android packaging are not implemented. Browser notifications are local and run only when the app loads or refreshes; background push delivery is not configured. Sector impact is reported as unavailable unless an official source supplies it. A native Android release additionally needs a Capacitor/native project, signing credentials, and Play distribution setup.
