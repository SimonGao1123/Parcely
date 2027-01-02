# store

Storefronts, their pages, and the blocks on each page. Conventions are in
[README.md](README.md).

Each storefront belongs to one `AppUser`, its owner. Every endpoint that changes anything
scopes its lookup to `owner = request.user`, so someone else's slug is a plain 404.

**Drafts.** A storefront starts with `is_draft: true`. The public endpoints (`all/`,
`details/`, page `details/`) hide drafts from everyone except the owner, and the
cart/checkout/purchases endpoints refuse drafts outright.

**Slugs are derived, not chosen.** A storefront's slug comes from its title and is unique
across the site. A page's slug comes from its title and is unique within the storefront.
**Renaming either one changes its slug**, and therefore its URL. Page slugs never use
`settings`, `products`, `orders`, `cart`, `checkout`, `purchases` or `subscribe` (a `-2`
suffix is added instead), because the frontend has fixed routes at those paths. The list
is `RESERVED_PAGE_SLUGS` in `store/constants.py`, mirrored in the frontend's
`pageManager.tsx`. A new route folder under `[storefrontSlug]/` must be added to both.

---

## Shared shapes

### StorefrontSummary

`StoreFrontSummarySerializer`. Used by the list, create and update responses, and nested
in a [Cart](cart.md#cart).

```json
{
  "id": 4,
  "title": "Coffee Co",
  "description": "Small-batch roasts",
  "slug": "coffee-co",
  "theme": "minimalist",
  "style": {"background_color": "#ffffff", "font_family": "Inter", "font_scale": 1.0,
            "font_color": "#000000", "line_spacing": 1.5},
  "currency": "usd",
  "shipping_countries": ["CA", "US"],
  "logo_image": { …Blob… },
  "banner_image": null,
  "owner": { …PublicOwner… },
  "created_at": "…", "updated_at": "…",
  "is_draft": false,
  "homepage": { …PageSummary… }
}
```

| Field | Values |
|---|---|
| `theme` | `minimalist` (default), `professional`, `artist`, `contemporary`, `timeless` |
| `currency` | read-only. The owner's [`Me.currency`](accounts.md#me) (`usd`, `eur` or `cad`), shared by every storefront they own. Every product is priced in it. |
| `shipping_countries` | ISO alpha-2 codes this storefront ships to, stored sorted and uppercase. Empty (the default) means it doesn't ship, and checkout asks for no address. An unknown code is a 400. Removing a country leaves existing subscriptions alone; it only stops new checkouts and address changes. |
| `mailing_address` | Printed at the foot of mass emails, which can't be sent without it. Returned to the owner only; the key is absent for anyone else. |
| `style` | all five keys required. Colors are hex (`#RGB`, `#RGBA`, `#RRGGBB`, `#RRGGBBAA`). `font_family` is one of `Inter`, `Roboto`, `Playfair Display`, `Roboto Mono`. `font_scale` and `line_spacing` are 0.5–3.0. |
| `logo_image`, `banner_image` | a [Blob](s3.md#blob) or `null` |
| `owner` | [PublicOwner](accounts.md#publicowner) |
| `homepage` | a [PageSummary](#pagesummary). Created automatically with the storefront, titled "Home". |

Writable fields: `title`, `description`, `theme`, `style`, `is_draft`, `shipping_countries`, `mailing_address`,
`logo_image_id`, `banner_image_id`, `homepage_id`. The `*_id` fields are write-only and
accept `null`.

### Storefront

`StoreFrontSerializer`: a StorefrontSummary plus `pages`, a list of every **non-product**
[PageSummary](#pagesummary). The themed navbar uses that list. Product pages are left out
on purpose; [List pages](#list-pages) returns them.


### PageSummary

```json
{"id": 12, "title": "About", "slug": "about", "logo_image": null, "storefront": 4, "product": null}
```

`product` is `null` for a normal page. For a product page it's the product id; product
pages are created by [Create a product](products.md#create-a-product) and can't be made by
hand. Writable fields: `title`, `logo_image_id`.

### Page

`PageSerializer`: one page with every block on it.

```json
{
  "id": 12, "title": "Home", "slug": "home", "is_homepage": true,
  "logo_image": null, "storefront": 4, "product": null,
  "created_at": "…", "updated_at": "…",
  "blocks": [ …PageBlock… ]
}
```

### PageBlock

```json
{
  "id": 88,
  "kind": "product",
  "content": {"product_id": 3},
  "style": {"background_color": null, "font_family": null, "font_scale": null,
            "font_color": null, "line_spacing": null, "alignment": "left", "padding": null},
  "layout": {
    "desktop": {"row_start": 0, "row_span": 4, "col_start": 0, "col_span": 8},
    "tablet": null,
    "mobile": null
  },
  "page": 12,
  "created_at": "…", "updated_at": "…",
  "resolved_content": { …ProductSummary… }
}
```

**`content` by `kind`.** Unknown keys are rejected. Every referenced id must belong to
this storefront, and media must be uploaded by the storefront's owner.

| `kind` | `content` | `resolved_content` |
|---|---|---|
| `text` | `{"text": "…"}` | the same object |
| `media` | `{"media_id": 5}` | a [Blob](s3.md#blob) or `null` |
| `product` | `{"product_id": 3}` | a [ProductSummary](products.md#productsummary) or `null` |
| `gallery` | `{"gallery_ids": [5, 6]}` | a list of Blobs. An entry that no longer resolves stays as its raw id. |
| `slideshow` | `{"slideshow_ids": [5, 6]}` | same as gallery |
| `link` | `{"page_id": 12, "media_id": 5 \| null, "text": "…" \| null}` (needs media, text, or both) | `{"page": PageSummary \| null, "media": Blob \| null, "text": …}` |

`resolved_content` is computed on every read. A reference that has since been deleted or
moved comes back as `null`. A link resolves its target's **current** slug, so renaming a
page never breaks it.

**`style`.** Optional overrides on the storefront style. `null` means inherit. Same
ranges as the storefront style, plus `alignment` (`left`, `center` or `right`; default
`left`) and `padding` (0–100).

**`layout`.** A 12-column grid. `desktop` is required. `tablet` and `mobile` are optional
(`null` means derived on the frontend). For each device: `row_start ≥ 0`, `row_span ≥ 1`,
`0 ≤ col_start < 12`, `col_span` 1–12, and `col_start + col_span ≤ 12`. **No two blocks on
a page may overlap on any device.** That rule is checked across the whole page after every
write.

---

## List my storefronts

| | |
|---|---|
| **URL** | `GET /storefronts/` |
| **Auth** | Signed in |
| **Headers** | `Authorization` |
| **View** | `store/views/storefront.py` `StoreFrontListCreateAPIView` |
| **Called from** | `lib/api/storefront/getPersonalStorefronts.ts` ← `app/(main)/_components/personalStorefronts.tsx` (the `/personal` page) |

What it does: the caller's own storefronts, drafts included. Paginated.

**Request**

| Query | Notes |
|---|---|
| `title` | case-insensitive contains |
| `theme` | one of the theme values |
| `order` | `created` or `-created`. With no order, the results come back unordered; the frontend always sends `-created`. |
| `page` | page number |

**Response**: `200`, paginated [StorefrontSummary](#storefrontsummary).

**Errors**: `403` not signed in. `404 {"detail": "Invalid page."}`.

**Example**

```http
GET /storefronts/?order=-created&page=1
Authorization: Bearer …
```

```json
200 {"count": 2, "next": null, "previous": null, "results": [{"id": 4, "slug": "coffee-co", "is_draft": false, …}, …]}
```

---

## Create a storefront

| | |
|---|---|
| **URL** | `POST /storefronts/` |
| **Auth** | Signed in. You must be able to sell (`can_sell`). |
| **Headers** | `Authorization` |
| **View** | `store/views/storefront.py` `StoreFrontListCreateAPIView` |
| **Called from** | `lib/api/storefront/createStorefront.ts` ← `app/(storefront)/_components/storefront/createStorefrontForm.tsx` (the `/create_storefront` page) |

What it does: creates a storefront owned by the caller, works out its slug, and creates
its homepage (a page titled "Home") in the same save. New storefronts are drafts unless
`is_draft: false` is sent.

**Request**

| Body field | Notes |
|---|---|
| `title` | required |
| `description` | optional |
| `theme`, `style`, `is_draft` | optional; defaults as in [StorefrontSummary](#storefrontsummary) |
| `logo_image_id`, `banner_image_id` | optional [Blob](s3.md#blob) ids. Must be images you uploaded. |

**Response**: `201` [StorefrontSummary](#storefrontsummary), with `homepage` filled in.

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `{"non_field_errors": ["Finish Stripe onboarding before creating a storefront."]}` | the caller can't sell yet |
| 400 | `{"non_field_errors": ["Logo image must be uploaded by the storefront owner"]}` (also "… must be an image", and the same pair for the banner) | bad image id |
| 400 | `{"style": [ … ]}` | style fails validation |
| 400 | `{"title": ["This field is required."]}` | |
| 403 | | not signed in |

**Example**

```http
POST /storefronts/
Authorization: Bearer …
Content-Type: application/json

{"title": "Coffee Co", "description": "Small-batch roasts", "theme": "minimalist"}
```

```json
201 {"id": 4, "title": "Coffee Co", "slug": "coffee-co", "is_draft": true,
     "homepage": {"id": 12, "title": "Home", "slug": "home", …}, …}
```

---

## List published storefronts

| | |
|---|---|
| **URL** | `GET /storefronts/all/` |
| **Auth** | Public |
| **Headers** | none |
| **View** | `store/views/storefront.py` `AllStoreFrontAPIView` |
| **Called from** | `lib/api/storefront/getStorefrontList.ts` ← `app/(main)/_components/homepage.tsx` (the `/` browse page) |

What it does: every published storefront, newest first by default. Paginated.

**Request**: the same query params as [List my storefronts](#list-my-storefronts).

**Response**: `200`, paginated [StorefrontSummary](#storefrontsummary).

**Errors**: `404 {"detail": "Invalid page."}`.

**Example**

```http
GET /storefronts/all/?order=-created&theme=artist&title=coffee
```

---

## Get a storefront

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/details/` |
| **Auth** | Public. A draft is visible to its owner only. |
| **Headers** | `Authorization` (optional, needed to see your own draft) |
| **View** | `store/views/storefront.py` `StoreFrontDetailAPIView` |
| **Called from** | `lib/api/storefront/getStorefrontDetails.ts` ← the public storefront layout (navbar and theme), the page, cart, subscribe and checkout-success pages, `storePurchasesView`, and `requireOwner` (editor guard) |

What it does: one storefront with its navbar pages.

**Response**: `200` [Storefront](#storefront).

**Errors**: `404 {"detail": "No StoreFront matches the given query."}` for an unknown
slug, or someone else's draft. The two are indistinguishable on purpose.

**Example**

```http
GET /storefronts/coffee-co/details/
```

```json
200 {"id": 4, "slug": "coffee-co", "title": "Coffee Co", "is_draft": false,
     "homepage": {"slug": "home", …}, "pages": [{"id": 12, "slug": "home", …}, {"id": 13, "slug": "about", …}], …}
```

---

## Update a storefront

| | |
|---|---|
| **URL** | `PATCH /storefronts/{slug}/update/` (`PUT` also works, but requires every field) |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `store/views/storefront.py` `UpdateStoreFrontAPIView` |
| **Called from** | `lib/api/storefront/updateStorefront.ts` ← `app/(storefront)/_components/editor/storefrontSettings.tsx` (`/{slug}/settings`) |

What it does: edits any writable field, including publishing (`is_draft: false`),
and choosing a homepage.

- **Changing `title` changes `slug`.** The response carries the new slug; redirect to it.
- **`currency` isn't writable here.** It's the seller's, so it's changed with
  [Update the signed-in user](accounts.md#update-the-signed-in-user); a `currency`
  key in this body is ignored.

**Request**: any subset of the writable fields in
[StorefrontSummary](#storefrontsummary).

**Response**: `200` [StorefrontSummary](#storefrontsummary).

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `{"non_field_errors": ["Homepage must belong to this storefront"]}` | `homepage_id` is another store's page |
| 400 | `{"non_field_errors": ["Homepage cannot be a product page"]}` | |
| 400 | image and style errors | as for create |
| 404 | | not your storefront |

**Example**

```http
PATCH /storefronts/coffee-co/update/
Authorization: Bearer …
Content-Type: application/json

{"is_draft": false, "homepage_id": 13}
```

---

## Delete a storefront

| | |
|---|---|
| **URL** | `DELETE /storefronts/{slug}/delete/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `store/views/storefront.py` `DeleteStoreFrontAPIView` |
| **Called from** | `lib/api/storefront/deleteStorefront.ts` ← `storefrontSettings.tsx` |

What it does: deletes the storefront along with its pages, blocks, products, plans and
carts.

**Response**: `204`, empty.

**Errors**

| Status | Body | When |
|---|---|---|
| 404 | | not your storefront |
| 409 | `{"detail": "People have bought from this storefront, so it can't be deleted. Unpublish it instead."}` | anything in the store was ever bought (orders and subscriptions protect their plans and products). Nothing is deleted. |

**Example**: `DELETE /storefronts/coffee-co/delete/` → `204`.

---

## List pages

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/pages/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `store/views/page.py` `PageListAPIView` |
| **Called from** | `lib/api/page/getPages.ts` ← `/{slug}/products` (`?type=product`) and the page editor `/{slug}/{page}/edit` (all pages, for the link block's picker) |

What it does: every page of the storefront, including product pages, which the storefront
detail leaves out. **Unpaginated.**

**Request**

| Query | Notes |
|---|---|
| `type` | `product` for product pages only, `normal` for hand-made pages only; omit for both |

**Response**: `200`, a list of [PageSummary](#pagesummary). It's empty, not 404, for a slug
you don't own.

**Example**: `GET /storefronts/coffee-co/pages/?type=product` →
`200 [{"id": 20, "title": "House Blend", "slug": "house-blend", "product": 3, …}]`

---

## Create a page

| | |
|---|---|
| **URL** | `POST /storefronts/{slug}/pages/create/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `store/views/page.py` `CreatePageAPIView` |
| **Called from** | `lib/api/page/createPage.ts` ← `app/(storefront)/_components/editor/pageManager.tsx` |

What it does: creates an empty normal page. Its slug comes from the title.

**Request**

| Body field | Notes |
|---|---|
| `title` | required |
| `logo_image_id` | optional, an image you uploaded |

**Response**: `201` [PageSummary](#pagesummary).

**Errors**: `400` field and image errors. `404` not your storefront.

**Example**

```http
POST /storefronts/coffee-co/pages/create/
Content-Type: application/json

{"title": "About"}
```

```json
201 {"id": 13, "title": "About", "slug": "about", "logo_image": null, "storefront": 4, "product": null}
```

---

## Get a page with its blocks

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/pages/{page_slug}/details/` |
| **Auth** | Public. Pages of a draft storefront are visible to its owner only. |
| **Headers** | `Authorization` (optional) |
| **View** | `store/views/page.py` `PageDetailAPIView` |
| **Called from** | `lib/api/page/getPage.ts` ← the public page `/{slug}/{page}` and the editor `/{slug}/{page}/edit` |

What it does: the page and every block on it, each with `resolved_content` filled in. This
is the only public route by which product details (prices, plans, `spots_left`) reach
buyers.

**Response**: `200` [Page](#page).

**Errors**: `404 {"detail": "No Page matches the given query."}`.

**Example**: `GET /storefronts/coffee-co/pages/home/details/`

```json
200 {"id": 12, "slug": "home", "is_homepage": true, "blocks": [
  {"id": 88, "kind": "text", "content": {"text": "Welcome"}, "resolved_content": {"text": "Welcome"}, …},
  {"id": 89, "kind": "product", "content": {"product_id": 3}, "resolved_content": {"id": 3, "name": "House Blend", "plans": [ … ], "spots_left": null, …}, …}
], …}
```

---

## Update a page

| | |
|---|---|
| **URL** | `PATCH /storefronts/{slug}/pages/{page_slug}/update/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `store/views/page.py` `UpdatePageAPIView` |
| **Called from** | `lib/api/page/updatePage.ts` ← `pageManager.tsx` and `editor/product/productManager.tsx` |

What it does: renames a page or changes its logo. **A new title means a new slug.**

**Request**: `title` and/or `logo_image_id`.

**Response**: `200` [PageSummary](#pagesummary).

**Errors**: `400` field and image errors. `404`.

**Example**: `PATCH …/pages/about/update/` with `{"title": "Our Story"}` →
`200 {"slug": "our-story", …}`

---

## Delete a page

| | |
|---|---|
| **URL** | `DELETE /storefronts/{slug}/pages/{page_slug}/delete/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `store/views/page.py` `DeletePageAPIView` |
| **Called from** | `lib/api/page/deletePage.ts` ← `pageManager.tsx` |

What it does: deletes a normal page and its blocks.

**Response**: `204`.

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `{"detail": "Cannot delete homepage"}` | it's the homepage; pick another first |
| 400 | `{"detail": "Delete the product instead"}` | it's a product page |
| 404 | | |

---

## Save an editing session (batch)

| | |
|---|---|
| **URL** | `PATCH /storefronts/{slug}/pages/{page_slug}/blocks/batch/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `store/views/pageblock.py` `PageBlockBatchAPIView` |
| **Called from** | `lib/api/page/savePageBlocks.ts` ← `app/(storefront)/_components/editor/usePageSave.ts` (the editor's Save button). **This is the only block endpoint the frontend uses.** |

What it does: commits everything one editing session changed, in one transaction, in this
order:

1. **deletes.** Ids not on this page are ignored silently.
2. **layout.** Existing blocks move to their final positions.
3. **updates.** Content and style only.
4. **creates.**

The page-wide overlap rule is checked as it goes. Any failure rolls back the whole save.

**Request**: every key is optional.

```json
{
  "deletes": [91],
  "layout":  [{"id": 88, "layout": { …PageBlockLayout… }}],
  "updates": [{"id": 89, "content": {"text": "Hi"}, "style": { … }}],
  "creates": [{"kind": "media", "content": {"media_id": 5}, "layout": { … }, "style": { … }}]
}
```

**Response**: `200 {"blocks": [ …every PageBlock now on the page… ]}`. The editor replaces
its state with this, which is how new blocks get their real ids.

**Errors**: `400`, with the first failing check, for example:

| Body | When |
|---|---|
| `{"blocks": "Not on this page: [99]"}` | a `layout` id isn't on this page |
| `{"updates": "Not on this page: 99"}` | an `updates` id isn't on this page |
| `{"layout": "Blocks 88 and 92 overlap on desktop"}` | overlap |
| `{"layout": [ … ]}`, `{"style": [ … ]}`, `{"content": [ … ]}` | schema errors |
| `{"product_id": "Product not found"}`, `{"media_id": "Media not found"}`, `{"gallery_ids": "Media not found: [7]"}`, `{"page_id": "Page not found"}` | the reference isn't in this storefront or wasn't uploaded by its owner |
| `{"kind": "Unknown block kind: x"}` | |

`404` if not your page.

---

## Create a block

| | |
|---|---|
| **URL** | `POST /storefronts/{slug}/pages/{page_slug}/blocks/create/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `store/views/pageblock.py` `PageBlockCreateAPIView` |
| **Called from** | not called by the frontend, which uses [batch](#save-an-editing-session-batch) |

What it does: adds one block.

**Request**: `kind`, `content`, `layout` (required), `style` (optional).

**Response**: `201` [PageBlock](#pageblock). **Errors**: as for batch.

---

## Update a block

| | |
|---|---|
| **URL** | `PATCH /storefronts/{slug}/pages/{page_slug}/blocks/{id}/update/` |
| **Auth** | Owner |
| **View** | `store/views/pageblock.py` `PageBlockUpdateAPIView` |
| **Called from** | not called by the frontend |

What it does: edits one block. `layout` is accepted, but each save re-checks overlap, so a
swap can't be done one block at a time. Use [Move blocks](#move-blocks) or batch.

**Response**: `200` [PageBlock](#pageblock).

---

## Delete a block

| | |
|---|---|
| **URL** | `DELETE /storefronts/{slug}/pages/{page_slug}/blocks/{id}/delete/` |
| **Auth** | Owner |
| **View** | `store/views/pageblock.py` `PageBlockDeleteAPIView` |
| **Called from** | not called by the frontend |

**Response**: `204`. `404` if it isn't on your page.

---

## Move blocks

| | |
|---|---|
| **URL** | `PATCH /storefronts/{slug}/pages/{page_slug}/blocks/layout/` |
| **Auth** | Owner |
| **View** | `store/views/pageblock.py` `PageBlockLayoutAPIView` |
| **Called from** | not called by the frontend (batch includes `layout`) |

What it does: repositions many blocks at once and checks overlap once at the end. Blocks
left out keep their positions.

**Request**: `{"blocks": [{"id": 88, "layout": { … }}, …]}`

**Response**: `200 {"blocks": [{"id": 88, "layout": { … }}, …]}`, every block on the page.

**Errors**: `400 {"blocks": "Not on this page: [99]"}`, overlap and schema errors.
