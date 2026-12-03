# Plano de Melhorias 120% — AirlineManager4BOTWEB

**Criado em:** 03/12/2026  
**Concluído em:** 03/12/2026  
**Branch de desenvolvimento:** `codex/autonomia-a0-a1-20261122`  
**Base documental:** [contexto.md](contexto.md), [ROADMAP_AUTONOMIA_TOTAL.md](ROADMAP_AUTONOMIA_TOTAL.md), [ENTREGAS_ROADMAP.md](ENTREGAS_ROADMAP.md)  
**Regra de segurança inviolável:** Todas as novas capacidades de mutação/gasto começam **desligadas** (`off`), preservando integralmente o fluxo legado e os gates **G0–G5** (nenhuma compra real sem homologação e autorização explícitas).

---

## Meta Global — CONCLUÍDA (100% implementada, testada e validada em execução)

Destravar os gargalos que mantinham o planejador preso em G0 com `0 elegíveis`, ampliar a lucratividade operacional da frota atual no Airline Manager 4, elevar a estabilidade no Raspberry Pi 4 / Docker e modularizar a interface web — com `ruff check` limpo, `compileall` OK, **2.606 testes aprovados (2 ignorados, 0 falhas)** no Windows e servidor web validado ao vivo em modo seguro.

---

## Sprint 1 — Destravar G0 → G3 (Planejamento, Fila, Caixa Livre, Triagem e Aprovação)

- [x] **1.1 Fila cooperativa no Worker (fim dos `HTTP 409 ocupado`) e telemetria operacional**
  - Implementado em `src/bot.py` (`_sleep_until_next_cycle` agora adia cooperativamente o `cash_sync` quando há sonda/observação pendente em vez de rejeitar com `busy` por colisão com `next_cash_check`, e `worker_activity()` expõe etapa ativa, tempo decorrido, prontidão da fila e saúde do navegador) e integrado em `src/dashboard.py`.
- [x] **1.2 Ledger de compromissos de manutenção e Caixa Livre Conservador**
  - Implementado em `src/maintenance_ledger.py` (`MaintenanceLedger`, `parse_maintenance_debits`, `conservative_cash_summary`) e integrado em `src/maintenance.py` ao programar reparos e A-checks.
- [x] **1.3 Triagem híbrida em 2 estágios (SQLite nativo → Finalistas) + Regra de Rota Virgem**
  - Implementado em `src/two_stage_screening.py` (`screen_native_demand`, `evaluate_virgin_route_eligibility`) com poda de rotas ocupadas, distância mínima de 400 km, lotes prontos de 3 rotas para `/api/admin/route-observation` e exposição em `GET /api/investment/screening`.
- [x] **1.4 Semáforo de Prontidão G3, Ponte de Aprovação Assistida e Pós-Entrega**
  - Implementado em `src/assisted_approval_bridge.py` (`build_readiness_semaphore` com 6 luzes + `AssistedApprovalStore` com TTL, anti-replay e fail-closed em G0) e `src/post_delivery_routing.py` (`PostDeliveryRoutingStore`), expostos em `GET /api/investment/readiness` e `POST /api/investment/approve`.

---

## Sprint 2 — Turbinar o Lucro da Frota Atual (+10% a +20% de Margem)

- [x] **2.1 Precificação Ótima de Passagens (acima do `Autoprice`)**
  - Implementado em `src/ticket_pricing.py` (Fácil: 1,10/1,08/1,06; Realista: 1,08/1,06/1,04), flag `options.optimal_ticket_pricing = off` em `config/defaults.ini`, `src/settings_schema.py` e `src/help_texts.py`, integrado a `src/route_optimizer.py`, `src/route_stopover.py` (`apply_optimal_route_fares`) e `src/fleet.py`.
- [x] **2.2 Avaliador de Substituição de Frota vs. Compra de Vaga de Hangar**
  - Implementado em `src/fleet_replacement.py` (`evaluate_fleet_replacement`), exposto em `GET /api/fleet/replacement-analysis`.
- [x] **2.3 Otimizador de Cost Index (CI) e Conselheiro de Equipe/Salários (Staff)**
  - Implementado em `src/cost_index_optimizer.py` (`recommend_cost_index`, `GET /api/fleet/cost-index`) e `src/staff_advisor.py` (`analyze_staff`).
- [x] **2.4 Calibração Automática A9 (Flight History → Fator Real de CO₂ e Combustível)**
  - Implementado em `src/flight_history_calibration.py` (`FlightHistoryCalibrator`), exposto junto com Staff em `GET /api/investment/calibration`.
- [x] **2.5 Marketing Inteligente Sincronizado com Ondas de Decolagem**
  - Implementado em `src/marketing.py` (`departure_wave_ready`), controlado por `options.marketing_sync_waves = off` em `config/defaults.ini`, `src/settings_schema.py` e `src/help_texts.py`.

---

## Sprint 3 — Engenharia 120%, Resiliência Raspberry Pi, UI e Qualidade

- [x] **3.1 Watchdog de Saúde e Reciclagem Segura do Chromium (Raspberry Pi 4 / Docker)**
  - Implementado em `src/browser_health.py` (`evaluate_browser_health`, `read_process_rss_mb`) e integrado em `src/bot.py` entre ciclos com reautenticação segura.
- [x] **3.2 Modularização do Frontend Web (`assets/web/`) + Cockpit 120%**
  - Criados `assets/web/css/cockpit120.css` e `assets/web/js/cockpit120.js`, servidos por whitelist estrita em `src/web.py` (`/assets/cockpit120.css`, `/assets/cockpit120.js`, sem path traversal) e carregados por `assets/web/index.html` preservando a regra CSP-safe de `<script>` único.
- [x] **3.3 Testes 100% Verdes no Windows, Validação em Execução e Documentação**
  - Ajustados `scripts/configurar_linux.py` (`os.fchmod` condicional para Windows/POSIX) e `tests/test_instalacao_linux.py`.
  - Criada suíte abrangente em `tests/test_melhorias_120.py`.
  - Verificação final: `ruff check` (`All checks passed!`), `python -m compileall -q src scripts`, `pytest` (**2.606 passed, 2 skipped, 0 failed**), e execução ao vivo da aplicação (`src/main.py --web --profile smoke120`) retornando HTTP 200 em todas as rotas + encerramento limpo (`exit code 0`).
