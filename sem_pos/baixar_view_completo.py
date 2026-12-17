"""
Boa Vista (View): UM login, baixa os dois arquivos do dia, com Op. de Cartões = TODAS,
cada um na sua pasta, e faz logout no fim (mesmo se der erro).

  1. Transações Sem POS   -> Período de VENDAS = o dia     -> <BoaVista>\\SemPOS_Todas\\SEMPOS_TODAS_DDMMAAAA.TXT
  2. Pagamento E Ajustes  -> Período de PAGAMENTO = o dia  -> <BoaVista>\\PagamentosAjustes\\<NOME ORIGINAL DO VIEW>
     (o nome não pode ser mudado; índice dia -> arquivo em _arquivos_por_dia.csv)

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
  --sem-aviso                        não envia Discord/Telegram/e-mail
  --testar-aviso                     só envia uma mensagem de teste (mesmas regras da rotina POS)

Avisos (aviso_view.py, mesmas regras do notificar.py da rotina POS): Discord e Telegram com valores;
e-mail sem valores + PDF com senha (EMAIL_PDF_SENHA).
"""
import argparse
import datetime as dt
import os
import sys
from decimal import Decimal
from pathlib import Path

import aviso_view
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


def montar_aviso(dias, res_sp, res_pa, erro_geral=None):
    """Mensagem curta, com valores (Discord/Telegram); o e-mail recebe a mesma sem os R$."""
    falhas = [r for r in res_sp if r[2] == "erro"] + [r for r in res_pa if r[1] == "erro"]
    sit_pa = lambda s_: f"sem pagamento ({s_.split(':', 1)[1]})" if s_.startswith("naoutil") else sit[s_]  # noqa: E731
    if erro_geral or falhas:
        titulo = "❌ BoaVista Sem POS/Pagamentos: FALHA no download"
    elif not any(r[2] == "baixado" for r in res_sp) and not any(r[1] == "baixado" for r in res_pa):
        titulo = "✅ BoaVista Sem POS/Pagamentos: nada pendente"
    else:
        titulo = "✅ BoaVista Sem POS/Pagamentos: download OK"
    L = aviso_view.cabecalho(titulo)
    L.append(f"Período: {dias[0]:%d/%m/%Y} a {dias[-1]:%d/%m/%Y}")
    sit = {"baixado": "baixado", "existia": "já existia", "sem": "sem transações no View", "erro": "ERRO"}
    for dia in dias:
        L += ["", f"Dia {dia:%d/%m/%Y}"]
        for d, _op, s, q, v, _a in res_sp:
            if d == dia:
                L.append(f"  Sem POS    : {sit[s]:<22} {q:>6} linhas  {sp.brl(v):>16}" if s in ("baixado", "existia")
                         else f"  Sem POS    : {sit[s]}")
        for d, s, q, v, _a in res_pa:
            if d == dia:
                L.append(f"  Pagamentos : {sit[s]:<22} {q:>6} linhas  {sp.brl(v):>16} líq." if s in ("baixado", "existia")
                         else f"  Pagamentos : {sit_pa(s)}")
    if erro_geral:
        L += ["", f"Parou em: {erro_geral[:300]}", "Os dias faltantes serão tentados na próxima execução."]
    elif falhas:
        L += ["", "Dias com ERRO serão tentados de novo na próxima execução."]
    L += ["", f"Pastas: {PASTA.parent / 'SemPOS_Todas'} | {PASTA.parent / 'PagamentosAjustes'}"]
    return "\n".join(L)


def executar(cfg, dias, pasta_sp: Path, pasta_pa: Path, fazer_sp: bool, fazer_pa: bool, refazer: bool,
             avisar: bool = True) -> int:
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
    erro_geral = None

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
                motivo = pa.dia_sem_pagamento(dia, cfg) if fazer_pa else None
                if motivo:
                    log(f"{dia:%d/%m/%Y} Pagamentos: sem pagamento ({motivo}) - não consultado")
                    res_pa.append((dia, f"naoutil:{motivo}", 0, Decimal("0"), ""))
                elif fazer_pa:
                    destino = pasta_pa / f"dia_{dia:%d%m%Y}.TXT"   # só a pasta conta: nome = original do View
                    existente = pa.arquivo_do_dia(pasta_pa, dia)
                    try:
                        if existente and not refazer:
                            qtd, valor = pa.contar(existente)
                            log(f"{dia:%d/%m/%Y} Pagamentos: já existe {existente.name}")
                            res_pa.append((dia, "existia", qtd, valor, existente.name))
                        elif (destino := pa.baixar_dia(page, dia, destino, log_pa, PwTimeout, False)):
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
        except Exception as e:
            erros += 1
            erro_geral = str(e).splitlines()[0] if str(e) else type(e).__name__
            foto(page, pasta_geral, "erro_geral")
            log(f"View: ERRO {erro_geral}")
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
            if avisar:
                aviso_view.enviar(cfg, montar_aviso(dias, res_sp, res_pa, erro_geral), "\n\n".join(partes),
                                  pasta_geral, "view_sempos_pagamentos")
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
    ap.add_argument("--sem-aviso", action="store_true", help="não envia Discord/Telegram/e-mail")
    ap.add_argument("--testar-aviso", action="store_true", help="só envia uma mensagem de teste")
    a = ap.parse_args()
    if a.testar_aviso:
        cfg = ler_env(achar_env(a.env))
        txt = "\n".join(aviso_view.cabecalho("🔔 Teste de aviso BoaVista Sem POS/Pagamentos")
                        + ["Valor de exemplo: R$ 1.234,56 (no e-mail deve aparecer oculto)"])
        aviso_view.enviar(cfg, txt, "PDF de teste: se abriu com a senha, está funcionando.",
                          PASTA.parent / "relatorios_view", "teste_aviso_view")
        return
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
                      not a.so_pagamentos, not a.so_sem_pos, a.refazer, not a.sem_aviso))


if __name__ == "__main__":
    main()
