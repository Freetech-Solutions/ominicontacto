# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions
#
# This file is part of OMniLeads

"""Secuencias de audio Press-One: segmentos fijos + dinámicos (placeholders BD)."""

from __future__ import unicode_literals

import json
import re

from django.forms import ValidationError
from django.utils.translation import gettext_lazy as _


TIPO_FIJO = 'fijo'
TIPO_DINAMICO = 'dinamico'
TIPOS_VALIDOS = (TIPO_FIJO, TIPO_DINAMICO)

# {{ nombre }} o {{nombre}}
_PLACEHOLDER_RE = re.compile(r'\{\{\s*([A-Za-z_][\w]*)\s*\}\}')
# Límite de palabra (incl. acentos) para decidir si insertar espacio
_WORD_END_RE = re.compile(r'[\wáéíóúüñÁÉÍÓÚÜÑ]$', re.UNICODE)
_WORD_START_RE = re.compile(r'^[\wáéíóúüñÁÉÍÓÚÜÑ]', re.UNICODE)


def dumps_segmentos(segmentos):
    """Serializa lista de segmentos a JSON string (para TextField)."""
    return json.dumps(segmentos or [], ensure_ascii=False)


def normalize_espacios_segmentos(segmentos):
    """
    Inserta espacios en segmentos fijos adyacentes a dinámicos para evitar
    que el TTS pegue palabras (p.ej. Estimado + {{nombre}} -> 'Estimado ').
    No agrega espacio si el fijo ya tiene whitespace o empieza con puntuación.
    """
    if not segmentos:
        return segmentos
    result = []
    for seg in segmentos:
        if isinstance(seg, dict):
            result.append(dict(seg))
        else:
            result.append(seg)

    for i, seg in enumerate(result):
        if not isinstance(seg, dict) or seg.get('tipo') != TIPO_FIJO:
            continue
        texto = seg.get('texto')
        if texto is None:
            texto = ''
        else:
            texto = str(texto)

        prev_dyn = (
            i > 0 and isinstance(result[i - 1], dict)
            and result[i - 1].get('tipo') == TIPO_DINAMICO)
        next_dyn = (
            i + 1 < len(result) and isinstance(result[i + 1], dict)
            and result[i + 1].get('tipo') == TIPO_DINAMICO)

        if prev_dyn and texto and _WORD_START_RE.match(texto) and not texto[0].isspace():
            texto = ' ' + texto
        if next_dyn and texto and _WORD_END_RE.search(texto) and not texto[-1].isspace():
            texto = texto + ' '

        seg['texto'] = texto

    return result


def loads_segmentos(raw):
    """
    Parsea JSON de segmentos.
    Acepta lista o string JSON. Devuelve lista (puede estar vacía).
    """
    if raw is None or raw == '':
        return []
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        # Un solo segmento mal empaquetado
        return [raw]
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        raise ValidationError(_('Secuencia de audio TTS inválida'))
    if data is None or data == '':
        return []
    if isinstance(data, dict):
        return [data]
    if not isinstance(data, list):
        raise ValidationError(_('Secuencia de audio TTS inválida'))
    return data


def parse_plantilla_a_segmentos(texto):
    """
    Convierte plantilla con placeholders en lista de segmentos.
    Ej: 'Estimado {{ nombre }}, deuda {{ deuda }}'
      -> fijo, dinamico(nombre), fijo, dinamico(deuda)
    """
    texto = texto or ''
    segmentos = []
    last = 0
    for match in _PLACEHOLDER_RE.finditer(texto):
        fijo = texto[last:match.start()]
        if fijo:
            segmentos.append({'tipo': TIPO_FIJO, 'texto': fijo, 'audio_id': None})
        segmentos.append({
            'tipo': TIPO_DINAMICO,
            'campo': match.group(1),
        })
        last = match.end()
    resto = texto[last:]
    if resto:
        segmentos.append({'tipo': TIPO_FIJO, 'texto': resto, 'audio_id': None})
    return normalize_espacios_segmentos(segmentos)


def validate_segmentos(segmentos, campos_validos, audio_ids_validos=None, etiqueta=''):
    """
    Valida y normaliza una secuencia de segmentos.

    :param segmentos: list
    :param campos_validos: iterable de nombres de columna permitidos
    :param audio_ids_validos: set opcional de ids ArchivoDeAudio
    :param etiqueta: prefijo para mensajes de error
    :return: lista limpia
    :raises: ValidationError
    """
    prefix = (etiqueta + ': ') if etiqueta else ''
    if not segmentos:
        raise ValidationError(
            _('{0}Debe indicar al menos un segmento de audio').format(prefix))

    campos_set = set(campos_validos or [])
    audio_ids = audio_ids_validos  # None = no validar FK preview
    cleaned = []

    for idx, raw in enumerate(segmentos):
        if not isinstance(raw, dict):
            raise ValidationError(
                _('{0}Segmento {1} inválido').format(prefix, idx + 1))
        tipo = (raw.get('tipo') or '').strip().lower()
        if tipo not in TIPOS_VALIDOS:
            raise ValidationError(
                _('{0}Segmento {1}: tipo debe ser fijo o dinamico').format(
                    prefix, idx + 1))

        if tipo == TIPO_FIJO:
            texto = raw.get('texto')
            if texto is None:
                texto = ''
            texto = str(texto)
            if not texto.strip():
                raise ValidationError(
                    _('{0}Segmento fijo {1}: el texto no puede estar vacío').format(
                        prefix, idx + 1))
            audio_id = raw.get('audio_id')
            if audio_id in ('', None):
                audio_id = None
            else:
                try:
                    audio_id = int(audio_id)
                except (TypeError, ValueError):
                    raise ValidationError(
                        _('{0}Segmento fijo {1}: audio_id inválido').format(
                            prefix, idx + 1))
                if audio_ids is not None and audio_id not in audio_ids:
                    raise ValidationError(
                        _('{0}Segmento fijo {1}: audio de bitácora inexistente').format(
                            prefix, idx + 1))
            cleaned.append({
                'tipo': TIPO_FIJO,
                'texto': texto,
                'audio_id': audio_id,
            })
        else:
            campo = (raw.get('campo') or '').strip()
            if not campo:
                raise ValidationError(
                    _('{0}Segmento dinámico {1}: debe indicar un campo').format(
                        prefix, idx + 1))
            if campos_set and campo not in campos_set:
                raise ValidationError(
                    _('{0}Segmento dinámico {1}: el campo "{2}" no está en la '
                      'base de contactos').format(prefix, idx + 1, campo))
            cleaned.append({
                'tipo': TIPO_DINAMICO,
                'campo': campo,
            })

    return normalize_espacios_segmentos(cleaned)
