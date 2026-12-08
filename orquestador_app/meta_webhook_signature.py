# -*- coding: utf-8 -*-

import hashlib
import hmac
import logging
import re

from django.http import HttpResponse
from rest_framework import status


logger = logging.getLogger(__name__)

_META_CHALLENGE_RE = re.compile(r'^[A-Za-z0-9._-]{1,256}$')


def build_webhook_plain_response(body='', status_code=status.HTTP_200_OK):
    response = HttpResponse(
        body,
        status=status_code,
        content_type='text/plain; charset=utf-8',
    )
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return response


def verify_meta_webhook_challenge(request, expected_token, app_id, channel):
    """
    Valida la suscripción GET de webhooks de Meta (WhatsApp, Facebook Messenger,
    Instagram) evitando Reflected XSS:
    - Exige hub.mode=subscribe, hub.verify_token válido (compare_digest) y
      hub.challenge alfanumérico seguro.
    - Nunca refleja hub.challenge en respuestas de error (403 con cuerpo vacío).
    - Responde 200 como text/plain con X-Content-Type-Options: nosniff y CSP sandbox.
    """
    mode = request.GET.get('hub.mode')
    token = request.GET.get('hub.verify_token')
    challenge = request.GET.get('hub.challenge')

    if mode != 'subscribe':
        logger.warning(
            "Webhook Meta %s (app_id=%s): verificacion GET rechazada (hub.mode invalido).",
            channel, app_id)
        return build_webhook_plain_response('', status.HTTP_403_FORBIDDEN)

    if (
        not isinstance(expected_token, str) or not expected_token or
        not isinstance(token, str) or not token or
        not hmac.compare_digest(token, expected_token)
    ):
        logger.warning(
            "Webhook Meta %s (app_id=%s): verificacion GET rechazada (verify_token invalido).",
            channel, app_id)
        return build_webhook_plain_response('', status.HTTP_403_FORBIDDEN)

    if not isinstance(challenge, str) or not _META_CHALLENGE_RE.match(challenge):
        logger.warning(
            "Webhook Meta %s (app_id=%s): verificacion GET rechazada (hub.challenge invalido).",
            channel, app_id)
        return build_webhook_plain_response('', status.HTTP_403_FORBIDDEN)

    return build_webhook_plain_response(challenge, status.HTTP_200_OK)


def verify_meta_webhook_signature(request, app_secret, app_id, channel):
    """Validate Meta's HMAC-SHA256 signature. Requests are rejected when no
    App Secret is configured for the page, account or line."""
    if not app_secret:
        logger.warning(
            "Webhook Meta %s (app_id=%s): no hay App Secret configurado. "
            "Se rechaza el request.",
            channel, app_id)
        return False

    signature_header = request.headers.get('X-Hub-Signature-256', '')
    if not signature_header:
        logger.warning(
            "Webhook Meta %s (app_id=%s): request sin header X-Hub-Signature-256.",
            channel, app_id)
        return False

    expected = 'sha256=' + hmac.new(
        app_secret.encode('utf-8'), request.body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature_header, expected):
        logger.warning(
            "Webhook Meta %s (app_id=%s): firma HMAC invalida. "
            "Posible solicitud no autorizada.",
            channel, app_id)
        return False

    return True
