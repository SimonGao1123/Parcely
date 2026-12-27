# products

A storefront's catalog. A **Product** is what a buyer sees (name, image, whether it's a
subscription). A **Plan** is one way to buy it (a price, and for subscriptions a billing
interval and optional trial). Buyers always buy a plan. Conventions are in
[README.md](README.md).

**Stripe sync.** Every write here that affects pricing or naming is pushed to the
seller's connected Stripe account **inside the same database transaction**. If Stripe
refuses, the request fails with 502 and nothing is saved locally. Each plan becomes its
own Stripe Product and Price. The Parcely product itself is never pushed. The mapping is
in `parcely-backend/STRIPE.md` §2 and the code in `products/stripe_catalog.py`.

Every endpoint here is owner-only, and buyers never call them. Buyers get product data
through page blocks ([Get a page](store.md#get-a-page-with-its-blocks)) and
[Get a plan to subscribe to](billing.md#get-a-plan-to-subscribe-to).

---

## Shared shapes

### ProductSummary

`ProductSummarySerializer`. Also nested publicly in product blocks.

```json
{
  "id": 3,
  "name": "House Blend",
  "description": "Medium roast",
  "is_subscription": true,
  "max_capacity": 50,
  "spots_left": 12,
  "display_image": { …Blob… },
  "plans": [ …Plan… ],
  "storefront": 4,
  "is_active": true,
  "created_at": "…", "updated_at": "…"
}
```

| Field | Meaning |
|---|---|
| `is_subscription` | `true` (default): bought through [subscribe](billing.md#subscribe-to-a-plan). `false`: bought through the cart. |
| `max_capacity` | subscriptions only, ≥ 1 or `null` (unlimited) |
| `spots_left` | read-only. `null` unless it's a capped subscription. Otherwise `max_capacity` minus live subscribers minus buyers holding a seat on Stripe's checkout page. `0` means subscribe will refuse. |
| `is_active` | `false` hides it from sale: the cart and subscribe both refuse it |
| `display_image` | a [Blob](s3.md#blob) or `null` |

Writable fields: `name`, `description`, `is_subscription`, `max_capacity`, `is_active`,
`display_image_id`.

### Plan

`PlanSerializer`. The Stripe ids are deliberately left out, both from reading and from
writing.

```json
{
  "id": 9,
  "title": "Monthly",
  "product": 3,
  "price_cents": 1500,
  "billing_interval": "month",
  "billing_interval_count": 1,
  "trial_period_days": 7,
  "created_at": "…", "updated_at": "…"
}
```

| Field | Rules |
|---|---|
| `title` | optional; shown as "Product — Title" on Stripe receipts |
| `price_cents` | required, ≥ 0, in the seller's currency (`Me.currency`) |
| `billing_interval` | `day`, `week`, `month` or `year`. **Required for subscriptions, forbidden for one-time.** |
| `billing_interval_count` | ≥ 1. Same rule. Stripe caps the total at 3 years, and over that gives a 502. |
| `trial_period_days` | subscriptions only |

`(product, billing_interval, billing_interval_count, price_cents)` must be unique.

---

## List products

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/products/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `products/views.py` `ProductListCreateAPIView` |
| **Called from** | `lib/api/product/getProducts.ts` ← `/{slug}/products` (the catalog tab) and the page editor (the product block picker) |

What it does: every product in the storefront, with plans. **Unpaginated.**

**Response**: `200`, a list of [ProductSummary](#productsummary). It's empty, not 404, for
a slug you don't own.

**Example**: `GET /storefronts/coffee-co/products/` →
`200 [{"id": 3, "name": "House Blend", "plans": [ … ], …}]`

---

## Create a product

| | |
|---|---|
| **URL** | `POST /storefronts/{slug}/products/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `products/views.py` `ProductListCreateAPIView` |
| **Called from** | `lib/api/product/createProduct.ts` ← `app/(storefront)/_components/editor/product/productManager.tsx` |

What it does: creates the product **and its product page** (titled after the product,
holding one product block) in one transaction. Nothing goes to Stripe yet, because a
product with no plans has nothing to sell.

**Request**

| Body field | Notes |
|---|---|
| `name`, `description` | required |
| `is_subscription` | default `true` |
| `max_capacity` | subscriptions only |
| `is_active` | default `true` |
| `display_image_id` | an image you uploaded |

**Response**: `201` [ProductSummary](#productsummary) with `plans: []`.

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `{"non_field_errors": ["Max capacity is only allowed for subscriptions"]}` | |
| 400 | `{"non_field_errors": ["Display image must be an image"]}` / `["Display image must be uploaded by the storefront owner"]` | |
| 400 | `{"name": ["This field is required."]}` | |
| 404 | | not your storefront |

**Example**

```http
POST /storefronts/coffee-co/products/
Authorization: Bearer …
Content-Type: application/json

{"name": "House Blend", "description": "Medium roast", "is_subscription": true, "max_capacity": 50}
```

---

## Update a product

| | |
|---|---|
| **URL** | `PATCH /storefronts/{slug}/products/{id}/update/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `products/views.py` `ProductUpdateAPIView` |
| **Called from** | `lib/api/product/updateProduct.ts` ← `productManager.tsx` |

What it does: edits the product. If `name`, `description` or `is_active` changed, every
plan's Stripe Product is updated, since they take their name and active flag from the
product. Other edits (image, capacity) make no Stripe calls. The product page is **not**
renamed.

**Request**: any subset of the writable fields.

**Response**: `200` [ProductSummary](#productsummary).

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `{"non_field_errors": ["Delete this product's plans before changing whether it is a subscription"]}` | flipping `is_subscription` with plans present |
| 400 | the create errors | |
| 409 | `{"detail": "Finish Stripe onboarding before editing the catalog."}` | the seller has no Stripe account |
| 502 | `{"detail": "Stripe rejected the catalog change. Nothing was saved, try again."}` | Stripe error; rolled back |
| 404 | | |

**Example**: `PATCH …/products/3/update/` with `{"is_active": false}` → `200`.

---

## Delete a product

| | |
|---|---|
| **URL** | `DELETE /storefronts/{slug}/products/{id}/delete/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `products/views.py` `ProductDeleteAPIView` |
| **Called from** | `lib/api/product/deleteProduct.ts` ← `productManager.tsx` |

What it does: deletes the product, its plans and its product page, then archives each
plan's Stripe Product and Price. Archiving doesn't stop subscriptions already billing.

**Response**: `204`.

**Errors**: `409` / `502` as for update. `404`. Also:

| Status | Body | When |
|---|---|---|
| 409 | `{"detail": "This product has been bought, so it can't be deleted. Mark it inactive to stop selling it."}` | any of its plans was ever bought. Nothing is deleted, and Stripe isn't touched. |

---

## Create a plan

| | |
|---|---|
| **URL** | `POST /storefronts/{slug}/products/{product_id}/plans/create/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `products/views.py` `PlanCreateAPIView` |
| **Called from** | `lib/api/product/planActions.ts` `createPlan` ← `productManager.tsx` |

What it does: creates the plan, then a Stripe Product and Price for it (recurring if the
product is a subscription), and stores their ids on the plan. A plan with no Stripe price
can't be bought.

**Request**

| Body field | Notes |
|---|---|
| `price_cents` | required |
| `title` | optional |
| `billing_interval`, `billing_interval_count` | required for subscription products, forbidden otherwise |
| `trial_period_days` | subscriptions only |

**Response**: `201` [Plan](#plan).

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `{"non_field_errors": ["Billing interval and interval count are required for subscriptions"]}` | |
| 400 | `{"non_field_errors": ["Billing interval is only allowed for subscriptions"]}` / `["Trial period is only allowed for subscriptions"]` | one-time product |
| 400 | `{"non_field_errors": ["Plan with this Product, Billing interval, Billing interval count and Price cents already exists."]}` | duplicate |
| 409, 502 | as for update | |
| 404 | | not your product |

**Example**

```http
POST /storefronts/coffee-co/products/3/plans/create/
Content-Type: application/json

{"title": "Monthly", "price_cents": 1500, "billing_interval": "month", "billing_interval_count": 1, "trial_period_days": 7}
```

```json
201 {"id": 9, "title": "Monthly", "product": 3, "price_cents": 1500, "billing_interval": "month",
     "billing_interval_count": 1, "trial_period_days": 7, …}
```

---

## Update a plan

| | |
|---|---|
| **URL** | `PATCH /storefronts/{slug}/products/{product_id}/plans/{id}/update/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `products/views.py` `PlanUpdateAPIView` |
| **Called from** | `lib/api/product/planActions.ts` `updatePlan` ← `productManager.tsx` |

What it does: edits the plan.

- If `price_cents`, `billing_interval` or `billing_interval_count` changed, it creates a
  **new** Stripe Price and archives the old one. Existing subscribers keep paying the old
  price; new buyers get the new one.
- If only `title` changed, it renames the Stripe Product.
- A change to `trial_period_days` alone makes no Stripe call; it's read at checkout.

**Response**: `200` [Plan](#plan). **Errors**: as for create.

---

## Delete a plan

| | |
|---|---|
| **URL** | `DELETE /storefronts/{slug}/products/{product_id}/plans/{id}/delete/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `products/views.py` `PlanDeleteAPIView` |
| **Called from** | `lib/api/product/planActions.ts` `deletePlan` ← `productManager.tsx` |

What it does: deletes the plan and archives its Stripe Product and Price. The plan also
disappears from any cart that held it.

**Response**: `204`.

**Errors**: `409` / `502` / `404` as for update. Also:

| Status | Body | When |
|---|---|---|
| 409 | `{"detail": "This plan has been bought, so it can't be deleted. Mark the product inactive to stop selling it."}` | it was ever bought |
