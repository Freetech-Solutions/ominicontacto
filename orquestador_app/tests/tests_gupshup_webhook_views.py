# -*- coding: utf-8 -*-

import hashlib
import hmac
import json
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework import status

from whatsapp_app.models import ConfiguracionProveedor
from whatsapp_app.tests.factories import ConfiguracionProveedorFactory, LineaFactory


APP_ID = 'gupshup-app-id'
APP_SECRET = 'gupshup-app-secret'
FAKE_SIGNATURE = '0' * 64


def _sign(body, secret=APP_SECRET):
    return hmac.new(
        secret.encode('utf-8'), body, hashlib.sha256).hexdigest()


class WebhookGupshupViewTest(TestCase):
    databases = {'default', 'replica'}

    body = json.dumps({
        'app': 'gupshup-app',
        'timestamp': 1700000000000,
        'type': 'message',
        'payload': {'id': 'msg-1', 'type': 'text', 'payload': {'text': 'hola'}},
    }).encode('utf-8')

    def setUp(self):
        patcher = patch(
            'ominicontacto_app.services.redis.redis_streams.RedisStreams.write_stream')
        self.write_stream = patcher.start()
        self.addCleanup(patcher.stop)
        self.url = reverse('webhook-gupshup', args=[APP_ID])

    def _post(self, url, body, signature=None):
        headers = {}
        if signature is not None:
            headers['HTTP_X_GUPSHUP_SIGNATURE'] = signature
        return self.client.post(
            url, data=body, content_type='application/json', **headers)

    def _create_line(self, configuracion):
        proveedor = ConfiguracionProveedorFactory(
            tipo_proveedor=ConfiguracionProveedor.TIPO_GUPSHUP)
        return LineaFactory(proveedor=proveedor, configuracion=configuracion)

    def test_rejects_unknown_line(self):
        response = self._post(
            reverse('webhook-gupshup', args=['UNKNOWN-APP']),
            self.body,
            _sign(self.body),
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.write_stream.assert_not_called()

    def test_rejects_line_without_secret(self):
        self._create_line({'app_name': 'app', 'app_id': APP_ID})
        response = self._post(self.url, self.body)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.write_stream.assert_not_called()

    def test_rejects_line_with_blank_secret(self):
        self._create_line({'app_name': 'app', 'app_id': APP_ID, 'app_secret': '   '})
        response = self._post(self.url, self.body, _sign(self.body, '   '))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.write_stream.assert_not_called()

    def test_rejects_missing_signature_header(self):
        self._create_line({'app_name': 'app', 'app_id': APP_ID, 'app_secret': APP_SECRET})
        response = self._post(self.url, self.body)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.write_stream.assert_not_called()

    def test_rejects_invalid_signature(self):
        self._create_line({'app_name': 'app', 'app_id': APP_ID, 'app_secret': APP_SECRET})
        response = self._post(self.url, self.body, FAKE_SIGNATURE)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.write_stream.assert_not_called()

    def test_accepts_valid_signature_with_app_secret(self):
        linea = self._create_line({
            'app_name': 'app', 'app_id': APP_ID, 'app_secret': APP_SECRET})
        response = self._post(self.url, self.body, _sign(self.body))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.write_stream.assert_called_once()
        self.assertEqual(self.write_stream.call_args[0][0], linea.get_stream_name)

    def test_accepts_valid_signature_with_sha256_prefix(self):
        linea = self._create_line({
            'app_name': 'app', 'app_id': APP_ID, 'app_secret': APP_SECRET})
        response = self._post(self.url, self.body, 'sha256=' + _sign(self.body))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.write_stream.assert_called_once()
        self.assertEqual(self.write_stream.call_args[0][0], linea.get_stream_name)

    def test_accepts_valid_signature_with_legacy_webhook_secret(self):
        linea = self._create_line({
            'app_name': 'app', 'app_id': APP_ID, 'webhook_secret': APP_SECRET})
        response = self._post(self.url, self.body, _sign(self.body))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.write_stream.assert_called_once()
        self.assertEqual(self.write_stream.call_args[0][0], linea.get_stream_name)
