# accounts

The signed-in user, buyer email verification, and the Clerk webhook that keeps `AppUser`
in sync. Conventions (auth, errors, pagination) are in [README.md](README.md).

**Two kinds of person.** An `AppUser` is a Clerk account: every seller, and any buyer who
signed up. A `Customer` is a buyer **at one seller**, unique on `(seller, email)`. It is
created the first time that email is verified there, and it may link to an `AppUser`
through `Customer.user`. The same person buying from two sellers is two `Customer` rows.

---

## Shared shapes

### Me

`MeSerializer`. Only ever returned for the caller themselves.

```json
{
  "id": 7,
  "email": "seller@example.com",
  "first_name": "Ada",
  "last_name": "Lovelace",
  "profile_picture": "https://img.clerk.com/…",
  "created_at": "2026-11-01T17:02:11Z",
  "updated_at": "2026-12-01T09:00:00Z",
  "card_payments_status": "active",
  "can_sell": true,
  "currency": "usd",
  "currency_locked": true
}
```

| Field | Meaning |
|---|---|
| `card_payments_status` | `null` (no Stripe account yet), `"pending"`, `"restricted"`, `"unsupported"` or `"active"`. Copied verbatim from Stripe. |
| `can_sell` | `true` only when `card_payments_status == "active"`. Gate on this rather than comparing the status string. |
| `currency` | `usd` (default), `eur` or `cad`. Every product in every storefront the user owns is priced in it; storefronts echo it read-only. Writable only through [Update the signed-in user](#update-the-signed-in-user). |
| `currency_locked` | `true` once any plan in any of the user's storefronts has a Stripe Price. A `currency` change is then refused. |

### PublicOwner

`PublicOwnerSerializer`. A storefront's owner as anonymous visitors see them. It has no
email, because the storefront lists are public.

```json
{"id": 7, "first_name": "Ada", "profile_picture": "https://img.clerk.com/…"}
```

---

## Get the signed-in user

| | |
|---|---|
| **URL** | `GET /accounts/me/` |
| **Auth** | Signed in |
| **Headers** | `Authorization` |
| **View** | `accounts/views.py` `me` |
| **Called from** | `lib/api/auth/getMe.ts`, which returns `null` on any non-2xx. Used by the `personal` and `create_storefront` layouts, the profile page, `myPurchasesView`, the cart and subscribe pages (to lock the email field to the account's address), `storePurchasesView`, and `requireOwner` (editor access) |

What it does: returns the caller's own record and their Stripe selling status. The middleware creates the `AppUser` on a first request if the Clerk webhook
hasn't yet.

**Request**: no params, no body.

**Response**: `200` [Me](#me).

**Errors**

| Status | Body | When |
|---|---|---|
| 403 | `{"detail": "Authentication credentials were not provided."}` | not signed in |
| 401/404/400/502 | `{"error": …}` | bad or unknown Clerk token (see [README](README.md#authentication)) |

**Example**

```http
GET /accounts/me/
Authorization: Bearer eyJhbGciOi…
```

```json
200 {"id": 7, "email": "seller@example.com", "first_name": "Ada", "last_name": "Lovelace",
     "profile_picture": null, "created_at": "…", "updated_at": "…",
     "card_payments_status": "restricted", "can_sell": false,
     "currency": "usd", "currency_locked": false}
```

---

## Update the signed-in user

| | |
|---|---|
| **URL** | `PATCH /accounts/me/` |
| **Auth** | Signed in |
| **Headers** | `Authorization` |
| **View** | `accounts/views.py` `me` (validated by `MeUpdateSerializer`) |
| **Called from** | `lib/api/auth/updateMe.ts` ← `app/(main)/_components/currencySetting.tsx` (`/profile`) |

What it does: changes the seller's currency. That's the only writable field. Name,
email and picture are synced from Clerk, and any other key in the body is ignored.

- **`currency` is refused once any plan in any of the user's storefronts has a Stripe
  Price** (`currency_locked`). Stripe Prices can't change currency, so every plan in
  every storefront has to be deleted first. Resending the current value is fine.
- Plans created after a change get Prices in the new currency.

**Request**

| Field | Rules |
|---|---|
| `currency` | optional; `usd`, `eur` or `cad` |

**Response**: `200` [Me](#me).

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `{"currency": ["Currency can't be changed once any product in any of your storefronts has a plan."]}` | `currency_locked` and the value differs |
| 400 | `{"currency": ["\"gbp\" is not a valid choice."]}` | unknown currency |
| 403 | `{"detail": "Authentication credentials were not provided."}` | not signed in |

**Example**

```http
PATCH /accounts/me/
Authorization: Bearer eyJhbGciOi…
Content-Type: application/json

{"currency": "cad"}
```

```json
200 {"id": 7, …, "currency": "cad", "currency_locked": false}
```

---

## Send a verification code

| | |
|---|---|
| **URL** | `POST /storefronts/{slug}/checkout/send-otp/` |
| **Auth** | Public. Bearer optional, but it changes the rules. |
| **Headers** | `Authorization` (optional) |
| **View** | `accounts/views.py` `SendOTPEmailAPIView` (mounted by `billing/checkout_urls.py`) |
| **Called from** | `lib/api/checkout/sendCode.ts` ← `app/(storefront)/_components/checkout/emailVerification.tsx`, which `CheckoutPanel` renders on the cart and subscribe pages and `StorePurchasesView` renders on `/{slug}/purchases` |

What it does: the first step of buyer identity. It emails a 6-digit code for this
storefront's **seller** and voids any code still outstanding for the same (email, seller).
The code lasts **10 minutes**. The code has no purpose attached; whether it becomes a
checkout or a purchases token is chosen when it's verified.

Two gates come before any code is created:

- If you're signed in, you may only verify **your own account email**.
- If the email belongs to any `AppUser`, only that user, signed in, may verify it. A guest
  can't take over an account holder's address. The frontend shows the Clerk sign-in modal
  on this 403.

Locally, email goes to files under `parcely-backend/tmp/emails/` (the file-based backend in
`core/settings.py`). Nothing is actually sent.

**Request**

| Body field | Type | Notes |
|---|---|---|
| `email` | string, required | lowercased before use |

**Response**: `200 {"expires_at": "<ISO datetime>"}`

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `{"email": ["Enter a valid email address."]}` | missing or invalid email |
| 403 | `{"error": "You are not authorized to verify this email address."}` | signed in, and the email isn't your account email |
| 403 | `{"detail": "Sign in to verify this email address."}` | the email belongs to an account you're not signed in as |
| 404 | `{"detail": "No StoreFront matches the given query."}` | unknown slug, or the storefront is a draft |
| 500 | | sending the email failed (not caught) |

Limited to 10 requests per IP address every 10 minutes; see [README.md](README.md#rate-limits).

**Example**

```http
POST /storefronts/coffee-co/checkout/send-otp/
Content-Type: application/json

{"email": "Buyer@Example.com"}
```

```json
200 {"expires_at": "2026-12-20T18:40:00.123456Z"}
```

---

## Verify a code

| | |
|---|---|
| **URL** | `POST /storefronts/{slug}/checkout/verify-email/` |
| **Auth** | Public. Bearer optional, with the same gates as send-otp. |
| **Headers** | `Authorization` (optional), `X-Public-Cart-ID` (optional, checkout only) |
| **View** | `accounts/views.py` `VerifyEmailAPIView` |
| **Called from** | `lib/api/checkout/verifyCode.ts` ← `emailVerification.tsx`. On success the action stores the token in the `buyer_session_<slug>` or `purchases_session_<slug>` cookie and calls `refresh()`. |

What it does: trades a code for a signed **buyer token**, valid 60 minutes at this seller.

- Checks the newest live code for (email, seller) under a row lock. A wrong code counts an
  attempt. The **3rd** wrong attempt deletes the code, and the buyer must request another.
- On success it marks the code used and creates or reuses `Customer(seller, email)`,
  setting `email_verified_at`. If you're signed in with this email, it also links
  `Customer.user` to you, unless the row is already linked to someone else.
- For `purpose: "checkout"` only, it finds this browser's cart here (`find_cart`), which may
  claim or merge a guest cart for a signed-in user. That cart is returned.

**Request**

| Body field | Type | Notes |
|---|---|---|
| `email` | string, required | lowercased; must match the address the code was sent to |
| `code` | string, required | the 6 digits |
| `purpose` | `"checkout"` (default) or `"purchases"` | which token to issue |

**Response**: `200`

```json
{
  "buyer_session": "eyJjdXN0b21lcl9pZCI6MTIsInNlbGxlcl9pZCI6N30:1t…",
  "expires_in": 3600,
  "cart": { …Cart… }
}
```

`cart` is a [Cart](cart.md#cart) or `null`. It's always `null` for `purpose: "purchases"`.
The token is a checkout token (send it as `X-Buyer-Session`) or a purchases token (send it
as `X-Purchases-Session`), depending on `purpose`. It's accepted only while the caller is
signed in as the account linked to the Customer, or signed out if the Customer is a guest
([README → buyer tokens](README.md)).

Known edge: if the Customer is already linked to a different account (possible after a
Clerk email change), the link is skipped. The token issued here is then refused while you
are signed in.

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `{"email": […]}`, `{"code": […]}`, `{"purpose": ["\"x\" is not a valid choice."]}` | malformed body |
| 400 | `{"error": "Invalid email or code"}` | no live code for this email at this seller (never sent, expired, used, or deleted after too many attempts) |
| 400 | `{"error": "Invalid code"}` | wrong code; attempts remaining |
| 400 | `{"error": "Max attempts reached"}` | third wrong code; the code is now deleted |
| 403 | `{"error": "You are not authorized to verify this email address."}` | signed in with a different email |
| 403 | `{"detail": "Sign in to verify this email address."}` | the email belongs to an account you're not signed in as |
| 404 | `{"detail": "No StoreFront matches the given query."}` | unknown or draft storefront |

**Example**

```http
POST /storefronts/coffee-co/checkout/verify-email/
Content-Type: application/json
X-Public-Cart-ID: 3q2-7wQkVYp1n0aZ9q2l0Xh7cS3B8mFqK1uY4tR6eWw

{"email": "buyer@example.com", "code": "482913", "purpose": "checkout"}
```

```json
200 {"buyer_session": "eyJjdXN0b21lcl9pZCI6MTJ9…", "expires_in": 3600,
     "cart": {"id": 31, "items": [ … ], "total_cents": 3000, "public_session_id": "3q2-…", …}}
```

---

## Clerk webhook

| | |
|---|---|
| **URL** | `POST /webhooks/clerk/` |
| **Auth** | Svix signature (`CLERK_WEBHOOK_SECRET`). Not Clerk JWT; the middleware skips `/webhooks/`. |
| **Headers** | `svix-id`, `svix-timestamp`, `svix-signature` |
| **View** | `accounts/views.py` `clerk_webhook` (routed in `core/urls.py`) |
| **Called from** | Clerk's servers. Never the frontend. |

What it does: keeps `AppUser` in step with Clerk.

| Event | Effect (`accounts/clerk.py`) |
|---|---|
| `user.created` | create the `AppUser` (skipped if it has no primary email), then link every guest `Customer` with the same email (`user` was null) to it |
| `user.updated` | update email, name, username and picture. Creates the user if `user.created` was skipped. |
| `user.deleted` | delete the `AppUser`. If money rows protect it, it's deactivated (`is_active = False`) instead. |
| anything else | ignored |

**Request**: Clerk's event JSON: `{"type": "...", "data": {"id": "user_…", …}}`.

**Response**: `204`, empty.

**Errors**

| Status | Body | When |
|---|---|---|
| 400 | `Invalid signature` (plain text) | signature check failed |
| 405 | | not a POST |

**Example**: send a test event from the Clerk dashboard's webhook page. Locally, expose
port 8000 with a tunnel and point the Clerk endpoint at `/webhooks/clerk/`.
