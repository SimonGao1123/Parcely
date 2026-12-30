import logging
from datetime import UTC, datetime

import stripe
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.buyer_session import buyer_from_request
from billing import capacity, stripe_checkout
from billing.addresses import AddressNotUsable, address_for_storefront
from billing.connect_api import _client
from billing.models import (
    LIVE_SUBSCRIPTION_STATUSES,
    Payment,
    Subscription,
    SubscriptionCheckout,
)
from billing.trials import trial_for
from cart.models import Cart
from cart.services import find_cart
from products.models import Plan
from products.serializers import ProductSummarySerializer
from store.models import StoreFront

logger = logging.getLogger(__name__)


def _blocked():
    return Response(
        {"detail": "You can't purchase from this store."}, status=status.HTTP_403_FORBIDDEN
    )


class _BuyerCheckoutAPIView(APIView):
    """Shared front door for both checkout flows.

    The buyer session token is the identity here, not Clerk - shoppers need no account.
    Without AllowAny the project-wide default would 403 every guest.
    """
    permission_classes = [AllowAny]

    @staticmethod
    def _storefront_and_buyer(request, kwargs):
        """(storefront, customer, error_response) - the caller returns the error if set."""
        storefront = get_object_or_404(
            StoreFront, slug=kwargs["storefront_slug"], is_draft=False
        )

        # Re-reads the Customer scoped to this storefront's owner rather than trusting the
        # token's payload, so a token minted at another seller cannot transact here.
        customer = buyer_from_request(request, storefront)
        if customer is None:
            return storefront, None, Response(
                {"detail": "Verify your email before checking out."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # 403 rather than a pretend 401: re-verifying cannot lift it, only the seller can.
        if customer.blocked_at is not None:
            return storefront, None, _blocked()

        # Matched on the link as well as the address: the seller's Customer row can be
        # linked to their account under an email they have since changed at Clerk.
        owner = storefront.owner
        if customer.user_id == owner.id or customer.email.lower() == (owner.email or "").lower():
            return storefront, None, Response(
                {"detail": "You can't purchase from your own store."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not storefront.owner.can_sell:
            return storefront, None, Response(
                {"detail": "This store cannot accept payments yet."},
                status=status.HTTP_409_CONFLICT,
            )

        return storefront, customer, None


class CreateCheckoutSessionAPIView(_BuyerCheckoutAPIView):
    """One-time purchases only.

    Always payment mode. Subscriptions cannot reach here - the cart refuses to hold them -
    so there is no capacity to check, no trial to apply and no reservation to take. All of
    that lives on the subscription endpoint below, the only one that can oversell anything.
    """

    def post(self, request, *args, **kwargs):
        storefront, customer, error = self._storefront_and_buyer(request, kwargs)
        if error:
            return error

        # The cart row lock that find_cart takes is held across the Stripe calls, because
        # it is what makes a double click resume one session rather than create two.
        # Unlike the Product lock the subscription view avoids holding, this one only
        # queues requests for this one cart: the buyer's own clicks and edits, and the
        # webhook emptying it.
        with transaction.atomic():
            cart = find_cart(
                storefront,
                request.user if request.user.is_authenticated else None,
                request.headers.get("X-Public-Cart-ID"),
            )
            if cart is None:
                return Response(
                    {"cart": "No cart to check out."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            items = list(cart.items.select_related("plan__product").order_by("id"))

            if not items:
                return Response(
                    {"cart": "Your cart is empty."}, status=status.HTTP_400_BAD_REQUEST
                )

            if any(not i.plan.stripe_price_id for i in items):
                return Response(
                    {"cart": "Some items are not available for purchase right now."},
                    status=status.HTTP_409_CONFLICT,
                )

            try:
                address = address_for_storefront(
                    customer, storefront, request.data.get("address_id")
                )
            except AddressNotUsable as problem:
                return Response(
                    {"detail": str(problem)}, status=status.HTTP_400_BAD_REQUEST
                )

            try:
                session = stripe_checkout.cart_session(
                    customer=customer, cart=cart, items=items, storefront=storefront,
                    address=address,
                )
            except stripe_checkout.BuyerBlocked:
                return _blocked()
            except stripe_checkout.SessionPending:
                return Response(
                    {"cart": "Your payment for this cart is still being processed."},
                    status=status.HTTP_409_CONFLICT,
                )
            except stripe.StripeError:
                return Response(
                    {"detail": "Could not start checkout, try again."},
                    status=status.HTTP_502_BAD_GATEWAY,
                )

            # Through the queryset rather than cart.save(): full_clean has nothing to add
            # here. Written whether the session is new or resumed, which is a no-op for
            # the latter.
            Cart.objects.filter(pk=cart.pk).update(stripe_checkout_session_id=session.id)

        return Response({"url": session.url, "session_id": session.id})


class CreateSubscriptionCheckoutSessionAPIView(_BuyerCheckoutAPIView):
    """Buy one subscription directly, with no cart involved.

    A cart cannot express this purchase. Stripe puts a trial on the subscription rather
    than on a line item, and one session creates at most one subscription, so two plans
    with different trials in one basket have no valid session between them. One plan per
    session removes the conflict rather than rejecting the buyer for it.
    """

    def post(self, request, *args, **kwargs):
        storefront, customer, error = self._storefront_and_buyer(request, kwargs)
        if error:
            return error

        plan_id = request.data.get("plan_id")
        if plan_id is None:
            return Response(
                {"plan_id": "This field is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Scoped to the storefront in the lookup, so a plan from another seller is a 404
        # rather than a leak that it exists at all.
        plan = get_object_or_404(
            Plan.objects.select_related("product"),
            id=plan_id,
            product__storefront=storefront,
        )

        if not plan.product.is_active:
            return Response(
                {"plan_id": "This product is not for sale."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not plan.product.is_subscription:
            return Response(
                {"plan_id": "This is a one-time product - add it to the cart instead."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not plan.stripe_price_id:
            return Response(
                {"plan_id": "This plan is not available for purchase right now."},
                status=status.HTTP_409_CONFLICT,
            )

        # Without this the buyer pays on Stripe's page and the webhook then collides with
        # uniq_subscription_customer_product_live - a charge with no subscription row. This
        # check is what keeps a real buyer from ever reaching that constraint.
        current = Subscription.objects.filter(
            customer=customer,
            product_id=plan.product_id,
            status__in=LIVE_SUBSCRIPTION_STATUSES,
        ).first()
        if current is not None and current.cancel_at_period_end:
            # Not resumed here: that restarts charges on a saved card, which the checkout
            # token must not be able to do. `code` sends the buyer to their purchases.
            return Response(
                {
                    "detail": f"Your {plan.product.name} subscription hasn't ended yet. "
                    "Resume it from your purchases.",
                    "code": "resume",
                },
                status=status.HTTP_409_CONFLICT,
            )
        if current is not None:
            return Response(
                {"plan_id": f"You are already subscribed to {plan.product.name}."},
                status=status.HTTP_409_CONFLICT,
            )

        try:
            address = address_for_storefront(
                customer, storefront, request.data.get("address_id")
            )
        except AddressNotUsable as problem:
            return Response({"detail": str(problem)}, status=status.HTTP_400_BAD_REQUEST)

        # The buyer backed out of Stripe and picked another address. The open session names
        # the old one, so it is closed before a replacement exists - before the claim, too,
        # so that a failure here leaves the reservation still pointing at it.
        retired_session_id = None
        held = capacity.live_reservation(customer, plan)
        if (
            held is not None
            and held.stripe_checkout_session_id
            and held.shipping_address_id != (address.pk if address else None)
        ):
            try:
                stripe_checkout.retire_session(held.stripe_checkout_session_id, storefront)
            except stripe_checkout.SessionPending:
                return Response(
                    {"detail": "Your payment for this subscription is still being processed."},
                    status=status.HTTP_409_CONFLICT,
                )
            except stripe.StripeError:
                return Response(
                    {"detail": "Could not start checkout, try again."},
                    status=status.HTTP_502_BAD_GATEWAY,
                )
            retired_session_id = held.stripe_checkout_session_id

        # Last, because it is the only step that writes. Every cheap rejection above
        # happens before a row is locked.
        try:
            with transaction.atomic():
                reservation = capacity.claim(customer, plan, address, retired_session_id)
        except capacity.ReservationChanged:
            return self._changed_elsewhere()
        except capacity.CapacityFull as full:
            return Response(
                {"plan_id": f"No spots left for {full.product.name}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Outside the transaction on purpose: holding the Product row lock across a network
        # round trip would queue every checkout on a popular product behind the slowest
        # buyer's connection. billing/views/onboarding.py does span a Stripe call with a
        # lock, but justifies it as once-per-seller, which this is not.
        try:
            session = stripe_checkout.create_subscription_session(
                customer=customer,
                plan=plan,
                storefront=storefront,
                reservation=reservation,
            )
        except stripe_checkout.BuyerBlocked:
            capacity.release(reservation)
            return _blocked()
        except stripe.StripeError as problem:
            if problem.http_status == status.HTTP_409_CONFLICT:
                # A double click: the first request is still creating this same session, and
                # needs the reservation it is about to attach it to.
                return self._changed_elsewhere()
            if isinstance(problem, stripe.IdempotencyError):
                # The plan was edited since the open session was made, so it can never be
                # resumed. Closed here, or the buyer is stuck until it expires.
                self._abandon(reservation, storefront)
            # Otherwise a failed call sits on a capacity slot for the full 30 minutes.
            capacity.release(reservation)
            return Response(
                {"detail": "Could not start checkout, try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if not capacity.attach_session(reservation, session.id):
            # Another tab restarted this checkout for a different address meanwhile. Its
            # session is the one that counts, so this one must not stay payable.
            try:
                stripe_checkout.expire_session(session.id, storefront)
            except stripe.StripeError:
                logger.warning("Could not expire superseded session %s", session.id)
            return self._changed_elsewhere()

        return Response({"url": session.url, "session_id": session.id})

    @staticmethod
    def _abandon(reservation, storefront):
        """Close the reservation's session so release() may drop it. If Stripe won't, both
        are left as they are."""
        session_id = reservation.stripe_checkout_session_id
        if session_id is None:
            return
        try:
            stripe_checkout.retire_session(session_id, storefront)
        except (stripe_checkout.SessionPending, stripe.StripeError):
            return
        SubscriptionCheckout.objects.filter(
            pk=reservation.pk, stripe_checkout_session_id=session_id
        ).update(stripe_checkout_session_id=None)

    @staticmethod
    def _changed_elsewhere():
        return Response(
            {"detail": "This checkout is already open in another tab. Try again."},
            status=status.HTTP_409_CONFLICT,
        )


class CheckoutPlanAPIView(APIView):
    """One subscription plan as the subscribe page shows it, before or after verification.

    Public on purpose - it is what a page block already exposes - and limited to plans a
    buyer could actually subscribe to, so a draft store or a retired product reads as a 404.
    A verified buyer's token changes only the trial, which they may have already used.
    """
    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        plan = get_object_or_404(
            Plan.objects.select_related(
                "product__display_image", "product__storefront__owner"
            ).prefetch_related(
                "product__plans"
            ),
            id=kwargs["plan_id"],
            product__storefront__slug=kwargs["storefront_slug"],
            product__storefront__is_draft=False,
            product__is_active=True,
            product__is_subscription=True,
        )
        trial = trial_for(buyer_from_request(request, plan.product.storefront), plan)
        return Response(
            {
                "plan_id": plan.id,
                "trial": {
                    "days": trial.get("trial_period_days"),
                    "ends_at": (
                        datetime.fromtimestamp(trial["trial_end"], UTC)
                        if "trial_end" in trial
                        else None
                    ),
                },
                "product": ProductSummarySerializer(
                    plan.product, context={"request": request}
                ).data,
            }
        )


class CheckoutBuyerAPIView(APIView):
    """Who this browser has verified as at this storefront, if anyone.

    The signed token is opaque to the frontend, which cannot tell a live one from an
    expired one. This is how it decides between "checking out as" and asking for a code.
    """
    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        storefront = get_object_or_404(
            StoreFront, slug=kwargs["storefront_slug"], is_draft=False
        )
        customer = buyer_from_request(request, storefront)
        if customer is None:
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        return Response(
            {"email": customer.email, "blocked": customer.blocked_at is not None}
        )


class CheckoutSessionStatusAPIView(APIView):
    """Whether a Checkout Session the buyer just returned from has been fulfilled yet.

    The buyer usually lands on the success page before the webhook does, so this answers
    from Stripe for the session's own state and from our rows for fulfilment.
    """
    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        storefront = get_object_or_404(
            StoreFront, slug=kwargs["storefront_slug"], is_draft=False
        )
        customer = buyer_from_request(request, storefront)
        not_found = Response(status=status.HTTP_404_NOT_FOUND)
        if customer is None or not customer.stripe_customer_id:
            return not_found

        session_id = kwargs["session_id"]
        if not session_id.startswith("cs_"):
            return not_found

        try:
            session = _client.v1.checkout.sessions.retrieve(
                session_id, {}, {"stripe_account": storefront.owner.stripe_account_id}
            )
        except stripe.InvalidRequestError:
            return not_found
        except stripe.StripeError:
            return Response(
                {"detail": "Could not check this payment, try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        # The same 404 as a session that does not exist: an id that leaked or was
        # guessed says nothing about whose it is.
        if session.customer != customer.stripe_customer_id:
            return not_found

        if session.mode == "subscription":
            fulfilled = bool(session.subscription) and Subscription.objects.filter(
                customer=customer, stripe_subscription_id=session.subscription
            ).exists()
        else:
            fulfilled = Payment.objects.filter(
                customer=customer, stripe_checkout_session_id=session.id
            ).exists()

        return Response(
            {
                "mode": session.mode,
                "status": session.status,
                "payment_status": session.payment_status,
                "amount_total": session.amount_total,
                "currency": session.currency,
                "fulfilled": fulfilled,
            }
        )
