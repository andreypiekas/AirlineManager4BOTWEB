# Referência de Configurações — AM/04 Torre de Controle

Guia detalhado de cada parâmetro, aba, política de decolagem/rotas, perfis múltiplos e pesquisa histórica do **AirlineManager4BOTWEB**.

Para o passo a passo operacional do dia a dia, consulte o [Manual de Operação](MANUAL_OPERACAO.md).

---

## Sumário

1. [Barra lateral e indicadores](#1-barra-lateral-e-indicadores)
2. [Aba Mercado](#2-aba-mercado)
3. [Aba Frota](#3-aba-frota)
4. [Aba Aeronaves e Legado](#4-aba-aeronaves-e-legado)
5. [Aba Opções](#5-aba-opções)
6. [Aba Telegram](#6-aba-telegram)
7. [Aba Conta & Acesso](#7-aba-conta--acesso)
8. [Controle de rotas, duplicidades e decolagens](#8-controle-de-rotas-duplicidades-e-decolagens)
9. [Saldo em tempo real no painel](#9-saldo-em-tempo-real-no-painel)
10. [Perfis de diferentes companhias](#10-perfis-de-diferentes-companhias)
11. [Pesquisa histórica de rotas (DuckDB / SQLite)](#11-pesquisa-histórica-de-rotas-duckdb--sqlite)

---

## 1. Barra lateral e indicadores

### Barra lateral
- **Perfis** — Cada perfil usa uma conta, configurações, dados e sessão do navegador independentes.
- **Conta** *(desktop)* — Credenciais de acesso ao Airline Manager. Deixe em branco para fazer login manualmente no Chrome. No painel web, use **`03/ Parâmetros → 🔐 Conta & Acesso`**.
- **Lembrar credenciais** — Armazena as credenciais no `secrets.ini` do perfil (`0600`).
- **Iniciar bot** — Abre o navegador e inicia os ciclos automáticos. Salve as configurações antes.
- **Parar bot** — Interrompe o bot após concluir a etapa atual e fecha o navegador.
- **Executar ciclo agora** — Executa imediatamente uma nova verificação, sem aguardar o intervalo.
- **Status** — Estado atual do bot, etapa ativa do worker, tempo para o próximo ciclo e informações de erro.
- **Aparência** *(desktop)* — Aparência clara, escura ou padrão do sistema.
- **Idioma** — Português brasileiro (`pt_BR`, padrão) ou inglês (`en`).

### Indicadores principais
- **Dinheiro** — Saldo, renda líquida estimada por dia e pontos da companhia aérea.
- **Reputação** — Reputação e campanhas ativas, que influenciam a ocupação dos voos.
- **Combustível** — Estoque de combustível, preço por 1.000 libras e limite de compra.
- **CO₂** — Estoque de CO₂, preço por 1.000 cotas e limite de compra.
- **Frota** — Aeronaves em voo, estacionadas e pendentes de entrega ou manutenção.
- **Meta** — Progresso financeiro e prazo estimado para adquirir a aeronave desejada.

---

## 2. Aba Mercado

- **Comprar combustível a ≤ \$** (`fuel_price_good`) — Compra combustível neste preço ou abaixo, mesmo que o histórico indique esperar (padrão: `800`).
- **Comprar CO₂ a ≤ \$** (`co2_price_good`) — Compra CO₂ neste preço ou abaixo, mesmo que o histórico indique esperar (padrão: `180`).
- **Estoque mínimo (%)** (`min_stock_pct`) — Abaixo deste nível, repõe os insumos mesmo que o preço esteja alto (padrão: `15`).
- **Estoque máximo (dias)** (`stock_days`) — Limita o estoque à previsão de consumo por dias. Zero permite encher completamente (padrão: `3`).
- **Gasto máximo (% do saldo)** (`market_max_spend_pct`) — Percentual máximo do saldo disponível acima da reserva por compra (padrão: `45`).
- **Intervalo mínimo (min)** (`cycle_min_minutes`) — Tempo mínimo entre verificações automáticas (padrão: `5`).
- **Intervalo máximo (min)** (`cycle_max_minutes`) — Tempo máximo entre verificações; pousos e preços podem antecipar o ciclo (padrão: `10`).
- **Percentil de compra (%)** (`buy_percentile`) — Compra nos percentis de preços mais baixos dos últimos dias (padrão: `10`).
- **Percentil excepcional (%)** (`excellent_percentile`) — Preço excepcional pode liberar compras maiores e repetidas na mesma meia hora. Zero desativa (padrão: `10`).
- **Histórico (dias)** (`history_days`) — Quantidade de dias usada na análise do histórico de preços (padrão: `3`).
- **Máx. combustível por compra** (`fuel_quantity_buy`) — Quantidade máxima por compra; valores altos como `99999999` liberam o limite do tanque.
- **Máx. CO₂ por compra** (`co2_quantity_buy`) — Quantidade máxima por compra; valores altos como `99999999` liberam o limite do tanque.
- **Compra inteligente com histórico de preços** (`smart_buy`) — Compra segundo os preços mais vantajosos do histórico.

---

## 3. Aba Frota

- **Reparar a partir de desgaste (%)** (`repair_wear_pct`) — Desgaste percentual a partir do qual deve reparar uma aeronave (padrão: `50`).
- **A-check quando restarem ≤ horas** (`check_hours_min`) — Horas restantes para iniciar a programação do A-check (padrão: `10`).
- **Reserva de caixa (\$)** (`cash_reserve`) — Valor protegido contra compras não essenciais, preservando a operação (padrão: `100000`).
- **Rota máxima para aeronave pequena (km)** (`route_max_distance`) — Distância máxima de rotas para aeronaves pequenas e médias (padrão: `2500`).
- **Rota máxima para aeronave grande (km)** (`route_max_distance_big`) — Distância máxima de rotas para aeronaves de grande porte (padrão: `21000`).
- **Pista mínima (pés)** (`route_min_runway`) — Comprimento mínimo da pista do aeroporto de destino (padrão: `5000`).
- **Vagas disponíveis no hangar** (`hangar_min_free`) — Quantidade de vagas que o bot tenta manter livres no hangar (padrão: `2`).
- **Rotas / pedidos por ciclo** (`fleet_actions_per_cycle`) — Limita novas rotas e pedidos de aeronaves por ciclo (padrão: `2`).
- **Oficina: retorno em até ≤ dias** (`seats_max_payback`) — Prazo máximo para recuperar o custo de melhorias e perda de receita durante a parada (padrão: `3`).
- **Reparar aeronaves desgastadas** (`auto_repair`) — Programa reparos das aeronaves que atingirem o desgaste definido.
- **Programar A-checks** (`auto_check`) — Programa a revisão quando restarem poucas horas.
- **Criar rotas para aeronaves estacionadas** (`auto_route`) — Cria rotas para aeronaves estacionadas sem rota.
- **Ampliar o hangar quando estiver cheio** (`auto_hangar`) — Compra expansão do hangar automaticamente (desligado por padrão).
- **Assentos executiva / primeira conforme a demanda** (`auto_seats`) — Distribui assentos Y/J/F conforme a demanda.
- **Melhorias: velocidade, combustível e CO₂** (`auto_mods`) — Avalia melhorias de desempenho na oficina.
- **Precificação ótima de passagens** (`optimal_ticket_pricing`) — Opcional (desligado por padrão): calcula tarifas acima do `Auto` quando vantajoso.

---

## 4. Aba Aeronaves e Legado

No painel web, o fluxo moderno de aquisição fica concentrado em **`06/ Compra de Aeronaves`** (política `[investment]` e assistente Gate G3). Os controles antigos de compra automática ficam isolados na aba **`🏛️ Legado`** dentro de **`03/ Parâmetros`** e vêm desligados por padrão (`autobuy_aircraft = off`, `goal_invest = off`).

### Motorização da aeronave (`engine_preference`)
Vale para o planejamento moderno, compra assistida G3 e fluxo legado:
- **Padrão do jogo (`default`):** preserva a escolha feita pelo jogo.
- **Mais rápido (`fastest`):** seleciona a opção com maior velocidade quando o formulário fornece velocidades comparáveis.
- **Menor consumo (`economical`):** seleciona a opção de menor consumo quando comparável.
- **Motor específico (`name:...`):** informe um nome único da variante, por exemplo `name:Trent 972` (padrão atual).

### Controles do modo legado (`🏛️ Legado`)
- **Comprar aeronaves** (`autobuy_aircraft`) — Compra automática legada (desligada por padrão para não conflitar com a nova política).
- **Economizar para uma aeronave desejada** (`save_for_goal`) — Ativa a estratégia de meta legada.
- **Permitir compras intermediárias antes da meta** (`goal_invest`) — Permite aquisições complementares antes da meta (desligado por padrão).
- **Modelo da compra automática** (`goal_model`) — Progressão automática (`auto`) ou modelo específico (padrão: `A380-800`).
- **Modelo fixo sem meta** (`aircraft_model`) e **Preço máximo sem meta** (`aircraft_max_price`).
- **Pesquisa de catálogo de motores** (`collect_engine_catalog`) — Coleta somente leitura de variantes de motor e preços (ligada por padrão).

---

## 5. Aba Opções

- **Campanha de reputação (1-4)** (`marketing_campaign`) e **Duração (h)** (`marketing_hours`, padrão `8`).
- **Sincronizar saldo a cada (segundos)** (`cash_sync_seconds`) — Intervalo entre 30 e 600 segundos (padrão `60`) para conferir saldo real enquanto o bot aguarda o próximo ciclo.
- **Decolar aeronaves** (`auto_depart`) — Decola aeronaves disponíveis em cada ciclo.
- **Bloquear decolagens com rotas duplicadas** (`block_duplicate_departures`) e **Despacho individual seguro** (`selective_depart`) — Ambos ligados por padrão.
- **Comprar combustível** (`autobuy_fuel`) e **Comprar CO₂** (`autobuy_co2`).
- **Campanhas de reputação** (`auto_marketing`), **Campanha ecológica** (`marketing_eco`) e **Ondas sincronizadas de marketing** (`marketing_sync_waves`).
- **Monitorar a lista de tarefas** (`auto_checklist`).
- **Iniciar o bot ao abrir** (`start_on_launch`) — Ligado por padrão; em modo `headless` sem credenciais nem sessão salva, aguarda limpo em `IDLE`.
- **Manter a sessão do navegador** (`keep_session`) — Preserva cookies e sessão persistente do Chromium.
- **Navegador em segundo plano (headless)** (`headless`) — Ligado por padrão; CAPTCHAs ainda exigem intervenção manual.
- **Reiniciar automaticamente após erro** (`auto_restart`) — Reinício automático com backoff crescente em caso de falha inesperada.
- **Simulação (sem gastos)** (`dry_run`) — Avalia ações em sessão autenticada preservando a companhia e gravando logs localmente.

---

## 6. Aba Telegram

Cada categoria de alerta em **`03/ Parâmetros → 📨 Telegram`** é independente e salva ao clicar, sem reiniciar o bot:

- **Chave geral** (`telegram`) — Liga/desliga todos os envios preservando os filtros individuais.
- **Erros e interrupções** (`telegram_errors`) e **Início e parada** (`telegram_status`).
- **Resumo diário** (`telegram_daily`) e **Horário do resumo** (`summary_hour`, padrão `9` na hora local).
- **Compras de aeronaves** (`telegram_aircraft`) — Alerta imediato na compra e confirmação de entrega (incluindo Gate G3).
- **Operação diária:** decolagens (`telegram_departures`), combustível (`telegram_fuel`), CO₂ (`telegram_co2`), rotas (`telegram_routes`), manutenção (`telegram_maintenance`), hangar (`telegram_hangar`), oficina (`telegram_workshop`), marketing (`telegram_marketing`), checklist (`telegram_checklist`) e simulação (`telegram_simulation`).
- **Planejamento e investimentos:** recomendações de expansão (`telegram_expansion`), resumo de investimentos (`telegram_investment_daily`) e eventos (`telegram_investment_events`).

---

## 7. Aba Conta & Acesso

Em **`03/ Parâmetros → 🔐 Conta & Acesso`**:
- **Conta do Jogo (AM4):** e-mail e senha oculta gravados em `secrets.ini` (`0600`), nunca retornados em texto puro pela API e limpos do formulário imediatamente após salvar.
- **Bot do Telegram & Chat ID:** Bot Token oculto, botão **`🔍 Detectar Chat ID pelo bot`** (`getMe` + `getUpdates` após enviar `/start` ou `oi` ao bot), salvamento imediato em memória e **`📨 Enviar teste`**.

---

## 8. Controle de rotas, duplicidades e decolagens

Consulte o guia completo em [Controle de Rotas e Decolagens](CONTROLE_ROTAS.md). Em resumo:

- **Troca de rotas repetidas:** o controle trata `DUB → GRU` e `GRU → DUB` como a mesma rota. Com `allow_duplicate_routes = off`, `analyze_duplicate_routes = on` e `reroute_duplicates = on` (padrões), o bot realiza no máximo uma troca real por ciclo após confirmar aeronave pousada, base própria em uma das pontas e ganho mínimo (`route_min_profit_gain_pct`).
- **Criação de rotas com escala (*stopover*):** quando `auto_route = on` e `route_stopover = on`, aeronaves estacionadas em base própria sem rota recebem busca por escala quando `route_max_distance_big` excede o alcance direto, respeitando pistas e autonomia de cada trecho.
- **Política de decolagens:** com `block_duplicate_departures = on` e `selective_depart = on`, duplicidades conhecidas são retidas enquanto demais aeronaves elegíveis decolam individualmente.

---

## 9. Saldo em tempo real no painel

O valor de **Dinheiro** é conferido automaticamente pela thread do worker enquanto aguarda o próximo ciclo (`cash_sync_seconds`), sem operações Selenium concorrentes com o painel web. O painel consulta o estado local a cada 2 segundos e exibe o horário da última leitura confirmada. Se o jogo impedir a atualização, o último valor conhecido é mantido sem falsificar a data da leitura.

---

## 10. Perfis de diferentes companhias

Cada perfil possui configurações, credenciais, dados, sessão do navegador e porta web independentes:

| Arquivos | Perfil principal | Demais perfis (`--profile <nome>`) |
| --- | --- | --- |
| Preferências | `config/settings.ini` | `profiles/<nome>/settings.ini` |
| Segredos | `config/secrets.ini` | `profiles/<nome>/secrets.ini` |
| Sessão do navegador | `config/session/` | `profiles/<nome>/session/` |
| Dados e registros | `data/` | `profiles/<nome>/data/` |

Para adicionar um novo perfil:
- **Desktop:** use **Perfis** na barra lateral ou inicie com `--profile companhia2`.
- **Linux:** `bash instalar.sh --rede-local --perfil companhia2`.

---

## 11. Pesquisa histórica de rotas (DuckDB / SQLite)

Em **`05/ Hubs e Aeronaves → Demanda`**, você pode filtrar destinos por alcance, pista e demanda diária Y/J/F a partir do banco SQLite local. Para gerar o banco histórico em um perfil:

1. Instale `duckdb==1.4.3` em um ambiente de auditoria.
2. Baixe `airports.parquet` e `routes.parquet` da [revisão fixada de abc8747/am4](https://github.com/abc8747/am4/tree/795aaa4be38dc4bb4216d5ea6506896921dff2ae/src/am4/utils/data).
3. Da raiz do repositório, execute:

```sh
python scripts/audit_bulk_demand.py data/audited_game_snapshot.json <diretorio-dos-parquets> --install-profile principal
```

O bot consulta apenas o SQLite local gerado; antes de qualquer compra real, confirme a demanda atual diretamente no jogo pelo assistente Gate G3.
