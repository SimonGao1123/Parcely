"""Creates the Checkout Session a buyer pays on.

Mirrors products.stripe_catalog: this module talks to Stripe, the view owns HTTP and
validation. Direct charges, so everything is created on the seller's connected account -
that is where the Prices live, and a customer minted on the platform account cannot pay
for them.

Two entry points rather than one, because the two purchases are genuinely different calls:
a cart is many one-time lines in payment mode, a subscription is exactly one recurring line
in subscription mode with a trial. Folded together, a single recurring item dragged a
five-item cart into subscription mode and put the rest on an invoice.

Nothing here writes a Payment or an Order. Money has not moved when a session is created;
those rows belong to the webhook handlers.
"""

import hashlib

import stripe
from django.conf import settings

from billing.connect_api import _client
from billing.models import Payment


def _account_id(storefront) -> str:
    return storefront.owner.stripe_account_id


def ensure_stripe_customer(customer, storefront) -> str:
    """The buyer's cus_ on this seller's account, created on first checkout.

    Deliberately lazy: a Customer row is written the moment an email is verified, and most
    of those never buy anything. Minting the Stripe object here keeps the connected
    account free of rows for people who only ever typed in an address.
    """
    if customer.stripe_customer_id:
        return customer.stripe_customer_id

    stripe_customer = _client.v1.customers.create(
        {
            "email": customer.email,
            "metadata": {
                "customer_id": str(customer.id),
                "seller_id": str(customer.seller_id),
            },
        },
        {"stripe_account": _account_id(storefront)},
    )
    customer.stripe_customer_id = stripe_customer.id
    customer.save(update_fields=["stripe_customer_id", "updated_at"])
    return stripe_customer.id


def _create(*, customer, storefront, params, idempotency_key=None):
    """Fill in the parts both kinds of session share and make the call.

    Without an idempotency_key the SDK generates one per call and reuses it across its
    own network retries, so a retried request still makes only one session.
    """
    options = {"stripe_account": _account_id(storefront)}
    if idempotency_key:
        options["idempotency_key"] = idempotency_key

    params = {
        "customer": ensure_stripe_customer(customer, storefront),
        # The literal braces are Stripe's placeholder - it substitutes the real id on
        # redirect, so this must not be interpolated here.
        "success_url": (
            f"{settings.FRONTEND_URL}/{storefront.slug}/checkout/success"
            "?session_id={CHECKOUT_SESSION_ID}"
        ),
        "cancel_url": f"{settings.FRONTEND_URL}/{storefront.slug}/cart",
        **params,
    }

    return _client.v1.checkout.sessions.create(params, options)


class CartSessionPending(Exception):
    """The cart's last session was paid and the webhook has not recorded it yet.

    Starting another session now would let the buyer pay twice for the same items, so
    the view refuses until fulfilment clears the cart.
    """


def _cart_fingerprint(items) -> str:
    # The price id is in here, not just the plan, so a price edit makes the open session
    # stale: it would charge the old amount for a plan that now costs something else.
    text = ";".join(f"{i.plan_id}:{i.plan.stripe_price_id}x{i.quantity}" for i in items)
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def cart_session(*, customer, cart, items, storefront):
    """The session to send the buyer to: the cart's open one if it still describes this
    purchase, otherwise a new one.

    The caller must hold the cart row lock for the whole call. The lock is what stops a
    double click from making two sessions, which an idempotency key used to do - but a
    key also replayed a completed session to a buyer purchasing the same items again,
    and refused outright when a different buyer or a new price reused it.
    """
    fingerprint = _cart_fingerprint(items)
    if cart.stripe_checkout_session_id:
        existing = _resumable_cart_session(
            cart.stripe_checkout_session_id,
            stripe_customer_id=ensure_stripe_customer(customer, storefront),
            fingerprint=fingerprint,
            storefront=storefront,
        )
        if existing is not None:
            return existing
    return _create_cart_session(
        customer=customer, cart=cart, items=items, storefront=storefront,
        fingerprint=fingerprint,
    )


def _resumable_cart_session(session_id, *, stripe_customer_id, fingerprint, storefront):
    """The stored session if the buyer can carry on with it, else None.

    A stale session that is still open is expired on the way out, so a cart never has
    two payable sessions: paying an old one from a forgotten tab would charge for items
    the buyer has since removed.
    """
    options = {"stripe_account": _account_id(storefront)}
    try:
        session = _client.v1.checkout.sessions.retrieve(session_id, {}, options)
    except stripe.InvalidRequestError:
        # Unknown to this account, e.g. the seller re-onboarded. Nothing to resume.
        return None

    if session.status == "open":
        metadata = getattr(session, "metadata", None)
        if (
            session.customer == stripe_customer_id
            and getattr(metadata, "cart_fingerprint", None) == fingerprint
        ):
            return session
        # A different buyer ("Not you?") or different contents. If the buyer pays it in
        # another tab between the retrieve and this call, Stripe refuses the expire and
        # the StripeError reaches the view as a 502; the retry then sees `complete`.
        _client.v1.checkout.sessions.expire(session_id, {}, options)
        return None

    if session.status == "complete" and not Payment.objects.filter(
        stripe_checkout_session_id=session_id
    ).exists():
        raise CartSessionPending()

    # Expired, or complete and already fulfilled.
    return None


def _create_cart_session(*, customer, cart, items, storefront, fingerprint):
    """A one-time purchase of everything in the cart.

    Always payment mode: the cart refuses subscription plans, so no line here can be
    recurring. No expires_at either - nothing is reserved, so there is no local deadline to
    keep a session in step with, and Stripe's 24-hour default costs nothing.
    """
    # From stripe_price_id, never price_cents. The Price is what Stripe will actually
    # charge, so totalling anything else here would show the buyer one number and bill
    # another.
    line_items = [
        {"price": item.plan.stripe_price_id, "quantity": item.quantity}
        for item in items
    ]

    return _create(
        customer=customer,
        storefront=storefront,
        params={
            "mode": "payment",
            "line_items": line_items,
            # Makes Stripe email a receipt whatever the seller's own email settings say.
            # Payment mode only - subscription receipts are sent from invoice.paid.
            "payment_intent_data": {"receipt_email": customer.email},
            "metadata": {
                "customer_id": str(customer.id),
                "cart_id": str(cart.id),
                "storefront_id": str(storefront.id),
                # Read back by _resumable_cart_session to tell whether this session still
                # matches the cart, without listing its line items.
                "cart_fingerprint": fingerprint,
            },
        },
    )


def create_subscription_session(*, customer, plan, storefront, reservation):
    """A single subscription, bought directly rather than through a cart.

    `reservation` is the capacity claim already written for this buyer. Its deadline is the
    session's expires_at rather than a fresh clock reading: that value is sent under an
    idempotency key, and Stripe rejects a replayed key whose parameters have shifted.
    """
    metadata = {
        "customer_id": str(customer.id),
        "plan_id": str(plan.id),
        "product_id": str(plan.product_id),
        "storefront_id": str(storefront.id),
        "reservation_id": str(reservation.id),
    }

    subscription_data = {"metadata": metadata}
    if plan.trial_period_days:
        # Per-item trials do not exist; this applies to the whole subscription. With one
        # plan per session there is nothing left for it to disagree with.
        subscription_data["trial_period_days"] = plan.trial_period_days

    return _create(
        customer=customer,
        storefront=storefront,
        params={
            "mode": "subscription",
            # Back to the plan's own subscribe page, not the cart it never passed through.
            # The reservation is deliberately left standing: claim() hands the same live
            # one back, so the same idempotency key replays this same open session and
            # Continue resumes it.
            "cancel_url": f"{settings.FRONTEND_URL}/{storefront.slug}/subscribe/{plan.id}",
            # Quantity is always 1 - a buyer may hold only one live subscription per
            # product, so two of the same seat is not something that can be sold.
            "line_items": [{"price": plan.stripe_price_id, "quantity": 1}],
            "metadata": metadata,
            "subscription_data": subscription_data,
            # Stripe defaults this to 24 hours, which would hold a capacity slot for a day
            # after the buyer wandered off. Kept in step with the local reservation.
            "expires_at": int(reservation.expires_at.timestamp()),
        },
        # The deadline is in the key, not merely in the parameters: a lapsed reservation
        # that was reused gets a fresh key, so Stripe mints a new session rather than
        # handing back the expired one it made half an hour ago.
        idempotency_key=f"sub-{reservation.id}-{int(reservation.expires_at.timestamp())}",
    )
