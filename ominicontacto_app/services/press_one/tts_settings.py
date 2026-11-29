# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions
#
# This file is part of OMniLeads

"""Resolución de motor/voz TTS de PressOneConfig."""

from __future__ import unicode_literals

from ominicontacto_app.services.tts.generador import (
    ESPEAK_ID, GTTS_ID, PICOTTS_ID)

DEFAULT_TTS_SERVICE = ESPEAK_ID
DEFAULT_TTS_VOICE_FORM = 'espeak_es'


def voice_engine_from_form(tts_service, tts_voice_form):
    """
    Convierte valor de select (espeak_es / gtts_es_com.mx) al arg de GeneradorTTS.
    """
    parts = (tts_voice_form or '').split('_')
    if not parts or parts[0] != tts_service:
        raise ValueError('voz incorrecta para servicio')
    rest = parts[1:]
    if tts_service in (ESPEAK_ID, PICOTTS_ID):
        if not rest:
            raise ValueError('voz incompleta')
        return rest[0]
    if tts_service == GTTS_ID:
        if len(rest) < 2:
            raise ValueError('voz gtts incompleta')
        return rest
    raise ValueError('servicio desconocido')


def normalize_tts_choice(tts_service, tts_voice):
    """
    Devuelve (service, voice_form, voice_engine).
    voice_form: valor de select (espeak_es, gtts_es_es, …).
    voice_engine: argumento para GeneradorTTS.generar_archivo.
    """
    service = (tts_service or DEFAULT_TTS_SERVICE).strip() or DEFAULT_TTS_SERVICE
    voice_form = (tts_voice or DEFAULT_TTS_VOICE_FORM).strip() or DEFAULT_TTS_VOICE_FORM
    try:
        voice_engine = voice_engine_from_form(service, voice_form)
    except ValueError:
        service = DEFAULT_TTS_SERVICE
        voice_form = DEFAULT_TTS_VOICE_FORM
        voice_engine = voice_engine_from_form(service, voice_form)
    return service, voice_form, voice_engine


def tts_from_press_one_config(config):
    """Lee motor/voz persistidos en PressOneConfig."""
    if config is None:
        return normalize_tts_choice(DEFAULT_TTS_SERVICE, DEFAULT_TTS_VOICE_FORM)
    return normalize_tts_choice(
        getattr(config, 'tts_service', None),
        getattr(config, 'tts_voice', None),
    )


def clear_fijo_audio_ids(segmentos):
    """Anula audio_id de segmentos fijos para forzar rematerialización."""
    out = []
    for seg in list(segmentos or []):
        if not isinstance(seg, dict):
            continue
        nuevo = dict(seg)
        if (nuevo.get('tipo') or '').strip().lower() == 'fijo':
            nuevo['audio_id'] = None
        out.append(nuevo)
    return out
