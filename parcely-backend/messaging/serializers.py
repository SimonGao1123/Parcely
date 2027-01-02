from django.utils import timezone
from rest_framework import serializers

from messaging import links, render
from messaging.models import BODY_MAX, SUBJECT_MAX, Campaign, Email, SavedEmail
from messaging.schema import (
    PLACEHOLDERS,
    check_placeholders,
    style_from_storefront,
    validate_email_style,
)
from products.models import Plan, Product
from s3.models import Blob
from s3.serializers import BlobSerializer


def sample_html(storefront, subject, body, style, logo):
    """(subject, html) with stand-in values, for a seller looking at their own email."""
    values = {"first_name": "Alex", "store_name": storefront.title, "product_name": "Your product"}
    html = render.html_email(
        render.fill(body, values), style, store_name=storefront.title,
        logo_url=links.image_url(logo), footer=[f"Sent by {storefront.title}."],
    )
    return render.subject_line(subject, values), html


class DraftSerializer(serializers.Serializer):
    """An email being edited, for a preview or a test send. Nothing is saved."""
    subject = serializers.CharField(max_length=SUBJECT_MAX, allow_blank=True)
    body = serializers.CharField(max_length=BODY_MAX, allow_blank=True, trim_whitespace=False)
    style = serializers.JSONField(validators=[validate_email_style])
    logo_image_id = serializers.PrimaryKeyRelatedField(
        queryset=Blob.objects.all(), source="logo_image", required=False, allow_null=True,
    )

    def validate_logo_image_id(self, blob):
        # An emailed logo gets a public link, so this must not reach other sellers' files.
        if blob is not None and blob.uploader_id != self.context["storefront"].owner_id:
            raise serializers.ValidationError("Logo image must be uploaded by the storefront owner")
        return blob


class SavedEmailSerializer(serializers.ModelSerializer):
    logo_image = BlobSerializer(read_only=True)
    logo_image_id = serializers.PrimaryKeyRelatedField(
        queryset=Blob.objects.all(), source="logo_image", write_only=True,
        required=False, allow_null=True,
    )
    style = serializers.JSONField(required=False)
    preview_html = serializers.SerializerMethodField()

    class Meta:
        model = SavedEmail
        fields = [
            "id", "name", "subject", "body", "style", "logo_image", "logo_image_id",
            "preview_html", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
        extra_kwargs = {"body": {"trim_whitespace": False}}

    def get_preview_html(self, saved):
        return sample_html(
            self.context["storefront"], saved.subject, saved.body, saved.style, saved.logo_image
        )[1]

    def create(self, validated_data):
        storefront = self.context["storefront"]
        validated_data.setdefault("style", style_from_storefront(storefront))
        validated_data.setdefault("logo_image", storefront.logo_image)
        return super().create({**validated_data, "storefront": storefront})


class CampaignSerializer(serializers.ModelSerializer):
    saved_email = serializers.SerializerMethodField()
    saved_email_id = serializers.PrimaryKeyRelatedField(
        queryset=SavedEmail.objects.none(), source="saved_email", write_only=True,
    )
    plan = serializers.PrimaryKeyRelatedField(
        queryset=Plan.objects.none(), required=False, allow_null=True,
    )
    audience_product = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.none(), required=False, allow_null=True,
    )
    audience_product_name = serializers.CharField(
        source="audience_product.name", read_only=True, default=None,
    )
    # Our clock rather than the browser's, which may be wrong.
    send_now = serializers.BooleanField(write_only=True, required=False)
    sent_count = serializers.IntegerField(read_only=True, default=0)
    failed_count = serializers.IntegerField(read_only=True, default=0)
    queued_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Campaign
        fields = [
            "id", "saved_email", "saved_email_id", "plan", "send_at", "send_now",
            "audience_product", "audience_product_name", "is_active", "started_at",
            "sent_count", "failed_count", "queued_count", "created_at",
        ]
        read_only_fields = ["id", "started_at", "created_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        storefront = self.context["storefront"]
        # Scoped, so another seller's id reads as not existing.
        self.fields["saved_email_id"].queryset = SavedEmail.objects.filter(
            storefront=storefront, archived_at__isnull=True
        )
        self.fields["plan"].queryset = Plan.objects.filter(product__storefront=storefront)
        self.fields["audience_product"].queryset = Product.objects.filter(storefront=storefront)

    def get_saved_email(self, campaign):
        return {"id": campaign.saved_email_id, "name": campaign.saved_email.name}

    def validate(self, data):
        now = timezone.now()
        if data.pop("send_now", False):
            data["send_at"] = now
        elif data.get("send_at") and data["send_at"] <= now:
            raise serializers.ValidationError({"send_at": "Choose a time in the future."})
        if self.instance is None:
            return data

        if "plan" in data and data["plan"] != self.instance.plan:
            raise serializers.ValidationError({"plan": "A campaign can't move to another plan."})
        # Turning a paused one back on after its time would send it on the spot.
        resuming = data.get("is_active") and not self.instance.is_active
        if resuming and "send_at" not in data and self.instance.send_at and self.instance.send_at <= now:
            raise serializers.ValidationError(
                {"send_at": "Its time has passed. Choose a new one to turn it back on."}
            )
        return data

    def create(self, validated_data):
        return super().create({**validated_data, "storefront": self.context["storefront"]})


class MessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Email
        fields = ["id", "direction", "subject", "body", "status", "read_at", "created_at"]


class WriteMessageSerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=SUBJECT_MAX)
    body = serializers.CharField(max_length=BODY_MAX)


class SellerWriteMessageSerializer(WriteMessageSerializer):
    saved_email_id = serializers.PrimaryKeyRelatedField(
        queryset=SavedEmail.objects.none(), source="saved_email", required=False, allow_null=True,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["saved_email_id"].queryset = SavedEmail.objects.filter(
            storefront=self.context["storefront"], archived_at__isnull=True
        )

    def validate(self, data):
        check_placeholders(data["subject"], data["body"], PLACEHOLDERS)
        return data


class ConversationSerializer(serializers.Serializer):
    customer = serializers.SerializerMethodField()
    last_subject = serializers.CharField()
    last_direction = serializers.CharField()
    last_at = serializers.DateTimeField()
    unread_count = serializers.IntegerField()

    def get_customer(self, customer):
        return {"id": customer.pk, "email": customer.email}
