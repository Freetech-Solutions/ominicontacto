# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions
#
# This file is part of OMniLeads

"""Endpoint Asterisk/ACD para persistir PressOneRespuesta (append-only)."""

from __future__ import unicode_literals

import logging

from rest_framework import status
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from api_app.authentication import InternalSecretAuthentication, IsInternalComponent
from ominicontacto_app.services.press_one.respuestas import (
    PressOneRespuestaError,
    registrar_respuesta,
)

logger = logging.getLogger(__name__)


class PressOneRespuestaView(APIView):
    """
    POST /api/v1/asterisk/press_one_respuesta/

    Body: campana_id, pregunta_id, dtmf, callid,
          config_id?, contacto_id?, calificacion_id?, opcion_id?
    Response: { "status": "OK", "id": N }
    """
    authentication_classes = (InternalSecretAuthentication,)
    permission_classes = (IsInternalComponent,)
    http_method_names = ['post', 'POST']
    renderer_classes = (JSONRenderer,)

    def post(self, request, *args, **kwargs):
        data = request.data or {}
        try:
            respuesta = registrar_respuesta(
                campana_id=data.get('campana_id'),
                pregunta_id=data.get('pregunta_id'),
                dtmf=data.get('dtmf'),
                callid=data.get('callid') or data.get('call_id'),
                config_id=data.get('config_id'),
                contacto_id=data.get('contacto_id'),
                calificacion_id=data.get('calificacion_id'),
                opcion_id=data.get('opcion_id'),
            )
        except PressOneRespuestaError as exc:
            code = exc.code or 'error'
            if code in ('campana_id', 'callid', 'dtmf', 'pregunta_id'):
                http = status.HTTP_400_BAD_REQUEST
            elif code in ('campana', 'config', 'pregunta'):
                http = status.HTTP_404_NOT_FOUND
            else:
                http = status.HTTP_422_UNPROCESSABLE_ENTITY
            return Response(
                {'status': 'ERROR', 'message': str(exc) or code},
                status=http,
            )
        except Exception:
            logger.exception('PressOneRespuestaView: error inesperado')
            return Response(
                {'status': 'ERROR', 'message': 'internal'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response({'status': 'OK', 'id': respuesta.id})
