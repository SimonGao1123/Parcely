from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings

SECRET = "s3cret"
OTP = "/storefronts/nope/checkout/send-otp/"


@override_settings(INTERNAL_API_SECRET=SECRET, TRUSTED_PROXY_COUNT=0)
class RateLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        # Held still, so no test straddles two windows.
        patcher = patch("common.rate_limit.time.time", return_value=1_800_000_010)
        self.clock = patcher.start()
        self.addCleanup(patcher.stop)

    def otp(self, ip=None, secret=SECRET, **extra):
        headers = {**({"X-Client-IP": ip, "X-Internal-Secret": secret} if ip else {}), **extra}
        return self.client.post(OTP, {}, headers=headers)

    def use_up(self, ip=None, **kwargs):
        for _ in range(10):
            self.assertEqual(self.otp(ip, **kwargs).status_code, 404)

    def test_each_visitor_has_their_own_count(self):
        self.use_up("1.1.1.1")
        refused = self.otp("1.1.1.1")
        self.assertEqual((refused.status_code, refused["Retry-After"]), (429, "590"))
        self.assertIn("detail", refused.json())
        self.assertEqual(self.otp("2.2.2.2").status_code, 404)
        self.clock.return_value += 600
        self.assertEqual(self.otp("1.1.1.1").status_code, 404)

    def test_an_address_without_the_secret_is_ignored(self):
        for n in range(10):
            self.otp(f"3.3.3.{n}", secret="guess")
        self.assertEqual(self.otp("3.3.3.99", secret="guess").status_code, 429)

    def test_made_up_forwarded_for_is_ignored(self):
        with override_settings(TRUSTED_PROXY_COUNT=1):
            for n in range(10):
                self.otp(**{"X-Forwarded-For": f"4.4.4.{n}, 5.5.5.5"})
            self.assertEqual(self.otp(**{"X-Forwarded-For": "9.9.9.9, 5.5.5.5"}).status_code, 429)
            self.assertEqual(self.otp(**{"X-Forwarded-For": "5.5.5.5, 6.6.6.6"}).status_code, 404)

    def test_ipv6_counts_by_network(self):
        for n in range(10):
            self.otp(f"2001:db8::{n}")
        self.assertEqual(self.otp("2001:db8::ffff").status_code, 429)
        self.assertEqual(self.otp("2001:db8:0:1::1").status_code, 404)

    def test_everything_shares_the_general_limit_except_webhooks(self):
        for _ in range(300):
            self.assertNotEqual(self.client.get("/storefronts/nope/details/").status_code, 429)
        self.assertEqual(self.client.get("/storefronts/all/").status_code, 429)
        self.assertEqual(self.client.post("/webhooks/stripe/connect/").status_code, 400)
        self.assertEqual(self.client.get("/messaging/unsubscribe/x/").status_code, 404)

    @override_settings(INTERNAL_API_SECRET="")
    def test_off_without_a_secret(self):
        with self.assertLogs("common.rate_limit", "WARNING"):
            self.use_up()
            self.assertEqual(self.otp().status_code, 404)
