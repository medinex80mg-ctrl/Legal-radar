
(() => {
  "use strict";

  const PAGE_SIZE = 25;
  let visibleCount = PAGE_SIZE;
  let lastSignature = "";

  const $ = (selector, root = document) => root.querySelector(selector);

  const escapeHTML = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  })[char]);

  function publications() {
    return Array.isArray(state?.feed?.publications)
      ? state.feed.publications
      : [];
  }

  function parseDate(value) {
    if (!value) return "";

    const text = String(value).trim();
    let match = text.match(/^(\d{4})-(\d{2})-(\d{2})/);

    if (match) return `${match[1]}-${match[2]}-${match[3]}`;

    match = text.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
    if (match) return `${match[3]}-${match[2]}-${match[1]}`;

    const date = new Date(text);
    if (Number.isNaN(date.getTime())) return "";

    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");

    return `${year}-${month}-${day}`;
  }

  function formatDate(value) {
    const date = parseDate(value);
    if (!date) return "Fecha no disponible";

    const [year, month, day] = date.split("-");
    return `${day}/${month}/${year}`;
  }

  function getFilters() {
    return {
      query: ($("#search-input")?.value || "").trim().toLocaleLowerCase("es"),
      jurisdiction: $("#jurisdiction-filter")?.value || "",
      type: $("#type-filter")?.value || "",
      exact: $("#lex-date-exact")?.value || "",
      from: $("#lex-date-from")?.value || "",
      to: $("#lex-date-to")?.value || "",
      weekday: $("#lex-weekday")?.value || "",
      sector: $("#lex-sector")?.value || ""
    };
  }

  function filteredPublications() {
    const filters = getFilters();

    return publications()
      .filter((item) => {
        const date = parseDate(item.publication_date);

        const searchable = [
          item.title,
          item.external_id,
          item.id,
          item.source,
          item.summary,
          item.sector,
          item.document_type,
          item.related_entity,
          item.jurisdiction
        ].join(" ").toLocaleLowerCase("es");

        if (filters.query && !searchable.includes(filters.query)) return false;
        if (filters.jurisdiction && item.jurisdiction !== filters.jurisdiction) return false;
        if (filters.type && item.document_type !== filters.type) return false;
        if (filters.sector && item.sector !== filters.sector) return false;

        if ((filters.exact || filters.from || filters.to || filters.weekday) && !date) {
          return false;
        }

        if (filters.exact && date !== filters.exact) return false;
        if (filters.from && date < filters.from) return false;
        if (filters.to && date > filters.to) return false;

        if (filters.weekday) {
          const [year, month, day] = date.split("-").map(Number);
          const dayOfWeek = new Date(year, month - 1, day).getDay();
          if (String(dayOfWeek) !== filters.weekday) return false;
        }

        return true;
      })
      .sort((a, b) =>
        parseDate(b.publication_date).localeCompare(parseDate(a.publication_date))
      );
  }

  function injectStyles() {
    if ($("#lex-premium-styles")) return;

    const style = document.createElement("style");
    style.id = "lex-premium-styles";
    style.textContent = `
      #view-monitor .lex-search-intro {
        margin: 0 0 17px;
        padding: 21px 23px;
        border: 1px solid #dfe6f0;
        border-radius: 16px;
        background: linear-gradient(120deg,#fff 0%,#f3f6fb 100%);
      }
      #view-monitor .lex-search-intro .eyebrow {
        color: #647b9c;
        font-size: 9px;
        letter-spacing: 1.6px;
        font-weight: 750;
      }
      #view-monitor .lex-search-intro h2 {
        margin: 5px 0;
        color: #172a46;
        font-size: 19px;
        font-weight: 650;
        letter-spacing: -.5px;
      }
      #view-monitor .lex-search-intro p:last-child {
        margin: 0;
        color: #77859a;
        font-size: 11px;
      }
      #view-monitor .filters {
        padding: 15px;
        border: 1px solid #e1e7f0;
        border-radius: 15px;
        box-shadow: 0 5px 20px #182b4608;
      }
      #view-monitor .filters .search-field {
        min-height: 45px;
        border-color: #dce4ef;
        border-radius: 10px;
        background: #fbfcfe;
      }
      #view-monitor .filters .search-field input {
        font-size: 12px;
      }
      #view-monitor .filters select {
        height: 43px;
        border-color: #dce4ef;
        border-radius: 9px;
        background-color: #fbfcfe;
        color: #40516b;
        font-size: 11px;
      }
      .lex-date-panel {
        display: grid;
        grid-template-columns: repeat(4,minmax(0,1fr));
        gap: 12px;
        margin: 11px 0 17px;
        padding: 16px;
        border: 1px solid #e1e7f0;
        border-radius: 14px;
        background: #fff;
      }
      .lex-date-heading {
        grid-column: 1/-1;
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 10px;
      }
      .lex-date-heading strong {
        color: #263a57;
        font-size: 11px;
      }
      .lex-date-heading span {
        color: #8a96a8;
        font-size: 9px;
      }
      .lex-date-field {
        display: grid;
        gap: 6px;
        min-width: 0;
      }
      .lex-date-field label {
        color: #718098;
        font-size: 9px;
        font-weight: 700;
      }
      .lex-date-field input,
      .lex-date-field select {
        width: 100%;
        min-width: 0;
        height: 39px;
        padding: 0 9px;
        border: 1px solid #dfe5ed;
        border-radius: 8px;
        background: #fbfcfe;
        color: #34445c;
        font-size: 10px;
      }
      .lex-date-actions {
        display: flex;
        justify-content: flex-end;
        align-items: center;
        gap: 10px;
        grid-column: 1/-1;
      }
      .lex-reset {
        border: 0;
        background: transparent;
        color: #526e9b;
        font-size: 10px;
        font-weight: 650;
        padding: 7px;
      }
      .lex-results-toolbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        margin: 18px 2px 10px;
      }
      .lex-results-toolbar strong {
        color: #263852;
        font-size: 13px;
      }
      .lex-results-toolbar span {
        color: #8995a7;
        font-size: 9px;
      }
      #publication-list.lex-premium-results {
        display: grid;
        gap: 9px;
        padding: 0;
        border: 0;
        background: transparent;
        box-shadow: none;
      }
      .lex-publication {
        padding: 17px 19px;
        border: 1px solid #e3e8ef;
        border-radius: 13px;
        background: #fff;
        box-shadow: 0 3px 12px #172b4806;
        transition: border-color .18s, transform .18s, box-shadow .18s;
      }
      .lex-publication:hover {
        border-color: #b9c9df;
        transform: translateY(-1px);
        box-shadow: 0 8px 22px #172b4810;
      }
      .lex-publication-top {
        display: flex;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 6px 12px;
        margin-bottom: 9px;
      }
      .lex-publication-source {
        color: #526b91;
        font-size: 9px;
        font-weight: 750;
        letter-spacing: .3px;
      }
      .lex-publication-date {
        color: #8793a5;
        font-size: 9px;
      }
      .lex-publication h3 {
        margin: 0;
        color: #1d2e48;
        font-size: 13px;
        font-weight: 680;
        line-height: 1.55;
      }
      .lex-publication-summary {
        margin: 8px 0 0;
        color: #718096;
        font-size: 10px;
        line-height: 1.65;
      }
      .lex-publication-tags {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        margin-top: 11px;
      }
      .lex-publication-tags span {
        padding: 4px 8px;
        border: 1px solid #e8edf4;
        border-radius: 20px;
        background: #f7f9fc;
        color: #65758d;
        font-size: 8px;
      }
      .lex-publication-footer {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        margin-top: 13px;
        padding-top: 10px;
        border-top: 1px solid #edf0f4;
      }
      .lex-publication-footer a {
        color: #315fbd;
        font-size: 9px;
        font-weight: 700;
      }
      .lex-publication-footer button {
        border: 1px solid #e1e7f0;
        border-radius: 7px;
        padding: 5px 9px;
        background: #fff;
        color: #62728a;
        font-size: 9px;
      }
      .lex-load-more {
        display: block;
        width: 100%;
        margin: 12px 0;
        padding: 12px;
        border: 1px solid #dce4ef;
        border-radius: 9px;
        background: #fff;
        color: #315fbd;
        font-size: 10px;
        font-weight: 700;
      }
      .lex-empty {
        padding: 35px 18px;
        border: 1px dashed #d7e0eb;
        border-radius: 12px;
        background: #fff;
        text-align: center;
        color: #7d899a;
        font-size: 11px;
      }
      @media(max-width:700px) {
        #view-monitor .lex-search-intro {
          padding: 17px;
          border-radius: 13px;
        }
        #view-monitor .lex-search-intro h2 { font-size: 17px; }
        .lex-date-panel {
          grid-template-columns: repeat(2,minmax(0,1fr));
          gap: 11px;
          padding: 13px;
        }
        .lex-date-heading span { display: none; }
        .lex-publication { padding: 15px; }
        .lex-publication h3 { font-size: 12px; }
        .lex-results-toolbar span { display: none; }
      }
    `;

    document.head.appendChild(style);
  }

  function buildInterface() {
    const monitor = $("#view-monitor");
    if (!monitor || $("#lex-date-panel")) return;

    const heading = monitor.querySelector(".page-heading");
    const filters = monitor.querySelector(".filters");
    const list = $("#publication-list");

    if (!heading || !filters || !list) return;

    const intro = document.createElement("section");
    intro.className = "lex-search-intro";
    intro.innerHTML = `
      <p class="eyebrow">LEXFORUM INTELLIGENCE</p>
      <h2>Centro de búsqueda legislativa</h2>
      <p>Localiza publicaciones oficiales por contenido, jurisdicción, materia y fecha.</p>
    `;
    heading.insertAdjacentElement("afterend", intro);

    const sectorOptions = [...new Set(
      publications().map(item => item.sector).filter(value =>
        value && value !== "No disponible"
      )
    )].sort((a, b) => a.localeCompare(b, "es"));

    const panel = document.createElement("section");
    panel.className = "lex-date-panel";
    panel.innerHTML = `
      <div class="lex-date-heading">
        <strong>Filtrar por fecha de publicación</strong>
        <span>Elige un día o delimita un periodo</span>
      </div>
      <div class="lex-date-field">
        <label for="lex-date-exact">DÍA EXACTO</label>
        <input id="lex-date-exact" type="date">
      </div>
      <div class="lex-date-field">
        <label for="lex-date-from">DESDE</label>
        <input id="lex-date-from" type="date">
      </div>
      <div class="lex-date-field">
        <label for="lex-date-to">HASTA</label>
        <input id="lex-date-to" type="date">
      </div>
      <div class="lex-date-field">
        <label for="lex-weekday">DÍA DE LA SEMANA</label>
        <select id="lex-weekday">
          <option value="">Cualquier día</option>
          <option value="1">Lunes</option>
          <option value="2">Martes</option>
          <option value="3">Miércoles</option>
          <option value="4">Jueves</option>
          <option value="5">Viernes</option>
          <option value="6">Sábado</option>
          <option value="0">Domingo</option>
        </select>
      </div>
      <div class="lex-date-field">
        <label for="lex-sector">SECTOR</label>
        <select id="lex-sector">
          <option value="">Todos los sectores</option>
          ${sectorOptions.map(value =>
            `<option value="${escapeHTML(value)}">${escapeHTML(value)}</option>`
          ).join("")}
        </select>
      </div>
      <div class="lex-date-actions">
        <button type="button" class="lex-reset" id="lex-reset-filters">Limpiar filtros</button>
      </div>
    `;
    filters.insertAdjacentElement("afterend", panel);

    const toolbar = document.createElement("div");
    toolbar.className = "lex-results-toolbar";
    toolbar.innerHTML = `
      <strong id="lex-result-count">Publicaciones</strong>
      <span>Catálogo oficial · Orden cronológico descendente</span>
    `;
    list.insertAdjacentElement("beforebegin", toolbar);

    list.classList.add("lex-premium-results");

    ["lex-date-exact", "lex-date-from", "lex-date-to", "lex-weekday", "lex-sector"]
      .forEach(id => {
        $(`#${id}`).addEventListener("change", () => {
          visibleCount = PAGE_SIZE;
          render();
        });
      });

    $("#lex-reset-filters").addEventListener("click", () => {
      ["lex-date-exact", "lex-date-from", "lex-date-to", "lex-weekday", "lex-sector"]
        .forEach(id => { $(`#${id}`).value = ""; });

      $("#search-input").value = "";
      $("#jurisdiction-filter").value = "";
      $("#type-filter").value = "";

      if (typeof state !== "undefined") {
        state.query = "";
        state.jurisdiction = "";
        state.documentType = "";
      }

      visibleCount = PAGE_SIZE;
      render();
    });

    list.addEventListener("click", event => {
      const more = event.target.closest("[data-lex-more]");
      if (more) {
        visibleCount += PAGE_SIZE;
        render();
      }
    });

    $("#search-input")?.addEventListener("input", () => {
      visibleCount = PAGE_SIZE;
      render();
    });

    $("#jurisdiction-filter")?.addEventListener("change", render);
    $("#type-filter")?.addEventListener("change", render);

    injectStyles();
    render();
  }

  function render() {
    const list = $("#publication-list");
    if (!list || !$("#lex-date-panel")) return;

    const all = filteredPublications();
    const visible = all.slice(0, visibleCount);

    $("#lex-result-count").textContent =
      `${all.length} ${all.length === 1 ? "publicación encontrada" : "publicaciones encontradas"}`;

    if (!visible.length) {
      list.innerHTML = `
        <div class="lex-empty">
          <strong>No hay resultados para esta búsqueda.</strong>
          <p>Prueba con otras palabras o amplía el periodo de fechas.</p>
        </div>
      `;
      return;
    }

    list.innerHTML = visible.map(item => {
      const url = /^https:\/\//i.test(item.source_url || "")
        ? item.source_url
        : "";

      return `
        <article class="lex-publication">
          <div class="lex-publication-top">
            <span class="lex-publication-source">
              ${escapeHTML(item.source || "Fuente oficial")}
              · ${escapeHTML(item.jurisdiction || "Jurisdicción no disponible")}
            </span>
            <time class="lex-publication-date">
              ${escapeHTML(formatDate(item.publication_date))}
            </time>
          </div>
          <h3>${escapeHTML(item.title || "Título no disponible")}</h3>
          <p class="lex-publication-summary">
            ${escapeHTML(item.summary || "No hay resumen disponible en el catálogo.")}
          </p>
          <div class="lex-publication-tags">
            <span>${escapeHTML(item.document_type || "Tipo no disponible")}</span>
            <span>${escapeHTML(item.external_id || "Sin identificador")}</span>
            ${item.sector && item.sector !== "No disponible"
              ? `<span>${escapeHTML(item.sector)}</span>` : ""}
            <span>${escapeHTML(item.verification_status || "Verificación no disponible")}</span>
          </div>
          <div class="lex-publication-footer">
            ${url
              ? `<a href="${escapeHTML(url)}" target="_blank" rel="noopener noreferrer">Consultar fuente original ↗</a>`
              : `<span>Enlace original no disponible</span>`}
            <button type="button" data-save-id="${escapeHTML(item.id)}">Guardar</button>
          </div>
        </article>
      `;
    }).join("");

    if (visible.length < all.length) {
      list.insertAdjacentHTML("beforeend", `
        <button class="lex-load-more" type="button" data-lex-more>
          Cargar más publicaciones (${all.length - visible.length} restantes)
        </button>
      `);
    }
  }

  function watchCatalog() {
    const list = $("#publication-list");
    if (!list) return;

    const observer = new MutationObserver(() => {
      const signature = publications()
        .map(item => `${item.id}:${item.publication_date}`)
        .join("|");

      if (signature !== lastSignature) {
        lastSignature = signature;
        render();
      }
    });

    observer.observe(list, { childList: true, subtree: false });

    lastSignature = publications()
      .map(item => `${item.id}:${item.publication_date}`)
      .join("|");
  }

  document.addEventListener("click", event => {
    const card = event.target.closest(".metric-card");
    if (!card) return;

    const label = card.querySelector("p")?.textContent?.trim() || "";
    if (!["Publicaciones oficiales", "España · BOE", "Unión Europea"].includes(label)) return;

    const monitorButton = document.querySelector('[data-view="monitor"]');
    if (monitorButton) monitorButton.click();

    if (label === "España · BOE") {
      $("#jurisdiction-filter").value = "España";
    } else if (label === "Unión Europea") {
      $("#jurisdiction-filter").value = "Unión Europea";
    }

    render();
  });


document.addEventListener("click", event => {
  const card = event.target.closest(".metric-card");
  if (!card) return;

  const label = card.querySelector("p")?.textContent?.trim() || "";

  const supported = [
    "Publicaciones oficiales",
    "Nuevas · último intento",
    "Metadatos modificados",
    "España · BOE",
    "Unión Europea",
    "Elementos guardados"
  ];

  if (!supported.includes(label)) return;

  const monitorButton = document.querySelector('[data-view="monitor"]');
  if (monitorButton) monitorButton.click();

  const jurisdiction = $("#jurisdiction-filter");
  const search = $("#search-input");

  if (jurisdiction) jurisdiction.value = "";
  if (search) search.value = "";

  if (label === "España · BOE" && jurisdiction) {
    jurisdiction.value = "España";
  }

  if (label === "Unión Europea" && jurisdiction) {
    jurisdiction.value = "Unión Europea";
  }

  if (label === "Nuevas · último intento" ||
      label === "Metadatos modificados") {
    const heading = $("#lex-result-count");
    if (heading) {
      heading.textContent = label +
        " · El contador corresponde a la última ejecución. No hay detalle individual disponible.";
    }
  }

  if (typeof visibleCount !== "undefined") {
    visibleCount = PAGE_SIZE;
  }

  if (typeof render === "function") render();

  document.querySelector("#view-monitor")?.scrollIntoView({
    behavior: "smooth",
    block: "start"
  });
});

