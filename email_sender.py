"""
Envio real de e-mail via SMTP (smtplib) — alternativa ao envio pela API do
Ploomes, que está bloqueado (POST /Emails retorna 401, falta permissão do
módulo de E-mails pro usuário do token — ver [[project_nf_romaneio_ploomes]]).
Usa as variáveis EMAIL_* do .env (nomes no padrão Django só por convenção;
este projeto não usa Django).

MODO_TESTE: quando ligado (sempre o caso por enquanto — main.enviar_email_do_deal
não expõe jeito de desligar), o e-mail sai formatado exatamente como sairia
pro cliente de verdade (mesmo assunto, corpo, anexos), mas o único
destinatário real é EMAIL_HOST_USER (a própria caixa do sistema) — o
destinatário/cc originais ficam registrados no prefixo do assunto, só pra
conferência, sem nenhum risco de sair pra alguém de fora.
"""

import os
import smtplib
from email.message import EmailMessage
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "true").strip().lower() == "true"
EMAIL_USE_SSL = os.getenv("EMAIL_USE_SSL", "false").strip().lower() == "true"
EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "10"))
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", EMAIL_HOST_USER)

# Destinatário real de todo e-mail em modo_teste — não é a caixa que envia
# (EMAIL_HOST_USER), é pra onde o teste chega de fato, pra quem validar.
EMAIL_TESTE_DESTINATARIO = "luan@cemag.com.br"


def enviar_email(para: str, cc: list, assunto: str, corpo: str, anexos: list, modo_teste: bool = True) -> None:
    """Monta e envia o e-mail via SMTP. Em modo_teste (padrão e única opção
    usada pela interface por enquanto), ignora `para`/`cc` de verdade e manda
    tudo só para EMAIL_TESTE_DESTINATARIO, com um prefixo no assunto avisando
    quem seria o destinatário real."""
    msg = EmailMessage()
    msg["From"] = DEFAULT_FROM_EMAIL

    if modo_teste:
        cc_str = ", ".join(cc) if cc else "(nenhum)"
        msg["To"] = EMAIL_TESTE_DESTINATARIO
        msg["Subject"] = f"[TESTE - seria p/ {para} | cc: {cc_str}] {assunto}"
        destinatarios = [EMAIL_TESTE_DESTINATARIO]
    else:
        msg["To"] = para
        if cc:
            msg["Cc"] = ", ".join(cc)
        msg["Subject"] = assunto
        destinatarios = [para] + list(cc)

    msg.set_content(corpo)

    for caminho in anexos:
        caminho = Path(caminho)
        msg.add_attachment(caminho.read_bytes(), maintype="application", subtype="pdf", filename=caminho.name)

    # Alguns catálogos de peças passam de 5MB — com EMAIL_TIMEOUT baixo (o
    # .env tem 10s, pensado só pra falhar rápido se o servidor estiver
    # inacessível), o upload do anexo estourava o timeout no meio da
    # transferência TLS e derrubava a conexão (SSLWantWriteError seguido de
    # "Server not connected"). Usa o maior entre o valor do .env e um piso
    # generoso o bastante pra anexos grandes.
    timeout = max(EMAIL_TIMEOUT, 120)
    if EMAIL_USE_SSL:
        servidor = smtplib.SMTP_SSL(EMAIL_HOST, EMAIL_PORT, timeout=timeout)
    else:
        servidor = smtplib.SMTP(EMAIL_HOST, EMAIL_PORT, timeout=timeout)
    try:
        if EMAIL_USE_TLS and not EMAIL_USE_SSL:
            servidor.starttls()
        servidor.login(EMAIL_HOST_USER, EMAIL_HOST_PASSWORD)
        servidor.send_message(msg, to_addrs=destinatarios)
    finally:
        servidor.quit()
