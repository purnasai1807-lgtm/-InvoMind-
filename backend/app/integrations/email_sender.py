"""
Provider-Independent Outbound SMTP Email Sender.

Used for password-reset emails and critical alerts when `SMTP_HOST` and sender
credentials are configured in `.env`. Never hardcodes passwords or fakes sends.
"""

from email.message import EmailMessage
import smtplib

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class SMTPEmailSender:
    """Sends plain-text transactional emails over standard SMTP/STARTTLS."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send_email(self, *, to_email: str, subject: str, body: str) -> bool:
        """
        Send an email if SMTP is configured.

        Returns True if dispatched, False if SMTP is not configured.
        """
        if not self.settings.smtp_configured:
            logger.info(
                "SMTP not configured; skipping outbound email dispatch for subject '%s'.",
                subject,
            )
            return False

        sender = self.settings.SMTP_FROM_EMAIL.strip() or self.settings.SMTP_USERNAME.strip()
        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content(body)

        try:
            with smtplib.SMTP(self.settings.SMTP_HOST, self.settings.SMTP_PORT, timeout=10) as server:
                if self.settings.SMTP_USE_TLS:
                    server.starttls()
                if self.settings.SMTP_USERNAME.strip() and self.settings.SMTP_PASSWORD.strip():
                    server.login(self.settings.SMTP_USERNAME, self.settings.SMTP_PASSWORD)
                server.send_message(msg)
            return True
        except Exception as exc:
            logger.warning("SMTP email delivery failed (%s)", type(exc).__name__)
            return False
