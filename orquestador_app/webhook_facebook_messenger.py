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
import json
import logging

from django.http import HttpResponse
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from ominicontacto_app.services.redis.redis_streams import RedisStreams

from facebook_meta_app.models import PaginaMetaFacebook
from orquestador_app.meta_webhook_signature import verify_meta_webhook_signature

logger = logging.getLogger(__name__)


logger = logging.getLogger(__name__)


class WebhookFacebookMessengerView(APIView):
    permission_classes = [AllowAny]

    def dispatch(self, request, *args, **kwargs):
        self.redis_stream = RedisStreams()
        return super(WebhookFacebookMessengerView, self).dispatch(request, *args, **kwargs)

    def _get_page_from_payload(self, payload, app_id):
        entries = payload.get('entry', []) if isinstance(payload, dict) else []
        page_id = entries[0].get('id') if entries else None
        if page_id:
            page = PaginaMetaFacebook.objects.filter(
                page_id=page_id, is_active=True).first()
            if page:
                return page
        return PaginaMetaFacebook.objects.filter(app_id=app_id, is_active=True).first()

    def get(self, request, app_id):
        try:
            mode = request.GET.get("hub.mode", None)
            token = request.GET.get("hub.verify_token", None)
            challenge = request.GET.get("hub.challenge", None)
            if token:
                pagina = PaginaMetaFacebook.objects.filter(app_id=app_id).first()
                if mode and pagina:
                    if mode == "subscribe" and\
                       token == pagina.verify_token:
                        return HttpResponse(challenge, status=status.HTTP_200_OK)
                return HttpResponse(challenge, status=status.HTTP_403_FORBIDDEN)
            else:
                return HttpResponse(challenge, status=status.HTTP_200_OK)
        except Exception as e:
            logger.exception("Error en webhook facebook messenger: %s", e)
            return HttpResponse(challenge, status=status.HTTP_403_FORBIDDEN)

    def post(self, request, app_id):
        try:
            payload = json.loads(request.body.decode('utf-8'))
        except ValueError:
            logger.warning("Webhook Facebook: payload JSON invalido app_id=%s", app_id)
            return HttpResponse(status=status.HTTP_200_OK)

        pagina = self._get_page_from_payload(payload, app_id)
        if pagina is None:
            logger.warning(
                "Webhook Facebook Messenger: no se encontro pagina activa para app_id=%s", app_id)
            return HttpResponse(status=status.HTTP_403_FORBIDDEN)
        if not verify_meta_webhook_signature(
                request, pagina.app_secret, app_id, 'Facebook'):
            return HttpResponse(status=status.HTTP_403_FORBIDDEN)

        self.redis_stream.write_stream(
            pagina.get_stream_name, request.body, max_stream_length=100000)
        return HttpResponse(status=status.HTTP_200_OK)
