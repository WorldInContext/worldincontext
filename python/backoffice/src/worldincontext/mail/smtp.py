"""A provider of Pymissive for SMTP servers."""

import smtplib
import ssl
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import localtime, make_msgid

from pymissive.providers.base import MissiveProviderBase

TIMEOUT = 30


class SmtpProvider(MissiveProviderBase):
    """Gives the e-mails to a server, which delivers them.

    It is configured with SMTP_HOST, SMTP_PORT, SMTP_SECURITY (none, starttls or tls), SMTP_USER
    and SMTP_PASSWORD, or with PROVIDERKIT_PROVIDERS_CONFIG.
    """

    name = "smtp"
    display_name = "SMTP"
    description = "Any SMTP server."
    required_packages: list[str] = []
    config_keys = ["HOST", "PORT", "SECURITY", "USER", "PASSWORD"]
    config_defaults = {"HOST": "localhost", "PORT": 25, "SECURITY": "none"}

    def send_email(self, **missive):
        if missive.get("attachments"):
            raise ValueError("This provider does not send attachments.")
        message = _message(missive)
        with self._connect() as server:
            refused = server.send_message(message)  # raises if everyone is refused
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)
        return {"external_id": message["Message-ID"], "event": "sent"}

    def _connect(self):
        host, port = self._option("HOST"), int(self._option("PORT"))
        security = self._option("SECURITY")
        if security not in ("none", "starttls", "tls"):
            raise ValueError(f"SMTP_SECURITY must be none, starttls or tls, not {security!r}.")
        user, password = self._option("USER"), self._option("PASSWORD")
        if user and security == "none":
            raise ValueError("The password would travel in clear: change SMTP_SECURITY.")
        context = ssl.create_default_context()
        if security == "tls":
            server = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=TIMEOUT)
        try:
            if security == "starttls":
                server.starttls(context=context)
            if user:
                server.login(user, password or "")
        except Exception:
            server.close()
            raise
        return server

    def _option(self, key):
        return self._get_config_or_env(key) or self.config_defaults.get(key)


def _message(missive):
    message = EmailMessage()  # refuses line breaks in the headers
    message["Subject"] = missive["subject"]
    sender = missive["sender_email"]
    message["From"] = Address(missive.get("sender_name") or "", addr_spec=sender)
    for header, key in (("To", "recipients"), ("Cc", "cc"), ("Bcc", "bcc")):
        if people := missive.get(key):
            message[header] = [Address(p.get("name") or "", addr_spec=p["email"]) for p in people]
    if reply_to := missive.get("reply_to_email"):
        message["Reply-To"] = Address(missive.get("reply_to_name") or "", addr_spec=reply_to)
    message["Date"] = localtime()
    message["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2])
    message["Auto-Submitted"] = "auto-generated"  # no absence message in return
    # Only ASCII: a server that must convert the message would break its signature.
    message.set_content(missive.get("body_text") or "", cte="quoted-printable")
    if html := missive.get("body_rich"):
        message.add_alternative(html, subtype="html", cte="quoted-printable")
    return message
