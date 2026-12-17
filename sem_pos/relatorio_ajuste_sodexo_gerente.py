"""
Relatório para a gerência: ajustes SODEXO (Sem POS) feitos em 17/12/2026 no Consinco (CAP00064).
Dados fixos, todos conferidos nas consultas S9-S15 e no V2 (nenhum acesso ao banco aqui).
Uso: python relatorio_ajuste_sodexo_gerente.py [destino.pdf]
"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from relatorio_pdf import AZ, H, NOTA, P, SUB, _tab, esc  # noqa: E402

from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import CondPageBreak, Paragraph, SimpleDocTemplate, Spacer  # noqa: E402

EMPRESA = "Estancia Supermercados Ltda"
ELABORADO = "Emerson Zanotta - EZConnectIT"
SERVIDOR = "Servidor de produção 10.255.116.30 (D:\\Scripts\\BoaVista)"


def gerar(destino: Path):
    st = getSampleStyleSheet()
    T = ParagraphStyle("t", parent=st["Title"], fontSize=14, alignment=0, spaceAfter=2, textColor=AZ)
    el = [Paragraph(f"<b>{EMPRESA}</b> · Ajuste das vendas SODEXO (Sem POS) no Consinco", T)]
    el.append(_tab([["Empresa", "Elaborado e executado por", "Onde rodou", "Data do relatório", "Data dos ajustes"],
                    [Paragraph(EMPRESA, NOTA), Paragraph(ELABORADO, NOTA), Paragraph(esc(SERVIDOR), NOTA),
                     f"{dt.datetime.now():%d/%m/%Y %H:%M}", "17/12/2026"]],
                   [38*mm, 38*mm, 46*mm, 28*mm, 26*mm], align_from=9, fonte=7.5))
    el.append(Spacer(1, 6))
    p = lambda t: el.append(Paragraph(t, P))  # noqa: E731

    el.append(Paragraph("1. Resumo", H))
    el.append(_tab([["Item", "Vendas", "Valor", "Situação"],
                    ["Conciliadas hoje (arquivos de 24, 27 e 28/11)", "323", "R$ 33.177,24", "Conciliadas (C)"],
                    ["Arquivo de 26/11: já quitadas manualmente", "109", "R$ 8.819,26", "Ficam rejeitadas (sem ação)"],
                    ["Ambíguas (2 títulos possíveis)", "9", "R$ 760,77", "Conferência manual pela equipe"]],
                   [80*mm, 18*mm, 30*mm, 48*mm], align_from=1, fonte=8))
    p("Nenhuma regra de cadastro foi alterada (o de-para de Conversões não foi mexido). "
      "O ajuste repetiu, por script, exatamente o que a tela CAP00064 faz no botão \"Vincular Transação\".")

    el.append(Paragraph("2. O problema e a causa", H))
    p("Toda venda SODEXO do arquivo Sem POS da Boa Vista (View) era rejeitada na CAP00064, porque o Consinco não "
      "encontrava o título dela.")
    p("<b>Causa:</b> o View manda o NSU da própria Sodexo (6 dígitos), e o título no Consinco foi gerado com o NSU do "
      "TEF (8 dígitos). Os números nunca batem. O de-para da rede e das bandeiras está correto (rede 00019 → 181).")
    p("<b>Achado:</b> o NSU que vem do View é igual ao <b>código de autorização</b> gravado no título "
      "(FI_TITULONSU.CODAUTORIZACAO). Essa é a chave usada no ajuste.")

    el.append(Paragraph("3. Como foi feito", H))
    for t in ("Captura no SQL Monitor de um vínculo manual feito pela tela (loja 2, NSU 522210), para copiar "
              "exatamente os comandos do Consinco.",
              "Regra de vínculo: mesma loja, código de autorização = NSU do View, mesma data de venda, valor com "
              "diferença de até R$ 0,05, e <b>um único</b> título em aberto e não conciliado.",
              "Para cada venda: backup do estado anterior; os mesmos 2 UPDATEs da tela (título e linha da transação, "
              "situação P = vinculada); depois o mesmo processamento do botão Salvar (FIP_EXECUTARPROCESSO), arquivo "
              "por arquivo.",
              "Conferência (V2): situação de cada linha e do título no banco."):
        el.append(Paragraph("• " + t, P))

    el.append(Paragraph("4. Resultado por lote", H))
    el.append(_tab([["Lote", "Hora", "Arquivo(s) Sem POS", "Vendas", "Valor", "Conferência"],
                    ["SDX_20261217_1058", "10:58", "28/11", "102", "R$ 8.999,62", "102 conciliadas, 102 títulos OK"],
                    ["SDX_20261217_1102", "11:02", "24/11 (78) e 27/11 (143)", "221", "R$ 24.177,62",
                     "221 conciliadas, 221 títulos OK"],
                    ["TOTAL", "", "", "323", "R$ 33.177,24", ""]],
                   [34*mm, 12*mm, 42*mm, 16*mm, 26*mm, 46*mm], total=True, align_from=3, fonte=8))
    p("Primeiro rodou só o 28/11, como teste. Com a conferência 100% certa, rodaram os demais. Depois do processamento "
      "cada venda ficou <b>Conciliada (C)</b> e cada título marcado como conciliado. O título continua em aberto, "
      "como deve ser: o Sem POS só concilia, quem quita é o arquivo de Pagamentos.")

    el.append(Paragraph("5. Arquivo de 26/11 (vendas de 11/11): sem ajuste", H))
    p("As 109 vendas SODEXO rejeitadas desse arquivo <b>já tinham sido tratadas pela tesouraria</b>:")
    for t in ("estão em 7 títulos TICKET \"SODEXHO PASS\", cada um agrupando cerca de 13 vendas "
              "(ex.: título 3665604, R$ 789,18, 13 vendas de 11/11);",
              "os títulos foram criados/alterados pela usuária JSANTOS entre 19 e 23/11 e <b>quitados em 26/11</b> "
              "(conta C/C Santander);",
              "não há registro de baixa automática nem de arquivo de pagamento da Boa Vista ligado a eles: "
              "a quitação foi manual."):
        el.append(Paragraph("• " + t, P))
    p("O vínculo da tela só aceita título em aberto. Por isso essas vendas continuam rejeitadas, "
      "sem impacto financeiro: o recebimento já está baixado.")

    el.append(Paragraph("6. Pendências", H))
    for t in ("<b>9 vendas ambíguas (R$ 760,77):</b> cada uma tem 2 títulos possíveis. Não foram vinculadas. "
              "O relatório com todos os dados é para a equipe (Marcia) conferir e vincular pela tela.",
              "<b>Arquivo \"EEXTRATO_24112026_24112026_SEM_POS (4).TXT\":</b> 293 rejeitadas de vendas de outubro/"
              "novembro, quase todas sem título em aberto. Não foi mexido.",
              "<b>Daqui para frente:</b> as novas SODEXO continuarão rejeitando na importação pelo mesmo motivo. "
              "O mesmo script resolve, rodado depois de cada importação."):
        el.append(Paragraph("• " + t, P))

    el.append(CondPageBreak(40*mm))
    el.append(Paragraph("7. Segurança: backup e como desfazer", H))
    p("Antes de cada alteração o estado anterior da linha foi gravado na tabela <b>BV_BKP_SODEXO_VINC</b>, "
      "identificado pelo lote (SDX_20261217_1058 e SDX_20261217_1102): situação, título e motivo anteriores e o "
      "título novo.")
    p("O script de desfazer (V9) devolve o estado anterior <b>apenas</b> das linhas que ainda estão vinculadas (P). "
      "Como as 323 já foram conciliadas (C), para desfazer alguma delas é preciso desconciliar pela tela CAP00064. "
      "O backup indica exatamente qual título foi ligado a cada venda.")
    el.append(Spacer(1, 6))
    el.append(Paragraph("Fontes: consultas somente leitura S9 a S15 e conferência V2, executadas no Consinco em "
                        "17/12/2026. Scripts no repositório do projeto (sem_pos/sql_vinculo_sodexo).", NOTA))

    def rodape(c, d):
        c.saveState(); c.setFont("Helvetica", 7)
        c.drawString(15*mm, 8*mm, f"{EMPRESA} · Elaborado e executado por: {ELABORADO}")
        c.drawRightString(195*mm, 8*mm, f"Página {d.page}"); c.restoreState()

    SimpleDocTemplate(str(destino), pagesize=A4, leftMargin=15*mm, rightMargin=15*mm, topMargin=12*mm,
                      bottomMargin=14*mm, title="Ajuste SODEXO - Sem POS", author=ELABORADO
                      ).build(el, onFirstPage=rodape, onLaterPages=rodape)


if __name__ == "__main__":
    gerar(Path(sys.argv[1] if len(sys.argv) > 1 else "Relatorio_Ajuste_SODEXO_17-12-2026.pdf"))
