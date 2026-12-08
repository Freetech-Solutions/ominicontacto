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
"""
Las exportaciones CSV del centro de contacto separan el task_id por usuario: cada usuario solo
puede descargar el archivo que generó, aunque otro use el mismo task_id.
"""
import os
import shutil
import tempfile

from django.test import override_settings
from django.urls import reverse

from ominicontacto_app.models import User
from ominicontacto_app.tests.utiles import OMLBaseTest, PASSWORD
from reportes_app.services.exportacion_canalidades_centro_contacto import (
    DIRECTORIO_REPORTE, PREFIJO_ARCHIVO)
from reportes_app.services.tarea_exportacion import id_archivo, task_id_valido

TASK_ID = 'mj3x9kabc1'


class TareaExportacionTest(OMLBaseTest):

    def test_task_id_valido(self):
        for task_id in ('mj3x9kabc1', 'task-valid-001', 'a_b', 'a' * 64):
            self.assertTrue(task_id_valido(task_id), task_id)

    def test_task_id_invalido(self):
        for task_id in (None, '', '../x', 'a/b', 'a\\b', 'a b', 'a' * 65, 'ñ', 5):
            self.assertFalse(task_id_valido(task_id), task_id)

    def test_id_archivo_separa_por_usuario(self):
        self.assertEqual(id_archivo(7, TASK_ID), '7_' + TASK_ID)
        self.assertNotEqual(id_archivo(7, TASK_ID), id_archivo(8, TASK_ID))


class DescargaCSVPorUsuarioTest(OMLBaseTest):

    def setUp(self):
        super(DescargaCSVPorUsuarioTest, self).setUp()
        self.cargar_permisos_oml()
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        self.supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        self.otro_supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        # CSV generado por `supervisor` para TASK_ID
        directorio = os.path.join(self.media_root, DIRECTORIO_REPORTE)
        os.makedirs(directorio)
        self.nombre = '{0}_{1}.csv'.format(
            PREFIJO_ARCHIVO, id_archivo(self.supervisor.user.id, TASK_ID))
        with open(os.path.join(directorio, self.nombre), 'w') as archivo:
            archivo.write('Campaña\n')

    def _descargar(self, user, task_id=TASK_ID):
        self.client.login(username=user.username, password=PASSWORD)
        with override_settings(MEDIA_ROOT=self.media_root):
            return self.client.get(reverse(
                'reporte_centro_de_contacto_descargar_canalidades_csv', args=[task_id]))

    def test_el_usuario_descarga_su_archivo(self):
        response = self._descargar(self.supervisor.user)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].endswith(
            '{0}/{1}'.format(DIRECTORIO_REPORTE, self.nombre)))

    def test_otro_usuario_con_el_mismo_task_id_no_lo_descarga(self):
        response = self._descargar(self.otro_supervisor.user)
        self.assertEqual(response.status_code, 404)

    def test_task_id_invalido_devuelve_400(self):
        response = self._descargar(self.supervisor.user, task_id='a' * 65)
        self.assertEqual(response.status_code, 400)
