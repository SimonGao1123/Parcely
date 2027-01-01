from django.core import signing

from accounts.models import Customer

# Proves "this browser verified this email at this seller". Deliberately not a
# table: the only power it grants is creating a Checkout Session for its own
# Customer and editing that Customer's saved addresses, and the card is entered on Stripe's hosted page, so a stolen token
# buys *for* the victim rather than from them. Managing purchases - cancelling a
# subscription, swapping a card - is a real privilege and must never accept this.
BUYER_SESSION_SALT = "accounts.buyer_session"
BUYER_SESSION_MAX_AGE = 60 * 60
BUYER_SESSION_HEADER = "X-Buyer-Session"

# The purchases scope reads a buyer's own history at one seller, manages their saved
# addresses there, and cancels, resumes, or changes the address or card of a live
# subscription. The checkout token can do none of that to a subscription. A new card is
# typed on Stripe's page and the old one is never shown, so misusing this could only pay
# for someone else's subscription. It is the same OTP, signed under a different salt rather than tagged in the
# payload, so a forgotten scope check fails the signature instead of letting a
# checkout token read history or a history token check out.
CHECKOUT_SCOPE = "checkout"
PURCHASES_SCOPE = "purchases"
PURCHASES_SESSION_HEADER = "X-Purchases-Session"

_SALTS = {
    # Unchanged from before scopes existed, so tokens already issued stay valid.
    CHECKOUT_SCOPE: BUYER_SESSION_SALT,
    PURCHASES_SCOPE: f"{BUYER_SESSION_SALT}.{PURCHASES_SCOPE}",
}


def issue_buyer_token(customer, scope=CHECKOUT_SCOPE) -> str:
    # signing.dumps signs but does not encrypt, so the payload is readable by
    # whoever holds it - ids only, and everything else is re-read from the row.
    return signing.dumps(
        {"customer_id": customer.id, "seller_id": customer.seller_id},
        salt=_SALTS[scope],
    )


def read_buyer_customer(token, storefront, user, scope=CHECKOUT_SCOPE) -> Customer | None:
    """The Customer this token names at this storefront, or None.

    `user` is whoever is signed in on this request, or None. The token outlives a Clerk
    sign-out - it is a cookie nothing clears - so it only counts while the caller is in
    the same position as the Customer: signed in as the account it is linked to, or
    signed out for a guest one. Otherwise a shared browser hands the next person, signed
    out or signed in as someone else, the last person's checkout and purchase history.
    Read off the row rather than stored in the token, so a guest who has since signed up
    has to sign in too.
    """
    if not token:
        return None

    try:
        payload = signing.loads(
            token, salt=_SALTS[scope], max_age=BUYER_SESSION_MAX_AGE
        )
    except signing.BadSignature:
        # Covers SignatureExpired too - a caller cannot act on the difference
        # without learning whether the token was ever genuine.
        return None

    # Matched against the row rather than the payload's own seller_id: the
    # signature proves we minted the token, not that it was minted for this
    # seller, and one seller's token must not transact on another's storefront.
    #
    # user_id=None matches only guest rows, so one filter covers both directions.
    return Customer.objects.filter(
        id=payload["customer_id"],
        seller_id=storefront.owner_id,
        user_id=user.id if user is not None else None,
    ).first()


def _signed_in(request):
    return request.user if request.user.is_authenticated else None


def buyer_from_request(request, storefront) -> Customer | None:
    return read_buyer_customer(
        request.headers.get(BUYER_SESSION_HEADER), storefront, _signed_in(request)
    )


def purchases_buyer_from_request(request, storefront) -> Customer | None:
    return read_buyer_customer(
        request.headers.get(PURCHASES_SESSION_HEADER),
        storefront,
        _signed_in(request),
        PURCHASES_SCOPE,
    )
