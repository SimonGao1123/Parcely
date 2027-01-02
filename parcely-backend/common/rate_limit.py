"""Limits how many requests one IP address can make.

Most requests come from the Next server rather than the visitor's browser, so the
connecting address would put every visitor in one bucket. Next sends the visitor's address
in X-Client-IP, which is believed only beside the shared secret: otherwise anyone could
send a new address each time and never be limited.
"""

import ipaddress
import logging
import re
import time

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import MiddlewareNotUsed
from django.http import JsonResponse
from django.utils.crypto import constant_time_compare

logger = logging.getLogger(__name__)

# Stripe and Clerk send bursts and sign every request. Mail apps fetch logos and press
# unsubscribe from their own few addresses, on behalf of many people.
EXEMPT = ("/webhooks/", "/messaging/")

# (name, method, path, requests, seconds). Every rule that matches counts.
RULES = [
    ("all", None, re.compile(r""), 300, 60),
    # Sends an email to any address given.
    ("send-otp", "POST", re.compile(r"^/storefronts/[^/]+/checkout/send-otp/$"), 10, 600),
    # Guesses at a six-digit code.
    ("verify-email", "POST", re.compile(r"^/storefronts/[^/]+/checkout/verify-email/$"), 20, 600),
]


def _parse(value):
    try:
        address = ipaddress.ip_address((value or "").strip())
    except ValueError:
        return None
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped:
        return str(mapped)
    if address.version == 6:
        # One connection is given a whole /64, so a single address is no limit at all.
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


def client_ip(request):
    secret = request.headers.get("X-Internal-Secret", "")
    if constant_time_compare(secret, settings.INTERNAL_API_SECRET):
        forwarded = _parse(request.headers.get("X-Client-IP"))
        if forwarded:
            return forwarded
    # Each proxy in front of us appends the address it saw. Anything further left was sent
    # by the caller and can be made up.
    hops = settings.TRUSTED_PROXY_COUNT
    if hops:
        chain = request.headers.get("X-Forwarded-For", "").split(",")
        if len(chain) >= hops:
            seen = _parse(chain[-hops])
            if seen:
                return seen
    return _parse(request.META.get("REMOTE_ADDR")) or "unknown"


def _hit(key, seconds):
    if cache.add(key, 1, seconds):
        return 1
    try:
        return cache.incr(key)
    except ValueError:  # expired between the two calls
        cache.set(key, 1, seconds)
        return 1


class RateLimitMiddleware:
    def __init__(self, get_response):
        if not settings.INTERNAL_API_SECRET:
            # Without it every visitor looks like the Next server, and they would all be
            # shut out together.
            logger.warning("INTERNAL_API_SECRET is not set, so rate limiting is off")
            raise MiddlewareNotUsed
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith(EXEMPT):
            return self.get_response(request)

        ip, now = client_ip(request), int(time.time())
        for name, method, path, limit, seconds in RULES:
            if (method and request.method != method) or not path.search(request.path):
                continue
            # The window is in the key, so each one starts from zero.
            if _hit(f"ratelimit:{name}:{ip}:{now // seconds}", seconds) > limit:
                logger.warning("Rate limit %s reached by %s", name, ip)
                response = JsonResponse(
                    {"detail": "Too many requests. Wait a little and try again."}, status=429
                )
                response["Retry-After"] = str(seconds - now % seconds)
                return response
        return self.get_response(request)
