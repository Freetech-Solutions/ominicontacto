# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions
#
# This file is part of OMniLeads

"""Regresión IDOR: transfer/hold solo sobre la llamada activa del agente autenticado."""

from __future__ import unicode_literals

from unittest.mock import MagicMock, patch

from django.urls import reverse
from rest_framework import status

from api_app.views.transfer import (
    _resolve_owned_call_id,
    _validate_transfer_endpoint_or_response,
)
from ominicontacto_app.tests.utiles import OMLBaseTest, PASSWORD


class ResolveOwnedCallIdTest(OMLBaseTest):

    def setUp(self):
        super(ResolveOwnedCallIdTest, self).setUp()
        self.agente = self.crear_agente_profile()

    def test_sin_llamada_activa_devuelve_400(self):
        r_client = MagicMock()
        r_client.hget.return_value = None
        call_id, err = _resolve_owned_call_id(r_client, self.agente, '1.1')
        self.assertIsNone(call_id)
        self.assertEqual(err.status_code, status.HTTP_400_BAD_REQUEST)

    def test_call_id_ajeno_devuelve_403(self):
        r_client = MagicMock()
        r_client.hget.return_value = b'mi-call-id'
        call_id, err = _resolve_owned_call_id(r_client, self.agente, 'otra-call')
        self.assertIsNone(call_id)
        self.assertEqual(err.status_code, status.HTTP_403_FORBIDDEN)

    def test_call_id_propio_ok(self):
        r_client = MagicMock()
        r_client.hget.return_value = b'mi-call-id'
        call_id, err = _resolve_owned_call_id(r_client, self.agente, 'mi-call-id')
        self.assertIsNone(err)
        self.assertEqual(call_id, 'mi-call-id')

    def test_sin_call_id_usa_redis(self):
        r_client = MagicMock()
        r_client.hget.return_value = 'mi-call-id'
        call_id, err = _resolve_owned_call_id(r_client, self.agente, None)
        self.assertIsNone(err)
        self.assertEqual(call_id, 'mi-call-id')


class TransferBlindOwnershipAPITest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(TransferBlindOwnershipAPITest, self).setUp()
        self.agente = self.crear_agente_profile()
        self.agente.grupo.call_off_camp = True
        self.agente.grupo.save()
        self.url = reverse('api_transfer_blind_endpoint')
        self.client.login(username=self.agente.user.username, password=PASSWORD)

    def _redis(self, call_id=b'call-propia', blacklisted=0):
        r_client = MagicMock()
        r_client.ping.return_value = True
        r_client.hget.return_value = call_id
        r_client.sismember.return_value = blacklisted
        r_client.publish.return_value = 1
        return r_client

    @patch('api_app.views.transfer.create_redis_connection')
    def test_call_id_ajeno_es_rechazado(self, mock_redis):
        mock_redis.return_value = self._redis(b'call-propia')
        response = self.client.post(
            self.url,
            data={
                'call_id': 'call-ajena',
                'endpoint': '1144556677',
                'agent_id': '999',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        mock_redis.return_value.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_ignora_agent_id_del_cliente_y_usa_sesion(self, mock_redis):
        r_client = self._redis(b'call-propia')
        mock_redis.return_value = r_client
        response = self.client.post(
            self.url,
            data={
                'call_id': 'call-propia',
                'endpoint': '1144556677',
                'agent_id': '999',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        payload = r_client.publish.call_args[0][1]
        self.assertIn('"agent_id": "{0}"'.format(self.agente.id), payload)
        self.assertNotIn('"agent_id": "999"', payload)


class HoldCallOwnershipAPITest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(HoldCallOwnershipAPITest, self).setUp()
        self.agente = self.crear_agente_profile()
        self.url = reverse('api_call_hold')
        self.client.login(username=self.agente.user.username, password=PASSWORD)

    @patch('api_app.views.transfer.write_hold_activity_event_v2')
    @patch('api_app.views.transfer.create_redis_connection')
    def test_hold_con_call_id_ajeno_es_rechazado(self, mock_redis, mock_write):
        r_client = MagicMock()
        r_client.ping.return_value = True
        r_client.hget.return_value = b'call-propia'
        r_client.publish.return_value = 1
        mock_redis.return_value = r_client

        response = self.client.post(
            self.url,
            data={'call_id': 'call-ajena'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        mock_write.assert_not_called()
        r_client.publish.assert_not_called()


class ValidateTransferEndpointTest(OMLBaseTest):

    def test_acepta_solo_telefonos_puros(self):
        for value in ('+5491112345678', '098*', '1144556677', '*99#', '1002'):
            endpoint, err = _validate_transfer_endpoint_or_response(value)
            self.assertIsNone(err, msg=value)
            self.assertEqual(endpoint, value)

    def test_rechaza_protocolos_sip_pjsip_y_libres(self):
        for value in (
            'PJSIP/1002',
            'PJSIP/1144556677@trunk_caro',
            'PJSIP/1144556677@10.0.0.1',
            'SIP/1002@webrtc',
            'SIP/1144556677@evil.com',
            'Local/999@from-internal',
            'IAX2/peer/123',
            'http://evil',
            '1144556677&PJSIP/2000',
            '1144556677;transport=tcp',
            '1',
            '',
            'a' * 200,
        ):
            endpoint, err = _validate_transfer_endpoint_or_response(value)
            self.assertIsNone(endpoint, msg=value)
            self.assertEqual(err.status_code, status.HTTP_400_BAD_REQUEST, msg=value)


class TransferBlindEndpointValidationAPITest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(TransferBlindEndpointValidationAPITest, self).setUp()
        self.agente = self.crear_agente_profile()
        self.url = reverse('api_transfer_blind_endpoint')
        self.client.login(username=self.agente.user.username, password=PASSWORD)

    @patch('api_app.views.transfer.create_redis_connection')
    def test_endpoint_invalido_no_publica(self, mock_redis):
        r_client = MagicMock()
        r_client.ping.return_value = True
        r_client.hget.return_value = b'call-propia'
        r_client.publish.return_value = 1
        mock_redis.return_value = r_client

        response = self.client.post(
            self.url,
            data={
                'call_id': 'call-propia',
                'endpoint': 'Local/evil@default',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        r_client.publish.assert_not_called()


class HangupLegOwnershipAPITest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(HangupLegOwnershipAPITest, self).setUp()
        self.agente = self.crear_agente_profile()
        self.url = reverse('api_call_hangup_leg')
        self.client.login(username=self.agente.user.username, password=PASSWORD)

    def _redis(self, call_id=b'call-propia'):
        r_client = MagicMock()
        r_client.ping.return_value = True
        r_client.hget.return_value = call_id
        r_client.publish.return_value = 1
        return r_client

    @patch('api_app.views.transfer.create_redis_connection')
    def test_call_id_ajeno_es_rechazado(self, mock_redis):
        mock_redis.return_value = self._redis(b'call-propia')
        response = self.client.post(
            self.url,
            data={'call_id': 'call-ajena'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        mock_redis.return_value.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_channel_id_solo_sin_call_id_es_rechazado(self, mock_redis):
        mock_redis.return_value = self._redis(b'call-propia')
        response = self.client.post(
            self.url,
            data={'channel_id': 'PJSIP/ajeno-0001'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        mock_redis.return_value.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_call_propia_publica_unique_id_de_sesion(self, mock_redis):
        r_client = self._redis(b'call-propia')
        mock_redis.return_value = r_client
        response = self.client.post(
            self.url,
            data={'call_id': 'call-propia', 'channel_id': 'PJSIP/otro'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        payload = r_client.publish.call_args[0][1]
        self.assertIn('"unique_id": "call-propia"', payload)
        self.assertNotIn('channel_id', payload)


class TransferConsultOwnershipAPITest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(TransferConsultOwnershipAPITest, self).setUp()
        self.agente = self.crear_agente_profile()
        self.otro_agente = self.crear_agente_profile()
        self.start_url = reverse('api_transfer_consult_start')
        self.complete_url = reverse('api_transfer_consult_complete')
        self.cancel_url = reverse('api_transfer_consult_cancel')
        self.client.login(username=self.agente.user.username, password=PASSWORD)

    def _redis(self, call_id=b'call-propia'):
        r_client = MagicMock()
        r_client.ping.return_value = True
        r_client.hget.return_value = call_id
        r_client.publish.return_value = 1
        return r_client

    @patch('api_app.views.transfer.create_redis_connection')
    def test_consult_start_call_ajena_403(self, mock_redis):
        mock_redis.return_value = self._redis(b'call-propia')
        response = self.client.post(
            self.start_url,
            data={
                'call_id': 'call-ajena',
                'target_agent_id': self.otro_agente.id,
                'agent_id': '999',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        mock_redis.return_value.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_consult_start_usa_agente_de_sesion(self, mock_redis):
        r_client = self._redis(b'call-propia')
        mock_redis.return_value = r_client
        response = self.client.post(
            self.start_url,
            data={
                'call_id': 'call-propia',
                'target_agent_id': self.otro_agente.id,
                'agent_id': '999',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        payload = r_client.publish.call_args[0][1]
        self.assertIn('"agent_id": "{0}"'.format(self.agente.id), payload)
        self.assertNotIn('"agent_id": "999"', payload)

    @patch('api_app.views.transfer.create_redis_connection')
    def test_consult_start_endpoint_invalido(self, mock_redis):
        mock_redis.return_value = self._redis(b'call-propia')
        response = self.client.post(
            self.start_url,
            data={
                'call_id': 'call-propia',
                'endpoint': 'Local/evil@default',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        mock_redis.return_value.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_consult_complete_call_ajena_403(self, mock_redis):
        mock_redis.return_value = self._redis(b'call-propia')
        response = self.client.post(
            self.complete_url,
            data={'call_id': 'call-ajena', 'agent_id': '999'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        mock_redis.return_value.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_consult_cancel_call_ajena_403(self, mock_redis):
        mock_redis.return_value = self._redis(b'call-propia')
        response = self.client.post(
            self.cancel_url,
            data={'call_id': 'call-ajena', 'agent_id': '999'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        mock_redis.return_value.publish.assert_not_called()


class TransferExternalSecurityPolicyAPITest(OMLBaseTest):
    """Regresión: inyección PJSIP/SIP, call_off_camp, OML:BLACKLIST y consult dual."""

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(TransferExternalSecurityPolicyAPITest, self).setUp()
        self.agente = self.crear_agente_profile()
        self.agente.grupo.call_off_camp = True
        self.agente.grupo.save()
        self.otro_agente = self.crear_agente_profile()
        self.blind_url = reverse('api_transfer_blind_endpoint')
        self.three_way_url = reverse('api_transfer_3way')
        self.consult_start_url = reverse('api_transfer_consult_start')
        self.client.login(username=self.agente.user.username, password=PASSWORD)

    def _redis(self, call_id=b'call-propia', blacklisted=0):
        r_client = MagicMock()
        r_client.ping.return_value = True
        r_client.hget.return_value = call_id
        r_client.sismember.return_value = blacklisted
        r_client.publish.return_value = 1
        return r_client

    @patch('api_app.views.transfer.create_redis_connection')
    def test_rechaza_inyeccion_pjsip_sip_en_blind_3way_y_consult(self, mock_redis):
        r_client = self._redis()
        mock_redis.return_value = r_client
        payloads_maliciosos = (
            'PJSIP/1144556677@trunk_externo',
            'PJSIP/1144556677@10.0.0.1',
            'SIP/1144556677@evil.com',
            'PJSIP/1002',
            'Local/evil@default',
        )
        for url in (self.blind_url, self.three_way_url, self.consult_start_url):
            for bad_endpoint in payloads_maliciosos:
                response = self.client.post(
                    url,
                    data={'call_id': 'call-propia', 'endpoint': bad_endpoint},
                    format='json',
                )
                self.assertEqual(
                    response.status_code,
                    status.HTTP_400_BAD_REQUEST,
                    msg=f"{url} -> {bad_endpoint}",
                )
        r_client.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_bloquea_transferencia_externa_sin_call_off_camp(self, mock_redis):
        self.agente.grupo.call_off_camp = False
        self.agente.grupo.save()
        r_client = self._redis()
        mock_redis.return_value = r_client

        for url in (self.blind_url, self.three_way_url, self.consult_start_url):
            response = self.client.post(
                url,
                data={'call_id': 'call-propia', 'endpoint': '1144556677'},
                format='json',
            )
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN, msg=url)
        r_client.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_consult_a_agente_permitido_sin_call_off_camp(self, mock_redis):
        self.agente.grupo.call_off_camp = False
        self.agente.grupo.save()
        r_client = self._redis()
        mock_redis.return_value = r_client

        response = self.client.post(
            self.consult_start_url,
            data={'call_id': 'call-propia', 'target_agent_id': self.otro_agente.id},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        r_client.sismember.assert_not_called()
        r_client.publish.assert_called_once()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_bloquea_transferencia_a_numero_en_blacklist(self, mock_redis):
        r_client = self._redis(blacklisted=1)
        mock_redis.return_value = r_client

        for url in (self.blind_url, self.three_way_url, self.consult_start_url):
            response = self.client.post(
                url,
                data={'call_id': 'call-propia', 'endpoint': '1144556677'},
                format='json',
            )
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN, msg=url)
            r_client.sismember.assert_called_with('OML:BLACKLIST', '1144556677')
        r_client.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_fail_closed_si_falla_redis_en_blacklist(self, mock_redis):
        r_client = self._redis()
        r_client.sismember.side_effect = RuntimeError('Redis timeout')
        mock_redis.return_value = r_client

        response = self.client.post(
            self.blind_url,
            data={'call_id': 'call-propia', 'endpoint': '1144556677'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        r_client.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_consult_start_rechaza_target_agent_y_endpoint_simultaneos(self, mock_redis):
        r_client = self._redis()
        mock_redis.return_value = r_client

        response = self.client.post(
            self.consult_start_url,
            data={
                'call_id': 'call-propia',
                'target_agent_id': self.otro_agente.id,
                'endpoint': '1144556677',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        r_client.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_permite_numero_puro_con_call_off_camp_y_fuera_de_blacklist(self, mock_redis):
        r_client = self._redis(blacklisted=0)
        mock_redis.return_value = r_client

        for url in (self.blind_url, self.three_way_url, self.consult_start_url):
            response = self.client.post(
                url,
                data={'call_id': 'call-propia', 'endpoint': '+5491144556677'},
                format='json',
            )
            self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, msg=url)
        self.assertEqual(r_client.publish.call_count, 3)
