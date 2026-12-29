
(() => {
  "use strict";

  const PAGE_SIZE = 30;
  let activeJurisdiction = "";
  let activeType = "";
  let activeQuery = "";
  let activeSector = "";
  let visibleCount = PAGE_SIZE;
  let selectedPublication = null;

  const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);

  const getPublications = () =>
    Array.isArray(state?.feed?.publications) ? state.feed.publications : [];

  function createExplorer() {
    if (document.getElementById("lex-explorer")) return;

    const modal = document.createElement("section");
    modal.id = "lex-explorer";
    modal.className = "lex-explorer";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-label", "Explorador de publicaciones oficiales");

    modal.innerHTML = `
      <div class="lex-explorer-window">
        <header class="lex-explorer-header">
          <div>
            <p class="lex-explorer-eyebrow">LEXFORUM · FUENTES OFICIALES</p>
            <h2>Explorador legislativo</h2>
            <p class="lex-explorer-subtitle">Consulta y filtra publicaciones del catálogo disponible.</p>
          </div>
          <button type="button" class="lex-close" data-lex-close aria-label="Cerrar">×</button>
        </header>

        <div class="lex-explorer-filters">
          <input id="lex-search" type="search" placeholder="Buscar título, tema, identificador o entidad…" autocomplete="off">
          <select id="lex-jurisdiction">
            <option value="">Todas las jurisdicciones</option>
            <option value="España">España · BOE</option>
            <option value="Unión Europea">Unión Europea · EUR-Lex</option>
          </select>
          <select id="lex-type"><option value="">Todos los documentos</option></select>
          <select id="lex-sector"><option value="">Todos los sectores</option></select>
        </div>

        <div class="lex-explorer-body">
          <div class="lex-results-column">
            <div class="lex-results-heading">
              <strong id="lex-results-count">0 publicaciones</strong>
              <span>Ordenadas por fecha</span>
            </div>
            <div id="lex-results" class="lex-results"></div>
            <button id="lex-load-more" class="lex-load-more" type="button">Cargar más publicaciones</button>
          </div>
          <aside id="lex-detail" class="lex-detail">
            <div class="lex-detail-empty">
              <span>§</span>
              <strong>Selecciona una publicación</strong>
              <p>La ficha mostrará sus metadatos y el enlace a la fuente original.</p>
            </div>
          </aside>
        </div>
      </div>
    `;

    document.body.appendChild(modal);

    modal.addEventListener("click", (event) => {
      if (event.target === modal || event.target.closest("[data-lex-close]")) closeExplorer();

      const item = event.target.closest("[data-lex-id]");
      if (item) showDetail(item.dataset.lexId);

      if (event.target.id === "lex-load-more") {
        visibleCount += PAGE_SIZE;
        renderResults();
      }
    });

    modal.querySelector("#lex-search").addEventListener("input", (event) => {
      activeQuery = event.target.value.trim().toLocaleLowerCase("es");
      visibleCount = PAGE_SIZE;
      renderResults();
    });

    modal.querySelector("#lex-jurisdiction").addEventListener("change", (event) => {
      activeJurisdiction = event.target.value;
      visibleCount = PAGE_SIZE;
      renderResults();
    });

    modal.querySelector("#lex-type").addEventListener("change", (event) => {
      activeType = event.target.value;
      visibleCount = PAGE_SIZE;
      renderResults();
    });

    modal.querySelector("#lex-sector").addEventListener("change", (event) => {
      activeSector = event.target.value;
      visibleCount = PAGE_SIZE;
      renderResults();
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeExplorer();
    });
  }

  function openExplorer(jurisdiction = "") {
    createExplorer();

    activeJurisdiction = jurisdiction;
    activeType = "";
    activeSector = "";
    activeQuery = "";
    visibleCount = PAGE_SIZE;
    selectedPublication = null;

    const modal = document.getElementById("lex-explorer");
    modal.classList.add("is-open");
    document.body.classList.add("lex-explorer-open");

    modal.querySelector("#lex-search").value = "";
    modal.querySelector("#lex-jurisdiction").value = jurisdiction;
    modal.querySelector("#lex-type").value = "";
    modal.querySelector("#lex-sector").value = "";

    populateFilters();
    renderResults();

    modal.querySelector("#lex-search").focus();
  }

  function closeExplorer() {
    const modal = document.getElementById("lex-explorer");
    if (!modal) return;
    modal.classList.remove("is-open");
    document.body.classList.remove("lex-explorer-open");
  }

  function populateFilters() {
    const publications = getPublications();
    const types = [...new Set(publications.map(item => item.document_type).filter(Boolean))]
      .filter(value => value !== "No disponible")
      .sort((a, b) => a.localeCompare(b, "es"));

    const sectors = [...new Set(publications.map(item => item.sector).filter(Boolean))]
      .filter(value => value !== "No disponible")
      .sort((a, b) => a.localeCompare(b, "es"));

    document.getElementById("lex-type").innerHTML =
      '<option value="">Todos los documentos</option>' +
      types.map(value => `<option value="${escape(value)}">${escape(value)}</option>`).join("");

    document.getElementById("lex-sector").innerHTML =
      '<option value="">Todos los sectores</option>' +
      sectors.map(value => `<option value="${escape(value)}">${escape(value)}</option>`).join("");
  }

  function getFiltered() {
    return getPublications()
      .filter(item => {
        const searchable = [
          item.title, item.external_id, item.id, item.source,
          item.summary, item.sector, item.document_type, item.related_entity
        ].join(" ").toLocaleLowerCase("es");

        return (!activeQuery || searchable.includes(activeQuery)) &&
          (!activeJurisdiction || item.jurisdiction === activeJurisdiction) &&
          (!activeType || item.document_type === activeType) &&
          (!activeSector || item.sector === activeSector);
      })
      .sort((a, b) => String(b.publication_date).localeCompare(String(a.publication_date)));
  }

  function renderResults() {
    const all = getFiltered();
    const visible = all.slice(0, visibleCount);
    const results = document.getElementById("lex-results");

    document.getElementById("lex-results-count").textContent =
      `${all.length} ${all.length === 1 ? "publicación" : "publicaciones"}`;

    if (!visible.length) {
      results.innerHTML = '<div class="lex-no-results">No hay publicaciones que coincidan con esos filtros.</div>';
    } else {
      results.innerHTML = visible.map(item => `
        <button type="button" class="lex-result ${selectedPublication === item.id ? "selected" : ""}" data-lex-id="${escape(item.id)}">
          <span class="lex-result-top">
            <span>${escape(item.jurisdiction)} · ${escape(item.source)}</span>
            <span>${escape(item.publication_date)}</span>
          </span>
          <strong>${escape(item.title)}</strong>
          <span class="lex-result-bottom">
            ${escape(item.document_type)} · ${escape(item.external_id)}
          </span>
        </button>
      `).join("");
    }

    const more = document.getElementById("lex-load-more");
    more.hidden = visible.length >= all.length;
    more.textContent = `Cargar más (${Math.max(0, all.length - visible.length)} restantes)`;
  }

  function showDetail(id) {
    const item = getPublications().find(publication => publication.id === id);
    if (!item) return;

    selectedPublication = item.id;
    renderResults();

    document.getElementById("lex-detail").innerHTML = `
      <div class="lex-detail-content">
        <p class="lex-explorer-eyebrow">FICHA DE PUBLICACIÓN</p>
        <span class="lex-detail-jurisdiction">${escape(item.jurisdiction)}</span>
        <h3>${escape(item.title)}</h3>
        <div class="lex-detail-meta">
          <div><span>Fecha de publicación</span><strong>${escape(item.publication_date)}</strong></div>
          <div><span>Fuente</span><strong>${escape(item.source)}</strong></div>
          <div><span>Tipo de documento</span><strong>${escape(item.document_type)}</strong></div>
          <div><span>Identificador</span><strong>${escape(item.external_id)}</strong></div>
          <div><span>Sector indicado</span><strong>${escape(item.sector)}</strong></div>
          <div><span>Entidad relacionada</span><strong>${escape(item.related_entity || "No disponible")}</strong></div>
          <div><span>Estado de verificación</span><strong>${escape(item.verification_status)}</strong></div>
        </div>
        <section class="lex-detail-summary">
          <h4>Resumen disponible</h4>
          <p>${escape(item.summary)}</p>
        </section>
        <a class="lex-original-link" href="${escape(item.source_url)}" target="_blank" rel="noopener noreferrer">
          Consultar publicación original <span aria-hidden="true">↗</span>
        </a>
        <p class="lex-detail-note">Consulta siempre el documento original. Esta ficha muestra metadatos del catálogo y no constituye una interpretación jurídica.</p>
      </div>
    `;
  }

  document.addEventListener("click", (event) => {
    const card = event.target.closest(".metric-card");
    if (!card) return;

    const label = card.querySelector("p")?.textContent?.trim() || "";

    if (label === "Publicaciones oficiales") openExplorer("");
    if (label === "España · BOE") openExplorer("España");
    if (label === "Unión Europea") openExplorer("Unión Europea");
  });

  document.addEventListener("DOMContentLoaded", () => {
    createExplorer();
    document.querySelectorAll(".metric-card").forEach(card => {
      const label = card.querySelector("p")?.textContent?.trim() || "";
      if (["Publicaciones oficiales", "España · BOE", "Unión Europea"].includes(label)) {
        card.setAttribute("role", "button");
        card.setAttribute("tabindex", "0");
        card.setAttribute("aria-label", `Abrir explorador: ${label}`);
      }
    });
  });
})();
