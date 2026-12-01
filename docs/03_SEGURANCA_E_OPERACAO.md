## 1. Modelo de Segurança e Criptografia

O SARCC foi projetado sob o princípio de "Zero Confiança" para credenciais. Nenhuma senha é armazenada em texto plano ou hardcoded no código.

### 1.1. Cofre DPAPI (Credential Store)

O que é: O SARCC utiliza a API nativa do Windows CryptProtectData (DPAPI) para criptografar credenciais de rede e tokens OAuth do GLPI.

Onde fica: Os dados cifrados são salvos em %APPDATA%\SARCC\credentials.dat.

Vínculo: O arquivo só pode ser descriptografado pelo mesmo usuário no mesmo computador. Se o arquivo for copiado para outra máquina, ele se torna inútil.

Uso em Double Hop: As credenciais são injetadas em memória (Base64) apenas no momento da execução do script PowerShell para evitar problemas de autenticação Kerberos em saltos duplos (ex: Técnico -> SARCC -> Servidor de Arquivos).

### 1.2. Integridade de Scripts (Manifesto SHA256)
Para evitar que scripts PowerShell sejam adulterados em disco (ex: por um malware), o SARCC gera um manifesto (manifest.json) com o hash de cada arquivo.

Antes de executar qualquer script nativo (core/scripts), o ps_loader.py calcula o hash do arquivo e compara com o manifesto. Se não bater, a execução é bloqueada.

Nota: O manifesto é regerado automaticamente pelo pipeline de build (build_release.ps1).

### 1.3. Prevenção de Vazamento (Cmdline)

O SARCC não utiliza net use com senha em linha de comando (que ficaria visível no Event Viewer do Windows).

O mapeamento de rede é feito via New-PSDrive com objetos PSCredential em memória.

## 2. Arquitetura de Timeout (Evitando Travamentos)

Para evitar que a interface trave ao lidar com máquinas offline ou scripts pesados, o SARCC utiliza timeouts em 3 camadas:

Camada 1 (Diretiva no Script): O desenvolvedor pode forçar um tempo limite específico adicionando a linha # @timeout: 7200 no topo do script .ps1.

Camada 2 (Categoria do Script): Se não houver diretiva, o sistema usa o tempo padrão da categoria cadastrada no banco (ex: Manutenção = 2h; Rede = 10 min).

Camada 3 (Padrão Global): Se o script não tiver diretiva nem categoria, o padrão é de 300 segundos (5 minutos).

## 3. Requisitos de Infraestrutura e Firewall

Para que o SARCC funcione, as seguintes portas devem estar liberadas entre a estação do técnico e os endpoints:

WinRM (TCP 5985 / 5986): Canal principal para execução remota de scripts.

WMI / SMB (TCP 135 / 445): Necessário para fallback (se o WinRM falhar) e para deploy via rede (C$).

ICMP (Ping): Necessário para as rotinas de "Filtrar Online" e Wake-on-LAN.

RDP (TCP 3389) / VNC (TCP 5900): Para acesso remoto gráfico.

Zabbix (TCP 10050): Para validação do agente no alvo.

## 4. Operação e Deploy (Pipeline)

Testes Automatizados: Antes de qualquer build, o script roda ruff (linter) e pytest (79 testes). Se algo falhar, o build é abortado.

Empacotamento: O build_release.ps1 compila o .exe via PyInstaller, gera o manifesto SHA256 e empacota tudo em um .zip portátil na pasta releases/.

Banco de Dados: O SQLite local possui auto-limpeza de logs com mais de 90 dias e usa o modo WAL (Write-Ahead Logging) para suportar leituras e gravações simultâneas.

## 5. Recuperação de Desastres (Rollback)

Em caso de falha crítica na nova versão:

O SARCC é uma aplicação portátil (não requer instalação).

Para reverter, basta fechar o app, restaurar o .exe da versão anterior e rodar novamente.

O banco de dados SQLite é retrocompatível (a tabela executions tem auto-migração).