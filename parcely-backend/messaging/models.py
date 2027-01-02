from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator
from django.db import models

from accounts.models import Customer
from billing.models import Payment
from common.models import TimestampedModel
from messaging.schema import (
    PLACEHOLDERS,
    check_placeholders,
    default_email_style,
    placeholders_in,
    validate_email_style,
)
from products.models import Plan, Product
from s3.models import Blob
from store.models import StoreFront

SUBJECT_MAX = 200
BODY_MAX = 20_000


class SavedEmail(TimestampedModel):
    """An email the seller wrote and can send again: its words and its branding."""
    storefront = models.ForeignKey(StoreFront, on_delete=models.CASCADE, related_name="saved_emails")
    name = models.CharField(max_length=100)
    subject = models.CharField(max_length=SUBJECT_MAX)
    # The same markup as a storefront text block. See messaging.render.
    body = models.TextField(validators=[MaxLengthValidator(BODY_MAX)])
    style = models.JSONField(default=default_email_style, validators=[validate_email_style])
    logo_image = models.ForeignKey(Blob, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    # Set instead of deleting. A finished campaign still points here for its name.
    archived_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        check_placeholders(self.subject or "", self.body or "")
        # An edit reaches every send that has not started, so it has to suit them too.
        if (
            self.pk
            and placeholders_in(self.subject, self.body) - PLACEHOLDERS
            and self.campaigns.filter(send_at__isnull=False, started_at__isnull=True).exists()
        ):
            raise ValidationError(
                "This email is scheduled as a mass email, so it can't use {{product_name}}."
            )
        if self.logo_image is not None:
            if self.logo_image.uploader_id != self.storefront.owner_id:
                raise ValidationError("Logo image must be uploaded by the storefront owner")
            if not self.logo_image.mime.startswith("image/"):
                raise ValidationError("Logo image must be an image")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Campaign(TimestampedModel):
    """When a saved email goes out, and to whom.

    Two kinds, told apart by which column is set:
        plan       automatic, to each buyer on their first purchase of that plan
        send_at    a mass email, once. "Send now" is a send_at of this moment.
    """
    storefront = models.ForeignKey(StoreFront, on_delete=models.CASCADE, related_name="campaigns")
    # RESTRICT rather than PROTECT, which would also stop the storefront being deleted.
    saved_email = models.ForeignKey(SavedEmail, on_delete=models.RESTRICT, related_name="campaigns")

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, null=True, blank=True, related_name="campaigns")
    send_at = models.DateTimeField(null=True, blank=True)

    # Mass emails only. Null sends to everyone who has bought from the storefront.
    audience_product = models.ForeignKey(Product, on_delete=models.CASCADE, null=True, blank=True, related_name="+")

    is_active = models.BooleanField(default=True)

    # Mass emails only: when its recipients were queued. Nothing can change after that.
    started_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        if (self.plan_id is None) == (self.send_at is None):
            raise ValidationError("Choose either a plan or a time to send.")
        if self.saved_email.storefront_id != self.storefront_id:
            raise ValidationError("That email belongs to another storefront")
        if self.plan_id is not None:
            if self.plan.product.storefront_id != self.storefront_id:
                raise ValidationError("That plan belongs to another storefront")
            if self.audience_product_id is not None:
                raise ValidationError("A purchase email only goes to the buyer")
            return
        if self.audience_product_id and self.audience_product.storefront_id != self.storefront_id:
            raise ValidationError("That product belongs to another storefront")
        # Required by anti-spam law on marketing email.
        if not self.storefront.mailing_address.strip():
            raise ValidationError("Add your mailing address in Settings before sending a mass email.")
        check_placeholders(self.saved_email.subject, self.saved_email.body, PLACEHOLDERS)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(plan__isnull=True) ^ models.Q(send_at__isnull=True),
                name="campaign_plan_or_send_at",
            ),
            models.UniqueConstraint(
                fields=["plan"],
                condition=models.Q(plan__isnull=False),
                name="uniq_campaign_plan",
                violation_error_message="This plan already has a purchase email.",
            ),
        ]


class Email(TimestampedModel):
    """One message to or from one customer. Also the outbox: see messaging.outbox.

    A direct message has neither a campaign nor a payment. Checking the campaign alone is
    not enough, because deleting a purchase email clears it from the ones already sent.
    """

    class Direction(models.TextChoices):
        TO_BUYER = "to_buyer", "To buyer"
        TO_SELLER = "to_seller", "To seller"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"  # unsubscribed or blocked after it was queued

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="emails")
    storefront = models.ForeignKey(StoreFront, on_delete=models.CASCADE, related_name="emails")
    direction = models.CharField(max_length=16, choices=Direction.choices)
    campaign = models.ForeignKey(Campaign, on_delete=models.SET_NULL, null=True, blank=True, related_name="emails")
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, null=True, blank=True, related_name="emails")

    # Copied as sent, so editing a saved email leaves history alone.
    subject = models.CharField(max_length=SUBJECT_MAX)
    body = models.TextField()
    html = models.TextField()

    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    attempts = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField(null=True, blank=True)

    # When the seller opened a buyer's message. Never set on anything else.
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            # The idempotency gates: a redelivered webhook, or a mass send run twice.
            models.UniqueConstraint(
                fields=["campaign", "payment"],
                condition=models.Q(payment__isnull=False),
                name="uniq_email_campaign_payment",
            ),
            models.UniqueConstraint(
                fields=["campaign", "customer"],
                condition=models.Q(campaign__isnull=False, payment__isnull=True),
                name="uniq_email_campaign_customer",
            ),
        ]
        indexes = [
            models.Index(fields=["storefront", "customer", "-created_at"]),
            models.Index(fields=["status", "created_at"]),
        ]
