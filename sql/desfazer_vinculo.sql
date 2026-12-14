-- DESFAZ um lote de VINCULO (rotina diaria ou script A, lote L<loja>_<AAAAMMDD>[_HHMMSS]): volta as vendas e as linhas do caixa ao que estava no backup.
-- So rodar enquanto o caixa do dia NAO foi acertado. Command Window, depois de: set serveroutput on
DECLARE
  vsLote VARCHAR2(30) := 'TROQUE_PELO_LOTE';  -- ex.: L2_20261215_060012 (veja o PDF ou sql/listar_lotes.sql)
  vnCx NUMBER; vnPos NUMBER;
BEGIN
  -- caixa: devolve tipo/codigo/conciliado/rede/bandeira/NSU/origem originais
  UPDATE fi_tsmovtoopedetalhe a
     SET (a.conciliado, a.codmovimento, a.tipo, a.codredetef, a.codbandeiratef, a.codbintef,
          a.nsu, a.qtdparcelatef, a.geroutitulo, a.origem) =
         (SELECT b.conciliado, b.codmovimento, b.tipo, b.codredetef, b.codbandeiratef, b.codbintef,
                 b.nsu, b.qtdparcelatef, b.geroutitulo, b.origem
            FROM bv_bkp_cx b
           WHERE b.bkp_lote = vsLote AND b.seqdetalhe = a.seqdetalhe)
   WHERE a.seqdetalhe IN (SELECT b.seqdetalhe FROM bv_bkp_cx b WHERE b.bkp_lote = vsLote);
  vnCx := SQL%ROWCOUNT;

  -- vendas: devolve status/codigo/rede/bandeira/vinculo originais
  UPDATE fi_tsncartaotranspos p
     SET (p.status, p.tipo, p.codmovimento, p.nroformapagto, p.motivorejeicao,
          p.formavinculocodmov, p.redeconvertida, p.bandeiraconv, p.seqdetalhe,
          p.dtahoraalteracao, p.sequsualteracao) =
         (SELECT b.status, b.tipo, b.codmovimento, b.nroformapagto, b.motivorejeicao,
                 b.formavinculocodmov, b.redeconvertida, b.bandeiraconv, b.seqdetalhe,
                 b.dtahoraalteracao, b.sequsualteracao
            FROM bv_bkp_pos b
           WHERE b.bkp_lote = vsLote AND b.seqtransacaopos = p.seqtransacaopos)
   WHERE p.seqtransacaopos IN (SELECT b.seqtransacaopos FROM bv_bkp_pos b WHERE b.bkp_lote = vsLote);
  vnPos := SQL%ROWCOUNT;

  COMMIT;
  DBMS_OUTPUT.PUT_LINE('Desfeito lote ' || vsLote || ': caixa=' || vnCx || ' vendas=' || vnPos);
EXCEPTION WHEN OTHERS THEN
  ROLLBACK;
  DBMS_OUTPUT.PUT_LINE('ERRO - ROLLBACK: ' || SQLERRM);
END;
/
