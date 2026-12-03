# DOING — Registro de Alterações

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
