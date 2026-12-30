"""Cancelling, resuming and removing: who may do it, and that nothing payable is left over."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import stripe
from django.utils import timezone

from accounts.buyer_session import PURCHASES_SCOPE
from accounts.models import AppUser, Customer
from billing.models import Subscription
from billing.tests.test_addresses import ACCOUNT, AddressTestCase, obj
from billing.webhooks import payment_events
from products.models import Plan, Product


class LifecycleTestCase(AddressTestCase):
    def setUp(self):
        super().setUp()
        patcher = patch("billing.subscription_actions._client", self.stripe)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.down = set()  # ids Stripe fails on
        self.subs = {}
        self.stripe.v1.subscriptions = SimpleNamespace(
            retrieve=lambda sid, *a: self.subs[sid], update=self._update, cancel=self._cancel,
        )
        sessions = self.stripe.v1.checkout.sessions
        sessions.list = lambda params, options: SimpleNamespace(
            auto_paging_iter=lambda: iter([
                s for s in self.stripe.sessions.values()
                if s.status == params["status"] and s.customer == params["customer"]
            ])
        )
        expire = sessions.expire
        sessions.expire = lambda sid, *a: self._check(sid) or expire(sid, *a)

        self.home = self.address()
        self.sub = self.make_sub("sub_1", "si_1")

    def _check(self, stripe_id):
        if stripe_id in self.down:
            raise stripe.APIConnectionError("down")

    def _update(self, sid, params, options):
        self._check(sid)
        if self.subs[sid].status == "canceled":
            raise stripe.InvalidRequestError("ended", None)
        self.subs[sid]["cancel_at_period_end"] = params["cancel_at_period_end"]
        return self.subs[sid]

    def _cancel(self, sid, params, options):
        self._check(sid)
        if self.subs[sid].status == "canceled":
            raise stripe.InvalidRequestError("ended", None)
        self.subs[sid]["status"] = "canceled"
        self.subs[sid]["ended_at"] = int(timezone.now().timestamp())
        return self.subs[sid]

    def make_sub(self, sub_id, item, status="active", price="price_box"):
        data = self.stripe_sub(self.home, item=item, status=status)
        data["id"] = sub_id
        data["items"].data[0].price["id"] = price
        self.subs[sub_id] = data
        self.send(payment_events._handle_subscription_event, data)
        return Subscription.objects.get(stripe_subscription_item_id=item)

    def second_product(self):
        product = Product.objects.create(storefront=self.store, name="Tea", description="t")
        return Plan.objects.create(
            product=product, price_cents=700, billing_interval="month",
            billing_interval_count=1, stripe_price_id="price_tea",
        )

    def act(self, action, sub=None, **kwargs):
        kwargs.setdefault("scope", PURCHASES_SCOPE)
        sub = sub or self.sub
        return self.call("post", f"purchases/subscriptions/{sub.pk}/{action}/", **kwargs)

    def as_seller(self, path):
        self.client.force_authenticate(self.seller)
        response = self.client.post(f"/storefronts/{self.store.slug}/dashboard/{path}")
        self.client.force_authenticate(None)
        return response

    def remove(self):
        return self.as_seller(f"customers/{self.customer.pk}/remove/")

    def subscribe_again(self, plan=None):
        return self.call("post", "checkout/subscription/",
                         {"plan_id": (plan or self.box).pk, "address_id": self.home.pk})


class BuyerTests(LifecycleTestCase):
    def test_cancel_then_resume_is_the_same_subscription(self):
        for status in ("active", "trialing"):
            self.subs["sub_1"]["status"] = status
            response = self.act("cancel")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["status"], status)
            self.assertTrue(response.data["cancel_at_period_end"])
            self.assertFalse(self.act("resume").data["cancel_at_period_end"])
        self.assertEqual(Subscription.objects.get().pk, self.sub.pk)

    def test_overdue_ends_now(self):
        # Stripe knows it is overdue before our row does.
        self.subs["sub_1"]["status"] = "past_due"
        self.assertEqual(self.act("cancel").data["status"], "canceled")
        self.assertEqual(self.act("resume").status_code, 409)

    def test_already_ended_at_stripe_is_copied(self):
        self._cancel("sub_1", {}, {})
        self.assertEqual(self.act("cancel").status_code, 409)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.status, "canceled")
        self.assertIsNotNone(self.sub.ended_at)

    def test_stripe_down_changes_nothing(self):
        self.down.add("sub_1")
        self.assertEqual(self.act("cancel").status_code, 502)
        self.sub.refresh_from_db()
        self.assertFalse(self.sub.cancel_at_period_end)

    def test_who_may(self):
        self.assertEqual(self.act("cancel", scope="checkout").status_code, 401)
        self.assertEqual(self.act("cancel", customer=self.other).status_code, 404)
        path = f"/billing/purchases/subscriptions/{self.sub.pk}/cancel/"
        self.assertIn(self.client.post(path).status_code, (401, 403))
        self.assertFalse(self.subs["sub_1"].cancel_at_period_end)

    def test_signed_in_can_cancel_after_the_store_goes_back_to_draft(self):
        user = AppUser.objects.create(
            email="ann@x.com", clerk_id="c2", username="ann", first_name="A", last_name="B",
        )
        self.store.is_draft = True
        self.store.save()
        self.client.force_authenticate(user)
        path = f"/billing/purchases/subscriptions/{self.sub.pk}/cancel/"
        self.assertTrue(self.client.post(path).data["cancel_at_period_end"])

    def test_blocked_buyer_can_cancel_but_not_resume(self):
        Customer.objects.filter(pk=self.customer.pk).update(blocked_at=timezone.now())
        self.assertEqual(self.act("cancel").status_code, 200)
        self.assertEqual(self.act("resume").status_code, 403)
        self.assertTrue(self.subs["sub_1"].cancel_at_period_end)

    def test_checkout_sends_a_cancelled_but_running_buyer_to_resume(self):
        self.assertNotIn("code", self.subscribe_again().data)
        self.act("cancel")
        response = self.subscribe_again()
        self.assertEqual((response.status_code, response.data["code"]), (409, "resume"))
        self.assertTrue(self.subs["sub_1"].cancel_at_period_end)
        self.assertEqual(self.stripe.open_ids(), [])

    def test_buying_again_after_it_ends_is_a_new_row_without_a_second_trial(self):
        Plan.objects.filter(pk=self.box.pk).update(trial_period_days=7)
        self._cancel("sub_1", {}, {})
        self.subs["sub_1"]["trial_end"] = int((timezone.now() - timedelta(days=1)).timestamp())
        self.send(payment_events._handle_subscription_event, self.subs["sub_1"])

        session = self.stripe.sessions[self.subscribe_again().data["session_id"]]
        self.assertFalse(hasattr(session.subscription_data, "trial_period_days"))
        new = self.make_sub("sub_2", "si_2")
        self.sub.refresh_from_db()
        self.assertNotEqual(new.pk, self.sub.pk)
        self.assertEqual((self.sub.status, new.status), ("canceled", "active"))


class SellerTests(LifecycleTestCase):
    def test_cancelling_one_leaves_the_rest_alone(self):
        tea = self.second_product()
        other = self.make_sub("sub_tea", "si_tea", price="price_tea")
        response = self.as_seller(f"subscriptions/{self.sub.pk}/cancel/")
        self.assertTrue(response.data["cancel_at_period_end"])
        self.assertEqual(response.data["customer"]["email"], "ann@x.com")
        other.refresh_from_db()
        self.assertFalse(other.cancel_at_period_end)
        self.customer.refresh_from_db()
        self.assertIsNone(self.customer.blocked_at)
        # Not blocked: they can still buy, and undo this one.
        self._cancel("sub_tea", {}, {})
        self.send(payment_events._handle_subscription_event, self.subs["sub_tea"])
        self.assertEqual(self.subscribe_again(tea).status_code, 200)
        self.assertEqual(self.act("resume").status_code, 200)

    def test_another_sellers_subscription_is_404(self):
        stranger = AppUser.objects.create(
            email="s2@x.com", clerk_id="c9", username="s2", first_name="S", last_name="T",
        )
        self.client.force_authenticate(stranger)
        path = f"/storefronts/{self.store.slug}/dashboard/subscriptions/{self.sub.pk}/cancel/"
        self.assertEqual(self.client.post(path).status_code, 404)
        self.assertFalse(self.subs["sub_1"].cancel_at_period_end)


class RemoveTests(LifecycleTestCase):
    def open_both_checkouts(self):
        self.call("post", "checkout/session/", {"address_id": self.home.pk})
        self.subscribe_again(self.second_product())
        self.assertEqual(len(self.stripe.open_ids()), 2)

    def test_closes_checkouts_and_every_unfinished_subscription(self):
        self.open_both_checkouts()
        Subscription.objects.filter(pk=self.sub.pk).update(status="paused")
        self.assertEqual(self.remove().status_code, 200)
        self.assertEqual(self.stripe.open_ids(), [])
        self.assertEqual(self.subs["sub_1"].status, "canceled")
        self.assertEqual(
            self.call("post", "checkout/session/", {"address_id": self.home.pk}).status_code, 403
        )

    def test_a_partial_failure_can_be_finished(self):
        self.open_both_checkouts()
        stuck = self.stripe.open_ids()[0]
        self.down.add(stuck)
        self.assertEqual(self.remove().status_code, 502)
        # The failure did not stop the rest.
        self.assertEqual(self.stripe.open_ids(), [stuck])
        self.assertEqual(self.subs["sub_1"].status, "canceled")
        self.down.clear()
        self.assertEqual(self.remove().status_code, 200)
        self.assertEqual(self.stripe.open_ids(), [])

    def test_block_landing_while_a_session_is_created(self):
        def block():
            Customer.objects.filter(pk=self.customer.pk).update(blocked_at=timezone.now())

        tea = self.second_product()
        for start in (
            lambda: self.call("post", "checkout/session/", {"address_id": self.home.pk}),
            lambda: self.subscribe_again(tea),
        ):
            Customer.objects.filter(pk=self.customer.pk).update(blocked_at=None)
            self.stripe.on_create = block
            self.assertEqual(start().status_code, 403)
            self.assertEqual(self.stripe.open_ids(), [])

    def test_paid_just_before_the_session_could_be_closed(self):
        Customer.objects.filter(pk=self.customer.pk).update(blocked_at=timezone.now())
        self.send(payment_events.handle_checkout_session_completed, obj({
            "id": "cs_late", "mode": "subscription", "payment_status": "paid",
            "customer": "cus_ann", "subscription": "sub_1",
            "metadata": {"customer_id": str(self.customer.pk)},
        }))
        self.sub.refresh_from_db()
        self.assertEqual((self.subs["sub_1"].status, self.sub.status), ("canceled", "canceled"))
