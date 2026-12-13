-- Consultas SOMENTE LEITURA para confirmar o que o script de importação assume.

-- 1) Corpo de FIP_BUSCASEQFI: confirma se o valor gerado é o nº de processamento
WITH ini AS (
  SELECT owner, MIN(line) AS line
  FROM all_source
  WHERE name = 'PKG_FINANCEIRO' AND type = 'PACKAGE BODY'
    AND UPPER(text) LIKE '%PROCEDURE FIP_BUSCASEQFI%'
  GROUP BY owner
)
SELECT a.line, a.text
FROM all_source a JOIN ini ON a.owner = ini.owner
WHERE a.name = 'PKG_FINANCEIRO' AND a.type = 'PACKAGE BODY'
  AND a.line BETWEEN ini.line AND ini.line + 30
ORDER BY a.line;

-- 2) Corpo de FIP_INSERELINHAARQUIVO: mostra em que tabela a linha é gravada
--    e como PNNUMLINHA é usado (se começa em 1)
WITH ini AS (
  SELECT owner, MIN(line) AS line
  FROM all_source
  WHERE name = 'PKG_FINEXXERATITCARTAO' AND type = 'PACKAGE BODY'
    AND UPPER(text) LIKE '%PROCEDURE FIP_INSERELINHAARQUIVO%'
  GROUP BY owner
)
SELECT a.line, a.text
FROM all_source a JOIN ini ON a.owner = ini.owner
WHERE a.name = 'PKG_FINEXXERATITCARTAO' AND a.type = 'PACKAGE BODY'
  AND a.line BETWEEN ini.line AND ini.line + 40
ORDER BY a.line;

-- 3) Resultado da importação de 01/12/2026 (nº de processamento 3990718)
SELECT COUNT(*) AS qtd, MIN(dtamovimento), MAX(dtamovimento)
FROM fi_baixacartaotransacao
WHERE nroprocessamento = 3990718;

SELECT COUNT(*) AS qtd, SUM(vlrtotal) AS total
FROM fi_tsncartaotranspos
WHERE dtamovimento = DATE '2026-12-01';
