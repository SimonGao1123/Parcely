"""One trial per customer per product, however often they cancel and come back."""

from datetime import timedelta

from django.utils import timezone

from billing.models import Subscription
from billing.tests.test_addresses import AddressTestCase
from products.models import Plan


class TrialTests(AddressTestCase):
    def setUp(self):
        super().setUp()
        Plan.objects.filter(pk=self.box.pk).update(trial_period_days=7)
        self.home = self.address()

    def cancelled(self, trial_end, plan=None, customer=None):
        return Subscription.objects.create(
            customer=customer or self.customer, plan=plan or self.box, status="canceled",
            stripe_subscription_id="sub_old", stripe_subscription_item_id="si_old",
            unit_price_cents=900, stripe_price_id="price_box", currency="usd",
            trial_end=trial_end, ended_at=timezone.now(),
        )

    def offered(self):
        """(what Stripe is told, what the subscribe page is told)"""
        checkout = self.call("post", "checkout/subscription/",
                             {"plan_id": self.box.pk, "address_id": self.home.pk})
        data = self.stripe.sessions[checkout.data["session_id"]].subscription_data
        page = self.call("get", f"checkout/plans/{self.box.pk}/").data["trial"]
        return {k: data[k] for k in ("trial_period_days", "trial_end") if k in data}, page

    def test_first_time(self):
        self.cancelled(timezone.now(), customer=self.other)  # someone else's
        self.assertEqual(
            self.offered(), ({"trial_period_days": 7}, {"days": 7, "ends_at": None})
        )

    def test_used_up(self):
        self.cancelled(timezone.now() - timedelta(days=1))
        self.assertEqual(self.offered(), ({}, {"days": None, "ends_at": None}))

    def test_cancelled_early_keeps_the_original_end(self):
        end = (timezone.now() + timedelta(days=5)).replace(microsecond=0)
        self.cancelled(end)
        self.assertEqual(
            self.offered(),
            ({"trial_end": int(end.timestamp())}, {"days": None, "ends_at": end}),
        )

    def test_under_stripes_minimum_is_charged_now(self):
        self.cancelled(timezone.now() + timedelta(hours=47))
        self.assertEqual(self.offered()[0], {})

    def test_another_plan_of_the_product_is_no_way_round(self):
        yearly = Plan.objects.create(
            product=self.box.product, price_cents=9000, billing_interval="year",
            billing_interval_count=1, stripe_price_id="price_year", trial_period_days=30,
        )
        self.cancelled(timezone.now() - timedelta(days=1), plan=yearly)
        self.assertEqual(self.offered()[0], {})

    def test_page_before_verifying(self):
        page = self.client.get(f"/storefronts/{self.store.slug}/checkout/plans/{self.box.pk}/")
        self.assertEqual(page.data["trial"], {"days": 7, "ends_at": None})
