"""Opened from inside an email, so these carry a signed token instead of a login."""

from django.urls import path

from messaging import views

urlpatterns = [
    path('images/<str:token>/', views.ImageAPIView.as_view(), name='email-image'),
    path('unsubscribe/<str:token>/', views.UnsubscribeAPIView.as_view(), name='unsubscribe'),
]
