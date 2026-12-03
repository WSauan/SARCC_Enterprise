# SARCC Enterprise — SysAdmin Remote Command Center (v4.1.0)

O **SARCC Enterprise** é uma plataforma desktop *Enterprise-grade* para administração remota, telemetria física em tempo real, automação de tarefas, gestão de pacotes, manutenção de impressão e suporte de estações Windows em ambientes corporativos (Active Directory / Workgroups).

Construído em Python com interface gráfica em **PyQt6** e arquitetura em camadas (*Clean Architecture*), o sistema orquestra execuções em lote, reparo de agentes corporativos, inventário e deploy de softwares, extração/instalação de drivers e manutenções profundas de forma assíncrona, segura e sem necessidade de agentes proprietários nas máquinas alvo (*Agentless*).

> **Arquitetura Agentless & Autenticação Transparente:** O sistema utiliza os protocolos nativos do Windows (`WinRM`, `WMI/CIM`, `SMB` e `PowerShell Remoting`), aproveitando a **Autenticação Integrada do Windows (SSO/Kerberos)** do administrador logado e contando com cofre local criptografado via **DPAPI** (`CryptProtectData`) para operações em *Double Hop*.

---

## 🏗️ Arquitetura do Projeto

O projeto é estruturado em camadas desacopladas com cobertura de testes unitários automatizados:

~~~text
SARCC_Enterprise/
├── core/                        # Núcleo técnico, conexões WinRM/WMI, fila assíncrona, DPAPI, perfis de log e logger
│   ├── scripts/                 # Templates PowerShell (.ps1) com manifesto de integridade (SHA256)
│   └── (config, database, enums, log_profiles, logger, ps_loader, remote_connection, task_queue, version)
├── domain/
│   └── services/                # Regras de negócio (ScriptService, AuditService)
├── infrastructure/
│   └── repositories/            # Persistência SQLite em modo WAL com retry (ScriptRepository, ExecutionRepository, SettingsRepository)
├── gui/
│   ├── dialogs/                 # Diálogos modais (Credenciais, Configuração OAuth GLPI)
│   ├── views/                   # 10 Telas operacionais (Dashboard, BI, Execução, Histórico, Agendador, Settings, etc.)
│   ├── widgets/                 # Componentes customizados (Editor PowerShell, Gráficos BI, Design System)
│   └── styles.py                # Dicionário global de cores e estilos
├── docs/                        # Documentação técnica, diagramas e manuais
├── tests/                       # Suíte automatizada Pytest
├── build_release.ps1            # Pipeline automatizado (Ruff, Pytest, PyInstaller e ZIP)
├── CHANGELOG.md                 # Histórico detalhado de versões
└── main.py                      # Ponto de entrada com AppUserModelID e Exception Hook global
~~~

---

## 🚀 Principais Funcionalidades (v4.1.0)

### 🖥️ Interface, Configurações e Núcleo Assíncrono
- **Design System Centralizado:** Cores e estilos unificados (`gui/styles.py`) aplicados em todas as telas (botões, tabelas e inputs).
- **View Central de Configurações (`SettingsView`):** Gerenciamento centralizado de Share SMB, credenciais OAuth do GLPI (DPAPI), modo de notificação padrão, fonte da interface e timeout global.
- **Fila Assíncrona com Cancelamento:** Pool de workers em background com suporte a encerramento imediato de execuções pendentes ou travadas na `ExecutionView`.
- **Persistência Resiliente SQLite:** Modo WAL com *retry* automático e *backoff* para evitar contenção em gravações simultâneas.
- **Cofre DPAPI:** Credenciais de rede e OAuth do GLPI persistidas de forma criptografada e vinculadas ao usuário/máquina Windows.
- **Notificações Nativas do Windows:** Alertas via System Tray ao concluir lotes de execução (configurável).
- **Timeout Inteligente:** Limites de tempo em 3 camadas (diretiva no script, categoria e padrão global) para evitar travas.

### 📊 Painel de Indicadores (BI)
- **Gráficos Nativos:** Donut (Status) e Bar Chart (Top 5 Scripts) desenhados via `QPainter`.
- **Filtros Dinâmicos:** Filtro por período (Hoje, 7 dias, 30 dias) e por Alvo (com autocomplete de máquinas do banco).

### 🌐 Dashboard, Inventário Físico & Reparo de Agentes
- **Telemetria Física & S.M.A.R.T.:** Leitura em tempo real de hardware, saúde do disco, topologia de RAM, perfis de usuário e status de agentes.
- **Reparo/Deploy de Agentes (1 Clique):** Zabbix Agent 2, UltraVNC Server, GLPI Agent e Desktop Info.
- **Logoff Seletivo:** Encerramento de sessões (Ativas/Desconectadas) por usuário.
- **Ações de Energia e KMS:** WoL, Reiniciar, Desligar e troca de chave GVLK.

### 🛠️ Gerenciador do Sistema & Diagnóstico Inteligente
- **Task Manager Remoto:** Listagem de processos e serviços com ações de Kill/Start/Stop/Restart.
- **Perfis Inteligentes de Logs de Eventos:** Filtros prontos por cenário (**Domínio, GPO & Login Lento**, **Sessões, RDP/VNC & Desconexões**, **Serviços Críticos & Agentes**, **Disco, NTFS & S.M.A.R.T.**, **BSOD, Travamentos & Energia**, **Rede & DNS**, **Spooler & Impressoras** e **Falhas de Aplicações & MSI**).
- **Resumo, Cópia Rápida e Laudo de Garantia:** Resumo automático por severidade, botão **📋 Copiar Diagnóstico** para chamados e geração de **Laudo Garantia (.txt)** com dados de hardware e S.M.A.R.T.
- **Impressoras & Spooler:** Inventário, limpeza de fila, remoção e **Reset de GPO**.
- **Sincronização NTP e BitLocker:** Correção de relógio com o domínio e extração de chave de recuperação do BitLocker.

### 📦 Gestão de Softwares e Drivers
- **Multi-Engine:** Inventário e instalação via Winget, Chocolatey e fallback via Manifesto Oficial do GitHub.
- **Deploy Offline:** Instalação SMB e drivers coletados por fabricante/modelo.

### ⚡ Central de Comando, Agendador e Terminal
- **Execução em Lote com Filtro de Agentes:** Disparo de scripts para dezenas de máquinas com descoberta por AD/Sub-rede e filtro rápido de alvos online ou por presença de agentes (Zabbix, GLPI, UltraVNC, DesktopInfo).
- **Agendador Visual:** Criação, edição e pausar/retomar tarefas SYSTEM diretamente na tabela.
- **Terminal Interativo:** Console PowerShell remoto com atalhos de diagnóstico.
- **Histórico e Auditoria:** Filtros, exportação em lote/separada e visualização de JSON.

---

## 📋 Requisitos do Sistema

- **Estação do Administrador:** Windows 10/11 (x64), Python 3.12+ (dev) ou executável portátil.
- **Máquinas Alvo:** WinRM (5985) ou WMI/SMB (445) habilitados, regras ICMP liberadas.

---

## 🛠️ Instalação e Testes

~~~powershell
git clone https://github.com/WSauan/SARCC_Enterprise.git
Set-Location SARCC_Enterprise
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m ruff check .
pytest -v
.\build_release.ps1
~~~