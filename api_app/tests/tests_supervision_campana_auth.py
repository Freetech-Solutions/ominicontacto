# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions

from __future__ import unicode_literals

from django.urls import reverse

from ominicontacto_app.models import Campana, User
from ominicontacto_app.tests.factories import CampanaFactory, OpcionCalificacionFactory
from ominicontacto_app.tests.utiles import OMLBaseTest, PASSWORD


class SupervisionCampanaAuthTests(OMLBaseTest):
    """Auth/IDOR en endpoints legacy api_supervision/*_campana."""

    def setUp(self):
        super(SupervisionCampanaAuthTests, self).setUp()
        self.admin = self.crear_supervisor_profile(rol=User.ADMINISTRADOR)
        self.supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        self.campana_propia = CampanaFactory.create(estado=Campana.ESTADO_ACTIVA)
        self.campana_ajena = CampanaFactory.create(estado=Campana.ESTADO_ACTIVA)
        self.campana_propia.supervisors.add(self.supervisor.user)
        OpcionCalificacionFactory(campana=self.campana_propia)
        OpcionCalificacionFactory(campana=self.campana_ajena)

    def test_anonimo_calificaciones_campana_403(self):
        url = reverse(
            'api_supervision_calificaciones_campana',
            kwargs={'pk_campana': self.campana_propia.pk},
        )
        response = self.client.get(url)
        self.assertIn(response.status_code, (401, 403))

    def test_anonimo_llamadas_campana_403(self):
        url = reverse(
            'api_supervision_llamadas_campana',
            kwargs={'pk_campana': self.campana_propia.pk},
        )
        response = self.client.get(url)
        self.assertIn(response.status_code, (401, 403))

    def test_supervisor_calificaciones_campana_propia_ok(self):
        self.client.login(username=self.supervisor.user.username, password=PASSWORD)
        url = reverse(
            'api_supervision_calificaciones_campana',
            kwargs={'pk_campana': self.campana_propia.pk},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data.get('status'), 'OK')

    def test_supervisor_calificaciones_campana_ajena_403(self):
        self.client.login(username=self.supervisor.user.username, password=PASSWORD)
        url = reverse(
            'api_supervision_calificaciones_campana',
            kwargs={'pk_campana': self.campana_ajena.pk},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)

    def test_admin_calificaciones_campana_ajena_ok(self):
        self.client.login(username=self.admin.user.username, password=PASSWORD)
        url = reverse(
            'api_supervision_calificaciones_campana',
            kwargs={'pk_campana': self.campana_ajena.pk},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data.get('status'), 'OK')
