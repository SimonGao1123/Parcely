from django.db import migrations


def restore_storefront_currency(apps, schema_editor):
    # Reverse only: the column comes back with its default, so put each
    # storefront back on its owner's currency rather than leaving everything usd.
    StoreFront = apps.get_model("store", "StoreFront")
    for storefront in StoreFront.objects.select_related("owner"):
        storefront.currency = storefront.owner.currency
        storefront.save(update_fields=["currency"])


class Migration(migrations.Migration):

    dependencies = [
        ("store", "0006_storefront_currency"),
        # the backfill reads StoreFront.currency, so it must run before the drop
        ("accounts", "0008_backfill_appuser_currency"),
    ]

    operations = [
        migrations.RunPython(migrations.RunPython.noop, restore_storefront_currency),
        migrations.RemoveField(
            model_name="storefront",
            name="currency",
        ),
    ]
