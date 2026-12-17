-- S3 - SOMENTE LEITURA. Confere a(s) ultima(s) importacao(oes) de layout PADRAO (Sem POS / PAG_AJU).
SELECT a.seqarquivo, a.arquivo, a.usuimportacao, a.dtahoraimportacao, a.layout,
       t.tiporegistro, t.status, t.nroempresa, COUNT(*) AS linhas,
       SUM(t.vlrparcela) AS vlrparcela, SUM(t.vlrpago) AS vlrpago,
       SUM(CASE WHEN t.seqtitulo IS NOT NULL THEN 1 ELSE 0 END) AS com_titulo
  FROM fi_baixacartaoarquivo a
  LEFT JOIN fi_baixacartaotransacao t ON t.seqarquivo = a.seqarquivo
 WHERE a.seqarquivo IN (SELECT seqarquivo FROM (SELECT seqarquivo FROM fi_baixacartaoarquivo
                                                  WHERE layout <> 'POS' ORDER BY dtahoraimportacao DESC)
                         WHERE ROWNUM <= 2)
 GROUP BY a.seqarquivo, a.arquivo, a.usuimportacao, a.dtahoraimportacao, a.layout, t.tiporegistro, t.status, t.nroempresa
 ORDER BY a.dtahoraimportacao, t.tiporegistro, t.status, t.nroempresa;

SELECT t.status, SUBSTR(t.motivorejeicao, 1, 90) AS motivo, COUNT(*) AS qtd
  FROM fi_baixacartaotransacao t
 WHERE t.seqarquivo = (SELECT seqarquivo FROM (SELECT seqarquivo FROM fi_baixacartaoarquivo
                                                 WHERE layout <> 'POS' ORDER BY dtahoraimportacao DESC)
                        WHERE ROWNUM = 1)
 GROUP BY t.status, SUBSTR(t.motivorejeicao, 1, 90)
 ORDER BY qtd DESC;
