from django.db import migrations
from django.db.models import Count, Q


def copy_storefront_currency(apps, schema_editor):
    """Give each seller the currency their storefronts already price in.

    Prefers the storefront with the most Stripe Prices, since those are fixed in
    Stripe and can't change currency. A seller whose storefronts priced plans in
    different currencies can't be reconciled here; that is printed so the
    out-of-step Prices can be found and replaced.
    """
    AppUser = apps.get_model("accounts", "AppUser")
    StoreFront = apps.get_model("store", "StoreFront")

    for user in AppUser.objects.filter(storefronts__isnull=False).distinct():
        storefronts = (
            StoreFront.objects.filter(owner=user)
            .annotate(priced=Count(
                "products__plans",
                filter=Q(products__plans__stripe_price_id__isnull=False),
            ))
            .order_by("-priced", "id")
        )
        chosen = storefronts[0]
        user.currency = chosen.currency
        user.save(update_fields=["currency"])

        mixed = {s.currency for s in storefronts if s.priced and s.currency != chosen.currency}
        if mixed:
            print(
                f"\n  AppUser {user.pk}: kept {chosen.currency}, but storefronts also "
                f"have Stripe Prices in {', '.join(sorted(mixed))}"
            )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0007_appuser_currency"),
        ("store", "0006_storefront_currency"),
        ("products", "0004_plan_uniq_plan_stripe_price_id_and_more"),
    ]

    operations = [
        migrations.RunPython(copy_storefront_currency, migrations.RunPython.noop),
    ]
