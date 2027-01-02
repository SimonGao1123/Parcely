"""Decides who gets an email and writes it to the outbox. Nothing here sends.

messaging.outbox does that, from a worker, so neither a request nor a Stripe webhook
waits on a mail server.
"""

import logging

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from accounts.models import Customer
from billing.models import Order, Subscription
from messaging import links, render
from messaging.models import Campaign, Email
from messaging.schema import style_from_storefront

logger = logging.getLogger(__name__)


def _values(storefront, customer, product_name=None):
    values = {
        "first_name": (customer.user.first_name if customer.user else "") or "there",
        "store_name": storefront.title,
    }
    if product_name:
        values["product_name"] = product_name
    return values


def frame(email):
    """(button, footer) for an email. Read when it is queued for the HTML and again when it
    is sent for the plain text, so the two always carry the same links."""
    storefront, customer = email.storefront, email.customer
    if email.direction == Email.Direction.TO_SELLER:
        return (
            ("Reply on Parcely", links.seller_thread(storefront, customer)),
            [f"Sent by {customer.email} through {storefront.title}.",
             "Replies to this email are not delivered."],
        )
    if email.campaign_id and email.payment_id is None:
        return None, [
            f"You're getting this because you bought from {storefront.title}.",
            storefront.mailing_address,
            ("Unsubscribe", links.unsubscribe_page(customer)),
        ]
    contact = ("Message the store", links.buyer_thread(storefront))
    if email.payment_id:
        return None, [f"Sent by {storefront.title} about your purchase.", contact]
    return (
        ("Reply on Parcely", contact[1]),
        [f"Sent by {storefront.title}. Replies to this email are not delivered."],
    )


def _compose(email, subject, body, values, style, logo):
    email.subject = render.subject_line(subject, values)
    email.body = render.fill(body, values)
    button, footer = frame(email)
    email.html = render.html_email(
        email.body, style, store_name=email.storefront.title,
        logo_url=links.image_url(logo), button=button, footer=footer,
    )
    return email


def _from_campaign(campaign, customer, payment=None, product_name=None):
    saved = campaign.saved_email
    return _compose(
        Email(
            customer=customer, storefront=campaign.storefront, campaign=campaign,
            payment=payment, direction=Email.Direction.TO_BUYER,
        ),
        saved.subject, saved.body,
        _values(campaign.storefront, customer, product_name),
        saved.style, saved.logo_image,
    )


# --------------------------------------------------------------------------- on purchase


def queue_purchase_emails(payment):
    """Queue the email set on each plan in this payment.

    Never raises: it runs inside the transaction that records a sale, and no email is worth
    losing one. The savepoint keeps a database error from poisoning that transaction.
    """
    try:
        with transaction.atomic():
            _queue_purchase_emails(payment)
    except Exception:
        logger.exception("Could not queue purchase emails for payment %s", payment.pk)


def _queue_purchase_emails(payment):
    campaigns = (
        Campaign.objects.filter(
            is_active=True, plan__in=Order.objects.filter(payment=payment).values("plan")
        )
        .select_related("saved_email__logo_image", "storefront", "plan__product")
        .order_by("id")
    )
    # Two plans that share an email send it once, naming both products.
    by_email = {}
    for campaign in campaigns:
        by_email.setdefault(campaign.saved_email_id, []).append(campaign)
    for group in by_email.values():
        names = list(dict.fromkeys(c.plan.product.name for c in group))
        email = _from_campaign(
            group[0], payment.customer, payment=payment, product_name=" and ".join(names)
        )
        Email.objects.bulk_create([email], ignore_conflicts=True)


# --------------------------------------------------------------------------- mass email


def audience(storefront, product=None):
    """Who a mass email reaches: buyers of the storefront, or of one product in it."""
    orders = Order.objects.filter(customer=OuterRef("pk"))
    subscriptions = Subscription.objects.filter(customer=OuterRef("pk"))
    if product is None:
        orders = orders.filter(plan__product__storefront=storefront)
        subscriptions = subscriptions.filter(product__storefront=storefront)
    else:
        orders = orders.filter(plan__product=product)
        subscriptions = subscriptions.filter(product=product)
    return Customer.objects.filter(
        Q(Exists(orders)) | Q(Exists(subscriptions)),
        seller=storefront.owner_id, blocked_at__isnull=True, marketing_opt_out_at__isnull=True,
    )


def queue_due_campaigns():
    """Queue the recipients of every mass email whose time has come."""
    due = Campaign.objects.filter(
        send_at__lte=timezone.now(), started_at__isnull=True, is_active=True
    )
    for pk in list(due.order_by("send_at").values_list("pk", flat=True)):
        try:
            with transaction.atomic():
                # Filtered again under the lock: it may have been paused, moved or taken by
                # another worker since the list was read.
                campaign = (
                    due.select_for_update(skip_locked=True, of=("self",))
                    .select_related("saved_email__logo_image", "storefront")
                    .filter(pk=pk)
                    .first()
                )
                if campaign is not None:
                    queue_campaign(campaign)
        except Exception:
            # One bad campaign must not hold up the rest. It is tried again next pass.
            logger.exception("Could not queue campaign %s", pk)


def queue_campaign(campaign):
    customers = audience(campaign.storefront, campaign.audience_product).select_related("user")
    batch = []
    for customer in customers.iterator(chunk_size=500):
        batch.append(_from_campaign(campaign, customer))
        if len(batch) == 500:
            Email.objects.bulk_create(batch, ignore_conflicts=True)
            batch = []
    Email.objects.bulk_create(batch, ignore_conflicts=True)
    Campaign.objects.filter(pk=campaign.pk).update(started_at=timezone.now())


# --------------------------------------------------------------------------- direct


def direct_messages(storefront):
    return Email.objects.filter(
        storefront=storefront, campaign__isnull=True, payment__isnull=True
    )


def send_direct(storefront, customer, direction, subject, body, saved_email=None):
    """Queue one message. `saved_email` lends only its branding; the words are the caller's."""
    from_seller = direction == Email.Direction.TO_BUYER
    email = _compose(
        Email(customer=customer, storefront=storefront, direction=direction),
        subject, body,
        # A buyer's text is theirs as typed.
        _values(storefront, customer) if from_seller else {},
        saved_email.style if saved_email else style_from_storefront(storefront),
        saved_email.logo_image if saved_email else storefront.logo_image,
    )
    email.save()
    return email
