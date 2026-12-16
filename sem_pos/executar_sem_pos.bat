@echo off
rem BoaVista (View): baixa o TXT "Transacoes Sem POS", um arquivo por operadora de cartao.
rem Uso: executar_sem_pos.bat                       (ontem, todas as operadoras)
rem      executar_sem_pos.bat --data 15/12/2026
rem      executar_sem_pos.bat --data 01/12/2026 --ate 15/12/2026
cd /d "%~dp0"
set "PY=python"
if exist "..\.venv\Scripts\python.exe" set "PY=..\.venv\Scripts\python.exe"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if exist "..\ms-playwright" set "PLAYWRIGHT_BROWSERS_PATH=%~dp0..\ms-playwright"
set "PYTHONIOENCODING=utf-8"
"%PY%" baixar_sem_pos.py %*
exit /b %ERRORLEVEL%
