1. O Básico: Iniciando o SARCC
Abra o executável do SARCC. Ele abrirá no Dashboard.

Credenciais: Se for a primeira vez que executa um script que acessa a rede, o SARCC pedirá sua senha do Windows. Marque a opção "Lembrar senha" para que ele use o cofre DPAPI nas próximas vezes (você pode apagar essa senha no botão "Esquecer Senha" no canto inferior esquerdo).

Tema: Você pode alternar entre Tema Escuro e Claro a qualquer momento no menu lateral.

2. Diagnóstico Rápido de uma Máquina (Dashboard)
O Dashboard é a sua tela de "raio-x" do computador.

Como usar: Digite o Hostname (ex: HUL-WK-12345) ou IP na caixa Computador Alvo e clique em 🔄 Carregar Telemetria.

O que você verá:

Saúde do disco (S.M.A.R.T.), uso de CPU, temperatura e slots de RAM.

Status de agentes (Zabbix, GLPI, VNC) e alerta de Reboot Pendente.

Sessões de Usuário: Se houver usuários logados ou sessões desconectadas (consumindo recursos), você pode clicar em 🚪 Logoff Selecionado para derrubar apenas aquela sessão.

Ações Rápidas: Use os botões ao lado para conectar via RDP/VNC, forçar reinício, desligar, ou até enviar um pacote Wake-on-LAN (WOL) se a máquina estiver offline.

3. Executando Ações em Massa (Execução Remota)
Use esta tela quando precisar rodar um script em várias máquinas ao mesmo tempo (ex: Limpeza de Disco).

Alvos: Insira os IPs/Hostnames separados por vírgula, ou clique em 📂 Importar Lista (.txt). Você pode usar o 🔎 Descobrir Alvos para varrer uma sub-rede ou buscar no Active Directory.

Scripts: Selecione na lista os scripts que deseja rodar (ex: Limpeza_Extrema).

Disparar: Clique em ▶ Executar Selecionados.

Acompanhamento: A tabela mostrará o status em tempo real (Pendente, Executando, Sucesso, Erro).

Console: Clique na linha da tabela para ver a saída detalhada (stdout) do script naquele alvo.

Notificações: No topo da tabela, você pode escolher se quer receber um alerta do Windows a cada script finalizado, apenas no final do lote ou apenas em caso de falhas.

4. Gestão de Softwares e Drivers
Inventário: Informe o alvo, escolha o motor (Winget ou Chocolatey) e clique em 🔄 Listar Softwares. Use os filtros (ex: Só com atualização) para achar o que precisa.

Atualizar/Desinstalar: Marque a caixa de seleção dos softwares e clique em ⭐ Atualizar ou 🗑 Desinstalar.

Nova Instalação:

Online: Digite o ID (ex: VideoLAN.VLC) e clique em Instalar.

Offline: Vá na aba "Rede" e selecione os instaladores que estão no servidor SMB.

Drivers: Vá na aba de Drivers para fazer backup dos drivers da máquina para a rede, ou instalar os drivers de um modelo específico.

5. Gerenciador do Sistema (Manutenção)
Nesta tela, você tem controle cirúrgico sobre a máquina alvo:

Processos e Serviços: Mate processos travados ou reinicie serviços do Windows.

Logs de Eventos: Filtre por "Reinicializações inesperadas" ou "Erros Críticos". Clique em 📄 Laudo Garantia para gerar um relatório em .txt com dados de hardware e os erros, ideal para anexar em chamados de garantia.

Impressoras: Use o 🧹 Destravar Spooler se a fila de impressão travar, ou o 🔧 Forçar GPO para reaplicar as impressoras de rede.

Tempo e NTP: Use o 🔄 Resetar Relógio se a máquina estiver com erro de login (Kerberos) por estar com a hora dessincronizada do domínio.

BitLocker: Se o notebook estiver com BitLocker ativo, clique em 🔒 Consultar Status para ver a chave de recuperação.

6. Agendando Tarefas (Automação)
Use esta tela para deixar scripts rodando no futuro (ex: Limpeza todo dia às 22h).

Informe o Computador Alvo.

Escolha o script na lista.

Defina o gatilho (Uma vez, Diariamente, Semanalmente, Boot, etc.).

Clique em ⏱ Agendar Tarefa.

Gestão: Na tabela abaixo, você pode ⏸ Pausar ou ▶ Retomar tarefas agendadas e ver a próxima data de execução.

7. Painel de Indicadores (BI)
Aqui, o Técnico ou Gestor visualiza a saúde da operação:

Filtros: Escolha o período (Hoje, 7 dias, etc.) e filtre por uma máquina específica (autocomplete).

KPIs: Veja o Total de Execuções, a Taxa de Sucesso (%) e quantas Máquinas foram atendidas.

Gráficos: O Donut mostra a proporção de Sucessos vs Falhas. O Gráfico de Barras mostra os Top 5 scripts mais executados.

8. Histórico e Auditoria
O "backup" de tudo que foi feito.

Filtros: Filtre por data, status (Sucesso/Erro) ou busque por texto (ex: nome do técnico ou script).

Lote vs Separado: Se marcar vários logs e clicar em 📄 Exportar Relatório, o SARCC perguntará se você quer um único arquivo (Lote) ou um arquivo individual para cada máquina (Separados).

Lixeira: Os logs excluídos vão para a lixeira e podem ser restaurados.

Seleção Múltipla: Use Shift+Click para marcar um intervalo de linhas.