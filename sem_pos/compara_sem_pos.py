"""
Compara, por dia, os TXT Sem POS baixados por operadora (SEMPOS_<OP>_<DDMMAAAA>.TXT)
com o TXT baixado com Op. de Cartões = TODAS (SEMPOS_TODAS_<DDMMAAAA>.TXT).

Para cada dia: linhas e valor bruto (col. 12) de cada operadora, soma das operadoras,
o arquivo TODAS e as diferenças. Também compara linha a linha (texto da linha) e lista
o que está só num lado.

Uso:
  python compara_sem_pos.py --individual "C:\\...\\SemPOS" --todas "C:\\...\\SemPOS_Todas"
         --data 01/12/2026 --ate 15/12/2026
Saída: <pasta todas>\\comparacao_sem_pos_<ini>_a_<fim>.txt  e  .csv (um registro por dia)
"""
import argparse
import csv
import datetime as dt
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path


def brl(v):
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def ler(arq: Path):
    linhas = [l.rstrip("\r") for l in arq.read_text(encoding="utf-8", errors="replace").split("\n") if l.strip()]
    total = Decimal("0")
    for l in linhas:
        try:
            total += Decimal(l.split("|")[11])
        except Exception:
            pass
    return linhas, total


def valor(l):
    try:
        return Decimal(l.split("|")[11])
    except Exception:
        return Decimal("0")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--individual", required=True)
    ap.add_argument("--todas", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--ate", required=True)
    a = ap.parse_args()
    ind, tod = Path(a.individual), Path(a.todas)
    ini = dt.datetime.strptime(a.data, "%d/%m/%Y").date()
    fim = dt.datetime.strptime(a.ate, "%d/%m/%Y").date()
    rx = re.compile(r"^SEMPOS_([A-Z0-9]+)_(\d{8})\.TXT$", re.I)

    out = [f"Comparação Sem POS: soma das operadoras (individual) x Op. de Cartões = TODAS",
           f"Período de vendas {ini:%d/%m/%Y} a {fim:%d/%m/%Y}   Gerado em {dt.datetime.now():%d/%m/%Y %H:%M}",
           f"Individual: {ind}", f"TODAS:      {tod}", ""]
    regs = []
    g = Counter()
    gv = {"ind": Decimal("0"), "tod": Decimal("0")}
    dia = ini
    while dia <= fim:
        d8 = dia.strftime("%d%m%Y")
        ops = sorted(f for f in ind.glob(f"SEMPOS_*_{d8}.TXT")
                     if rx.match(f.name) and rx.match(f.name).group(1).upper() != "TODAS")
        arq_t = tod / f"SEMPOS_TODAS_{d8}.TXT"
        out.append(f"===== {dia:%d/%m/%Y} " + "=" * 60)
        c_ind = Counter()
        v_ind = Decimal("0")
        for f in ops:
            ls, v = ler(f)
            c_ind.update(ls)
            v_ind += v
            out.append(f"   {rx.match(f.name).group(1):<14} {len(ls):>7} linhas  {brl(v):>18}")
        n_ind = sum(c_ind.values())
        out.append(f"   {'SOMA OPERAD.':<14} {n_ind:>7} linhas  {brl(v_ind):>18}")
        if arq_t.exists():
            ls_t, v_t = ler(arq_t)
            c_t = Counter(ls_t)
            n_t = len(ls_t)
            out.append(f"   {'TODAS':<14} {n_t:>7} linhas  {brl(v_t):>18}")
            so_ind = c_ind - c_t
            so_tod = c_t - c_ind
            dl, dv = n_t - n_ind, v_t - v_ind
            ok = not so_ind and not so_tod
            out.append(f"   DIFERENÇA (TODAS - soma): {dl:+} linhas, {brl(dv)}  ->  "
                       + ("OK, arquivos batem linha a linha" if ok else "DIVERGENTE"))
            for nome, cont in (("só nos individuais", so_ind), ("só no TODAS", so_tod)):
                if cont:
                    n = sum(cont.values())
                    v = sum(valor(l) * q for l, q in cont.items())
                    out.append(f"   {n} linha(s) {nome}, {brl(v)}:")
                    for l, q in list(cont.items())[:20]:
                        out.append(f"      {q}x {l}")
                    if len(cont) > 20:
                        out.append(f"      ... mais {len(cont) - 20} linhas diferentes")
            situ = "OK" if ok else "DIVERGENTE"
            regs.append([f"{dia:%d/%m/%Y}", len(ops), n_ind, f"{v_ind:.2f}", n_t, f"{v_t:.2f}", dl, f"{dv:.2f}",
                         sum(so_ind.values()), sum(so_tod.values()), situ])
            g["ind"] += n_ind; g["tod"] += n_t; gv["ind"] += v_ind; gv["tod"] += v_t
            g[situ] += 1
        else:
            out.append("   TODAS: arquivo não existe (View sem resultado ou não baixado)")
            situ = "SEM TODAS" if ops else "SEM ARQUIVOS"
            regs.append([f"{dia:%d/%m/%Y}", len(ops), n_ind, f"{v_ind:.2f}", 0, "0.00", -n_ind,
                         f"{-v_ind:.2f}", "", "", situ])
            g["ind"] += n_ind; gv["ind"] += v_ind
            g[situ] += 1
        out.append("")
        dia += dt.timedelta(days=1)

    out += ["===== RESUMO " + "=" * 60,
            f"{'Dia':<11}{'Ops':>4}{'Linhas ind.':>12}{'Valor ind.':>18}{'Linhas TODAS':>13}{'Valor TODAS':>18}"
            f"{'Dif. lin.':>10}{'Dif. valor':>16}  Situação"]
    for r in regs:
        out.append(f"{r[0]:<11}{r[1]:>4}{r[2]:>12}{brl(Decimal(r[3])):>18}{r[4]:>13}{brl(Decimal(r[5])):>18}"
                   f"{r[6]:>+10}{brl(Decimal(r[7])):>16}  {r[10]}")
    out.append(f"{'TOTAL':<15}{g['ind']:>12}{brl(gv['ind']):>18}{g['tod']:>13}{brl(gv['tod']):>18}"
               f"{g['tod'] - g['ind']:>+10}{brl(gv['tod'] - gv['ind']):>16}")
    out.append("")
    out.append("Dias OK: %d | divergentes: %d | sem arquivo TODAS: %d" % (g["OK"], g["DIVERGENTE"], g["SEM TODAS"]))
    nome = f"comparacao_sem_pos_{ini:%d%m%Y}_a_{fim:%d%m%Y}"
    (tod / f"{nome}.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
    with open(tod / f"{nome}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["dia", "operadoras", "linhas_individual", "valor_individual", "linhas_todas", "valor_todas",
                    "dif_linhas", "dif_valor", "linhas_so_individual", "linhas_so_todas", "situacao"])
        w.writerows(regs)
    print("\n".join(out))
    print(f"\nRelatório: {tod / (nome + '.txt')}")


if __name__ == "__main__":
    main()
