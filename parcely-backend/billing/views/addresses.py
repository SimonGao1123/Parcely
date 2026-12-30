"""A buyer's address book at one seller.

Reached from checkout and from the Purchases page, so either buyer token works here, as
does being signed in. That is safe for the checkout token because nothing here moves a live
subscription: editing an address archives it, and the subscription stays on the old row.
"""

from django.db.models import F
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.buyer_session import buyer_from_request, purchases_buyer_from_request
from billing import addresses
from billing.models import Address
from billing.serializers import AddressSerializer
from billing.views.purchases import signed_in_customers
from store.models import StoreFront


def _buyer(request, storefront):
    customer = buyer_from_request(request, storefront) or purchases_buyer_from_request(
        request, storefront
    )
    if customer is None and request.user.is_authenticated:
        # The linked row over one that merely shares the email, should both exist.
        customer = (
            signed_in_customers(request.user)
            .filter(seller=storefront.owner_id)
            .order_by(F("user").asc(nulls_last=True), "id")
            .first()
        )
    return customer


class _AddressAPIView(APIView):
    # Guests have addresses too, so dispatch_for identifies the caller instead.
    permission_classes = [AllowAny]

    def dispatch_for(self, request, action):
        """Run action(customer), or answer for a caller who may not have one."""
        storefront = get_object_or_404(
            StoreFront, slug=self.kwargs["storefront_slug"], is_draft=False
        )
        customer = _buyer(request, storefront)
        if customer is None:
            return Response(
                {"detail": "Verify your email to use your addresses."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if customer.blocked_at is not None:
            return Response(
                {"detail": "You can't purchase from this store."},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            return action(customer)
        except Address.DoesNotExist:
            return Response(
                {"detail": "That address is no longer available."},
                status=status.HTTP_404_NOT_FOUND,
            )

    @staticmethod
    def _fields(request):
        """(address fields, whether to make it the default)"""
        serializer = AddressSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fields = dict(serializer.validated_data)
        return fields, fields.pop("is_default", False)


class AddressListCreateAPIView(_AddressAPIView):
    def get(self, request, *args, **kwargs):
        # Unpaginated: the picker needs all of them, and one buyer has a handful.
        return self.dispatch_for(request, lambda customer: Response(
            AddressSerializer(addresses.active_addresses(customer), many=True).data
        ))

    def post(self, request, *args, **kwargs):
        def create(customer):
            fields, is_default = self._fields(request)
            address = addresses.create_address(customer, fields, is_default=is_default)
            return Response(
                AddressSerializer(address).data, status=status.HTTP_201_CREATED
            )

        return self.dispatch_for(request, create)


class AddressDetailAPIView(_AddressAPIView):
    def patch(self, request, *args, **kwargs):
        """Takes the whole address, and answers with a new id - see replace_address."""
        def replace(customer):
            fields, is_default = self._fields(request)
            return Response(AddressSerializer(
                addresses.replace_address(
                    customer, kwargs["address_id"], fields, is_default=is_default
                )
            ).data)

        return self.dispatch_for(request, replace)

    def delete(self, request, *args, **kwargs):
        def archive(customer):
            addresses.archive_address(customer, kwargs["address_id"])
            return Response(status=status.HTTP_204_NO_CONTENT)

        return self.dispatch_for(request, archive)


class DefaultAddressAPIView(_AddressAPIView):
    def post(self, request, *args, **kwargs):
        return self.dispatch_for(request, lambda customer: Response(
            AddressSerializer(addresses.set_default(customer, kwargs["address_id"])).data
        ))
