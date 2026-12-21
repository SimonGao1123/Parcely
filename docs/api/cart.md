# cart

The cart holds **one-time** plans only. Subscriptions skip it entirely (see
[Subscribe to a plan](billing.md#subscribe-to-a-plan)). Conventions are in
[README.md](README.md).

**Who owns a cart.** Each storefront has at most one cart per owner. The owner is either:

- a **signed-in user** (`Cart.user`), found from the Bearer token, or
- a **guest token** (`Cart.public_session_id`), sent as `X-Public-Cart-ID`. The server
  creates it on a guest's first add (`secrets.token_urlsafe(32)`, 43 characters). The
  frontend keeps it in the `public_session_id` cookie for 30 days. One token works across
  every storefront: a known token starts a cart at a new store under the same token.

When a signed-in request also carries a guest token, `find_cart` reconciles the two at
this storefront: it **claims** the guest cart (it becomes the user's) if the user has none,
or **merges** it into the user's cart (quantities add up, and the guest cart is deleted).
This happens on any cart read, including the storefront layout's badge fetch, so signing
in moves the cart over on the next page load.

The cart and checkout endpoints all refuse draft storefronts (404).

---

## Shared shapes

### Cart

`CartSerializer`

```json
{
  "id": 31,
  "storefront": { …StorefrontSummary… },
  "user": null,
  "items": [ …CartItem… ],
  "total_cents": 3000,
  "public_session_id": "3q2-7wQkVYp1n0aZ9q2l0Xh7cS3B8mFqK1uY4tR6eWw",
  "created_at": "…", "updated_at": "…"
}
```

- `total_cents` is `Σ price_cents × quantity`, before tax. Every line is in the
  storefront's single currency.
- `public_session_id` is set on guest carts and `null` on user carts. A client that
  receives a non-null value should store it; it's the only way back to the cart.
- `storefront` is a [StorefrontSummary](store.md#storefrontsummary). `user` is the owner's
  full record (`AppUserSerializer`) or `null`.

### CartItem

```json
{
  "id": 70,
  "plan": {
    "id": 11, "title": "250g", "price_cents": 1500,
    "billing_interval": null, "billing_interval_count": null, "trial_period_days": null,
    "product": {"id": 5, "name": "Ethiopia Natural", "description": "…", "is_subscription": false,
                "max_capacity": null, "display_image": { …Blob… }, "storefront": 4, "is_active": true, …}
  },
  "quantity": 2,
  "cart": 31,
  "created_at": "…", "updated_at": "…"
}
```

---

## Add to cart

| | |
|---|---|
| **URL** | `POST /storefronts/{slug}/cart/items/create/` |
| **Auth** | Public |
| **Headers** | `Authorization` (optional), `X-Public-Cart-ID` (optional) |
| **View** | `cart/views.py` `CreateCartItemAPIView` |
| **Called from** | `lib/api/cart/createCartItem.ts` ← `app/(storefront)/_components/carts/addToCartButton.tsx` (in one-time product blocks). The action saves any returned `public_session_id` to the cookie and refreshes the page. |

What it does: adds a plan to this browser's cart here, creating the cart if needed.

| Caller | Cart used or created |
|---|---|
| signed in | the user's cart here, after claiming or merging any guest cart from the header |
| guest with a known token | the token's cart here, or a new cart here under **the same** token |
| guest with no token, or an unknown or malformed one | a new cart under a **new** token |

Adding a plan already in the cart increases its quantity. There's no stock or capacity
limit for one-time items.

**Request**

| Body field | Notes |
|---|---|
| `plan_id` | required; must be a plan in this storefront, on an active, **one-time** product |
| `quantity` | optional, default 1, ≥ 1 |

**Response**: `201` [Cart](#cart), the whole cart.

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `{"plan_id": ["Plan does not belong to this storefront."]}` | |
| 400 | `{"plan_id": ["This product is not for sale."]}` | product inactive |
| 400 | `{"plan_id": ["Subscriptions are bought directly, not through the cart."]}` | subscription plan |
| 400 | `{"plan_id": ["Invalid pk \"999\" - object does not exist."]}` | |
| 404 | | unknown or draft storefront |

**Example**

```http
POST /storefronts/coffee-co/cart/items/create/
Content-Type: application/json

{"plan_id": 11, "quantity": 2}
```

```json
201 {"id": 31, "items": [{"id": 70, "quantity": 2, "plan": {"id": 11, …}, …}], "total_cents": 3000,
     "public_session_id": "3q2-7wQkVYp1n0aZ9q2l0Xh7cS3B8mFqK1uY4tR6eWw", …}
```

---

## Get the cart

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/cart/details/` |
| **Auth** | Public |
| **Headers** | `Authorization` (optional), `X-Public-Cart-ID` (optional) |
| **View** | `cart/views.py` `GetCartAPIView` |
| **Called from** | `lib/api/cart/getCart.ts` (deduplicated per render) ← the public storefront layout (navbar badge) and the cart page |

What it does: this browser's cart here. It **never creates one**, so a page view leaves no
row behind. It may claim or merge, as described above.

**Response**: `200` [Cart](#cart), or **`204` with no body** when there's no cart here
yet. An emptied cart still answers `200` with `items: []`.

**Errors**: `404` unknown or draft storefront.

**Example**: `GET /storefronts/coffee-co/cart/details/` with `X-Public-Cart-ID: 3q2-…` →
`200 { …Cart… }`

---

## Change a quantity

| | |
|---|---|
| **URL** | `PATCH /storefronts/{slug}/cart/items/{cart_item_id}/update/` |
| **Auth** | Public, but you must own the item's cart |
| **Headers** | `Authorization` for user carts, or `X-Public-Cart-ID` for guest carts |
| **View** | `cart/views.py` `UpdateDeleteCartItemAPIView` |
| **Called from** | `lib/api/cart/updateCartItem.ts` ← `app/(storefront)/_components/carts/cartLineItem.tsx` (the +/− buttons) |

What it does: sets the quantity. **`0` removes the item.**

**Request**: `{"quantity": <integer>}`

**Response**: `200` [CartItem](#cartitem), or `204` when the quantity was 0.

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `{"quantity": "This field is required."}` / `{"quantity": "Must be a whole number."}` | |
| 400 | `{"quantity": ["Ensure this value is greater than or equal to 0."]}` or a model error | negative |
| 404 | | the item doesn't exist, isn't in this storefront, or isn't **your** cart's. All three look the same. |

**Example**: `PATCH …/cart/items/70/update/` with `{"quantity": 3}` →
`200 {"id": 70, "quantity": 3, …}`

---

## Remove an item

| | |
|---|---|
| **URL** | `DELETE /storefronts/{slug}/cart/items/{cart_item_id}/update/` (same URL as above) |
| **Auth** | Public, cart owner |
| **Headers** | as above |
| **View** | `cart/views.py` `UpdateDeleteCartItemAPIView` |
| **Called from** | not called by the frontend, which sends `quantity: 0` instead |

**Response**: `204`. **Errors**: `404` as above.

---

## Clear the cart

| | |
|---|---|
| **URL** | `DELETE /storefronts/{slug}/cart/clear/` |
| **Auth** | Public, cart owner |
| **Headers** | `Authorization` and/or `X-Public-Cart-ID` |
| **View** | `cart/views.py` `ClearCartAPIView` |
| **Called from** | `lib/api/cart/clearCart.ts` ← `app/(storefront)/_components/carts/clearCartButton.tsx` |

What it does: deletes every item and keeps the empty cart row.

**Response**: `204`. **Errors**: `404` when there's no cart here.
