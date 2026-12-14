-- SOMENTE LEITURA. Lotes gravados pela rotina (e pelos scripts de 14/12), do mais novo para o mais antigo.
SELECT 'VINCULO' tipo, bkp_lote, MIN(bkp_data) gravado_em, COUNT(*) vendas
  FROM bv_bkp_pos GROUP BY bkp_lote
UNION ALL
SELECT 'CONCILIACAO', bkp_lote, MIN(bkp_data), COUNT(*)
  FROM bv_bkp_conc GROUP BY bkp_lote
 ORDER BY 3 DESC;
