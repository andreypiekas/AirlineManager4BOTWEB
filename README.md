<div align="center">
  <h1>AM / 04 · TORRE DE CONTROLE</h1>
  <p><strong>AirlineManager4BOTWEB</strong></p>
  <p>Automação completa para o <a href="https://www.airlinemanager.com">Airline Manager 4</a> com painel web responsivo e aplicativo desktop: decolagens, combustível, CO₂, manutenção, oficina, marketing, controle de rotas, Cockpit 120%, compra assistida de aeronaves (Gate G3) e alertas no Telegram.</p>
  <p>
    <a href="docs/MANUAL_OPERACAO.md"><strong>📘 Manual de Operação</strong></a> ·
    <a href="docs/REFERENCIA_CONFIGURACOES.md"><strong>⚙️ Referência de Parâmetros</strong></a> ·
    <a href="docs/INSTALACAO_LINUX.md"><strong>🐧 Guia Linux / Raspberry Pi</strong></a> ·
    <a href="docs/CONTROLE_ROTAS.md"><strong>🛫 Controle de Rotas</strong></a> ·
    <a href="docs/ROADMAP_AUTONOMIA_TOTAL.md"><strong>🧭 Roadmap</strong></a>
  </p>
</div>

> **Idioma padrão:** Português (Brasil), com inglês opcional.
> **Configuração 100% pelo navegador:** você pode cadastrar o login do jogo (senha oculta), configurar o **Bot Token** e **detectar automaticamente o Chat ID do Telegram** direto em **`03/ Parâmetros → 🔐 Conta & Acesso`**, sem precisar editar arquivos no servidor.

---

## Funcionalidades

| Área | O que o bot faz |
| --- | --- |
| **Operação crítica priorizada** | Decolagens, combustível, CO₂, manutenção, assentos e auditoria de frota rodam antes da pesquisa em segundo plano (throttle de 10 min para coletores pesados e seleção *hub-first* de escalas). |
| **Combustível & CO₂ inteligentes** | Histórico de preços, percentis de compra, percentil excepcional, estoque mínimo e teto de gasto por operação. |
| **Manutenção, oficina & hangar** | Reparos automáticos, A-checks com `MaintenanceLedger` (caixa livre conservador), ajuste de assentos Y/J/F, melhorias e controle de hangar. |
| **Rotas & duplicidades** | Criação de rotas diretas ou com escala, bloqueio de decolagem duplicada, despacho individual seguro, redirecionamento automático e precificação ótima opcional. |
| **Cockpit 120% & Hubs** | Barra fixa com 7 menus retráteis em **`05/ Hubs e Aeronaves`**, semáforo G0→G3, triagem híbrida SQLite em 2 estágios, substituição vs. hangar, Cost Index (CI) e calibração empírica A9. |
| **Central de Compra (Gate G3)** | Tela dedicada em **`06/ Compra de Aeronaves`** com limites simplificados, assistente em 3 passos (conferência real sem gasto → compra idempotente de 1 unidade) e rastreamento de entregas. |
| **Conta & Telegram pela UI** | 7 abas organizadas em **`03/ Parâmetros`** com busca, aba **`🔐 Conta & Acesso`** (`secrets.ini` `0600`), detecção automática de `Chat ID`, alertas por categoria (incluindo compra/entrega) e aba **`🏛️ Legado`**. |
| **Resiliência & segurança** | Watchdog do Chromium entre ciclos, espera limpa em `IDLE` sem credenciais em `headless`, reinício automático após falhas, modo **Simulação (sem gastos)** e token obrigatório na LAN. |

---

## Início rápido

### Docker (recomendado para servidor)

Na raiz do repositório:

```bash
docker compose up -d --build --wait
docker compose exec am4bot python scripts/configurar_linux.py --perfil docker --mostrar-acesso --ip 127.0.0.1
```

1. Abra no navegador o endereço completo exibido (porta local **8745** com token). O perfil **docker** começa em **Simulação (sem gastos)** e salva dados/sessão no volume `airlinemanager4botweb_profiles`.
2. Acesse **`03/ Parâmetros` → `🔐 Conta & Acesso`**, salve seu e-mail/senha do jogo (e o Telegram se desejar) e clique em **`Iniciar`** na barra lateral.

<details>
<summary>Alternativa via terminal Docker / atualização / parada</summary>

```bash
# Configurar login pelo terminal interativo (opcional)
docker compose exec am4bot python scripts/configurar_linux.py --perfil docker --configurar-login
docker compose restart am4bot

# Atualizar ou parar
git pull --ff-only && docker compose up -d --build --wait
docker compose stop
```

</details>

## Instalação fácil no Raspberry Pi OS e Ubuntu

No terminal do servidor (como usuário normal com acesso a `sudo`):

```bash
curl -fsSLo instalar-am4.sh https://raw.githubusercontent.com/andreypiekas/AirlineManager4BOTWEB/main/instalar.sh && bash instalar-am4.sh --rede-local
```

1. Informe o login do jogo quando solicitado (senha oculta) ou pressione **Enter** para pular e preencher depois pela interface web.
2. Abra no navegador o link completo exibido no terminal (com `--rede-local`, já inclui token para acesso pela rede local).
3. Se pulou o login, abra **`03/ Parâmetros` → `🔐 Conta & Acesso`**, salve suas credenciais e clique em **`Iniciar`**. O instalador prepara Python, Chromium e o serviço `am4bot@principal`.

Para atualizar depois: `cd ~/AirlineManager4Bot && git pull --ff-only && bash instalar.sh`.
Veja todas as opções, systemd e solução de problemas no **[Guia Linux / Raspberry Pi](docs/INSTALACAO_LINUX.md)**.

### Windows e instalação manual (Linux / macOS)

- **Windows:** instale [Python 3.10+](https://www.python.org/downloads/windows/) e Chrome/Chromium, [baixe o ZIP](https://github.com/andreypiekas/AirlineManager4BOTWEB/archive/refs/heads/main.zip), extraia e execute `instalar.bat`.
  - **Modo Web:** execute `scripts\web.bat`, abra `http://127.0.0.1:8744/`, preencha o acesso em **`03/ Parâmetros` → `🔐 Conta & Acesso`** e clique em **`Iniciar`**.
  - **Modo Desktop:** execute `iniciar.bat`, preencha em **Conta** e clique em **Iniciar bot**.

<details>
<summary>Instalação manual no Linux ou macOS</summary>

```bash
git clone https://github.com/andreypiekas/AirlineManager4BOTWEB.git
cd AirlineManager4BOTWEB
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python src/main.py --web
```

Abra `http://127.0.0.1:8744/`, cadastre seu login em **`03/ Parâmetros` → `🔐 Conta & Acesso`** e clique em **`Iniciar`**. Para a janela desktop (requer Tkinter), rode `.venv/bin/python src/main.py`.

</details>

### Primeiro acesso no painel web

- **Sem credenciais em modo `headless`:** em uma máquina nova, mesmo com `start_on_launch = on` e `headless = on`, o bot aguarda limpo em **Parado (`IDLE`)** — sem abrir o Chromium em vão nem gerar loop de erro — até você salvar seu login em **`03/ Parâmetros` → `🔐 Conta & Acesso`** e clicar em **`Iniciar`**.
- **CAPTCHA no 1º login:** se o AM4 apresentar CAPTCHA, desative temporariamente **Navegador em segundo plano (headless)** em **`03/ Parâmetros` → `⚙️ Opções`**, conclua o login uma vez (a sessão fica salva) e reative o `headless`.
- **Rede local (LAN):** o painel escuta em `127.0.0.1:8744` por padrão. Para acessar de outro aparelho, configure `[web] host = 0.0.0.0` em `settings.ini` e `[web] token` em `secrets.ini` (automático no Linux com `--rede-local`).
- **Telegram com Chat ID automático:** crie um bot no [@BotFather](https://t.me/BotFather), cole o token em **`03/ Parâmetros` → `🔐 Conta & Acesso`**, envie `/start` ou `oi` ao seu bot no Telegram, clique em **`🔍 Detectar Chat ID pelo bot`**, salve e teste imediatamente sem reiniciar.

---

## Interface — AM/04 Torre de Controle

Capturas geradas com uma companhia fictícia de demonstração (zero dados reais). O painel web usa tema escuro responsivo; o aplicativo desktop também oferece tema claro. Veja a especificação em [Identidade Visual](docs/IDENTIDADE_VISUAL.md).

### Painel operacional & Rotas

![Painel web com indicadores da companhia, comandos do bot e registros de operação](screenshots/web-visao-geral.png)

![Relatório de rotas no painel web com uma duplicidade e uma proposta de troca](screenshots/web-rotas.png)

### Hubs, Cockpit 120% & Central de Compra (Gate G3)

![Cockpit 120% e menus retráteis na aba Hubs com dados de demonstração](screenshots/web-hubs.png)

![Candidatos a novos hubs com custos, lucro e retorno simulados para demonstração](screenshots/web-novos-hubs.png)

![Central de Compra de Aeronaves com configuração fácil, assistente G3 e pedidos](screenshots/web-compra-aeronaves.png)

### Parâmetros organizados em 7 abas

| Mercado | Frota |
| --- | --- |
| ![Parâmetros do Mercado organizados em cards](screenshots/web-config-mercado.png) | ![Parâmetros da Frota organizados em cards](screenshots/web-config-frota.png) |
| Aeronaves | Opções |
| ![Parâmetros das Aeronaves na interface web](screenshots/web-config-aeronaves.png) | ![Parâmetros de Opções organizados em cards](screenshots/web-config-opcoes.png) |
| Telegram | Conta & Acesso (seguro) |
| ![Parâmetros do Telegram com filtros por categoria](screenshots/web-config-telegram.png) | ![Aba Conta & Acesso com senha oculta e detecção de Chat ID do Telegram](screenshots/web-config-conta.png) |

![Aba Legado separando controles antigos e experimentais](screenshots/web-config-legado.png)

### Acesso pelo celular

| Visão geral | Configurações |
| --- | --- |
| <img src="screenshots/web-mobile.png" width="280" alt="Painel AM/04 adaptado para celular"> | <img src="screenshots/web-mobile-config.png" width="280" alt="Configurações AM/04 adaptadas para celular"> |

![Inventário de hubs adaptado ao celular, com dados de demonstração](screenshots/web-hubs-mobile.png)

<details>
<summary><b>Aplicativo desktop & regeneração das capturas</b></summary>

| Mercado | Frota |
| --- | --- |
| ![Mercado no aplicativo desktop](screenshots/desktop-mercado.png) | ![Frota no aplicativo desktop](screenshots/desktop-frota.png) |
| Aeronaves | Opções |
| ![Aeronaves no aplicativo desktop](screenshots/desktop-aeronaves.png) | ![Opções no aplicativo desktop](screenshots/desktop-opcoes.png) |

![Aplicativo desktop com aparência clara](screenshots/desktop-mercado-light.png)

**Regenerar capturas (`scripts/screenshots.py`):**
- Web apenas: `python scripts/screenshots.py --web-only`
- Completo no Windows: `.venv\Scripts\python.exe scripts\screenshots.py`
- Completo no Ubuntu (Xvfb): `xvfb-run -a -s "-screen 0 1920x1200x24" .venv/bin/python scripts/screenshots.py`
- Workflow no GitHub: [Atualizar capturas AM/04](.github/workflows/screenshots.yml)

</details>

---

## Documentação e referências

| Documento | Conteúdo |
| --- | --- |
| [Manual de Operação](docs/MANUAL_OPERACAO.md) | Passo a passo completo: primeiro acesso pela UI, operação diária aba por aba, Central de Compra G3, Telegram, comandos Docker/Pi e FAQ. |
| [Referência de Configurações](docs/REFERENCIA_CONFIGURACOES.md) | Detalhamento campo a campo das 7 abas, motorização, filtros do Telegram, múltiplos perfis e pesquisa histórica DuckDB/SQLite. |
| [Guia Linux / Raspberry Pi](docs/INSTALACAO_LINUX.md) | Instalação automatizada, serviço `systemd`, acesso LAN, atualização e solução de problemas. |
| [Controle de Rotas](docs/CONTROLE_ROTAS.md) | Política de decolagens, detecção/troca de duplicidades, escalas (*stopover*) e despacho seletivo. |
| [Otimização de Rotas](docs/OTIMIZACAO_ROTAS.md) | Fórmulas de receita, ocupação, assentos Y/J/F e critérios econômicos. |
| [Plano de Melhorias 120%](docs/PLANO_MELHORIAS_120.md) | Cockpit 120%, triagem híbrida SQLite em 2 estágios, `MaintenanceLedger`, substituição vs. hangar, Cost Index e calibração A9. |
| [Roadmap de Autonomia Total](docs/ROADMAP_AUTONOMIA_TOTAL.md) | Arquitetura dos gates G0→G4, evidências auditadas e critérios de segurança para compras. |
| [Roadmap de Hubs e Aeronaves](docs/ROADMAP_HUBS_AERONAVES.md) | Inventário de bases, demanda nativa e APIs de expansão (`/api/hubs*`). |
| [Identidade Visual](docs/IDENTIDADE_VISUAL.md) | Padrão visual, tipografia e componentes da interface AM/04. |
| [Histórico de Entregas](docs/ENTREGAS_ROADMAP.md) & [DOING.md](DOING.md) | Registro cronológico de todas as alterações e validações do projeto. |

---

## Arquivos de configuração

| Caminho | Função | Versionado no Git? |
| --- | --- | --- |
| `config/defaults.ini` | Padrões compartilhados entre perfis e `[selectors]` do jogo. | Sim |
| `config/settings.ini` | Preferências personalizadas do perfil principal (apenas diferenças). | Não (ignorado) |
| `config/secrets.ini` | Login do jogo, token do painel web e Telegram (`chmod 600` no Linux). | Não (privado) |
| `profiles/<nome>/` | `settings.ini`, `secrets.ini`, `session/` e `data/` de perfis adicionais (`--profile`). | Não (ignorado) |
| `data/` | `prices.json`, `market.json`, `state.json`, `routes_registry.json`, SQLite e `logs/am4bot.log`. | Não (ignorado) |

---

## Observações e licença

- O jogo pode alterar a estrutura das páginas; a automação Selenium depende desses elementos.
- Se surgir CAPTCHA, conclua a verificação manualmente; o bot não contorna mecanismos de segurança.
- Estimativas de lucro são projeções operacionais e não garantem resultados; compras automáticas vêm desligadas por padrão.
- Confira os termos de uso do jogo antes de utilizar automação.
- Distribuído sob licença MIT — veja [LICENSE](LICENSE).
