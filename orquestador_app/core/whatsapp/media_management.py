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
import logging
import os
import re
import uuid
from urllib.parse import urlsplit

from django.conf import settings
from django.core.files.storage import default_storage

from ominicontacto_app.services.sistema_externo.safe_http import SesionSegura

logger = logging.getLogger(__name__)

URL_FILEMANAGER_GUPSHUP = "https://filemanager.gupshup.io/wa/{0}/wa/media/{1}?download=false"
URL_FILEMANAGER_META = "https://graph.facebook.com/v22.0/{0}?phone_number_id={1}"

_MAX_BYTES = 100 * 1024 * 1024
_MEDIA_ID_RE = re.compile(r'^\d{1,32}$')
_HOSTS_META = frozenset({'graph.facebook.com', 'lookaside.fbsbx.com'})
_SUFIJOS_META = ('.fbcdn.net', '.fbsbx.com', '.whatsapp.net')
# MIME que el navegador ejecutaría si se sirven en el origen de OMniLeads.
_MIME_PELIGROSOS = frozenset({
    'text/html',
    'application/xhtml+xml',
    'image/svg+xml',
    'text/xml',
    'application/xml',
})
_MIME_OCTET = frozenset({'application/octet-stream', 'binary/octet-stream'})
# Tipos que acepta la Cloud API de WhatsApp. La extensión la elige el servidor.
_MIME_EXTENSION = {
    'audio/aac': '.aac',
    'audio/mp4': '.m4a',
    'audio/mpeg': '.mp3',
    'audio/amr': '.amr',
    'audio/ogg': '.ogg',
    'audio/opus': '.opus',
    'application/pdf': '.pdf',
    'text/plain': '.txt',
    'application/msword': '.doc',
    'application/vnd.ms-powerpoint': '.ppt',
    'application/vnd.ms-excel': '.xls',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation': '.pptx',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': '.xlsx',
    'image/jpeg': '.jpg',
    'image/png': '.png',
    'image/webp': '.webp',
    'video/mp4': '.mp4',
    'video/3gpp': '.3gp',
}
_EXTENSIONES = frozenset(_MIME_EXTENSION.values())


class MediaNoPermitida(Exception):
    """El adjunto no se descarga ni se guarda."""


def _mime_base(valor):
    return (valor or '').split(';', 1)[0].strip().lower()


def _host_de_meta(host):
    host = (host or '').lower().rstrip('.')
    if host in _HOSTS_META:
        return True
    return any(host.endswith(sufijo) for sufijo in _SUFIJOS_META)


def exigir_url_meta(url):
    """https hacia un host de Meta, sin usuario ni puerto distinto de 443."""
    try:
        partes = urlsplit(url)
    except ValueError:
        raise MediaNoPermitida('URL de media inválida')
    if partes.scheme != 'https' or partes.username or partes.password:
        raise MediaNoPermitida('URL de media inválida')
    if partes.port not in (None, 443):
        raise MediaNoPermitida('URL de media inválida')
    if not _host_de_meta(partes.hostname):
        raise MediaNoPermitida('Host de media no permitido')
    return url


def _extension_de_path(url):
    ext = os.path.splitext(urlsplit(url).path)[1].lower()
    if ext in _EXTENSIONES:
        return ext
    return None


def _token(line):
    configuracion = getattr(getattr(line, 'proveedor', None), 'configuracion', None) or {}
    token = configuracion.get('access_token')
    if not token:
        raise MediaNoPermitida('La línea no tiene access token')
    return token


def _get_meta(sesion, url, token, accept):
    exigir_url_meta(url)
    response = sesion.get(
        url,
        headers={'Authorization': 'Bearer ' + token, 'Accept': accept},
        stream=True,
        timeout=30,
    )
    if response.is_redirect or response.status_code in (301, 302, 303, 307, 308):
        response.close()
        raise MediaNoPermitida('Redirect de media no permitido')
    response.raise_for_status()
    return response


def _directorio_whatsapp():
    directorio = os.path.join(settings.MEDIA_ROOT, 'archivos_whatsapp')
    os.makedirs(directorio, mode=0o755, exist_ok=True)
    return directorio


def _borrar_si_existe(ruta):
    try:
        if os.path.isfile(ruta):
            os.remove(ruta)
    except OSError:
        logger.warning('No se pudo borrar el adjunto incompleto %s', ruta)


def _guardar_stream(response, ruta):
    total = 0
    try:
        with default_storage.open(ruta, 'wb') as destino:
            for chunk in response.iter_content(chunk_size=8192):
                if not chunk:
                    continue
                total += len(chunk)
                if total > _MAX_BYTES:
                    raise MediaNoPermitida('El adjunto supera el tamaño permitido')
                destino.write(chunk)
    except Exception:
        _borrar_si_existe(ruta)
        raise
    finally:
        response.close()


def _mime_de_descarga_compatible(declarado, respuesta):
    descarga = _mime_base(respuesta.headers.get('Content-Type'))
    if descarga in _MIME_PELIGROSOS:
        respuesta.close()
        raise MediaNoPermitida('Tipo de adjunto no permitido')
    if descarga and descarga not in _MIME_OCTET and descarga != declarado:
        respuesta.close()
        raise MediaNoPermitida('El tipo descargado no coincide con el declarado')
    return descarga


def meta_get_media_content(line, type, payload):
    media = payload.get(type) if isinstance(payload, dict) else None
    media_id = media.get('id') if isinstance(media, dict) else None
    if not _MEDIA_ID_RE.fullmatch(str(media_id or '')):
        return {}
    token = _token(line)
    sesion = SesionSegura()
    meta = _get_meta(
        sesion,
        URL_FILEMANAGER_META.format(media_id, line.numero),
        token,
        'application/json',
    )
    try:
        datos = meta.json()
    finally:
        meta.close()
    mime = _mime_base(datos.get('mime_type'))
    extension = _MIME_EXTENSION.get(mime)
    if extension is None:
        raise MediaNoPermitida('Tipo de adjunto no permitido')
    url = exigir_url_meta(datos.get('url') or '')
    archivo = _get_meta(sesion, url, token, '*/*')
    try:
        _mime_de_descarga_compatible(mime, archivo)
        nombre_archivo = '{0}{1}'.format(media_id, extension)
        ruta_archivo = os.path.join(_directorio_whatsapp(), nombre_archivo)
        _guardar_stream(archivo, ruta_archivo)
    except Exception:
        archivo.close()
        raise
    media_url = settings.MEDIA_URL + 'archivos_whatsapp/' + nombre_archivo
    return {
        "type": type,
        "previewUrl": media_url,
        "originalUrl": media_url,
        "url": media_url,
        "name": nombre_archivo,
        "filename": nombre_archivo,
    }


def meta_get_media_template(line, link):
    token = _token(line)
    url = exigir_url_meta(link)
    response = _get_meta(SesionSegura(), url, token, '*/*')
    try:
        mime = _mime_base(response.headers.get('Content-Type'))
        extension = _MIME_EXTENSION.get(mime)
        if extension is None and mime in _MIME_OCTET:
            extension = _extension_de_path(url)
        if extension is None:
            raise MediaNoPermitida('Tipo de adjunto no permitido')
        nombre_archivo = 'tpl-{0}{1}'.format(uuid.uuid4().hex, extension)
        ruta_archivo = os.path.join(_directorio_whatsapp(), nombre_archivo)
        _guardar_stream(response, ruta_archivo)
        return nombre_archivo
    except Exception:
        response.close()
        raise
