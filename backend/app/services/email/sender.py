"""Outgoing email. Kept small on purpose: plain-text messages to staff, nothing to citizens."""
from __future__ import annotations

import logging
import smtplib
import ssl
from collections import deque
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from app.core.config import Settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    body: str


class EmailSender(Protocol):
    def send(self, email: Email) -> None: ...


# Messages "sent" by the console backend, newest last. Used by tests and local development.
OUTBOX: deque[Email] = deque(maxlen=50)


class ConsoleSender:
    """Development only: logs the message (including any link) instead of sending it."""

    def send(self, email: Email) -> None:
        OUTBOX.append(email)
        log.warning("EMAIL (console backend, not sent)\nTo: %s\nSubject: %s\n\n%s", email.to, email.subject, email.body)


class SmtpSender:
    def __init__(self, settings: Settings):
        self.s = settings

    def send(self, email: Email) -> None:
        msg = EmailMessage()  # refuses header values containing newlines
        msg["From"] = self.s.email_from
        msg["To"] = email.to
        msg["Subject"] = email.subject
        msg.set_content(email.body)
        ctx = ssl.create_default_context()
        if self.s.smtp_security == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(self.s.smtp_host, self.s.smtp_port, context=ctx, timeout=15)
        else:
            server = smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=15)
        with server:
            if self.s.smtp_security == "starttls":
                server.starttls(context=ctx)
            if self.s.smtp_username:
                server.login(self.s.smtp_username, self.s.smtp_password)
            server.send_message(msg)


def get_sender(settings: Settings) -> EmailSender | None:
    if not settings.password_reset_enabled:
        return None
    return ConsoleSender() if settings.email_backend == "console" else SmtpSender(settings)


def send_quietly(sender: EmailSender, email: Email) -> None:
    """Runs after the response is sent. Failures are logged, never shown to the requester,
    so the response can't reveal whether an account exists."""
    try:
        sender.send(email)
    except Exception:  # noqa: BLE001 - any delivery failure is logged and dropped
        log.exception("Couldn't send email to %s", email.to)
