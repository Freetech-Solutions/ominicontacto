# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions
#
# This file is part of OMniLeads
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License version 3, as published by
# the Free Software Foundation.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this program.  If not, see http://www.gnu.org/licenses/.

"""
Protección anti-SSRF y anti-DNS-rebinding para conexiones TCP/TLS (IMAP/SMTP)
de email_app.

Reutiliza las primitivas de clasificación de IP y allowlist de
``ominicontacto_app.services.sistema_externo.safe_http``:
- Bloquea direcciones privadas, loopback, link-local/metadata, CGNAT,
  multicast, reservadas, sin especificar e IPv4 embebidas en IPv6
  (mapped, 6to4, NAT64), salvo que estén explícitamente permitidas en la
  variable de Constance ``EMAIL_HOST_ALLOWLIST``.
- Valida el rango de puertos (1..65535).
- Fija la conexión a la IP ya resuelta y validada para impedir DNS rebinding,
  preservando el hostname original para SNI y verificación del certificado TLS.
"""

import asyncio
import ipaddress
import logging
import re
import socket

from django.utils.translation import gettext as _

from ominicontacto_app.services.sistema_externo.safe_http import (
    AllowList,
    DestinoNoPermitidoError,
    _normalizar_host,
    ip_permitida,
)

logger = logging.getLogger(__name__)

_FORBIDDEN_HOST_CHARS_RE = re.compile(r'[\s/@\\]')


def obtener_email_allowlist():
    try:
        from constance import config
        texto = getattr(config, 'EMAIL_HOST_ALLOWLIST', '')
    except Exception:
        texto = ''
    return AllowList.desde_texto(texto)


def validar_puerto(port):
    if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
        raise DestinoNoPermitidoError(_('Puerto de servidor de correo inválido.'))
    return port


def validar_host_puerto(host, port, allowlist=None):
    """
    Resuelve ``host`` y valida que TODAS las direcciones IP resultantes estén
    permitidas (públicas o habilitadas en ``EMAIL_HOST_ALLOWLIST``).
    Retorna la lista de resultados de ``socket.getaddrinfo``.
    """
    validar_puerto(port)
    if allowlist is None:
        allowlist = obtener_email_allowlist()

    if not isinstance(host, str):
        raise DestinoNoPermitidoError(_('El host de correo no es válido.'))

    normalizado = _normalizar_host(host)
    if not normalizado or _FORBIDDEN_HOST_CHARS_RE.search(normalizado):
        raise DestinoNoPermitidoError(_('El host de correo no es válido.'))

    try:
        resultados = socket.getaddrinfo(normalizado, port, 0, socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError):
        raise DestinoNoPermitidoError(_('No se pudo resolver el host del servidor de correo.'))

    if not resultados:
        raise DestinoNoPermitidoError(_('No se pudo resolver el host del servidor de correo.'))

    if allowlist.permite_host(normalizado):
        return resultados

    for resultado in resultados:
        ip_str = resultado[4][0].split('%')[0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            raise DestinoNoPermitidoError(_('El host de correo resolvió a una dirección inválida.'))
        if not ip_permitida(ip, allowlist):
            logger.warning('email_app: destino bloqueado por política anti-SSRF %s (%s)', normalizado, ip)
            raise DestinoNoPermitidoError(
                _('El host de correo apunta a una dirección interna no habilitada. '
                  'Si el destino es legítimo, un administrador debe agregarlo a '
                  'EMAIL_HOST_ALLOWLIST.')
            )

    return resultados


def open_safe_socket(
    host,
    port,
    timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
    source_address=None,
    allowlist=None,
):
    """
    Resuelve, valida y abre un socket TCP conectando directamente a las IPs
    validadas (evita DNS rebinding entre la validación y el connect()).
    """
    resultados = validar_host_puerto(host, port, allowlist=allowlist)
    last_err = None
    for family, socktype, proto, _canonname, sockaddr in resultados:
        sock = None
        try:
            sock = socket.socket(family, socktype, proto)
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            return sock
        except OSError as err:
            last_err = err
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
    if last_err is not None:
        raise last_err
    raise OSError('getaddrinfo returns an empty list')


async def resolve_safe_endpoints_async(host, port, allowlist=None):
    """Versión asíncrona de ``validar_host_puerto`` para el worker aioimaplib."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, validar_host_puerto, host, port, allowlist)
