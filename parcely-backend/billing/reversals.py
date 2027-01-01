"""Money going back: refunds a seller makes, and disputes a buyer raises with their bank.

Stripe keeps the history of both. A Payment carries only where it stands now, copied whole
from Stripe each time rather than added to, so events can repeat or arrive in any order.
"""

from datetime import UTC, datetime

import stripe
from django.db import transaction

from billing.connect_api import _client
from billing.models import Payment

# The bank already holds the money, or has given it back, so refunding too would return it
# twice. An inquiry (warning_*) has taken nothing yet, and refunding is a fair way to end it.
UNREFUNDABLE_DISPUTES = ["needs_response", "under_review", "lost"]


class RefundRefused(Exception):
    """Nothing was refunded. str() is for the seller."""


class RefundConflict(RefundRefused):
    """The payment is not in the state the seller was looking at, or Stripe won't allow it."""


def _options(payment):
    return {"stripe_account": payment.customer.seller.stripe_account_id}


def _refunded_cents(payment) -> int:
    # Added up rather than read off the charge: a refund the bank rejects later stays on
    # the list as failed, and that money never reached the buyer.
    refunds = _client.v1.refunds.list(
        {"payment_intent": payment.stripe_payment_intent_id, "limit": 100}, _options(payment)
    )
    return sum(
        refund.amount
        for refund in refunds.auto_paging_iter()
        if refund.status not in ("failed", "canceled")
    )


def _latest_dispute(payment):
    disputes = _client.v1.disputes.list(
        {"payment_intent": payment.stripe_payment_intent_id, "limit": 1}, _options(payment)
    )
    return disputes.data[0] if disputes.data else None


def _dispute_columns(dispute) -> dict:
    if dispute is None:
        return {"dispute_status": None, "dispute_due_by": None}
    due_by = getattr(dispute.evidence_details, "due_by", None)
    return {
        "dispute_status": dispute.status,
        "dispute_due_by": datetime.fromtimestamp(due_by, UTC) if due_by else None,
    }


def _write(payment, **columns):
    Payment.objects.filter(pk=payment.pk).update(**columns)


def sync_reversals(payment) -> None:
    """Copy what Stripe says has gone back. A StripeError propagates."""
    _write(
        payment,
        refunded_cents=_refunded_cents(payment),
        **_dispute_columns(_latest_dispute(payment)),
    )


def refund(payment, amount_cents: int, seen_refunded_cents: int) -> bool:
    """Send this much back to the buyer, out of the seller's Stripe balance.

    `seen_refunded_cents` is what the seller's page said had been refunded already. If that
    is out of date the refund is refused, so a double click, a retry after a timeout or a
    refund made in Stripe meanwhile cannot send the money twice.

    True if Stripe is holding it until the seller's balance covers it. Raises RefundRefused
    or a StripeError.
    """
    if not payment.stripe_payment_intent_id:
        raise RefundRefused("Nothing was charged for this order.")

    # Held across the Stripe calls so a second click waits for the first and then sees its
    # refund. It is one payment's row, so the only other thing it can hold up is a webhook.
    with transaction.atomic():
        Payment.objects.select_for_update().get(pk=payment.pk)

        refunded = _refunded_cents(payment)
        dispute = _dispute_columns(_latest_dispute(payment))
        stale = refunded != seen_refunded_cents
        disputed = dispute["dispute_status"] in UNREFUNDABLE_DISPUTES
        if not stale and not disputed:
            if amount_cents > payment.amount_cents - refunded:
                raise RefundRefused("That is more than what is left to refund.")
            made = _client.v1.refunds.create(
                {"payment_intent": payment.stripe_payment_intent_id, "amount": amount_cents},
                _options(payment),
            )
            if made.status not in ("failed", "canceled"):
                refunded += made.amount
        _write(payment, refunded_cents=refunded, **dispute)

    # Raised out here so that what was just read from Stripe is kept, and the page the
    # seller is sent back to shows it.
    if stale:
        raise RefundConflict("This order's refunds have changed. Check them and try again.")
    if disputed:
        raise RefundConflict("This payment is disputed, so it can't be refunded.")
    if made.status in ("failed", "canceled"):
        raise RefundConflict("Stripe could not make this refund.")
    return made.status == "pending"
