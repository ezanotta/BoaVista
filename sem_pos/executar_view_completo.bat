@echo off
rem BoaVista (View): baixa Sem POS (TODAS, por data de venda) e Pagamento E Ajustes (TODAS, por data de pagamento)
rem em pastas separadas: ..\SemPOS_Todas e ..\PagamentosAjustes. Logout no fim.
rem Uso: executar_view_completo.bat                       (ontem)
rem      executar_view_completo.bat --data 15/12/2026
rem      executar_view_completo.bat --data 01/12/2026 --ate 15/12/2026
cd /d "%~dp0"
set "PY=python"
if exist "..\.venv\Scripts\python.exe" set "PY=..\.venv\Scripts\python.exe"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if exist "..\ms-playwright" set "PLAYWRIGHT_BROWSERS_PATH=%~dp0..\ms-playwright"
set "PYTHONIOENCODING=utf-8"
"%PY%" baixar_view_completo.py %*
exit /b %ERRORLEVEL%
