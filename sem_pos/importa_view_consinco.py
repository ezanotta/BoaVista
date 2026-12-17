"""
Importa no Consinco (tela CAP00064 - Baixa de títulos por arquivo NSU, layout PADRÃO) os TXT do View:
  SEM POS   -> SemPOS_Todas\\SEMPOS_TODAS_DDMMAAAA.TXT   (concilia vendas com os títulos, status C/R)
  PAG_AJU   -> PagamentosAjustes\\PAGAJ_DDMMAAAA.TXT      (quita títulos, status Q/R)

Sequência igual à da tela (SQL Monitor 16/12/2026):
  1. ALTER SESSION NLS_NUMERIC_CHARACTERS='.,'
  2. INSERT de cada linha em MRLX_PDVIMPORTACAO (temporária por transação)
     (nroempresa 0, softpdv 'PADRÃO', SYSDATE, SYSDATE, linha, arquivo, seqlinha 1..N)
  3. PKG_FITITULONSU.FIP_GRAVAPADRAO(usuario, 'PADRÃO', arquivo, 0, IMPORTAREGAJUSTE)  + COMMIT
  4. PKG_FITITULONSU.FIP_EXECUTARPROCESSO(usuario, arquivo, 'N', hoje, hoje)  (o "disquete":
     consiste, concilia, ajustes, quita e faz COMMIT por dentro; SEMPRE com o nome do arquivo)
  5. Relatório por loja/status a partir de FI_BAIXACARTAOTRANSACAO.

Proteções:
  - não importa se o arquivo (mesmo nome) já está em FI_BAIXACARTAOARQUIVO;
  - não importa se o DIA já tem linhas do mesmo tipo no Consinco (por qualquer arquivo/usuário,
    ex. MSANTOS importando à mão): Sem POS = TIPOREGISTRO 'C' com DTAMOVIMENTO no dia;
    PAG_AJU = TIPOREGISTRO 'B' com DTAPAGAMENTO no dia;
  - --simular só lê (não grava nada);
  - Sem POS do dia é importado ANTES do PAG_AJU do mesmo dia (mesma ordem da equipe).

Uso (pasta sem_pos; .env com ORACLE_*):
  python importa_view_consinco.py --data 28/11/2026 --simular
  python importa_view_consinco.py --data 28/11/2026 --executar
  python importa_view_consinco.py --data 01/12/2026 --ate 15/12/2026 --executar --so-sem-pos
"""
import argparse
import datetime as dt
import os
import sys
from decimal import Decimal
from pathlib import Path

PASTA = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA.parent))          # importa_pos_consinco.py fica na pasta de cima
from importa_pos_consinco import conectar, ler_env  # noqa: E402

USUARIO_CONSINCO = "EZANOTTA"
LAYOUT = "PADRÃO"
TIPOS = {
    "SEM_POS": {"pasta": "SemPOS_Todas", "nome": "SEMPOS_TODAS_{d:%d%m%Y}.TXT", "registro": "C",
                "coluna_data": "DTAMOVIMENTO", "ok": ("C",)},
    "PAG_AJU": {"pasta": "PagamentosAjustes", "nome": "PAGAJ_{d:%d%m%Y}.TXT", "registro": "B",
                "coluna_data": "DTAPAGAMENTO", "ok": ("Q",)},
}
LOJAS = {1: "01 ARACA", 2: "02 CENTRO", 3: "03 CANGUERA", 4: "04 VILLACA", 6: "06 TABOAO"}


def brl(v):
    v = Decimal(v or 0)
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def achar_env(arg):
    if arg:
        return Path(arg)
    cands = [Path(os.environ["BOAVISTA_ENV"])] if os.environ.get("BOAVISTA_ENV") else []
    cands += [PASTA / ".env", PASTA.parent / ".env",
              Path(r"C:\Users\e_zan\OneDrive\Estancia\consinco_acesso\.env")]
    return next((c for c in cands if c.exists()), cands[-1])


def ja_no_consinco(cur, tipo, dia, nome):
    """Devolve texto explicando por que NÃO importar, ou None."""
    cur.execute("SELECT COUNT(1) FROM FI_BAIXACARTAOARQUIVO WHERE ARQUIVO = :a", a=nome)
    if cur.fetchone()[0]:
        return f"arquivo {nome} já importado"
    t = TIPOS[tipo]
    cur.execute(f"""SELECT COUNT(1), LISTAGG(DISTINCT A.ARQUIVO, ', ') WITHIN GROUP (ORDER BY A.ARQUIVO)
                      FROM FI_BAIXACARTAOTRANSACAO T JOIN FI_BAIXACARTAOARQUIVO A ON A.SEQARQUIVO = T.SEQARQUIVO
                     WHERE NVL(A.LAYOUT, 'PADRÃO') <> 'POS' AND T.TIPOREGISTRO = :r
                       AND TRUNC(T.{t['coluna_data']}) = :d""", r=t["registro"], d=dia)
    qtd, arqs = cur.fetchone()
    if qtd:
        return f"dia já tem {qtd} linhas {tipo} no Consinco (arquivos: {(arqs or '')[:200]})"
    return None


def resumo_arquivo(cur, nome):
    cur.execute("""SELECT T.STATUS, T.NROEMPRESA, COUNT(1), SUM(T.VLRTOTAL), SUM(T.VLRPAGO),
                          SUM(CASE WHEN T.SEQTITULO IS NOT NULL THEN 1 ELSE 0 END)
                     FROM FI_BAIXACARTAOTRANSACAO T JOIN FI_BAIXACARTAOARQUIVO A ON A.SEQARQUIVO = T.SEQARQUIVO
                    WHERE A.ARQUIVO = :a
                    GROUP BY T.STATUS, T.NROEMPRESA ORDER BY T.STATUS, T.NROEMPRESA""", a=nome)
    linhas = cur.fetchall()
    cur.execute("""SELECT SUBSTR(REGEXP_REPLACE(T.MOTIVOREJEICAO, '[0-9]+', '#'), 1, 90), COUNT(1)
                     FROM FI_BAIXACARTAOTRANSACAO T JOIN FI_BAIXACARTAOARQUIVO A ON A.SEQARQUIVO = T.SEQARQUIVO
                    WHERE A.ARQUIVO = :a AND T.STATUS = 'R'
                    GROUP BY SUBSTR(REGEXP_REPLACE(T.MOTIVOREJEICAO, '[0-9]+', '#'), 1, 90)
                    ORDER BY 2 DESC""", a=nome)
    return linhas, cur.fetchall()


def importar(conn, tipo, arquivo: Path, executar: bool, out):
    nome = arquivo.name
    linhas = [l.rstrip("\r") for l in arquivo.read_text(encoding="utf-8", errors="replace").split("\n")
              if len(l.strip()) > 1]
    cur = conn.cursor()
    cur.execute("SELECT NVL(IMPORTAREGAJUSTE, 'N') FROM FI_PARAMBAIXATITNSU WHERE ROWNUM = 1")
    imp_ajuste = cur.fetchone()[0]
    out(f"   {nome}: {len(linhas)} linhas no arquivo (importar ajuste = {imp_ajuste})")
    if not executar:
        out("   SIMULAÇÃO: nada gravado.")
        return "simulado"
    cur.execute("ALTER SESSION SET NLS_NUMERIC_CHARACTERS = '.,'")
    cur.execute("DELETE FROM MRLX_PDVIMPORTACAO")
    cur.executemany("""INSERT INTO MRLX_PDVIMPORTACAO (NROEMPRESA, SOFTPDV, DTAMOVIMENTO, DTAHORLANCAMENTO,
                                                       LINHA, ARQUIVO, SEQLINHA)
                       VALUES (0, :1, SYSDATE, SYSDATE, :2, :3, :4)""",
                    [(LAYOUT, l, nome, i) for i, l in enumerate(linhas, 1)])
    cur.callproc("PKG_FITITULONSU.FIP_GRAVAPADRAO", [USUARIO_CONSINCO, LAYOUT, nome, 0, imp_ajuste])
    conn.commit()
    cur.execute("SELECT COUNT(1) FROM FI_BAIXACARTAOARQUIVO WHERE ARQUIVO = :a", a=nome)
    if not cur.fetchone()[0]:
        raise RuntimeError("FIP_GRAVAPADRAO não gravou o arquivo (veja FI_LOGBAIXATITNSU)")
    hoje = dt.date.today()
    out("   importado; processando (conciliação/quitação)...")
    # sempre com o nome do arquivo: sem ele o Consinco reprocessaria TODAS as linhas I/R/P
    cur.callproc("PKG_FITITULONSU.FIP_EXECUTARPROCESSO", [USUARIO_CONSINCO, nome, "N", hoje, hoje])
    conn.commit()
    return "importado"


def relatorio_arquivo(cur, nome, out):
    res, motivos = resumo_arquivo(cur, nome)
    if not res:
        out("   (sem linhas no Consinco para este arquivo)")
        return {}
    tot = {}
    out(f"   {'Status':<7}{'Loja':<14}{'Linhas':>8}{'Valor total':>18}{'Valor pago':>18}{'c/ título':>10}")
    for st, loja, q, vt, vp, ct in res:
        out(f"   {st:<7}{LOJAS.get(loja, str(loja)):<14}{q:>8}{brl(vt):>18}{brl(vp):>18}{ct:>10}")
        a = tot.setdefault(st, [0, Decimal(0), Decimal(0)])
        a[0] += q; a[1] += Decimal(vt or 0); a[2] += Decimal(vp or 0)
    for st, (q, vt, vp) in sorted(tot.items()):
        out(f"   TOTAL {st}: {q} linhas, total {brl(vt)}, pago {brl(vp)}")
    for m, q in motivos[:10]:
        out(f"   rejeição: {q:>5} x {m}")
    return tot


def main():
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Importa Sem POS / PAG_AJU do View no Consinco (CAP00064).")
    ap.add_argument("--data", required=True)
    ap.add_argument("--ate")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--simular", action="store_true")
    g.add_argument("--executar", action="store_true")
    ap.add_argument("--so-sem-pos", action="store_true")
    ap.add_argument("--so-pagamentos", action="store_true")
    ap.add_argument("--liberar-pagamentos", action="store_true",
                    help="permite --executar no PAG_AJU (quita títulos). Só depois de validar 1 dia com a equipe.")
    ap.add_argument("--base", default=str(PASTA.parent), help="pasta que contém SemPOS_Todas e PagamentosAjustes")
    ap.add_argument("--env")
    a = ap.parse_args()
    ini = dt.datetime.strptime(a.data, "%d/%m/%Y").date()
    fim = dt.datetime.strptime(a.ate, "%d/%m/%Y").date() if a.ate else ini
    tipos = ["SEM_POS", "PAG_AJU"]
    if a.so_sem_pos:
        tipos = ["SEM_POS"]
    if a.so_pagamentos:
        tipos = ["PAG_AJU"]
    if a.executar and "PAG_AJU" in tipos and not a.liberar_pagamentos:
        print("PAG_AJU quita títulos: em --executar ele só roda com --liberar-pagamentos. "
              "Seguindo só com o Sem POS.")
        tipos = [x for x in tipos if x != "PAG_AJU"]
        if not tipos:
            sys.exit(0)
    base = Path(a.base)
    rel_dir = base / "relatorios_view"
    rel_dir.mkdir(parents=True, exist_ok=True)
    linhas_rel = []

    def out(msg):
        linha = f"{dt.datetime.now():%d/%m/%Y %H:%M:%S}  {msg}"
        print(linha, flush=True)
        linhas_rel.append(linha)

    out(f"Importação Consinco (CAP00064) {'EXECUÇÃO' if a.executar else 'SIMULAÇÃO'} "
        f"{ini:%d/%m/%Y} a {fim:%d/%m/%Y}: {', '.join(tipos)}")
    conn = conectar(ler_env(achar_env(a.env)))
    erros = 0
    try:
        dia = ini
        while dia <= fim:
            for tipo in tipos:
                t = TIPOS[tipo]
                arq = base / t["pasta"] / t["nome"].format(d=dia)
                out(f"{dia:%d/%m/%Y} {tipo}:")
                if not arq.exists():
                    out(f"   sem arquivo {arq} (View sem resultado ou não baixado) - pulado")
                    continue
                cur = conn.cursor()
                motivo = ja_no_consinco(cur, tipo, dia, arq.name)
                if motivo:
                    out(f"   NÃO IMPORTADO: {motivo}")
                    if "arquivo" in motivo and "já importado" in motivo:
                        relatorio_arquivo(cur, arq.name, out)
                    continue
                try:
                    if importar(conn, tipo, arq, a.executar, out) == "importado":
                        relatorio_arquivo(conn.cursor(), arq.name, out)
                except Exception as e:
                    erros += 1
                    conn.rollback()
                    out(f"   ERRO: {str(e).splitlines()[0]}")
                    if tipo == "SEM_POS":
                        out("   PAG_AJU deste dia não será importado (Sem POS falhou)")
                        break
            dia += dt.timedelta(days=1)
    finally:
        conn.close()
        arq_rel = rel_dir / f"importacao_consinco_{dt.datetime.now():%Y%m%d_%H%M%S}.txt"
        arq_rel.write_text("\n".join(linhas_rel) + "\n", encoding="utf-8")
        print(f"Relatório: {arq_rel}")
    sys.exit(1 if erros else 0)


if __name__ == "__main__":
    main()
