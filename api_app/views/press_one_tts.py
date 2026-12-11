# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions
#
# This file is part of OMniLeads

"""Endpoints Asterisk/ACD para TTS dinámico Press-One (efímero)."""

from __future__ import unicode_literals

import logging

from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from api_app.authentication import InternalSecretAuthentication, IsInternalComponent
from ominicontacto_app.services.press_one.dynamic_tts import (
    DynamicTtsError,
    cleanup_dynamic_tts,
    synthesize_contact_field,
)

logger = logging.getLogger(__name__)


class PressOneTtsView(APIView):
    """
    POST /api/v1/asterisk/press_one_tts/

    Body: campana_id, contacto_id, campo, call_id?, texto?
    Response: { "audio": "oml/po_dyn_..." }
    """
    authentication_classes = (InternalSecretAuthentication,)
    permission_classes = (IsInternalComponent,)
    http_method_names = ['post', 'POST']
    renderer_classes = (JSONRenderer,)

    def post(self, request, *args, **kwargs):
        data = request.data or {}
        campana_id = data.get('campana_id')
        contacto_id = data.get('contacto_id')
        campo = data.get('campo')
        call_id = data.get('call_id') or ''
        texto = data.get('texto')

        if not campo and texto is None:
            return Response(
                {'status': 'ERROR', 'message': _('campo o texto requerido')},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if texto is None and not contacto_id:
            return Response(
                {'status': 'ERROR', 'message': _('contacto_id requerido')},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            audio = synthesize_contact_field(
                campana_id=campana_id,
                contacto_id=contacto_id,
                campo=campo or 'texto',
                call_id=call_id,
                texto=texto,
            )
        except DynamicTtsError as exc:
            code = str(exc) or 'error'
            http = status.HTTP_422_UNPROCESSABLE_ENTITY
            if code == 'sin_texto':
                http = status.HTTP_404_NOT_FOUND
            return Response(
                {'status': 'ERROR', 'message': code},
                status=http,
            )
        except Exception:
            logger.exception('PressOneTtsView: error inesperado')
            return Response(
                {'status': 'ERROR', 'message': 'internal'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response({'status': 'OK', 'audio': audio})


class PressOneTtsCleanupView(APIView):
    """
    POST /api/v1/asterisk/press_one_tts/cleanup/

    Body: { "audio": "oml/po_dyn_..." }
    """
    authentication_classes = (InternalSecretAuthentication,)
    permission_classes = (IsInternalComponent,)
    http_method_names = ['post', 'POST']
    renderer_classes = (JSONRenderer,)

    def post(self, request, *args, **kwargs):
        audio = (request.data or {}).get('audio')
        if not audio:
            return Response(
                {'status': 'ERROR', 'message': _('audio requerido')},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            cleanup_dynamic_tts(audio)
        except Exception:
            logger.exception('PressOneTtsCleanupView: error cleanup %s', audio)
            return Response(
                {'status': 'ERROR', 'message': 'cleanup_failed'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return Response({'status': 'OK'})
