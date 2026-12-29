const DATA_URL = new URL("./data/legislation.json", document.baseURI);
const REQUIRED_FIELDS = ["id", "external_id", "title", "publication_date", "source", "source_url", "sector", "jurisdiction", "document_type", "summary", "verification_status"];
const VIEW_LABELS = { home: "Inicio", monitor: "Monitor legislativo", jurisprudence: "Jurisprudencia", saved: "Guardados", compliance: "Cumplimiento", reports: "Informes", settings: "Configuración" };
const MOBILE_VIEWS = { home: ["Inicio", "TU RADAR LEGISLATIVO"], current: ["Actualidad", "PUBLICACIONES RECIENTES"], search: ["Buscar", "BÚSQUEDA OFICIAL"], saved: ["Guardados", "PUBLICACIONES GUARDADAS"], profile: ["Perfil", "PREFERENCIAS LOCALES"] };
const state = { feed: { publications: [], sources: [], errors: [], fetched_at: null }, query: "", jurisdiction: "", documentType: "" };
let mobileView = "home";
let productMode = new URLSearchParams(location.search).get("product") === "app" ? "app" : "web";
document.body.classList.add(`product-${productMode}`);
const savedKey = "lexforum.saved.v1";
const preferenceKey = "lexforum.preferences.v1";
const seenPublicationsKey = "lexforum.seen-publications.v1";
const safeGet = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch (error) { console.error(`No se pudo leer ${key}`, error); return fallback; } };
const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
const savedIds = () => {
  const ids = safeGet(savedKey, []);
  return Array.isArray(ids) ? ids.filter((id) => typeof id === "string") : [];
};
const preferences = () => {
  const value = safeGet(preferenceKey, {});
  return {
    sectors: Array.isArray(value?.sectors) ? value.sectors : [],
    jurisdictions: Array.isArray(value?.jurisdictions) ? value.jurisdictions : [],
  };
};

function followedPublications() {
  const selected = preferences();
  if (!selected.sectors.length && !selected.jurisdictions.length) return state.feed.publications.slice(0, 5);
  return state.feed.publications.filter((item) =>
    (selected.jurisdictions.includes(item.jurisdiction)) ||
    (item.sector !== "No disponible" && selected.sectors.includes(item.sector))
  ).slice(0, 5);
}

function setView(view) {
  if (!VIEW_LABELS[view]) return;
  document.querySelectorAll(".view").forEach((section) => section.classList.toggle("active", section.id === `view-${view}`));
  document.querySelectorAll("[data-view]").forEach((button) => button.classList.toggle("active", button.dataset.view === view));
  document.getElementById("current-section").textContent = VIEW_LABELS[view];
  const menu = document.getElementById("mobile-web-menu");
  menu.hidden = true;
  document.getElementById("mobile-web-menu-toggle").setAttribute("aria-expanded", "false");
  if (view === "saved") renderSaved();
}

function setProductMode(mode, updateHistory = true) {
  if (mode !== "web" && mode !== "app") return;
  productMode = mode;
  document.body.classList.toggle("product-app", mode === "app");
  document.body.classList.toggle("product-web", mode === "web");
  if (updateHistory) {
    const url = new URL(location.href);
    url.searchParams.set("product", mode);
    history.pushState({ product: mode }, "", `${url.pathname}${url.search}${url.hash}`);
  }
  if (mode === "app") renderMobile();
}

function closeMobileWebMenu() {
  const menu = document.getElementById("mobile-web-menu");
  menu.hidden = true;
  document.getElementById("mobile-web-menu-toggle").setAttribute("aria-expanded", "false");
}

function validPublication(item) {
  if (!item || !REQUIRED_FIELDS.every((field) => typeof item[field] === "string" && item[field].trim())) return false;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(item.publication_date)) return false;
  const date = new Date(`${item.publication_date}T00:00:00Z`);
  if (Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== item.publication_date) return false;
  try {
    const url = new URL(item.source_url);
    if (url.protocol !== "https:" || url.username || url.password || (url.port && url.port !== "443")) return false;
    if (item.id.startsWith("boe:")) return (url.hostname === "boe.es" || url.hostname.endsWith(".boe.es")) && item.jurisdiction === "España";
    if (item.id.startsWith("eurlex:")) return url.hostname === "eur-lex.europa.eu" && item.jurisdiction === "Unión Europea";
  } catch (error) {
    return false;
  }
  return false;
}

function formatDate(value) {
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isNaN(date.getTime()) ? "No disponible" : new Intl.DateTimeFormat("es-ES", { dateStyle: "medium", timeZone: "UTC" }).format(date);
}

function formatTimestamp(value) {
  if (typeof value !== "string" || !value) return "No disponible";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "No disponible" : new Intl.DateTimeFormat("es-ES", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function renderPublication(item) {
  const isSaved = savedIds().includes(item.id);
  return `<article class="publication-card">
    <a class="publication-title" href="${escapeHtml(item.source_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.title)}</a>
    <div class="publication-actions"><button class="action-icon ${isSaved ? "saved" : ""}" data-save-id="${escapeHtml(item.id)}" aria-label="${isSaved ? "Quitar de guardados" : "Guardar publicación"}" title="${isSaved ? "Quitar de guardados" : "Guardar"}">${isSaved ? "★" : "☆"}</button></div>
    <div class="publication-meta"><span>Publicada: ${escapeHtml(formatDate(item.publication_date))}</span><span>${escapeHtml(item.source)}</span><span>${escapeHtml(item.jurisdiction)}</span><span>${escapeHtml(item.document_type)}</span><span>ID: ${escapeHtml(item.external_id)}</span></div>
    <p class="publication-summary">${escapeHtml(item.summary)}</p>
    <div class="publication-provenance"><span>Empresa/entidad: ${escapeHtml(item.related_entity ?? "No disponible")}</span><span>Incorporada: ${escapeHtml(formatTimestamp(item.incorporated_at))}</span><span>Comprobada: ${escapeHtml(formatTimestamp(item.last_checked_at))}</span></div>
    <div class="publication-extra"><span class="badge">Sector: ${escapeHtml(item.sector)}</span><span class="badge verified">${escapeHtml(item.verification_status)}</span></div>
  </article>`;
}

function filteredPublications() {
  const query = state.query.trim().toLocaleLowerCase("es");
  return state.feed.publications.filter((item) =>
    (!query || `${item.title} ${item.id ?? ""} ${item.source} ${item.summary}`.toLocaleLowerCase("es").includes(query)) &&
    (!state.jurisdiction || item.jurisdiction === state.jurisdiction) &&
    (!state.documentType || item.document_type === state.documentType)
  );
}

function renderList(element, publications, emptyMessage) {
  element.innerHTML = publications.length ? publications.map(renderPublication).join("") : `<div class="empty-state">${escapeHtml(emptyMessage)}</div>`;
}

function renderMonitor() {
  const publications = filteredPublications();
  renderList(document.getElementById("publication-list"), publications, "No hay publicaciones que coincidan. Si una fuente falla, se conserva el último catálogo válido.");
  document.getElementById("results-count").textContent = `${publications.length} ${publications.length === 1 ? "publicación" : "publicaciones"}`;
  const types = [...new Set(state.feed.publications.map((item) => item.document_type).filter((type) => type !== "No disponible"))].sort((a, b) => a.localeCompare(b, "es"));
  const select = document.getElementById("type-filter");
  const previous = state.documentType;
  select.innerHTML = '<option value="">Todos los tipos</option>' + types.map((type) => `<option value="${escapeHtml(type)}">${escapeHtml(type)}</option>`).join("");
  select.value = types.includes(previous) ? previous : "";
  state.documentType = select.value;
}

function renderHome() {
  const publications = state.feed.publications;
  const latestRun = Array.isArray(state.feed.runs) ? state.feed.runs[0] : null;
  document.getElementById("total-count").textContent = publications.length;
  document.getElementById("new-count").textContent = latestRun ? Number(latestRun.records_added ?? 0) : "—";
  document.getElementById("modified-count").textContent = latestRun ? Number(latestRun.records_modified ?? 0) : "—";
  document.getElementById("spain-count").textContent = publications.filter((item) => item.jurisdiction === "España").length;
  document.getElementById("eu-count").textContent = publications.filter((item) => item.jurisdiction === "Unión Europea").length;
  document.getElementById("saved-count").textContent = savedIds().length;
  renderList(document.getElementById("recent-list"), publications.slice(0, 5), "Aún no hay publicaciones oficiales en el catálogo. La actualización automática todavía no ha completado una ejecución.");
  renderChanges();
  const status = document.getElementById("feed-status");
  const timestamp = state.feed.fetched_at ? `Última actualización completa: ${new Date(state.feed.fetched_at).toLocaleString("es-ES")}.` : "No consta una actualización completa del catálogo.";
  const attempt = state.feed.last_attempt_at ? ` Último intento: ${new Date(state.feed.last_attempt_at).toLocaleString("es-ES")}.` : "";
  const errors = state.feed.errors ?? [];
  status.classList.toggle("error", errors.length > 0 || Boolean(state.fetchError));
  const freshCount = state.newPublicationCount ?? 0;
  status.textContent = `${timestamp}${attempt} ${errors.length ? `Incidencias: ${errors.map((failure) => failure.source).join(", ")}.` : `Fuentes disponibles: ${(state.feed.sources ?? []).filter((source) => source.status === "success").length} de ${(state.feed.sources ?? []).length}.`}${state.fetchError ? ` ${state.fetchError}` : ""}${freshCount ? ` ${freshCount} publicación(es) nueva(s) desde tu última visita.` : ""}`;
  const indicator = document.getElementById("source-indicator");
  const available = (state.feed.sources ?? []).filter((source) => source.status === "success").length;
  indicator.classList.toggle("error", errors.length > 0 || Boolean(state.fetchError));
  indicator.innerHTML = `<i></i> Fuentes: ${available}/${(state.feed.sources ?? []).length} disponibles`;
  renderSourceStatuses();
}

function renderSourceStatuses() {
  const container = document.getElementById("source-run-status");
  const sources = Array.isArray(state.feed.sources) ? state.feed.sources : [];
  container.innerHTML = sources.map((source) => {
    const status = source.status === "success" ? "Correcta" : source.status === "partial" ? "Parcial" : source.status === "error" ? "Error" : "Sin consulta";
    const lastAttempt = formatTimestamp(source.last_attempt_at);
    const lastSuccess = formatTimestamp(source.last_success);
    const error = source.last_error ? `<span class="source-error">${escapeHtml(source.last_error)}</span>` : "";
    return `<div class="source-run-item"><strong>${escapeHtml(source.name)} · ${escapeHtml(status)}</strong><small>Último intento: ${escapeHtml(lastAttempt)} · Última correcta: ${escapeHtml(lastSuccess)}</small>${typeof source.records_received === "number" ? `<small>Registros recibidos: ${source.records_received} · válidos: ${Number(source.records_valid ?? 0)}</small>` : ""}${error}</div>`;
  }).join("") || '<p class="source-foot">No hay intentos de sincronización registrados.</p>';
}

function renderChanges() {
  const container = document.getElementById("changes-list");
  const changes = Array.isArray(state.feed.changes) ? state.feed.changes.slice(0, 8) : [];
  if (!changes.length) {
    container.innerHTML = '<div class="empty-state">La ingesta todavía no ha registrado publicaciones nuevas ni cambios de metadatos.</div>';
    return;
  }
  const fieldLabels = {
    title: "titular",
    publication_date: "fecha",
    source_url: "enlace oficial",
    sector: "sector",
    jurisdiction: "jurisdicción",
    document_type: "tipo de documento",
    summary: "resumen",
    verification_status: "verificación",
  };
  container.innerHTML = changes.map((change) => {
    const publication = change.change_type === "publication";
    const changedFields = Array.isArray(change.changed_fields) ? change.changed_fields : [];
    const fields = changedFields.map((field) => fieldLabels[field] ?? "metadatos").join(", ");
    const kind = publication ? "Publicación nueva" : "Metadatos actualizados";
    const detectedAt = new Date(change.detected_at);
    const detectionDate = Number.isNaN(detectedAt.getTime()) ? "Fecha no disponible" : detectedAt.toLocaleString("es-ES");
    const href = typeof change.source_url === "string" && /^https:\/\//i.test(change.source_url)
      ? `<a href="${escapeHtml(change.source_url)}" target="_blank" rel="noopener noreferrer" aria-label="Abrir publicación oficial">Abrir fuente ↗</a>`
      : "";
    return `<article class="change-row"><div class="change-marker" aria-hidden="true">${publication ? "＋" : "↻"}</div><div class="change-copy"><div class="change-meta"><span>${escapeHtml(kind)}</span><span>${escapeHtml(change.source ?? "Fuente no disponible")}</span><span>${escapeHtml(detectionDate)}</span></div><strong>${escapeHtml(change.title ?? "Título no disponible")}</strong>${fields ? `<p>Campos modificados: ${escapeHtml(fields)}.</p>` : ""}</div>${href}</article>`;
  }).join("");
}

function renderSaved() {
  const ids = savedIds();
  renderList(document.getElementById("saved-list"), state.feed.publications.filter((item) => ids.includes(item.id)), "Todavía no has guardado publicaciones disponibles en este dispositivo.");
}

function mobileStatus() {
  const sources = Array.isArray(state.feed.sources) ? state.feed.sources : [];
  const errors = Array.isArray(state.feed.errors) ? state.feed.errors : [];
  const lastAttempt = state.feed.last_attempt_at
    ? `Último intento: ${new Date(state.feed.last_attempt_at).toLocaleString("es-ES")}.`
    : "No hay intentos de actualización registrados.";
  const lastSuccess = state.feed.fetched_at
    ? `Última actualización completa: ${new Date(state.feed.fetched_at).toLocaleString("es-ES")}.`
    : "No consta una actualización completa.";
  const available = sources.filter((source) => source.status === "success").length;
  const statusClass = errors.length || state.fetchError ? "mobile-feed-state error" : "mobile-feed-state";
  return `<div class="${statusClass}" role="status">${escapeHtml(lastAttempt)} ${escapeHtml(lastSuccess)} ${escapeHtml(`${available} de ${sources.length} fuentes respondieron correctamente.`)}${errors.length ? ` Incidencias: ${escapeHtml(errors.map((failure) => failure.source).join(", "))}.` : ""}${state.fetchError ? ` ${escapeHtml(state.fetchError)}` : ""}</div>`;
}

function renderMobileSearchResults() {
  const publications = filteredPublications();
  const list = document.getElementById("mobile-search-results");
  if (!list) return;
  list.innerHTML = publications.length
    ? publications.slice(0, 50).map(renderPublication).join("")
    : '<div class="empty-state">No hay publicaciones oficiales que coincidan.</div>';
  const count = document.getElementById("mobile-result-count");
  if (count) count.textContent = `${publications.length} ${publications.length === 1 ? "resultado" : "resultados"}`;
}

function renderMobile() {
  const content = document.getElementById("mobile-content");
  if (!content) return;
  const [title, eyebrow] = MOBILE_VIEWS[mobileView] ?? MOBILE_VIEWS.home;
  document.getElementById("mobile-screen-title").textContent = title;
  document.getElementById("mobile-eyebrow").textContent = eyebrow;
  document.querySelectorAll("[data-mobile-view]").forEach((tab) => tab.classList.toggle("active", tab.dataset.mobileView === mobileView));
  const publications = state.feed.publications;
  if (mobileView === "home") {
    const recent = followedPublications();
    const hasPreferences = preferences().sectors.length > 0 || preferences().jurisdictions.length > 0;
    content.innerHTML = `<section class="mobile-welcome"><p>Actualidad legislativa verificada</p><strong>Tu seguimiento, de un vistazo.</strong></section>
      <div class="mobile-summary"><div><span>Publicaciones</span><strong>${publications.length}</strong></div><div><span>España · BOE</span><strong>${publications.filter((item) => item.jurisdiction === "España").length}</strong></div><div><span>Guardados</span><strong>${savedIds().length}</strong></div></div>
      ${mobileStatus()}<div class="mobile-section-title">${hasPreferences ? "Según tus preferencias" : "Últimas publicaciones"}<button data-mobile-view="current">Ver actualidad</button></div>
      <div class="publication-list">${recent.length ? recent.map(renderPublication).join("") : `<div class="empty-state">${hasPreferences ? "No hay publicaciones oficiales que coincidan. Los sectores no disponibles no se infieren." : "El catálogo oficial está vacío. No se muestran datos de ejemplo."}</div>`}</div>`;
  } else if (mobileView === "current") {
    content.innerHTML = `${mobileStatus()}<div class="mobile-result-count">${publications.length} publicaciones en el catálogo</div>
      <div class="publication-list">${publications.length ? publications.map(renderPublication).join("") : '<div class="empty-state">No hay publicaciones disponibles en el catálogo oficial.</div>'}</div>
      <section class="mobile-jurisprudence"><div class="mobile-section-title">Jurisprudencia oficial</div><p>Consulta las resoluciones en los buscadores de los organismos judiciales.</p>
        <a href="https://www.poderjudicial.es/search/" target="_blank" rel="noopener noreferrer"><strong>CENDOJ</strong><span>Buscador de jurisprudencia del Poder Judicial ↗</span></a>
        <a href="https://hj.tribunalconstitucional.es/" target="_blank" rel="noopener noreferrer"><strong>Tribunal Constitucional</strong><span>Buscador de jurisprudencia constitucional ↗</span></a>
      </section>`;
  } else if (mobileView === "search") {
    const types = [...new Set(publications.map((item) => item.document_type).filter((type) => type !== "No disponible"))].sort((a, b) => a.localeCompare(b, "es"));
    content.innerHTML = `<div class="mobile-search"><input id="mobile-search" type="search" value="${escapeHtml(state.query)}" placeholder="Titular, identificador o fuente…" autocomplete="off" aria-label="Buscar publicaciones oficiales">
      <select id="mobile-jurisdiction" aria-label="Filtrar por jurisdicción"><option value="">Todas las jurisdicciones</option><option value="España">España</option><option value="Unión Europea">Unión Europea</option></select>
      <select id="mobile-type" aria-label="Filtrar por tipo"><option value="">Todos los tipos</option>${types.map((type) => `<option value="${escapeHtml(type)}">${escapeHtml(type)}</option>`).join("")}</select></div>
      <div class="mobile-result-count" id="mobile-result-count"></div><div class="publication-list" id="mobile-search-results"></div>`;
    document.getElementById("mobile-jurisdiction").value = state.jurisdiction;
    document.getElementById("mobile-type").value = state.documentType;
    renderMobileSearchResults();
  } else if (mobileView === "saved") {
    const saved = publications.filter((item) => savedIds().includes(item.id));
    content.innerHTML = `<p class="mobile-feed-state">Los guardados permanecen en este dispositivo; no se sincronizan con otros equipos.</p>
      <div class="publication-list">${saved.length ? saved.map(renderPublication).join("") : '<div class="empty-state">Aún no has guardado publicaciones disponibles.</div>'}</div>`;
  } else {
    const selected = preferences();
    const options = ["Tecnología", "Finanzas", "Sanidad", "Energía", "Medio ambiente", "Trabajo"];
    const sourceRows = (state.feed.sources ?? []).map((source) => `<p><strong>${escapeHtml(source.name)}</strong> · ${escapeHtml(source.status === "success" ? "Disponible" : source.status === "error" || source.status === "partial" ? "Con incidencias" : "Sin consulta registrada")}${source.last_success ? ` · última consulta correcta ${escapeHtml(new Date(source.last_success).toLocaleDateString("es-ES"))}` : ""}</p>`).join("");
    content.innerHTML = `<section class="mobile-profile-card"><h2>Jurisdicciones que sigues</h2><div class="mobile-interest-list">${["España", "Unión Europea"].map((jurisdiction) => `<label><input type="checkbox" name="mobile-jurisdiction" value="${escapeHtml(jurisdiction)}" ${selected.jurisdictions.includes(jurisdiction) ? "checked" : ""}>${escapeHtml(jurisdiction)}</label>`).join("")}</div></section>
      <section class="mobile-profile-card"><h2>Sectores de interés</h2><p>Solo se aplican cuando la fuente oficial facilita una clasificación; no se infiere impacto.</p><div class="mobile-interest-list">${options.map((sector) => `<label><input type="checkbox" name="mobile-sector" value="${escapeHtml(sector)}" ${selected.sectors.includes(sector) ? "checked" : ""}>${escapeHtml(sector)}</label>`).join("")}</div><button class="mobile-app-button" data-action="save-preferences">Guardar preferencias</button><div class="mobile-feedback" id="mobile-feedback" role="status"></div></section>
      <section class="mobile-profile-card"><h2>Estado de fuentes</h2>${sourceRows || "<p>No hay estado de fuente disponible.</p>"}${mobileStatus()}</section>
      <section class="mobile-profile-card"><h2>Alertas en este dispositivo</h2><p>Las notificaciones locales se generan al abrir o actualizar el catálogo. No hay envío push en segundo plano.</p><button class="mobile-app-button" data-action="enable-notifications">${"Notification" in window && Notification.permission === "granted" ? "Notificaciones activas" : "Activar notificaciones"}</button></section>`;
  }
}

function setMobileView(view) {
  if (!MOBILE_VIEWS[view]) return;
  mobileView = view;
  renderMobile();
}

function renderAll() {
  renderHome();
  renderMonitor();
  if (document.getElementById("view-saved").classList.contains("active")) renderSaved();
  renderMobile();
}

function toggleSaved(id) {
  const ids = savedIds();
  const next = ids.includes(id) ? ids.filter((savedId) => savedId !== id) : [...ids, id];
  localStorage.setItem(savedKey, JSON.stringify(next));
  renderAll();
}

async function loadFeed() {
  const status = document.getElementById("feed-status");
  state.fetchError = "";
  status.textContent = "Consultando el catálogo publicado…";
  renderMobile();
  try {
    const response = await fetch(DATA_URL, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const feed = await response.json();
    if (!feed || !Array.isArray(feed.publications)) throw new Error("Formato de catálogo no válido");
    state.feed = { ...feed, publications: feed.publications.filter(validPublication) };
    state.fetchError = "";
    const freshPublications = trackNewPublications(state.feed.publications);
    state.newPublicationCount = freshPublications.length;
    if (state.feed.publications.length !== feed.publications.length) console.error("Se omitieron registros incompletos del catálogo.");
    renderAll();
    if (freshPublications.length) {
      notifyNewPublications(freshPublications).catch((error) => console.error("No se pudo mostrar la notificación local.", error));
    }
  } catch (error) {
    console.error("No se pudo cargar el catálogo oficial.", error);
    state.fetchError = "No se pudo consultar el catálogo publicado; se conserva la información ya cargada.";
    renderAll();
    status.classList.add("error");
  }
}

function trackNewPublications(publications) {
  const priorIds = safeGet(seenPublicationsKey, null);
  const seenIds = Array.isArray(priorIds) ? priorIds : null;
  const fresh = seenIds === null ? [] : publications.filter((item) => !seenIds.includes(item.id));
  try {
    const ids = new Set([...(seenIds ?? []), ...publications.map((item) => item.id)]);
    localStorage.setItem(seenPublicationsKey, JSON.stringify([...ids].slice(-5000)));
  } catch (error) {
    console.error("No se pudo guardar el historial local de publicaciones vistas.", error);
  }
  return fresh;
}

async function notifyNewPublications(publications) {
  if (!("Notification" in window) || Notification.permission !== "granted" || !("serviceWorker" in navigator)) return;
  const latest = publications[0];
  const registration = await navigator.serviceWorker.ready;
  await registration.showNotification(
    publications.length === 1 ? "Nueva publicación oficial" : `${publications.length} publicaciones oficiales nuevas`,
    {
      body: latest.title,
      icon: new URL("./assets/icon-192.png", document.baseURI).href,
      tag: latest.id,
      data: { url: latest.source_url },
    },
  );
}

function applyPreferences() {
  const selected = preferences();
  document.querySelectorAll('input[name="sector"]').forEach((input) => { input.checked = selected.sectors.includes(input.value); });
  document.querySelectorAll('input[name="jurisdiction"]').forEach((input) => { input.checked = selected.jurisdictions.includes(input.value); });
}

async function requestNotifications(feedback, button) {
  if (!("Notification" in window)) {
    feedback.textContent = "Este navegador no admite notificaciones web.";
    return;
  }
  try {
    const permission = await Notification.requestPermission();
    feedback.textContent = permission === "granted"
      ? "Permiso concedido. Se avisará cuando abras o actualices el catálogo; no hay alertas push en segundo plano."
      : "No se concedió permiso para notificaciones.";
    if (permission === "granted") {
      button.disabled = true;
      button.textContent = "Notificaciones activas";
    }
  } catch (error) {
    console.error("No se pudo solicitar permiso de notificaciones.", error);
    feedback.textContent = "No se pudo solicitar el permiso de notificaciones.";
  }
}

function downloadReport() {
  const rows = filteredPublications();
  const content = `LEXFORUM — Informe de publicaciones oficiales\nGenerado: ${new Date().toLocaleString("es-ES")}\nCatálogo consultado: ${state.feed.fetched_at ?? "No disponible"}\n\n${rows.map((item) => [
    item.title, `Fecha: ${item.publication_date}`, `Fuente: ${item.source}`, `Enlace: ${item.source_url}`,
    `Jurisdicción: ${item.jurisdiction}`, `Tipo: ${item.document_type}`, `Sector relacionado: ${item.sector}`,
    `Verificación: ${item.verification_status}`, `Resumen: ${item.summary}`
  ].join("\n")).join("\n\n---\n\n")}\n\nMetadatos oficiales; no constituye asesoramiento jurídico.`;
  const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "lexforum-informe.txt";
  link.click();
  URL.revokeObjectURL(link.href);
}

document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => setView(button.dataset.view)));
document.querySelectorAll("[data-open-view]").forEach((button) => button.addEventListener("click", () => setView(button.dataset.openView)));
document.getElementById("refresh-button").addEventListener("click", loadFeed);
document.getElementById("search-input").addEventListener("input", (event) => { state.query = event.target.value; renderMonitor(); });
document.getElementById("jurisdiction-filter").addEventListener("change", (event) => { state.jurisdiction = event.target.value; renderMonitor(); });
document.getElementById("type-filter").addEventListener("change", (event) => { state.documentType = event.target.value; renderMonitor(); });
document.getElementById("export-button").addEventListener("click", downloadReport);
document.getElementById("report-button").addEventListener("click", downloadReport);
document.getElementById("preferences-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const sectors = [...document.querySelectorAll('input[name="sector"]:checked')].map((input) => input.value);
  const jurisdictions = [...document.querySelectorAll('input[name="jurisdiction"]:checked')].map((input) => input.value);
  try {
    localStorage.setItem(preferenceKey, JSON.stringify({ sectors, jurisdictions }));
    document.getElementById("settings-feedback").textContent = "Preferencias guardadas en este dispositivo.";
  } catch (error) {
    console.error("No se pudieron guardar las preferencias.", error);
    document.getElementById("settings-feedback").textContent = "No se pudieron guardar las preferencias en este dispositivo.";
  }
});
document.getElementById("notification-button").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const feedback = document.getElementById("settings-feedback");
  await requestNotifications(feedback, button);
});
document.getElementById("mobile-web-menu-toggle").addEventListener("click", (event) => {
  const menu = document.getElementById("mobile-web-menu");
  menu.hidden = !menu.hidden;
  event.currentTarget.setAttribute("aria-expanded", String(!menu.hidden));
});
document.addEventListener("click", (event) => {
  const productSwitch = event.target.closest("[data-product]");
  if (productSwitch) setProductMode(productSwitch.dataset.product);
  const mobileTab = event.target.closest("[data-mobile-view]");
  if (mobileTab) setMobileView(mobileTab.dataset.mobileView);
  const action = event.target.closest("[data-action]");
  if (action?.dataset.action === "refresh") loadFeed();
  if (action?.dataset.action === "save-preferences") {
    const sectors = [...document.querySelectorAll('input[name="mobile-sector"]:checked')].map((input) => input.value);
    const jurisdictions = [...document.querySelectorAll('input[name="mobile-jurisdiction"]:checked')].map((input) => input.value);
    try {
      localStorage.setItem(preferenceKey, JSON.stringify({ sectors, jurisdictions }));
      document.getElementById("mobile-feedback").textContent = "Intereses guardados en este dispositivo.";
    } catch (error) {
      console.error("No se pudieron guardar los intereses.", error);
      document.getElementById("mobile-feedback").textContent = "No se pudieron guardar los intereses en este dispositivo.";
    }
  }
  if (action?.dataset.action === "enable-notifications") {
    requestNotifications(document.getElementById("mobile-feedback"), action);
  }
  const button = event.target.closest("[data-save-id]");
  if (button) toggleSaved(button.dataset.saveId);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeMobileWebMenu();
});
window.addEventListener("popstate", () => {
  const mode = new URLSearchParams(location.search).get("product") === "app" ? "app" : "web";
  setProductMode(mode, false);
});
document.addEventListener("input", (event) => {
  if (event.target.id === "mobile-search") {
    state.query = event.target.value;
    renderMobileSearchResults();
  }
});
document.addEventListener("change", (event) => {
  if (event.target.id === "mobile-jurisdiction") {
    state.jurisdiction = event.target.value;
    renderMobileSearchResults();
  }
  if (event.target.id === "mobile-type") {
    state.documentType = event.target.value;
    renderMobileSearchResults();
  }
});
applyPreferences();
document.querySelectorAll("[data-view]").forEach((button) => button.classList.toggle("active", button.dataset.view === "home"));
if ("Notification" in window && Notification.permission === "granted") {
  const notificationButton = document.getElementById("notification-button");
  notificationButton.disabled = true;
  notificationButton.textContent = "Notificaciones activas";
}
loadFeed();
renderMobile();
if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
  navigator.serviceWorker.register(new URL("./service-worker.js", document.baseURI)).catch((error) => console.error("No se pudo registrar el service worker.", error));
}
