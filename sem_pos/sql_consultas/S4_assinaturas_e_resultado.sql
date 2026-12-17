-- S4 - SOMENTE LEITURA. Assinaturas das procedures da tela CAP00064 e resultado do 27/11 apos o Salvar.

-- 1) Parametros de FIP_GRAVAPADRAO e FIP_EXECUTARPROCESSO
SELECT object_name, overload, position, argument_name, in_out, data_type
  FROM all_arguments
 WHERE package_name = 'PKG_FITITULONSU'
   AND object_name IN ('FIP_GRAVAPADRAO', 'FIP_EXECUTARPROCESSO')
 ORDER BY object_name, overload, position;

-- 2) Cabecalho e COMMIT/ROLLBACK dentro de FIP_EXECUTARPROCESSO e FIP_GRAVAPADRAO (corpo do pacote)
WITH src AS (
  SELECT line, text FROM all_source
   WHERE name = 'PKG_FITITULONSU' AND type = 'PACKAGE BODY'),
ini AS (
  SELECT MIN(CASE WHEN UPPER(text) LIKE '%PROCEDURE FIP_EXECUTARPROCESSO%' THEN line END) AS l_exec,
         MIN(CASE WHEN UPPER(text) LIKE '%PROCEDURE FIP_GRAVAPADRAO%' THEN line END) AS l_grava
    FROM src)
SELECT s.line, TRIM(s.text) AS texto
  FROM src s, ini
 WHERE (s.line BETWEEN ini.l_exec AND ini.l_exec + 25)
    OR (s.line BETWEEN ini.l_grava AND ini.l_grava + 15)
    OR ((UPPER(s.text) LIKE '%COMMIT%' OR UPPER(s.text) LIKE '%ROLLBACK%')
        AND (s.line BETWEEN ini.l_exec AND ini.l_exec + 600 OR s.line BETWEEN ini.l_grava AND ini.l_grava + 600))
 ORDER BY s.line;

-- 3) Resultado do 27/11 (seqarquivo 1102198) por status e loja
SELECT t.status, t.nroempresa, COUNT(*) AS linhas, SUM(t.vlrtotal) AS vlrtotal,
       SUM(CASE WHEN t.seqtitulo IS NOT NULL THEN 1 ELSE 0 END) AS com_titulo
  FROM fi_baixacartaotransacao t
 WHERE t.seqarquivo = 1102198
 GROUP BY t.status, t.nroempresa
 ORDER BY t.status, t.nroempresa;

SELECT SUBSTR(REGEXP_REPLACE(t.motivorejeicao, '[0-9]+', '#'), 1, 90) AS motivo, COUNT(*) AS qtd
  FROM fi_baixacartaotransacao t
 WHERE t.seqarquivo = 1102198 AND t.status = 'R'
 GROUP BY SUBSTR(REGEXP_REPLACE(t.motivorejeicao, '[0-9]+', '#'), 1, 90)
 ORDER BY qtd DESC;
