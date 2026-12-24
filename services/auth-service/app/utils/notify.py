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
    sender = settings.SMTP_FROM or settings.SMTP_USER

    msg = MIMEMultipart()
    msg["From"] = sender
    msg["To"] = to_email
    msg["Subject"] = subject

    msg.attach(MIMEText(body, "html"))

    context = ssl.create_default_context()
    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=settings.SMTP_TIMEOUT_SECONDS) as server:
            if settings.SMTP_USE_TLS:
                server.starttls(context=context)
            if settings.SMTP_USE_AUTH and settings.SMTP_USER:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.sendmail(sender, to_email, msg.as_string())
            log.info("SMTP email sent", extra={"subject": subject})
    except Exception as exc:  # pylint: disable=broad-except
        # Never the address (#14), and no traceback: SMTP errors such as SMTPRecipientsRefused quote it.
        log.error("Failed to send email", extra={"subject": subject, "error": type(exc).__name__})
