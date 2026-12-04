# -*- coding: utf-8 -*-

import logging
import os
import re

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.utils._os import safe_join
from django.utils.decorators import method_decorator
from django.views import View

from api_app.services.media_url import (
    WHATSAPP_MEDIA_PREFIX,
    _build_media_path,
    normalize_whatsapp_media_subpath,
    validate_whatsapp_media_signature,
)

logger = logging.getLogger(__name__)

# Solo estos se muestran en la página. El resto (y cualquier HTML/SVG ya guardado)
# se descarga como octet-stream para que el navegador no lo ejecute.
_INLINE_POR_EXTENSION = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
    '.aac': 'audio/aac',
    '.m4a': 'audio/mp4',
    '.mp3': 'audio/mpeg',
    '.amr': 'audio/amr',
    '.ogg': 'audio/ogg',
    '.opus': 'audio/opus',
    '.wav': 'audio/wav',
    '.mp4': 'video/mp4',
    '.3gp': 'video/3gpp',
}

_REPORTE_CAMPANA_RE = re.compile(r'^(\d+)-')
_REPORTE_POR_USUARIO_RE = re.compile(r'^[a-z_]+_(\d+)_[A-Za-z0-9_-]{1,64}\.csv$')
_REPORTE_AGENTE_PROPIO_RE = re.compile(r'^(\d+)-reporte_(?:calificacion|agente)\.csv$')


def _cabeceras_de_entrega(response, normalized_path):
    nombre = os.path.basename(normalized_path.replace('\\', '/'))
    nombre = nombre.replace('"', '').replace('\r', '').replace('\n', '') or 'archivo'
    extension = os.path.splitext(nombre)[1].lower()
    content_type = _INLINE_POR_EXTENSION.get(extension)
    if content_type:
        disposicion = 'inline'
    else:
        content_type = 'application/octet-stream'
        disposicion = 'attachment'
    response['Content-Type'] = content_type
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Disposition'] = '{0}; filename="{1}"'.format(disposicion, nombre)
    return response


def requires_signed_whatsapp_media(path):
    """
    Fail-closed: todo archivo servido bajo archivos_whatsapp/ requiere firma
    HMAC válida (incluidos adjuntos entrantes con MensajeWhatsapp.file=None
    y adjuntos de plantillas).
    """
    return True


def _safe_media_absolute_path(base_dir, *parts):
    """
    Resuelve un path absoluto dentro de `base_dir` rechazando path traversal
    y symlinks que escapen del directorio raíz.
    """
    try:
        absolute_path = safe_join(base_dir, *parts)
        root_path = safe_join(base_dir)
    except Exception:
        return None

    if absolute_path is None or root_path is None:
        return None

    abs_norm = os.path.realpath(absolute_path)
    root_norm = os.path.realpath(root_path)
    if abs_norm != root_norm and not abs_norm.startswith(root_norm + os.sep):
        return None
    return absolute_path


def _whatsapp_absolute_path(normalized_subpath):
    """
    Resuelve el path absoluto bajo MEDIA_ROOT/archivos_whatsapp/.
    Rechaza escapes fuera del directorio de WhatsApp.
    """
    try:
        whatsapp_root = safe_join(settings.MEDIA_ROOT, WHATSAPP_MEDIA_PREFIX.rstrip('/'))
    except Exception:
        return None
    if whatsapp_root is None:
        return None
    return _safe_media_absolute_path(whatsapp_root, normalized_subpath)


def _es_admin(user):
    return bool(
        getattr(user, 'is_superuser', False) or
        (hasattr(user, 'get_is_administrador') and user.get_is_administrador())
    )


def _es_agente(user):
    return bool(hasattr(user, 'get_is_agente') and user.get_is_agente())


def _tiene_algun_permiso(user, permisos):
    if _es_admin(user):
        return True
    if not hasattr(user, 'tiene_permiso_oml'):
        return False
    return any(user.tiene_permiso_oml(permiso) for permiso in permisos)


def _supervisor_tiene_campana(user, campana_id):
    if _es_admin(user):
        return True
    if not hasattr(user, 'get_supervisor_profile'):
        return False
    supervisor = user.get_supervisor_profile()
    if supervisor is None:
        return False
    return supervisor.campanas_asignadas().filter(pk=campana_id).exists()


def _usuario_puede_acceder_media(user, normalized_path):
    """
    Control de acceso deny-by-default por prefijo y a nivel de objeto para MEDIA_ROOT.
    """
    if not user or not user.is_authenticated:
        return False
    if '/' not in normalized_path:
        return False

    top_dir, rest = normalized_path.split('/', 1)
    if not rest:
        return False

    # CSVs crudos de importación (bases de contactos, blacklists, listas rápidas):
    # nunca deben ser descargables por HTTP.
    if top_dir == 'archivos_importacion':
        return False

    if top_dir in ('reporte_campana', 'reporte_resultados_de_base_campana'):
        if '/' in rest or _es_agente(user):
            return False
        permisos = (
            ('campana_reporte_grafico', 'campana_reporte_grafico_pdf')
            if top_dir == 'reporte_campana'
            else ('reporte_de_resultados', 'campana_reporte_grafico')
        )
        if not _tiene_algun_permiso(user, permisos):
            return False
        match = _REPORTE_CAMPANA_RE.match(rest)
        if not match:
            return False
        campana_id = int(match.group(1))
        return _supervisor_tiene_campana(user, campana_id)

    if top_dir == 'reporte_centro_contacto':
        if '/' in rest or _es_agente(user):
            return False
        if not _tiene_algun_permiso(user, ('reporte_centro_de_contacto',)):
            return False
        match = _REPORTE_POR_USUARIO_RE.match(rest)
        if not match:
            return False
        owner_user_id = int(match.group(1))
        return _es_admin(user) or owner_user_id == user.id

    if top_dir == 'reporte_agents_activity_v2':
        if '/' in rest or _es_agente(user):
            return False
        if not _tiene_algun_permiso(user, ('reportes_agents_activity_v2',)):
            return False
        match = _REPORTE_POR_USUARIO_RE.match(rest)
        if not match:
            return False
        owner_user_id = int(match.group(1))
        return _es_admin(user) or owner_user_id == user.id

    if top_dir == 'reporte_agente':
        if '/' in rest:
            return False
        match = _REPORTE_AGENTE_PROPIO_RE.match(rest)
        if match:
            agente_id = int(match.group(1))
            if _es_admin(user):
                return True
            if _es_agente(user) and _tiene_algun_permiso(
                user, ('exporta_reporte_calificaciones', 'exporta_reporte_formularios')
            ):
                agente = user.get_agente_profile()
                return agente is not None and agente.id == agente_id
            return False
        if _es_agente(user):
            return False
        return _tiene_algun_permiso(user, ('reportes_agentes_exporta',))

    if top_dir == 'reporte_auditoria':
        if '/' in rest or _es_agente(user):
            return False
        return _tiene_algun_permiso(user, ('buscar_auditorias_gestion',))

    if top_dir == 'base_datos_contacto':
        if _es_agente(user):
            return False
        return _tiene_algun_permiso(user, ('lista_base_datos_contacto',))

    if top_dir in ('audios_reproduccion', 'audios_asterisk'):
        if _es_agente(user):
            return False
        return _tiene_algun_permiso(user, ('lista_archivo_audio', 'edita_archivo_audio'))

    if top_dir in ('musicas_originales', 'musicas_asterisk'):
        if _es_agente(user):
            return False
        return _tiene_algun_permiso(user, ('lista_playlist', 'editar_playlist'))

    return False


class SignedWhatsappMediaView(View):
    def get(self, request, path):
        try:
            normalized_path = normalize_whatsapp_media_subpath(path)
        except ValueError:
            raise Http404()

        media_path = _build_media_path(
            '{}{}'.format(WHATSAPP_MEDIA_PREFIX, normalized_path)
        )
        is_valid, validation_details = validate_whatsapp_media_signature(
            request, media_path
        )
        if not is_valid:
            logger.warning(
                'Signed WhatsApp media request rejected: '
                'reason=%s path=%s expires=%s has_signature=%s '
                'client_ip=%s request_path=%s',
                validation_details.get('reason'),
                validation_details.get('media_path'),
                validation_details.get('expires'),
                validation_details.get('has_signature'),
                request.META.get('REMOTE_ADDR'),
                request.path,
            )
            return HttpResponseForbidden()

        absolute_path = _whatsapp_absolute_path(normalized_path)
        if (
            not absolute_path or
            not os.path.exists(absolute_path) or
            not os.path.isfile(absolute_path)
        ):
            raise Http404()

        response = FileResponse(open(absolute_path, 'rb'), content_type='application/octet-stream')
        return _cabeceras_de_entrega(response, normalized_path)


@method_decorator(login_required, name='dispatch')
class AuthenticatedMediaServeView(View):
    """
    Sirve MEDIA_ROOT solo a usuarios autenticados y autorizados (deny-by-default).
    Rutas bajo archivos_whatsapp/ se delegan a SignedWhatsappMediaView
    (evita bypass vía /media/./archivos_whatsapp/... o path traversal).
    """

    def get(self, request, path):
        if not isinstance(path, str) or '\x00' in path:
            raise Http404()
        # Normalizar separadores y segmentos redundantes sin permitir escape
        normalized = os.path.normpath(path or '').replace('\\', '/')
        if normalized in ('.', ''):
            raise Http404()
        if normalized.startswith('../') or normalized == '..' or normalized.startswith('/'):
            raise Http404()
        # Quitar './' residual al inicio
        while normalized.startswith('./'):
            normalized = normalized[2:]

        if normalized == WHATSAPP_MEDIA_PREFIX.rstrip('/') or normalized.startswith(
            WHATSAPP_MEDIA_PREFIX
        ):
            subpath = normalized[len(WHATSAPP_MEDIA_PREFIX):]
            return SignedWhatsappMediaView.as_view()(request, path=subpath)

        if not _usuario_puede_acceder_media(request.user, normalized):
            logger.warning(
                'Media access denied: user_id=%s path=%s client_ip=%s',
                getattr(request.user, 'id', None),
                normalized,
                request.META.get('REMOTE_ADDR'),
            )
            return HttpResponseForbidden()

        absolute_path = _safe_media_absolute_path(settings.MEDIA_ROOT, normalized)
        if (
            not absolute_path or
            not os.path.exists(absolute_path) or
            not os.path.isfile(absolute_path)
        ):
            raise Http404()

        response = FileResponse(open(absolute_path, 'rb'), content_type='application/octet-stream')
        return _cabeceras_de_entrega(response, normalized)
