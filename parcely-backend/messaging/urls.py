"""Storefront-scoped routes, mounted under storefronts/<storefront_slug>/.

emails/ is the seller's side; purchases/messages/ is the buyer's.
"""

from django.urls import path

from messaging import views

urlpatterns = [
    path('emails/saved/', views.SavedEmailListCreateAPIView.as_view(), name='saved-emails'),
    path('emails/saved/<int:pk>/', views.SavedEmailDetailAPIView.as_view(), name='saved-email'),
    path('emails/preview/', views.PreviewAPIView.as_view(), name='email-preview'),
    path('emails/test/', views.TestSendAPIView.as_view(), name='email-test'),
    path('emails/campaigns/', views.CampaignListCreateAPIView.as_view(), name='campaigns'),
    path('emails/campaigns/<int:pk>/', views.CampaignDetailAPIView.as_view(), name='campaign'),
    path('emails/audience/', views.AudienceAPIView.as_view(), name='email-audience'),
    path('emails/conversations/', views.ConversationListAPIView.as_view(), name='conversations'),
    path(
        'emails/conversations/<int:customer_id>/',
        views.ConversationAPIView.as_view(),
        name='conversation',
    ),
    path(
        'emails/conversations/<int:customer_id>/read/',
        views.ConversationReadAPIView.as_view(),
        name='conversation-read',
    ),
    path('purchases/messages/', views.BuyerMessagesAPIView.as_view(), name='buyer-messages'),
]
