-- S9 - SOMENTE LEITURA. Previa do vinculo automatico das rejeitadas "Nao existe titulo" (28/11):
-- candidato = titulo NSU da mesma loja, mesma data de movimento, mesmo valor, rede convertida igual,
-- ainda NAO conciliado. So e seguro quando ha exatamente 1 candidato e ele nao serve a outra venda.
WITH rej AS (
  SELECT t.seqlinhansu, t.nroempresa, t.nsu, t.dtamovimento, t.vlrtotal, t.redeconvertida, t.bandeira
    FROM fi_baixacartaotransacao t JOIN fi_baixacartaoarquivo a ON a.seqarquivo = t.seqarquivo
   WHERE a.arquivo = 'SEMPOS_TODAS_28112026.TXT' AND t.status = 'R'),
cand AS (
  SELECT r.seqlinhansu, n.seqtitulonsu, n.nsu AS nsu_titulo, n.bandeira AS band_titulo
    FROM rej r
    JOIN fi_titulonsu n ON TRUNC(n.dtamovimento) = TRUNC(r.dtamovimento) AND n.valor = r.vlrtotal
                       AND LTRIM(n.rede, '0') = LTRIM(r.redeconvertida, '0') AND NVL(n.conciliado, 'N') <> 'S'
    JOIN fi_titulo f ON f.seqtitulo = n.seqtitulo AND f.nroempresa = r.nroempresa),
qtd AS (SELECT seqlinhansu, COUNT(1) AS n FROM cand GROUP BY seqlinhansu),
uso AS (SELECT seqtitulonsu, COUNT(1) AS n FROM cand GROUP BY seqtitulonsu)
SELECT CASE WHEN q.n IS NULL THEN '0 candidatos'
            WHEN q.n = 1 AND u.n = 1 THEN '1 candidato unico (seguro)'
            WHEN q.n = 1 THEN '1 candidato, disputado por outra venda'
            ELSE q.n || ' candidatos (ambiguo)' END AS situacao,
       COUNT(DISTINCT r.seqlinhansu) AS vendas, SUM(r.vlrtotal) AS valor
  FROM rej r
  LEFT JOIN qtd q ON q.seqlinhansu = r.seqlinhansu
  LEFT JOIN cand c ON c.seqlinhansu = r.seqlinhansu AND q.n = 1
  LEFT JOIN uso u ON u.seqtitulonsu = c.seqtitulonsu
 GROUP BY CASE WHEN q.n IS NULL THEN '0 candidatos'
            WHEN q.n = 1 AND u.n = 1 THEN '1 candidato unico (seguro)'
            WHEN q.n = 1 THEN '1 candidato, disputado por outra venda'
            ELSE q.n || ' candidatos (ambiguo)' END
 ORDER BY 1;

-- Bandeira do arquivo (Sodexo) x bandeira do titulo, para os casos unicos
WITH rej AS (
  SELECT t.seqlinhansu, t.nroempresa, t.dtamovimento, t.vlrtotal, t.redeconvertida, t.bandeira
    FROM fi_baixacartaotransacao t JOIN fi_baixacartaoarquivo a ON a.seqarquivo = t.seqarquivo
   WHERE a.arquivo = 'SEMPOS_TODAS_28112026.TXT' AND t.status = 'R')
SELECT r.bandeira AS band_arquivo, n.bandeira AS band_titulo, COUNT(1) AS qtd
  FROM rej r
  JOIN fi_titulonsu n ON TRUNC(n.dtamovimento) = TRUNC(r.dtamovimento) AND n.valor = r.vlrtotal
                     AND LTRIM(n.rede, '0') = LTRIM(r.redeconvertida, '0') AND NVL(n.conciliado, 'N') <> 'S'
  JOIN fi_titulo f ON f.seqtitulo = n.seqtitulo AND f.nroempresa = r.nroempresa
 GROUP BY r.bandeira, n.bandeira ORDER BY 1, 2;
