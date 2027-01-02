"""Links that appear inside emails, and the signed tokens in them.

None of them expire, because an email can be opened years after it was sent.
"""

from django.conf import settings
from django.core import signing

UNSUBSCRIBE_SALT = "messaging.unsubscribe"
IMAGE_SALT = "messaging.image"


def read_token(token, salt):
    try:
        return signing.loads(token, salt=salt)
    except signing.BadSignature:
        return None


def image_url(blob):
    """A lasting address for a logo. The bucket's own URLs stop working within the hour."""
    if blob is None:
        return None
    return f"{settings.BACKEND_PUBLIC_URL}/messaging/images/{signing.dumps(blob.pk, salt=IMAGE_SALT)}/"


def _unsubscribe_token(customer):
    return signing.dumps(customer.pk, salt=UNSUBSCRIBE_SALT)


def unsubscribe_page(customer):
    return f"{settings.FRONTEND_URL.rstrip('/')}/unsubscribe/{_unsubscribe_token(customer)}"


def unsubscribe_endpoint(customer):
    """What a mail app's own Unsubscribe button posts to."""
    return f"{settings.BACKEND_PUBLIC_URL}/messaging/unsubscribe/{_unsubscribe_token(customer)}/"


def buyer_thread(storefront):
    return f"{settings.FRONTEND_URL.rstrip('/')}/{storefront.slug}/purchases/messages"


def seller_thread(storefront, customer):
    return f"{settings.FRONTEND_URL.rstrip('/')}/{storefront.slug}/emails/inbox/{customer.pk}"
