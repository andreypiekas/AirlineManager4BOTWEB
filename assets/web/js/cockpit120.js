/* AM/04 Cockpit 120%, Organized Parameters & Intuitive Aircraft Purchase Control */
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
        title: "⛽ Combustível & CO₂",
        sub: "Preços-alvo e limites por compra",
        keys: ["fuel_price_good", "co2_price_good", "fuel_quantity_buy", "co2_quantity_buy", "market_max_spend_pct"],
      },
      {
        title: "📊 Estoque & Compra Inteligente",
        sub: "Histórico de preços e reserva de tanques",
        keys: ["smart_buy", "min_stock_pct", "stock_days", "buy_percentile", "excellent_percentile", "history_days"],
      },
      {
        title: "⏱️ Ritmo dos Ciclos",
        sub: "Intervalo entre verificações do bot",
        wide: true,
        keys: ["cycle_min_minutes", "cycle_max_minutes"],
      },
    ],
    Frota: [
      {
        title: "🔧 Manutenção & Oficina",
        sub: "Reparos, A-checks, assentos e melhorias",
        keys: ["auto_repair", "auto_check", "repair_wear_pct", "check_hours_min", "auto_seats", "auto_mods", "seats_max_payback"],
      },
      {
        title: "🛫 Rotas, Duplicidades & Tarifas",
        sub: "Criação automática, preços e controle de rotas repetidas",
        keys: [
          "auto_route", "optimal_ticket_pricing", "analyze_duplicate_routes",
          "allow_duplicate_routes", "reroute_duplicates", "route_max_distance",
          "route_max_distance_big", "route_min_runway", "route_min_profit_gain_pct",
        ],
      },
      {
        title: "🏢 Hangar & Caixa Operacional",
        sub: "Vagas livres, reserva mínima e ritmo por ciclo",
        wide: true,
        keys: ["auto_hangar", "hangar_min_free", "cash_reserve", "fleet_actions_per_cycle"],
      },
    ],
    Aeronaves: [
      {
        title: "⚙️ Motorização & Catálogo",
        sub: "Preferência de motor e pesquisa somente leitura de variantes",
        wide: true,
        keys: ["engine_strategy", "engine_name", "collect_engine_catalog", "engine_models_per_cycle"],
      },
    ],
    Opções: [
      {
        title: "🛫 Decolagens & Proteção de Rotas",
        sub: "Controle de despacho e bloqueio de duplicidades",
        keys: ["auto_depart", "block_duplicate_departures", "selective_depart"],
      },
      {
        title: "⛽ Abastecimento, Marketing & Tarefas",
        sub: "Compras operacionais e campanhas de reputação",
        keys: [
          "autobuy_fuel", "autobuy_co2", "auto_marketing", "marketing_eco",
          "marketing_sync_waves", "marketing_campaign", "marketing_hours", "auto_checklist",
        ],
      },
      {
        title: "🖥️ Sistema, Navegador & Simulação",
        sub: "Execução, sessão do Chrome e sincronização de saldo",
        wide: true,
        keys: ["dry_run", "start_on_launch", "keep_session", "headless", "auto_restart", "cash_sync_seconds"],
      },
    ],
    Telegram: [
      {
        title: "🔔 Controle Geral & Resumo",
        sub: "Chave principal, erros, status e resumo diário",
        keys: ["telegram", "telegram_errors", "telegram_status", "telegram_daily", "summary_hour"],
      },
      {
        title: "🛒 Compras & Investimentos",
        sub: "Aeronaves compradas, hangar e relatórios de expansão",
        highlightKeys: ["telegram_aircraft"],
        keys: [
          "telegram_aircraft", "telegram_hangar", "telegram_expansion",
          "telegram_investment_daily", "telegram_investment_events",
        ],
      },
      {
        title: "🛫 Operação Diária",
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
      searchInput.placeholder = "🔍 Filtrar parâmetros nesta aba (ex.: combustível, hangar, telegram)...";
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
      const quickSave = el("button", "c120-btn c120-btn-primary c120-quick-save", "💾 Salvar agora");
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
        left.appendChild(el("strong", "", "🏛️ Fluxo Legado & Opções Experimentais"));
        left.appendChild(el("span", "",
          "Mantido apenas por compatibilidade. Para configurar e comprar aeronaves no modo atual (G3), use 06/ Compra de Aeronaves."));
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
        h1Wrap.appendChild(el("h3", "", "⚠️ Compra Legada de Aeronaves"));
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
        h2Wrap.appendChild(el("h3", "", "🎯 Modelos & Preço do Modo Legado"));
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
        h3Wrap.appendChild(el("h3", "", "🧪 Opções Experimentais"));
        h3Wrap.appendChild(el("span", "c120-param-sub", "Recursos experimentais isolados da operação principal"));
        h3.appendChild(h3Wrap);
        cardExp.appendChild(h3);
        const expRow = makeSwitchRow(findSwitch("experimental_id_batch_depart"));
        if (expRow) cardExp.appendChild(expRow);

        grid.appendChild(cardBuy);
        grid.appendChild(cardModels);
        grid.appendChild(cardExp);

        const footer = el("div", "c120-param-footer");
        const saveLegacyBtn = el("button", "c120-btn c120-btn-primary", "💾 Salvar valores legados");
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
        left.appendChild(el("strong", "", "🔐 Conta do Jogo & Bot do Telegram (Preenchimento Seguro)"));
        left.appendChild(el("span", "",
          "Senhas e tokens são gravados localmente em secrets.ini (permissão privada 0600), nunca aparecem em texto puro após salvos e nunca vão para os logs."));
        callout.appendChild(left);
        grid.appendChild(callout);

        // --- Card 1: Game Login (AM4) ---
        const loginCard = el("section", "c120-param-card");
        const lHead = el("div", "c120-param-head");
        const lHeadLeft = el("div");
        lHeadLeft.appendChild(el("h3", "", "✈️ Conta do Jogo (AM4)"));
        lHeadLeft.appendChild(el("span", "c120-param-sub", "E-mail e senha usados pelo navegador do bot"));
        const lBadge = el("span", "c120-badge " + (st.login.has_username && st.login.has_password ? "c120-ok" : "c120-warning"),
          st.login.has_username && st.login.has_password ? "Configurada ✓" : "Incompleta");
        lHead.appendChild(lHeadLeft);
        lHead.appendChild(lBadge);
        loginCard.appendChild(lHead);

        const lCurrent = el("p", "c120-card-sub",
          st.login.has_username
            ? ("Atual: " + st.login.username_masked + " · Senha: " + (st.login.has_password ? "salva ✓ (oculta)" : "não definida"))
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
        const pwdEye = el("button", "c120-btn c120-btn-sm", "👁");
        pwdEye.type = "button";
        pwdEye.title = "Mostrar/ocultar senha enquanto digita";
        pwdEye.addEventListener("click", () => {
          const showing = pwdInp.type === "text";
          pwdInp.type = showing ? "password" : "text";
          pwdEye.textContent = showing ? "👁" : "🙈";
        });
        pwdWrap.appendChild(pwdInp);
        pwdWrap.appendChild(pwdEye);
        pwdBox.appendChild(pwdLab);
        pwdBox.appendChild(pwdWrap);
        pwdBox.appendChild(el("small", "", "A senha é apagada do campo imediatamente após salvar."));
        lGrid.appendChild(pwdBox);
        lForm.appendChild(lGrid);

        const lActions = el("div", "c120-actions");
        const btnSaveLogin = el("button", "c120-btn c120-btn-primary", "💾 Salvar conta do jogo");
        btnSaveLogin.type = "submit";
        const btnClearLogin = el("button", "c120-btn c120-btn-danger", "🗑️ Esquecer login");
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
            pwdEye.textContent = "👁";
            userInp.value = "";
            const nextSt = (res && res.status && res.status.login) || {};
            lBadge.className = "c120-badge " + (nextSt.has_username && nextSt.has_password ? "c120-ok" : "c120-warning");
            lBadge.textContent = nextSt.has_username && nextSt.has_password ? "Configurada ✓" : "Incompleta";
            lCurrent.textContent = nextSt.has_username
              ? ("Atual: " + nextSt.username_masked + " · Senha: salva ✓ (oculta)")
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
        tHeadLeft.appendChild(el("h3", "", "📨 Bot do Telegram & Chat ID"));
        tHeadLeft.appendChild(el("span", "c120-param-sub", "Configure o bot e descubra o Chat ID direto por aqui"));
        const tBadge = el("span", "c120-badge " + (st.telegram.enabled ? "c120-ok" : "c120-warning"),
          st.telegram.enabled ? "Conectado ✓" : "Pendente");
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
        const tokEye = el("button", "c120-btn c120-btn-sm", "👁");
        tokEye.type = "button";
        tokEye.title = "Mostrar/ocultar token enquanto cola";
        tokEye.addEventListener("click", () => {
          const showing = tokInp.type === "text";
          tokInp.type = showing ? "password" : "text";
          tokEye.textContent = showing ? "👁" : "🙈";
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
        discoverBox.appendChild(el("strong", "", "🔍 Não sabe o Chat ID? Descubra pelo próprio bot:"));
        discoverBox.appendChild(el("p", "c120-card-sub",
          "1) Cole o Bot Token acima (ou use o já salvo). 2) Abra o Telegram e envie /start ou «oi» para o seu bot. 3) Clique no botão abaixo."));
        const btnDetect = el("button", "c120-btn", "🔍 Detectar Chat ID pelo bot");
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
        const btnSaveTg = el("button", "c120-btn c120-btn-primary", "💾 Salvar Telegram");
        btnSaveTg.type = "button";
        const btnTestTg = el("button", "c120-btn", "📨 Enviar teste");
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
            tokEye.textContent = "👁";
            const nextTg = (res && res.status && res.status.telegram) || {};
            tBadge.className = "c120-badge " + (nextTg.enabled ? "c120-ok" : "c120-warning");
            tBadge.textContent = nextTg.enabled ? "Conectado ✓" : "Pendente";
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
        const accBtn = el("button", "", "🔐 Conta & Acesso");
        accBtn.type = "button";
        accBtn.id = "c120AccountTabBtn";
        accBtn.setAttribute("role", "tab");
        accBtn.setAttribute("aria-selected", "false");
        accBtn.addEventListener("click", () => { renderAccountTab(); });
        tabsBar.appendChild(accBtn);
      }
      if (!document.getElementById("c120LegacyTabBtn")) {
        const btn = el("button", "", "🏛️ Legado");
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
          left.appendChild(el("strong", "", "🛒 Nova Compra de Aeronaves (Assistida G3 / Política)"));
          left.appendChild(el("span", "",
            "Configure teto de gasto, modelo, aviso no Telegram e compre passo a passo em um só lugar. Opções da compra antiga foram movidas para a aba 🏛️ Legado."));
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
          titleWrap.appendChild(el("h3", "", def.title));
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
      ["analyze", "🔍 Somente Analisar", "Apenas estuda rotas e calcula lucros. Nenhuma compra é executada."],
      ["approval", "🛡️ Aprovação Assistida (G3)", "Recomendado: você valida a rota e o preço real no jogo e confirma cada compra."],
      ["autonomous", "🤖 Autônomo (Dentro dos Limites)", "Prepara a política para compras automáticas respeitando os tetos abaixo."],
    ];
    const modeBtns = new Map();
    function setModeUI(mode) {
      selectedMode = mode;
      for (const [m, b] of modeBtns.entries()) b.classList.toggle("is-selected", m === mode);
    }
    for (const [key, title, desc] of modeDefs) {
      const btn = el("button", "c120-mode-card");
      btn.type = "button";
      btn.appendChild(el("strong", "", title));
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
    const tTelegram = makeToggle("pOptTelegramAircraft", "📨 Avisar no Telegram ao comprar", "Envia modelo, matrícula, rota e custo");
    cfgCard.appendChild(togglesGrid);

    const legacyAlert = el("div", "c120-param-callout");
    legacyAlert.hidden = true;
    legacyAlert.style.marginBottom = "12px";
    const legacyAlertText = el("div");
    legacyAlertText.appendChild(el("strong", "", "⚠️ Compra legada automática está ATIVADA"));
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
    const btnSaveCfg = el("button", "c120-btn c120-btn-primary", "💾 Salvar configuração de compra");
    btnSaveCfg.type = "button";
    const btnStopAll = el("button", "c120-btn c120-btn-danger", "🛑 Suspender todas as compras");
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
    const btnValidateQuote = el("button", "c120-btn c120-btn-primary", "🔍 Validar Rota & Cotar Preço Real no Jogo");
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
    const btnBuyNow = el("button", "c120-btn c120-btn-primary", "🛒 Comprar 1 Aeronave Agora (G3)");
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
      c3.appendChild(el("div", "c120-card-sub",
        "Teto: " + fmtCompact(pol.max_single_investment) + " · Máx. " + (pol.max_acquisitions_per_day ?? "—") + "/24h"));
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
        const cls = st === "CONFIRMED" ? "c120-ok" : (ord.isolated_checkout_debit ? "c120-warning" : "c120-blocked");
        const stLabel = st === "CONFIRMED" ? "CONFIRMADO" : (ord.isolated_checkout_debit ? "EM ENTREGA" : st);
        tdState.appendChild(el("span", "c120-badge " + cls, stLabel));
        line.appendChild(tdState);
        line.appendChild(el("td", "", ord.model_name || "—"));
        line.appendChild(el("td", "", ord.registration || "—"));
        line.appendChild(el("td", "", (ord.origin_code || "—") + " → " + (ord.destination_code || "—")));
        const cab = ord.configuration_yjf || {};
        line.appendChild(el("td", "", (cab.y ?? 0) + "Y/" + (cab.j ?? 0) + "J/" + (cab.f ?? 0) + "F"));
        line.appendChild(el("td", "", fmtUsd(ord.checkout_cost)));
        line.appendChild(el("td", "", ord.isolated_checkout_debit ? "Confirmado ✓" : "Pendente"));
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
        quoteBox.appendChild(el("strong", "", "✅ Conferência Oficial do Jogo Aprovada (Somente Leitura)"));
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
        quoteBox.textContent = "❌ Não foi possível validar agora: " + err.message + " (se o worker estiver ocupado em um ciclo, aguarde alguns segundos e tente novamente).";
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
        const ok = res.state === "CONFIRMED" || res.state === "SUBMITTED" || res.isolated_checkout_debit === true;
        buyResultMsg.className = "c120-status-msg " + (ok ? "ok" : "err");
        if (ok) {
          buyResultMsg.textContent = "✅ Encomenda enviada! Estado: " + res.state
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

    const cockpitHost = el("div");
    cockpitHost.id = "cockpit120Section";
    const secCockpit = registerSection(
      "cockpit120", "⚡ Cockpit 120%",
      "Cockpit 120% · Prontidão G0→G3, Triagem Top Rotas & Lucro",
      "Dados reais e triagem rápida", true, [cockpitHost]
    );
    const secBases = registerSection(
      "bases", "🏢 Bases",
      "Bases Adquiridas (Operação nas Rotas & Base Permanente)",
      "Ocultar/mostrar lista de hubs", false,
      [hubsSearchControls, hubsCoverage, hubsCount, hubsGrid]
    );
    const secDemand = registerSection(
      "demand", "🔍 Demanda",
      "Varredura Nativa de Demanda & Pesquisa Histórica",
      "Coleta 117k pares e histórico 2020", false,
      [nativeDemand, historicalRoutes]
    );
    const secPolicy = registerSection(
      "policy", "⚙️ Política",
      "Controle de Autonomia & Métricas (Modo Completo)",
      "Limites avançados e pesos", false,
      [policyCard, metricsCard]
    );
    const secPlanner = registerSection(
      "planner", "✈️ Planejador G0",
      "Próxima Aeronave por Base & Planejador Auditado",
      "Prévia auditada e fila de pesquisa", false,
      [recommendationsCard]
    );
    const secExpansion = registerSection(
      "expansion", "🌍 Novos Hubs",
      "Novos Hubs & Expansão Externa",
      "Candidatos externos e custos", false,
      [expansionCard]
    );
    const secDiag = registerSection(
      "diagnostics", "🛠️ Diagnósticos",
      "Base a Confirmar & Diagnósticos do Jogo",
      "Fontes DOM e histórico de voos", false,
      [unconfirmedCard, sourceProbe, historyProbe]
    );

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
    const btnBuyMenu = el("button", "c120-btn c120-btn-primary", "🛒 Comprar / Configurar Aeronave");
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

  function boot() {
    for (const fn of [enhanceSettingsView, organizeHubsView, mountPurchaseView]) {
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
