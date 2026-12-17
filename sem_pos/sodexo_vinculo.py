"""
Vínculo automático das vendas SODEXO rejeitadas no Sem POS (CAP00064), igual ao V1_vincula_sodexo.sql.

Por quê: o View manda o NSU da Sodexo e o título do Consinco tem o NSU do TEF, então a SODEXO sempre
rejeita. O NSU do View = FI_TITULONSU.CODAUTORIZACAO do título. O vínculo repete o botão
"Vincular Transação" da tela (SQL Monitor 17/12/2026) e depois o Salvar (FIP_EXECUTARPROCESSO).

Regra (só vincula quando não há dúvida):
  linha R, TIPOREGISTRO C, rede 00019, do arquivo informado;
  títulos da mesma loja, em aberto (ABERTOQUITADO A, SITUACAO != C), não conciliados, com
  CODAUTORIZACAO = NSU; vincula quando UM ÚNICO deles tem a mesma data de venda e valor (até 0,05).
  (17/12: a Sodexo repete o nº de autorização em dias diferentes; o título de outro dia não conta.)
Fica de fora (continua R, aparece no relatório): 2+ títulos com mesma data e valor (ambígua), nenhum título em aberto
(ex.: já quitado à mão pela tesouraria) ou 1 título com data/valor diferentes.

Backup: BV_BKP_SODEXO_VINC (criada se não existir), lote SDX_AAAAMMDD_HHMMSS.
Desfazer: sql_vinculo_sodexo/V9_desfazer.sql (só linhas ainda em P; conciliada se desfaz pela tela).
"""
import datetime as dt
from decimal import Decimal

REDE_SODEXO = "00019"
TOLERANCIA = Decimal("0.05")
MOTIVO_TELA = "Transação vinculada manualmente, aguardando processamento"

DDL_BKP = """CREATE TABLE BV_BKP_SODEXO_VINC (
  BKP_LOTE VARCHAR2(40), BKP_DATA DATE, SEQLINHANSU NUMBER, ARQUIVO VARCHAR2(200), NROEMPRESA NUMBER,
  NSU VARCHAR2(50), VLRTOTAL NUMBER(15,2), STATUS_ANT VARCHAR2(5), SEQTITULONSU_ANT NUMBER,
  MOTIVO_ANT VARCHAR2(4000), FORMAVINCULO_ANT VARCHAR2(5), USUVINCULO_ANT VARCHAR2(50), DTAVINCULO_ANT DATE,
  SEQTITULONSU_NOVO NUMBER, SEQTITULO_NOVO NUMBER)"""

SQL_REJ = """SELECT t.SEQLINHANSU, t.NROEMPRESA, t.NSU, TRUNC(t.DTAMOVIMENTO), t.VLRTOTAL
               FROM FIV_LINHAARQUIVOTITNUS t
              WHERE t.ARQUIVO = :a AND t.STATUS = 'R' AND t.TIPOREGISTRO = 'C' AND t.REDE = :r"""

SQL_CAND = """SELECT n.SEQTITULONSU, n.SEQTITULO, TRUNC(n.DTAMOVIMENTO), NVL(n.VLRTOTAL, n.VALOR)
                FROM FI_TITULONSU n JOIN FI_TITULO f ON f.SEQTITULO = n.SEQTITULO
               WHERE LTRIM(n.CODAUTORIZACAO, '0') = LTRIM(:nsu, '0')
                 AND f.NROEMPRESA = :loja AND f.SITUACAO != 'C' AND f.ABERTOQUITADO = 'A'
                 AND NVL(n.CONCILIADO, 'N') = 'N'"""


def _brl(v):
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def classificar(conn, arquivo):
    """Só leitura. Devolve lista de dicts com 'acao' = VINCULAR / AMBIGUA / SEM_TITULO / DIVERGE."""
    cur = conn.cursor()
    c2 = conn.cursor()
    cur.execute(SQL_REJ, a=arquivo, r=REDE_SODEXO)
    vendas = []
    for seq, loja, nsu, dia, vlr in cur.fetchall():
        c2.execute(SQL_CAND, nsu=nsu, loja=loja)
        cand = c2.fetchall()
        v = {"seq": seq, "loja": loja, "nsu": nsu, "dia": dia, "valor": Decimal(str(vlr or 0)), "cand": len(cand)}
        bate = [c for c in cand if c[2] == dia and abs(Decimal(str(c[3] or 0)) - v["valor"]) <= TOLERANCIA]
        if not cand:
            v["acao"] = "SEM_TITULO"
        elif len(bate) == 1:
            # um único título com a mesma data e valor; os outros com a mesma autorização são de outros dias
            # (número de autorização repetido pela Sodexo) -> desempate seguro
            v.update(acao="VINCULAR", seqtitulonsu=bate[0][0], seqtitulo=bate[0][1], desempate=len(cand) > 1)
        elif len(bate) > 1 or len(cand) > 1:
            v["acao"] = "AMBIGUA"
        else:
            v.update(acao="DIVERGE", seqtitulonsu=cand[0][0], seqtitulo=cand[0][1])
        vendas.append(v)
    return vendas


def _garante_backup(cur):
    cur.execute("SELECT COUNT(1) FROM USER_TABLES WHERE TABLE_NAME = 'BV_BKP_SODEXO_VINC'")
    if not cur.fetchone()[0]:
        cur.execute(DDL_BKP)


def vincular(conn, arquivo, usuario, executar, out):
    """Classifica e (com executar=True) vincula + processa o arquivo. Devolve resumo por ação."""
    cur = conn.cursor()
    vendas = classificar(conn, arquivo)
    res = {}
    for v in vendas:
        q = res.setdefault(v["acao"], [0, Decimal(0)])
        q[0] += 1
        q[1] += v["valor"]
    res["lote"] = None
    if not vendas:
        return res
    nomes = {"VINCULAR": "a vincular", "AMBIGUA": "ambíguas (2+ títulos)",
             "SEM_TITULO": "sem título em aberto", "DIVERGE": "título com data/valor diferente"}
    for k, nome in nomes.items():
        if k in res:
            out(f"   SODEXO {nome}: {res[k][0]} ({_brl(res[k][1])})")
    alvo = [v for v in vendas if v["acao"] == "VINCULAR"]
    if not executar or not alvo:
        return res
    _garante_backup(cur)
    lote = f"SDX_{dt.datetime.now():%Y%m%d_%H%M%S}"
    res["lote"] = lote
    feitas = 0
    try:
        for v in alvo:
            cur.execute("""SELECT STATUS, SEQTITULONSU, SUBSTR(MOTIVOREJEICAO, 1, 4000), FORMAVINCULO, USUVINCULO,
                                  DTAVINCULO
                             FROM FI_BAIXACARTAOTRANSACAO WHERE SEQLINHANSU = :s FOR UPDATE""", s=v["seq"])
            ant = cur.fetchone()
            if not ant or ant[0] != "R":
                continue
            cur.execute("""INSERT INTO BV_BKP_SODEXO_VINC VALUES (:1, SYSDATE, :2, :3, :4, :5, :6, :7, :8, :9, :10,
                                                                  :11, :12, :13, :14)""",
                        [lote, v["seq"], arquivo, v["loja"], v["nsu"], v["valor"], *ant,
                         v["seqtitulonsu"], v["seqtitulo"]])
            cur.execute("UPDATE FI_TITULO SET USUALTERACAO = :u, DTAALTERACAO = TRUNC(SYSDATE) WHERE SEQTITULO = :t",
                        u=usuario, t=v["seqtitulo"])
            cur.execute("""UPDATE FI_BAIXACARTAOTRANSACAO
                              SET SEQTITULONSU = :n, STATUS = 'P', MOTIVOREJEICAO = :m, FORMAVINCULO = 'M',
                                  USUVINCULO = :u, DTAVINCULO = TRUNC(SYSDATE)
                            WHERE SEQLINHANSU = :s AND STATUS = 'R'""",
                        n=v["seqtitulonsu"], m=MOTIVO_TELA, u=usuario, s=v["seq"])
            feitas += cur.rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    out(f"   SODEXO: {feitas} vinculadas (lote {lote}); processando o arquivo (Salvar)...")
    cur.execute("SELECT TRUNC(MIN(DATAIMP)), TRUNC(MAX(DATAIMP)) FROM FIV_LINHAARQUIVOTITNUS WHERE ARQUIVO = :a",
                a=arquivo)
    di, df = cur.fetchone()
    hoje = dt.date.today()
    cur.callproc("PKG_FITITULONSU.FIP_EXECUTARPROCESSO", [usuario, arquivo, "N", di or hoje, df or hoje])
    conn.commit()
    cur.execute("""SELECT A.STATUS, COUNT(1) FROM BV_BKP_SODEXO_VINC B
                     JOIN FI_BAIXACARTAOTRANSACAO A ON A.SEQLINHANSU = B.SEQLINHANSU
                    WHERE B.BKP_LOTE = :l GROUP BY A.STATUS""", l=lote)
    pos = dict(cur.fetchall())
    res["conferencia"] = pos
    out("   SODEXO após processar: " + ", ".join(f"{k}={q}" for k, q in sorted(pos.items())))
    return res
