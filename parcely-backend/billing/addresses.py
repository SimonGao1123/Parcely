"""A customer's address book, and the one check for whether an address may be used.

Every write locks the Customer row first. The default is a property of the whole set, so
two requests changing it at once would otherwise both clear and both set.
"""

from django.db import transaction
from django.utils import timezone

from accounts.models import Customer
from billing.models import Address


class AddressNotUsable(Exception):
    """The address cannot be shipped to from this storefront. str() is for the buyer."""


def active_addresses(customer):
    return Address.objects.filter(customer=customer, archived_at__isnull=True).order_by(
        "-is_default", "-created_at", "-id"
    )


def _lock(customer):
    Customer.objects.select_for_update().get(pk=customer.pk)


def _clear_default(customer):
    Address.objects.filter(customer=customer, is_default=True).update(is_default=False)


def _archive(address):
    Address.objects.filter(pk=address.pk).update(
        archived_at=timezone.now(), is_default=False
    )


@transaction.atomic
def create_address(customer, fields, *, is_default=False) -> Address:
    _lock(customer)
    # A first address is the default whether or not the buyer asked.
    is_default = is_default or not active_addresses(customer).exists()
    if is_default:
        _clear_default(customer)
    return Address.objects.create(customer=customer, is_default=is_default, **fields)


@transaction.atomic
def replace_address(customer, address_id, fields, *, is_default=False) -> Address:
    """Edit an address by archiving it and writing the new version.

    Subscriptions already shipping to the old one stay on it - moving them is the buyer's
    explicit choice. Raises Address.DoesNotExist if it is not theirs or already archived.
    """
    _lock(customer)
    old = active_addresses(customer).get(pk=address_id)
    _archive(old)
    is_default = is_default or old.is_default
    if is_default:
        _clear_default(customer)
    return Address.objects.create(customer=customer, is_default=is_default, **fields)


@transaction.atomic
def archive_address(customer, address_id) -> None:
    _lock(customer)
    address = active_addresses(customer).get(pk=address_id)
    _archive(address)
    if address.is_default:
        newest = active_addresses(customer).first()
        if newest is not None:
            Address.objects.filter(pk=newest.pk).update(is_default=True)


@transaction.atomic
def set_default(customer, address_id) -> Address:
    _lock(customer)
    address = active_addresses(customer).get(pk=address_id)
    _clear_default(customer)
    Address.objects.filter(pk=address.pk).update(is_default=True)
    address.is_default = True
    return address


def address_for_storefront(customer, storefront, address_id) -> Address | None:
    """The address to ship to, or None when this storefront does not ship.

    The only gate between a buyer-supplied id and a payment or subscription. The country
    is checked here, on use, rather than when the address is saved: one seller's
    storefronts share a customer's addresses but can ship to different places.
    """
    if not storefront.ships:
        return None
    if address_id in (None, ""):
        raise AddressNotUsable("Choose a shipping address.")
    # bool is an int to Python, so True would otherwise look up address 1.
    if isinstance(address_id, bool) or not str(address_id).isdecimal():
        raise AddressNotUsable("Choose a shipping address.")

    address = active_addresses(customer).filter(pk=int(address_id)).first()
    if address is None:
        raise AddressNotUsable("That address is no longer available. Choose another.")
    if address.country not in storefront.shipping_countries:
        raise AddressNotUsable("This store doesn't ship to that country.")
    return address
