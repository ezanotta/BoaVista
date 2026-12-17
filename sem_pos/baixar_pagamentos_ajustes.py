"""
Boa Vista (View): baixa o "Arquivo de Baixa Consinco / Pagamento E Ajustes" do dia,
com Op. de Cartões = TODAS (um TXT por dia, todas as operadoras juntas).

Mesmo fluxo do baixar_sem_pos.py (mesma tela, mesmo .env, login único, logout no fim).
Filtros: Tipo de Arquivo = Pagamento E Ajustes (value 37); Tipo de Pagamento no padrão
(Liquidado e Antecipado); Op. de Cartões = TODAS; demais no padrão.
Data: por padrão Período de PAGAMENTO = o dia (Período de Vendas vazio).
      Com --por-vendas usa Período de VENDAS = o dia (Período de Pagamento vazio).

Arquivos em <pasta> (padrão: ..\\PagamentosAjustes) com o NOME ORIGINAL gerado pelo View
(regra do cliente, 17/12/2026: o nome do arquivo de Pagamento E Ajustes não pode ser mudado).
O índice <pasta>\\_arquivos_por_dia.csv guarda qual arquivo é de qual dia de pagamento.
Arquivos antigos PAGAJ_DDMMAAAA.TXT (nome trocado) são ignorados: baixe de novo com --refazer.
Relatório final: <pasta>\\relatorio_pagamentos_ajustes_<...>.txt (linhas, valor, dias sem arquivo).

Uso (na pasta sem_pos):
  python baixar_pagamentos_ajustes.py --data 15/12/2026
  python baixar_pagamentos_ajustes.py --data 01/12/2026 --ate 15/12/2026
  python baixar_pagamentos_ajustes.py --data 15/12/2026 --por-vendas
  --refazer  baixa de novo mesmo se o arquivo já existir
"""
import argparse
import datetime as dt
import os
import re
import sys
from decimal import Decimal
from pathlib import Path

import baixar_sem_pos as base
from baixar_sem_pos import abrir_tela, brl, data_br, foto, ler_env, log, sair_do_view

PASTA = Path(__file__).resolve().parent
TIPO_ARQUIVO = "Pagamento E Ajustes"
SEL_TIPO = "select:has(option:text-is('Pagamento E Ajustes'))"


def contar(arquivo: Path):
    """Linhas e valor LÍQUIDO (coluna 13). Linhas 'B' = pagamento (bruto col.12, líquido col.13, taxa col.14);
    linhas 'A' = ajuste, só com líquido (negativo) na col.13. O líquido já inclui os ajustes."""
    linhas, liquido = 0, Decimal("0")
    for l in arquivo.read_text(encoding="utf-8", errors="replace").splitlines():
        if not l.strip():
            continue
        linhas += 1
        partes = l.split("|")
        try:
            liquido += Decimal(partes[12])
        except Exception:
            pass
    return linhas, liquido


def detalhar(arquivo: Path):
    """Pagamentos x ajustes: (qtd_pag, bruto, taxa, liquido_pag, qtd_aj, valor_aj)."""
    qp, br, tx, lq, qa, va = 0, Decimal("0"), Decimal("0"), Decimal("0"), 0, Decimal("0")
    for l in arquivo.read_text(encoding="utf-8", errors="replace").splitlines():
        p = l.split("|")
        if len(p) < 15:
            continue
        num = lambda x: Decimal(x) if x.strip() else Decimal("0")
        try:
            if p[1] == "A":
                qa += 1
                va += num(p[12])
            else:
                qp += 1
                br += num(p[11]); lq += num(p[12]); tx += num(p[13])
        except Exception:
            pass
    return qp, br, tx, lq, qa, va


INDICE = "_arquivos_por_dia.csv"


def _pascoa(ano: int) -> dt.date:
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    return dt.date(ano, mes, (h + l - 7 * m + 114) % 31 + 1)


def feriados_nacionais(ano: int) -> dict:
    """Feriados nacionais (Lei 662/1949, 6.802/1980, 14.759/2023) + Sexta-feira Santa."""
    f = {dt.date(ano, 1, 1): "Confraternização Universal", dt.date(ano, 4, 21): "Tiradentes",
         dt.date(ano, 5, 1): "Dia do Trabalho", dt.date(ano, 9, 7): "Independência",
         dt.date(ano, 10, 12): "N. Sra. Aparecida", dt.date(ano, 11, 2): "Finados",
         dt.date(ano, 11, 15): "Proclamação da República", dt.date(ano, 12, 25): "Natal",
         _pascoa(ano) - dt.timedelta(days=2): "Sexta-feira Santa"}
    if ano >= 2024:
        f[dt.date(ano, 11, 20)] = "Consciência Negra"
    return f


def dia_sem_pagamento(dia: dt.date, cfg: dict = None):
    """Motivo pelo qual NÃO existe arquivo de pagamento no dia (sábado, domingo, feriado nacional), ou None.
    Datas extras (ex. Carnaval, se for o caso): BV_DIAS_SEM_PAGAMENTO=DD/MM/AAAA,DD/MM/AAAA no .env."""
    if dia.weekday() == 5:
        return "sábado"
    if dia.weekday() == 6:
        return "domingo"
    nome = feriados_nacionais(dia.year).get(dia)
    if nome:
        return f"feriado nacional ({nome})"
    extras = (cfg or {}).get("BV_DIAS_SEM_PAGAMENTO") or ""
    if f"{dia:%d/%m/%Y}" in [x.strip() for x in extras.replace(";", ",").split(",")]:
        return "dia sem pagamento (BV_DIAS_SEM_PAGAMENTO)"
    return None


def ler_indice(pasta: Path) -> dict:
    arq = pasta / INDICE
    if not arq.exists():
        return {}
    out = {}
    for l in arq.read_text(encoding="utf-8").splitlines()[1:]:
        p = l.split(";")
        if len(p) >= 2 and p[1].strip():
            out[p[0].strip()] = p[1].strip()
    return out


def gravar_indice(pasta: Path, dia: dt.date, nome: str):
    ind = ler_indice(pasta)
    ind[f"{dia:%d/%m/%Y}"] = nome
    linhas = ["dia_pagamento;arquivo"] + [f"{d};{n}" for d, n in
                                          sorted(ind.items(), key=lambda i: dt.datetime.strptime(i[0], "%d/%m/%Y"))]
    (pasta / INDICE).write_text("\n".join(linhas) + "\n", encoding="utf-8")


def arquivo_do_dia(pasta: Path, dia: dt.date):
    """Arquivo (nome original do View) do dia de pagamento, ou None se ainda não foi baixado."""
    nome = ler_indice(pasta).get(f"{dia:%d/%m/%Y}")
    if nome and (pasta / nome).exists():
        return pasta / nome
    return None


def baixar_dia(page, dia: dt.date, destino: Path, pasta_log, PwTimeout, por_vendas: bool):
    """Baixa o TXT do dia e salva na pasta de `destino` com o NOME ORIGINAL do View.
    Devolve o caminho salvo, ou False se o View não gerou arquivo."""
    abrir_tela(page, pasta_log, PwTimeout)
    page.locator(SEL_TIPO).select_option(label=TIPO_ARQUIVO)
    page.wait_for_load_state("networkidle")
    escolhidas = page.locator(base.SEL_OP).evaluate(
        "s => [...s.selectedOptions].map(o => o.text.trim())")
    if escolhidas not in ([], ["TODAS"]):
        raise RuntimeError(f"Op. de Cartões deveria estar em TODAS: {escolhidas}")

    digitos = dia.strftime("%d%m%Y")
    alvo = dia.strftime("%d/%m/%Y")
    datas = page.locator("input[id$='InputDate']:visible")
    # 0,1 = Período de Pagamento ; 2,3 = Período de Vendas
    valores = ("", "", digitos, digitos) if por_vendas else (digitos, digitos, "", "")
    for i, valor in enumerate(valores):
        campo = datas.nth(i)
        campo.click()
        page.keyboard.press("Control+A")
        page.keyboard.press("Delete")
        if valor:
            campo.press_sequentially(valor, delay=50)
    page.locator("body").click(position={"x": 5, "y": 5})
    lidas = [datas.nth(i).input_value() for i in range(4)]
    esperado = ["", "", alvo, alvo] if por_vendas else [alvo, alvo, "", ""]
    if lidas != esperado:
        raise RuntimeError(f"datas não ficaram como esperado: {lidas} (esperado {esperado})")

    page.get_by_role("button", name="Pesquisar", exact=True).click()
    page.wait_for_load_state("networkidle")
    gerar = page.get_by_text("Gerar TXT", exact=True)
    try:
        gerar.wait_for(state="visible", timeout=60000)
    except PwTimeout:
        foto(page, pasta_log, f"sem_arquivo_{dia:%d%m%Y}")
        return False
    with page.expect_download() as d:
        gerar.click()
    nome = Path(d.value.suggested_filename or "").name
    if not nome or nome.upper().startswith("PAGAJ_"):
        raise RuntimeError(f"View não informou o nome original do arquivo ({nome!r})")
    final = destino.parent / nome
    dono = [k for k, v in ler_indice(destino.parent).items() if v == nome and k != f"{dia:%d/%m/%Y}"]
    if dono:
        raise RuntimeError(f"o View gerou {nome}, mesmo nome do arquivo do dia {dono[0]}: não sobrescrevi")
    temp = final.with_suffix(".parcial")
    d.value.save_as(temp)
    temp.replace(final)
    gravar_indice(destino.parent, dia, nome)
    return final


def relatorio(pasta: Path, dias, resumo, por_vendas):
    ini, fim = dias[0], dias[-1]
    criterio = "Período de Vendas" if por_vendas else "Período de Pagamento"
    linhas = [f"Boa Vista (View) - Pagamento E Ajustes (todas as operadoras)",
              f"{criterio}: {ini:%d/%m/%Y} a {fim:%d/%m/%Y}   Gerado em {dt.datetime.now():%d/%m/%Y %H:%M}", "",
              f"{'Dia':<11}{'Linhas':>7} {'Líquido':>17}  Situação / arquivo", "-" * 90]
    tot_l, tot_v, sem, erros = 0, Decimal("0"), [], 0
    for dia, sit, qtd, valor, arq in resumo:
        if sit in ("baixado", "existia"):
            tot_l += qtd
            tot_v += valor
            txt = "baixado" if sit == "baixado" else "já existia (não baixou de novo)"
            linhas.append(f"{dia:%d/%m/%Y} {qtd:>7} {brl(valor):>17}  {txt}: {arq}")
            qp, br, tx, lq, qa, va = detalhar(pasta / arq)
            linhas.append(f"{'':<11}pagamentos {qp}: bruto {brl(br)} - taxa {brl(tx)} = líquido {brl(lq)}"
                          f" | ajustes {qa}: {brl(va)}")
        elif sit.startswith("naoutil"):
            linhas.append(f"{dia:%d/%m/%Y} {'-':>7} {'-':>17}  sem pagamento: {sit.split(':', 1)[-1]} "
                          "(não consultado no View)")
        else:
            if sit == "sem":
                sem.append(f"{dia:%d/%m/%Y}")
            else:
                erros += 1
            txt = "SEM ARQUIVO no dia (View não encontrou)" if sit == "sem" else "ERRO (veja o log)"
            linhas.append(f"{dia:%d/%m/%Y} {'-':>7} {'-':>17}  {txt}")
    linhas += ["-" * 90, f"{'TOTAL':<10} {tot_l:>7} {brl(tot_v):>17}", "",
               "Dias úteis sem arquivo: " + (", ".join(sem) if sem else "nenhum"), f"Erros: {erros}",
               "Sábados, domingos e feriados nacionais não têm arquivo de pagamento e não são consultados."]
    texto = "\n".join(linhas) + "\n"
    nome = (f"relatorio_pagamentos_ajustes_{ini:%d%m%Y}.txt" if ini == fim
            else f"relatorio_pagamentos_ajustes_{ini:%d%m%Y}_a_{fim:%d%m%Y}.txt")
    (pasta / nome).write_text(texto, encoding="utf-8")
    return texto, pasta / nome


def executar(cfg, dias, pasta: Path, refazer: bool, por_vendas: bool) -> int:
    from playwright.sync_api import TimeoutError as PwTimeout, sync_playwright
    usuario, senha = cfg.get("VIEW_USUARIO", ""), cfg.get("VIEW_SENHA", "")
    if not usuario or not senha:
        sys.exit("Faltam VIEW_USUARIO / VIEW_SENHA no .env.")
    pasta.mkdir(parents=True, exist_ok=True)
    pasta_log = pasta / "log"
    pasta_log.mkdir(exist_ok=True)
    erros, resumo = 0, []
    with sync_playwright() as pw:
        nav = pw.chromium.launch(headless=cfg.get("VIEW_VISIVEL", "0") != "1")
        ctx = nav.new_context(accept_downloads=True)
        page = ctx.new_page()
        page.set_default_timeout(60000)
        logado = False
        try:
            log("View: abrindo login")
            page.goto(base.URL_LOGIN)
            page.get_by_placeholder("Informe o seu login").fill(usuario)
            page.get_by_placeholder("Informe a sua senha").fill(senha)
            page.get_by_role("button", name="Acessar").click()
            page.wait_for_url(lambda u: "login" not in u)
            logado = True
            log("View: login ok")
            for dia in dias:
                motivo = None if por_vendas else dia_sem_pagamento(dia, cfg)
                if motivo:
                    log(f"{dia:%d/%m/%Y}: sem pagamento ({motivo}) - não consultado")
                    resumo.append((dia, f"naoutil:{motivo}", 0, Decimal("0"), ""))
                    continue
                destino = pasta / f"dia_{dia:%d%m%Y}.TXT"      # só a pasta conta: o nome é o original do View
                existente = arquivo_do_dia(pasta, dia)
                if existente and not refazer:
                    qtd, valor = contar(existente)
                    log(f"{dia:%d/%m/%Y}: já existe {existente.name} (use --refazer)")
                    resumo.append((dia, "existia", qtd, valor, existente.name))
                    continue
                try:
                    destino = baixar_dia(page, dia, destino, pasta_log, PwTimeout, por_vendas)
                    if destino:
                        qtd, valor = contar(destino)
                        log(f"{dia:%d/%m/%Y}: baixado {destino.name} ({qtd} linhas)")
                        resumo.append((dia, "baixado", qtd, valor, destino.name))
                    else:
                        log(f"{dia:%d/%m/%Y}: sem arquivo (View não mostrou 'Gerar TXT')")
                        resumo.append((dia, "sem", 0, Decimal("0"), ""))
                except Exception as e:
                    erros += 1
                    foto(page, pasta_log, f"erro_{dia:%d%m%Y}")
                    log(f"{dia:%d/%m/%Y}: ERRO {str(e).splitlines()[0]}")
                    resumo.append((dia, "erro", 0, Decimal("0"), ""))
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
                texto, arq = relatorio(pasta, dias, resumo, por_vendas)
                for l in texto.splitlines():
                    log(l)
                log(f"Relatório final: {arq}")
            (pasta_log / f"baixar_pagamentos_ajustes_{dt.datetime.now():%Y%m%d_%H%M%S}.log").write_text(
                "\n".join(base.LOG) + "\n", encoding="utf-8")
    return 1 if erros else 0


def main():
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Baixa do View o TXT Pagamento E Ajustes (todas as operadoras).")
    ap.add_argument("--data", help="dia DD/MM/AAAA (padrão: ontem)")
    ap.add_argument("--ate", help="último dia DD/MM/AAAA (um dia por vez)")
    ap.add_argument("--por-vendas", action="store_true",
                    help="filtra pelo Período de Vendas em vez do Período de Pagamento")
    ap.add_argument("--pasta", default=str(PASTA.parent / "PagamentosAjustes"), help="onde salvar os TXT")
    ap.add_argument("--env", help="arquivo .env com VIEW_USUARIO/VIEW_SENHA")
    ap.add_argument("--refazer", action="store_true", help="baixa de novo mesmo se já existir")
    args = ap.parse_args()

    ini = data_br(args.data) if args.data else dt.date.today() - dt.timedelta(days=1)
    fim = data_br(args.ate) if args.ate else ini
    if fim < ini:
        sys.exit("--ate é antes de --data")
    dias = [ini + dt.timedelta(days=i) for i in range((fim - ini).days + 1)]
    if args.env:
        env = Path(args.env)
    else:
        candidatos = [Path(os.environ["BOAVISTA_ENV"])] if os.environ.get("BOAVISTA_ENV") else []
        candidatos += [PASTA / ".env", PASTA.parent / ".env",
                       Path(r"C:\Users\e_zan\OneDrive\Estancia\consinco_acesso\.env")]
        env = next((c for c in candidatos if c.exists()), candidatos[-1])
    sys.exit(executar(ler_env(env), dias, Path(args.pasta), args.refazer, args.por_vendas))


if __name__ == "__main__":
    main()
