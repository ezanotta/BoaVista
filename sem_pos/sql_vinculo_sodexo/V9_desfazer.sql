-- V9 - DESFAZ o vinculo de um lote, SO nas linhas que ainda estao em P (nao conciliadas).
-- Linha que ja virou C (conciliada) nao e desfeita aqui: isso exige desconciliar pela tela.
SET SERVEROUTPUT ON
DECLARE
  vsLote VARCHAR2(40) := 'SDX_AAAAMMDD_HHMI';  -- troque pelo lote
  vnQtd  NUMBER := 0;
BEGIN
  FOR b IN (SELECT * FROM BV_BKP_SODEXO_VINC WHERE BKP_LOTE = vsLote) LOOP
    UPDATE FI_BAIXACARTAOTRANSACAO A
       SET A.STATUS = b.STATUS_ANT, A.SEQTITULONSU = b.SEQTITULONSU_ANT, A.MOTIVOREJEICAO = b.MOTIVO_ANT,
           A.FORMAVINCULO = b.FORMAVINCULO_ANT, A.USUVINCULO = b.USUVINCULO_ANT, A.DTAVINCULO = b.DTAVINCULO_ANT
     WHERE A.SEQLINHANSU = b.SEQLINHANSU AND A.STATUS = 'P';
    vnQtd := vnQtd + SQL%ROWCOUNT;
  END LOOP;
  COMMIT;
  DBMS_OUTPUT.PUT_LINE(vnQtd || ' linhas voltaram ao estado anterior.');
END;
/
