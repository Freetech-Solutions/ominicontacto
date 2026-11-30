# Generated manually for Press-One dialer MVP (models + flag)

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('ominicontacto_app', '0124_campanaani'),
    ]

    operations = [
        migrations.AddField(
            model_name='queue',
            name='es_press_one',
            field=models.BooleanField(default=False),
        ),
        migrations.CreateModel(
            name='PressOneConfig',
            fields=[
                ('id', models.AutoField(
                    auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('audio_inicial_modo', models.PositiveSmallIntegerField(
                    choices=[(1, 'Archivo'), (2, 'TTS')], default=1)),
                ('audio_inicial_tts', models.TextField(blank=True, default='')),
                ('audio_final_modo', models.PositiveSmallIntegerField(
                    choices=[(1, 'Archivo'), (2, 'TTS')], default=1)),
                ('audio_final_tts', models.TextField(blank=True, default='')),
                ('tts_service', models.CharField(
                    blank=True, default='espeak', max_length=32)),
                ('tts_voice', models.CharField(
                    blank=True, default='espeak_es', max_length=64)),
                ('audio_final', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name='press_one_final', to='ominicontacto_app.archivodeaudio')),
                ('audio_inicial', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name='press_one_inicial', to='ominicontacto_app.archivodeaudio')),
                ('campana', models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='press_one_config', to='ominicontacto_app.campana')),
            ],
        ),
        migrations.CreateModel(
            name='PressOnePregunta',
            fields=[
                ('id', models.AutoField(
                    auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=80)),
                ('orden', models.PositiveIntegerField(default=1)),
                ('audio_modo', models.PositiveSmallIntegerField(
                    choices=[(1, 'Archivo'), (2, 'TTS')], default=1)),
                ('audio_tts', models.TextField(blank=True, default='')),
                ('timeout', models.PositiveIntegerField(default=5)),
                ('max_reintentos', models.PositiveIntegerField(default=2)),
                ('audio', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name='press_one_preguntas', to='ominicontacto_app.archivodeaudio')),
                ('config', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='preguntas', to='ominicontacto_app.pressoneconfig')),
            ],
            options={
                'ordering': ['orden', 'id'],
                'unique_together': {('config', 'nombre')},
            },
        ),
        migrations.AddField(
            model_name='pressoneconfig',
            name='pregunta_raiz',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='+', to='ominicontacto_app.pressonepregunta'),
        ),
        migrations.CreateModel(
            name='PressOneOpcion',
            fields=[
                ('id', models.AutoField(
                    auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('dtmf', models.CharField(max_length=2)),
                ('etiqueta', models.CharField(blank=True, default='', max_length=120)),
                ('calificacion_nombre', models.CharField(blank=True, default='', max_length=50)),
                ('accion', models.PositiveSmallIntegerField(choices=[
                    (1, 'Guardar respuesta y finalizar'),
                    (2, 'Derivar a agentes'),
                    (3, 'Guardar respuesta + próxima pregunta'),
                ])),
                ('opcion_calificacion', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name='press_one_opciones', to='ominicontacto_app.opcioncalificacion')),
                ('pregunta', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='opciones', to='ominicontacto_app.pressonepregunta')),
                ('siguiente_pregunta', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='opciones_que_llegan', to='ominicontacto_app.pressonepregunta')),
            ],
            options={
                'unique_together': {('pregunta', 'dtmf')},
            },
        ),
        migrations.CreateModel(
            name='PressOneRespuesta',
            fields=[
                ('id', models.AutoField(
                    auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('callid', models.CharField(max_length=64)),
                ('dtmf', models.CharField(max_length=2)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('campana', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='press_one_respuestas', to='ominicontacto_app.campana')),
                ('config', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    to='ominicontacto_app.pressoneconfig')),
                ('contacto', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    to='ominicontacto_app.contacto')),
                ('opcion', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    to='ominicontacto_app.pressoneopcion')),
                ('opcion_calificacion', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    to='ominicontacto_app.opcioncalificacion')),
                ('pregunta', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    to='ominicontacto_app.pressonepregunta')),
            ],
            options={
                'ordering': ['-created_at'],
            },
        ),
        migrations.AddIndex(
            model_name='pressonerespuesta',
            index=models.Index(fields=['campana', 'callid'], name='pressoneres_campana_callid_idx'),
        ),
        migrations.AddIndex(
            model_name='pressonerespuesta',
            index=models.Index(
                fields=['callid', '-created_at'], name='pressoneres_callid_created_idx'),
        ),
    ]
