# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions
#
# This file is part of OMniLeads

"""Regresión IDOR: supervisor solo actúa sobre agentes bajo su responsabilidad."""

from __future__ import unicode_literals

from unittest.mock import MagicMock, patch

from django.urls import reverse
from rest_framework import status

from ominicontacto_app.models import User
from ominicontacto_app.tests.utiles import OMLBaseTest, PASSWORD


class AccionSobreAgenteOwnershipAPITest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(AccionSobreAgenteOwnershipAPITest, self).setUp()
        self.supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        self.admin = self.crear_supervisor_profile(rol=User.ADMINISTRADOR)
        self.agente = self.crear_agente_profile()
        self.campana = self.crear_campana_manual(user=self.supervisor.user)
        self.url = reverse('api_accion_sobre_agente', kwargs={'pk': self.agente.id})

    def _post_accion(self, user):
        self.client.logout()
        self.client.login(username=user.username, password=PASSWORD)
        return self.client.post(
            self.url,
            data={'accion': 'logout'},
            format='json',
        )

    @patch(
        'api_app.views.supervisor.SupervisorActivityAmiManager'
        '.ejecutar_accion_sobre_agente',
        return_value=None,
    )
    def test_supervisor_sin_asignacion_recibe_403(self, mock_accion):
        response = self._post_accion(self.supervisor.user)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        mock_accion.assert_not_called()

    @patch(
        'api_app.views.supervisor.SupervisorActivityAmiManager'
        '.ejecutar_accion_sobre_agente',
        return_value=None,
    )
    def test_supervisor_con_agente_asignado_ok(self, mock_accion):
        self._hacer_miembro(self.agente, self.campana)
        response = self._post_accion(self.supervisor.user)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data.get('status'), 'OK')
        mock_accion.assert_called_once()

    @patch(
        'api_app.views.supervisor.SupervisorActivityAmiManager'
        '.ejecutar_accion_sobre_agente',
        return_value=None,
    )
    def test_administrador_sin_asignacion_ok(self, mock_accion):
        response = self._post_accion(self.admin.user)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data.get('status'), 'OK')
        mock_accion.assert_called_once()


class SupervisorCampanasFiltroAgentAPITest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(SupervisorCampanasFiltroAgentAPITest, self).setUp()
        self.supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        self.agente = self.crear_agente_profile()
        self.campana = self.crear_campana_manual(user=self.supervisor.user)
        self.url = reverse('api_campanas_de_supervisor')
        self.client.login(
            username=self.supervisor.user.username, password=PASSWORD)

    def test_filtro_agent_sin_permiso_error(self):
        response = self.client.get(self.url, {'agent': self.agente.id})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data.get('status'), 'ERROR')
        self.assertIn('agente', response.data.get('message', '').lower())

    def test_filtro_agent_con_permiso_ok(self):
        self._hacer_miembro(self.agente, self.campana)
        response = self.client.get(self.url, {'agent': self.agente.id})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsInstance(response.data, list)


class SpyThreeWaySupervisorOwnershipAPITest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(SpyThreeWaySupervisorOwnershipAPITest, self).setUp()
        self.supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        self.otro_supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        self.agente = self.crear_agente_profile()
        self.campana = self.crear_campana_manual(user=self.supervisor.user)
        self.spy_url = reverse('api_call_spy')
        self.three_way_url = reverse('api_three_way_conf')
        self.client.login(
            username=self.supervisor.user.username, password=PASSWORD)

    def _redis_oncall(self, agent_id):
        r_client = MagicMock()
        r_client.ping.return_value = True
        r_client.publish.return_value = 1
        r_client.hgetall.return_value = {
            'STATUS': 'ONCALL',
            'CALLID': 'call-propia',
            'NODE_ID': 'acd01',
        }
        return r_client

    @patch('api_app.views.transfer.create_redis_connection')
    def test_spy_agent_ajeno_403(self, mock_redis):
        mock_redis.return_value = self._redis_oncall(self.agente.id)
        response = self.client.post(
            self.spy_url,
            data={'agent_id': self.agente.id},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        mock_redis.return_value.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_spy_ignora_supervisor_id_del_body(self, mock_redis):
        self._hacer_miembro(self.agente, self.campana)
        r_client = self._redis_oncall(self.agente.id)
        mock_redis.return_value = r_client
        response = self.client.post(
            self.spy_url,
            data={
                'agent_id': self.agente.id,
                'supervisor_id': self.otro_supervisor.id,
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(
            response.data.get('supervisor_id'), str(self.supervisor.id))
        self.assertEqual(
            response.data.get('supervisor_sip'),
            str(self.supervisor.sip_extension),
        )
        payload = r_client.publish.call_args[0][1]
        self.assertIn(
            '"supervisor_sip": "{0}"'.format(self.supervisor.sip_extension),
            payload,
        )
        self.assertNotIn(
            '"supervisor_sip": "{0}"'.format(self.otro_supervisor.sip_extension),
            payload,
        )

    @patch('api_app.views.transfer.create_redis_connection')
    def test_three_way_agent_ajeno_403(self, mock_redis):
        mock_redis.return_value = self._redis_oncall(self.agente.id)
        response = self.client.post(
            self.three_way_url,
            data={
                'agent_id': self.agente.id,
                'supervisor_id': self.otro_supervisor.id,
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        mock_redis.return_value.publish.assert_not_called()

    @patch('api_app.views.transfer.create_redis_connection')
    def test_three_way_usa_supervisor_de_sesion(self, mock_redis):
        self._hacer_miembro(self.agente, self.campana)
        r_client = self._redis_oncall(self.agente.id)
        mock_redis.return_value = r_client
        response = self.client.post(
            self.three_way_url,
            data={
                'agent_id': self.agente.id,
                'supervisor_id': self.otro_supervisor.id,
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(
            response.data.get('sip_number'),
            str(self.supervisor.sip_extension),
        )
        payload = r_client.publish.call_args[0][1]
        self.assertIn(
            '"sip_number": "{0}"'.format(self.supervisor.sip_extension),
            payload,
        )


class VoicebotHangupOwnershipAPITest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(VoicebotHangupOwnershipAPITest, self).setUp()
        self.supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        self.agente = self.crear_agente_profile()
        self.campana = self.crear_campana_manual(user=self.supervisor.user)
        self.url = reverse('api_call_voicebot_hangup')
        self.client.login(
            username=self.supervisor.user.username, password=PASSWORD)

    def _voicebot_call(self):
        return {
            'call_id': 'vb-call-1',
            'node_id': 'acd01',
            'status': 'ONCALL',
        }

    @patch('api_app.views.transfer.get_voicebot_call_from_hash')
    @patch('api_app.views.transfer.create_redis_connection')
    def test_agente_ajeno_403(self, mock_redis, mock_voicebot):
        r_client = MagicMock()
        r_client.ping.return_value = True
        r_client.publish.return_value = 1
        mock_redis.return_value = r_client
        mock_voicebot.return_value = self._voicebot_call()

        response = self.client.post(
            self.url,
            data={'agent_id': self.agente.id, 'call_id': 'vb-call-1'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        r_client.publish.assert_not_called()

    @patch('api_app.views.transfer.get_voicebot_call_from_hash')
    @patch('api_app.views.transfer.create_redis_connection')
    def test_agente_asignado_ok(self, mock_redis, mock_voicebot):
        self._hacer_miembro(self.agente, self.campana)
        r_client = MagicMock()
        r_client.ping.return_value = True
        r_client.publish.return_value = 1
        mock_redis.return_value = r_client
        mock_voicebot.return_value = self._voicebot_call()

        response = self.client.post(
            self.url,
            data={'agent_id': self.agente.id, 'call_id': 'vb-call-1'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        r_client.publish.assert_called_once()
