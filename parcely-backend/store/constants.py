GRID_COLUMNS = 12

# Every fixed first segment under /<storefront>/ on the frontend: the static routes
# win over the dynamic /<storefront>/<page>, so a page slugged any of them would be
# unreachable at its public URL. Mirrored by RESERVED_SLUGS in the frontend's
# editor/pageManager.tsx - adding a route folder there means adding it to both.
RESERVED_PAGE_SLUGS = frozenset({
    "settings", "products", "orders",            # (editor)
    "cart", "checkout", "purchases", "subscribe",  # (public)
})
