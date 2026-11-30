# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions
#
# This file is part of OMniLeads

"""Registro append-only de respuestas DTMF Press-One (sin CalificacionCliente)."""

from __future__ import unicode_literals

import logging

from ominicontacto_app.models import (
    Campana,
    Contacto,
    OpcionCalificacion,
    PressOneConfig,
    PressOneOpcion,
    PressOnePregunta,
    PressOneRespuesta,
)

logger = logging.getLogger(__name__)


class PressOneRespuestaError(Exception):
    """Error de validación / negocio al registrar respuesta Press-One."""

    def __init__(self, code, message=None):
        self.code = code
        super(PressOneRespuestaError, self).__init__(message or code)


def _coerce_int(value):
    if value is None or value == '':
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def registrar_respuesta(
    campana_id,
    pregunta_id,
    dtmf,
    callid,
    config_id=None,
    contacto_id=None,
    calificacion_id=None,
    opcion_id=None,
):
    """
    Crea una fila PressOneRespuesta.

    :raises PressOneRespuestaError: código short-string (campana, config, pregunta, opcion, …)
    :rtype: PressOneRespuesta
    """
    campana_pk = _coerce_int(campana_id)
    if campana_pk is None:
        raise PressOneRespuestaError('campana_id', 'campana_id requerido')

    callid_str = (callid or '').strip()
    if not callid_str:
        raise PressOneRespuestaError('callid', 'callid requerido')

    dtmf_str = str(dtmf or '').strip()
    if not dtmf_str:
        raise PressOneRespuestaError('dtmf', 'dtmf requerido')

    try:
        campana = Campana.objects.select_related('queue_campana').get(pk=campana_pk)
    except Campana.DoesNotExist:
        raise PressOneRespuestaError('campana', 'campana no encontrada')

    queue = getattr(campana, 'queue_campana', None)
    if queue is None or not getattr(queue, 'es_press_one', False):
        raise PressOneRespuestaError('campana', 'campana no es Press-One')

    config = None
    config_pk = _coerce_int(config_id)
    if config_pk is not None:
        try:
            config = PressOneConfig.objects.get(pk=config_pk, campana_id=campana.pk)
        except PressOneConfig.DoesNotExist:
            raise PressOneRespuestaError('config', 'config no encontrada')
    else:
        try:
            config = campana.press_one_config
        except PressOneConfig.DoesNotExist:
            raise PressOneRespuestaError('config', 'config no encontrada')

    pregunta_pk = _coerce_int(pregunta_id)
    if pregunta_pk is None:
        raise PressOneRespuestaError('pregunta_id', 'pregunta_id requerido')
    try:
        pregunta = PressOnePregunta.objects.get(pk=pregunta_pk, config_id=config.pk)
    except PressOnePregunta.DoesNotExist:
        raise PressOneRespuestaError('pregunta', 'pregunta no encontrada')

    opcion = None
    opcion_pk = _coerce_int(opcion_id)
    if opcion_pk is not None:
        try:
            opcion = PressOneOpcion.objects.select_related('opcion_calificacion').get(
                pk=opcion_pk, pregunta_id=pregunta.pk)
        except PressOneOpcion.DoesNotExist:
            raise PressOneRespuestaError('opcion', 'opcion no encontrada')
    else:
        try:
            opcion = PressOneOpcion.objects.select_related('opcion_calificacion').get(
                pregunta_id=pregunta.pk, dtmf=dtmf_str)
        except PressOneOpcion.DoesNotExist:
            raise PressOneRespuestaError('opcion', 'opcion no encontrada para dtmf')
        except PressOneOpcion.MultipleObjectsReturned:
            opcion = (
                PressOneOpcion.objects.select_related('opcion_calificacion')
                .filter(pregunta_id=pregunta.pk, dtmf=dtmf_str)
                .first()
            )
            if opcion is None:
                raise PressOneRespuestaError('opcion', 'opcion no encontrada para dtmf')

    calif = None
    calif_pk = _coerce_int(calificacion_id)
    if calif_pk is not None:
        try:
            calif = OpcionCalificacion.objects.get(pk=calif_pk, campana_id=campana.pk)
        except OpcionCalificacion.DoesNotExist:
            logger.warning(
                'PressOneRespuesta: calificacion_id=%s inválida campana=%s',
                calif_pk, campana.pk)
            calif = None
    if calif is None and opcion is not None:
        calif = opcion.opcion_calificacion

    contacto = None
    contacto_pk = _coerce_int(contacto_id)
    if contacto_pk is not None:
        try:
            contacto = Contacto.objects.get(pk=contacto_pk)
        except Contacto.DoesNotExist:
            logger.warning(
                'PressOneRespuesta: contacto_id=%s inexistente callid=%s',
                contacto_pk, callid_str)
            contacto = None

    return PressOneRespuesta.objects.create(
        campana=campana,
        config=config,
        pregunta=pregunta,
        opcion=opcion,
        contacto=contacto,
        callid=callid_str[:64],
        dtmf=dtmf_str[:2],
        opcion_calificacion=calif,
    )
