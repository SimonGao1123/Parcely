"""Refunds and disputes: the seller's button, and Stripe's events about them."""

from types import SimpleNamespace
from unittest.mock import patch

import stripe

from accounts.buyer_session import PURCHASES_SCOPE
from accounts.models import AppUser
from billing.models import Order, Payment
from billing.tests.test_addresses import AddressTestCase, obj
from billing.webhooks.payment_events import handle_reversal, handler_for


def listing(items):
    return SimpleNamespace(data=items, auto_paging_iter=lambda: iter(items))


class ReversalTestCase(AddressTestCase):
    def setUp(self):
        super().setUp()
        patcher = patch("billing.reversals._client", self.stripe)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.refunds, self.disputes = [], []
        self.down, self.next_status = False, "succeeded"
        self.stripe.v1.refunds = SimpleNamespace(
            list=self._list(self.refunds), create=self._refund
        )
        self.stripe.v1.disputes = SimpleNamespace(list=self._list(self.disputes))
        self.payment = Payment.objects.create(
            customer=self.customer, amount_cents=2000, currency="usd",
            stripe_checkout_session_id="cs_x", stripe_payment_intent_id="pi_x",
        )
        Order.objects.create(
            payment=self.payment, customer=self.customer, plan=self.mug, quantity=4,
            unit_price_cents=500, plan_name_snapshot="Mug", stripe_price_id="price_mug",
        )

    def _list(self, items):
        def call(params, options):
            if self.down:
                raise stripe.APIConnectionError("down")
            return listing([i for i in items if i.payment_intent == params["payment_intent"]])
        return call

    def _refund(self, params, options):
        made = obj({"id": f"re_{len(self.refunds)}", "status": self.next_status, **params})
        self.refunds.append(made)
        return made

    def dispute(self, status):
        self.disputes[:] = [obj({
            "payment_intent": "pi_x", "status": status, "evidence_details": {"due_by": 1900000000},
        })]
        self.event()

    def event(self, account="acct_1", intent="pi_x"):
        handle_reversal(
            obj({"payment_intent": intent}), SimpleNamespace(stripe_account_id=account)
        )
        self.payment.refresh_from_db()

    def refund(self, amount, seen=0, user=None, payment=None):
        self.client.force_authenticate(user or self.seller)
        pk = (payment or self.payment).pk
        response = self.client.post(
            f"/storefronts/{self.store.slug}/dashboard/orders/{pk}/refund/",
            {"amount_cents": amount, "refunded_cents": seen}, format="json",
        )
        self.client.force_authenticate(None)
        self.payment.refresh_from_db()
        return response

    def spent(self):
        self.client.force_authenticate(self.seller)
        response = self.client.get(f"/storefronts/{self.store.slug}/dashboard/customers/")
        self.client.force_authenticate(None)
        return response.data["results"][0]["total_spent_cents"]


class RefundTests(ReversalTestCase):
    def test_part_then_the_rest(self):
        response = self.refund(500)
        self.assertEqual((response.status_code, response.data["refunded_cents"]), (200, 500))
        self.assertFalse(response.data["pending"])
        self.assertEqual(self.spent(), 1500)
        self.assertEqual(self.refund(1501, seen=500).status_code, 400)
        self.assertEqual(self.refund(1500, seen=500).status_code, 200)
        self.assertEqual((self.payment.refunded_cents, self.spent()), (2000, 0))
        self.assertEqual(self.refund(1, seen=2000).status_code, 400)

    def test_the_same_click_twice_refunds_once(self):
        self.refund(500)
        self.assertEqual(self.refund(500).status_code, 409)
        self.assertEqual(len(self.refunds), 1)

    def test_refund_made_in_stripe_that_we_have_not_heard_of(self):
        self._refund({"payment_intent": "pi_x", "amount": 700}, None)
        self.assertEqual(self.refund(500).status_code, 409)
        # The refusal leaves the page something true to refresh to.
        self.assertEqual(self.payment.refunded_cents, 700)

    def test_waiting_for_the_sellers_balance(self):
        self.next_status = "pending"
        self.assertTrue(self.refund(500).data["pending"])
        self.assertEqual(self.payment.refunded_cents, 500)

    def test_bad_requests(self):
        for amount in (0, -1, "x", None):
            self.assertEqual(self.refund(amount).status_code, 400)
        trial = Payment.objects.create(
            customer=self.customer, amount_cents=0, currency="usd", stripe_invoice_id="in_0"
        )
        Order.objects.create(
            payment=trial, customer=self.customer, plan=self.mug, quantity=1,
            unit_price_cents=0, plan_name_snapshot="Mug", stripe_price_id="price_mug",
        )
        self.assertEqual(self.refund(1, payment=trial).status_code, 400)
        self.assertEqual(self.refunds, [])

    def test_stripe_down(self):
        self.down = True
        self.assertEqual(self.refund(500).status_code, 502)
        self.assertEqual(self.payment.refunded_cents, 0)

    def test_another_sellers_payment(self):
        stranger = AppUser.objects.create(
            email="s2@x.com", clerk_id="c9", username="s2", first_name="S", last_name="T",
        )
        self.assertEqual(self.refund(500, user=stranger).status_code, 404)
        self.assertEqual(self.refunds, [])


class EventTests(ReversalTestCase):
    def test_every_event_is_handled(self):
        for name in ("refund.created", "refund.updated", "refund.failed", "charge.dispute.created",
                     "charge.dispute.updated", "charge.dispute.closed"):
            self.assertIsNotNone(handler_for(name))

    def test_failed_refund_counts_as_paid_again(self):
        made = self._refund({"payment_intent": "pi_x", "amount": 700}, None)
        self.event()
        self.event()  # a repeat adds nothing
        self.assertEqual(self.payment.refunded_cents, 700)
        made["status"] = "failed"
        self.event()
        self.assertEqual(self.payment.refunded_cents, 0)

    def test_events_that_are_not_ours(self):
        self._refund({"payment_intent": "pi_x", "amount": 700}, None)
        self.event(account="acct_other")
        self.event(intent="pi_unknown")
        self.event(intent=None)
        self.assertEqual(self.payment.refunded_cents, 0)

    def test_dispute(self):
        self.dispute("needs_response")
        self.assertIsNotNone(self.payment.dispute_due_by)
        self.assertEqual(self.refund(500).status_code, 409)
        self.assertEqual(self.refunds, [])
        self.assertEqual(self.spent(), 2000)
        self.dispute("lost")
        self.assertEqual(self.refund(500).status_code, 409)
        self.assertEqual(self.spent(), 0)
        self.dispute("won")
        self.assertEqual(self.spent(), 2000)
        self.assertEqual(self.refund(500).status_code, 200)

    def test_an_inquiry_can_still_be_refunded(self):
        self.dispute("warning_needs_response")
        self.assertEqual(self.refund(500).status_code, 200)

    def test_only_the_seller_sees_a_dispute(self):
        self.dispute("needs_response")
        mine = self.call("get", "purchases/orders/", scope=PURCHASES_SCOPE).data["results"][0]
        self.assertEqual(mine["refunded_cents"], 0)
        self.assertFalse({"dispute_status", "dispute_due_by", "stripe_url"} & set(mine))
        self.client.force_authenticate(self.seller)
        row = self.client.get(
            f"/storefronts/{self.store.slug}/dashboard/orders/"
        ).data["results"][0]
        self.assertEqual(row["dispute_status"], "needs_response")
        self.assertTrue(row["stripe_url"].endswith("/payments/pi_x"))

    def test_refunded_before_the_payment_was_recorded(self):
        self.subscribe(self.address())
        self._refund({"payment_intent": "pi_in", "amount": 900}, None)
        self.stripe.v1.invoices.retrieve = lambda *a: obj(
            {"payments": {"data": [{"status": "paid", "payment": {"payment_intent": "pi_in"}}]}}
        )
        self.stripe.v1.payment_intents = SimpleNamespace(retrieve=lambda *a: obj(
            {"latest_charge": {"id": "ch_1", "amount_refunded": 900, "disputed": False}}
        ))
        self.stripe.v1.charges = SimpleNamespace(update=lambda *a: None)
        self.assertEqual(self.invoice_paid("in_late").refunded_cents, 900)
