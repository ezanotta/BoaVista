"""
Rotina diária completa (D-1) BoaVista POS x Caixa da Tesouraria (Consinco), para o servidor.
Faz, em ordem e NUNCA em paralelo (a importação do caixa e a do POS usam a mesma MRLX_PDVIMPORTACAO):

  1. CAIXA      importa na tesouraria os turnos FECHADOS no PDV e ainda não importados
                (PKG_NOVATESOURARIA.FIP_TSN_IMPORTACAOFRENTES, mesmos parâmetros usados em 14/12).
  2. BOAVISTA   baixa o TXT do View e importa no C5 (boavista_diario.py, o que já roda hoje).
  3. VINCULO    "script A": grava o código de movimento na venda Boa Vista (busca com zeros à esquerda,
                sem mexer no de-para Conversões) e chama a conciliação nativa FIP_ENCONTRAPOSTSN.
                Backup em BV_BKP_POS / BV_BKP_CX, lote L<loja>_<AAAAMMDD>_<HHMMSS>  -> desfaz com sql/desfazer_vinculo.sql
  4. CONCILIA   o mesmo que "Concilia Todos" + Salvar da tela Acerto do Operador, só CRC/CRD/TCK/CTD.
                Backup em BV_BKP_CONC, lote CONC_L<loja>_<AAAAMMDD>_<HHMMSS>  -> desfaz com sql/desfazer_conciliacao.sql
  5. RELATÓRIO  divergências do dia (somente leitura), PDF com senha (EMAIL_PDF_SENHA) por e-mail
                (corpo sem valores em R$) e status no Discord e no Telegram (notificar.py).

Regras: só mexe em turno NÃO acertado; cada dia/loja é um lote com COMMIT próprio (erro desfaz só aquele
dia/loja); loja fechada aos domingos (BV_FECHADAS_DOMINGO, padrão 4) não gera alerta de "sem caixa".

Uso (no servidor, em D:\\Scripts\\BoaVista):
  .\\.venv\\Scripts\\python.exe rotina_diaria.py --simular            (NADA é gravado; mostra o que faria)
  .\\.venv\\Scripts\\python.exe rotina_diaria.py                      (executa D-1, olhando pendências dos 3 últimos dias)
  .\\.venv\\Scripts\\python.exe rotina_diaria.py --data 13/12/2026 --dias 1
  .\\.venv\\Scripts\\python.exe rotina_diaria.py --etapas caixa,boavista --simular
  --sem-aviso  (não manda Discord/Telegram/e-mail)   --sem-download (usa o TXT que já está na pasta)

.env (opcionais): BV_LOJAS=1,2,4,6  BV_FECHADAS_DOMINGO=4  BV_USUARIO=EZANOTTA  BV_SEQUSUARIO=127
                  BV_EMPRESA_MAE=1  BV_SOFTPDV=ACRUX-PDV  BV_SCHEMA_BKP= (dono das tabelas BV_BKP_*, se não for o do login)
"""
import argparse
import csv
import datetime as dt
import os
import sys
import time
import traceback
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import oracledb

import boavista_diario as bvd
import notificar
from importa_pos_consinco import ENV_PADRAO, conectar, ler_env

PASTA = Path(__file__).resolve().parent
PASTA_REL = PASTA / "relatorios"
TRAVA = PASTA / "rotina.lock"
ETAPAS = ("caixa", "boavista", "vinculo", "concilia")
NOME_ETAPA = {"caixa": "1. Importação do caixa (turnos fechados)",
              "boavista": "2. Download View + importação POS",
              "vinculo": "3. Vínculo venda Boa Vista x caixa (script A)",
              "concilia": "4. Conciliação de cartões (Concilia Todos)"}
LOJAS_NOME = bvd.LOJAS


def D(v):
    if v is None:
        return Decimal(0)
    if isinstance(v, Decimal):
        return v
    return Decimal(str(round(float(v), 2)))


def brl(v):
    return f"{D(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def nome_loja(l):
    if isinstance(l, str) and not l.strip().isdigit():
        return l          # já vem com o nome (ex.: "02 CENTRO" do boavista_diario)
    return LOJAS_NOME.get(int(l), f"loja {l}")


class Etapa:
    def __init__(self, chave):
        self.chave, self.nome = chave, NOME_ETAPA[chave]
        self.status = "não executada"
        self.linhas = []   # dicts: dia, loja, acao, qtd, valor, lote, situacao, obs
        self.msgs = []

    def add(self, dia, loja, acao, qtd=None, valor=None, lote="", situacao="OK", obs=""):
        self.linhas.append({"dia": dia, "loja": loja, "acao": acao, "qtd": qtd, "valor": valor,
                            "lote": lote, "situacao": situacao, "obs": obs})


class Rotina:
    def __init__(self, cfg, args):
        self.cfg, self.args = cfg, args
        self.simular = args.simular
        self.inicio = dt.datetime.now()
        self.carimbo = self.inicio.strftime("%H%M%S")
        self.ate = (dt.datetime.strptime(args.data, "%d/%m/%Y").date() if args.data
                    else dt.date.today() - dt.timedelta(days=1))
        self.de = self.ate - dt.timedelta(days=max(args.dias, 1) - 1)
        self.dias = [self.de + dt.timedelta(days=i) for i in range((self.ate - self.de).days + 1)]
        self.lojas = [int(x) for x in (cfg.get("BV_LOJAS") or "1,2,4,6").replace(";", ",").split(",") if x.strip()]
        self.fechadas_dom = {int(x) for x in (cfg.get("BV_FECHADAS_DOMINGO") or "4").replace(";", ",").split(",")
                             if x.strip()}
        self.usuario = (cfg.get("BV_USUARIO") or "EZANOTTA").strip()
        self.sequsu = int(cfg.get("BV_SEQUSUARIO") or 127)
        self.mae = int(cfg.get("BV_EMPRESA_MAE") or 1)
        self.softpdv = (cfg.get("BV_SOFTPDV") or "ACRUX-PDV").strip()
        sch = (cfg.get("BV_SCHEMA_BKP") or "").strip().upper()
        self.bkp = f"{sch}." if sch else ""
        self.etapas = {k: Etapa(k) for k in ETAPAS}
        self.log_linhas = []
        self.erro_geral = None
        self.div = {}        # divergências (somente leitura) para PDF/avisos
        self.conn = None

    # ------------------------------------------------------------------ util
    def log(self, msg):
        linha = f"{dt.datetime.now():%d/%m/%Y %H:%M:%S}  {bvd.sem_token(msg)}"
        print(linha, flush=True)
        self.log_linhas.append(linha)

    @property
    def in_lojas(self):
        return ", ".join(str(int(l)) for l in self.lojas)

    def fechada(self, loja, dia):
        return dia.weekday() == 6 and int(loja) in self.fechadas_dom

    def q(self, sql, **b):
        cur = self.conn.cursor()
        cur.execute(sql, **b)
        cols = [c[0].lower() for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def lote_livre(self, tabela, lote):
        n = self.q(f"SELECT COUNT(*) n FROM {self.bkp}{tabela} WHERE bkp_lote = :l", l=lote)[0]["n"]
        return n == 0

    # ------------------------------------------------------------------ pré-checagem
    def checar(self):
        u = self.q("SELECT USER u FROM dual")[0]["u"]
        self.log(f"Oracle: conectado como {u}")
        dono = self.bkp.rstrip(".") or u
        tem = {r["table_name"] for r in self.q(
            "SELECT table_name FROM all_tables WHERE owner = :o AND table_name IN "
            "('BV_BKP_POS', 'BV_BKP_CX', 'BV_BKP_CONC')", o=dono)}
        falta = {"BV_BKP_POS", "BV_BKP_CX", "BV_BKP_CONC"} - tem
        if falta:
            msg = (f"tabelas de backup não encontradas no esquema {dono}: {', '.join(sorted(falta))} "
                   f"(rode sql/criar_tabelas_backup.sql ou ajuste BV_SCHEMA_BKP no .env)")
            if self.simular:
                self.log("ATENÇÃO: " + msg + " - na execução real as etapas 3 e 4 não rodariam")
            else:
                raise RuntimeError(msg)

    # ------------------------------------------------------------------ 1. CAIXA
    SQL_TURNOS_PEND = """
        SELECT TRUNC(b.dtaabertura) dia, b.nroempresa loja, b.nrocheckout pdv, b.seqturno turno,
               b.seqoperador operador
          FROM mfl_financeiro b
         WHERE b.dtaabertura >= :de AND b.dtaabertura < :ate + 1
           AND b.nroempresa IN ({lojas})
           AND b.tipoevento = 'F' AND b.seqturno > 0 AND b.seqoperador != 0
           AND NOT EXISTS (SELECT 1 FROM fi_tsmovtooperador z
                            WHERE z.codoperador = b.seqoperador AND z.nropdv = b.nrocheckout
                              AND z.nroempresa = b.nroempresa AND z.dtamovimento = b.dtaabertura
                              AND z.nroturno = b.seqturno)
         GROUP BY TRUNC(b.dtaabertura), b.nroempresa, b.nrocheckout, b.seqturno, b.seqoperador
         ORDER BY 2, 1, 3, 4"""

    def turnos_pendentes(self, de, ate):
        grupos = defaultdict(list)
        for r in self.q(self.SQL_TURNOS_PEND.format(lojas=self.in_lojas), de=de, ate=ate):
            grupos[(r["dia"].date(), int(r["loja"]))].append((r["pdv"], r["turno"], r["operador"]))
        return grupos

    def etapa_caixa(self):
        E = self.etapas["caixa"]
        pend = self.turnos_pendentes(self.de, self.ate)
        if not pend:
            E.msgs.append("0 turno(s) fechado(s) pendente(s) de importação: caixa em dia no período.")
        falhas = 0
        for (dia, loja), turnos in sorted(pend.items(), key=lambda x: (x[0][1], x[0][0])):
            if self.simular:
                E.add(dia, loja, "importaria turnos", len(turnos), situacao="simulação")
                self.log(f"[caixa] {dia:%d/%m} loja {loja}: {len(turnos)} turno(s) fechado(s) seriam importados")
                continue
            cur = self.conn.cursor()
            suc = cur.var(oracledb.NUMBER)
            err = cur.var(str, 4000)
            try:
                cur.execute("""
                    DECLARE vsPDVs VARCHAR2(4000);
                    BEGIN
                      SELECT LISTAGG(nrocheckout, ', ') WITHIN GROUP (ORDER BY nrocheckout)
                        INTO vsPDVs FROM mfl_checkout WHERE nroempresa = :loja;
                      PKG_NOVATESOURARIA.FIP_TSN_IMPORTACAOFRENTES(
                          :dia, vsPDVs, :loja, :mae, :usu, 'N', 'N', :soft, 'JOB', :suc, :err);
                    END;""", loja=loja, dia=dia, mae=self.mae, usu=self.usuario, soft=self.softpdv,
                            suc=suc, err=err)
                ok = (suc.getvalue() or 0) == 1
                if ok:
                    self.conn.commit()
                else:
                    self.conn.rollback()
            except Exception as e:
                self.conn.rollback()
                ok, err = False, None
                msg_erro = str(e).splitlines()[0][:200]
            else:
                msg_erro = (err.getvalue() or "")[:200]
            depois = self.turnos_pendentes(dia, dia).get((dia, loja), [])
            importados = [t for t in turnos if t not in depois]
            linhas, valor = self.resumo_turnos(dia, loja, importados)
            if ok:
                sit = "OK" if not depois else "ATENÇÃO"
                obs = f"{len(depois)} turno(s) ainda pendente(s)" if depois else ""
                E.add(dia, loja, "turnos importados", len(importados), valor, situacao=sit,
                      obs=(f"{linhas} lançamentos " + obs).strip())
                self.log(f"[caixa] {dia:%d/%m} loja {loja}: {len(importados)} turno(s), {linhas} lançamentos importados"
                         + (f"; {obs}" if obs else ""))
                self.historico("caixa", dia, loja, "", len(importados), valor, sit,
                               "turnos " + " ".join(f"{p}/{t}/{o}" for p, t, o in importados))
            else:
                falhas += 1
                E.add(dia, loja, "ERRO na importação (ROLLBACK)", len(turnos), situacao="FALHA", obs=msg_erro)
                self.log(f"[caixa] {dia:%d/%m} loja {loja}: ERRO, desfeito (ROLLBACK): {msg_erro}")
                self.historico("caixa", dia, loja, "", 0, 0, "FALHA", msg_erro)
        E.status = ("SIMULAÇÃO" if self.simular else "FALHA" if falhas else
                    "ATENÇÃO" if any(l["situacao"] != "OK" for l in E.linhas) else "OK")

    def resumo_turnos(self, dia, loja, turnos):
        if not turnos:
            return 0, Decimal(0)
        rows = self.q("""SELECT a.nropdv pdv, a.nroturno turno, a.codoperador operador, COUNT(*) n, SUM(a.valor) v
                           FROM fi_tsmovtoopedetalhe a
                          WHERE a.dtamovimento = :d AND a.nroempresa = :l
                          GROUP BY a.nropdv, a.nroturno, a.codoperador""", d=dia, l=loja)
        alvo = set(turnos)
        n = sum(r["n"] for r in rows if (r["pdv"], r["turno"], r["operador"]) in alvo)
        v = sum(D(r["v"]) for r in rows if (r["pdv"], r["turno"], r["operador"]) in alvo)
        return int(n), v

    # ------------------------------------------------------------------ 2. BOA VISTA
    def etapa_boavista(self):
        E = self.etapas["boavista"]
        ns = argparse.Namespace(simular=self.simular, sem_download=self.args.sem_download, recuperar=True,
                                forcar_sem_caixa=self.args.forcar_sem_caixa,
                                caixa_antes=self.simular and "caixa" in self.args.etapas)
        falhou = False
        for dia in self.dias:
            try:
                r = bvd.processar_dia(dia, self.cfg, self.conn, ns)
                if r is None:
                    E.add(dia, None, "já estava no C5", situacao="OK")
                    continue
            except Exception as e:
                falhou = True
                self.log(f"[boavista] {dia:%d/%m}: ERRO {str(e).splitlines()[0][:200]} - parei os dias seguintes")
                break
        for s in bvd.STATUS:
            sit = ("FALHA" if ("FALHA" in s["download"] or "FALHA" in s["c5"]) else
                   "ATENÇÃO" if "AGUARDANDO CAIXA" in s["c5"] else "OK")
            if self.simular and sit == "OK":
                sit = "simulação"
            if not s["lojas"]:
                E.add(s["dia"], None, f"View: {s['download']} | C5: {s['c5']}", situacao=sit)
            for loja, q, b, bq, bv, conf in s["lojas"]:
                E.add(s["dia"], loja, f"View: {s['download']} | C5: {s['c5']}", q, b,
                      situacao=sit if sit != "OK" else ("OK" if conf in ("OK", "simulação") else "ATENÇÃO"),
                      obs=f"C5 {bq} venda(s), {conf}")
        E.status = ("FALHA" if falhou or any(l["situacao"] == "FALHA" for l in E.linhas) else
                    "SIMULAÇÃO" if self.simular else
                    "ATENÇÃO" if any(l["situacao"] == "ATENÇÃO" for l in E.linhas) else "OK")

    # ------------------------------------------------------------------ 3. VÍNCULO (script A)
    SQL_CODIGOS = """
        SELECT v.seqtransacaopos, v.vlrtotal, v.nsu, v.tipocartao, v.rede5, v.band5, v.totparcela, v.forma,
               v.nroempresamae, v.forma_crd,
               (SELECT MAX(c.tipo) KEEP (DENSE_RANK FIRST ORDER BY NVL(c.codmovpadrao, 'N') DESC, c.parcvlrini, c.codmovimento)
                  FROM fi_tscodmovimento c
                 WHERE c.nroempresamae = v.nroempresamae AND NVL(c.status, 'N') = 'S'
                   AND c.tipo IN ('CRC', 'CRD', 'TCK') AND c.nroformapagto = v.forma
                   AND c.codredetef = v.rede5 AND c.codbandeiratef = v.band5
                   AND NVL(v.totparcela, 1) BETWEEN NVL(c.parcvlrini, NVL(v.totparcela, 1))
                                                AND NVL(c.parcvlrfim, NVL(v.totparcela, 1))
                   AND c.idcarteira IS NULL AND c.tipocarteira IS NULL
                   AND NVL(c.indbuscaporcnpj, 'N') = 'N') tipo,
               (SELECT MAX(c.codmovimento) KEEP (DENSE_RANK FIRST ORDER BY NVL(c.codmovpadrao, 'N') DESC, c.parcvlrini, c.codmovimento)
                  FROM fi_tscodmovimento c
                 WHERE c.nroempresamae = v.nroempresamae AND NVL(c.status, 'N') = 'S'
                   AND c.tipo IN ('CRC', 'CRD', 'TCK') AND c.nroformapagto = v.forma
                   AND c.codredetef = v.rede5 AND c.codbandeiratef = v.band5
                   AND NVL(v.totparcela, 1) BETWEEN NVL(c.parcvlrini, NVL(v.totparcela, 1))
                                                AND NVL(c.parcvlrfim, NVL(v.totparcela, 1))
                   AND c.idcarteira IS NULL AND c.tipocarteira IS NULL
                   AND NVL(c.indbuscaporcnpj, 'N') = 'N') cod
          FROM (SELECT p.seqtransacaopos, p.nroempresamae, p.vlrtotal, p.nsu, p.tipocartao, p.totparcela,
                       LPAD(p.redeconvertida, 5, '0') rede5, LPAD(p.bandeiraconv, 5, '0') band5,
                       CASE p.tipocartao WHEN 'CRD' THEN TO_NUMBER(r.nroformapagtocrd)
                                         WHEN 'TCK' THEN TO_NUMBER(r.nroformapagtotck)
                                         ELSE TO_NUMBER(r.nroformapagtocrc) END forma,
                       TO_NUMBER(r.nroformapagtocrd) forma_crd
                  FROM fi_tsncartaotranspos p
                  JOIN fi_tsparamretornopos r ON r.nroempresamae = p.nroempresamae
                 WHERE p.dtamovimento = :d AND p.nroempresa = :l
                   AND p.codmovimento IS NULL AND p.seqdetalhe IS NULL AND p.status IN ('I', 'R')) v"""

    # Voucher (Visa/Master/Elo Voucher) que a Boa Vista manda como CRÉDITO: o cadastro só tem o código de voucher
    # como DÉBITO (109 Visa, 107 Master, 108 Elo Voucher). Decisão do Zanotta em 14/12/2026: ajustar no script,
    # sem mexer no cadastro nem no de-para (BV_VOUCHER_BANDEIRAS, padrão 01401,01402,01403).
    SQL_LOOKUP = """
        SELECT MAX(c.tipo) KEEP (DENSE_RANK FIRST ORDER BY NVL(c.codmovpadrao, 'N') DESC, c.parcvlrini, c.codmovimento) tipo,
               MAX(c.codmovimento) KEEP (DENSE_RANK FIRST ORDER BY NVL(c.codmovpadrao, 'N') DESC, c.parcvlrini, c.codmovimento) cod
          FROM fi_tscodmovimento c
         WHERE c.nroempresamae = :mae AND NVL(c.status, 'N') = 'S'
           AND c.tipo IN ('CRC', 'CRD', 'TCK') AND c.nroformapagto = :forma
           AND c.codredetef = :rede5 AND c.codbandeiratef = :band5
           AND NVL(:parc, 1) BETWEEN NVL(c.parcvlrini, NVL(:parc, 1)) AND NVL(c.parcvlrfim, NVL(:parc, 1))
           AND c.idcarteira IS NULL AND c.tipocarteira IS NULL
           AND NVL(c.indbuscaporcnpj, 'N') = 'N'"""

    def ajusta_voucher(self, vendas):
        """Venda de bandeira voucher sem código: tenta o código de voucher do cadastro (forma de débito)."""
        vouchers = {x.strip().zfill(5) for x in (self.cfg.get("BV_VOUCHER_BANDEIRAS") or "01401,01402,01403").split(",")
                    if x.strip()}
        n = 0
        for v in vendas:
            if v["cod"] is None and v["band5"] in vouchers and v["forma_crd"] is not None:
                r = self.q(self.SQL_LOOKUP, mae=v["nroempresamae"], forma=v["forma_crd"], rede5=v["rede5"],
                           band5=v["band5"], parc=v["totparcela"])[0]
                if r["cod"] is not None:
                    v["tipo"], v["cod"], v["forma"] = r["tipo"], r["cod"], v["forma_crd"]
                    v["voucher"] = True
                    n += 1
        return n

    SQL_CX_LIVRE = """
        SELECT a.valor
          FROM fi_tsmovtoopedetalhe a
          JOIN fi_tsmovtooperador z
            ON z.codoperador = a.codoperador AND z.nropdv = a.nropdv AND z.nroempresa = a.nroempresa
           AND z.dtamovimento = a.dtamovimento AND z.nroturno = a.nroturno
         WHERE a.dtamovimento = :d AND a.nroempresa = :l AND a.tipo = 'OUT'
           AND NVL(z.acertado, 'N') <> 'S'
           AND EXISTS (SELECT 1 FROM fi_tsparamretposcodmov x
                        WHERE x.nroempresamae = a.nroempresamae AND x.codmovimentopos = a.codmovimento)
           AND NOT EXISTS (SELECT 1 FROM fi_tsncartaotranspos p WHERE p.seqdetalhe = a.seqdetalhe)"""

    def etapa_vinculo(self):
        E = self.etapas["vinculo"]
        dias = self.q(f"""
            SELECT p.dtamovimento dia, p.nroempresa loja,
                   SUM(CASE WHEN p.codmovimento IS NULL AND p.seqdetalhe IS NULL AND p.status IN ('I','R') THEN 1 ELSE 0 END) sem_cod,
                   SUM(CASE WHEN p.status IN ('P','G') AND p.seqdetalhe IS NULL THEN 1 ELSE 0 END) p_livre
              FROM fi_tsncartaotranspos p
             WHERE p.dtamovimento >= :de AND p.dtamovimento < :ate + 1 AND p.nroempresa IN ({self.in_lojas})
             GROUP BY p.dtamovimento, p.nroempresa ORDER BY 2, 1""", de=self.de, ate=self.ate)
        falhas = 0
        for r in dias:
            dia, loja = r["dia"].date(), int(r["loja"])
            if not r["sem_cod"] and not r["p_livre"]:
                continue
            caixas = self.q("""SELECT COUNT(*) n, SUM(CASE WHEN NVL(acertado,'N') <> 'S' THEN 1 ELSE 0 END) abertos
                                 FROM fi_tsmovtooperador WHERE dtamovimento = :d AND nroempresa = :l""", d=dia, l=loja)[0]
            if not caixas["n"]:
                E.add(dia, loja, "aguardando caixa", int(r["sem_cod"] + r["p_livre"]), situacao="ATENÇÃO",
                      obs="caixa do dia ainda não está na tesouraria")
                continue
            if not caixas["abertos"]:
                E.add(dia, loja, "não vinculado", int(r["sem_cod"] + r["p_livre"]), situacao="ATENÇÃO",
                      obs="todos os turnos já acertados (só mexe em turno aberto)")
                continue
            vendas = self.q(self.SQL_CODIGOS, d=dia, l=loja)
            nvch = self.ajusta_voucher(vendas)
            com = [v for v in vendas if v["cod"] is not None]
            sem = [v for v in vendas if v["cod"] is None]
            livres = self.q("SELECT p.vlrtotal FROM fi_tsncartaotranspos p WHERE p.dtamovimento = :d "
                            "AND p.nroempresa = :l AND p.status IN ('P','G') AND p.seqdetalhe IS NULL", d=dia, l=loja)
            cx = Counter(D(x["valor"]) for x in self.q(self.SQL_CX_LIVRE, d=dia, l=loja))
            estimativa = 0
            for v in [*com, *livres]:
                k = D(v["vlrtotal"])
                if cx[k] > 0:
                    cx[k] -= 1
                    estimativa += 1
            if not com and not estimativa:
                if sem:
                    E.add(dia, loja, "sem código de movimento", len(sem),
                          sum(D(v["vlrtotal"]) for v in sem), situacao="ATENÇÃO",
                          obs="rede/bandeira sem código no cadastro (ver divergências)")
                continue
            if self.simular:
                E.add(dia, loja, "gravaria código e vincularia", len(com), sum(D(v["vlrtotal"]) for v in com),
                      situacao="simulação",
                      obs=f"~{estimativa} vínculo(s) por valor (estimativa); {nvch} voucher como crédito; {len(sem)} sem código")
                self.log(f"[vinculo] {dia:%d/%m} loja {loja}: {len(com)} com código, {len(sem)} sem código, "
                         f"~{estimativa} vínculo(s) estimado(s)")
                continue
            lote = f"L{loja}_{dia:%Y%m%d}_{self.carimbo}"
            try:
                if not self.lote_livre("bv_bkp_pos", lote):
                    raise RuntimeError(f"lote {lote} já existe no backup")
                cur = self.conn.cursor()
                cur.execute(f"""INSERT INTO {self.bkp}bv_bkp_pos SELECT :lote, SYSDATE, p.* FROM fi_tsncartaotranspos p
                                 WHERE p.dtamovimento = :d AND p.nroempresa = :l""", lote=lote, d=dia, l=loja)
                cur.execute(f"""INSERT INTO {self.bkp}bv_bkp_cx SELECT :lote, SYSDATE, a.* FROM fi_tsmovtoopedetalhe a
                                 WHERE a.dtamovimento = :d AND a.nroempresa = :l AND a.tipo = 'OUT'
                                   AND EXISTS (SELECT 1 FROM fi_tsparamretposcodmov x
                                                WHERE x.nroempresamae = a.nroempresamae
                                                  AND x.codmovimentopos = a.codmovimento)""", lote=lote, d=dia, l=loja)
                gravadas = 0
                for v in com:
                    cur.execute("""UPDATE fi_tsncartaotranspos
                                      SET status = 'P', tipo = :tipo, codmovimento = :cod, nroformapagto = :forma,
                                          motivorejeicao = NULL, formavinculocodmov = 'M',
                                          redeconvertida = :rede5, bandeiraconv = :band5,
                                          dtahoraalteracao = SYSDATE, sequsualteracao = :usu
                                    WHERE seqtransacaopos = :seq AND codmovimento IS NULL AND seqdetalhe IS NULL""",
                                tipo=v["tipo"], cod=v["cod"], forma=v["forma"], rede5=v["rede5"], band5=v["band5"],
                                usu=self.sequsu, seq=v["seqtransacaopos"])
                    gravadas += cur.rowcount
                cur.execute("BEGIN PKG_TSNINTTRANSACAOPOS.FIP_ENCONTRAPOSTSN(:d, :mae, :l, :usu, NULL, NULL); END;",
                            d=dia, mae=self.mae, l=loja, usu=self.sequsu)
                res = self.q(f"""SELECT SUM(CASE WHEN p.status = 'P' THEN 1 ELSE 0 END) p,
                                        SUM(CASE WHEN p.status = 'R' THEN 1 ELSE 0 END) r,
                                        SUM(CASE WHEN p.seqdetalhe IS NOT NULL AND b.seqdetalhe IS NULL THEN 1 ELSE 0 END) novas,
                                        SUM(CASE WHEN p.seqdetalhe IS NOT NULL AND b.seqdetalhe IS NULL THEN p.vlrtotal ELSE 0 END) vnovas
                                   FROM fi_tsncartaotranspos p
                                   LEFT JOIN {self.bkp}bv_bkp_pos b
                                     ON b.bkp_lote = :lote AND b.seqtransacaopos = p.seqtransacaopos
                                  WHERE p.dtamovimento = :d AND p.nroempresa = :l""", lote=lote, d=dia, l=loja)[0]
                self.conn.commit()
                novas = int(res["novas"] or 0)
                E.add(dia, loja, "código gravado + vínculo nativo", novas, D(res["vnovas"]), lote=lote,
                      situacao="OK" if not sem else "ATENÇÃO",
                      obs=f"{gravadas} código(s) gravado(s) ({nvch} voucher como crédito), {novas} ligada(s) ao caixa, "
                          f"{len(sem)} sem código")
                self.log(f"[vinculo] {lote}: {gravadas} código(s), {novas} ligada(s), {len(sem)} sem código")
                self.historico("vinculo", dia, loja, lote, novas, res["vnovas"], "OK",
                               f"codigos {gravadas}; sem codigo {len(sem)}")
            except Exception as e:
                self.conn.rollback()
                falhas += 1
                msg = str(e).splitlines()[0][:200]
                E.add(dia, loja, "ERRO (ROLLBACK deste dia/loja)", lote=lote, situacao="FALHA", obs=msg)
                self.log(f"[vinculo] {lote}: ERRO, desfeito (ROLLBACK): {msg}")
                self.historico("vinculo", dia, loja, lote, 0, 0, "FALHA", msg)
        if not E.linhas:
            E.msgs.append("0 venda(s) Boa Vista pendente(s) de vínculo no período"
                          + (" (na simulação, as vendas que a etapa 2 importaria ainda não estão no C5)"
                             if self.simular and "boavista" in self.args.etapas else "") + ".")
        E.status = ("SIMULAÇÃO" if self.simular else "FALHA" if falhas else
                    "ATENÇÃO" if any(l["situacao"] != "OK" for l in E.linhas) else "OK")

    # ------------------------------------------------------------------ 4. CONCILIA TODOS
    FILTRO_H1 = """
          FROM fi_tsmovtoopedetalhe a
          JOIN fi_tsmovtooperador z
            ON z.codoperador = a.codoperador AND z.nropdv = a.nropdv AND z.nroempresa = a.nroempresa
           AND z.dtamovimento = a.dtamovimento AND z.nroturno = a.nroturno
         WHERE a.tipo IN ('CRC', 'CRD', 'TCK', 'CTD')
           AND NVL(a.conciliado, 'N') = 'N' AND NVL(a.versao, 'A') = 'N'
           AND NVL(z.acertado, 'N') <> 'S'"""

    def etapa_concilia(self):
        E = self.etapas["concilia"]
        grupos = self.q(f"""SELECT a.dtamovimento dia, a.nroempresa loja, COUNT(*) n, SUM(a.valor) v,
                                   COUNT(DISTINCT a.nropdv || '-' || a.codoperador || '-' || a.nroturno) turnos
                              {self.FILTRO_H1}
                               AND a.dtamovimento >= :de AND a.dtamovimento < :ate + 1
                               AND a.nroempresa IN ({self.in_lojas})
                             GROUP BY a.dtamovimento, a.nroempresa ORDER BY 2, 1""", de=self.de, ate=self.ate)
        if not grupos:
            E.msgs.append("0 lançamento(s) de cartão pendente(s) de conciliação no período.")
        falhas = 0
        for g in grupos:
            dia, loja = g["dia"].date(), int(g["loja"])
            if self.simular:
                E.add(dia, loja, "conciliaria", int(g["n"]), D(g["v"]), situacao="simulação",
                      obs=f"{g['turnos']} turno(s)")
                self.log(f"[concilia] {dia:%d/%m} loja {loja}: {g['n']} lançamento(s) seriam conciliados")
                continue
            lote = f"CONC_L{loja}_{dia:%Y%m%d}_{self.carimbo}"
            try:
                if not self.lote_livre("bv_bkp_conc", lote):
                    raise RuntimeError(f"lote {lote} já existe no backup")
                cur = self.conn.cursor()
                cur.execute(f"""INSERT INTO {self.bkp}bv_bkp_conc (bkp_lote, bkp_data, seqdetalhe, conciliado, origem,
                                                                  usualteracao, dtaalteracao)
                                SELECT :lote, SYSDATE, a.seqdetalhe, a.conciliado, a.origem, a.usualteracao, a.dtaalteracao
                                {self.FILTRO_H1} AND a.dtamovimento = :d AND a.nroempresa = :l""",
                            lote=lote, d=dia, l=loja)
                nb = cur.rowcount
                cur.execute(f"""UPDATE fi_tsmovtoopedetalhe a
                                   SET a.conciliado = 'S', a.origem = 'A',
                                       a.usualteracao = :usu, a.dtaalteracao = TRUNC(SYSDATE)
                                 WHERE a.dtamovimento = :d AND a.nroempresa = :l AND NVL(a.conciliado, 'N') = 'N'
                                   AND a.seqdetalhe IN (SELECT b.seqdetalhe FROM {self.bkp}bv_bkp_conc b
                                                         WHERE b.bkp_lote = :lote)""",
                            usu=self.usuario, d=dia, l=loja, lote=lote)
                nu = cur.rowcount
                if nu != nb:
                    raise RuntimeError(f"backup {nb} x alteradas {nu}")
                self.conn.commit()
                E.add(dia, loja, "conciliado", nu, D(g["v"]), lote=lote, obs=f"{g['turnos']} turno(s)")
                self.log(f"[concilia] {lote}: {nu} lançamento(s)")
                self.historico("concilia", dia, loja, lote, nu, g["v"], "OK", f"turnos {g['turnos']}")
            except Exception as e:
                self.conn.rollback()
                falhas += 1
                msg = str(e).splitlines()[0][:200]
                E.add(dia, loja, "ERRO (ROLLBACK deste dia/loja)", lote=lote, situacao="FALHA", obs=msg)
                self.log(f"[concilia] {lote}: ERRO, desfeito (ROLLBACK): {msg}")
                self.historico("concilia", dia, loja, lote, 0, 0, "FALHA", msg)
        E.status = "SIMULAÇÃO" if self.simular else "FALHA" if falhas else "OK"

    # ------------------------------------------------------------------ 5. DIVERGÊNCIAS (somente leitura)
    def divergencias(self):
        b = dict(de=self.de, ate=self.ate)
        per = f"dtamovimento >= :de AND dtamovimento < :ate + 1 AND nroempresa IN ({self.in_lojas})"
        caixa = {(r["dia"].date(), int(r["loja"])): r for r in self.q(f"""
            SELECT dtamovimento dia, nroempresa loja, COUNT(*) turnos,
                   SUM(CASE WHEN NVL(acertado,'N') = 'S' THEN 1 ELSE 0 END) acertados
              FROM fi_tsmovtooperador WHERE {per} GROUP BY dtamovimento, nroempresa""", **b)}
        pos = {(r["dia"].date(), int(r["loja"])): r for r in self.q(f"""
            SELECT dtamovimento dia, nroempresa loja, COUNT(*) vendas, SUM(vlrtotal) valor,
                   SUM(CASE WHEN seqdetalhe IS NOT NULL THEN 1 ELSE 0 END) ligadas,
                   SUM(CASE WHEN seqdetalhe IS NOT NULL THEN vlrtotal ELSE 0 END) vligadas,
                   SUM(CASE WHEN seqdetalhe IS NULL AND codmovimento IS NULL THEN 1 ELSE 0 END) sem_cod
              FROM fi_tsncartaotranspos WHERE {per} GROUP BY dtamovimento, nroempresa""", **b)}
        pend_caixa = self.turnos_pendentes(self.de, self.ate)
        vendas_sobra = self.q(f"""
            SELECT p.dtamovimento dia, p.nroempresa loja, p.nsu, p.vlrtotal valor, p.status, p.tipocartao,
                   p.redeconvertida rede, p.bandeiraconv bandeira, p.totparcela parcelas, p.codmovimento
              FROM fi_tsncartaotranspos p
             WHERE p.dtamovimento >= :de AND p.dtamovimento < :ate + 1 AND p.nroempresa IN ({self.in_lojas})
               AND p.seqdetalhe IS NULL
             ORDER BY 2, 1, 4""", **b)
        caixa_sobra = self.q(f"""
            SELECT a.dtamovimento dia, a.nroempresa loja, a.codmovimento, c.descricao, a.valor, a.nropdv pdv,
                   a.codoperador operador, a.nroturno turno, a.nrocupom cupom, NVL(z.acertado, 'N') acertado
              FROM fi_tsmovtoopedetalhe a
              JOIN fi_tsmovtooperador z
                ON z.codoperador = a.codoperador AND z.nropdv = a.nropdv AND z.nroempresa = a.nroempresa
               AND z.dtamovimento = a.dtamovimento AND z.nroturno = a.nroturno
              LEFT JOIN fi_tscodmovimento c
                ON c.codmovimento = a.codmovimento AND c.nroempresamae = a.nroempresamae AND c.tipo = a.tipo
             WHERE a.dtamovimento >= :de AND a.dtamovimento < :ate + 1 AND a.nroempresa IN ({self.in_lojas})
               AND a.tipo = 'OUT'
               AND EXISTS (SELECT 1 FROM fi_tsparamretposcodmov x
                            WHERE x.nroempresamae = a.nroempresamae AND x.codmovimentopos = a.codmovimento)
               AND NOT EXISTS (SELECT 1 FROM fi_tsncartaotranspos p WHERE p.seqdetalhe = a.seqdetalhe)
             ORDER BY 2, 1, 5""", **b)
        saidas = self.q(f"""
            SELECT a.nroempresa loja, a.dtamovimento dia, a.tipo, a.codmovimento, c.descricao,
                   COUNT(*) n, SUM(a.valor) v
              FROM fi_tsmovtoopedetalhe a
              JOIN fi_tsmovtooperador z
                ON z.codoperador = a.codoperador AND z.nropdv = a.nropdv AND z.nroempresa = a.nroempresa
               AND z.dtamovimento = a.dtamovimento AND z.nroturno = a.nroturno
              LEFT JOIN fi_tscodmovimento c
                ON c.codmovimento = a.codmovimento AND c.nroempresamae = a.nroempresamae AND c.tipo = a.tipo
             WHERE a.dtamovimento >= :de AND a.dtamovimento < :ate + 1 AND a.nroempresa IN ({self.in_lojas})
               AND NVL(a.conciliado, 'N') = 'N' AND NVL(a.versao, 'A') = 'N' AND NVL(z.acertado, 'N') <> 'S'
             GROUP BY a.nroempresa, a.dtamovimento, a.tipo, a.codmovimento, c.descricao
             ORDER BY 1, 2, 3, 4""", **b)
        quadro = []
        for dia in self.dias:
            for loja in self.lojas:
                cx, pv = caixa.get((dia, loja)), pos.get((dia, loja))
                pend = len(pend_caixa.get((dia, loja), []))
                if not cx and not pv and not pend and self.fechada(loja, dia):
                    sit, obs = "fechada", "loja fechada (domingo)"
                elif not cx and not pend:
                    sit, obs = "ATENÇÃO", "sem caixa na tesouraria nem turno fechado no PDV"
                else:
                    falt = []
                    if pend:
                        falt.append(f"{pend} turno(s) sem importar")
                    if pv and pv["vendas"] != pv["ligadas"]:
                        falt.append(f"{int(pv['vendas'] - pv['ligadas'])} venda(s) BV sem vínculo")
                    nsob = sum(1 for x in caixa_sobra if x["dia"].date() == dia and int(x["loja"]) == loja)
                    if nsob:
                        falt.append(f"{nsob} lanç. POS do caixa sem venda BV")
                    sit, obs = ("ATENÇÃO" if falt else "OK"), "; ".join(falt)
                quadro.append({"dia": dia, "loja": loja,
                               "turnos": int(cx["turnos"]) if cx else 0,
                               "acertados": int(cx["acertados"]) if cx else 0,
                               "pend": pend,
                               "vendas": int(pv["vendas"]) if pv else 0, "valor": D(pv["valor"]) if pv else Decimal(0),
                               "ligadas": int(pv["ligadas"]) if pv else 0,
                               "vligadas": D(pv["vligadas"]) if pv else Decimal(0),
                               "situacao": sit, "obs": obs})
        for v in vendas_sobra:
            v["motivo"] = ("sem código de movimento (rede/bandeira sem cadastro)" if v["codmovimento"] is None
                           else "com código, sem lançamento POS de mesmo valor no caixa")
        self.div = {"quadro": quadro, "vendas_sobra": vendas_sobra, "caixa_sobra": caixa_sobra,
                    "saidas": saidas}

    # ------------------------------------------------------------------ histórico / trava
    def historico(self, etapa, dia, loja, lote, qtd, valor, situacao, obs):
        PASTA_REL.mkdir(exist_ok=True)
        arq = PASTA_REL / "historico_rotina.csv"
        novo = not arq.exists()
        with open(arq, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            if novo:
                w.writerow(["executado_em", "etapa", "dia", "loja", "lote", "qtd", "valor", "situacao", "obs"])
            w.writerow([f"{self.inicio:%d/%m/%Y %H:%M:%S}", etapa, f"{dia:%d/%m/%Y}", loja, lote, qtd,
                        brl(valor or 0), situacao, obs])

    # ------------------------------------------------------------------ status geral / avisos
    def status_geral(self):
        st = [self.etapas[k].status for k in self.args.etapas]
        if self.erro_geral or "FALHA" in st:
            return "FALHA"
        if self.simular:
            return "SIMULAÇÃO"
        if "ATENÇÃO" in st or any(q["situacao"] == "ATENÇÃO" for q in self.div.get("quadro", [])):
            return "ATENÇÃO"
        return "OK"

    def texto_aviso(self, com_valores=True):
        geral = self.status_geral()
        icone = {"OK": "✅", "ATENÇÃO": "⚠️", "FALHA": "❌", "SIMULAÇÃO": "🧪"}[geral]
        L = [f"{icone} BoaVista Rotina Diária: {geral}",
             f"Servidor: {notificar.nome_servidor()}",
             f"Execução: {self.inicio:%d/%m/%Y %H:%M}" + (" (SIMULAÇÃO - nada gravado)" if self.simular else ""),
             f"Período: {self.de:%d/%m/%Y} a {self.ate:%d/%m/%Y}", ""]
        for k in self.args.etapas:
            E = self.etapas[k]
            L.append(f"{E.nome}: {E.status}")
            for l in E.linhas:
                if k == "boavista" and l["situacao"] == "OK" and l["acao"] == "já estava no C5":
                    continue
                loja = nome_loja(l["loja"]) if l["loja"] is not None else "-"
                val = f" R$ {brl(l['valor'])}" if com_valores and l["valor"] is not None else ""
                qtd = f" {l['qtd']}" if l["qtd"] is not None else ""
                desc = l["acao"] if (k != "boavista" or l["loja"] is None) else f"vd no View, {l['obs']}"
                L.append(f"  {l['dia']:%d/%m} {loja:<11}{qtd}{val} {desc}"
                         f"{' [' + l['situacao'] + ']' if l['situacao'] not in ('OK', 'simulação') else ''}")
            for m in E.msgs:
                L.append(f"  {m}")
        if self.div.get("quadro"):
            L += ["", "Situação por dia/loja:"]
            for qd in self.div["quadro"]:
                if qd["dia"] != self.ate and qd["situacao"] in ("OK", "fechada"):
                    continue
                L.append(f"  {qd['dia']:%d/%m} {nome_loja(qd['loja']):<11} {qd['situacao']}"
                         + (f": {qd['obs']}" if qd["obs"] else ""))
            nv, nc = len(self.div["vendas_sobra"]), len(self.div["caixa_sobra"])
            L.append(f"Divergências no período: {nv} venda(s) BV sem vínculo, {nc} lanç. POS do caixa sem venda BV"
                     + (f" (R$ {brl(sum(D(v['valor']) for v in self.div['vendas_sobra']))} / "
                        f"R$ {brl(sum(D(c['valor']) for c in self.div['caixa_sobra']))})" if com_valores else ""))
        if self.erro_geral:
            L += ["", f"ERRO: {self.erro_geral[:300]}"]
        L += ["", f"Relatórios: {PASTA_REL}"]
        return "\n".join(L)


# ---------------------------------------------------------------------- trava
def pegar_trava():
    if TRAVA.exists() and time.time() - TRAVA.stat().st_mtime < 4 * 3600:
        return False
    TRAVA.write_text(f"{os.getpid()} {dt.datetime.now():%d/%m/%Y %H:%M:%S}", encoding="utf-8")
    return True


def soltar_trava():
    try:
        TRAVA.unlink()
    except FileNotFoundError:
        pass


def gerar_pdf(R, senha):
    import io
    import relatorio_pdf
    import rotina_pdf
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter()
    w.append(PdfReader(io.BytesIO(rotina_pdf.gerar(R))))
    if bvd.DETALHES:
        dias = []
        for d in bvd.DETALHES:
            try:
                rows = relatorio_pdf.ler_csv(d["csv"])
            except Exception:
                rows = []
            dias.append({**d, "rows": rows})
        try:
            w.append(PdfReader(io.BytesIO(relatorio_pdf.gerar(
                dias, empresa=R.cfg.get("PDF_EMPRESA") or "Estancia Supermercados",
                elaborado=R.cfg.get("PDF_ELABORADO_POR") or "EZ_Bot - EZConnectIT"))))
        except Exception as e:
            R.log(f"Aviso: detalhe Boa Vista não entrou no PDF ({type(e).__name__}: {str(e)[:150]})")
    buf = io.BytesIO()
    w.write(buf)
    PASTA_REL.mkdir(exist_ok=True)
    destino = PASTA_REL / f"rotina_{R.ate:%Y%m%d}_{R.inicio:%Y%m%d_%H%M%S}.pdf"
    relatorio_pdf.salvar(buf.getvalue(), destino, senha)
    return destino


def main():
    bvd.console_utf8()
    ap = argparse.ArgumentParser(description="Rotina diária BoaVista POS x Caixa (D-1)")
    ap.add_argument("--data", help="último dia a processar DD/MM/AAAA (padrão: ontem)")
    ap.add_argument("--dias", type=int, default=3,
                    help="janela em dias até --data (padrão 3: D-3..D-1; só age no que estiver pendente)")
    ap.add_argument("--etapas", default=",".join(ETAPAS), help="caixa,boavista,vinculo,concilia (padrão: todas)")
    ap.add_argument("--simular", action="store_true", help="NÃO grava nada no Consinco; só mostra o que faria")
    ap.add_argument("--sem-download", action="store_true", help="usa o TXT do View que já está na pasta")
    ap.add_argument("--sem-aviso", action="store_true", help="não envia Discord/Telegram/e-mail")
    ap.add_argument("--forcar-sem-caixa", action="store_true",
                    help="importa a Boa Vista mesmo com o caixa do dia incompleto (NÃO recomendado)")
    ap.add_argument("--env", default=str(ENV_PADRAO))
    args = ap.parse_args()
    args.etapas = [e.strip() for e in args.etapas.split(",") if e.strip()]
    if set(args.etapas) - set(ETAPAS):
        sys.exit(f"etapa inválida; use {','.join(ETAPAS)}")
    args.etapas = [e for e in ETAPAS if e in args.etapas]   # ordem fixa: caixa antes do POS, sempre
    cfg = ler_env(Path(args.env))
    R = Rotina(cfg, args)
    if R.ate >= dt.date.today():
        sys.exit("--data tem que ser no máximo ontem (D-1)")
    if not pegar_trava():
        sys.exit(f"Outra execução está em andamento ({TRAVA}). Se não estiver, apague o arquivo e rode de novo.")
    try:
        R.log(f"Rotina diária {'SIMULAÇÃO' if R.simular else 'EXECUÇÃO'}: {R.de:%d/%m/%Y} a {R.ate:%d/%m/%Y}, "
              f"lojas {R.in_lojas}, etapas {','.join(args.etapas)}")
        try:
            R.conn = conectar(cfg)
            R.checar()
            for k in args.etapas:
                R.log(f"--- {NOME_ETAPA[k]}")
                try:
                    getattr(R, f"etapa_{k}")()
                    E = R.etapas[k]
                    for l in E.linhas:
                        if l["situacao"] == "ATENÇÃO" and k != "boavista":
                            R.log(f"[{k}] {l['dia']:%d/%m} loja {l['loja']}: {l['acao']}"
                                  + (f" ({l['qtd']})" if l["qtd"] is not None else "")
                                  + (f" - {l['obs']}" if l["obs"] else "") + " [ATENÇÃO]")
                    for m in E.msgs:
                        R.log(f"[{k}] {m}")
                    if not E.linhas and not E.msgs:
                        R.log(f"[{k}] nada pendente no período")
                    R.log(f"[{k}] resultado: {E.status}")
                except Exception as e:
                    R.conn.rollback()
                    R.etapas[k].status = "FALHA"
                    R.etapas[k].msgs.append(f"ERRO: {str(e).splitlines()[0][:200]}")
                    R.log(f"ERRO na etapa {k}: {e}\n{traceback.format_exc()}")
                    if k == "caixa":
                        R.log("Etapa do caixa falhou: as demais seguem (cada uma só age no que estiver pendente).")
            R.log("--- Divergências (somente leitura)")
            R.divergencias()
        except BaseException as e:
            R.erro_geral = str(e).splitlines()[0] if str(e) else type(e).__name__
            R.log(f"ERRO GERAL: {e}")
        finally:
            if R.conn:
                try:
                    R.conn.close()
                except Exception:
                    pass
        texto = R.texto_aviso()
        print("\n" + texto, flush=True)
        PASTA_REL.mkdir(exist_ok=True)
        arq_txt = PASTA_REL / f"rotina_{R.ate:%Y%m%d}_{R.inicio:%Y%m%d_%H%M%S}.txt"
        arq_txt.write_text(texto + "\n\nLOG\n" + "\n".join(R.log_linhas), encoding="utf-8")
        pdf = None
        senha = cfg.get("EMAIL_PDF_SENHA") or ""
        try:
            pdf = gerar_pdf(R, senha or None)
            R.log(f"PDF{' com senha' if senha else ' SEM senha (EMAIL_PDF_SENHA vazia)'}: {pdf}")
        except Exception as e:
            R.log(f"PDF não gerado ({type(e).__name__}: {str(e)[:200]})")
        if not args.sem_aviso:
            sem_valores = R.texto_aviso(com_valores=False)
            anexo = pdf if (pdf and senha) else None
            sem_valores += ("\n\nO relatório completo, com valores e divergências, está no PDF anexo (protegido por senha)."
                            if anexo else "\n\nPDF com valores NÃO anexado (EMAIL_PDF_SENHA vazia ou falha ao gerar).")
            notificar.avisar(cfg, texto, sem_valores, anexo=anexo)
    finally:
        soltar_trava()
    sys.exit(2 if R.status_geral() == "FALHA" else 0)


if __name__ == "__main__":
    main()
