from django.urls import path

from billing import subscription_actions
from billing.views.onboarding import start_onboarding, sync_onboarding_status
from billing.views.purchases import (
    MyPaymentsAPIView,
    MyPurchasedStorefrontsAPIView,
    MySubscriptionActionAPIView,
    MySubscriptionsAPIView,
)

urlpatterns = [
    path('onboarding/', start_onboarding, name='stripe-onboarding'),
    path('onboarding/sync/', sync_onboarding_status, name='stripe-onboarding-sync'),
    path('purchases/orders/', MyPaymentsAPIView.as_view(), name='my-purchases-orders'),
    path(
        'purchases/subscriptions/',
        MySubscriptionsAPIView.as_view(),
        name='my-purchases-subscriptions',
    ),
    path(
        'purchases/subscriptions/<int:subscription_id>/cancel/',
        MySubscriptionActionAPIView.as_view(act=subscription_actions.cancel),
        name='my-subscription-cancel',
    ),
    path(
        'purchases/subscriptions/<int:subscription_id>/resume/',
        MySubscriptionActionAPIView.as_view(act=subscription_actions.resume),
        name='my-subscription-resume',
    ),
    path(
        'purchases/subscriptions/<int:subscription_id>/card/',
        MySubscriptionActionAPIView.as_view(act=subscription_actions.change_card),
        name='my-subscription-card',
    ),
    path(
        'purchases/storefronts/',
        MyPurchasedStorefrontsAPIView.as_view(),
        name='my-purchases-storefronts',
    ),
]
