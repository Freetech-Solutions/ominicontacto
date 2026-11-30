# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions
#
# This file is part of OMniLeads

"""Payload JSON Press-One para Redis (OML:PRESSONE:{campana_id})."""

from __future__ import unicode_literals

from ominicontacto_app.models import ArchivoDeAudio, PressOneConfig
from ominicontacto_app.services.press_one.audio_segments import (
    TIPO_DINAMICO, TIPO_FIJO, loads_segmentos, normalize_espacios_segmentos)
from ominicontacto_app.utiles import convert_audio_asterisk_path_astdb


def _resolve_audio_path(archivo):
    """Path Asterisk estilo IVR, o None."""
    if archivo is None:
        return None
    audio_asterisk = getattr(archivo, 'audio_asterisk', None)
    if not audio_asterisk:
        return None
    try:
        if not getattr(audio_asterisk, 'name', None):
            return None
        return convert_audio_asterisk_path_astdb(audio_asterisk)
    except Exception:
        return None


def _resolve_audio_id_path(audio_id, audio_cache):
    if not audio_id:
        return None
    if audio_id in audio_cache:
        return audio_cache[audio_id]
    try:
        archivo = ArchivoDeAudio.objects.get(pk=audio_id)
    except ArchivoDeAudio.DoesNotExist:
        audio_cache[audio_id] = None
        return None
    path = _resolve_audio_path(archivo)
    audio_cache[audio_id] = path
    return path


def _segmentos_para_redis(raw_tts, audio_cache):
    try:
        segmentos = normalize_espacios_segmentos(loads_segmentos(raw_tts))
    except Exception:
        segmentos = []
    out = []
    for seg in segmentos:
        if not isinstance(seg, dict):
            continue
        tipo = (seg.get('tipo') or '').strip().lower()
        if tipo == TIPO_DINAMICO:
            campo = (seg.get('campo') or '').strip()
            if not campo:
                continue
            out.append({'tipo': TIPO_DINAMICO, 'campo': campo})
        elif tipo == TIPO_FIJO:
            texto = seg.get('texto')
            if texto is None:
                texto = ''
            audio_id = seg.get('audio_id')
            out.append({
                'tipo': TIPO_FIJO,
                'texto': str(texto),
                'audio': _resolve_audio_id_path(audio_id, audio_cache),
            })
    return out


def _audio_slot_para_redis(modo, archivo, raw_tts, audio_cache):
    modo = int(modo or PressOneConfig.MODO_ARCHIVO)
    if modo == PressOneConfig.MODO_TTS:
        return {
            'modo': PressOneConfig.MODO_TTS,
            'audio': None,
            'segmentos': _segmentos_para_redis(raw_tts, audio_cache),
        }
    return {
        'modo': PressOneConfig.MODO_ARCHIVO,
        'audio': _resolve_audio_path(archivo),
        'segmentos': [],
    }


def build_press_one_redis_payload(config):
    """
    Arma el dict serializable para el field JSON de OML:PRESSONE:{campana_id}.

    :param config: PressOneConfig (idealmente con preguntas/opciones prefetch)
    :rtype: dict
    """
    audio_cache = {}
    preguntas_qs = config.preguntas.all().prefetch_related(
        'opciones', 'opciones__opcion_calificacion', 'audio')

    preguntas = {}
    for pregunta in preguntas_qs:
        opciones = {}
        for opcion in pregunta.opciones.all():
            calif_nombre = opcion.calificacion_nombre or ''
            if not calif_nombre and opcion.opcion_calificacion_id:
                calif_nombre = opcion.opcion_calificacion.nombre
            opciones[str(opcion.dtmf)] = {
                'dtmf': str(opcion.dtmf),
                'calificacion_id': opcion.opcion_calificacion_id,
                'calificacion': calif_nombre,
                'accion': int(opcion.accion),
                'siguiente_id': opcion.siguiente_pregunta_id,
            }
        preguntas[str(pregunta.id)] = {
            'id': pregunta.id,
            'nombre': pregunta.nombre,
            'timeout': int(pregunta.timeout),
            'max_reintentos': int(pregunta.max_reintentos),
            'audio': _audio_slot_para_redis(
                pregunta.audio_modo, pregunta.audio, pregunta.audio_tts, audio_cache),
            'opciones': opciones,
        }

    return {
        'campana_id': config.campana_id,
        'config_id': config.id,
        'audio_inicial': _audio_slot_para_redis(
            config.audio_inicial_modo,
            config.audio_inicial,
            config.audio_inicial_tts,
            audio_cache,
        ),
        'audio_final': _audio_slot_para_redis(
            config.audio_final_modo,
            config.audio_final,
            config.audio_final_tts,
            audio_cache,
        ),
        'pregunta_raiz_id': config.pregunta_raiz_id,
        'preguntas': preguntas,
    }
