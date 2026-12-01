# 02. Arquitetura e Dados — SARCC Enterprise

## 1. Diagrama de Arquitetura (Modelo C4 - Nível 2)

O SARCC utiliza uma arquitetura **Agentless** (sem agente instalado no alvo). A comunicação ocorre através de protocolos nativos do Windows (WinRM/WMI/SMB).

graph TD
    User([Técnico de TI]) -->|Interage via GUI| PyQtApp[Desktop SARCC<br/>PyQt6]
    
    subgraph Host_Tecnico [Estação do Técnico]
        PyQtApp
        DB[(SQLite<br/>sarcc.db)]
        DPAPI[(Cofre DPAPI<br/>credentials.dat)]
        PyQtApp -->|Lê/Grava Logs| DB
        PyQtApp -->|Lê/Grava Credenciais| DPAPI
    end

    subgraph Core_Engine [Núcleo Assíncrono]
        Queue[TaskQueueManager<br/>Threads]
        Remote[RemoteConnectionManager]
        PyQtApp -->|Enfileira Tarefas| Queue
        Queue -->|Executa| Remote
    end

    subgraph Rede_Corporativa [Rede Corporativa]
        Remote -->|WinRM 5985 / WMI 135| Endpoints[Estações Windows<br/>Alvos]
        Remote -->|SMB 445| FileShare[Servidor de Arquivos<br/>netshared]
        Remote -->|WOL 9 / ICMP| Endpoints
    end

    subgraph Infraestrutura [Serviços de Infraestrutura]
        Zabbix[Zabbix Server]
        GLPI[GLPI Service Desk]
        KMS[Servidor KMS/AD]
        Endpoints -.->|Telemetria| Zabbix
        Endpoints -.->|Inventário| GLPI
        Endpoints -.->|Ativação| KMS
    end

## 2. Diagrama de Entidade-Relacionamento (DER) — SQLite 

O banco de dados local (SQLite) roda em modo WAL e armazena o histórico de auditoria e a biblioteca de scripts.

erDiagram
    SCRIPT {
        int id PK
        string nome UK
        string descricao
        string categoria
        text conteudo
    }

    EXECUTION {
        int id PK
        datetime start_time
        string target_pc
        string script_name
        string status
        text result_data
        string technician
        string module
        int excluido
    }


## 3. Estrutura de Camadas (Clean Architecture)

Para garantir a manutenibilidade, o código é dividido em 4 camadas desacopladas:

Domain (Regras de Negócio): Contém ScriptService e AuditService. Não conhece PyQt nem SQLite; recebe interfaces (repositórios) injetadas.

Infrastructure (Persistência): Contém ScriptRepository e ExecutionRepository. Implementa as operações de banco de dados.

Core (Motor Técnico): Contém a conexão WinRM/WMI, a fila assíncrona, o logger e o cofre DPAPI. É o "coração" técnico.

GUI (Interface): Contém as telas (Views), widgets e diálogos. Comunica-se apenas com o Domain e o Core, nunca diretamente com o banco.

## 4. Contratos e Integrações Externas

O SARCC consome as seguintes APIs/Serviços:

Winget: winget list --output json para inventário e winget install para deploy.

Chocolatey: API OData Cloud (community.chocolatey.org) como fallback de busca.

GitHub API: Consulta ao repositório microsoft/winget-pkgs como fallback de instalação.

NTP/W32TM: Comandos locais via PowerShell para sincronização com o domínio (domhier).