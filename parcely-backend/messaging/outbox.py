"""Sends what is queued. Run by `manage.py send_emails`; safe to run more than one."""

import logging
import smtplib
from datetime import timedelta
from email.utils import formataddr, parseaddr

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models import Case, F, Q, When
from django.utils import timezone

from messaging import links, render
from messaging.models import Email
from messaging.services import frame

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
STUCK_AFTER = timedelta(minutes=15)
Status = Email.Status


def _claim():
    """Take the next email, or None. Committed as `sending` before anything is sent.

    One at a time, so a worker that dies leaves at most one email in doubt.
    """
    now = timezone.now()
    ready = Q(attempts=0)
    for attempts in range(1, MAX_ATTEMPTS):
        # A failed one waits longer each time: 1, 2, 4, then 8 minutes.
        ready |= Q(attempts=attempts, updated_at__lte=now - timedelta(minutes=2 ** (attempts - 1)))
    with transaction.atomic():
        email = (
            Email.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("campaign", "customer", "storefront__owner")
            .filter(ready, status=Status.QUEUED)
            # Mass email last, so a big one does not hold up a reply or a purchase.
            .order_by(
                Case(When(campaign__send_at__isnull=False, then=1), default=0), "created_at", "id"
            )
            .first()
        )
        if email is not None:
            _mark(email, Status.SENDING, attempts=F("attempts") + 1)
            email.attempts += 1
        return email


def _mark(email, status, **fields):
    Email.objects.filter(pk=email.pk).update(status=status, updated_at=timezone.now(), **fields)


def _message(email):
    button, footer = frame(email)
    sender = parseaddr(settings.DEFAULT_FROM_EMAIL)[1]
    to_seller = email.direction == Email.Direction.TO_SELLER
    headers = {}
    if email.campaign and email.campaign.send_at:
        headers = {
            "List-Unsubscribe": f"<{links.unsubscribe_endpoint(email.customer)}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }
    message = EmailMultiAlternatives(
        subject=email.subject,
        body=render.plain_text(email.body, button=button, footer=footer),
        from_email=formataddr((" ".join(email.storefront.title.split()), sender)),
        to=[email.storefront.owner.email if to_seller else email.customer.email],
        headers=headers,
    )
    message.attach_alternative(email.html, "text/html")
    return message


def _send(email):
    if email.campaign and email.campaign.send_at:
        customer = email.customer
        if customer.marketing_opt_out_at or customer.blocked_at:
            return _mark(email, Status.SKIPPED)
    try:
        _message(email).send()
    except smtplib.SMTPRecipientsRefused:
        logger.warning("Address refused for email %s", email.pk)
        _mark(email, Status.FAILED)
    except OSError:  # includes every other SMTPException
        logger.warning("Could not send email %s", email.pk, exc_info=True)
        _mark(email, Status.QUEUED if email.attempts < MAX_ATTEMPTS else Status.FAILED)
    except Exception:
        # Something about this email itself, so another try would fail the same way.
        logger.exception("Could not build email %s", email.pk)
        _mark(email, Status.FAILED)
    else:
        _mark(email, Status.SENT, sent_at=timezone.now())


def send_queued():
    """Send everything ready. Returns how many were handled."""
    # A worker died on these. They may have gone out, so they are not sent again.
    Email.objects.filter(
        status=Status.SENDING, updated_at__lte=timezone.now() - STUCK_AFTER
    ).update(status=Status.FAILED, updated_at=timezone.now())

    handled = 0
    while (email := _claim()) is not None:
        _send(email)
        handled += 1
    return handled
