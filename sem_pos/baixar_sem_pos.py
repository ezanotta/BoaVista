"""
Boa Vista (View): baixa o "Arquivo de Baixa Consinco / Transações Sem POS"
SEPARADO POR OPERADORA DE CARTÃO (um TXT por Op. de Cartões), para cada dia de vendas.

Tela: Recebíveis > Arquivo de Baixa Consinco
Filtros usados: Tipo de Arquivo = Transações Sem POS (value 20)
                Op. de Cartões  = uma operadora por vez (lidas da própria tela: hoje GETNET,
                                  SODEXO, VEROCHEQUE, VRBENEFICIOS)
                Período de Pagamento = vazio ; Período de Vendas = o dia (de/até iguais)
                resto no padrão.
Um login só por execução e logout no fim, mesmo se der erro.

Arquivos salvos em  <pasta>\\SEMPOS_<OPERADORA>_<DDMMAAAA>.TXT
Operadora/dia sem transações: o View não mostra "Gerar TXT"; nada é salvo e isso aparece
no relatório final  <pasta>\\relatorio_sem_pos_<DDMMAAAA>.txt  (linhas e valor bruto por operadora).

.env (mesmo do projeto POS): VIEW_USUARIO / VIEW_SENHA. Opcional VIEW_VISIVEL=1 mostra o navegador.

Uso:
  python baixar_sem_pos.py                                   (ontem, todas as operadoras)
  python baixar_sem_pos.py --data 15/12/2026
  python baixar_sem_pos.py --data 01/12/2026 --ate 15/12/2026
  python baixar_sem_pos.py --data 15/12/2026 --op GETNET --op SODEXO
  python baixar_sem_pos.py --pasta "C:\\Users\\e_zan\\Downloads\\BoaVista\\SemPOS"
  python baixar_sem_pos.py --listar-op                       (só mostra as operadoras da tela)
  --refazer  baixa de novo mesmo se o arquivo já existir
"""
import argparse
import datetime as dt
import os
import re
import sys
from decimal import Decimal
from pathlib import Path

PASTA = Path(__file__).resolve().parent
for _pw in (PASTA / "ms-playwright", PASTA.parent / "ms-playwright"):   # servidor: D:\Scripts\BoaVista\ms-playwright
    if _pw.exists():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_pw))
        break

URL_LOGIN = "https://viewsystem.com.br/view/pages/inicial/login-view.xhtml"
URL_BAIXA = "https://viewsystem.com.br/view/pages/integracao/baixaArquivoConsinco/baixaArquivoConsinco.xhtml"
TIPO_ARQUIVO = "Transações Sem POS"
SEL_TIPO = "select:has(option:text-is('Transações Sem POS'))"
SEL_OP = "select:has(option:text-is('TODAS')):has(option:text-is('GETNET'))"


# ---------------------------------------------------------------- utilidades
def ler_env(caminho: Path) -> dict:
    cfg = {}
    if caminho.exists():
        for linha in caminho.read_text(encoding="utf-8-sig").splitlines():
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                k, v = linha.split("=", 1)
                cfg[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("VIEW_USUARIO", "VIEW_SENHA", "VIEW_VISIVEL"):
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    return cfg


def sem_token(texto):
    texto = re.sub(r"(/token/)[^\s?&]+", r"\1***", str(texto))
    return re.sub(r"eyJ[\w-]+\.[\w-]+\.[\w-]+", "***", texto)


LOG = []


def log(msg):
    linha = f"{dt.datetime.now():%d/%m/%Y %H:%M:%S}  {sem_token(msg)}"
    print(linha, flush=True)
    LOG.append(linha)


def nome_arquivo(op: str, dia: dt.date) -> str:
    op_limpa = re.sub(r"[^A-Z0-9]+", "", op.upper()) or "OP"
    return f"SEMPOS_{op_limpa}_{dia:%d%m%Y}.TXT"


def contar(arquivo: Path):
    """Linhas e soma do valor bruto (coluna 12 do TXT, ponto decimal)."""
    linhas, total = 0, Decimal("0")
    for l in arquivo.read_text(encoding="utf-8", errors="replace").splitlines():
        if not l.strip():
            continue
        linhas += 1
        partes = l.split("|")
        try:
            total += Decimal(partes[11])
        except Exception:
            pass
    return linhas, total


def brl(v):
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


SITUACAO = {"baixado": "baixado", "existia": "já existia (não baixou de novo)",
            "sem": "SEM TRANSAÇÕES no dia (View não encontrou)", "erro": "ERRO (veja o log)"}


# código da operadora (coluna 5 do TXT) -> nome no View (conferido em 16/12/2026)
OPERADORAS = {"00009": "GETNET", "00019": "SODEXO", "00065": "VEROCHEQUE", "00020": "VRBENEFICIOS"}


def por_operadora(arquivo: Path):
    """{nome: (linhas, valor bruto)} a partir da coluna 5 (código da operadora)."""
    res = {}
    for l in arquivo.read_text(encoding="utf-8", errors="replace").splitlines():
        p = l.split("|")
        if len(p) < 12:
            continue
        nome = OPERADORAS.get(p[4], f"cód {p[4]}")
        q, v = res.get(nome, (0, Decimal("0")))
        try:
            v += Decimal(p[11])
        except Exception:
            pass
        res[nome] = (q + 1, v)
    return res


def relatorio_final(pasta: Path, dias, resumo):
    """Grava e devolve o relatório final: uma linha por dia/operadora, inclusive as sem transações."""
    ini, fim = dias[0], dias[-1]
    cab = (f"Boa Vista (View) - Transações Sem POS por operadora\n"
           f"Período de vendas: {ini:%d/%m/%Y} a {fim:%d/%m/%Y}   Gerado em {dt.datetime.now():%d/%m/%Y %H:%M}\n")
    linhas = [cab, f"{'Dia':<11} {'Operadora':<14} {'Linhas':>7} {'Valor bruto':>17}  Situação / arquivo",
              "-" * 100]
    tot_l, tot_v, sem, erros = 0, Decimal("0"), [], 0
    for dia, op, sit, qtd, valor, arq in resumo:
        if sit in ("baixado", "existia"):
            tot_l += qtd
            tot_v += valor
            linhas.append(f"{dia:%d/%m/%Y} {op:<14} {qtd:>7} {brl(valor):>17}  {SITUACAO[sit]}: {arq}")
            if op.upper() == "TODAS":
                det = por_operadora(pasta / arq)
                for nome in sorted(det):
                    q, v = det[nome]
                    linhas.append(f"{'':<11}  - {nome:<12} {q:>7} {brl(v):>17}")
                for nome in OPERADORAS.values():
                    if nome not in det:
                        sem.append(f"{dia:%d/%m/%Y} {nome}")
                        linhas.append(f"{'':<11}  - {nome:<12} {'-':>7} {'-':>17}  SEM TRANSAÇÕES no arquivo")
        else:
            if sit == "sem":
                sem.append(f"{dia:%d/%m/%Y} {op}")
            else:
                erros += 1
            linhas.append(f"{dia:%d/%m/%Y} {op:<14} {'-':>7} {'-':>17}  {SITUACAO[sit]}")
    linhas += ["-" * 100, f"{'TOTAL':<25} {tot_l:>7} {brl(tot_v):>17}", ""]
    linhas.append("Operadoras sem transações: " + (", ".join(sem) if sem else "nenhuma"))
    linhas.append(f"Erros: {erros}")
    texto = "\n".join(linhas) + "\n"
    nome = (f"relatorio_sem_pos_{ini:%d%m%Y}.txt" if ini == fim
            else f"relatorio_sem_pos_{ini:%d%m%Y}_a_{fim:%d%m%Y}.txt")
    (pasta / nome).write_text(texto, encoding="utf-8")
    return texto, pasta / nome


def data_br(s: str) -> dt.date:
    return dt.datetime.strptime(s, "%d/%m/%Y").date()


# ---------------------------------------------------------------- View
def foto(page, pasta_log: Path, nome):
    try:
        page.screenshot(path=str(pasta_log / f"view_{nome}_{dt.datetime.now():%Y%m%d_%H%M%S}.png"),
                        full_page=True)
    except Exception:
        pass


def sair_do_view(page):
    sair = page.locator("a:text-is('Sair')")
    if sair.count() == 0:
        page.goto(URL_BAIXA)
        sair.first.wait_for(state="attached", timeout=30000)
    sair.first.dispatch_event("click")
    page.wait_for_url(lambda u: "login" in u, timeout=20000)


def abrir_tela(page, pasta_log, PwTimeout):
    tipo = page.locator(SEL_TIPO)
    for tentativa in (1, 2, 3):
        page.goto(URL_BAIXA)
        try:
            tipo.wait_for(state="attached", timeout=45000)
            return
        except PwTimeout:
            foto(page, pasta_log, f"tela_baixa_t{tentativa}")
            log(f"View: tela de baixa não carregou (tentativa {tentativa}); página {page.url}")
            if tentativa == 3:
                raise RuntimeError("tela Arquivo de Baixa Consinco não carregou após 3 tentativas")
            page.wait_for_timeout(10000)


def operadoras_da_tela(page):
    nomes = page.locator(SEL_OP).locator("option").all_inner_texts()
    return [n.strip() for n in nomes if n.strip() and n.strip().upper() != "TODAS"]


def baixar_uma(page, op: str, dia: dt.date, destino: Path, pasta_log, PwTimeout) -> bool:
    """Filtra Sem POS + operadora + dia e salva o TXT. False = View não gerou arquivo (sem movimento)."""
    abrir_tela(page, pasta_log, PwTimeout)
    page.locator(SEL_TIPO).select_option(label=TIPO_ARQUIVO)
    page.wait_for_load_state("networkidle")
    page.locator(SEL_OP).select_option(label=op)
    page.wait_for_load_state("networkidle")
    escolhidas = page.locator(SEL_OP).evaluate(
        "s => [...s.selectedOptions].map(o => o.text.trim())")
    if escolhidas != [op]:
        raise RuntimeError(f"Op. de Cartões não ficou só com {op}: {escolhidas}")

    digitos = dia.strftime("%d%m%Y")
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
        # guarda o print para conferir se foi "sem movimento" de verdade ou lentidão do View
        foto(page, pasta_log, f"sem_movimento_{re.sub(r'[^A-Z0-9]', '', op.upper())}_{dia:%d%m%Y}")
        return False
    with page.expect_download() as d:
        gerar.click()
    temp = destino.with_suffix(".parcial")
    d.value.save_as(temp)
    temp.replace(destino)
    return True


def executar(cfg, dias, ops_pedidas, pasta: Path, refazer: bool, so_listar: bool) -> int:
    from playwright.sync_api import TimeoutError as PwTimeout, sync_playwright
    usuario, senha = cfg.get("VIEW_USUARIO", ""), cfg.get("VIEW_SENHA", "")
    if not usuario or not senha:
        sys.exit("Faltam VIEW_USUARIO / VIEW_SENHA no .env.")
    pasta.mkdir(parents=True, exist_ok=True)
    pasta_log = pasta / "log"
    pasta_log.mkdir(exist_ok=True)
    erros = 0
    resumo = []
    with sync_playwright() as pw:
        nav = pw.chromium.launch(headless=cfg.get("VIEW_VISIVEL", "0") != "1")
        ctx = nav.new_context(accept_downloads=True)
        page = ctx.new_page()
        page.set_default_timeout(60000)
        logado = False
        try:
            log("View: abrindo login")
            page.goto(URL_LOGIN)
            page.get_by_placeholder("Informe o seu login").fill(usuario)
            page.get_by_placeholder("Informe a sua senha").fill(senha)
            page.get_by_role("button", name="Acessar").click()
            page.wait_for_url(lambda u: "login" not in u)
            logado = True
            log("View: login ok")

            abrir_tela(page, pasta_log, PwTimeout)
            da_tela = operadoras_da_tela(page)
            log(f"View: operadoras na tela: {', '.join(da_tela)}")
            if so_listar:
                return 0
            if ops_pedidas and [o.upper() for o in ops_pedidas] == ["TODAS"]:
                ops = ["TODAS"]          # um arquivo só por dia, Op. de Cartões = TODAS
            elif ops_pedidas:
                faltam = [o for o in ops_pedidas if o.upper() not in (t.upper() for t in da_tela)]
                if faltam:
                    raise RuntimeError(f"operadora(s) não existem na tela: {faltam}")
                ops = [t for t in da_tela if t.upper() in (o.upper() for o in ops_pedidas)]
            else:
                ops = da_tela

            for dia in dias:
                for op in ops:
                    destino = pasta / nome_arquivo(op, dia)
                    if destino.exists() and not refazer:
                        log(f"{dia:%d/%m/%Y} {op}: já existe {destino.name} (use --refazer)")
                        qtd, valor = contar(destino)
                        resumo.append((dia, op, "existia", qtd, valor, destino.name))
                        continue
                    try:
                        if baixar_uma(page, op, dia, destino, pasta_log, PwTimeout):
                            qtd, valor = contar(destino)
                            log(f"{dia:%d/%m/%Y} {op}: baixado {destino.name} ({qtd} linhas, {brl(valor)})")
                            resumo.append((dia, op, "baixado", qtd, valor, destino.name))
                        else:
                            log(f"{dia:%d/%m/%Y} {op}: sem transações (View não encontrou, não mostrou 'Gerar TXT')")
                            resumo.append((dia, op, "sem", 0, Decimal("0"), ""))
                    except Exception as e:
                        erros += 1
                        foto(page, pasta_log, f"erro_{re.sub(r'[^A-Z0-9]', '', op.upper())}_{dia:%d%m%Y}")
                        log(f"{dia:%d/%m/%Y} {op}: ERRO {str(e).splitlines()[0]}")
                        resumo.append((dia, op, "erro", 0, Decimal("0"), ""))
        finally:
            if logado:
                try:
                    sair_do_view(page)
                    log("View: logout ok")
                except Exception as e:
                    foto(page, pasta_log, "logout")
                    log(f"View: ATENÇÃO, logout não confirmado: {str(e).splitlines()[0]}")
            nav.close()
            if resumo:
                texto, arq = relatorio_final(pasta, dias, resumo)
                for l in texto.splitlines():
                    log(l)
                log(f"Relatório final: {arq}")
            (pasta_log / f"baixar_sem_pos_{dt.datetime.now():%Y%m%d_%H%M%S}.log").write_text(
                "\n".join(LOG) + "\n", encoding="utf-8")
    return 1 if erros else 0


def main():
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Baixa do View o TXT Sem POS, um arquivo por operadora.")
    ap.add_argument("--data", help="dia de vendas DD/MM/AAAA (padrão: ontem)")
    ap.add_argument("--ate", help="último dia DD/MM/AAAA (baixa um dia por vez)")
    ap.add_argument("--op", action="append", help="só esta operadora (pode repetir). Padrão: uma por vez. --op TODAS = um arquivo só com todas")
    ap.add_argument("--pasta", default=str(PASTA / "arquivos"), help="onde salvar os TXT")
    ap.add_argument("--env", help="arquivo .env com VIEW_USUARIO/VIEW_SENHA")
    ap.add_argument("--refazer", action="store_true", help="baixa de novo mesmo se já existir")
    ap.add_argument("--listar-op", action="store_true", help="só lista as operadoras da tela")
    args = ap.parse_args()

    ini = data_br(args.data) if args.data else dt.date.today() - dt.timedelta(days=1)
    fim = data_br(args.ate) if args.ate else ini
    if fim < ini:
        sys.exit("--ate é antes de --data")
    if fim >= dt.date.today():
        sys.exit("o último dia tem que ser no máximo ontem")
    dias = [ini + dt.timedelta(days=i) for i in range((fim - ini).days + 1)]
    env = Path(args.env) if args.env else None
    if env is None:
        # mesma ordem do projeto POS: BOAVISTA_ENV, .env aqui, .env da pasta de cima, .env do consinco_acesso
        candidatos = [Path(os.environ["BOAVISTA_ENV"])] if os.environ.get("BOAVISTA_ENV") else []
        candidatos += [PASTA / ".env", PASTA.parent / ".env",
                       Path(r"C:\Users\e_zan\OneDrive\Estancia\consinco_acesso\.env")]
        env = next((c for c in candidatos if c.exists()), candidatos[-1])
    cfg = ler_env(env)
    sys.exit(executar(cfg, dias, args.op, Path(args.pasta), args.refazer, args.listar_op))


if __name__ == "__main__":
    main()
