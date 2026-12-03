# Manual de Operação — AM/04 Torre de Controle (`AirlineManager4BOTWEB`)

Guia prático para instalar, configurar, operar diariamente e manter o **AirlineManager4BOTWEB** com segurança no **Docker / Raspberry Pi**, **Linux** ou **Windows**.

---

## Sumário

1. [Arquitetura e segurança](#1-arquitetura-e-segurança)
2. [Primeiro acesso e configuração segura pela UI](#2-primeiro-acesso-e-configuração-segura-pela-ui)
3. [Operação diária (aba por aba)](#3-operação-diária-aba-por-aba)
4. [Organização dos Parâmetros (7 abas)](#4-organização-dos-parâmetros-7-abas)
5. [Central de Compra de Aeronaves (Gate G3 passo a passo)](#5-central-de-compra-de-aeronaves-gate-g3-passo-a-passo)
6. [Alertas no Telegram e detecção automática de Chat ID](#6-alertas-no-telegram-e-detecção-automática-de-chat-id)
7. [Desempenho, ritmo de ciclos e manutenção do servidor](#7-desempenho-ritmo-de-ciclos-e-manutenção-do-servidor)
8. [Solução de problemas (FAQ)](#8-solução-de-problemas-faq)

---

## 1. Arquitetura e segurança

O sistema roda em um único processo Python com duas responsabilidades isoladas:

- **Worker Selenium (thread única):** controla a sessão autenticada do Chromium no Airline Manager 4, garantindo que nunca existam cliques ou navegações concorrentes.
- **Painel Web (`AM/04 Torre de Controle`):** serve a interface responsiva e a API REST autenticada. Todas as operações sensíveis exigem cabeçalho `X-AM4: 1` e token válido (`X-Token` ou cookie de sessão autenticado).
- **Persistência por perfil:**
  - `settings.ini` — apenas preferências alteradas em relação a `config/defaults.ini`.
  - `secrets.ini` — credenciais do jogo (`[login]`), bot do Telegram (`[telegram]`) e token do painel (`[web]`), salvo com permissão privada `0600` e ignorado pelo Git.
  - `data/` — registros de rotas (`routes_registry.json`), mercado (`market.json`), demanda nativa (`native_demand.sqlite3`), diário idempotente de compras (`investment_journal.sqlite3`), planos pós-entrega (`post_delivery_plans.json`) e provisões de manutenção (`maintenance_ledger.json`).

> **Regra de ouro:** nenhum endpoint `GET` devolve senhas ou tokens em texto puro. Ao iniciar um perfil novo, **Simulação (sem gastos)** começa ligada para você validar o comportamento antes de operar em modo real.

---

## 2. Primeiro acesso e configuração segura pela UI

Não é obrigatório editar arquivos via SSH para cadastrar sua conta do jogo ou o bot do Telegram. Em uma instalação nova (mesmo com `headless = on` e `start_on_launch = on`), se ainda não houver credenciais salvas nem sessão do Chrome, o bot aguarda limpo em **Parado (`IDLE`)** — sem abrir o Chromium em vão nem gerar loop de erro — até você salvar o acesso abaixo.

1. Abra o painel no navegador usando o link com `?token=...` (ex.: `http://192.168.x.x:8744/?token=SEU_TOKEN`). O navegador grava um cookie de sessão seguro.
2. No menu lateral, clique em **`03/ Parâmetros`** → aba **`🔐 Conta & Acesso`**.
3. No cartão **`✈️ Conta do Jogo (AM4)`**:
   - Preencha seu **e-mail/usuário** e a **senha do jogo** (campo oculto, com botão `👁` opcional enquanto digita).
   - Clique em **`💾 Salvar conta do jogo`**. A senha é gravada em `secrets.ini` (`0600`) e o campo é limpo imediatamente.
   - Para trocar apenas o e-mail depois, deixe a senha em branco — a senha salva é preservada.
4. No cartão **`📨 Bot do Telegram & Chat ID`**:
   - Cole o **Bot Token** gerado pelo `@BotFather` no Telegram.
   - Abra o Telegram e envie **`/start`** ou **`oi`** para o seu bot.
   - Clique em **`🔍 Detectar Chat ID pelo bot`** e depois em **`Usar este ID`** na conversa encontrada.
   - Clique em **`💾 Salvar Telegram`** e em **`📨 Enviar teste`**. A configuração passa a valer imediatamente em memória, sem reiniciar o servidor.
5. Volte para **`01/ Visão geral`** e clique em **`Iniciar`** na barra lateral.

---

## 3. Operação diária (aba por aba)

| Seção no menu | Para que serve |
| --- | --- |
| **`01/ Visão geral`** | Telemetria em tempo real: Dinheiro (com horário da última conferência), Reputação, Combustível, CO₂, Frota, Meta, Pulso Operacional e etapa atual do worker na barra lateral. |
| **`02/ Registro operacional`** | Stream de logs em tempo real com filtro por categoria (`VOOS`, `COMBUSTÍVEL`, `CO₂`, `MANUTENÇÃO`, `FROTA`, `BOT`, etc.). Clique em qualquer linha para expandir. |
| **`03/ Parâmetros`** | Todas as configurações organizadas em 7 abas temáticas, com busca instantânea, descrições inline e botão `💾 Salvar agora` no banner. |
| **`04/ Rotas e aeronaves`** | Inventário de rotas da frota, receita/margem das últimas 24h, detecção de duplicidades (`A→B` e `B→A`), propostas de redirecionamento e histórico. |
| **`05/ Hubs e Aeronaves`** | Barra fixa com 7 acordeões recolhíveis (`⚡ Cockpit 120%`, `🏢 Bases`, `🔍 Demanda`, `⚙️ Política`, `✈️ Planejador G0`, `🌍 Novos Hubs`, `🛠️ Diagnósticos`) e botões `Mostrar tudo` / `Ocultar tudo`. |
| **`06/ Compra de Aeronaves`** | Central dedicada para configurar limites/modo, ativar aviso no Telegram, cotar preço real no jogo (US\$ 0), autorizar compras assistidas G3 em 3 passos e acompanhar entregas. |

### Controles da barra lateral

- **`Iniciar`:** abre o Chromium, restaura a sessão salva (ou faz login) e inicia os ciclos automáticos.
- **`Parar`:** aguarda o fim seguro da etapa atual, encerra o worker e fecha o navegador.
- **`Verificar agora`:** antecipa o próximo ciclo imediatamente quando o bot está aguardando.
- **Indicador de etapa (`⚙ ...` / `✓ Fila livre`):** mostra em tempo real qual tarefa o worker está executando ou se a fila está livre para cotações e diagnósticos.

---

## 4. Organização dos Parâmetros (7 abas)

Todos os interruptores (switches) são salvos **ao clicar**. Valores numéricos e textos exibem o banner pendente com o botão **`💾 Salvar agora`** no topo e **Salvar alterações** no rodapé.

1. **`🛒 Mercado`**
   - *Combustível & CO₂:* preços-alvo (`≤ $`), limites por compra e gasto máximo (% do saldo).
   - *Estoque & Compra Inteligente:* histórico de preços, percentis de compra e percentil excepcional.
   - *Ritmo dos Ciclos:* intervalo mínimo e máximo entre verificações (pousos iminentes antecipam automaticamente).
2. **`🛩️ Frota`**
   - *Manutenção & Oficina:* desgaste de reparo (%), horas para A-check, otimização de assentos Y/J/F, melhorias e payback máximo.
   - *Rotas, Duplicidades & Tarifas:* criação automática de rotas (diretas ou com escala), precificação ótima opcional (`optimal_ticket_pricing`) e controle de rotas repetidas.
   - *Hangar & Caixa Operacional:* vagas livres alvo, reserva mínima de caixa protegida e ações por ciclo.
3. **`✈️ Aeronaves`**
   - Atalho direto para **`06/ Compra de Aeronaves`** + *Motorização & Catálogo* (critério de motor e pesquisa somente leitura de variantes).
4. **`⚙️ Opções`**
   - *Decolagens & Proteção de Rotas:* despacho automático, bloqueio de duplicidades e despacho individual seguro.
   - *Abastecimento, Marketing & Tarefas:* ativação de combustível, CO₂, campanhas de reputação/ecológica, sincronização por ondas de decolagem e checklist.
   - *Sistema, Navegador & Simulação:* modo simulação (`dry_run`), iniciar ao abrir, manter sessão, headless, reinício automático e intervalo de sincronização do saldo.
5. **`📨 Telegram`**
   - *Controle Geral & Resumo:* chave mestra, erros, início/parada, resumo diário e horário.
   - *Compras & Investimentos:* **`Compras de aeronaves`** (destacado), ampliações de hangar, recomendações de expansão e eventos de investimento.
   - *Operação Diária:* filtros individuais para decolagens, combustível, CO₂, rotas, manutenção, oficina, marketing, tarefas e simulação.
6. **`🔐 Conta & Acesso`**
   - Cadastro seguro de e-mail/senha do jogo, Bot Token, Chat ID e botão **`🔍 Detectar Chat ID pelo bot`**.
7. **`🏛️ Legado`**
   - Controles do fluxo antigo de compra automática (`autobuy_aircraft`, `save_for_goal`, `goal_invest`, `goal_model`, `aircraft_model`, `aircraft_max_price`) e opções experimentais (`experimental_id_batch_depart`), mantidos isolados por compatibilidade.

---

## 5. Central de Compra de Aeronaves (Gate G3 passo a passo)

Abra **`06/ Compra de Aeronaves`** no menu lateral.

### Bloco 1 — Configuração Fácil de Compra
1. Escolha o **Modo de operação**:
   - **🔍 Somente Analisar:** apenas calcula e recomenda, sem gastar.
   - **🛡️ Aprovação Assistida (G3)** *(Recomendado)*: você valida rota, cabine e preço real no jogo e confirma cada unidade manualmente.
   - **🤖 Autônomo (Dentro dos Limites):** prepara a política para futura operação autônoma respeitando tetos e reserva.
2. Defina os 6 campos essenciais: **Modelo desejado** (ex.: `A380-800`), **Motorização preferida** (ex.: `name:RR Trent 972`), **Teto por aeronave**, **Teto diário em 24h**, **Máx. compras em 24h** e **Reserva mínima de caixa**.
3. Mantenha marcado **`📨 Avisar no Telegram ao comprar`** para receber um alerta imediato com modelo, matrícula, rota, cabine e custo em toda compra e entrega.
4. *(Opcional)* Expanda **Ajustes avançados** apenas se quiser customizar tetos de hubs, payback mínimo ou pesos do ranking.
5. Clique em **`💾 Salvar configuração de compra`**. Para interromper todas as compras imediatamente, use o botão vermelho **`🛑 Suspender todas as compras`**.

### Bloco 2 — Assistente de Compra Assistida (3 passos)
- **Passo 1 · Escolher rota e cabine:** clique em **`Selecionar`** em qualquer rota da tabela Top Rotas (ou use o botão **`Cotar G3`** direto no Cockpit 120%). Hub, Destino, Distância e Cabine `Y / J / F` ótima são preenchidos automaticamente.
- **Passo 2 · Validar no jogo (Somente Leitura · US\$ 0):** clique em **`🔍 Validar Rota & Cotar Preço Real no Jogo`**. Sem clicar em comprar, o worker confirma:
  1. Rota virgem (`0` aeronaves operando) e sem evento temporário de demanda;
  2. Mapeamento exato do hub de entrega no jogo;
  3. Preço real `#acCost`, motor selecionado, cabine configurada e matrícula prevista;
  4. Chave criptográfica de aprovação (`SHA-256`) vinculada exatamente àquela cotação.
- **Passo 3 · Autorizar compra real (1 unidade):** revise o cartão verde de conferência, marque a caixa de confirmação e clique em **`🛒 Comprar 1 Aeronave Agora (G3)`**.
  - O executor trava o `InvestmentJournal` (idempotente — nunca duplica pedido), confirma o débito isolado no extrato, registra o plano pós-entrega em `post_delivery_plans.json` e dispara o alerta no Telegram.

### Bloco 3 — Pedidos Recentes & Entregas
- Lista todas as encomendas do `InvestmentJournal` com estado (`EM ENTREGA` / `CONFIRMADO`), matrícula, rota planejada, cabine, custo e confirmação do débito no extrato.
- Quando a aeronave pousar em `Parked` no hub de entrega, o ciclo de conciliação confirma a entrega (`CONFIRMED`) e envia novo aviso no Telegram.

---

## 6. Alertas no Telegram e detecção automática de Chat ID

- **Como descobrir o Chat ID pela UI:**
  1. Crie um bot no `@BotFather` e copie o token (`123456789:ABC...`).
  2. Cole o token em **`03/ Parâmetros` → `🔐 Conta & Acesso`**.
  3. Envie **`/start`** ou **`oi`** para o seu bot no Telegram.
  4. Clique em **`🔍 Detectar Chat ID pelo bot`** e depois em **`Usar este ID`** → **`💾 Salvar Telegram`** → **`📨 Enviar teste`**.
- **Nota técnica sobre o Telegram (`getUpdates`):** a API do Telegram guarda apenas mensagens enviadas **por você para o bot nas últimas 24 horas**. Se aparecer *"nenhuma conversa recente"*, basta mandar um simples `oi` para o bot no Telegram e clicar em **Detectar Chat ID** novamente.
- **Aviso em compras de aeronaves:** certifique-se de que **Chave geral do Telegram** e **Compras de aeronaves** estejam ligadas em `03/ Parâmetros → 📨 Telegram` (ou pelo botão rápido no topo de `06/ Compra de Aeronaves`).

---

## 7. Desempenho, ritmo de ciclos e manutenção do servidor

### Otimizações embutidas no ciclo
- **Operação crítica primeiro:** manutenção, assentos, auditoria de frota, **decolagens (`_depart_all`)** e **combustível/CO₂ (`_check_market`)** rodam sempre no início do ciclo — aeronaves pousadas decolam em ~1–2 min em vez de esperar pesquisas longas.
- **Pesquisa em segundo plano inteligente:** coletores pesados de catálogo/demanda/escalas respeitam intervalo mínimo de **10 minutos** (`_RESEARCH_INTERVAL_SECONDS = 600 s`, dentro da janela de frescor de 15 min) e a seleção de escalas usa algoritmo *hub-first* com busca binária e teto de 25 s.
- **Cache de triagem no painel:** `/api/investment/screening` utiliza pré-ranking SQL + cache em memória de 300 s, respondendo em ~10 ms no Raspberry Pi 4.
- **Watchdog do Chromium:** monitora uptime, erros suaves consecutivos e RAM, reciclando o navegador preventivamente entre ciclos se necessário.

### Comandos úteis em Docker / Raspberry Pi

```bash
# Ver status e saúde do contêiner
docker ps --filter name=am4bot

# Acompanhar logs em tempo real
docker logs -f --tail 100 airlinemanager4botweb-am4bot-1

# Reiniciar somente o bot
cd /opt/airlinemanager4botweb && docker compose restart am4bot

# Ver uso de CPU e memória
docker stats --no-stream airlinemanager4botweb-am4bot-1

# Listar imagens AM4 (mantenha sempre a ativa + 1 de rollback)
docker images airlinemanager4botweb

# Remover uma tag antiga específica no Docker/Portainer
docker rmi airlinemanager4botweb:<tag-antiga>
```

---

## 8. Solução de problemas (FAQ)

- **"O bot está ocupado (HTTP 409)" ao validar rota ou cotar compra:** o worker está no meio de uma etapa Selenium (ex.: auditoria de rotas). Observe o indicador na barra lateral esquerda (`✓ Fila livre`) e clique novamente assim que ficar livre.
- **Painel web retorna `403 Acesso negado`:** abra a URL com `?token=...` (o token fica em `secrets.ini` na seção `[web]`). Ações de gravação exigem acesso autenticado pela própria página do painel.
- **Erro `Detectar Chat ID` diz "nenhuma conversa recente":** envie `oi` ou `/start` diretamente para o `@bot` informado na mensagem e clique em **Detectar Chat ID** outra vez.
- **CAPTCHA apareceu no jogo:** desative temporariamente `headless` se estiver em ambiente gráfico (ou faça login manual no perfil Chrome persistente) para concluir a verificação; o bot nunca tenta burlar CAPTCHAs.
- **Quero testar sem gastar nada:** ative **`Simulação (sem gastos)`** em `03/ Parâmetros → ⚙️ Opções` e mantenha **`06/ Compra de Aeronaves`** em **`🔍 Somente Analisar`**.
