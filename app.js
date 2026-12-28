const DATA_URL = new URL("./data/legislation.json", document.baseURI);
const REQUIRED_FIELDS = ["title", "publication_date", "source", "source_url", "sector", "jurisdiction", "document_type", "summary", "verification_status"];
const VIEW_LABELS = { home: "Inicio", monitor: "Monitor legislativo", saved: "Guardados", compliance: "Cumplimiento", reports: "Informes", settings: "Configuración" };
const state = { feed: { publications: [], sources: [], errors: [], fetched_at: null }, query: "", jurisdiction: "", documentType: "" };
const savedKey = "lexforum.saved.v1";
const preferenceKey = "lexforum.preferences.v1";
const seenPublicationsKey = "lexforum.seen-publications.v1";
const safeGet = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch (error) { console.error(`No se pudo leer ${key}`, error); return fallback; } };
const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
const savedIds = () => safeGet(savedKey, []);

function setView(view) {
  if (!VIEW_LABELS[view]) return;
  document.querySelectorAll(".view").forEach((section) => section.classList.toggle("active", section.id === `view-${view}`));
  document.querySelectorAll("[data-view]").forEach((button) => button.classList.toggle("active", button.dataset.view === view));
  document.getElementById("current-section").textContent = VIEW_LABELS[view];
  if (view === "saved") renderSaved();
}

function validPublication(item) {
  return item && REQUIRED_FIELDS.every((field) => typeof item[field] === "string" && item[field].trim()) &&
    /^\d{4}-\d{2}-\d{2}$/.test(item.publication_date) &&
    /^https:\/\//i.test(item.source_url);
}

function formatDate(value) {
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isNaN(date.getTime()) ? "No disponible" : new Intl.DateTimeFormat("es-ES", { dateStyle: "medium", timeZone: "UTC" }).format(date);
}

function renderPublication(item) {
  const isSaved = savedIds().includes(item.id);
  return `<article class="publication-card">
    <a class="publication-title" href="${escapeHtml(item.source_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.title)}</a>
    <div class="publication-actions"><button class="action-icon ${isSaved ? "saved" : ""}" data-save-id="${escapeHtml(item.id)}" aria-label="${isSaved ? "Quitar de guardados" : "Guardar publicación"}" title="${isSaved ? "Quitar de guardados" : "Guardar"}">${isSaved ? "★" : "☆"}</button></div>
    <div class="publication-meta"><span>${escapeHtml(formatDate(item.publication_date))}</span><span>${escapeHtml(item.source)}</span><span>${escapeHtml(item.jurisdiction)}</span><span>${escapeHtml(item.document_type)}</span></div>
    <p class="publication-summary">${escapeHtml(item.summary)}</p>
    <div class="publication-extra"><span class="badge">${escapeHtml(item.sector)}</span><span class="badge verified">${escapeHtml(item.verification_status)}</span></div>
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
  document.getElementById("total-count").textContent = publications.length;
  document.getElementById("spain-count").textContent = publications.filter((item) => item.jurisdiction === "España").length;
  document.getElementById("eu-count").textContent = publications.filter((item) => item.jurisdiction === "Unión Europea").length;
  document.getElementById("saved-count").textContent = savedIds().length;
  renderList(document.getElementById("recent-list"), publications.slice(0, 5), "Aún no hay publicaciones oficiales en el catálogo. La actualización automática todavía no ha completado una ejecución.");
  renderChanges();
  const status = document.getElementById("feed-status");
  const timestamp = state.feed.fetched_at ? `Última ejecución: ${new Date(state.feed.fetched_at).toLocaleString("es-ES")}.` : "El catálogo aún no registra una ejecución.";
  const errors = state.feed.errors ?? [];
  status.classList.toggle("error", errors.length > 0);
  const freshCount = state.newPublicationCount ?? 0;
  status.textContent = `${timestamp} ${errors.length ? `Incidencias: ${errors.map((failure) => failure.source).join(", ")}.` : `Fuentes consultadas: ${(state.feed.sources ?? []).filter((source) => source.status === "success").length}.`}${freshCount ? ` ${freshCount} publicación(es) nueva(s) desde tu última visita.` : ""}`;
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

function renderAll() {
  renderHome();
  renderMonitor();
  if (document.getElementById("view-saved").classList.contains("active")) renderSaved();
}

function toggleSaved(id) {
  const ids = savedIds();
  const next = ids.includes(id) ? ids.filter((savedId) => savedId !== id) : [...ids, id];
  localStorage.setItem(savedKey, JSON.stringify(next));
  renderAll();
}

async function loadFeed() {
  const status = document.getElementById("feed-status");
  status.textContent = "Consultando el catálogo publicado…";
  try {
    const response = await fetch(DATA_URL, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const feed = await response.json();
    if (!feed || !Array.isArray(feed.publications)) throw new Error("Formato de catálogo no válido");
    state.feed = { ...feed, publications: feed.publications.filter(validPublication) };
    const freshPublications = trackNewPublications(state.feed.publications);
    state.newPublicationCount = freshPublications.length;
    if (state.feed.publications.length !== feed.publications.length) console.error("Se omitieron registros incompletos del catálogo.");
    renderAll();
    if (freshPublications.length) {
      notifyNewPublications(freshPublications).catch((error) => console.error("No se pudo mostrar la notificación local.", error));
    }
  } catch (error) {
    console.error("No se pudo cargar el catálogo oficial.", error);
    status.classList.add("error");
    status.textContent = "No se pudo cargar el catálogo oficial. Comprueba la conexión o vuelve a intentarlo.";
    document.getElementById("recent-list").innerHTML = '<div class="empty-state">Catálogo no disponible. No se muestran datos de ejemplo.</div>';
    document.getElementById("publication-list").innerHTML = '<div class="empty-state">Catálogo no disponible.</div>';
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
      icon: new URL("./assets/icon.svg", document.baseURI).href,
      tag: latest.id,
      data: { url: latest.source_url },
    },
  );
}

function applyPreferences() {
  const preferences = safeGet(preferenceKey, { sectors: [] });
  document.querySelectorAll('input[name="sector"]').forEach((input) => { input.checked = preferences.sectors.includes(input.value); });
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
  localStorage.setItem(preferenceKey, JSON.stringify({ sectors }));
  document.getElementById("settings-feedback").textContent = "Preferencias guardadas en este dispositivo.";
});
document.getElementById("notification-button").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const feedback = document.getElementById("settings-feedback");
  if (!("Notification" in window)) { feedback.textContent = "Este navegador no admite notificaciones web."; return; }
  try {
    const permission = await Notification.requestPermission();
    feedback.textContent = permission === "granted" ? "Permiso concedido. Se avisará cuando abras o actualices el catálogo. Las notificaciones push en segundo plano requieren un servicio de envío." : "No se concedió permiso para notificaciones.";
    button.disabled = permission === "granted";
    if (permission === "granted") button.textContent = "Notificaciones activas";
  } catch (error) {
    console.error("No se pudo solicitar permiso de notificaciones.", error);
    feedback.textContent = "No se pudo solicitar el permiso de notificaciones.";
  }
});
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-save-id]");
  if (button) toggleSaved(button.dataset.saveId);
});
applyPreferences();
if ("Notification" in window && Notification.permission === "granted") {
  const notificationButton = document.getElementById("notification-button");
  notificationButton.disabled = true;
  notificationButton.textContent = "Notificaciones activas";
}
loadFeed();
if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
  navigator.serviceWorker.register(new URL("./service-worker.js", document.baseURI)).catch((error) => console.error("No se pudo registrar el service worker.", error));
}
