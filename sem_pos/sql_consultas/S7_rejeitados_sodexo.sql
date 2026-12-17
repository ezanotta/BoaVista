-- S7 - SOMENTE LEITURA. Por que as vendas rejeitam ("Não existe título") - foco SODEXO.

-- 1) Historico: por rede (operadora no arquivo) e rede convertida, quantas conciliam x rejeitam (layout PADRAO, Sem POS)
SELECT t.rede, t.redeconvertida, t.status, COUNT(1) AS linhas, SUM(t.vlrtotal) AS valor
  FROM fi_baixacartaotransacao t JOIN fi_baixacartaoarquivo a ON a.seqarquivo = t.seqarquivo
 WHERE NVL(a.layout, 'PADRÃO') <> 'POS' AND t.tiporegistro = 'C'
 GROUP BY t.rede, t.redeconvertida, t.status
 ORDER BY t.rede, t.status;

-- 2) Rejeitados do 28/11: rede/bandeira originais e convertidas, motivo completo (amostra)
SELECT t.nroempresa, t.rede, t.redeconvertida, t.bandeira, t.bandeiraconv, t.nsu, t.codautorizacao,
       t.dtamovimento, t.nroparcela, t.totparcela, t.vlrtotal, t.motivorejeicao
  FROM fi_baixacartaotransacao t JOIN fi_baixacartaoarquivo a ON a.seqarquivo = t.seqarquivo
 WHERE a.arquivo = 'SEMPOS_TODAS_28112026.TXT' AND t.status = 'R'
   AND ROWNUM <= 15;

-- 3) De-para de rede e bandeira (tela Conversoes) para a SODEXO (00019) e o que ja casa (GETNET 00009)
SELECT * FROM fi_relacionamentorede WHERE ROWNUM <= 200;

-- 4) Colunas da tabela de titulos de cartao (para a proxima consulta procurar o titulo da venda SODEXO)
SELECT table_name, column_id, column_name, data_type FROM all_tab_columns
 WHERE table_name IN ('FI_TITULONSU', 'FI_RELACIONAMENTOREDE', 'FI_RELACIONAMENTOBANDEIRA')
 ORDER BY table_name, column_id;
