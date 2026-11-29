param (
    [string]$TaskName,
    [string]$Action # 'Pause' ou 'Resume'
)

$LogData = @{
    Script = "Toggle Tarefa ($Action)"
    Inicio = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
    Computador = $env:COMPUTERNAME
    StatusFinal = "SUCESSO"
    Detalhes = @()
    Mensagem = ""
}

try {
    if ($Action -eq "Pause") {
        Disable-ScheduledTask -TaskName $TaskName -ErrorAction Stop | Out-Null
        $LogData.Mensagem = "Tarefa '$TaskName' pausada com sucesso."
    } elseif ($Action -eq "Resume") {
        Enable-ScheduledTask -TaskName $TaskName -ErrorAction Stop | Out-Null
        $LogData.Mensagem = "Tarefa '$TaskName' retomada com sucesso."
    } else {
        throw "Ação desconhecida: $Action"
    }
} catch {
    $LogData.StatusFinal = "ERRO"
    $LogData.Mensagem = "Falha na ação $Action: $($_.Exception.Message)"
} finally {
    $LogData.Fim = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
    $LogData | ConvertTo-Json -Depth 3 -Compress | Write-Output
}