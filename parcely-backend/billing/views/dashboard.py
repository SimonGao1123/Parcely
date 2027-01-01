"""The seller's view of who bought from one storefront.

Every view resolves the storefront through owner=request.user first, so another user's
slug is a 404 - the same answer products/views.py and requireStorefrontOwner give - and
nothing below it can be reached for a store the caller does not own. Clerk-only, through
the project default permission.
"""

import logging

import stripe
from django.db.models import Case, Count, Exists, F, IntegerField, OuterRef, Q, Subquery, Sum, When
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Customer
from billing import reversals, stripe_checkout, subscription_actions
from billing.models import (
    ENDED_SUBSCRIPTION_STATUSES,
    LIVE_SUBSCRIPTION_STATUSES,
    Order,
    Payment,
    Subscription,
)
from billing.serializers import (
    RefundRequestSerializer,
    SellerCustomerSerializer,
    SellerPaymentSerializer,
    SellerSubscriptionSerializer,
)
from billing.views.purchases import (
    act_on_subscription,
    payments_at,
    payments_for,
    subscriptions_for,
)
from store.models import StoreFront

logger = logging.getLogger(__name__)


def _owned_storefront(request, kwargs):
    return get_object_or_404(
        StoreFront, slug=kwargs["storefront_slug"], owner=request.user
    )


class StoreOrdersAPIView(generics.ListAPIView):
    serializer_class = SellerPaymentSerializer

    def get_queryset(self):
        storefront = _owned_storefront(self.request, self.kwargs)
        return payments_at(
            payments_for(Customer.objects.filter(seller=storefront.owner_id)), storefront
        ).select_related("customer__seller")


class RefundPaymentAPIView(APIView):
    """Send some or all of one payment back to the buyer.

    Subscriptions are untouched: refunding a renewal does not stop the next one.
    """

    def post(self, request, *args, **kwargs):
        storefront = _owned_storefront(request, kwargs)
        payments = payments_at(
            payments_for(Customer.objects.filter(seller=request.user)), storefront
        ).select_related("customer__seller")
        payment = get_object_or_404(payments, pk=kwargs["payment_id"])
        wanted = RefundRequestSerializer(data=request.data)
        wanted.is_valid(raise_exception=True)

        try:
            pending = reversals.refund(
                payment,
                wanted.validated_data["amount_cents"],
                wanted.validated_data["refunded_cents"],
            )
        except reversals.RefundConflict as problem:
            return Response({"detail": str(problem)}, status=status.HTTP_409_CONFLICT)
        except reversals.RefundRefused as problem:
            return Response({"detail": str(problem)}, status=status.HTTP_400_BAD_REQUEST)
        except stripe.InvalidRequestError as problem:
            logger.warning("Stripe refused a refund of payment %s: %s", payment.pk, problem)
            return Response(
                {"detail": "Stripe won't refund this payment. Check it in Stripe."},
                status=status.HTTP_409_CONFLICT,
            )
        except stripe.StripeError:
            logger.warning("Could not refund payment %s", payment.pk)
            return Response(
                {"detail": "Could not reach the payment provider. Try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(
            {**SellerPaymentSerializer(payments.get(pk=payment.pk)).data, "pending": pending}
        )


class StoreSubscriptionsAPIView(generics.ListAPIView):
    serializer_class = SellerSubscriptionSerializer

    def get_queryset(self):
        storefront = _owned_storefront(self.request, self.kwargs)
        qs = subscriptions_for(Customer.objects.filter(seller=storefront.owner_id)).filter(
            product__storefront=storefront
        ).select_related("customer")
        wanted = self.request.query_params.get("status")
        if wanted == "live":
            qs = qs.filter(status__in=LIVE_SUBSCRIPTION_STATUSES)
        elif wanted == "ended":
            qs = qs.exclude(status__in=LIVE_SUBSCRIPTION_STATUSES)
        return qs


def _count(queryset):
    """A correlated COUNT, so per-customer figures don't multiply across joins."""
    return Coalesce(
        Subquery(
            queryset.order_by().values("customer").annotate(n=Count("pk")).values("n"),
            output_field=IntegerField(),
        ),
        0,
    )


def _customers_of(storefront):
    store_orders = Order.objects.filter(plan__product__storefront=storefront)
    store_payments = Payment.objects.filter(
        customer=OuterRef("pk"), pk__in=store_orders.values("payment")
    )
    live = Subscription.objects.filter(
        customer=OuterRef("pk"), status__in=LIVE_SUBSCRIPTION_STATUSES
    )
    return (
        Customer.objects.filter(seller=storefront.owner_id)
        .filter(
            Exists(store_orders.filter(customer=OuterRef("pk")))
            | Exists(Subscription.objects.filter(
                customer=OuterRef("pk"), product__storefront=storefront
            ))
        )
        .annotate(
            payment_count=_count(store_payments),
            total_spent_cents=Coalesce(
                Subquery(
                    store_payments.order_by()
                    .values("customer")
                    .annotate(total=Sum(
                        # What the seller has kept. A lost dispute took all of it back.
                        Case(
                            When(dispute_status="lost", then=0),
                            default=F("amount_cents") - F("refunded_cents"),
                        )
                    ))
                    .values("total"),
                    output_field=IntegerField(),
                ),
                0,
            ),
            live_subscription_count=_count(live.filter(product__storefront=storefront)),
            seller_live_subscription_count=_count(live),
        )
        .order_by("-created_at", "-id")
    )


class StoreCustomersAPIView(generics.ListAPIView):
    serializer_class = SellerCustomerSerializer

    def get_queryset(self):
        return _customers_of(_owned_storefront(self.request, self.kwargs))


def _customer_response(storefront, customer_id):
    customer = _customers_of(storefront).filter(pk=customer_id).first()
    return Response(SellerCustomerSerializer(customer).data if customer else None)


class RemoveCustomerAPIView(APIView):
    """Cancel a buyer's subscriptions, close their open checkouts and refuse new ones.

    Not a delete - payments, orders and subscriptions PROTECT the row, and the seller's
    records need it. Covers every storefront the seller owns, because a Customer is per
    seller: a buyer removed at one store and still subscribed at another is not removed.
    """

    def post(self, request, *args, **kwargs):
        storefront = _owned_storefront(request, kwargs)
        customer = get_object_or_404(
            Customer, pk=kwargs["customer_id"], seller=request.user
        )

        # Blocked first, so a checkout cannot start while the rest runs.
        if customer.blocked_at is None:
            Customer.objects.filter(pk=customer.pk).update(blocked_at=timezone.now())

        # Sessions first, so one paid at this moment is more likely to be a subscription we
        # know about by the time those are cancelled. The webhook catches the rest.
        account_id = request.user.stripe_account_id
        try:
            finished = not stripe_checkout.expire_open_sessions(customer, account_id)
        except stripe.StripeError:
            logger.warning("Could not list open sessions for customer %s", customer.pk)
            finished = False

        # Everything not over, rather than only the live ones: a paused or incomplete
        # subscription can still start charging.
        subscription_ids = (
            Subscription.objects.filter(customer=customer)
            .exclude(status__in=ENDED_SUBSCRIPTION_STATUSES)
            .values_list("stripe_subscription_id", flat=True)
            .distinct()
        )
        for subscription_id in subscription_ids:
            finished = subscription_actions.end_now(subscription_id, account_id) and finished

        if not finished:
            # The block stands and whatever was closed stays closed. Running it again only
            # touches what is left, so a retry finishes the job.
            return Response(
                {
                    "detail": "Blocked, but some subscriptions or open checkouts could not "
                    "be cancelled. Try again."
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return _customer_response(storefront, customer.pk)


class CancelSubscriptionAPIView(APIView):
    """End one subscription without blocking the buyer or touching their others.

    It runs to the end of what they paid for, and until then they can still resume it. A
    seller who wants someone gone removes the customer instead. There is no resume here: it
    would let a seller restart charges on a buyer who had cancelled.
    """

    def post(self, request, *args, **kwargs):
        storefront = _owned_storefront(request, kwargs)
        subscriptions = subscriptions_for(
            Customer.objects.filter(seller=request.user)
        ).filter(product__storefront=storefront).select_related("customer__seller")
        subscription = get_object_or_404(subscriptions, pk=kwargs["subscription_id"])
        error = act_on_subscription(subscription_actions.cancel, subscription)
        return error or Response(
            SellerSubscriptionSerializer(subscriptions.get(pk=subscription.pk)).data
        )


class UnblockCustomerAPIView(APIView):
    """Lets the buyer check out again. Resubscribes no one."""

    def post(self, request, *args, **kwargs):
        storefront = _owned_storefront(request, kwargs)
        customer = get_object_or_404(
            Customer, pk=kwargs["customer_id"], seller=request.user
        )
        Customer.objects.filter(pk=customer.pk).update(blocked_at=None)
        return _customer_response(storefront, customer.pk)
