"""Read-only shapes of what a buyer bought, shared by the buyer's Purchases views and the
seller's dashboard. Nothing here writes: every row is the webhook's to create.
"""

from django.conf import settings
from rest_framework import serializers

from billing.address_rules import ADDRESS_FIELDS
from billing.models import Address, Order, Payment, Subscription
from s3.serializers import BlobSerializer


class _StorefrontRefSerializer(serializers.Serializer):
    title = serializers.CharField()
    slug = serializers.CharField()
    # Lets a list spanning stores flag a subscription shipping where its store no longer does.
    shipping_countries = serializers.ListField(child=serializers.CharField())


class PurchasedStorefrontSerializer(serializers.Serializer):
    """A storefront in the buyer's filter: enough to show its logo and link to its lists."""

    title = serializers.CharField()
    slug = serializers.CharField()
    logo_image = BlobSerializer(allow_null=True)


class ShippingAddressSerializer(serializers.ModelSerializer):
    """Where one payment or subscription ships."""

    class Meta:
        model = Address
        fields = ["id", *ADDRESS_FIELDS]
        read_only_fields = fields


class AddressSerializer(serializers.ModelSerializer):
    """An entry in the buyer's address book. The one shape here that is also written.

    Checks lengths and presence only; Address.clean applies the per-country rules.
    """

    class Meta:
        model = Address
        fields = ["id", *ADDRESS_FIELDS, "is_default"]
        read_only_fields = ["id"]


class _CustomerRefSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    email = serializers.EmailField()


class OrderLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = ["id", "plan_name_snapshot", "quantity", "unit_price_cents"]
        read_only_fields = fields


class PaymentSerializer(serializers.ModelSerializer):
    """One receipt - a single movement of money and the lines it paid for."""

    kind = serializers.SerializerMethodField()
    storefront = serializers.SerializerMethodField()
    orders = OrderLineSerializer(many=True, read_only=True)
    shipping_address = ShippingAddressSerializer(read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id", "created_at", "amount_cents", "currency", "card_brand", "card_last4",
            "kind", "storefront", "orders", "shipping_address", "refunded_cents",
        ]
        read_only_fields = fields

    def get_kind(self, obj):
        # A cs_ is only ever on a cart purchase; subscription money arrives on invoices.
        return "one_time" if obj.stripe_checkout_session_id else "subscription"

    def get_storefront(self, obj):
        # Payment carries no storefront of its own. Every line of one payment is from the
        # same one - a cart belongs to one storefront, a subscription to one plan - so the
        # first line answers for all of them. Reads the prefetch rather than querying.
        orders = obj.orders.all()
        if not orders:
            return None
        return _StorefrontRefSerializer(orders[0].plan.product.storefront).data


class SubscriptionSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    plan = serializers.SerializerMethodField()
    storefront = serializers.SerializerMethodField()
    card_brand = serializers.SerializerMethodField()
    card_last4 = serializers.SerializerMethodField()
    shipping_address = ShippingAddressSerializer(read_only=True)

    class Meta:
        model = Subscription
        fields = [
            "id", "status", "product_name", "plan", "unit_price_cents", "currency",
            "current_period_end", "trial_end", "cancel_at_period_end", "ended_at",
            "created_at", "storefront", "card_brand", "card_last4", "shipping_address",
        ]
        read_only_fields = fields

    def get_plan(self, obj):
        # The pricing fields lib/price.ts formats from, so the frontend names the plan
        # the same way the storefront did when it was sold.
        plan = obj.plan
        return {
            "id": plan.id,
            "title": plan.title,
            "billing_interval": plan.billing_interval,
            "billing_interval_count": plan.billing_interval_count,
            "trial_period_days": plan.trial_period_days,
        }

    def get_storefront(self, obj):
        return _StorefrontRefSerializer(obj.product.storefront).data

    def _latest_payment(self, obj):
        # Orders are prefetched newest first, so the card is whatever paid most recently.
        for order in obj.orders.all():
            return order.payment
        return None

    def get_card_brand(self, obj):
        payment = self._latest_payment(obj)
        return payment.card_brand if payment else None

    def get_card_last4(self, obj):
        payment = self._latest_payment(obj)
        return payment.card_last4 if payment else None


class SellerPaymentSerializer(PaymentSerializer):
    """Disputes are here and not on the buyer's version: they are for the seller to answer."""

    customer = _CustomerRefSerializer(read_only=True)
    stripe_url = serializers.SerializerMethodField()

    class Meta(PaymentSerializer.Meta):
        fields = PaymentSerializer.Meta.fields + [
            "customer", "dispute_status", "dispute_due_by", "stripe_url",
        ]
        read_only_fields = fields

    def get_stripe_url(self, obj):
        """This payment in the seller's own Stripe Dashboard, where disputes are answered."""
        if not obj.stripe_payment_intent_id:
            return None
        mode = "" if "_live_" in settings.STRIPE_SECRET_KEY else "/test"
        account = obj.customer.seller.stripe_account_id
        return (
            f"https://dashboard.stripe.com/{account}{mode}"
            f"/payments/{obj.stripe_payment_intent_id}"
        )


class RefundRequestSerializer(serializers.Serializer):
    amount_cents = serializers.IntegerField(min_value=1)
    # What the seller's page showed as refunded already; see reversals.refund.
    refunded_cents = serializers.IntegerField(min_value=0)


class SellerSubscriptionSerializer(SubscriptionSerializer):
    customer = _CustomerRefSerializer(read_only=True)

    class Meta(SubscriptionSerializer.Meta):
        fields = SubscriptionSerializer.Meta.fields + ["customer"]
        read_only_fields = fields


class SellerCustomerSerializer(serializers.Serializer):
    """A buyer as one storefront sees them. The counts are annotated by the view and are
    scoped to that storefront, even though the Customer row spans the seller's stores."""

    id = serializers.IntegerField()
    email = serializers.EmailField()
    created_at = serializers.DateTimeField()
    blocked_at = serializers.DateTimeField(allow_null=True)
    payment_count = serializers.IntegerField()
    total_spent_cents = serializers.IntegerField()
    live_subscription_count = serializers.IntegerField()
    # Across every storefront, because that is how many a removal would cancel.
    seller_live_subscription_count = serializers.IntegerField()
