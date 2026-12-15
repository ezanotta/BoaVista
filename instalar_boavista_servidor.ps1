<#
  Instala e confere o projeto BoaVista (View -> Consinco) no servidor.

  ETAPA 1 - no NOTEBOOK (copia os scripts para o servidor):
    powershell -ExecutionPolicy Bypass -File .\instalar_boavista_servidor.ps1 -Copiar
    (opcional) -CopiarEnv : copia SO as chaves ORACLE_*, VIEW_*, DISCORD_*, TELEGRAM_*, SMTP_*, EMAIL_* e CA_EXTRA_PEM do .env do notebook para o .env do servidor

  ETAPA 2 - no SERVIDOR (Windows Server 2022), em D:\Scripts\BoaVista:
    powershell -ExecutionPolicy Bypass -File .\instalar_boavista_servidor.ps1 -Instalar
    (sem -Instalar ele so confere e diz o que falta)

  Gera verificacao_boavista_<data>.txt com OK / FALHA de cada item. Nunca mostra senhas.
#>
param(
    [switch]$Copiar,
    [switch]$CopiarEnv,
    [switch]$Instalar,
    [string]$Origem  = "$env:USERPROFILE\Downloads\BoaVista",
    [string]$EnvNotebook = "$env:USERPROFILE\OneDrive\Estancia\consinco_acesso\.env",
    [string]$Destino = "\\10.255.116.30\d$\Scripts\BoaVista",
    [string]$PastaServidor = "D:\Scripts\BoaVista",
    [string]$PythonVersao = "3.12.10"
)

$ErrorActionPreference = "Stop"
$Arquivos = @("boavista_diario.py", "importa_pos_consinco.py", "conferencia.sql", "instalar_boavista_servidor.ps1", "executar_boavista.bat", "agendar_boavista.ps1", "notificar.py", "relatorio_pdf.py", "rotina_diaria.py", "rotina_pdf.py", "relatorio_parametros_tesouraria.py", "executar_rotina.bat", "sql\criar_tabelas_backup.sql", "sql\desfazer_vinculo.sql", "sql\desfazer_conciliacao.sql", "sql\listar_lotes.sql")
$Pacotes  = @("oracledb==26.2.0", "playwright==1.66.0", "pypdf==7.3.1", "cryptography==51.0.1", "reportlab==5.1.3")
$ChavesObrig = @("ORACLE_HOST", "ORACLE_USER", "ORACLE_PASSWORD", "VIEW_USUARIO", "VIEW_SENHA")

function Ler-Env([string]$caminho) {
    $h = @{}
    if (Test-Path $caminho) {
        foreach ($l in Get-Content -Path $caminho -Encoding UTF8) {
            $t = $l.Trim()
            if ($t -and -not $t.StartsWith("#") -and $t.Contains("=")) {
                $i = $t.IndexOf("=")
                $h[$t.Substring(0, $i).Trim()] = $t.Substring($i + 1).Trim()
            }
        }
    }
    return $h
}

# =====================================================================  ETAPA 1: COPIAR
if ($Copiar) {
    Write-Host "Copiando de $Origem para $Destino"
    if (-not (Test-Path $Destino)) { New-Item -ItemType Directory -Path $Destino -Force | Out-Null }
    $manifesto = @()
    foreach ($a in $Arquivos) {
        $src = Join-Path $Origem $a
        if (-not (Test-Path $src)) { throw "Nao achei $src" }
        $dst = Join-Path $Destino $a
        $dir = Split-Path -Parent $dst
        if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        Copy-Item $src $dst -Force
        $hash = (Get-FileHash $src -Algorithm SHA256).Hash
        $manifesto += "$a;$hash"
        Write-Host "  copiado $a"
    }
    $manifesto | Set-Content -Path (Join-Path $Destino "manifesto.txt") -Encoding UTF8

    if ($CopiarEnv) {
        $envNb = Ler-Env $EnvNotebook
        $envSrv = Join-Path $Destino ".env"
        $existente = Ler-Env $envSrv
        $linhas = @("# BoaVista - gerado por instalar_boavista_servidor.ps1 em $(Get-Date -Format 'dd/MM/yyyy HH:mm')")
        foreach ($k in ($envNb.Keys | Where-Object { $_ -like "ORACLE_*" -or $_ -like "VIEW_*" -or $_ -like "DISCORD_*" -or $_ -like "TELEGRAM_*" -or $_ -like "SMTP_*" -or $_ -like "EMAIL_*" -or $_ -eq "CA_EXTRA_PEM" } | Sort-Object)) {
            $existente[$k] = $envNb[$k]
        }
        foreach ($k in ($existente.Keys | Sort-Object)) { $linhas += "$k=$($existente[$k])" }
        $linhas | Set-Content -Path $envSrv -Encoding UTF8
        Write-Host "  .env do servidor atualizado com as chaves ORACLE_*, VIEW_*, DISCORD_*, TELEGRAM_*, SMTP_*, EMAIL_* (valores nao exibidos)"
        if ($envNb["CA_EXTRA_PEM"]) { Write-Host "  ATENCAO: CA_EXTRA_PEM aponta para um arquivo do notebook; confira se esse caminho existe no servidor." }
    } elseif (-not (Test-Path (Join-Path $Destino ".env"))) {
        Write-Host "  ATENCAO: o servidor ainda nao tem .env. Rode de novo com -CopiarEnv ou crie $PastaServidor\.env"
    }
    Write-Host "`nPronto. Agora, NO SERVIDOR:"
    Write-Host "  cd $PastaServidor"
    Write-Host "  powershell -ExecutionPolicy Bypass -File .\instalar_boavista_servidor.ps1 -Instalar"
    exit 0
}

# =====================================================================  ETAPA 2: CONFERIR / INSTALAR (servidor)
$pasta = $PSScriptRoot
$rel = New-Object System.Collections.Generic.List[string]
$falhas = 0
function Item([bool]$ok, [string]$texto) {
    $s = if ($ok) { "OK   " } else { "FALHA" }
    if (-not $ok) { $script:falhas++ }
    $linha = "$s  $texto"
    Write-Host $linha -ForegroundColor $(if ($ok) { "Green" } else { "Red" })
    $script:rel.Add($linha)
}
$rel.Add("Verificacao BoaVista - $(Get-Date -Format 'dd/MM/yyyy HH:mm:ss') - $env:COMPUTERNAME - pasta $pasta")
$rel.Add("Modo: " + $(if ($Instalar) { "conferir e instalar" } else { "so conferir" }))
$rel.Add("")

# 1) Sistema
$os = (Get-CimInstance Win32_OperatingSystem).Caption
Item $true "Sistema: $os"

# 2) Arquivos e versoes (manifesto gerado no notebook)
$manif = Join-Path $pasta "manifesto.txt"
foreach ($a in $Arquivos) {
    $p = Join-Path $pasta $a
    if (-not (Test-Path $p)) { Item $false "Arquivo $a nao encontrado"; continue }
    $esperado = $null
    if (Test-Path $manif) {
        $l = Get-Content $manif | Where-Object { $_ -like "$a;*" } | Select-Object -First 1
        if ($l) { $esperado = $l.Split(";")[1] }
    }
    $atual = (Get-FileHash $p -Algorithm SHA256).Hash
    if ($esperado) { Item ($esperado -eq $atual) "Arquivo $a (versao igual a do notebook: $($esperado -eq $atual))" }
    else { Item $true "Arquivo $a presente (sem manifesto para comparar versao)" }
}

# 3) Python
$py = $null
foreach ($c in @("py -3.12", "python")) {
    try {
        $v = & cmd /c "$c --version 2>&1"
        if ($LASTEXITCODE -eq 0 -and $v -match "Python 3\.(\d+)") { if ([int]$Matches[1] -ge 10) { $py = $c; break } }
    } catch {}
}
if (-not $py -and $Instalar) {
    $url = "https://www.python.org/ftp/python/$PythonVersao/python-$PythonVersao-amd64.exe"
    $exe = Join-Path $env:TEMP "python-$PythonVersao-amd64.exe"
    Write-Host "Baixando Python $PythonVersao de $url"
    try {
        Invoke-WebRequest -Uri $url -OutFile $exe -UseBasicParsing
        Start-Process -FilePath $exe -ArgumentList "/quiet InstallAllUsers=1 PrependPath=1 Include_launcher=1" -Wait
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
        $py = "py -3.12"
    } catch { Item $false "Instalacao do Python falhou: $($_.Exception.Message). Instale manualmente o Python 3.12 (64 bits) e rode de novo." }
}
if ($py) { Item $true "Python: $(& cmd /c "$py --version 2>&1")" } else { Item $false "Python 3.10+ nao encontrado (rode com -Instalar ou instale o Python 3.12)" }

# 4) Ambiente virtual + pacotes
$venvPy = Join-Path $pasta ".venv\Scripts\python.exe"
if ($py -and -not (Test-Path $venvPy) -and $Instalar) {
    & cmd /c "$py -m venv `"$pasta\.venv`""
}
Item (Test-Path $venvPy) "Ambiente virtual .venv"
if (Test-Path $venvPy) {
    if ($Instalar) {
        & $venvPy -m pip install --upgrade pip --quiet
        & $venvPy -m pip install @Pacotes --quiet
    }
    foreach ($pk in $Pacotes) {
        $nome = $pk.Split("=")[0]
        $ver = & $venvPy -c "import importlib.metadata as m; print(m.version('$nome'))" 2>$null
        Item ($LASTEXITCODE -eq 0) "Pacote $nome $ver (esperado $pk)"
    }
    # Chromium dentro da pasta do projeto, para funcionar com qualquer usuario / tarefa agendada
    $env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $pasta "ms-playwright"
    if ($Instalar) { & $venvPy -m playwright install chromium }
    $chrom = Test-Path (Join-Path $pasta "ms-playwright\chromium*")
    Item $chrom "Navegador Chromium do Playwright ($pasta\ms-playwright)"
}

# 5) .env
$envSrv = Join-Path $pasta ".env"
$cfg = Ler-Env $envSrv
Item (Test-Path $envSrv) ".env em $envSrv"
foreach ($k in $ChavesObrig) { Item ([bool]$cfg[$k]) ".env: $k preenchida" }
Item ([bool]($cfg["ORACLE_SERVICE"] -or $cfg["ORACLE_SID"] -or $cfg["ORACLE_DSN"])) ".env: ORACLE_SERVICE ou ORACLE_SID preenchida"
Item ([bool]$cfg["DISCORD_WEBHOOK_URL"]) ".env: DISCORD_WEBHOOK_URL preenchida (aviso no Discord)"
Item ([bool]($cfg["TELEGRAM_BOT_TOKEN"] -and $cfg["TELEGRAM_CHAT_ID"])) ".env: TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID preenchidas (aviso no Telegram)"
Item ([bool]($cfg["SMTP_HOST"] -and $cfg["EMAIL_DE"] -and $cfg["EMAIL_PARA"])) ".env: SMTP_HOST, EMAIL_DE e EMAIL_PARA preenchidas (aviso por e-mail)"
Item ([bool]$cfg["EMAIL_PDF_SENHA"]) ".env: EMAIL_PDF_SENHA preenchida (PDF com senha no e-mail)"
if ($cfg["CA_EXTRA_PEM"]) { Item (Test-Path $cfg["CA_EXTRA_PEM"]) ".env: arquivo do CA_EXTRA_PEM existe no servidor" }

# 6) Rede
$t = Test-NetConnection -ComputerName "viewsystem.com.br" -Port 443 -WarningAction SilentlyContinue
Item $t.TcpTestSucceeded "Rede: viewsystem.com.br:443"
foreach ($h in @("api.telegram.org", "discord.com")) {
    $tn = Test-NetConnection -ComputerName $h -Port 443 -WarningAction SilentlyContinue
    Item $tn.TcpTestSucceeded "Rede: ${h}:443"
}
if ($cfg["ORACLE_HOST"]) {
    $porta = if ($cfg["ORACLE_PORT"]) { [int]$cfg["ORACLE_PORT"] } else { 1521 }
    $t2 = Test-NetConnection -ComputerName $cfg["ORACLE_HOST"] -Port $porta -WarningAction SilentlyContinue
    Item $t2.TcpTestSucceeded "Rede: Oracle (host do .env):$porta"
}

# 7) Pasta de relatorios gravavel
try {
    $r = Join-Path $pasta "relatorios"; New-Item -ItemType Directory -Path $r -Force | Out-Null
    $tmp = Join-Path $r "_teste_escrita.tmp"; "x" | Set-Content $tmp; Remove-Item $tmp
    Item $true "Pasta relatorios gravavel"
} catch { Item $false "Pasta relatorios sem permissao de escrita" }

# 8) Teste real: Oracle + login/logout no View (nao baixa nem grava nada)
if ((Test-Path $venvPy) -and (Test-Path (Join-Path $pasta "boavista_diario.py"))) {
    Push-Location $pasta
    $saida = & $venvPy boavista_diario.py --testar 2>&1
    $cod = $LASTEXITCODE
    Pop-Location
    foreach ($l in $saida) { $rel.Add("       $l") ; Write-Host "       $l" }
    Item ($cod -eq 0) "Teste do script (Oracle + View)"
}

$rel.Add("")
$rel.Add($(if ($falhas -eq 0) { "RESULTADO: tudo OK. Pode rodar o periodo." } else { "RESULTADO: $falhas item(ns) com FALHA." }))
$arq = Join-Path $pasta ("verificacao_boavista_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".txt")
$rel | Set-Content -Path $arq -Encoding UTF8
Write-Host "`nRelatorio da verificacao: $arq"
if ($falhas -eq 0) {
    Write-Host "Para rodar o periodo:"
    Write-Host "  cd $pasta"
    Write-Host "  .\.venv\Scripts\python.exe boavista_diario.py --testar-aviso     (mensagem de teste no Telegram, Discord e e-mail)"
    Write-Host "  Start-ScheduledTask -TaskName 'BoaVista POS'                      (roda a tarefa agendada agora)"
    Write-Host "  .\.venv\Scripts\python.exe rotina_diaria.py --simular             (rotina completa D-1 SEM gravar nada)"
}
exit $falhas
