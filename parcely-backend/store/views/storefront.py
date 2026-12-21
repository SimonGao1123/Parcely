from rest_framework import generics
from rest_framework.permissions import AllowAny
from django.db.models import Prefetch, ProtectedError

from common.exceptions import HasPurchaseHistory
from store.models import StoreFront, Page
from store.serializers import StoreFrontSummarySerializer, StoreFrontSerializer
from store.filters import StoreFrontFilter
from store.access import visible_storefront_q


# Forward FKs on StoreFront — one JOIN each, use select_related.
# `homepage__logo_image` because PageSummarySerializer reads logo_image off homepage.
SUMMARY_SELECT_RELATED = (
    "owner",
    "banner_image",
    "logo_image",
    "homepage",
    "homepage__logo_image",
)

# Full detail also lists `pages` (reverse FK). Prefetch pages with their logo_image
# pre-joined so PageSummarySerializer doesn't trigger N+1.
#
# Product pages are excluded here rather than at each call site: this array feeds
# every themed navbar and the settings page list, and neither should show them.
# Callers that need every page (the link block's page picker) use PageListAPIView.
PAGES_PREFETCH = Prefetch(
    "pages",
    queryset=Page.objects.select_related("logo_image").filter(product__isnull=True),
)


class StoreFrontListCreateAPIView(generics.ListCreateAPIView):
    """
    MUST BE AUTHENTICATED
    Creating storefront to authed user AND viewing all storefront for the authed user
    """
    serializer_class = StoreFrontSummarySerializer
    filterset_class = StoreFrontFilter

    def get_queryset(self):
        return (
            StoreFront.objects
            .select_related(*SUMMARY_SELECT_RELATED)
            .filter(owner=self.request.user)
        )

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class AllStoreFrontAPIView(generics.ListAPIView):
    """
    DONT HAVE TO BE AUTHENTICATED, VIEW ALL STOREFRONTS
    """
    serializer_class = StoreFrontSummarySerializer
    permission_classes = [AllowAny]
    filterset_class = StoreFrontFilter
    # explicit ordering: pagination over an unordered queryset can repeat or
    # skip rows between pages. OrderingFilter overrides this when ?order= is set
    queryset = StoreFront.objects.select_related(*SUMMARY_SELECT_RELATED).order_by("-created_at").filter(is_draft=False) # must be published storefronts


class StoreFrontDetailAPIView(generics.RetrieveAPIView):
    """
    DONT HAVE TO BE AUTHENTICATED, VIEW SPECIFIC STOREFRONT
    """
    serializer_class = StoreFrontSerializer
    permission_classes = [AllowAny]
    lookup_field = "slug"

    # get_queryset rather than a class-level queryset: the draft filter depends
    # on request.user. Filtering here rather than rejecting after fetch means no
    # code path can serialize a draft, and a hidden storefront 404s exactly like
    # a bad slug — so an unpublished title never leaks.
    def get_queryset(self):
        return (
            StoreFront.objects
            .select_related(*SUMMARY_SELECT_RELATED)
            .prefetch_related(PAGES_PREFETCH)
            .filter(visible_storefront_q(self.request.user))
        )



class UpdateStoreFrontAPIView(generics.UpdateAPIView):
    """
    MUST BE AUTHENTICATED, UPDATE SPECIFIC STOREFRONT WHICH MUST BE OWNED BY THE AUTHENTICATED USER
    """
    serializer_class = StoreFrontSummarySerializer
    lookup_field = "slug"

    def get_queryset(self):
        return (
            StoreFront.objects
            .select_related(*SUMMARY_SELECT_RELATED)
            .filter(owner=self.request.user)
        )

class DeleteStoreFrontAPIView(generics.DestroyAPIView):
    """
    MUST BE AUTHENTICATED, DELETE SPECIFIC STOREFRONT WHICH MUST BE OWNED BY THE AUTHENTICATED USER
    """
    serializer_class = StoreFrontSummarySerializer
    lookup_field = 'slug'

    def get_queryset(self):
        return (
            StoreFront.objects
            .select_related(*SUMMARY_SELECT_RELATED)
            .filter(owner=self.request.user)
        )

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise HasPurchaseHistory(
                "People have bought from this storefront, so it can't be deleted. "
                "Unpublish it instead."
            )