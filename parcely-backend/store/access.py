from django.db.models import Q
from django.shortcuts import get_object_or_404


def visible_storefront_q(user, prefix: str = "") -> Q:
    """Storefronts a caller may read: published ones, plus their own drafts.

    The owner clause is conditional because Q(owner=AnonymousUser()) raises —
    anonymous callers get the published-only half.

    `prefix` walks a relation, e.g. "storefront__" when filtering Pages.
    """
    q = Q(**{f"{prefix}is_draft": False})
    if getattr(user, "is_authenticated", False):
        q |= Q(**{f"{prefix}owner": user})
    return q


def owned_storefront(request, kwargs):
    """The storefront in the URL if the caller owns it, else a 404 like any bad slug."""
    # Imported late: store.models is not loaded yet when some callers import this module.
    from store.models import StoreFront

    return get_object_or_404(
        StoreFront, slug=kwargs["storefront_slug"], owner=request.user
    )
