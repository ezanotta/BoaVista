-- S10 - SOMENTE LEITURA: o que o vinculo manual (CAP00064 > Vincular Transacao) gravou
-- Venda SODEXO loja 2, NSU View 522210, R$ 588,05, 28/11 -> titulo NSU TEF 19009476

-- 1) Linha da venda no arquivo importado (todas as colunas)
SELECT t.*
  FROM FI_BAIXACARTAOTRANSACAO t
 WHERE t.NROEMPRESA = 2
   AND TRIM(LEADING '0' FROM TO_CHAR(t.NSU)) = '522210'
 ORDER BY t.DTAMOVIMENTO;

-- 2) Titulo NSU de destino (todas as colunas)
SELECT n.*
  FROM FI_TITULONSU n
 WHERE TRIM(LEADING '0' FROM TO_CHAR(n.NSU)) = '19009476';

-- 3) Titulo financeiro (quem alterou e quando; se ja quitado)
SELECT f.SEQTITULO, f.NROEMPRESA, f.ABERTOQUITADO, f.SITUACAO,
       f.USUALTERACAO, f.DTAALTERACAO
  FROM FI_TITULO f
 WHERE f.SEQTITULO IN (SELECT n.SEQTITULO FROM FI_TITULONSU n
                        WHERE TRIM(LEADING '0' FROM TO_CHAR(n.NSU)) = '19009476');
