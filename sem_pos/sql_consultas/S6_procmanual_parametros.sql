-- S6 - SOMENTE LEITURA. Como o processamento manual escolhe as linhas, e o parametro de importacao automatica.

-- 1) Corpo de FIP_PROCMANUAL (chamada pelo Salvar com psImportarArquivos='N')
WITH src AS (SELECT line, text FROM all_source WHERE name = 'PKG_FITITULONSU' AND type = 'PACKAGE BODY'),
ini AS (SELECT MIN(line) AS l FROM src WHERE UPPER(text) LIKE '%PROCEDURE FIP_PROCMANUAL%')
SELECT s.line, RTRIM(s.text, CHR(10)) AS texto FROM src s, ini
 WHERE s.line BETWEEN ini.l AND ini.l + 70
 ORDER BY s.line;

-- 2) Parametros da baixa NSU (tem diretorio/importacao automatica configurada?)
SELECT * FROM fi_parambaixatitnsu;

-- 3) Algum job do banco chama FIP_EXECUTARPROCESSO?
SELECT job, what, next_date, broken FROM dba_jobs WHERE UPPER(what) LIKE '%FITITULONSU%';
SELECT job_name, enabled, state, SUBSTR(job_action, 1, 200) AS acao FROM all_scheduler_jobs
 WHERE UPPER(job_action) LIKE '%FITITULONSU%';
