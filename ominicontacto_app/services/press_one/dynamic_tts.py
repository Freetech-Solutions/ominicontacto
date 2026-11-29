# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions
#
# This file is part of OMniLeads

"""
TTS dinámico efímero para Press-One (placeholders de contacto).

No crea ArchivoDeAudio: genera WAV, lo publica a Asterisk vía Redis
(AUDIO_CUSTOM) y opcionalmente lo copia a OML_AUDIO_PATH_ASTERISK.
"""

from __future__ import unicode_literals

import base64
import json
import logging
import os
import re
import shutil
import tempfile
import uuid

from django.conf import settings
from django.core.files.storage import default_storage

from ominicontacto_app.models import Contacto, PressOneConfig
from ominicontacto_app.services.audio_conversor import ConversorDeAudioService
from ominicontacto_app.services.press_one.tts_settings import (
    DEFAULT_TTS_SERVICE,
    tts_from_press_one_config,
)
from ominicontacto_app.services.redis.redis_streams import RedisStreams
from ominicontacto_app.services.tts.generador import GeneradorTTS

logger = logging.getLogger(__name__)

DEFAULT_TTS_VOICE = 'es'  # voice_engine espeak (no form prefix)
_SAFE_RE = re.compile(r'[^\w]+', re.UNICODE)


class DynamicTtsError(Exception):
    """Error controlado de síntesis dinámica."""


def resolve_contact_field_text(contacto_id, campo, texto_override=None):
    """
    Devuelve el texto a sintetizar, o None si vacío/inexistente.
    """
    if texto_override is not None:
        text = str(texto_override).strip()
        return text or None

    if not contacto_id or not campo:
        return None

    try:
        contacto = Contacto.objects.select_related('bd_contacto').get(pk=int(contacto_id))
    except (Contacto.DoesNotExist, TypeError, ValueError):
        return None

    campo = str(campo).strip()
    datos = contacto.obtener_datos() or {}
    raw = datos.get(campo)
    if raw is None and campo == 'telefono':
        raw = contacto.telefono
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def _safe_token(value, max_len=24):
    token = _SAFE_RE.sub('', str(value or ''))
    return (token or 'x')[:max_len]


def _asterisk_sound_basename(call_id, campo):
    return 'po_dyn_{0}_{1}_{2}'.format(
        _safe_token(call_id, 16),
        _safe_token(campo, 16),
        uuid.uuid4().hex[:8],
    )


def _publish_wav_to_asterisk(abs_wav_path, filename):
    """Copia local (si hay path) + Redis AUDIO_CUSTOM COPY."""
    dest_dir = getattr(settings, 'OML_AUDIO_PATH_ASTERISK', None) or ''
    if dest_dir:
        try:
            if not os.path.isdir(dest_dir):
                os.makedirs(dest_dir, mode=0o755)
            shutil.copy2(abs_wav_path, os.path.join(dest_dir, filename))
        except Exception:
            logger.exception(
                'dynamic_tts: no se pudo copiar a OML_AUDIO_PATH_ASTERISK (%s)',
                dest_dir)

    try:
        payload = {
            'archivo': filename,
            'type': 'AUDIO_CUSTOM',
            'action': 'COPY',
            'content': base64.b64encode(
                open(abs_wav_path, 'rb').read()).decode('ascii'),
        }
        RedisStreams().write_stream('asterisk_conf_updater', json.dumps(payload))
    except Exception:
        logger.exception('dynamic_tts: error publicando AUDIO_CUSTOM COPY %s', filename)
        raise


def _delete_wav_from_asterisk(filename):
    dest_dir = getattr(settings, 'OML_AUDIO_PATH_ASTERISK', None) or ''
    if dest_dir:
        path = os.path.join(dest_dir, filename)
        try:
            if os.path.isfile(path):
                os.remove(path)
        except Exception:
            logger.warning('dynamic_tts: no se pudo borrar local %s', path, exc_info=True)

    try:
        payload = {
            'archivo': filename,
            'type': 'AUDIO_CUSTOM',
            'action': 'DELETE',
            'content': '',
        }
        RedisStreams().write_stream('asterisk_conf_updater', json.dumps(payload))
    except Exception:
        logger.warning(
            'dynamic_tts: error publicando AUDIO_CUSTOM DELETE %s',
            filename, exc_info=True)


def _oml_play_path(basename_no_ext):
    folder = (getattr(settings, 'OML_AUDIO_FOLDER', None) or 'oml/').rstrip('/')
    return '{0}/{1}'.format(folder, basename_no_ext)


def synthesize_contact_field(
        campana_id,
        contacto_id,
        campo,
        call_id='',
        texto=None,
        tts_service=None,
        tts_voice=None):
    """
    Genera TTS efímero para un campo de contacto.
    Si no se pasan motor/voz, usa PressOneConfig de la campaña.

    :return: path Asterisk estilo ``oml/po_dyn_...`` (sin extensión)
    :raises DynamicTtsError: si no hay texto o falla la síntesis
    """
    text = resolve_contact_field_text(contacto_id, campo, texto_override=texto)
    if not text:
        raise DynamicTtsError('sin_texto')

    if tts_service is None or tts_voice is None:
        config = None
        if campana_id:
            try:
                config = PressOneConfig.objects.filter(campana_id=int(campana_id)).first()
            except (TypeError, ValueError):
                config = None
        _svc, _voice_form, voice_engine = tts_from_press_one_config(config)
        tts_service = tts_service or _svc
        # tts_voice aquí es voice_engine para GeneradorTTS
        tts_voice = tts_voice if tts_voice is not None else voice_engine
    elif isinstance(tts_voice, str) and tts_voice.startswith(str(tts_service) + '_'):
        # voz en formato form → convertir a engine
        from ominicontacto_app.services.press_one.tts_settings import (
            normalize_tts_choice)
        tts_service, _vf, tts_voice = normalize_tts_choice(tts_service, tts_voice)

    basename = _asterisk_sound_basename(call_id, campo or 'txt')
    filename = basename + '.wav'

    # Generar wav crudo en temp (GeneradorTTS escribe bajo MEDIA)
    tmp_desc = 'podyn{0}'.format(uuid.uuid4().hex[:12])
    try:
        rel = GeneradorTTS().generar_archivo(
            servicio=tts_service,
            descripcion=tmp_desc,
            texto=text,
            voz=tts_voice,
        )
    except Exception as exc:
        logger.exception('dynamic_tts: GeneradorTTS falló')
        raise DynamicTtsError('tts_failed') from exc

    abs_raw = default_storage.path(rel)
    abs_converted = None
    try:
        fd, abs_converted = tempfile.mkstemp(suffix='.wav', prefix='po_dyn_')
        os.close(fd)
        ConversorDeAudioService()._convertir_audio(abs_raw, abs_converted)
        _publish_wav_to_asterisk(abs_converted, filename)
    except DynamicTtsError:
        raise
    except Exception as exc:
        logger.exception('dynamic_tts: conversión/publicación falló')
        raise DynamicTtsError('publish_failed') from exc
    finally:
        for path in (abs_raw, abs_converted):
            if path and os.path.isfile(path):
                try:
                    os.remove(path)
                except Exception:
                    pass
        # limpiar relativo en media si quedó
        try:
            if default_storage.exists(rel):
                default_storage.delete(rel)
        except Exception:
            pass

    return _oml_play_path(basename)


def cleanup_dynamic_tts(audio_path):
    """
    Elimina un audio efímero. ``audio_path`` es ``oml/po_dyn_...`` o solo el basename.
    """
    if not audio_path:
        return
    raw = str(audio_path).strip()
    if raw.startswith('sound:'):
        raw = raw[6:]
    basename = os.path.basename(raw)
    if not basename.startswith('po_dyn_'):
        logger.warning('dynamic_tts cleanup: path no efímero ignorado %s', audio_path)
        return
    if not basename.endswith('.wav'):
        filename = basename + '.wav'
    else:
        filename = basename
    _delete_wav_from_asterisk(filename)
