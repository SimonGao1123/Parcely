"""Cancelling, resuming and changing the card on a subscription, for whoever is allowed to.

The views own who may act; this module owns what happens at Stripe. Stripe's answer is
written to our rows straight away, so the page is right before the webhook lands. The
webhook then writes the same values again.
"""

import logging

import stripe

from billing import stripe_checkout
from billing.connect_api import _client
from billing.models import ENDED_SUBSCRIPTION_STATUSES, SubscriptionStatus
from billing.stripe_checkout import BuyerBlocked
from billing.webhooks.payment_events import mark_subscription_ended, sync_subscription

logger = logging.getLogger(__name__)

# Nothing is owed, so the buyer keeps what they have paid for (or the trial) to its end.
_RUNS_TO_PERIOD_END = [SubscriptionStatus.ACTIVE, SubscriptionStatus.TRIALING]


class SubscriptionEnded(Exception):
    """Already over at Stripe, which cannot restart it. Our rows now say so too."""


def _options(subscription):
    return {"stripe_account": subscription.customer.seller.stripe_account_id}


def _retrieve_running(subscription):
    # Read fresh: our row can be behind, and whether it is overdue decides what cancel does.
    stripe_sub = _client.v1.subscriptions.retrieve(
        subscription.stripe_subscription_id, {}, _options(subscription)
    )
    if stripe_sub.status in ENDED_SUBSCRIPTION_STATUSES:
        mark_subscription_ended(stripe_sub)
        raise SubscriptionEnded()
    return stripe_sub


def _set_ending(subscription, ending):
    stripe_sub = _client.v1.subscriptions.update(
        subscription.stripe_subscription_id,
        {"cancel_at_period_end": ending},
        _options(subscription),
    )
    sync_subscription(
        stripe_sub, subscription.customer.seller.stripe_account_id, subscription.customer
    )


def cancel(subscription) -> None:
    """Stop it renewing. It ends when the paid period or trial does.

    An overdue one ends now instead: there is no paid time left, and leaving it would let
    Stripe keep retrying the card. Raises SubscriptionEnded or a StripeError.
    """
    stripe_sub = _retrieve_running(subscription)
    if stripe_sub.status in _RUNS_TO_PERIOD_END:
        _set_ending(subscription, True)
        return
    mark_subscription_ended(
        _client.v1.subscriptions.cancel(
            subscription.stripe_subscription_id, {}, _options(subscription)
        )
    )


def resume(subscription) -> None:
    """Undo a cancel that has not taken effect. Same subscription, dates and trial, so
    nothing is charged until it would have renewed anyway.

    Raises SubscriptionEnded, BuyerBlocked or a StripeError.
    """
    if subscription.customer.blocked_at is not None:
        raise BuyerBlocked()
    _retrieve_running(subscription)
    _set_ending(subscription, False)


def change_card(subscription) -> dict:
    """The Stripe page where the buyer enters a new card, as {"url": ...}.

    Raises SubscriptionEnded, BuyerBlocked or a StripeError.
    """
    if subscription.customer.blocked_at is not None:
        raise BuyerBlocked()
    _retrieve_running(subscription)
    return {"url": stripe_checkout.card_session(subscription).url}


def end_now(subscription_id, account_id) -> bool:
    """Cancel immediately, whatever was paid for. For removing a buyer.

    False if Stripe could not be made to end it, so the caller can offer a retry.
    """
    options = {"stripe_account": account_id}
    try:
        try:
            stripe_sub = _client.v1.subscriptions.cancel(subscription_id, {}, options)
        except stripe.InvalidRequestError:
            # Most often already cancelled at Stripe, with our row not yet told.
            stripe_sub = _client.v1.subscriptions.retrieve(subscription_id, {}, options)
    except stripe.StripeError:
        stripe_sub = None
    if stripe_sub is None or stripe_sub.status not in ENDED_SUBSCRIPTION_STATUSES:
        logger.warning("Could not cancel %s", subscription_id)
        return False
    mark_subscription_ended(stripe_sub)
    return True
