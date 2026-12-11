# Generated manually

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ominicontacto_app', '0125_press_one'),
    ]

    operations = [
        migrations.AlterField(
            model_name='agenteprofile',
            name='voicebot_extension',
            field=models.CharField(
                blank=True,
                max_length=16,
                null=True,
                validators=[
                    django.core.validators.RegexValidator(
                        message=(
                            'Debe ser una extensión numérica o número E.164 '
                            '(ej. 1066 o +13236578238).'
                        ),
                        regex='^\\+?\\d{1,15}$',
                    )
                ],
                verbose_name='Extensión voicebot (E.164)',
            ),
        ),
    ]
