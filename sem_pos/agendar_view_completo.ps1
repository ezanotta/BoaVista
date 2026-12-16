# Cria a tarefa agendada SEPARADA "BoaVista SemPOS Pagamentos" no servidor (Windows Server 2022).
# Ela roda sem_pos\executar_view_servidor.bat todo dia, "estando o usuario conectado ou nao":
#   - Sem POS, Op. de Cartoes = TODAS, por data de VENDA      -> D:\Scripts\BoaVista\SemPOS_Todas
#   - Pagamento E Ajustes, Op. de Cartoes = TODAS, por data de PAGAMENTO -> D:\Scripts\BoaVista\PagamentosAjustes
#   - ultimos 3 dias ate ontem (pula o que ja existe); logout do View no fim.
# NAO mexe na tarefa "BoaVista Rotina Diaria" (continua como esta).
#
# Instalar: copie a pasta sem_pos para D:\Scripts\BoaVista\sem_pos e, num PowerShell como ADMINISTRADOR:
#   cd D:\Scripts\BoaVista\sem_pos
#   powershell -ExecutionPolicy Bypass -File .\agendar_view_completo.ps1 -Hora 09:00
# Use um horario diferente da "BoaVista Rotina Diaria" (o mesmo usuario do View nao deve logar duas vezes ao mesmo tempo).
# A senha do Windows e pedida numa janela do proprio Windows e fica so no Agendador de Tarefas.
param(
    [string]$Nome = "BoaVista SemPOS Pagamentos",
    [string]$Hora = "09:00",
    [string]$Parametros = ""
)
$ErrorActionPreference = "Stop"
$Pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
$Base = Split-Path -Parent $Pasta
$Bat = Join-Path $Pasta "executar_view_servidor.bat"
if (-not (Test-Path $Bat)) { throw "Nao achei $Bat" }
foreach ($f in "baixar_view_completo.py", "baixar_sem_pos.py", "baixar_pagamentos_ajustes.py") {
    if (-not (Test-Path (Join-Path $Pasta $f))) { throw "Falta $f em $Pasta" }
}
if (-not (Test-Path (Join-Path $Base ".venv\Scripts\python.exe"))) { throw "Falta $Base\.venv (rode instalar_boavista_servidor.ps1 -Instalar)" }
if (-not (Test-Path (Join-Path $Base ".env"))) { Write-Host "ATENCAO: nao achei $Base\.env (precisa de VIEW_USUARIO / VIEW_SENHA)" -ForegroundColor Red }
$Elevado = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $Elevado) { throw "Abra o PowerShell como administrador (clique direito > Executar como administrador)." }

# Aviso se o horario bate com a rotina diaria
$rotina = Get-ScheduledTask -TaskName "BoaVista Rotina Diaria" -ErrorAction SilentlyContinue
if ($rotina) {
    $hr = ($rotina.Triggers | Select-Object -First 1).StartBoundary
    Write-Host "Tarefa 'BoaVista Rotina Diaria' existe (inicio: $hr) e NAO sera alterada."
    if ($hr -and ([datetime]$hr).ToString("HH:mm") -eq $Hora) {
        throw "Mesmo horario da 'BoaVista Rotina Diaria' ($Hora). Escolha outro com -Hora."
    }
}

# Estrutura de pastas dentro de D:\Scripts\BoaVista (cria o que faltar e mostra)
Write-Host ""
Write-Host "Pastas em ${Base}:"
foreach ($sub in "SemPOS_Todas", "SemPOS_Todas\log", "PagamentosAjustes", "PagamentosAjustes\log", "relatorios_view", "relatorios") {
    $d = Join-Path $Base $sub
    if (Test-Path $d) { Write-Host "  [ok]    $d" }
    else { New-Item -ItemType Directory -Path $d | Out-Null; Write-Host "  [criada] $d" -ForegroundColor Yellow }
}
Write-Host ""

wevtutil set-log Microsoft-Windows-TaskScheduler/Operational /enabled:true

$Usuario = "$env:USERDOMAIN\$env:USERNAME"
$cred = Get-Credential -UserName $Usuario -Message "Senha do Windows de $Usuario (fica guardada so no Agendador de Tarefas)"
if (-not $cred) { throw "Cancelado." }

$argumento = "/c `"$Bat`""
if ($Parametros) { $argumento = "/c `"`"$Bat`" $Parametros`"" }
$acao = New-ScheduledTaskAction -Execute "cmd.exe" -Argument $argumento -WorkingDirectory $Pasta
$gatilho = New-ScheduledTaskTrigger -Daily -At $Hora
$config = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $Nome -Action $acao -Trigger $gatilho -Settings $config -RunLevel Highest `
    -User $cred.UserName -Password $cred.GetNetworkCredential().Password -Force `
    -Description "BoaVista View: Sem POS (TODAS) e Pagamento E Ajustes (TODAS). Log em $Base\relatorios\execucao_view_completo.log" | Out-Null
$cred = $null

$t = Get-ScheduledTask -TaskName $Nome
$i = Get-ScheduledTaskInfo -TaskName $Nome
Write-Host ""
Write-Host "Tarefa '$Nome' criada:" -ForegroundColor Green
Write-Host "  Usuario.........: $($t.Principal.UserId) ($($t.Principal.LogonType), $($t.Principal.RunLevel))"
Write-Host "  Acao............: $($t.Actions[0].Execute) $($t.Actions[0].Arguments)"
Write-Host "  Diariamente as..: $Hora"
Write-Host "  Proxima execucao: $($i.NextRunTime)"
Write-Host ""
Write-Host "Testar agora: Start-ScheduledTask -TaskName '$Nome'"
Write-Host "Acompanhar:   Get-Content '$Base\relatorios\execucao_view_completo.log' -Tail 40 -Wait -Encoding UTF8"
Write-Host "Arquivos:     $Base\SemPOS_Todas  e  $Base\PagamentosAjustes"
