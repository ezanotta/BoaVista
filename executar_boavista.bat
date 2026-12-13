@echo off
rem BoaVista (View) -> Consinco: baixa, importa e gera relatorio dos dias pendentes ate ontem.
rem Uso: executar_boavista.bat            (padrao: --recuperar 7)
rem      executar_boavista.bat --data 10/12/2026
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo ERRO: .venv nao encontrado. Rode: powershell -ExecutionPolicy Bypass -File .\instalar_boavista_servidor.ps1 -Instalar
  exit /b 1
)
if not exist "relatorios" mkdir "relatorios"
if exist "%~dp0ms-playwright" set "PLAYWRIGHT_BROWSERS_PATH=%~dp0ms-playwright"
set "PYTHONIOENCODING=utf-8"
set "ARGS=%*"
if "%ARGS%"=="" set "ARGS=--recuperar 7"
echo %date% %time% - inicio (%ARGS%) usuario %USERNAME% >> "relatorios\execucao_agendada.log"
".venv\Scripts\python.exe" boavista_diario.py %ARGS% >> "relatorios\execucao_agendada.log" 2>&1
set RC=%ERRORLEVEL%
echo %date% %time% - fim: codigo de saida %RC% >> "relatorios\execucao_agendada.log"
exit /b %RC%
