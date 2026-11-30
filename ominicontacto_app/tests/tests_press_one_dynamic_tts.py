# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import json
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from ominicontacto_app.services.press_one.dynamic_tts import (
    DynamicTtsError,
    cleanup_dynamic_tts,
    resolve_contact_field_text,
    synthesize_contact_field,
)
from ominicontacto_app.tests.factories import ContactoFactory


class ResolveContactFieldTests(TestCase):

    def setUp(self):
        self.contacto = ContactoFactory()

    def test_resolve_campo_de_bd(self):
        datos = self.contacto.obtener_datos()
        campo = None
        valor = None
        for key, val in datos.items():
            if val and 'telefono' not in key.lower():
                campo, valor = key, str(val).strip()
                break
        self.assertIsNotNone(campo)
        self.assertEqual(
            resolve_contact_field_text(self.contacto.id, campo),
            valor,
        )

    def test_resolve_override(self):
        self.assertEqual(
            resolve_contact_field_text(self.contacto.id, 'nombre', texto_override='Pedro'),
            'Pedro',
        )

    def test_resolve_missing(self):
        self.assertIsNone(
            resolve_contact_field_text(self.contacto.id, 'campo_inexistente_xyz'),
        )


class SynthesizeDynamicTtsTests(TestCase):

    @patch('ominicontacto_app.services.press_one.dynamic_tts._publish_wav_to_asterisk')
    @patch('ominicontacto_app.services.press_one.dynamic_tts.ConversorDeAudioService')
    @patch('ominicontacto_app.services.press_one.dynamic_tts.GeneradorTTS')
    @patch('ominicontacto_app.services.press_one.dynamic_tts.default_storage')
    def test_synthesize_ok(self, mock_storage, mock_gen_cls, mock_conv_cls, mock_pub):
        mock_gen_cls.return_value.generar_archivo.return_value = 'audios_reproduccion/tmp.wav'
        mock_storage.path.return_value = '/tmp/raw.wav'
        mock_storage.exists.return_value = False

        with patch('ominicontacto_app.services.press_one.dynamic_tts.os.path.isfile',
                   return_value=True), \
                patch('ominicontacto_app.services.press_one.dynamic_tts.os.remove'), \
                patch('ominicontacto_app.services.press_one.dynamic_tts.tempfile.mkstemp',
                      return_value=(3, '/tmp/converted.wav')), \
                patch('ominicontacto_app.services.press_one.dynamic_tts.os.close'):
            path = synthesize_contact_field(
                campana_id=14,
                contacto_id=1,
                campo='nombre',
                call_id='call1',
                texto='Juan',
            )

        self.assertTrue(path.startswith('oml/po_dyn_'))
        mock_pub.assert_called_once()
        mock_conv_cls.return_value._convertir_audio.assert_called_once()
        # Sin PressOneConfig → default espeak / es
        mock_gen_cls.return_value.generar_archivo.assert_called_once()
        kwargs = mock_gen_cls.return_value.generar_archivo.call_args.kwargs
        self.assertEqual(kwargs['servicio'], 'espeak')
        self.assertEqual(kwargs['voz'], 'es')

    @patch('ominicontacto_app.services.press_one.dynamic_tts._publish_wav_to_asterisk')
    @patch('ominicontacto_app.services.press_one.dynamic_tts.ConversorDeAudioService')
    @patch('ominicontacto_app.services.press_one.dynamic_tts.GeneradorTTS')
    @patch('ominicontacto_app.services.press_one.dynamic_tts.default_storage')
    def test_synthesize_usa_tts_de_campana(self, mock_storage, mock_gen_cls, mock_conv_cls, mock_pub):
        from ominicontacto_app.models import PressOneConfig
        from ominicontacto_app.tests.factories import CampanaFactory, QueueFactory
        from ominicontacto_app.models import Campana

        campana = CampanaFactory(type=Campana.TYPE_DIALER)
        QueueFactory(campana=campana, es_press_one=True)
        PressOneConfig.objects.create(
            campana=campana,
            tts_service='gtts',
            tts_voice='gtts_es_com.mx',
        )

        mock_gen_cls.return_value.generar_archivo.return_value = 'audios_reproduccion/tmp.wav'
        mock_storage.path.return_value = '/tmp/raw.wav'
        mock_storage.exists.return_value = False

        with patch('ominicontacto_app.services.press_one.dynamic_tts.os.path.isfile',
                   return_value=True), \
                patch('ominicontacto_app.services.press_one.dynamic_tts.os.remove'), \
                patch('ominicontacto_app.services.press_one.dynamic_tts.tempfile.mkstemp',
                      return_value=(3, '/tmp/converted.wav')), \
                patch('ominicontacto_app.services.press_one.dynamic_tts.os.close'):
            synthesize_contact_field(
                campana_id=campana.id,
                contacto_id=1,
                campo='nombre',
                call_id='call2',
                texto='Ana',
            )

        kwargs = mock_gen_cls.return_value.generar_archivo.call_args.kwargs
        self.assertEqual(kwargs['servicio'], 'gtts')
        self.assertEqual(kwargs['voz'], ['es', 'com.mx'])

    def test_synthesize_sin_texto(self):
        with self.assertRaises(DynamicTtsError):
            synthesize_contact_field(
                campana_id=14,
                contacto_id=1,
                campo='nombre',
                texto='  ',
            )

    @patch('ominicontacto_app.services.press_one.dynamic_tts._delete_wav_from_asterisk')
    def test_cleanup(self, mock_del):
        cleanup_dynamic_tts('oml/po_dyn_abc_nombre_12345678')
        mock_del.assert_called_once_with('po_dyn_abc_nombre_12345678.wav')


class PressOneTtsApiTests(TestCase):
    databases = {'default', 'replica'}

    @patch('api_app.views.press_one_tts.synthesize_contact_field')
    def test_endpoint_ok(self, mock_synth):
        mock_synth.return_value = 'oml/po_dyn_x'
        url = reverse('api_press_one_tts')
        resp = self.client.post(
            url,
            data=json.dumps({
                'campana_id': 14,
                'contacto_id': 1,
                'campo': 'nombre',
                'call_id': 'c1',
                'texto': 'Ana',
            }),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body['audio'], 'oml/po_dyn_x')

    @patch('api_app.views.press_one_tts.cleanup_dynamic_tts')
    def test_cleanup_endpoint(self, mock_clean):
        url = reverse('api_press_one_tts_cleanup')
        resp = self.client.post(
            url,
            data=json.dumps({'audio': 'oml/po_dyn_x'}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        mock_clean.assert_called_once_with('oml/po_dyn_x')
