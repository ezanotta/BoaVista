"""
Relatório de configurações e parâmetros da TESOURARIA (Consinco / C5) - SOMENTE LEITURA.

O script abre uma transação READ ONLY no Oracle (qualquer gravação seria recusada
pelo próprio banco) e só faz SELECT. Gera, na pasta relatorios\\parametros_tesouraria_<ts>\\:
  - parametros_tesouraria_<ts>.pdf   relatório legível (paisagem)
  - parametros_tesouraria_<ts>.xlsx  uma aba por tabela (se o pacote openpyxl existir)
  - csv\\<TABELA>.csv                 conteúdo integral de cada tabela (separador ;)

O que entra:
  1) Tabelas de parâmetros já identificadas no projeto (retorno POS, códigos de
     movimento, de-para de rede/bandeira, PDV, forma de pagamento).
  2) Todas as tabelas/visões cujo nome tenha PARAM e comece com FI_TS / FI_TSN / FI_PARAM
     (descoberta automática no dicionário do Oracle: ALL_OBJECTS).
  3) Parâmetros gerais (MAX_PARAMETRO e similares) filtrados por grupos de
     tesouraria/financeiro, se a tabela existir e tiver coluna de grupo.
  4) Inventário das tabelas FI_TS* / FI_TSN* com nº de linhas pela estatística do Oracle.

Uso (no servidor, pasta D:\\Scripts\\BoaVista):
  .\\.venv\\Scripts\\python.exe relatorio_parametros_tesouraria.py
  .\\.venv\\Scripts\\python.exe relatorio_parametros_tesouraria.py --empresa-mae 1 --max-linhas 5000
"""
import argparse
import csv
import datetime as dt
import sys
from decimal import Decimal
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# --------------------------------------------------------------------------------------
# Tabelas conhecidas (levantadas nas validações de 13 e 14/12/2026)
# (nome, título no relatório, para que serve)
# --------------------------------------------------------------------------------------
TABELAS_CONHECIDAS = [
    ("FI_TSPARAMRETORNOPOS", "Parâmetros do retorno POS",
     "Configuração da importação/integração do arquivo POS (ex.: GERATITULOPROCPOS, "
     "TIPOIMPORTACAOARQ)."),
    ("FI_TSPARAMRETPOSCODMOV", "Códigos de movimento aceitos na conciliação POS",
     "Códigos do caixa que a conciliação automática (ENCONTRAPOSTSN) procura "
     "(ex.: 12 POS DÉBITO, 13 POS CRÉDITO)."),
    ("FI_TSCODMOVIMENTO", "Códigos de movimento da tesouraria",
     "Cadastro de códigos de movimento (tipo, rede TEF, bandeira, forma)."),
    ("FI_RELACIONAMENTOREDE", "De-para de rede (tela Conversões)",
     "Conversão do código de rede do arquivo para o código do C5."),
    ("FI_RELACIONAMENTOBANDEIRA", "De-para de bandeira (tela Conversões)",
     "Conversão do código de bandeira do arquivo para o código do C5."),
    ("FIV_TSN_SOFTPDV", "Software de PDV por loja",
     "Qual PDV cada loja usa e se o layout Acrux é padrão (LAYOUTPADRAOACRUX)."),
    ("MRL_FORMAPAGTOADM", "Formas de pagamento x código de movimento",
     "Relação forma de pagamento / empresa mãe / código de movimento."),
]

# Padrões de descoberta automática (LIKE com escape '\')
PADROES_PARAM = [r"FI\_TS%PARAM%", r"FI\_TSN%PARAM%", r"FI\_PARAM%", r"FIV\_TS%PARAM%"]
PADROES_INVENTARIO = [r"FI\_TS%", r"FI\_TSN%"]

# Tabelas de parâmetro geral do Consinco (filtradas por grupo, se existirem)
TABELAS_PARAM_GERAL = ["MAX_PARAMETRO", "MAX_PARAMETROEMPRESA"]
FILTRO_GRUPOS = ["%TESOUR%", "%TSN%", "%FINANC%", "%CAIXA%", "%POS%", "%CARTAO%", "%CONCIL%"]
COLUNAS_GRUPO = ["GRUPO", "NOMEGRUPO", "MODULO", "SISTEMA", "PARAMETRO"]


def agora():
    return dt.datetime.now()


def valor_txt(v):
    if v is None:
        return ""
    if isinstance(v, (dt.datetime, dt.date)):
        if isinstance(v, dt.datetime) and (v.hour or v.minute or v.second):
            return v.strftime("%d/%m/%Y %H:%M:%S")
        return v.strftime("%d/%m/%Y")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (float, Decimal)):
        return str(v).replace(".", ",")
    if hasattr(v, "read"):            # LOB
        try:
            return str(v.read())[:2000]
        except Exception:
            return "<LOB>"
    if isinstance(v, bytes):
        return "<binário>"
    return str(v)


# --------------------------------------------------------------------------------------
# Leitura no banco
# --------------------------------------------------------------------------------------
class Leitor:
    def __init__(self, conn, max_linhas):
        self.conn = conn
        self.max = max_linhas
        cur = conn.cursor()
        cur.execute("SET TRANSACTION READ ONLY")      # banco recusa qualquer gravação
        cur.close()

    def existe(self, nome):
        cur = self.conn.cursor()
        cur.execute("""SELECT owner, object_type FROM all_objects
                        WHERE object_name = :n
                          AND object_type IN ('TABLE','VIEW','SYNONYM')
                        ORDER BY DECODE(object_type,'SYNONYM',2,1)""", n=nome)
        r = cur.fetchone()
        cur.close()
        return r

    def descobrir(self, padroes):
        cur = self.conn.cursor()
        achados = []
        for p in padroes:
            cur.execute(r"""SELECT DISTINCT object_name FROM all_objects
                             WHERE object_name LIKE :p ESCAPE '\'
                               AND object_type IN ('TABLE','VIEW','SYNONYM')""", p=p)
            achados += [r[0] for r in cur.fetchall()]
        cur.close()
        return sorted(set(achados))

    def comentarios(self, nome):
        """Comentário da tabela e das colunas (se o dicionário tiver)."""
        cur = self.conn.cursor()
        cur.execute("""SELECT NVL((SELECT table_owner FROM all_synonyms s
                                    WHERE s.synonym_name = :n AND s.owner IN ('PUBLIC', USER)
                                      AND ROWNUM = 1),
                                  (SELECT owner FROM all_objects o
                                    WHERE o.object_name = :n AND o.object_type IN ('TABLE','VIEW')
                                      AND ROWNUM = 1)) FROM dual""", n=nome)
        dono = cur.fetchone()[0]
        tab, cols = "", {}
        if dono:
            cur.execute("""SELECT comments FROM all_tab_comments
                            WHERE owner = :o AND table_name = :n""", o=dono, n=nome)
            r = cur.fetchone()
            tab = (r[0] or "") if r else ""
            cur.execute("""SELECT column_name, comments FROM all_col_comments
                            WHERE owner = :o AND table_name = :n AND comments IS NOT NULL""",
                        o=dono, n=nome)
            cols = {c: t for c, t in cur.fetchall()}
        cur.close()
        return dono, tab, cols

    def ler(self, nome, where="", binds=None):
        cur = self.conn.cursor()
        sql = f"SELECT * FROM {nome} {where}"
        cur.execute(sql, binds or {})
        colunas = [d[0] for d in cur.description]
        linhas = cur.fetchmany(self.max + 1)
        cur.close()
        cortado = len(linhas) > self.max
        return colunas, [[valor_txt(v) for v in l] for l in linhas[: self.max]], cortado

    def colunas(self, nome):
        cur = self.conn.cursor()
        cur.execute(f"SELECT * FROM {nome} WHERE 1 = 0")
        c = [d[0] for d in cur.description]
        cur.close()
        return c

    def inventario(self, padroes):
        cur = self.conn.cursor()
        res = []
        for p in padroes:
            cur.execute(r"""SELECT o.object_name, o.object_type, o.owner,
                                   t.num_rows, t.last_analyzed,
                                   (SELECT comments FROM all_tab_comments c
                                     WHERE c.owner = o.owner AND c.table_name = o.object_name)
                              FROM all_objects o
                              LEFT JOIN all_tables t
                                     ON t.owner = o.owner AND t.table_name = o.object_name
                             WHERE o.object_name LIKE :p ESCAPE '\'
                               AND o.object_type IN ('TABLE','VIEW')""", p=p)
            res += cur.fetchall()
        cur.close()
        vistos, out = set(), []
        for r in sorted(res, key=lambda x: x[0]):
            if r[0] in vistos:
                continue
            vistos.add(r[0])
            out.append([r[0], r[1], r[2], valor_txt(r[3]), valor_txt(r[4]), r[5] or ""])
        return out


def coletar(leitor):
    secoes = []          # dicts: nome, titulo, descricao, colunas, linhas, cortado, coment...
    avisos = []

    def adiciona(nome, titulo, descricao, where="", binds=None):
        if not leitor.existe(nome):
            avisos.append(f"{nome}: não existe ou o usuário do banco não tem acesso.")
            return
        try:
            colunas, linhas, cortado = leitor.ler(nome, where, binds)
            dono, ctab, ccols = leitor.comentarios(nome)
        except Exception as e:  # noqa: BLE001
            avisos.append(f"{nome}: erro na leitura ({e}).")
            return
        secoes.append(dict(nome=nome, titulo=titulo, descricao=descricao, colunas=colunas,
                           linhas=linhas, cortado=cortado, dono=dono or "",
                           coment_tab=ctab, coment_col=ccols, filtro=where.strip()))
        print(f"  {nome}: {len(linhas)} linha(s){' (cortado)' if cortado else ''}")

    print("1) Tabelas conhecidas")
    for nome, titulo, desc in TABELAS_CONHECIDAS:
        adiciona(nome, titulo, desc)

    print("2) Descoberta automática (nomes com PARAM)")
    conhecidas = {t[0] for t in TABELAS_CONHECIDAS}
    for nome in leitor.descobrir(PADROES_PARAM):
        if nome not in conhecidas:
            adiciona(nome, nome, "Encontrada automaticamente pelo nome (contém PARAM).")

    print("3) Parâmetros gerais filtrados por grupo")
    for nome in TABELAS_PARAM_GERAL:
        if not leitor.existe(nome):
            avisos.append(f"{nome}: não existe ou sem acesso (parâmetro geral não lido).")
            continue
        cols = leitor.colunas(nome)
        alvo = [c for c in COLUNAS_GRUPO if c in cols]
        if not alvo:
            avisos.append(f"{nome}: sem coluna de grupo conhecida ({', '.join(cols[:12])}...); "
                          "não lido para não trazer o cadastro inteiro.")
            continue
        conds, binds = [], {}
        for i, f in enumerate(FILTRO_GRUPOS):
            binds[f"f{i}"] = f
            conds += [f"UPPER({c}) LIKE :f{i}" for c in alvo]
        adiciona(nome, f"{nome} (filtrado)",
                 f"Parâmetros gerais cujos campos {', '.join(alvo)} contêm "
                 f"{', '.join(x.strip('%') for x in FILTRO_GRUPOS)}.",
                 "WHERE " + " OR ".join(conds), binds)

    print("4) Inventário FI_TS* / FI_TSN*")
    inv = leitor.inventario(PADROES_INVENTARIO)
    return secoes, avisos, inv


# --------------------------------------------------------------------------------------
# Saídas
# --------------------------------------------------------------------------------------
def grava_csv(pasta, secoes, inv):
    (pasta / "csv").mkdir(parents=True, exist_ok=True)
    for s in secoes:
        with open(pasta / "csv" / f"{s['nome']}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(s["colunas"])
            w.writerows(s["linhas"])
    with open(pasta / "csv" / "_INVENTARIO_FI_TS.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["TABELA", "TIPO", "DONO", "LINHAS_ESTATISTICA", "ULTIMA_ESTATISTICA", "COMENTARIO"])
        w.writerows(inv)


def grava_xlsx(arquivo, secoes, inv, cab):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        return False
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo"
    ws.append(["Relatório de parâmetros da tesouraria (somente leitura)"])
    ws["A1"].font = Font(bold=True, size=13)
    for k, v in cab:
        ws.append([k, v])
    ws.append([])
    ws.append(["Aba", "Tabela", "Título", "Linhas", "Para que serve"])
    for i, s in enumerate(secoes, 1):
        ws.append([f"T{i:02d}", s["nome"], s["titulo"], len(s["linhas"]), s["descricao"]])
    usados = set()
    for i, s in enumerate(secoes, 1):
        nome = f"T{i:02d} {s['nome']}"[:31]
        while nome in usados:
            nome = nome[:29] + str(i)
        usados.add(nome)
        w = wb.create_sheet(nome)
        w.append(s["colunas"])
        for c in w[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F4E79")
        if s["coment_col"]:
            w.append([s["coment_col"].get(c, "") for c in s["colunas"]])
            for c in w[2]:
                c.font = Font(italic=True, color="666666")
        for l in s["linhas"]:
            w.append(l)
        w.freeze_panes = "A3" if s["coment_col"] else "A2"
        for j, col in enumerate(s["colunas"], 1):
            larg = max([len(col)] + [len(str(l[j - 1])) for l in s["linhas"][:200]])
            w.column_dimensions[get_column_letter(j)].width = min(max(larg + 2, 8), 45)
    w = wb.create_sheet("Inventario FI_TS")
    w.append(["TABELA", "TIPO", "DONO", "LINHAS (estatística)", "ÚLTIMA ESTATÍSTICA", "COMENTÁRIO"])
    for l in inv:
        w.append(l)
    wb.save(arquivo)
    return True


def grava_pdf(arquivo, secoes, avisos, inv, cab):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                    Spacer, Table, TableStyle)
    from xml.sax.saxutils import escape

    est = getSampleStyleSheet()
    AZUL = colors.HexColor("#1F4E79")
    h1 = ParagraphStyle("h1", parent=est["Heading1"], textColor=AZUL, fontSize=16, spaceAfter=6)
    h2 = ParagraphStyle("h2", parent=est["Heading2"], textColor=AZUL, fontSize=12.5, spaceBefore=4)
    txt = ParagraphStyle("t", parent=est["BodyText"], fontSize=8.5, leading=11)
    pequeno = ParagraphStyle("p", parent=txt, fontSize=6.6, leading=8, alignment=TA_LEFT)
    pequeno_b = ParagraphStyle("pb", parent=pequeno, fontName="Helvetica-Bold",
                               textColor=colors.white)
    cinza = ParagraphStyle("c", parent=txt, textColor=colors.HexColor("#555555"), fontSize=7.5)

    pagina = landscape(A4)
    util = pagina[0] - 24 * mm

    def P(t, s=pequeno):
        return Paragraph(escape(str(t)), s)

    def estilo_grade(cab_linhas=1):
        return TableStyle([
            ("BACKGROUND", (0, 0), (-1, cab_linhas - 1), AZUL),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#B0B7C3")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, cab_linhas), (-1, -1),
             [colors.white, colors.HexColor("#EEF3F8")]),
            ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ])

    def tabela_vertical(s):
        """Poucas linhas e muitas colunas: uma ficha 'campo | valor' por registro."""
        out = []
        regs = s["linhas"]
        por_bloco = 4                       # até 4 registros lado a lado
        for ini in range(0, len(regs), por_bloco):
            bloco = regs[ini: ini + por_bloco]
            cab = [P("Campo", pequeno_b)] + [P(f"Registro {ini + k + 1}", pequeno_b)
                                             for k in range(len(bloco))]
            if s["coment_col"]:
                cab.insert(1, P("Descrição (dicionário)", pequeno_b))
            dados = [cab]
            for j, col in enumerate(s["colunas"]):
                linha = [P(col)]
                if s["coment_col"]:
                    linha.append(P(s["coment_col"].get(col, "")))
                linha += [P(r[j]) for r in bloco]
                dados.append(linha)
            n_extra = 1 if s["coment_col"] else 0
            larg_campo = 45 * mm
            larg_desc = 55 * mm if n_extra else 0
            resto = (util - larg_campo - larg_desc) / max(len(bloco), 1)
            larguras = [larg_campo] + ([larg_desc] if n_extra else []) + [resto] * len(bloco)
            t = Table(dados, colWidths=larguras, repeatRows=1)
            t.setStyle(estilo_grade())
            out += [t, Spacer(1, 4)]
        return out

    def tabela_grade(s):
        """Muitas linhas: grade, quebrando as colunas em blocos que caibam na página."""
        out = []
        cols = s["colunas"]
        maxc = 11
        for ini in range(0, len(cols), maxc):
            idx = list(range(ini, min(ini + maxc, len(cols))))
            if len(cols) > maxc:
                out.append(Paragraph(f"Colunas {ini + 1} a {idx[-1] + 1} de {len(cols)}", cinza))
            dados = [[P(cols[j], pequeno_b) for j in idx]]
            for r in s["linhas"]:
                dados.append([P(r[j]) for j in idx])
            pesos = []
            for j in idx:
                m = max([len(cols[j])] + [len(r[j]) for r in s["linhas"][:300]])
                pesos.append(min(max(m, 4), 40))
            tot = sum(pesos)
            t = Table(dados, colWidths=[util * p / tot for p in pesos], repeatRows=1)
            t.setStyle(estilo_grade())
            out += [t, Spacer(1, 5)]
        return out

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(12 * mm, 7 * mm,
                          "Relatório de parâmetros da tesouraria - Consinco (somente leitura)")
        canvas.drawRightString(pagina[0] - 12 * mm, 7 * mm, f"Página {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(arquivo), pagesize=pagina, leftMargin=12 * mm,
                            rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=13 * mm,
                            title="Parâmetros da tesouraria")
    h = [Paragraph("Relatório de configurações e parâmetros da tesouraria", h1)]
    h.append(Table([[P(k, txt), P(v, txt)] for k, v in cab], colWidths=[50 * mm, 120 * mm],
                   style=[("FONTSIZE", (0, 0), (-1, -1), 8.5)], hAlign="LEFT"))
    h.append(Spacer(1, 6))
    h.append(Paragraph("Índice", h2))
    ind = [[P("#", pequeno_b), P("Tabela", pequeno_b), P("Título", pequeno_b),
            P("Linhas", pequeno_b), P("Para que serve", pequeno_b)]]
    for i, s in enumerate(secoes, 1):
        ind.append([P(i), P(s["nome"]), P(s["titulo"]),
                    P(f"{len(s['linhas'])}{'+' if s['cortado'] else ''}"), P(s["descricao"])])
    t = Table(ind, colWidths=[8 * mm, 55 * mm, 65 * mm, 15 * mm, util - 143 * mm], repeatRows=1)
    t.setStyle(estilo_grade())
    h.append(t)
    if avisos:
        h.append(Spacer(1, 6))
        h.append(Paragraph("Avisos da leitura", h2))
        for a in avisos:
            h.append(Paragraph("• " + escape(a), txt))

    for i, s in enumerate(secoes, 1):
        h.append(PageBreak())
        h.append(Paragraph(f"{i}. {escape(s['titulo'])}", h2))
        info = f"Tabela/visão: <b>{escape(s['nome'])}</b>"
        if s["dono"]:
            info += f" (esquema {escape(s['dono'])})"
        info += f" - {len(s['linhas'])} registro(s)"
        if s["cortado"]:
            info += " - <font color='#B00020'>LISTA CORTADA no limite --max-linhas; veja o CSV</font>"
        h.append(Paragraph(info, txt))
        h.append(Paragraph(escape(s["descricao"]), txt))
        if s["coment_tab"]:
            h.append(Paragraph("Comentário no banco: " + escape(s["coment_tab"]), cinza))
        if s["filtro"]:
            h.append(Paragraph("Filtro aplicado: " + escape(s["filtro"][:300]), cinza))
        h.append(Spacer(1, 4))
        if not s["linhas"]:
            h.append(Paragraph("<i>Tabela vazia.</i>", txt))
        elif len(s["linhas"]) <= 8:
            h += tabela_vertical(s)
        else:
            h += tabela_grade(s)

    h.append(PageBreak())
    h.append(Paragraph("Anexo - inventário das tabelas FI_TS* / FI_TSN*", h2))
    h.append(Paragraph("Nº de linhas segundo a última estatística do Oracle (pode estar "
                       "desatualizado; visões não têm estatística). Serve para localizar "
                       "outras tabelas de configuração.", txt))
    dados = [[P(c, pequeno_b) for c in ("Tabela", "Tipo", "Esquema", "Linhas", "Estatística",
                                         "Comentário")]]
    dados += [[P(c) for c in l] for l in inv]
    t = Table(dados, colWidths=[60 * mm, 14 * mm, 22 * mm, 20 * mm, 30 * mm, util - 146 * mm],
              repeatRows=1)
    t.setStyle(estilo_grade())
    h.append(t)
    doc.build(h, onFirstPage=rodape, onLaterPages=rodape)


# --------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env", help="caminho do .env (padrão: o mesmo do importa_pos_consinco)")
    ap.add_argument("--saida", default="relatorios", help="pasta de saída (padrão: relatorios)")
    ap.add_argument("--max-linhas", type=int, default=5000,
                    help="limite de linhas por tabela (padrão 5000)")
    args = ap.parse_args()

    from importa_pos_consinco import ENV_PADRAO, conectar, ler_env

    cfg = ler_env(Path(args.env) if args.env else ENV_PADRAO)
    conn = conectar(cfg)
    try:
        leitor = Leitor(conn, args.max_linhas)
        cur = conn.cursor()
        cur.execute("SELECT USER, SYS_CONTEXT('USERENV','DB_NAME') FROM dual")
        usuario_bd, banco = cur.fetchone()
        cur.close()
        secoes, avisos, inv = coletar(leitor)
    finally:
        try:
            conn.rollback()      # encerra a transação READ ONLY (nada foi gravado)
        finally:
            conn.close()

    ts = agora().strftime("%Y%m%d_%H%M%S")
    pasta = Path(args.saida) / f"parametros_tesouraria_{ts}"
    pasta.mkdir(parents=True, exist_ok=True)
    cab = [("Gerado em", agora().strftime("%d/%m/%Y %H:%M:%S")),
           ("Banco / usuário", f"{banco} / {usuario_bd}"),
           ("Modo", "Somente leitura (SET TRANSACTION READ ONLY; apenas SELECT)"),
           ("Tabelas no relatório", str(len(secoes))),
           ("Limite por tabela", f"{args.max_linhas} linhas (íntegra no CSV até esse limite)")]
    grava_csv(pasta, secoes, inv)
    xlsx = grava_xlsx(pasta / f"parametros_tesouraria_{ts}.xlsx", secoes, inv, cab)
    grava_pdf(pasta / f"parametros_tesouraria_{ts}.pdf", secoes, avisos, inv, cab)
    print(f"\nOK: {pasta.resolve()}")
    print(f"  PDF : parametros_tesouraria_{ts}.pdf")
    print(f"  XLSX: {'parametros_tesouraria_' + ts + '.xlsx' if xlsx else 'não gerado (instale openpyxl)'}")
    print(f"  CSV : csv\\ ({len(secoes)} tabelas + inventário)")
    for a in avisos:
        print("  aviso:", a)


if __name__ == "__main__":
    main()
