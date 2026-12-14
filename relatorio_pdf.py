"""
Relatório PDF detalhado das vendas POS (View/Boa Vista x Consinco).
Usado pelo boavista_diario.py (PDF com senha do e-mail) e também sozinho, para gerar um período:

  python relatorio_pdf.py --de 04/12/2026 --ate 12/12/2026
  python relatorio_pdf.py --de 04/12/2026 --ate 12/12/2026 --senha       (usa EMAIL_PDF_SENHA do .env)

Lê os relatorios\\relatorio_<dia>_<ts>_detalhe.csv (o mais recente da execução real de cada dia)
e o relatorios\\historico_importacoes.csv (nº de processamento e conferência com o Consinco).
Precisa de reportlab (e pypdf + cryptography para a senha).
"""
import argparse
import collections
import csv
import datetime as dt
import io
import re
from decimal import Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

PASTA = Path(__file__).resolve().parent
# CNPJ -> loja, confirmado no Consinco (usado quando a venda não foi achada no C5)
MAPA_CNPJ = {"00948163000109": "01 ARACA", "00948163000281": "02 CENTRO",
             "00948163000443": "04 VILLACA", "00948163000605": "06 TABOAO"}
NAO_ACHOU = "NAO ENCONTRADA NO CONSINCO"

AZ = colors.HexColor("#1f4e79"); CZ = colors.HexColor("#eef3f8")
_st = getSampleStyleSheet()
P = ParagraphStyle("p", parent=_st["Normal"], fontSize=8.5, leading=11)
H = ParagraphStyle("h", parent=_st["Heading2"], fontSize=12, spaceBefore=6, spaceAfter=4, textColor=AZ)
SUB = ParagraphStyle("sub", parent=_st["Heading3"], fontSize=9.5, spaceBefore=5, spaceAfter=2, textColor=AZ)
NOTA = ParagraphStyle("nota", parent=P, fontSize=7.5, leading=9.5, textColor=colors.HexColor("#444444"))
LJ = ParagraphStyle("lj", parent=P, fontSize=8, fontName="Helvetica-Bold", spaceBefore=3, spaceAfter=1)
PRE = ParagraphStyle("pre", parent=P, fontName="Courier", fontSize=7.5, leading=9)


def D(s):
    if isinstance(s, Decimal):
        return s
    return Decimal(str(s).replace(".", "").replace(",", ".")) if s not in (None, "") else Decimal(0)


def brl(v):
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pct(t, b):
    return f"{t / b * 100:.2f}%".replace(".", ",") if b else "–"


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _tab(data, widths, total=False, align_from=1, fonte=8):
    t = Table(data, colWidths=widths, repeatRows=1)
    s = [("FONT", (0, 0), (-1, -1), "Helvetica", fonte), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", fonte),
         ("BACKGROUND", (0, 0), (-1, 0), AZ), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
         ("ALIGN", (align_from, 0), (-1, -1), "RIGHT"), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#b8c4d0")),
         ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CZ]), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
         ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
    if total:
        s += [("FONT", (0, -1), (-1, -1), "Helvetica-Bold", fonte),
              ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#d9e2ec"))]
    t.setStyle(TableStyle(s))
    return t


def _loja(r):
    if r.get("empresa") and not str(r.get("loja", "")).startswith("CNPJ"):
        return r["loja"]
    return MAPA_CNPJ.get(r["cnpj"], f"CNPJ ...{r['cnpj'][-4:]} (não mapeado)")


def gerar(dias, texto_execucao=None, empresa="Estancia Supermercados", elaborado="Emerson Zanotta - EZConnectIT"):
    """dias: lista de dicts {dia: date, proc: str, rows: [linhas do _detalhe.csv], simulacao: bool,
                              conferencia: [(loja, qtd_arq, bruto_arq, qtd_c5, valor_c5, situacao)]}
    Retorna os bytes do PDF (sem senha)."""
    dias = sorted(dias, key=lambda d: d["dia"])
    agora = dt.datetime.now()
    for d in dias:   # venda parcelada: 1 linha por parcela com o bruto TOTAL repetido -> conta 1x
        vistos = set()
        for r in d["rows"]:
            k = (r["nsu"], r["autorizacao"], r["cnpj"])
            r["_primeira"] = k not in vistos
            vistos.add(k)
    todas = [(d["dia"], r) for d in dias for r in d["rows"]]
    el = []
    per = (f"{dias[0]['dia']:%d/%m/%Y} a {dias[-1]['dia']:%d/%m/%Y}" if dias else "-")
    el.append(Paragraph(f"<b>{esc(empresa)}</b> &nbsp;·&nbsp; Integração Boa Vista (View) x Consinco – Transações POS",
                        ParagraphStyle("t", parent=_st["Title"], fontSize=14, alignment=0, spaceAfter=2)))
    el.append(Paragraph(f"Período de vendas: <b>{per}</b> &nbsp;·&nbsp; Gerado em {agora:%d/%m/%Y %H:%M} &nbsp;·&nbsp; "
                        f"Elaborado e executado por: {esc(elaborado)}", P))
    el.append(Spacer(1, 4))
    n = 0

    if texto_execucao:
        n += 1
        el.append(Paragraph(f"{n}. Status da execução", H))
        for linha in texto_execucao.strip().splitlines():
            for e, t in (("✅", "[OK]"), ("❌", "[FALHA]"), ("⚠️", "[ATENÇÃO]"), ("⚠", "[ATENÇÃO]"), ("🔔", "")):
                linha = linha.replace(e, t)
            linha = "".join(ch for ch in linha if ord(ch) < 0x2000).strip(" ") if not linha.startswith(" ") else \
                "".join(ch for ch in linha if ord(ch) < 0x2000)
            el.append(Paragraph(esc(linha).replace(" ", "&nbsp;") or "&nbsp;", PRE))

    if not todas:
        el.append(Paragraph("Nenhuma venda processada nesta execução.", P))
        return _montar(el)

    T = [0, Decimal(0), Decimal(0), Decimal(0)]
    por_loja = collections.defaultdict(lambda: [0, Decimal(0), Decimal(0), Decimal(0)])
    por_tipo = collections.defaultdict(lambda: [0, Decimal(0)])
    matriz = collections.defaultdict(lambda: collections.defaultdict(Decimal))
    linhas_dia = []
    for d in dias:
        rows = d["rows"]
        q = sum(r["_primeira"] for r in rows)
        b = sum(D(r["bruto"]) for r in rows if r["_primeira"])
        l = sum(D(r["liquido"]) for r in rows); tx = sum(D(r["taxa"]) for r in rows)
        sts = collections.Counter(r["status_consinco"] for r in rows if r["_primeira"])
        status = ("simulação" if d.get("simulacao") else
                  ", ".join(f"{'não achada' if k == NAO_ACHOU else k}: {v}" for k, v in sts.items()) or "-")
        linhas_dia.append([f"{d['dia']:%d/%m/%Y}", d.get("proc") or ("-" if d.get("simulacao") else "já existia no C5"),
                           str(q), brl(b), brl(l), brl(tx), status])
        T[0] += q; T[1] += b; T[2] += l; T[3] += tx
        for r in rows:
            L = _loja(r); pr = r["_primeira"]; bb = D(r["bruto"]) if pr else Decimal(0)
            x = por_loja[L]; x[0] += int(pr); x[1] += bb; x[2] += D(r["liquido"]); x[3] += D(r["taxa"])
            y = por_tipo[r["tipo"]]; y[0] += int(pr); y[1] += bb
            matriz[d["dia"]][L] += bb
    ls = sorted(por_loja)

    n += 1
    el.append(Paragraph(f"{n}. Resumo por dia", H))
    el.append(_tab([["Dia", "Processamento", "Vendas", "Bruto R$", "Líquido R$", "Taxa R$", "Status no Consinco"]] + linhas_dia +
                   [["TOTAL", "", str(T[0]), brl(T[1]), brl(T[2]), brl(T[3]), ""]],
                   [24*mm, 28*mm, 18*mm, 28*mm, 28*mm, 22*mm, 60*mm], total=True, align_from=2))
    n += 1
    el.append(Paragraph(f"{n}. Resumo por loja (período)", H))
    el.append(_tab([["Loja", "Vendas", "Bruto R$", "Líquido R$", "Taxa R$", "% do bruto"]] +
                   [[L, str(por_loja[L][0]), brl(por_loja[L][1]), brl(por_loja[L][2]), brl(por_loja[L][3]),
                     pct(por_loja[L][1], T[1]).replace(",00%", ",0%")] for L in ls] +
                   [["TOTAL", str(T[0]), brl(T[1]), brl(T[2]), brl(T[3]), "100%"]],
                   [60*mm, 18*mm, 28*mm, 28*mm, 22*mm, 22*mm], total=True))
    n += 1
    el.append(Paragraph(f"{n}. Bruto por dia e loja (R$)", H))
    lin = [[f"{d['dia']:%d/%m}"] + [brl(matriz[d['dia']][L]) if matriz[d['dia']][L] else "–" for L in ls] +
           [brl(sum(matriz[d['dia']].values()))] for d in dias]
    lin.append(["TOTAL"] + [brl(por_loja[L][1]) for L in ls] + [brl(T[1])])
    larg = min(32, int(220 / max(len(ls), 1)))
    el.append(_tab([["Dia"] + [L.replace(" (não mapeado)", "*") for L in ls] + ["Total"]] + lin,
                   [18*mm] + [larg*mm] * len(ls) + [28*mm], total=True))
    n += 1
    el.append(Paragraph(f"{n}. Por tipo de cartão", H))
    el.append(_tab([["Tipo", "Vendas", "Bruto R$"]] + [[k, str(v[0]), brl(v[1])] for k, v in sorted(por_tipo.items())] +
                   [["TOTAL", str(T[0]), brl(T[1])]], [40*mm, 18*mm, 28*mm], total=True))

    # observações calculadas a partir dos dados
    n += 1
    el.append(Paragraph(f"{n}. Observações", H))
    obs = []
    parc = [(dia, r) for dia, r in todas if r["parcela"] not in ("", "1")]
    if parc:
        vendas_p = {(dia, r["nsu"], r["autorizacao"]): (r["bruto"], r["parcela"]) for dia, r in parc}
        ex = "; ".join(f"{dia:%d/%m} NSU {nsu}, R$ {b} em {p}x" for (dia, nsu, _), (b, p) in list(vendas_p.items())[:6])
        obs.append("Vendas parceladas vêm do View em uma linha por parcela, com o bruto total repetido em cada linha; aqui cada "
                   f"venda e seu bruto contam uma vez só (líquido e taxa somam as parcelas). Parceladas: {ex}"
                   + (" ..." if len(vendas_p) > 6 else "") + ".")
    sts = collections.Counter(r["status_consinco"] for _, r in todas if r["_primeira"])
    rej = sum(1 for _, r in todas if r["_primeira"] and r.get("motivo"))
    if not any(d.get("simulacao") for d in dias):
        obs.append("Status no Consinco (coluna STATUS de FI_TSNCARTAOTRANSPOS), por venda: " +
                   ", ".join(f"{k}: {v}" for k, v in sts.items()) +
                   (f". {rej} venda(s) com motivo de rejeição (ver seção de transações)." if rej else "; nenhuma com motivo de rejeição."))
    sem_loja = sorted({r["cnpj"] for _, r in todas if _loja(r).endswith("(não mapeado)")})
    if sem_loja:
        obs.append("CNPJ sem loja conhecida: " + ", ".join(sem_loja) + ". Confirme a loja no Consinco.")
    ja = [f"{d['dia']:%d/%m}" for d in dias if not d.get("proc") and not d.get("simulacao")]
    if ja:
        obs.append("Sem número de processamento novo (o dia já estava no Consinco; o script só conferiu): " + ", ".join(ja) + ".")
    div = [(d["dia"], c) for d in dias for c in (d.get("conferencia") or []) if c[5] == "DIVERGENTE"]
    conf = [c for d in dias for c in (d.get("conferencia") or [])]
    if div:
        obs.append("DIVERGÊNCIA arquivo x Consinco: " + "; ".join(
            f"{dia:%d/%m} {c[0]}: arquivo {c[1]} / R$ {brl(D(c[2]))}, C5 {c[3]} / R$ {brl(D(c[4]))}" for dia, c in div) + ".")
    elif conf and not any(d.get("simulacao") for d in dias):
        obs.append("Arquivo x Consinco: em todos os dias e lojas a quantidade e o bruto do arquivo do View são iguais aos do Consinco.")
    for o in obs:
        el.append(Paragraph("• " + esc(o), P))

    # loja x bandeira
    el.append(PageBreak())
    n += 1
    el.append(Paragraph(f"{n}. Por loja e bandeira (período)", H))
    bl = collections.defaultdict(lambda: [0, 0, Decimal(0), Decimal(0), Decimal(0)])
    for _, r in todas:
        x = bl[(_loja(r), r["produto"].strip(), r["tipo"])]
        x[0] += int(r["_primeira"]); x[1] += 1; x[2] += D(r["bruto"]) if r["_primeira"] else 0
        x[3] += D(r["liquido"]); x[4] += D(r["taxa"])
    dados = [["Loja", "Bandeira / produto", "Tipo", "Vendas", "Linhas", "Bruto R$", "Líquido R$", "Taxa R$", "Taxa %"]]
    subt = []
    for L in ls:
        for (lj, prod, tp), v in sorted(((k, v) for k, v in bl.items() if k[0] == L), key=lambda kv: -kv[1][2]):
            dados.append([lj, prod, tp.replace("CREDITO/OUTROS", "CRÉDITO/OUTROS").replace("DEBITO", "DÉBITO"),
                          str(v[0]), str(v[1]), brl(v[2]), brl(v[3]), brl(v[4]), pct(v[4], v[3] + v[4])])
        q = por_loja[L]
        subt.append(len(dados))
        dados.append([f"Subtotal {L}", "", "", str(q[0]), "", brl(q[1]), brl(q[2]), brl(q[3]), pct(q[3], q[2] + q[3])])
    dados.append(["TOTAL", "", "", str(T[0]), "", brl(T[1]), brl(T[2]), brl(T[3]), pct(T[3], T[2] + T[3])])
    t = _tab(dados, [36*mm, 48*mm, 30*mm, 16*mm, 16*mm, 26*mm, 26*mm, 20*mm, 18*mm], total=True, align_from=3)
    t.setStyle(TableStyle([x for k in subt for x in (("FONT", (0, k), (-1, k), "Helvetica-Bold", 8),
                                                     ("BACKGROUND", (0, k), (-1, k), colors.HexColor("#e4ebf2")))]))
    el.append(t)
    el.append(Paragraph("Taxa % = taxa ÷ (líquido + taxa). \"Linhas\" conta as parcelas do arquivo; \"Vendas\" conta cada venda uma vez.", NOTA))

    # débito por cartão
    deb = [(dia, r) for dia, r in todas if r["tipo"] == "DEBITO"]
    if deb:
        el.append(PageBreak())
        n += 1
        el.append(Paragraph(f"{n}. Vendas no débito por cartão", H))
        cart = collections.defaultdict(list)
        for dia, r in deb:
            cart[r["produto"].strip()].append((dia, r))
        ordem = sorted(cart, key=lambda k: -sum(D(r["bruto"]) for _, r in cart[k]))
        lj_deb = sorted({_loja(r) for _, r in deb})
        dados = [["Cartão"] + lj_deb + ["Vendas", "Bruto R$", "Líquido R$", "Taxa R$", "Taxa %"]]
        for k in ordem + [None]:
            rs = [r for _, r in (cart[k] if k else deb)]
            c = collections.Counter(_loja(r) for r in rs)
            l = sum(D(r["liquido"]) for r in rs); tx = sum(D(r["taxa"]) for r in rs)
            dados.append([k or "TOTAL DÉBITO"] + [str(c.get(L, 0) or "–") for L in lj_deb] +
                         [str(len(rs)), brl(sum(D(r["bruto"]) for r in rs)), brl(l), brl(tx), pct(tx, l + tx)])
        el.append(_tab(dados, [44*mm] + [22*mm] * len(lj_deb) + [16*mm, 24*mm, 24*mm, 18*mm, 16*mm], total=True))
        el.append(Paragraph("Colunas das lojas = quantidade de vendas no débito com aquele cartão. O arquivo do View não traz "
                            "cliente nem número do cartão; a venda é identificada por NSU e autorização.", NOTA))
        cols = ["#", "Dia", "Loja", "NSU", "Autoriz.", "Bruto R$", "Líquido R$", "Taxa R$", "Taxa %", "Crédito", "C5", "Motivo rejeição"]
        larg = [9*mm, 20*mm, 28*mm, 20*mm, 20*mm, 24*mm, 24*mm, 18*mm, 16*mm, 22*mm, 10*mm, 50*mm]
        for k in ordem:
            rs = cart[k]
            b = sum(D(r["bruto"]) for _, r in rs); l = sum(D(r["liquido"]) for _, r in rs); tx = sum(D(r["taxa"]) for _, r in rs)
            el.append(Paragraph(f"{esc(k)} · {len(rs)} vendas · bruto R$ {brl(b)} · taxa R$ {brl(tx)} ({pct(tx, l + tx)})", SUB))
            dados = [cols]
            for i, (dia, r) in enumerate(sorted(rs, key=lambda x: (x[0], _loja(x[1]), x[1]["nsu"].zfill(12))), 1):
                dados.append([str(i), f"{dia:%d/%m/%Y}", _loja(r), r["nsu"], r["autorizacao"], r["bruto"], r["liquido"], r["taxa"],
                              pct(D(r["taxa"]), D(r["liquido"]) + D(r["taxa"])), r["data_credito"] or "–",
                              _c5(r), (r.get("motivo") or "")[:34]])
            dados.append([f"Subtotal {k}", "", "", "", "", brl(b), brl(l), brl(tx), pct(tx, l + tx), "", "", ""])
            t = _tab(dados, larg, total=True, align_from=5, fonte=7)
            t.setStyle(TableStyle([("SPAN", (0, -1), (4, -1)), ("ALIGN", (0, -1), (0, -1), "LEFT"),
                                   ("ALIGN", (0, 0), (0, -2), "CENTER"), ("ALIGN", (1, 0), (4, -1), "LEFT"),
                                   ("ALIGN", (9, 0), (10, -1), "CENTER"), ("ALIGN", (11, 0), (11, -1), "LEFT")]))
            el.append(t)

    # todas as transações por dia e loja
    el.append(PageBreak())
    n += 1
    el.append(Paragraph(f"{n}. Transações detalhadas por dia e loja", H))
    el.append(Paragraph("Cada linha é uma linha do arquivo do View. Venda parcelada aparece uma vez por parcela (ex.: 2/3 = parcela 2 de 3); "
                        "o bruto da venda conta só na 1ª parcela, nas demais aparece entre parênteses. "
                        "C5 = coluna STATUS em FI_TSNCARTAOTRANSPOS.", NOTA))
    cols = ["#", "NSU", "Autoriz.", "Tipo", "Bandeira / produto", "Parc.", "Bruto R$", "Líquido R$", "Taxa R$", "Taxa %",
            "Crédito", "Prevista", "C5", "Motivo rejeição"]
    larg = [9*mm, 18*mm, 18*mm, 17*mm, 42*mm, 11*mm, 22*mm, 22*mm, 16*mm, 15*mm, 19*mm, 19*mm, 9*mm, 40*mm]
    for d in dias:
        rows = d["rows"]
        if not rows:
            el.append(Paragraph(f"Dia {d['dia']:%d/%m/%Y} · sem vendas", SUB))
            continue
        q = sum(r["_primeira"] for r in rows); b = sum(D(r["bruto"]) for r in rows if r["_primeira"])
        l = sum(D(r["liquido"]) for r in rows); tx = sum(D(r["taxa"]) for r in rows)
        pr = d.get("proc") or ("simulação" if d.get("simulacao") else "já existia no C5")
        el.append(Paragraph(f"Dia {d['dia']:%d/%m/%Y} · processamento {pr} · {q} vendas · bruto R$ {brl(b)} · "
                            f"líquido R$ {brl(l)} · taxa R$ {brl(tx)}", SUB))
        porL = collections.defaultdict(list)
        for r in rows:
            porL[_loja(r)].append(r)
        for L in sorted(porL):
            rs = porL[L]
            dados = [cols]
            for i, r in enumerate(rs, 1):
                dados.append([str(i), r["nsu"], r["autorizacao"], "Crédito" if r["tipo"].startswith("CRED") else "Débito",
                              r["produto"].strip()[:28], f"{r['plano']}/{r['parcela']}" if r["parcela"] not in ("", "1") else "à vista",
                              r["bruto"] if r["_primeira"] else f"({r['bruto']})", r["liquido"], r["taxa"],
                              pct(D(r["taxa"]), D(r["liquido"]) + D(r["taxa"])), r["data_credito"] or "–",
                              r["data_prevista"] or "–", _c5(r), (r.get("motivo") or "")[:30]])
            q = sum(r["_primeira"] for r in rs); b = sum(D(r["bruto"]) for r in rs if r["_primeira"])
            l = sum(D(r["liquido"]) for r in rs); tx = sum(D(r["taxa"]) for r in rs)
            dados.append([f"Subtotal {L}: {q} venda(s)", "", "", "", "", "", brl(b), brl(l), brl(tx), pct(tx, l + tx), "", "", "", ""])
            t = _tab(dados, larg, total=True, align_from=5, fonte=7)
            t.setStyle(TableStyle([("SPAN", (0, -1), (5, -1)), ("ALIGN", (0, -1), (0, -1), "LEFT"),
                                   ("ALIGN", (0, 0), (0, -2), "CENTER"), ("ALIGN", (10, 0), (12, -1), "CENTER"),
                                   ("ALIGN", (13, 0), (13, -1), "LEFT")]))
            el.append(Paragraph(f"{esc(L)} · CNPJ {rs[0]['cnpj']}", LJ))
            el.append(t)
    return _montar(el)


def _c5(r):
    s = r.get("status_consinco") or ""
    return "não achada" if s == NAO_ACHOU else s


def _montar(el):
    def rodape(c, d):
        c.saveState(); c.setFont("Helvetica", 7); c.setFillColor(colors.grey)
        c.drawString(10*mm, 6*mm, "Estancia Supermercados · BoaVista POS x Consinco")
        c.drawRightString(287*mm, 6*mm, f"Página {d.page}"); c.restoreState()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=10*mm, rightMargin=10*mm, topMargin=9*mm,
                            bottomMargin=11*mm, title="Relatório BoaVista POS", author="BoaVista POS")
    doc.build(el, onFirstPage=rodape, onLaterPages=rodape)
    return buf.getvalue()


def salvar(pdf_bytes, destino: Path, senha=None):
    destino = Path(destino)
    if senha:
        from pypdf import PdfReader, PdfWriter
        w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_bytes)))
        w.encrypt(user_password=senha, owner_password=None, algorithm="AES-256")
        with open(destino, "wb") as f:
            w.write(f)
    else:
        destino.write_bytes(pdf_bytes)
    return destino


def ler_csv(arq):
    with open(arq, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def dias_da_pasta(pasta_rel: Path, de: dt.date, ate: dt.date):
    """Para cada dia, o _detalhe.csv mais recente da execução real (senão o da simulação) + nº processamento do histórico."""
    escolha = {}
    for f in pasta_rel.glob("relatorio_*_detalhe.csv"):
        m = re.match(r"relatorio_(\d{8})_(\d{8}_\d{6})_detalhe\.csv$", f.name)
        if not m:
            continue
        dia = dt.datetime.strptime(m.group(1), "%Y%m%d").date()
        if not (de <= dia <= ate):
            continue
        rows = ler_csv(f)
        real = any(r["status_consinco"] != NAO_ACHOU for r in rows)
        cand = (real, m.group(2), rows)
        if dia not in escolha or cand[:2] > escolha[dia][:2]:
            escolha[dia] = cand
    proc, conf = {}, collections.defaultdict(dict)
    hist = pasta_rel / "historico_importacoes.csv"
    if hist.exists():
        for r in ler_csv(hist):
            if r.get("modo", "").startswith("EXEC"):
                k = r["dia_vendas"]
                if r.get("nro_processamento"):
                    proc[k] = r["nro_processamento"]
                sit = "OK" if (r["qtd_arquivo"] == r["qtd_banco"] and r["bruto"] == r["valor_banco"]) else "DIVERGENTE"
                conf[k][r["loja"]] = (r["loja"], r["qtd_arquivo"], r["bruto"], r["qtd_banco"], r["valor_banco"], sit)
    return [{"dia": dia, "rows": rows, "simulacao": not real, "proc": proc.get(f"{dia:%d/%m/%Y}", ""),
             "conferencia": list(conf.get(f"{dia:%d/%m/%Y}", {}).values())}
            for dia, (real, _, rows) in sorted(escolha.items())]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--de", required=True, help="DD/MM/AAAA")
    ap.add_argument("--ate", required=True, help="DD/MM/AAAA")
    ap.add_argument("--pasta", default=str(PASTA / "relatorios"))
    ap.add_argument("--saida", help="arquivo PDF (padrão: relatorios\\relatorio_periodo_<de>_<ate>.pdf)")
    ap.add_argument("--senha", action="store_true", help="protege com EMAIL_PDF_SENHA do .env")
    ap.add_argument("--env", default=None)
    a = ap.parse_args()
    de = dt.datetime.strptime(a.de, "%d/%m/%Y").date(); ate = dt.datetime.strptime(a.ate, "%d/%m/%Y").date()
    dias = dias_da_pasta(Path(a.pasta), de, ate)
    if not dias:
        raise SystemExit(f"Nenhum _detalhe.csv entre {a.de} e {a.ate} em {a.pasta}")
    senha = None
    if a.senha:
        from importa_pos_consinco import ENV_PADRAO, ler_env
        senha = ler_env(Path(a.env) if a.env else ENV_PADRAO).get("EMAIL_PDF_SENHA") or None
        if not senha:
            raise SystemExit("EMAIL_PDF_SENHA vazio no .env")
    saida = Path(a.saida) if a.saida else Path(a.pasta) / f"relatorio_periodo_{de:%Y%m%d}_{ate:%Y%m%d}.pdf"
    salvar(gerar(dias), saida, senha)
    print(f"PDF gerado: {saida} ({len(dias)} dia(s){', com senha' if senha else ''})")
