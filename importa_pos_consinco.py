"""
RASCUNHO - Importa no Consinco os TXT de vendas POS baixados do View (Boa Vista),
repetindo as mesmas chamadas PL/SQL que a tela TSN00008 > Importação faz
(capturadas pelo SQL Monitor em 13/12/2026).

Antes de usar no dia a dia: testar com um único dia ainda não importado
e conferir na tela TSN00008 (Conciliação de transações de cartão POS).

Conexão: usa o MESMO .env do projeto consinco_acesso (mesmas chaves do
conferencia_banco.py), sem senha no código nem no chat:
  ORACLE_HOST / ORACLE_PORT (1521) / ORACLE_SERVICE (ou ORACLE_SID)
  ORACLE_USER / ORACLE_PASSWORD   (ou ORACLE_DSN / ORACLE_USUARIO / ORACLE_SENHA)
  ORACLE_THICK=1 + ORACLE_CLIENT_DIR  (só se o banco exigir Instant Client)

Uso (pip install oracledb):
  python importa_pos_consinco.py "C:\\Users\\e_zan\\Downloads\\BoaVista" --simular
  python importa_pos_consinco.py "C:\\Users\\e_zan\\Downloads\\BoaVista" --executar
  --env caminho\\.env   (padrão: C:\\Users\\e_zan\\OneDrive\\Estancia\\consinco_acesso\\.env)
"""
import argparse
import os
import re
import sys
from pathlib import Path

import oracledb

def _env_padrao() -> Path:
    # 1) variável BOAVISTA_ENV  2) .env na pasta do script (servidor)  3) .env do consinco_acesso (notebook)
    if os.environ.get("BOAVISTA_ENV"):
        return Path(os.environ["BOAVISTA_ENV"])
    local = Path(__file__).resolve().parent / ".env"
    if local.exists():
        return local
    return Path(r"C:\Users\e_zan\OneDrive\Estancia\consinco_acesso\.env")


ENV_PADRAO = _env_padrao()


def ler_env(caminho: Path) -> dict:
    cfg = {}
    if caminho.exists():
        for linha in caminho.read_text(encoding="utf-8-sig").splitlines():
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                k, v = linha.split("=", 1)
                cfg[k.strip()] = v.strip().strip('"').strip("'")
    for k, v in os.environ.items():      # variável de ambiente tem prioridade
        if k.startswith("ORACLE_"):
            cfg[k] = v
    return cfg


def conectar(cfg: dict):
    def p(*nomes):
        for n in nomes:
            if (cfg.get(n) or "").strip():
                return cfg[n].strip()
        return ""
    usuario = p("ORACLE_USER", "ORACLE_USUARIO")
    senha = p("ORACLE_PASSWORD", "ORACLE_SENHA")
    dsn = p("ORACLE_DSN")
    if not dsn:
        host, porta = p("ORACLE_HOST"), p("ORACLE_PORT") or "1521"
        if p("ORACLE_SERVICE"):
            dsn = f"{host}:{porta}/{p('ORACLE_SERVICE')}"
        elif p("ORACLE_SID"):
            dsn = (f"(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST={host})(PORT={porta}))"
                   f"(CONNECT_DATA=(SID={p('ORACLE_SID')})))")
    if not (usuario and senha and dsn):
        sys.exit("Faltam ORACLE_* no .env (host/serviço, usuário e senha do banco).")
    if p("ORACLE_THICK") == "1":
        oracledb.init_oracle_client(lib_dir=p("ORACLE_CLIENT_DIR") or None)
    return oracledb.connect(user=usuario, password=senha, dsn=dsn)

USUARIO_CONSINCO = "EZANOTTA"   # vsc5UsrCod visto no log
LAYOUT = "POS"                  # FIP_GRAVANEXXERAPOS psLayout
TIPO_ARQUIVO = "P"              # FIP_INSERELINHAARQUIVO psTipoArquivo
ORIGEM = 3                      # FIP_CONSISTELINHASARQUIVO pnOrigem
EMPRESA_MAE = 1                 # FIP_INCLUIMOVIMENTOPOS pnNroEmpresaMae
PADRAO_NOME = re.compile(r"^EEXTRATO_\d{8}_\d{8}_POS\.TXT$", re.IGNORECASE)
CONTROLE = "importados.txt"     # registro local dos arquivos já importados


def data_do_nome(nome):
    # EEXTRATO_DDMMAAAA_DDMMAAAA_POS.TXT -> date
    from datetime import date
    d = nome[9:17]
    return date(int(d[4:8]), int(d[2:4]), int(d[0:2]))


def qtd_no_consinco(cur, dia):
    # Conferido em 13/12/2026: 01/12 importado gerou 18 linhas / R$ 1.534,79 aqui
    cur.execute("SELECT COUNT(*) FROM fi_tsncartaotranspos "
                "WHERE dtamovimento = :d AND nroempresa IS NOT NULL", d=dia)
    return cur.fetchone()[0]


def ja_importado(cur, nome, pasta):
    controle = pasta / CONTROLE
    if controle.exists() and nome in controle.read_text(encoding="utf-8").split():
        return True
    return qtd_no_consinco(cur, data_do_nome(nome)) > 0


def importar(conn, arquivo: Path, simular: bool):
    nome = arquivo.name
    linhas = [l.rstrip("\r\n") for l in arquivo.read_text(encoding="utf-8").splitlines()]
    linhas = [l for l in linhas if l.strip()]
    print(f"{nome}: {len(linhas)} linhas", flush=True)
    if simular:
        return {"nro_proc": None, "dta": None, "linhas": len(linhas)}

    cur = conn.cursor()
    cur.execute("ALTER SESSION SET NLS_NUMERIC_CHARACTERS = '.,' NLS_DATE_FORMAT = 'DD-MON-RR'")

    seq = cur.var(oracledb.NUMBER)
    seq.setvalue(0, None)
    cur.callproc("PKG_FINANCEIRO.FIP_BUSCASEQFI", [seq])
    nro_proc = int(seq.getvalue())   # sequência S_FINANCEIRO; a tela faz o mesmo antes da importação

    # Grava em MRLX_PDVIMPORTACAO; a linha 1 passa por FIF_LIMPALINHA, então começa em 1
    for i, linha in enumerate(linhas, start=1):
        cur.callproc("PKG_FINEXXERATITCARTAO.FIP_INSERELINHAARQUIVO",
                     [nome, linha, i, TIPO_ARQUIVO, USUARIO_CONSINCO])

    cur.callproc("PKG_FINEXXERATITCARTAO.FIP_GRAVANEXXERAPOS",
                 [USUARIO_CONSINCO, LAYOUT, nome, nro_proc])
    conn.commit()
    cur.callproc("PKG_FITITULONSU.FIP_BUSCANROEMPRESA", [USUARIO_CONSINCO, nro_proc])
    conn.commit()
    cur.callproc("PKG_FITITULONSU.FIP_CONSISTELINHASARQUIVO", [USUARIO_CONSINCO, ORIGEM, nro_proc])
    conn.commit()

    cur.execute("SELECT MAX(TRUNC(dtamovimento)) FROM fi_baixacartaotransacao "
                "WHERE nroprocessamento = :n", n=nro_proc)
    dta = cur.fetchone()[0]
    if dta is None:
        raise RuntimeError(f"{nome}: nenhuma transação gerada para o processamento {nro_proc}")
    cur.callproc("PKG_TSNINTTRANSACAOPOS.FIP_INCLUIMOVIMENTOPOS", [dta, EMPRESA_MAE])
    conn.commit()
    # FIP_INSERELINHAARQUIVO só registra log em caso de erro (não levanta exceção),
    # então conferimos o resultado final contra o número de linhas do arquivo.
    qtd = qtd_no_consinco(cur, data_do_nome(nome))
    print(f"  processamento {nro_proc}, movimento {dta:%d/%m/%Y}: "
          f"{qtd} transações no Consinco para {len(linhas)} linhas no arquivo")
    # venda parcelada vem em uma linha por parcela (mesmo NSU/autorização/CNPJ): o C5 pode guardar
    # uma transação por venda ou por linha, então aceita os dois números
    vendas = len({(c[1].strip(), c[5].strip(), c[15].strip()) for c in (l.split("|") for l in linhas) if len(c) > 15})
    if qtd not in (len(linhas), vendas):
        raise RuntimeError(f"{nome}: quantidade diferente ({qtd} no C5 x {len(linhas)} linhas / {vendas} vendas), "
                           f"conferir na tela TSN00008")
    return {"nro_proc": nro_proc, "dta": dta, "linhas": len(linhas)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pasta")
    ap.add_argument("--env", default=str(ENV_PADRAO))
    grupo = ap.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--simular", action="store_true")
    grupo.add_argument("--executar", action="store_true")
    args = ap.parse_args()

    pasta = Path(args.pasta)
    arquivos = sorted((p for p in pasta.iterdir() if PADRAO_NOME.match(p.name)),
                      key=lambda p: p.name[13:17] + p.name[11:13] + p.name[9:11])

    conn = conectar(ler_env(Path(args.env)))
    cur = conn.cursor()
    for arq in arquivos:
        if ja_importado(cur, arq.name, pasta):
            print(f"{arq.name}: já importado, pulando")
            continue
        try:
            importar(conn, arq, args.simular)
            if args.executar:
                with open(pasta / CONTROLE, "a", encoding="utf-8") as f:
                    f.write(arq.name + "\n")
        except Exception as e:
            conn.rollback()
            print(f"ERRO em {arq.name}: {e}", file=sys.stderr)
            break   # para no primeiro erro para não pular dias
    conn.close()


if __name__ == "__main__":
    main()
