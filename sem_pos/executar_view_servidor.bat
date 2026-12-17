@echo off
rem SERVIDOR: Boa Vista (View) -> Sem POS (TODAS, data de venda) e Pagamento E Ajustes (TODAS, data de pagamento).
rem Fica em D:\Scripts\BoaVista\sem_pos e usa o .venv, o ms-playwright e o .env de D:\Scripts\BoaVista.
rem Arquivos: D:\Scripts\BoaVista\SemPOS_Todas e D:\Scripts\BoaVista\PagamentosAjustes
rem Log:      D:\Scripts\BoaVista\relatorios\execucao_view_completo.log
rem Depois do download importa o Sem POS no Consinco (importa_view_consinco.py --automatico --executar):
rem   27/11 a 30/11/2026 (BV_SEMPOS_INICIO/BV_SEMPOS_ATE), defasagem D-7, so dia nao importado e com a TESOURARIA FECHADA.
rem   Pagamento E Ajustes NAO e importado (travado). Para pular a importacao: set BV_SEM_IMPORTACAO=1
rem Uso: executar_view_servidor.bat                (padrao: --recuperar 3 = ultimos 3 dias ate ontem, pula o que ja existe)
rem      executar_view_servidor.bat --data 15/12/2026 --refazer
cd /d "%~dp0"
set "BASE=%~dp0.."
if not exist "%BASE%\.venv\Scripts\python.exe" (
  echo ERRO: %BASE%\.venv nao encontrado. Rode o instalar_boavista_servidor.ps1 -Instalar em D:\Scripts\BoaVista
  exit /b 1
)
if not exist "%BASE%\relatorios" mkdir "%BASE%\relatorios"
if exist "%BASE%\ms-playwright" set "PLAYWRIGHT_BROWSERS_PATH=%BASE%\ms-playwright"
set "PYTHONIOENCODING=utf-8"
set "ARGS=%*"
if "%ARGS%"=="" set "ARGS=--recuperar 3"
echo %date% %time% - inicio view completo (%ARGS%) usuario %USERNAME% >> "%BASE%\relatorios\execucao_view_completo.log"
"%BASE%\.venv\Scripts\python.exe" baixar_view_completo.py %ARGS% >> "%BASE%\relatorios\execucao_view_completo.log" 2>&1
set RC=%ERRORLEVEL%
echo %date% %time% - fim view completo: codigo de saida %RC% >> "%BASE%\relatorios\execucao_view_completo.log"
if "%BV_SEM_IMPORTACAO%"=="1" exit /b %RC%
echo %date% %time% - inicio importacao Sem POS (automatico) >> "%BASE%\relatorios\execucao_view_completo.log"
"%BASE%\.venv\Scripts\python.exe" importa_view_consinco.py --automatico --executar >> "%BASE%\relatorios\execucao_view_completo.log" 2>&1
set RC2=%ERRORLEVEL%
echo %date% %time% - fim importacao Sem POS: codigo de saida %RC2% >> "%BASE%\relatorios\execucao_view_completo.log"
if not "%RC%"=="0" exit /b %RC%
exit /b %RC2%
