# DOING — Registro de Alterações

## 2026-12-03 — Execução bem-sucedida do Piloto G3 (1 A380-800 assistido: `PP-282`, Dubai → Kunming)

- **Ponte de execução assistida G3 implementada e testada (77 passed, Ruff limpo):**
  - `src/owned_delivery_coverage.py`: adicionada leitura somente leitura `read_order_hub_options()` dos IDs e rótulos reais de `#hubSelection`.
  - `src/assisted_aircraft_order.py`: adicionados `AssistedOrderRequest` e `execute_assisted_g3_on_worker()` com `read_readiness` ligado ao `MaintenanceLedger`, verificação de vaga, companhia, preflight completo, `InvestmentJournal` idempotente e registro automático em `PostDeliveryRoutingStore`.
  - `src/bot.py` e `src/web.py`: endpoints administrativos autenticados `POST /api/admin/delivery-hub-options` e `POST /api/admin/assisted-aircraft-order` na fila única do worker Selenium.
- **Implantação e execução autorizada do Piloto G3 no Raspberry Pi (`airlinemanager4botweb:melhorias120-g3b-arm64`):**
  - Política de ensaio configurada em `mode=approval`, `auto_buy_aircraft=off`, `auto_buy_hub=off`, teto `US$ 230.000.000` e `max_acquisitions_per_day=1`.
  - Revalidação ao vivo confirmou **Dubai (`2499`, `delivery_hub_id=24154254`) → Kunming (`3939`)**, 4.760 km, pistas 13.124 / 14.764 ft, demanda `926Y/596J/463F`, 0 aeronaves na rota e sem evento de demanda.
  - Prévia de checkout confirmou **A380-800** (`2`), **RR Trent 972** (`7`), entrega em **Dubai** (`24154254`), cabine **`159Y / 102J / 79F`**, matrícula proposta **`PP-282`** e total exato **US$ 216.929.503** (`order_control_available=true`).
  - **Envio único executado (`submit_attempts=1`):** `isolated_checkout_debit=true` comprovado no extrato; saldo caiu exatamente de **US$ 270.421.568** para **US$ 53.492.065** (`Δ = -US$ 216.929.503`).
  - Intenção preservada no `InvestmentJournal` aguardando pouso/entrega em `Parked` em Dubai para transição automática a `CONFIRMED` via `reconcile_submitted_aircraft()`, e rota `DXB–KMG` gravada em `post_delivery_plans.json` para `PP-282`.

## 2026-12-03 — Menus retráteis na aba Hubs + Correção de "sem dados" (`airlinemanager4botweb:melhorias120-v5-arm64`)

- **Organização da aba Hubs (fim do scroll longo):**
  - `assets/web/js/cockpit120.js` e `assets/web/css/cockpit120.css` agora montam uma barra fixa de navegação e controle no topo da aba **Hubs** com 7 seções retráteis (`⚡ Cockpit 120%`, `🏢 Bases`, `🔍 Demanda`, `⚙️ Política`, `✈️ Planejador G0`, `🌍 Novos Hubs`, `🛠️ Diagnósticos`), botões `Mostrar tudo` / `Ocultar tudo` e persistência em `localStorage`.
  - **Cockpit 120%** movido para o topo (aberto por padrão), com carregamento progressivo independente (sem bloqueio por `Promise.all`) e 3 sub-abas internas (`Top 10 Rotas`, `Substituição vs. Hangar`, `Cost Index (CI)`).
- **Correção dos dados ausentes ("sem dados"):**
  - `src/staff_advisor.py`: fallback transparente para a última leitura persistida de `staff_observations.json` com `stale=True` e `age_minutes` quando a janela estrita de 15 min vence entre ciclos longos (sem enfraquecer G0).
  - `src/web.py`: leitura do hangar em `fleet_commitment_observations.json`, preço de referência do modelo alvo no semáforo, métricas reais 24h da frota via `last_24h.observed_revenue` / `estimated_operating_margin`, e cache estável de 300 s na triagem SQLite.
- **Implantação e validação ao vivo no Raspberry Pi (`airlinemanager4botweb:melhorias120-v5-arm64`):**
  - Contêiner `healthy`, 0 reinícios, SHA-256 de `/app/src/web.py` conferido (`f59f105dc3b7e8b7845c93cf2f6e684db0668979c08ccdc945b50976707eb224`), `403` sem token na LAN, `200` em todos os endpoints: 217 aviões com receita 24h de US$ 1,05B / margem 24h de US$ 885M, 6.617 funcionários (US$ 4,99M/dia), 101.917 pares varridos, 10 candidatos de substituição e 8 recomendações de Cost Index. Gate G0 e journal zerado preservados.

## 2026-12-03 — Implantação no Raspberry Pi 4 (`airlinemanager4botweb:melhorias120-v3-arm64`) e ajustes em `src/web.py`

- **Ajustes em `src/web.py` descobertos na validação ao vivo:**
  - Corrigida leitura do formato real de `HubRegistry().snapshot()["hubs"]` (lista de 30 hubs próprios) e `RouteRegistry().snapshot()["current_relations"]` / `["relations"]` (incluindo fallback para margem observada de 24h `last_24h.margin_after_fuel_co2` na análise de substituição).
  - Adicionado cache TTL de 60s com lock *single-flight* em `WebDashboard.investment_screening()` para evitar múltiplas varreduras simultâneas de 101.917 linhas SQLite na CPU do Raspberry Pi 4.
  - Ampliado `tests/test_melhorias_120.py` para exercitar `market.json`, `HubRegistry`, `RouteRegistry` e `native_demand.sqlite3` populados.
- **Implantação autorizada no Raspberry Pi (`192.168.18.47`, perfil `principal`):**
  - Backup prévio de `compose.yaml` e `state/config/defaults.ini` em `/opt/airlinemanager4botweb/backups/melhorias120-0c9ef1b/`.
  - Construída imagem ARM64 `airlinemanager4botweb:melhorias120-v3-arm64`, com `compileall` e imports validados, recriado exclusivamente o serviço `am4bot` (`healthy`, 0 reinícios, sessão Chrome restaurada, SHA-256 de `/app/src/web.py` conferido: `83afd0a3deb698d488f3173be3ebe75e70788d5a1e6f49df206a987ad707b4b1`).
  - Validação ao vivo: HTTP `403` sem token na LAN; HTTP `200` autenticado em `/`, `/assets/cockpit120.css`, `/assets/cockpit120.js`, `/api/status`, `/api/investment/policy`, `/api/investment/readiness`, `/api/investment/screening` (101.917 pares varridos, 99.590 rentáveis), `/api/investment/calibration`, `/api/fleet/replacement-analysis` e `/api/fleet/cost-index`.
  - Gate **G0** mantido (`execution_available=false`), compra legada desligada (`legacy_autobuy_aircraft=false`), journal com 0 intenções pendentes.

## 2026-12-03 — Entrega Completa do Plano de Melhorias 120% (`codex/autonomia-a0-a1-20261122`)

### Resumo
Implementação integral das Sprints 1, 2 e 3 definidas em `docs/PLANO_MELHORIAS_120.md`, mantendo **Gate G0**, fluxo legado preservado e todas as novas opções de ação desligadas por padrão (`off`).

### Novos módulos criados
- `docs/PLANO_MELHORIAS_120.md` — plano mestre e checklist completo das melhorias.
- `src/maintenance_ledger.py` — ledger local por perfil de reparos/A-checks e cálculo de caixa livre conservador de pior caso.
- `src/two_stage_screening.py` — triagem híbrida em 2 estágios (SQLite 117k pares → lotes Top-K para revalidação ao vivo) + avaliação de rotas virgens (`observed_aircraft_on_route == 0`).
- `src/assisted_approval_bridge.py` — semáforo de prontidão G0→G3 (6 verificações) e tokens assinados anti-replay com TTL.
- `src/post_delivery_routing.py` — vínculo de plano confirmado à aeronave entregue para roteamento prioritário em `Parked`.
- `src/ticket_pricing.py` — precificação ótima de passagens acima do `Autoprice` (Fácil e Realista).
- `src/fleet_replacement.py` — comparativo de substituição de aeronave de baixa margem vs. compra de vaga de hangar.
- `src/cost_index_optimizer.py` — otimizador de Cost Index (0–200) por saturação de demanda.
- `src/staff_advisor.py` — análise de folha salarial por aeronave e recomendações de equipe/treinamento.
- `src/flight_history_calibration.py` — calibração empírica A9 de combustível e CO₂ com fatores limitados.
- `src/browser_health.py` — watchdog de saúde do Chromium (uptime, erros suaves consecutivos e RSS no Linux).
- `assets/web/css/cockpit120.css` e `assets/web/js/cockpit120.js` — interface modular do Cockpit 120%.
- `tests/test_melhorias_120.py` — suíte unitária e de integração HTTP das melhorias 120%.

### Arquivos atualizados
- `src/bot.py` — adiamento cooperativo de `cash_sync` para sondagens/observações (eliminando conflitos 409), telemetria `worker_activity()` e reciclagem preventiva via `browser_health`.
- `src/dashboard.py` — exposição de `worker_activity` no snapshot de status.
- `src/maintenance.py` — registro automático no `MaintenanceLedger` após programação confirmada.
- `src/route_optimizer.py`, `src/route_stopover.py`, `src/fleet.py` — integração opcional de `optimal_ticket_pricing` (desligado por padrão).
- `src/marketing.py` — suporte opcional a `marketing_sync_waves` (desligado por padrão).
- `src/web.py` e `assets/web/index.html` — novos endpoints (`/api/investment/readiness`, `/api/investment/screening`, `/api/investment/calibration`, `/api/investment/approve`, `/api/fleet/replacement-analysis`, `/api/fleet/cost-index`), servidor estático com whitelist (`/assets/cockpit120.css`, `/assets/cockpit120.js`) e montagem do Cockpit 120%.
- `config/defaults.ini`, `src/settings_schema.py`, `src/help_texts.py` — novas opções `optimal_ticket_pricing=off` e `marketing_sync_waves=off` (PT-BR e EN).
- `scripts/configurar_linux.py` e `tests/test_instalacao_linux.py` — compatibilidade segura de `os.fchmod`/POSIX para testes verdes nativos no Windows.
- `docs/ENTREGAS_ROADMAP.md` e `docs/contexto.md` — registro de entrega e checkpoint atualizado.

### Verificações executadas
- `ruff check src scripts tests`: **All checks passed!**
- `python -m compileall -q src scripts`: **OK**
- `pytest` completo no Windows: **2.606 passed, 2 skipped, 0 failed** (156,97s).
- Execução real da aplicação (`python src/main.py --web --profile smoke120` em simulação): HTTP 200 em `/`, `/assets/cockpit120.css`, `/assets/cockpit120.js`, `/api/status`, `/api/investment/readiness`, `/api/investment/screening`, `/api/investment/calibration`, `/api/fleet/replacement-analysis`, `/api/fleet/cost-index` e encerramento limpo via `POST /api/control {"action": "quit"}` (`exit code 0`).
