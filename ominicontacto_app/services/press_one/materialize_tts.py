# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions
#
# This file is part of OMniLeads

"""
Materializa segmentos TTS fijos de Press-One: genera ArchivoDeAudio vía
GeneradorTTS cuando el segmento tiene texto y audio_id vacío.

Así Redis (OML:PRESSONE) publica paths Asterisk reales y acd-app reproduce
WAV en lugar de beep mock.
"""

from __future__ import unicode_literals

import logging

from django.core.exceptions import ValidationError

from ominicontacto_app.models import ArchivoDeAudio, PressOneConfig
from ominicontacto_app.services.press_one.audio_segments import (
    TIPO_FIJO,
    dumps_segmentos,
    loads_segmentos,
    normalize_espacios_segmentos,
)
from ominicontacto_app.services.press_one.tts_settings import (
    DEFAULT_TTS_SERVICE,
    DEFAULT_TTS_VOICE_FORM,
    clear_fijo_audio_ids,
    tts_from_press_one_config,
)
from ominicontacto_app.views_archivo_de_audio import crear_archivo_audio_desde_tts

logger = logging.getLogger(__name__)

DEFAULT_TTS_VOICE = DEFAULT_TTS_VOICE_FORM


def _descripcion_unica(campana_id, slot, index):
    base = 'po{0}{1}{2}'.format(campana_id, slot, index)
    return ArchivoDeAudio.calcular_descripcion(base)[:100]


def materialize_segmentos(
        segmentos,
        campana_id,
        slot,
        tts_service=DEFAULT_TTS_SERVICE,
        tts_voice=DEFAULT_TTS_VOICE):
    """
    Asegura audio_id en cada segmento fijo con texto.

    :return: (segmentos_actualizados, cantidad_generados)
    """
    if isinstance(segmentos, str):
        segmentos = loads_segmentos(segmentos)
    segmentos = normalize_espacios_segmentos(list(segmentos or []))

    out = []
    generated = 0
    for idx, seg in enumerate(segmentos):
        if not isinstance(seg, dict):
            continue
        nuevo = dict(seg)
        tipo = (nuevo.get('tipo') or '').strip().lower()
        if tipo != TIPO_FIJO:
            out.append(nuevo)
            continue

        audio_id = nuevo.get('audio_id')
        if audio_id not in (None, '', 0, '0'):
            try:
                nuevo['audio_id'] = int(audio_id)
            except (TypeError, ValueError):
                nuevo['audio_id'] = audio_id
            out.append(nuevo)
            continue

        texto = (nuevo.get('texto') or '').strip()
        if not texto:
            nuevo['audio_id'] = None
            out.append(nuevo)
            continue

        descripcion = _descripcion_unica(campana_id, slot, idx)
        try:
            audio = crear_archivo_audio_desde_tts(
                descripcion=descripcion,
                tts_service=tts_service,
                tts_voice=tts_voice,
                tts_text=texto,
            )
        except ValidationError as exc:
            logger.error(
                'Press-One TTS falló campana=%s slot=%s idx=%s texto=%r: %s',
                campana_id, slot, idx, texto[:80], exc)
            out.append(nuevo)
            continue
        except Exception:
            logger.exception(
                'Press-One TTS error inesperado campana=%s slot=%s idx=%s',
                campana_id, slot, idx)
            out.append(nuevo)
            continue

        nuevo['audio_id'] = audio.id
        generated += 1
        logger.info(
            'Press-One TTS materializado campana=%s slot=%s idx=%s audio_id=%s desc=%s',
            campana_id, slot, idx, audio.id, descripcion)
        out.append(nuevo)

    return out, generated


def materialize_press_one_config_tts(
        config,
        tts_service=None,
        tts_voice=None,
        force_regenerate=False):
    """
    Genera WAV faltantes en audio_inicial/final y preguntas en modo TTS.
    Usa motor/voz de ``config`` si no se pasan explícitos.
    Si ``force_regenerate``, anula audio_id de fijos antes de generar.

    :return: total de archivos generados
    """
    if config is None:
        return 0

    if tts_service is None or tts_voice is None:
        svc, voice_form, _engine = tts_from_press_one_config(config)
        tts_service = tts_service or svc
        tts_voice = tts_voice or voice_form

    campana_id = config.campana_id
    total = 0
    update_fields = []

    if int(config.audio_inicial_modo or 0) == PressOneConfig.MODO_TTS:
        segs = loads_segmentos(config.audio_inicial_tts)
        if force_regenerate:
            segs = clear_fijo_audio_ids(segs)
        segs, n = materialize_segmentos(
            segs, campana_id, 'ini', tts_service=tts_service, tts_voice=tts_voice)
        if n or force_regenerate:
            config.audio_inicial_tts = dumps_segmentos(segs)
            update_fields.append('audio_inicial_tts')
            total += n

    if int(config.audio_final_modo or 0) == PressOneConfig.MODO_TTS:
        segs = loads_segmentos(config.audio_final_tts)
        if force_regenerate:
            segs = clear_fijo_audio_ids(segs)
        segs, n = materialize_segmentos(
            segs, campana_id, 'fin', tts_service=tts_service, tts_voice=tts_voice)
        if n or force_regenerate:
            config.audio_final_tts = dumps_segmentos(segs)
            update_fields.append('audio_final_tts')
            total += n

    if update_fields:
        config.save(update_fields=update_fields)

    for pregunta in config.preguntas.all():
        if int(pregunta.audio_modo or 0) != PressOneConfig.MODO_TTS:
            continue
        segs = loads_segmentos(pregunta.audio_tts)
        if force_regenerate:
            segs = clear_fijo_audio_ids(segs)
        segs, n = materialize_segmentos(
            segs, campana_id, 'p{0}'.format(pregunta.id),
            tts_service=tts_service, tts_voice=tts_voice)
        if n or force_regenerate:
            pregunta.audio_tts = dumps_segmentos(segs)
            pregunta.save(update_fields=['audio_tts'])
            total += n

    return total
