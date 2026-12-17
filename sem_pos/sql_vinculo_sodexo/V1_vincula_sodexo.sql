-- V1 - GRAVA: vincula as SODEXO rejeitadas ao titulo (mesmo UPDATE da tela CAP00064 > Vincular Transacao)
-- e depois roda o Salvar (PKG_FITITULONSU.FIP_EXECUTARPROCESSO) para cada arquivo.
-- So pega linha R, TIPOREGISTRO C, rede 00019, com UM unico titulo aberto/nao conciliado da mesma loja,
-- CODAUTORIZACAO = NSU da View, mesma data de movimento e valor dentro de 0,05 (= ACAO 'VINCULAR' da S11).
-- Backup em BV_BKP_SODEXO_VINC (lote abaixo). Desfazer: V9_desfazer.sql.
-- vsArquivo: '%' = todos os arquivos; ou o nome exato (ex.: 'SEMPOS_TODAS_28112026.TXT').
SET SERVEROUTPUT ON
DECLARE
  vsUsuario VARCHAR2(30) := 'EZANOTTA';
  vsArquivo VARCHAR2(200) := '%';
  vsLote    VARCHAR2(40) := 'SDX_' || TO_CHAR(SYSDATE, 'YYYYMMDD_HH24MI');
  vnQtd     NUMBER := 0;
  vnVlr     NUMBER := 0;
BEGIN
  EXECUTE IMMEDIATE 'ALTER SESSION SET NLS_NUMERIC_CHARACTERS = ''.,''';
  FOR r IN (
    SELECT t.SEQLINHANSU, t.ARQUIVO, t.NROEMPRESA, t.NSU, t.VLRTOTAL, t.STATUS, t.SEQTITULONSU,
           t.MOTIVOREJEICAO, t.FORMAVINCULO, t.USUVINCULO, t.DTAVINCULO,
           MAX(n.SEQTITULONSU) SEQTITULONSU_NOVO, MAX(n.SEQTITULO) SEQTITULO_NOVO
      FROM FIV_LINHAARQUIVOTITNUS t
      JOIN FI_TITULONSU n ON LTRIM(n.CODAUTORIZACAO, '0') = LTRIM(t.NSU, '0')
      JOIN FI_TITULO f    ON f.SEQTITULO = n.SEQTITULO
     WHERE t.STATUS = 'R' AND t.TIPOREGISTRO = 'C' AND t.REDE = '00019'
       AND NVL(t.LAYOUT, 'PADRÃO') != 'POS'
       AND t.ARQUIVO LIKE vsArquivo
       AND f.NROEMPRESA = t.NROEMPRESA
       AND f.SITUACAO != 'C' AND f.ABERTOQUITADO = 'A'
       AND NVL(n.CONCILIADO, 'N') = 'N'
     GROUP BY t.SEQLINHANSU, t.ARQUIVO, t.NROEMPRESA, t.NSU, t.VLRTOTAL, t.STATUS, t.SEQTITULONSU,
              t.MOTIVOREJEICAO, t.FORMAVINCULO, t.USUVINCULO, t.DTAVINCULO, t.DTAMOVIMENTO
    HAVING COUNT(*) = 1
       AND MAX(TRUNC(n.DTAMOVIMENTO)) = TRUNC(t.DTAMOVIMENTO)
       AND ABS(MAX(NVL(n.VLRTOTAL, n.VALOR)) - t.VLRTOTAL) <= 0.05
  ) LOOP
    INSERT INTO BV_BKP_SODEXO_VINC VALUES (vsLote, SYSDATE, r.SEQLINHANSU, r.ARQUIVO, r.NROEMPRESA, r.NSU,
      r.VLRTOTAL, r.STATUS, r.SEQTITULONSU, r.MOTIVOREJEICAO, r.FORMAVINCULO, r.USUVINCULO, r.DTAVINCULO,
      r.SEQTITULONSU_NOVO, r.SEQTITULO_NOVO);

    UPDATE FI_TITULO SET USUALTERACAO = vsUsuario, DTAALTERACAO = TRUNC(SYSDATE)
     WHERE SEQTITULO = r.SEQTITULO_NOVO;

    UPDATE FI_BAIXACARTAOTRANSACAO A
       SET A.SEQTITULONSU   = r.SEQTITULONSU_NOVO,
           A.STATUS         = 'P',
           A.MOTIVOREJEICAO = 'Transação vinculada manualmente, aguardando processamento',
           A.FORMAVINCULO   = 'M',
           A.USUVINCULO     = vsUsuario,
           A.DTAVINCULO     = TRUNC(SYSDATE)
     WHERE A.SEQLINHANSU = r.SEQLINHANSU
       AND A.STATUS = 'R';

    vnQtd := vnQtd + 1;
    vnVlr := vnVlr + r.VLRTOTAL;
  END LOOP;
  COMMIT;
  DBMS_OUTPUT.PUT_LINE('Lote ' || vsLote || ': ' || vnQtd || ' vinculadas, R$ ' || TO_CHAR(vnVlr, 'FM999G999G990D00'));

  -- Salvar (disquete): processa cada arquivo que recebeu vinculo, com as datas de importacao do proprio arquivo
  FOR a IN (SELECT b.ARQUIVO, TRUNC(MIN(l.DATAIMP)) DI, TRUNC(MAX(l.DATAIMP)) DF
              FROM BV_BKP_SODEXO_VINC b
              JOIN FIV_LINHAARQUIVOTITNUS l ON l.SEQLINHANSU = b.SEQLINHANSU
             WHERE b.BKP_LOTE = vsLote
             GROUP BY b.ARQUIVO) LOOP
    DBMS_OUTPUT.PUT_LINE('Processando ' || a.ARQUIVO || ' (importado ' || TO_CHAR(a.DI, 'DD/MM/YYYY') || ')');
    PKG_FITITULONSU.FIP_EXECUTARPROCESSO(vsUsuario, a.ARQUIVO, 'N', a.DI, a.DF);
    COMMIT;
  END LOOP;
  DBMS_OUTPUT.PUT_LINE('Fim. Confira com V2_confere.sql (lote ' || vsLote || ').');
END;
/
