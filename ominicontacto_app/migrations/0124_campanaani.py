# Generated manually

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('ominicontacto_app', '0123_add_voicebot_transport_agente_profile'),
    ]

    operations = [
        migrations.CreateModel(
            name='CampanaAni',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('numero', models.CharField(max_length=20)),
                ('creado', models.DateTimeField(auto_now_add=True)),
                ('campana', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='anis',
                    to='ominicontacto_app.campana',
                )),
            ],
            options={
                'ordering': ['id'],
            },
        ),
        migrations.AddConstraint(
            model_name='campanaani',
            constraint=models.UniqueConstraint(
                fields=('campana', 'numero'),
                name='campanaani_campana_numero_uniq',
            ),
        ),
        migrations.AddIndex(
            model_name='campanaani',
            index=models.Index(fields=['campana'], name='campanaani_campana_idx'),
        ),
    ]
