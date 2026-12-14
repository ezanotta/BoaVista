@echo off
rem Rotina diaria completa (D-1): caixa -> Boa Vista -> vinculo (script A) -> Concilia Todos -> PDF/avisos.
rem Uso: executar_rotina.bat              (executa; janela padrao de 3 dias ate ontem)
rem      executar_rotina.bat --simular    (nada gravado no Consinco)
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo ERRO: .venv nao encontrado. Rode: powershell -ExecutionPolicy Bypass -File .\instalar_boavista_servidor.ps1 -Instalar
  exit /b 1
)
if not exist "relatorios" mkdir "relatorios"
if exist "%~dp0ms-playwright" set "PLAYWRIGHT_BROWSERS_PATH=%~dp0ms-playwright"
set "PYTHONIOENCODING=utf-8"
echo %date% %time% - inicio rotina (%*) usuario %USERNAME% >> "relatorios\execucao_rotina.log"
".venv\Scripts\python.exe" rotina_diaria.py %* >> "relatorios\execucao_rotina.log" 2>&1
set RC=%ERRORLEVEL%
echo %date% %time% - fim rotina: codigo de saida %RC% >> "relatorios\execucao_rotina.log"
exit /b %RC%
