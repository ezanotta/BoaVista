-- S8 - SOMENTE LEITURA. Procura os titulos das vendas SODEXO rejeitadas do 28/11 em FI_TITULONSU.

-- 1) Que redes/bandeiras existem nos titulos de cartao com movimento em 28/11 (por loja)
SELECT n.rede, n.bandeira, COUNT(1) AS titulos, SUM(n.valor) AS valor,
       SUM(CASE WHEN n.conciliado = 'S' THEN 1 ELSE 0 END) AS conciliados
  FROM fi_titulonsu n
 WHERE TRUNC(n.dtamovimento) = DATE '2026-11-28'
 GROUP BY n.rede, n.bandeira
 ORDER BY n.rede, n.bandeira;

-- 2) Para cada SODEXO rejeitada do 28/11: existe titulo com o mesmo NSU (qualquer rede/data)?
SELECT t.nroempresa, t.nsu, t.vlrtotal, t.bandeira,
       n.rede AS rede_titulo, n.bandeira AS band_titulo, n.dtamovimento AS dta_titulo, n.valor AS valor_titulo,
       n.conciliado
  FROM fi_baixacartaotransacao t
  JOIN fi_baixacartaoarquivo a ON a.seqarquivo = t.seqarquivo
  LEFT JOIN fi_titulonsu n ON LTRIM(n.nsu, '0') = LTRIM(t.nsu, '0')
 WHERE a.arquivo = 'SEMPOS_TODAS_28112026.TXT' AND t.status = 'R'
 ORDER BY t.nroempresa, t.nsu
 FETCH FIRST 40 ROWS ONLY;

-- 3) Quantas das 106 SODEXO acham titulo por NSU, e quantas so por loja+data+valor
SELECT COUNT(DISTINCT t.seqlinhansu) AS rejeitadas,
       COUNT(DISTINCT CASE WHEN EXISTS (SELECT 1 FROM fi_titulonsu n
                                         WHERE LTRIM(n.nsu, '0') = LTRIM(t.nsu, '0'))
                           THEN t.seqlinhansu END) AS acham_por_nsu,
       COUNT(DISTINCT CASE WHEN EXISTS (SELECT 1 FROM fi_titulonsu n JOIN fi_titulo f ON f.seqtitulo = n.seqtitulo
                                         WHERE TRUNC(n.dtamovimento) = TRUNC(t.dtamovimento)
                                           AND f.nroempresa = t.nroempresa AND n.valor = t.vlrtotal)
                           THEN t.seqlinhansu END) AS acham_por_loja_data_valor
  FROM fi_baixacartaotransacao t
  JOIN fi_baixacartaoarquivo a ON a.seqarquivo = t.seqarquivo
 WHERE a.arquivo = 'SEMPOS_TODAS_28112026.TXT' AND t.status = 'R';

-- 4) Exemplo de titulos de 28/11 com o mesmo valor das 5 primeiras SODEXO rejeitadas (sem olhar NSU)
SELECT t.nroempresa, t.nsu AS nsu_arquivo, t.vlrtotal,
       n.nsu AS nsu_titulo, n.rede, n.bandeira, n.valor, n.conciliado, n.nomearqconciliado
  FROM (SELECT * FROM (SELECT t.* FROM fi_baixacartaotransacao t JOIN fi_baixacartaoarquivo a ON a.seqarquivo = t.seqarquivo
                        WHERE a.arquivo = 'SEMPOS_TODAS_28112026.TXT' AND t.status = 'R' ORDER BY t.vlrtotal DESC)
         WHERE ROWNUM <= 5) t
  JOIN fi_titulonsu n ON TRUNC(n.dtamovimento) = TRUNC(t.dtamovimento) AND n.valor = t.vlrtotal
  JOIN fi_titulo f ON f.seqtitulo = n.seqtitulo AND f.nroempresa = t.nroempresa;
