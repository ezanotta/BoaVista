-- S5 - SOMENTE LEITURA. Detalhes que faltam para automatizar com seguranca.

-- 1) MRLX_PDVIMPORTACAO e tabela temporaria (por sessao) ou normal?
SELECT owner, table_name, temporary, duration FROM all_tables WHERE table_name = 'MRLX_PDVIMPORTACAO';

-- 2) Corpo de FIP_EXECUTARPROCESSO (o que faz com psImportarArquivos='N' e se filtra pelo arquivo)
SELECT line, RTRIM(text, CHR(10)) AS texto FROM all_source
 WHERE name = 'PKG_FITITULONSU' AND type = 'PACKAGE BODY' AND line BETWEEN 24 AND 206
 ORDER BY line;

-- 3) Corpo de FIP_GRAVAPADRAO (linha 207 em diante)
SELECT line, RTRIM(text, CHR(10)) AS texto FROM all_source
 WHERE name = 'PKG_FITITULONSU' AND type = 'PACKAGE BODY' AND line BETWEEN 207 AND 300
 ORDER BY line;
