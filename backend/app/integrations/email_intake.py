"""
Provider-independent Email Intake integration.

Why this file exists:
- Many businesses receive vendor invoices via a dedicated inbox like
  `invoices@company.com`.
- Defining an abstract `EmailIntakeProvider` keeps email fetching decoupled from
  any single email vendor (Gmail, Outlook, AWS SES, generic IMAP).
- Credentials are ALWAYS loaded from environment variables, never hardcoded.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import email
from email.message import Message
import imaplib

from app.core.config import Settings
from app.core.exceptions import BadRequestException


@dataclass(frozen=True)
class IncomingEmailAttachment:
    """Single file attachment extracted from an email message."""

    filename: str
    content_type: str
    content: bytes


@dataclass(frozen=True)
class IncomingEmailMessage:
    """Normalized email message passed to `EmailInvoiceIngestionService`."""

    message_id: str
    sender: str
    subject: str
    attachments: list[IncomingEmailAttachment] = field(default_factory=list)


class EmailIntakeProvider(ABC):
    """Abstract interface for fetching unread invoice emails."""

    @abstractmethod
    def fetch_unread_messages(self, *, limit: int = 25) -> list[IncomingEmailMessage]:
        """Return unread email messages containing potential invoice attachments."""


class IMAPEmailIntakeProvider(EmailIntakeProvider):
    """
    Standard IMAP email provider using Python's built-in `imaplib` and `email` modules.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _connect(self) -> imaplib.IMAP4:
        if not self.settings.email_intake_configured:
            raise BadRequestException(
                "Email intake IMAP credentials are not configured in environment variables."
            )
        if self.settings.EMAIL_USE_SSL:
            client: imaplib.IMAP4 = imaplib.IMAP4_SSL(
                self.settings.EMAIL_IMAP_HOST, self.settings.EMAIL_IMAP_PORT
            )
        else:
            client = imaplib.IMAP4(
                self.settings.EMAIL_IMAP_HOST, self.settings.EMAIL_IMAP_PORT
            )
        client.login(self.settings.EMAIL_USERNAME, self.settings.EMAIL_PASSWORD)
        return client

    @staticmethod
    def _extract_attachments(msg: Message) -> list[IncomingEmailAttachment]:
        attachments: list[IncomingEmailAttachment] = []
        for part in msg.walk():
            if part.get_content_maintype() == "multipart":
                continue
            disposition = str(part.get("Content-Disposition") or "")
            filename = part.get_filename()
            if not filename and "attachment" not in disposition.lower():
                continue
            payload = part.get_payload(decode=True)
            if not isinstance(payload, bytes) or not payload:
                continue
            attachments.append(
                IncomingEmailAttachment(
                    filename=filename or "attachment.bin",
                    content_type=part.get_content_type(),
                    content=payload,
                )
            )
        return attachments

    def fetch_unread_messages(self, *, limit: int = 25) -> list[IncomingEmailMessage]:
        client = self._connect()
        messages: list[IncomingEmailMessage] = []
        try:
            status_code, _ = client.select(self.settings.EMAIL_FOLDER)
            if status_code != "OK":
                raise BadRequestException(
                    f"Unable to open IMAP folder '{self.settings.EMAIL_FOLDER}'."
                )

            status_code, data = client.search(None, "UNSEEN")
            if status_code != "OK" or not data or not data[0]:
                return []

            uid_list = data[0].split()[:limit]
            for msg_uid in uid_list:
                fetch_status, msg_data = client.fetch(msg_uid, "(RFC822)")
                if fetch_status != "OK" or not msg_data:
                    continue
                raw_bytes = None
                for item in msg_data:
                    if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
                        raw_bytes = item[1]
                        break
                if raw_bytes is None:
                    continue
                parsed = email.message_from_bytes(raw_bytes)
                attachments = self._extract_attachments(parsed)
                if not attachments:
                    continue
                messages.append(
                    IncomingEmailMessage(
                        message_id=str(parsed.get("Message-ID") or msg_uid.decode("utf-8", "ignore")),
                        sender=str(parsed.get("From") or "unknown"),
                        subject=str(parsed.get("Subject") or "(no subject)"),
                        attachments=attachments,
                    )
                )
        finally:
            try:
                client.logout()
            except Exception:
                pass
        return messages
