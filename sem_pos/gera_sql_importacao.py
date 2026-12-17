"""
Gera, a partir de um TXT do View (Sem POS ou PAG_AJU), dois scripts para rodar no PL/SQL Developer
(Command Window), com a MESMA sequência da tela CAP00064:

  <nome>_1_previa.sql     SOMENTE LEITURA: arquivo já importado? dia já tem linhas? parâmetros
  <nome>_2_importa.sql    GRAVA: INSERT na MRLX_PDVIMPORTACAO (temporária por transação),
                          confere a quantidade, FIP_GRAVAPADRAO + COMMIT,
                          FIP_EXECUTARPROCESSO(usuario, arquivo, 'N', hoje, hoje) e resultado por loja

Uso:
  python gera_sql_importacao.py "C:\\...\\SemPOS_Todas\\SEMPOS_TODAS_28112026.TXT"
  python gera_sql_importacao.py "C:\\...\\PagamentosAjustes\\PAGAJ_28112026.TXT"
Saída: na pasta do TXT (ou --saida).
"""
import argparse
import re
from pathlib import Path

USUARIO = "EZANOTTA"
LAYOUT = "PADRÃO"


def sql_str(s):
    return "'" + s.replace("'", "''") + "'"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("txt")
    ap.add_argument("--saida")
    a = ap.parse_args()
    txt = Path(a.txt)
    nome = txt.name
    m = re.match(r"^(SEMPOS_TODAS|PAGAJ)_(\d{2})(\d{2})(\d{4})\.TXT$", nome, re.I)
    if not m:
        raise SystemExit("nome esperado: SEMPOS_TODAS_DDMMAAAA.TXT ou PAGAJ_DDMMAAAA.TXT")
    sem_pos = m.group(1).upper() == "SEMPOS_TODAS"
    dia = f"{m.group(2)}/{m.group(3)}/{m.group(4)}"
    reg, col = ("C", "DTAMOVIMENTO") if sem_pos else ("B", "DTAPAGAMENTO")
    linhas = [l.rstrip("\r") for l in txt.read_text(encoding="utf-8", errors="replace").split("\n")
              if len(l.strip()) > 1]
    saida = Path(a.saida) if a.saida else txt.parent
    base = txt.stem

    previa = f"""-- PRÉVIA (SOMENTE LEITURA) - {nome} - {len(linhas)} linhas - {'SEM POS' if sem_pos else 'PAG_AJU'} {dia}
-- Se alguma das 2 primeiras consultas trouxer quantidade > 0, NÃO rode o _2_importa.sql.
SELECT COUNT(1) AS arquivo_ja_importado FROM fi_baixacartaoarquivo WHERE arquivo = {sql_str(nome)};

SELECT COUNT(1) AS linhas_do_dia_ja_no_c5, LISTAGG(DISTINCT a.arquivo, ', ') WITHIN GROUP (ORDER BY a.arquivo) AS arquivos
  FROM fi_baixacartaotransacao t JOIN fi_baixacartaoarquivo a ON a.seqarquivo = t.seqarquivo
 WHERE NVL(a.layout, 'PADRÃO') <> 'POS' AND t.tiporegistro = '{reg}'
   AND TRUNC(t.{col.lower()}) = TO_DATE('{dia}', 'DD/MM/YYYY');

SELECT NVL(layout, 'PADRÃO') AS layout, NVL(importaregajuste, 'N') AS importaregajuste
  FROM fi_parambaixatitnsu WHERE ROWNUM = 1;
"""
    imp = [f"""-- IMPORTAÇÃO (GRAVA NO CONSINCO) - {nome} - {len(linhas)} linhas - {'SEM POS' if sem_pos else 'PAG_AJU'} {dia}
-- Rode no Command Window do PL/SQL Developer, DEPOIS da prévia. Mesma sequência da tela CAP00064.
-- AutoCommit precisa estar DESLIGADO (a MRLX_PDVIMPORTACAO é apagada a cada COMMIT).
-- O bloco abaixo confere a quantidade antes de gravar e para tudo se não bater.
set autocommit off
set define off
ALTER SESSION SET NLS_NUMERIC_CHARACTERS = '.,';
DELETE FROM mrlx_pdvimportacao;
"""]
    for i, l in enumerate(linhas, 1):
        imp.append(f"INSERT INTO mrlx_pdvimportacao (nroempresa, softpdv, dtamovimento, dtahorlancamento, linha, arquivo, seqlinha) "
                   f"VALUES (0, {sql_str(LAYOUT)}, SYSDATE, SYSDATE, {sql_str(l)}, {sql_str(nome)}, {i});")
    imp.append(f"""
DECLARE
  vnQtd NUMBER;
  vsAjuste VARCHAR2(1);
BEGIN
  SELECT COUNT(1) INTO vnQtd FROM mrlx_pdvimportacao;
  IF vnQtd <> {len(linhas)} THEN
    ROLLBACK;
    RAISE_APPLICATION_ERROR(-20001, 'MRLX_PDVIMPORTACAO tem ' || vnQtd || ' linhas, esperado {len(linhas)}. '
      || 'AutoCommit ligado? Nada foi gravado.');
  END IF;
  SELECT COUNT(1) INTO vnQtd FROM fi_baixacartaoarquivo WHERE arquivo = {sql_str(nome)};
  IF vnQtd > 0 THEN
    ROLLBACK;
    RAISE_APPLICATION_ERROR(-20002, 'Arquivo {nome} já importado. Nada foi gravado.');
  END IF;
  SELECT NVL(importaregajuste, 'N') INTO vsAjuste FROM fi_parambaixatitnsu WHERE ROWNUM = 1;
  pkg_fititulonsu.fip_gravapadrao({sql_str(USUARIO)}, {sql_str(LAYOUT)}, {sql_str(nome)}, 0, vsAjuste);
  COMMIT;
  SELECT COUNT(1) INTO vnQtd FROM fi_baixacartaoarquivo WHERE arquivo = {sql_str(nome)};
  IF vnQtd = 0 THEN
    RAISE_APPLICATION_ERROR(-20003, 'FIP_GRAVAPADRAO não gravou o arquivo. Veja FI_LOGBAIXATITNSU.');
  END IF;
  -- "disquete" da tela: consiste, concilia, ajustes, quita e faz COMMIT. SEMPRE com o nome do arquivo.
  pkg_fititulonsu.fip_executarprocesso({sql_str(USUARIO)}, {sql_str(nome)}, 'N', TRUNC(SYSDATE), TRUNC(SYSDATE));
  COMMIT;
END;
/

-- Resultado por status e loja
SELECT t.status, t.nroempresa, COUNT(1) AS linhas, SUM(t.vlrtotal) AS vlrtotal, SUM(t.vlrpago) AS vlrpago,
       SUM(CASE WHEN t.seqtitulo IS NOT NULL THEN 1 ELSE 0 END) AS com_titulo
  FROM fi_baixacartaotransacao t JOIN fi_baixacartaoarquivo a ON a.seqarquivo = t.seqarquivo
 WHERE a.arquivo = {sql_str(nome)}
 GROUP BY t.status, t.nroempresa ORDER BY t.status, t.nroempresa;

SELECT SUBSTR(REGEXP_REPLACE(t.motivorejeicao, '[0-9]+', '#'), 1, 90) AS motivo, COUNT(1) AS qtd
  FROM fi_baixacartaotransacao t JOIN fi_baixacartaoarquivo a ON a.seqarquivo = t.seqarquivo
 WHERE a.arquivo = {sql_str(nome)} AND t.status = 'R'
 GROUP BY SUBSTR(REGEXP_REPLACE(t.motivorejeicao, '[0-9]+', '#'), 1, 90) ORDER BY qtd DESC;
""")
    p1 = saida / f"{base}_1_previa.sql"
    p2 = saida / f"{base}_2_importa.sql"
    # PL/SQL Developer lê melhor ANSI no Windows; o 'Ã' de PADRÃO precisa chegar igual ao banco
    p1.write_text(previa, encoding="cp1252", errors="replace")
    p2.write_text("\n".join(imp), encoding="cp1252", errors="replace")
    print(f"Gerado:\n  {p1}\n  {p2}\n  ({len(linhas)} linhas)")


if __name__ == "__main__":
    main()
