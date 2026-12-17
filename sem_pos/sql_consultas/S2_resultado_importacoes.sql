-- S2 - SOMENTE LEITURA (SELECT). Nao grava nada.
-- O que cada importacao manual (layout PADRAO, Sem POS e PAG_AJU) gerou em FI_BAIXACARTAOTRANSACAO,
-- e se os arquivos importados mais de uma vez (24/11, 25/11, 10/11...) duplicaram transacoes.

-- 1) Por arquivo: linhas, status, tipo de registro, valores
SELECT a.seqarquivo, a.arquivo, a.usuimportacao, a.dtahoraimportacao, a.layout,
       t.tiporegistro, t.status, COUNT(*) AS linhas,
       SUM(t.vlrparcela) AS vlrparcela, SUM(t.vlrpago) AS vlrpago,
       SUM(CASE WHEN t.seqtitulo IS NOT NULL THEN 1 ELSE 0 END) AS com_titulo,
       MIN(t.dtamovimento) AS dtamov_min, MAX(t.dtamovimento) AS dtamov_max,
       MIN(t.dtapagamento) AS dtapag_min, MAX(t.dtapagamento) AS dtapag_max
  FROM fi_baixacartaoarquivo a
  LEFT JOIN fi_baixacartaotransacao t ON t.seqarquivo = a.seqarquivo
 WHERE a.layout <> 'POS'
 GROUP BY a.seqarquivo, a.arquivo, a.usuimportacao, a.dtahoraimportacao, a.layout, t.tiporegistro, t.status
 ORDER BY a.dtahoraimportacao, a.seqarquivo, t.tiporegistro, t.status;

-- 2) Motivos de rejeicao mais comuns nessas importacoes
SELECT a.layout, t.status, SUBSTR(t.motivorejeicao, 1, 120) AS motivo, COUNT(*) AS qtd
  FROM fi_baixacartaoarquivo a
  JOIN fi_baixacartaotransacao t ON t.seqarquivo = a.seqarquivo
 WHERE a.layout <> 'POS'
 GROUP BY a.layout, t.status, SUBSTR(t.motivorejeicao, 1, 120)
 ORDER BY qtd DESC;

-- 3) Mesma transacao em mais de um arquivo (NSU + autorizacao + parcela + empresa + tipo de registro)
SELECT t.nsu, t.codautorizacao, t.nroparcela, t.nroempresa, t.tiporegistro,
       COUNT(DISTINCT t.seqarquivo) AS arquivos, LISTAGG(DISTINCT t.status, ',') AS status,
       MIN(t.vlrparcela) AS vlrparcela
  FROM fi_baixacartaoarquivo a
  JOIN fi_baixacartaotransacao t ON t.seqarquivo = a.seqarquivo
 WHERE a.layout <> 'POS'
 GROUP BY t.nsu, t.codautorizacao, t.nroparcela, t.nroempresa, t.tiporegistro
HAVING COUNT(DISTINCT t.seqarquivo) > 1
 ORDER BY arquivos DESC
 FETCH FIRST 40 ROWS ONLY;

-- 4) Algum arquivo de DEZEMBRO (Sem POS / PAG_AJU) ja importado?
SELECT seqarquivo, arquivo, usuimportacao, dtahoraimportacao, layout
  FROM fi_baixacartaoarquivo
 WHERE layout <> 'POS' AND REGEXP_LIKE(arquivo, '^EEXTRATO_[0-9]{2}12')
 ORDER BY dtahoraimportacao;
