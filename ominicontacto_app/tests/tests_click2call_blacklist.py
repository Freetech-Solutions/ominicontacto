# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions

from __future__ import unicode_literals

from mock import MagicMock, patch

from django.test import SimpleTestCase
from django.utils.translation import gettext as _

from ominicontacto_app.services.click2call import (
    BLACKLIST_REDIS_KEY,
    Click2CallOriginator,
    telefono_en_blacklist,
    validar_telefono_click2call,
)


class TelefonoEnBlacklistTests(SimpleTestCase):

    def test_en_blacklist(self):
        redis_conn = MagicMock()
        redis_conn.sismember.return_value = True
        self.assertTrue(telefono_en_blacklist('3511111111', redis_connection=redis_conn))
        redis_conn.sismember.assert_called_once_with(
            BLACKLIST_REDIS_KEY, '3511111111')

    def test_no_en_blacklist(self):
        redis_conn = MagicMock()
        redis_conn.sismember.return_value = False
        self.assertFalse(telefono_en_blacklist('3511111111', redis_connection=redis_conn))

    def test_error_redis_fail_closed(self):
        redis_conn = MagicMock()
        redis_conn.sismember.side_effect = Exception('redis down')
        self.assertTrue(
            telefono_en_blacklist('3511111111', redis_connection=redis_conn, fail_closed=True))
        self.assertFalse(
            telefono_en_blacklist('3511111111', redis_connection=redis_conn, fail_closed=False))


class Click2CallOriginatorBlacklistTests(SimpleTestCase):

    def setUp(self):
        self.originator = Click2CallOriginator()
        self.originator.gearman_client = MagicMock()
        self.agente = MagicMock()
        self.agente.id = 7

    @patch('ominicontacto_app.services.click2call.telefono_en_blacklist', return_value=True)
    def test_call_originate_bloquea_blacklist(self, _mock_bl):
        error = self.originator.call_originate(
            self.agente, 1, '1', 10, '3519999999', 'contactos')
        self.assertIsNotNone(error)
        self.assertIn('Robinson', error)
        self.originator.gearman_client.submit_job.assert_not_called()

    @patch('ominicontacto_app.services.click2call.Click2CallOriginator._check_rate_limit_and_concurrency', return_value=None)
    @patch('ominicontacto_app.services.click2call.telefono_en_blacklist', return_value=False)
    def test_call_originate_permite_numero_limpio(self, _mock_bl, _mock_rl):
        error = self.originator.call_originate(
            self.agente, 1, '1', 10, '3511111111', 'contactos')
        self.assertIsNone(error)
        self.originator.gearman_client.submit_job.assert_called_once()

    @patch('ominicontacto_app.services.click2call.telefono_en_blacklist', return_value=True)
    def test_call_external_bloquea_blacklist(self, _mock_bl):
        error = self.originator.call_external(self.agente, '3519999999')
        self.assertIsNotNone(error)
        self.assertEqual(
            error,
            _('El número está en la lista Robinson (blacklist) y no puede ser llamado.'),
        )
        self.originator.gearman_client.submit_job.assert_not_called()

    @patch('ominicontacto_app.services.click2call.Click2CallOriginator._check_rate_limit_and_concurrency', return_value=None)
    @patch('ominicontacto_app.services.click2call.telefono_en_blacklist', return_value=True)
    def test_call_agent_no_consulta_blacklist(self, mock_bl, _mock_rl):
        destino = MagicMock()
        destino.id = 99
        error = self.originator.call_agent(self.agente, destino)
        self.assertIsNone(error)
        mock_bl.assert_not_called()
        self.originator.gearman_client.submit_job.assert_called_once()


class Click2CallOriginatorSecurityTests(SimpleTestCase):

    def setUp(self):
        self.originator = Click2CallOriginator()
        self.originator.gearman_client = MagicMock()
        self.agente = MagicMock()
        self.agente.id = 42

    def test_validar_telefono_click2call_rechaza_inyeccion_sip(self):
        invalidos = [
            '',
            '   ',
            '123456@evil.trunk',
            '123456;transport=tcp',
            'PJSIP/1001',
            '12345\r\nX-Evil: 1',
            '1',
            '1' * 30,
            'abc12345',
        ]
        for raw in invalidos:
            cleaned, err = validar_telefono_click2call(raw)
            self.assertIsNone(cleaned, f'Debería rechazar {raw!r}')
            self.assertIsNotNone(err, f'Debería devolver error para {raw!r}')

    def test_validar_telefono_click2call_acepta_formatos_validos(self):
        validos = [
            ('3511111111', '3511111111'),
            (' +5491144556677 ', '+5491144556677'),
            ('*123#', '*123#'),
        ]
        for raw, esperado in validos:
            cleaned, err = validar_telefono_click2call(raw)
            self.assertEqual(cleaned, esperado)
            self.assertIsNone(err)

    @patch('ominicontacto_app.services.click2call.telefono_en_blacklist', return_value=False)
    def test_call_external_rechaza_telefono_malicioso_sin_encolar_gearman(self, _mock_bl):
        error = self.originator.call_external(self.agente, '123456@otrotrunk')
        self.assertIsNotNone(error)
        self.originator.gearman_client.submit_job.assert_not_called()

    @patch('ominicontacto_app.services.click2call.telefono_en_blacklist', return_value=False)
    def test_call_originate_rechaza_telefono_malicioso_sin_encolar_gearman(self, _mock_bl):
        error = self.originator.call_originate(
            self.agente, 1, '1', 10, '123456;foo=bar', 'contactos')
        self.assertIsNotNone(error)
        self.originator.gearman_client.submit_job.assert_not_called()

    def test_rate_limit_bloquea_cuando_agente_esta_oncall(self):
        redis_conn = MagicMock()
        redis_conn.hmget.return_value = ['ONCALL', '1700000000.1']
        error = self.originator._check_rate_limit_and_concurrency(
            self.agente.id, redis_connection=redis_conn)
        self.assertIsNotNone(error)
        self.assertIn('llamada', error.lower())
        redis_conn.incr.assert_not_called()

    def test_rate_limit_bloquea_por_exceso_por_agente(self):
        redis_conn = MagicMock()
        redis_conn.hmget.return_value = ['READY', '']
        redis_conn.incr.side_effect = [6, 1]
        error = self.originator._check_rate_limit_and_concurrency(
            self.agente.id, redis_connection=redis_conn)
        self.assertIsNotNone(error)
        self.assertIn('límite', error.lower())

    def test_rate_limit_bloquea_por_exceso_global(self):
        redis_conn = MagicMock()
        redis_conn.hmget.return_value = ['READY', '']
        redis_conn.incr.side_effect = [1, 201]
        error = self.originator._check_rate_limit_and_concurrency(
            self.agente.id, redis_connection=redis_conn)
        self.assertIsNotNone(error)
        self.assertIn('límite global', error.lower())

    def test_rate_limit_permite_dentro_de_cuota(self):
        redis_conn = MagicMock()
        redis_conn.hmget.return_value = ['READY', '']
        redis_conn.incr.side_effect = [1, 1]
        error = self.originator._check_rate_limit_and_concurrency(
            self.agente.id, redis_connection=redis_conn)
        self.assertIsNone(error)
        self.assertEqual(redis_conn.expire.call_count, 2)
