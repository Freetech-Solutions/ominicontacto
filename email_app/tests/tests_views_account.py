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
#
from __future__ import unicode_literals

from unittest.mock import patch

from constance.test import override_config
from django.urls import reverse
from rest_framework import status

from email_app import models
from ominicontacto_app.forms.base import CampaignEmailAccountForm
from ominicontacto_app.models import User
from ominicontacto_app.tests.factories import CampanaFactory
from ominicontacto_app.tests.services.tests_safe_http import (
    GETADDRINFO, IP_PUBLICA, fake_getaddrinfo,
)
from ominicontacto_app.tests.utiles import OMLBaseTest, PASSWORD


class AccountABMTest(OMLBaseTest):
    """ABM (alta/baja/modificación) de cuentas de correo (email_app)."""

    def setUp(self):
        super(AccountABMTest, self).setUp()
        dns = fake_getaddrinfo({
            "imap.example.com": [IP_PUBLICA],
            "smtp.example.com": [IP_PUBLICA],
            "mail.intranet.local": ["10.20.5.25"],
            "127.0.0.1": ["127.0.0.1"],
            "169.254.169.254": ["169.254.169.254"],
        })
        patcher = patch(GETADDRINFO, dns)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.admin = self.crear_supervisor_profile(rol=User.ADMINISTRADOR)
        self.client.login(username=self.admin.user.username, password=PASSWORD)

    def _payload(self, name):
        return {
            "name": name,
            "active": True,
            "inbound": {
                "protocol": "imap+ssl",
                "host": "imap.example.com",
                "port": 993,
                "auth_type": "basic",
                "username": "user@example.com",
                "password": "secret-inbound",
                "fetch_mode": "poll",
                "idle_duration": 300,
                "poll_interval": 300,
                "mailbox": "INBOX",
                "since": "",
                "ssl_check_hostname": True,
            },
            "outbound": {
                "protocol": "smtp+tls",
                "host": "smtp.example.com",
                "port": 587,
                "auth_type": "basic",
                "username": "user@example.com",
                "password": "secret-outbound",
                "from_addr": "user@example.com",
            },
        }

    def _create_account(self, name):
        payload = self._payload(name)
        settings = {"inbound": payload["inbound"], "outbound": payload["outbound"]}
        return models.Account.objects.create(name=name, active=True, settings=settings)

    def test_purge_history_deletes_local_data_and_resets_insights(self):
        account = self._create_account("purge-cuenta")
        account.insights = {"mailbox": "INBOX", "uidnext": 50, "uidvalidity": 999}
        account.save()
        conv = models.ConversacionEmail.objects.create(account=account, thread_key="<p@e>")
        models.Message.objects.create(
            account=account, conversation=conv, content_bytes=b"",
            content_stamp="pg1", mailbox_uidva="999:1")
        url = reverse("email:api:v1:account-purge-history", args=[account.pk])
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(models.Message.objects.filter(account=account).exists())
        self.assertFalse(
            models.ConversacionEmail.objects.filter(account=account).exists())
        account.refresh_from_db()
        # insights reset -> next sync re-downloads from SINCE
        self.assertEqual(account.insights, {})

    # --- Alta (create) -----------------------------------------------------

    def test_account_create(self):
        url = reverse("email:api:v1:account-list")
        response = self.client.post(
            url, self._payload("alta-cuenta"), content_type="application/json"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(models.Account.objects.filter(name="alta-cuenta").exists())

    def test_account_create_rejects_xoauth2(self):
        """OAuth2 (xoauth2) no está implementado: el alta debe rechazarse con
        400 en validación, en lugar de crear una cuenta que luego rompe el
        servicio de sync con 'Unhandled auth_type'."""
        url = reverse("email:api:v1:account-list")
        payload = self._payload("xoauth2-cuenta")
        payload["inbound"]["auth_type"] = "xoauth2"
        response = self.client.post(url, payload, content_type="application/json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(models.Account.objects.filter(name="xoauth2-cuenta").exists())

    # --- Modificación (update) ---------------------------------------------

    def test_account_update(self):
        account = self._create_account("nombre-viejo")
        url = reverse("email:api:v1:account-detail", args=[account.pk])
        response = self.client.put(
            url, self._payload("nombre-nuevo"), content_type="application/json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        account.refresh_from_db()
        self.assertEqual(account.name, "nombre-nuevo")

    # --- Baja (delete) -----------------------------------------------------

    def test_account_delete(self):
        account = self._create_account("a-borrar")
        url = reverse("email:api:v1:account-detail", args=[account.pk])
        response = self.client.delete(url, content_type="application/json")
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(models.Account.objects.filter(pk=account.pk).exists())

    def test_account_delete_in_use_returns_conflict(self):
        """Borrar una cuenta usada por una campaña responde 409 con leyenda
        amigable que nombra la campaña, en lugar del 500 por ProtectedError."""
        account = self._create_account("en-uso")
        campana = CampanaFactory.create()
        models.CampaignAccount.objects.create(campaign=campana, account=account)

        url = reverse("email:api:v1:account-detail", args=[account.pk])
        response = self.client.delete(url, content_type="application/json")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn(campana.nombre, response.json()["detail"])
        # La cuenta NO debe haber sido eliminada.
        self.assertTrue(models.Account.objects.filter(pk=account.pk).exists())

    def test_account_list_includes_assigned_campaign(self):
        account = self._create_account("cuenta-campana")
        campana = CampanaFactory.create(nombre="EmailCamp")
        models.CampaignAccount.objects.create(campaign=campana, account=account)

        response = self.client.get(reverse("email:api:v1:account-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        row = next(item for item in response.json() if item["id"] == account.pk)
        self.assertEqual(row["assigned_campaign"]["id"], campana.pk)
        self.assertEqual(row["assigned_campaign"]["name"], campana.nombre)
        self.assertEqual(
            row["assigned_campaign"]["display"],
            "{} - {}".format(campana.pk, campana.nombre),
        )

    def test_account_retrieve_includes_assigned_campaign(self):
        account = self._create_account("cuenta-detalle")
        campana = CampanaFactory.create(nombre="EmailCamp")
        models.CampaignAccount.objects.create(campaign=campana, account=account)

        response = self.client.get(
            reverse("email:api:v1:account-detail", args=[account.pk])
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["assigned_campaign"]["id"], campana.pk)

    def test_campaign_email_form_rejects_account_used_by_another_campaign(self):
        account = self._create_account("cuenta-en-uso")
        campana = CampanaFactory.create(nombre="Campana Original")
        models.CampaignAccount.objects.create(campaign=campana, account=account)

        form = CampaignEmailAccountForm(data={
            "account": account.pk,
            "service_level": 90,
        })

        self.assertFalse(form.is_valid())
        error = form.errors["account"][0]
        self.assertIn("{} - {}".format(campana.pk, campana.nombre), error)
        self.assertIn("esta cuenta ya está en uso", error)

    def test_campaign_email_form_allows_current_campaign_account(self):
        account = self._create_account("cuenta-propia")
        campana = CampanaFactory.create(nombre="Campana Propia")
        campaign_account = models.CampaignAccount.objects.create(
            campaign=campana, account=account
        )

        form = CampaignEmailAccountForm(
            instance=campaign_account,
            data={"account": account.pk, "service_level": 90},
        )

        self.assertTrue(form.is_valid())

    def test_campaign_account_save_assigns_open_null_campaign_conversations(self):
        account = self._create_account("cuenta-backfill")
        campana = CampanaFactory.create(nombre="Campana Backfill")
        pending = models.ConversacionEmail.objects.create(
            account=account,
            campana=None,
            agent=None,
            status=models.ConversacionEmail.STATUS_NEW,
            thread_key="<new@example.com>",
        )
        closed = models.ConversacionEmail.objects.create(
            account=account,
            campana=None,
            agent=None,
            status=models.ConversacionEmail.STATUS_CLOSED,
            thread_key="<closed@example.com>",
        )

        models.CampaignAccount.objects.create(campaign=campana, account=account)

        pending.refresh_from_db()
        closed.refresh_from_db()
        self.assertEqual(pending.campana_id, campana.pk)
        self.assertIsNone(closed.campana_id)

    # --- Permisos ----------------------------------------------------------

    def test_account_requires_authentication(self):
        self.client.logout()
        account = self._create_account("sin-auth")
        list_url = reverse("email:api:v1:account-list")
        detail_url = reverse("email:api:v1:account-detail", args=[account.pk])
        self.assertEqual(self.client.get(list_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.post(list_url).status_code, status.HTTP_403_FORBIDDEN
        )
        self.assertEqual(
            self.client.delete(detail_url).status_code, status.HTTP_403_FORBIDDEN
        )

    # --- Anti-SSRF y sanitización de errores en test -----------------------

    def test_account_create_rejects_internal_and_metadata_hosts(self):
        url = reverse("email:api:v1:account-list")
        for bad_host in ("127.0.0.1", "169.254.169.254", "mail.intranet.local"):
            payload = self._payload(f"ssrf-{bad_host}")
            payload["inbound"]["host"] = bad_host
            response = self.client.post(url, payload, content_type="application/json")
            self.assertEqual(
                response.status_code,
                status.HTTP_400_BAD_REQUEST,
                f"Debería rechazar inbound host={bad_host}",
            )
            self.assertIn("inbound", response.json())

            payload_out = self._payload(f"ssrf-out-{bad_host}")
            payload_out["outbound"]["host"] = bad_host
            response_out = self.client.post(url, payload_out, content_type="application/json")
            self.assertEqual(
                response_out.status_code,
                status.HTTP_400_BAD_REQUEST,
                f"Debería rechazar outbound host={bad_host}",
            )
            self.assertIn("outbound", response_out.json())

    def test_account_create_rejects_port_zero(self):
        url = reverse("email:api:v1:account-list")
        payload = self._payload("port-zero")
        payload["outbound"]["port"] = 0
        response = self.client.post(url, payload, content_type="application/json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("outbound", response.json())

    @override_config(EMAIL_HOST_ALLOWLIST="mail.intranet.local")
    def test_account_create_allows_host_in_email_host_allowlist(self):
        url = reverse("email:api:v1:account-list")
        payload = self._payload("intranet-ok")
        payload["inbound"]["host"] = "mail.intranet.local"
        payload["outbound"]["host"] = "mail.intranet.local"
        response = self.client.post(url, payload, content_type="application/json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_account_test_blocks_internal_host_and_sanitizes_socket_errors(self):
        account = self._create_account("ssrf-stored")
        account.settings["inbound"]["host"] = "169.254.169.254"
        account.settings["outbound"]["host"] = "127.0.0.1"
        account.settings["outbound"]["port"] = 6379
        account.save()

        url = reverse("email:api:v1:account-test", args=[account.pk])
        with patch("email_app.adapter.safe_net.socket.socket") as mock_sock:
            response = self.client.post(
                url,
                {"action": ["inbound", "outbound"]},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertFalse(data["inbound"]["ok"])
        self.assertFalse(data["outbound"]["ok"])
        self.assertIn("EMAIL_HOST_ALLOWLIST", data["inbound"]["errors"][0])
        self.assertIn("EMAIL_HOST_ALLOWLIST", data["outbound"]["errors"][0])
        mock_sock.assert_not_called()

    def test_account_test_does_not_leak_raw_exception_details(self):
        account = self._create_account("banner-leak")
        url = reverse("email:api:v1:account-test", args=[account.pk])
        with patch(
            "email_app.api.v1.account.imaplib.client",
            side_effect=ConnectionRefusedError(111, "Connection refused to 10.0.0.9:143"),
        ), patch(
            "email_app.api.v1.account.smtplib.client",
            side_effect=RuntimeError("INTERNAL-SECRET-BANNER-REDIS-7.2"),
        ):
            response = self.client.post(
                url,
                {"action": ["inbound", "outbound"]},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        body = response.content.decode("utf-8")
        self.assertNotIn("10.0.0.9", body)
        self.assertNotIn("Connection refused", body)
        self.assertNotIn("INTERNAL-SECRET-BANNER", body)
        data = response.json()
        self.assertFalse(data["inbound"]["ok"])
        self.assertFalse(data["outbound"]["ok"])
        self.assertEqual(len(data["inbound"]["errors"]), 1)
        self.assertEqual(len(data["outbound"]["errors"]), 1)
