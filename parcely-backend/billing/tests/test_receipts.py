"""Receipts: Stripe emails one when receipt_email is set, so these check when we set it."""

from types import SimpleNamespace

import stripe

from billing.models import Order, Payment
from billing.tests.test_addresses import AddressTestCase, obj
from billing.webhooks import payment_events


class ReceiptTests(AddressTestCase):
    def setUp(self):
        super().setUp()
        self.sent = []
        self.stripe.v1.invoices = SimpleNamespace(retrieve=lambda *a: obj({
            "payments": {"data": [
                {"status": "canceled", "payment": {"payment_intent": "pi_old"}},
                {"status": "paid", "payment": {"payment_intent": f"pi_{a[0]}"}},
            ]},
        }))
        self.stripe.v1.payment_intents = SimpleNamespace(retrieve=lambda pi, *a: obj({
            "latest_charge": {
                "id": f"ch_{pi}",
                "payment_method_details": {"card": {"brand": "visa", "last4": "4242"}},
            },
        }))
        self.stripe.v1.charges = SimpleNamespace(update=self._update)

    def _update(self, charge_id, params, options):
        # Written first, so a receipt never goes out for a payment we failed to record.
        self.assertTrue(Payment.objects.exists())
        self.sent.append((charge_id, params["receipt_email"], options["stripe_account"]))

    def test_cart_session_asks_for_a_receipt(self):
        home = self.address()
        session_params = []
        create = self.stripe.v1.checkout.sessions.create
        self.stripe.v1.checkout.sessions.create = lambda params, options: (
            session_params.append(params) or create(params, options)
        )
        self.call("post", "checkout/session/", {"address_id": home.pk})
        self.call("post", "checkout/subscription/",
                  {"plan_id": self.box.pk, "address_id": home.pk})
        cart, subscription = session_params
        self.assertEqual(cart["payment_intent_data"], {"receipt_email": "ann@x.com"})
        # Stripe refuses this parameter outright in subscription mode.
        self.assertNotIn("payment_intent_data", subscription)

    def test_every_subscription_payment_gets_one_receipt(self):
        self.subscribe(self.address())
        self.invoice_paid("in_1")
        self.invoice_paid("in_1")  # redelivered
        self.invoice_paid("in_2")  # renewal
        self.assertEqual(self.sent, [
            ("ch_pi_in_1", "ann@x.com", "acct_1"), ("ch_pi_in_2", "ann@x.com", "acct_1"),
        ])
        self.assertEqual(Order.objects.count(), 2)

    def test_a_failed_receipt_does_not_fail_the_payment(self):
        def fail(*args):
            raise stripe.APIConnectionError("down")

        self.stripe.v1.charges.update = fail
        self.subscribe(self.address())
        payment = self.invoice_paid("in_1")
        self.assertEqual((payment.card_brand, payment.card_last4), ("visa", "4242"))

    def test_paid_with_link_records_the_method_without_a_card(self):
        self.stripe.v1.payment_intents.retrieve = lambda pi, *a: obj({
            "latest_charge": {
                "id": f"ch_{pi}",
                "payment_method_details": {"type": "link", "link": {"country": "US"}},
            },
        })
        self.subscribe(self.address())
        payment = self.invoice_paid("in_1")
        self.assertEqual((payment.card_brand, payment.card_last4), ("link", None))
        self.assertEqual(len(self.sent), 1)  # still gets a receipt

    def test_free_trial_invoice_sends_nothing(self):
        self.subscribe(self.address())
        invoice = {
            "id": "in_0", "customer": "cus_ann", "amount_paid": 0, "currency": "usd",
            "parent": {"subscription_details": {"subscription": "sub_1", "metadata": {}}},
            "lines": {"data": []},
        }
        self.send(payment_events.handle_invoice_paid, obj(invoice))
        self.assertTrue(Payment.objects.filter(stripe_invoice_id="in_0").exists())
        self.assertEqual(self.sent, [])
