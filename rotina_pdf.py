"""
PDF da rotina diária (rotina_diaria.py): status das etapas, quadro dia x loja, o que foi gravado
(com os lotes para desfazer), divergências Boa Vista x caixa e saídas ainda não conciliadas.
O detalhe das vendas Boa Vista (relatorio_pdf.py) é anexado depois, no mesmo arquivo.
"""
import datetime as dt
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, Spacer, TableStyle

from relatorio_pdf import H, LJ, NOTA, P, PRE, _montar, _st, _tab, brl, esc

COR = {"OK": colors.HexColor("#1e7e34"), "ATENÇÃO": colors.HexColor("#b36b00"),
       "FALHA": colors.HexColor("#b00020"), "SIMULAÇÃO": colors.HexColor("#1f4e79")}


def _loja(l):
    from rotina_diaria import nome_loja
    return nome_loja(l) if l is not None else "-"


def _v(x):
    return brl(x) if x is not None else ""


def _limpa(t):
    for e, s in (("✅", "[OK]"), ("❌", "[FALHA]"), ("⚠️", "[ATENÇÃO]"), ("⚠", "[ATENÇÃO]"), ("🧪", "[SIMULAÇÃO]")):
        t = t.replace(e, s)
    return "".join(ch for ch in t if ord(ch) < 0x2000)


def _colore(t, col, linhas):
    """pinta a coluna de situação"""
    est = []
    for i, sit in linhas:
        c = COR.get(sit)
        if c:
            est.append(("TEXTCOLOR", (col, i), (col, i), c))
            est.append(("FONT", (col, i), (col, i), "Helvetica-Bold", 7.5))
    if est:
        t.setStyle(TableStyle(est))


def gerar(R):
    el = []
    geral = R.status_geral()
    el.append(Paragraph("<b>Estancia Supermercados</b> &nbsp;·&nbsp; Rotina diária Boa Vista POS x Caixa da Tesouraria",
                        ParagraphStyle("t", parent=_st["Title"], fontSize=14, alignment=0, spaceAfter=2)))
    el.append(Paragraph(
        f"Período: <b>{R.de:%d/%m/%Y} a {R.ate:%d/%m/%Y}</b> &nbsp;·&nbsp; Execução {R.inicio:%d/%m/%Y %H:%M} "
        f"&nbsp;·&nbsp; Situação geral: <font color='{COR.get(geral, colors.black).hexval()}'><b>{geral}</b></font>"
        + (" &nbsp;·&nbsp; <b>SIMULAÇÃO: nada foi gravado no Consinco</b>" if R.simular else ""), P))
    el.append(Paragraph(f"Janela analisada: {R.de:%d/%m/%Y} a {R.ate:%d/%m/%Y} (últimos {len(R.dias)} dia(s) até "
                        f"{R.ate:%d/%m/%Y}); em cada dia/loja a rotina só age no que ainda está pendente.", P))
    el.append(Paragraph("Elaborado e executado por: "
                        + esc(R.cfg.get("PDF_ELABORADO_POR") or "Emerson Zanotta - EZConnectIT"), P))
    el.append(Spacer(1, 4))

    # 1. etapas
    el.append(Paragraph("1. Etapas", H))
    dados = [["Etapa", "Situação", "Observação"]]
    marc = []
    for i, k in enumerate(R.args.etapas, start=1):
        E = R.etapas[k]
        dados.append([E.nome, E.status, "; ".join(E.msgs)[:120]])
        marc.append((i, E.status))
    t = _tab(dados, [95 * 2.83, 28 * 2.83, 150 * 2.83], align_from=2)
    t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "LEFT")]))
    _colore(t, 1, marc)
    el.append(t)
    if R.erro_geral:
        el.append(Paragraph(f"<font color='#b00020'><b>ERRO GERAL:</b> {esc(R.erro_geral[:300])}</font>", P))

    # 2. quadro
    q = R.div.get("quadro") or []
    if q:
        el.append(Paragraph("2. Situação por dia e loja", H))
        dados = [["Dia", "Loja", "Caixas", "Acert.", "S/ import.", "Vendas BV", "Valor BV",
                  "Ligadas", "Valor ligado", "Situação", "Pendências"]]
        marc = []
        for i, x in enumerate(q, start=1):
            dados.append([f"{x['dia']:%d/%m/%Y}", _loja(x["loja"]), x["turnos"], x["acertados"], x["pend"],
                          x["vendas"], brl(x["valor"]), x["ligadas"], brl(x["vligadas"]), x["situacao"],
                          Paragraph(esc(x["obs"]), NOTA)])
            marc.append((i, x["situacao"]))
        t = _tab(dados, [18*2.83, 22*2.83, 14*2.83, 13*2.83, 17*2.83, 18*2.83, 22*2.83, 14*2.83, 22*2.83,
                         18*2.83, 99*2.83], align_from=2, fonte=7.5)
        t.setStyle(TableStyle([("ALIGN", (9, 0), (10, -1), "LEFT")]))
        _colore(t, 9, marc)
        el.append(t)
        el.append(Paragraph("Caixas = turnos na tesouraria; Acertados = turnos já acertados pela tesouraria "
                            "(a rotina não mexe neles); S/ import. = turnos fechados no PDV que ainda não estão na tesouraria; Ligadas = vendas Boa Vista vinculadas a um lançamento do caixa.",
                            NOTA))

    # 3. ações
    el.append(Paragraph("3. O que foi feito (por dia e loja)" if not R.simular else "3. O que seria feito",
                        H))
    dados = [["Etapa", "Dia", "Loja", "Ação", "Qtd", "Valor", "Lote (para desfazer)", "Situação", "Obs."]]
    marc = []
    for k in R.args.etapas:
        for l in R.etapas[k].linhas:
            dados.append([k, f"{l['dia']:%d/%m/%Y}", _loja(l["loja"]), Paragraph(esc(l["acao"]), NOTA),
                          "" if l["qtd"] is None else l["qtd"], _v(l["valor"]), l["lote"], l["situacao"],
                          Paragraph(esc(l["obs"]), NOTA)])
            marc.append((len(dados) - 1, l["situacao"]))
    if len(dados) == 1:
        dados.append(["-", "", "", "nada pendente", "", "", "", "", ""])
    t = _tab(dados, [17*2.83, 18*2.83, 22*2.83, 55*2.83, 11*2.83, 22*2.83, 40*2.83, 18*2.83, 74*2.83],
             align_from=4, fonte=7.5)
    t.setStyle(TableStyle([("ALIGN", (6, 0), (8, -1), "LEFT")]))
    _colore(t, 7, marc)
    el.append(t)

    # 4. divergências
    vs, cs = R.div.get("vendas_sobra") or [], R.div.get("caixa_sobra") or []
    el.append(Paragraph("4. Divergências Boa Vista x caixa", H))
    el.append(Paragraph(f"<b>4.1 Vendas Boa Vista sem vínculo com o caixa</b>: {len(vs)} venda(s), "
                        f"R$ {brl(sum(Decimal(str(v['valor'] or 0)) for v in vs))}", LJ))
    if vs:
        dados = [["Dia", "Loja", "NSU", "Valor", "Status", "Tipo", "Rede", "Bandeira", "Parc.", "Motivo provável"]]
        for v in vs:
            dados.append([f"{v['dia']:%d/%m/%Y}", _loja(v["loja"]), v["nsu"], brl(v["valor"]), v["status"],
                          v["tipocartao"] or "", v["rede"] or "", v["bandeira"] or "", v["parcelas"] or "",
                          Paragraph(esc(v["motivo"]), NOTA)])
        t = _tab(dados, [18*2.83, 22*2.83, 26*2.83, 20*2.83, 12*2.83, 12*2.83, 14*2.83, 16*2.83, 10*2.83,
                         127*2.83], align_from=3, fonte=7.5)
        t.setStyle(TableStyle([("ALIGN", (4, 0), (-1, -1), "LEFT")]))
        el.append(t)
    el.append(Paragraph(f"<b>4.2 Lançamentos POS do caixa sem venda Boa Vista</b>: {len(cs)} lançamento(s), "
                        f"R$ {brl(sum(Decimal(str(c['valor'] or 0)) for c in cs))}", LJ))
    if cs:
        dados = [["Dia", "Loja", "Código", "Descrição", "Valor", "PDV", "Operador", "Turno", "Cupom", "Turno acertado"]]
        for c in cs:
            dados.append([f"{c['dia']:%d/%m/%Y}", _loja(c["loja"]), c["codmovimento"], (c["descricao"] or "")[:30],
                          brl(c["valor"]), c["pdv"], c["operador"], c["turno"], c["cupom"] or "", c["acertado"]])
        t = _tab(dados, [18*2.83, 22*2.83, 14*2.83, 55*2.83, 20*2.83, 12*2.83, 16*2.83, 12*2.83, 18*2.83,
                         22*2.83], align_from=4, fonte=7.5)
        t.hAlign = "LEFT"
        el.append(t)
    el.append(Paragraph("Motivos já conhecidos (PDF de divergências de 14/12): vouchers que a Boa Vista manda como "
                        "crédito e o cadastro tem como débito; bandeiras 00196/00197 sem código; Visa crédito "
                        "parcelado sem código; vendas da loja 1 com NSU longo sem par no caixa. "
                        "A rotina não altera o de-para Conversões nem o cadastro de códigos.", NOTA))

    # 5. saídas pendentes
    sd = R.div.get("saidas") or []
    el.append(Paragraph("5. Lançamentos ainda não conciliados (turnos não acertados)", H))
    if sd:
        dados = [["Loja", "Dia", "Tipo", "Código", "Descrição", "Qtd", "Valor"]]
        for s in sd:
            dados.append([_loja(s["loja"]), f"{s['dia']:%d/%m/%Y}", s["tipo"], s["codmovimento"],
                          (s["descricao"] or "")[:40], s["n"], brl(s["v"])])
        t = _tab(dados, [24*2.83, 20*2.83, 14*2.83, 16*2.83, 80*2.83, 14*2.83, 26*2.83], align_from=5, fonte=7.5)
        t.hAlign = "LEFT"
        el.append(t)
        el.append(Paragraph("Dinheiro, cancelamentos, descontos, convênios, boletos e POS PIX/e-commerce não são "
                            "conciliados pela rotina: continuam com a tesouraria.", NOTA))
    else:
        el.append(Paragraph("Nenhum.", P))

    # 6. desfazer
    lotes = [l["lote"] for k in ("vinculo", "concilia") for l in R.etapas[k].linhas if l["lote"] and l["situacao"] != "FALHA"]
    el.append(Paragraph("6. Como desfazer", H))
    el.append(Paragraph(
        "Cada dia/loja gravado é um lote separado. Vínculo (lote L...): sql/desfazer_vinculo.sql. "
        "Conciliação (lote CONC_...): sql/desfazer_conciliacao.sql. Troque o nome do lote no início do arquivo "
        "e rode no PL/SQL Developer, antes do acerto do caixa. A importação do caixa não tem desfazer automático "
        "(os turnos importados ficam listados em relatorios\\historico_rotina.csv).", P))
    if lotes:
        el.append(Paragraph("Lotes desta execução: " + esc(", ".join(lotes)), PRE))

    # 7. log
    el.append(Paragraph("7. Log da execução", H))
    for linha in R.log_linhas[-150:]:
        el.append(Paragraph(esc(_limpa(linha)).replace(" ", "&nbsp;"), PRE))
    return _montar(el)
