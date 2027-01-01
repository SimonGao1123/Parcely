"""A buyer giving a new card, and what happens to an overdue payment when they do."""

from types import SimpleNamespace

import stripe
from django.utils import timezone

from accounts.models import Customer
from billing.models import Payment
from billing.tests.test_subscription_lifecycle import LifecycleTestCase
from billing.tests.test_addresses import obj
from billing.webhooks import payment_events


class CardTests(LifecycleTestCase):
    def setUp(self):
        super().setUp()
        self.cards, self.paid, self.declined = [], [], False
        subscriptions = self.stripe.v1.subscriptions
        subscriptions.update = lambda sid, params, o: self.cards.append(
            params["default_payment_method"]
        )
        self.stripe.v1.setup_intents = SimpleNamespace(
            retrieve=lambda *a: obj({"payment_method": "pm_new"})
        )
        self.stripe.v1.invoices = SimpleNamespace(
            finalize_invoice=lambda iid, *a: obj({"id": iid, "status": "open"}), pay=self._pay,
        )

    def _pay(self, invoice_id, params, options):
        if self.declined:
            raise stripe.CardError("declined", None, "card_declined")
        self.paid.append((invoice_id, params["payment_method"]))

    def overdue(self, status="past_due", invoice="open"):
        self.subs["sub_1"]["status"] = status
        self.subs["sub_1"]["latest_invoice"] = obj({"id": "in_9", "status": invoice})

    def finish(self, customer="cus_ann", **metadata):
        self.send(payment_events.handle_checkout_session_completed, obj({
            "id": "cs_card", "mode": "setup", "payment_status": "no_payment_required",
            "customer": customer, "setup_intent": "seti_1",
            "metadata": {
                "customer_id": str(self.customer.pk), "subscription_id": "sub_1", **metadata,
            },
        }))

    def test_page(self):
        response = self.act("card")
        self.assertEqual(response.status_code, 200)
        session = self.stripe.sessions["cs_1"]
        self.assertEqual(response.data, {"url": session.url})
        self.assertEqual((session.mode, session.customer), ("setup", "cus_ann"))
        self.assertEqual(session.metadata.subscription_id, "sub_1")

    def test_who_may_open_it(self):
        self.assertEqual(self.act("card", scope="checkout").status_code, 401)
        self.assertEqual(self.act("card", customer=self.other).status_code, 404)
        Customer.objects.filter(pk=self.customer.pk).update(blocked_at=timezone.now())
        self.assertEqual(self.act("card").status_code, 403)
        Customer.objects.filter(pk=self.customer.pk).update(blocked_at=None)
        self._cancel("sub_1", {}, {})
        self.assertEqual(self.act("card").status_code, 409)
        self.assertEqual(self.stripe.sessions, {})

    def test_removing_the_buyer_closes_it(self):
        self.act("card")
        self.assertEqual(self.remove().status_code, 200)
        self.assertEqual(self.stripe.open_ids(), [])

    def test_up_to_date_subscription_is_not_charged(self):
        self.finish()
        self.assertEqual((self.cards, self.paid), (["pm_new"], []))
        self.assertFalse(Payment.objects.exists())

    def test_overdue_payment_is_tried_now(self):
        for status, invoice in (("past_due", "open"), ("unpaid", "draft")):
            self.paid.clear()
            self.overdue(status, invoice)
            self.finish()
            self.assertEqual(self.paid, [("in_9", "pm_new")])

    def test_declined_again_is_not_an_error(self):
        self.overdue()
        self.declined = True
        self.finish()
        self.assertEqual(self.cards, ["pm_new"])

    def test_ignored(self):
        self.overdue()
        self.finish(customer="cus_bob")
        self.finish(subscription_id="sub_other")
        Customer.objects.filter(pk=self.customer.pk).update(blocked_at=timezone.now())
        self.finish()
        Customer.objects.filter(pk=self.customer.pk).update(blocked_at=None)
        self.subs["sub_1"]["status"] = "canceled"
        self.finish()
        self.assertEqual((self.cards, self.paid), ([], []))
