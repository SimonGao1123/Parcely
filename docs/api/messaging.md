# Messaging API

Emails from a seller to their buyers, and messages between the two. Views are in
`messaging/views.py`.

**Nothing here sends while the request waits**, apart from the test send. Requests and the
Stripe webhook write `Email` rows as `queued`; `manage.py send_emails` sends them
(`messaging/outbox.py`).

## The three tables

| Model | What it is |
|---|---|
| `SavedEmail` | Words and branding the seller can reuse |
| `Campaign` | When a saved email goes out. `plan` set: on the first purchase of that plan. `send_at` set: a mass email, once. Exactly one is set. |
| `Email` | One message to or from one customer, with the text as sent. A direct message has no campaign and no payment. |

**Sending rules**

- A purchase email goes out for a cart payment and for the invoice that starts a
  subscription, including a $0 trial. Not for renewals. Plans sharing one saved email send it
  once per payment.
- A mass email goes to everyone with an order or subscription at the storefront, or for one
  product. Blocked and unsubscribed buyers are left out, and checked again just before sending.
- `Email.status`: `queued`, `sending`, `sent`, `failed`, or `skipped` (unsubscribed or blocked
  after queueing). A connection failure is tried 5 times, waiting 1, 2, 4, then 8 minutes. An
  email left `sending` for 15 minutes becomes `failed`, since it may have gone out. `sent`
  means the mail server took it; bounces aren't tracked.

**Text.** `body` uses the storefront text-block markup (`**bold**`, `*underline*`, `_italic_`,
`- ` and `1. ` lists), plus bare links. `{{first_name}}` and `{{store_name}}` work in anything
a seller sends, `{{product_name}}` in purchase emails only. An unknown one is a 400.

---

## Seller endpoints

Under `/storefronts/{slug}/`. **Auth:** Clerk, and the caller must own the storefront;
otherwise 404.

### Saved emails

`GET`, `POST /emails/saved/` · `GET`, `PATCH`, `DELETE /emails/saved/{id}/`

The list is unpaginated.

```json
{"name": "Welcome", "subject": "Thanks from {{store_name}}", "body": "Hi {{first_name}}",
 "style": {"background_color": "#ffffff", "font_color": "#1c1917",
           "accent_color": "#c2410c", "font_family": "Inter"},
 "logo_image_id": 12}
```

Responses add `id`, `logo_image`, `preview_html` and timestamps. On create, `style` and the
logo default to the storefront's. Colours are `#rgb` or `#rrggbb`. Editing one changes future
sends only. Delete archives it: `204`, or `409` while it is set on a plan or waiting to send.

### Preview and test

`POST /emails/preview/` → `200 {"subject", "html"}` · `POST /emails/test/` → `200 {"sent_to"}`

Both take `subject`, `body`, `style` and `logo_image_id`, and save nothing. The test goes to the
caller's own address straight away; `502` if the mail server can't be reached.

### Purchase and mass emails

`GET`, `POST /emails/campaigns/` · `GET`, `PATCH`, `DELETE /emails/campaigns/{id}/`

`?kind=purchase` lists every purchase email, unpaginated. Without it, mass emails, paginated.

| Field | |
|---|---|
| `saved_email_id` | required on create |
| `plan` | makes it a purchase email. One per plan, and it can't be moved to another. |
| `send_at` or `send_now: true` | makes it a mass email. `send_at` must be in the future. |
| `audience_product` | mass only; null for every buyer |
| `is_active` | false pauses it. Resuming a mass email whose time has passed needs a new time. |

Responses add `started_at`, `sent_count`, `failed_count` and `queued_count`.

| Status | When |
|---|---|
| 400 | both or neither of plan and time, a past time, a plan that already has one, `{{product_name}}` in a mass email, or no `mailing_address` on the storefront |
| 409 | changing or deleting a mass email that has started |

`GET /emails/audience/?product={id}` → `200 {"count": 41}`, who a mass email would reach now.

### Conversations

| Endpoint | |
|---|---|
| `GET /emails/conversations/` | paginated, latest first: `customer`, `last_subject`, `last_direction`, `last_at`, `unread_count` |
| `GET /emails/conversations/{customer_id}/` | `{"customer", "messages"}`, oldest first. Doesn't mark anything read. |
| `POST /emails/conversations/{customer_id}/` | `{"subject", "body", "saved_email_id"?}` → `201`. The saved email lends its design only. |
| `POST /emails/conversations/{customer_id}/read/` | `204` |

---

## Buyer messages

`GET`, `POST /storefronts/{slug}/purchases/messages/`

**Auth:** signed in, or `X-Purchases-Session`. The checkout token is refused. Published
storefronts only.

`GET` → `200 {"messages": [...], "blocked": false}`. `POST {"subject", "body"}` → `201`. A
signed-in user who has never bought here gets a `Customer` on their first message.

| Status | When |
|---|---|
| 401 | not signed in, and no valid purchases token |
| 403 | blocked by the seller, the seller's own store, or the address belongs to another account's customer record |
| 429 | more than 10 messages in an hour |

Each message is emailed to the other side with a link back to the site. Replying to that email
reaches no one.

---

## Links inside emails

**Public.** The signed token is the only credential, and it doesn't expire.

| Endpoint | |
|---|---|
| `GET /messaging/images/{token}/` | redirects to a fresh URL for a logo |
| `GET /messaging/unsubscribe/{token}/` | `{"email", "unsubscribed"}`. Changes nothing, because mail scanners open links. |
| `POST /messaging/unsubscribe/{token}/` | stops mass emails from every storefront this seller owns. Mail apps' one-click button posts here too. |
