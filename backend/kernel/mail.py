"""E-mail through the worker (ADR-0007; ST-AUTHN-03).

EMAIL_BACKEND = QueuedEmailBackend: the request only serializes the already-rendered message and enqueues it, so
a request that sends e-mail costs the same as one that does not (no user-enumeration timing), and SMTP outages are
retried by the worker instead of failing requests. The worker delivers with NS_EMAIL_DELIVERY_BACKEND (SMTP: Mailpit
locally, SES in cells).
When the queue itself is down, the message is sent at once instead (ADR-0056): during that outage a request that
sends e-mail takes longer than one that does not.
"""

import logging
from collections.abc import Sequence
from smtplib import SMTPException
from typing import Any

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMessage, EmailMultiAlternatives, get_connection
from django.core.mail.backends.base import BaseEmailBackend

from .jobs import QUEUE_DOWN

log = logging.getLogger(__name__)


def serialize(message: EmailMessage) -> dict[str, Any]:
    if message.attachments:
        raise ValueError("attachments go through the files module, not e-mail")
    return {
        "subject": str(message.subject),
        "body": str(message.body),
        "from_email": message.from_email,
        "to": list(message.to),
        "cc": list(message.cc),
        "bcc": list(message.bcc),
        "reply_to": list(message.reply_to),
        "headers": dict(message.extra_headers),
        "alternatives": [[str(content), str(mimetype)] for content, mimetype in getattr(message, "alternatives", [])],
    }


def deserialize(data: dict[str, Any]) -> EmailMultiAlternatives:
    message = EmailMultiAlternatives(
        subject=data["subject"],
        body=data["body"],
        from_email=data["from_email"],
        to=data["to"],
        cc=data["cc"],
        bcc=data["bcc"],
        reply_to=data["reply_to"],
        headers=data["headers"],
    )
    for content, mimetype in data["alternatives"]:
        message.attach_alternative(content, mimetype)
    return message


@shared_task(
    name="notify.send_email",
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    retry_backoff_max=3600,
    max_retries=10,
)
def send_email(data: dict[str, Any]) -> None:
    with get_connection(settings.NS_EMAIL_DELIVERY_BACKEND) as connection:
        connection.send_messages([deserialize(data)])


class QueuedEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages: Sequence[EmailMessage]) -> int:
        for message in email_messages:
            try:
                send_email.delay(serialize(message))
            except QUEUE_DOWN:  # the queue is down (S1.13 part 4 game day): send it now instead (ADR-0056)
                log.warning("e-mail not queued, the queue is unavailable: sent at once", exc_info=True)
                with get_connection(settings.NS_EMAIL_DELIVERY_BACKEND) as connection:
                    connection.send_messages([message])
        return len(email_messages)
