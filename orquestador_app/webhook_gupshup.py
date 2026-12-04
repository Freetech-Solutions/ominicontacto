# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions

# This file is part of OMniLeads

# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License version 3,
# as published by the Free Software Foundation.

# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.

# You should have received a copy of the GNU Lesser General Public License
# along with this program.  If not, see http://www.gnu.org/licenses/.
#
import hashlib
import hmac
import logging

from django.http import HttpResponse
from django.conf import settings
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from whatsapp_app.models import Linea, ConfiguracionProveedor
from ominicontacto_app.services.redis.redis_streams import RedisStreams
from orquestador_app.meta_webhook_signature import build_webhook_plain_response

logger = logging.getLogger(__name__)


class WebhookGupshupView(APIView):
    permission_classes = [AllowAny]

    def dispatch(self, request, *args, **kwargs):
        self.redis_stream = RedisStreams()
        return super(
            WebhookGupshupView, self
        ).dispatch(request, *args, **kwargs)

    def _get_linea(self, identificador):
        return Linea.objects.filter(
            proveedor__tipo_proveedor=ConfiguracionProveedor.TIPO_GUPSHUP,
            configuracion__contains={
                'app_id': identificador
            }
        ).first()

    def _verify_signature(self, request, linea):
        """
        Valida la firma HMAC-SHA256 enviada por Gupshup en 'X-Gupshup-Signature'.
        Se usa 'app_secret' de la línea (con fallback a 'webhook_secret' por
        compatibilidad). Fail-closed: si la línea no existe o no tiene secreto
        configurado, se rechaza el request.
        """
        if not linea or not isinstance(linea.configuracion, dict):
            return False

        webhook_secret = (
            linea.configuracion.get('app_secret')
            or linea.configuracion.get('webhook_secret')
            or ''
        )
        if not isinstance(webhook_secret, str) or not webhook_secret.strip():
            logger.warning(
                "Webhook Gupshup (app_id=%s): no hay app_secret/webhook_secret configurado. "
                "Se rechaza el request.",
                linea.configuracion.get('app_id', 'desconocido')
            )
            return False

        signature_header = request.headers.get('X-Gupshup-Signature', '')
        if not signature_header:
            logger.warning(
                "Webhook Gupshup (app_id=%s): request sin header "
                "X-Gupshup-Signature.",
                linea.configuracion.get('app_id', 'desconocido')
            )
            return False

        expected = hmac.new(
            webhook_secret.encode('utf-8'),
            request.body,
            hashlib.sha256
        ).hexdigest()

        provided = signature_header.strip()
        if provided.startswith('sha256='):
            provided = provided[len('sha256='):]

        if not hmac.compare_digest(provided, expected):
            logger.warning(
                "Webhook Gupshup (app_id=%s): firma invalida. "
                "Posible solicitud no autorizada.",
                linea.configuracion.get('app_id', 'desconocido')
            )
            return False

        return True

    def get(self, request, identificador):
        return build_webhook_plain_response("OK", status.HTTP_200_OK)

    def post(self, request, identificador):
        linea = self._get_linea(identificador)
        if linea is None:
            logger.warning(
                "Webhook Gupshup: no se encontro Linea para app_id=%s", identificador)
            return HttpResponse(status=status.HTTP_403_FORBIDDEN)
        if not self._verify_signature(request, linea):
            return HttpResponse(status=status.HTTP_403_FORBIDDEN)

        self.redis_stream.write_stream(
            linea.get_stream_name,
            request.body,
            max_stream_length=settings.WHATSAPP_WEBHOOK_STREAM_MAXLEN,
        )
        return HttpResponse(status=status.HTTP_200_OK)
