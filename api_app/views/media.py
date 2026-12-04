# -*- coding: utf-8 -*-

import logging
import os

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.utils._os import safe_join
from django.utils.decorators import method_decorator
from django.views import View
from django.views.static import serve as static_serve

from api_app.services.media_url import (
    WHATSAPP_MEDIA_PREFIX,
    _build_media_path,
    normalize_whatsapp_media_subpath,
    validate_whatsapp_media_signature,
)
from whatsapp_app.models import MensajeWhatsapp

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
    '.mp4': 'video/mp4',
    '.3gp': 'video/3gpp',
}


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
    True si el archivo está referenciado en MensajeWhatsapp y debe servir
    solo con firma válida. `path` debe estar ya normalizado (sin ./ ni ..).
    """
    relative_path = '{}{}'.format(WHATSAPP_MEDIA_PREFIX, path)
    return MensajeWhatsapp.objects.filter(file=relative_path).exists()


def _whatsapp_absolute_path(normalized_subpath):
    """
    Resuelve el path absoluto bajo MEDIA_ROOT/archivos_whatsapp/.
    Rechaza escapes fuera del directorio de WhatsApp.
    """
    try:
        absolute_path = safe_join(
            settings.MEDIA_ROOT, WHATSAPP_MEDIA_PREFIX.rstrip('/'), normalized_subpath
        )
    except Exception:
        return None

    try:
        whatsapp_root = safe_join(settings.MEDIA_ROOT, WHATSAPP_MEDIA_PREFIX.rstrip('/'))
    except Exception:
        return None

    if absolute_path is None or whatsapp_root is None:
        return None

    abs_norm = os.path.realpath(absolute_path)
    root_norm = os.path.realpath(whatsapp_root)
    if abs_norm != root_norm and not abs_norm.startswith(root_norm + os.sep):
        return None
    return absolute_path


class SignedWhatsappMediaView(View):
    def get(self, request, path):
        try:
            normalized_path = normalize_whatsapp_media_subpath(path)
        except ValueError:
            raise Http404()

        media_path = _build_media_path(
            '{}{}'.format(WHATSAPP_MEDIA_PREFIX, normalized_path)
        )
        if requires_signed_whatsapp_media(normalized_path):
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
    Sirve MEDIA_ROOT solo a usuarios autenticados.
    Rutas bajo archivos_whatsapp/ se delegan a SignedWhatsappMediaView
    (evita bypass vía /media/./archivos_whatsapp/... o path traversal).
    """

    def get(self, request, path):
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

        return static_serve(request, path=normalized, document_root=settings.MEDIA_ROOT)
