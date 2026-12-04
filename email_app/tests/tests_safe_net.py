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

from __future__ import unicode_literals

import asyncio
import socket
import ssl
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from asgiref.sync import async_to_sync
from constance.test import override_config
from django.test import TestCase

from email_app.adapter import aioimaplib as aioimaplib_adapter
from email_app.adapter import imaplib as imaplib_adapter
from email_app.adapter import smtplib as smtplib_adapter
from email_app.adapter.safe_net import (
    AllowList,
    DestinoNoPermitidoError,
    open_safe_socket,
    validar_host_puerto,
)
from ominicontacto_app.tests.services.tests_safe_http import (
    GETADDRINFO,
    IP_PUBLICA,
    fake_getaddrinfo,
)


class EmailSafeNetTests(TestCase):
    databases = {'default', 'replica'}

    def test_validar_host_puerto_bloquea_ips_no_publicas(self):
        bloqueadas = [
            "127.0.0.1",
            "10.0.0.1",
            "172.16.0.1",
            "192.168.1.10",
            "169.254.169.254",
            "100.64.0.1",
            "0.0.0.0",
            "::1",
            "fe80::1",
            "fd00::1",
            "::ffff:127.0.0.1",
            "::ffff:169.254.169.254",
            "64:ff9b::10.0.0.1",
        ]
        for ip in bloqueadas:
            with patch(GETADDRINFO, fake_getaddrinfo({ip: [ip]})):
                with self.assertRaises(DestinoNoPermitidoError, msg=f"Debería bloquear {ip}"):
                    validar_host_puerto(ip, 993, allowlist=AllowList())

    def test_validar_host_puerto_bloquea_respuesta_dns_mixta(self):
        dns = fake_getaddrinfo({"mail.evil.test": [IP_PUBLICA, "169.254.169.254"]})
        with patch(GETADDRINFO, dns):
            with self.assertRaises(DestinoNoPermitidoError):
                validar_host_puerto("mail.evil.test", 993, allowlist=AllowList())

    def test_validar_host_puerto_rechaza_puertos_y_hosts_invalidos(self):
        for bad_port in (0, -1, 65536, True, "993"):
            with self.assertRaises(DestinoNoPermitidoError):
                validar_host_puerto("imap.example.com", bad_port, allowlist=AllowList())
        for bad_host in ("", "   ", "imap.example.com/path", "user@host", "host name"):
            with self.assertRaises(DestinoNoPermitidoError):
                validar_host_puerto(bad_host, 993, allowlist=AllowList())

    def test_validar_host_puerto_permite_ip_publica(self):
        dns = fake_getaddrinfo({"imap.example.com": [IP_PUBLICA]})
        with patch(GETADDRINFO, dns):
            resultados = validar_host_puerto("imap.example.com", 993, allowlist=AllowList())
        self.assertEqual(resultados[0][4][0], IP_PUBLICA)

    @override_config(EMAIL_HOST_ALLOWLIST="mail.intranet.local, 10.20.5.0/24")
    def test_validar_host_puerto_respeta_email_host_allowlist(self):
        dns = fake_getaddrinfo({
            "mail.intranet.local": ["192.168.50.10"],
            "relay.corp": ["10.20.5.25"],
            "other.corp": ["10.20.6.25"],
        })
        with patch(GETADDRINFO, dns):
            self.assertTrue(validar_host_puerto("mail.intranet.local", 587))
            self.assertTrue(validar_host_puerto("relay.corp", 587))
            with self.assertRaises(DestinoNoPermitidoError):
                validar_host_puerto("other.corp", 587)

    def test_open_safe_socket_fija_ip_validada_anti_dns_rebinding(self):
        """Solo se resuelve DNS una vez y sock.connect recibe la IP validada."""
        call_count = {"n": 0}

        def rebinding_getaddrinfo(host, port, family=0, socktype=0, proto=0, flags=0):
            call_count["n"] += 1
            ip = IP_PUBLICA if call_count["n"] == 1 else "127.0.0.1"
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port))]

        fake_sock = MagicMock()
        with patch(GETADDRINFO, side_effect=rebinding_getaddrinfo), patch(
            "email_app.adapter.safe_net.socket.socket", return_value=fake_sock
        ):
            sock = open_safe_socket("rebind.example.com", 993, timeout=5, allowlist=AllowList())

        self.assertIs(sock, fake_sock)
        self.assertEqual(call_count["n"], 1)
        fake_sock.connect.assert_called_once_with((IP_PUBLICA, 993))

    def test_imap_client_bloquea_destino_interno_antes_de_abrir_socket(self):
        dns = fake_getaddrinfo({"169.254.169.254": ["169.254.169.254"]})
        with patch(GETADDRINFO, dns), patch(
            "email_app.adapter.safe_net.socket.socket"
        ) as mock_sock:
            with self.assertRaises(DestinoNoPermitidoError):
                imaplib_adapter.client({
                    "protocol": "imap+ssl",
                    "host": "169.254.169.254",
                    "port": 993,
                    "ssl_check_hostname": True,
                })
        mock_sock.assert_not_called()

    def test_smtp_client_bloquea_destino_interno_antes_de_abrir_socket(self):
        dns = fake_getaddrinfo({"127.0.0.1": ["127.0.0.1"]})
        for proto in ("smtp+tls", "smtp+ssl"):
            with patch(GETADDRINFO, dns), patch(
                "email_app.adapter.safe_net.socket.socket"
            ) as mock_sock:
                with self.assertRaises(DestinoNoPermitidoError):
                    smtplib_adapter.client({
                        "protocol": proto,
                        "host": "127.0.0.1",
                        "port": 6379,
                    })
            mock_sock.assert_not_called()

    def test_aioimaplib_client_bloquea_destino_interno_y_fija_ip_con_sni(self):
        async def _run():
            # Caso 1: bloqueado
            acc_blocked = SimpleNamespace(
                settings={
                    "inbound": {
                        "protocol": "imap+ssl",
                        "host": "10.0.0.5",
                        "port": 993,
                        "ssl_check_hostname": True,
                    }
                }
            )
            with patch(GETADDRINFO, fake_getaddrinfo({"10.0.0.5": ["10.0.0.5"]})):
                with self.assertRaises(DestinoNoPermitidoError):
                    await aioimaplib_adapter.client(acc_blocked)

            # Caso 2: permitido -> conecta a IP validada conservando server_hostname original
            acc_ok = SimpleNamespace(
                settings={
                    "inbound": {
                        "protocol": "imap+ssl",
                        "host": "imap.example.com",
                        "port": 993,
                        "ssl_check_hostname": True,
                    }
                }
            )
            loop = asyncio.get_running_loop()
            captured = {}

            async def fake_create_connection(protocol_factory, host, port, **kwargs):
                captured["host"] = host
                captured["port"] = port
                captured["server_hostname"] = kwargs.get("server_hostname")
                captured["ssl"] = kwargs.get("ssl")
                proto = protocol_factory()
                async with proto.state_condition:
                    proto.state = "NONAUTH"
                    proto.state_condition.notify_all()
                return (MagicMock(), proto)

            with patch(
                GETADDRINFO, fake_getaddrinfo({"imap.example.com": [IP_PUBLICA]})
            ), patch.object(loop, "create_connection", side_effect=fake_create_connection):
                cli = await aioimaplib_adapter.client(acc_ok, timeout=2)
                await cli._client_task

            self.assertEqual(captured["host"], IP_PUBLICA)
            self.assertEqual(captured["port"], 993)
            self.assertEqual(captured["server_hostname"], "imap.example.com")
            self.assertIsInstance(captured["ssl"], ssl.SSLContext)

        async_to_sync(_run)()
