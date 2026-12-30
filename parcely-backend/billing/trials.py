"""One free trial per customer per product.

A cancelled subscription cannot be restarted, so coming back makes a new one, and giving
that the plan's full trial would let a buyer cancel and resubscribe forever without paying.
"""

from datetime import timedelta

from django.utils import timezone

from billing.models import Subscription

# Stripe refuses a trial_end under 48 hours away. The rest is slack for the request itself.
MIN_REMAINING = timedelta(hours=48, minutes=5)


def trial_for(customer, plan) -> dict:
    """The trial a new subscription gets, as Stripe's subscription_data takes it.

    {"trial_period_days": n} for a first trial. {"trial_end": timestamp} when an earlier
    trial of this product, on any of its plans, has not run out: it ends when it always
    would have. {} for none. `customer` is None before the buyer has verified.
    """
    if not plan.trial_period_days:
        return {}
    earlier = (
        Subscription.objects.filter(
            customer=customer, product_id=plan.product_id, trial_end__isnull=False
        )
        .order_by("trial_end")
        .first()
        if customer
        else None
    )
    if earlier is None:
        return {"trial_period_days": plan.trial_period_days}
    if earlier.trial_end > timezone.now() + MIN_REMAINING:
        return {"trial_end": int(earlier.trial_end.timestamp())}
    return {}
