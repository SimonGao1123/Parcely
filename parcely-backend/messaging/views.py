import logging
from datetime import timedelta
from email.utils import formataddr, parseaddr

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models import Count, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.buyer_session import purchases_buyer_from_request
from accounts.models import Customer
from billing.views.purchases import signed_in_customers
from messaging import links, render, services
from messaging.models import Campaign, Email, SavedEmail
from messaging.serializers import (
    CampaignSerializer,
    ConversationSerializer,
    DraftSerializer,
    MessageSerializer,
    SavedEmailSerializer,
    SellerWriteMessageSerializer,
    WriteMessageSerializer,
    sample_html,
)
from products.models import Product
from s3.models import Blob
from store.access import owned_storefront
from store.models import StoreFront

logger = logging.getLogger(__name__)

BUYER_MESSAGES_PER_HOUR = 10
Direction = Email.Direction


class _SellerMixin:
    """Resolves the storefront through its owner first, so anyone else gets a 404."""

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.storefront = owned_storefront(request, kwargs)

    def get_serializer_context(self):
        return {"request": self.request, "view": self, "storefront": self.storefront}


# --------------------------------------------------------------------------- saved emails


class _SavedEmails(_SellerMixin):
    serializer_class = SavedEmailSerializer
    pagination_class = None  # the picker needs all of them

    def get_queryset(self):
        return (
            SavedEmail.objects.filter(storefront=self.storefront, archived_at__isnull=True)
            .select_related("logo_image", "storefront")
            .order_by("-updated_at")
        )


class SavedEmailListCreateAPIView(_SavedEmails, generics.ListCreateAPIView):
    pass


class SavedEmailDetailAPIView(_SavedEmails, generics.RetrieveUpdateDestroyAPIView):
    def destroy(self, request, *args, **kwargs):
        saved = self.get_object()
        # A mass email that has gone out no longer needs it.
        if saved.campaigns.filter(started_at__isnull=True).exists():
            return Response(
                {"detail": "This email is set on a plan or scheduled to send. Remove it there first."},
                status=status.HTTP_409_CONFLICT,
            )
        SavedEmail.objects.filter(pk=saved.pk).update(archived_at=timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)


class _DraftAPIView(_SellerMixin, APIView):
    def sample(self, request):
        draft = DraftSerializer(data=request.data, context={"storefront": self.storefront})
        draft.is_valid(raise_exception=True)
        data = draft.validated_data
        subject, html = sample_html(
            self.storefront, data["subject"], data["body"], data["style"], data.get("logo_image")
        )
        return subject, html, data["body"]


class PreviewAPIView(_DraftAPIView):
    def post(self, request, *args, **kwargs):
        subject, html, _ = self.sample(request)
        return Response({"subject": subject, "html": html})


class TestSendAPIView(_DraftAPIView):
    """Sends the draft to the seller. Straight away and unlogged: it went to no buyer."""

    def post(self, request, *args, **kwargs):
        subject, html, body = self.sample(request)
        sender = parseaddr(settings.DEFAULT_FROM_EMAIL)[1]
        message = EmailMultiAlternatives(
            subject=f"[Test] {subject}", body=render.plain_text(body),
            from_email=formataddr((" ".join(self.storefront.title.split()), sender)),
            to=[request.user.email],
        )
        message.attach_alternative(html, "text/html")
        try:
            message.send()
        except OSError:
            logger.warning("Could not send a test email", exc_info=True)
            return Response(
                {"detail": "Could not send the test email. Try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response({"sent_to": request.user.email})


# --------------------------------------------------------------------------- campaigns


def _count(*statuses):
    return Count("emails", filter=Q(emails__status__in=statuses))


class _Campaigns(_SellerMixin):
    serializer_class = CampaignSerializer

    def get_queryset(self):
        Status = Email.Status
        return (
            Campaign.objects.filter(storefront=self.storefront)
            .select_related("saved_email", "audience_product", "storefront", "plan__product")
            .annotate(
                sent_count=_count(Status.SENT),
                failed_count=_count(Status.FAILED),
                queued_count=_count(Status.QUEUED, Status.SENDING),
            )
            .order_by("-created_at", "-id")
        )


class CampaignListCreateAPIView(_Campaigns, generics.ListCreateAPIView):
    """?kind=purchase lists every plan's email at once; anything else pages mass emails."""

    def get_queryset(self):
        purchase = self.request.query_params.get("kind") == "purchase"
        return super().get_queryset().filter(plan__isnull=not purchase)

    def paginate_queryset(self, queryset):
        if self.request.query_params.get("kind") == "purchase":
            return None
        return super().paginate_queryset(queryset)


class CampaignDetailAPIView(_Campaigns, generics.RetrieveUpdateDestroyAPIView):
    def _unless_started(self, action):
        # Locked so the worker cannot start it between the check and the change.
        with transaction.atomic():
            campaign = get_object_or_404(
                Campaign.objects.select_for_update(),
                pk=self.kwargs["pk"], storefront=self.storefront,
            )
            if campaign.started_at is not None:
                return Response(
                    {"detail": "This email has already started sending."},
                    status=status.HTTP_409_CONFLICT,
                )
            return action(campaign)

    def update(self, request, *args, **kwargs):
        def change(campaign):
            serializer = self.get_serializer(
                campaign, data=request.data, partial=kwargs.get("partial", False)
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(self.get_serializer(self.get_queryset().get(pk=campaign.pk)).data)

        return self._unless_started(change)

    def destroy(self, request, *args, **kwargs):
        def delete(campaign):
            campaign.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)

        return self._unless_started(delete)


class AudienceAPIView(_SellerMixin, APIView):
    """How many buyers a mass email would reach now. ?product=<id> narrows it."""

    def get(self, request, *args, **kwargs):
        product, wanted = None, request.query_params.get("product")
        if wanted:
            product = get_object_or_404(
                Product, pk=wanted if wanted.isdecimal() else 0, storefront=self.storefront
            )
        return Response({"count": services.audience(self.storefront, product).count()})


# --------------------------------------------------------------------------- direct messages


class ConversationListAPIView(_SellerMixin, generics.ListAPIView):
    serializer_class = ConversationSerializer

    def get_queryset(self):
        messages = services.direct_messages(self.storefront).filter(customer=OuterRef("pk"))
        latest = messages.order_by("-created_at", "-id")
        unread = (
            messages.filter(direction=Direction.TO_SELLER, read_at__isnull=True)
            .order_by().values("customer").annotate(n=Count("pk")).values("n")
        )
        return (
            Customer.objects.filter(seller=self.storefront.owner_id)
            .annotate(
                last_at=Subquery(latest.values("created_at")[:1]),
                last_subject=Subquery(latest.values("subject")[:1]),
                last_direction=Subquery(latest.values("direction")[:1]),
                unread_count=Coalesce(Subquery(unread), 0),
            )
            .filter(last_at__isnull=False)
            .order_by("-last_at", "-id")
        )


class _ConversationAPIView(_SellerMixin, APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.customer = get_object_or_404(
            Customer.objects.select_related("user"),
            pk=kwargs["customer_id"], seller=request.user,
        )
        self.messages = services.direct_messages(self.storefront).filter(customer=self.customer)


class ConversationAPIView(_ConversationAPIView):
    def get(self, request, *args, **kwargs):
        return Response({
            "customer": {"id": self.customer.pk, "email": self.customer.email},
            "messages": MessageSerializer(self.messages.order_by("created_at", "id"), many=True).data,
        })

    def post(self, request, *args, **kwargs):
        wanted = SellerWriteMessageSerializer(
            data=request.data, context={"storefront": self.storefront}
        )
        wanted.is_valid(raise_exception=True)
        email = services.send_direct(
            self.storefront, self.customer, Direction.TO_BUYER, **wanted.validated_data
        )
        return Response(MessageSerializer(email).data, status=status.HTTP_201_CREATED)


class ConversationReadAPIView(_ConversationAPIView):
    """Its own POST, because Next may fetch a page the seller never opens."""

    def post(self, request, *args, **kwargs):
        self.messages.filter(direction=Direction.TO_SELLER, read_at__isnull=True).update(
            read_at=timezone.now()
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class BuyerMessagesAPIView(APIView):
    """A buyer's own conversation with this store.

    Signed in, or with a purchases token. The checkout token is not accepted: a message is
    part of the buyer's history here.
    """
    permission_classes = [AllowAny]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.storefront = get_object_or_404(
            StoreFront, slug=kwargs["storefront_slug"], is_draft=False
        )

    def _customers(self, request):
        """Every Customer this caller is at this seller, the linked one first. A guest
        purchase made before signing up leaves a second one, with messages of its own."""
        if request.user.is_authenticated:
            return list(
                signed_in_customers(request.user)
                .filter(seller=self.storefront.owner_id)
                .select_related("user")
                .order_by(F("user").asc(nulls_last=True), "id")
            )
        customer = purchases_buyer_from_request(request, self.storefront)
        return [customer] if customer else []

    def _unverified(self):
        return Response(
            {"detail": "Verify your email to message this store."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    def get(self, request, *args, **kwargs):
        customers = self._customers(request)
        if not customers and not request.user.is_authenticated:
            return self._unverified()
        messages = services.direct_messages(self.storefront).filter(customer__in=customers)
        return Response({
            "messages": MessageSerializer(messages.order_by("created_at", "id"), many=True).data,
            "blocked": any(c.blocked_at for c in customers),
        })

    def post(self, request, *args, **kwargs):
        wanted = WriteMessageSerializer(data=request.data)
        wanted.is_valid(raise_exception=True)

        customers = self._customers(request)
        if not customers:
            if not request.user.is_authenticated:
                return self._unverified()
            customer = self._new_customer(request.user)
            if customer is None:
                return Response(
                    {"detail": "You can't message this store from this account."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            customers = [customer]

        if any(c.blocked_at for c in customers):
            return Response(
                {"detail": "You can't message this store."}, status=status.HTTP_403_FORBIDDEN
            )
        messages = services.direct_messages(self.storefront).filter(customer__in=customers)
        recent = messages.filter(
            direction=Direction.TO_SELLER, created_at__gt=timezone.now() - timedelta(hours=1)
        )
        if recent.count() >= BUYER_MESSAGES_PER_HOUR:
            return Response(
                {"detail": "You've sent a lot of messages. Try again in an hour."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        # Continue whichever conversation was last active, so a reply joins its question.
        last = messages.order_by("-created_at", "-id").first()
        customer = next((c for c in customers if last and c.pk == last.customer_id), customers[0])
        email = services.send_direct(
            self.storefront, customer, Direction.TO_SELLER, **wanted.validated_data
        )
        return Response(MessageSerializer(email).data, status=status.HTTP_201_CREATED)

    def _new_customer(self, user):
        """Clerk has verified the address already. None for the seller themself, or when the
        address belongs to a Customer linked to some other account."""
        if user.pk == self.storefront.owner_id:
            return None
        customer, created = Customer.objects.get_or_create(
            seller_id=self.storefront.owner_id, email=user.email.lower(),
            defaults={"user": user, "email_verified_at": timezone.now()},
        )
        return customer if created or customer.user_id in (None, user.pk) else None


# --------------------------------------------------------------------------- links in emails


class ImageAPIView(APIView):
    """Redirects a logo in an email to a fresh bucket URL. Public, but only for a signed id."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, *args, **kwargs):
        blob = get_object_or_404(
            Blob, pk=links.read_token(kwargs["token"], links.IMAGE_SALT) or 0
        )
        response = HttpResponseRedirect(blob.key.url)
        # Well inside the bucket URL's own lifetime.
        response["Cache-Control"] = "public, max-age=600"
        return response


class UnsubscribeAPIView(APIView):
    """GET says whose link this is; only POST unsubscribes, since mail scanners open links.

    The body is ignored: a mail app's one-click button posts a form, our page posts JSON.
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def _customer(self):
        return get_object_or_404(
            Customer, pk=links.read_token(self.kwargs["token"], links.UNSUBSCRIBE_SALT) or 0
        )

    def get(self, request, *args, **kwargs):
        customer = self._customer()
        return Response({
            "email": customer.email, "unsubscribed": customer.marketing_opt_out_at is not None,
        })

    def post(self, request, *args, **kwargs):
        customer = self._customer()
        Customer.objects.filter(pk=customer.pk, marketing_opt_out_at__isnull=True).update(
            marketing_opt_out_at=timezone.now()
        )
        return Response({"email": customer.email, "unsubscribed": True})
