import sys; sys.path.insert(0, "/tmp/docsp")
from diag_base import Diag
O = "/tmp/docsp/img/"

# 13 download
d = Diag(1560, 820, "Download no View: Sem POS e Pagamento E Ajustes (baixar_view_completo.py)")
d.b("ag", 40, 100, 330, 100, 'Agendador de Tarefas\n"BoaVista SemPOS Pagamentos"\n(separada da Rotina Diária, 09:00)', "cinza")
d.b("bat", 420, 100, 300, 100, "executar_view_servidor.bat\n--recuperar 3 (só dias faltantes)", "cinza")
d.b("py", 780, 90, 380, 120, "**baixar_view_completo.py\num único login no View\nlogout sempre no final", "azul")
d.b("view", 1210, 90, 310, 120, "**Portal View (Boa Vista)\nRecebíveis > Arquivo de\nBaixa Consinco", "laranja")
d.b("s1", 200, 320, 520, 130, "**Transações Sem POS (tipo 20)\nOp. de Cartões = TODAS\nfiltro: Período de VENDAS = 1 dia", "laranja")
d.b("s2", 840, 320, 520, 130, "**Pagamento E Ajustes (tipo 37)\nOp. de Cartões = TODAS\nfiltro: Período de PAGAMENTO = 1 dia", "laranja")
d.b("p1", 200, 540, 520, 110, "D:\\Scripts\\BoaVista\\SemPOS_Todas\\\nSEMPOS_TODAS_DDMMAAAA.TXT  (+ log\\, relatório)", "verde", fonte=14)
d.b("p2", 840, 540, 520, 110, "D:\\Scripts\\BoaVista\\PagamentosAjustes\\\nPAGAJ_DDMMAAAA.TXT  (+ log\\, relatório)", "verde", fonte=14)
d.a("ag", "bat"); d.a("bat", "py"); d.a("py", "view", "login")
d.a("py", "s1"); d.a("py", "s2"); d.a("s1", "p1", "Gerar TXT"); d.a("s2", "p2", "Gerar TXT")
d.nota(40, 720, "Relatório da pasta Sem POS detalha por operadora (GETNET, SODEXO, VEROCHEQUE, VR BENEFÍCIOS) e avisa operadora sem transação no dia.\n"
                "Conferência 01 a 15/12: TODAS = soma das operadoras baixadas uma a uma (73.960 linhas, R$ 5.770.094,13). Fim de semana não tem Pagamento.", 14)
open(O+"13_download_view.svg", "w").write(d.svg())

# 14 importação CAP00064
d = Diag(1560, 860, "Importação no Consinco: tela CAP00064 (Baixa/Conciliação de Títulos de Cartão, layout PADRÃO)")
d.b("txt", 40, 110, 300, 110, "TXT do View\nSem POS ou PAG_AJU", "laranja")
d.b("imp", 400, 100, 420, 130, "**1. Importar\nlinhas → MRLX_PDVIMPORTACAO (temporária)\nPKG_FITITULONSU.FIP_GRAVAPADRAO\nlinhas ficam com status I", "azul", fonte=14)
d.b("sal", 880, 100, 640, 130, "**2. Salvar (disquete) = FIP_EXECUTARPROCESSO\nBUSCANROEMPRESA → CONSISTE → CONCILIATITULONSU\n→ AJUSTETITULONSU → BAIXATITULONSU → COMMIT", "azul", fonte=14)
d.b("c", 120, 360, 400, 120, "**Sem POS (registro C)\nachou o título → status C\ntítulo CONCILIADO = S (fica em aberto)", "verde", fonte=14)
d.b("q", 580, 360, 400, 120, "**Pagamento (registro B)\nachou o título → status Q\ntítulo QUITADO (baixa no banco)", "verde", fonte=14)
d.b("r", 1040, 360, 480, 120, "**Não achou → status R (rejeitado)\nmotivo gravado na linha\n(ex.: toda a SODEXO)", "vermelho", fonte=14)
d.b("tab", 40, 580, 700, 130, "**Tabelas\nFI_BAIXACARTAOARQUIVO (1 linha por arquivo)\nFI_BAIXACARTAOTRANSACAO (1 linha por venda/pagamento)\nFI_TITULONSU (título do cartão, criado pelo caixa/TEF)", "cinza", fonte=14)
d.b("scr", 800, 580, 720, 130, "**Script importa_view_consinco.py (servidor)\nmesma sequência da tela · --simular / --executar\npula arquivo ou dia já importado · Pagamentos só com\n--liberar-pagamentos (ainda bloqueado)", "amarelo", fonte=14)
d.a("txt", "imp"); d.a("imp", "sal"); d.a("sal", "c"); d.a("sal", "q"); d.a("sal", "r", cor="#c0392b")
d.nota(40, 780, "Reimportar o mesmo dia é barrado pelo próprio C5 (\"NSU já conciliado\") e pelo script. Tolerância de valor: R$ 0,05.", 14)
open(O+"14_importacao_cap00064.svg", "w").write(d.svg())

# 15 SODEXO
d = Diag(1560, 780, "Por que a SODEXO é sempre rejeitada (exemplo real: loja 2, 28/11, R$ 588,05)")
d.b("v", 40, 110, 640, 230, "**Linha do arquivo View (Sem POS)\nNSU: 522210  (NSU da SODEXO, 6 dígitos)\nRede 00019 → 181 (de-para correto)\nBandeira 01707 → 10029\nData 28/11 · Valor 588,05", "laranja", fonte=16)
d.b("t", 880, 110, 640, 230, "**Título no C5 (FI_TITULONSU)\nNSU: 19009476  (NSU do TEF, 8 dígitos)\nCód. Autorização: 522210\nRede 181 · Bandeira 10029\nData 28/11 · Valor 588,05", "verde", fonte=16)
d.a("v", "t", "C5 procura por NSU:\n522210 ≠ 19009476 → R", cor="#c0392b")
d.b("ok", 300, 450, 960, 120, "**Chave que funciona: mesma loja + Cód. Autorização do título = NSU da View\n+ mesma data + mesmo valor (± 0,05) + título em aberto e não conciliado", "azul", fonte=16)
d.a("t", "ok", pontilhado=True); d.a("v", "ok", pontilhado=True)
d.nota(40, 650, "O de-para da tela Conversões está CERTO e não foi alterado. O problema é só o número usado como NSU.\n"
                "Histórico: a SODEXO nunca conciliou nos arquivos de novembro (também os importados à mão pela equipe).", 15)
open(O+"15_caso_sodexo.svg", "w").write(d.svg())

# 16 vínculo
d = Diag(1560, 900, "Plano do vínculo SODEXO (scripts V0, V1, V2, V9) = o mesmo que a tela faz em \"Vincular Transação\"")
d.b("s11", 40, 100, 340, 130, "**S11 (só leitura)\nprévia: VINCULAR / REVISAR\n430 VINCULAR R$ 41.914,78\n9 REVISAR R$ 760,77", "amarelo", fonte=14)
d.b("v0", 430, 100, 300, 130, "**V0 (1 vez)\ncria tabela de backup\nBV_BKP_SODEXO_VINC", "cinza", fonte=14)
d.b("v1a", 780, 100, 360, 130, "**V1 parte 1: vínculo\nbackup da linha\nlinha R → P (título escolhido)\nFORMAVINCULO M · EZANOTTA", "azul", fonte=14)
d.b("v1b", 1190, 100, 330, 130, "**V1 parte 2: Salvar\nFIP_EXECUTARPROCESSO\npor arquivo\n(mesmo do disquete)", "azul", fonte=14)
d.b("c", 1190, 340, 330, 120, "**Linha P → C\ntítulo CONCILIADO = S\n(confirmado no teste manual)", "verde", fonte=14)
d.b("v2", 780, 340, 360, 120, "**V2 (só leitura)\nconfere por lote e arquivo:\nstatus das linhas e títulos", "amarelo", fonte=14)
d.b("v9", 330, 340, 400, 120, "**V9 desfazer\nvolta ao estado anterior as linhas\nque ainda estejam em P", "vermelho", fonte=14)
d.b("rv", 40, 560, 640, 120, "**Não entram no script\n9 vendas com 2 títulos possíveis (conferir na tela)\n293 rejeitadas do arquivo \"..._SEM_POS (4).TXT\" (sem título aberto)", "branco", fonte=14)
d.b("tst", 740, 560, 780, 120, "**Teste feito em 16/12 (manual, pela tela)\nloja 2 · NSU 522210 · R$ 588,05 → título 19009476\nresultado: status C, título conciliado em 16/12", "verde", fonte=14)
d.a("s11", "v0"); d.a("v0", "v1a"); d.a("v1a", "v1b"); d.a("v1b", "c"); d.a("c", "v2", "conferir")
d.a("v2", "v9", "se algo der errado", cor="#c0392b", pontilhado=True)
d.nota(40, 760, "Grava no banco: FI_BAIXACARTAOTRANSACAO (vínculo), FI_TITULO (só usuário/data de alteração, como a tela) e, pelo processo nativo,\n"
                "FI_TITULONSU (CONCILIADO). Nenhum valor, vencimento, NSU ou de-para é alterado. Linha que já virou C só se desfaz pela tela.", 14)
open(O+"16_plano_vinculo.svg", "w").write(d.svg())
print("ok")
