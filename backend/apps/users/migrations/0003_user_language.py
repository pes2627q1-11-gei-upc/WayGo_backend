from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0002_remove_user_first_name_remove_user_last_name_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="language",
            field=models.CharField(
                choices=[("es", "Español"), ("ca", "Català"), ("en", "English")],
                default="ca",
                max_length=2,
            ),
        ),
    ]
