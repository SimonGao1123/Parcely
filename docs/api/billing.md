# billing

Stripe Connect: seller onboarding, buyer checkout, buyers' purchase history, the seller's
dashboard, and the two Stripe webhooks. Conventions are in [README.md](README.md). The
reasoning behind the design is in
[`parcely-backend/STRIPE.md`](../../parcely-backend/STRIPE.md).

**Money model in one paragraph.** Each seller (`AppUser`) is one Stripe connected account.
Charges are **direct**: the seller is merchant of record, and Parcely takes no fee. Rows
recording money (`Payment`, `Order`, `Subscription`) are written **only by the Connect
webhook**, after Stripe says money moved. Nothing a browser sends creates them.

---

## Checkout flow at a glance

```
 identify      POST checkout/send-otp/ → POST checkout/verify-email/     (accounts.md)
                 → checkout token in cookie buyer_session_<slug>
 page state    GET checkout/buyer/          shows "Checking out as …" or the code form
               GET checkout/plans/{id}/     subscribe page only
 pay           POST checkout/session/       (cart, one-time)
               POST checkout/subscription/  (one subscription plan)
                 → {url} → browser goes to Stripe's hosted page
 record        Stripe → POST /webhooks/stripe/connect/   writes Payment / Order / Subscription
 confirm       GET checkout/sessions/{cs_id}/  success page, reloaded until fulfilled
```

A buyer needs the OTP step **even when signed in**. Checkout identifies the buyer only by
`X-Buyer-Session`. Signing in links the `Customer` to the account and locks the email field
to the account's address.

---

## Shared shapes

### Payment (a receipt)

`PaymentSerializer`: one movement of money and the lines it paid for.

```json
{
  "id": 41,
  "created_at": "2026-12-01T10:00:00Z",
  "amount_cents": 3000,
  "currency": "usd",
  "card_brand": "visa",
  "card_last4": "4242",
  "kind": "one_time",
  "storefront": {"title": "Coffee Co", "slug": "coffee-co"},
  "orders": [
    {"id": 90, "plan_name_snapshot": "Ethiopia Natural — 250g", "quantity": 2, "unit_price_cents": 1500}
  ]
}
```

- `kind` is `"one_time"` (a cart checkout) or `"subscription"` (an invoice: the first
  charge or a renewal).
- Names and prices on `orders` are **snapshots** from purchase time.
- `storefront` comes from the first line, and is `null` if no line could be resolved.
- `card_*` is `null` for $0 trial invoices.

### Subscription

`SubscriptionSerializer`

```json
{
  "id": 17,
  "status": "active",
  "product_name": "House Blend",
  "plan": {"id": 9, "title": "Monthly", "billing_interval": "month", "billing_interval_count": 1, "trial_period_days": 7},
  "unit_price_cents": 1500,
  "currency": "usd",
  "current_period_end": "2027-01-01T10:00:00Z",
  "trial_end": null,
  "cancel_at_period_end": false,
  "ended_at": null,
  "created_at": "…",
  "storefront": {"title": "Coffee Co", "slug": "coffee-co"},
  "card_brand": "visa",
  "card_last4": "4242"
}
```

`status` is copied verbatim from Stripe: `active`, `trialing`, `past_due`, `unpaid` (these
four count as **live**), `canceled`, `incomplete`, `incomplete_expired`, `paused`. The card
is the one on the most recent payment.

### Seller variants

`SellerPaymentSerializer` and `SellerSubscriptionSerializer` are the same shapes with
`"customer": {"id": 12, "email": "buyer@example.com"}` added.

### SellerCustomer

```json
{
  "id": 12,
  "email": "buyer@example.com",
  "created_at": "…",
  "blocked_at": null,
  "payment_count": 3,
  "total_spent_cents": 4500,
  "live_subscription_count": 1,
  "seller_live_subscription_count": 2
}
```

The counts cover **this storefront only**, except `seller_live_subscription_count`, which
covers every storefront the seller owns. That's how many subscriptions
[Remove](#remove-a-customer) would cancel.

---

## Start Stripe onboarding

| | |
|---|---|
| **URL** | `POST /billing/onboarding/` |
| **Auth** | Signed in |
| **Headers** | `Authorization` |
| **View** | `billing/views/onboarding.py` `start_onboarding` |
| **Called from** | `lib/api/billing/startOnboarding.ts` (which redirects to the returned URL) ← `app/(main)/_components/stripeOnboarding.tsx` (profile page button), and `app/onboarding/stripe/refresh/route.ts` (Stripe's `refresh_url`, for an expired link) |

What it does: gets the seller into Stripe's hosted onboarding. In order:

1. If the seller already has a connected account, refresh `card_payments_status` from
   Stripe, because the local copy may be stale.
2. If the account is closed (`unsupported`), refuse with 409.
3. If the seller can already sell, return `url: null`.
4. If there's no connected account yet, create one (Accounts v2, `dashboard: "full"`)
   under a row lock, so a double click can't create two, and save `stripe_account_id`.
5. Mint a new single-use onboarding link. Links are never stored; each call returns a
   new one.

Stripe sends the seller back to `{FRONTEND_URL}/onboarding/stripe/return`, or to
`/onboarding/stripe/refresh` if the link expired.

**Request**: no body. The seller is always `request.user`.

**Response**: `200`

```json
{"url": "https://connect.stripe.com/setup/…" , "stripe_account_id": "acct_1Q…", "card_payments_status": "restricted"}
```

**Errors**

| Status | Body | When |
|---|---|---|
| 401 | `{"detail": "Authentication required."}` | defensive; normally the default permission answers 403 first |
| 409 | `{"detail": "This Stripe account is closed."}` | `card_payments_status == "unsupported"` |
| 500 | | a Stripe error (not caught) |

**Example**: `POST /billing/onboarding/` →
`200 {"url": null, "stripe_account_id": "acct_1Q…", "card_payments_status": "active"}`

---

## Sync onboarding status

| | |
|---|---|
| **URL** | `POST /billing/onboarding/sync/` |
| **Auth** | Signed in |
| **Headers** | `Authorization` |
| **View** | `billing/views/onboarding.py` `sync_onboarding_status` |
| **Called from** | `lib/api/billing/syncOnboardingStatus.ts` ← `app/onboarding/stripe/return/route.ts` (Stripe's `return_url`; then redirects to `/profile`) |

What it does: re-reads the seller's capability status from Stripe and saves it, so the
profile page is correct the moment they return, without waiting for the webhook.
Returning from Stripe doesn't mean onboarding finished.

**Response**: `200 {"stripe_account_id": "acct_…" | null, "card_payments_status": "…" | null}`.
Both are `null` if no account exists yet.

**Errors**: `401` as above. `500` on a Stripe error.

---

## Who is verified here

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/checkout/buyer/` |
| **Auth** | Checkout token |
| **Headers** | `X-Buyer-Session` |
| **View** | `billing/views/checkout.py` `CheckoutBuyerAPIView` |
| **Called from** | `lib/api/checkout/getBuyer.ts` (skipped when there's no `buyer_session_<slug>` cookie) ← the cart page and `/{slug}/subscribe/{planId}`, on every render, including the refresh right after verify |

What it does: tells the frontend whether its opaque token is still live, and for whom. The
page shows "Checking out as {email}" when this returns 200 and the code form otherwise.
It's **display only**: the payment endpoints check the token again themselves.

**Response**: `200 {"email": "buyer@example.com", "blocked": false}`

**Errors**: `401` (no body) for a missing, expired or other-seller token, or one that
doesn't fit who is signed in ([README → buyer tokens](README.md)). For example, a
token left in the browser by an account that has since signed out. `404` for an unknown
or draft storefront.

---

## Get a plan to subscribe to

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/checkout/plans/{plan_id}/` |
| **Auth** | Public |
| **Headers** | none |
| **View** | `billing/views/checkout.py` `CheckoutPlanAPIView` |
| **Called from** | `lib/api/checkout/getCheckoutPlan.ts` (404 → `notFound()`) ← `/{slug}/subscribe/{planId}`, reached from the Subscribe button (`subscribeButton.tsx`) in a product block |

What it does: the plan a Subscribe button points at, with its product, so the subscribe
page can render before any verification.

**Response**: `200 {"plan_id": 9, "product": { …ProductSummary, including all its plans and spots_left… }}`

**Errors**: `404` unless the storefront is published, the plan is in it, and the product is
active and a subscription.

---

## Check out the cart

| | |
|---|---|
| **URL** | `POST /storefronts/{slug}/checkout/session/` |
| **Auth** | Checkout token |
| **Headers** | `X-Buyer-Session` (required), `X-Public-Cart-ID` and/or `Authorization` (to find the cart) |
| **View** | `billing/views/checkout.py` `CreateCheckoutSessionAPIView` |
| **Called from** | `lib/api/checkout/startCheckout.ts` `startCartCheckout` ← `app/(storefront)/_components/checkout/checkoutPanel.tsx` ("Continue to payment" on the cart page). On success the action `redirect()`s to `url`. On 401 it clears the buyer cookie and asks for a new code. |

What it does: the last call before Stripe for a cart purchase.

1. Runs the [buyer checks](#buyer-checks).
2. Finds the cart (`find_cart`, which may claim or merge) and checks every line has a
   Stripe price. The cart row stays locked until the response, so a double click waits
   and then resumes the session the first click made.
3. Creates the Stripe Customer for this buyer if needed (`cus_` is created lazily, here).
4. If the cart already has a session (`Cart.stripe_checkout_session_id`), retrieves it
   from Stripe (`billing/stripe_checkout.py` `cart_session`):

   | Stored session | Result |
   |---|---|
   | open, same buyer (`cus_`) and same contents | **resumed**: its `url` is returned, nothing new is created |
   | open, but another buyer ("Not you?") or the cart changed | **expired** at Stripe, then a new one is created. A cart never has two payable sessions. |
   | expired, or unknown to Stripe | a new one is created |
   | complete, and the webhook has recorded its Payment | a new one is created |
   | complete, but no Payment yet | **409**: the buyer just paid and the cart is about to empty |

   "Same contents" compares a fingerprint of plan, Stripe price and quantity per line,
   stored in the session's `metadata.cart_fingerprint`. So a price edit also counts as
   changed.
5. Otherwise creates a `mode: "payment"` Checkout Session on the seller's account, with
   `receipt_email` set so Stripe emails the buyer a receipt (live mode only). No
   idempotency key of ours; the SDK adds its own for network retries.
6. Stores the session id on the cart.

`success_url` is `{FRONTEND_URL}/{slug}/checkout/success?session_id={CHECKOUT_SESSION_ID}`
and `cancel_url` is `{FRONTEND_URL}/{slug}/cart`. The webhook later records the payment
and empties the cart.

**Request**: no body.

**Response**: `200 {"url": "https://checkout.stripe.com/c/pay/cs_…", "session_id": "cs_…"}`

**Errors**: the [buyer checks](#buyer-checks), plus:

| Status | Body | When |
|---|---|---|
| 404 | `{"cart": "No cart to check out."}` | no cart here for this browser |
| 400 | `{"cart": "Your cart is empty."}` | |
| 409 | `{"cart": "Some items are not available for purchase right now."}` | a plan has no Stripe price (never synced) |
| 409 | `{"cart": "Your payment for this cart is still being processed."}` | the cart's session was paid and the webhook hasn't recorded it yet, usually for a few seconds. For a delayed payment method, until it settles or fails. |
| 502 | `{"detail": "Could not start checkout, try again."}` | Stripe error, including the buyer paying a stale session in another tab at the moment it was being expired. A retry then gets the 409 above. |

**Example**

```http
POST /storefronts/coffee-co/checkout/session/
X-Buyer-Session: eyJjdXN0b21lcl9pZCI6MTJ9…
X-Public-Cart-ID: 3q2-7wQkVYp1n0aZ9q2l0Xh7cS3B8mFqK1uY4tR6eWw
```

```json
200 {"url": "https://checkout.stripe.com/c/pay/cs_test_a1…", "session_id": "cs_test_a1…"}
```

---

## Subscribe to a plan

| | |
|---|---|
| **URL** | `POST /storefronts/{slug}/checkout/subscription/` |
| **Auth** | Checkout token |
| **Headers** | `X-Buyer-Session` |
| **View** | `billing/views/checkout.py` `CreateSubscriptionCheckoutSessionAPIView` |
| **Called from** | `lib/api/checkout/startCheckout.ts` `startSubscriptionCheckout` ← `checkoutPanel.tsx` on `/{slug}/subscribe/{planId}`. Same redirect and 401 handling as the cart. |

What it does: buys one subscription plan directly. It never uses the cart.

1. Runs the [buyer checks](#buyer-checks), then validates the plan.
2. Refuses if the buyer already has a live subscription to this product.
3. **Holds a capacity seat** (`billing/capacity.py`) for 30 minutes. A retry by the same
   buyer reuses their hold.
4. Creates the Stripe Customer if needed, then a `mode: "subscription"` Checkout Session.
   The session expires when the hold does, and carries `trial_period_days` if the plan has
   one. While the session is open, a retry gets the same session back.

`cancel_url` is `{FRONTEND_URL}/{slug}/subscribe/{plan_id}`. The webhook writes the
Subscription and releases the hold in the same transaction; an expired session releases it
too.

**Request**: `{"plan_id": 9}`

**Response**: `200 {"url": "https://checkout.stripe.com/…", "session_id": "cs_…"}`

**Errors**: the [buyer checks](#buyer-checks), plus:

| Status | Body | When |
|---|---|---|
| 400 | `{"plan_id": "This field is required."}` | |
| 404 | `{"detail": "No Plan matches the given query."}` | the plan isn't in this storefront |
| 400 | `{"plan_id": "This product is not for sale."}` | product inactive |
| 400 | `{"plan_id": "This is a one-time product - add it to the cart instead."}` | |
| 409 | `{"plan_id": "This plan is not available for purchase right now."}` | no Stripe price |
| 409 | `{"plan_id": "You are already subscribed to House Blend."}` | live subscription to this product |
| 400 | `{"plan_id": "No spots left for House Blend."}` | capacity full |
| 502 | `{"detail": "Could not start checkout, try again."}` | Stripe error; the hold is released |

**Example**

```http
POST /storefronts/coffee-co/checkout/subscription/
X-Buyer-Session: eyJjdXN0b21lcl9pZCI6MTJ9…
Content-Type: application/json

{"plan_id": 9}
```

### Buyer checks

Both payment endpoints run these first (`_BuyerCheckoutAPIView._storefront_and_buyer`), in
this order:

| Status | Body | When |
|---|---|---|
| 404 | | unknown or draft storefront |
| 401 | `{"detail": "Verify your email before checking out."}` | missing, expired or other-seller `X-Buyer-Session`, or one that doesn't fit who is signed in (an account's token while signed out or signed in as someone else, or a guest token while signed in) |
| 403 | `{"detail": "You can't purchase from this store."}` | the seller removed or blocked this buyer |
| 403 | `{"detail": "You can't purchase from your own store."}` | the buyer is the storefront owner (by linked account or by email) |
| 409 | `{"detail": "This store cannot accept payments yet."}` | the seller can't sell (onboarding incomplete, or restricted) |

---

## Checkout session status

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/checkout/sessions/{session_id}/` |
| **Auth** | Checkout token. The session must belong to this buyer. |
| **Headers** | `X-Buyer-Session` |
| **View** | `billing/views/checkout.py` `CheckoutSessionStatusAPIView` |
| **Called from** | `lib/api/checkout/getCheckoutSession.ts` ← `/{slug}/checkout/success?session_id=…` (Stripe's `success_url`). `pendingRefresher.tsx` re-renders the page until `fulfilled` is true. |

What it does: reports the session's state, read live from Stripe, and whether the webhook
has written our record of it yet. The buyer usually lands here before the webhook does.

- `fulfilled` for a payment session: a `Payment` exists for this `cs_`.
- `fulfilled` for a subscription session: the `Subscription` exists.

**Response**: `200`

```json
{"mode": "payment", "status": "complete", "payment_status": "paid", "amount_total": 3000, "currency": "usd", "fulfilled": true}
```

**Errors**

| Status | When |
|---|---|
| 404 (no body) | no or expired token, the id doesn't start with `cs_`, Stripe doesn't know it, or it isn't this buyer's. All look the same, so a leaked id reveals nothing. |
| 502 | `{"detail": "Could not check this payment, try again."}` |

---

## My orders (all stores)

| | |
|---|---|
| **URL** | `GET /billing/purchases/orders/` |
| **Auth** | Signed in |
| **Headers** | `Authorization` |
| **View** | `billing/views/purchases.py` `MyPaymentsAPIView` |
| **Called from** | `lib/api/purchases/getPurchases.ts` `getMyPurchases("orders", page, storefront)` ← `app/(main)/_components/myPurchasesView.tsx` (`/purchases/orders`) |

What it does: every payment by every `Customer` that belongs to the caller: rows linked
to their account **plus** rows under their Clerk email (which catches guest purchases made
before they signed up). It spans all sellers. Newest first, paginated.

**Request**

| Query | Notes |
|---|---|
| `storefront` | optional slug. Only payments whose lines are from that store. An unknown slug returns an empty list. |
| `page` | |

**Response**: `200`, paginated [Payment](#payment-a-receipt).

**Errors**: `403` not signed in.

**Example**: `GET /billing/purchases/orders/?storefront=coffee-co`

---

## My subscriptions (all stores)

| | |
|---|---|
| **URL** | `GET /billing/purchases/subscriptions/` |
| **Auth** | Signed in |
| **Headers** | `Authorization` |
| **View** | `billing/views/purchases.py` `MySubscriptionsAPIView` |
| **Called from** | `getMyPurchases("subscriptions", …)` ← `myPurchasesView.tsx` (`/purchases/subscriptions`) |

What it does: the same customer set as above. Live subscriptions come first, then newest
first. Paginated. The optional `?storefront=<slug>` filter works the same way.

**Response**: `200`, paginated [Subscription](#subscription).

---

## Stores I have bought from

| | |
|---|---|
| **URL** | `GET /billing/purchases/storefronts/` |
| **Auth** | Signed in |
| **Headers** | `Authorization` |
| **View** | `billing/views/purchases.py` `MyPurchasedStorefrontsAPIView` |
| **Called from** | `getPurchases.ts` `getMyPurchaseStorefronts` (`[]` on error) ← `myPurchasesView.tsx`, for the store filter chips (`purchaseStorefrontFilter.tsx`) |

What it does: every storefront the caller has an order or a subscription at, sorted by
title. **Unpaginated.** It includes stores that have since gone back to draft.

**Response**: `200 [{"title": "Coffee Co", "slug": "coffee-co", "logo_image": { …Blob… } | null}, …]`

---

## My orders at one store

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/purchases/orders/` |
| **Auth** | Public, but needs a signed-in user **or** a purchases token |
| **Headers** | `Authorization`, or `X-Purchases-Session` |
| **View** | `billing/views/purchases.py` `StorePaymentsAPIView` |
| **Called from** | `getPurchases.ts` `getStorePurchases("orders", …)` ← `app/(storefront)/_components/purchases/storePurchasesView.tsx` (`/{slug}/purchases/orders`) |

What it does: the buyer's payments **at this storefront only**. A seller's other stores
share the same `Customer` row but are filtered out.

- **Signed in:** the caller's customers at this storefront's seller.
- **Guest:** the single customer named by a purchases token. Get one by verifying a code
  with `purpose: "purchases"`. A checkout token is **not** accepted.

**Response**: `200`, paginated [Payment](#payment-a-receipt).

**Errors**

| Status | Body | When |
|---|---|---|
| 401 | `{"detail": "Verify your email to see your purchases."}` | signed out without a valid purchases token. A token for a Customer linked to an account counts as invalid while signed out, so that account's history isn't left readable on a shared browser. The page shows the code form. |
| 404 | | unknown or draft storefront |

---

## My subscriptions at one store

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/purchases/subscriptions/` |
| **Auth / Headers** | as above |
| **View** | `billing/views/purchases.py` `StoreSubscriptionsAPIView` |
| **Called from** | `getStorePurchases("subscriptions", …)` ← `storePurchasesView.tsx` (`/{slug}/purchases/subscriptions`) |

**Response**: `200`, paginated [Subscription](#subscription), this store only.
**Errors**: as above.

---

## Seller: orders

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/dashboard/orders/` |
| **Auth** | Owner |
| **Headers** | `Authorization` |
| **View** | `billing/views/dashboard.py` `StoreOrdersAPIView` |
| **Called from** | `lib/api/dashboard/getDashboard.ts` `getStoreOrders` ← `app/(storefront)/_components/editor/orders/storeOrdersView.tsx` (`/{slug}/orders`) |

What it does: every payment received for this storefront's products, with the buyer.
Newest first, paginated.

**Response**: `200`, paginated [SellerPayment](#seller-variants).

**Errors**: `404` not your storefront.

---

## Seller: subscriptions

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/dashboard/subscriptions/` |
| **Auth** | Owner |
| **View** | `billing/views/dashboard.py` `StoreSubscriptionsAPIView` |
| **Called from** | `getDashboard.ts` `getStoreSubscriptions` ← `storeOrdersView.tsx` |

**Request**

| Query | Notes |
|---|---|
| `status` | `live` (active, trialing, past_due, unpaid) or `ended` (everything else); omit for all |
| `page` | |

**Response**: `200`, paginated [SellerSubscription](#seller-variants).

---

## Seller: customers

| | |
|---|---|
| **URL** | `GET /storefronts/{slug}/dashboard/customers/` |
| **Auth** | Owner |
| **View** | `billing/views/dashboard.py` `StoreCustomersAPIView` |
| **Called from** | `getDashboard.ts` `getStoreCustomers` ← `storeOrdersView.tsx` |

What it does: every buyer with an order or subscription at this storefront, newest first,
with per-store totals. Paginated.

**Response**: `200`, paginated [SellerCustomer](#sellercustomer).

---

## Remove a customer

| | |
|---|---|
| **URL** | `POST /storefronts/{slug}/dashboard/customers/{customer_id}/remove/` |
| **Auth** | Owner, and the customer must be one of the caller's |
| **Headers** | `Authorization` |
| **View** | `billing/views/dashboard.py` `RemoveCustomerAPIView` |
| **Called from** | `lib/api/dashboard/customerActions.ts` `removeCustomer` ← `app/(storefront)/_components/editor/orders/customerActions.tsx` |

What it does: blocks the buyer from checking out at **any** of the seller's storefronts,
then cancels every live subscription they have with the seller on Stripe, immediately and
not at period end. Nothing is deleted. Running it again finishes any cancellations that
failed. This is currently the only way any subscription gets cancelled.

**Request**: no body.

**Response**: `200` [SellerCustomer](#sellercustomer) with `blocked_at` set, or `null` if
the buyer has nothing at this storefront.

**Errors**

| Status | Body | When |
|---|---|---|
| 404 | | not your storefront or customer |
| 502 | `{"detail": "Blocked, but 1 subscription(s) could not be cancelled. Try again."}` | some Stripe cancels failed; the block stands |

---

## Unblock a customer

| | |
|---|---|
| **URL** | `POST /storefronts/{slug}/dashboard/customers/{customer_id}/unblock/` |
| **Auth** | Owner |
| **View** | `billing/views/dashboard.py` `UnblockCustomerAPIView` |
| **Called from** | `customerActions.ts` `unblockCustomer` ← `customerActions.tsx` |

What it does: clears `blocked_at` so the buyer can check out again. Doesn't resubscribe
anyone.

**Response**: `200` [SellerCustomer](#sellercustomer) or `null`. **Errors**: `404`.

---

## Stripe platform webhook

| | |
|---|---|
| **URL** | `POST /webhooks/stripe/platform/` |
| **Auth** | `Stripe-Signature`, checked against `STRIPE_WEBHOOK_SECRET` |
| **View** | `billing/webhooks/views.py` `stripe_platform_webhook` → `billing/webhooks/account_lifecycle.py` |
| **Called from** | Stripe. Configured in the Dashboard as **thin** payloads with scope **Your account**. |

What it does: v2 thin events about sellers' connected accounts. Each event is recorded in
`StripeEvent`, deduplicated on `evt_` id, then handled:

| Event | Effect |
|---|---|
| `v2.core.account[configuration.merchant].capability_status_updated` | re-read the account and save `card_payments_status` |
| `v2.core.account[requirements].updated` | same refresh |
| `v2.core.account_link.returned` | same refresh |
| `v2.core.account.closed` | `card_payments_status = "unsupported"` |
| `v2.core.event_destination.ping` | nothing |

**Response**

| Status | When |
|---|---|
| 200 | handled, a duplicate of an event already handled, an unknown type, or a malformed body (a retry wouldn't help) |
| 400 | `invalid signature` |
| 500 | the handler raised; Stripe retries, and the retry dispatches again |

**Testing locally**: `stripe trigger` has no fixtures for v2 account events, so the only
way to produce them is a real change to a test-mode connected account, such as clicking
through onboarding. Send them to a tunnel pointing at this path, or forward them with the
Stripe CLI's thin-event forwarding (see `stripe listen --help`).

---

## Stripe Connect webhook

| | |
|---|---|
| **URL** | `POST /webhooks/stripe/connect/` |
| **Auth** | `Stripe-Signature`, checked against `STRIPE_CONNECT_WEBHOOK_SECRET` |
| **View** | `billing/webhooks/views.py` `stripe_connect_webhook` → `billing/webhooks/payment_events.py` |
| **Called from** | Stripe. v1 snapshot events from connected accounts. The event list is set in the Dashboard. |

What it does: **the only writer of money rows.** Every lookup is scoped to the event's
account, so one seller can't write against another's customers.

| Event | Effect |
|---|---|
| `checkout.session.completed` | payment mode: `Payment` + one `Order` per line, cart emptied. Subscription mode: sync the `Subscription`, release the seat. Skipped while the payment is still pending. |
| `checkout.session.async_payment_succeeded` | same as completed. Deduplicated on `cs_`. |
| `checkout.session.async_payment_failed` | keeps the cart for a retry and clears its stored session id, so the next checkout starts a new session instead of answering "still being processed" |
| `checkout.session.expired` | release the seat; unlink the session from the cart |
| `invoice.paid` | `Payment` (`in_`, plus `pi_` fetched from Stripe unless the total is $0) + `Order` per line, linked to the `Subscription`. This covers first charges, $0 trial invoices and renewals. Invoices with no subscription are ignored. Then sets `receipt_email` on the charge so Stripe emails a receipt (live mode only; none for $0). |
| `invoice.payment_failed` | re-sync the subscription (→ `past_due` / `unpaid`). No `Payment`. |
| `customer.subscription.created` / `.updated` | fetch the subscription from Stripe, then sync status, period end, trial and `cancel_at_period_end` |
| `customer.subscription.deleted` | mark canceled with `ended_at`. Rows are never deleted. |

**Response**: as for the platform webhook.

**Example**: `stripe listen --forward-connect-to localhost:8000/webhooks/stripe/connect/`
locally. The printed `whsec_` must be the value of `STRIPE_CONNECT_WEBHOOK_SECRET`.
