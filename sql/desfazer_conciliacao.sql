-- DESFAZ um lote de CONCILIACAO (rotina diaria ou H1, lote CONC_...) (volta CONCILIADO/ORIGEM/usuario/data ao backup).
-- Troque o nome do lote (aparece na saida do H1). Command Window, set serveroutput on.
DECLARE
  vsLote VARCHAR2(30) := 'TROQUE_PELO_LOTE';  -- ex.: CONC_L2_20261215_060012
  vn NUMBER;
BEGIN
  UPDATE fi_tsmovtoopedetalhe a
     SET (a.conciliado, a.origem, a.usualteracao, a.dtaalteracao) =
         (SELECT b.conciliado, b.origem, b.usualteracao, b.dtaalteracao
            FROM bv_bkp_conc b WHERE b.bkp_lote = vsLote AND b.seqdetalhe = a.seqdetalhe)
   WHERE a.seqdetalhe IN (SELECT b.seqdetalhe FROM bv_bkp_conc b WHERE b.bkp_lote = vsLote);
  vn := SQL%ROWCOUNT;
  COMMIT;
  DBMS_OUTPUT.PUT_LINE('Desfeito lote ' || vsLote || ': ' || vn || ' linhas');
EXCEPTION WHEN OTHERS THEN
  ROLLBACK;
  DBMS_OUTPUT.PUT_LINE('ERRO - ROLLBACK: ' || SQLERRM);
END;
/
