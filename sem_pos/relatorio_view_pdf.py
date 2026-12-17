"""
PDF completo dos arquivos Sem POS / Pagamento E Ajustes importados no Consinco (CAP00064),
no mesmo estilo do relatorio_pdf.py da rotina POS. Lê FIV_LINHAARQUIVOTITNUS (só leitura).

Seções: status da execução · resumo por arquivo · loja x status · operadora x status ·
motivos de rejeição · todas as linhas rejeitadas (e, com todas_linhas=True, todas as linhas).
"""
import collections
import datetime as dt
import io
import sys
from decimal import Decimal
from pathlib import Path

PASTA = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA.parent))
from relatorio_pdf import AZ, H, NOTA, P, PRE, _tab, brl, esc  # noqa: E402

from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4, landscape  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer  # noqa: E402

LOJAS = {1: "01 ARACA", 2: "02 CENTRO", 3: "03 CANGUERA", 4: "04 VILLACA", 6: "06 TABOAO"}
OPERADORAS = {"00009": "GETNET", "00019": "SODEXO", "00020": "VR BENEFICIOS", "00065": "VEROCHEQUE"}
NOME_ST = {"C": "Conciliada", "Q": "Quitada", "R": "Rejeitada", "I": "Importada", "P": "Vinculada (aguard.)"}
TIPO_NOME = {"SEM_POS": "Sem POS", "PAG_AJU": "Pagamentos"}

SQL = """SELECT L.STATUS, L.NROEMPRESA, L.REDE, L.BANDEIRA, L.NSU, L.DTAMOVIMENTO, L.DTAPAGAMENTO,
                L.VLRTOTAL, L.VLRPAGO, L.VLRTAXA1, SUBSTR(L.MOTIVOREJEICAO, 1, 250), L.TIPOREGISTRO
           FROM FIV_LINHAARQUIVOTITNUS L
          WHERE L.ARQUIVO = :a
          ORDER BY L.NROEMPRESA, L.STATUS, L.DTAMOVIMENTO, L.NSU"""


ORIGEM = {"SEM_POS": "Portal View (Boa Vista) > Recebíveis > Arquivo de Baixa Consinco · "
                      "Tipo: Transações Sem POS · Op. de Cartões: TODAS · por data de VENDA",
          "PAG_AJU": "Portal View (Boa Vista) > Recebíveis > Arquivo de Baixa Consinco · "
                      "Tipo: Pagamento E Ajustes · Op. de Cartões: TODAS · por data de PAGAMENTO"}


def info_arquivo(cur, arquivo):
    """Quando e por quem o arquivo foi importado no Consinco (FI_BAIXACARTAOARQUIVO)."""
    try:
        cur.execute("""SELECT MIN(A.DTAHORAIMPORTACAO), MIN(A.DTAIMPORTACAO), MAX(A.USUIMPORTACAO), MAX(A.LAYOUT)
                         FROM FI_BAIXACARTAOARQUIVO A WHERE A.ARQUIVO = :a""", a=arquivo)
        r = cur.fetchone() or (None, None, None, None)
    except Exception as e:      # não impede o PDF
        print(f"Aviso: data de importação de {arquivo} não lida ({type(e).__name__})", flush=True)
        return {}
    return {"importado_em": r[0] or r[1], "usuario": r[2], "layout": r[3]}


def ler_linhas(cur, arquivo):
    cur.execute(SQL, a=arquivo)
    return [dict(zip(("status", "loja", "rede", "bandeira", "nsu", "dtamov", "dtapag", "total", "pago", "taxa",
                      "motivo", "registro"), r)) for r in cur.fetchall()]


def _d(v):
    return Decimal(str(v)) if v is not None else Decimal(0)


def _dt(v):
    return f"{v:%d/%m/%Y}" if v else ""


def _loja(n):
    return LOJAS.get(n, str(n))


def _op(rede):
    r = (rede or "").strip()
    return OPERADORAS.get(r.zfill(5), r or "?")


def gerar(arquivos, texto_execucao="", empresa="Estancia Supermercados Ltda", elaborado="EZ_Bot - EZConnectIT",
          todas_linhas=False) -> bytes:
    """arquivos: [{dia, tipo, arquivo, situacao, rows}] -> bytes do PDF (sem senha)."""
    st = getSampleStyleSheet()
    el = [Paragraph(f"<b>{esc(empresa)}</b> &nbsp;·&nbsp; Boa Vista (View) x Consinco – "
                    "Sem POS e Pagamento E Ajustes (CAP00064)",
                    ParagraphStyle("t", parent=st["Title"], fontSize=14, alignment=0, spaceAfter=2))]
    dias = sorted({a["dia"] for a in arquivos})
    per = f"{dias[0]:%d/%m/%Y} a {dias[-1]:%d/%m/%Y}" if dias else "-"
    import notificar
    ident = [["Empresa", "Elaborado por", "Servidor que executou", "Data do relatório", "Período dos arquivos",
              "Destino"],
             [Paragraph(esc(empresa), NOTA), Paragraph(esc(elaborado), NOTA), notificar.nome_servidor(),
              f"{dt.datetime.now():%d/%m/%Y %H:%M}", per,
              Paragraph("Consinco · tela CAP00064 (Baixa/Conciliação de Títulos de Cartão, layout PADRÃO)", NOTA)]]
    el.append(_tab(ident, [50*mm, 40*mm, 34*mm, 27*mm, 36*mm, 90*mm], align_from=9, fonte=8))
    el.append(Spacer(1, 4))
    n = 0
    if texto_execucao:
        n += 1
        el.append(Paragraph(f"{n}. Status da execução", H))
        for linha in texto_execucao.strip().splitlines():
            for e, t in (("✅", "[OK]"), ("❌", "[FALHA]"), ("⚠️", "[ATENÇÃO]"), ("⚠", "[ATENÇÃO]"), ("🔔", "[TESTE]"), ("⏳", "[AGUARDANDO]")):
                linha = linha.replace(e, t)
            linha = "".join(ch for ch in linha if ord(ch) < 0x2000)
            el.append(Paragraph(esc(linha).replace(" ", "&nbsp;") or "&nbsp;", PRE))

    todas = [(a, r) for a in arquivos for r in a["rows"]]
    # ---- arquivos: data, origem e importação
    n += 1
    el.append(Paragraph(f"{n}. Arquivos importados: data e origem", H))
    rows = [["Data arquivo", "Tipo", "Arquivo", "Importado no C5 em", "Por", "Origem (de onde veio)"]]
    for a in sorted(arquivos, key=lambda x: (x["dia"], x["tipo"])):
        i = a.get("info") or {}
        imp = i.get("importado_em")
        origem = ORIGEM.get(a["tipo"], "Portal View (Boa Vista)")
        if a.get("caminho"):
            origem += f" · arquivo salvo em {a['caminho']}"
        rows.append([f"{a['dia']:%d/%m/%Y}", TIPO_NOME.get(a["tipo"], a["tipo"]), a["arquivo"],
                     f"{imp:%d/%m/%Y %H:%M}" if imp else "-", i.get("usuario") or "-",
                     Paragraph(esc(origem), NOTA)])
    el.append(_tab(rows, [22*mm, 18*mm, 50*mm, 34*mm, 22*mm, 131*mm], align_from=9, fonte=7.5))
    el.append(Paragraph("Data do arquivo = dia das vendas (Sem POS) ou dos pagamentos (Pagamento E Ajustes) "
                        "filtrado no View.", NOTA))
    # ---- resumo por arquivo
    n += 1
    el.append(Paragraph(f"{n}. Resumo por arquivo", H))
    data = [["Dia", "Tipo", "Arquivo", "Situação", "Linhas", "Valor total", "OK (C/Q)", "Valor OK",
             "Rejeitadas", "Valor rejeitado", "Outros"]]
    T = [0, Decimal(0), 0, Decimal(0), 0, Decimal(0), 0]
    for a in sorted(arquivos, key=lambda x: (x["dia"], x["tipo"])):
        rs = a["rows"]
        q, v = len(rs), sum(_d(r["total"]) for r in rs)
        ok = [r for r in rs if r["status"] in ("C", "Q")]
        rj = [r for r in rs if r["status"] == "R"]
        out = q - len(ok) - len(rj)
        vo, vr = sum(_d(r["total"]) for r in ok), sum(_d(r["total"]) for r in rj)
        data.append([f"{a['dia']:%d/%m/%Y}", TIPO_NOME.get(a["tipo"], a["tipo"]), a["arquivo"],
                     a["situacao"][:40], str(q), brl(v), str(len(ok)), brl(vo), str(len(rj)), brl(vr), str(out)])
        for i, x in enumerate((q, v, len(ok), vo, len(rj), vr, out)):
            T[i] += x
    data.append(["TOTAL", "", "", "", str(T[0]), brl(T[1]), str(T[2]), brl(T[3]), str(T[4]), brl(T[5]), str(T[6])])
    el.append(_tab(data, [18*mm, 18*mm, 52*mm, 45*mm, 14*mm, 26*mm, 15*mm, 26*mm, 17*mm, 26*mm, 13*mm],
                   total=True, align_from=4, fonte=7.5))
    el.append(Paragraph("OK = Sem POS conciliada (C) ou pagamento quitado (Q). Valor total = valor da venda "
                        "(Sem POS) ou do pagamento (Pagamentos). Outros = I/P (aguardando processamento).", NOTA))
    if not todas:
        el.append(Paragraph("Nenhuma linha no Consinco para os arquivos desta execução "
                            "(simulação ou arquivo ainda não importado).", P))
        return _montar(el, empresa, elaborado)

    def matriz(chave, titulo, rot):
        nonlocal n
        n += 1
        el.append(Paragraph(f"{n}. {titulo}", H))
        m = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, Decimal(0)]))
        sts = sorted({r["status"] for _a, r in todas})
        for a, r in todas:
            x = m[(TIPO_NOME.get(a["tipo"], a["tipo"]), chave(r))][r["status"]]
            x[0] += 1; x[1] += _d(r["total"])
        cab = ["Tipo", rot] + [f"{NOME_ST.get(s, s)} (qtd)" for s in sts] + [f"{NOME_ST.get(s, s)} (R$)" for s in sts]
        rows = [cab]
        for (tp, k) in sorted(m):
            rows.append([tp, k] + [str(m[(tp, k)][s][0]) for s in sts] + [brl(m[(tp, k)][s][1]) for s in sts])
        tot = ["TOTAL", ""] + [str(sum(m[k][s][0] for k in m)) for s in sts] + \
              [brl(sum(m[k][s][1] for k in m)) for s in sts]
        rows.append(tot)
        larg = (277*mm - 60*mm) / max(len(sts) * 2, 1)
        el.append(_tab(rows, [22*mm, 38*mm] + [larg] * (len(sts) * 2), total=True, align_from=2, fonte=7.5))

    matriz(lambda r: _loja(r["loja"]), "Por loja e situação", "Loja")
    matriz(lambda r: _op(r["rede"]), "Por operadora e situação", "Operadora")

    rej = [(a, r) for a, r in todas if r["status"] == "R"]
    if rej:
        n += 1
        el.append(Paragraph(f"{n}. Motivos de rejeição", H))
        mot = collections.defaultdict(lambda: [0, Decimal(0)])
        for _a, r in rej:
            x = mot[(_op(r["rede"]), (r["motivo"] or "-")[:120])]
            x[0] += 1; x[1] += _d(r["total"])
        rows = [["Operadora", "Motivo", "Qtd", "Valor"]] + \
               [[k[0], Paragraph(esc(k[1]), NOTA), str(v[0]), brl(v[1])]
                for k, v in sorted(mot.items(), key=lambda i: -i[1][0])]
        el.append(_tab(rows, [30*mm, 190*mm, 20*mm, 30*mm], align_from=2, fonte=7.5))
        n += 1
        el.append(Paragraph(f"{n}. Linhas rejeitadas ({len(rej)})", H))
        el.append(_linhas(rej))
    if todas_linhas:
        n += 1
        el.append(Paragraph(f"{n}. Todas as linhas ({len(todas)})", H))
        el.append(_linhas(todas))
    return _montar(el, empresa, elaborado)


def _linhas(lista):
    rows = [["Arquivo", "Loja", "NSU", "Movimento", "Pagamento", "Operadora", "Bandeira", "Situação",
             "Valor total", "Valor pago", "Motivo"]]
    for a, r in lista:
        rows.append([a["arquivo"][:28], _loja(r["loja"]), str(r["nsu"] or ""), _dt(r["dtamov"]), _dt(r["dtapag"]),
                     _op(r["rede"]), str(r["bandeira"] or ""), NOME_ST.get(r["status"], r["status"]),
                     brl(_d(r["total"])), brl(_d(r["pago"])), Paragraph(esc((r["motivo"] or "")[:110]), NOTA)])
    return _tab(rows, [42*mm, 20*mm, 20*mm, 17*mm, 17*mm, 22*mm, 14*mm, 20*mm, 20*mm, 18*mm, 67*mm],
                align_from=8, fonte=6.8)


def _montar(el, empresa, elaborado):
    def rodape(c, d):
        c.saveState(); c.setFont("Helvetica", 7); c.setFillColor(colors.grey)
        c.drawString(10*mm, 6*mm, f"{empresa} · BoaVista Sem POS / Pagamentos x Consinco · {elaborado}")
        c.drawRightString(287*mm, 6*mm, f"Página {d.page}"); c.restoreState()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=10*mm, rightMargin=10*mm, topMargin=9*mm,
                            bottomMargin=11*mm, title="Relatório BoaVista Sem POS / Pagamentos",
                            author="BoaVista")
    doc.build(el, onFirstPage=rodape, onLaterPages=rodape)
    return buf.getvalue()
