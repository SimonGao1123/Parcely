"""Emails from being written to being sent, and who is allowed to do which."""

import smtplib
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.utils import timezone

from accounts.buyer_session import PURCHASES_SCOPE
from accounts.models import AppUser, Customer
from billing.models import Order, Payment
from billing.tests.test_addresses import ACCOUNT, AddressTestCase, obj
from billing.webhooks import payment_events
from messaging import links, render
from messaging.models import Campaign, Email, SavedEmail
from messaging.schema import default_email_style
from products.models import Plan, Product
from s3.models import Blob
from store.models import StoreFront

Status = Email.Status


class MessagingTestCase(AddressTestCase):
    def setUp(self):
        super().setUp()
        self.store.mailing_address = "1 Shop St, Portland OR"
        self.store.save()
        self.saved = SavedEmail.objects.create(
            storefront=self.store, name="Thanks", subject="Thanks from {{store_name}}",
            body="Hi {{first_name}}, **welcome**",
        )

    def as_seller(self, method, path, data=None, user=None):
        self.client.force_authenticate(user or self.seller)
        response = getattr(self.client, method)(
            f"/storefronts/{self.store.slug}/emails/{path}", data, format="json"
        )
        self.client.force_authenticate(None)
        return response

    def bought(self, customer, plan=None, n=0):
        payment = Payment.objects.create(
            customer=customer, amount_cents=500, currency="usd",
            stripe_checkout_session_id=f"cs_{customer.pk}_{n}",
        )
        Order.objects.create(
            payment=payment, customer=customer, plan=plan or self.mug, quantity=1,
            unit_price_cents=500,
        )
        return payment

    def mass(self, **fields):
        return Campaign.objects.create(
            storefront=self.store, saved_email=self.saved,
            **{"send_at": timezone.now(), **fields},
        )

    def work(self):
        call_command("send_emails", stdout=StringIO())


class PurchaseEmailTests(MessagingTestCase):
    def setUp(self):
        super().setUp()
        for plan in (self.mug, self.box):
            Campaign.objects.create(storefront=self.store, saved_email=self.saved, plan=plan)

    def pay_cart(self, *prices):
        self.stripe.lines = [
            {"quantity": 1, "description": "x", "price": {"id": p, "unit_amount": 500, "metadata": {}}}
            for p in prices
        ]
        self.send(payment_events.handle_checkout_session_completed, obj({
            "id": "cs_1", "mode": "payment", "payment_status": "paid", "customer": "cus_ann",
            "amount_total": 500, "currency": "usd", "payment_intent": None,
            "metadata": {"customer_id": str(self.customer.pk)},
        }))

    def invoice(self, invoice_id, reason, amount=900):
        self.stripe.subscription = self.stripe_sub()
        self.send(payment_events.handle_invoice_paid, obj({
            "id": invoice_id, "customer": "cus_ann", "amount_paid": amount, "currency": "usd",
            "billing_reason": reason,
            "parent": {"subscription_details": {"subscription": "sub_1", "metadata": {}}},
            "lines": {"data": [{
                "quantity": 1, "amount": amount, "description": "Box",
                "parent": {"subscription_item_details": {"subscription_item": "si_1"}},
                "pricing": {"price_details": {"price": "price_box"}},
            }]},
        }))

    def test_cart_sends_once(self):
        self.pay_cart("price_mug")
        self.pay_cart("price_mug")  # redelivered
        email = Email.objects.get()
        self.assertEqual((email.subject, email.body), ("Thanks from Shop", "Hi there, **welcome**"))
        self.work()
        self.work()
        self.assertEqual([m.to for m in mail.outbox], [["ann@x.com"]])
        self.assertNotIn("List-Unsubscribe", mail.outbox[0].extra_headers)

    def test_plans_sharing_an_email_send_it_once(self):
        second = Plan.objects.create(
            product=Product.objects.create(
                storefront=self.store, name="Hat", description="h", is_subscription=False
            ), price_cents=100, stripe_price_id="price_hat",
        )
        Campaign.objects.create(storefront=self.store, saved_email=self.saved, plan=second)
        self.saved.body = "{{product_name}}"
        self.saved.save()
        self.pay_cart("price_mug", "price_hat")
        self.assertEqual(Email.objects.get().body, "Mug and Hat")

    def test_subscription_start_but_not_renewal(self):
        self.invoice("in_1", "subscription_create")
        self.invoice("in_2", "subscription_cycle")
        self.assertEqual(Email.objects.get().payment.stripe_invoice_id, "in_1")

    def test_free_trial_counts(self):
        self.invoice("in_0", "subscription_create", amount=0)
        self.assertEqual(Email.objects.count(), 1)

    def test_paused_sends_nothing(self):
        Campaign.objects.update(is_active=False)
        self.pay_cart("price_mug")
        self.assertFalse(Email.objects.exists())

    def test_a_failure_still_records_the_sale(self):
        with patch("messaging.render.html_email", side_effect=RuntimeError), self.assertLogs(
            "messaging.services", "ERROR"
        ):
            self.pay_cart("price_mug")
        self.assertEqual((Payment.objects.count(), Order.objects.count()), (1, 1))
        self.assertFalse(Email.objects.exists())

    def test_removing_it_keeps_the_record_out_of_the_inbox(self):
        self.pay_cart("price_mug")
        campaign = Campaign.objects.get(plan=self.mug)
        self.assertEqual(self.as_seller("delete", f"campaigns/{campaign.pk}/").status_code, 204)
        self.assertEqual(Email.objects.count(), 1)
        self.assertEqual(self.as_seller("get", "conversations/").data["results"], [])


class MassEmailTests(MessagingTestCase):
    def setUp(self):
        super().setUp()
        self.bought(self.customer)
        self.bought(self.customer, n=1)

    def recipients(self):
        return sorted(Email.objects.values_list("customer__email", flat=True))

    def test_who_gets_it_and_only_once(self):
        blocked, out, elsewhere = (
            self.make_customer(f"{n}@x.com", f"cus_{n}") for n in ("blocked", "out", "else")
        )
        for customer in (blocked, out):
            self.bought(customer)
        Customer.objects.filter(pk=blocked.pk).update(blocked_at=timezone.now())
        Customer.objects.filter(pk=out.pk).update(marketing_opt_out_at=timezone.now())
        other_store = StoreFront.objects.create(owner=self.seller, title="Other")
        self.bought(elsewhere, Plan.objects.create(
            product=Product.objects.create(
                storefront=other_store, name="P", description="p", is_subscription=False
            ), price_cents=1,
        ))
        # self.other never bought anything.
        self.assertEqual(self.as_seller("get", "audience/").data, {"count": 1})
        campaign = self.mass()
        self.work()
        Campaign.objects.filter(pk=campaign.pk).update(started_at=None)
        self.work()
        self.assertEqual(self.recipients(), ["ann@x.com"])
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertIn("List-Unsubscribe", sent.extra_headers)
        for part in (sent.body, sent.alternatives[0][0]):
            self.assertIn("1 Shop St", part)
            self.assertIn("/unsubscribe/", part)

    def test_one_products_buyers(self):
        self.bought(self.other, self.box)
        self.mass(audience_product=self.box.product)
        self.work()
        self.assertEqual(self.recipients(), ["bob@x.com"])

    def test_waits_for_its_time_and_for_a_pause(self):
        later = self.mass(send_at=timezone.now() + timedelta(hours=1))
        self.mass(is_active=False)
        self.work()
        self.assertFalse(Email.objects.exists())
        Campaign.objects.filter(pk=later.pk).update(send_at=timezone.now())
        self.work()
        self.assertEqual(Email.objects.get().campaign, later)

    def test_unsubscribed_while_queued(self):
        self.mass()
        from messaging.services import queue_due_campaigns
        queue_due_campaigns()
        Customer.objects.update(marketing_opt_out_at=timezone.now())
        self.work()
        self.assertEqual((Email.objects.get().status, mail.outbox), (Status.SKIPPED, []))

    def test_api(self):
        body = {"saved_email_id": self.saved.pk, "send_now": True}
        made = self.as_seller("post", "campaigns/", body)
        self.assertEqual(made.status_code, 201, made.data)
        path = f"campaigns/{made.data['id']}/"
        self.assertEqual(self.as_seller("patch", path, {"is_active": False}).status_code, 200)
        # Its time is behind it now, so turning it on needs a new one.
        self.assertEqual(self.as_seller("patch", path, {"is_active": True}).status_code, 400)
        self.assertEqual(
            self.as_seller("patch", path, {"is_active": True, "send_now": True}).status_code, 200
        )
        self.work()
        self.assertEqual(self.as_seller("patch", path, {"is_active": False}).status_code, 409)
        self.assertEqual(self.as_seller("delete", path).status_code, 409)
        self.assertEqual(self.as_seller("get", "campaigns/").data["results"][0]["sent_count"], 1)
        # Finished, so the saved email is free to go.
        self.assertEqual(self.as_seller("delete", f"saved/{self.saved.pk}/").status_code, 204)

    def test_refusals(self):
        past = (timezone.now() - timedelta(hours=1)).isoformat()
        both = {"send_now": True, "plan": self.mug.pk}
        for bad in ({}, {"send_at": past}, both):
            response = self.as_seller("post", "campaigns/", {"saved_email_id": self.saved.pk, **bad})
            self.assertEqual(response.status_code, 400, bad)
        plan = {"saved_email_id": self.saved.pk, "plan": self.mug.pk}
        self.assertEqual(self.as_seller("post", "campaigns/", plan).status_code, 201)
        self.assertEqual(self.as_seller("post", "campaigns/", plan).status_code, 400)
        self.assertEqual(self.as_seller("delete", f"saved/{self.saved.pk}/").status_code, 409)

        now = {"saved_email_id": self.saved.pk, "send_now": True}
        SavedEmail.objects.update(body="{{product_name}}")
        self.assertEqual(self.as_seller("post", "campaigns/", now).status_code, 400)
        SavedEmail.objects.update(body="x")
        StoreFront.objects.update(mailing_address="")
        self.assertEqual(self.as_seller("post", "campaigns/", now).status_code, 400)


class OutboxTests(MessagingTestCase):
    def setUp(self):
        super().setUp()
        self.bought(self.customer)
        self.mass()

    def age(self, **delta):
        Email.objects.update(updated_at=timezone.now() - timedelta(**delta))

    def test_retries_then_gives_up(self):
        with patch("messaging.outbox.EmailMultiAlternatives.send", side_effect=ConnectionError), \
                self.assertLogs("messaging.outbox", "WARNING"):
            self.work()
            self.assertEqual(Email.objects.get().status, Status.QUEUED)
            self.work()  # too soon
            self.assertEqual(Email.objects.get().attempts, 1)
            for _ in range(4):
                self.age(minutes=10)
                self.work()
        email = Email.objects.get()
        self.assertEqual((email.status, email.attempts), (Status.FAILED, 5))

    def test_recovers(self):
        with patch("messaging.outbox.EmailMultiAlternatives.send",
                   side_effect=smtplib.SMTPServerDisconnected), \
                self.assertLogs("messaging.outbox", "WARNING"):
            self.work()
        self.age(minutes=2)
        self.work()
        self.assertEqual((Email.objects.get().status, len(mail.outbox)), (Status.SENT, 1))

    def test_refused_address_is_not_retried(self):
        with patch("messaging.outbox.EmailMultiAlternatives.send",
                   side_effect=smtplib.SMTPRecipientsRefused({})), \
                self.assertLogs("messaging.outbox", "WARNING"):
            self.work()
        self.assertEqual(Email.objects.get().status, Status.FAILED)

    def test_stuck_ones_are_not_sent_again(self):
        self.work()
        Email.objects.update(status=Status.SENDING)
        self.work()
        self.assertEqual(Email.objects.get().status, Status.SENDING)
        self.age(minutes=16)
        self.work()
        self.assertEqual((Email.objects.get().status, len(mail.outbox)), (Status.FAILED, 1))


class DirectMessageTests(MessagingTestCase):
    HELLO = {"subject": "Hello", "body": "Where is {{first_name}}'s order?"}

    def buyer(self, method, data=None, customer=None, scope=PURCHASES_SCOPE):
        return self.call(method, "purchases/messages/", data, customer=customer, scope=scope)

    def as_user(self, user, method, data=None):
        self.client.force_authenticate(user)
        response = getattr(self.client, method)(
            f"/storefronts/{self.store.slug}/purchases/messages/", data, format="json"
        )
        self.client.force_authenticate(None)
        return response

    def user(self, email):
        return AppUser.objects.create(
            email=email, clerk_id=email, username=email, first_name="Zed", last_name="Z"
        )

    def test_there_and_back(self):
        self.assertEqual(self.buyer("post", self.HELLO).status_code, 201)
        row = self.as_seller("get", "conversations/").data["results"][0]
        self.assertEqual((row["customer"]["email"], row["unread_count"]), ("ann@x.com", 1))

        thread = f"conversations/{self.customer.pk}/"
        # Reading the page does not mark it; the buyer's own text is left as typed.
        self.assertEqual(self.as_seller("get", thread).data["messages"][0]["body"], self.HELLO["body"])
        self.assertEqual(self.as_seller("post", f"{thread}read/").status_code, 204)
        self.assertEqual(
            self.as_seller("get", "conversations/").data["results"][0]["unread_count"], 0
        )
        reply = {"subject": "Re: Hello", "body": "On its way", "saved_email_id": self.saved.pk}
        self.assertEqual(self.as_seller("post", thread, reply).status_code, 201)
        self.assertEqual(
            [m["subject"] for m in self.buyer("get").data["messages"]], ["Hello", "Re: Hello"]
        )
        self.work()
        self.assertEqual([m.to for m in mail.outbox], [["seller@x.com"], ["ann@x.com"]])
        self.assertNotIn("seller@x.com", str(mail.outbox[1].message()))

    def test_only_their_own(self):
        self.buyer("post", self.HELLO)
        self.assertEqual(self.buyer("get", customer=self.other).data["messages"], [])
        self.assertEqual(self.buyer("get", scope="checkout").status_code, 401)
        self.assertEqual(self.buyer("post", self.HELLO, scope="checkout").status_code, 401)

    def test_blocked_and_flooding(self):
        for _ in range(10):
            self.assertEqual(self.buyer("post", self.HELLO).status_code, 201)
        self.assertEqual(self.buyer("post", self.HELLO).status_code, 429)
        Customer.objects.filter(pk=self.other.pk).update(blocked_at=timezone.now())
        self.assertEqual(self.buyer("post", self.HELLO, customer=self.other).status_code, 403)
        self.assertTrue(self.buyer("get", customer=self.other).data["blocked"])

    def test_signed_in_without_a_purchase(self):
        zed = self.user("Zed@x.com")
        self.assertEqual(self.as_user(zed, "get").data["messages"], [])
        self.assertFalse(Customer.objects.filter(email="zed@x.com").exists())
        self.assertEqual(self.as_user(zed, "post", self.HELLO).status_code, 201)
        self.assertEqual(len(self.as_user(zed, "get").data["messages"]), 1)
        self.assertEqual(self.as_user(self.seller, "post", self.HELLO).status_code, 403)

    def test_cannot_take_over_a_customer_linked_to_another_account(self):
        Customer.objects.filter(pk=self.customer.pk).update(user=self.user("moved@x.com"))
        taker = self.user("ann@x.com")
        self.assertEqual(self.as_user(taker, "post", self.HELLO).status_code, 403)

    def test_reply_joins_the_guest_conversation(self):
        ann = self.user("ann@x.com")
        linked = Customer.objects.create(
            seller=self.seller, email="old@x.com", user=ann, email_verified_at=timezone.now()
        )
        self.as_seller("post", f"conversations/{self.customer.pk}/", {"subject": "a", "body": "b"})
        self.as_user(ann, "post", self.HELLO)
        self.assertFalse(Email.objects.filter(customer=linked).exists())


class AccessTests(MessagingTestCase):
    def test_another_sellers_store_is_a_404(self):
        stranger = AppUser.objects.create(
            email="s@x.com", clerk_id="s", username="s", first_name="S", last_name="S"
        )
        for path in ("saved/", f"saved/{self.saved.pk}/", "campaigns/", "audience/",
                     "conversations/", f"conversations/{self.customer.pk}/"):
            self.assertEqual(self.as_seller("get", path, user=stranger).status_code, 404, path)
        anonymous = self.client.get(f"/storefronts/{self.store.slug}/emails/saved/")
        self.assertEqual(anonymous.status_code, 403)

    def test_cannot_publish_another_sellers_image(self):
        stranger = AppUser.objects.create(
            email="s@x.com", clerk_id="s", username="s", first_name="S", last_name="S"
        )
        with patch("s3.models.validate_metadata"):
            blob = Blob.objects.create(
                key="k", checksum="c", mime="image/png", filename="f", byte_size=1,
                uploader=stranger, metadata={"width": 1},
            )
        draft = {"subject": "s", "body": "b", "style": default_email_style(), "logo_image_id": blob.pk}
        self.assertEqual(self.as_seller("post", "preview/", draft).status_code, 400)
        self.assertEqual(
            self.as_seller("post", "saved/", {**draft, "name": "n"}).status_code, 400
        )

    def test_mailing_address_is_the_owners_alone(self):
        path = f"/storefronts/{self.store.slug}/details/"
        self.assertNotIn("mailing_address", self.client.get(path).data)
        self.assertNotIn("mailing_address", self.client.get("/storefronts/all/").data["results"][0])
        self.client.force_authenticate(self.seller)
        self.assertEqual(self.client.get(path).data["mailing_address"], "1 Shop St, Portland OR")

    def test_unsubscribe_needs_a_post(self):
        path = links.unsubscribe_endpoint(self.customer).split("8000")[-1]
        self.assertFalse(self.client.get(path).data["unsubscribed"])
        self.customer.refresh_from_db()
        self.assertIsNone(self.customer.marketing_opt_out_at)
        response = self.client.post(
            path, "List-Unsubscribe=One-Click", content_type="application/x-www-form-urlencoded"
        )
        self.assertEqual(response.status_code, 200)
        self.customer.refresh_from_db()
        self.assertIsNotNone(self.customer.marketing_opt_out_at)
        self.assertEqual(self.client.post("/messaging/unsubscribe/nope/").status_code, 404)


class SavedEmailTests(MessagingTestCase):
    def test_create_starts_from_the_storefront(self):
        made = self.as_seller("post", "saved/", {"name": "n", "subject": "s", "body": "b"})
        self.assertEqual(made.status_code, 201, made.data)
        self.assertEqual(made.data["style"]["background_color"], "#ffffff")

    def test_bad_placeholders_and_style(self):
        good = {"name": "n", "subject": "s", "body": "b"}
        for bad in ({"body": "{{nope}}"}, {"style": {"accent_color": "red"}},
                    {"style": {"accent_color": '#fff"><script>'}}):
            self.assertEqual(self.as_seller("post", "saved/", {**good, **bad}).status_code, 400, bad)

    def test_scheduled_email_cannot_gain_a_product_name(self):
        self.mass(send_at=timezone.now() + timedelta(hours=1))
        path = f"saved/{self.saved.pk}/"
        self.assertEqual(
            self.as_seller("patch", path, {"body": "{{product_name}}"}).status_code, 400
        )
        self.assertEqual(self.as_seller("patch", path, {"body": "fine"}).status_code, 200)

    def test_send_test(self):
        draft = {"subject": "s {{first_name}}", "body": "b", "style": default_email_style()}
        self.assertEqual(self.as_seller("post", "test/", draft).status_code, 200)
        self.assertEqual((mail.outbox[0].to, mail.outbox[0].subject),
                         (["seller@x.com"], "[Test] s Alex"))
        self.assertFalse(Email.objects.exists())


class RenderTests(MessagingTestCase):
    def html(self, body):
        return render.html_email(body, default_email_style(), store_name="<Shop>")

    def test_escapes(self):
        html = self.html("<script>x</script> **<b>** https://a.co/?q='onclick='x")
        for raw in ("<script>", "<b>", "<Shop>", "'onclick"):
            self.assertNotIn(raw, html)

    def test_markup(self):
        html = self.html("**b** *u* _i_\n- one\n- two\n1. three")
        for part in ("<strong>b</strong>", "<u>u</u>", "<em>i</em>", "<li>one</li><li>two</li>",
                     "<li>three</li></ol>"):
            self.assertIn(part, html)

    def test_links(self):
        html = self.html("see https://a.co/x_y_z?a=1&b=2.")
        self.assertIn('href="https://a.co/x_y_z?a=1&amp;b=2"', html)
        self.assertNotIn("<em>", html)
        self.assertNotIn("<a href", self.html("javascript:alert(1)"))

    def test_subject_is_one_line(self):
        self.assertEqual(render.subject_line("Hi {{x}}", {"x": "a\r\nBcc: b"}), "Hi a Bcc: b")
