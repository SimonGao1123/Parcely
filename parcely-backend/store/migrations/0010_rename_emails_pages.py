from django.db import migrations


def rename(apps, schema_editor):
    """`emails` is now a fixed route, so a page with that slug would be unreachable."""
    Page = apps.get_model("store", "Page")
    for page in Page.objects.filter(slug="emails"):
        n = 2
        while Page.objects.filter(storefront_id=page.storefront_id, slug=f"emails-{n}").exists():
            n += 1
        Page.objects.filter(pk=page.pk).update(slug=f"emails-{n}")


class Migration(migrations.Migration):
    dependencies = [("store", "0009_email_system")]
    operations = [migrations.RunPython(rename, migrations.RunPython.noop)]
