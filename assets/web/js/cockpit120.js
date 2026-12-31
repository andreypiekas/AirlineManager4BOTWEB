/* AM/04 Cockpit 120%, Organized Parameters & Intuitive Aircraft Purchase Control */
(function () {
  "use strict";

  const STORAGE_KEY = "am4_hubs_sections_v1";
  const THEME_STORAGE_KEY = "am4_efb_theme";

  // Crisp 1.65px geometric SVG stroke icons (Avionics / EFB — zero raw emojis)
  const SVG_ICONS = {
    gauge: '<path d="M12 14l4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
    terminal: '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
    sliders: '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="2" y1="14" x2="6" y2="14"/><line x1="10" y1="8" x2="14" y2="8"/><line x1="18" y1="16" x2="22" y2="16"/>',
    route: '<circle cx="6" cy="19" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/><circle cx="18" cy="5" r="3"/>',
    building: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4"/><path d="M8 6h.01M16 6h.01M12 6h.01M12 10h.01M12 14h.01M16 10h.01M16 14h.01M8 10h.01M8 14h.01"/>',
    plane: '<path d="M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z"/>',
    wallet: '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>',
    star: '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    fuel: '<line x1="3" y1="22" x2="15" y2="22"/><line x1="4" y1="9" x2="14" y2="9"/><path d="M14 22V4a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v18"/><path d="M14 13h2a2 2 0 0 1 2 2v2a2 2 0 0 0 2 2a2 2 0 0 0 2-2V9.83a2 2 0 0 0-.59-1.42L18 5"/>',
    leaf: '<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.48 19 2c1 2 2 4.18 2 8 0 5.5-4.78 10-10 10z"/><path d="M2 21c0-3 1.85-5.36 5.08-6C9.5 14.52 12 13 13 12"/>',
    target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
    search: '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
    moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
    shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
    cpu: '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>',
    send: '<line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/>',
    key: '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6"/><path d="m15.5 7.5 3 3L22 7l-3-3"/>',
    archive: '<rect x="2" y="4" width="20" height="5" rx="1"/><path d="M4 9v9a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9"/><path d="M10 13h4"/>',
    wrench: '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    bell: '<path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/>',
    alert: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    check: '<polyline points="20 6 9 17 4 12"/>',
    eye: '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
    eyeOff: '<path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" y1="2" x2="22" y2="22"/>',
    trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    save: '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/>',
    globe: '<circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
    flask: '<path d="M10 2v7.527a2 2 0 0 1-.211.896L4.72 20.55a1 1 0 0 0 .9 1.45h12.76a1 1 0 0 0 .9-1.45l-5.069-10.127A2 2 0 0 1 14 9.527V2"/><path d="M8.5 2h7"/><path d="M7 16h10"/>',
    play: '<polygon points="6 3 20 12 6 21 6 3"/>',
    stop: '<rect x="5" y="5" width="14" height="14" rx="2"/>',
    refresh: '<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/>',
    ban: '<circle cx="12" cy="12" r="10"/><line x1="4.93" y1="4.93" x2="19.07" y2="19.07"/>',
    layers: '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    barChart: '<line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/>',
    radar: '<path d="M19.07 4.93A10 10 0 0 0 6.99 3.34"/><path d="M4 6h.01"/><path d="M2.29 9.62A10 10 0 1 0 21.31 8.35"/><path d="M16.24 7.76A6 6 0 1 0 8.23 16.67"/><path d="M12 18h.01"/><path d="M17.99 11.66A6 6 0 0 1 15.77 16.67"/><circle cx="12" cy="12" r="2"/><path d="m13.41 10.59 5.66-5.66"/>',
    award: '<circle cx="12" cy="8" r="6"/><path d="M15.477 12.89 17 22l-5-3-5 3 1.523-9.11"/>',
  };

  function svgIcon(name, small) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("class", small ? "efb-ico efb-ico-sm" : "efb-ico");
    const body = SVG_ICONS[name] || SVG_ICONS.gauge;
    // Safe static SVG path templates (never user input)
    svg.innerHTML = body;
    return svg;
  }

  function setIconText(node, iconName, text, small) {
    node.textContent = "";
    if (iconName) node.appendChild(svgIcon(iconName, small));
    if (text !== undefined && text !== null && text !== "") {
      node.appendChild(document.createTextNode(String(text)));
    }
    return node;
  }

  function elIcon(tag, className, iconName, text, small) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    return setIconText(node, iconName, text, small);
  }

  function stripLeadingSymbols(text) {
    return String(text || "")
      .replace(/^[\u{1F300}-\u{1FAFF}\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\s]+/gu, "")
      .trim();
  }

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

  async function fetchJson(url, opts) {
    const init = Object.assign({ headers: { "X-AM4": "1" }, credentials: "same-origin" }, opts || {});
    init.headers = Object.assign({ "X-AM4": "1" }, (opts && opts.headers) || {});
    const res = await fetch(url, init);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg = (data && (data.message || data.error)) || ("HTTP " + res.status);
      const err = new Error(msg);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function postJson(url, body) {
    return fetchJson(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-AM4": "1" },
      body: JSON.stringify(body || {}),
    });
  }

  // Shared prefill handoff so Cockpit 120% "Cotar" jumps straight into #purchase pre-filled
  let pendingRoutePrefill = null;
  let purchasePrefillCallback = null;

  function jumpToPurchaseWithRoute(row) {
    pendingRoutePrefill = row;
    location.hash = "#purchase";
    if (typeof purchasePrefillCallback === "function") {
      purchasePrefillCallback(row);
    }
  }

  // =========================================================================
  // 1. ORGANIZED PARAMETERS (#settingsView)
  // =========================================================================
  const PARAM_GROUPS = {
    Mercado: [
      {
        icon: "fuel",
        title: "Combustível & CO₂",
        sub: "Preços-alvo e limites por compra",
        keys: ["fuel_price_good", "co2_price_good", "fuel_quantity_buy", "co2_quantity_buy", "market_max_spend_pct"],
      },
      {
        icon: "barChart",
        title: "Estoque & Compra Inteligente",
        sub: "Histórico de preços e reserva de tanques",
        keys: ["smart_buy", "min_stock_pct", "stock_days", "buy_percentile", "excellent_percentile", "history_days"],
      },
      {
        icon: "clock",
        title: "Ritmo dos Ciclos",
        sub: "Intervalo entre verificações do bot",
        wide: true,
        keys: ["cycle_min_minutes", "cycle_max_minutes"],
      },
    ],
    Frota: [
      {
        icon: "wrench",
        title: "Manutenção & Oficina",
        sub: "Reparos, A-checks, assentos e melhorias",
        keys: ["auto_repair", "auto_check", "repair_wear_pct", "check_hours_min", "auto_seats", "auto_mods", "seats_max_payback"],
      },
      {
        icon: "route",
        title: "Rotas, Duplicidades & Tarifas",
        sub: "Criação automática, preços e controle de rotas repetidas",
        keys: [
          "auto_route", "optimal_ticket_pricing", "analyze_duplicate_routes",
          "allow_duplicate_routes", "reroute_duplicates", "route_max_distance",
          "route_max_distance_big", "route_min_runway", "route_min_profit_gain_pct",
        ],
      },
      {
        icon: "building",
        title: "Hangar & Caixa Operacional",
        sub: "Vagas livres, reserva mínima e ritmo por ciclo",
        wide: true,
        keys: ["auto_hangar", "hangar_min_free", "cash_reserve", "fleet_actions_per_cycle"],
      },
    ],
    Aeronaves: [
      {
        icon: "sliders",
        title: "Motorização & Catálogo",
        sub: "Preferência de motor e pesquisa somente leitura de variantes",
        wide: true,
        keys: ["engine_strategy", "engine_name", "collect_engine_catalog", "engine_models_per_cycle"],
      },
    ],
    Opções: [
      {
        icon: "plane",
        title: "Decolagens & Proteção de Rotas",
        sub: "Controle de despacho e bloqueio de duplicidades",
        keys: ["auto_depart", "block_duplicate_departures", "selective_depart"],
      },
      {
        icon: "fuel",
        title: "Abastecimento, Marketing & Tarefas",
        sub: "Compras operacionais e campanhas de reputação",
        keys: [
          "autobuy_fuel", "autobuy_co2", "auto_marketing", "marketing_eco",
          "marketing_sync_waves", "marketing_campaign", "marketing_hours", "auto_checklist",
        ],
      },
      {
        icon: "cpu",
        title: "Sistema, Navegador & Simulação",
        sub: "Execução, sessão do Chrome e sincronização de saldo",
        wide: true,
        keys: ["dry_run", "start_on_launch", "keep_session", "headless", "auto_restart", "cash_sync_seconds"],
      },
    ],
    Telegram: [
      {
        icon: "bell",
        title: "Controle Geral & Resumo",
        sub: "Chave principal, erros, status e resumo diário",
        keys: ["telegram", "telegram_errors", "telegram_status", "telegram_daily", "summary_hour"],
      },
      {
        icon: "plane",
        title: "Compras & Investimentos",
        sub: "Aeronaves compradas, hangar e relatórios de expansão",
        highlightKeys: ["telegram_aircraft"],
        keys: [
          "telegram_aircraft", "telegram_hangar", "telegram_expansion",
          "telegram_investment_daily", "telegram_investment_events",
        ],
      },
      {
        icon: "radar",
        title: "Operação Diária",
        sub: "Decolagens, combustível, CO₂, manutenção e oficina",
        wide: true,
        keys: [
          "telegram_departures", "telegram_fuel", "telegram_co2", "telegram_routes",
          "telegram_maintenance", "telegram_workshop", "telegram_marketing",
          "telegram_checklist", "telegram_simulation",
        ],
      },
    ],
  };

  const LEGACY_KEYS = new Set([
    "autobuy_aircraft", "save_for_goal", "goal_invest",
    "purchase_strategy", "goal_model", "aircraft_model", "aircraft_max_price",
    "experimental_id_batch_depart",
  ]);

  function getActiveSettingsTabKey() {
    const active = document.querySelector("#tabs button.on");
    if (!active) return "";
    if (active.id === "c120AccountTabBtn") return "Conta";
    if (active.id === "c120LegacyTabBtn") return "Legado";
    const txt = (active.textContent || "").trim();
    if (txt.includes("Mercado") || txt.includes("Market")) return "Mercado";
    if (txt.includes("Frota") || txt.includes("Fleet")) return "Frota";
    if (txt.includes("Aeronaves") || txt.includes("Aircraft")) return "Aeronaves";
    if (txt.includes("Opções") || txt.includes("Options")) return "Opções";
    if (txt.includes("Telegram")) return "Telegram";
    return "";
  }

  function extractRowKey(row) {
    const keyed = row.querySelector('[id^="f_"]');
    if (keyed && keyed.id) return keyed.id.slice(2);
    const lab = row.querySelector("label[for]");
    if (lab && lab.htmlFor && lab.htmlFor.startsWith("f_")) return lab.htmlFor.slice(2);
    return "";
  }

  function enhanceSettingsView() {
    const settingsCard = document.getElementById("parameters");
    const panel = document.getElementById("panel");
    const saveBanner = document.getElementById("saveBanner");
    if (!settingsCard || !panel) return;

    // Add quick filter toolbar above #panel once
    let toolbar = document.getElementById("c120ParamsToolbar");
    let searchInput = null;
    let countLabel = null;
    if (!toolbar) {
      toolbar = el("div", "c120-params-toolbar");
      toolbar.id = "c120ParamsToolbar";
      searchInput = el("input", "c120-params-search");
      searchInput.type = "search";
      searchInput.placeholder = "Filtrar parâmetros nesta aba (ex.: combustível, hangar, telegram)...";
      searchInput.setAttribute("aria-label", "Filtrar parâmetros");
      countLabel = el("span", "c120-params-count", "");
      toolbar.appendChild(searchInput);
      toolbar.appendChild(countLabel);
      panel.insertAdjacentElement("beforebegin", toolbar);

      searchInput.addEventListener("input", () => applySettingsFilter(panel, searchInput.value, countLabel));
    } else {
      searchInput = toolbar.querySelector("input");
      countLabel = toolbar.querySelector(".c120-params-count");
    }

    // Add quick Save button inside saveBanner so user doesn't have to scroll down
    if (saveBanner && !document.getElementById("c120QuickSaveBtn")) {
      const quickSave = elIcon("button", "c120-btn c120-btn-primary c120-quick-save", "save", "Salvar agora", true);
      quickSave.type = "button";
      quickSave.id = "c120QuickSaveBtn";
      quickSave.hidden = true;
      quickSave.addEventListener("click", () => {
        const realSave = panel.querySelector(".actions button.primary");
        if (realSave) realSave.click();
      });
      saveBanner.appendChild(quickSave);
      const bannerObs = new MutationObserver(() => {
        const pending = saveBanner.dataset.state === "pending";
        const hasRealSave = Boolean(panel.querySelector(".actions button.primary"));
        quickSave.hidden = !(pending && hasRealSave);
      });
      bannerObs.observe(saveBanner, { attributes: true, attributeFilter: ["data-state"] });
    }

    let reorganizing = false;

    async function renderLegacyTab() {
      reorganizing = true;
      try {
        const tabsBar = document.getElementById("tabs");
        if (tabsBar) {
          for (const b of Array.from(tabsBar.querySelectorAll("button"))) {
            const isLeg = b.id === "c120LegacyTabBtn";
            b.classList.toggle("on", isLeg);
            b.setAttribute("aria-selected", String(isLeg));
          }
        }
        panel.textContent = "";
        panel.appendChild(el("p", "c120-card-sub", "Carregando parâmetros legados..."));
        const data = await fetchJson("/api/settings");
        const findSwitch = k => {
          for (const tab of (data.tabs || [])) {
            const s = (tab.switches || []).find(x => x.key === k);
            if (s) return s;
          }
          return null;
        };
        const findField = k => {
          for (const tab of (data.tabs || [])) {
            const f = (tab.fields || []).find(x => x.key === k);
            if (f) return f;
          }
          return null;
        };
        const findText = k => (data.text || []).find(x => x.key === k) || null;

        const grid = el("div", "c120-param-grid");

        const callout = el("div", "c120-param-callout");
        const left = el("div");
        left.appendChild(elIcon("strong", "", "archive", "Fluxo Legado & Opções Experimentais", true));
        left.appendChild(el("span", "",
          "Mantido apenas por compatibilidade. Para configurar e comprar aeronaves no modo atual (G3), use Compra de Aeronaves."));
        const goBtn = el("button", "c120-btn c120-btn-primary", "Ir para Compra de Aeronaves →");
        goBtn.type = "button";
        goBtn.addEventListener("click", () => { location.hash = "#purchase"; });
        callout.appendChild(left);
        callout.appendChild(goBtn);
        grid.appendChild(callout);

        const statusMsg = el("div", "c120-status-msg", "");
        function makeSwitchRow(meta) {
          if (!meta) return null;
          const row = el("div", "row");
          const lab = el("label");
          lab.textContent = meta.label;
          if (meta.help) lab.appendChild(el("small", "c120-row-help", meta.help));
          const sw = el("label", "switch");
          sw.id = "f_" + meta.key;
          const inp = el("input");
          inp.type = "checkbox";
          inp.checked = Boolean(meta.value);
          inp.addEventListener("change", async () => {
            inp.disabled = true;
            statusMsg.className = "c120-status-msg";
            statusMsg.textContent = "Salvando " + meta.label + "...";
            try {
              await postJson("/api/settings", { options: { [meta.key]: inp.checked } });
              statusMsg.className = "c120-status-msg ok";
              statusMsg.textContent = "Salvo: " + meta.label + " · " + (inp.checked ? "Ativado" : "Desativado");
            } catch (err) {
              inp.checked = !inp.checked;
              statusMsg.className = "c120-status-msg err";
              statusMsg.textContent = "Erro ao salvar: " + err.message;
            } finally {
              inp.disabled = false;
            }
          });
          sw.appendChild(inp);
          sw.appendChild(document.createElement("span"));
          row.appendChild(lab);
          row.appendChild(sw);
          return row;
        }

        // Card 1: Legacy Aircraft Switches & Strategy
        const cardBuy = el("section", "c120-param-card");
        const h1 = el("div", "c120-param-head");
        const h1Wrap = el("div");
        h1Wrap.appendChild(elIcon("h3", "", "alert", "Compra Legada de Aeronaves", true));
        h1Wrap.appendChild(el("span", "c120-param-sub", "Fluxo automático antigo (mantenha desligado ao usar G3)"));
        h1.appendChild(h1Wrap);
        cardBuy.appendChild(h1);
        for (const key of ["autobuy_aircraft", "save_for_goal", "goal_invest"]) {
          const r = makeSwitchRow(findSwitch(key));
          if (r) cardBuy.appendChild(r);
        }

        // Card 2: Legacy Model & Price Values
        const cardModels = el("section", "c120-param-card");
        const h2 = el("div", "c120-param-head");
        const h2Wrap = el("div");
        h2Wrap.appendChild(elIcon("h3", "", "target", "Modelos & Preço do Modo Legado", true));
        h2Wrap.appendChild(el("span", "c120-param-sub", "Meta legada, modelo fixo e teto sem meta"));
        h2.appendChild(h2Wrap);
        cardModels.appendChild(h2);

        const dl = el("datalist");
        dl.id = "c120LegacyModels";
        for (const name of (data.aircraft_options || [])) {
          const opt = document.createElement("option");
          opt.value = name;
          dl.appendChild(opt);
        }
        cardModels.appendChild(dl);

        const legacyInputs = {};
        for (const [kind, key, isNum] of [
          ["text", "goal_model", false],
          ["text", "aircraft_model", false],
          ["settings", "aircraft_max_price", true],
        ]) {
          const meta = kind === "text" ? findText(key) : findField(key);
          if (!meta) continue;
          const row = el("div", "row");
          const lab = el("label");
          lab.htmlFor = "legacy_" + key;
          lab.textContent = meta.label;
          if (meta.help) lab.appendChild(el("small", "c120-row-help", meta.help));
          const inp = el("input");
          inp.id = "legacy_" + key;
          inp.type = isNum ? "number" : "text";
          if (!isNum) inp.setAttribute("list", "c120LegacyModels");
          inp.value = meta.value ?? "";
          legacyInputs[key] = { kind, inp, isNum };
          row.appendChild(lab);
          row.appendChild(inp);
          cardModels.appendChild(row);
        }

        // Card 3: Experimental Options
        const cardExp = el("section", "c120-param-card is-wide");
        const h3 = el("div", "c120-param-head");
        const h3Wrap = el("div");
        h3Wrap.appendChild(elIcon("h3", "", "flask", "Opções Experimentais", true));
        h3Wrap.appendChild(el("span", "c120-param-sub", "Recursos experimentais isolados da operação principal"));
        h3.appendChild(h3Wrap);
        cardExp.appendChild(h3);
        const expRow = makeSwitchRow(findSwitch("experimental_id_batch_depart"));
        if (expRow) cardExp.appendChild(expRow);

        grid.appendChild(cardBuy);
        grid.appendChild(cardModels);
        grid.appendChild(cardExp);

        const footer = el("div", "c120-param-footer");
        const saveLegacyBtn = elIcon("button", "c120-btn c120-btn-primary", "save", "Salvar valores legados", true);
        saveLegacyBtn.type = "button";
        saveLegacyBtn.addEventListener("click", async () => {
          saveLegacyBtn.disabled = true;
          statusMsg.className = "c120-status-msg";
          statusMsg.textContent = "Salvando parâmetros legados...";
          try {
            const payload = { settings: {}, text: {} };
            for (const [k, item] of Object.entries(legacyInputs)) {
              if (item.isNum) payload.settings[k] = parseInt(item.inp.value || "0", 10) || 0;
              else payload.text[k] = item.inp.value.trim();
            }
            await postJson("/api/settings", payload);
            statusMsg.className = "c120-status-msg ok";
            statusMsg.textContent = "Parâmetros legados salvos com sucesso!";
          } catch (err) {
            statusMsg.className = "c120-status-msg err";
            statusMsg.textContent = "Erro ao salvar: " + err.message;
          } finally {
            saveLegacyBtn.disabled = false;
          }
        });
        footer.appendChild(saveLegacyBtn);
        footer.appendChild(statusMsg);

        panel.textContent = "";
        panel.appendChild(grid);
        panel.appendChild(footer);
        panel.dataset.c120Organized = "1";
        if (searchInput) {
          searchInput.value = "";
          applySettingsFilter(panel, "", countLabel);
        }
      } catch (err) {
        panel.textContent = "";
        panel.appendChild(el("p", "c120-status-msg err", "Erro ao carregar aba Legado: " + err.message));
      } finally {
        reorganizing = false;
      }
    }

    async function renderAccountTab() {
      reorganizing = true;
      try {
        const tabsBar = document.getElementById("tabs");
        if (tabsBar) {
          for (const b of Array.from(tabsBar.querySelectorAll("button"))) {
            const isAcc = b.id === "c120AccountTabBtn";
            b.classList.toggle("on", isAcc);
            b.setAttribute("aria-selected", String(isAcc));
          }
        }
        panel.textContent = "";
        panel.appendChild(el("p", "c120-card-sub", "Carregando status seguro das credenciais..."));
        const st = await fetchJson("/api/account/secrets-status");

        const grid = el("div", "c120-param-grid");

        // Security callout
        const callout = el("div", "c120-param-callout");
        const left = el("div");
        left.appendChild(elIcon("strong", "", "key", "Conta do Jogo & Bot do Telegram (Preenchimento Seguro)", true));
        left.appendChild(el("span", "",
          "Senhas e tokens são gravados localmente em secrets.ini (permissão privada 0600), nunca aparecem em texto puro após salvos e nunca vão para os logs."));
        callout.appendChild(left);
        grid.appendChild(callout);

        // --- Card 1: Game Login (AM4) ---
        const loginCard = el("section", "c120-param-card");
        const lHead = el("div", "c120-param-head");
        const lHeadLeft = el("div");
        lHeadLeft.appendChild(elIcon("h3", "", "plane", "Conta do Jogo (AM4)", true));
        lHeadLeft.appendChild(el("span", "c120-param-sub", "E-mail e senha usados pelo navegador do bot"));
        const lBadge = el("span", "c120-badge " + (st.login.has_username && st.login.has_password ? "c120-ok" : "c120-warning"),
          st.login.has_username && st.login.has_password ? "Configurada" : "Incompleta");
        lHead.appendChild(lHeadLeft);
        lHead.appendChild(lBadge);
        loginCard.appendChild(lHead);

        const lCurrent = el("p", "c120-card-sub",
          st.login.has_username
            ? ("Atual: " + st.login.username_masked + " · Senha: " + (st.login.has_password ? "salva (oculta)" : "não definida"))
            : "Nenhuma conta salva em secrets.ini ainda.");
        loginCard.appendChild(lCurrent);

        const lForm = el("form");
        lForm.setAttribute("autocomplete", "off");
        const lGrid = el("div", "c120-form-grid");
        lGrid.style.gridTemplateColumns = "1fr";
        lGrid.style.marginTop = "10px";

        const userBox = el("div", "c120-field");
        const userLab = el("label", "", "E-mail ou usuário do Airline Manager 4");
        userLab.htmlFor = "c120LoginUser";
        const userInp = el("input");
        userInp.id = "c120LoginUser";
        userInp.type = "email";
        userInp.setAttribute("autocomplete", "username");
        userInp.placeholder = st.login.has_username
          ? "Deixe vazio para manter (" + st.login.username_masked + ")"
          : "seuemail@exemplo.com";
        userBox.appendChild(userLab);
        userBox.appendChild(userInp);
        lGrid.appendChild(userBox);

        const pwdBox = el("div", "c120-field");
        const pwdLab = el("label", "", "Senha do jogo (oculta)");
        pwdLab.htmlFor = "c120LoginPwd";
        const pwdWrap = el("div", "c120-secret-input-wrap");
        const pwdInp = el("input");
        pwdInp.id = "c120LoginPwd";
        pwdInp.type = "password";
        pwdInp.setAttribute("autocomplete", "new-password");
        pwdInp.placeholder = st.login.has_password
          ? "•••••••• (deixe vazio para manter a senha atual)"
          : "Digite a senha da conta AM4";
        const pwdEye = elIcon("button", "c120-btn c120-btn-sm", "eye", "", true);
        pwdEye.type = "button";
        pwdEye.title = "Mostrar/ocultar senha enquanto digita";
        pwdEye.setAttribute("aria-label", "Mostrar ou ocultar senha");
        pwdEye.addEventListener("click", () => {
          const showing = pwdInp.type === "text";
          pwdInp.type = showing ? "password" : "text";
          setIconText(pwdEye, showing ? "eye" : "eyeOff", "", true);
        });
        pwdWrap.appendChild(pwdInp);
        pwdWrap.appendChild(pwdEye);
        pwdBox.appendChild(pwdLab);
        pwdBox.appendChild(pwdWrap);
        pwdBox.appendChild(el("small", "", "A senha é apagada do campo imediatamente após salvar."));
        lGrid.appendChild(pwdBox);
        lForm.appendChild(lGrid);

        const lActions = el("div", "c120-actions");
        const btnSaveLogin = elIcon("button", "c120-btn c120-btn-primary", "save", "Salvar conta do jogo", true);
        btnSaveLogin.type = "submit";
        const btnClearLogin = elIcon("button", "c120-btn c120-btn-danger", "trash", "Esquecer login", true);
        btnClearLogin.type = "button";
        lActions.appendChild(btnSaveLogin);
        lActions.appendChild(btnClearLogin);
        lForm.appendChild(lActions);
        const lMsg = el("div", "c120-status-msg", "");
        lForm.appendChild(lMsg);
        loginCard.appendChild(lForm);

        lForm.addEventListener("submit", async ev => {
          ev.preventDefault();
          btnSaveLogin.disabled = true;
          lMsg.className = "c120-status-msg";
          lMsg.textContent = "Salvando credenciais de forma segura...";
          try {
            const res = await postJson("/api/account/credentials", {
              login: { username: userInp.value.trim(), password: pwdInp.value },
            });
            pwdInp.value = "";
            pwdInp.type = "password";
            setIconText(pwdEye, "eye", "", true);
            userInp.value = "";
            const nextSt = (res && res.status && res.status.login) || {};
            lBadge.className = "c120-badge " + (nextSt.has_username && nextSt.has_password ? "c120-ok" : "c120-warning");
            lBadge.textContent = nextSt.has_username && nextSt.has_password ? "Configurada" : "Incompleta";
            lCurrent.textContent = nextSt.has_username
              ? ("Atual: " + nextSt.username_masked + " · Senha: salva (oculta)")
              : "Nenhuma conta salva.";
            lMsg.className = "c120-status-msg ok";
            lMsg.textContent = res.message || "Conta do jogo salva com segurança!";
          } catch (err) {
            lMsg.className = "c120-status-msg err";
            lMsg.textContent = "Erro: " + err.message;
          } finally {
            btnSaveLogin.disabled = false;
          }
        });

        btnClearLogin.addEventListener("click", async () => {
          if (!window.confirm("Remover e-mail e senha do jogo salvos em secrets.ini? (O Telegram e o token do painel serão preservados.)")) {
            return;
          }
          btnClearLogin.disabled = true;
          try {
            const res = await postJson("/api/account/credentials", { login: { clear: true } });
            pwdInp.value = "";
            userInp.value = "";
            lBadge.className = "c120-badge c120-warning";
            lBadge.textContent = "Incompleta";
            lCurrent.textContent = "Nenhuma conta salva em secrets.ini.";
            lMsg.className = "c120-status-msg ok";
            lMsg.textContent = res.message || "Login removido.";
          } catch (err) {
            lMsg.className = "c120-status-msg err";
            lMsg.textContent = "Erro: " + err.message;
          } finally {
            btnClearLogin.disabled = false;
          }
        });

        // --- Card 2: Telegram Bot Token + Auto-Detect Chat ID ---
        const tgCard = el("section", "c120-param-card");
        const tHead = el("div", "c120-param-head");
        const tHeadLeft = el("div");
        tHeadLeft.appendChild(elIcon("h3", "", "send", "Bot do Telegram & Chat ID", true));
        tHeadLeft.appendChild(el("span", "c120-param-sub", "Configure o bot e descubra o Chat ID direto por aqui"));
        const tBadge = el("span", "c120-badge " + (st.telegram.enabled ? "c120-ok" : "c120-warning"),
          st.telegram.enabled ? "Conectado" : "Pendente");
        tHead.appendChild(tHeadLeft);
        tHead.appendChild(tBadge);
        tgCard.appendChild(tHead);

        const tCurrent = el("p", "c120-card-sub",
          st.telegram.has_bot_token
            ? ("Token atual: " + st.telegram.bot_token_masked + " · Chat ID: " + (st.telegram.chat_id || "não definido"))
            : "Nenhum Bot Token configurado ainda.");
        tgCard.appendChild(tCurrent);

        const tGrid = el("div", "c120-form-grid");
        tGrid.style.gridTemplateColumns = "1fr";
        tGrid.style.marginTop = "10px";

        const tokBox = el("div", "c120-field");
        const tokLab = el("label", "", "Bot Token (obtido no @BotFather)");
        tokLab.htmlFor = "c120TgToken";
        const tokWrap = el("div", "c120-secret-input-wrap");
        const tokInp = el("input");
        tokInp.id = "c120TgToken";
        tokInp.type = "password";
        tokInp.setAttribute("autocomplete", "off");
        tokInp.placeholder = st.telegram.has_bot_token
          ? "•••••••• (deixe vazio para manter o token atual)"
          : "123456789:ABCdefGHIjklMNOpqrsTUVwxyz";
        const tokEye = elIcon("button", "c120-btn c120-btn-sm", "eye", "", true);
        tokEye.type = "button";
        tokEye.title = "Mostrar/ocultar token enquanto cola";
        tokEye.setAttribute("aria-label", "Mostrar ou ocultar token");
        tokEye.addEventListener("click", () => {
          const showing = tokInp.type === "text";
          tokInp.type = showing ? "password" : "text";
          setIconText(tokEye, showing ? "eye" : "eyeOff", "", true);
        });
        tokWrap.appendChild(tokInp);
        tokWrap.appendChild(tokEye);
        tokBox.appendChild(tokLab);
        tokBox.appendChild(tokWrap);
        tGrid.appendChild(tokBox);

        const chatBox = el("div", "c120-field");
        const chatLab = el("label", "", "Chat ID (seu usuário ou grupo)");
        chatLab.htmlFor = "c120TgChatId";
        const chatInp = el("input");
        chatInp.id = "c120TgChatId";
        chatInp.type = "text";
        chatInp.inputMode = "numeric";
        chatInp.value = st.telegram.chat_id || "";
        chatInp.placeholder = "Ex.: 123456789 ou -1001234567890";
        chatBox.appendChild(chatLab);
        chatBox.appendChild(chatInp);
        tGrid.appendChild(chatBox);
        tgCard.appendChild(tGrid);

        // Chat ID Auto-Discovery Box
        const discoverBox = el("div", "c120-chat-discover");
        discoverBox.appendChild(elIcon("strong", "efb-ico-label", "search", "Não sabe o Chat ID? Descubra pelo próprio bot:", true));
        discoverBox.appendChild(el("p", "c120-card-sub",
          "1) Cole o Bot Token acima (ou use o já salvo). 2) Abra o Telegram e envie /start ou «oi» para o seu bot. 3) Clique no botão abaixo."));
        const btnDetect = elIcon("button", "c120-btn", "search", "Detectar Chat ID pelo bot", true);
        btnDetect.type = "button";
        btnDetect.style.marginTop = "8px";
        discoverBox.appendChild(btnDetect);
        const detectMsg = el("div", "c120-status-msg", "");
        discoverBox.appendChild(detectMsg);
        const chatList = el("div", "c120-chat-list");
        discoverBox.appendChild(chatList);
        tgCard.appendChild(discoverBox);

        btnDetect.addEventListener("click", async () => {
          btnDetect.disabled = true;
          detectMsg.className = "c120-status-msg";
          detectMsg.textContent = "Consultando mensagens recentes no Telegram...";
          chatList.replaceChildren();
          try {
            const res = await postJson("/api/account/telegram-detect-chat", {
              bot_token: tokInp.value.trim(),
            });
            detectMsg.className = "c120-status-msg ok";
            detectMsg.textContent = res.message || "Consulta concluída.";
            const chats = res.chats || [];
            if (chats.length === 1) {
              chatInp.value = chats[0].chat_id;
            }
            for (const c of chats) {
              const item = el("div", "c120-chat-item");
              const info = el("div");
              info.appendChild(el("strong", "", c.label + " · ID " + c.chat_id));
              info.appendChild(el("small", "",
                "Tipo: " + c.type
                + (c.username ? " · @" + c.username : "")
                + (c.last_text ? " · Última: «" + c.last_text + "»" : "")));
              const useBtn = el("button", "c120-btn c120-btn-primary c120-btn-sm", "Usar este ID");
              useBtn.type = "button";
              useBtn.addEventListener("click", () => {
                chatInp.value = c.chat_id;
                detectMsg.className = "c120-status-msg ok";
                detectMsg.textContent = "Chat ID " + c.chat_id + " preenchido! Agora clique em «Salvar Telegram».";
              });
              item.appendChild(info);
              item.appendChild(useBtn);
              chatList.appendChild(item);
            }
          } catch (err) {
            detectMsg.className = "c120-status-msg err";
            detectMsg.textContent = err.message;
          } finally {
            btnDetect.disabled = false;
          }
        });

        const tActions = el("div", "c120-actions");
        const btnSaveTg = elIcon("button", "c120-btn c120-btn-primary", "save", "Salvar Telegram", true);
        btnSaveTg.type = "button";
        const btnTestTg = elIcon("button", "c120-btn", "send", "Enviar teste", true);
        btnTestTg.type = "button";
        tActions.appendChild(btnSaveTg);
        tActions.appendChild(btnTestTg);
        tgCard.appendChild(tActions);
        const tMsg = el("div", "c120-status-msg", "");
        tgCard.appendChild(tMsg);

        btnSaveTg.addEventListener("click", async () => {
          btnSaveTg.disabled = true;
          tMsg.className = "c120-status-msg";
          tMsg.textContent = "Salvando configuração do Telegram...";
          try {
            const res = await postJson("/api/account/credentials", {
              telegram: { bot_token: tokInp.value.trim(), chat_id: chatInp.value.trim() },
            });
            tokInp.value = "";
            tokInp.type = "password";
            setIconText(tokEye, "eye", "", true);
            const nextTg = (res && res.status && res.status.telegram) || {};
            tBadge.className = "c120-badge " + (nextTg.enabled ? "c120-ok" : "c120-warning");
            tBadge.textContent = nextTg.enabled ? "Conectado" : "Pendente";
            tCurrent.textContent = nextTg.has_bot_token
              ? ("Token atual: " + nextTg.bot_token_masked + " · Chat ID: " + (nextTg.chat_id || "não definido"))
              : "Nenhum Bot Token configurado.";
            tMsg.className = "c120-status-msg ok";
            tMsg.textContent = res.message || "Telegram salvo! Você já pode clicar em Enviar teste.";
          } catch (err) {
            tMsg.className = "c120-status-msg err";
            tMsg.textContent = "Erro: " + err.message;
          } finally {
            btnSaveTg.disabled = false;
          }
        });

        btnTestTg.addEventListener("click", async () => {
          btnTestTg.disabled = true;
          tMsg.className = "c120-status-msg";
          tMsg.textContent = "Enviando mensagem de teste ao Telegram...";
          try {
            const res = await postJson("/api/control", { action: "telegram_test" });
            tMsg.className = "c120-status-msg " + (res.ok ? "ok" : "err");
            tMsg.textContent = res.message || "Teste enviado.";
          } catch (err) {
            tMsg.className = "c120-status-msg err";
            tMsg.textContent = "Erro ao testar: " + err.message;
          } finally {
            btnTestTg.disabled = false;
          }
        });

        grid.appendChild(loginCard);
        grid.appendChild(tgCard);

        panel.textContent = "";
        panel.appendChild(grid);
        panel.dataset.c120Organized = "1";
        if (searchInput) {
          searchInput.value = "";
          if (countLabel) countLabel.textContent = "Credenciais e acesso seguro";
        }
      } catch (err) {
        panel.textContent = "";
        panel.appendChild(el("p", "c120-status-msg err", "Erro ao carregar aba Conta & Acesso: " + err.message));
      } finally {
        reorganizing = false;
      }
    }

    function ensureExtraTabButtons() {
      const tabsBar = document.getElementById("tabs");
      if (!tabsBar) return;
      if (!document.getElementById("c120AccountTabBtn")) {
        const accBtn = elIcon("button", "", "key", "Conta & Acesso", true);
        accBtn.type = "button";
        accBtn.id = "c120AccountTabBtn";
        accBtn.setAttribute("role", "tab");
        accBtn.setAttribute("aria-selected", "false");
        accBtn.addEventListener("click", () => { renderAccountTab(); });
        tabsBar.appendChild(accBtn);
      }
      if (!document.getElementById("c120LegacyTabBtn")) {
        const btn = elIcon("button", "", "archive", "Legado", true);
        btn.type = "button";
        btn.id = "c120LegacyTabBtn";
        btn.setAttribute("role", "tab");
        btn.setAttribute("aria-selected", "false");
        btn.addEventListener("click", () => { renderLegacyTab(); });
        tabsBar.appendChild(btn);
      }
    }

    function reorganizePanel() {
      ensureExtraTabButtons();
      if (reorganizing) return;
      if (panel.dataset.c120Organized === "1") return;
      const tabKey = getActiveSettingsTabKey();
      if (tabKey === "Legado" || tabKey === "Conta") return;
      const groupDefs = PARAM_GROUPS[tabKey];
      if (!groupDefs) return;

      reorganizing = true;
      try {
        // Collect all .row elements + auxiliary elements (datalist, hints, buttons, actions)
        const rowsByKey = new Map();
        const extraRows = [];
        for (const row of Array.from(panel.querySelectorAll(".row"))) {
          const k = extractRowKey(row);
          // Surface the hidden title tooltip as a readable inline subtitle
          const tip = (row.getAttribute("title") || "").trim();
          const label = row.querySelector("label:first-child");
          if (tip && label && !label.querySelector(".c120-row-help")) {
            const help = el("small", "c120-row-help", tip);
            label.appendChild(help);
          }
          if (k && !rowsByKey.has(k)) {
            rowsByKey.set(k, row);
          } else {
            extraRows.push(row);
          }
        }

        const datalists = Array.from(panel.querySelectorAll("datalist"));
        const hints = Array.from(panel.querySelectorAll("p.model-hint"));
        const actions = panel.querySelector(".actions");
        const telegramTestBtn = tabKey === "Telegram"
          ? Array.from(panel.querySelectorAll("button")).find(b => !b.closest(".actions"))
          : null;

        const grid = el("div", "c120-param-grid");

        // On Aeronaves tab, add a crystal-clear shortcut to the new Purchase Control menu
        if (tabKey === "Aeronaves") {
          const callout = el("div", "c120-param-callout");
          const left = el("div");
          left.appendChild(elIcon("strong", "", "plane", "Central de Compra de Aeronaves (Assistida G3 / Política)", true));
          left.appendChild(el("span", "",
            "Configure teto de gasto, modelo, aviso no Telegram e compre passo a passo em um só lugar. Opções da compra antiga foram movidas para a aba Legado."));
          const goBtn = el("button", "c120-btn c120-btn-primary", "Abrir Central de Compra →");
          goBtn.type = "button";
          goBtn.addEventListener("click", () => { location.hash = "#purchase"; });
          callout.appendChild(left);
          callout.appendChild(goBtn);
          grid.appendChild(callout);
        }

        const placed = new Set();
        for (const def of groupDefs) {
          const matchedRows = [];
          for (const key of def.keys) {
            const row = rowsByKey.get(key);
            if (row) {
              matchedRows.push({ key, row });
              placed.add(key);
            }
          }
          if (!matchedRows.length) continue;

          const card = el("section", "c120-param-card" + (def.wide ? " is-wide" : ""));
          const head = el("div", "c120-param-head");
          const titleWrap = el("div");
          titleWrap.appendChild(elIcon("h3", "", def.icon, def.title, true));
          if (def.sub) titleWrap.appendChild(el("span", "c120-param-sub", def.sub));
          head.appendChild(titleWrap);
          card.appendChild(head);

          const body = (tabKey === "Telegram" && def.wide) ? el("div", "telegram-switch-grid") : card;
          if (body !== card) card.appendChild(body);

          for (const { key, row } of matchedRows) {
            if (def.highlightKeys && def.highlightKeys.includes(key)) {
              row.classList.add("c120-row-highlight");
            }
            body.appendChild(row);
          }

          if (tabKey === "Telegram" && def.keys.includes("telegram") && telegramTestBtn) {
            telegramTestBtn.classList.add("c120-btn");
            telegramTestBtn.style.marginTop = "10px";
            card.appendChild(telegramTestBtn);
          }
          if (tabKey === "Aeronaves" && def.keys.includes("engine_strategy") && hints.length) {
            card.appendChild(hints[hints.length - 1]);
          }
          grid.appendChild(card);
        }

        // Any remaining non-legacy ungrouped rows go into "Outros" so nothing active is ever lost.
        // Legacy rows are intentionally omitted here because they live in the dedicated 🏛️ Legado tab.
        const leftovers = [];
        for (const [k, row] of rowsByKey.entries()) {
          if (!placed.has(k) && !LEGACY_KEYS.has(k)) leftovers.push(row);
        }
        for (const row of extraRows) leftovers.push(row);
        if (leftovers.length) {
          const card = el("section", "c120-param-card is-wide");
          const head = el("div", "c120-param-head");
          head.appendChild(el("h3", "", "Outros parâmetros"));
          card.appendChild(head);
          for (const row of leftovers) card.appendChild(row);
          grid.appendChild(card);
        }

        panel.textContent = "";
        for (const dl of datalists) panel.appendChild(dl);
        panel.appendChild(grid);
        if (actions) {
          const footer = el("div", "c120-param-footer");
          footer.appendChild(actions);
          panel.appendChild(footer);
        }
        panel.dataset.c120Organized = "1";
        if (searchInput) {
          searchInput.value = "";
          applySettingsFilter(panel, "", countLabel);
        }
      } finally {
        reorganizing = false;
      }
    }

    const tabsEl = document.getElementById("tabs");
    if (tabsEl) {
      const tabsObs = new MutationObserver(() => ensureExtraTabButtons());
      tabsObs.observe(tabsEl, { childList: true });
    }

    const panelObs = new MutationObserver(() => {
      if (reorganizing) return;
      if (!panel.querySelector(".c120-param-grid") && panel.querySelector(".row")) {
        delete panel.dataset.c120Organized;
        reorganizePanel();
      }
    });
    panelObs.observe(panel, { childList: true });
    if (panel.querySelector(".row")) reorganizePanel();
  }

  function applySettingsFilter(panel, query, countLabel) {
    const q = (query || "").trim().toLocaleLowerCase();
    const cards = Array.from(panel.querySelectorAll(".c120-param-card"));
    let total = 0;
    let visible = 0;
    for (const card of cards) {
      let cardVisible = 0;
      for (const row of Array.from(card.querySelectorAll(".row"))) {
        total += 1;
        const text = (row.textContent || "").toLocaleLowerCase();
        const show = !q || text.includes(q);
        row.hidden = !show;
        if (show) {
          visible += 1;
          cardVisible += 1;
        }
      }
      card.hidden = cardVisible === 0;
    }
    if (countLabel) {
      countLabel.textContent = q ? (visible + " de " + total + " parâmetros") : (total + " parâmetros organizados");
    }
  }

  // =========================================================================
  // 2. DEDICATED AIRCRAFT PURCHASE CONTROL (#purchaseView)
  // =========================================================================
  function mountPurchaseView() {
    const purchaseView = document.getElementById("purchaseView");
    const root = document.getElementById("purchaseAppRoot");
    if (!purchaseView || !root || document.getElementById("c120PurchaseWrap")) return;

    const wrap = el("div", "c120-purchase-wrap");
    wrap.id = "c120PurchaseWrap";
    root.appendChild(wrap);

    // State
    let policyData = null;
    let settingsData = null;
    let readinessData = null;
    let ordersData = null;
    let screeningData = null;
    let selectedMode = "approval";
    let preparedQuote = null;
    let preparedOrderPayload = null;
    let lastLoadAt = 0;

    // --- Top KPI Strip ---
    const kpiGrid = el("div", "c120-grid");
    wrap.appendChild(kpiGrid);

    // --- Card 1: Simplified Purchase Configuration ---
    const cfgCard = el("section", "c120-pcard");
    const cfgHead = el("div", "c120-pcard-head");
    const cfgHeadLeft = el("div");
    cfgHeadLeft.appendChild(el("h2", "", "1 · Configuração Fácil de Compra"));
    cfgHeadLeft.appendChild(el("p", "", "Escolha o modo de operação, o modelo desejado, os limites de gasto e o aviso no Telegram."));
    cfgHead.appendChild(cfgHeadLeft);
    const btnRefreshAll = el("button", "c120-btn", "↻ Atualizar tudo");
    btnRefreshAll.type = "button";
    cfgHead.appendChild(btnRefreshAll);
    cfgCard.appendChild(cfgHead);

    // 3 Mode Cards
    const modeGrid = el("div", "c120-mode-cards");
    const modeDefs = [
      ["analyze", "search", "Somente Analisar", "Apenas estuda rotas e calcula lucros. Nenhuma compra é executada."],
      ["approval", "shield", "Aprovação Assistida (G3)", "Recomendado: você valida a rota e o preço real no jogo e confirma cada compra."],
      ["autonomous", "cpu", "Autônomo (Dentro dos Limites)", "Prepara a política para compras automáticas respeitando os tetos abaixo."],
    ];
    const modeBtns = new Map();
    function setModeUI(mode) {
      selectedMode = mode;
      for (const [m, b] of modeBtns.entries()) b.classList.toggle("is-selected", m === mode);
    }
    for (const [key, iconName, title, desc] of modeDefs) {
      const btn = el("button", "c120-mode-card");
      btn.type = "button";
      btn.appendChild(elIcon("strong", "", iconName, title, true));
      btn.appendChild(el("span", "", desc));
      btn.addEventListener("click", () => setModeUI(key));
      modeBtns.set(key, btn);
      modeGrid.appendChild(btn);
    }
    cfgCard.appendChild(modeGrid);

    // Essential fields grid
    const essGrid = el("div", "c120-form-grid");
    function makeField(id, label, type, hint, extra) {
      const box = el("div", "c120-field");
      const lab = el("label", "", label);
      lab.htmlFor = id;
      const inp = type === "select" ? el("select") : el("input");
      if (type !== "select") inp.type = type;
      inp.id = id;
      if (extra) {
        for (const [k, v] of Object.entries(extra)) {
          if (k === "list") {
            inp.setAttribute("list", String(v));
          } else {
            inp[k] = v;
          }
        }
      }
      box.appendChild(lab);
      box.appendChild(inp);
      if (hint) box.appendChild(el("small", "", hint));
      return { box, inp };
    }

    const fModel = makeField("pModelInput", "Modelo desejado", "text", "Ex.: A380-800 (usado na triagem e compras)", { list: "pModelDatalist", placeholder: "A380-800" });
    const fEngine = makeField("pEngineInput", "Motorização preferida", "text", "Ex.: name:RR Trent 972, fastest, economical ou default", { placeholder: "name:RR Trent 972" });
    const fMaxSingle = makeField("pMaxSingle", "Teto por aeronave (US$)", "number", "Valor máximo permitido por compra", { min: 0, step: 1000000 });
    const fMaxDaily = makeField("pMaxDaily", "Teto diário em 24h (US$)", "number", "Limite total de gastos em 24h", { min: 0, step: 1000000 });
    const fMaxCount = makeField("pMaxCount", "Máx. compras em 24h", "number", "Recomendado: 1 durante homologação", { min: 0, max: 100, step: 1 });
    const fReserve = makeField("pReserve", "Reserva mínima de caixa (US$)", "number", "Saldo que o bot nunca deve gastar", { min: 0, step: 100000 });
    for (const f of [fModel, fEngine, fMaxSingle, fMaxDaily, fMaxCount, fReserve]) essGrid.appendChild(f.box);
    const modelDatalist = el("datalist");
    modelDatalist.id = "pModelDatalist";
    cfgCard.appendChild(modelDatalist);
    cfgCard.appendChild(essGrid);

    // Clear Toggles
    const togglesGrid = el("div", "c120-toggles-grid");
    function makeToggle(id, title, sub) {
      const lab = el("label", "c120-toggle-item");
      const text = el("div");
      text.appendChild(el("strong", "", title));
      text.appendChild(el("small", "", sub));
      const chk = el("input");
      chk.type = "checkbox";
      chk.id = id;
      lab.appendChild(text);
      lab.appendChild(chk);
      togglesGrid.appendChild(lab);
      return chk;
    }
    const tPlanning = makeToggle("pOptPlanning", "Habilitar planejamento inteligente", "Analisa caixa, hangar e melhores rotas");
    const tNewBuy = makeToggle("pOptNewBuy", "Permitir compras pela nova política", "Libera compra assistida/autônoma conforme gate");
    const tTelegram = makeToggle("pOptTelegramAircraft", "Avisar no Telegram ao comprar", "Envia modelo, matrícula, rota e custo");
    cfgCard.appendChild(togglesGrid);

    const legacyAlert = el("div", "c120-param-callout");
    legacyAlert.hidden = true;
    legacyAlert.style.marginBottom = "12px";
    const legacyAlertText = el("div");
    legacyAlertText.appendChild(elIcon("strong", "", "alert", "Compra legada automática está ATIVADA", true));
    legacyAlertText.appendChild(el("span", "", "Desative para evitar conflito com a nova política (ou gerencie em Parâmetros → Legado)."));
    const btnDisableLegacy = el("button", "c120-btn c120-btn-danger c120-btn-sm", "Desligar compra legada");
    btnDisableLegacy.type = "button";
    btnDisableLegacy.addEventListener("click", async () => {
      btnDisableLegacy.disabled = true;
      try {
        await postJson("/api/settings", { options: { autobuy_aircraft: false } });
        legacyAlert.hidden = true;
        cfgMsg.className = "c120-status-msg ok";
        cfgMsg.textContent = "Compra legada desativada.";
      } catch (err) {
        cfgMsg.className = "c120-status-msg err";
        cfgMsg.textContent = "Falha ao desativar legado: " + err.message;
      } finally {
        btnDisableLegacy.disabled = false;
      }
    });
    legacyAlert.appendChild(legacyAlertText);
    legacyAlert.appendChild(btnDisableLegacy);
    cfgCard.appendChild(legacyAlert);

    // Collapsible Advanced Box (hides complex weights & hub thresholds by default!)
    const advDetails = el("details", "c120-advanced-box");
    advDetails.appendChild(el("summary", "", "Ajustes avançados (hubs, payback mínimo e pesos do ranking)"));
    const advGrid = el("div", "c120-form-grid");
    advGrid.style.marginTop = "12px";
    const fCycleSpend = makeField("pMaxCycle", "Máximo por ciclo (US$)", "number", "", { min: 0 });
    const fMinProfit = makeField("pMinProfit", "Lucro diário mínimo (US$)", "number", "", { min: 0 });
    const fPayback = makeField("pPayback", "Payback máximo (dias, 0 = livre)", "number", "", { min: 0, max: 3650 });
    const fHubSingle = makeField("pHubSingle", "Máximo por hub (US$)", "number", "", { min: 0 });
    const fHubPoints = makeField("pHubPoints", "Máximo pontos por hub", "number", "", { min: 0 });
    const fAutoHub = makeField("pAutoHub", "Comprar hubs pela nova política", "select", "");
    fAutoHub.inp.appendChild(new Option("Desativado", "0"));
    fAutoHub.inp.appendChild(new Option("Ativado", "1"));
    for (const f of [fCycleSpend, fMinProfit, fPayback, fHubSingle, fHubPoints, fAutoHub]) advGrid.appendChild(f.box);
    advDetails.appendChild(advGrid);
    cfgCard.appendChild(advDetails);

    // Save + Stop actions
    const cfgActions = el("div", "c120-actions");
    const btnSaveCfg = elIcon("button", "c120-btn c120-btn-primary", "save", "Salvar configuração de compra", true);
    btnSaveCfg.type = "button";
    const btnStopAll = elIcon("button", "c120-btn c120-btn-danger", "ban", "Suspender todas as compras", true);
    btnStopAll.type = "button";
    cfgActions.appendChild(btnSaveCfg);
    cfgActions.appendChild(btnStopAll);
    cfgCard.appendChild(cfgActions);
    const cfgMsg = el("div", "c120-status-msg", "");
    cfgCard.appendChild(cfgMsg);
    wrap.appendChild(cfgCard);

    // --- Card 2: 3-Step Assisted Purchase Wizard (G3) ---
    const wizCard = el("section", "c120-pcard");
    const wizHead = el("div", "c120-pcard-head");
    const wizHeadLeft = el("div");
    wizHeadLeft.appendChild(el("h2", "", "2 · Assistente de Compra Assistida (Passo a Passo G3)"));
    wizHeadLeft.appendChild(el("p", "", "Escolha uma rota rentável, valide o preço exato no jogo sem gastar nada e só então confirme a compra."));
    wizHead.appendChild(wizHeadLeft);
    wizCard.appendChild(wizHead);

    const wizSteps = el("div", "c120-wizard-steps");

    // Step 1: Pick route + aircraft + cabin
    const step1 = el("div", "c120-step-box");
    const s1Title = el("h3", "c120-step-title");
    s1Title.appendChild(el("span", "c120-step-num", "1"));
    s1Title.appendChild(el("span", "", "Escolher rota, aeronave e cabine Y / J / F"));
    step1.appendChild(s1Title);

    const topRoutesWrap = el("div", "c120-table-wrap");
    topRoutesWrap.appendChild(el("p", "c120-card-sub", "Carregando melhores rotas da triagem..."));
    step1.appendChild(topRoutesWrap);

    const s1Grid = el("div", "c120-form-grid");
    s1Grid.style.marginTop = "12px";
    const wModel = makeField("wModelSel", "Modelo (catálogo do jogo)", "select", "Selecione o modelo de aeronave");
    const wEngine = makeField("wEngineSel", "Motor", "select", "Motores observados para o modelo");
    const wOrigin = makeField("wOriginId", "Hub de origem (ID)", "text", "Preenchido ao clicar em Selecionar", { placeholder: "2499" });
    const wDest = makeField("wDestId", "Destino (ID)", "text", "Preenchido ao clicar em Selecionar", { placeholder: "3939" });
    const wDist = makeField("wDistKm", "Distância (km)", "number", "", { min: 1, value: 4760 });
    const wSeatY = makeField("wSeatY", "Assentos Y (Econômica)", "number", "", { min: 0, value: 159 });
    const wSeatJ = makeField("wSeatJ", "Assentos J (Executiva)", "number", "", { min: 0, value: 102 });
    const wSeatF = makeField("wSeatF", "Assentos F (Primeira)", "number", "", { min: 0, value: 79 });
    for (const f of [wModel, wEngine, wOrigin, wDest, wDist, wSeatY, wSeatJ, wSeatF]) s1Grid.appendChild(f.box);
    step1.appendChild(s1Grid);
    const s1SelectedInfo = el("div", "c120-card-sub", "Dica: clique em «Selecionar» em qualquer rota acima para preencher automaticamente Hub, Destino e Cabine ótima.");
    step1.appendChild(s1SelectedInfo);
    wizSteps.appendChild(step1);

    // Step 2: Validate & Quote in Game (Read-Only)
    const step2 = el("div", "c120-step-box");
    const s2Title = el("h3", "c120-step-title");
    s2Title.appendChild(el("span", "c120-step-num", "2"));
    s2Title.appendChild(el("span", "", "Validar rota e cotar preço real no jogo (somente leitura · US$ 0)"));
    step2.appendChild(s2Title);
    const btnValidateQuote = elIcon("button", "c120-btn c120-btn-primary", "search", "Validar Rota & Cotar Preço Real no Jogo", true);
    btnValidateQuote.type = "button";
    step2.appendChild(btnValidateQuote);
    const quoteBox = el("div", "c120-quote-box");
    quoteBox.hidden = true;
    step2.appendChild(quoteBox);
    wizSteps.appendChild(step2);

    // Step 3: Explicit Confirm & Buy 1 unit
    const step3 = el("div", "c120-step-box");
    const s3Title = el("h3", "c120-step-title");
    s3Title.appendChild(el("span", "c120-step-num", "3"));
    s3Title.appendChild(el("span", "", "Autorizar compra real de 1 unidade (G3)"));
    step3.appendChild(s3Title);
    const confirmLabel = el("label", "c120-confirm-row");
    const confirmChk = el("input");
    confirmChk.type = "checkbox";
    confirmChk.disabled = true;
    confirmLabel.appendChild(confirmChk);
    confirmLabel.appendChild(el("span", "", "Confirmo que revisei o modelo, motor, hub de entrega, rota, cabine Y/J/F e o valor exato cotado no Passo 2."));
    step3.appendChild(confirmLabel);
    const btnBuyNow = elIcon("button", "c120-btn c120-btn-primary", "plane", "Comprar 1 Aeronave Agora (G3)", true);
    btnBuyNow.type = "button";
    btnBuyNow.disabled = true;
    step3.appendChild(btnBuyNow);
    const buyResultMsg = el("div", "c120-status-msg", "");
    step3.appendChild(buyResultMsg);
    wizSteps.appendChild(step3);

    wizCard.appendChild(wizSteps);
    wrap.appendChild(wizCard);

    // --- Card 3: Recent Orders & Post-Delivery Queue ---
    const ordCard = el("section", "c120-pcard");
    const ordHead = el("div", "c120-pcard-head");
    const ordHeadLeft = el("div");
    ordHeadLeft.appendChild(el("h2", "", "3 · Pedidos Recentes & Entregas em Andamento"));
    ordHeadLeft.appendChild(el("p", "", "Acompanhamento do diário real de compras e rotas aguardando chegada da aeronave no hub."));
    ordHead.appendChild(ordHeadLeft);
    ordCard.appendChild(ordHead);
    const ordersTableWrap = el("div", "c120-table-wrap");
    ordersTableWrap.appendChild(el("p", "c120-card-sub", "Carregando pedidos..."));
    ordCard.appendChild(ordersTableWrap);
    wrap.appendChild(ordCard);

    // --- Helpers & Rendering ---
    function syncEnginesForModel(modelId, preferredEngineId) {
      wEngine.inp.textContent = "";
      const models = (ordersData && ordersData.catalog_models) || [];
      const found = models.find(m => String(m.id) === String(modelId));
      const engines = (found && found.engines) || [];
      if (!engines.length) {
        wEngine.inp.appendChild(new Option("Motor #7 (RR Trent 972 / padrão)", preferredEngineId || "7"));
        return;
      }
      for (const eng of engines) {
        wEngine.inp.appendChild(new Option(eng.label + " (#" + eng.engine_id + ")", eng.engine_id));
      }
      if (preferredEngineId && engines.some(e => e.engine_id === String(preferredEngineId))) {
        wEngine.inp.value = String(preferredEngineId);
      } else {
        const prefTxt = (fEngine.inp.value || "").replace(/^name:/i, "").trim().toLowerCase();
        const match = prefTxt ? engines.find(e => e.label.toLowerCase().includes(prefTxt)) : null;
        if (match) wEngine.inp.value = match.engine_id;
      }
    }

    wModel.inp.addEventListener("change", () => {
      syncEnginesForModel(wModel.inp.value);
      invalidateQuote();
    });
    for (const f of [wEngine, wOrigin, wDest, wDist, wSeatY, wSeatJ, wSeatF]) {
      f.inp.addEventListener("change", invalidateQuote);
    }

    function invalidateQuote() {
      preparedQuote = null;
      preparedOrderPayload = null;
      confirmChk.checked = false;
      confirmChk.disabled = true;
      btnBuyNow.disabled = true;
    }

    confirmChk.addEventListener("change", () => {
      btnBuyNow.disabled = !(confirmChk.checked && preparedOrderPayload);
    });

    function applyRouteToWizard(row) {
      if (!row) return;
      wOrigin.inp.value = String(row.origin_id || "");
      wDest.inp.value = String(row.destination_id || "");
      wDist.inp.value = String(row.distance_km || 1000);
      if (row.layout_yjf) {
        wSeatY.inp.value = String(row.layout_yjf.y ?? 0);
        wSeatJ.inp.value = String(row.layout_yjf.j ?? 0);
        wSeatF.inp.value = String(row.layout_yjf.f ?? 0);
      }
      s1SelectedInfo.textContent = "Rota selecionada: " + (row.origin_code || row.origin_id)
        + " → " + (row.destination_code || row.destination_id)
        + " (" + row.distance_km + " km · Lucro est.: " + fmtUsd(row.profit_per_day) + "/dia). Agora clique no Passo 2 para validar no jogo.";
      invalidateQuote();
      step2.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    purchasePrefillCallback = applyRouteToWizard;

    function renderKpis() {
      kpiGrid.replaceChildren();
      const cash = (readinessData && readinessData.conservative_cash) || {};
      const hangar = (readinessData && readinessData.hangar) || {};
      const pol = (policyData && policyData.policy) || {};
      const modeLabels = { analyze: "Somente analisar", approval: "Aprovação assistida (G3)", autonomous: "Autônomo" };

      const c1 = el("div", "c120-card");
      c1.appendChild(el("div", "c120-card-label", "Caixa Livre Conservador"));
      c1.appendChild(el("div", "c120-card-value", fmtCompact(cash.conservative_free_cash_usd)));
      c1.appendChild(el("div", "c120-card-sub", "Bruto: " + fmtCompact(cash.gross_cash_usd)));
      kpiGrid.appendChild(c1);

      const c2 = el("div", "c120-card");
      c2.appendChild(el("div", "c120-card-label", "Hangar PAX"));
      const freeSlots = typeof hangar.free === "number" ? hangar.free : null;
      c2.appendChild(el("div", "c120-card-value",
        typeof hangar.capacity === "number" ? (hangar.occupied + " / " + hangar.capacity) : "—"));
      const b2 = el("span", "c120-badge " + (freeSlots > 0 ? "c120-ok" : "c120-blocked"),
        freeSlots == null ? "A confirmar" : (freeSlots > 0 ? freeSlots + " vaga(s) livre(s)" : "Sem vaga livre"));
      c2.appendChild(b2);
      kpiGrid.appendChild(c2);

      const c3 = el("div", "c120-card");
      c3.appendChild(el("div", "c120-card-label", "Política de Compra"));
      c3.appendChild(el("div", "c120-card-value", modeLabels[pol.mode] || "—"));
      const usage24h = (ordersData && ordersData.usage_24h) || {};
      const acq24h = typeof usage24h.acquired_count === "number" ? usage24h.acquired_count : 0;
      const spent24h = typeof usage24h.spent_usd === "number" ? usage24h.spent_usd : 0;
      const maxAcq = typeof pol.max_acquisitions_per_day === "number" ? pol.max_acquisitions_per_day : null;
      const atLimit = maxAcq != null && maxAcq > 0 && acq24h >= maxAcq;
      const b3Row = el("div");
      b3Row.style.display = "flex";
      b3Row.style.flexWrap = "wrap";
      b3Row.style.gap = "6px";
      b3Row.style.marginTop = "6px";
      const acqBadge = el(
        "span",
        "c120-badge " + (atLimit ? "c120-warning" : (acq24h > 0 ? "c120-ok" : "c120-warning")),
        "Adquiridas (24h): " + acq24h + " / " + (maxAcq == null ? "—" : maxAcq)
      );
      if (!atLimit && acq24h === 0) acqBadge.className = "c120-badge c120-ok";
      b3Row.appendChild(acqBadge);
      const g4 = (ordersData && ordersData.autonomous_g4) || {};
      const autoActive = Boolean(g4.enabled);
      b3Row.appendChild(el(
        "span",
        "c120-badge " + (autoActive ? "c120-ok" : "c120-blocked"),
        autoActive ? "Auto: ON (G4)" : "Auto: OFF"
      ));
      c3.appendChild(b3Row);
      const dailyCap = pol.max_daily_spend || pol.max_single_investment;
      c3.appendChild(el("div", "c120-card-sub",
        spent24h > 0
          ? ("Gasto 24h: " + fmtCompact(spent24h) + " / " + fmtCompact(dailyCap) + " · Teto/un.: " + fmtCompact(pol.max_single_investment))
          : ("Teto: " + fmtCompact(pol.max_single_investment) + " · Gasto 24h: US$ 0")));
      const lastG4 = g4.last_status || {};
      if (lastG4.evaluated_at && lastG4.reason && lastG4.reason !== "aguardando_ativacao") {
        const reasonLabels = {
          intencao_anterior_pendente: "Aguardando entrega do pedido anterior",
          caixa_livre_insuficiente: "Aguardando caixa livre suficiente",
          caixa_livre_insuficiente_no_checkout: "Caixa livre abaixo do checkout",
          hangar_sem_vaga_confirmada: "Aguardando vaga livre no hangar",
          limite_diario_de_aquisicoes_atingido: "Limite diário de compras atingido",
          limite_diario_de_gasto_atingido: "Limite diário de gasto atingido",
          compra_legada_ativa_conflito: "Bloqueado: compra legada ativa",
          simulacao_aprovada_sem_gasto: "Simulação G4 aprovada (" + (lastG4.route || "") + ")",
          executado_g4: "Encomenda G4 enviada (" + (lastG4.route || "") + ")",
        };
        c3.appendChild(el("div", "c120-card-sub",
          "G4: " + (reasonLabels[lastG4.reason] || lastG4.reason)));
      }
      kpiGrid.appendChild(c3);

      const c4 = el("div", "c120-card");
      c4.appendChild(el("div", "c120-card-label", "Aviso Telegram (Compras)"));
      const tgOn = Boolean(tTelegram.checked);
      const tgBadge = el("span", "c120-badge " + (tgOn ? "c120-ok" : "c120-warning"),
        tgOn ? "ATIVADO" : "DESATIVADO");
      c4.appendChild(tgBadge);
      const quickTg = el("button", "c120-btn c120-btn-sm", tgOn ? "Desativar aviso" : "Ativar aviso agora");
      quickTg.type = "button";
      quickTg.style.marginTop = "8px";
      quickTg.style.display = "block";
      quickTg.addEventListener("click", async () => {
        quickTg.disabled = true;
        try {
          await postJson("/api/settings", { options: { telegram_aircraft: !tgOn } });
          tTelegram.checked = !tgOn;
          renderKpis();
          cfgMsg.className = "c120-status-msg ok";
          cfgMsg.textContent = "Aviso de compra de aeronaves no Telegram " + (!tgOn ? "ATIVADO." : "DESATIVADO.");
        } catch (err) {
          cfgMsg.className = "c120-status-msg err";
          cfgMsg.textContent = "Falha ao atualizar Telegram: " + err.message;
        } finally {
          quickTg.disabled = false;
        }
      });
      c4.appendChild(quickTg);
      kpiGrid.appendChild(c4);
    }

    function populateForms() {
      const pol = (policyData && policyData.policy) || {};
      setModeUI(pol.mode || "approval");
      fMaxSingle.inp.value = pol.max_single_investment ?? 230000000;
      fMaxDaily.inp.value = pol.max_daily_spend ?? 230000000;
      fMaxCount.inp.value = pol.max_acquisitions_per_day ?? 1;
      fCycleSpend.inp.value = pol.max_cycle_spend ?? 230000000;
      fMinProfit.inp.value = pol.min_daily_profit ?? 0;
      fPayback.inp.value = pol.max_payback_days ?? 0;
      fHubSingle.inp.value = pol.max_hub_investment ?? 0;
      fHubPoints.inp.value = pol.max_hub_points ?? 0;
      fAutoHub.inp.value = pol.auto_buy_hub ? "1" : "0";
      tPlanning.checked = Boolean(pol.planning_enabled);
      tNewBuy.checked = Boolean(pol.auto_buy_aircraft);

      if (settingsData) {
        const findText = k => ((settingsData.text || []).find(x => x.key === k) || {}).value || "";
        const findOpt = k => {
          for (const tab of (settingsData.tabs || [])) {
            const s = (tab.switches || []).find(x => x.key === k);
            if (s) return Boolean(s.value);
          }
          return false;
        };
        const findNum = k => {
          for (const tab of (settingsData.tabs || [])) {
            const f = (tab.fields || []).find(x => x.key === k);
            if (f) return f.value;
          }
          return 100000;
        };
        fModel.inp.value = findText("goal_model") || "A380-800";
        fEngine.inp.value = findText("engine_preference") || "default";
        fReserve.inp.value = findNum("cash_reserve");
        tTelegram.checked = findOpt("telegram_aircraft");
        legacyAlert.hidden = !findOpt("autobuy_aircraft");

        modelDatalist.textContent = "";
        for (const name of (settingsData.aircraft_options || [])) {
          const opt = document.createElement("option");
          opt.value = name;
          modelDatalist.appendChild(opt);
        }
      }

      // Populate wizard model & engine dropdowns
      const models = (ordersData && ordersData.catalog_models) || [];
      const prevModel = wModel.inp.value;
      wModel.inp.textContent = "";
      if (models.length) {
        for (const m of models) {
          wModel.inp.appendChild(new Option(m.name + " · " + m.capacity + " pax · " + fmtCompact(m.price), m.id));
        }
        const desiredName = (fModel.inp.value || "A380-800").trim().toLowerCase();
        const desired = models.find(m => m.name.toLowerCase() === desiredName) || models.find(m => m.id === "2") || models[0];
        wModel.inp.value = prevModel && models.some(m => m.id === prevModel) ? prevModel : desired.id;
        syncEnginesForModel(wModel.inp.value);
      } else {
        wModel.inp.appendChild(new Option("A380-800 (#2)", "2"));
        syncEnginesForModel("2", "7");
      }

      renderKpis();
    }

    function renderTopRoutes() {
      topRoutesWrap.replaceChildren();
      const rows = (screeningData && screeningData.top_k) || [];
      if (!rows.length) {
        topRoutesWrap.appendChild(el("p", "c120-card-sub", "Sem rotas candidatas no banco nativo agora."));
        return;
      }
      const table = el("table", "c120-table");
      const thead = el("thead");
      const tr = el("tr");
      for (const h of ["#", "Rota", "Dist.", "Demanda Y/J/F", "Cabine Ótima", "Lucro Est./dia", "Ação"]) {
        tr.appendChild(el("th", "", h));
      }
      thead.appendChild(tr);
      table.appendChild(thead);
      const tbody = el("tbody");
      rows.slice(0, 8).forEach((row, idx) => {
        const line = el("tr");
        line.appendChild(el("td", "", String(idx + 1)));
        line.appendChild(el("td", "", row.origin_code + " → " + row.destination_code));
        line.appendChild(el("td", "", row.distance_km + " km"));
        line.appendChild(el("td", "", row.daily_demand.y + "/" + row.daily_demand.j + "/" + row.daily_demand.f));
        line.appendChild(el("td", "", row.layout_yjf.y + "Y / " + row.layout_yjf.j + "J / " + row.layout_yjf.f + "F"));
        line.appendChild(el("td", "", fmtUsd(row.profit_per_day)));
        const tdAct = el("td");
        const pick = el("button", "c120-btn c120-btn-sm", "Selecionar");
        pick.type = "button";
        pick.addEventListener("click", () => applyRouteToWizard(row));
        tdAct.appendChild(pick);
        line.appendChild(tdAct);
        tbody.appendChild(line);
      });
      table.appendChild(tbody);
      topRoutesWrap.appendChild(table);
    }

    function renderOrders() {
      ordersTableWrap.replaceChildren();
      const orders = (ordersData && ordersData.orders) || [];
      if (!orders.length) {
        ordersTableWrap.appendChild(el("p", "c120-card-sub", "Nenhuma compra registrada no diário de investimentos ainda."));
        return;
      }
      const table = el("table", "c120-table");
      const thead = el("thead");
      const tr = el("tr");
      for (const h of ["Estado", "Modelo", "Matrícula", "Rota Planejada", "Cabine", "Custo", "Débito Extrato", "Atualizado"]) {
        tr.appendChild(el("th", "", h));
      }
      thead.appendChild(tr);
      table.appendChild(thead);
      const tbody = el("tbody");
      for (const ord of orders) {
        const line = el("tr");
        const tdState = el("td");
        const st = ord.state || "—";
        const verifiedDelivery = Boolean(ord.isolated_checkout_debit || ord.observed_aircraft_id);
        const cls = st === "CONFIRMED" ? "c120-ok" : (verifiedDelivery ? "c120-warning" : "c120-blocked");
        const stLabel = st === "CONFIRMED" ? "CONFIRMADO" : (verifiedDelivery ? "EM ENTREGA" : st);
        tdState.appendChild(el("span", "c120-badge " + cls, stLabel));
        line.appendChild(tdState);
        line.appendChild(el("td", "", ord.model_name || "—"));
        line.appendChild(el("td", "", ord.registration || "—"));
        line.appendChild(el("td", "", (ord.origin_code || "—") + " → " + (ord.destination_code || "—")));
        const cab = ord.configuration_yjf || {};
        line.appendChild(el("td", "", (cab.y ?? 0) + "Y/" + (cab.j ?? 0) + "J/" + (cab.f ?? 0) + "F"));
        line.appendChild(el("td", "", fmtUsd(ord.checkout_cost)));
        const proofTxt = ord.isolated_checkout_debit
          ? "Confirmado ✓"
          : (ord.observed_aircraft_id ? "Frota ✓ (#" + ord.observed_aircraft_id + ")" : "Pendente");
        line.appendChild(el("td", "", proofTxt));
        const ts = ord.updated_at ? new Date(ord.updated_at * 1000).toLocaleString("pt-BR") : "—";
        line.appendChild(el("td", "", ts));
        tbody.appendChild(line);
      }
      table.appendChild(tbody);
      ordersTableWrap.appendChild(table);
    }

    // Save Config button (updates both investment policy AND settings in 1 click!)
    btnSaveCfg.addEventListener("click", async () => {
      if (!policyData || !policyData.policy) {
        cfgMsg.className = "c120-status-msg err";
        cfgMsg.textContent = "Aguarde carregar a política atual antes de salvar.";
        return;
      }
      btnSaveCfg.disabled = true;
      cfgMsg.className = "c120-status-msg";
      cfgMsg.textContent = "Salvando política e configurações...";
      try {
        const current = policyData.policy;
        const nextPolicy = {
          planning_enabled: Boolean(tPlanning.checked),
          mode: selectedMode,
          auto_buy_aircraft: Boolean(tNewBuy.checked),
          auto_buy_hub: fAutoHub.inp.value === "1",
          max_single_investment: Math.max(0, parseInt(fMaxSingle.inp.value || "0", 10) || 0),
          max_hub_investment: Math.max(0, parseInt(fHubSingle.inp.value || "0", 10) || 0),
          max_hub_points: Math.max(0, parseInt(fHubPoints.inp.value || "0", 10) || 0),
          max_daily_spend: Math.max(0, parseInt(fMaxDaily.inp.value || "0", 10) || 0),
          max_cycle_spend: Math.max(0, parseInt(fCycleSpend.inp.value || "0", 10) || 0),
          max_acquisitions_per_day: Math.max(0, Math.min(100, parseInt(fMaxCount.inp.value || "0", 10) || 0)),
          min_daily_profit: Math.max(0, parseInt(fMinProfit.inp.value || "0", 10) || 0),
          max_payback_days: Math.max(0, parseInt(fPayback.inp.value || "0", 10) || 0),
          profit_weight: Number.isInteger(current.profit_weight) ? current.profit_weight : 35,
          efficiency_weight: Number.isInteger(current.efficiency_weight) ? current.efficiency_weight : 25,
          return_weight: Number.isInteger(current.return_weight) ? current.return_weight : 15,
          risk_weight: Number.isInteger(current.risk_weight) ? current.risk_weight : 10,
          confidence_weight: Number.isInteger(current.confidence_weight) ? current.confidence_weight : 10,
          diversification_weight: Number.isInteger(current.diversification_weight) ? current.diversification_weight : 5,
        };
        await postJson("/api/investment/policy", {
          expected_version: policyData.version,
          policy: nextPolicy,
        });
        await postJson("/api/settings", {
          settings: { cash_reserve: Math.max(0, parseInt(fReserve.inp.value || "100000", 10) || 0) },
          options: {
            telegram_aircraft: Boolean(tTelegram.checked),
          },
          text: {
            goal_model: (fModel.inp.value || "auto").trim(),
            engine_preference: (fEngine.inp.value || "default").trim() || "default",
          },
        });
        cfgMsg.className = "c120-status-msg ok";
        cfgMsg.textContent = "Configurações de compra e alertas no Telegram salvas com sucesso!";
        await refreshPurchaseData(true);
      } catch (err) {
        cfgMsg.className = "c120-status-msg err";
        cfgMsg.textContent = "Erro ao salvar: " + err.message;
      } finally {
        btnSaveCfg.disabled = false;
      }
    });

    btnStopAll.addEventListener("click", async () => {
      btnStopAll.disabled = true;
      cfgMsg.className = "c120-status-msg";
      cfgMsg.textContent = "Suspendendo compras automáticas...";
      try {
        await postJson("/api/investment/stop", {});
        await postJson("/api/settings", { options: { autobuy_aircraft: false } });
        cfgMsg.className = "c120-status-msg ok";
        cfgMsg.textContent = "Todas as compras (nova política e legada) foram suspensas.";
        await refreshPurchaseData(true);
      } catch (err) {
        cfgMsg.className = "c120-status-msg err";
        cfgMsg.textContent = "Falha ao suspender: " + err.message;
      } finally {
        btnStopAll.disabled = false;
      }
    });

    // Step 2: Live Read-Only Validation & Checkout Quote
    btnValidateQuote.addEventListener("click", async () => {
      const originId = wOrigin.inp.value.trim();
      const destId = wDest.inp.value.trim();
      const distKm = parseInt(wDist.inp.value || "0", 10) || 1;
      const modelId = wModel.inp.value;
      const engineId = wEngine.inp.value;
      const cab = {
        y: Math.max(0, parseInt(wSeatY.inp.value || "0", 10) || 0),
        j: Math.max(0, parseInt(wSeatJ.inp.value || "0", 10) || 0),
        f: Math.max(0, parseInt(wSeatF.inp.value || "0", 10) || 0),
      };
      if (!originId || !destId || originId === destId) {
        quoteBox.hidden = false;
        quoteBox.className = "c120-quote-box is-error";
        quoteBox.textContent = "Selecione uma rota válida (Hub de origem e Destino) no Passo 1 antes de validar.";
        return;
      }

      invalidateQuote();
      btnValidateQuote.disabled = true;
      quoteBox.hidden = false;
      quoteBox.className = "c120-quote-box";
      quoteBox.textContent = "1/4 Validando rota ao vivo no jogo (0 aeronaves na rota e sem evento)...";

      try {
        // 1. Live route observation
        const routeRes = await postJson("/api/admin/route-observation", {
          routes: [{ origin_id: originId, destination_id: destId, distance_km: distKm }],
        });
        const observed = (routeRes.results || [])[0] || {};
        const detail = observed.route_detail || {};
        if (observed.status !== "observed") {
          throw new Error("Rota não confirmada no jogo (" + (observed.status || "erro") + ").");
        }
        if ((detail.observed_aircraft_on_route || 0) > 0) {
          throw new Error("A rota já possui " + detail.observed_aircraft_on_route + " aeronave(s) operando.");
        }
        if (detail.event_demand_boosted) {
          throw new Error("A rota está com evento de demanda ativo; escolha outra rota sem evento.");
        }

        // 2. Delivery hub mapping
        quoteBox.textContent = "2/4 Mapeando hub de entrega no formulário de compra...";
        const hubsRes = await postJson("/api/admin/delivery-hub-options", { model_id: modelId });
        const hubMatch = (hubsRes.options || []).find(opt => String(opt.airport_id) === originId);
        if (!hubMatch || !hubMatch.delivery_hub_id) {
          throw new Error("Hub de origem #" + originId + " não encontrado nas opções de entrega do jogo.");
        }

        // 3. Read-only live checkout quote
        quoteBox.textContent = "3/4 Cotando preço exato, motor e matrícula no jogo (somente leitura)...";
        const previewRes = await postJson("/api/admin/aircraft-order-preview", {
          model_id: modelId,
          delivery_hub_id: String(hubMatch.delivery_hub_id),
          engine_id: engineId,
          configuration_yjf: cab,
        });
        if (previewRes.status !== "matched") {
          throw new Error("Prévia do checkout não confirmada (" + (previewRes.status || "erro") + ").");
        }
        const cost = previewRes.displayed_cost_usd;
        const reg = previewRes.registration || "a confirmar";

        // 4. Canonical G3 order payload preparation
        quoteBox.textContent = "4/4 Gerando chave de aprovação exata (SHA-256)...";
        const prepRes = await postJson("/api/admin/assisted-order-prepare", {
          model_id: modelId,
          engine_id: engineId,
          hub_id: originId,
          destination_id: destId,
          delivery_hub_id: String(hubMatch.delivery_hub_id),
          configuration_yjf: cab,
          checkout_cost: cost,
          estimated_cost: cost,
        });
        preparedQuote = { observed, detail, hubMatch, previewRes };
        preparedOrderPayload = prepRes.order_payload;

        quoteBox.className = "c120-quote-box is-ready";
        quoteBox.replaceChildren();
        quoteBox.appendChild(elIcon("strong", "efb-ico-label", "check", "Conferência Oficial do Jogo Aprovada (Somente Leitura)", true));
        const summaryLines = [
          "Aeronave: " + (wModel.inp.selectedOptions[0]?.textContent || ("#" + modelId)) + " · Motor: " + (wEngine.inp.selectedOptions[0]?.textContent || ("#" + engineId)),
          "Hub de entrega: " + (hubMatch.label || originId) + " · Rota: " + (detail.origin_code || originId) + " → " + (detail.destination_code || destId) + " (0 aviões na rota, sem evento)",
          "Cabine configurada: " + cab.y + "Y / " + cab.j + "J / " + cab.f + "F · Matrícula prevista: " + reg,
          "Preço exato no checkout: " + fmtUsd(cost),
        ];
        for (const txt of summaryLines) quoteBox.appendChild(el("div", "c120-card-sub", txt));

        confirmChk.disabled = false;
        confirmChk.checked = false;
        btnBuyNow.disabled = true;
      } catch (err) {
        quoteBox.className = "c120-quote-box is-error";
        quoteBox.textContent = "Não foi possível validar agora: " + err.message + " (se o worker estiver ocupado em um ciclo, aguarde alguns segundos e tente novamente).";
      } finally {
        btnValidateQuote.disabled = false;
      }
    });

    // Step 3: Execute 1 Real G3 Purchase
    btnBuyNow.addEventListener("click", async () => {
      if (!preparedOrderPayload || !confirmChk.checked) return;
      btnBuyNow.disabled = true;
      confirmChk.disabled = true;
      buyResultMsg.className = "c120-status-msg";
      buyResultMsg.textContent = "Enviando encomenda única G3 ao jogo... aguarde a conferência do extrato.";
      try {
        const res = await postJson("/api/admin/assisted-aircraft-order", preparedOrderPayload);
        const ok = (
          res.state === "CONFIRMED"
          || res.state === "SUBMITTED"
          || res.isolated_checkout_debit === true
          || Boolean(res.observed_aircraft_id)
        );
        buyResultMsg.className = "c120-status-msg " + (ok ? "ok" : "err");
        if (ok) {
          buyResultMsg.textContent = "Encomenda enviada! Estado: " + res.state
            + (res.isolated_checkout_debit ? " · Débito confirmado no extrato" : "")
            + (res.telegram_notified ? " · Aviso enviado no Telegram" : "")
            + (res.post_delivery_registered ? " · Rota pós-entrega agendada" : "");
          invalidateQuote();
          await refreshPurchaseData(true);
        } else {
          buyResultMsg.textContent = "Compra bloqueada pelo pré-voo: " + ((res.reasons || []).join(", ") || res.state);
        }
      } catch (err) {
        buyResultMsg.className = "c120-status-msg err";
        buyResultMsg.textContent = "Erro ao executar compra G3: " + err.message;
      }
    });

    async function refreshPurchaseData(force) {
      const now = Date.now();
      if (!force && now - lastLoadAt < 30000) return;
      lastLoadAt = now;
      try {
        const [pol, set, ready, ord] = await Promise.all([
          fetchJson("/api/investment/policy"),
          fetchJson("/api/settings"),
          fetchJson("/api/investment/readiness"),
          fetchJson("/api/investment/orders"),
        ]);
        policyData = pol;
        settingsData = set;
        readinessData = ready;
        ordersData = ord;
        populateForms();
        renderOrders();
      } catch (err) {
        cfgMsg.className = "c120-status-msg err";
        cfgMsg.textContent = "Erro ao carregar dados de compra: " + err.message;
      }
      fetchJson("/api/investment/screening?top_k=8").then(sc => {
        screeningData = sc;
        renderTopRoutes();
        if (pendingRoutePrefill) {
          applyRouteToWizard(pendingRoutePrefill);
          pendingRoutePrefill = null;
        }
      }).catch(() => {
        topRoutesWrap.replaceChildren(el("p", "c120-card-sub", "Triagem de rotas indisponível agora."));
      });
    }

    renderKpis();
    btnRefreshAll.addEventListener("click", () => refreshPurchaseData(true));

    const obs = new MutationObserver(() => {
      if (!purchaseView.hidden) refreshPurchaseData(false);
    });
    obs.observe(purchaseView, { attributes: true, attributeFilter: ["hidden"] });
    if (!purchaseView.hidden) refreshPurchaseData(true);
  }

  // =========================================================================
  // 3. HUBS COLLAPSIBLE NAVIGATION & COCKPIT 120% (#hubsView)
  // =========================================================================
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

    function registerSection(id, iconName, shortLabel, title, hint, openDefault, nodes) {
      const sec = buildAccordion(id, title, hint, openDefault, stateMap);
      for (const node of nodes) {
        if (node) sec.body.appendChild(node);
      }
      sec.btn.addEventListener("click", () => {
        setSectionOpen(sec, !sec.wrap.classList.contains("is-open"));
      });
      sections.push(sec);

      const pill = elIcon("button", "c120-pill" + (sec.wrap.classList.contains("is-open") ? " is-open" : ""), iconName, shortLabel, true);
      pill.type = "button";
      pill.dataset.hubSection = id;
      pill.addEventListener("click", () => {
        // Single-focus tab behavior: show the chosen section cleanly without stacking 7 accordions
        sections.forEach(s => setSectionOpen(s, s === sec));
        sec.wrap.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });
      pills.set(id, pill);
      menuBar.appendChild(pill);
      return sec;
    }

    const cockpitHost = el("div");
    cockpitHost.id = "cockpit120Section";
    const secCockpit = registerSection(
      "cockpit120", "radar", "Cockpit 120%",
      "Cockpit 120% · Prontidão G0→G3, Triagem Top Rotas & Lucro",
      "Dados reais e triagem rápida", true, [cockpitHost]
    );
    const secExpansion = registerSection(
      "expansion", "globe", "Novos Hubs",
      "Novos Hubs & Expansão Externa",
      "Ranking nativo + candidatos externos", false,
      [expansionCard]
    );
    const secBases = registerSection(
      "bases", "building", "Bases",
      "Bases Adquiridas (Operação nas Rotas & Base Permanente)",
      "Ocultar/mostrar lista de hubs", false,
      [hubsSearchControls, hubsCoverage, hubsCount, hubsGrid]
    );
    const secDemand = registerSection(
      "demand", "search", "Demanda",
      "Varredura Nativa de Demanda & Pesquisa Histórica",
      "Coleta 117k pares e histórico 2020", false,
      [nativeDemand, historicalRoutes]
    );
    const secPolicy = registerSection(
      "policy", "sliders", "Política",
      "Controle de Autonomia & Métricas (Modo Completo)",
      "Limites avançados e pesos", false,
      [policyCard, metricsCard]
    );
    const secPlanner = registerSection(
      "planner", "plane", "Planejador G0",
      "Próxima Aeronave por Base & Planejador Auditado",
      "Prévia auditada e fila de pesquisa", false,
      [recommendationsCard]
    );
    const secDiag = registerSection(
      "diagnostics", "wrench", "Diagnósticos",
      "Base a Confirmar & Diagnósticos do Jogo",
      "Fontes DOM e histórico de voos", false,
      [unconfirmedCard, sourceProbe, historyProbe]
    );

    // Expose hook so Ctrl+K Command Palette can open any Hubs accordion cleanly
    window.__am4OpenHubSection = function (sectionId) {
      const target = sections.find(s => s.id === sectionId);
      if (target) {
        sections.forEach(s => setSectionOpen(s, s === target));
        setTimeout(() => target.wrap.scrollIntoView({ behavior: "smooth", block: "nearest" }), 60);
      }
    };

    menuBar.appendChild(el("span", "c120-menu-spacer"));
    const btnOpenAll = el("button", "c120-pill-util", "Mostrar tudo");
    btnOpenAll.type = "button";
    btnOpenAll.addEventListener("click", () => sections.forEach(s => setSectionOpen(s, true)));
    const btnCloseAll = el("button", "c120-pill-util", "Ocultar tudo");
    btnCloseAll.type = "button";
    btnCloseAll.addEventListener("click", () => sections.forEach(s => setSectionOpen(s, false)));
    menuBar.appendChild(btnOpenAll);
    menuBar.appendChild(btnCloseAll);

    let cursor = menuBar;
    for (const sec of [secCockpit, secExpansion, secBases, secDemand, secPolicy, secPlanner, secDiag]) {
      cursor.insertAdjacentElement("afterend", sec.wrap);
      cursor = sec.wrap;
    }

    mountCockpit120(cockpitHost, hubsView);
  }

  function mountCockpit120(host, hubsView) {
    const header = el("div", "c120-header");
    header.appendChild(el("h2", "c120-title", "Telemetria Real · Prontidão G0→G3 & Otimizadores"));

    const actions = el("div", "c120-actions");
    const btnBuyMenu = elIcon("button", "c120-btn c120-btn-primary", "plane", "Comprar / Configurar Aeronave", true);
    btnBuyMenu.type = "button";
    btnBuyMenu.addEventListener("click", () => { location.hash = "#purchase"; });
    const btnRefresh = el("button", "c120-btn", "↻ Atualizar");
    btnRefresh.type = "button";
    const btnOpt = el("button", "c120-btn", "Tarifas Ótimas: OFF");
    btnOpt.type = "button";
    actions.appendChild(btnBuyMenu);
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

      const cash = readiness.conservative_cash || {};
      const hangar = readiness.hangar || {};
      const cashCard = el("div", "c120-card");
      cashCard.appendChild(el("div", "c120-card-label", "Caixa Livre Conservador & Hangar"));
      cashCard.appendChild(el("div", "c120-card-value", fmtCompact(cash.conservative_free_cash_usd)));
      const hangarTxt = typeof hangar.capacity === "number"
        ? " · Hangar " + hangar.occupied + "/" + hangar.capacity + " (" + hangar.free + " livres)"
        : "";
      cashCard.appendChild(el("div", "c120-card-sub", "Bruto: " + fmtCompact(cash.gross_cash_usd) + hangarTxt));
      metricGrid.appendChild(cashCard);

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
      for (const h of ["#", "Rota", "Dist. (km)", "Demanda Y/J/F", "Cabine Y/J/F", "Voos/dia", "Lucro Est./dia", "Evento", "Ação"]) {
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
        const tdAct = el("td");
        const quoteBtn = el("button", "c120-btn c120-btn-sm", "Cotar G3");
        quoteBtn.type = "button";
        quoteBtn.addEventListener("click", () => jumpToPurchaseWithRoute(row));
        tdAct.appendChild(quoteBtn);
        line.appendChild(tdAct);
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
      fetchJson("/api/investment/readiness").then(renderReadiness).catch(() => {
        summaryText.textContent = "Não foi possível consultar a prontidão G0→G3.";
      });
      fetchJson("/api/investment/calibration").then(cal => {
        cachedCalibration = cal;
        renderMetricCards();
      }).catch(() => {});
      loadScreeningPipeline();
    }

    const observer = new MutationObserver(() => {
      if (!hubsView.hidden) refreshAll(false);
    });
    observer.observe(hubsView, { attributes: true, attributeFilter: ["hidden"] });
    if (!hubsView.hidden) refreshAll(true);
  }

  // =========================================================================
  // 4. AVIONICS / EFB SHELL: THEME TOGGLE, UTC CLOCK, SVG CHROME & CTRL+K
  // =========================================================================
  function initAvionicsShell() {
    // 1. Theme state (Cabin Night dark default / Dispatch Day light)
    function loadSavedTheme() {
      try {
        return localStorage.getItem(THEME_STORAGE_KEY) === "light" ? "light" : "dark";
      } catch (_) {
        return "dark";
      }
    }

    const themeButtons = [];
    function applyTheme(mode) {
      const isLight = mode === "light";
      if (isLight) {
        document.documentElement.dataset.theme = "light";
      } else {
        delete document.documentElement.dataset.theme;
      }
      const meta = document.querySelector('meta[name="theme-color"]');
      if (meta) meta.setAttribute("content", isLight ? "#f1f4f8" : "#0c0f14");
      try {
        localStorage.setItem(THEME_STORAGE_KEY, isLight ? "light" : "dark");
      } catch (_) {}
      for (const btn of themeButtons) {
        setIconText(btn, isLight ? "moon" : "sun", isLight ? "Cabine" : "Claro", true);
        btn.title = isLight ? "Alternar para modo Cabine (escuro)" : "Alternar para modo Despacho (claro)";
      }
    }

    function toggleTheme() {
      applyTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light");
    }

    // 2. Live UTC / Local Flight Clock
    const clockNodes = [];
    function pad2(n) { return n < 10 ? "0" + n : String(n); }
    function updateClocks() {
      const now = new Date();
      const utc = pad2(now.getUTCHours()) + ":" + pad2(now.getUTCMinutes()) + " UTC";
      const loc = pad2(now.getHours()) + ":" + pad2(now.getMinutes()) + " LOC";
      for (const node of clockNodes) {
        node.textContent = "";
        node.appendChild(svgIcon("clock", true));
        node.appendChild(document.createTextNode(utc));
        const sep = el("span", "", "·");
        node.appendChild(sep);
        node.appendChild(document.createTextNode(loc));
      }
    }

    // 3. Command Palette (Ctrl+K / Cmd+K)
    function openSettingsTab(tabMatcher, filterQuery) {
      location.hash = "#parameters";
      setTimeout(() => {
        const tabsBar = document.getElementById("tabs");
        if (tabsBar) {
          let targetBtn = null;
          if (tabMatcher === "Conta") targetBtn = document.getElementById("c120AccountTabBtn");
          else if (tabMatcher === "Legado") targetBtn = document.getElementById("c120LegacyTabBtn");
          else {
            targetBtn = Array.from(tabsBar.querySelectorAll("button")).find(b =>
              (b.textContent || "").toLowerCase().includes(tabMatcher.toLowerCase())
            );
          }
          if (targetBtn) targetBtn.click();
        }
        if (filterQuery) {
          setTimeout(() => {
            const inp = document.querySelector("#c120ParamsToolbar input");
            if (inp) {
              inp.value = filterQuery;
              inp.dispatchEvent(new Event("input", { bubbles: true }));
              inp.focus();
            }
          }, 80);
        }
      }, 60);
    }

    function openHubSection(sectionId) {
      location.hash = "#hubs";
      setTimeout(() => {
        if (typeof window.__am4OpenHubSection === "function") {
          window.__am4OpenHubSection(sectionId);
        }
      }, 80);
    }

    const COMMANDS = [
      // Navigation
      { group: "Navegação", icon: "gauge", title: "Visão geral", meta: "#overview", kw: "painel inicio dashboard telemetria saldo", run: () => { location.hash = "#overview"; } },
      { group: "Navegação", icon: "terminal", title: "Registro operacional", meta: "#activity", kw: "logs eventos historico console", run: () => { location.hash = "#activity"; } },
      { group: "Navegação", icon: "sliders", title: "Parâmetros", meta: "#parameters", kw: "configuracoes ajustes opcoes", run: () => { location.hash = "#parameters"; } },
      { group: "Navegação", icon: "route", title: "Rotas e aeronaves", meta: "#routes", kw: "malha frota duplicidades", run: () => { location.hash = "#routes"; } },
      { group: "Navegação", icon: "building", title: "Hubs e Aeronaves", meta: "#hubs", kw: "bases cockpit 120 expansao demanda", run: () => { location.hash = "#hubs"; } },
      { group: "Navegação", icon: "plane", title: "Compra de Aeronaves (Gate G3)", meta: "#purchase", kw: "comprar encomenda a380 motor teto politica", run: () => { location.hash = "#purchase"; } },
      { group: "Navegação", icon: "award", title: "Treinamento da Equipe (TP)", meta: "#training", kw: "treinamento training staff pontos hangar combustivel co2 cargo", run: () => { location.hash = "#training"; } },

      // Parameter tabs
      { group: "Parâmetros", icon: "fuel", title: "Mercado · Combustível, CO₂ e ciclos", meta: "Aba", kw: "fuel preco estoque percentil ciclo intervalo", run: () => openSettingsTab("Mercado") },
      { group: "Parâmetros", icon: "wrench", title: "Frota · Manutenção, rotas e hangar", meta: "Aba", kw: "reparo a-check assentos oficina pista reserva", run: () => openSettingsTab("Frota") },
      { group: "Parâmetros", icon: "layers", title: "Aeronaves · Motorização e catálogo", meta: "Aba", kw: "motor trent catalogo variantes", run: () => openSettingsTab("Aeronaves") },
      { group: "Parâmetros", icon: "cpu", title: "Opções · Decolagens, headless e simulação", meta: "Aba", kw: "depart dry_run marketing checklist reiniciar", run: () => openSettingsTab("Opções") },
      { group: "Parâmetros", icon: "bell", title: "Telegram · Filtros de notificações", meta: "Aba", kw: "avisos resumo diario alertas compra", run: () => openSettingsTab("Telegram") },
      { group: "Parâmetros", icon: "key", title: "Conta & Acesso · Login AM4 e Chat ID Telegram", meta: "Seguro", kw: "email senha segredo secrets bot token detectar", run: () => openSettingsTab("Conta") },
      { group: "Parâmetros", icon: "archive", title: "Legado · Compra antiga e experimental", meta: "Legado", kw: "autobuy goal_model experimental", run: () => openSettingsTab("Legado") },

      // Hubs & Cockpit 120%
      { group: "Hubs & Cockpit", icon: "radar", title: "Cockpit 120% · Triagem, Cost Index e Substituição", meta: "Hubs", kw: "top rotas lucro ci calibracao a9 prontidao", run: () => openHubSection("cockpit120") },
      { group: "Hubs & Cockpit", icon: "building", title: "Bases Adquiridas", meta: "Hubs", kw: "aeroportos hubs proprios operacao", run: () => openHubSection("bases") },
      { group: "Hubs & Cockpit", icon: "search", title: "Demanda Nativa & Pesquisa Histórica", meta: "Hubs", kw: "sqlite varredura pares", run: () => openHubSection("demand") },
      { group: "Hubs & Cockpit", icon: "plane", title: "Planejador G0 & Próxima Aeronave", meta: "Hubs", kw: "recomendacao auditoria", run: () => openHubSection("planner") },
      { group: "Hubs & Cockpit", icon: "globe", title: "Novos Hubs & Expansão Externa", meta: "Hubs", kw: "comprar hub externo", run: () => openHubSection("expansion") },

      // Quick Actions
      { group: "Ações rápidas", icon: "play", title: "Iniciar bot", meta: "Comando", kw: "start rodar ligar", run: () => { const b = document.getElementById("btnStart"); if (b && !b.disabled) b.click(); } },
      { group: "Ações rápidas", icon: "stop", title: "Parar bot", meta: "Comando", kw: "stop pausar desligar", run: () => { const b = document.getElementById("btnStop"); if (b && !b.disabled) b.click(); } },
      { group: "Ações rápidas", icon: "refresh", title: "Executar ciclo agora", meta: "Comando", kw: "verificar agora run_now", run: () => { const b = document.getElementById("btnNow"); if (b && !b.disabled) b.click(); } },
      { group: "Ações rápidas", icon: "sun", title: "Alternar tema (Cabine Escuro / Despacho Claro)", meta: "Tema", kw: "light dark modo claro escuro", run: () => toggleTheme() },
    ];

    let cmdBackdrop = null;
    let cmdInput = null;
    let cmdList = null;
    let filtered = COMMANDS.slice();
    let selectedIdx = 0;

    function closeCmdPalette() {
      if (cmdBackdrop) cmdBackdrop.hidden = true;
    }

    function renderCmdList() {
      if (!cmdList) return;
      cmdList.replaceChildren();
      if (!filtered.length) {
        cmdList.appendChild(el("div", "efb-cmd-empty", "Nenhum comando ou seção encontrado."));
        return;
      }
      if (selectedIdx >= filtered.length) selectedIdx = 0;
      if (selectedIdx < 0) selectedIdx = filtered.length - 1;

      let lastGroup = "";
      filtered.forEach((item, idx) => {
        if (item.group !== lastGroup) {
          lastGroup = item.group;
          cmdList.appendChild(el("div", "efb-cmd-group", item.group));
        }
        const btn = el("button", "efb-cmd-item" + (idx === selectedIdx ? " is-selected" : ""));
        btn.type = "button";
        const left = el("span", "efb-cmd-item-left");
        left.appendChild(svgIcon(item.icon, true));
        left.appendChild(document.createTextNode(item.title));
        btn.appendChild(left);
        btn.appendChild(el("span", "efb-cmd-item-meta", item.meta || ""));
        btn.addEventListener("mouseenter", () => {
          selectedIdx = idx;
          Array.from(cmdList.querySelectorAll(".efb-cmd-item")).forEach((n, i) =>
            n.classList.toggle("is-selected", i === selectedIdx)
          );
        });
        btn.addEventListener("click", () => {
          closeCmdPalette();
          item.run();
        });
        cmdList.appendChild(btn);
      });
    }

    function openCmdPalette() {
      if (!cmdBackdrop) {
        cmdBackdrop = el("div", "efb-cmd-backdrop");
        cmdBackdrop.id = "efbCmdPalette";
        cmdBackdrop.addEventListener("click", ev => {
          if (ev.target === cmdBackdrop) closeCmdPalette();
        });
        const dialog = el("div", "efb-cmd-dialog");
        dialog.setAttribute("role", "dialog");
        dialog.setAttribute("aria-modal", "true");
        dialog.setAttribute("aria-label", "Paleta de comandos");

        const head = el("div", "efb-cmd-head");
        head.appendChild(svgIcon("search", false));
        cmdInput = el("input", "efb-cmd-input");
        cmdInput.type = "search";
        cmdInput.placeholder = "Ir para aba, buscar parâmetro ou acionar comando...";
        cmdInput.setAttribute("aria-label", "Buscar comando");
        const escHint = el("span", "efb-kbd", "ESC");
        head.appendChild(cmdInput);
        head.appendChild(escHint);
        dialog.appendChild(head);

        cmdList = el("div", "efb-cmd-list");
        dialog.appendChild(cmdList);

        const foot = el("div", "efb-cmd-foot");
        foot.appendChild(el("span", "", "↑↓ navegar · Enter abrir"));
        foot.appendChild(el("span", "", "AM/04 · EFB Command"));
        dialog.appendChild(foot);

        cmdBackdrop.appendChild(dialog);
        document.body.appendChild(cmdBackdrop);

        cmdInput.addEventListener("input", () => {
          const q = (cmdInput.value || "").trim().toLowerCase();
          filtered = !q
            ? COMMANDS.slice()
            : COMMANDS.filter(c =>
                (c.title + " " + c.group + " " + (c.kw || "")).toLowerCase().includes(q)
              );
          selectedIdx = 0;
          renderCmdList();
        });

        cmdInput.addEventListener("keydown", ev => {
          if (ev.key === "ArrowDown") {
            ev.preventDefault();
            selectedIdx = (selectedIdx + 1) % Math.max(1, filtered.length);
            renderCmdList();
          } else if (ev.key === "ArrowUp") {
            ev.preventDefault();
            selectedIdx = (selectedIdx - 1 + Math.max(1, filtered.length)) % Math.max(1, filtered.length);
            renderCmdList();
          } else if (ev.key === "Enter" && filtered[selectedIdx]) {
            ev.preventDefault();
            const chosen = filtered[selectedIdx];
            closeCmdPalette();
            chosen.run();
          } else if (ev.key === "Escape") {
            ev.preventDefault();
            closeCmdPalette();
          }
        });
      }
      cmdBackdrop.hidden = false;
      cmdInput.value = "";
      filtered = COMMANDS.slice();
      selectedIdx = 0;
      renderCmdList();
      setTimeout(() => cmdInput && cmdInput.focus(), 10);
    }

    document.addEventListener("keydown", ev => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
        ev.preventDefault();
        if (cmdBackdrop && !cmdBackdrop.hidden) closeCmdPalette();
        else openCmdPalette();
      } else if (ev.key === "Escape" && cmdBackdrop && !cmdBackdrop.hidden) {
        closeCmdPalette();
      }
    });

    // 4. Upgrade every workspace .topline with Flight Clock + Ctrl+K trigger + Theme toggle
    for (const topline of Array.from(document.querySelectorAll(".workspace .topline"))) {
      if (topline.querySelector(".efb-top-right")) continue;
      const right = el("div", "efb-top-right");

      const clock = el("span", "efb-clock");
      clockNodes.push(clock);

      const cmdBtn = el("button", "efb-cmd-trigger");
      cmdBtn.type = "button";
      cmdBtn.appendChild(svgIcon("search", true));
      cmdBtn.appendChild(document.createTextNode("Comandos"));
      cmdBtn.appendChild(el("span", "efb-kbd", "Ctrl K"));
      cmdBtn.addEventListener("click", openCmdPalette);

      const themeBtn = el("button", "efb-theme-btn");
      themeBtn.type = "button";
      themeBtn.addEventListener("click", toggleTheme);
      themeButtons.push(themeBtn);

      right.appendChild(clock);
      right.appendChild(cmdBtn);
      right.appendChild(themeBtn);
      topline.appendChild(right);
    }

    // 5. Decorate Sidebar nav links, KPI labels, Dry-Run badge & native Settings tabs with SVG icons
    const NAV_ICONS = {
      "#overview": "gauge",
      "#activity": "terminal",
      "#parameters": "sliders",
      "#routes": "route",
      "#hubs": "building",
      "#purchase": "plane",
      "#training": "award",
    };
    for (const link of Array.from(document.querySelectorAll(".nav-list a"))) {
      if (link.querySelector(".efb-ico")) continue;
      const href = link.getAttribute("href") || "";
      const iconName = NAV_ICONS[href];
      if (iconName) {
        link.insertBefore(svgIcon(iconName, false), link.firstChild);
      }
    }

    const KPI_ICONS = ["wallet", "star", "fuel", "leaf", "plane", "target"];
    const kpiLabels = Array.from(document.querySelectorAll(".kpis .tile .label"));
    kpiLabels.forEach((lab, idx) => {
      const clean = stripLeadingSymbols(lab.textContent);
      setIconText(lab, KPI_ICONS[idx] || "gauge", clean, true);
    });

    const dryBadge = document.getElementById("dry");
    if (dryBadge) {
      setIconText(dryBadge, "flask", stripLeadingSymbols(dryBadge.textContent) || "Simulação", true);
    }

    const TAB_ICON_MAP = [
      ["mercado", "fuel"], ["market", "fuel"],
      ["frota", "wrench"], ["fleet", "wrench"],
      ["aeronaves", "plane"], ["aircraft", "plane"],
      ["opções", "sliders"], ["options", "sliders"],
      ["telegram", "bell"],
    ];
    function decorateNativeTabs() {
      const tabsBar = document.getElementById("tabs");
      if (!tabsBar) return;
      for (const btn of Array.from(tabsBar.querySelectorAll("button"))) {
        if (btn.id === "c120AccountTabBtn" || btn.id === "c120LegacyTabBtn") continue;
        if (btn.querySelector(".efb-ico")) continue;
        const clean = stripLeadingSymbols(btn.textContent);
        const low = clean.toLowerCase();
        const pair = TAB_ICON_MAP.find(([key]) => low.includes(key));
        if (pair) {
          setIconText(btn, pair[1], clean, true);
        }
      }
    }
    const tabsBar = document.getElementById("tabs");
    if (tabsBar) {
      decorateNativeTabs();
      const tabObs = new MutationObserver(() => decorateNativeTabs());
      tabObs.observe(tabsBar, { childList: true });
    }

    applyTheme(loadSavedTheme());
    updateClocks();
    setInterval(updateClocks, 1000);
  }

  // =========================================================================
  // 5. DEDICATED STAFF TRAINING HUB (#trainingView)
  // =========================================================================
  function mountTrainingView() {
    const root = document.getElementById("trainingAppRoot");
    if (!root || root.dataset.mounted === "1") return;
    root.dataset.mounted = "1";

    let reportData = null;
    let draftPlan = null;
    let activeCategory = "all";

    const STATUS_LABELS = {
      pronto: "Pronto para aplicar no próximo ciclo",
      distribuicao_desligada: "Distribuição automática desligada",
      nenhuma_habilidade_selecionada: "Selecione ao menos uma habilidade abaixo",
      aguardando_leitura_do_jogo: "Aguardando primeira leitura do jogo",
      em_cooldown: "Aguardando cooldown (ex.: 24h do Hangar)",
      pontos_insuficientes: "Pontos disponíveis insuficientes (ou reserva atingida)",
      habilidade_bloqueada: "Habilidade bloqueada (pré-requisito pendente no jogo)",
      nivel_alvo_atingido: "Nível alvo configurado já foi atingido",
      habilidade_no_maximo: "Habilidade(s) selecionada(s) já no nível máximo",
      botao_indisponivel: "Botão de treino indisponível no jogo no momento",
    };

    function fmtCd(seconds) {
      const s = Math.max(0, Math.round(Number(seconds || 0)));
      if (!s) return "Pronto";
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      const r = s % 60;
      return String(h).padStart(2, "0") + ":" + String(m).padStart(2, "0") + ":" + String(r).padStart(2, "0");
    }

    function fmtWhen(ts) {
      if (!ts) return "—";
      try {
        return new Date(Number(ts) * 1000).toLocaleString("pt-BR", {
          day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
        });
      } catch (_e) {
        return "—";
      }
    }

    const wrap = el("div", "c120-purchase-wrap");
    const kpiGrid = el("div", "c120-grid");
    wrap.appendChild(kpiGrid);

    // Card 1: Global controls & quick Hangar preset
    const ctrlCard = el("section", "c120-pcard");
    const ctrlHead = el("div", "c120-pcard-head");
    const ctrlLeft = el("div");
    ctrlLeft.appendChild(el("h2", "", "1 · Controle da Distribuição Automática"));
    ctrlLeft.appendChild(el("p", "", "Ative a automação, defina reserva mínima de pontos e escolha as habilidades prioritárias abaixo."));
    const ctrlHeadBtns = el("div", "c120-actions");
    const btnRefresh = elIcon("button", "c120-btn c120-btn-sm", "refresh", "Ler agora do jogo", true);
    btnRefresh.type = "button";
    ctrlHeadBtns.appendChild(btnRefresh);
    ctrlHead.appendChild(ctrlLeft);
    ctrlHead.appendChild(ctrlHeadBtns);
    ctrlCard.appendChild(ctrlHead);

    const togglesGrid = el("div", "c120-toggles-grid");
    const makeToggle = (title, sub, iconName) => {
      const lab = el("label", "c120-toggle-item");
      const info = el("div");
      info.appendChild(elIcon("strong", "", iconName, title, true));
      info.appendChild(el("small", "", sub));
      const chk = document.createElement("input");
      chk.type = "checkbox";
      lab.appendChild(info);
      lab.appendChild(chk);
      togglesGrid.appendChild(lab);
      return chk;
    };
    const chkEnabled = makeToggle(
      "Ativar distribuição automática de TP",
      "Aplica pontos automaticamente conforme a fila abaixo",
      "award"
    );
    const chkNotify = makeToggle(
      "Avisar no Telegram ao aplicar",
      "Envia notificação com habilidade, nível e pontos restantes",
      "bell"
    );
    ctrlCard.appendChild(togglesGrid);

    const formGrid = el("div", "c120-form-grid");
    const makeNumField = (labelText, helpText, minVal, maxVal) => {
      const box = el("div", "c120-field");
      box.appendChild(el("label", "", labelText));
      const inp = document.createElement("input");
      inp.type = "number";
      inp.min = String(minVal);
      inp.max = String(maxVal);
      box.appendChild(inp);
      box.appendChild(el("small", "", helpText));
      formGrid.appendChild(box);
      return inp;
    };
    const inpReserve = makeNumField("Reserva mínima de pontos (TP)", "Saldo de TP que o bot nunca gasta", 0, 10000);
    const inpMaxCycle = makeNumField("Máx. aplicações por ciclo", "Quantos cliques de treino por ciclo (padrão: 1)", 1, 25);
    ctrlCard.appendChild(formGrid);

    const ctrlActions = el("div", "c120-actions");
    const btnSave = elIcon("button", "c120-btn c120-btn-primary", "save", "Salvar plano de treinamento", true);
    btnSave.type = "button";
    const btnPresetHangar = elIcon("button", "c120-btn", "target", "Focar só em Hangar PAX (24h)", true);
    btnPresetHangar.type = "button";
    const btnClearAll = elIcon("button", "c120-btn c120-btn-danger", "ban", "Desmarcar todas", true);
    btnClearAll.type = "button";
    ctrlActions.appendChild(btnSave);
    ctrlActions.appendChild(btnPresetHangar);
    ctrlActions.appendChild(btnClearAll);
    ctrlCard.appendChild(ctrlActions);

    const statusMsg = el("div", "c120-status-msg");
    ctrlCard.appendChild(statusMsg);
    wrap.appendChild(ctrlCard);

    // Card 2: All 25 skills grouped by the 5 game categories
    const skillsCard = el("section", "c120-pcard");
    const skillsHead = el("div", "c120-pcard-head");
    const skillsLeft = el("div");
    skillsLeft.appendChild(el("h2", "", "2 · Habilidades do Jogo (25 opções em 5 abas)"));
    skillsLeft.appendChild(el("p", "", "Marque onde deseja investir pontos e ordene a prioridade (#1 é aplicada primeiro). Cooldowns nativos (ex.: 24h do Hangar) são respeitados automaticamente."));
    skillsHead.appendChild(skillsLeft);
    skillsCard.appendChild(skillsHead);

    const toolbar = el("div", "c120-train-toolbar");
    const catBar = el("div", "c120-subtabs");
    const trainSearch = document.createElement("input");
    trainSearch.type = "search";
    trainSearch.className = "c120-input";
    trainSearch.placeholder = "Filtrar habilidade…";
    trainSearch.setAttribute("aria-label", "Filtrar habilidade de treinamento");
    toolbar.append(catBar, trainSearch);
    skillsCard.appendChild(toolbar);

    const skillList = el("div", "c120-train-list");
    skillsCard.appendChild(skillList);
    wrap.appendChild(skillsCard);

    // Card 3: History
    const histCard = el("section", "c120-pcard");
    const histHead = el("div", "c120-pcard-head");
    const histLeft = el("div");
    histLeft.appendChild(el("h2", "", "3 · Histórico de Pontos Aplicados"));
    histLeft.appendChild(el("p", "", "Registro persistente de cada ponto distribuído automaticamente."));
    histHead.appendChild(histLeft);
    histCard.appendChild(histHead);
    const histWrap = el("div", "c120-table-wrap");
    histCard.appendChild(histWrap);
    wrap.appendChild(histCard);

    root.appendChild(wrap);

    function clonePlan(plan) {
      const p = plan || {};
      return {
        enabled: !!p.enabled,
        min_points_reserve: Number(p.min_points_reserve || 0),
        max_spends_per_cycle: Number(p.max_spends_per_cycle || 1),
        notify_telegram: p.notify_telegram !== false,
        targets: Array.isArray(p.targets) ? p.targets.map((t, i) => ({
          skill_id: String(t.skill_id),
          enabled: t.enabled !== false,
          priority: Number(t.priority || (i + 1)),
          target_level: t.target_level != null ? Number(t.target_level) : null,
          cooldown_hours: Number(t.cooldown_hours || 0),
        })) : [],
      };
    }

    function reindexPriorities() {
      draftPlan.targets.sort((a, b) => a.priority - b.priority);
      draftPlan.targets.forEach((t, i) => { t.priority = i + 1; });
    }

    function getTarget(sid) {
      return draftPlan.targets.find((t) => t.skill_id === String(sid)) || null;
    }

    function toggleSkill(skill, checked) {
      const sid = String(skill.skill_id);
      if (checked) {
        if (!getTarget(sid)) {
          draftPlan.targets.push({
            skill_id: sid,
            enabled: true,
            priority: draftPlan.targets.length + 1,
            target_level: null,
            cooldown_hours: Number(skill.default_cooldown_hours || 0),
          });
        }
      } else {
        draftPlan.targets = draftPlan.targets.filter((t) => t.skill_id !== sid);
      }
      reindexPriorities();
      renderSkills();
    }

    function moveTarget(sid, delta) {
      reindexPriorities();
      const idx = draftPlan.targets.findIndex((t) => t.skill_id === String(sid));
      const next = idx + delta;
      if (idx < 0 || next < 0 || next >= draftPlan.targets.length) return;
      const tmp = draftPlan.targets[idx];
      draftPlan.targets[idx] = draftPlan.targets[next];
      draftPlan.targets[next] = tmp;
      draftPlan.targets.forEach((t, i) => { t.priority = i + 1; });
      renderSkills();
    }

    function liveCdSec(sk) {
      if (!sk) return 0;
      if (typeof sk.next_available_at === "number" && Number.isFinite(sk.next_available_at)) {
        return Math.max(0, Math.ceil(sk.next_available_at - Date.now() / 1000));
      }
      return Math.max(0, Number(sk.cooldown_remaining_seconds || 0));
    }

    function fmtClock(epochSec) {
      if (typeof epochSec !== "number" || !Number.isFinite(epochSec)) return "";
      try {
        return new Date(epochSec * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
      } catch (_e) {
        return "";
      }
    }

    function renderKpis() {
      kpiGrid.replaceChildren();
      const d = reportData || {};
      const pts = d.available_points;
      const hangar = (d.skills || []).find((s) => s.skill_id === "24");
      const enabled = !!(d.plan && d.plan.enabled);
      const nextTgt = d.next_target;
      const reasonTxt = STATUS_LABELS[d.status_reason] || d.status_reason || "—";

      const c1 = el("div", "c120-card");
      c1.appendChild(el("div", "c120-card-label", "Pontos Disponíveis (TP)"));
      c1.appendChild(el("div", "c120-card-value", pts != null ? (pts + " TP") : "—"));
      c1.appendChild(el("div", "c120-card-sub", "Reserva configurada: " + ((d.plan && d.plan.min_points_reserve) || 0) + " TP"));
      kpiGrid.appendChild(c1);

      const c2 = el("div", "c120-card");
      c2.appendChild(el("div", "c120-card-label", "Automação de Treinamento"));
      c2.appendChild(el("div", "c120-card-value", enabled ? "ATIVA" : "DESLIGADA"));
      const soonestCdSkill = (d.skills || [])
        .filter((s) => s.selected && liveCdSec(s) > 0 && typeof s.next_available_at === "number")
        .sort((a, b) => a.next_available_at - b.next_available_at)[0];
      const b2Text = nextTgt
        ? ("Próximo: " + nextTgt.title.split("(")[0].trim())
        : (d.status_reason === "em_cooldown" && soonestCdSkill
          ? ("Em cooldown · " + fmtCd(liveCdSec(soonestCdSkill)))
          : reasonTxt);
      const b2 = el("span", "c120-badge " + (enabled ? (nextTgt ? "c120-ok" : "c120-warning") : "c120-blocked"), b2Text);
      if (!nextTgt && d.status_reason === "em_cooldown" && soonestCdSkill) {
        b2.setAttribute("data-cd-until", String(soonestCdSkill.next_available_at));
        b2.setAttribute("data-cd-prefix", "Em cooldown · ");
      }
      c2.appendChild(b2);
      kpiGrid.appendChild(c2);

      const c3 = el("div", "c120-card");
      c3.appendChild(el("div", "c120-card-label", "Hangar PAX (24h)"));
      const hLvl = hangar && hangar.level != null ? ("Nível " + hangar.level + " / ∞") : "Aguardando leitura";
      c3.appendChild(el("div", "c120-card-value", hLvl));
      const hCd = liveCdSec(hangar);
      const b3 = el("span", "c120-badge " + (hCd > 0 ? "c120-warning" : "c120-ok"),
        hCd > 0 ? ("Cooldown: " + fmtCd(hCd)) : "Liberado (2 TP)");
      if (hCd > 0 && hangar && typeof hangar.next_available_at === "number") {
        b3.setAttribute("data-cd-until", String(hangar.next_available_at));
        b3.setAttribute("data-cd-prefix", "Cooldown: ");
      }
      c3.appendChild(b3);
      if (hCd > 0 && hangar && typeof hangar.next_available_at === "number") {
        c3.appendChild(el("div", "c120-card-sub", "Libera às " + fmtClock(hangar.next_available_at)));
      }
      kpiGrid.appendChild(c3);

      const c4 = el("div", "c120-card");
      c4.appendChild(el("div", "c120-card-label", "Última Leitura do Jogo"));
      c4.appendChild(el("div", "c120-card-value", d.observed_at ? fmtWhen(d.observed_at) : "Pendente"));
      const selCount = (d.plan && Array.isArray(d.plan.targets)) ? d.plan.targets.filter((t) => t.enabled !== false).length : 0;
      c4.appendChild(el("div", "c120-card-sub", selCount + " habilidade(s) selecionada(s) no plano"));
      kpiGrid.appendChild(c4);
    }

    function renderCategoryBar() {
      catBar.replaceChildren();
      const skills = (reportData && reportData.skills) || [];
      const selCount = (draftPlan && Array.isArray(draftPlan.targets)) ? draftPlan.targets.length : 0;
      const cats = [
        { id: "all", label: "Todas (" + skills.length + ")" },
        { id: "selected", label: "Selecionadas (" + selCount + ")" },
      ].concat(
        ((reportData && reportData.categories) || []).map((c) => ({
          id: c.id,
          label: c.label.split("(")[0].trim() + " (" + skills.filter((s) => s.category === c.id).length + ")",
        }))
      );
      for (const c of cats) {
        const b = el("button", "c120-btn c120-btn-sm" + (activeCategory === c.id ? " is-active" : ""), c.label);
        b.type = "button";
        b.addEventListener("click", () => {
          activeCategory = c.id;
          renderCategoryBar();
          renderSkills();
        });
        catBar.appendChild(b);
      }
    }

    trainSearch.addEventListener("input", () => renderSkills());

    function renderSkills() {
      skillList.replaceChildren();
      const allSkills = (reportData && reportData.skills) || [];
      const q = (trainSearch.value || "").trim().toLowerCase();
      const filtered = allSkills.filter((s) => {
        if (activeCategory === "selected" && !getTarget(s.skill_id)) return false;
        if (activeCategory !== "all" && activeCategory !== "selected" && s.category !== activeCategory) return false;
        if (q) {
          return String(s.title || "").toLowerCase().includes(q)
            || String(s.description || "").toLowerCase().includes(q)
            || String(s.category_label || "").toLowerCase().includes(q);
        }
        return true;
      });

      // Sort selected items first when viewing "Todas" so user sees their priority queue clearly
      const ordered = filtered.slice().sort((a, b) => {
        const ta = getTarget(a.skill_id);
        const tb = getTarget(b.skill_id);
        if (activeCategory === "all") {
          if (ta && tb) return ta.priority - tb.priority;
          if (ta) return -1;
          if (tb) return 1;
        }
        return 0;
      });

      for (const sk of ordered) {
        const tgt = getTarget(sk.skill_id);
        const isSel = !!tgt;
        const row = el("div", "c120-train-item" + (isSel ? " is-selected" : "") + (sk.maxed ? " is-maxed" : ""));

        const chk = document.createElement("input");
        chk.type = "checkbox";
        chk.className = "c120-train-check";
        chk.checked = isSel;
        chk.setAttribute("aria-label", "Selecionar " + sk.title);
        chk.addEventListener("change", () => toggleSkill(sk, chk.checked));
        row.appendChild(chk);

        const info = el("div", "c120-train-info");
        const titleRow = el("div", "c120-train-title");
        if (isSel) {
          titleRow.appendChild(el("span", "c120-badge c120-ok", "#" + tgt.priority));
        }
        titleRow.appendChild(document.createTextNode(sk.title));
        info.appendChild(titleRow);
        info.appendChild(el("div", "c120-train-desc", sk.description + (sk.requirement ? (" · " + sk.requirement) : "")));

        const meta = el("div", "c120-train-meta");
        meta.appendChild(el("span", "c120-badge", sk.category_label));
        const lvlTxt = sk.level != null
          ? ("Nível " + sk.level + "/" + (sk.max_level != null ? sk.max_level : "∞"))
          : ("Máx. " + (sk.max_level != null ? sk.max_level : "∞"));
        meta.appendChild(el("span", "c120-badge", lvlTxt));
        meta.appendChild(el("span", "c120-badge", sk.cost + " TP"));
        if (sk.default_cooldown_hours > 0) {
          meta.appendChild(el("span", "c120-badge c120-warning", "Cooldown " + sk.default_cooldown_hours + "h"));
        }
        const skCd = liveCdSec(sk);
        if (skCd > 0) {
          const cdBadge = el("span", "c120-badge c120-warning", "Aguardando " + fmtCd(skCd));
          if (typeof sk.next_available_at === "number") {
            cdBadge.setAttribute("data-cd-until", String(sk.next_available_at));
            cdBadge.setAttribute("data-cd-prefix", "Aguardando ");
          }
          meta.appendChild(cdBadge);
        } else if (sk.maxed) {
          meta.appendChild(el("span", "c120-badge c120-ok", "NO MÁXIMO"));
        } else if (sk.locked) {
          meta.appendChild(el("span", "c120-badge c120-blocked", "BLOQUEADA"));
        } else if (sk.has_button) {
          meta.appendChild(el("span", "c120-badge c120-ok", "DISPONÍVEL"));
        }
        info.appendChild(meta);
        row.appendChild(info);

        const controls = el("div", "c120-train-controls");
        if (isSel) {
          const btnUp = el("button", "c120-btn c120-btn-sm", "↑");
          btnUp.type = "button";
          btnUp.title = "Subir prioridade";
          btnUp.disabled = tgt.priority <= 1;
          btnUp.addEventListener("click", () => moveTarget(sk.skill_id, -1));

          const btnDn = el("button", "c120-btn c120-btn-sm", "↓");
          btnDn.type = "button";
          btnDn.title = "Descer prioridade";
          btnDn.disabled = tgt.priority >= draftPlan.targets.length;
          btnDn.addEventListener("click", () => moveTarget(sk.skill_id, 1));

          const lvlWrap = el("label", "c120-train-mini", "Alvo");
          const lvlInp = document.createElement("input");
          lvlInp.type = "number";
          lvlInp.min = "0";
          lvlInp.placeholder = "∞";
          lvlInp.value = tgt.target_level != null ? String(tgt.target_level) : "";
          lvlInp.addEventListener("change", () => {
            const v = parseInt(lvlInp.value, 10);
            tgt.target_level = Number.isFinite(v) && v > 0 ? v : null;
          });
          lvlWrap.appendChild(lvlInp);

          const cdWrap = el("label", "c120-train-mini", "Intervalo (h)");
          const cdInp = document.createElement("input");
          cdInp.type = "number";
          cdInp.min = String(sk.default_cooldown_hours || 0);
          cdInp.max = "720";
          cdInp.step = "1";
          cdInp.value = String(tgt.cooldown_hours || sk.default_cooldown_hours || 0);
          cdInp.addEventListener("change", () => {
            const v = parseFloat(cdInp.value);
            const floor = Number(sk.default_cooldown_hours || 0);
            tgt.cooldown_hours = Number.isFinite(v) ? Math.max(floor, v) : floor;
            cdInp.value = String(tgt.cooldown_hours);
          });
          cdWrap.appendChild(cdInp);

          controls.appendChild(btnUp);
          controls.appendChild(btnDn);
          controls.appendChild(lvlWrap);
          controls.appendChild(cdWrap);
        }
        row.appendChild(controls);
        skillList.appendChild(row);
      }
    }

    function renderHistory() {
      histWrap.replaceChildren();
      const rows = (reportData && reportData.history) || [];
      if (!rows.length) {
        histWrap.appendChild(el("p", "c120-card-sub", "Nenhum ponto de treinamento aplicado automaticamente ainda."));
        return;
      }
      const tbl = el("table", "c120-table");
      const thead = el("thead");
      const hr = el("tr");
      for (const h of ["Data/Hora", "Habilidade", "Nível", "Pontos", "Saldo Restante"]) {
        hr.appendChild(el("th", "", h));
      }
      thead.appendChild(hr);
      tbl.appendChild(thead);
      const tbody = el("tbody");
      for (const item of rows) {
        const tr = el("tr");
        tr.appendChild(el("td", "", fmtWhen(item.at)));
        tr.appendChild(el("td", "", item.title || ("#" + item.skill_id)));
        tr.appendChild(el("td", "", (item.level_before != null ? item.level_before : "?") + " → " + (item.level_after != null ? item.level_after : "?")));
        tr.appendChild(el("td", "", "-" + (item.points_spent || 0) + " TP"));
        tr.appendChild(el("td", "", (item.remaining_points != null ? item.remaining_points : "—") + " TP"));
        tbody.appendChild(tr);
      }
      tbl.appendChild(tbody);
      histWrap.appendChild(tbl);
    }

    function hydrateFormFromDraft() {
      chkEnabled.checked = !!draftPlan.enabled;
      chkNotify.checked = !!draftPlan.notify_telegram;
      inpReserve.value = String(draftPlan.min_points_reserve || 0);
      inpMaxCycle.value = String(draftPlan.max_spends_per_cycle || 1);
    }

    async function loadTraining() {
      try {
        reportData = await fetchJson("/api/staff/training");
        draftPlan = clonePlan(reportData.plan);
        hydrateFormFromDraft();
        renderKpis();
        renderCategoryBar();
        renderSkills();
        renderHistory();
      } catch (err) {
        statusMsg.className = "c120-status-msg err";
        statusMsg.textContent = "Falha ao carregar dados de treinamento: " + err.message;
      }
    }

    btnPresetHangar.setAttribute("data-train-action", "preset-hangar");
    btnPresetHangar.addEventListener("click", () => {
      if (!draftPlan) return;
      draftPlan.enabled = true;
      draftPlan.max_spends_per_cycle = 1;
      draftPlan.targets = [{
        skill_id: "24",
        enabled: true,
        priority: 1,
        target_level: null,
        cooldown_hours: 24,
      }];
      hydrateFormFromDraft();
      activeCategory = "all";
      renderCategoryBar();
      renderSkills();
      statusMsg.className = "c120-status-msg ok";
      statusMsg.textContent = "Preset aplicado: somente Hangar PAX (+1 vaga a cada 24h · 2 TP). Clique em «Salvar plano de treinamento» para confirmar.";
    });

    btnClearAll.addEventListener("click", () => {
      if (!draftPlan) return;
      draftPlan.targets = [];
      renderSkills();
      statusMsg.className = "c120-status-msg";
      statusMsg.textContent = "Todas as habilidades desmarcadas no rascunho. Clique em «Salvar plano» para aplicar.";
    });

    btnSave.setAttribute("data-train-action", "save");
    btnSave.addEventListener("click", async () => {
      if (!draftPlan) return;
      draftPlan.enabled = !!chkEnabled.checked;
      draftPlan.notify_telegram = !!chkNotify.checked;
      draftPlan.min_points_reserve = Math.max(0, parseInt(inpReserve.value, 10) || 0);
      draftPlan.max_spends_per_cycle = Math.max(1, Math.min(25, parseInt(inpMaxCycle.value, 10) || 1));
      reindexPriorities();
      btnSave.disabled = true;
      statusMsg.className = "c120-status-msg";
      statusMsg.textContent = "Salvando plano de treinamento…";
      try {
        const data = await postJson("/api/staff/training", draftPlan);
        reportData = data.training;
        draftPlan = clonePlan(reportData.plan);
        hydrateFormFromDraft();
        renderKpis();
        renderCategoryBar();
        renderSkills();
        renderHistory();
        statusMsg.className = "c120-status-msg ok";
        statusMsg.textContent = data.message || "Plano salvo com sucesso.";
      } catch (err) {
        statusMsg.className = "c120-status-msg err";
        statusMsg.textContent = "Erro ao salvar: " + err.message;
      } finally {
        btnSave.disabled = false;
      }
    });

    btnRefresh.addEventListener("click", async () => {
      btnRefresh.disabled = true;
      statusMsg.className = "c120-status-msg";
      statusMsg.textContent = "Consultando Company > Staff > Training no jogo (somente leitura)…";
      try {
        const data = await postJson("/api/staff/training/refresh", {});
        reportData = data.report || data;
        draftPlan = clonePlan(reportData.plan);
        hydrateFormFromDraft();
        renderKpis();
        renderCategoryBar();
        renderSkills();
        renderHistory();
        statusMsg.className = "c120-status-msg ok";
        statusMsg.textContent = "Leitura ao vivo atualizada (" + (reportData.available_points != null ? reportData.available_points + " TP" : "OK") + ").";
      } catch (err) {
        statusMsg.className = "c120-status-msg err";
        statusMsg.textContent = "Erro ao consultar o jogo: " + err.message;
      } finally {
        btnRefresh.disabled = false;
      }
    });

    setInterval(() => {
      if (location.hash !== "#training") return;
      const nowSec = Date.now() / 1000;
      for (const node of root.querySelectorAll("[data-cd-until]")) {
        const until = Number(node.getAttribute("data-cd-until"));
        if (!Number.isFinite(until)) continue;
        const rem = Math.max(0, Math.ceil(until - nowSec));
        const prefix = node.getAttribute("data-cd-prefix") || "";
        node.textContent = rem > 0 ? (prefix + fmtCd(rem)) : "Liberado (aguardando próximo ciclo)";
      }
    }, 1000);

    function onHash() {
      if (location.hash === "#training") loadTraining();
    }
    window.addEventListener("hashchange", onHash);
    if (location.hash === "#training") loadTraining();
  }

  // =========================================================================
  // 5. FAST EXTERNAL HUB RANKING (inside 05/ Hubs -> Novos Hubs)
  // =========================================================================
  function mountExternalHubRanking() {
    const expCard = document.getElementById("hubExpansionStatus")?.closest(".hub-subsection")
      || document.getElementById("hubExpansionGrid")?.closest(".hub-subsection");
    if (!expCard || expCard.dataset.extRankingMounted === "1") return;
    expCard.dataset.extRankingMounted = "1";

    const box = el("section", "c120-pcard");
    box.id = "extHubRankingPanel";
    box.style.marginBottom = "16px";

    const head = el("div", "c120-pcard-head");
    const hLeft = el("div");
    hLeft.appendChild(el("h2", "", "Ranking Inteligente de Novos Hubs (Base Nativa)"));
    hLeft.appendChild(el("p", "", "Melhores aeroportos fora dos seus hubs atuais combinando demanda real (SQLite), pistas aptas, preço observado do hub e economia do modelo alvo."));
    head.appendChild(hLeft);

    const hRight = el("div", "c120-actions");
    const searchInp = document.createElement("input");
    searchInp.type = "search";
    searchInp.placeholder = "Filtrar IATA ou cidade…";
    searchInp.className = "c120-input";
    searchInp.style.maxWidth = "210px";
    const btnReload = elIcon("button", "c120-btn c120-btn-sm", "refresh", "Atualizar ranking", true);
    btnReload.type = "button";
    hRight.append(searchInp, btnReload);
    head.appendChild(hRight);
    box.appendChild(head);

    const metaBar = el("div", "c120-train-meta");
    metaBar.style.marginBottom = "10px";
    box.appendChild(metaBar);

    const tblWrap = el("div", "c120-table-wrap");
    box.appendChild(tblWrap);

    expCard.prepend(box);

    let lastData = null;
    let loading = false;

    function renderRanking() {
      metaBar.replaceChildren();
      tblWrap.replaceChildren();
      if (!lastData) {
        tblWrap.appendChild(el("p", "c120-card-sub", "Carregando ranking de novos hubs…"));
        return;
      }
      metaBar.appendChild(el("span", "c120-badge", "Modelo: " + (lastData.model_name || "A380-800")));
      metaBar.appendChild(el("span", "c120-badge", (lastData.candidates_scored || 0) + " aeroportos avaliados"));
      metaBar.appendChild(el("span", "c120-badge", (lastData.with_observed_price || 0) + " com preço coletado"));
      metaBar.appendChild(el("span", "c120-badge " + (lastData.allow_stopover ? "c120-ok" : ""),
        "Stopover: " + (lastData.allow_stopover ? "SIM" : "NÃO")));

      const q = (searchInp.value || "").trim().toLowerCase();
      const hubs = (lastData.hubs || []).filter((h) => {
        if (!q) return true;
        return String(h.code || "").toLowerCase().includes(q)
          || String(h.name || "").toLowerCase().includes(q)
          || String(h.best_route || "").toLowerCase().includes(q);
      });
      if (!hubs.length) {
        tblWrap.appendChild(el("p", "c120-card-sub", "Nenhum novo hub encontrado com demanda registrada para o filtro atual."));
        return;
      }
      const tbl = el("table", "c120-table");
      const thead = el("thead");
      const hr = el("tr");
      for (const label of ["#", "Aeroporto", "Pista", "Preço Hub", "Melhor Rota Est.", "Lucro/Dia Est.", "Média Top 5", "Rotas >3M", "Payback Est."]) {
        hr.appendChild(el("th", "", label));
      }
      thead.appendChild(hr);
      tbl.appendChild(thead);
      const tbody = el("tbody");
      hubs.forEach((h, idx) => {
        const tr = el("tr");
        tr.appendChild(el("td", "", String(idx + 1)));
        const tdName = el("td");
        tdName.appendChild(el("strong", "", h.code || h.hub_id));
        if (h.name && h.name !== h.code) {
          tdName.appendChild(document.createTextNode(" · " + h.name));
        }
        tr.appendChild(tdName);
        tr.appendChild(el("td", "", h.runway_ft ? (h.runway_ft.toLocaleString("pt-BR") + " ft") : "—"));
        const priceTxt = h.hub_price_usd != null
          ? (fmtCompact(h.hub_price_usd) + (h.hub_points != null ? (" · " + h.hub_points + " pts") : ""))
          : "A coletar";
        tr.appendChild(el("td", "", priceTxt));
        const tdRoute = el("td");
        tdRoute.appendChild(document.createTextNode((h.best_route || "—") + (h.best_distance_km ? (" (" + h.best_distance_km.toLocaleString("pt-BR") + " km)") : "")));
        if (h.best_needs_stopover) {
          tdRoute.appendChild(document.createTextNode(" "));
          tdRoute.appendChild(el("span", "c120-badge c120-warning", "Escala"));
        }
        tr.appendChild(tdRoute);
        tr.appendChild(el("td", "", fmtCompact(h.best_profit_per_day)));
        tr.appendChild(el("td", "", fmtCompact(h.avg_top5_profit_per_day)));
        tr.appendChild(el("td", "", String(h.strong_routes_count || 0)));
        tr.appendChild(el("td", "", h.estimated_payback_days != null ? (h.estimated_payback_days + " d") : "—"));
        tbody.appendChild(tr);
      });
      tbl.appendChild(tbody);
      tblWrap.appendChild(tbl);
    }

    async function loadExternalRanking() {
      if (loading) return;
      loading = true;
      btnReload.disabled = true;
      try {
        lastData = await fetchJson("/api/hubs/external-ranking?limit=25");
        renderRanking();
      } catch (err) {
        tblWrap.replaceChildren(el("p", "c120-card-sub", "Erro ao carregar ranking de novos hubs: " + err.message));
      } finally {
        loading = false;
        btnReload.disabled = false;
      }
    }

    searchInp.addEventListener("input", renderRanking);
    btnReload.addEventListener("click", loadExternalRanking);

    const hubsView = document.getElementById("hubsView");
    if (hubsView) {
      const obs = new MutationObserver(() => {
        if (!hubsView.hidden && !lastData) loadExternalRanking();
      });
      obs.observe(hubsView, { attributes: true, attributeFilter: ["hidden"] });
      if (!hubsView.hidden) loadExternalRanking();
    }
  }

  // =========================================================================
  // 6. FLEET AUTOMATION: STOPOVER, REPRICE, AUTO-HANGAR & MODEL SWAP (#purchaseView)
  // =========================================================================
  function mountFleetAutomationSection() {
    const purchaseView = document.getElementById("purchaseView");
    const purchaseRoot = document.getElementById("purchaseAppRoot");
    if (!purchaseView || !purchaseRoot || purchaseRoot.dataset.fleetAutoMounted === "1") return;
    purchaseRoot.dataset.fleetAutoMounted = "1";

    const host = purchaseRoot.querySelector(".c120-purchase-wrap") || purchaseRoot;
    const sec = el("section", "c120-pcard");
    sec.id = "fleetAutomationSection";

    const head = el("div", "c120-pcard-head");
    const hLeft = el("div");
    hLeft.appendChild(el("h2", "", "4 · Otimização de Rotas, Hangar PAX Automático & Troca de Modelo"));
    hLeft.appendChild(el("p", "", "Ative escalas (stopover) na triagem G4, reajuste automático de tarifas, compra de vaga de hangar PAX com teto em US$ ou substituição automática de modelos antigos."));
    head.appendChild(hLeft);
    const btnReload = elIcon("button", "c120-btn c120-btn-sm", "refresh", "Atualizar", true);
    btnReload.type = "button";
    head.appendChild(btnReload);
    sec.appendChild(head);

    // --- 4A: Route optimization toggles ---
    const subA = el("div", "c120-train-meta");
    subA.style.marginBottom = "12px";
    sec.appendChild(subA);

    const togglesGrid = el("div", "c120-form-grid");
    togglesGrid.style.marginBottom = "16px";
    function makeCheckRow(id, title, desc) {
      const lbl = el("label", "c120-check-card");
      const textWrap = el("div");
      textWrap.appendChild(el("strong", "", title));
      textWrap.appendChild(el("span", "", desc));
      const inp = document.createElement("input");
      inp.type = "checkbox";
      inp.id = id;
      lbl.append(textWrap, inp);
      return { lbl, inp };
    }
    const ckStopover = makeCheckRow(
      "faRouteStopover",
      "Usar Stopover (escala > alcance) no G4 e rotas",
      "Permite rotas de até 25.000 km com escala na triagem G4 e na criação pós-entrega"
    );
    const ckOptPricing = makeCheckRow(
      "faOptPricing",
      "Tarifas ótimas (acima do Autoprice)",
      "Aplica multiplicador ótimo (+6% a +10%) em rotas novas e nos reajustes automáticos"
    );
    const ckAutoReprice = makeCheckRow(
      "faAutoReprice",
      "Reajustar tarifas de rotas existentes",
      "Revisa até 3 aeronaves/ciclo (1x/24h por avião) e corrige tarifas defasadas em >= 2%"
    );
    const ckSkipUnprof = makeCheckRow(
      "faSkipUnprofitable",
      "Analisar demanda antes de despachar",
      "Só decola rotas cuja demanda restante hoje cubra combustível + CO₂ (acima do lucro mínimo)"
    );
    function makeField(labelText, type, attrs) {
      const wrap = el("label", "c120-field");
      wrap.appendChild(el("span", "", labelText));
      const inp = document.createElement(type === "select" ? "select" : "input");
      if (type !== "select") inp.type = type;
      for (const [k, v] of Object.entries(attrs || {})) inp.setAttribute(k, String(v));
      wrap.appendChild(inp);
      return { wrap, inp };
    }
    const fMinDispatchProfit = makeField("Lucro mínimo por voo para despachar (US$)", "number", { id: "faMinDispatchProfit", min: 0, step: 10000 });
    togglesGrid.append(ckStopover.lbl, ckOptPricing.lbl, ckAutoReprice.lbl, ckSkipUnprof.lbl, fMinDispatchProfit.wrap);
    sec.appendChild(togglesGrid);

    const btnSaveRouteOpts = elIcon("button", "c120-btn c120-btn-sm", "save", "Salvar opções de rota, tarifas e despacho", true);
    btnSaveRouteOpts.type = "button";
    btnSaveRouteOpts.setAttribute("data-fa-action", "save-route-opts");
    const routeOptsMsg = el("span", "c120-status-msg", "");
    const routeActRow = el("div", "c120-actions");
    routeActRow.style.marginBottom = "8px";
    routeActRow.append(btnSaveRouteOpts, routeOptsMsg);
    sec.appendChild(routeActRow);

    // --- 4B: Auto-Buy PAX Hangar ---
    const hBox = el("div", "c120-subpanel");
    hBox.appendChild(el("h3", "", "4B · Compra Automática de Hangar PAX (US$)"));
    const hQuoteLine = el("p", "c120-card-sub", "Preço observado no jogo: carregando…");
    hBox.appendChild(hQuoteLine);

    const hGrid = el("div", "c120-form-grid");
    const ckHbEn = makeCheckRow("faHbEnabled", "Ativar compra automática de hangar PAX", "Compra vaga de hangar com dinheiro quando dentro do teto");
    const ckHbFull = makeCheckRow("faHbFull", "Comprar apenas quando hangar estiver cheio (0 vagas)", "Evita gastar em hangar enquanto ainda houver vaga livre");
    const ckHbTg = makeCheckRow("faHbTg", "Avisar no Telegram ao comprar hangar", "Notifica vagas adicionadas e valor pago");
    hGrid.append(ckHbEn.lbl, ckHbFull.lbl, ckHbTg.lbl);

    const fHbAmount = makeField("Pacote de vagas", "select", {});
    for (const [val, txt] of [["1", "+1 vaga PAX"], ["10", "+10 vagas PAX"]]) {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = txt;
      fHbAmount.inp.appendChild(o);
    }
    const fHbMaxPrice = makeField("Teto máximo por compra (US$)", "number", { min: 0, step: 1000000 });
    const fHbReserve = makeField("Reserva mínima de caixa após compra (US$)", "number", { min: 0, step: 1000000 });
    const fHbMax24h = makeField("Máx. compras de hangar em 24h", "number", { min: 1, max: 20 });
    hGrid.append(fHbAmount.wrap, fHbMaxPrice.wrap, fHbReserve.wrap, fHbMax24h.wrap);
    hBox.appendChild(hGrid);
    sec.appendChild(hBox);

    // --- 4C: Model Swap (Sell X -> Buy Y) ---
    const sBox = el("div", "c120-subpanel");
    sBox.appendChild(el("h3", "", "4C · Troca de Modelo (Vender Modelo X → Comprar Modelo Y)"));
    const sHintLine = el("p", "c120-card-sub", "Vende a aeronave pousada de menor margem do modelo escolhido (quando houver saldo suficiente em caixa) para abrir vaga e comprar o modelo substituto via G4 no mesmo ciclo.");
    sBox.appendChild(sHintLine);

    const sGrid = el("div", "c120-form-grid");
    const ckMsEn = makeCheckRow("faMsEnabled", "Ativar troca automática de modelo", "Vende 1 unidade do modelo antigo e dispara compra G4 do novo modelo");
    const ckMsFull = makeCheckRow("faMsFull", "Só vender quando hangar estiver cheio (0 vagas)", "Desmarque para ir substituindo continuamente enquanto houver saldo");
    const ckMsTg = makeCheckRow("faMsTg", "Avisar no Telegram ao vender aeronave", "Envia matrícula, valor de revenda e modelo substituto");
    sGrid.append(ckMsEn.lbl, ckMsFull.lbl, ckMsTg.lbl);

    const fMsSell = makeField("Modelo a vender (da sua frota)", "select", { id: "faMsSellModel" });
    const fMsBuy = makeField("Modelo substituto a comprar (G4)", "text", { id: "faMsBuyModel", placeholder: "A380-800" });
    const fMsMinCash = makeField("Saldo mínimo em caixa antes de vender (US$)", "number", { min: 0, step: 1000000 });
    const fMsMinPct = makeField("Mercado mínimo do aeroporto (%)", "number", { min: 0, max: 95 });
    const fMsMax24h = makeField("Máx. trocas de modelo em 24h", "number", { min: 1, max: 20 });
    sGrid.append(fMsSell.wrap, fMsBuy.wrap, fMsMinCash.wrap, fMsMinPct.wrap, fMsMax24h.wrap);
    sBox.appendChild(sGrid);
    sec.appendChild(sBox);

    const saveRow = el("div", "c120-actions");
    const btnSaveAuto = elIcon("button", "c120-btn c120-btn-primary", "save", "Salvar Hangar Automático & Troca de Modelo", true);
    btnSaveAuto.type = "button";
    btnSaveAuto.setAttribute("data-fa-action", "save-automation");
    const autoMsg = el("span", "c120-status-msg", "");
    saveRow.append(btnSaveAuto, autoMsg);
    sec.appendChild(saveRow);

    const histBox = el("div");
    histBox.style.marginTop = "12px";
    sec.appendChild(histBox);

    // --- 4D: Temporary Route Reroute (Standard until 00:00 UTC reset OR Boost 4x only) ---
    const bBox = el("div", "c120-subpanel");
    bBox.id = "boostTempReroutePanel";
    bBox.appendChild(el("h3", "", "4D · Troca Temporária de Rota Sem Demanda (Restauração Automática)"));
    const bStatusLine = el("p", "c120-card-sub", "Quando uma rota zerar a demanda diária, move aeronaves pousadas no hub para uma rota alternativa lucrativa (cobrindo taxas de ida + volta) e restaura automaticamente a rota original no reset das 00:00 UTC (modo padrão) ou ao fim do Boost 4x.");
    bBox.appendChild(bStatusLine);
    const bMetaRow = el("div", "c120-train-meta");
    bMetaRow.style.marginBottom = "10px";
    bBox.appendChild(bMetaRow);

    const bGrid = el("div", "c120-form-grid");
    const ckBrEn = makeCheckRow("faBrEnabled", "Ativar troca temporária de rota sem demanda", "Somente aeronaves retidas por falta de demanda, pousadas no hub e sem escala");
    const ckBrTg = makeCheckRow("faBrTg", "Avisar no Telegram (troca e restauração)", "Notifica a rota temporária ativada e o retorno à rota original");
    bGrid.append(ckBrEn.lbl, ckBrTg.lbl);

    const fBrMode = makeField("Quando ativar a troca temporária", "select", { id: "faBrMode" });
    for (const [val, txt] of [
      ["always", "Padrão — sempre que esgotar demanda (restaura no reset 00:00 UTC)"],
      ["boost_4x_only", "Apenas durante Boost 4x ativo (restaura ao fim do boost)"],
    ]) {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = txt;
      fBrMode.inp.appendChild(o);
    }
    const fBrMinHours = makeField("Tempo mín. restante até reset/fim do boost (h)", "number", { id: "faBrMinHours", min: 0.5, max: 48, step: 0.5 });
    const fBrMaxCycle = makeField("Máx. trocas por ciclo", "number", { id: "faBrMaxCycle", min: 1, max: 30 });
    const fBrMaxActive = makeField("Máx. rotas temporárias simultâneas", "number", { id: "faBrMaxActive", min: 1, max: 300 });
    const fBrMaxFee = makeField("Taxa máx. por troca de rota (US$)", "number", { id: "faBrMaxFee", min: 100000, step: 100000 });
    const fBrMinNet = makeField("Lucro líq. mín. após taxas ida+volta (US$)", "number", { id: "faBrMinNet", min: 0, step: 50000 });
    const fBrReserve = makeField("Reserva mín. de caixa (US$)", "number", { id: "faBrReserve", min: 0, step: 1000000 });
    bGrid.append(fBrMode.wrap, fBrMinHours.wrap, fBrMaxCycle.wrap, fBrMaxActive.wrap, fBrMaxFee.wrap, fBrMinNet.wrap, fBrReserve.wrap);
    bBox.appendChild(bGrid);

    const brActRow = el("div", "c120-actions");
    const btnSaveBr = elIcon("button", "c120-btn c120-btn-primary", "save", "Salvar Troca Temporária de Rota", true);
    btnSaveBr.type = "button";
    btnSaveBr.setAttribute("data-fa-action", "save-boost-reroute");
    const btnRestoreAllBr = elIcon("button", "c120-btn c120-btn-sm", "refresh", "Restaurar todas as rotas originais", true);
    btnRestoreAllBr.type = "button";
    const brMsg = el("span", "c120-status-msg", "");
    brActRow.append(btnSaveBr, btnRestoreAllBr, brMsg);
    bBox.appendChild(brActRow);

    const brActiveWrap = el("div");
    brActiveWrap.style.marginTop = "10px";
    bBox.appendChild(brActiveWrap);
    sec.appendChild(bBox);

    // --- 4E: Synchronized Bulk Maintenance & A-check ("Parada Geral") ---
    const mbBox = el("div", "c120-subpanel");
    mbBox.id = "maintenanceBatchPanel";
    mbBox.appendChild(el("h3", "", "4E · Manutenção & A-check em Massa (Parada Geral)"));
    mbBox.appendChild(el(
      "p",
      "c120-card-sub",
      "Evita o bug da 1ª tela do Fleet colocando todas as aeronaves elegíveis em reparo e/ou A-check ao mesmo tempo (manual sob demanda ou em ondas automáticas), com opção de Parada Geral para segurar decolagens até todas entrarem juntas."
    ));
    const mbMetaRow = el("div", "c120-train-meta");
    mbMetaRow.style.marginBottom = "10px";
    mbBox.appendChild(mbMetaRow);

    const mbWaveBanner = el("div", "c120-card-sub");
    mbWaveBanner.style.marginBottom = "10px";
    mbBox.appendChild(mbWaveBanner);

    // Manual one-click wave launcher
    const mbNowTitle = el("h4", "", "Disparo imediato (manual)");
    mbNowTitle.style.margin = "8px 0 6px";
    mbBox.appendChild(mbNowTitle);
    const mbNowGrid = el("div", "c120-form-grid");
    const fMbNowMode = makeField("O que executar agora", "select", { id: "faMbNowMode" });
    for (const [val, txt] of [
      ["both", "Reparo + A-check juntos (A-check já zera desgaste)"],
      ["repair", "Somente Reparo (desgaste)"],
      ["check", "Somente A-check"],
    ]) {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = txt;
      fMbNowMode.inp.appendChild(o);
    }
    const fMbNowScope = makeField("Quais aeronaves entram", "select", { id: "faMbNowScope" });
    for (const [val, txt] of [
      ["all", "Toda a frota (alinhar todas juntas)"],
      ["thresholds", "Apenas acima dos limites configurados (desgaste / horas)"],
    ]) {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = txt;
      fMbNowScope.inp.appendChild(o);
    }
    const fMbNowHoldMin = makeField("Tempo máx. da Parada Geral (min)", "number", { id: "faMbNowHoldMin", min: 15, max: 720, step: 15 });
    fMbNowHoldMin.inp.value = "180";
    const ckMbNowHold = makeCheckRow("faMbNowHold", "Parada Geral (segurar decolagens até todas voltarem à base)", "Permite apenas voos de retorno ao hub das aeronaves pendentes; libera tudo ao concluir");
    ckMbNowHold.inp.checked = true;
    mbNowGrid.append(fMbNowMode.wrap, fMbNowScope.wrap, fMbNowHoldMin.wrap, ckMbNowHold.lbl);
    mbBox.appendChild(mbNowGrid);

    const mbNowActRow = el("div", "c120-actions");
    const btnStartMb = elIcon("button", "c120-btn c120-btn-primary", "wrench", "Iniciar manutenção em massa agora", true);
    btnStartMb.type = "button";
    btnStartMb.setAttribute("data-fa-action", "start-maint-batch");
    const btnCancelMb = elIcon("button", "c120-btn c120-btn-sm c120-btn-danger", "x", "Cancelar onda ativa", true);
    btnCancelMb.type = "button";
    btnCancelMb.setAttribute("data-fa-action", "cancel-maint-batch");
    btnCancelMb.disabled = true;
    const mbNowMsg = el("span", "c120-status-msg", "");
    mbNowActRow.append(btnStartMb, btnCancelMb, mbNowMsg);
    mbBox.appendChild(mbNowActRow);

    // Automatic batch mode settings
    const mbAutoTitle = el("h4", "", "Modo automático em ondas/lotes");
    mbAutoTitle.style.margin = "14px 0 6px";
    mbBox.appendChild(mbAutoTitle);
    const mbAutoGrid = el("div", "c120-form-grid");
    const ckMbAutoEn = makeCheckRow("faMbAutoEn", "Ativar manutenção automática em ondas", "Agrupa as manutenções em lotes sincronizados em vez de enviar 1 por 1 ao longo do dia");
    const ckMbSuppress = makeCheckRow("faMbSuppress", "Bloquear reparos/A-checks avulsos entre ondas", "Mantém Pending em 0 fora das ondas para evitar o bug da 1ª tela do Fleet");
    const ckMbAutoHold = makeCheckRow("faMbAutoHold", "Usar Parada Geral nas ondas automáticas", "Segura novas decolagens até todas as aeronaves da onda entrarem em manutenção");
    const ckMbTg = makeCheckRow("faMbTg", "Avisar no Telegram (início e conclusão da onda)", "Envia resumo de reparos, A-checks e custo total");
    mbAutoGrid.append(ckMbAutoEn.lbl, ckMbSuppress.lbl, ckMbAutoHold.lbl, ckMbTg.lbl);

    const fMbAutoMode = makeField("Tipo na onda automática", "select", { id: "faMbAutoMode" });
    for (const [val, txt] of [
      ["both", "Reparo + A-check juntos"],
      ["repair", "Somente Reparo"],
      ["check", "Somente A-check"],
    ]) {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = txt;
      fMbAutoMode.inp.appendChild(o);
    }
    const fMbAutoScope = makeField("Escopo da onda automática", "select", { id: "faMbAutoScope" });
    for (const [val, txt] of [
      ["thresholds", "Apenas aeronaves acima dos limites (desgaste / horas)"],
      ["all", "Toda a frota junta ao disparar a onda"],
    ]) {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = txt;
      fMbAutoScope.inp.appendChild(o);
    }
    const fMbMinAc = makeField("Mín. aeronaves acima do limite p/ disparar", "number", { id: "faMbMinAc", min: 1, max: 500 });
    const fMbMaxHold = makeField("Tempo máx. da parada automática (min)", "number", { id: "faMbMaxHold", min: 15, max: 720, step: 15 });
    mbAutoGrid.append(fMbAutoMode.wrap, fMbAutoScope.wrap, fMbMinAc.wrap, fMbMaxHold.wrap);
    mbBox.appendChild(mbAutoGrid);

    const mbSaveRow = el("div", "c120-actions");
    const btnSaveMb = elIcon("button", "c120-btn c120-btn-primary", "save", "Salvar Manutenção em Massa", true);
    btnSaveMb.type = "button";
    btnSaveMb.setAttribute("data-fa-action", "save-maint-batch");
    const mbSaveMsg = el("span", "c120-status-msg", "");
    mbSaveRow.append(btnSaveMb, mbSaveMsg);
    mbBox.appendChild(mbSaveRow);

    const mbHistWrap = el("div");
    mbHistWrap.style.marginTop = "10px";
    mbBox.appendChild(mbHistWrap);
    sec.appendChild(mbBox);

    host.appendChild(sec);

    // --- Organize #purchaseView's 4 heavy sections into a clean, single-focus workspace tab bar ---
    const pcards = Array.from(host.children).filter((elNode) => elNode.classList && elNode.classList.contains("c120-pcard"));
    if (pcards.length >= 4 && !document.getElementById("purchaseSubtabs")) {
      const tabDefs = [
        { id: "policy", icon: "sliders", label: "Política & G4", card: pcards[0] },
        { id: "automation", icon: "wrench", label: "Hangar, Troca & Rotas", card: sec },
        { id: "assisted", icon: "plane", label: "Compra Assistida G3", card: pcards[1] },
        { id: "orders", icon: "clock", label: "Pedidos & Histórico", card: pcards[2] },
      ];
      const subBar = el("div", "c120-subtabs");
      subBar.id = "purchaseSubtabs";
      subBar.setAttribute("role", "tablist");
      const tabBtns = [];
      let activeTab = "policy";
      function activatePurchaseTab(id) {
        activeTab = id;
        for (const item of tabDefs) {
          if (item.card) item.card.hidden = item.id !== id;
        }
        for (const [tid, btn] of tabBtns) {
          const isAct = tid === id;
          btn.classList.toggle("is-active", isAct);
          btn.setAttribute("aria-selected", String(isAct));
        }
      }
      for (const item of tabDefs) {
        const b = elIcon("button", "c120-subtab", item.icon, item.label, true);
        b.type = "button";
        b.setAttribute("role", "tab");
        b.dataset.purchaseTab = item.id;
        b.addEventListener("click", () => activatePurchaseTab(item.id));
        tabBtns.push([item.id, b]);
        subBar.appendChild(b);
      }
      const kpiStrip = host.querySelector(".c120-grid");
      if (kpiStrip) kpiStrip.insertAdjacentElement("afterend", subBar);
      else host.prepend(subBar);
      activatePurchaseTab(activeTab);
    }

    let autoData = null;

    function fmtBoostRemaining(sec) {
      const s = Math.max(0, parseInt(sec, 10) || 0);
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      return h + "h " + String(m).padStart(2, "0") + "m";
    }

    function hydrateBoostReroute(br) {
      if (!br || typeof br !== "object") return;
      const plan = br.plan || {};
      const boost = br.last_boost || {};
      const activeSwaps = Array.isArray(br.active_swaps) ? br.active_swaps : [];

      ckBrEn.inp.checked = !!plan.enabled;
      const resolvedMode = plan.trigger_mode || (plan.only_during_4x_boost ? "boost_4x_only" : "always");
      fBrMode.inp.value = resolvedMode === "boost_4x_only" ? "boost_4x_only" : "always";
      ckBrTg.inp.checked = plan.notify_telegram !== false;
      fBrMinHours.inp.value = String(plan.min_boost_remaining_hours != null ? plan.min_boost_remaining_hours : 2);
      fBrMaxCycle.inp.value = String(plan.max_swaps_per_cycle != null ? plan.max_swaps_per_cycle : 3);
      fBrMaxActive.inp.value = String(plan.max_active_temp_routes != null ? plan.max_active_temp_routes : 30);
      fBrMaxFee.inp.value = String(plan.max_route_fee_usd != null ? plan.max_route_fee_usd : 1500000);
      fBrMinNet.inp.value = String(plan.min_net_profit_after_fees_usd != null ? plan.min_net_profit_after_fees_usd : 200000);
      fBrReserve.inp.value = String(plan.min_cash_reserve_usd != null ? plan.min_cash_reserve_usd : 50000000);

      bMetaRow.replaceChildren();
      const boostActive = !!boost.active && (boost.remaining_seconds || 0) > 0;
      bMetaRow.appendChild(el("span", "c120-badge " + (boostActive ? "c120-ok" : ""),
        boostActive ? ("Boost 4x ATIVO: " + fmtBoostRemaining(boost.remaining_seconds)) : "Boost 4x: inativo"));
      if (br.seconds_until_utc_reset != null) {
        bMetaRow.appendChild(el("span", "c120-badge",
          "Reset demanda (00:00 UTC): " + fmtBoostRemaining(br.seconds_until_utc_reset)));
      }
      bMetaRow.appendChild(el("span", "c120-badge " + (activeSwaps.length ? "c120-warning" : ""),
        "Rotas temporárias ativas: " + activeSwaps.length));
      if (br.last_run && br.last_run.state) {
        bMetaRow.appendChild(el("span", "c120-badge", "Último ciclo: " + br.last_run.state));
      }

      btnRestoreAllBr.disabled = activeSwaps.length === 0;
      brActiveWrap.replaceChildren();
      if (!activeSwaps.length) {
        brActiveWrap.appendChild(el("p", "c120-card-sub", "Nenhuma aeronave em rota temporária no momento."));
        return;
      }
      const tbl = el("table", "c120-table");
      const thead = el("thead");
      const hr = el("tr");
      for (const h of ["Aeronave", "Rota original", "Rota temporária", "Taxa", "Status", "Ação"]) {
        hr.appendChild(el("th", "", h));
      }
      thead.appendChild(hr);
      tbl.appendChild(thead);
      const tbody = el("tbody");
      for (const item of activeSwaps) {
        const tr = el("tr");
        tr.appendChild(el("td", "", (item.registration || item.aircraft_id) + (item.model ? (" · " + item.model) : "")));
        const origTxt = item.original_route_label
          || ((item.original_origin && item.original_destination && item.original_origin.code && item.original_destination.code)
            ? (item.original_origin.code + " ↔ " + item.original_destination.code)
            : (item.original_route_key || "—"));
        const tempTxt = item.temp_route_label
          || ((item.temp_origin && item.temp_destination && item.temp_origin.code && item.temp_destination.code)
            ? (item.temp_origin.code + " ↔ " + item.temp_destination.code)
            : (item.temp_route_key || "—"));
        tr.appendChild(el("td", "", origTxt));
        tr.appendChild(el("td", "", tempTxt));
        tr.appendChild(el("td", "", item.outgoing_fee_usd ? fmtCompact(item.outgoing_fee_usd) : "—"));
        tr.appendChild(el("td", "", String(item.status || "ativa").replace(/_/g, " ")));
        const tdAct = el("td");
        const bOne = el("button", "c120-btn c120-btn-sm", item.restore_requested ? "Agendada" : "Restaurar");
        bOne.type = "button";
        bOne.disabled = !!item.restore_requested;
        bOne.addEventListener("click", async () => {
          bOne.disabled = true;
          try {
            const res = await postJson("/api/fleet/boost-reroute/restore", { aircraft_id: String(item.aircraft_id) });
            hydrateBoostReroute(res.boost_reroute);
            brMsg.className = "c120-status-msg ok";
            brMsg.textContent = res.message || "Restauração agendada.";
          } catch (err) {
            brMsg.className = "c120-status-msg err";
            brMsg.textContent = "Erro ao agendar restauração: " + err.message;
            bOne.disabled = false;
          }
        });
        tdAct.appendChild(bOne);
        tr.appendChild(tdAct);
        tbody.appendChild(tr);
      }
      tbl.appendChild(tbody);
      brActiveWrap.appendChild(tbl);
    }

    function hydrate(data) {
      autoData = data;
      const ro = data.route_options || {};
      ckStopover.inp.checked = !!ro.route_stopover;
      ckOptPricing.inp.checked = !!ro.optimal_ticket_pricing;
      ckAutoReprice.inp.checked = !!ro.auto_reprice_routes;
      ckSkipUnprof.inp.checked = !!ro.skip_unprofitable_departures;
      fMinDispatchProfit.inp.value = String(ro.min_dispatch_profit_usd != null ? ro.min_dispatch_profit_usd : 0);

      subA.replaceChildren();
      const repCount = (data.reprice_state && data.reprice_state.adjusted_count) || 0;
      const prof = data.dispatch_profitability || {};
      subA.appendChild(el("span", "c120-badge", "Reajustes de tarifa aplicados: " + repCount));
      if (prof.checked_count != null) {
        subA.appendChild(el("span", "c120-badge " + (prof.blocked_count > 0 ? "c120-warning" : "c120-ok"),
          "Último despacho: " + (prof.approved_count || 0) + " lucrativas · " + (prof.blocked_count || 0) + " retidas"));
      }
      subA.appendChild(el("span", "c120-badge", "Hangares comprados (24h): " + (data.hangar_buys_24h || 0)));
      subA.appendChild(el("span", "c120-badge", "Trocas de modelo (24h): " + (data.model_swaps_24h || 0)));

      const plan = data.plan || {};
      const hb = plan.hangar_buy || {};
      const ms = plan.model_swap || {};

      const obs = data.hangar_observation || {};
      const quotes = obs.quotes || {};
      const q1 = quotes["1"] && quotes["1"].cost ? fmtUsd(quotes["1"].cost) : "—";
      const q10 = quotes["10"] && quotes["10"].cost ? fmtUsd(quotes["10"].cost) : "—";
      const freeTxt = obs.free != null ? (obs.occupied + "/" + obs.capacity + " (" + obs.free + " livres)") : "Aguardando leitura";
      const lastHb = data.last_hangar_status ? (" · Último status: " + (data.last_hangar_status.reason || data.last_hangar_status.state)) : "";
      hQuoteLine.textContent = "Hangar PAX: " + freeTxt + " · +1 vaga: " + q1 + " · +10 vagas: " + q10 + lastHb;

      ckHbEn.inp.checked = !!hb.enabled;
      ckHbFull.inp.checked = hb.only_when_full !== false;
      ckHbTg.inp.checked = hb.notify_telegram !== false;
      fHbAmount.inp.value = String(hb.amount || 1);
      fHbMaxPrice.inp.value = String(hb.max_price_usd != null ? hb.max_price_usd : 250000000);
      fHbReserve.inp.value = String(hb.min_cash_reserve_usd != null ? hb.min_cash_reserve_usd : 50000000);
      fHbMax24h.inp.value = String(hb.max_buys_per_24h || 1);

      ckMsEn.inp.checked = !!ms.enabled;
      ckMsFull.inp.checked = ms.only_when_hangar_full !== false;
      ckMsTg.inp.checked = ms.notify_telegram !== false;
      fMsBuy.inp.value = ms.buy_model || "A380-800";
      fMsMinCash.inp.value = String(ms.min_cash_before_sell_usd != null ? ms.min_cash_before_sell_usd : 225000000);
      fMsMinPct.inp.value = String(ms.min_market_pct != null ? ms.min_market_pct : 70);
      fMsMax24h.inp.value = String(ms.max_swaps_per_24h || 2);

      const models = Array.isArray(data.fleet_models) ? data.fleet_models : [];
      const curSell = ms.sell_model || "";
      fMsSell.inp.replaceChildren();
      const blankOpt = document.createElement("option");
      blankOpt.value = "";
      blankOpt.textContent = "— Selecione um modelo da frota —";
      fMsSell.inp.appendChild(blankOpt);
      const seen = new Set();
      for (const m of models) {
        const opt = document.createElement("option");
        opt.value = m.model;
        const mTxt = m.avg_margin_24h_usd != null ? (" · média " + fmtCompact(m.avg_margin_24h_usd) + "/dia") : "";
        opt.textContent = m.model + " (" + m.count + " un." + mTxt + ")";
        fMsSell.inp.appendChild(opt);
        seen.add(m.model);
      }
      if (curSell && !seen.has(curSell)) {
        const extra = document.createElement("option");
        extra.value = curSell;
        extra.textContent = curSell + " (configurado)";
        fMsSell.inp.appendChild(extra);
      }
      fMsSell.inp.value = curSell;

      histBox.replaceChildren();
      const swaps = data.swap_history || [];
      const hbuys = data.hangar_history || [];
      if (swaps.length || hbuys.length) {
        const p = el("p", "c120-card-sub",
          "Histórico recente — Trocas de modelo: " + swaps.length + " · Expansões de hangar: " + hbuys.length);
        histBox.appendChild(p);
      }
    }

    function hydrateMaintenanceBatch(mb) {
      if (!mb) return;
      const plan = mb.plan || {};
      const wave = mb.active_wave || null;
      const fs = mb.fleet_summary || {};
      const hist = Array.isArray(mb.history) ? mb.history : [];

      ckMbAutoEn.inp.checked = !!plan.auto_wave_enabled;
      ckMbSuppress.inp.checked = plan.suppress_scattered !== false;
      ckMbAutoHold.inp.checked = plan.auto_wave_hold_departures !== false;
      ckMbTg.inp.checked = plan.notify_telegram !== false;
      fMbAutoMode.inp.value = plan.auto_wave_mode || "both";
      fMbAutoScope.inp.value = plan.auto_wave_scope || "thresholds";
      fMbMinAc.inp.value = String(plan.auto_wave_min_aircraft != null ? plan.auto_wave_min_aircraft : 10);
      fMbMaxHold.inp.value = String(plan.auto_wave_max_hold_minutes != null ? plan.auto_wave_max_hold_minutes : 180);
      if (!fMbNowHoldMin.inp.value) fMbNowHoldMin.inp.value = fMbMaxHold.inp.value;

      mbMetaRow.replaceChildren();
      if (wave) {
        mbMetaRow.appendChild(el(
          "span",
          "c120-badge " + (wave.hold_departures ? "c120-blocked" : "c120-warning"),
          wave.hold_departures ? "PARADA GERAL ATIVA" : "ONDA EM ANDAMENTO"
        ));
        mbMetaRow.appendChild(el(
          "span",
          "c120-badge c120-ok",
          "Programadas: " + (wave.repaired_count || 0) + " reparo(s) · " + (wave.checked_count || 0) + " A-check(s)"
        ));
        mbMetaRow.appendChild(el(
          "span",
          "c120-badge",
          "Fora da base aguardando: " + ((wave.pending_away_ids && wave.pending_away_ids.length) || 0)
        ));
        if (wave.total_cost_usd > 0) {
          mbMetaRow.appendChild(el("span", "c120-badge", "Custo da onda: " + fmtUsd(wave.total_cost_usd)));
        }
      } else {
        mbMetaRow.appendChild(el(
          "span",
          "c120-badge " + (plan.auto_wave_enabled ? "c120-ok" : ""),
          plan.auto_wave_enabled ? "Ondas automáticas: ATIVAS (≥ " + (plan.auto_wave_min_aircraft || 10) + " aviões)" : "Ondas automáticas: desligadas"
        ));
      }
      if (fs.cached) {
        mbMetaRow.appendChild(el(
          "span",
          "c120-badge",
          "Frota: " + fs.fleet_total + " (" + fs.at_base + " na base · " + fs.away_from_base + " fora)"
        ));
        mbMetaRow.appendChild(el(
          "span",
          "c120-badge " + ((fs.above_repair_threshold + fs.below_check_threshold) > 0 ? "c120-warning" : "c120-ok"),
          "Acima do limite: " + fs.above_repair_threshold + " desgaste ≥" + fs.repair_wear_pct + "% · " + fs.below_check_threshold + " A-check ≤" + fs.check_hours_min + "h"
        ));
      }

      btnStartMb.disabled = !!wave;
      btnCancelMb.disabled = !wave;
      mbWaveBanner.textContent = wave
        ? (wave.summary || "Onda de manutenção em andamento.")
        : "Nenhuma onda de manutenção ativa no momento.";

      mbHistWrap.replaceChildren();
      if (hist.length) {
        const tbl = el("table", "c120-table");
        const thead = el("thead");
        const hr = el("tr");
        for (const h of ["Status", "Origem", "Tipo", "Reparos / A-checks", "Custo", "Resumo"]) {
          hr.appendChild(el("th", "", h));
        }
        thead.appendChild(hr);
        tbl.appendChild(thead);
        const tbody = el("tbody");
        for (const item of hist.slice(0, 6)) {
          const tr = el("tr");
          const okSt = item.status === "completed";
          const stTd = el("td");
          stTd.appendChild(el("span", "c120-badge " + (okSt ? "c120-ok" : "c120-blocked"), okSt ? "CONCLUÍDA" : "CANCELADA"));
          tr.appendChild(stTd);
          tr.appendChild(el("td", "", item.source === "auto" ? "Automática" : "Manual"));
          tr.appendChild(el("td", "", (item.mode || "both") + " (" + (item.scope === "all" ? "toda frota" : "limites") + ")"));
          tr.appendChild(el("td", "", (item.repaired_count || 0) + "R / " + (item.checked_count || 0) + "A"));
          tr.appendChild(el("td", "", fmtUsd(item.total_cost_usd || 0)));
          tr.appendChild(el("td", "", item.summary || "—"));
          tbody.appendChild(tr);
        }
        tbl.appendChild(tbody);
        mbHistWrap.appendChild(tbl);
      }
    }

    async function loadAuto() {
      btnReload.disabled = true;
      try {
        const [data, brData, mbData] = await Promise.all([
          fetchJson("/api/fleet/automation"),
          fetchJson("/api/fleet/boost-reroute").catch(() => null),
          fetchJson("/api/fleet/maintenance-batch").catch(() => null),
        ]);
        hydrate(data);
        if (brData) hydrateBoostReroute(brData);
        if (mbData) hydrateMaintenanceBatch(mbData);
      } catch (err) {
        autoMsg.className = "c120-status-msg err";
        autoMsg.textContent = "Falha ao carregar automações de frota: " + err.message;
      } finally {
        btnReload.disabled = false;
      }
    }

    btnSaveRouteOpts.addEventListener("click", async () => {
      btnSaveRouteOpts.disabled = true;
      routeOptsMsg.className = "c120-status-msg";
      routeOptsMsg.textContent = "Salvando opções de rota e tarifas…";
      try {
        await postJson("/api/settings", {
          options: {
            route_stopover: !!ckStopover.inp.checked,
            optimal_ticket_pricing: !!ckOptPricing.inp.checked,
            auto_reprice_routes: !!ckAutoReprice.inp.checked,
            skip_unprofitable_departures: !!ckSkipUnprof.inp.checked,
          },
          settings: {
            min_dispatch_profit_usd: Math.max(0, parseInt(fMinDispatchProfit.inp.value, 10) || 0),
          },
        });
        routeOptsMsg.className = "c120-status-msg ok";
        routeOptsMsg.textContent = "Opções de rota, tarifas e filtro de demanda salvas!";
      } catch (err) {
        routeOptsMsg.className = "c120-status-msg err";
        routeOptsMsg.textContent = "Erro ao salvar: " + err.message;
      } finally {
        btnSaveRouteOpts.disabled = false;
      }
    });

    btnSaveAuto.addEventListener("click", async () => {
      btnSaveAuto.disabled = true;
      autoMsg.className = "c120-status-msg";
      autoMsg.textContent = "Salvando hangar automático e troca de modelo…";
      try {
        const payload = {
          hangar_buy: {
            enabled: !!ckHbEn.inp.checked,
            only_when_full: !!ckHbFull.inp.checked,
            amount: parseInt(fHbAmount.inp.value, 10) || 1,
            max_price_usd: Math.max(0, parseInt(fHbMaxPrice.inp.value, 10) || 0),
            min_cash_reserve_usd: Math.max(0, parseInt(fHbReserve.inp.value, 10) || 0),
            max_buys_per_24h: Math.max(1, parseInt(fHbMax24h.inp.value, 10) || 1),
            notify_telegram: !!ckHbTg.inp.checked,
          },
          model_swap: {
            enabled: !!ckMsEn.inp.checked,
            sell_model: (fMsSell.inp.value || "").trim(),
            buy_model: (fMsBuy.inp.value || "A380-800").trim(),
            min_cash_before_sell_usd: Math.max(0, parseInt(fMsMinCash.inp.value, 10) || 0),
            min_market_pct: Math.max(0, Math.min(95, parseInt(fMsMinPct.inp.value, 10) || 0)),
            only_when_hangar_full: !!ckMsFull.inp.checked,
            max_swaps_per_24h: Math.max(1, parseInt(fMsMax24h.inp.value, 10) || 1),
            notify_telegram: !!ckMsTg.inp.checked,
          },
        };
        const res = await postJson("/api/fleet/automation", payload);
        hydrate(res.automation);
        autoMsg.className = "c120-status-msg ok";
        autoMsg.textContent = res.message || "Configurações salvas!";
      } catch (err) {
        autoMsg.className = "c120-status-msg err";
        autoMsg.textContent = "Erro ao salvar: " + err.message;
      } finally {
        btnSaveAuto.disabled = false;
      }
    });

    btnSaveBr.addEventListener("click", async () => {
      btnSaveBr.disabled = true;
      brMsg.className = "c120-status-msg";
      brMsg.textContent = "Salvando configuração de troca temporária (boost 4x)…";
      try {
        const modeVal = fBrMode.inp.value === "boost_4x_only" ? "boost_4x_only" : "always";
        const payload = {
          enabled: !!ckBrEn.inp.checked,
          trigger_mode: modeVal,
          only_during_4x_boost: modeVal === "boost_4x_only",
          notify_telegram: !!ckBrTg.inp.checked,
          min_boost_remaining_hours: Math.max(0.5, parseFloat(fBrMinHours.inp.value) || 2),
          max_swaps_per_cycle: Math.max(1, parseInt(fBrMaxCycle.inp.value, 10) || 3),
          max_active_temp_routes: Math.max(1, parseInt(fBrMaxActive.inp.value, 10) || 30),
          max_route_fee_usd: Math.max(100000, parseInt(fBrMaxFee.inp.value, 10) || 1500000),
          min_net_profit_after_fees_usd: Math.max(0, parseInt(fBrMinNet.inp.value, 10) || 0),
          min_cash_reserve_usd: Math.max(0, parseInt(fBrReserve.inp.value, 10) || 0),
        };
        const res = await postJson("/api/fleet/boost-reroute", payload);
        hydrateBoostReroute(res.boost_reroute);
        brMsg.className = "c120-status-msg ok";
        brMsg.textContent = res.message || "Configuração salva!";
      } catch (err) {
        brMsg.className = "c120-status-msg err";
        brMsg.textContent = "Erro ao salvar: " + err.message;
      } finally {
        btnSaveBr.disabled = false;
      }
    });

    btnRestoreAllBr.addEventListener("click", async () => {
      btnRestoreAllBr.disabled = true;
      try {
        const res = await postJson("/api/fleet/boost-reroute/restore", {});
        hydrateBoostReroute(res.boost_reroute);
        brMsg.className = "c120-status-msg ok";
        brMsg.textContent = res.message || "Restauração agendada.";
      } catch (err) {
        brMsg.className = "c120-status-msg err";
        brMsg.textContent = "Erro ao restaurar: " + err.message;
      }
    });

    btnStartMb.addEventListener("click", async () => {
      btnStartMb.disabled = true;
      mbNowMsg.className = "c120-status-msg";
      mbNowMsg.textContent = "Iniciando onda de manutenção em massa…";
      try {
        const payload = {
          mode: fMbNowMode.inp.value || "both",
          scope: fMbNowScope.inp.value || "all",
          hold_departures: !!ckMbNowHold.inp.checked,
          max_hold_minutes: Math.max(15, parseInt(fMbNowHoldMin.inp.value, 10) || 180),
        };
        const res = await postJson("/api/fleet/maintenance-batch/start", payload);
        hydrateMaintenanceBatch(res.maintenance_batch);
        mbNowMsg.className = "c120-status-msg ok";
        mbNowMsg.textContent = res.message || "Onda iniciada!";
      } catch (err) {
        btnStartMb.disabled = false;
        mbNowMsg.className = "c120-status-msg err";
        mbNowMsg.textContent = "Erro ao iniciar onda: " + err.message;
      }
    });

    btnCancelMb.addEventListener("click", async () => {
      btnCancelMb.disabled = true;
      mbNowMsg.className = "c120-status-msg";
      mbNowMsg.textContent = "Cancelando onda ativa…";
      try {
        const res = await postJson("/api/fleet/maintenance-batch/cancel", {});
        hydrateMaintenanceBatch(res.maintenance_batch);
        mbNowMsg.className = "c120-status-msg ok";
        mbNowMsg.textContent = res.message || "Onda cancelada.";
      } catch (err) {
        mbNowMsg.className = "c120-status-msg err";
        mbNowMsg.textContent = "Erro ao cancelar: " + err.message;
      }
    });

    btnSaveMb.addEventListener("click", async () => {
      btnSaveMb.disabled = true;
      mbSaveMsg.className = "c120-status-msg";
      mbSaveMsg.textContent = "Salvando configuração de manutenção em massa…";
      try {
        const payload = {
          auto_wave_enabled: !!ckMbAutoEn.inp.checked,
          suppress_scattered: !!ckMbSuppress.inp.checked,
          auto_wave_hold_departures: !!ckMbAutoHold.inp.checked,
          notify_telegram: !!ckMbTg.inp.checked,
          auto_wave_mode: fMbAutoMode.inp.value || "both",
          auto_wave_scope: fMbAutoScope.inp.value || "thresholds",
          auto_wave_min_aircraft: Math.max(1, parseInt(fMbMinAc.inp.value, 10) || 10),
          auto_wave_max_hold_minutes: Math.max(15, parseInt(fMbMaxHold.inp.value, 10) || 180),
        };
        const res = await postJson("/api/fleet/maintenance-batch", payload);
        hydrateMaintenanceBatch(res.maintenance_batch);
        mbSaveMsg.className = "c120-status-msg ok";
        mbSaveMsg.textContent = res.message || "Configurações salvas!";
      } catch (err) {
        mbSaveMsg.className = "c120-status-msg err";
        mbSaveMsg.textContent = "Erro ao salvar: " + err.message;
      } finally {
        btnSaveMb.disabled = false;
      }
    });

    btnReload.addEventListener("click", loadAuto);

    const obs = new MutationObserver(() => {
      if (!purchaseView.hidden && !autoData) loadAuto();
    });
    obs.observe(purchaseView, { attributes: true, attributeFilter: ["hidden"] });
    if (!purchaseView.hidden) loadAuto();
  }

  function boot() {
    for (const fn of [
      initAvionicsShell,
      enhanceSettingsView,
      organizeHubsView,
      mountExternalHubRanking,
      mountPurchaseView,
      mountFleetAutomationSection,
      mountTrainingView,
    ]) {
      try {
        fn();
      } catch (err) {
        if (typeof console !== "undefined" && console.error) {
          console.error("Cockpit 120% init error in " + fn.name + ":", err);
        }
      }
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
