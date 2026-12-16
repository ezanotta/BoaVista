"""
Boa Vista (View): UM login, baixa os dois arquivos do dia, com Op. de Cartões = TODAS,
cada um na sua pasta, e faz logout no fim (mesmo se der erro).

  1. Transações Sem POS   -> Período de VENDAS = o dia     -> <BoaVista>\\SemPOS_Todas\\SEMPOS_TODAS_DDMMAAAA.TXT
  2. Pagamento E Ajustes  -> Período de PAGAMENTO = o dia  -> <BoaVista>\\PagamentosAjustes\\PAGAJ_DDMMAAAA.TXT

No fim grava um relatório em cada pasta (linhas e valores; dias sem arquivo = View sem resultado)
e um resumo geral em <BoaVista>\\relatorios_view\\.

Uso (na pasta sem_pos):
  python baixar_view_completo.py                                  (ontem)
  python baixar_view_completo.py --data 15/12/2026
  python baixar_view_completo.py --data 01/12/2026 --ate 15/12/2026
  python baixar_view_completo.py --recuperar 3      (agendado: últimos 3 dias até ontem, pula o que já existe)
  --so-sem-pos | --so-pagamentos     baixa só um dos dois
  --refazer                          baixa de novo o que já existe
  --pasta-sem-pos / --pasta-pagamentos   trocam as pastas
"""
import argparse
import datetime as dt
import os
import sys
from decimal import Decimal
from pathlib import Path

import baixar_pagamentos_ajustes as pa
import baixar_sem_pos as sp
from baixar_sem_pos import data_br, foto, ler_env, log, sair_do_view

PASTA = Path(__file__).resolve().parent


def achar_env(arg):
    if arg:
        return Path(arg)
    candidatos = [Path(os.environ["BOAVISTA_ENV"])] if os.environ.get("BOAVISTA_ENV") else []
    candidatos += [PASTA / ".env", PASTA.parent / ".env",
                   Path(r"C:\Users\e_zan\OneDrive\Estancia\consinco_acesso\.env")]
    return next((c for c in candidatos if c.exists()), candidatos[-1])


def executar(cfg, dias, pasta_sp: Path, pasta_pa: Path, fazer_sp: bool, fazer_pa: bool, refazer: bool) -> int:
    from playwright.sync_api import TimeoutError as PwTimeout, sync_playwright
    usuario, senha = cfg.get("VIEW_USUARIO", ""), cfg.get("VIEW_SENHA", "")
    if not usuario or not senha:
        sys.exit("Faltam VIEW_USUARIO / VIEW_SENHA no .env.")
    pasta_geral = PASTA.parent / "relatorios_view"
    for p in (pasta_sp, pasta_pa, pasta_geral):
        p.mkdir(parents=True, exist_ok=True)
    log_sp, log_pa = pasta_sp / "log", pasta_pa / "log"
    log_sp.mkdir(exist_ok=True)
    log_pa.mkdir(exist_ok=True)
    res_sp, res_pa, erros = [], [], 0

    with sync_playwright() as pw:
        nav = pw.chromium.launch(headless=cfg.get("VIEW_VISIVEL", "0") != "1")
        ctx = nav.new_context(accept_downloads=True)
        page = ctx.new_page()
        page.set_default_timeout(60000)
        logado = False
        try:
            log("View: abrindo login")
            page.goto(sp.URL_LOGIN)
            page.get_by_placeholder("Informe o seu login").fill(usuario)
            page.get_by_placeholder("Informe a sua senha").fill(senha)
            page.get_by_role("button", name="Acessar").click()
            page.wait_for_url(lambda u: "login" not in u)
            logado = True
            log("View: login ok")
            for dia in dias:
                # ---------- 1. Sem POS (vendas do dia), todas as operadoras
                if fazer_sp:
                    destino = pasta_sp / sp.nome_arquivo("TODAS", dia)
                    try:
                        if destino.exists() and not refazer:
                            qtd, valor = sp.contar(destino)
                            log(f"{dia:%d/%m/%Y} Sem POS: já existe {destino.name}")
                            res_sp.append((dia, "TODAS", "existia", qtd, valor, destino.name))
                        elif sp.baixar_uma(page, "TODAS", dia, destino, log_sp, PwTimeout):
                            qtd, valor = sp.contar(destino)
                            log(f"{dia:%d/%m/%Y} Sem POS: baixado {destino.name} ({qtd} linhas, {sp.brl(valor)})")
                            res_sp.append((dia, "TODAS", "baixado", qtd, valor, destino.name))
                        else:
                            log(f"{dia:%d/%m/%Y} Sem POS: sem transações (View não encontrou)")
                            res_sp.append((dia, "TODAS", "sem", 0, Decimal("0"), ""))
                    except Exception as e:
                        erros += 1
                        foto(page, log_sp, f"erro_{dia:%d%m%Y}")
                        log(f"{dia:%d/%m/%Y} Sem POS: ERRO {str(e).splitlines()[0]}")
                        res_sp.append((dia, "TODAS", "erro", 0, Decimal("0"), ""))
                # ---------- 2. Pagamento E Ajustes (pagamentos do dia), todas as operadoras
                if fazer_pa:
                    destino = pasta_pa / f"PAGAJ_{dia:%d%m%Y}.TXT"
                    try:
                        if destino.exists() and not refazer:
                            qtd, valor = pa.contar(destino)
                            log(f"{dia:%d/%m/%Y} Pagamentos: já existe {destino.name}")
                            res_pa.append((dia, "existia", qtd, valor, destino.name))
                        elif pa.baixar_dia(page, dia, destino, log_pa, PwTimeout, False):
                            qtd, valor = pa.contar(destino)
                            log(f"{dia:%d/%m/%Y} Pagamentos: baixado {destino.name} ({qtd} linhas, líquido {sp.brl(valor)})")
                            res_pa.append((dia, "baixado", qtd, valor, destino.name))
                        else:
                            log(f"{dia:%d/%m/%Y} Pagamentos: sem arquivo (View não encontrou)")
                            res_pa.append((dia, "sem", 0, Decimal("0"), ""))
                    except Exception as e:
                        erros += 1
                        foto(page, log_pa, f"erro_{dia:%d%m%Y}")
                        log(f"{dia:%d/%m/%Y} Pagamentos: ERRO {str(e).splitlines()[0]}")
                        res_pa.append((dia, "erro", 0, Decimal("0"), ""))
        finally:
            if logado:
                try:
                    sair_do_view(page)
                    log("View: logout ok")
                except Exception as e:
                    foto(page, pasta_geral, "logout")
                    log(f"View: ATENÇÃO, logout não confirmado: {str(e).splitlines()[0]}")
            nav.close()
            partes = []
            if res_sp:
                texto, arq = sp.relatorio_final(pasta_sp, dias, res_sp)
                partes.append(texto)
                log(f"Relatório Sem POS: {arq}")
            if res_pa:
                texto, arq = pa.relatorio(pasta_pa, dias, res_pa, False)
                partes.append(texto)
                log(f"Relatório Pagamentos: {arq}")
            for t in partes:
                for l in t.splitlines():
                    log(l)
            agora = dt.datetime.now()
            (pasta_geral / f"view_completo_{agora:%Y%m%d_%H%M%S}.log").write_text(
                "\n".join(sp.LOG) + "\n", encoding="utf-8")
    return 1 if erros else 0


def main():
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Baixa do View Sem POS (TODAS) e Pagamento E Ajustes (TODAS).")
    ap.add_argument("--data", help="dia DD/MM/AAAA (padrão: ontem)")
    ap.add_argument("--ate", help="último dia DD/MM/AAAA (um dia por vez)")
    ap.add_argument("--recuperar", type=int, metavar="N",
                    help="agendado: últimos N dias até ontem; os que já têm arquivo são pulados")
    ap.add_argument("--pasta-sem-pos", default=str(PASTA.parent / "SemPOS_Todas"))
    ap.add_argument("--pasta-pagamentos", default=str(PASTA.parent / "PagamentosAjustes"))
    ap.add_argument("--so-sem-pos", action="store_true")
    ap.add_argument("--so-pagamentos", action="store_true")
    ap.add_argument("--refazer", action="store_true")
    ap.add_argument("--env")
    a = ap.parse_args()
    if a.so_sem_pos and a.so_pagamentos:
        sys.exit("use só um de --so-sem-pos / --so-pagamentos")
    if a.recuperar:
        if a.data or a.ate:
            sys.exit("use --recuperar OU --data/--ate")
        fim = dt.date.today() - dt.timedelta(days=1)
        ini = fim - dt.timedelta(days=max(a.recuperar, 1) - 1)
    else:
        ini = data_br(a.data) if a.data else dt.date.today() - dt.timedelta(days=1)
        fim = data_br(a.ate) if a.ate else ini
    if fim < ini:
        sys.exit("--ate é antes de --data")
    if fim >= dt.date.today():
        sys.exit("o último dia tem que ser no máximo ontem")
    dias = [ini + dt.timedelta(days=i) for i in range((fim - ini).days + 1)]
    sys.exit(executar(ler_env(achar_env(a.env)), dias, Path(a.pasta_sem_pos), Path(a.pasta_pagamentos),
                      not a.so_pagamentos, not a.so_sem_pos, a.refazer))


if __name__ == "__main__":
    main()
