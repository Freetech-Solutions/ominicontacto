# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions

# This file is part of OMniLeads

# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License version 3, as published by
# the Free Software Foundation.

# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.

# You should have received a copy of the GNU Lesser General Public License
# along with this program.  If not, see http://www.gnu.org/licenses/.
#
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse

from ominicontacto_app.tests.utiles import OMLBaseTest

SECRET = 'internal-test-secret'


@override_settings(OML_INTERNAL_SECRET=SECRET)
class NotifyAttendedMultinumCallTest(OMLBaseTest):

    def setUp(self):
        super(NotifyAttendedMultinumCallTest, self).setUp()
        self.url = reverse('api_notify_attended_multinum_call')
        self.agente = self.crear_agente_profile()
        self.data = {'agent_id': self.agente.id, 'phone': '351111111'}

    def _post(self, data=None, secret=None):
        headers = {}
        if secret is not None:
            headers['HTTP_X_OML_INTERNAL_SECRET'] = secret
        return self.client.post(self.url, data or self.data, **headers)

    @patch('api_app.views.system.AgentNotifier')
    def test_sin_header_devuelve_401(self, notifier):
        response = self._post()
        self.assertEqual(response.status_code, 401)
        notifier.assert_not_called()

    @patch('api_app.views.system.AgentNotifier')
    def test_secret_incorrecto_devuelve_401(self, notifier):
        response = self._post(secret='otro')
        self.assertEqual(response.status_code, 401)
        notifier.assert_not_called()

    @patch('api_app.views.system.AgentNotifier')
    def test_secret_vacio_devuelve_401(self, notifier):
        response = self._post(secret='')
        self.assertEqual(response.status_code, 401)
        notifier.assert_not_called()

    @override_settings(OML_INTERNAL_SECRET='')
    @patch('api_app.views.system.AgentNotifier')
    def test_secret_no_configurado_devuelve_401(self, notifier):
        response = self._post(secret='')
        self.assertEqual(response.status_code, 401)
        notifier.assert_not_called()

    @patch('api_app.views.system.AgentNotifier')
    def test_secret_correcto_notifica_al_agente(self, notifier):
        response = self._post(secret=SECRET)
        self.assertEqual(response.status_code, 200)
        notifier.return_value.notify_attended_multinum_call.assert_called_once_with(
            self.agente.user_id, '351111111')

    @patch('api_app.views.system.AgentNotifier')
    def test_agente_inexistente_devuelve_400(self, notifier):
        response = self._post(data={'agent_id': 999999, 'phone': '1'}, secret=SECRET)
        self.assertEqual(response.status_code, 400)
        notifier.assert_not_called()


class InternalSecretEndpointMixin(object):
    """Helpers compartidos para endpoints Asterisk autenticados con secret interno."""

    def _post(self, url, data=None, secret=None):
        headers = {}
        if secret is not None:
            headers['HTTP_X_OML_INTERNAL_SECRET'] = secret
        return self.client.post(url, data or {}, **headers)


@override_settings(OML_INTERNAL_SECRET=SECRET)
class NotifyCallBlockedTest(InternalSecretEndpointMixin, OMLBaseTest):

    def setUp(self):
        super(NotifyCallBlockedTest, self).setUp()
        self.url = reverse('api_notify_call_blocked')
        self.agente = self.crear_agente_profile()
        self.data = {
            'agent_id': self.agente.id,
            'phone_number': '351111111',
            'campaign_id': 1,
        }

    @patch('api_app.views.system.AgentNotifier')
    def test_sin_header_devuelve_401(self, notifier):
        response = self._post(self.url, self.data)
        self.assertEqual(response.status_code, 401)
        notifier.assert_not_called()

    @patch('api_app.views.system.AgentNotifier')
    def test_secret_incorrecto_devuelve_401(self, notifier):
        response = self._post(self.url, self.data, secret='otro')
        self.assertEqual(response.status_code, 401)
        notifier.assert_not_called()

    @patch('api_app.views.system.AgentNotifier')
    def test_secret_correcto_notifica_al_agente(self, notifier):
        response = self._post(self.url, self.data, secret=SECRET)
        self.assertEqual(response.status_code, 200)
        notifier.return_value.notify_call_blocked.assert_called_once()


@override_settings(OML_INTERNAL_SECRET=SECRET)
class PressOneRespuestaAuthTest(InternalSecretEndpointMixin, OMLBaseTest):

    def setUp(self):
        super(PressOneRespuestaAuthTest, self).setUp()
        self.url = reverse('api_press_one_respuesta')
        self.data = {
            'campana_id': 1,
            'pregunta_id': 1,
            'dtmf': '1',
            'callid': '1.1',
        }

    @patch('api_app.views.press_one_respuesta.registrar_respuesta')
    def test_sin_header_devuelve_401(self, registrar):
        response = self._post(self.url, self.data)
        self.assertEqual(response.status_code, 401)
        registrar.assert_not_called()

    @patch('api_app.views.press_one_respuesta.registrar_respuesta')
    def test_secret_correcto_persiste_respuesta(self, registrar):
        registrar.return_value.id = 42
        response = self._post(self.url, self.data, secret=SECRET)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['id'], 42)
        registrar.assert_called_once()


@override_settings(OML_INTERNAL_SECRET=SECRET)
class PressOneTtsAuthTest(InternalSecretEndpointMixin, OMLBaseTest):

    def setUp(self):
        super(PressOneTtsAuthTest, self).setUp()
        self.synth_url = reverse('api_press_one_tts')
        self.cleanup_url = reverse('api_press_one_tts_cleanup')
        self.synth_data = {
            'campana_id': 1,
            'contacto_id': 1,
            'campo': 'nombre',
            'texto': 'hola',
        }

    @patch('api_app.views.press_one_tts.synthesize_contact_field')
    def test_tts_sin_header_devuelve_401(self, synthesize):
        response = self._post(self.synth_url, self.synth_data)
        self.assertEqual(response.status_code, 401)
        synthesize.assert_not_called()

    @patch('api_app.views.press_one_tts.synthesize_contact_field')
    def test_tts_secret_correcto_sintetiza(self, synthesize):
        synthesize.return_value = 'oml/po_dyn_test'
        response = self._post(self.synth_url, self.synth_data, secret=SECRET)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['audio'], 'oml/po_dyn_test')
        synthesize.assert_called_once()

    @patch('api_app.views.press_one_tts.cleanup_dynamic_tts')
    def test_cleanup_sin_header_devuelve_401(self, cleanup):
        response = self._post(self.cleanup_url, {'audio': 'oml/po_dyn_test'})
        self.assertEqual(response.status_code, 401)
        cleanup.assert_not_called()

    @patch('api_app.views.press_one_tts.cleanup_dynamic_tts')
    def test_cleanup_secret_correcto(self, cleanup):
        response = self._post(self.cleanup_url, {'audio': 'oml/po_dyn_test'}, secret=SECRET)
        self.assertEqual(response.status_code, 200)
        cleanup.assert_called_once_with('oml/po_dyn_test')
