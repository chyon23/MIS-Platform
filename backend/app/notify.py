"""Outgoing email over SMTP (standard library). Without SMTP_HOST it runs dry: prints instead of sending."""
import os
import smtplib
from email.message import EmailMessage


def send_email(to: list[str], subject: str, body: str,
               attachments: list[tuple[str, bytes, str]] | None = None) -> bool:
    """Returns True if actually sent, False in dry-run mode. attachments: (filename, bytes, mime type)."""
    host = os.environ.get("SMTP_HOST")
    if not host:
        print(f"[dry-run email] to={to} subject={ascii(subject)}")  # ascii(): Windows consoles cannot print Bangla
        return False
    msg = EmailMessage()
    msg["From"] = os.environ["SMTP_FROM"]
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg.set_content(body)
    for name, data, mime in attachments or []:
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587")), timeout=30) as smtp:
        smtp.starttls()
        if os.environ.get("SMTP_USER"):
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)
    return True
