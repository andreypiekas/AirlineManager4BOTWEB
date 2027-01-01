# DOING — Registro de Alterações

## 2027-01-01 — Fallback Conservador de Demanda Pré-Evento no G4 Durante Eventos Globais do AM4

- **Causa raiz comprovada ao vivo no Raspberry Pi (`01h37–01h41`):**
  - Com 2 vagas livres no hangar (`290/292`), o G4 travou em `nenhuma_rota_passou_revalidacao_ao_vivo` porque o evento global de Ano Novo do AM4 (+60% de demanda mundial) marca `event_demand_boosted=true` em **100%** das rotas ao vivo (`DEL → CDG`, `ULN → CAI`, `ULN → AQJ` todas exatamente `×1,60` sobre o banco limpo pré-evento).
- **Correção aplicada (`src/autonomous_aircraft_order.py`, `tests/test_autonomous_aircraft_order.py`):**
  - O Estágio 2 do G4 continua **priorizando estritamente** rotas sem aviso de evento quando disponíveis.
  - Quando **todas** as rotas observadas vierem com aviso de evento global (ou quando a rota possuir baseline limpo pré-evento com ≥ 1h em `native_demand.sqlite3` sem `event_demand_boosted`), o G4 calcula lucro e cabine `Y/J/F` pelo mínimo conservador **`min(demanda_ao_vivo, demanda_base_limpa_pré_evento)`** — mantendo todas as checagens ao vivo (`0` aviões na rota, pistas, alcance/escala e lucro mínimo) e nunca inflando a cabine pela demanda temporária do evento.
  - Rotas sem baseline limpo pré-evento continuam bloqueadas (fail-closed).

## 2026-12-30 — Manutenção & A-check em Massa Sincronizados (Parada Geral / Ondas Automáticas)

- **Motivação:** No Airline Manager 4, colocar aeronaves em manutenção/A-check 1 por 1 ao longo do dia mantém a fila `Pending` sempre populada e aciona o bug antigo do jogo que esconde a página 1 de `Fleet → Routes`.
- **Implementação (`src/maintenance_batch.py`, `src/maintenance.py`, `src/bot.py`, `src/web.py`, `assets/web/js/cockpit120.js`, `assets/web/index.html` `?v=20261230a`, `tests/test_maintenance_batch.py`):**
  - **Motor de ondas sincronizadas (`MaintenanceBatchStore`, `execute_maintenance_wave`, `maybe_trigger_auto_wave`):**
    - Suporta disparo **manual imediato** (`POST /api/fleet/maintenance-batch/start`, acordando o bot via `run_now()`) e **ondas automáticas** (dispara quando ≥ `N` aeronaves atingirem os limites ou se alguma entrar em nível crítico, suprimindo reparos/A-checks avulsos 1 por 1 entre ondas quando habilitado).
    - Permite escolher **o tipo** (`Reparo + A-check juntos`, `Somente Reparo` ou `Somente A-check`) e **o escopo** (`Toda a frota` para alinhar todas juntas ou `Apenas acima dos limites`).
    - No modo `both` (Reparo + A-check), agenda o A-check primeiro e evita cobrar reparo duplicado na mesma aeronave (já que o A-check zera o desgaste no AM4), além de registrar IDs já atendidos para nunca repetir uma aeronave na mesma onda.
  - **Parada Geral inteligente sem deadlock (`Bot._depart_all`):**
    - Enquanto `hold_departures=True` estiver ativa, segura todas as decolagens gerais; porém, se alguma aeronave-alvo ainda estiver pousada fora da base (`DEST`), libera **apenas** esse voo de retorno ao hub via `selective_dispatch(..., extra_blocked=...)` para que ela volte à base e entre na manutenção junto com o restante da frota.
    - Libera as decolagens automaticamente ao concluir a onda, ao atingir o tempo máximo de segurança (`max_hold_minutes`) ou ao clicar em **Cancelar onda ativa**.
  - **Painel web (`4E · Manutenção & A-check em Massa` em `06/ Compra de Aeronaves → Hangar, Troca & Rotas`):** badges ao vivo da frota/onda, controles de disparo manual, cancelamento, configuração do modo automático em lote e histórico das últimas ondas.

## 2026-12-29 — Desbloqueio de Troca de Modelo e G4 Autônomo com Pedido em Entrega Confirmado por `observed_aircraft_id`

- **Causa raiz comprovada ao vivo no Raspberry Pi (`22h35–22h38`):**
  - Após a troca de `PP-118-2` (`19h37`) e a compra autônoma de `PP-354` (`27500555`, A380-800 `TXL → BJM`, `US$ 216.879.503` às `19h50:59`), a janela isolada de `120s` do extrato (`observed_checkout_debit_at`) não fechou (embora o saldo tenha caído exatamente `-$216.879.503` de `$245.755.362` para `$28.875.859`).
  - A conciliação já havia identificado e persistido **`observed_aircraft_id = "27500555"`** na frota/entrega (`Pending delivery: 1`), mas os 5 pontos de validação de entrega contínua (`investment_journal.py`, `assisted_aircraft_order.py`, `autonomous_aircraft_order.py`, `fleet_automation.py`) checavam apenas `observed_checkout_debit_at` — travando tanto a **Troca de Modelo** quanto o **G4 Autônomo** com `intencao_anterior_pendente` durante todas as 5 horas de entrega mesmo com `US$ 588,27M` em caixa.
  - Adicionalmente, quando `observed_aircraft_id` era descoberto apenas na conciliação posterior (`reconcile_submitted_aircraft`), o plano de rota pós-entrega (`PostDeliveryRoutingStore`) não era registrado.
- **Correções aplicadas (`src/investment_journal.py`, `src/post_delivery_routing.py`, `src/assisted_aircraft_order.py`, `src/autonomous_aircraft_order.py`, `src/fleet_automation.py`, `assets/web/js/cockpit120.js`, `assets/web/index.html` `?v=20261229d`, `tests/test_autonomous_aircraft_order.py`, `tests/test_aircraft_order_preview.py`):**
  - Criado helper único `is_verified_in_delivery(intent)` em `src/investment_journal.py` (verdadeiro apenas para `state == "UNKNOWN"` com `observed_checkout_debit_at` **ou** `observed_aircraft_id`), aplicado em `approve_in_cycle`, `claim_submission` (somente flags autônomas; G3 estrito segue intacto), `AssistedAircraftOrder.run`, `evaluate_and_execute_autonomous_aircraft` e `check_replacement_buy_readiness`.
  - Pedidos `APPROVED`/`PRECHECKED`/`SUBMITTED` ou `UNKNOWN` sem débito **nem** `observed_aircraft_id` continuam bloqueando rigorosamente, e os tetos/limites de 24h seguem contabilizando 100% dos pedidos em entrega.
  - `reconcile_submitted_aircraft()` agora registra automaticamente o plano faltante em `PostDeliveryRoutingStore` (`has_plan()`) assim que um pedido em entrega tem `observed_aircraft_id` (ou débito) comprovado — garantindo que `PP-354` receba sua rota `TXL → BJM` ao chegar.
  - Tabela de pedidos em `cockpit120.js` (`?v=20261229d`) exibe badge **`EM ENTREGA`** e **`Frota ✓ (#id)`** quando confirmado via `observed_aircraft_id`.

## 2026-12-29 — Cobertura Total das Rotas Sem Demanda (`blocked_aircraft[:500]`, Troca Fora do Hub → Hub Próprio e Tetos `30/300`)

- **Auditoria ao vivo no Raspberry Pi (`19h21`):**
  - Confirmado que havia **`107` aeronaves retidas sem demanda**, mas `src/dispatch_profitability.py` truncava `blocked_aircraft` para `[:50]` (escondendo `57` aeronaves da fila de troca temporária!).
  - Além disso, `boost_temp_reroute.py` pulava ~metade das aeronaves pousadas por estarem na ponta fora do hub (`orig_origin not in owned_hub_ids`), e tinha tetos máximos de `10`/ciclo e `100` simultâneas.
- **Correções aplicadas (`src/dispatch_profitability.py`, `src/boost_temp_reroute.py`, `assets/web/js/cockpit120.js`, `assets/web/index.html` `?v=20261229c`, `tests/test_boost_temp_reroute.py`):**
  - Aumentado limite de `blocked_aircraft` gravado em `dispatch_profitability.json` de `50` para `500` (enxergando 100% das 107+ rotas sem demanda).
  - Aeronaves pousadas na ponta fora do hub (`LIM` em `GRU ↔ LIM`) agora podem trocar temporariamente para outro **hub próprio** dentro do alcance (`LIM ↔ HUB_2`, preservando manutenção) e voltar para `LIM ↔ GRU` quando pousarem em `LIM`.
  - Elevados os tetos configuráveis para até **`30` trocas/ciclo** e **`300` rotas temporárias simultâneas**, com log de diagnóstico detalhado por motivo (`skip_reasons`: `rota_com_escala`, `sem_candidato_hub`, `nao_cobre_taxas_ida_volta`, etc.).

## 2026-12-29 — Modo Padrão (Até Reset 00:00 UTC) vs. Apenas Boost 4x + Proteção de Rotas Reservadas na Troca Temporária

- **Solicitação do operador + melhoria detectada nos logs ao vivo (`19h06–19h09`):**
  - Nos logs das `19h06–19h09`, o bot executou **10/10 trocas temporárias reais** com sucesso no Boost 4x (`PP-314` lucro est. `US$ 6,68M`, 9× `MC-21-400` lucro est. `US$ 1,35M–2,48M` cada), mas evidenciou dois pontos de melhoria: (a) uma aeronave (`21-400-6`) acabou assumindo `TXL ↔ ADD` logo após `21-400-3` desocupá-la por demanda zerada; (b) o usuário pediu que a troca temporária possa funcionar **por padrão sempre que a demanda esgotar** (restaurando automaticamente no reset diário das **`00:00 UTC`**) ou opcionalmente **apenas durante o Boost 4x**.
- **Implementação (`src/boost_temp_reroute.py`, `src/reroute.py`, `assets/web/js/cockpit120.js`, `assets/web/index.html` `?v=20261229b`, `tests/test_boost_temp_reroute.py`):**
  - Adicionado seletor **`trigger_mode`**:
    - **`always` (Padrão):** atua sempre que a demanda da rota esgotar (em `1x` ou `4x`), projeta lucro exato até `00:00 UTC` (combinando horas em `4x` + horas em `1x` se houver boost parcial) e restaura automaticamente a rota original logo após o reset diário das `00:00 UTC`.
    - **`boost_4x_only`:** atua apenas durante o Boost 4x ativo e restaura ao término do boost.
  - **Proteção de rotas originais reservadas (`_reserved_original_keys`):** nenhuma aeronave em troca temporária pode ocupar a rota original reservada por outra aeronave que saiu por demanda zerada.
  - **Legibilidade:** rótulos IATA limpos (`TXL ↔ ADD → TXL ↔ FNA`) nos logs, Telegram e tabela do painel web, sem a mensagem confusa `Duplicidade resolvida` nem notificação duplicada em `swap_aircraft_route()`, além do badge ao vivo **`Reset demanda (00:00 UTC)`** na seção **`4D`**.

## 2026-12-29 — Correção de `Airport` em `boost_temp_reroute.py` + Janela de `600s` no Despacho Individual (`routes_list_depart.py`)

- **Causas raiz comprovadas ao vivo no Raspberry Pi (`18h51–18h54`):**
  - `src/boost_temp_reroute.py` (`_resolve_endpoint_with_id`) acessava `cat.name`, mas `airport_catalog.Airport` possui apenas `game_id`, `iata`, `icao`, gerando `AttributeError ('Airport' object has no attribute 'name')` às `18h54:25`.
  - No despacho individual em ondas grandes (`18h51–18h54`: confirmou `21-400-24`, `PP-097`, `PP-097-3`, `PP-125-5`, `PP-125-8`, `PP-136` em sequência na página 3 sem nenhum falso descarte!), após 3 minutos (`180s`) do início da rodada o `plan_dispatch(..., max_age_seconds=180)` expirava `game_verified_at` no meio do loop e pulava as 15 aeronaves seguintes nas páginas 4–7 (`não está mais pousada ou aprovada`).
- **Correções aplicadas (`src/boost_temp_reroute.py`, `src/routes_list_depart.py`, `tests/test_boost_temp_reroute.py`):**
  - Removido acesso inexistente `cat.name` em `_resolve_endpoint_with_id()` + teste de regressão contra `airport_catalog.by_code("GRU")` real.
  - Elevado `max_age_seconds=600` nas revalidações por clique dentro de `route_list_dispatch()` para que ondas de 30+ aeronaves nunca expirem no meio da mesma execução.

## 2026-12-29 — Troca Temporária de Rota Durante Boost 4x com Restauração Automática (`boost_temp_reroute.py`)

- **Objetivo:** quando o **Boost 4x** (24 h) esgota a demanda diária de rotas e o filtro de demanda pré-despacho retém aeronaves no chão, permitir que o bot mova temporariamente aeronaves pousadas no hub para uma rota alternativa lucrativa (somente quando o lucro projetado no tempo restante do boost cobrir as taxas de ida + volta + lucro líquido mínimo) e **restaure automaticamente a rota original** assim que o boost 4x terminar (ou quando o operador solicitar no painel).
- **Implementação (`src/reroute.py`, `src/boost_temp_reroute.py`, `src/bot.py`, `src/web.py`, `assets/web/js/cockpit120.js`, `assets/web/index.html` `?v=20261229a`):**
  - `swap_aircraft_route()` em `src/reroute.py`: reutiliza o fluxo transacional completo (`reroute_pending.json`, `fleet_ground.php`, `new_route_info.php`, validação de reserva/taxa máxima e compensação automática em falha), agora sem exigir duplicidade.
  - `src/boost_temp_reroute.py`:
    - `read_speed_boost_status()` / `parse_speed_boost_text()` lê o cronômetro ao vivo do Boost 4x no DOM do jogo (`4x Speed active:HH:MM:SS`).
    - `project_temp_route_net_profit()` calcula pernas possíveis com velocidade 4x no tempo restante, limita pela demanda diária do destino temporário e exige `lucro_bruto - 2 × taxa >= lucro_liquido_minimo`.
    - Trava fail-closed: nunca mexe em rotas com escala (`stopover`), exige confirmação dos IDs numéricos exatos de origem e destino originais antes de sair (garantindo restauração exata) e persiste o diário em `boost_temp_reroutes.json` (`0600`).
    - Restauração automática roda em todo ciclo (mesmo se a automação for desligada depois), aguardando pouso e retorno ao hub de origem antes de restaurar a rota original.
  - Endpoints `GET/POST /api/fleet/boost-reroute` e `POST /api/fleet/boost-reroute/restore` (`src/web.py`) + subpainel **`4D · Troca Temporária de Rota no Boost 4x`** em **`06/ Compra de Aeronaves → Hangar, Troca & Rotas`** (opt-in desligado por padrão, com status do Boost 4x ao vivo, tabela de rotas temporárias ativas e botões **`Restaurar`** / **`Restaurar todas`**).
- **Validação:** `tests/test_boost_temp_reroute.py` + suíte de decolagem/automação (`ruff check`, `node --check`, `compileall`, `pytest` e smoke test ao vivo do `WebDashboard`).

## 2026-12-29 — Contorno do Bug do AM4 na Página 1 de `Routes` (`THERE ARE NO ACTIVE ROUTES` com ≥ 20 `Pending`)

- **Causa raiz comprovada pelos prints ao vivo do jogo (`17h59`) e logs do Raspberry Pi (`17h54–18h04`):**
  - Com **27–28 aeronaves em `Pending`** (entregas + A-checks), o próprio AM4 ocupa todo o `LIMIT 0, 20` da página 1 de `routes_main.php` (`routes.php?start=0`), renderizando **`THERE ARE NO ACTIVE ROUTES`** sem nenhuma linha `[id^='routeMainList']` e **sem o botão `#departAll`**, deixando apenas o paginador **`[1] [Next]`** (`routes.php?start=20&sort=`).
  - Ao avançar para a **página 2** (`routes.php?start=20&sort=`), o botão vermelho **`Depart 20` (`#departAll`)** e todas as aeronaves pousadas com botões individuais `Depart` (`#listDepart<route_id>`) aparecem normalmente.
  - Esse bug do jogo travava os dois modos do bot:
    1. **Modo geral (`_depart_all` em `src/bot.py`)**: ao cair para `routes_main.php`, checava `#departAll` apenas na página 1 vazia e encerrava com `botão geral inativo`.
    2. **Modo seletivo / filtro de demanda (`route_list_dispatch` em `src/routes_list_depart.py`)**: a linha `if not pending or aborted or not rows: break` interrompia a paginação na página 1 vazia (`mapeadas 0 rotas da página 1`) antes de clicar em `Next` (`routes.php?start=20&sort=`).
- **Correções aplicadas (`src/routes_list_depart.py`, `src/bot.py`, `tests/test_multi_batch_depart.py`):**
  - Criado helper compartilhado `find_next_routes_page(bot)` (`#routeAction .pagination` / `#popContent .pagination`) para localizar o link nativo `Next` (`routes.php?start=...`).
  - Em `route_list_dispatch()` (`src/routes_list_depart.py`): removida a interrupção prematura em páginas vazias (`not rows`), adicionada tolerância de até 6 páginas vazias consecutivas, limite de `30` páginas, restauração imediata da página atual (`current_page_url`) sempre que o `#runme` do AM4 recarrega `#routeAction` de volta para a página 1 após um clique individual — tanto quando a página 1 está vazia (`0` rotas) quanto quando possui `1+` linhas não relacionadas (detectado pela saída dos demais IDs pendentes da página atual) — e segunda varredura automática (até 3 passagens) quando decolagens deslocam aeronaves pousadas para páginas anteriores.
  - Em `Bot._depart_all()` (`src/bot.py`): criado `_find_routes_depart_all_button(bot)` que avança automaticamente via `Next` até encontrar `#departAll` ativo (página 2+), preserva a URL da página ativa entre lotes, amplia a busca da aba `Landed` no documento inteiro e registra diagnóstico conciso de controles (`sidebar=...`, `routes_depart=...`, `paginas_routes=...`) caso ambos fiquem indisponíveis.
- **Validação:** 3 novos testes de regressão em `tests/test_multi_batch_depart.py` + suíte completa de decolagem/seletivo/registro (**50/50 pytest**), `ruff check`, `compileall` e smoke test ao vivo do `WebDashboard` (`SMOKE_OK`).

## 2026-12-29 — Correção da Visibilidade de `#flightInfo` / `#listDepartAll` após `hideAllWhenClick()`

- **Causa raiz comprovada nos logs das `17h39–17h50` e no DOM capturado (`step_24.json` / `step_28.json`):**
  - `_depart_all()` abria `routes_main.php` via `#mapRoutes` (`hideAllWhenClick(); menuFleet('Routes')`), cujo `hideAllWhenClick()` ocultava toda a barra lateral `#flightInfo` (`display: none`).
  - Logo em seguida, `_find_sidebar_depart_button()` checava `button.is_displayed()` em `#listDepartAll//button` — que retornava `False` porque `#flightInfo` continuava oculto, fazendo o bot reportar `nenhuma decolagem disponível (31 pousadas, botão geral inativo)` sem clicar no botão global.
- **Correções aplicadas (`src/bot.py`, `tests/test_multi_batch_depart.py`):**
  - Em `modo=geral` (sem bloqueio de duplicidades nem filtro de demanda), `_depart_all()` não abre mais `routes_main.php` desnecessariamente antes da barra lateral.
  - `_find_sidebar_depart_button(..., activate_tab=True)` agora restaura explicitamente `#flightInfo` e `#flightInfoSecContainer` (`display: block`), ativa a aba `Landed` e libera `#listDepartAll`; mesmo que CSS/animação ainda mantenha o elemento fora da tela, aceita o botão nativo habilitado quando o `onclick` contém `route_depart.php` + `mode=all` (e `click_element()` garante o clique via Selenium ou JS).
- **Validação:** novo teste de regressão `test_depart_all_uses_hidden_sidebar_button_with_verified_mode_all_onclick` + suíte completa de decolagem/seletivo, `ruff check`, `compileall` e smoke test ao vivo do `WebDashboard`.

## 2026-12-29 — Decolagem Geral Priorizando Botão Global da Barra Lateral (`#listDepartAll` / aba `Landed`) e Estabilização Completa de Lote

- **Causa raiz comprovada nos logs reais do Raspberry Pi (`17h03–17h23`):**
  - O botão `#departAll` interno da janela `routes_main.php` despachava apenas **1 a 2 aeronaves por clique** (somente as poucas aeronaves pousadas presentes na página 1 de `routes.php`, enquanto as demais 80+ estavam nas páginas 2–15) e parava em `0` de avanço assim que a página 1 ficava cheia de aviões em voo.
  - O fallback para `#listDepartAll` (`route_depart.php?mode=all&ids=x`) nunca era ativado porque `#popup` continuava aberto cobrindo a barra lateral e a barra lateral não era alternada para a aba `Landed` (`showFlightStatusList(..., 'landed')`), deixando `#listDepartAll` oculto (`is_displayed() == False`).
  - Além disso, `_click_bulk_depart_batch()` encerrava a espera 0,5 s após o primeiro avião sair de `#landedList`, interrompendo o lote com reload de `routes.php` antes da onda completa de decolagem terminar.
- **Correções aplicadas (`src/bot.py`, `tests/test_multi_batch_depart.py`):**
  - `_find_sidebar_depart_button(..., activate_tab=True)` agora fecha o popup modal, seleciona a aba **`Landed`** da barra lateral (`#flightInfo [onclick*='showFlightStatusList'][onclick*='landed']`) e aciona o botão global `#listDepartAll` (`route_depart.php?mode=all&ids=x`), que despacha aeronaves pousadas de toda a frota independentemente da página de `routes.php`.
  - `_depart_all()` (em `modo=geral`, sem bloqueios de duplicidade/lucratividade) prioriza `#listDepartAll` em loop multi-lote até zerar `#landedList`, mantendo `#departAll` em `routes_main.php` como fallback bidirecional seguro caso a barra lateral não esteja disponível.
  - `_click_bulk_depart_batch()` agora aguarda a estabilização real de `#landedList` / `#inflightList` (1,5 s sem alteração, teto 12 s) em vez de cortar o lote após o primeiro avião.
- **Validação:** `tests/test_multi_batch_depart.py` (incluindo cenário real de 80 pousadas em 4 lotes de 20 via barra lateral, fallback para popup e parada limpa sem combustível) + suíte completa de decolagem/seletivo/automação, `ruff check`, `compileall` e smoke test ao vivo do `WebDashboard`.

## 2026-12-29 — Troca de Modelo Segura (Venda Confirmada + Compra Imediata na Sequência + Proteção Contra Hangar Vazio)

- **Causas raiz comprovadas no Raspberry Pi (`fleet_automation_state.json` + logs reais):**
  - **19 vendas falsas / alertas falsos no Telegram:** apenas `21-400-7` (`24008886`) foi vendida de fato às `05:42` (`cash_before=247.481.884 → cash_after=247.935.044`, `+US$ 453.160`). As 19 entradas seguintes (`PP-0103-10`, `21-400-8` × 15, `PP-150`, `PP-094-3` × 2) tiveram `cash_after == cash_before` (`+US$ 0`) porque o jogo recusou server-side aeronaves em voo/manutenção, mas `_run_model_swap()` não verificava a confirmação da venda, registrava no `swap_history`, disparava alertas falsos e estourava `max_swaps_per_24h=20/20`.
  - **Hangar ficava vazio até o ciclo seguinte (7 min):** após vender `21-400-7` às `05:42`, `_run_model_swap()` não atualizava `bot.update_stats(hangar_free=1)`, então `_live_hangar_free()` no G4 ainda via `0` no mesmo ciclo e só comprava o `A380-800` às `05:49`.
  - **Falta de trava pré-venda de capacidade de compra:** antes de vender, não conferia se o G4 estava ligado, com limites 24h livres, sem intenção pendente, com saldo conservador real para o modelo substituto (`preço base + margem de cabine + cash_reserve`), motor resolvido e rota elegível.
- **Correções aplicadas (`src/fleet_automation.py`, `src/bot.py`, `tests/test_fleet_automation_and_hubs.py`):**
  - `check_replacement_buy_readiness()` (fail-closed): bloqueia qualquer venda se o G4 estiver desligado, sem saldo conservador suficiente para o modelo substituto (+ margem de cabine + reserva), com teto/limite 24h atingido, intenção pendente, motor indefinido ou sem rota candidata — garantindo que **nunca venda sem poder comprar a substituta logo em seguida**.
  - Filtro estrito de aeronaves pousadas (`READ_LANDED_IDS_JS` em `#landedList` + detecção de voo/manutenção em `READ_SELL_TRIGGER_JS`).
  - Confirmação obrigatória pós-clique (`READ_SELL_OUTCOME_JS` + verificação de crédito real no saldo `after_cash - before_cash >= 85%` da revenda); vendas recusadas ou não confirmadas nunca entram no `swap_history` nem disparam Telegram.
  - `_is_confirmed_swap_entry()` ignora automaticamente entradas históricas antigas onde `cash_after <= cash_before` (destravando imediatamente os 19 falsos positivos do Raspberry Pi).
  - Atualização imediata de `bot.update_stats(hangar_free=...)` pós-venda (e pós-compra de hangar) + chamada imediata de `evaluate_and_execute_autonomous_aircraft(self, min_interval_seconds=0.0)` em `Bot._cycle()` logo após venda confirmada, comprando a substituta em segundos no mesmo ciclo.
- **Validação:** novos testes em `tests/test_fleet_automation_and_hubs.py` + suíte G4/decolagem/mercado, `ruff check`, `compileall` e smoke test ao vivo do `WebDashboard`.

## 2026-12-28 — Decolagem Geral em Múltiplos Lotes (`#departAll` + `#listDepartAll`), Nova Rodada Pós-Reabastecimento e Despacho Seletivo Paginado

- **Causa raiz comprovada nos logs reais do Raspberry Pi e no DOM ao vivo de `routes_main.php`:**
  - Com a frota de 266 aeronaves, o botão `#departAll` de `routes_main.php` (`Depart <span id="maxDepartFleetList">N</span>`) despachava apenas um lote por clique (queimando apenas ~`0,9M–1,5M Lbs` ≈ 4–10 aeronaves por ciclo mesmo com o tanque 100% cheio em `29,47M Lbs`), enquanto 15–20 aeronaves pousavam a cada ciclo — fazendo a frota em voo cair progressivamente de `251` para `147` até o operador acionar manualmente `Depart all`.
  - Além disso, quando o tanque secava em horários de combustível caro e era reabastecido logo em seguida em `_check_market()`, o bot só tentava decolar novamente no ciclo seguinte (5–10 min depois).
  - No modo seletivo (`selective_dispatch` / `route_list_dispatch`), havia teto fixo de `limit=20` e leitura apenas da página 1 de `#routesContainer` (sem paginar `Next` para páginas seguintes).
- **Correções aplicadas (`config/defaults.ini`, `src/bot.py`, `src/selective_depart.py`, `src/routes_list_depart.py`):**
  - Adicionado seletor `depart_all_sidebar = //*[@id='listDepartAll']//button` (`route_depart.php?mode=all&ids=x`).
  - `_depart_all()` (`src/bot.py`) agora lê `#landedList > div[id^='flightStatus']` e `#inflightList .countdown_amount` antes/depois de cada clique, repete automaticamente em múltiplos lotes (até 25 lotes por ciclo) atualizando `routes.php` entre lotes enquanto houver redução real de aeronaves pousadas, recorre automaticamente ao botão geral da barra lateral (`#listDepartAll`) se `#departAll` ficar inativo/sem avanço com aeronaves ainda pousadas, e interrompe imediatamente se não houver progresso (ex.: falta de combustível/CO₂/manutenção) sem nunca entrar em loop infinito.
  - Em `_cycle()` (`src/bot.py`): quando `_depart_all()` termina com aeronaves ainda pousadas (`_last_depart_remaining_landed > 0`) e `_check_market()` acabou de comprar combustível ou CO₂, dispara imediatamente uma nova rodada de `_depart_all()` no mesmo ciclo.
  - Em `selective_dispatch()` e `route_list_dispatch()`: elevado o teto padrão de `20` para `100` e adicionada paginação nativa via `Next` (`routes.php?start=...`, até 20 páginas) para despachar aeronaves aprovadas além da página 1.
- **Validação:** nova suíte `tests/test_multi_batch_depart.py` + suíte completa de decolagem/seletivo/mercado (`77/77` pytest aprovados), `ruff check`, `compileall` e smoke test ao vivo do `WebDashboard`.

## 2026-12-28 — Suporte a Cupom de Desconto de Combustível no Mercado (`fuel.php`)

- **Mapeamento ao vivo do DOM real de `fuel.php` (somente leitura, com cupom `-25%` ativo):**
  - Confirmado que o jogo aplica o cupom automaticamente na compra (sem checkbox/botão extra), exibindo o preço bruto sem desconto em `Current price` (`<b>$ 2,130</b>`), o selo `.pack-discount > .discount-star` (`-25%`) e o total já com desconto em `#sumCost` (`$1,598` para `1.000 Lbs`, `$3,195` para `2.000 Lbs` e `$15,975` para `10.000 Lbs`, seguindo `round(raw * (100 - pct) * qty / 100_000)`).
- **Detecção e cálculo de preço efetivo (`config/defaults.ini`, `src/market.py`, `src/bot.py`):**
  - Adicionados os seletores `fuel_discount`, `fuel_sum_cost`, `co2_discount` e `co2_sum_cost` em `config/defaults.ini` (lidos com `timeout=0`, sem atraso quando não há cupom).
  - Adicionados `parse_discount_pct()`, `effective_market_price()`, `market_purchase_cost()` e `market_affordable_quantity()` em `src/market.py`, com fallback automático via `#sumCost` + `#amountInput` caso a classe do selo mude no futuro.
  - Em `Bot._trade()` (`src/bot.py`): o bot passa a comparar o **preço efetivo com desconto** contra `buy_at` (`fuel_price_good` / `smart_buy`) e `excellent_at`, calcula a quantidade comprável e o custo real com desconto (registrando o custo efetivo pago em `stock_price`, `fuel_spent`, logs e Telegram com `cupom -XX%`), mas mantém o **preço bruto sem desconto** em `PriceHistory` (`prices.json`) e `MarketQuote` para nunca distorcer percentis históricos nem o ROI de longo prazo após o fim do cupom.
- **Painel Web (`src/dashboard.py`, `assets/web/index.html`):**
  - Expostos `discount_pct` e `raw_price` no snapshot de `/api/status` (`fuel` / `co2`) e exibido `(-XX% · US$ bruto)` no card de Combustível/CO₂ da Visão Geral quando houver cupom ativo.
- **Validação:** 7 novos testes em `tests/test_market.py` (`83/83` pytest aprovados junto a `test_translation_coverage.py`, `test_parked_route_quote.py` e `test_melhorias_120.py`), `ruff check`, `compileall` e smoke test ao vivo do `WebDashboard` (`/`, `/api/status`).

## 2026-12-26 — Filtro de Demanda Pré-Despacho (lucratividade por voo) + Reformulação Visual & Ergonômica das 6 Telas

- **Análise de demanda antes de despachar (`src/dispatch_profitability.py`, `src/bot.py`, `src/selective_depart.py`, `src/settings_schema.py`, `config/defaults.ini`, `src/help_texts.py`, `src/web.py`):**
  - Novas configurações opt-in: `options.skip_unprofitable_departures = off` (**Analisar demanda antes de despachar**) e `settings.min_dispatch_profit_usd = 0` (**Lucro mínimo por voo para despachar**, onde `0` exige cobertura integral dos custos de combustível + CO₂).
  - Antes de despachar aeronaves pousadas, consulta em paralelo (`FETCH_READY_DETAILS_BATCH_JS`, blocos de 6 via `fleet_details.php?id=<id>`) a demanda restante hoje (`#list-demand`), assentos (`#seat-layout`), tarifas (`#eTicket`/`#bTicket`/`#fTicket`) e distância, calcula receita esperada vs. combustível + CO₂ calibrado e bloqueia automaticamente aeronaves com prejuízo (ou demanda esgotada `0/0/0`).
  - Se todas as prontas forem lucrativas, mantém o rápido botão geral `Depart all`; se 1 ou mais forem retidas por demanda insuficiente, comuta automaticamente para `selective_dispatch(..., extra_blocked=...)`, despachando apenas as lucrativas e registrando o relatório em `dispatch_profitability.json`.
- **Reformulação Visual & Ergonômica das 6 telas (`assets/web/css/cockpit120.css`, `assets/web/js/cockpit120.js`, `assets/web/index.html` `?v=20261226b`):**
  - **Visão Geral (`#overview`):** `Pulso Operacional` reestruturado em grid 5×1 no desktop (eliminado buraco vazio na linha 2, trazendo `Registros` acima da dobra).
  - **Parâmetros (`#parameters`):** removido cabeçalho triplo redundante e ampliada a barra de busca.
  - **Rotas (`#routes`):** todos os 7 KPIs em linha única balanceada (`#routeSummary`), barra de busca sem truncamento e controles alinhados em 1 linha.
  - **Hubs (`#hubs`):** **Novos Hubs** promovido para aba #2, navegação em modo aba de foco único (sem empilhar 7 acordeões abertos) e cards do Cockpit 120% alinhados em 5×1 (sem card órfão).
  - **Compra de Aeronaves (`#purchase`):** transformada de uma parede vertical de `2.791px` em **4 abas limpas** (`Política & G4`, `Hangar, Troca & Rotas`, `Compra Assistida G3`, `Pedidos & Histórico`, reduzindo altura inicial para `1.055px` / `-62%`), grid 3×2 sem vazios, `.c120-check-card` com destaque esmeralda quando ativo e divisores limpos `.c120-subpanel` sem bordas duplas, integrando o novo controle de demanda pré-despacho.
  - **Treinamento (`#training`):** grid de 2 colunas no desktop + busca instantânea + filtro **`Selecionadas`** (`3.382px → 2.347px`), além de ocultar botões redundantes `← Voltar ao painel` no desktop e aplicar `tabular-nums`, feedback tátil e `prefers-reduced-motion`.
- **Validação:** `tests/test_fleet_automation_and_hubs.py` + `test_selective_depart.py` + suíte G4/treinamento/UI (**75/75 pytest aprovados**), `node --check`, `ruff check`, `compileall` e auditoria visual + E2E em Chrome headless nas 6 telas (desktop `1440px` e mobile `390px`, **`0px` overflow** e **`0` erros JS**).

## 2026-12-26 — Instalação do AG Kit (`vudovn/ag-kit` v2026.8.31) no repositório (`.agents/`)

- Instalado o **Antigravity Kit (`https://github.com/vudovn/ag-kit`, v2026.8.31)** em `.agents/` utilizando o CLI oficial atualizado do repositório (`cli/bin/index.js init`, já que a versão publicada anteriormente no npm ainda procurava o diretório legado `.agent` em vez de `.agents`).
- Componentes instalados em `.agents/` (com manifesto gerenciado em `.agents/.ag-kit/` para futuras atualizações via `ag-kit update`):
  - **20 agentes especialistas** (`.agents/agent/`)
  - **47 skills** (`.agents/skills/`)
  - **13 workflows** (`.agents/workflows/`)
  - **6 regras** (`.agents/rules/`), **hooks** (`.agents/hooks/` e `.agents/hooks.json`), **memória** (`.agents/memory/`) e **configuração MCP exemplo** (`.agents/mcp_config.json`).
- **Validação:** `ruff check`, `pytest` (`17/17` testes de treinamento, automação de frota e cobertura de traduções) e integridade do workspace preservados sem conflitos com `AGENTS.md`.

## 2026-12-26 — Stopover G4, Reajuste Automático de Tarifas, Hangar PAX Automático, Troca de Modelo (Vender X → Comprar Y) e Ranking Inteligente de Novos Hubs

- **1. Stopover (`14.501–25.000 km`) na triagem e compra autônoma G4 (`src/two_stage_screening.py`, `src/autonomous_aircraft_order.py`, `src/fleet.py`, `src/web.py`):**
  - `screen_native_demand(..., allow_stopover=True)` agora avalia pares até `min(25.000 km, 2 × max_range)` com estimativa conservadora de +3% de desvio e flag `needs_stopover`.
  - No Estágio 2 do Gate G4 (`autonomous_aircraft_order.py`), rotas acima do alcance direto validam ao vivo um aeroporto de escala real via `find_stopover(...)`, recalculam o lucro com `stopover.total_km` e gravam `stopover_id` em `PostDeliveryRoutingStore`; na entrega (`src/fleet.py` `create_routes`), a rota planejada abre automaticamente já com a escala.
- **2. Tarifas ótimas + Reajuste automático de tarifas em rotas existentes (`src/route_reprice.py`, `src/settings_schema.py`, `config/defaults.ini`, `src/bot.py`):**
  - Novo módulo opt-in (`options.auto_reprice_routes = off` por padrão) mapeado no DOM real de `fleet_details.php` (`#eTicket`, `#bTicket`, `#fTicket`, `ticketPriceSuggest(...)` e `set_ticket_prices.php`): revisa até 3 rotas/ciclo (1x/24h por aeronave) e atualiza tarifas com desvio ≥ 2% (e ≥ US\$ 5), aplicando `optimal_fares` quando `optimal_ticket_pricing=on` ou Autoprice quando desligado.
- **3. Compra Automática de Hangar PAX (US\$) e 4. Troca de Modelo — Vender X e Comprar Y (`src/fleet_automation.py`, `src/bot.py`, `src/web.py`):**
  - **Hangar PAX Automático** (`hangar_buy`, opt-in `enabled=False`): abre `hangars.php?type=pax`, confere teto máximo (`max_price_usd`), reserva de caixa (`min_cash_reserve_usd`), trava de hangar cheio (`only_when_full`) e limite 24h antes de clicar `hangars.php?mode=upgrade&amount=<1|10>&type=`, com alerta Telegram.
  - **Troca de Modelo** (`model_swap`, opt-in `enabled=False`): escolhe a aeronave pousada de menor margem 24h do `sell_model` escolhido, valida saldo livre mínimo antes de vender (`min_cash_before_sell_usd`), mercado mínimo do aeroporto (`min_market_pct`) e limite 24h, abre `fleet_sell.php` → `#sellAction` → `fleet_sell.php?mode=do`, alinha `goal_model = buy_model` e atualiza a observação do hangar para o G4 comprar o modelo substituto no mesmo ciclo.
- **5. Correção da aba `Novos Hubs` (`src/external_hub_ranking.py`, `src/web.py`, `assets/web/js/cockpit120.js`, `?v=20261226a`):**
  - Adicionado cache TTL de 60 s em `hub_expansion()` (eliminando timeouts de 15–20 s no Raspberry Pi) e criado `GET /api/hubs/external-ranking` (cache 120 s) com o novo painel **«Ranking Inteligente de Novos Hubs (Base Nativa)»** dentro de `05/ Hubs → Novos Hubs` (Top 25 aeroportos fora dos hubs atuais com IATA, pista, preço observado do hub/pontos, melhor rota, lucro/dia, média Top 5, rotas >3M e payback estimado).
  - Adicionada a seção **«4 · Otimização de Rotas, Hangar PAX Automático & Troca de Modelo»** em `06/ Compra de Aeronaves` (`GET/POST /api/fleet/automation`, protegido por `X-AM4: 1`).
- **Validação:** `tests/test_fleet_automation_and_hubs.py` + suíte G4/treinamento/UI (`63/63` pytest aprovados), `node --check`, `ruff check`, `compileall` e E2E ao vivo em Chrome headless (`#hubs` e `#purchase` em `1440px` e `390px`, `0px` de overflow, `0` erros JS).

## 2026-12-06 — Conciliação segura de pedidos `UNKNOWN` sem débito isolado 120s (`game_active_fleet_registration`)

- **Causa raiz corrigida em `src/investment_journal.py` e `src/assisted_aircraft_order.py`:**
  - Quando uma compra real (ex.: `PP-293`, `ID 26395412`, rota `EZE ↔ ULN`) era enviada ao jogo e outra movimentação de saldo (voo/CO₂/combustível) ocorria nos primeiros 120 s, `observed_checkout_debit_at` ficava `None` e o pedido permanecia em `UNKNOWN`. Mesmo após a aeronave ser entregue e entrar em operação ativa com a matrícula exata `PP-293`, `reconcile_submitted_aircraft()` deixava de tentar após 15 min e `_read_delivery()` exigia `observed_checkout_debit_at`, travando todas as compras autônomas G4 seguintes com `intencao_anterior_pendente`.
  - Adicionado suporte auditado a `game_active_fleet_registration` (e `allow_late_unique_registration=True` em `observe_checkout_aircraft()`): quando o pedido `UNKNOWN` possui `baseline["registration"]` e o roster vivo da mesma companhia/perfil apresenta exatamente 1 novo `aircraft_id` (ausente de `baseline["fleet_ids"]`) com essa matrícula globalmente única e já entregue em `Parked` (no hub/cabine exatos) ou voando em rota ativa no `RouteRegistry`, o pedido concilia para `CONFIRMED` (mantendo a unicidade de comprovante contra reutilização e mantendo bloqueados pedidos cuja aeronave não existe na frota).
- **Validação:** novo teste de regressão `test_reconcile_unknown_without_isolated_debit_via_active_fleet_registration` em `tests/test_autonomous_aircraft_order.py`, `39/39` testes pytest de G4/diário/política aprovados, `ruff check`, `compileall` e smoke test ao vivo do `WebDashboard`.

## 2026-12-06 — Distribuição Automática de Pontos de Treinamento (Company > Staff > Training) com controle de cooldown 24h e nova aba `07/ Treinamento`

- **Mapeamento ao vivo do DOM real de `Company > Staff > Training` (`staff.php?nav=1` → `#btnTrain` / `staff_train.php`):**
  - Mapeadas todas as **25 habilidades de treinamento** distribuídas nas **5 categorias** do jogo (`management` 6, `operation` 9, `events` 1, `service` 6 incluindo **Hangar PAX** `#24`, `cargo` 3), com seletores reais (`#tPoints`, `#skill_level_<N>`, `button.train-btn[data-type="<N>"]`, `#trainingCountdown .countdown_amount`), custos (`1 TP` / `2 TP`), limites (`N` / `∞`) e trava nativa de **24h** do Hangar PAX (`#24`).
- **Novo módulo de backend (`src/staff_training.py`) e integração no worker (`src/bot.py`) e API (`src/web.py`):**
  - `StaffTrainingStore` persiste por perfil o plano do operador (`staff_training_plan.json`, **desligado por padrão `enabled=False`**) e o estado/histórico (`staff_training_state.json`).
  - Controle duplo de cooldown (`compute_skill_cooldown_remaining()`): combina o cronômetro ao vivo `#trainingCountdown` do jogo com a janela local `last_spent_at + cooldown_hours * 3600` (mínimo obrigatório de 24h para `#24` Hangar PAX), evitando abrir `staff.php` à toa durante o cooldown (`should_poll_training_now()`).
  - Motor de decisão por prioridade (`select_next_training_target()`): respeita ordem de prioridade, nível alvo opcional (`target_level`), reserva mínima de pontos (`min_points_reserve`), limite por ciclo (`max_spends_per_cycle`), `dry_run`, conferência de saldo/nível pós-clique e notificação no Telegram.
  - Endpoints autenticados em `src/web.py`: `GET /api/staff/training`, `POST /api/staff/training` e `POST /api/staff/training/refresh` (protegidos por `X-AM4: 1` e token na LAN).
- **Nova aba `07/ Treinamento` (`assets/web/index.html` `?v=20261206a`, `assets/web/js/cockpit120.js`, `assets/web/css/cockpit120.css`):**
  - 4 KPIs (Pontos disponíveis, Automação, Próximo alvo/status, Última leitura), preset em 1 clique **«Focar só em Hangar PAX (24h)»**, filtro pelas 5 categorias, reordenação de prioridade (`↑`/`↓`), nível alvo e intervalo por habilidade, botão de leitura ao vivo e tabela de histórico, integrado à Paleta `Ctrl+K` e à barra inferior mobile (6 abas, `0px` de overflow).
- **Correção ao vivo do `#trainingCountdown` e cronômetro regressivo (`src/staff_training.py`, `assets/web/js/cockpit120.js`, `?v=20261206b`):**
  - Corrigida a busca de `#trainingCountdown` em `READ_TRAINING_JS` (no DOM real do AM4, `#trainingCountdown` é irmão de `.train-box` dentro do container pai, e não filho direto de `.train-box`), garantindo leitura fiel de `cooldown_text`, `cooldown_seconds` e `next_available_at`.
  - Adicionado contador regressivo ao vivo (1 s) e horário exato de liberação (`Libera às HH:MM`) nos cards de **Automação**, **Hangar PAX (24h)** e na linha da habilidade em `07/ Treinamento`.
- **Validação:** `tests/test_staff_training.py` + suíte UI/layout (`58/58` pytest aprovados), `node --check`, `ruff check`, `compileall`, e teste E2E ao vivo em Chrome headless (`1440px`, `390px` e `360px`, `0px` de overflow, `0` erros de console JS e persistência validada do preset Hangar PAX 24h).

## 2026-12-04 — Reformulação completa do layout mobile (`≤ 800px`) e correção de overflow em Compra de Aeronaves

- **Layout mobile nativo e sem overflow horizontal (`assets/web/css/cockpit120.css`, `assets/web/index.html` `?v=20261204a`, `viewport-fit=cover`):**
  - **Overflow eliminado em `#purchaseView`:** `.c120-purchase-wrap { grid-template-columns: minmax(0, 1fr); }` e `min-width: 0` nos cards/etapas eliminaram todos os **122–123 elementos vazando** para fora da viewport em `390px` e `360px` (`0` elementos em overflow nas 7 telas auditadas).
  - **Cabeçalho compacto + barra fixa inferior (tab bar):** a barra lateral no mobile foi convertida em uma barra superior compacta (logo `AM04`, estado e 3 botões de comando) combinada com uma **barra fixa de 5 abas no rodapé** (`Visão geral`, `Parâmetros`, `Rotas`, `Hubs`, `Compra`) com suporte a `env(safe-area-inset-bottom)`, liberando os KPIs acima da dobra.
  - **Legibilidade e ergonomia touch:** controles de formulário em `16px` (evita zoom automático no iOS ao focar), alvos de toque `≥ 40px`, linhas de texto/select em `Parâmetros` com largura total, logs com quebra em 2 linhas (`line-clamp: 2`, expansíveis ao toque), barra de pílulas/sub-abas em `Hubs` com rolagem horizontal fluida e grids balanceados de 2 colunas em `Rotas`, `Hubs` e `Compra` (com último card ímpar ocupando a linha inteira).
- **Validação:** auditoria automatizada de overflow em `390px` e `360px` (`0` erros em todas as 7 telas), **51/51** testes pytest de UI/layout/capturas aprovados, `ruff check`, `compileall`, smoke test ao vivo do `WebDashboard` e regeneração das capturas web (`scripts/screenshots.py --web-only`).

## 2026-12-04 — Correção da criação automática de rotas pós-entrega (`TimeoutException` em `#rDetails` + isolamento por aeronave)

- **Causa raiz corrigida em `src/fleet.py` (`create_routes`):**
  - O bloco de roteamento pós-entrega (G3/G4) chamava `bot.ajax("route_research_route.php?...", "rDetails")` antes de qualquer busca popular `#resResult`/`#rDetails`, disparando `TimeoutException` (20 s) em todos os ciclos e abortando a criação de rotas para todas as aeronaves estacionadas (`PP-283`, `PP-284`, etc.).
  - Substituída a dependência de `#rDetails` por `research_details(bot, hub_id, p_dest)` (fetch em DOM destacado), alinhado o parsing aos campos reais (`capable_aircraft_ids`, `occupied`, `observed_daily_demand`, `runways`, `event_demand_boosted`) e adicionado `_planned_route_distance_km()` (usando `getDistance` de `window.airportIconData` com fallback em `native_demand.sqlite3`) para preencher a distância exata da rota planejada.
  - Garantida a leitura de `parked_specs()` e seleção de `#hubSelect` no hub de entrega sempre que houver plano em `PostDeliveryRoutingStore` (mesmo com `route_stopover=off`).
  - Adicionado isolamento por aeronave (`try/except` de erros temporários Selenium) dentro do loop `for aircraft in parked:` para que uma aeronave problemática (ex.: jato VIP/Charter ou erro pontual de DOM) nunca bloqueie a criação de rotas das demais estacionadas.
- **Validação:** novo teste unitário `test_create_routes_uses_research_details_for_post_delivery_and_isolates_errors` em `tests/test_autonomous_aircraft_order.py`, suíte pytest de rotas/G4, `ruff check`, `compileall` e smoke test ao vivo do `WebDashboard` aprovados.

## 2026-12-03 — Conciliação tardia de entrega em frota ativa e compras autônomas G4 contínuas com pedido em entrega

- **Conciliação de entrega após 120 s e para aeronaves já em operação (`src/investment_journal.py`, `src/assisted_aircraft_order.py`):**
  - `InvestmentJournal.observe_checkout_aircraft()` agora permite correlacionar o `aircraft_id` único pela matrícula (`baseline["registration"]`) mesmo após 120 s (e com outras alterações na frota) quando o débito isolado do checkout (`observed_checkout_debit_at`) já foi comprovado nos primeiros 120 s — preservando integralmente a regra estrita dentro da janela imediata e sem débito.
  - `InvestmentJournal.transition()` / `_confirmed()` e `AssistedAircraftOrder._read_delivery()` passaram a aceitar `source="game_active_fleet_and_debit"` como fallback seguro quando a aeronave já saiu de `Parked`, não consta em `Pending`, aparece ao vivo na frota da companhia com a matrícula exata e já possui rota ativa registrada em `RouteRegistry` após o envio (resolvendo o travamento de `PP-282` em `UNKNOWN` e marcando seu plano pendente em `PostDeliveryRoutingStore` como `routed`, além de encerrar o ciclo em `finish_cycle()`).
  - `reconcile_submitted_aircraft()` e `_resolve()` continuam conciliando pedidos `UNKNOWN` com `observed_checkout_debit_at` confirmado mesmo após 15 min (`MAX_WINDOW`) e sem `observed_aircraft_id` prévio.
- **Gate G4 não bloqueia mais novas compras quando o pedido anterior já teve débito comprovado (`src/autonomous_aircraft_order.py`, `src/assisted_aircraft_order.py`, `src/investment_journal.py`):**
  - Pedidos sem `observed_checkout_debit_at` (resultado incerto de checkout) continuam bloqueando estritamente (`intencao_anterior_pendente`) para evitar compra duplicada.
  - Quando todos os pedidos em entrega já têm `observed_checkout_debit_at` comprovado (caixa já debitado e vaga já reservada no jogo, além de contabilizados em `acquired_24h` e `spent_24h`), o Gate G4 segue avaliando e comprando novas aeronaves sempre que houver vaga livre no hangar, caixa livre e margem nos limites de 24h (`approve_in_cycle(..., ignore_debit_verified_in_delivery=True)` e `claim_submission(..., allow_debit_verified_in_delivery=True)` exclusivamente em `allow_autonomous=True`).
  - Todas as rotas de intenções em entrega e de `PostDeliveryRoutingStore().awaiting()` são automaticamente excluídas de `occ_ids` na triagem de 2 estágios para nunca comprar duas aeronaves para a mesma rota.
- **Alinhamento ao schema real de `validated_detail()`, `#hubSelection` e chaves do diário no Gate G4 (`src/autonomous_aircraft_order.py`):**
  - Corrigida a leitura dos campos reais devolvidos por `observe_routes()` / `validated_detail()` (`observed_daily_demand`, `origin_runway_ft`/`destination_runway_ft`, `event_demand_boosted is True`, distância do candidato e fallback de `company_id` via `_verify_observation_company()`).
  - Atualizado `match_delivery_hub_id()` para consultar o nome do hub em `HubRegistry` (`"Dubai, United Arab Emirates"` etc.), normalizando acentos e casando opções reais de `#hubSelection` mesmo sem código IATA no rótulo (ignorando opções `disabled`).
  - Adicionado `_journal_used_pairs()` para excluir da triagem pares `(origin_id, destination_id)` cuja `intent_key` já está permanentemente ocupada no `InvestmentJournal` (inclusive ordens `CONFIRMED` cujas aeronaves foram operadas em outra rota), evitando colisão `plano_da_intencao_divergente`.
- **Validação e implantação autorizada (`melhorias120-g4e-arm64`):** testes em `tests/test_autonomous_aircraft_order.py`, `ruff check`, `compileall` e smoke test ao vivo do `WebDashboard` aprovados. No Raspberry Pi, `PP-282` (`aircraft_id=26260245`) conciliou automaticamente para `CONFIRMED` (`awaiting_delivery_count=0`, `post_delivery_plans=0`).

## 2026-12-03 — Executor Autônomo de Compra de Aeronaves (Gate G4) e roteamento pós-entrega automático

- **Novo coordenador Gate G4 (`src/autonomous_aircraft_order.py`) + extensão controlada em `src/assisted_aircraft_order.py` (`allow_autonomous=True`):**
  - Pipeline de 8 estágios com falha fechada: (1) opt-in explícito (`planning_enabled=on`, `mode=autonomous`, `auto_buy_aircraft=on`, `autobuy_aircraft=off`); (2) diário idempotente (`InvestmentJournal`) sem intenções pendentes e dentro dos limites de 24h (`max_acquisitions_per_day`, `max_daily_spend`); (3) hangar ao vivo (`>= 1` vaga) e caixa livre conservador (`saldo - cash_reserve - MaintenanceLedger`); (4) resolução exata de modelo (`goal_model`/`aircraft_model`) e motor (`engine_preference` via `EngineCatalogRegistry`); (5) triagem SQLite em 2 estágios excluindo rotas ocupadas e eventos; (6) revalidação ao vivo no jogo (`observe_routes`) exigindo 0 aviões na rota e sem evento de demanda; (7) mapeamento único do hub de entrega (`read_order_hub_options`) + cotação real em 2 passagens (`probe_aircraft_order`, incluindo ajuste de cabine Y/J/F) dentro de `max_single_investment`, `max_cycle_spend`, `max_daily_spend` e `max_payback_days`; (8) modo `dry_run` (simulação sem gasto) ou execução real idempotente via `execute_assisted_g3_on_worker(..., allow_autonomous=True)` com conferência de extrato, registro pós-entrega e alerta no Telegram.
- **Roteamento pós-entrega automático (`src/fleet.py`):** `create_routes()` agora consulta `PostDeliveryRoutingStore` ao encontrar uma aeronave entregue em `Parked` e prioriza abrir exatamente a rota planejada no G3/G4 (marcando o plano como `routed`), com fallback seguro caso indisponível.
- **Integração no ciclo, API e UI (`src/bot.py`, `src/web.py`, `assets/web/js/cockpit120.js`, `?v=20261203h`):**
  - `Bot._cycle()` aciona `evaluate_and_execute_autonomous_aircraft(self)` somente quando `is_autonomous_g4_enabled(self.config)` é verdadeiro (custo zero quando desligado).
  - `GET /api/investment/orders` expõe `autonomous_g4` (`enabled` e `last_status`), exibido no card **Política de Compra** como `Auto: ON (G4)` / `Auto: OFF` e o motivo legível da última avaliação.
- **Validação e implantação autorizada (`melhorias120-g4-arm64`):** nova suíte `tests/test_autonomous_aircraft_order.py`, testes de política/UI/G3 (`82 passed`), `node --check`, `ruff check`, `compileall` e E2E em Chrome headless real aprovados; corrigido o alinhamento da barra superior em resoluções `≤ 1360px` (`cockpit120.css` `?v=20261203h`). Publicado na **`main`** (`e45b2b7`) e implantado no Raspberry Pi com auditoria completa de **105/105 arquivos** (`src/` + `assets/web/`, sincronizando também `owned_delivery_coverage.py`, `staff_advisor.py`, `stopover_research.py` e `two_stage_screening.py` com SHA-256 100% idêntico), `healthy`, 0 reinícios, `usage_24h` ao vivo (`acquired_count=1`, `spent_usd=216929503`, `awaiting_delivery_count=1`), `HTTP 403` sem token na LAN e 2 imagens AM4 no Portainer (`melhorias120-g4-arm64` ativa + `melhorias120-efb-arm64` rollback). Compras autônomas permanecem desligadas (`auto_buy_aircraft=off`) até o operador marcar o checkbox na UI.

## 2026-12-03 — Contador de aquisições 24h (`X / Máx`) e gasto 24h no card Política de Compra

- **`src/web.py` (`GET /api/investment/orders`):** passou a consultar `InvestmentJournal.read_existing(since=time.time() - 86400)` e retornar o bloco `usage_24h` (`acquired_count`, `spent_usd`, `awaiting_delivery_count`).
- **`assets/web/js/cockpit120.js` (`#purchaseView`, `?v=20261203g`):** card **Política de Compra** agora exibe explicitamente **`Adquiridas (24h): X / Y`**, badge **`Auto: ON / OFF`** e **`Gasto 24h: US$ ... / US$ ...`** junto ao teto unitário.
- **Validação:** `node --check`, `ruff check`, `compileall`, 30 testes pytest (incluindo `usage_24h` em `tests/test_melhorias_120.py`) e E2E em Chrome headless real aprovados.

## 2026-12-03 — Redesign da UI Web: Sistema Visual Avionics / EFB (Cabine Escuro & Despacho Claro)

- **Nova identidade visual Avionics / EFB (`assets/web/css/cockpit120.css`, `assets/web/index.html` `?v=20261203f`):**
  - Substituído o visual neon verde-ácido e a grade de fundo por superfícies em grafite fosco (`#0c0f14` / `#151a22`), linhas estruturais de 1 px, tipografia tabular (`tabular-nums`), barras de telemetria segmentadas estilo EICAS (marcas de 25%) e cartão financeiro sóbrio com acento esmeralda instrumental (`#22c58b`).
  - Adicionado modo **Despacho (Claro)** completo (`html[data-theme="light"]`) com alternância instantânea na barra superior e persistência em `localStorage` (`am4_efb_theme`).
  - Cabeçalhos compactados em grid (`hero` / `settings-hero`) liberando ~35–40% de área útil acima da dobra e unificando switches em formato pílula moderna.
- **Ícones SVG técnicos, relógio UTC/Local e paleta `Ctrl+K` (`assets/web/js/cockpit120.js`):**
  - Removidos todos os emojis do sistema operacional em toda a UI (sidebar, 6 KPIs, 7 abas de Parâmetros, cards de configuração, Conta & Acesso, Central de Compra G3 e barra de Hubs) e substituídos por ícones SVG geométricos finos (`1.65px` stroke).
  - Adicionado **relógio de voo ao vivo (`UTC` + `LOC`)** em todas as barras superiores.
  - Implementada **Paleta de Comandos (`Ctrl+K` / `⌘K` + botão `Comandos`)** com busca instantânea e navegação por teclado (`↑↓`, `Enter`, `Esc`) para todas as 6 seções, 7 abas de Parâmetros, 7 acordeões de Hubs e comandos diretos do bot (`Iniciar`, `Parar`, `Verificar agora`, `Alternar tema`).
- **Validação e implantação autorizada:** `node --check`, 51/51 testes de UI (`test_interface_v2`, `test_compact_layout`, `test_settings_workspace`, `test_translation_coverage`, `test_hubs_dashboard_ui`, `test_melhorias_120`, `test_screenshots`), `ruff check`, `compileall`, teste E2E interativo em Chrome real (0 erros JS, `Ctrl+K` e modo Claro/Escuro verificados) e **15 screenshots web regeneradas** e revisadas visualmente. Publicado na **`main`** e implantado no Raspberry Pi (`airlinemanager4botweb:melhorias120-efb-arm64`, somente serviço `am4bot`, `healthy`, 0 reinícios, `state=Em execução`, SHA-256 conferido em 6 arquivos, HTTP `403` sem token na LAN e exatamente 2 imagens AM4 no Portainer).

## 2026-12-03 — Reorganização completa do `README.md` e criação de `docs/REFERENCIA_CONFIGURACOES.md`

- **`README.md` reestruturado:** enxugado e reorganizado de ~485 para ~195 linhas, com sumário limpo, tabela de funcionalidades, início rápido focado no fluxo web (`03/ Parâmetros → 🔐 Conta & Acesso` para Docker, Raspberry Pi/Ubuntu, Windows e manual), galeria das 20 capturas (respeitando 100% de `test_screenshots.py` e `test_translation_coverage.py`), tabela completa de referências para todos os guias em `docs/` e tabela de arquivos de configuração.
- **`docs/REFERENCIA_CONFIGURACOES.md` criado:** concentra a referência detalhada campo a campo das 7 abas, motorização, política de rotas/duplicidades/decolagens, saldo em tempo real, múltiplos perfis e comando de pesquisa histórica DuckDB/SQLite, evitando perder qualquer informação técnica ao limpar o `README.md`.

## 2026-12-03 — `README.md` e `docs/MANUAL_OPERACAO.md` atualizados para acesso direto pelo painel web

- **`README.md` atualizado:**
  - Instruções de **Docker**, **Raspberry Pi / Ubuntu**, **Windows** e **Linux/macOS manual** atualizadas para colocar o cadastro de e-mail/senha (e Telegram) direto em **`03/ Parâmetros → 🔐 Conta & Acesso`** como caminho principal (mantendo o terminal/desktop como alternativas).
  - Seção **Painel web e operação contínua** atualizada explicando o novo comportamento de primeiro acesso em **`IDLE`** sem credenciais (com `headless = on`), orientação para eventual CAPTCHA no 1º login e acesso LAN (`host = 0.0.0.0` + `token`).
  - Alinhadas as menções aos novos padrões (`reroute_duplicates = on` e `block_duplicate_departures = on`).
- **`docs/MANUAL_OPERACAO.md` atualizado:** adicionada nota sobre a espera limpa em `IDLE` no primeiro boot sem credenciais na seção 2.

## 2026-12-03 — Proteção de primeiro acesso em modo `headless` sem credenciais

- **Inicialização segura em máquina nova (`src/bot.py`):**
  - Adicionado `_has_saved_session()` e flag `_awaiting_credentials`: quando `headless = on` e ainda não há credenciais salvas em `secrets.ini` nem sessão persistente em `chrome_session`, `Bot._run()` não abre o Chromium em vão nem entra em `BotState.ERROR` / loop de reinício do `AutoRestart` — registra aviso claro apontando para **`03/ Parâmetros → 🔐 Conta & Acesso`** e permanece limpo em `IDLE`.
  - Em `Bot._login()` (e `_ensure_session()`), recarrega `secrets.ini` antes de autenticar; se a sessão salva tiver expirado e não houver credenciais em modo `headless`, retorna imediatamente para `IDLE` sem ficar 5 minutos travado esperando login manual em janela invisível (mantendo 100% da restauração de sessão quando válida e do login manual quando `headless = off`).
- **Orientação na UI (`src/web.py`):** ao salvar o login pela aba `🔐 Conta & Acesso` com o bot parado, a mensagem de confirmação orienta a clicar em **Iniciar** no topo do painel.
- **Validação:** novo teste unitário `test_headless_without_credentials_or_session_waits_cleanly_in_idle` em `tests/test_melhorias_120.py`, `ruff check`, `compileall` e smoke test ao vivo em perfil zerado (`bot.start()` → `IDLE` imediato + `WebDashboard` HTTP `200`).

## 2026-12-03 — Sincronização das configurações operacionais do bot em `config/defaults.ini` para a `main`

- **Padrões atualizados em `config/defaults.ini` (e `src/settings_schema.py`):**
  - `[settings]`: `fuel_price_good = 800`, `co2_price_good = 180`, `fuel_quantity_buy = 99999999`, `co2_quantity_buy = 99999999`, `market_max_spend_pct = 45`, `check_hours_min = 10`, `route_max_distance_big = 21000`, `aircraft_model = A380-800`, `engine_preference = name:Trent 972`, `goal_model = A380-800`.
  - `[options]`: `headless = on`, `start_on_launch = on`, `block_duplicate_departures = on`, `reroute_duplicates = on`, `autobuy_aircraft = off`, `goal_invest = off`, `auto_hangar = off`, `collect_engine_catalog = on` (e `OPTION_DEFAULTS` em `src/settings_schema.py` alinhado).
  - `[investment]`: `planning_enabled = on`, `mode = autonomous`, `aircraft_budget_mode = available_cash`, `max_single_investment = 230000000`, `max_daily_spend = 230000000`, `max_cycle_spend = 230000000`, `max_acquisitions_per_day = 1` — mantendo com segurança `auto_buy_aircraft = off` e `auto_buy_hub = off`.
  - **Excluídos intencionalmente (nenhum dado pessoal/acesso):** `[web] host` mantido em `127.0.0.1`, login/credenciais ausentes (`secrets.ini`), `summary_hour = 9` e todas as opções `telegram_*` preservadas nos padrões neutros do repositório.
- **Testes e execução ao vivo:** suíte completa `pytest` aprovada (**2.611 aprovados, 2 pulados, 0 falhas** após alinhar testes de padrões e isolamento de fixtures em `tests/`), `ruff check` e `compileall` limpos, e smoke test ao vivo do `WebDashboard` em perfil limpo validando HTTP 200 e todos os novos valores padrão.

## 2026-12-03 — Documentação completa, Manual de Operação, 15 screenshots atualizadas e publicação na `main`

- **Manual de Operação criado (`docs/MANUAL_OPERACAO.md`):** guia prático completo cobrindo arquitetura e segurança (`secrets.ini` `0600`), primeiro acesso pela UI (`🔐 Conta & Acesso`), operação diária aba por aba, organização das 7 abas de Parâmetros, passo a passo da Central de Compra G3 (`06/ Compra de Aeronaves`), detecção automática de Chat ID no Telegram, otimizações de performance/comandos Docker no Raspberry Pi e FAQ.
- **`README.md` atualizado:** links rápidos no cabeçalho para o Manual de Operação e demais guias, lista de funcionalidades atualizada (Cockpit 120%, Central de Compra G3, 7 abas de Parâmetros, Conta & Acesso segura, aceleração do ciclo) e todas as novas capturas incorporadas.
- **15 screenshots web regeneradas (`scripts/screenshots.py --web-only`):** script atualizado com dados sintéticos seguros (zero credenciais ou dados reais) gerando todas as telas atuais, incluindo `web-compra-aeronaves.png`, `web-config-conta.png`, `web-config-legado.png`, `web-hubs.png` (Cockpit 120% + menus retráteis) e as 5 abas organizadas de Parâmetros.
- **Publicação autorizada em `main`:** todas as entregas validadas da branch `codex/autonomia-a0-a1-20261122` incorporadas e enviadas para `origin/main` (com `codex/autonomia-a0-a1-20261122` também sincronizada).

## 2026-12-03 — Aba segura `🔐 Conta & Acesso` em Parâmetros + detecção automática de Chat ID do Telegram (`melhorias120-conta-arm64`)

- **Backend seguro de credenciais (`src/config.py`, `src/notify.py`, `src/web.py`):**
  - `AppConfig`: adicionados `set_telegram(bot_token, chat_id)` e `clear_telegram()` com escrita atômica privada (`0600`) em `secrets.ini`, preservando `[login]` e `[web]`.
  - `notify.py`: adicionado `discover_chats(token)` (stdlib `urllib`, `getMe` + `getUpdates`) que descobre as conversas recentes do bot do Telegram e retorna lista de `chat_id`s com nome/tipo/@username sem expor o token.
  - `web.py`: criados `GET /api/account/secrets-status` (retorna apenas status mascarado — nunca senha ou token em texto puro), `POST /api/account/credentials` (protegido por `X-AM4: 1` e token/cookie, preserva senha/token existente se deixados vazios, atualiza `bot.telegram` em memória sem reiniciar) e `POST /api/account/telegram-detect-chat`.
- **Nova aba `🔐 Conta & Acesso` em `03/ Parâmetros` (`assets/web/js/cockpit120.js`, `assets/web/css/cockpit120.css`, `assets/web/index.html`):**
  - Card **Conta do Jogo (AM4)** com e-mail, campo de senha oculta (`type="password"`, `autocomplete="new-password"`, botão `👁` opcional e limpeza imediata do campo após salvar) e botão `Esquecer login`.
  - Card **Bot do Telegram & Chat ID** com Bot Token oculto, campo Chat ID, assistente **`🔍 Detectar Chat ID pelo bot`** (com botão `Usar este ID` em cada conversa encontrada), `Salvar Telegram` e `Enviar teste`.
- **Validação local (96 testes pytest + Ruff + Chrome headless) e implantação no Raspberry Pi (`airlinemanager4botweb:melhorias120-conta-arm64`):**
  - Chrome headless validou as 7 abas de Parâmetros, salvamento seguro da conta do jogo com limpeza automática da senha e 0 erros de console JS.
  - Implantada somente no serviço `am4bot` (`healthy`, 0 reinícios, SHA-256 conferido em 6 arquivos), removida a imagem sobressalente antiga (mantendo exatamente 2 imagens AM4 no Portainer) e validados ao vivo `GET /api/account/secrets-status` (sem vazamento) e `POST /api/account/telegram-detect-chat`.

## 2026-12-03 — Aba dedicada `🏛️ Legado` em Parâmetros, validação real de performance e limpeza de imagens Docker (`melhorias120-legado-arm64`)

- **Separação completa do fluxo legado (`assets/web/js/cockpit120.js`, `assets/web/index.html`):**
  - Criada a 6ª aba visual **`🏛️ Legado`** dentro de `03/ Parâmetros` reunindo: Compra Legada de Aeronaves (`autobuy_aircraft`, `save_for_goal`, `goal_invest`), Modelos & Preço do Modo Legado (`goal_model`, `aircraft_model`, `aircraft_max_price`) e Opções Experimentais (`experimental_id_batch_depart`), mantendo 100% de compatibilidade de salvamento via `/api/settings`.
  - Aba `✈️ Aeronaves` ficou limpa (atalho para `06/ Compra de Aeronaves` + `⚙️ Motorização & Catálogo`), `⚙️ Opções` sem opções experimentais e `06/ Compra de Aeronaves` sem o toggle legado (exibindo alerta condicional com botão 1-clique somente se a compra legada estiver ligada).
  - Atualizado *cache-busting* para `?v=20261203d`.
- **Validação real de performance medida no Raspberry Pi 4 (logs vivos):**
  - Tempo até decolagem caiu de **+7 min 22 s para +1 min 37 s** (~4,5× mais rápido).
  - Seleção de escalas caiu de **~283 s para 0,211 s**; etapa final completa (escalas + ingestão + finanças + staff) fechou em **20 s**.
  - Ciclo completo com pesquisa caiu de **~7 min 40 s para 3 min 13 s** (e ciclos intermediários sem pesquisa rodam em ~1 min 50 s); CPU do `am4bot` caiu de **121–131% para ~51%**, RAM estável em **481 MiB**; `/api/investment/screening` em cache em **0,010 s** (10 ms).
- **Validação Chrome real + limpeza no Portainer/Docker:**
  - Chrome headless validou todas as 6 abas de Parâmetros (incluindo `🏛️ Legado`), `#purchase` (salvamento HTTP 200) e `#hubs` com **0 erros de console JS**; `node --check` e 20 testes pytest aprovados.
  - Implantada `airlinemanager4botweb:melhorias120-legado-arm64` no Raspberry Pi e removidas as 14 tags antigas não utilizadas de `airlinemanager4botweb:*` (mantendo apenas a imagem ativa + 1 rollback `melhorias120-ui-fast4-arm64`, sem tocar em nenhum outro serviço).

## 2026-12-03 — Correção do salvamento da política na Central de Compra (`melhorias120-ui-fast4-arm64`)

- **Causa raiz corrigida em `assets/web/js/cockpit120.js` e `assets/web/index.html`:**
  - `POST /api/investment/policy` exige exatamente os 18 campos editáveis de política (`set(values) == fields`). O payload anterior copiava chaves somente-leitura retornadas por `InvestmentPolicy.report()` (`valid`, `enabled`, `release_gate`, `execution_available`, `legacy_autobuy_aircraft`, `reasons`), disparando `"Política incompleta ou versão inválida"`.
  - Corrigido para enviar exatamente os 18 campos canônicos de política, removido o marcador duplicado em `Ajustes avançados` e atualizado *cache-busting* para `?v=20261203c`.
- **Validação real em Chrome headless + Raspberry Pi (`airlinemanager4botweb:melhorias120-ui-fast4-arm64`):**
  - Clique real no botão `💾 Salvar configuração de compra` em Chrome headless retornou sucesso (`"Configurações de compra e alertas no Telegram salvas com sucesso!"`) com 0 erros de console JS.

## 2026-12-03 — Correção DOM na Central de Compra e Parâmetros (`melhorias120-ui-fast3-arm64`)

- **Causa raiz corrigida em `assets/web/js/cockpit120.js` e `assets/web/index.html`:**
  - `makeField()` usava `Object.assign(inp, { list: "pModelDatalist" })`, mas `HTMLInputElement.prototype.list` é somente-leitura no DOM dos navegadores (`TypeError`), abortando `mountPurchaseView()` antes de renderizar os cartões em `#purchaseAppRoot`. Corrigido para `inp.setAttribute("list", ...)`, com `renderKpis()` imediato e isolamento por `try/catch` em `boot()`.
  - `extractRowKey()` passou a consultar `[id^="f_"]` primeiro para capturar também os switches (`<label class="switch" id="f_...">`), garantindo agrupamento de 100% dos 81 parâmetros nas 5 abas.
  - Adicionado *cache-busting* `?v=20261203b` em `cockpit120.css` e `cockpit120.js`.
- **Validação real em Chrome headless + Raspberry Pi (`airlinemanager4botweb:melhorias120-ui-fast3-arm64`):**
  - Chrome headless validou **0 erros de console JS**, `#purchase` com 4 KPIs + 3 cards de modo + 3 seções + botão Salvar, `#parameters` com 3 cards temáticos e 100% das descrições inline nas 5 abas (`13/13`, `20/20`, `11/11`, `18/18`, `19/19`) e `#hubs` com 7 acordeões + Cockpit 120%.

## 2026-12-03 — Avisos Telegram na compra, aceleração do bot, Parâmetros organizados e Central de Compra (`melhorias120-ui-fast2-arm64`)

- **Avisos no Telegram ao comprar aeronaves:**
  - `src/assisted_aircraft_order.py`: adicionado `_notify_aircraft_purchase()` enviando alerta PT-BR (`category="aircraft"`) com modelo, matrícula, hub, rota planejada, cabine `Y/J/F`, custo e confirmação de débito/entrega tanto em `execute_assisted_g3_on_worker()` quanto na transição para `CONFIRMED` em `reconcile_submitted_aircraft()`.
  - Ativado `options.telegram_aircraft = on` no Raspberry Pi (mantendo `telegram = on` e compras autônomas/legadas desligadas).
- **Otimizações de velocidade medidas em produção no Raspberry Pi 4:**
  - `src/stopover_research.py` e `src/game_observations.py`: criado `select_next_subject()` (seleção hub-first com `bisect_left`, regex pré-compilada e teto `budget_seconds=25.0`), eliminando o loop cartesiano de ~3,94 milhões de iterações por ciclo — tempo de seleção caiu de **~283 s para 0,211 s** (~1.340× mais rápido).
  - `src/bot.py`: reordenado `_cycle()` para executar `_depart_all` e `_check_market` imediatamente após `manage_fleet` (antes da pesquisa em segundo plano) e aplicado throttle de 10 min (`_RESEARCH_INTERVAL_SECONDS=600.0`) aos coletores pesados de pesquisa Selenium.
  - `src/two_stage_screening.py` e `src/web.py`: pré-ranking SQL na triagem nativa + consulta ao cache TTL de 300 s antes de `RouteRegistry().snapshot()`, derrubando respostas em cache de `/api/investment/screening` de **9,89 s para 0,010 s** no Raspberry Pi.
- **Refino de UI, Parâmetros organizados e Nova Central de Compra de Aeronaves:**
  - `assets/web/index.html`, `assets/web/css/cockpit120.css`, `assets/web/js/cockpit120.js` e `src/web.py`:
    - Nova seção **`06/ Compra de Aeronaves`** (`#purchaseView`) com 4 KPIs no topo (Caixa Livre, Hangar PAX, Política e toggle 1-clique do Telegram), configuração simplificada (3 cards de modo, campos essenciais, ajustes avançados recolhidos), assistente G3 em 3 passos (1. Selecionar rota Top-10 e cabine → 2. Validar/cotar no jogo somente leitura → 3. Confirmar e comprar 1 unidade) e tabela de pedidos recentes (`GET /api/investment/orders`, `POST /api/admin/assisted-order-prepare`).
    - Aba **Parâmetros** reorganizada automaticamente em cards temáticos por aba com barra de busca instantânea, descrições inline visíveis, botão `💾 Salvar agora` no banner de pendências e atalho direto para a Central de Compra na aba Aeronaves.
    - Indicador em tempo real da etapa atual do worker (`#workerStep`) na barra lateral e atalho `Cotar G3` no Cockpit 120%.
- **Validação local e ao vivo no Raspberry Pi (`airlinemanager4botweb:melhorias120-ui-fast2-arm64`):**
  - `node --check assets/web/js/cockpit120.js`, `ruff check`, `compileall`, **117 testes direcionados aprovados** e smoke test local do servidor web (HTTP 200 em 6 rotas).
  - Contêiner `airlinemanager4botweb-am4bot-1` atualizado (`healthy`, 0 reinícios, SHA-256 conferido em todos os 9 arquivos), HTTP `403` sem token, HTTP `200` em todas as rotas (`SCREENING` em cache `0,010 s`, `ORDERS` `0,110 s`, `PP-282` exibido em entrega com débito confirmado).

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
