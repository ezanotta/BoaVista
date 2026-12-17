"""
Relatório das vendas SODEXO rejeitadas que têm MAIS DE UM título possível no Consinco
(as que o vínculo automático V1 NÃO faz e precisam de conferência manual).

Só leitura no banco. Gera PDF com TODOS os dados disponíveis (venda do arquivo View + cada título
candidato), protegido pela senha EMAIL_PDF_SENHA, e manda por e-mail (corpo sem valores) para
VIEW_EMAIL_PARA (ou EMAIL_PARA), ou para --para.

Uso (pasta sem_pos, no servidor):
  ..\\.venv\\Scripts\\python.exe relatorio_sodexo_revisar.py                 (gera e envia)
  ..\\.venv\\Scripts\\python.exe relatorio_sodexo_revisar.py --sem-email     (só gera o PDF)
  --para email1,email2   destinatários deste envio
"""
import argparse
import collections
import datetime as dt
import sys
from decimal import Decimal
from pathlib import Path

PASTA = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA.parent))
from importa_pos_consinco import conectar, ler_env  # noqa: E402
import aviso_view  # noqa: E402
import notificar  # noqa: E402
from importa_view_consinco import LOJAS, achar_env  # noqa: E402
from relatorio_pdf import H, NOTA, P, _tab, brl, esc  # noqa: E402

from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4, landscape  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer  # noqa: E402

SQL = """
WITH rej AS (
  SELECT t.SEQLINHANSU, t.ARQUIVO, t.NROEMPRESA, t.NSU, t.CODAUTORIZACAO, t.DTAMOVIMENTO, t.DTAVENCIMENTO,
         t.VLRTOTAL, t.VLRTAXA1, t.BANDEIRA, t.PARCELA, t.TOTPARCELA, SUBSTR(t.MOTIVOREJEICAO, 1, 250) MOTIVO,
         t.DATAIMP, t.USUARIOIMP
    FROM FIV_LINHAARQUIVOTITNUS t
   WHERE t.STATUS = 'R' AND t.TIPOREGISTRO = 'C' AND t.REDE = '00019'
     AND NVL(t.LAYOUT, 'PADRÃO') != 'POS'
), cand AS (
  SELECT r.SEQLINHANSU, n.SEQTITULONSU, n.SEQTITULO, n.NSU NSU_T, n.CODAUTORIZACAO AUT_T, n.DTAMOVIMENTO DTA_T,
         n.VALOR, n.VLRTOTAL VLRTOTAL_T, n.REDE REDE_T, n.BANDEIRA BAND_T, n.QTDPARCELA, n.TIPO, n.ORIGEM,
         n.NROPDVOPERADORA, f.NROPARCELA, f.DTAVENCIMENTO VENC_T, f.SITUACAO, f.ABERTOQUITADO, p.NOMERAZAO
    FROM rej r
    JOIN FI_TITULONSU n ON LTRIM(n.CODAUTORIZACAO, '0') = LTRIM(r.NSU, '0')
    JOIN FI_TITULO f    ON f.SEQTITULO = n.SEQTITULO
    LEFT JOIN GE_PESSOA p ON p.SEQPESSOA = f.SEQPESSOA
   WHERE f.NROEMPRESA = r.NROEMPRESA AND f.SITUACAO != 'C' AND f.ABERTOQUITADO = 'A'
     AND NVL(n.CONCILIADO, 'N') = 'N'
)
SELECT r.*, c.*
  FROM rej r JOIN cand c ON c.SEQLINHANSU = r.SEQLINHANSU
 WHERE r.SEQLINHANSU IN (SELECT SEQLINHANSU FROM cand GROUP BY SEQLINHANSU HAVING COUNT(*) >= 2)
 ORDER BY r.ARQUIVO, r.NROEMPRESA, r.NSU, c.DTA_T, c.SEQTITULONSU"""


def d(v):
    return f"{v:%d/%m/%Y}" if v else ""


def gerar(vendas, empresa, elaborado):
    st = getSampleStyleSheet()
    el = [Paragraph(f"<b>{esc(empresa)}</b> &nbsp;·&nbsp; SODEXO rejeitadas com mais de um título possível "
                    "(conferência manual)", ParagraphStyle("t", parent=st["Title"], fontSize=14, alignment=0))]
    el.append(_tab([["Empresa", "Elaborado por", "Servidor", "Data do relatório", "Origem / destino"],
                    [Paragraph(esc(empresa), NOTA), Paragraph(esc(elaborado), NOTA), notificar.nome_servidor(),
                     f"{dt.datetime.now():%d/%m/%Y %H:%M}",
                     Paragraph("Arquivos Sem POS do Portal View (Boa Vista) importados no Consinco, tela CAP00064. "
                               "Títulos: FI_TITULONSU / FI_TITULO (em aberto e não conciliados).", NOTA)]],
                   [50*mm, 40*mm, 30*mm, 30*mm, 127*mm], align_from=9, fonte=8))
    tot = sum(Decimal(str(v["VLRTOTAL"] or 0)) for v in vendas)
    el.append(Spacer(1, 4))
    el.append(Paragraph(f"<b>{len(vendas)}</b> venda(s), total <b>R$ {brl(tot)}</b>. Para cada venda, o C5 achou "
                        "mais de um título da mesma loja com Cód. Autorização = NSU da venda. Escolha o título certo "
                        "na CAP00064 > Vincular Transação (botão <b>Vincular Transação</b>, não Atualizar) e clique "
                        "no disquete. Dica: o título certo costuma ter a mesma data de movimento e o mesmo valor.", P))
    for i, v in enumerate(vendas, 1):
        bloco = [Paragraph(f"{i}. Loja {esc(LOJAS.get(v['NROEMPRESA'], v['NROEMPRESA']))} · NSU View {esc(v['NSU'])} · "
                           f"venda {d(v['DTAMOVIMENTO'])} · R$ {brl(Decimal(str(v['VLRTOTAL'] or 0)))}", H)]
        bloco.append(_tab([["Arquivo", "Bandeira", "Parcela", "Vencimento", "Taxa", "Autorização",
                            "Importado em / por", "Motivo da rejeição"],
                           [v["ARQUIVO"], v["BANDEIRA"] or "", f"{v['PARCELA'] or ''}/{v['TOTPARCELA'] or ''}",
                            d(v["DTAVENCIMENTO"]), brl(Decimal(str(v["VLRTAXA1"] or 0))), v["CODAUTORIZACAO"] or "",
                            f"{d(v['DATAIMP'])} {v['USUARIOIMP'] or ''}", Paragraph(esc(v["MOTIVO"] or ""), NOTA)]],
                          [55*mm, 17*mm, 14*mm, 20*mm, 15*mm, 22*mm, 30*mm, 104*mm], align_from=9, fonte=7.5))
        linhas = [["Seq. título", "Seq. NSU", "NSU título (TEF)", "Autorização", "Movimento", "Valor", "Valor total",
                   "Rede", "Bandeira", "Parcela", "Vencimento", "Tipo", "PDV", "Administradora", "Bate?"]]
        for c in v["cands"]:
            ok_d = c["DTA_T"] and v["DTAMOVIMENTO"] and c["DTA_T"].date() == v["DTAMOVIMENTO"].date()
            ok_v = abs(Decimal(str(c["VLRTOTAL_T"] or c["VALOR"] or 0)) - Decimal(str(v["VLRTOTAL"] or 0))) <= Decimal("0.05")
            linhas.append([str(c["SEQTITULO"]), str(c["SEQTITULONSU"]), c["NSU_T"] or "", c["AUT_T"] or "",
                           d(c["DTA_T"]), brl(Decimal(str(c["VALOR"] or 0))), brl(Decimal(str(c["VLRTOTAL_T"] or 0))),
                           c["REDE_T"] or "", c["BAND_T"] or "", str(c["NROPARCELA"] or ""), d(c["VENC_T"]),
                           c["TIPO"] or "", str(c["NROPDVOPERADORA"] or ""),
                           Paragraph(esc((c["NOMERAZAO"] or "")[:40]), NOTA),
                           ("data+valor" if ok_d and ok_v else "data" if ok_d else "valor" if ok_v else "não")])
        bloco.append(_tab(linhas, [18*mm, 16*mm, 22*mm, 18*mm, 17*mm, 16*mm, 17*mm, 10*mm, 14*mm, 12*mm, 18*mm,
                                   10*mm, 10*mm, 50*mm, 19*mm], align_from=99, fonte=7))
        el.append(KeepTogether(bloco))

    def rodape(c, dd):
        c.saveState(); c.setFont("Helvetica", 7); c.setFillColor(colors.grey)
        c.drawString(10*mm, 6*mm, f"{empresa} · SODEXO para conferência · {elaborado}")
        c.drawRightString(287*mm, 6*mm, f"Página {dd.page}"); c.restoreState()
    import io
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=10*mm, rightMargin=10*mm, topMargin=9*mm,
                      bottomMargin=11*mm, title="SODEXO para conferência").build(el, onFirstPage=rodape,
                                                                                  onLaterPages=rodape)
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env")
    ap.add_argument("--para", help="destinatários (vírgula); padrão VIEW_EMAIL_PARA ou EMAIL_PARA")
    ap.add_argument("--sem-email", action="store_true")
    a = ap.parse_args()
    cfg = aviso_view.cfg_view(ler_env(achar_env(a.env)))
    if a.para:
        cfg["EMAIL_PARA"] = a.para
    conn = conectar(cfg)
    try:
        cur = conn.cursor()
        cur.execute(SQL)
        cols = [c[0] for c in cur.description]
        vendas = collections.OrderedDict()
        for r in cur.fetchall():
            x = dict(zip(cols, r))
            v = vendas.setdefault(x["SEQLINHANSU"], {**x, "cands": []})
            v["cands"].append(x)
    finally:
        conn.close()
    vendas = list(vendas.values())
    print(f"{len(vendas)} venda(s) SODEXO com mais de um título possível.")
    empresa = cfg.get("PDF_EMPRESA") or "Estancia Supermercados Ltda"
    elaborado = cfg.get("PDF_ELABORADO_POR") or "EZ_Bot - EZConnectIT"
    senha = cfg.get("EMAIL_PDF_SENHA") or ""
    if not senha:
        sys.exit("EMAIL_PDF_SENHA vazia no .env: o PDF não é gerado sem senha.")
    destino = PASTA.parent / "relatorios_view" / f"sodexo_conferencia_{dt.datetime.now():%Y%m%d_%H%M%S}.pdf"
    aviso_view.salvar_pdf(gerar(vendas, empresa, elaborado), destino, senha)
    if a.sem_email:
        return
    corpo = (f"SODEXO rejeitadas com mais de um título possível - conferência manual\n"
             f"Servidor: {notificar.nome_servidor()}\nData: {dt.datetime.now():%d/%m/%Y %H:%M}\n\n"
             f"{len(vendas)} venda(s) para conferir na CAP00064 > Vincular Transação.\n"
             "Todos os dados (venda e títulos possíveis) estão no PDF anexo, protegido por senha.")
    notificar.email(cfg, f"SODEXO para conferência ({len(vendas)} vendas) - {notificar.nome_servidor()}",
                    corpo, destino)


if __name__ == "__main__":
    main()
