"""A buyer's own purchases.

Two doors onto the same lists:
    billing/purchases/...                  signed in, every storefront the buyer ever paid,
                                           narrowed by ?storefront=<slug> when given
    storefronts/<slug>/purchases/...       one storefront - signed in, or a purchases token

A signed-in buyer owns the Customers linked to them and the ones under their Clerk email.
Clerk has verified that address, and it is what catches a guest purchase made before the
account existed. A guest gets only the one Customer their purchases-scope code proved.
The checkout token is never accepted here; see accounts/buyer_session.py.
"""

from django.db.models import Case, IntegerField, Prefetch, Q, When
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.buyer_session import purchases_buyer_from_request
from accounts.models import Customer
from billing.models import LIVE_SUBSCRIPTION_STATUSES, Order, Payment, Subscription
from billing.serializers import (
    PaymentSerializer,
    PurchasedStorefrontSerializer,
    SubscriptionSerializer,
)
from store.models import StoreFront


def signed_in_customers(user):
    return Customer.objects.filter(Q(user=user) | Q(email__iexact=user.email))


def payments_for(customers):
    return (
        Payment.objects.filter(customer__in=customers)
        .prefetch_related(
            Prefetch(
                "orders",
                queryset=Order.objects.select_related("plan__product__storefront").order_by("id"),
            )
        )
        .order_by("-created_at", "-id")
    )


def payments_at(payments, storefront):
    # A Payment carries no storefront of its own; its lines do, and every line of one
    # payment is from the same storefront. A payment whose every line was unresolvable has
    # no lines at all, so it matches no storefront and shows only on the unfiltered list.
    return payments.filter(
        pk__in=Order.objects.filter(plan__product__storefront=storefront).values("payment")
    )


def subscriptions_for(customers):
    return (
        Subscription.objects.filter(customer__in=customers)
        .select_related("plan", "product__storefront")
        .prefetch_related(
            Prefetch(
                "orders",
                queryset=Order.objects.select_related("payment").order_by("-created_at"),
            )
        )
        # Live first: the one a buyer is still paying for matters more than one they left.
        .annotate(
            _ended=Case(
                When(status__in=LIVE_SUBSCRIPTION_STATUSES, then=0),
                default=1,
                output_field=IntegerField(),
            )
        )
        .order_by("_ended", "-created_at", "-id")
    )


class _MyPurchasesAPIView(generics.ListAPIView):
    def _storefront(self):
        """The ?storefront=<slug> filter: None when absent, False when it names nothing."""
        slug = self.request.query_params.get("storefront")
        if not slug:
            return None
        # Not limited to published storefronts: a store that went back to draft after
        # selling still has the buyer's receipts.
        return StoreFront.objects.filter(slug=slug).first() or False


class MySubscriptionsAPIView(_MyPurchasesAPIView):
    serializer_class = SubscriptionSerializer

    def get_queryset(self):
        qs = subscriptions_for(signed_in_customers(self.request.user))
        storefront = self._storefront()
        if storefront is False:
            return qs.none()
        return qs if storefront is None else qs.filter(product__storefront=storefront)


class MyPaymentsAPIView(_MyPurchasesAPIView):
    serializer_class = PaymentSerializer

    def get_queryset(self):
        qs = payments_for(signed_in_customers(self.request.user))
        storefront = self._storefront()
        if storefront is False:
            return qs.none()
        return qs if storefront is None else payments_at(qs, storefront)


class MyPurchasedStorefrontsAPIView(generics.ListAPIView):
    """Every storefront this account has bought from - the choices for the filter above.

    Unpaginated: it is bounded by how many stores one person shops at, and the filter
    needs all of them at once.
    """

    serializer_class = PurchasedStorefrontSerializer
    pagination_class = None

    def get_queryset(self):
        customers = signed_in_customers(self.request.user)
        # Subscriptions as well as orders: a subscription that never reached a paid
        # invoice (incomplete) has no Order yet, but is still listed on the page.
        return (
            StoreFront.objects.filter(
                Q(products__plans__orders__customer__in=customers)
                | Q(products__subscriptions__customer__in=customers)
            )
            .distinct()
            .select_related("logo_image")
            .order_by("title", "id")
        )


class _StorePurchasesAPIView(generics.ListAPIView):
    """AllowAny because a guest is identified by the purchases token, not Clerk.

    Only what was bought at this storefront. The Customer spans every storefront its
    seller owns, so it narrows to the seller and each list narrows again to this store.
    """

    permission_classes = [AllowAny]

    def _customers(self):
        if self.request.user.is_authenticated:
            return signed_in_customers(self.request.user).filter(seller=self.storefront.owner_id)
        customer = purchases_buyer_from_request(self.request, self.storefront)
        if customer is None:
            return None
        return Customer.objects.filter(pk=customer.pk)

    def list(self, request, *args, **kwargs):
        self.storefront = get_object_or_404(
            StoreFront, slug=self.kwargs["storefront_slug"], is_draft=False
        )
        customers = self._customers()
        if customers is None:
            return Response(
                {"detail": "Verify your email to see your purchases."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        self._customer_qs = customers
        return super().list(request, *args, **kwargs)


class StoreSubscriptionsAPIView(_StorePurchasesAPIView):
    serializer_class = SubscriptionSerializer

    def get_queryset(self):
        return subscriptions_for(self._customer_qs).filter(product__storefront=self.storefront)


class StorePaymentsAPIView(_StorePurchasesAPIView):
    serializer_class = PaymentSerializer

    def get_queryset(self):
        return payments_at(payments_for(self._customer_qs), self.storefront)
