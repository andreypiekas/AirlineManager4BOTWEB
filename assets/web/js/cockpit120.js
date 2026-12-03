/* AM/04 Cockpit 120% — collapsible Hubs menus + progressive live telemetry */
(function () {
  "use strict";

  const STORAGE_KEY = "am4_hubs_sections_v1";

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function fmtUsd(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "—";
    return "US$ " + Math.round(value).toLocaleString("pt-BR");
  }

  function fmtCompact(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "—";
    if (Math.abs(value) >= 1e6) return "US$ " + (value / 1e6).toFixed(2).replace(".", ",") + "M";
    if (Math.abs(value) >= 1e3) return "US$ " + Math.round(value / 1e3).toLocaleString("pt-BR") + "k";
    return fmtUsd(value);
  }

  async function fetchJson(url) {
    const res = await fetch(url, { headers: { "X-AM4": "1" }, credentials: "same-origin" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    return res.json();
  }

  function loadOpenState() {
    try {
      const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
      if (parsed && typeof parsed === "object") return parsed;
    } catch (_) { /* ignore storage restrictions */ }
    return { cockpit120: true };
  }

  function saveOpenState(state) {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch (_) { /* ignore */ }
  }

  function buildAccordion(id, title, hint, openByDefault, stateMap) {
    const isOpen = Object.prototype.hasOwnProperty.call(stateMap, id) ? Boolean(stateMap[id]) : openByDefault;
    const wrap = el("div", "c120-accordion" + (isOpen ? " is-open" : ""));
    wrap.dataset.sectionId = id;

    const btn = el("button", "c120-acc-toggle");
    btn.type = "button";
    btn.setAttribute("aria-expanded", String(isOpen));

    const left = el("span", "c120-acc-title");
    left.appendChild(el("span", "c120-acc-chev", "▸"));
    left.appendChild(el("span", "", title));
    btn.appendChild(left);
    btn.appendChild(el("span", "c120-acc-hint", hint));

    const body = el("div", "c120-acc-body");
    wrap.appendChild(btn);
    wrap.appendChild(body);
    return { id, title, wrap, btn, body };
  }

  function organizeHubsView() {
    const hubsView = document.getElementById("hubsView");
    if (!hubsView || document.getElementById("c120MenuBar")) return;
    const mainCard = hubsView.querySelector("section.hubs-section");
    if (!mainCard) return;

    const stateMap = loadOpenState();

    // Locate existing DOM blocks safely by their stable IDs / classes without altering any ID.
    const nativeDemand = document.getElementById("nativeDemandHeading")?.closest("section");
    const historicalRoutes = document.getElementById("historicalRoutes");
    const policyCard = mainCard.querySelector(".hub-policy");
    const metricsCard = document.getElementById("investmentMetricsStatus")?.closest(".hub-subsection");
    const hubsSearchControls = document.getElementById("hubsSearch")?.closest(".hubs-controls");
    const hubsCoverage = document.getElementById("hubsCoverage");
    const hubsCount = document.getElementById("hubsCount");
    const hubsGrid = document.getElementById("hubsGrid");
    const unconfirmedCard = document.getElementById("hubsUnconfirmed")?.closest(".hub-subsection");
    const recommendationsCard = document.getElementById("hubRecommendationsStatus")?.closest(".hub-subsection");
    const expansionCard = document.getElementById("hubExpansionStatus")?.closest(".hub-subsection");
    const sourceProbe = document.getElementById("gameSourceProbePanel");
    const historyProbe = document.getElementById("flightHistoryProbePanel");

    // Top sticky navigation bar with 1-click show/hide toggles.
    const menuBar = el("nav", "c120-menu-bar");
    menuBar.id = "c120MenuBar";
    menuBar.setAttribute("aria-label", "Menu de seções da aba Hubs");

    const anchor = document.getElementById("hubsScope") || mainCard.firstElementChild;
    if (anchor && anchor.parentNode === mainCard) {
      anchor.insertAdjacentElement("afterend", menuBar);
    } else {
      mainCard.prepend(menuBar);
    }

    const sections = [];
    const pills = new Map();

    function setSectionOpen(sec, open) {
      sec.wrap.classList.toggle("is-open", open);
      sec.btn.setAttribute("aria-expanded", String(open));
      const pill = pills.get(sec.id);
      if (pill) pill.classList.toggle("is-open", open);
      stateMap[sec.id] = open;
      saveOpenState(stateMap);
    }

    function registerSection(id, shortLabel, title, hint, openDefault, nodes) {
      const sec = buildAccordion(id, title, hint, openDefault, stateMap);
      for (const node of nodes) {
        if (node) sec.body.appendChild(node);
      }
      sec.btn.addEventListener("click", () => {
        setSectionOpen(sec, !sec.wrap.classList.contains("is-open"));
      });
      sections.push(sec);

      const pill = el("button", "c120-pill" + (sec.wrap.classList.contains("is-open") ? " is-open" : ""), shortLabel);
      pill.type = "button";
      pill.addEventListener("click", () => {
        const nextOpen = !sec.wrap.classList.contains("is-open");
        setSectionOpen(sec, nextOpen);
        if (nextOpen) sec.wrap.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });
      pills.set(id, pill);
      menuBar.appendChild(pill);
      return sec;
    }

    // 1. Cockpit 120% (TOP & OPEN by default!)
    const cockpitHost = el("div");
    cockpitHost.id = "cockpit120Section";
    const secCockpit = registerSection(
      "cockpit120", "⚡ Cockpit 120%",
      "Cockpit 120% · Prontidão G0→G3, Triagem Top Rotas & Lucro",
      "Dados reais e triagem rápida", true, [cockpitHost]
    );

    // 2. Bases Adquiridas (30 hubs)
    const secBases = registerSection(
      "bases", "🏢 Bases",
      "Bases Adquiridas (Operação nas Rotas & Base Permanente)",
      "Ocultar/mostrar lista de hubs", false,
      [hubsSearchControls, hubsCoverage, hubsCount, hubsGrid]
    );

    // 3. Varredura de Demanda & Pesquisa Histórica
    const secDemand = registerSection(
      "demand", "🔍 Demanda",
      "Varredura Nativa de Demanda & Pesquisa Histórica",
      "Coleta 117k pares e histórico 2020", false,
      [nativeDemand, historicalRoutes]
    );

    // 4. Controle & Métricas de Autonomia
    const secPolicy = registerSection(
      "policy", "⚙️ Política",
      "Controle de Autonomia & Métricas",
      "Limites de gasto, pesos e modo", false,
      [policyCard, metricsCard]
    );

    // 5. Planejador Auditado & Próxima Aeronave (G0)
    const secPlanner = registerSection(
      "planner", "✈️ Planejador G0",
      "Próxima Aeronave por Base & Planejador Auditado",
      "Prévia auditada e fila de pesquisa", false,
      [recommendationsCard]
    );

    // 6. Novos Hubs & Expansão Externa
    const secExpansion = registerSection(
      "expansion", "🌍 Novos Hubs",
      "Novos Hubs & Expansão Externa",
      "Candidatos externos e custos", false,
      [expansionCard]
    );

    // 7. Base a Confirmar & Diagnósticos
    const secDiag = registerSection(
      "diagnostics", "🛠️ Diagnósticos",
      "Base a Confirmar & Diagnósticos do Jogo",
      "Fontes DOM e histórico de voos", false,
      [unconfirmedCard, sourceProbe, historyProbe]
    );

    // Expand All / Collapse All buttons
    menuBar.appendChild(el("span", "c120-menu-spacer"));
    const btnOpenAll = el("button", "c120-pill-util", "Mostrar tudo");
    btnOpenAll.type = "button";
    btnOpenAll.addEventListener("click", () => sections.forEach(s => setSectionOpen(s, true)));
    const btnCloseAll = el("button", "c120-pill-util", "Ocultar tudo");
    btnCloseAll.type = "button";
    btnCloseAll.addEventListener("click", () => sections.forEach(s => setSectionOpen(s, false)));
    menuBar.appendChild(btnOpenAll);
    menuBar.appendChild(btnCloseAll);

    // Mount all accordions right after menuBar in clean order.
    let cursor = menuBar;
    for (const sec of [secCockpit, secBases, secDemand, secPolicy, secPlanner, secExpansion, secDiag]) {
      cursor.insertAdjacentElement("afterend", sec.wrap);
      cursor = sec.wrap;
    }

    mountCockpit120(cockpitHost, hubsView);
  }

  function mountCockpit120(host, hubsView) {
    const header = el("div", "c120-header");
    header.appendChild(el("h2", "c120-title", "Telemetria Real · Prontidão G0→G3 & Otimizadores"));

    const actions = el("div", "c120-actions");
    const btnRefresh = el("button", "c120-btn", "Atualizar dados");
    btnRefresh.type = "button";
    const btnOpt = el("button", "c120-btn", "Tarifas Ótimas: OFF");
    btnOpt.type = "button";
    actions.appendChild(btnRefresh);
    actions.appendChild(btnOpt);
    header.appendChild(actions);
    host.appendChild(header);

    const summaryText = el("p", "c120-card-sub", "Carregando prontidão e telemetria...");
    summaryText.id = "c120Summary";
    host.appendChild(summaryText);

    const metricGrid = el("div", "c120-grid");
    metricGrid.id = "c120Metrics";
    host.appendChild(metricGrid);

    const lightGrid = el("div", "c120-grid");
    lightGrid.id = "c120Lights";
    host.appendChild(lightGrid);

    // Sub-tabs for the 3 rich data tables (prevents vertical bloat!)
    const subtabs = el("div", "c120-subtabs");
    const tabDefs = [
      ["screening", "Top 10 Rotas (Triagem Híbrida)"],
      ["replacement", "Substituição vs. Hangar"],
      ["costindex", "Cost Index (CI) Ótimo"],
    ];
    let activeTab = "screening";
    const tabButtons = {};
    const tabPanels = {};
    for (const [key, label] of tabDefs) {
      const b = el("button", "c120-btn" + (key === activeTab ? " is-active" : ""), label);
      b.type = "button";
      b.addEventListener("click", () => {
        activeTab = key;
        for (const [k, btn] of Object.entries(tabButtons)) {
          btn.classList.toggle("is-active", k === key);
          tabPanels[k].hidden = k !== key;
        }
      });
      tabButtons[key] = b;
      subtabs.appendChild(b);

      const panel = el("div", "c120-table-wrap");
      panel.hidden = key !== activeTab;
      panel.appendChild(el("p", "c120-card-sub", "Carregando tabela..."));
      tabPanels[key] = panel;
    }
    host.appendChild(subtabs);
    for (const key of Object.keys(tabPanels)) host.appendChild(tabPanels[key]);

    let useOptimal = false;
    let lastLoadAt = 0;
    let cachedReadiness = null;
    let cachedCalibration = null;
    let cachedReplacement = null;

    btnOpt.addEventListener("click", () => {
      useOptimal = !useOptimal;
      btnOpt.textContent = "Tarifas Ótimas: " + (useOptimal ? "ON" : "OFF");
      btnOpt.classList.toggle("is-active", useOptimal);
      loadScreeningPipeline();
    });
    btnRefresh.addEventListener("click", () => refreshAll(true));

    function renderMetricCards() {
      metricGrid.replaceChildren();
      const readiness = cachedReadiness || {};
      const calibration = cachedCalibration || {};
      const replacement = cachedReplacement || {};

      // 1. Caixa Livre & Hangar
      const cash = readiness.conservative_cash || {};
      const hangar = readiness.hangar || {};
      const cashCard = el("div", "c120-card");
      cashCard.appendChild(el("div", "c120-card-label", "Caixa Livre Conservador & Hangar"));
      cashCard.appendChild(el("div", "c120-card-value", fmtCompact(cash.conservative_free_cash_usd)));
      const hangarTxt = typeof hangar.capacity === "number"
        ? " · Hangar " + hangar.occupied + "/" + hangar.capacity + " (" + hangar.free + " livres)"
        : "";
      cashCard.appendChild(el("div", "c120-card-sub",
        "Bruto: " + fmtCompact(cash.gross_cash_usd) + hangarTxt));
      metricGrid.appendChild(cashCard);

      // 2. Frota 24h Observada (real data from routes_registry!)
      const f24 = calibration.fleet_24h || {};
      const fleetCard = el("div", "c120-card");
      fleetCard.appendChild(el("div", "c120-card-label", "Desempenho Real 24h da Frota"));
      fleetCard.appendChild(el("div", "c120-card-value",
        f24.margin_24h_usd != null ? fmtCompact(f24.margin_24h_usd) + " margem" : "Aguardando amostras"));
      fleetCard.appendChild(el("div", "c120-card-sub",
        f24.sampled_aircraft
          ? "Receita 24h: " + fmtCompact(f24.revenue_24h_usd) + " · " + f24.sampled_aircraft + " aviões amostrados"
          : (f24.total_relations ? f24.total_relations + " rotas registradas" : "Sem histórico 24h ainda")));
      metricGrid.appendChild(fleetCard);

      // 3. Equipe & Folha Salarial (never disappears after 15 min!)
      const staff = calibration.staff || {};
      const staffCard = el("div", "c120-card");
      staffCard.appendChild(el("div", "c120-card-label", "Equipe & Folha Diária"));
      staffCard.appendChild(el("div", "c120-card-value",
        staff.daily_payroll_usd != null ? fmtCompact(staff.daily_payroll_usd) + "/dia" : "Sem leitura"));
      staffCard.appendChild(el("div", "c120-card-sub",
        staff.total_headcount
          ? staff.total_headcount.toLocaleString("pt-BR") + " func."
            + (staff.payroll_per_aircraft_usd ? " · " + fmtUsd(staff.payroll_per_aircraft_usd) + "/avião" : "")
            + (staff.stale && staff.age_minutes != null ? " (há " + Math.round(staff.age_minutes) + " min)" : "")
          : "Aguardando leitura de pessoal"));
      metricGrid.appendChild(staffCard);

      // 4. Worker & Watchdog Chromium
      const act = readiness.worker_activity || {};
      const health = act.browser_health || {};
      const workerCard = el("div", "c120-card");
      workerCard.appendChild(el("div", "c120-card-label", "Worker & Watchdog Chromium"));
      workerCard.appendChild(el("div", "c120-card-value",
        act.current_step ? act.current_step : (act.probe_ready ? "Ocioso (fila livre)" : "Em execução")));
      workerCard.appendChild(el("div", "c120-card-sub",
        "Saúde: " + (health.healthy === false ? "Reciclagem recomendada" : "Saudável")
        + (health.rss_mb ? " · RAM " + health.rss_mb + " MB" : "")
        + (act.step_elapsed_seconds != null ? " · " + act.step_elapsed_seconds + "s" : "")));
      metricGrid.appendChild(workerCard);

      // 5. Substituição vs. Hangar resumo
      const repCard = el("div", "c120-card");
      repCard.appendChild(el("div", "c120-card-label", "Substituição vs. Hangar"));
      repCard.appendChild(el("div", "c120-card-value",
        replacement.recommendation === "substituir_aeronave" ? "Substituir aeronave antiga"
        : replacement.recommendation === "usar_vaga_livre" ? "Usar vaga livre"
        : replacement.recommendation === "expandir_hangar" ? "Expandir hangar"
        : "Calculando..."));
      repCard.appendChild(el("div", "c120-card-sub", replacement.reason_ptbr || "Analisando frota atual..."));
      metricGrid.appendChild(repCard);
    }

    function renderReadiness(data) {
      cachedReadiness = data;
      const sem = data.semaphore || {};
      summaryText.textContent = (sem.release_gate ? "[" + sem.release_gate + "] " : "") + (sem.summary_ptbr || "");
      lightGrid.replaceChildren();
      const checks = sem.checks || {};
      for (const key of Object.keys(checks)) {
        const item = checks[key];
        const card = el("div", "c120-card");
        card.appendChild(el("div", "c120-card-label", item.label || key));
        const badge = el("span", "c120-badge c120-" + (item.status || "warning"),
          item.status === "ok" ? "OK" : item.status === "blocked" ? "PENDENTE" : "AVISO");
        card.appendChild(badge);
        card.appendChild(el("div", "c120-card-sub", item.detail || ""));
        lightGrid.appendChild(card);
      }
      renderMetricCards();
    }

    function renderScreening(data) {
      const wrap = tabPanels.screening;
      wrap.replaceChildren();
      const rows = (data && data.top_k) || [];
      if (!rows.length) {
        wrap.appendChild(el("p", "c120-card-sub",
          "Triagem (" + (data && data.status ? data.status : "indisponível") + "): sem rotas candidatas no banco nativo."));
        return;
      }
      wrap.appendChild(el("p", "c120-card-sub",
        "Modelo " + (data.model_name || "—") + " · " + (data.total_rows_scanned || 0).toLocaleString("pt-BR")
        + " pares avaliados (" + (data.profitable_count || 0).toLocaleString("pt-BR") + " rentáveis)"
        + (data.optimal_pricing ? " · Tarifas Ótimas ATIVAS" : " · Autoprice")));
      const table = el("table", "c120-table");
      const thead = el("thead");
      const tr = el("tr");
      for (const h of ["#", "Rota", "Dist. (km)", "Demanda Y/J/F", "Cabine Y/J/F", "Voos/dia", "Lucro Est./dia", "Evento"]) {
        tr.appendChild(el("th", "", h));
      }
      thead.appendChild(tr);
      table.appendChild(thead);
      const tbody = el("tbody");
      rows.forEach((row, idx) => {
        const line = el("tr");
        line.appendChild(el("td", "", String(idx + 1)));
        line.appendChild(el("td", "", row.origin_code + " → " + row.destination_code));
        line.appendChild(el("td", "", String(row.distance_km)));
        line.appendChild(el("td", "", row.daily_demand.y + "/" + row.daily_demand.j + "/" + row.daily_demand.f));
        line.appendChild(el("td", "", row.layout_yjf.y + "/" + row.layout_yjf.j + "/" + row.layout_yjf.f));
        line.appendChild(el("td", "", String(row.legs_per_day)));
        line.appendChild(el("td", "", fmtUsd(row.profit_per_day)));
        line.appendChild(el("td", "", row.event_demand_boosted ? "Sim" : "Não"));
        tbody.appendChild(line);
      });
      table.appendChild(tbody);
      wrap.appendChild(table);
    }

    function renderReplacement(data) {
      cachedReplacement = data;
      renderMetricCards();
      const wrap = tabPanels.replacement;
      wrap.replaceChildren();
      wrap.appendChild(el("p", "c120-card-sub", data.reason_ptbr || ""));
      const rows = (data && data.replacement_candidates) || [];
      if (!rows.length) {
        wrap.appendChild(el("p", "c120-card-sub", "Nenhum candidato de substituição disponível agora."));
        return;
      }
      const table = el("table", "c120-table");
      const thead = el("thead");
      const tr = el("tr");
      for (const h of ["Matrícula", "Modelo", "Rota", "Lucro Atual/dia", "Ganho Líq./dia", "Economia vs. Hangar", "Payback"]) {
        tr.appendChild(el("th", "", h));
      }
      thead.appendChild(tr);
      table.appendChild(thead);
      const tbody = el("tbody");
      for (const row of rows) {
        const line = el("tr");
        line.appendChild(el("td", "", row.registration || "—"));
        line.appendChild(el("td", "", row.model || "—"));
        line.appendChild(el("td", "", row.route || "—"));
        line.appendChild(el("td", "", fmtUsd(row.incumbent_daily_profit_usd)));
        line.appendChild(el("td", "", fmtUsd(row.net_daily_profit_gain_usd)));
        line.appendChild(el("td", "", fmtCompact(row.capex_saved_vs_hangar_usd)));
        line.appendChild(el("td", "", row.payback_days + " dias"));
        tbody.appendChild(line);
      }
      table.appendChild(tbody);
      wrap.appendChild(table);
    }

    function renderCostIndex(data) {
      const wrap = tabPanels.costindex;
      wrap.replaceChildren();
      const rows = (data && data.recommendations) || [];
      if (!rows.length) {
        wrap.appendChild(el("p", "c120-card-sub", "Sem recomendações de Cost Index disponíveis."));
        return;
      }
      const table = el("table", "c120-table");
      const thead = el("thead");
      const tr = el("tr");
      for (const h of ["Rota", "Dist. (km)", "CI Recomendado", "Voos/dia", "Economia Fuel/dia", "Ganho/dia", "Resumo"]) {
        tr.appendChild(el("th", "", h));
      }
      thead.appendChild(tr);
      table.appendChild(thead);
      const tbody = el("tbody");
      for (const row of rows) {
        const line = el("tr");
        line.appendChild(el("td", "", row.route || "—"));
        line.appendChild(el("td", "", String(row.distance_km || "—")));
        line.appendChild(el("td", "", "CI " + row.recommended_ci));
        line.appendChild(el("td", "", String(row.recommended_legs_per_day)));
        line.appendChild(el("td", "", Math.round(row.daily_fuel_saved_lbs || 0).toLocaleString("pt-BR") + " lb"));
        line.appendChild(el("td", "", fmtUsd(row.daily_margin_gain_usd)));
        line.appendChild(el("td", "", row.reason_ptbr || ""));
        tbody.appendChild(line);
      }
      table.appendChild(tbody);
      wrap.appendChild(table);
    }

    async function loadScreeningPipeline() {
      tabPanels.screening.replaceChildren(el("p", "c120-card-sub", "Analisando banco nativo de demanda..."));
      try {
        const screening = await fetchJson("/api/investment/screening?top_k=10&optimal_pricing=" + (useOptimal ? "1" : "0"));
        renderScreening(screening);
      } catch (_) {
        tabPanels.screening.replaceChildren(el("p", "c120-card-sub", "Não foi possível carregar a triagem de rotas."));
      }
      // Now that the 60s server screening cache is warm, replacement & cost-index respond instantly!
      fetchJson("/api/fleet/replacement-analysis").then(renderReplacement).catch(() => {
        tabPanels.replacement.replaceChildren(el("p", "c120-card-sub", "Análise de substituição indisponível."));
      });
      fetchJson("/api/fleet/cost-index").then(renderCostIndex).catch(() => {
        tabPanels.costindex.replaceChildren(el("p", "c120-card-sub", "Otimizador de Cost Index indisponível."));
      });
    }

    function refreshAll(force) {
      const now = Date.now();
      if (!force && now - lastLoadAt < 45000) return;
      lastLoadAt = now;
      // Fast endpoints (<50 ms) render immediately without waiting for SQLite screening!
      fetchJson("/api/investment/readiness").then(renderReadiness).catch(() => {
        summaryText.textContent = "Não foi possível consultar a prontidão G0→G3.";
      });
      fetchJson("/api/investment/calibration").then(cal => {
        cachedCalibration = cal;
        renderMetricCards();
      }).catch(() => {});
      loadScreeningPipeline();
    }

    // Refresh whenever the user opens the Hubs tab.
    const observer = new MutationObserver(() => {
      if (!hubsView.hidden) refreshAll(false);
    });
    observer.observe(hubsView, { attributes: true, attributeFilter: ["hidden"] });
    if (!hubsView.hidden) refreshAll(true);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", organizeHubsView);
  } else {
    organizeHubsView();
  }
})();
