# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import json
from unittest.mock import patch

from django.forms import ValidationError
from django.test import RequestFactory, TestCase
from django.urls import reverse

from ominicontacto_app.forms.base import PressOneConfigForm, QueueDialerForm
from ominicontacto_app.models import (
    ArchivoDeAudio, CalificacionCliente, Campana, OpcionCalificacion,
    PressOneConfig, PressOneOpcion, PressOnePregunta, PressOneRespuesta, Queue)
from ominicontacto_app.services.press_one.audio_segments import (
    normalize_espacios_segmentos, parse_plantilla_a_segmentos, validate_segmentos)
from ominicontacto_app.services.tts.generador import ESPEAK_ID
from ominicontacto_app.tests.factories import (
    CampanaFactory, ContactoFactory, QueueFactory, UserFactory)
from ominicontacto_app.views_archivo_de_audio import (
    ArchivoAudioTTSCreateAjaxView, crear_archivo_audio_desde_tts)


class PressOneConfigFormTests(TestCase):

    def setUp(self):
        self.campana = CampanaFactory(type=Campana.TYPE_DIALER)
        QueueFactory(campana=self.campana, es_press_one=True)
        self.audio = ArchivoDeAudio.objects.create(descripcion='audio_press_one_test')

    def _arbol(self, **overrides):
        data = {
            'pregunta_raiz_temp_id': 'q1',
            'preguntas': [{
                'temp_id': 'q1',
                'nombre': 'Pregunta 1',
                'orden': 1,
                'audio_id': self.audio.id,
                'timeout': 5,
                'max_reintentos': 2,
                'opciones': [
                    {
                        'dtmf': '1',
                        'etiqueta': '',
                        'calificacion_nombre': 'Interesado',
                        'accion': PressOneOpcion.ACCION_DERIVAR_AGENTES,
                        'siguiente_temp_id': None,
                    },
                    {
                        'dtmf': '2',
                        'etiqueta': '',
                        'calificacion_nombre': 'No interesado',
                        'accion': PressOneOpcion.ACCION_FINALIZAR,
                        'siguiente_temp_id': None,
                    },
                ],
            }],
        }
        data.update(overrides)
        return data

    def test_form_guarda_arbol_y_calificaciones(self):
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='Interesado', tipo=OpcionCalificacion.NO_ACCION)
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='No interesado', tipo=OpcionCalificacion.NO_ACCION)
        form = PressOneConfigForm(
            data={
                'audio_inicial': self.audio.id,
                'audio_final': self.audio.id,
                'arbol_json': json.dumps(self._arbol()),
            },
            calificaciones_choices=['Interesado', 'No interesado'],
        )
        self.assertTrue(form.is_valid(), form.errors)
        config = form.save(self.campana)
        self.assertEqual(config.preguntas.count(), 1)
        pregunta = config.preguntas.get()
        self.assertEqual(pregunta.opciones.count(), 2)
        self.assertEqual(config.pregunta_raiz_id, pregunta.id)
        self.assertEqual(config.audio_inicial_id, self.audio.id)
        self.assertEqual(config.audio_final_id, self.audio.id)
        self.assertEqual(pregunta.audio_id, self.audio.id)
        self.assertEqual(config.audio_inicial_modo, PressOneConfig.MODO_ARCHIVO)
        self.assertTrue(
            OpcionCalificacion.objects.filter(
                campana=self.campana, nombre='Interesado').exists())

    def test_form_requiere_audio_bitacora(self):
        form = PressOneConfigForm(
            data={
                'audio_inicial': '',
                'audio_final': self.audio.id,
                'audio_inicial_modo': PressOneConfig.MODO_ARCHIVO,
                'audio_final_modo': PressOneConfig.MODO_ARCHIVO,
                'audio_inicial_tts': '[]',
                'audio_final_tts': '[]',
                'arbol_json': json.dumps(self._arbol()),
            },
            calificaciones_choices=['Interesado', 'No interesado'],
        )
        self.assertFalse(form.is_valid())

    def test_form_mvp_rechaza_dos_preguntas(self):
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='Interesado', tipo=OpcionCalificacion.NO_ACCION)
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='No interesado', tipo=OpcionCalificacion.NO_ACCION)
        arbol = self._arbol()
        arbol['preguntas'].append({
            'temp_id': 'q2',
            'nombre': 'Pregunta 2',
            'orden': 2,
            'audio_id': self.audio.id,
            'timeout': 5,
            'max_reintentos': 2,
            'opciones': [{
                'dtmf': '1',
                'etiqueta': '',
                'calificacion_nombre': 'Interesado',
                'accion': PressOneOpcion.ACCION_FINALIZAR,
                'siguiente_temp_id': None,
            }],
        })
        form = PressOneConfigForm(
            data={
                'audio_inicial': self.audio.id,
                'audio_final': self.audio.id,
                'arbol_json': json.dumps(arbol),
            },
            calificaciones_choices=['Interesado', 'No interesado'],
        )
        self.assertFalse(form.is_valid())
        self.assertIn('arbol_json', form.errors)

    def test_form_mvp_rechaza_accion_siguiente(self):
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='Interesado', tipo=OpcionCalificacion.NO_ACCION)
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='No interesado', tipo=OpcionCalificacion.NO_ACCION)
        arbol = self._arbol()
        arbol['preguntas'][0]['opciones'][0]['accion'] = PressOneOpcion.ACCION_SIGUIENTE
        arbol['preguntas'][0]['opciones'][0]['siguiente_temp_id'] = 'q1'
        form = PressOneConfigForm(
            data={
                'audio_inicial': self.audio.id,
                'audio_final': self.audio.id,
                'arbol_json': json.dumps(arbol),
            },
            calificaciones_choices=['Interesado', 'No interesado'],
        )
        self.assertFalse(form.is_valid())
        self.assertIn('arbol_json', form.errors)

    def test_form_secuencia_tts_guarda_segmentos(self):
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='Interesado', tipo=OpcionCalificacion.NO_ACCION)
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='No interesado', tipo=OpcionCalificacion.NO_ACCION)
        secuencia = [
            {'tipo': 'fijo', 'texto': 'Estimado ', 'audio_id': None},
            {'tipo': 'dinamico', 'campo': 'nombre'},
            {'tipo': 'fijo', 'texto': ' su deuda es ', 'audio_id': None},
            {'tipo': 'dinamico', 'campo': 'deuda'},
        ]
        arbol = self._arbol()
        arbol['preguntas'][0]['audio_modo'] = PressOneConfig.MODO_TTS
        arbol['preguntas'][0]['audio_id'] = None
        arbol['preguntas'][0]['audio_secuencia'] = secuencia
        form = PressOneConfigForm(
            data={
                'audio_inicial': '',
                'audio_final': '',
                'audio_inicial_modo': PressOneConfig.MODO_TTS,
                'audio_final_modo': PressOneConfig.MODO_TTS,
                'audio_inicial_tts': json.dumps(secuencia),
                'audio_final_tts': json.dumps([
                    {'tipo': 'fijo', 'texto': 'Gracias', 'audio_id': None},
                ]),
                'tts_service': ESPEAK_ID,
                'tts_voice': 'espeak_es',
                'arbol_json': json.dumps(arbol),
            },
            calificaciones_choices=['Interesado', 'No interesado'],
            campos_contacto=['nombre', 'deuda', 'telefono'],
        )
        self.assertTrue(form.is_valid(), form.errors)
        with patch(
            'ominicontacto_app.services.press_one.materialize_tts.'
            'materialize_press_one_config_tts',
            return_value=0,
        ):
            config = form.save(self.campana)
        self.assertEqual(config.audio_inicial_modo, PressOneConfig.MODO_TTS)
        self.assertIsNone(config.audio_inicial_id)
        self.assertIn('nombre', config.audio_inicial_tts)
        self.assertEqual(config.tts_service, ESPEAK_ID)
        self.assertEqual(config.tts_voice, 'espeak_es')
        pregunta = config.preguntas.get()
        self.assertEqual(pregunta.audio_modo, PressOneConfig.MODO_TTS)
        self.assertIsNone(pregunta.audio_id)
        self.assertIn('deuda', pregunta.audio_tts)

    def test_form_guarda_motor_y_voz_tts(self):
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='Interesado', tipo=OpcionCalificacion.NO_ACCION)
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='No interesado', tipo=OpcionCalificacion.NO_ACCION)
        form = PressOneConfigForm(
            data={
                'audio_inicial': self.audio.id,
                'audio_final': self.audio.id,
                'tts_service': 'gtts',
                'tts_voice': 'gtts_es_com.mx',
                'arbol_json': json.dumps(self._arbol()),
            },
            calificaciones_choices=['Interesado', 'No interesado'],
        )
        self.assertTrue(form.is_valid(), form.errors)
        with patch(
            'ominicontacto_app.services.press_one.materialize_tts.'
            'materialize_press_one_config_tts',
            return_value=0,
        ):
            config = form.save(self.campana)
        self.assertEqual(config.tts_service, 'gtts')
        self.assertEqual(config.tts_voice, 'gtts_es_com.mx')

    def test_form_rechaza_voz_tts_de_otro_motor(self):
        form = PressOneConfigForm(
            data={
                'audio_inicial': self.audio.id,
                'audio_final': self.audio.id,
                'tts_service': ESPEAK_ID,
                'tts_voice': 'gtts_es_es',
                'arbol_json': json.dumps(self._arbol()),
            },
            calificaciones_choices=['Interesado', 'No interesado'],
        )
        self.assertFalse(form.is_valid())
        self.assertIn('tts_voice', form.errors)

    def test_form_rematerializa_si_cambia_tts(self):
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='Interesado', tipo=OpcionCalificacion.NO_ACCION)
        OpcionCalificacion.objects.create(
            campana=self.campana, nombre='No interesado', tipo=OpcionCalificacion.NO_ACCION)
        PressOneConfig.objects.create(
            campana=self.campana,
            audio_inicial=self.audio,
            audio_final=self.audio,
            tts_service=ESPEAK_ID,
            tts_voice='espeak_es',
        )
        form = PressOneConfigForm(
            data={
                'audio_inicial': self.audio.id,
                'audio_final': self.audio.id,
                'tts_service': ESPEAK_ID,
                'tts_voice': 'espeak_es-419',
                'arbol_json': json.dumps(self._arbol()),
            },
            calificaciones_choices=['Interesado', 'No interesado'],
        )
        self.assertTrue(form.is_valid(), form.errors)
        with patch(
            'ominicontacto_app.services.press_one.materialize_tts.'
            'materialize_press_one_config_tts',
            return_value=0,
        ) as mock_mat:
            form.save(self.campana)
        mock_mat.assert_called_once()
        self.assertTrue(mock_mat.call_args.kwargs.get('force_regenerate'))

    def test_form_secuencia_rechaza_campo_invalido(self):
        secuencia = [
            {'tipo': 'fijo', 'texto': 'Hola ', 'audio_id': None},
            {'tipo': 'dinamico', 'campo': 'campo_inexistente'},
        ]
        arbol = self._arbol()
        form = PressOneConfigForm(
            data={
                'audio_inicial': '',
                'audio_final': self.audio.id,
                'audio_inicial_modo': PressOneConfig.MODO_TTS,
                'audio_final_modo': PressOneConfig.MODO_ARCHIVO,
                'audio_inicial_tts': json.dumps(secuencia),
                'audio_final_tts': '[]',
                'arbol_json': json.dumps(arbol),
            },
            calificaciones_choices=['Interesado', 'No interesado'],
            campos_contacto=['nombre', 'deuda'],
        )
        self.assertFalse(form.is_valid())

    def test_form_requiere_siguiente_pregunta(self):
        arbol = self._arbol()
        arbol['preguntas'][0]['opciones'][0] = {
            'dtmf': '1',
            'calificacion_nombre': 'Mas info',
            'accion': PressOneOpcion.ACCION_SIGUIENTE,
            'siguiente_temp_id': None,
        }
        form = PressOneConfigForm(data={
            'audio_inicial': self.audio.id,
            'audio_final': self.audio.id,
            'arbol_json': json.dumps(arbol),
        }, calificaciones_choices=['Mas info'])
        self.assertFalse(form.is_valid())

    def test_queue_dialer_incluye_choice_press_one(self):
        form = QueueDialerForm()
        choices = [c[0] for c in form.fields['tipo_destino_dialer'].choices]
        self.assertIn(Queue.DESTINO_DIALER_PRESS_ONE, choices)

    def test_queue_dialer_press_one_limpia_destino(self):
        form = QueueDialerForm(data={
            'name': self.campana.nombre,
            'campana': self.campana.id,
            'maxlen': 5,
            'wrapuptime': 2,
            'servicelevel': 0,
            'strategy': 'rrmemory',
            'weight': 0,
            'wait': 30,
            'summarize_percentage': 0,
            'transcription_percentage': 0,
            'dial_timeout': 25,
            'initial_boost_factor': 1.0,
            'tipo_destino_dialer': Queue.DESTINO_DIALER_PRESS_ONE,
            'destino_dialer': '',
        }, instance=self.campana.queue_campana)
        form.is_valid()
        self.assertNotIn('destino_dialer', form.errors)
        self.assertIsNone(form.cleaned_data.get('destino_dialer'))


class AudioSegmentsHelperTests(TestCase):

    def test_parse_plantilla(self):
        segs = parse_plantilla_a_segmentos(
            'Estimado {{ nombre }}, deuda {{ deuda }}.')
        self.assertEqual(segs[0]['tipo'], 'fijo')
        self.assertEqual(segs[1], {'tipo': 'dinamico', 'campo': 'nombre'})
        self.assertEqual(segs[3], {'tipo': 'dinamico', 'campo': 'deuda'})

    def test_normalize_espacios_entre_fijo_y_dinamico(self):
        segs = normalize_espacios_segmentos([
            {'tipo': 'fijo', 'texto': 'Estimado', 'audio_id': None},
            {'tipo': 'dinamico', 'campo': 'nombre'},
            {'tipo': 'fijo', 'texto': 'Usted posee', 'audio_id': None},
            {'tipo': 'dinamico', 'campo': 'dni'},
        ])
        self.assertEqual(segs[0]['texto'], 'Estimado ')
        self.assertEqual(segs[2]['texto'], ' Usted posee ')

    def test_normalize_no_agrega_espacio_antes_de_puntuacion(self):
        segs = normalize_espacios_segmentos([
            {'tipo': 'dinamico', 'campo': 'nombre'},
            {'tipo': 'fijo', 'texto': ', bienvenido', 'audio_id': None},
        ])
        self.assertEqual(segs[1]['texto'], ', bienvenido')

    def test_validate_segmentos_ok(self):
        cleaned = validate_segmentos(
            [
                {'tipo': 'fijo', 'texto': 'Hola', 'audio_id': None},
                {'tipo': 'dinamico', 'campo': 'nombre'},
            ],
            campos_validos=['nombre', 'deuda'],
        )
        self.assertEqual(len(cleaned), 2)
        self.assertEqual(cleaned[0]['texto'], 'Hola ')

    def test_validate_segmentos_campo_invalido(self):
        with self.assertRaises(ValidationError):
            validate_segmentos(
                [{'tipo': 'dinamico', 'campo': 'x'}],
                campos_validos=['nombre'],
            )


class PressOneRedisPayloadTests(TestCase):

    def setUp(self):
        self.campana = CampanaFactory(type=Campana.TYPE_DIALER)
        QueueFactory(campana=self.campana, es_press_one=True)
        self.audio = ArchivoDeAudio.objects.create(descripcion='audio_redis_po')
        self.calif = OpcionCalificacion.objects.create(
            campana=self.campana, nombre='Interesado', tipo=OpcionCalificacion.NO_ACCION)

    def _config_con_secuencia(self):
        from ominicontacto_app.services.press_one.audio_segments import dumps_segmentos
        secuencia = [
            {'tipo': 'fijo', 'texto': 'Estimado ', 'audio_id': None},
            {'tipo': 'dinamico', 'campo': 'nombre'},
        ]
        config = PressOneConfig.objects.create(
            campana=self.campana,
            audio_inicial_modo=PressOneConfig.MODO_TTS,
            audio_inicial_tts=dumps_segmentos(secuencia),
            audio_final_modo=PressOneConfig.MODO_ARCHIVO,
            audio_final=self.audio,
            audio_final_tts='',
        )
        pregunta = PressOnePregunta.objects.create(
            config=config,
            nombre='Pregunta 1',
            orden=1,
            audio_modo=PressOneConfig.MODO_ARCHIVO,
            audio=self.audio,
            timeout=5,
            max_reintentos=2,
        )
        PressOneOpcion.objects.create(
            pregunta=pregunta,
            dtmf='1',
            opcion_calificacion=self.calif,
            calificacion_nombre='Interesado',
            accion=PressOneOpcion.ACCION_DERIVAR_AGENTES,
        )
        config.pregunta_raiz = pregunta
        config.save(update_fields=['pregunta_raiz'])
        return config

    def test_build_payload_segmentos_y_opciones(self):
        from ominicontacto_app.services.press_one.redis_payload import (
            build_press_one_redis_payload)
        config = self._config_con_secuencia()
        payload = build_press_one_redis_payload(config)
        self.assertEqual(payload['campana_id'], self.campana.id)
        self.assertEqual(payload['audio_inicial']['modo'], PressOneConfig.MODO_TTS)
        self.assertEqual(payload['audio_inicial']['segmentos'][1]['campo'], 'nombre')
        self.assertEqual(payload['audio_final']['modo'], PressOneConfig.MODO_ARCHIVO)
        preg = list(payload['preguntas'].values())[0]
        self.assertEqual(preg['opciones']['1']['accion'], PressOneOpcion.ACCION_DERIVAR_AGENTES)
        self.assertEqual(preg['opciones']['1']['calificacion'], 'Interesado')

    def test_press_one_family_create_dict_json(self):
        from ominicontacto_app.services.asterisk.redis_database import PressOneFamily
        config = self._config_con_secuencia()
        family = PressOneFamily()
        data = family._create_dict(config)
        self.assertIn('JSON', data)
        parsed = json.loads(data['JSON'])
        self.assertEqual(parsed['config_id'], config.id)
        self.assertEqual(
            family._get_nombre_family(config),
            'OML:PRESSONE:{0}'.format(self.campana.id))

    def test_campana_family_pressone_flag(self):
        from ominicontacto_app.services.asterisk.redis_database import CampanaFamily
        family = CampanaFamily()
        data = family._create_dict(self.campana)
        self.assertEqual(data['PRESSONE'], '1')
        self.campana.queue_campana.es_press_one = False
        self.campana.queue_campana.save(update_fields=['es_press_one'])
        data_off = family._create_dict(self.campana)
        self.assertEqual(data_off['PRESSONE'], '0')


class PressOneMaterializeTtsTests(TestCase):

    def setUp(self):
        self.campana = CampanaFactory(type=Campana.TYPE_DIALER)
        QueueFactory(campana=self.campana, es_press_one=True)

    @patch('ominicontacto_app.services.press_one.materialize_tts.crear_archivo_audio_desde_tts')
    def test_materialize_asigna_audio_id_a_fijos(self, mock_crear):
        from ominicontacto_app.services.press_one.audio_segments import dumps_segmentos
        from ominicontacto_app.services.press_one.materialize_tts import (
            materialize_press_one_config_tts)

        audio_a = ArchivoDeAudio.objects.create(descripcion='po_mat_a')
        audio_b = ArchivoDeAudio.objects.create(descripcion='po_mat_b')
        mock_crear.side_effect = [audio_a, audio_b]

        secuencia = [
            {'tipo': 'fijo', 'texto': 'Estimado ', 'audio_id': None},
            {'tipo': 'dinamico', 'campo': 'nombre'},
            {'tipo': 'fijo', 'texto': 'bienvenido', 'audio_id': None},
        ]
        config = PressOneConfig.objects.create(
            campana=self.campana,
            audio_inicial_modo=PressOneConfig.MODO_TTS,
            audio_inicial_tts=dumps_segmentos(secuencia),
            audio_final_modo=PressOneConfig.MODO_ARCHIVO,
            audio_final_tts='',
            tts_service=ESPEAK_ID,
            tts_voice='espeak_es',
        )
        n = materialize_press_one_config_tts(config)
        self.assertEqual(n, 2)
        self.assertEqual(mock_crear.call_count, 2)
        self.assertEqual(mock_crear.call_args_list[0].kwargs['tts_service'], ESPEAK_ID)
        self.assertEqual(mock_crear.call_args_list[0].kwargs['tts_voice'], 'espeak_es')
        config.refresh_from_db()
        segs = json.loads(config.audio_inicial_tts)
        self.assertEqual(segs[0]['audio_id'], audio_a.id)
        self.assertEqual(segs[1]['tipo'], 'dinamico')
        self.assertEqual(segs[2]['audio_id'], audio_b.id)

    @patch('ominicontacto_app.services.press_one.materialize_tts.crear_archivo_audio_desde_tts')
    def test_materialize_usa_voz_de_config_y_force_regenerate(self, mock_crear):
        from ominicontacto_app.services.press_one.audio_segments import dumps_segmentos
        from ominicontacto_app.services.press_one.materialize_tts import (
            materialize_press_one_config_tts)

        viejo = ArchivoDeAudio.objects.create(descripcion='po_mat_old')
        nuevo = ArchivoDeAudio.objects.create(descripcion='po_mat_new')
        mock_crear.return_value = nuevo

        config = PressOneConfig.objects.create(
            campana=self.campana,
            audio_inicial_modo=PressOneConfig.MODO_TTS,
            audio_inicial_tts=dumps_segmentos([
                {'tipo': 'fijo', 'texto': 'Hola', 'audio_id': viejo.id},
            ]),
            audio_final_modo=PressOneConfig.MODO_ARCHIVO,
            audio_final_tts='',
            tts_service='gtts',
            tts_voice='gtts_es_com.mx',
        )
        n = materialize_press_one_config_tts(config, force_regenerate=True)
        self.assertEqual(n, 1)
        mock_crear.assert_called_once()
        self.assertEqual(mock_crear.call_args.kwargs['tts_service'], 'gtts')
        self.assertEqual(mock_crear.call_args.kwargs['tts_voice'], 'gtts_es_com.mx')
        config.refresh_from_db()
        segs = json.loads(config.audio_inicial_tts)
        self.assertEqual(segs[0]['audio_id'], nuevo.id)

    @patch('ominicontacto_app.services.press_one.materialize_tts.crear_archivo_audio_desde_tts')
    def test_materialize_idempotente_si_ya_tiene_audio(self, mock_crear):
        from ominicontacto_app.services.press_one.audio_segments import dumps_segmentos
        from ominicontacto_app.services.press_one.materialize_tts import (
            materialize_press_one_config_tts)

        existente = ArchivoDeAudio.objects.create(descripcion='po_mat_exist')
        secuencia = [
            {'tipo': 'fijo', 'texto': 'Hola', 'audio_id': existente.id},
        ]
        config = PressOneConfig.objects.create(
            campana=self.campana,
            audio_inicial_modo=PressOneConfig.MODO_TTS,
            audio_inicial_tts=dumps_segmentos(secuencia),
            audio_final_modo=PressOneConfig.MODO_ARCHIVO,
            audio_final_tts='',
        )
        n = materialize_press_one_config_tts(config)
        self.assertEqual(n, 0)
        mock_crear.assert_not_called()

    @patch('ominicontacto_app.services.press_one.materialize_tts.crear_archivo_audio_desde_tts')
    def test_payload_redis_incluye_path_tras_materialize(self, mock_crear):
        from ominicontacto_app.services.press_one.audio_segments import dumps_segmentos
        from ominicontacto_app.services.press_one.materialize_tts import (
            materialize_press_one_config_tts)
        from ominicontacto_app.services.press_one.redis_payload import (
            build_press_one_redis_payload)

        audio = ArchivoDeAudio.objects.create(descripcion='po_mat_path')
        audio.audio_asterisk = 'audio_asterisk_predefinido/po_mat_path.wav'
        audio.save()
        mock_crear.return_value = audio

        config = PressOneConfig.objects.create(
            campana=self.campana,
            audio_inicial_modo=PressOneConfig.MODO_TTS,
            audio_inicial_tts=dumps_segmentos([
                {'tipo': 'fijo', 'texto': 'Hola mundo', 'audio_id': None},
            ]),
            audio_final_modo=PressOneConfig.MODO_ARCHIVO,
            audio_final_tts='',
        )
        pregunta = PressOnePregunta.objects.create(
            config=config, nombre='Q', orden=1,
            audio_modo=PressOneConfig.MODO_ARCHIVO, audio=audio,
            timeout=5, max_reintentos=1)
        config.pregunta_raiz = pregunta
        config.save(update_fields=['pregunta_raiz'])

        materialize_press_one_config_tts(config)
        config.refresh_from_db()
        with patch(
            'ominicontacto_app.services.press_one.redis_payload.convert_audio_asterisk_path_astdb',
            return_value='oml/po_mat_path',
        ):
            payload = build_press_one_redis_payload(config)
        self.assertEqual(
            payload['audio_inicial']['segmentos'][0]['audio'], 'oml/po_mat_path')


class CrearArchivoAudioDesdeTtsTests(TestCase):

    @patch('ominicontacto_app.views_archivo_de_audio.convertir_archivo_audio')
    @patch('ominicontacto_app.views_archivo_de_audio.GeneradorTTS.generar_archivo')
    def test_helper_crea_archivo_de_audio(self, mock_generar, mock_convertir):
        mock_generar.return_value = 'audio/archivo_tts_ok.wav'

        audio = crear_archivo_audio_desde_tts(
            descripcion='bienvenida_press_one',
            tts_service=ESPEAK_ID,
            tts_voice='espeak_es',
            tts_text='Bienvenido a la encuesta',
        )

        self.assertIsNotNone(audio.id)
        self.assertEqual(audio.descripcion, 'bienvenida_press_one')
        mock_generar.assert_called_once()
        mock_convertir.assert_called_once_with(audio)
        self.assertTrue(
            ArchivoDeAudio.objects.filter(descripcion='bienvenida_press_one').exists())

    def test_helper_rechaza_texto_vacio(self):
        with self.assertRaises(ValidationError):
            crear_archivo_audio_desde_tts(
                descripcion='audio_sin_texto',
                tts_service=ESPEAK_ID,
                tts_voice='espeak_es',
                tts_text='',
            )

    def test_helper_rechaza_voz_incorrecta(self):
        with self.assertRaises(ValidationError):
            crear_archivo_audio_desde_tts(
                descripcion='audio_voz_mala',
                tts_service=ESPEAK_ID,
                tts_voice='gtts_es_es',
                tts_text='Hola',
            )


class ArchivoAudioTTSCreateAjaxViewTests(TestCase):

    def setUp(self):
        self.factory = RequestFactory()
        self.user = UserFactory(is_staff=True, is_supervisor=True)
        self.url = reverse('create_archivo_audio_tts')

    def _post_json(self, payload):
        request = self.factory.post(
            self.url,
            data=json.dumps(payload),
            content_type='application/json',
        )
        request.user = self.user
        return ArchivoAudioTTSCreateAjaxView.as_view()(request)

    @patch('ominicontacto_app.views_archivo_de_audio.convertir_archivo_audio')
    @patch('ominicontacto_app.views_archivo_de_audio.GeneradorTTS.generar_archivo')
    def test_endpoint_ok(self, mock_generar, mock_convertir):
        mock_generar.return_value = 'audio/ajax_tts_ok.wav'
        response = self._post_json({
            'descripcion': 'despedida_press_one',
            'tts_service': ESPEAK_ID,
            'tts_voice': 'espeak_es',
            'tts_text': 'Gracias por responder',
        })
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content.decode('utf-8'))
        self.assertEqual(data['descripcion'], 'despedida_press_one')
        self.assertTrue(ArchivoDeAudio.objects.filter(id=data['id']).exists())
        mock_convertir.assert_called_once()

    def test_endpoint_sin_texto_400(self):
        response = self._post_json({
            'descripcion': 'sin_texto_ajax',
            'tts_service': ESPEAK_ID,
            'tts_voice': 'espeak_es',
            'tts_text': '',
        })
        self.assertEqual(response.status_code, 400)
        data = json.loads(response.content.decode('utf-8'))
        self.assertIn('error', data)


class PressOneRespuestaApiTests(TestCase):
    databases = {'default', 'replica'}

    def setUp(self):
        self.campana = CampanaFactory(type=Campana.TYPE_DIALER)
        QueueFactory(campana=self.campana, es_press_one=True)
        self.audio = ArchivoDeAudio.objects.create(descripcion='audio_po_resp')
        self.calif = OpcionCalificacion.objects.create(
            campana=self.campana, nombre='Interesado', tipo=OpcionCalificacion.NO_ACCION)
        self.config = PressOneConfig.objects.create(
            campana=self.campana,
            audio_inicial=self.audio,
            audio_final=self.audio,
        )
        self.pregunta = PressOnePregunta.objects.create(
            config=self.config, nombre='P1', orden=1, audio=self.audio)
        self.config.pregunta_raiz = self.pregunta
        self.config.save(update_fields=['pregunta_raiz'])
        self.opcion = PressOneOpcion.objects.create(
            pregunta=self.pregunta,
            dtmf='1',
            accion=PressOneOpcion.ACCION_DERIVAR_AGENTES,
            opcion_calificacion=self.calif,
            calificacion_nombre='Interesado',
        )
        self.url = reverse('api_press_one_respuesta')

    def _post(self, payload):
        return self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type='application/json',
        )

    def test_registrar_ok_append_only(self):
        contacto = ContactoFactory()
        before_calif = CalificacionCliente.objects.count()
        resp = self._post({
            'campana_id': self.campana.id,
            'config_id': self.config.id,
            'pregunta_id': self.pregunta.id,
            'dtmf': '1',
            'callid': 'call-po-1',
            'contacto_id': contacto.id,
        })
        self.assertEqual(resp.status_code, 200, resp.content)
        body = resp.json()
        self.assertEqual(body['status'], 'OK')
        self.assertTrue(PressOneRespuesta.objects.filter(pk=body['id']).exists())
        row = PressOneRespuesta.objects.get(pk=body['id'])
        self.assertEqual(row.dtmf, '1')
        self.assertEqual(row.callid, 'call-po-1')
        self.assertEqual(row.opcion_id, self.opcion.id)
        self.assertEqual(row.opcion_calificacion_id, self.calif.id)
        self.assertEqual(row.contacto_id, contacto.id)
        self.assertEqual(CalificacionCliente.objects.count(), before_calif)

    def test_dtmf_sin_opcion_422(self):
        resp = self._post({
            'campana_id': self.campana.id,
            'pregunta_id': self.pregunta.id,
            'dtmf': '9',
            'callid': 'call-po-bad',
        })
        self.assertEqual(resp.status_code, 422)
        self.assertEqual(PressOneRespuesta.objects.count(), 0)

    def test_campana_no_press_one_404(self):
        otra = CampanaFactory(type=Campana.TYPE_DIALER)
        QueueFactory(campana=otra, es_press_one=False)
        resp = self._post({
            'campana_id': otra.id,
            'pregunta_id': self.pregunta.id,
            'dtmf': '1',
            'callid': 'call-x',
        })
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(PressOneRespuesta.objects.count(), 0)

    def test_faltan_campos_400(self):
        resp = self._post({'campana_id': self.campana.id, 'dtmf': '1'})
        self.assertEqual(resp.status_code, 400)
