# 01. Visão Geral e Negócio — SARCC Enterprise

## 1. Objetivo e Justificativa
O SARCC Enterprise resolve o problema de fragmentação e morosidade no suporte de TI em ambientes corporativos Windows. Técnicos perdem tempo alternando entre múltiplas ferramentas (RDP, WMI, GPO, GLPI) para realizar diagnósticos e manutenções.

**Valor gerado:** Centralização de operações, redução do tempo de atendimento (MTTR), padronização de deploy e telemetria proativa.
**Indicadores de Sucesso (KPIs):**
- Redução no tempo de execução de lotes de manutenção.
- Taxa de sucesso das execuções (visível no Painel BI).
- Redução de chamados repetitivos (ex: "spooler travado" ou "impressora sumiu").

## 2. Escopo e Não-Escopo
**Incluído:**
- Administração remota agentless (WinRM/WMI).
- Execução de scripts PowerShell.
- Telemetria e inventário de hardware.
- Gestão de softwares (Winget/Choco/SMB).
- Sincronização NTP e extração de BitLocker.
- Painel de Indicadores (BI) e Auditoria.

**Não Incluído:**
- Gerenciamento de servidores Linux (foco Windows).
- Deploy de imagens de SO (Ghost/PXE).
- Substituição total do Service Desk (GLPI), atuando como ferramenta complementar.

## 3. Partes Interessadas (Stakeholders) e Personas
- **Analistas de Suporte / Técnicos de TI:** Usuários principais. Precisam de agilidade no atendimento remoto.
- **Gestores de TI:** Precisam de visibilidade macro (Painel BI) e auditoria (Histórico).
- **Usuários Finais:** Beneficiados indiretamente por um suporte mais rápido e padronizado.

## 4. Regras de Negócio (RN)
- **RN01 (Segurança):** Apenas técnicos com privilégios de Administrador local podem executar ações críticas (Kill, Remoção de Perfis).
- **RN02 (Integridade):** Nenhum script do sistema (`core/scripts`) será executado se sua assinatura/hash (SHA256) não corresponder ao manifesto.
- **RN03 (Limpeza Segura):** A remoção de perfis de usuário deve preservar contas VIP e ignorar *Junctions* do sistema.
- **RN04 (Timeout):** Scripts classificados como "Manutenção" têm tolerância máxima de 2 horas para execução; "Rede" têm 10 minutos.
- **RN05 (Auditoria):** Toda ação destrutiva (ou execução de lote) deve gravar o técnico, horário, alvo e resultado no banco SQLite.