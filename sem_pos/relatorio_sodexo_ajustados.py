"""
Relatório de TODAS as vendas SODEXO ajustadas (vinculadas ao título) pelo V1 ou pela importação automática.
Só leitura: lê BV_BKP_SODEXO_VINC (backup de cada vínculo) + situação atual no Consinco.

Gera, em relatorios_view\\:
  sodexo_ajustadas_<data>.pdf   resumo por lote/arquivo/loja + uma linha por venda (senha EMAIL_PDF_SENHA)
  sodexo_ajustadas_<data>.csv   as mesmas linhas, para abrir no Excel (separador ;)
Não envia nada.

Uso (pasta sem_pos, no servidor):
  ..\\.venv\\Scripts\\python.exe relatorio_sodexo_ajustados.py                 (todos os lotes SDX_)
  ..\\.venv\\Scripts\\python.exe relatorio_sodexo_ajustados.py --lote SDX_20261217_1058
  --sem-senha   gera o PDF sem senha (só para uso interno; e-mail sempre com senha)
"""
import argparse
import collections
import csv
import datetime as dt
import io
import sys
from decimal import Decimal
from pathlib import Path

PASTA = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA.parent))
from importa_pos_consinco import conectar, ler_env  # noqa: E402
import relatorio_pdf  # noqa: E402
import notificar  # noqa: E402
from importa_view_consinco import LOJAS, achar_env  # noqa: E402
from relatorio_pdf import H, NOTA, P, _tab, brl, esc  # noqa: E402

from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4, landscape  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer  # noqa: E402

SQL = """
SELECT b.BKP_LOTE LOTE, b.BKP_DATA DATA_AJUSTE, b.ARQUIVO, b.NROEMPRESA, b.NSU, b.VLRTOTAL,
       v.DTAMOVIMENTO DTAVENDA, v.BANDEIRA, b.STATUS_ANT, v.STATUS STATUS_ATUAL,
       a.USUVINCULO, a.DTAVINCULO,
       b.SEQTITULO_NOVO SEQTITULO, f.NROTITULO, b.SEQTITULONSU_NOVO SEQTITULONSU,
       n.NSU NSU_TITULO, n.CODAUTORIZACAO, NVL(n.VLRTOTAL, n.VALOR) VLR_TITULO, TRUNC(n.DTAMOVIMENTO) DTA_TITULO,
       NVL(n.CONCILIADO, 'N') CONCILIADO, f.ABERTOQUITADO, f.DTAVENCIMENTO
  FROM BV_BKP_SODEXO_VINC b
  LEFT JOIN FIV_LINHAARQUIVOTITNUS v   ON v.SEQLINHANSU = b.SEQLINHANSU
  LEFT JOIN FI_BAIXACARTAOTRANSACAO a  ON a.SEQLINHANSU = b.SEQLINHANSU
  LEFT JOIN FI_TITULONSU n             ON n.SEQTITULONSU = b.SEQTITULONSU_NOVO
  LEFT JOIN FI_TITULO f                ON f.SEQTITULO = b.SEQTITULO_NOVO
 WHERE b.BKP_LOTE LIKE :lote
 ORDER BY b.BKP_LOTE, b.ARQUIVO, b.NROEMPRESA, v.DTAMOVIMENTO, b.NSU"""

ST = {"C": "Conciliada", "P": "Vinculada (aguard.)", "R": "Rejeitada", "Q": "Quitada", "I": "Importada"}
COLS = ["LOTE", "DATA_AJUSTE", "ARQUIVO", "LOJA", "DTAVENDA", "NSU", "BANDEIRA", "VLRTOTAL", "STATUS_ANT",
        "STATUS_ATUAL", "USUVINCULO", "SEQTITULO", "NROTITULO", "NSU_TITULO", "CODAUTORIZACAO", "VLR_TITULO",
        "DTA_TITULO", "CONCILIADO", "ABERTOQUITADO", "DTAVENCIMENTO"]


def d(v, hora=False):
    return (f"{v:%d/%m/%Y %H:%M}" if hora else f"{v:%d/%m/%Y}") if v else ""


def D(v):
    return Decimal(str(v or 0))


def gerar(linhas, empresa, elaborado, filtro):
    st = getSampleStyleSheet()
    el = [Paragraph(f"<b>{esc(empresa)}</b> &nbsp;·&nbsp; Vendas SODEXO ajustadas (vinculadas ao título) no Consinco",
                    ParagraphStyle("t", parent=st["Title"], fontSize=14, alignment=0))]
    el.append(_tab([["Empresa", "Elaborado por", "Servidor", "Data do relatório", "Lotes", "Origem"],
                    [Paragraph(esc(empresa), NOTA), Paragraph(esc(elaborado), NOTA), notificar.nome_servidor(),
                     f"{dt.datetime.now():%d/%m/%Y %H:%M}", filtro,
                     Paragraph("Backup BV_BKP_SODEXO_VINC (gravado a cada vínculo) + situação atual no Consinco "
                               "(CAP00064: FI_BAIXACARTAOTRANSACAO, FI_TITULONSU, FI_TITULO).", NOTA)]],
                   [48*mm, 40*mm, 28*mm, 28*mm, 35*mm, 98*mm], align_from=9, fonte=8))
    el.append(Spacer(1, 4))
    tot = sum(D(x["VLRTOTAL"]) for x in linhas)
    conc = sum(1 for x in linhas if x["STATUS_ATUAL"] == "C" and x["CONCILIADO"] == "S")
    el.append(Paragraph(f"<b>{len(linhas)}</b> venda(s) ajustada(s), total <b>R$ {brl(tot)}</b>. "
                        f"Hoje <b>{conc}</b> estão conciliadas com o título marcado como conciliado. "
                        "Regra do ajuste: mesma loja, Cód. Autorização do título = NSU do View, mesma data, "
                        "valor com diferença de até R$ 0,05 e um único título em aberto.", P))

    el.append(Paragraph("1. Resumo por lote e arquivo", H))
    g = collections.OrderedDict()
    for x in linhas:
        k = (x["LOTE"], x["ARQUIVO"])
        a = g.setdefault(k, [x["DATA_AJUSTE"], 0, Decimal(0), collections.Counter()])
        a[1] += 1; a[2] += D(x["VLRTOTAL"]); a[3][x["STATUS_ATUAL"] or "?"] += 1
    rows = [["Lote", "Ajustado em", "Arquivo Sem POS", "Vendas", "Valor", "Situação atual"]]
    for (lote, arq), (quando, q, v, c) in g.items():
        rows.append([lote, d(quando, True), arq, str(q), brl(v),
                     ", ".join(f"{ST.get(s, s)} {n}" for s, n in sorted(c.items()))])
    rows.append(["TOTAL", "", "", str(len(linhas)), brl(tot), ""])
    el.append(_tab(rows, [38*mm, 28*mm, 75*mm, 16*mm, 26*mm, 94*mm], total=True, align_from=3, fonte=8))

    el.append(Paragraph("2. Resumo por loja", H))
    lj = collections.OrderedDict()
    for x in sorted(linhas, key=lambda y: y["NROEMPRESA"] or 0):
        a = lj.setdefault(x["NROEMPRESA"], [0, Decimal(0)])
        a[0] += 1; a[1] += D(x["VLRTOTAL"])
    rows = [["Loja", "Vendas", "Valor"]] + [[LOJAS.get(k, str(k)), str(q), brl(v)] for k, (q, v) in lj.items()]
    rows.append(["TOTAL", str(len(linhas)), brl(tot)])
    el.append(_tab(rows, [40*mm, 20*mm, 30*mm], total=True, align_from=1, fonte=8))

    el.append(Paragraph("3. Todas as vendas ajustadas", H))
    rows = [["Lote", "Arquivo", "Loja", "Venda", "NSU View", "Band.", "Valor", "Antes", "Agora",
             "Seq. título", "Nº título", "NSU tít. (TEF)", "Autoriz.", "Valor tít.", "Conc.", "A/Q"]]
    for x in linhas:
        rows.append([x["LOTE"], Paragraph(esc(x["ARQUIVO"] or ""), NOTA), LOJAS.get(x["NROEMPRESA"], str(x["NROEMPRESA"])),
                     d(x["DTAVENDA"]), x["NSU"] or "", x["BANDEIRA"] or "", brl(D(x["VLRTOTAL"])),
                     x["STATUS_ANT"] or "", ST.get(x["STATUS_ATUAL"], x["STATUS_ATUAL"] or ""),
                     str(x["SEQTITULO"] or ""), str(x["NROTITULO"] or ""), x["NSU_TITULO"] or "",
                     x["CODAUTORIZACAO"] or "", brl(D(x["VLR_TITULO"])), x["CONCILIADO"] or "",
                     x["ABERTOQUITADO"] or ""])
    el.append(_tab(rows, [27*mm, 50*mm, 18*mm, 15*mm, 14*mm, 10*mm, 14*mm, 9*mm, 20*mm, 15*mm, 14*mm, 18*mm,
                          14*mm, 14*mm, 9*mm, 9*mm], align_from=99, fonte=6.5))
    el.append(Paragraph("Antes = situação da linha antes do ajuste (R = rejeitada). Concil. = título marcado como "
                        "conciliado. A/Q: A = em aberto (o Sem POS só concilia; quem quita é o arquivo de "
                        "Pagamentos), Q = quitado. Desfazer: V9_desfazer.sql (só linhas em P); conciliada se "
                        "desconcilia pela tela CAP00064.", NOTA))

    def rodape(c, dd):
        c.saveState(); c.setFont("Helvetica", 7); c.setFillColor(colors.grey)
        c.drawString(10*mm, 6*mm, f"{empresa} · SODEXO ajustadas · Elaborado por: {elaborado}")
        c.drawRightString(287*mm, 6*mm, f"Página {dd.page}"); c.restoreState()
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=10*mm, rightMargin=10*mm, topMargin=9*mm,
                      bottomMargin=11*mm, title="SODEXO ajustadas").build(el, onFirstPage=rodape, onLaterPages=rodape)
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env")
    ap.add_argument("--lote", default="SDX_%", help="lote ou padrão LIKE (padrão: todos SDX_%%)")
    ap.add_argument("--sem-senha", action="store_true")
    a = ap.parse_args()
    cfg = ler_env(achar_env(a.env))
    conn = conectar(cfg)
    try:
        cur = conn.cursor()
        cur.execute(SQL, lote=a.lote)
        cols = [c[0] for c in cur.description]
        linhas = [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()
    for x in linhas:
        x["LOJA"] = LOJAS.get(x["NROEMPRESA"], str(x["NROEMPRESA"]))
    print(f"{len(linhas)} venda(s) SODEXO ajustada(s), total R$ {brl(sum(D(x['VLRTOTAL']) for x in linhas))}")
    senha = "" if a.sem_senha else (cfg.get("EMAIL_PDF_SENHA") or "")
    if not senha and not a.sem_senha:
        sys.exit("EMAIL_PDF_SENHA vazia no .env: use --sem-senha se quiser o PDF sem senha.")
    pasta = PASTA.parent / "relatorios_view"
    pasta.mkdir(exist_ok=True)
    base = pasta / f"sodexo_ajustadas_{dt.datetime.now():%Y%m%d_%H%M%S}"
    with open(base.with_suffix(".csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLS)
        for x in linhas:
            w.writerow([d(x[c], c == "DATA_AJUSTE") if isinstance(x.get(c), dt.datetime)
                        else (str(x[c]).replace(".", ",") if c in ("VLRTOTAL", "VLR_TITULO") and x[c] is not None
                              else x.get(c) if x.get(c) is not None else "") for c in COLS])
    filtro = "todos (SDX_%)" if a.lote == "SDX_%" else a.lote
    pdf = gerar(linhas, cfg.get("PDF_EMPRESA") or "Estancia Supermercados Ltda",
                cfg.get("PDF_ELABORADO_POR") or "EZ_Bot - EZConnectIT", filtro)
    relatorio_pdf.salvar(pdf, base.with_suffix(".pdf"), senha or None)
    print(f"PDF: {base.with_suffix('.pdf')}{' (com senha)' if senha else ' (SEM senha)'}")
    print(f"CSV: {base.with_suffix('.csv')}")


if __name__ == "__main__":
    main()
