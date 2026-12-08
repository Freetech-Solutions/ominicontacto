# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions
#
# This file is part of OMniLeads

"""Regresión: vistas emsg de notification_app exigen login y permiso de Administrador."""

from __future__ import unicode_literals

from django.urls import reverse

from ominicontacto_app.models import User
from ominicontacto_app.tests.utiles import OMLBaseTest, PASSWORD


class TestsAutenticacionEmsg(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self, *args, **kwargs):
        super(TestsAutenticacionEmsg, self).setUp(*args, **kwargs)
        self.admin = self.crear_administrador()
        self.supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        self.list_url = reverse('notification-message--emsg-list')
        self.detail_url = reverse(
            'notification-message--emsg-detail', kwargs={'pk': 'user.created'})

    def test_anonimo_es_redirigido_al_login(self):
        for url in (self.list_url, self.detail_url):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn('/accounts/login/', response.url)

    def test_supervisor_no_puede_listar_emsg(self):
        self.client.login(username=self.supervisor.user.username, password=PASSWORD)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 403)

    def test_administrador_puede_listar_emsg(self):
        self.client.login(username=self.admin.username, password=PASSWORD)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
