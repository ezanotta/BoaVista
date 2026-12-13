"""
Avisos do BoaVista para Discord e Telegram (mesmas chaves do .env do consinco_acesso):
  DISCORD_WEBHOOK_URL, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, CA_EXTRA_PEM (opcional)
  E-mail (PDF anexo com senha EMAIL_PDF_SENHA, gerado no boavista_diario.py): SMTP_HOST, SMTP_PORT, SMTP_TLS (starttls|ssl|nao), SMTP_USUARIO, SMTP_SENHA, EMAIL_DE, EMAIL_PARA
Nunca levanta exceção: se um canal falhar, só registra e segue.
"""
import json
import os
import re
import smtplib
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from pathlib import Path

PASTA = Path(__file__).resolve().parent
USER_AGENT = "BoaVistaConsinco/1.0 (+https://discord.com)"


def nome_servidor() -> str:
    return (os.environ.get("COMPUTERNAME") or socket.gethostname() or "?").strip()


def _ssl(cfg: dict) -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(cafile=certifi.where())
    except Exception:
        pass
    extra = (cfg.get("CA_EXTRA_PEM") or "").strip().strip('"')
    if extra:
        arq = Path(extra) if Path(extra).is_absolute() else PASTA / extra
        try:
            dados = arq.read_bytes()
            if b"-----BEGIN" in dados:
                ctx.load_verify_locations(cafile=str(arq))
            else:
                ctx.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(dados))
        except Exception as e:
            print(f"Aviso: CA_EXTRA_PEM não carregado ({type(e).__name__})", flush=True)
    return ctx


def _sem_segredo(texto: str, *segredos) -> str:
    texto = str(texto)
    for s in segredos:
        if s:
            texto = texto.replace(s, "***")
    return texto


def discord(cfg: dict, texto: str) -> bool:
    url = (cfg.get("DISCORD_WEBHOOK_URL") or "").strip()
    if not re.match(r"^https://(discord|discordapp)\.com/api/webhooks/\d+/\S+$", url):
        print("Discord: DISCORD_WEBHOOK_URL vazio ou fora do formato; não enviei.", flush=True)
        return False
    conteudo = "```\n" + texto.strip() + "\n```"
    if len(conteudo) > 1990:
        conteudo = "```\n" + texto.strip()[:1900] + "\n...(cortado; veja o relatório)\n```"
    req = urllib.request.Request(url, data=json.dumps({"content": conteudo}).encode("utf-8"),
                                 method="POST", headers={"Content-Type": "application/json",
                                                         "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30, context=_ssl(cfg)) as r:
            ok = 200 <= r.status < 300
            print(f"Discord: {'enviado' if ok else f'HTTP {r.status}'}", flush=True)
            return ok
    except Exception as e:
        print(f"Discord: falhou ({type(e).__name__}: {_sem_segredo(e, url)[:200]})", flush=True)
        return False


def telegram(cfg: dict, texto: str) -> bool:
    token = (cfg.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat = (cfg.get("TELEGRAM_CHAT_ID") or "").strip()
    if not token or not chat:
        print("Telegram: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID vazios; não enviei.", flush=True)
        return False
    esc = texto.strip().replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if len(esc) > 4000:
        esc = esc[:4000] + "\n...(cortado; veja o relatório)"
    dados = urllib.parse.urlencode({"chat_id": chat, "text": f"<pre>{esc}</pre>",
                                    "parse_mode": "HTML"}).encode("utf-8")
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=dados,
                                 method="POST", headers={"User-Agent": USER_AGENT,
                                 "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30, context=_ssl(cfg)) as r:
            ok = json.loads(r.read().decode("utf-8")).get("ok", False)
            print(f"Telegram: {'enviado' if ok else 'resposta sem ok'}", flush=True)
            return ok
    except Exception as e:
        print(f"Telegram: falhou ({type(e).__name__}: {_sem_segredo(e, token)[:200]})", flush=True)
        return False


def email(cfg: dict, assunto: str, texto: str, anexo: Path = None) -> bool:
    host = (cfg.get("SMTP_HOST") or "").strip()
    de = (cfg.get("EMAIL_DE") or "").strip()
    para = [a.strip() for a in (cfg.get("EMAIL_PARA") or "").replace(";", ",").split(",") if a.strip()]
    if not host or not de or not para:
        print("E-mail: SMTP_HOST / EMAIL_DE / EMAIL_PARA vazios; não enviei.", flush=True)
        return False
    modo = (cfg.get("SMTP_TLS") or "starttls").strip().lower()
    porta = int((cfg.get("SMTP_PORT") or "").strip() or (465 if modo == "ssl" else 587))
    usuario = (cfg.get("SMTP_USUARIO") or "").strip()
    senha = cfg.get("SMTP_SENHA") or ""
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = assunto, de, ", ".join(para)
    msg.set_content(texto, charset="utf-8")
    if anexo:
        anexo = Path(anexo)
        msg.add_attachment(anexo.read_bytes(), maintype="application", subtype="pdf", filename=anexo.name)
    try:
        ctx = _ssl(cfg)
        smtp = (smtplib.SMTP_SSL(host, porta, context=ctx, timeout=60) if modo == "ssl"
                else smtplib.SMTP(host, porta, timeout=60))
        with smtp:
            if modo == "starttls":
                smtp.starttls(context=ctx)
            if usuario:
                smtp.login(usuario, senha)
            smtp.send_message(msg, to_addrs=para)
        print(f"E-mail: enviado para {', '.join(para)}" + (f" com {anexo.name}" if anexo else ""), flush=True)
        return True
    except Exception as e:
        print(f"E-mail: falhou ({type(e).__name__}: {_sem_segredo(e, senha)[:200]})", flush=True)
        return False


def avisar(cfg: dict, texto: str, texto_email: str = None, anexo: Path = None) -> None:
    """Discord e Telegram recebem `texto`; o e-mail recebe `texto_email` (sem valores) se informado."""
    for f in (discord, telegram):
        try:
            f(cfg, texto)
        except Exception as e:
            print(f"Aviso: {f.__name__} falhou ({type(e).__name__})", flush=True)
    corpo = texto_email if texto_email is not None else texto
    try:
        email(cfg, corpo.splitlines()[0] + " - " + nome_servidor(), corpo, anexo)
    except Exception as e:
        print(f"Aviso: e-mail falhou ({type(e).__name__})", flush=True)
