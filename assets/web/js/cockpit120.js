/* AM/04 Cockpit 120% — modular client for readiness semaphore, hybrid screening & calibration */
(function () {
  "use strict";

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

  async function fetchJson(url) {
    const res = await fetch(url, { headers: { "X-AM4": "1" }, credentials: "same-origin" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    return res.json();
  }

  function mountPanel() {
    const host = document.getElementById("hubsView");
    if (!host || document.getElementById("cockpit120Section")) return;

    const section = el("section", "c120-section");
    section.id = "cockpit120Section";

    const header = el("div", "c120-header");
    header.appendChild(el("h2", "c120-title", "Cockpit 120% · Prontidão G0→G3, Triagem Híbrida & Lucro"));

    const actions = el("div", "c120-actions");
    const btnRefresh = el("button", "c120-btn", "Atualizar painel 120%");
    btnRefresh.type = "button";
    const btnOpt = el("button", "c120-btn", "Simular Tarifas Ótimas: OFF");
    btnOpt.type = "button";
    actions.appendChild(btnRefresh);
    actions.appendChild(btnOpt);
    header.appendChild(actions);
    section.appendChild(header);

    const summaryText = el("p", "c120-card-sub", "Carregando diagnósticos...");
    summaryText.id = "c120Summary";
    section.appendChild(summaryText);

    const lightGrid = el("div", "c120-grid");
    lightGrid.id = "c120Lights";
    section.appendChild(lightGrid);

    const metricGrid = el("div", "c120-grid");
    metricGrid.id = "c120Metrics";
    section.appendChild(metricGrid);

    const screenWrap = el("div", "c120-table-wrap");
    screenWrap.id = "c120Screening";
    section.appendChild(screenWrap);

    host.appendChild(section);

    let useOptimal = false;
    btnOpt.addEventListener("click", () => {
      useOptimal = !useOptimal;
      btnOpt.textContent = "Simular Tarifas Ótimas: " + (useOptimal ? "ON" : "OFF");
      refresh();
    });
    btnRefresh.addEventListener("click", refresh);

    async function refresh() {
      try {
        const [readiness, screening, replacement, calibration] = await Promise.all([
          fetchJson("/api/investment/readiness"),
          fetchJson("/api/investment/screening?top_k=8&optimal_pricing=" + (useOptimal ? "1" : "0")),
          fetchJson("/api/fleet/replacement-analysis"),
          fetchJson("/api/investment/calibration"),
        ]);
        renderReadiness(readiness);
        renderMetrics(readiness, replacement, calibration);
        renderScreening(screening);
      } catch (_) {
        summaryText.textContent = "Não foi possível atualizar os módulos do Cockpit 120%.";
      }
    }

    function renderReadiness(data) {
      const sem = data.semaphore || {};
      summaryText.textContent = (sem.release_gate ? "[" + sem.release_gate + "] " : "") + (sem.summary_ptbr || "");
      lightGrid.replaceChildren();
      const checks = sem.checks || {};
      for (const key of Object.keys(checks)) {
        const item = checks[key];
        const card = el("div", "c120-card");
        card.appendChild(el("div", "c120-card-label", item.label || key));
        const badge = el("span", "c120-badge c120-" + (item.status || "warning"),
          item.status === "ok" ? "OK" : item.status === "blocked" ? "BLOQUEADO" : "AVISO");
        card.appendChild(badge);
        card.appendChild(el("div", "c120-card-sub", item.detail || ""));
        lightGrid.appendChild(card);
      }
    }

    function renderMetrics(readiness, replacement, calibration) {
      metricGrid.replaceChildren();
      const cash = readiness.conservative_cash || {};
      const cashCard = el("div", "c120-card");
      cashCard.appendChild(el("div", "c120-card-label", "Caixa Livre Conservador"));
      cashCard.appendChild(el("div", "c120-card-value", fmtUsd(cash.conservative_free_cash_usd)));
      cashCard.appendChild(el("div", "c120-card-sub",
        "Bruto: " + fmtUsd(cash.gross_cash_usd) + " · Compromissos: " + fmtUsd(cash.worst_case_commitments_usd)));
      metricGrid.appendChild(cashCard);

      const act = readiness.worker_activity || {};
      const health = act.browser_health || {};
      const workerCard = el("div", "c120-card");
      workerCard.appendChild(el("div", "c120-card-label", "Worker & Watchdog Chromium"));
      workerCard.appendChild(el("div", "c120-card-value",
        act.current_step ? "Ativo: " + act.current_step : (act.probe_ready ? "Ocioso (fila livre)" : "Aguardando")));
      workerCard.appendChild(el("div", "c120-card-sub",
        "Saúde: " + (health.healthy === false ? "Reciclagem recomendada" : "Saudável")
        + (health.rss_mb ? " · RAM " + health.rss_mb + " MB" : "")));
      metricGrid.appendChild(workerCard);

      const repCard = el("div", "c120-card");
      repCard.appendChild(el("div", "c120-card-label", "Substituição vs. Hangar"));
      repCard.appendChild(el("div", "c120-card-value", replacement.recommendation || "—"));
      repCard.appendChild(el("div", "c120-card-sub", replacement.reason_ptbr || ""));
      metricGrid.appendChild(repCard);

      const cal = (calibration && calibration.calibration && calibration.calibration.overall) || {};
      const calCard = el("div", "c120-card");
      calCard.appendChild(el("div", "c120-card-label", "Calibração Real A9 (CO₂ / Fuel)"));
      calCard.appendChild(el("div", "c120-card-value",
        cal.calibrated ? "CO₂ " + cal.co2_factor + "x · Fuel " + cal.fuel_factor + "x" : "Aguardando amostras (" + (cal.samples || 0) + ")"));
      calCard.appendChild(el("div", "c120-card-sub",
        "Coef. CO₂ efetivo: " + (cal.effective_co2_kg_per_pax_km || 0.18) + " kg/pax/km"));
      metricGrid.appendChild(calCard);
    }

    function renderScreening(data) {
      screenWrap.replaceChildren();
      const rows = (data && data.top_k) || [];
      if (!rows.length) {
        screenWrap.appendChild(el("p", "c120-card-sub",
          "Triagem 2 Estágios (" + (data && data.status ? data.status : "indisponível") + "): sem rotas candidatas no banco nativo."));
        return;
      }
      const table = el("table", "c120-table");
      const thead = el("thead");
      const tr = el("tr");
      for (const h of ["Rota", "Dist. (km)", "Demanda Y/J/F", "Cabine Y/J/F", "Voos/dia", "Lucro Est./dia", "Evento"]) {
        tr.appendChild(el("th", "", h));
      }
      thead.appendChild(tr);
      table.appendChild(thead);
      const tbody = el("tbody");
      for (const row of rows) {
        const line = el("tr");
        line.appendChild(el("td", "", row.origin_code + " → " + row.destination_code));
        line.appendChild(el("td", "", String(row.distance_km)));
        line.appendChild(el("td", "", row.daily_demand.y + "/" + row.daily_demand.j + "/" + row.daily_demand.f));
        line.appendChild(el("td", "", row.layout_yjf.y + "/" + row.layout_yjf.j + "/" + row.layout_yjf.f));
        line.appendChild(el("td", "", String(row.legs_per_day)));
        line.appendChild(el("td", "", fmtUsd(row.profit_per_day)));
        line.appendChild(el("td", "", row.event_demand_boosted ? "Sim" : "Não"));
        tbody.appendChild(line);
      }
      table.appendChild(tbody);
      screenWrap.appendChild(table);
    }

    refresh();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountPanel);
  } else {
    mountPanel();
  }
})();
