# Parcely

A platform where sellers build their own storefront and sell one-time products and
subscriptions through Stripe Connect. Each seller gets themed pages built with a block
editor, a catalog that syncs to their own Stripe account, and a dashboard of orders,
subscriptions and customers. Buyers don't need an account: they verify their email with a
one-time code to check out and to see what they bought.

## Repository

```
parcely-backend/    Django REST API (uv project, Postgres, Clerk auth, Stripe Connect, S3)
parcely-frontend/   Next.js 16 app (pnpm, Clerk, server components and server actions)
docs/api/           API reference: one file per Django app, kept current with the code
```

## Documentation

| Doc | What it's for |
|---|---|
| [`docs/api/`](docs/api/README.md) | Every endpoint: URL, who calls it, what it does, request, response, errors, example. **Update it in the same commit as any API change.** |
| [`parcely-backend/STRIPE.md`](parcely-backend/STRIPE.md) | Why the Stripe integration is shaped the way it is: the object mapping, checkout, buyer identity, webhooks, constraints, and the open gaps. |
| [`parcely-frontend/AGENTS.md`](parcely-frontend/AGENTS.md) | Notes for coding agents. This Next.js version has breaking changes, so read the bundled docs in `node_modules/next/dist/docs/` before writing code. |

## What's built

- **Accounts:** Clerk sign-in. `AppUser` is synced by webhook and created on the first
  authenticated request as a fallback.
- **Storefronts:** title-derived slug, 5 themes, a storefront style, one currency per
  store, draft/published, logo and banner, an automatic homepage.
- **Pages and editor:** a 12-column grid with desktop, tablet and mobile layouts.
  Text, media, product, gallery, slideshow and link blocks. Each session is saved in one
  transactional batch.
- **Media:** presigned S3 uploads (images and video, 10 MB), checked on confirm.
- **Catalog:** products, each with plans (one-time, or recurring with an optional trial
  and capacity). Each plan is pushed to the seller's Stripe account as its own Product
  and Price.
- **Seller onboarding:** Stripe Connect Accounts v2 with direct charges. A seller can't
  create a storefront until Stripe marks them able to sell.
- **Buying:** a cart for one-time items (guest token or account) and direct subscribe for
  plans. Email OTP leads to a scoped buyer token, then Stripe Checkout, then webhook
  fulfilment, then the success page.
- **Purchases:** buyers see their orders and subscriptions across all stores (signed in,
  with a store filter) or per store (signed in, or a guest with a code). They can cancel a
  subscription and resume it before it ends.
- **Seller dashboard:** orders, subscriptions and customers per storefront. Refund
  an order, see disputes, cancel one subscription, remove a buyer (block plus cancel) or unblock them.
- **Emails:** sellers write branded emails and reuse them: on the first purchase of a plan,
  or as a mass email now or at a set time. Sellers and buyers can also message each other
  through the site. Everything is logged, and a worker does the sending.

The open gaps are listed in `STRIPE.md` §8. The largest: no real
email provider, and automated tests cover only billing, messaging and rate limiting.

## Running locally

**Backend** (Postgres must be running):

```bash
cd parcely-backend
uv sync
uv run python manage.py migrate
uv run python manage.py runserver        # http://localhost:8000
```

Use `uv run` for every Django command; the system `python3` doesn't have Django.
`core/settings.py` loads `parcely-backend/.env` and needs: `SECRET_KEY`, `DB_NAME`,
`DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `CLERK_JWKS_URL`, `CLERK_ISSUER`,
`CLERK_SECRET_KEY`, `CLERK_WEBHOOK_SECRET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`,
`AWS_S3_BUCKET`, `AWS_S3_REGION`, `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`,
`STRIPE_WEBHOOK_SECRET`, `STRIPE_CONNECT_WEBHOOK_SECRET`, `FRONTEND_URL`, and optionally
`DEFAULT_FROM_EMAIL` and `BACKEND_PUBLIC_URL` (default `http://localhost:8000`; in
production it must be public, because logos and unsubscribe buttons in emails point at it).
`INTERNAL_API_SECRET` turns on rate limiting per IP
address. Set the same random value in `parcely-frontend/.env`, which uses it to pass on the
visitor's address. `TRUSTED_PROXY_COUNT` is how many proxies sit in front: default 0 for the
backend, 1 for the frontend. Only Stripe test keys (`sk_test_…`) belong there.

Email isn't sent locally. OTP codes and every other email are written as files to
`parcely-backend/tmp/emails/`.

Everything except OTP codes and test sends waits for the worker, so keep it running in a
second terminal:

```bash
uv run python manage.py send_emails --loop
```

In production, run it that way under a process manager, or without `--loop` from cron every
minute. Running more than one at once is safe.

**Frontend:**

```bash
cd parcely-frontend
pnpm install
pnpm dev                                  # http://localhost:3000
```

`parcely-frontend/.env` needs `NEXT_PUBLIC_BACKEND_API_URL` (e.g.
`http://localhost:8000`) and Clerk's `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and
`CLERK_SECRET_KEY`. For the shipping address form it also needs
`NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY`, the same `pk_test_…` as the backend's
`STRIPE_PUBLISHABLE_KEY`. `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` is optional and turns on
address suggestions.

**Webhooks**, for the full purchase flow: expose port 8000 (a tunnel or the Stripe CLI)
and point Clerk at `/webhooks/clerk/`, and Stripe at `/webhooks/stripe/platform/` and
`/webhooks/stripe/connect/`. See the webhook sections of
[`docs/api/billing.md`](docs/api/billing.md).
