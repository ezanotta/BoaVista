"""
Importa no Consinco (tela CAP00064 - Baixa de títulos por arquivo NSU, layout PADRÃO) os TXT do View:
  SEM POS   -> SemPOS_Todas\\SEMPOS_TODAS_DDMMAAAA.TXT   (concilia vendas com os títulos, status C/R)
  PAG_AJU   -> PagamentosAjustes\\<nome original do View> (quita títulos, status Q/R; achado pelo índice
               _arquivos_por_dia.csv; o nome NÃO pode ser mudado)

Sequência igual à da tela (SQL Monitor 16/12/2026):
  1. ALTER SESSION NLS_NUMERIC_CHARACTERS='.,'
  2. INSERT de cada linha em MRLX_PDVIMPORTACAO (temporária por transação)
     (nroempresa 0, softpdv 'PADRÃO', SYSDATE, SYSDATE, linha, arquivo, seqlinha 1..N)
  3. PKG_FITITULONSU.FIP_GRAVAPADRAO(usuario, 'PADRÃO', arquivo, 0, IMPORTAREGAJUSTE)  + COMMIT
  4. PKG_FITITULONSU.FIP_EXECUTARPROCESSO(usuario, arquivo, 'N', hoje, hoje)  (o "disquete":
     consiste, concilia, ajustes, quita e faz COMMIT por dentro; SEMPRE com o nome do arquivo)
  5. Sem POS: vínculo automático das SODEXO rejeitadas (sodexo_vinculo.py, igual ao V1 / botão
     "Vincular Transação" + Salvar), só quando há UM título certo; backup em BV_BKP_SODEXO_VINC.
     Desliga com --sem-sodexo ou BV_SODEXO_AUTO=0 no .env.
  6. Relatório por loja/status a partir de FI_BAIXACARTAOTRANSACAO.

Proteções:
  - não importa se o arquivo (mesmo nome) já está em FI_BAIXACARTAOARQUIVO;
  - não importa se o DIA já tem linhas do mesmo tipo no Consinco (por qualquer arquivo/usuário,
    ex. MSANTOS importando à mão): Sem POS = TIPOREGISTRO 'C' com DTAMOVIMENTO no dia;
    PAG_AJU = TIPOREGISTRO 'B' com DTAPAGAMENTO no dia;
  - --simular só lê (não grava nada);
  - Sem POS do dia é importado ANTES do PAG_AJU do mesmo dia (mesma ordem da equipe).

Trava da tesouraria (reunião 17/12/2026): Sem POS só é importado se a TESOURARIA do dia estiver FECHADA
em todas as lojas (BV_LOJAS, padrão 1,2,4,6): todos os turnos do PDV fechados e importados, a loja com
caixa na tesouraria (loja 4 fecha domingo: BV_FECHADAS_DOMINGO) e TODOS os caixas acertados (ACERTADO='S').

Modo --automatico (tarefa agendada): Sem POS de BV_SEMPOS_INICIO (27/11/2026) até o menor entre
hoje - BV_SEMPOS_DEFASAGEM (7 dias) e BV_SEMPOS_ATE (30/11/2026), só dias ainda não importados e com a
tesouraria fechada. Pagamento E Ajustes continua TRAVADO (só com --liberar-pagamentos).

Uso (pasta sem_pos; .env com ORACLE_*):
  python importa_view_consinco.py --automatico --simular      (mostra o que faria)
  python importa_view_consinco.py --automatico --executar
  python importa_view_consinco.py --data 28/11/2026 --simular
  python importa_view_consinco.py --data 28/11/2026 --executar
  python importa_view_consinco.py --data 01/12/2026 --ate 15/12/2026 --executar --so-sem-pos
  --sem-aviso     não envia Discord/Telegram/e-mail
  --testar-aviso  NÃO importa nada: lê do Consinco (só leitura) os arquivos do período que JÁ estão lá e
                  envia o aviso + PDF completo, igual ao de uma importação real. Ex.:
                  python importa_view_consinco.py --data 28/11/2026 --testar-aviso --so-sem-pos

Avisos (aviso_view.py, mesmas regras da rotina POS): Discord e Telegram com valores por dia/tipo/status;
e-mail sem valores + PDF com senha (EMAIL_PDF_SENHA) com o relatório completo por loja.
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
import aviso_view  # noqa: E402
import baixar_pagamentos_ajustes as pa  # noqa: E402
import relatorio_view_pdf  # noqa: E402
import sodexo_vinculo  # noqa: E402

USUARIO_CONSINCO = "EZANOTTA"
LAYOUT = "PADRÃO"
TIPOS = {
    "SEM_POS": {"pasta": "SemPOS_Todas", "nome": "SEMPOS_TODAS_{d:%d%m%Y}.TXT", "registro": "C",
                "coluna_data": "DTAMOVIMENTO", "ok": ("C",)},
    "PAG_AJU": {"pasta": "PagamentosAjustes", "nome": "PAGAJ_{d:%d%m%Y}.TXT", "registro": "B",
                "coluna_data": "DTAPAGAMENTO", "ok": ("Q",)},
}
LOJAS = {1: "01 ARACA", 2: "02 CENTRO", 3: "03 CANGUERA", 4: "04 VILLACA", 6: "06 TABOAO"}
# decisões da reunião de 17/12/2026 (podem ser trocadas no .env)
PADRAO_INICIO, PADRAO_ATE, PADRAO_DEFASAGEM = "27/11/2026", "30/11/2026", 7


def caminho_arquivo(base: Path, tipo: str, dia):
    t = TIPOS[tipo]
    if tipo == "PAG_AJU":
        return pa.arquivo_do_dia(base / t["pasta"], dia)
    arq = base / t["pasta"] / t["nome"].format(d=dia)
    return arq if arq.exists() else None


def tesouraria_fechada(cur, dia, cfg):
    """Lista do que falta para a tesouraria do dia estar fechada (vazia = fechada). Só leitura."""
    lojas = [int(x) for x in (cfg.get("BV_LOJAS") or "1,2,4,6").replace(";", ",").split(",") if x.strip()]
    fechadas_dom = {int(x) for x in (cfg.get("BV_FECHADAS_DOMINGO") or "4").replace(";", ",").split(",")
                    if x.strip()}
    em = ",".join(str(l) for l in lojas)
    cur.execute(f"""
        SELECT nroempresa,
               SUM(CASE WHEN fechou = 0 THEN 1 ELSE 0 END),
               SUM(CASE WHEN fechou = 1 AND importado = 0 THEN 1 ELSE 0 END)
          FROM (SELECT b.nroempresa, b.nrocheckout, b.seqturno, b.seqoperador,
                       MAX(CASE WHEN b.tipoevento = 'F' THEN 1 ELSE 0 END) fechou,
                       MAX(CASE WHEN EXISTS (SELECT 1 FROM fi_tsmovtooperador z
                                              WHERE z.codoperador = b.seqoperador AND z.nropdv = b.nrocheckout
                                                AND z.nroempresa = b.nroempresa AND z.dtamovimento = b.dtaabertura
                                                AND z.nroturno = b.seqturno) THEN 1 ELSE 0 END) importado
                  FROM mfl_financeiro b
                 WHERE b.dtaabertura >= :d AND b.dtaabertura < :d + 1
                   AND b.nroempresa IN ({em}) AND b.seqturno > 0 AND b.seqoperador != 0
                 GROUP BY b.nroempresa, b.nrocheckout, b.seqturno, b.seqoperador)
         GROUP BY nroempresa""", d=dia)
    pdv = {int(r[0]): (int(r[1] or 0), int(r[2] or 0)) for r in cur.fetchall()}
    cur.execute(f"""SELECT nroempresa, COUNT(*), SUM(CASE WHEN NVL(acertado, 'N') <> 'S' THEN 1 ELSE 0 END)
                      FROM fi_tsmovtooperador
                     WHERE dtamovimento = :d AND nroempresa IN ({em}) GROUP BY nroempresa""", d=dia)
    tes = {int(r[0]): (int(r[1] or 0), int(r[2] or 0)) for r in cur.fetchall()}
    faltas = []
    for l in lojas:
        nome = LOJAS.get(l, f"loja {l}")
        abertos, nao_imp = pdv.get(l, (0, 0))
        caixas, nao_acertados = tes.get(l, (0, 0))
        if abertos:
            faltas.append(f"{nome}: {abertos} turno(s) sem fechamento no PDV")
        if nao_imp:
            faltas.append(f"{nome}: {nao_imp} turno(s) fechado(s) ainda não importado(s) na tesouraria")
        if not caixas and not abertos and not nao_imp and not (dia.weekday() == 6 and l in fechadas_dom):
            faltas.append(f"{nome}: sem caixa na tesouraria")
        if nao_acertados:
            faltas.append(f"{nome}: {nao_acertados} de {caixas} caixa(s) ainda não acertado(s)")
    return faltas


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


NOME_SDX = {"VINCULAR": "vinculadas", "AMBIGUA": "ambíguas", "SEM_TITULO": "sem título em aberto",
            "DIVERGE": "data/valor diferente"}
NOME_STATUS = {"C": "conciliadas", "Q": "quitadas", "R": "REJEITADAS", "I": "importadas (sem processar)",
               "P": "vinculadas (aguardando)"}


def montar_aviso(ini, fim, executar, resumo, erros, sodexo=None):
    rej = sum(t.get("R", [0])[0] for _d, _t, _s, t in resumo)
    if erros:
        titulo = "❌ BoaVista Sem POS/Pagamentos: FALHA na importação Consinco"
    elif rej:
        titulo = "⚠️ BoaVista Sem POS/Pagamentos: importado com REJEITADAS"
    elif any(s_.startswith("aguardando tesouraria") for _d, _t, s_, _x in resumo) and \
            not any(s_ == "importado" for _d, _t, s_, _x in resumo):
        titulo = "⏳ BoaVista Sem POS/Pagamentos: aguardando a tesouraria fechar"
    elif not any(s == "importado" for _d, _t, s, _x in resumo):
        titulo = "✅ BoaVista Sem POS/Pagamentos: nada pendente no Consinco"
    else:
        titulo = "✅ BoaVista Sem POS/Pagamentos: importação Consinco OK"
    L = aviso_view.cabecalho(titulo, simular=not executar)
    L.append(f"Período: {ini:%d/%m/%Y} a {fim:%d/%m/%Y}")
    dia_ant = None
    for dia, tipo, sit, tot in resumo:
        if dia != dia_ant:
            L += ["", f"Dia {dia:%d/%m/%Y}"]
            dia_ant = dia
        L.append(f"  {'Sem POS' if tipo == 'SEM_POS' else 'Pagamentos'}: {sit}")
        for st, (q, vt, vp) in sorted(tot.items()):
            L.append(f"     {NOME_STATUS.get(st, st):<26} {q:>6}  {brl(vt):>16}")
    if sodexo:
        L.append("")
    for dia, r in (sodexo or []):
        partes = [f"{NOME_SDX[k]} {r[k][0]} ({brl(r[k][1])})" for k in NOME_SDX if k in r]
        L.append(f"SODEXO {dia:%d/%m/%Y}: " + ("; ".join(partes) or "nenhuma rejeitada")
                 + (f" · lote {r['lote']}" if r.get("lote") else ""))
    if rej:
        L += ["", f"Rejeitadas: {rej} (motivos no PDF/relatório)"]
    if erros:
        L += ["", "Houve ERRO: confira o relatório antes de reexecutar."]
    return "\n".join(L)


def main():
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Importa Sem POS / PAG_AJU do View no Consinco (CAP00064).")
    ap.add_argument("--data", help="DD/MM/AAAA (obrigatório, menos no --automatico)")
    ap.add_argument("--ate")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--simular", action="store_true")
    g.add_argument("--executar", action="store_true")
    g.add_argument("--testar-aviso", action="store_true",
                   help="só leitura: manda o aviso e o PDF completo dos arquivos do período que já estão no Consinco")
    ap.add_argument("--so-sem-pos", action="store_true")
    ap.add_argument("--so-pagamentos", action="store_true")
    ap.add_argument("--liberar-pagamentos", action="store_true",
                    help="permite --executar no PAG_AJU (quita títulos). Só depois de validar 1 dia com a equipe.")
    ap.add_argument("--base", default=str(PASTA.parent), help="pasta que contém SemPOS_Todas e PagamentosAjustes")
    ap.add_argument("--automatico", action="store_true",
                    help="tarefa agendada: Sem POS de BV_SEMPOS_INICIO até min(hoje - BV_SEMPOS_DEFASAGEM, "
                         "BV_SEMPOS_ATE), só dias não importados e com a tesouraria fechada")
    ap.add_argument("--sem-trava-tesouraria", action="store_true",
                    help="importa mesmo com a tesouraria do dia aberta (NÃO recomendado)")
    ap.add_argument("--sem-sodexo", action="store_true",
                    help="não faz o vínculo automático das SODEXO rejeitadas depois de importar o Sem POS")
    ap.add_argument("--env")
    ap.add_argument("--sem-aviso", action="store_true", help="não envia Discord/Telegram/e-mail")
    ap.add_argument("--pdf-todas-linhas", action="store_true",
                    help="o PDF lista TODAS as linhas (não só as rejeitadas); pode ficar com centenas de páginas")
    a = ap.parse_args()
    cfg = ler_env(achar_env(a.env))
    br = lambda x: dt.datetime.strptime(x.strip(), "%d/%m/%Y").date()  # noqa: E731
    if a.automatico:
        if a.data or a.ate:
            sys.exit("use --automatico OU --data/--ate")
        a.so_sem_pos = True
        ini = br(cfg.get("BV_SEMPOS_INICIO") or PADRAO_INICIO)
        defas = int(cfg.get("BV_SEMPOS_DEFASAGEM") or PADRAO_DEFASAGEM)
        fim = dt.date.today() - dt.timedelta(days=defas)
        limite = (cfg.get("BV_SEMPOS_ATE") if cfg.get("BV_SEMPOS_ATE") is not None else PADRAO_ATE).strip()
        if limite:
            fim = min(fim, br(limite))
        if fim < ini:
            print(f"Automático: nada a fazer (janela {ini:%d/%m/%Y} a {fim:%d/%m/%Y} vazia).")
            sys.exit(0)
    else:
        if not a.data:
            sys.exit("informe --data (ou use --automatico)")
        ini = br(a.data)
        fim = br(a.ate) if a.ate else ini
    tipos = ["SEM_POS", "PAG_AJU"]
    if a.so_sem_pos:
        tipos = ["SEM_POS"]
    if a.so_pagamentos:
        tipos = ["PAG_AJU"]
    if a.testar_aviso:
        a.sem_aviso = False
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
    resumo = []          # (dia, tipo, situação, totais por status)
    arquivos_pdf = []    # (dia, tipo, caminho do arquivo, situação) para o PDF completo
    sodexo = []          # (dia, resumo do vínculo SODEXO)
    faz_sodexo = not a.sem_sodexo and (cfg.get("BV_SODEXO_AUTO") or "1").strip() != "0"

    def out(msg):
        linha = f"{dt.datetime.now():%d/%m/%Y %H:%M:%S}  {msg}"
        print(linha, flush=True)
        linhas_rel.append(linha)

    out(f"Importação Consinco (CAP00064) "
        f"{'EXECUÇÃO' if a.executar else 'TESTE DE AVISO (só leitura)' if a.testar_aviso else 'SIMULAÇÃO'} "
        f"{ini:%d/%m/%Y} a {fim:%d/%m/%Y}: {', '.join(tipos)}")
    conn = conectar(cfg)
    erros = 0
    det = []             # detalhe dos arquivos para o PDF
    try:
        dia = ini
        while dia <= fim:
            for tipo in tipos:
                t = TIPOS[tipo]
                arq = caminho_arquivo(base, tipo, dia)
                out(f"{dia:%d/%m/%Y} {tipo}:")
                motivo_nu = pa.dia_sem_pagamento(dia, cfg) if tipo == "PAG_AJU" else None
                if not arq and motivo_nu:
                    out(f"   sem pagamento ({motivo_nu}): não há arquivo neste dia")
                    resumo.append((dia, tipo, f"sem pagamento ({motivo_nu})", {}))
                    continue
                if not arq:
                    out(f"   sem arquivo em {base / t['pasta']} (View sem resultado ou não baixado) - pulado")
                    resumo.append((dia, tipo, "sem arquivo (pulado)", {}))
                    continue
                cur = conn.cursor()
                if a.testar_aviso:
                    cur.execute("SELECT COUNT(1) FROM FI_BAIXACARTAOARQUIVO WHERE ARQUIVO = :a", a=arq.name)
                    if cur.fetchone()[0]:
                        tot = relatorio_arquivo(cur, arq.name, out)
                        resumo.append((dia, tipo, "já estava no Consinco (teste, nada gravado)", tot))
                        arquivos_pdf.append((dia, tipo, arq, "já estava no Consinco"))
                    else:
                        out(f"   {arq.name} não está no Consinco - fora do teste")
                        resumo.append((dia, tipo, "arquivo ainda não importado (teste)", {}))
                    continue
                motivo = ja_no_consinco(cur, tipo, dia, arq.name)
                if not motivo and tipo == "SEM_POS" and not a.sem_trava_tesouraria:
                    faltas = tesouraria_fechada(cur, dia, cfg)
                    if faltas:
                        out("   AGUARDANDO TESOURARIA: dia ainda não fechado - não importado")
                        for f_ in faltas:
                            out(f"      {f_}")
                        resumo.append((dia, tipo, "aguardando tesouraria fechar: " + "; ".join(faltas)[:300], {}))
                        if "PAG_AJU" in tipos:
                            out("   PAG_AJU deste dia também fica para depois (Sem POS primeiro)")
                        break
                if motivo:
                    out(f"   NÃO IMPORTADO: {motivo}")
                    tot = {}
                    if "arquivo" in motivo and "já importado" in motivo:
                        tot = relatorio_arquivo(cur, arq.name, out)
                    resumo.append((dia, tipo, "já estava no Consinco", tot))
                    if tot:
                        arquivos_pdf.append((dia, tipo, arq, "já estava no Consinco"))
                    continue
                try:
                    r = importar(conn, tipo, arq, a.executar, out)
                    if tipo == "SEM_POS" and faz_sodexo:
                        if r == "importado":
                            try:
                                rs = sodexo_vinculo.vincular(conn, arq.name, USUARIO_CONSINCO, True, out)
                                sodexo.append((dia, rs))
                            except Exception as e:
                                erros += 1
                                conn.rollback()
                                out(f"   ERRO no vínculo SODEXO (importação do arquivo ficou OK): "
                                    f"{str(e).splitlines()[0]}")
                        else:
                            out("   SODEXO: depois de importar, as rejeitadas com 1 título certo são vinculadas")
                    tot = relatorio_arquivo(conn.cursor(), arq.name, out) if r == "importado" else {}
                    resumo.append((dia, tipo, "importado" if r == "importado" else "simulado (nada gravado)", tot))
                    if r == "importado":
                        arquivos_pdf.append((dia, tipo, arq, "importado nesta execução"))
                except Exception as e:
                    erros += 1
                    conn.rollback()
                    out(f"   ERRO: {str(e).splitlines()[0]}")
                    resumo.append((dia, tipo, f"ERRO: {str(e).splitlines()[0][:150]}", {}))
                    if tipo == "SEM_POS":
                        out("   PAG_AJU deste dia não será importado (Sem POS falhou)")
                        break
            dia += dt.timedelta(days=1)
        if not a.sem_aviso:
            try:     # lê o detalhe ANTES de fechar a conexão (o PDF é montado no envio)
                cur = conn.cursor()
                det = [{"dia": d, "tipo": t, "arquivo": c.name, "caminho": str(c), "situacao": s,
                        "info": relatorio_view_pdf.info_arquivo(cur, c.name),
                        "rows": relatorio_view_pdf.ler_linhas(cur, c.name)}
                       for d, t, c, s in arquivos_pdf]
            except Exception as e:
                det = []
                out(f"Aviso: detalhe para o PDF não lido ({type(e).__name__}: {str(e)[:150]})")
    finally:
        conn.close()
        arq_rel = rel_dir / f"importacao_consinco_{dt.datetime.now():%Y%m%d_%H%M%S}.txt"
        arq_rel.write_text("\n".join(linhas_rel) + "\n", encoding="utf-8")
        print(f"Relatório: {arq_rel}")
        if not a.sem_aviso:
            texto = montar_aviso(ini, fim, a.executar or a.testar_aviso, resumo, erros, sodexo)
            if a.testar_aviso:
                linhas = texto.splitlines()
                linhas[0] = "🔔 TESTE de aviso Sem POS/Pagamentos (nada foi importado; situação atual no Consinco)"
                texto = "\n".join(linhas)
            aviso_view.enviar(cfg, texto, "\n".join(linhas_rel), rel_dir, "importacao_consinco",
                              gerar_pdf=lambda: relatorio_view_pdf.gerar(
                                  det, texto_execucao=texto,
                                  empresa=cfg.get("PDF_EMPRESA") or "Estancia Supermercados Ltda",
                                  elaborado=cfg.get("PDF_ELABORADO_POR") or "EZ_Bot - EZConnectIT",
                                  todas_linhas=a.pdf_todas_linhas))
    sys.exit(1 if erros else 0)


if __name__ == "__main__":
    main()
