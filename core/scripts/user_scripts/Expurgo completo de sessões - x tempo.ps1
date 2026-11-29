<#
.SYNOPSIS
    Expurgo de Sessões (WinRM Compatível)
    Encerra sessões desconectadas e ativas com idle alto de forma segura.
#>
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
try { $OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$ErrorActionPreference = 'Stop'
# AJUSTE O TEMPO DESEJADO
$IdleThresholdMinutes = 30
$DryRun = $false
$EncerrarDisc = $true
$EncerrarIdle = $true

$UsuariosProtegidos = @(
    "Administrator", "Administrador",
    "adm.wsauan", "adm.ebserh", "adm.bcaitano",
    "adm.michael", "adm.valdemir", "adm.marcos",
    "welber.santos", "bruno.alves3", "marcos.vinycius"
)

$LogData = @{
    Script         = "Expurgo de Sessões (WinRM)"
    Inicio         = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
    Computador     = $env:COMPUTERNAME
    StatusFinal    = "SUCESSO"
    Modo           = if ($DryRun) { "DRY-RUN" } else { "PRODUÇÃO" }
    EncerradasDisc = 0
    EncerradasIdle = 0
    Ignoradas      = 0
    Erros          = 0
    Detalhes       = @()
    Mensagem       = ""
}

function Get-SessionIdleMinutes {
    param([int]$SessionId)
    try {
        $session = Get-CimInstance -ClassName Win32_PerfRawData_TermService_TerminalServicesSession `
                                   -Filter "SessionId=$SessionId" `
                                   -ErrorAction Stop |
                   Select-Object -First 1
        if ($null -eq $session -or $null -eq $session.SessionIdleTime) {
            return $null
        }
        $idleSeconds = [double]$session.SessionIdleTime / 10000000.0
        return [math]::Round($idleSeconds / 60.0, 1)
    } catch {
        return $null
    }
}

# A MÁGICA: Usa WMI para forçar o logoff, que funciona via WinRM
function Encerrar-SessaoRemota {
    param([int]$SessionId)
    try {
        $session = Get-CimInstance -ClassName Win32_LogonSession -Filter "LogonId=$SessionId" -ErrorAction Stop
        if ($session) {
            $session | Invoke-CimMethod -MethodName Logoff -ErrorAction Stop | Out-Null
            return $true
        }
        return $false
    } catch {
        return $false
    }
}

try {
    $LogData.Detalhes += "[1/4] Modo: $($LogData.Modo) | Threshold: $IdleThresholdMinutes min"

    $quserRaw = @(& quser.exe 2>&1)
    if (-not $quserRaw -or $quserRaw.Count -le 1) {
        $LogData.Mensagem = "Nenhuma sessão de usuário encontrada."
    } else {
        $sessoes = @()
        foreach ($linha in ($quserRaw | Select-Object -Skip 1)) {
            $txt = $linha.ToString().Trim()
            if ([string]::IsNullOrWhiteSpace($txt)) { continue }
            $linhaLimpa = $txt.TrimStart('>', ' ')
            $partes = @($linhaLimpa -split '\s+' | Where-Object { $_ -ne '' })
            if ($partes.Count -lt 3) { continue }

            $username = $partes[0]
            $sessionId = $null
            for ($i = 1; $i -lt $partes.Count; $i++) {
                if ($partes[$i] -match '^\d+$') {
                    $sessionId = [int]$partes[$i]
                    break
                }
            }
            if ($null -eq $sessionId) { continue }

            $state = "Desconhecido"
            if ($linhaLimpa -match '\b(Disc|Descon|Desconectado|Disconnected)\b') {
                $state = "Disc"
            } elseif ($linhaLimpa -match '\b(Active|Ativo)\b') {
                $state = "Active"
            }

            $sessoes += [PSCustomObject]@{
                Username  = $username
                SessionId = $sessionId
                State     = $state
            }
        }

        $LogData.Detalhes += "      -> $($sessoes.Count) sessão(ões) encontrada(s)."
        $LogData.Detalhes += "[2/4] Processando logoff..."

        foreach ($sessao in $sessoes) {
            if ($sessao.State -notin @("Disc", "Active")) {
                $LogData.Detalhes += "      SKIP [$($sessao.Username)] id=$($sessao.SessionId) — estado: $($sessao.State)"
                $LogData.Ignoradas++
                continue
            }
            if ($UsuariosProtegidos -contains $sessao.Username) {
                $LogData.Detalhes += "      SKIP [$($sessao.Username)] id=$($sessao.SessionId) — usuário protegido"
                $LogData.Ignoradas++
                continue
            }

            if ($sessao.State -eq "Disc" -and $EncerrarDisc) {
                if ($DryRun) {
                    $LogData.Detalhes += "      DRYRUN [DISC] [$($sessao.Username)] id=$($sessao.SessionId)"
                } else {
                    if (Encerrar-SessaoRemota -SessionId $sessao.SessionId) {
                        $LogData.Detalhes += "      LOGOFF [DISC] [$($sessao.Username)] id=$($sessao.SessionId)"
                        $LogData.EncerradasDisc++
                    } else {
                        $LogData.Detalhes += "      FALHA [DISC] [$($sessao.Username)] id=$($sessao.SessionId)"
                        $LogData.Erros++
                    }
                }
                continue
            }

            if ($sessao.State -eq "Active" -and $EncerrarIdle) {
                $idleMinutes = Get-SessionIdleMinutes -SessionId $sessao.SessionId
                if ($null -eq $idleMinutes) {
                    $LogData.Detalhes += "      SKIP [ACTIVE] [$($sessao.Username)] id=$($sessao.SessionId) — idle indisponível"
                    $LogData.Ignoradas++
                    continue
                }

                if ($idleMinutes -ge $IdleThresholdMinutes) {
                    if ($DryRun) {
                        $LogData.Detalhes += "      DRYRUN [IDLE] [$($sessao.Username)] id=$($sessao.SessionId) — idle $idleMinutes min"
                    } else {
                        if (Encerrar-SessaoRemota -SessionId $sessao.SessionId) {
                            $LogData.Detalhes += "      LOGOFF [IDLE] [$($sessao.Username)] id=$($sessao.SessionId) — idle $idleMinutes min"
                            $LogData.EncerradasIdle++
                        } else {
                            $LogData.Detalhes += "      FALHA [IDLE] [$($sessao.Username)] id=$($sessao.SessionId)"
                            $LogData.Erros++
                        }
                    }
                } else {
                    $LogData.Detalhes += "      KEEP [ACTIVE] [$($sessao.Username)] id=$($sessao.SessionId) — idle $idleMinutes min"
                    $LogData.Ignoradas++
                }
            }
        }

        $LogData.Detalhes += "[3/4] Resumo:"
        $LogData.Detalhes += "      -> Disc encerradas  : $($LogData.EncerradasDisc)"
        $LogData.Detalhes += "      -> Idle encerradas  : $($LogData.EncerradasIdle)"
        $LogData.Detalhes += "      -> Ignoradas        : $($LogData.Ignoradas)"
        $LogData.Detalhes += "      -> Erros            : $($LogData.Erros)"

        $total = $LogData.EncerradasDisc + $LogData.EncerradasIdle
        if ($total -eq 0) {
            $LogData.Mensagem = "Nenhuma sessão precisou ser encerrada."
        } else {
            $LogData.Mensagem = "Expurgo concluído: $total sessão(ões) encerrada(s) [$($LogData.EncerradasDisc) Disc + $($LogData.EncerradasIdle) Idle]."
        }

        if ($LogData.Erros -gt 0) {
            $LogData.StatusFinal = "ALERTA"
        }
    }
} catch {
    $LogData.StatusFinal = "ERRO FATAL"
    $LogData.Mensagem = "Falha crítica: $($_.Exception.Message)"
} finally {
    $LogData.Fim = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
    $LogData | ConvertTo-Json -Depth 4 -Compress | Write-Output
}