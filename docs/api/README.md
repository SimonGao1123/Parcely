# Parcely API

Reference for every HTTP endpoint the Django backend (`parcely-backend/`) serves. There is
one file per Django app, and each endpoint sits in the file of the app whose `views.py`
defines it. The URL it is mounted under doesn't decide the file. For example, the OTP
endpoints are mounted under `/storefronts/{slug}/checkout/` but defined in `accounts`, so
they are in [accounts.md](accounts.md).

| File | App | Covers |
|---|---|---|
| [accounts.md](accounts.md) | `accounts` | the signed-in user, buyer email verification (OTP), Clerk webhook |
| [store.md](store.md) | `store` | storefronts, pages, page blocks |
| [products.md](products.md) | `products` | products and plans (the catalog, synced to Stripe) |
| [cart.md](cart.md) | `cart` | the one-time-purchase cart |
| [billing.md](billing.md) | `billing` | Stripe onboarding, checkout, purchases, seller dashboard, Stripe webhooks |
| [messaging.md](messaging.md) | `messaging` | saved emails, purchase and mass emails, seller–buyer messages, unsubscribe |
| [s3.md](s3.md) | `s3` | presigned media uploads |

For the reasoning behind the Stripe design, see [`parcely-backend/STRIPE.md`](../../parcely-backend/STRIPE.md).

---

## Conventions

### Base URL

The frontend reads it from `NEXT_PUBLIC_BACKEND_API_URL` (locally `http://localhost:8000`).
Every path below is relative to it and ends in a slash. Django's `APPEND_SLASH` can't
redirect a POST, so a missing slash fails.

### How the frontend calls the API

Almost every call goes through `apiFetch` in `parcely-frontend/lib/api.server.ts`. It runs
on the Next server (Server Components and Server Actions). It sets
`Content-Type: application/json` and adds `Authorization: Bearer <Clerk JWT>` whenever the
visitor is signed in. The one exception is uploads: `useUploadFile` runs in the browser and
uses the client hook `useApi` (`lib/api.ts`), which attaches the same header.

So the browser never calls Django directly, and the buyer tokens below never reach
JavaScript. Next keeps them in httpOnly cookies and copies them into headers.

### Rate limits

Counted per visitor IP address in `common/rate_limit.py`:

| Requests | Limit |
|---|---|
| everything | 300 a minute |
| `POST …/checkout/send-otp/` | 10 per 10 minutes |
| `POST …/checkout/verify-email/` | 20 per 10 minutes |

Over the limit is a `429 {"detail": "…"}` with `Retry-After` in seconds. `/webhooks/` and
`/messaging/` are exempt. The Next server sends the visitor's address as `X-Client-IP` with
`X-Internal-Secret`; without the right secret the connecting address counts instead.

### Authentication

| Mechanism | Header | Who | Checked by |
|---|---|---|---|
| Clerk session | `Authorization: Bearer <jwt>` | signed-in users (sellers, and buyers who have an account) | `accounts/middleware.py` `ClerkAuthMiddleware` |
| Guest cart token | `X-Public-Cart-ID: <43-char token>` | anyone with a cart they built signed out | `cart/views.py`, `cart/services.py` |
| Checkout token | `X-Buyer-Session: <signed token>` | a buyer who verified their email at this seller for checkout | `accounts/buyer_session.py` `buyer_from_request` |
| Purchases token | `X-Purchases-Session: <signed token>` | a guest who verified their email to read their history, manage their addresses and change where a subscription ships | `accounts/buyer_session.py` `purchases_buyer_from_request` |

**Default permission.** Every DRF view requires a signed-in user
(`IsClerkAuthenticated`) unless this reference marks it **Public**. A missing token on a
protected endpoint gets:

```json
403 {"detail": "Authentication credentials were not provided."}
```

It's a 403, not a 401, because the auth class defines no `WWW-Authenticate` header.

**The middleware runs before every view, including public ones.** A request that sends a
Bearer token is rejected if the token is bad, even on a public endpoint:

| Status | Body | When |
|---|---|---|
| 401 | `{"error": "Invalid clerk token"}` | the JWT fails verification or has expired |
| 404 | `{"error": "Clerk user not found"}` | first request from a user Clerk doesn't know |
| 400 | `{"error": "Invalid clerk user details"}` | first request from a Clerk user with no email, username or name |
| 502 | `{"error": "Failed to fetch clerk user details"}` / `{"error": "Clerk API unreachable"}` | first request, and the Clerk API failed |

The first request from a new Clerk user creates their `AppUser` on the spot, so a sign-up
works even before the Clerk webhook arrives. Paths under `/webhooks/` skip the middleware.

**Buyer tokens** are `django.core.signing` values carrying `{customer_id, seller_id}`.
They last 60 minutes, and the checkout and purchases scopes use different salts, so one
can't stand in for the other. The backend always re-reads the `Customer` row and checks it
belongs to the storefront's owner, so a token from one seller is useless at another.

A token also has to fit **who is signed in** (`read_buyer_customer`). The check reads
`Customer.user` at request time, not anything stored in the token:

| Token's `Customer` | Request | Accepted |
|---|---|---|
| linked to an account | signed in as that account | yes |
| linked to an account | signed in as someone else | no |
| linked to an account | signed out | no |
| guest (no account) | signed out | yes |
| guest (no account) | signed in | no |

The cookie holding the token outlives a Clerk sign-out. Without this rule, the next
person on a shared browser, signed out or signed in as someone else, would get the last
person's checkout and their purchase history. A guest who later signs up has their
Customer linked by the Clerk webhook, so their old guest token then works only while
signed in. A refused token looks the same as a missing one.

### Cookies the frontend keeps (for reference)

The backend never reads cookies. Next reads these and turns them into the headers above.

| Cookie | Lifetime | Becomes header |
|---|---|---|
| `public_session_id` | 30 days, renewed on each write | `X-Public-Cart-ID` |
| `buyer_session_<storefront slug>` | 1 hour (matches the token) | `X-Buyer-Session` |
| `purchases_session_<storefront slug>` | 1 hour | `X-Purchases-Session` |

### Pagination

List endpoints are paginated with DRF `PageNumberPagination`, 10 per page, unless marked
**unpaginated**.

```json
{"count": 23, "next": "http://…/?page=3", "previous": "http://…/?page=1", "results": [ … ]}
```

Pass `?page=N`. A page past the end gives `404 {"detail": "Invalid page."}`.

### Error shapes

Error bodies aren't uniform. The frontend's `lib/api/formatErrors.ts` flattens all of
these:

| Shape | Comes from |
|---|---|
| `{"field": ["message", …]}` | serializer validation (DRF) |
| `{"non_field_errors": ["message"]}` | a model's `clean()` / `full_clean()` (Django `ValidationError`, translated by `common/exceptions.py`) |
| `{"field": "message"}` | some model validators that raise with a dict of strings (block content, cart checks) |
| `{"detail": "message"}` | DRF exceptions, 404s and most hand-written refusals |
| `{"error": "message"}` | older hand-written views: OTP, `s3`, the auth middleware |

A 404 from a lookup reads `{"detail": "No <Model> matches the given query."}`.

Deleting a storefront, product or plan that has ever sold returns
`409 {"detail": "…"}` (`HasPurchaseHistory` in `common/exceptions.py`). The message says
what to do instead: unpublish the store, or mark the product inactive.

---

## Every endpoint

| Method | Path | Auth | Doc |
|---|---|---|---|
| GET | `/accounts/me/` | signed in | [accounts](accounts.md#get-the-signed-in-user) |
| POST | `/storefronts/{slug}/checkout/send-otp/` | public | [accounts](accounts.md#send-a-verification-code) |
| POST | `/storefronts/{slug}/checkout/verify-email/` | public | [accounts](accounts.md#verify-a-code) |
| POST | `/webhooks/clerk/` | Svix signature | [accounts](accounts.md#clerk-webhook) |
| GET | `/storefronts/` | signed in | [store](store.md#list-my-storefronts) |
| POST | `/storefronts/` | signed in | [store](store.md#create-a-storefront) |
| GET | `/storefronts/all/` | public | [store](store.md#list-published-storefronts) |
| GET | `/storefronts/{slug}/details/` | public | [store](store.md#get-a-storefront) |
| PATCH | `/storefronts/{slug}/update/` | owner | [store](store.md#update-a-storefront) |
| DELETE | `/storefronts/{slug}/delete/` | owner | [store](store.md#delete-a-storefront) |
| GET | `/storefronts/{slug}/pages/` | owner | [store](store.md#list-pages) |
| POST | `/storefronts/{slug}/pages/create/` | owner | [store](store.md#create-a-page) |
| GET | `/storefronts/{slug}/pages/{page}/details/` | public | [store](store.md#get-a-page-with-its-blocks) |
| PATCH | `/storefronts/{slug}/pages/{page}/update/` | owner | [store](store.md#update-a-page) |
| DELETE | `/storefronts/{slug}/pages/{page}/delete/` | owner | [store](store.md#delete-a-page) |
| PATCH | `/storefronts/{slug}/pages/{page}/blocks/batch/` | owner | [store](store.md#save-an-editing-session-batch) |
| POST | `/storefronts/{slug}/pages/{page}/blocks/create/` | owner | [store](store.md#create-a-block) |
| PATCH | `/storefronts/{slug}/pages/{page}/blocks/{id}/update/` | owner | [store](store.md#update-a-block) |
| DELETE | `/storefronts/{slug}/pages/{page}/blocks/{id}/delete/` | owner | [store](store.md#delete-a-block) |
| PATCH | `/storefronts/{slug}/pages/{page}/blocks/layout/` | owner | [store](store.md#move-blocks) |
| GET | `/storefronts/{slug}/products/` | owner | [products](products.md#list-products) |
| POST | `/storefronts/{slug}/products/` | owner | [products](products.md#create-a-product) |
| PATCH | `/storefronts/{slug}/products/{id}/update/` | owner | [products](products.md#update-a-product) |
| DELETE | `/storefronts/{slug}/products/{id}/delete/` | owner | [products](products.md#delete-a-product) |
| POST | `/storefronts/{slug}/products/{id}/plans/create/` | owner | [products](products.md#create-a-plan) |
| PATCH | `/storefronts/{slug}/products/{id}/plans/{plan}/update/` | owner | [products](products.md#update-a-plan) |
| DELETE | `/storefronts/{slug}/products/{id}/plans/{plan}/delete/` | owner | [products](products.md#delete-a-plan) |
| POST | `/storefronts/{slug}/cart/items/create/` | public | [cart](cart.md#add-to-cart) |
| GET | `/storefronts/{slug}/cart/details/` | public | [cart](cart.md#get-the-cart) |
| PATCH | `/storefronts/{slug}/cart/items/{id}/update/` | public, cart owner | [cart](cart.md#change-a-quantity) |
| DELETE | `/storefronts/{slug}/cart/items/{id}/update/` | public, cart owner | [cart](cart.md#remove-an-item) |
| DELETE | `/storefronts/{slug}/cart/clear/` | public, cart owner | [cart](cart.md#clear-the-cart) |
| POST | `/billing/onboarding/` | signed in | [billing](billing.md#start-stripe-onboarding) |
| POST | `/billing/onboarding/sync/` | signed in | [billing](billing.md#sync-onboarding-status) |
| GET | `/storefronts/{slug}/checkout/buyer/` | checkout token | [billing](billing.md#who-is-verified-here) |
| GET | `/storefronts/{slug}/checkout/plans/{plan}/` | public | [billing](billing.md#get-a-plan-to-subscribe-to) |
| POST | `/storefronts/{slug}/checkout/session/` | checkout token | [billing](billing.md#check-out-the-cart) |
| POST | `/storefronts/{slug}/checkout/subscription/` | checkout token | [billing](billing.md#subscribe-to-a-plan) |
| GET | `/storefronts/{slug}/checkout/sessions/{cs_id}/` | checkout token | [billing](billing.md#checkout-session-status) |
| GET | `/billing/purchases/orders/` | signed in | [billing](billing.md#my-orders-all-stores) |
| GET | `/billing/purchases/subscriptions/` | signed in | [billing](billing.md#my-subscriptions-all-stores) |
| GET | `/billing/purchases/storefronts/` | signed in | [billing](billing.md#stores-i-have-bought-from) |
| GET | `/storefronts/{slug}/purchases/orders/` | signed in or purchases token | [billing](billing.md#my-orders-at-one-store) |
| GET | `/storefronts/{slug}/purchases/subscriptions/` | signed in or purchases token | [billing](billing.md#my-subscriptions-at-one-store) |
| POST | `/billing/purchases/subscriptions/{id}/cancel/`, `…/resume/` | signed in | [billing](billing.md#cancel-or-resume-a-subscription) |
| POST | `/storefronts/{slug}/purchases/subscriptions/{id}/cancel/`, `…/resume/` | signed in or purchases token | [billing](billing.md#cancel-or-resume-a-subscription) |
| POST | `/billing/purchases/subscriptions/{id}/card/` | signed in | [billing](billing.md#change-a-subscriptions-card) |
| POST | `/storefronts/{slug}/purchases/subscriptions/{id}/card/` | signed in or purchases token | [billing](billing.md#change-a-subscriptions-card) |
| PATCH | `/storefronts/{slug}/purchases/subscriptions/{id}/address/` | signed in or purchases token | [billing](billing.md#change-a-subscriptions-address) |
| GET, POST | `/storefronts/{slug}/addresses/` | signed in, checkout or purchases token | [billing](billing.md#shipping-addresses) |
| PATCH, DELETE | `/storefronts/{slug}/addresses/{id}/` | signed in, checkout or purchases token | [billing](billing.md#shipping-addresses) |
| POST | `/storefronts/{slug}/addresses/{id}/default/` | signed in, checkout or purchases token | [billing](billing.md#shipping-addresses) |
| GET | `/storefronts/{slug}/dashboard/orders/` | owner | [billing](billing.md#seller-orders) |
| POST | `/storefronts/{slug}/dashboard/orders/{id}/refund/` | owner | [billing](billing.md#refund-an-order) |
| GET | `/storefronts/{slug}/dashboard/subscriptions/` | owner | [billing](billing.md#seller-subscriptions) |
| GET | `/storefronts/{slug}/dashboard/customers/` | owner | [billing](billing.md#seller-customers) |
| POST | `/storefronts/{slug}/dashboard/subscriptions/{id}/cancel/` | owner | [billing](billing.md#cancel-one-subscription-as-the-seller) |
| POST | `/storefronts/{slug}/dashboard/customers/{id}/remove/` | owner | [billing](billing.md#remove-a-customer) |
| POST | `/storefronts/{slug}/dashboard/customers/{id}/unblock/` | owner | [billing](billing.md#unblock-a-customer) |
| POST | `/webhooks/stripe/platform/` | Stripe signature | [billing](billing.md#stripe-platform-webhook) |
| POST | `/webhooks/stripe/connect/` | Stripe signature | [billing](billing.md#stripe-connect-webhook) |
| POST | `/s3/presign/` | signed in | [s3](s3.md#request-an-upload-url) |
| POST | `/s3/confirm/` | signed in | [s3](s3.md#confirm-an-upload) |
| DELETE | `/s3/delete/` | signed in | [s3](s3.md#delete-an-upload) |

"Owner" means signed in **and** owning the storefront in the URL. For anyone else the
endpoints answer 404, not 403, so a slug's existence never leaks.

---

## Endpoint template

Each endpoint has these parts, in this order:

````markdown
### Title

| | |
|---|---|
| **URL** | `METHOD /path/{param}/` |
| **Auth** | Public / signed in / owner / token |
| **Headers** | which of the auth headers it reads |
| **View** | `app/file.py` `ClassName` |
| **Called from** | `lib/api/...` ← the page or component that uses it |

What it does: a few sentences, including side effects.

**Request**: path params, query params, body fields.

**Response**: status and shape.

**Errors**: table of status, body, when.

**Example**: a request and its response.
````

## Keeping this current

Update this folder in the same commit as any change that:

- adds, removes or renames a route (`*/urls.py`, `core/urls.py`)
- changes a serializer's fields, a view's status codes or error messages, or a
  permission class
- adds a frontend caller in `parcely-frontend/lib/api/` (update **Called from**)

To list every route the backend actually serves, run this from `parcely-backend/` and
compare it against the table above:

```bash
uv run python manage.py shell -c "
from django.urls import get_resolver, URLPattern, URLResolver
def walk(ps, pre=''):
    for p in ps:
        if isinstance(p, URLResolver): yield from walk(p.url_patterns, pre + str(p.pattern))
        elif isinstance(p, URLPattern): yield pre + str(p.pattern), p.lookup_str
for route, view in walk(get_resolver().url_patterns):
    if not route.startswith('admin/'): print(f'{route:75} {view}')
"
```

To find who calls an endpoint, grep the frontend for its path:
`grep -rn "checkout/send-otp" parcely-frontend/lib`.
