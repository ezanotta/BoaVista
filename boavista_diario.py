"""
Fluxo diário Boa Vista (View) -> Consinco, para UM dia de vendas:
  1. Entra no View, baixa o TXT "Arquivo de Baixa Consinco / Transações POS" do dia
     e SAI do site (logout) no fim, mesmo se der erro.
  2. Importa no Consinco chamando as mesmas procedures da tela TSN00008 (importa_pos_consinco.py).
  3. Gera relatório detalhado por loja (arquivo x banco), em relatorios\\.

.env (o mesmo do consinco_acesso): ORACLE_* + VIEW_USUARIO / VIEW_SENHA (preencha você mesmo).
Opcional: VIEW_VISIVEL=1 mostra o navegador.

Uso (na pasta Downloads\\BoaVista):
  pip install playwright oracledb
  python -m playwright install chromium
  python boavista_diario.py --data 03/12/2026 --simular     (baixa + relatório do arquivo, NÃO grava no Consinco)
  python boavista_diario.py --data 03/12/2026               (baixa + importa + relatório)
  python boavista_diario.py                                  (ontem)
  python boavista_diario.py --data 04/12/2026 --ate 12/12/2026   (período, um dia por vez + resumo)
  python boavista_diario.py --recuperar 7                         (agendado: dias pendentes até ontem)
  --sem-download   usa o TXT que já está na pasta
"""
import argparse
import csv
import datetime as dt
import re
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from importa_pos_consinco import ENV_PADRAO, conectar, importar, ler_env, qtd_no_consinco
import notificar
import relatorio_pdf

STATUS = []   # um item por dia processado, para o aviso no Discord/Telegram/e-mail
ARQS_REL = []  # relatórios .txt desta execução
DETALHES = []  # por dia: _detalhe.csv + processamento + conferência (PDF com senha do e-mail)

PASTA = Path(__file__).resolve().parent
# No servidor o Chromium fica dentro da pasta do projeto (vale para qualquer usuário/tarefa agendada)
if (PASTA / "ms-playwright").exists():
    import os
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(PASTA / "ms-playwright"))
PASTA_REL = PASTA / "relatorios"
URL_LOGIN = "https://viewsystem.com.br/view/pages/inicial/login-view.xhtml"
URL_BAIXA = "https://viewsystem.com.br/view/pages/integracao/baixaArquivoConsinco/baixaArquivoConsinco.xhtml"
# Ordem/nomes das empresas tirados do .env.exemplo do consinco_acesso
LOJAS = {1: "01 ARACA", 2: "02 CENTRO", 3: "03 CANGUERA", 4: "04 VILLACA", 5: "05 RH",
         6: "06 TABOAO", 100: "100 CORPORATIVA", 101: "101 CD TABOAO", 102: "102 CD VILACA",
         200: "200 HOLDING"}


def sem_token(texto):
    """Esconde o token de sessão do View (JWT na URL /ecard-ui/token/...) e qualquer outro JWT."""
    texto = re.sub(r"(/token/)[^\s?&]+", r"\1***", str(texto))
    return re.sub(r"eyJ[\w-]+\.[\w-]+\.[\w-]+", "***", texto)


def console_utf8():
    """Mantém o encoding do console (PowerShell cp1252/cp850 mostra os acentos certos; o .bat agendado usa
    PYTHONIOENCODING=utf-8 no log) e troca por '?' o que o console não tem, como emoji, em vez de quebrar."""
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(errors="replace")
        except Exception:
            pass


def log(msg, linhas_log):
    linha = f"{dt.datetime.now():%d/%m/%Y %H:%M:%S}  {sem_token(msg)}"
    print(linha, flush=True)
    linhas_log.append(linha)


def foto(page, nome):
    """Guarda um print da tela em relatorios\\ para diagnóstico (não guarda senha)."""
    try:
        PASTA_REL.mkdir(exist_ok=True)
        page.screenshot(path=str(PASTA_REL / f"view_{nome}_{dt.datetime.now():%Y%m%d_%H%M%S}.png"),
                        full_page=True)
    except Exception:
        pass


def sair_do_view(page):
    """Logout. O link 'Sair' existe nas telas do View (JSF), não na home nova (ecard-ui):
    se não estiver na página, abre a tela de baixa antes."""
    sair = page.locator("a:text-is('Sair')")
    if sair.count() == 0:
        page.goto(URL_BAIXA)
        sair.first.wait_for(state="attached", timeout=30000)
    sair.first.dispatch_event("click")
    page.wait_for_url(lambda u: "login" in u, timeout=20000)


# ---------------------------------------------------------------- download
def baixar(cfg, dia: dt.date, destino: Path, linhas_log) -> bool:
    """Retorna True se baixou o arquivo, False se o View não gerou arquivo (sem vendas)."""
    from playwright.sync_api import TimeoutError as PwTimeout, sync_playwright
    usuario, senha = cfg.get("VIEW_USUARIO", ""), cfg.get("VIEW_SENHA", "")
    if not usuario or not senha:
        sys.exit("Faltam VIEW_USUARIO / VIEW_SENHA no .env.")
    digitos = dia.strftime("%d%m%Y")
    with sync_playwright() as pw:
        nav = pw.chromium.launch(headless=cfg.get("VIEW_VISIVEL", "0") != "1")
        ctx = nav.new_context(accept_downloads=True)
        page = ctx.new_page()
        page.set_default_timeout(60000)
        logado = False
        try:
            log("View: abrindo login", linhas_log)
            page.goto(URL_LOGIN)
            page.get_by_placeholder("Informe o seu login").fill(usuario)
            page.get_by_placeholder("Informe a sua senha").fill(senha)
            page.get_by_role("button", name="Acessar").click()
            page.wait_for_url(lambda u: "login" not in u)
            logado = True
            log(f"View: página após login: {page.url}", linhas_log)
            log("View: login ok, abrindo Arquivo de Baixa Consinco", linhas_log)
            sel = page.locator("select:has(option:text-is('Transações POS'))")
            for tentativa in (1, 2, 3):
                page.goto(URL_BAIXA)
                try:
                    sel.wait_for(state="attached", timeout=45000)
                    break
                except PwTimeout:
                    foto(page, f"tela_baixa_t{tentativa}")
                    log(f"View: tela de baixa não carregou (tentativa {tentativa}); "
                        f"página atual: {page.url} | título: {page.title()!r}", linhas_log)
                    if tentativa == 3:
                        raise RuntimeError("tela Arquivo de Baixa Consinco não carregou após 3 tentativas "
                                           "(veja as imagens em relatorios)")
                    page.wait_for_timeout(10000)
            sel.select_option(label="Transações POS")
            page.wait_for_load_state("networkidle")
            datas = page.locator("input[id$='InputDate']:visible")
            # 0,1 = Período de Pagamento (apagar) ; 2,3 = Período de Vendas (o dia)
            for i, valor in ((0, ""), (1, ""), (2, digitos), (3, digitos)):
                campo = datas.nth(i)
                campo.click()
                page.keyboard.press("Control+A")
                page.keyboard.press("Delete")
                if valor:
                    campo.press_sequentially(valor, delay=50)
            page.locator("body").click(position={"x": 5, "y": 5})
            lidas = [datas.nth(i).input_value() for i in range(4)]
            if lidas[0] or lidas[1] or lidas[2] != dia.strftime("%d/%m/%Y") or lidas[3] != lidas[2]:
                raise RuntimeError(f"datas não ficaram como esperado: {lidas}")
            page.get_by_role("button", name="Pesquisar", exact=True).click()
            page.wait_for_load_state("networkidle")
            gerar = page.get_by_text("Gerar TXT", exact=True)
            try:
                gerar.wait_for(state="visible", timeout=60000)
            except PwTimeout:
                log("View: pesquisa não mostrou 'Gerar TXT' (dia sem vendas?)", linhas_log)
                return False
            with page.expect_download() as d:
                gerar.click()
            d.value.save_as(destino)
            log(f"View: baixado {destino.name}", linhas_log)
            return True
        finally:
            if logado:
                try:
                    sair_do_view(page)
                    log("View: logout ok", linhas_log)
                except Exception as e:
                    foto(page, "logout")
                    log(f"View: ATENÇÃO, logout não confirmado (página {page.url}): {str(e).splitlines()[0]}",
                        linhas_log)
            nav.close()


# ---------------------------------------------------------------- relatório
def ler_txt(arquivo: Path):
    vendas = []
    for n, linha in enumerate(arquivo.read_text(encoding="utf-8").splitlines(), start=1):
        if not linha.strip():
            continue
        c = linha.split("|")
        vendas.append({
            "linha": n, "nsu": c[1].strip(), "data_venda": c[2], "autorizacao": c[5],
            "parcela": c[6], "plano": c[7], "data_credito": c[8], "data_prevista": c[9],
            "bruto": Decimal(c[10] or "0"), "liquido": Decimal(c[11] or "0"),
            "taxa": Decimal(c[12] or "0"), "cnpj": c[15], "produto": c[16].strip(),
            "tipo": {"1": "CREDITO/OUTROS", "2": "DEBITO"}.get(c[17], c[17]),
        })
    return vendas


def ler_banco(conn, dia: dt.date):
    cur = conn.cursor()
    cur.execute("""SELECT nroempresa, nsu, vlrtotal, status, motivorejeicao, totparcela
                   FROM fi_tsncartaotranspos WHERE dtamovimento = :d""", d=dia)
    return [dict(zip(("empresa", "nsu", "valor", "status", "motivo", "parcelas"), r))
            for r in cur.fetchall()]


def brl(v):
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def relatorio(dia, arquivo, vendas, banco, info, linhas_log, modo):
    PASTA_REL.mkdir(exist_ok=True)
    agora = dt.datetime.now()
    base = PASTA_REL / f"relatorio_{dia:%Y%m%d}_{agora:%Y%m%d_%H%M%S}"

    # liga cada venda do arquivo à linha do banco pelo NSU + valor
    pend = defaultdict(list)
    for b in banco:
        pend[(str(b["nsu"]).lstrip("0"), Decimal(str(b["valor"])))].append(b)
    # venda parcelada: uma linha por parcela, com o bruto TOTAL repetido em cada linha.
    # Conta a venda e o bruto só na 1ª parcela; as demais herdam o status dela se o C5 não tiver linha própria.
    primeira = {}
    for v in vendas:
        k = (v["nsu"].lstrip("0"), v["autorizacao"], v["cnpj"])
        v["primeira"] = k not in primeira
        achou = pend.get((v["nsu"].lstrip("0"), v["bruto"]))
        b = achou.pop(0) if achou else (None if v["primeira"] else primeira[k])
        if v["primeira"]:
            primeira[k] = b
        v["empresa"] = b["empresa"] if b else None
        v["status_consinco"] = (b["status"] if b else "NAO ENCONTRADA NO CONSINCO")
        v["motivo"] = (b["motivo"] or "") if b else ""
    loja_cnpj = {}
    for v in vendas:
        if v["empresa"] is not None:
            loja_cnpj[v["cnpj"]] = v["empresa"]
    for v in vendas:
        if v["empresa"] is None:
            v["empresa"] = loja_cnpj.get(v["cnpj"])
        v["loja"] = (LOJAS.get(v["empresa"], f"empresa {v['empresa']}") if v["empresa"]
                     else relatorio_pdf.MAPA_CNPJ.get(v["cnpj"], f"CNPJ {v['cnpj']}"))

    por_loja = defaultdict(lambda: defaultdict(Decimal))
    por_loja_tipo = defaultdict(lambda: defaultdict(lambda: [0, Decimal(0)]))
    por_loja_prod = defaultdict(lambda: defaultdict(lambda: [0, Decimal(0)]))
    for v in vendas:
        L = por_loja[v["loja"]]
        bb = v["bruto"] if v["primeira"] else Decimal(0)
        L["qtd"] += int(v["primeira"]); L["bruto"] += bb; L["liquido"] += v["liquido"]; L["taxa"] += v["taxa"]
        if v["status_consinco"] == "NAO ENCONTRADA NO CONSINCO":
            L["nao_encontradas"] += 1
        if v["motivo"]:
            L["rejeitadas"] += 1
        t = por_loja_tipo[v["loja"]][v["tipo"]]; t[0] += int(v["primeira"]); t[1] += bb
        p = por_loja_prod[v["loja"]][v["produto"]]; p[0] += int(v["primeira"]); p[1] += bb

    banco_loja = defaultdict(lambda: [0, Decimal(0)])
    vistos_banco = set()
    for b in banco:
        kb = (b["empresa"], str(b["nsu"]).lstrip("0"), Decimal(str(b["valor"])))
        if kb in vistos_banco:   # mesma venda gravada por parcela: conta uma vez
            continue
        vistos_banco.add(kb)
        x = banco_loja[LOJAS.get(b["empresa"], f"empresa {b['empresa']}")]
        x[0] += 1; x[1] += Decimal(str(b["valor"]))

    R = []
    R.append("RELATÓRIO DE IMPORTAÇÃO - VENDAS POS (View/Boa Vista -> Consinco)")
    R.append("=" * 72)
    R.append(f"Dia das vendas ......: {dia:%d/%m/%Y}")
    R.append(f"Gerado em ...........: {agora:%d/%m/%Y %H:%M:%S}")
    R.append(f"Modo ................: {modo}")
    R.append(f"Arquivo .............: {arquivo.name if arquivo else '-'}")
    R.append(f"Nº processamento ....: {info.get('nro_proc') or '-'}")
    R.append(f"Linhas no arquivo ...: {len(vendas)} ({sum(v['primeira'] for v in vendas)} vendas; parcelada = 1 linha por parcela)")
    R.append(f"Transações no banco .: {len(banco)} (FI_TSNCARTAOTRANSPOS, data {dia:%d/%m/%Y})")
    R.append("")
    R.append("RESUMO POR LOJA (arquivo)")
    R.append(f"{'Loja':<16}{'Qtd':>5}{'Bruto':>14}{'Líquido':>14}{'Taxa':>10}{'Banco qtd':>11}{'Banco valor':>14}  Situação")
    tot = defaultdict(Decimal)
    resumo = []
    for loja in sorted(set(por_loja) | set(banco_loja)):
        L = por_loja.get(loja, {})
        bq, bv = banco_loja.get(loja, [0, Decimal(0)])
        ok = (L.get("qtd", 0) == bq and L.get("bruto", Decimal(0)) == bv and not L.get("rejeitadas"))
        sit = "OK" if ok else "DIVERGENTE"
        if modo.startswith("SIMULA"):
            sit = "simulação"
        resumo.append((loja, int(L.get("qtd", 0)), Decimal(L.get("bruto", 0)), bq, bv, sit))
        R.append(f"{loja:<16}{int(L.get('qtd', 0)):>5}{brl(L.get('bruto', 0)):>14}{brl(L.get('liquido', 0)):>14}"
                 f"{brl(L.get('taxa', 0)):>10}{bq:>11}{brl(bv):>14}  {sit}")
        for k in ("qtd", "bruto", "liquido", "taxa"):
            tot[k] += Decimal(L.get(k, 0))
        tot["bq"] += bq; tot["bv"] += bv
    R.append(f"{'TOTAL':<16}{int(tot['qtd']):>5}{brl(tot['bruto']):>14}{brl(tot['liquido']):>14}"
             f"{brl(tot['taxa']):>10}{int(tot['bq']):>11}{brl(tot['bv']):>14}")
    R.append("")
    for loja in sorted(por_loja):
        R.append(f"--- {loja} ---")
        for tipo, (q, v) in sorted(por_loja_tipo[loja].items()):
            R.append(f"   {tipo:<15} {q:>4} vendas  R$ {brl(v):>12}")
        for prod, (q, v) in sorted(por_loja_prod[loja].items(), key=lambda x: -x[1][1]):
            R.append(f"      {prod:<28} {q:>4}  R$ {brl(v):>12}")
    problemas = [v for v in vendas if v["status_consinco"] == "NAO ENCONTRADA NO CONSINCO" or v["motivo"]]
    R.append("")
    R.append(f"VENDAS COM PROBLEMA: {len(problemas) if not modo.startswith('SIMULA') else '-'}")
    if not modo.startswith("SIMULA"):
        for v in problemas:
            R.append(f"   NSU {v['nsu']} {v['loja']} R$ {brl(v['bruto'])}: {v['status_consinco']} {v['motivo']}")
    R.append("")
    R.append("LOG DA EXECUÇÃO")
    R.extend("   " + l for l in linhas_log)
    texto = "\n".join(R)
    base.with_suffix(".txt").write_text(texto, encoding="utf-8")
    ARQS_REL.append(base.with_suffix(".txt"))

    campos = ["linha", "loja", "empresa", "cnpj", "nsu", "autorizacao", "data_venda", "data_credito",
              "data_prevista", "tipo", "produto", "parcela", "plano", "bruto", "liquido", "taxa",
              "status_consinco", "motivo"]
    with open(base.with_name(base.name + "_detalhe.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for v in vendas:
            w.writerow({**v, **{k: brl(v[k]) for k in ("bruto", "liquido", "taxa")}})

    hist = PASTA_REL / "historico_importacoes.csv"
    novo = not hist.exists()
    with open(hist, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        if novo:
            w.writerow(["executado_em", "modo", "dia_vendas", "arquivo", "nro_processamento", "loja",
                        "qtd_arquivo", "bruto", "liquido", "taxa", "qtd_banco", "valor_banco"])
        for loja in sorted(set(por_loja) | set(banco_loja)):
            L = por_loja.get(loja, {})
            bq, bv = banco_loja.get(loja, [0, Decimal(0)])
            w.writerow([f"{agora:%d/%m/%Y %H:%M:%S}", modo, f"{dia:%d/%m/%Y}", arquivo.name if arquivo else "",
                        info.get("nro_proc") or "", loja, int(L.get("qtd", 0)), brl(L.get("bruto", 0)),
                        brl(L.get("liquido", 0)), brl(L.get("taxa", 0)), bq, brl(bv)])
    print()
    print(texto)
    print(f"\nRelatório: {base.with_suffix('.txt')}")
    DETALHES.append({"dia": dia, "csv": base.with_name(base.name + "_detalhe.csv"), "proc": str(info.get("nro_proc") or ""),
                     "simulacao": modo.startswith("SIMULA"), "conferencia": resumo})
    return resumo


# ---------------------------------------------------------------- ordem: caixa ANTES da Boa Vista
def situacao_caixa(conn, dia, cfg, ignorar_fechados_pendentes=False):
    """Lista o que falta no caixa da tesouraria para o dia, por loja. Lista vazia = caixa completo.
    Regra (14/12/2026): a Boa Vista do dia só é importada depois que o movimento do caixa de TODAS as lojas
    abertas estiver na tesouraria. Bloqueia se houver:
      - turno do PDV sem evento de fechamento (tipoevento 'F') em MFL_FINANCEIRO;
      - turno fechado no PDV e ainda não importado em FI_TSMOVTOOPERADOR;
      - loja sem nenhum caixa na tesouraria (exceto loja fechada aos domingos, BV_FECHADAS_DOMINGO)."""
    lojas = [int(x) for x in (cfg.get("BV_LOJAS") or "1,2,4,6").replace(";", ",").split(",") if x.strip()]
    fechadas = {int(x) for x in (cfg.get("BV_FECHADAS_DOMINGO") or "4").replace(";", ",").split(",") if x.strip()}
    em = ", ".join(str(l) for l in lojas)
    cur = conn.cursor()
    cur.execute(f"""
        SELECT nroempresa,
               SUM(CASE WHEN fechou = 0 THEN 1 ELSE 0 END) abertos,
               SUM(CASE WHEN fechou = 1 AND importado = 0 THEN 1 ELSE 0 END) nao_importados
          FROM (SELECT b.nroempresa, b.nrocheckout, b.seqturno, b.seqoperador,
                       MAX(CASE WHEN b.tipoevento = 'F' THEN 1 ELSE 0 END) fechou,
                       MAX(CASE WHEN EXISTS (SELECT 1 FROM fi_tsmovtooperador z
                                              WHERE z.codoperador = b.seqoperador AND z.nropdv = b.nrocheckout
                                                AND z.nroempresa = b.nroempresa AND z.dtamovimento = b.dtaabertura
                                                AND z.nroturno = b.seqturno) THEN 1 ELSE 0 END) importado
                  FROM mfl_financeiro b
                 WHERE b.dtaabertura >= :d AND b.dtaabertura < :d + 1
                   AND b.nroempresa IN ({em}) AND b.seqturno > 0 AND b.seqoperador != 0
                 GROUP BY b.nroempresa, b.nrocheckout, b.seqturno, b.seqoperador)
         GROUP BY nroempresa""", d=dia)
    pdv = {int(r[0]): (int(r[1] or 0), int(r[2] or 0)) for r in cur.fetchall()}
    cur.execute(f"""SELECT nroempresa, COUNT(*) FROM fi_tsmovtooperador
                     WHERE dtamovimento = :d AND nroempresa IN ({em}) GROUP BY nroempresa""", d=dia)
    tes = {int(r[0]): int(r[1]) for r in cur.fetchall()}
    faltas = []
    for l in lojas:
        abertos, nao_imp = pdv.get(l, (0, 0))
        nome = LOJAS.get(l, f"loja {l}")
        if abertos:
            faltas.append(f"{nome}: {abertos} turno(s) sem fechamento no PDV")
        if nao_imp and not ignorar_fechados_pendentes:
            faltas.append(f"{nome}: {nao_imp} turno(s) fechado(s) ainda não importado(s) na tesouraria")
        if not tes.get(l) and not nao_imp and not abertos and not (dia.weekday() == 6 and l in fechadas):
            faltas.append(f"{nome}: sem caixa na tesouraria")
    return faltas


# ---------------------------------------------------------------- principal
def processar_dia(dia, cfg, conn, args):
    """Processa um dia. Retorna o resumo por loja; levanta exceção em erro."""
    modo = "SIMULAÇÃO (nada gravado no Consinco)" if args.simular else "EXECUÇÃO"
    linhas_log = []
    nome = f"EEXTRATO_{dia:%d%m%Y}_{dia:%d%m%Y}_POS.TXT"
    arquivo = PASTA / nome
    log(f"Início: dia {dia:%d/%m/%Y}, modo {modo}", linhas_log)
    st = {"dia": dia, "download": "não iniciado", "c5": "não iniciado", "lojas": [], "etapa": "consulta C5"}
    try:
        ja = qtd_no_consinco(conn.cursor(), dia)
        if ja and getattr(args, "recuperar", None):
            log(f"{dia:%d/%m/%Y} já está no Consinco ({ja} transações): nada a fazer", linhas_log)
            return None
        STATUS.append(st)
        if ja:
            log(f"Consinco já tem {ja} transações em {dia:%d/%m/%Y}: NÃO vou importar de novo", linhas_log)
        elif not getattr(args, "forcar_sem_caixa", False):
            st["etapa"] = "conferência do caixa"
            # na simulação da rotina completa a etapa 1 importaria os turnos fechados antes; aqui só bloqueia o resto
            faltas = situacao_caixa(conn, dia, cfg, ignorar_fechados_pendentes=getattr(args, "caixa_antes", False))
            if faltas:
                for f in faltas:
                    log(f"Caixa incompleto: {f}", linhas_log)
                log("Boa Vista NÃO importada: o movimento do caixa tem que estar na tesouraria antes "
                    "(será tentado de novo na próxima execução; --forcar-sem-caixa ignora esta regra)", linhas_log)
                st["download"] = "não feito (AGUARDANDO CAIXA)"
                st["c5"] = "AGUARDANDO CAIXA: " + "; ".join(faltas)
                return []
            log("Caixa do dia completo na tesouraria: pode importar a Boa Vista", linhas_log)

        if not args.sem_download:
            if arquivo.exists():
                antigo = arquivo.with_name(arquivo.stem + f"_anterior_{dt.datetime.now():%Y%m%d%H%M%S}.TXT")
                arquivo.rename(antigo)
                log(f"Arquivo anterior guardado como {antigo.name}", linhas_log)
            st["etapa"] = "download View"
            if not baixar(cfg, dia, arquivo, linhas_log):
                st["download"] = "SEM VENDAS (View não gerou arquivo)"
                st["c5"] = "nada a importar"
                st["lojas"] = relatorio(dia, None, [], ler_banco(conn, dia), {}, linhas_log, modo)
                return st["lojas"]
        elif not arquivo.exists():
            raise RuntimeError(f"{nome} não está em {PASTA}")

        vendas = ler_txt(arquivo)
        log(f"Arquivo lido: {len(vendas)} linhas", linhas_log)
        nv = len({(v["nsu"], v["autorizacao"], v["cnpj"]) for v in vendas})
        st["download"] = (("OK" if not args.sem_download else "arquivo local") +
                          (f" ({nv} vendas)" if nv == len(vendas) else f" ({nv} vendas, {len(vendas)} linhas c/ parcelas)"))
        info = {}
        if ja:
            st["c5"] = f"JÁ EXISTIA ({ja} transações), não reimportado"
        else:
            st["etapa"] = "processamento C5"
            info = importar(conn, arquivo, args.simular) or {}
            if args.simular:
                st["c5"] = "SIMULAÇÃO (nada gravado)"
            else:
                st["c5"] = f"OK - processamento {info['nro_proc']}"
                log(f"Importado: processamento {info['nro_proc']}", linhas_log)
                with open(PASTA / "importados.txt", "a", encoding="utf-8") as f:
                    f.write(nome + "\n")
        st["etapa"] = "relatório"
        st["lojas"] = relatorio(dia, arquivo, vendas, ler_banco(conn, dia), info, linhas_log, modo)
        return st["lojas"]
    except Exception as e:
        msg = str(e).splitlines()[0][:200]
        if st["etapa"] == "download View":
            st["download"] = f"FALHA: {msg}"
            st["c5"] = "não executado"
        elif st["etapa"] == "processamento C5":
            st["c5"] = f"FALHA: {msg}"
        else:
            st["c5"] = f"FALHA ({st['etapa']}): {msg}"
        conn.rollback()
        log(f"ERRO: {e}", linhas_log)
        PASTA_REL.mkdir(exist_ok=True)
        arq_erro = PASTA_REL / f"erro_{dia:%Y%m%d}_{dt.datetime.now():%Y%m%d_%H%M%S}.txt"
        arq_erro.write_text("\n".join(linhas_log), encoding="utf-8")
        ARQS_REL.append(arq_erro)
        raise


def resumo_periodo(de, ate, resultados, erro):
    R = [f"RESUMO DO PERÍODO {de:%d/%m/%Y} a {ate:%d/%m/%Y}", "=" * 72,
         f"Gerado em: {dt.datetime.now():%d/%m/%Y %H:%M:%S}", "",
         f"{'Dia':<12}{'Loja':<16}{'Qtd':>5}{'Bruto':>14}{'Banco qtd':>11}{'Banco valor':>14}  Situação"]
    tot = defaultdict(Decimal)
    por_loja = defaultdict(lambda: [0, Decimal(0), 0, Decimal(0)])
    for dia, linhas in resultados:
        if not linhas:
            R.append(f"{dia:%d/%m/%Y}  (sem vendas no View)")
        for loja, q, b, bq, bv, sit in linhas:
            R.append(f"{dia:%d/%m/%Y}  {loja:<16}{q:>5}{brl(b):>14}{bq:>11}{brl(bv):>14}  {sit}")
            x = por_loja[loja]; x[0] += q; x[1] += b; x[2] += bq; x[3] += bv
    R += ["", "TOTAL POR LOJA NO PERÍODO",
          f"{'Loja':<16}{'Qtd':>5}{'Bruto':>14}{'Banco qtd':>11}{'Banco valor':>14}"]
    for loja, (q, b, bq, bv) in sorted(por_loja.items()):
        R.append(f"{loja:<16}{q:>5}{brl(b):>14}{bq:>11}{brl(bv):>14}")
        tot["q"] += q; tot["b"] += b; tot["bq"] += bq; tot["bv"] += bv
    R.append(f"{'TOTAL':<16}{int(tot['q']):>5}{brl(tot['b']):>14}{int(tot['bq']):>11}{brl(tot['bv']):>14}")
    if erro:
        R += ["", f"PAROU COM ERRO: {erro}"]
    PASTA_REL.mkdir(exist_ok=True)
    arq = PASTA_REL / f"resumo_periodo_{de:%Y%m%d}_{ate:%Y%m%d}_{dt.datetime.now():%Y%m%d_%H%M%S}.txt"
    arq.write_text("\n".join(R), encoding="utf-8")
    print("\n" + "\n".join(R) + f"\n\nResumo do período: {arq}")


def testar(env: Path) -> int:
    print(f".env usado: {env}")
    cfg = ler_env(env)
    falhas = 0
    try:
        conn = conectar(cfg)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM fi_tsncartaotranspos WHERE ROWNUM <= 1")
        cur.fetchone()
        conn.close()
        print("OK    Oracle: conectou e leu FI_TSNCARTAOTRANSPOS")
    except BaseException as e:
        falhas += 1
        print(f"FALHA Oracle: {e}")
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            nav = pw.chromium.launch(headless=cfg.get("VIEW_VISIVEL", "0") != "1")
            page = nav.new_page()
            page.set_default_timeout(60000)
            page.goto(URL_LOGIN)
            page.get_by_placeholder("Informe o seu login").fill(cfg.get("VIEW_USUARIO", ""))
            page.get_by_placeholder("Informe a sua senha").fill(cfg.get("VIEW_SENHA", ""))
            page.get_by_role("button", name="Acessar").click()
            page.wait_for_url(lambda u: "login" not in u)
            sair_do_view(page)
            nav.close()
        print("OK    View: login e logout")
    except BaseException as e:
        falhas += 1
        print(f"FALHA View: {e}")
    return 1 if falhas else 0


def montar_aviso(de, ate, erro, simular, recuperar, com_valores=True):
    falhou = bool(erro) or any("FALHA" in s["download"] or "FALHA" in s["c5"] for s in STATUS)
    divergente = (any(l[5] == "DIVERGENTE" for s in STATUS for l in s["lojas"])
                  or any("AGUARDANDO CAIXA" in s["c5"] for s in STATUS))
    if falhou:
        titulo = "❌ BoaVista POS: FALHA"
    elif divergente:
        titulo = "⚠️ BoaVista POS: concluído com DIVERGÊNCIA"
    elif not STATUS:
        titulo = "✅ BoaVista POS: nada pendente"
    else:
        titulo = "✅ BoaVista POS: OK"
    L = [titulo, f"Servidor: {notificar.nome_servidor()}",
         f"Execução: {dt.datetime.now():%d/%m/%Y %H:%M}" + (" (SIMULAÇÃO)" if simular else ""),
         f"Período: {de:%d/%m/%Y} a {ate:%d/%m/%Y}"]
    if not STATUS and not erro:
        L.append(f"Todos os dias até {ate:%d/%m/%Y} já estavam no C5." if recuperar else "Nenhum dia processado.")
    for s in STATUS:
        L += ["", f"Dia {s['dia']:%d/%m/%Y}",
              f"  Download View : {s['download']}",
              f"  Processam. C5 : {s['c5']}"]
        for loja, q, b, bq, bv, sit in s["lojas"]:
            if com_valores:
                L.append(f"  {loja:<14} {q:>3} vd  R$ {brl(b):>10}  C5: {bq:>3} / R$ {brl(bv):>10}  {sit}")
            else:
                L.append(f"  {loja:<14} {q:>3} vd  C5: {bq:>3}  {sit}")
    if erro:
        L += ["", f"Parou em {erro.splitlines()[0][:300]}", "Os dias seguintes serão tentados na próxima execução."]
    L += ["", f"Relatórios: {PASTA_REL}"]
    return "\n".join(L)


def gerar_pdf_protegido(cfg, texto_resumo, senha):
    """PDF detalhado (relatorio_pdf.py: resumo por dia/loja, bandeiras, débito por cartão e todas as transações)
    dos dias processados nesta execução, protegido com senha AES-256."""
    dias = []
    for d in DETALHES:
        try:
            rows = relatorio_pdf.ler_csv(d["csv"])
        except Exception as e:
            print(f"Aviso: não li {d['csv'].name} ({type(e).__name__})", flush=True)
            rows = []
        dias.append({**d, "rows": rows})
    pdf = relatorio_pdf.gerar(dias, texto_execucao=texto_resumo,
                              empresa=cfg.get("PDF_EMPRESA") or "Estancia Supermercados",
                              elaborado=cfg.get("PDF_ELABORADO_POR") or "Emerson Zanotta - EZConnectIT")
    PASTA_REL.mkdir(exist_ok=True)
    destino = PASTA_REL / f"boavista_{dt.datetime.now():%Y%m%d_%H%M%S}.pdf"
    relatorio_pdf.salvar(pdf, destino, senha)
    print(f"PDF protegido por senha: {destino}", flush=True)
    return destino


def enviar_avisos(cfg, de, ate, erro, args):
    completo = montar_aviso(de, ate, erro, args.simular, args.recuperar)
    sem_valores = montar_aviso(de, ate, erro, args.simular, args.recuperar, com_valores=False)
    pdf = None
    senha = cfg.get("EMAIL_PDF_SENHA") or ""
    if not senha:
        print("EMAIL_PDF_SENHA vazio no .env: o e-mail vai sem o PDF (e sem valores).", flush=True)
    else:
        try:
            pdf = gerar_pdf_protegido(cfg, completo, senha)
        except Exception as e:
            print(f"PDF com senha não gerado ({type(e).__name__}: {str(e)[:200]}); o e-mail vai sem ele.", flush=True)
    sem_valores += ("\n\nO relatório completo, com os valores, está no PDF anexo, protegido por senha."
                    if pdf else "\n\nRelatório com valores NÃO anexado (EMAIL_PDF_SENHA vazia ou falha ao gerar o PDF).")
    notificar.avisar(cfg, completo, sem_valores, anexo=pdf)


def main():
    console_utf8()
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", help="DD/MM/AAAA (padrão: ontem)")
    ap.add_argument("--ate", help="DD/MM/AAAA: processa de --data até esta data, um dia por vez")
    ap.add_argument("--recuperar", type=int, metavar="N",
                    help="modo agendado: olha os últimos N dias até ontem e só processa os que "
                         "ainda não estão no Consinco (recupera dias que falharam)")
    ap.add_argument("--env", default=str(ENV_PADRAO))
    ap.add_argument("--simular", action="store_true", help="não grava no Consinco")
    ap.add_argument("--sem-download", action="store_true")
    ap.add_argument("--forcar-sem-caixa", action="store_true",
                    help="importa a Boa Vista mesmo com o caixa do dia incompleto na tesouraria (NÃO recomendado)")
    ap.add_argument("--sem-aviso", action="store_true", help="não envia Discord/Telegram/e-mail")
    ap.add_argument("--testar-aviso", action="store_true", help="só envia uma mensagem de teste")
    ap.add_argument("--testar", action="store_true",
                    help="só testa: conexão Oracle + login/logout no View (não baixa nem grava)")
    args = ap.parse_args()
    if args.testar:
        sys.exit(testar(Path(args.env)))
    if args.testar_aviso:
        cfg = ler_env(Path(args.env))
        txt = (f"🔔 Teste de aviso BoaVista POS\nServidor: {notificar.nome_servidor()}\n"
               f"{dt.datetime.now():%d/%m/%Y %H:%M}")
        pdf = None
        if cfg.get("EMAIL_PDF_SENHA"):
            try:
                pdf = gerar_pdf_protegido(cfg, txt + "\n\nPDF de teste: se abriu com a senha, está funcionando.",
                                          cfg["EMAIL_PDF_SENHA"])
            except Exception as e:
                print(f"PDF com senha não gerado ({type(e).__name__}: {str(e)[:200]})", flush=True)
        else:
            print("EMAIL_PDF_SENHA vazio no .env: teste sem PDF.", flush=True)
        notificar.avisar(cfg, txt, txt + ("\n\nPDF de teste anexo, protegido por senha." if pdf else ""), anexo=pdf)
        return

    de = (dt.datetime.strptime(args.data, "%d/%m/%Y").date() if args.data
          else dt.date.today() - dt.timedelta(days=1))
    ate = dt.datetime.strptime(args.ate, "%d/%m/%Y").date() if args.ate else de
    if args.recuperar:
        ate = dt.date.today() - dt.timedelta(days=1)
        de = ate - dt.timedelta(days=args.recuperar - 1)
    if ate < de:
        sys.exit("--ate não pode ser antes de --data")
    if ate >= dt.date.today():
        sys.exit("--ate tem que ser no máximo ontem (D-1)")
    cfg = ler_env(Path(args.env))
    print(f"{dt.datetime.now():%d/%m/%Y %H:%M:%S}  Período {de:%d/%m/%Y} a {ate:%d/%m/%Y} "
          f"({(ate - de).days + 1} dia(s)) - {'SIMULAÇÃO' if args.simular else 'EXECUÇÃO'}", flush=True)
    print(f"{dt.datetime.now():%d/%m/%Y %H:%M:%S}  Conectando no Oracle...", flush=True)
    resultados, erro = [], None
    try:
        conn = conectar(cfg)
    except BaseException as e:
        erro = f"conexão com o Oracle (C5): {e}"
        print(f"ERRO na {erro}", flush=True)
        if not args.sem_aviso:
            enviar_avisos(cfg, de, ate, erro, args)
        sys.exit(2)
    print(f"{dt.datetime.now():%d/%m/%Y %H:%M:%S}  Oracle conectado", flush=True)
    try:
        dia = de
        while dia <= ate:
            try:
                r = processar_dia(dia, cfg, conn, args)
                if r is not None:
                    resultados.append((dia, r))
            except Exception as e:
                erro = f"{dia:%d/%m/%Y}: {e}"
                print(f"ERRO em {erro}. Parando para não pular dias.", flush=True)
                break
            dia += dt.timedelta(days=1)
    finally:
        conn.close()
    if args.ate or (args.recuperar and (resultados or erro)):
        resumo_periodo(de, ate, resultados, erro)
    elif args.recuperar:
        print(f"Nenhum dia pendente entre {de:%d/%m/%Y} e {ate:%d/%m/%Y}.", flush=True)
    if not args.sem_aviso:
        enviar_avisos(cfg, de, ate, erro, args)
    if erro:
        sys.exit(2)


if __name__ == "__main__":
    main()
