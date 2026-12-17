"""
Avisos do Sem POS / Pagamento E Ajustes com as MESMAS regras da rotina POS (notificar.py):
  - Discord e Telegram: texto completo, com valores, + o MESMO PDF completo (também com senha);
  - E-mail: corpo SEM valores (R$) + PDF anexo com o relatório completo, protegido pela senha EMAIL_PDF_SENHA;
  - PDF NUNCA sai sem senha: se EMAIL_PDF_SENHA estiver vazia, nenhum canal recebe PDF e o e-mail avisa isso;
  - Nunca derruba o script: falha de um canal só é registrada.
Chaves do .env: DISCORD_WEBHOOK_URL, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, CA_EXTRA_PEM,
  SMTP_HOST, SMTP_PORT, SMTP_TLS, SMTP_USUARIO, SMTP_SENHA, EMAIL_DE, EMAIL_PARA, EMAIL_PDF_SENHA.
  VIEW_EMAIL_PARA (opcional): destinatários SÓ destes avisos (Sem POS/Pagamentos); vazio = EMAIL_PARA.
"""
import datetime as dt
import io
import json
import re
import sys
import urllib.request
import uuid
from pathlib import Path

PASTA = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA.parent))           # notificar.py e relatorio_pdf.py ficam na pasta de cima
import notificar  # noqa: E402

RE_VALOR = re.compile(r"-?R\$\s*-?[\d\.]+,\d{2}")


def sem_valores(texto: str) -> str:
    """Tira qualquer 'R$ 1.234,56' do texto (regra do e-mail)."""
    return RE_VALOR.sub("R$ ***", texto)


def _multipart(campos: dict, arquivo_campo: str, arquivo: Path):
    b = uuid.uuid4().hex
    partes = []
    for k, v in campos.items():
        partes.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8"))
    partes.append(f'--{b}\r\nContent-Disposition: form-data; name="{arquivo_campo}"; filename="{arquivo.name}"\r\n'
                  f'Content-Type: application/pdf\r\n\r\n'.encode("utf-8") + arquivo.read_bytes() + b"\r\n")
    partes.append(f"--{b}--\r\n".encode("utf-8"))
    return b"".join(partes), f"multipart/form-data; boundary={b}"


def _post(url, corpo, tipo, cfg):
    req = urllib.request.Request(url, data=corpo, method="POST",
                                 headers={"Content-Type": tipo, "User-Agent": notificar.USER_AGENT})
    with urllib.request.urlopen(req, timeout=120, context=notificar._ssl(cfg)) as r:
        return r.status, r.read().decode("utf-8", "replace")


def pdf_discord(cfg: dict, pdf: Path, legenda: str) -> bool:
    url = (cfg.get("DISCORD_WEBHOOK_URL") or "").strip()
    if not re.match(r"^https://(discord|discordapp)\.com/api/webhooks/\d+/\S+$", url):
        return False
    try:
        corpo, tipo = _multipart({"payload_json": json.dumps({"content": legenda[:1900]})}, "files[0]", pdf)
        st, _ = _post(url, corpo, tipo, cfg)
        print(f"Discord: PDF {'enviado' if 200 <= st < 300 else f'HTTP {st}'}", flush=True)
        return 200 <= st < 300
    except Exception as e:
        print(f"Discord: PDF falhou ({type(e).__name__}: {notificar._sem_segredo(e, url)[:200]})", flush=True)
        return False


def pdf_telegram(cfg: dict, pdf: Path, legenda: str) -> bool:
    token = (cfg.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat = (cfg.get("TELEGRAM_CHAT_ID") or "").strip()
    if not token or not chat:
        return False
    try:
        corpo, tipo = _multipart({"chat_id": chat, "caption": legenda[:1000]}, "document", pdf)
        st, txt = _post(f"https://api.telegram.org/bot{token}/sendDocument", corpo, tipo, cfg)
        ok = json.loads(txt).get("ok", False)
        print(f"Telegram: PDF {'enviado' if ok else 'resposta sem ok'}", flush=True)
        return ok
    except Exception as e:
        print(f"Telegram: PDF falhou ({type(e).__name__}: {notificar._sem_segredo(e, token)[:200]})", flush=True)
        return False


def salvar_pdf(pdf_bytes: bytes, destino: Path, senha: str) -> Path:
    import relatorio_pdf
    destino.parent.mkdir(parents=True, exist_ok=True)
    relatorio_pdf.salvar(pdf_bytes, destino, senha)
    print(f"PDF protegido por senha: {destino}", flush=True)
    return destino


def sem_emoji(t: str) -> str:
    for e, r in (("✅", "[OK]"), ("❌", "[FALHA]"), ("⚠️", "[ATENÇÃO]"), ("⚠", "[ATENÇÃO]"), ("🔔", "[TESTE]"),
                 ("⏳", "[AGUARDANDO]")):
        t = t.replace(e, r)
    return "".join(ch for ch in t if ord(ch) < 0x2000)


def pdf_texto(titulo: str, texto: str, destino: Path, senha: str, cfg: dict) -> Path:
    """PDF simples (texto monoespaçado, paisagem) com o relatório completo, protegido por senha (AES-256)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Preformatted, SimpleDocTemplate, Spacer
    import relatorio_pdf

    empresa = cfg.get("PDF_EMPRESA") or "Estancia Supermercados Ltda"
    elaborado = cfg.get("PDF_ELABORADO_POR") or "EZ_Bot - EZConnectIT"

    def rodape(c, d):
        c.saveState(); c.setFont("Helvetica", 7); c.setFillColor(colors.grey)
        c.drawString(10*mm, 6*mm, f"{empresa} · BoaVista Sem POS / Pagamentos · {elaborado}")
        c.drawRightString(287*mm, 6*mm, f"Página {d.page}"); c.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=10*mm, rightMargin=10*mm,
                            topMargin=9*mm, bottomMargin=11*mm, title=titulo, author="BoaVista")
    t = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=13, textColor=colors.HexColor("#1f4e79"))
    mono = ParagraphStyle("m", fontName="Courier", fontSize=7.2, leading=8.6)
    cab = ParagraphStyle("c", fontName="Helvetica", fontSize=8.5, leading=11)
    ident = (f"<b>Empresa:</b> {empresa} &nbsp;·&nbsp; <b>Elaborado por:</b> {elaborado} &nbsp;·&nbsp; "
             f"<b>Servidor:</b> {notificar.nome_servidor()} &nbsp;·&nbsp; <b>Data:</b> {dt.datetime.now():%d/%m/%Y %H:%M}<br/><b>Origem:</b> Portal View (Boa Vista) &gt; "
             "Recebíveis &gt; Arquivo de Baixa Consinco (Transações Sem POS e Pagamento E Ajustes, Op. TODAS)")
    titulo, texto = sem_emoji(titulo), sem_emoji(texto)
    doc.build([Paragraph(titulo, t), Spacer(1, 2*mm), Paragraph(ident, cab), Spacer(1, 4*mm),
               Preformatted(texto, mono)],
              onFirstPage=rodape, onLaterPages=rodape)
    return salvar_pdf(buf.getvalue(), destino, senha)


def cfg_view(cfg: dict) -> dict:
    """Mesmo .env, mas com os destinatários próprios do Sem POS/Pagamentos (VIEW_EMAIL_PARA), se houver."""
    c = dict(cfg)
    if (cfg.get("VIEW_EMAIL_PARA") or "").strip():
        c["EMAIL_PARA"] = cfg["VIEW_EMAIL_PARA"]
    return c


def enviar(cfg: dict, resumo: str, detalhe: str, pasta_pdf: Path, prefixo: str, gerar_pdf=None) -> None:
    """resumo: mensagem curta com valores (1ª linha = título).
    gerar_pdf: função sem argumentos que devolve os bytes do PDF completo (sem senha);
    se não vier, o PDF é o texto `detalhe`. O PDF é sempre salvo com a senha EMAIL_PDF_SENHA."""
    cfg = cfg_view(cfg)
    try:
        pdf = None
        senha = cfg.get("EMAIL_PDF_SENHA") or ""
        if not senha:
            print("EMAIL_PDF_SENHA vazio no .env: nenhum canal recebe o PDF e o e-mail vai sem valores.",
                  flush=True)
        else:
            try:
                destino = pasta_pdf / f"{prefixo}_{dt.datetime.now():%Y%m%d_%H%M%S}.pdf"
                if gerar_pdf:
                    pdf = salvar_pdf(gerar_pdf(), destino, senha)
                else:
                    pdf = pdf_texto(resumo.splitlines()[0], resumo + "\n\n" + detalhe, destino, senha, cfg)
            except Exception as e:
                print(f"PDF com senha não gerado ({type(e).__name__}: {str(e)[:200]}); o e-mail vai sem ele.",
                      flush=True)
        corpo = sem_valores(resumo) + (
            "\n\nO relatório completo, com os valores, está no PDF anexo, protegido por senha." if pdf
            else "\n\nRelatório com valores NÃO anexado (EMAIL_PDF_SENHA vazia ou falha ao gerar o PDF).")
        notificar.avisar(cfg, resumo, corpo, anexo=pdf)
        if pdf:
            legenda = f"{resumo.splitlines()[0]} - relatório completo (PDF com senha)"
            pdf_discord(cfg, pdf, legenda)
            pdf_telegram(cfg, pdf, legenda)
    except Exception as e:  # aviso nunca derruba a rotina
        print(f"Aviso: envio falhou ({type(e).__name__}: {str(e)[:200]})", flush=True)


def cabecalho(titulo: str, simular: bool = False) -> list:
    return [titulo, f"Servidor: {notificar.nome_servidor()}",
            f"Execução: {dt.datetime.now():%d/%m/%Y %H:%M}" + (" (SIMULAÇÃO)" if simular else "")]
