# Gera docs/img/12_fluxograma_cliente.svg (converter p/ PNG via Playwright como em diagramas_v2.py)
from pathlib import Path
AQUI = Path(__file__).resolve().parent
exec(open(AQUI / 'diagramas_v2.py', encoding='utf-8').read().split("# ---------------------------------------------------------------- 07")[0])
d = Diag(1500, 1560, "Rotina diária automática – Cartões POS (Boa Vista) × Caixa da Tesouraria")
d.nota(40, 84, "Estancia Supermercados · Consinco ERP · Elaborado e executado por: Emerson Zanotta - EZConnectIT", 15, "#555")
X = 470; W = 560
d.b("ini", X, 120, W, 100, "**Todo dia às 06:30 (servidor)\nA rotina confere os últimos 3 dias até ontem\ne só trata o que ainda estiver pendente", "cinza")
d.b("s1", X, 270, W, 100, "**1. Caixa dos PDVs → Tesouraria\nImporta os turnos já FECHADOS no PDV\nque ainda não estão na Tesouraria", "verde")
d.b("q", X, 420, W, 100, "**O caixa do dia está completo\nem todas as lojas abertas?", "amarelo")
d.b("ag", 1080, 420, 380, 100, "**Não: AGUARDANDO CAIXA\nBoa Vista do dia fica para depois\n(avisa e tenta na próxima execução)", "vermelho", fonte=14)
d.b("s2", X, 570, W, 100, "**2. Vendas POS da Boa Vista\nBaixa o arquivo no portal View\ne importa no Consinco", "laranja")
d.b("s3", X, 720, W, 110, "**3. Liga venda × caixa\nCada venda POS é ligada ao lançamento POS do caixa\n(mesmo dia, loja e valor) e recebe o código da bandeira", "azul")
d.b("s4", X, 880, W, 100, "**4. Concilia os cartões\nCrédito, débito, ticket e carteira digital\ndos turnos ainda NÃO acertados", "azul")
d.b("s5", X, 1030, W, 110, "**5. Relatório e avisos\nPDF com senha por e-mail (sem valores no corpo)\n+ status no Discord e no Telegram", "roxo")
d.b("tes", X, 1190, W, 110, "**Tesouraria\nConfere as divergências do relatório\ne faz o acerto do operador normalmente", "verde")
d.b("div", 40, 1030, 380, 160, "**Divergências no PDF\n• venda Boa Vista sem lançamento no caixa\n• lançamento POS do caixa sem venda\n• bandeira sem código no cadastro\n(ex.: voucher que vem como crédito)", "amarelo", fonte=14)
d.b("seg", 1080, 720, 380, 160, "**Segurança\n• não mexe em turno já acertado\n• cada dia/loja é um lote com cópia\n  de segurança (pode ser desfeito)\n• não altera cadastros nem o de-para", "branco", fonte=14)
d.b("ord", 40, 420, 380, 100, "Ordem garantida: o caixa entra\nSEMPRE antes das vendas Boa Vista", "branco", fonte=14)
d.a("ini", "s1"); d.a("s1", "q"); d.a("q", "s2", "sim"); d.a("q", "ag", "não", cor="#c0392b")
d.a("s2", "s3"); d.a("s3", "s4"); d.a("s4", "s5"); d.a("s5", "tes"); d.a("s5", "div", pontilhado=True)
d.a("ord", "q", pontilhado=True); d.a("seg", "s3", pontilhado=True)
d.nota(40, 1360, "Lojas: 01 Araçá, 02 Centro, 04 Villaça (fechada aos domingos) e 06 Taboão.\n"
                 "Itens fora da rotina (continuam com a Tesouraria): dinheiro, cancelamentos, descontos, convênios, boletos, POS PIX e POS e-commerce.\n"
                 "Primeira execução real: 14/12/2026 (vendas de 13/12). Execução diária validada em 15/12/2026.", 15, "#333")
(AQUI / "img" / "12_fluxograma_cliente.svg").write_text(d.svg(), encoding="utf-8")
