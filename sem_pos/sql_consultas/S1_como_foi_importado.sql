-- S1 - SOMENTE LEITURA (SELECT). Nao grava nada.
-- Objetivo: descobrir como os arquivos SEM POS e de PAGAMENTO/AJUSTE do View ja foram importados
-- no Consinco antes (out/nov a equipe importou EEXTRATO_*_SEM_POS manualmente).

-- 1) Colunas das tabelas de arquivo/transacao usadas pela importacao de cartao
SELECT table_name, column_id, column_name, data_type
  FROM all_tab_columns
 WHERE table_name IN ('FI_BAIXACARTAOARQUIVO','FI_BAIXACARTAOTRANSACAO','FI_TSPARAMRETORNOPOS')
 ORDER BY table_name, column_id;

-- 2) Arquivos ja importados, agrupados pelo "tipo" que aparece no nome
SELECT CASE
         WHEN UPPER(arquivo) LIKE '%SEM_POS%' THEN 'SEM_POS'
         WHEN UPPER(arquivo) LIKE '%\_POS.%' ESCAPE '\' THEN 'POS'
         ELSE 'OUTRO'
       END AS tipo,
       COUNT(*) AS qtd_registros
  FROM fi_baixacartaoarquivo
 GROUP BY CASE
         WHEN UPPER(arquivo) LIKE '%SEM_POS%' THEN 'SEM_POS'
         WHEN UPPER(arquivo) LIKE '%\_POS.%' ESCAPE '\' THEN 'POS'
         ELSE 'OUTRO'
       END;

-- 3) Ultimos 40 registros de arquivo que NAO sao POS (Sem POS, pagamento, outros), com todas as colunas
SELECT *
  FROM (SELECT a.* FROM fi_baixacartaoarquivo a
         WHERE UPPER(a.arquivo) NOT LIKE '%\_POS.%' ESCAPE '\'
            OR UPPER(a.arquivo) LIKE '%SEM_POS%'
         ORDER BY ROWID DESC)
 WHERE ROWNUM <= 40;

-- 4) Pacotes/procedures que citam SEM POS ou layout de PAGAMENTO no codigo-fonte (para saber qual tela/rotina)
SELECT name, type, line, TRIM(text) AS texto
  FROM all_source
 WHERE (UPPER(text) LIKE '%SEMPOS%' OR UPPER(text) LIKE '%SEM_POS%' OR UPPER(text) LIKE '%SEM POS%')
   AND ROWNUM <= 60
 ORDER BY name, line;
