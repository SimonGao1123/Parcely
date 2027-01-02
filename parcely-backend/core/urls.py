"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from accounts import urls as accounts_urls
from accounts import views as accounts_views
from store import urls as store_urls
from billing.webhooks.views import stripe_connect_webhook, stripe_platform_webhook
urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include(accounts_urls)),
    path('s3/', include('s3.urls')),
    path('billing/', include('billing.urls')),
    path('messaging/', include('messaging.public_urls')),
    path('webhooks/clerk/', accounts_views.clerk_webhook, name='clerk_webhook'),
    path('webhooks/stripe/platform/', stripe_platform_webhook, name='stripe_platform_webhook'),
    # Separate route because the signing secret differs and a route verifies against
    # exactly one. Payment events under direct charges land here.
    path('webhooks/stripe/connect/', stripe_connect_webhook, name='stripe_connect_webhook'),
    path('storefronts/', include(store_urls)),
]
