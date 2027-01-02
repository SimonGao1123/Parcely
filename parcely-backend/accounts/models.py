from django.db import models
from common.models import TimestampedModel
from django.core.exceptions import ValidationError
from datetime import datetime, timedelta
from django.utils import timezone
# Create your models here.


class CardPaymentsStatus(models.TextChoices):
    """Mirrors Stripe's card_payments capability status verbatim - values are
    assigned straight from the API response, so they must not diverge."""
    ACTIVE = "active", "Active"
    PENDING = "pending", "Pending"
    RESTRICTED = "restricted", "Restricted"
    UNSUPPORTED = "unsupported", "Unsupported"


class Currency(models.TextChoices): # can be expanded to include other currencies
    USD = "usd", "USD"
    EUR = "eur", "EUR"
    CAD = "cad", "CAD"


class AppUser(TimestampedModel):
    email = models.EmailField(unique=True, db_index=True)
    clerk_id = models.CharField(max_length=255, unique=True, db_index=True)
    username = models.CharField(max_length=255, unique=True, db_index=True)
    first_name = models.CharField(max_length=255)
    last_name = models.CharField(max_length=255)
    profile_picture = models.URLField(blank=True, null=True)

    stripe_account_id = models.CharField(max_length=255, blank=True, null=True, unique=True)

    # Null until a connected account exists - distinct from all four Stripe values.
    card_payments_status = models.CharField(
        max_length=255, blank=True, null=True, choices=CardPaymentsStatus.choices
    )

    # Cleared instead of deleting when Clerk sends user.deleted for a seller who
    # still has Customers - PROTECT would otherwise make the webhook retry forever.
    is_active = models.BooleanField(default=True)

    # Seller-wide, not per storefront: a buyer's Customer is scoped to the seller and
    # Stripe refuses a Customer active subscriptions in two currencies, so every
    # storefront the seller owns has to price in this one.
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.USD)

    is_authenticated = True
    is_anonymous = False

    @property
    def can_sell(self) -> bool:
        """The single definition of the selling gate - checkout must reuse this
        rather than comparing the status string again."""
        return self.card_payments_status == CardPaymentsStatus.ACTIVE

    @property
    def currency_locked(self) -> bool:
        # Currency is baked into every Stripe Price and immutable there, so once one
        # exists in any storefront a change would charge buyers in a currency they
        # weren't shown.
        return self.storefronts.filter(products__plans__stripe_price_id__isnull=False).exists()

    class Meta:
        verbose_name = 'User'
        verbose_name_plural = 'Users'

class Customer(TimestampedModel):
    user = models.ForeignKey(AppUser, on_delete=models.SET_NULL, related_name="buyer_profiles", null=True, blank=True) # possibly anon 

    seller = models.ForeignKey(AppUser, on_delete=models.PROTECT, related_name="customers") # customer must be scoped to a seller

    email = models.EmailField()

    email_verified_at = models.DateTimeField()

    # Null until the first checkout - the row is created before Stripe is called.
    stripe_customer_id = models.CharField(max_length=255, unique=True, null=True, blank=True)

    # Set when the seller removes this buyer. Checkout refuses a blocked customer, but
    # the row and its history stay - payments, orders and subscriptions PROTECT it, and
    # clearing this is the whole of an unblock. Per seller, so it covers every storefront
    # the seller owns.
    blocked_at = models.DateTimeField(null=True, blank=True)

    # Set when the buyer unsubscribes. Stops mass emails from every storefront the seller
    # owns; purchase emails and direct messages still arrive.
    marketing_opt_out_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["seller", "email"], name="uniq_customer_seller_email"),
            models.UniqueConstraint(fields=["seller", "user"], condition=models.Q(user__isnull=False), name="uniq_customer_seller_user"),
        ]

OTP_TTL = timedelta(minutes=10)


def default_expiration_time() -> datetime:
    return timezone.now() + OTP_TTL

class EmailVerification(TimestampedModel):
    email = models.EmailField()

    seller = models.ForeignKey(AppUser, on_delete=models.CASCADE, related_name="+")

    code_hash = models.CharField(max_length=64)

    expires_at = models.DateTimeField(default=default_expiration_time)

    consumed_at = models.DateTimeField(null=True, blank=True)

    attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        indexes = [models.Index(fields=["email", "seller", "-created_at"])]