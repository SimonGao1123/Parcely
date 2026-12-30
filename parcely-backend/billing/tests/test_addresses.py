"""Shipping addresses from the address book through checkout to the webhooks.

Stripe is replaced by FakeStripe, which keeps sessions in memory and applies the two rules
the checkout code has to work around: only an open session can be expired, and an
idempotency key cannot be reused with different parameters.
"""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import stripe
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.buyer_session import PURCHASES_SCOPE, issue_buyer_token
from accounts.models import AppUser, Customer
from billing import addresses, capacity
from billing.models import Address, Payment, Subscription, SubscriptionCheckout
from billing.webhooks import payment_events
from cart.models import Cart, CartItem
from products.models import Plan, Product
from store.models import StoreFront

ACCOUNT = "acct_1"
HOME = {
    "name": "Ann Buyer", "line1": "1 Main St", "city": "Portland", "state": "OR",
    "postal_code": "97201", "country": "US",
}
WORK = {**HOME, "line1": "2 Office Way"}
TORONTO = {
    "name": "Ann Buyer", "line1": "3 King St", "city": "Toronto", "state": "ON",
    "postal_code": "m5v2t6", "country": "CA",
}


def obj(data):
    return stripe.StripeObject.construct_from(data, "sk_test")


class FakeStripe:
    def __init__(self):
        self.sessions = {}
        self.keys = {}
        self.subscription = None
        self.lines = []
        self.on_create = None
        checkout = SimpleNamespace(sessions=SimpleNamespace(
            create=self._create, retrieve=lambda sid, *a: self.sessions[sid],
            expire=self._expire,
            line_items=SimpleNamespace(list=lambda *a: obj({"data": self.lines})),
        ))
        self.v1 = SimpleNamespace(
            checkout=checkout,
            customers=SimpleNamespace(create=lambda *a: obj({"id": "cus_1"})),
            subscriptions=SimpleNamespace(retrieve=lambda *a: self.subscription),
            invoices=SimpleNamespace(retrieve=lambda *a: obj({"payments": {"data": []}})),
        )

    def _create(self, params, options):
        key = options.get("idempotency_key")
        if key in self.keys:
            saved, session = self.keys[key]
            if saved != params:
                raise stripe.IdempotencyError("key reused with different parameters")
            return session
        sid = f"cs_{len(self.sessions) + 1}"
        session = obj({
            "id": sid, "url": f"https://stripe.test/{sid}", "status": "open",
            "customer": params["customer"], "mode": params["mode"],
            "metadata": params["metadata"], "expires_at": params.get("expires_at"),
            "subscription_data": params.get("subscription_data"),
        })
        self.sessions[sid] = session
        if key:
            self.keys[key] = (params, session)
        if self.on_create:
            hook, self.on_create = self.on_create, None
            hook()
        return session

    def _expire(self, sid, *args):
        if self.sessions[sid].status != "open":
            raise stripe.InvalidRequestError("not open", None)
        self.sessions[sid]["status"] = "expired"

    def open_ids(self):
        return [sid for sid, s in self.sessions.items() if s.status == "open"]


class AddressTestCase(TestCase):
    def setUp(self):
        self.stripe = FakeStripe()
        for module in ("stripe_checkout", "webhooks.payment_events", "views.checkout"):
            patcher = patch(f"billing.{module}._client", self.stripe)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.seller = AppUser.objects.create(
            email="seller@x.com", clerk_id="c1", username="seller", first_name="S",
            last_name="S", stripe_account_id=ACCOUNT, card_payments_status="active",
        )
        self.store = StoreFront.objects.create(
            owner=self.seller, title="Shop", is_draft=False, shipping_countries=["us"]
        )
        self.customer = self.make_customer("ann@x.com", "cus_ann")
        self.other = self.make_customer("bob@x.com", "cus_bob")

        mug = Product.objects.create(
            storefront=self.store, name="Mug", description="m", is_subscription=False
        )
        self.mug = Plan.objects.create(product=mug, price_cents=500, stripe_price_id="price_mug")
        box = Product.objects.create(
            storefront=self.store, name="Box", description="b", max_capacity=5
        )
        self.box = Plan.objects.create(
            product=box, price_cents=900, billing_interval="month",
            billing_interval_count=1, stripe_price_id="price_box",
        )
        self.cart = Cart.objects.create(storefront=self.store, public_session_id="tok")
        CartItem.objects.create(cart=self.cart, plan=self.mug)
        self.client = APIClient()

    def make_customer(self, email, cus):
        return Customer.objects.create(
            seller=self.seller, email=email, email_verified_at=timezone.now(),
            stripe_customer_id=cus,
        )

    def call(self, method, path, data=None, customer=None, scope="checkout"):
        customer = customer or self.customer
        header = "X-Purchases-Session" if scope == PURCHASES_SCOPE else "X-Buyer-Session"
        return getattr(self.client, method)(
            f"/storefronts/{self.store.slug}/{path}", data, format="json",
            headers={header: issue_buyer_token(customer, scope), "X-Public-Cart-ID": "tok"},
        )

    def address(self, fields=HOME, customer=None, **kwargs):
        return addresses.create_address(customer or self.customer, fields, **kwargs)

    # Stripe events

    def stripe_sub(self, address=None, item="si_1", status="active"):
        metadata = {"customer_id": str(self.customer.pk)}
        if address:
            metadata["shipping_address_id"] = str(address.pk)
        return obj({
            "id": "sub_1", "customer": "cus_ann", "status": status, "metadata": metadata,
            "cancel_at_period_end": False, "trial_end": None, "ended_at": None,
            "canceled_at": None,
            "items": {"data": [{
                "id": item, "current_period_end": 1900000000,
                "price": {"id": "price_box", "unit_amount": 900, "currency": "usd",
                          "metadata": {}},
            }]},
        })

    def send(self, handler, data):
        handler(data, SimpleNamespace(stripe_account_id=ACCOUNT))

    def subscribe(self, address):
        self.stripe.subscription = self.stripe_sub(address)
        self.send(payment_events._handle_subscription_event, self.stripe.subscription)
        return Subscription.objects.get()

    def invoice_paid(self, invoice_id):
        self.send(payment_events.handle_invoice_paid, obj({
            "id": invoice_id, "customer": "cus_ann", "amount_paid": 900, "currency": "usd",
            "parent": {"subscription_details": {"subscription": "sub_1", "metadata": {}}},
            "lines": {"data": [{
                "quantity": 1, "amount": 900, "description": "Box",
                "parent": {"subscription_item_details": {"subscription_item": "si_1"}},
                "pricing": {"price_details": {"price": "price_box"}},
            }]},
        }))
        return Payment.objects.get(stripe_invoice_id=invoice_id)


class AddressBookTests(AddressTestCase):
    def test_one_default_through_create_edit_and_remove(self):
        def default():
            return Address.objects.get(customer=self.customer, is_default=True)

        home = self.address()
        self.assertEqual(default(), home)  # the first, without being asked
        work = self.address(WORK)
        self.assertEqual(default(), home)
        addresses.set_default(self.customer, work.pk)
        self.assertEqual(default(), work)
        edited = addresses.replace_address(self.customer, work.pk, {**WORK, "line2": "Fl 3"})
        self.assertEqual(default(), edited)
        addresses.archive_address(self.customer, edited.pk)
        self.assertEqual(default(), home)

    def test_edit_keeps_the_old_row_for_old_payments(self):
        home = self.address()
        payment = Payment.objects.create(
            customer=self.customer, amount_cents=1, currency="usd",
            stripe_invoice_id="in_0", shipping_address=home,
        )
        response = self.call("patch", f"addresses/{home.pk}/", WORK)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.data["id"], home.pk)
        payment.refresh_from_db()
        self.assertEqual(payment.shipping_address.line1, HOME["line1"])
        self.assertIsNotNone(payment.shipping_address.archived_at)
        self.assertEqual([a["line1"] for a in self.call("get", "addresses/").data],
                         [WORK["line1"]])

    def test_saved_address_and_payment_address_are_fixed(self):
        home = self.address()
        home.line1 = "Elsewhere"
        with self.assertRaises(ValidationError):
            home.save()
        for before in (self.address(WORK), None):
            payment = Payment.objects.create(
                customer=self.customer, amount_cents=1, currency="usd",
                stripe_invoice_id=f"in_{before and before.pk}", shipping_address=before,
            )
            payment.shipping_address = self.address()
            with self.assertRaises(ValidationError):
                payment.save()

    def test_formats(self):
        self.assertEqual(self.address(TORONTO).postal_code, "M5V 2T6")
        self.address({"name": "A", "line1": "1 Orchard Rd", "country": "SG"})
        for bad in ({"postal_code": "9720"}, {"state": "ZZ"}, {"city": " "}, {"country": "QQ"}):
            response = self.call("post", "addresses/", {**HOME, **bad})
            self.assertEqual(response.status_code, 400, bad)
            self.assertEqual(list(response.data), list(bad))

    def test_cannot_touch_another_customers(self):
        theirs = self.address(customer=self.other)
        self.assertEqual(self.call("get", "addresses/").data, [])
        for method, path in (("patch", ""), ("delete", ""), ("post", "default/")):
            response = self.call(method, f"addresses/{theirs.pk}/{path}", WORK)
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get(f"/storefronts/{self.store.slug}/addresses/").status_code, 401)

    def test_storefront_countries(self):
        self.assertEqual(self.store.shipping_countries, ["US"])
        self.store.shipping_countries = ["US", "QQ"]
        with self.assertRaises(ValidationError):
            self.store.save()


class CheckoutTests(AddressTestCase):
    def test_refuses_an_address_that_cannot_be_used(self):
        self.store.shipping_countries = ["US"]
        archived = self.address()
        addresses.archive_address(self.customer, archived.pk)
        unusable = [
            None, "abc", True, archived.pk, self.address(TORONTO).pk,
            self.address(customer=self.other).pk,
        ]
        for path, body in (("session", {}), ("subscription", {"plan_id": self.box.pk})):
            for address_id in unusable:
                response = self.call(
                    "post", f"checkout/{path}/", {**body, "address_id": address_id}
                )
                self.assertEqual(response.status_code, 400, (path, address_id))
        self.assertEqual(self.stripe.sessions, {})
        self.assertFalse(SubscriptionCheckout.objects.exists())

    def test_store_that_does_not_ship_asks_for_nothing(self):
        StoreFront.objects.update(shipping_countries=[])
        for path, body in (("session", {}), ("subscription", {"plan_id": self.box.pk})):
            response = self.call("post", f"checkout/{path}/", body)
            self.assertEqual(response.status_code, 200)
            session = self.stripe.sessions[response.data["session_id"]]
            self.assertNotIn("shipping_address_id", session.metadata)

    def test_cart_session_follows_the_address(self):
        home, work = self.address(), self.address(WORK)

        def checkout(address):
            return self.call(
                "post", "checkout/session/", {"address_id": address.pk}
            ).data["session_id"]

        first = checkout(home)
        self.assertEqual(checkout(home), first)
        second = checkout(work)
        self.assertEqual(self.stripe.open_ids(), [second])
        self.assertEqual(
            self.stripe.sessions[second].metadata.shipping_address_id, str(work.pk)
        )

    def subscription_checkout(self, address):
        return self.call("post", "checkout/subscription/",
                         {"plan_id": self.box.pk, "address_id": address.pk})

    def test_subscription_session_follows_the_address(self):
        home, work = self.address(), self.address(WORK)
        first = self.subscription_checkout(home).data["session_id"]
        self.assertEqual(self.subscription_checkout(home).data["session_id"], first)

        # Ten minutes in, so resuming the old deadline would be under Stripe's minimum.
        old_deadline = timezone.now() + timedelta(minutes=20)
        SubscriptionCheckout.objects.update(expires_at=old_deadline)
        second = self.subscription_checkout(work).data["session_id"]

        self.assertEqual(self.stripe.open_ids(), [second])
        session = self.stripe.sessions[second]
        self.assertEqual(
            session.subscription_data.metadata.shipping_address_id, str(work.pk)
        )
        reservation = SubscriptionCheckout.objects.get()
        self.assertGreater(reservation.expires_at, old_deadline)
        self.assertEqual(reservation.shipping_address, work)

        # The first session's expired event lands late and must not free the new hold.
        self.send(payment_events.handle_checkout_session_expired, self.stripe.sessions[first])
        self.assertTrue(SubscriptionCheckout.objects.exists())

    def test_subscription_address_change_after_paying_is_refused(self):
        home, work = self.address(), self.address(WORK)
        first = self.subscription_checkout(home).data["session_id"]
        self.stripe.sessions[first]["status"] = "complete"
        self.assertEqual(self.subscription_checkout(work).status_code, 409)
        self.assertEqual(len(self.stripe.sessions), 1)

    def test_simultaneous_checkouts_leave_one_payable_session(self):
        home, work = self.address(), self.address(WORK)
        responses = []
        # The second request runs while the first is still waiting on Stripe.
        self.stripe.on_create = lambda: responses.append(self.subscription_checkout(work))
        self.assertEqual(self.subscription_checkout(home).status_code, 409)
        self.assertEqual(responses[0].status_code, 200)
        self.assertEqual(self.stripe.open_ids(), [responses[0].data["session_id"]])

    def failing_create(self, error):
        return patch.object(
            self.stripe.v1.checkout.sessions, "create", side_effect=error
        )

    def test_failed_resume_keeps_the_open_session_on_record(self):
        home = self.address()
        first = self.subscription_checkout(home).data["session_id"]
        with self.failing_create(stripe.APIConnectionError("down")):
            self.assertEqual(self.subscription_checkout(home).status_code, 502)
        self.assertEqual(self.subscription_checkout(home).data["session_id"], first)
        self.assertEqual(self.stripe.open_ids(), [first])

    def test_price_edit_replaces_the_open_session(self):
        home = self.address()
        self.subscription_checkout(home)
        Plan.objects.filter(pk=self.box.pk).update(stripe_price_id="price_new")
        self.assertEqual(self.subscription_checkout(home).status_code, 502)
        self.assertEqual(self.stripe.open_ids(), [])
        second = self.subscription_checkout(home).data["session_id"]
        self.assertEqual(self.stripe.open_ids(), [second])

    def test_failed_first_attempt_frees_the_slot(self):
        with self.failing_create(stripe.APIConnectionError("down")):
            self.assertEqual(self.subscription_checkout(self.address()).status_code, 502)
        self.assertFalse(SubscriptionCheckout.objects.exists())

    def test_double_submit_does_not_undo_the_first(self):
        home = self.address()
        responses = []

        def second_click():
            busy = stripe.InvalidRequestError("in use", None, http_status=409)
            with self.failing_create(busy):
                responses.append(self.subscription_checkout(home))

        self.stripe.on_create = second_click
        first = self.subscription_checkout(home)
        self.assertEqual((first.status_code, responses[0].status_code), (200, 409))
        self.assertEqual(self.stripe.open_ids(), [first.data["session_id"]])

    def test_claim_refuses_to_forget_an_unretired_session(self):
        home, work = self.address(), self.address(WORK)
        self.subscription_checkout(home)
        with self.assertRaises(capacity.ReservationChanged):
            capacity.claim(self.customer, self.box, work)


class FulfilmentTests(AddressTestCase):
    def pay_cart(self, address_id, session_id="cs_9"):
        self.stripe.lines = [{
            "quantity": 1, "description": "Mug",
            "price": {"id": "price_mug", "unit_amount": 500, "metadata": {}},
        }]
        self.send(payment_events.handle_checkout_session_completed, obj({
            "id": session_id, "mode": "payment", "payment_status": "paid",
            "customer": "cus_ann", "amount_total": 500, "currency": "usd",
            "payment_intent": None,
            "metadata": {"customer_id": str(self.customer.pk),
                         "shipping_address_id": address_id},
        }))
        return Payment.objects.get(stripe_checkout_session_id=session_id)

    def test_cart_payment_keeps_the_address_even_if_edited_mid_payment(self):
        home = self.address()
        addresses.replace_address(self.customer, home.pk, WORK)
        self.assertEqual(self.pay_cart(str(home.pk)).shipping_address, home)

    def test_bad_metadata_never_blocks_fulfilment(self):
        theirs = self.address(customer=self.other)
        for n, bad in enumerate((str(theirs.pk), "abc", "999999")):
            self.assertIsNone(self.pay_cart(bad, f"cs_bad{n}").shipping_address)

    def test_address_change_applies_from_the_next_payment(self):
        home, work = self.address(), self.address(WORK)
        subscription = self.subscribe(home)
        self.assertEqual(subscription.shipping_address, home)
        january = self.invoice_paid("in_jan")

        path = f"purchases/subscriptions/{subscription.pk}/address/"
        response = self.call("patch", path, {"address_id": work.pk}, scope=PURCHASES_SCOPE)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["shipping_address"]["id"], work.pk)

        # Stripe's copy still names the first address.
        self.send(payment_events._handle_subscription_event, self.stripe.subscription)
        subscription.refresh_from_db()
        self.assertEqual(subscription.shipping_address, work)

        self.assertEqual(self.invoice_paid("in_feb").shipping_address, work)
        january.refresh_from_db()
        self.assertEqual(january.shipping_address, home)

        # A plan swap makes a new row, which keeps the buyer's choice.
        self.stripe.subscription = self.stripe_sub(home, item="si_2")
        self.send(payment_events._handle_subscription_event, self.stripe.subscription)
        swapped = Subscription.objects.get(stripe_subscription_item_id="si_2")
        self.assertEqual(swapped.shipping_address, work)

    def test_who_may_change_a_subscription_address(self):
        subscription = self.subscribe(self.address())
        work = self.address(WORK)
        path = f"purchases/subscriptions/{subscription.pk}/address/"
        body = {"address_id": work.pk}
        self.assertEqual(self.call("patch", path, body).status_code, 401)
        self.assertEqual(
            self.call("patch", path, body, self.other, PURCHASES_SCOPE).status_code, 404
        )
        toronto = {"address_id": self.address(TORONTO).pk}
        self.assertEqual(
            self.call("patch", path, toronto, scope=PURCHASES_SCOPE).status_code, 400
        )
        Subscription.objects.update(status="canceled")
        self.assertEqual(
            self.call("patch", path, body, scope=PURCHASES_SCOPE).status_code, 409
        )

    def test_subscription_from_before_the_store_shipped(self):
        subscription = self.subscribe(None)
        self.assertIsNone(self.invoice_paid("in_1").shipping_address)
        home = self.address()
        self.call("patch", f"purchases/subscriptions/{subscription.pk}/address/",
                  {"address_id": home.pk}, scope=PURCHASES_SCOPE)
        self.assertEqual(self.invoice_paid("in_2").shipping_address, home)

    def test_dropping_a_country_leaves_subscriptions_shipping_there(self):
        home = self.address()
        subscription = self.subscribe(home)
        StoreFront.objects.update(shipping_countries=["CA"])
        self.assertEqual(self.invoice_paid("in_1").shipping_address, home)

        # What both pages compare to warn about it.
        self.client.force_authenticate(self.seller)
        seller = self.client.get(f"/storefronts/{self.store.slug}/dashboard/subscriptions/")
        self.client.force_authenticate(None)
        buyer = self.call("get", "purchases/subscriptions/", scope=PURCHASES_SCOPE)
        for response in (seller, buyer):
            row = response.data["results"][0]
            self.assertEqual(row["storefront"]["shipping_countries"], ["CA"])
            self.assertEqual(row["shipping_address"]["country"], "US")

        path = f"purchases/subscriptions/{subscription.pk}/address/"
        toronto = self.address(TORONTO)
        self.assertEqual(self.call("patch", path, {"address_id": home.pk},
                                   scope=PURCHASES_SCOPE).status_code, 400)
        self.assertEqual(self.call("patch", path, {"address_id": toronto.pk},
                                   scope=PURCHASES_SCOPE).status_code, 200)

    def test_buyer_and_seller_see_the_address(self):
        home = self.address()
        self.pay_cart(str(home.pk))
        response = self.call("get", "purchases/orders/", scope=PURCHASES_SCOPE)
        self.assertEqual(response.data["results"][0]["shipping_address"]["id"], home.pk)

        self.client.force_authenticate(self.seller)
        response = self.client.get(f"/storefronts/{self.store.slug}/dashboard/orders/")
        self.assertEqual(response.data["results"][0]["shipping_address"]["id"], home.pk)

    def test_invoice_after_a_plan_swap_ships_to_the_live_row(self):
        home, work = self.address(), self.address(WORK)
        self.subscribe(home)
        self.stripe.subscription = self.stripe_sub(home, item="si_2")
        self.send(payment_events._handle_subscription_event, self.stripe.subscription)
        Subscription.objects.filter(stripe_subscription_item_id="si_2").update(
            shipping_address=work
        )
        # Its line is a proration for si_1, the row the swap retired.
        self.assertEqual(self.invoice_paid("in_1").shipping_address, work)


class SignedInBuyerTests(AddressTestCase):
    def setUp(self):
        super().setUp()
        self.ann = self.user("ann")
        self.customer.user = self.ann
        self.customer.save()
        self.subscription = self.subscribe(self.address())

    def user(self, name):
        return AppUser.objects.create(
            email=f"{name}@x.com", clerk_id=name, username=name, first_name=name, last_name="B"
        )

    def change_address(self, user, address):
        self.client.force_authenticate(user)
        base = f"/storefronts/{self.store.slug}"
        return (
            self.client.get(f"{base}/addresses/"),
            self.client.patch(
                f"{base}/purchases/subscriptions/{self.subscription.pk}/address/",
                {"address_id": address.pk}, format="json",
            ),
        )

    def test_account_needs_no_token(self):
        work = self.address(WORK)
        book, changed = self.change_address(self.ann, work)
        self.assertEqual(len(book.data), 2)
        self.assertEqual(changed.data["shipping_address"]["id"], work.pk)

    def test_someone_who_takes_over_an_old_email_gets_nothing(self):
        AppUser.objects.filter(pk=self.ann.pk).update(email="ann-new@x.com")
        newcomer = AppUser.objects.create(
            email="ann@x.com", clerk_id="n", username="n", first_name="N", last_name="N"
        )
        book, changed = self.change_address(newcomer, self.address(WORK))
        self.assertEqual((book.status_code, changed.status_code), (401, 404))
