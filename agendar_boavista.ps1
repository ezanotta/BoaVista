# Cria a tarefa agendada "BoaVista POS" no servidor: roda executar_boavista.bat todo dia,
# "estando o usuario conectado ou nao". Cada execucao pega os dias pendentes ate ontem (--recuperar 7):
# baixa no View, sai do site, importa no Consinco e gera o relatorio por loja em relatorios\.
# Rode no servidor, em D:\Scripts\BoaVista, num PowerShell como ADMINISTRADOR:
#   powershell -ExecutionPolicy Bypass -File .\agendar_boavista.ps1
#   powershell -ExecutionPolicy Bypass -File .\agendar_boavista.ps1 -Hora 08:00
# A senha do Windows e pedida numa janela do proprio Windows e fica so no Agendador de Tarefas.
param(
    [string]$Nome = "BoaVista POS",
    [string]$Hora = "07:00"
)
$ErrorActionPreference = "Stop"
$Pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
$Bat = Join-Path $Pasta "executar_boavista.bat"
if (-not (Test-Path $Bat)) { throw "Nao achei $Bat" }
$Elevado = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $Elevado) { throw "Abra o PowerShell como administrador (clique direito > Executar como administrador)." }

wevtutil set-log Microsoft-Windows-TaskScheduler/Operational /enabled:true

$Usuario = "$env:USERDOMAIN\$env:USERNAME"
$cred = Get-Credential -UserName $Usuario -Message "Senha do Windows de $Usuario (fica guardada so no Agendador de Tarefas)"
if (-not $cred) { throw "Cancelado." }

$acao = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$Bat`"" -WorkingDirectory $Pasta
$gatilho = New-ScheduledTaskTrigger -Daily -At $Hora
$config = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $Nome -Action $acao -Trigger $gatilho -Settings $config -RunLevel Highest `
    -User $cred.UserName -Password $cred.GetNetworkCredential().Password -Force `
    -Description "BoaVista View -> Consinco (vendas POS). Relatorios e log em $Pasta\relatorios" | Out-Null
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
Write-Host "Acompanhar:   Get-Content '$Pasta\relatorios\execucao_agendada.log' -Tail 40 -Wait -Encoding UTF8"
