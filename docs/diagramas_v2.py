# Gera diagramas SVG no mesmo estilo da documentação v1 (caixas arredondadas, fonte Inter)
import html
EST = {
 "cinza": ("#f2f2f2", "#8a8a8a"), "azul": ("#dce8f5", "#1f4e79"), "laranja": ("#fde9d2", "#d0892c"),
 "verde": ("#e3f1df", "#3a8a3a"), "vermelho": ("#fbeded", "#c0392b"), "branco": ("#ffffff", "#9a9a9a"),
 "roxo": ("#ecebfb", "#5b5bd6"), "ciano": ("#e6f3fb", "#2a9ad6"), "amarelo": ("#fff7d6", "#c9a400"),
}
class Diag:
    def __init__(s, w, h, titulo):
        s.w, s.h, s.t = w, h, titulo; s.box = {}; s.el = []
    def b(s, id, x, y, w, h, texto, est="branco", negrito=False, fonte=15):
        s.box[id] = (x, y, w, h)
        f, c = EST[est]
        s.el.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{f}" stroke="{c}" stroke-width="2.2"/>')
        linhas = texto.split("\n"); lh = fonte * 1.32
        y0 = y + h/2 - (len(linhas)-1)*lh/2 + fonte*0.35
        for i, l in enumerate(linhas):
            bold = negrito or l.startswith("**")
            l = l.strip("*")
            s.el.append(f'<text x="{x+w/2}" y="{y0+i*lh}" text-anchor="middle" font-size="{fonte}" '
                        f'font-weight="{700 if bold else 400}" fill="#222">{html.escape(l)}</text>')
    def _borda(s, id, tx, ty):
        x, y, w, h = s.box[id]; cx, cy = x+w/2, y+h/2
        dx, dy = tx-cx, ty-cy
        if dx == 0 and dy == 0: return cx, cy
        k = min((w/2)/abs(dx) if dx else 1e9, (h/2)/abs(dy) if dy else 1e9)
        return cx+dx*k, cy+dy*k
    def a(s, de, para, rot="", cor="#444", pontilhado=False, lado=None):
        x1, y1, w1, h1 = s.box[de]; x2, y2, w2, h2 = s.box[para]
        c1 = (x1+w1/2, y1+h1/2); c2 = (x2+w2/2, y2+h2/2)
        p1 = s._borda(de, *c2); p2 = s._borda(para, *c1)
        mid = f"m{len(s.el)}"
        s.el.append(f'<line x1="{p1[0]:.1f}" y1="{p1[1]:.1f}" x2="{p2[0]:.1f}" y2="{p2[1]:.1f}" stroke="{cor}" '
                    f'stroke-width="2" marker-end="url(#seta{cor[1:]})" {"stroke-dasharray=\"6 5\"" if pontilhado else ""}/>')
        s._cores.add(cor) if hasattr(s, "_cores") else setattr(s, "_cores", {cor})
        if rot:
            mx, my = (p1[0]+p2[0])/2, (p1[1]+p2[1])/2
            for i, l in enumerate(rot.split("\n")):
                s.el.append(f'<text x="{mx}" y="{my-4+i*15}" text-anchor="middle" font-size="12.5" fill="#333" '
                            f'stroke="#fff" stroke-width="4" paint-order="stroke">{html.escape(l)}</text>')
    def nota(s, x, y, texto, fonte=13, cor="#444", anc="start"):
        for i, l in enumerate(texto.split("\n")):
            s.el.append(f'<text x="{x}" y="{y+i*fonte*1.35}" font-size="{fonte}" fill="{cor}" text-anchor="{anc}">{html.escape(l)}</text>')
    def svg(s):
        cores = getattr(s, "_cores", {"#444"})
        mk = "".join(f'<marker id="seta{c[1:]}" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto">'
                     f'<path d="M0,1 L9,5 L0,9 z" fill="{c}"/></marker>' for c in cores)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{s.w}" height="{s.h}" viewBox="0 0 {s.w} {s.h}" '
                f'font-family="Inter, DejaVu Sans, sans-serif"><defs>{mk}</defs>'
                f'<rect width="100%" height="100%" fill="#fff"/>'
                f'<text x="38" y="52" font-size="25" font-weight="700" fill="#1f4e79">{html.escape(s.t)}</text>'
                + "".join(s.el) + "</svg>")

# ---------------------------------------------------------------- 07 rotina diária
d = Diag(1560, 880, "Rotina diária D-1 (servidor 10.255.116.30) – rotina_diaria.py")
d.b("ag", 40, 95, 270, 95, 'Agendador de Tarefas\n"BoaVista Rotina Diaria"\n(06:30 – ainda NÃO ativado)', "cinza")
d.b("bat", 360, 95, 270, 95, "executar_rotina.bat\nlog: execucao_rotina.log", "cinza")
d.b("rot", 690, 85, 380, 115, "**rotina_diaria.py\n**trava rotina.lock · janela --dias 3\nsó age no que está pendente", "azul")
d.b("e1", 40, 285, 330, 120, "**1. CAIXA\nturnos FECHADOS e não importados\nFIP_TSN_IMPORTACAOFRENTES", "verde")
d.b("e2", 420, 285, 330, 120, "**2. BOA VISTA\nsó se o caixa do dia estiver completo\nView → TXT → TSN00008 (PL/SQL)", "laranja")
d.b("e3", 800, 285, 330, 120, "**3. VÍNCULO (script A)\ncódigo na venda (LPAD 5)\n+ FIP_ENCONTRAPOSTSN", "azul")
d.b("e4", 1180, 285, 340, 120, "**4. CONCILIA TODOS\nCRC/CRD/TCK/CTD\nCONCILIADO='S', ORIGEM='A'", "azul")
d.b("c5", 420, 480, 710, 110, "**Consinco / C5 (Oracle, esquema CONSINCO)\nFI_TSMOVTOOPERADOR · FI_TSMOVTOOPEDETALHE · FI_TSNCARTAOTRANSPOS\nbackup por lote: BV_BKP_POS · BV_BKP_CX · BV_BKP_CONC", "verde")
d.b("view", 40, 480, 330, 110, "Portal View (Boa Vista)\nArquivo de Baixa Consinco\nTransações POS · logout no fim", "laranja")
d.b("div", 1180, 480, 340, 110, "**5. DIVERGÊNCIAS (só leitura)\nquadro dia × loja · vendas sem vínculo\nPOS do caixa sem venda · saídas", "amarelo")
d.b("pdf", 690, 680, 380, 95, "rotina_pdf.py + relatorio_pdf.py\nPDF único com senha (AES-256)", "azul")
d.b("dc", 40, 680, 540, 95, "Discord e Telegram (notificar.py)\ntexto com valores e status de cada etapa", "roxo")
d.b("em", 1130, 680, 390, 95, "E-mail (SMTP)\ncorpo SEM valores + PDF com senha", "vermelho")
d.a("ag", "bat"); d.a("bat", "rot")
d.a("rot", "e1", "na ordem,\numa de cada vez"); d.a("rot", "e4")
d.a("e1", "e2", "depois"); d.a("e2", "e3", "depois"); d.a("e3", "e4", "depois")
d.a("e2", "view", "baixa TXT"); d.a("e1", "c5"); d.a("e2", "c5"); d.a("e3", "c5"); d.a("e4", "c5")
d.a("c5", "div", "lê"); d.a("div", "pdf"); d.a("pdf", "em", "anexo", cor="#c0392b")
d.a("pdf", "dc")
d.nota(40, 830, "Cada dia/loja gravado é um lote com COMMIT próprio: erro desfaz (ROLLBACK) só aquele dia/loja. Só mexe em turno NÃO acertado.\n"
                "A importação do caixa e a do POS usam a mesma MRLX_PDVIMPORTACAO: por isso nunca rodam em paralelo (trava + ordem fixa).", 14)
open("/tmp/docv2/img/07_rotina_diaria.svg", "w").write(d.svg())

# ---------------------------------------------------------------- 08 regra caixa antes da Boa Vista
d = Diag(1560, 760, "Regra: o caixa do dia entra ANTES da Boa Vista (situacao_caixa)")
d.b("ini", 40, 110, 300, 90, "Dia D a importar\n(ainda não está no C5)", "cinza")
d.b("q1", 400, 100, 340, 110, "Algum turno do PDV sem\nfechamento ('F') na MFL_FINANCEIRO?", "amarelo")
d.b("q2", 800, 100, 340, 110, "Algum turno FECHADO ainda não\nimportado na FI_TSMOVTOOPERADOR?", "amarelo")
d.b("q3", 1200, 100, 320, 110, "Alguma loja aberta sem caixa\nna tesouraria? (loja 4 domingo\nnão conta)", "amarelo")
d.b("ok", 1200, 330, 320, 110, "**Caixa completo\nbaixa o TXT no View\ne importa a Boa Vista", "verde")
d.b("ag", 560, 330, 420, 120, "**AGUARDANDO CAIXA\nBoa Vista do dia NÃO é importada\nmotivo por loja no PDF e nos avisos\nnova tentativa na próxima execução", "vermelho")
d.b("f", 40, 520, 460, 120, "--forcar-sem-caixa\nignora a regra (NÃO recomendado)", "branco")
d.b("s", 560, 520, 420, 120, "Na SIMULAÇÃO da rotina completa\nturno fechado pendente não bloqueia:\na etapa 1 o importaria antes", "branco")
d.b("x", 1040, 520, 480, 120, "Vale para rotina_diaria.py E para\nboavista_diario.py rodando sozinho", "azul")
d.a("ini", "q1"); d.a("q1", "q2", "não"); d.a("q2", "q3", "não"); d.a("q3", "ok", "não")
d.a("q1", "ag", "sim", cor="#c0392b"); d.a("q2", "ag", "sim", cor="#c0392b"); d.a("q3", "ag", "sim", cor="#c0392b")
open("/tmp/docv2/img/08_regra_caixa_antes.svg", "w").write(d.svg())

# ---------------------------------------------------------------- 09 modelo de dados
d = Diag(1560, 860, "Tabelas e ligações usadas (Consinco C5)")
A, B, C, Dd = 40, 450, 900, 1270
r1, r2, r3, r4 = 100, 280, 470, 660
d.b("mfl", A, r1, 330, 110, "**MFL_FINANCEIRO\nturnos do PDV (Acrux)\ntipoevento 'F' = fechado", "cinza", fonte=14)
d.b("imp", A, r2, 330, 120, "**FI_TSNMOVIMENTODETALHADOIMP\nmovimento do PDV importado\n(view FIV_TSNMOVTABIMPORTACAO)", "cinza", fonte=14)
d.b("prp", A, r3, 330, 110, "**FI_TSPARAMRETPOSCODMOV\ncódigos POS do caixa\n(12 POS débito, 13 POS crédito)", "azul", fonte=14)
d.b("fpa", A, r4, 330, 110, "**PDV_DOCTOPAGTO / MRL_FORMAPAGTOADM\nconsultadas, NÃO usadas\n(vazias / sem cód. 12/13)", "branco", fonte=14)
d.b("tes", B, r1, 360, 110, "**FI_TSMOVTOOPERADOR\ncaixa (turno) na tesouraria\nACERTADO = S/N", "verde", fonte=14)
d.b("det", B, r2, 360, 130, "**FI_TSMOVTOOPEDETALHE\nlançamentos do turno (SEQDETALHE)\nTIPO · CODMOVIMENTO · VALOR · NSU\nCONCILIADO · ORIGEM I/A · VERSAO", "verde", fonte=14)
d.b("mrlx", B, r3, 360, 110, "**MRLX_PDVIMPORTACAO\nárea de importação COMPARTILHADA\n(caixa e POS): nunca em paralelo", "vermelho", fonte=14)
d.b("bk2", B, r4, 360, 110, "**BV_BKP_CONC\nbackup do Concilia Todos\nlote CONC_L<loja>_<dia>_<hora>", "amarelo", fonte=14)
d.b("cod", C, r1, 330, 110, "**FI_TSCODMOVIMENTO\ncódigo por rede/bandeira/forma\n(CODREDETEF '00181', 5 dígitos)", "azul", fonte=14)
d.b("pos", C, r2, 330, 130, "**FI_TSNCARTAOTRANSPOS\nvenda Boa Vista (1 por venda)\nSTATUS I/P/R/G · CODMOVIMENTO\nSEQDETALHE = vínculo com o caixa", "laranja", fonte=14)
d.b("bct", C, r3, 330, 110, "**FI_BAIXACARTAOTRANSACAO\nFI_BAIXACARTAOARQUIVO\n(nº processamento / arquivo)", "laranja", fonte=14)
d.b("bk1", C, r4, 330, 110, "**BV_BKP_POS / BV_BKP_CX\nbackup do vínculo\nlote L<loja>_<dia>[_<hora>]", "amarelo", fonte=14)
d.b("parc", Dd, r1, 260, 110, "**FI_TSNCARTAOTRANSPOSPARC\nparcelas da venda", "laranja", fonte=13)
d.b("prm", Dd, r2, 260, 130, "**FI_TSPARAMRETORNOPOS\nformas CRC/CRD/TCK\nGERATITULOPROCPOS='N'", "azul", fonte=14)
d.b("dep", Dd, r3, 260, 130, "**FI_RELACIONAMENTOREDE\n/ ...BANDEIRA\nde-para 'BOA VISTA'\n(Conversões) NÃO ALTERAR", "vermelho", fonte=13)
d.a("mfl", "tes", "importação"); d.a("tes", "det", "1:N"); d.a("imp", "tes", pontilhado=True)
d.a("mrlx", "imp", pontilhado=True); d.a("mrlx", "bct", "TXT POS"); d.a("bct", "pos", "INCLUIMOVIMENTOPOS")
d.a("cod", "pos", "código"); d.a("pos", "det", "SEQDETALHE", cor="#c0392b"); d.a("pos", "parc", "1:N")
d.a("prm", "pos", "forma"); d.a("dep", "pos", "conversão", pontilhado=True); d.a("prp", "det", "OUT 12/13")
open("/tmp/docv2/img/09_tabelas.svg", "w").write(d.svg())

# ---------------------------------------------------------------- 10 script A
d = Diag(1560, 720, "Etapa 3 – Vínculo venda Boa Vista × caixa (script A)")
d.b("v1", 40, 110, 320, 120, "**Venda Boa Vista\nSTATUS I · CODMOVIMENTO nulo\nrede '181' / bandeira '1'\n(de-para sem zeros)", "laranja")
d.b("lk", 420, 110, 340, 120, "**Busca do código\nLPAD(rede,5,'0') / LPAD(bandeira,5,'0')\nforma CRC/CRD/TCK + parcelas\nem FI_TSCODMOVIMENTO", "azul")
d.b("v2", 820, 110, 320, 120, "**Venda: STATUS P\nCODMOVIMENTO, TIPO, forma\nFORMAVINCULOCODMOV='M'\nusuário 127 (EZANOTTA)", "azul")
d.b("enc", 1200, 110, 320, 120, "**FIP_ENCONTRAPOSTSN\n(nativa do C5)\ndata + loja + VALOR igual\nturno NÃO acertado", "verde")
d.b("cx1", 820, 340, 320, 120, "Caixa antes:\nOUT 12 POS DÉBITO\nCONCILIADO N · ORIGEM I", "cinza")
d.b("cx2", 1200, 340, 320, 120, "**Caixa depois:\nTIPO/CÓDIGO da venda (ex. CRC 213)\nrede/bandeira/NSU · CONCILIADO S\nORIGEM A · venda.SEQDETALHE", "verde")
d.b("sem", 420, 340, 340, 120, "Sem código no cadastro\n(00196, 00197, voucher crédito,\nVisa crédito parcelado)\n→ fica em I, vai para divergências", "vermelho")
d.b("bk", 40, 340, 320, 120, "**Antes de gravar\nbackup do dia/loja em\nBV_BKP_POS e BV_BKP_CX", "amarelo")
d.b("g9", 40, 540, 480, 95, "Desfazer: sql/desfazer_vinculo.sql (lote)\nsó antes do acerto do caixa", "branco")
d.b("ob", 600, 540, 920, 95, "Por que não a BUSCACODMOV nativa: o de-para 'BOA VISTA' tem destinos sem zeros (00009→181, 00001→1)\ne o cadastro usa '00181' / '00001'. A nativa rejeitou 33/33 vendas (05/12). O de-para NÃO é alterado.", "branco", fonte=14)
d.a("v1", "lk"); d.a("lk", "v2", "achou"); d.a("v2", "enc"); d.a("lk", "sem", "não achou", cor="#c0392b")
d.a("cx1", "cx2", "altera a linha"); d.a("enc", "cx2", "liga"); d.a("bk", "v1", pontilhado=True)
open("/tmp/docv2/img/10_script_a.svg", "w").write(d.svg())
print("ok")
