"""Storefront-scoped routes, mounted under storefronts/<storefront_slug>/.

purchases/ is the buyer's view of this one seller; dashboard/ is the seller's view of
this one storefront; addresses/ is the buyer's address book with its seller. All nest here because both only mean anything inside a store.
"""

from django.urls import path

from billing import subscription_actions
from billing.views import dashboard
from billing.views.addresses import (
    AddressDetailAPIView,
    AddressListCreateAPIView,
    DefaultAddressAPIView,
)
from billing.views.purchases import (
    StorePaymentsAPIView,
    StoreSubscriptionActionAPIView,
    StoreSubscriptionsAPIView,
    SubscriptionAddressAPIView,
)

urlpatterns = [
    path('addresses/', AddressListCreateAPIView.as_view(), name='addresses'),
    path('addresses/<int:address_id>/', AddressDetailAPIView.as_view(), name='address'),
    path(
        'addresses/<int:address_id>/default/',
        DefaultAddressAPIView.as_view(),
        name='address-default',
    ),
    path(
        'purchases/subscriptions/<int:subscription_id>/address/',
        SubscriptionAddressAPIView.as_view(),
        name='store-subscription-address',
    ),
    path(
        'purchases/subscriptions/<int:subscription_id>/cancel/',
        StoreSubscriptionActionAPIView.as_view(act=subscription_actions.cancel),
        name='store-subscription-cancel',
    ),
    path(
        'purchases/subscriptions/<int:subscription_id>/resume/',
        StoreSubscriptionActionAPIView.as_view(act=subscription_actions.resume),
        name='store-subscription-resume',
    ),
    path(
        'purchases/subscriptions/<int:subscription_id>/card/',
        StoreSubscriptionActionAPIView.as_view(act=subscription_actions.change_card),
        name='store-subscription-card',
    ),
    path('purchases/orders/', StorePaymentsAPIView.as_view(), name='store-purchases-orders'),
    path(
        'purchases/subscriptions/',
        StoreSubscriptionsAPIView.as_view(),
        name='store-purchases-subscriptions',
    ),
    path('dashboard/orders/', dashboard.StoreOrdersAPIView.as_view(), name='dashboard-orders'),
    path(
        'dashboard/orders/<int:payment_id>/refund/',
        dashboard.RefundPaymentAPIView.as_view(),
        name='dashboard-order-refund',
    ),
    path(
        'dashboard/subscriptions/',
        dashboard.StoreSubscriptionsAPIView.as_view(),
        name='dashboard-subscriptions',
    ),
    path(
        'dashboard/subscriptions/<int:subscription_id>/cancel/',
        dashboard.CancelSubscriptionAPIView.as_view(),
        name='dashboard-subscription-cancel',
    ),
    path(
        'dashboard/customers/',
        dashboard.StoreCustomersAPIView.as_view(),
        name='dashboard-customers',
    ),
    path(
        'dashboard/customers/<int:customer_id>/remove/',
        dashboard.RemoveCustomerAPIView.as_view(),
        name='dashboard-customer-remove',
    ),
    path(
        'dashboard/customers/<int:customer_id>/unblock/',
        dashboard.UnblockCustomerAPIView.as_view(),
        name='dashboard-customer-unblock',
    ),
]
