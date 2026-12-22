import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from app.config_utils import ConfigMapper
from app.logging_config import get_logger


log = get_logger(__name__)


def send_email(to_email: str, subject: str, body: str) -> None:
    """Send an HTML email using the configured SMTP gateway.

    Args:
        to_email (str): Recipient email address.
        subject (str): Email subject line.
        body (str): HTML body content to deliver.
    """
    settings = ConfigMapper.get()
    settings = ConfigMapper.get()
    sender = settings.SMTP_FROM or settings.SMTP_USER

    msg = MIMEMultipart()
    msg["From"] = sender
    msg["To"] = to_email
    msg["Subject"] = subject

    msg.attach(MIMEText(body, "html"))

    context = ssl.create_default_context()
    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as server:
            if settings.SMTP_USE_TLS:
                server.starttls(context=context)
            if settings.SMTP_USE_AUTH and settings.SMTP_USER:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.sendmail(sender, to_email, msg.as_string())
            log.info("SMTP email sent", extra={"to_email": to_email})
    except Exception:
        log.exception("Failed to send email", extra={"to_email": to_email, "subject": subject})
