# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions
#
# This file is part of OMniLeads

"""Regresión: DEFAULT_PERMISSION_CLASSES = TienePermisoOML y vistas sin permiso explícito."""

from __future__ import unicode_literals

import json
from unittest.mock import MagicMock, patch

from django.test import RequestFactory
from django.urls import ResolverMatch, reverse

from api_app.views.permissions import TienePermisoOML
from ominicontacto_app.models import Campana, User
from ominicontacto_app.tests.factories import BaseDatosContactoFactory, CampanaFactory
from ominicontacto_app.tests.utiles import OMLBaseTest, PASSWORD


class TienePermisoOMLAlternativosTest(OMLBaseTest):
    """TienePermisoOML debe respetar URL_PERMISOS_ALTERNATIVOS como el middleware."""

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(TienePermisoOMLAlternativosTest, self).setUp()
        self.admin = self.crear_administrador()
        self.factory = RequestFactory()
        self.permission = TienePermisoOML()

    def _resolver(self, url_name):
        return ResolverMatch(lambda: None, (), {}, url_name=url_name)

    @patch('api_app.views.permissions.resolve')
    def test_acepta_permiso_alternativo_reporte_centro(self, mock_resolve):
        mock_resolve.return_value = self._resolver('api_reporte_centro_de_contacto')
        request = self.factory.get('/api/reporte/centro_de_contacto/')
        request.user = self.admin
        view = MagicMock(basename=None)
        self.assertTrue(self.permission.has_permission(request, view))

    @patch('api_app.views.permissions.resolve')
    def test_rechaza_sin_permiso_ni_alternativo(self, mock_resolve):
        agente_user = self.crear_user_agente(username='agente_perm')
        self.crear_agente_profile(agente_user)
        mock_resolve.return_value = self._resolver('api_reporte_centro_de_contacto')
        request = self.factory.get('/api/reporte/centro_de_contacto/')
        request.user = agente_user
        view = MagicMock(basename=None)
        self.assertFalse(self.permission.has_permission(request, view))


class CamposDireccionPermisoTest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(CamposDireccionPermisoTest, self).setUp()
        self.agente_user = self.crear_user_agente(username='agente_campos')
        self.crear_agente_profile(self.agente_user)
        metadata = {
            'nombres_de_columnas': ['telefono', 'direccion', 'ciudad'],
            'cols_telefono': [0],
            'cant_col': 3,
            'prim_fila_enc': False,
        }
        self.db = BaseDatosContactoFactory(metadata=json.dumps(metadata))
        self.url = reverse('api_database_metadata_columns_fields', args=[self.db.pk])

    def test_agente_puede_listar_campos_direccion(self):
        # El permiso api_database_metadata_columns_fields incluye Agente.
        self.client.login(username=self.agente_user.username, password=PASSWORD)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), ['direccion', 'ciudad'])

    def test_sin_login_devuelve_401_o_403(self):
        response = self.client.get(self.url)
        self.assertIn(response.status_code, (401, 403))


class AuditSupervisorPermisoTest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(AuditSupervisorPermisoTest, self).setUp()
        self.admin = self.crear_administrador()
        self.agente_user = self.crear_user_agente(username='agente_audit')
        self.crear_agente_profile(self.agente_user)
        self.url = reverse('api_audit_supervisor')

    def test_agente_no_puede_acceder_auditoria(self):
        self.client.login(username=self.agente_user.username, password=PASSWORD)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_administrador_puede_acceder_auditoria(self):
        self.client.login(username=self.admin.username, password=PASSWORD)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)


class ReportesCentroContactoPermisoTest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(ReportesCentroContactoPermisoTest, self).setUp()
        self.admin = self.crear_administrador()
        self.agente_user = self.crear_user_agente(username='agente_reporte')
        self.crear_agente_profile(self.agente_user)
        self.url_kpis = reverse('api_reporte_centro_de_contacto')
        self.url_share = reverse('api_reporte_omnichannel_share')

    @patch('api_app.views.reports_centro_contacto.obtener_kpis_centro_contacto')
    def test_admin_puede_obtener_kpis(self, mock_kpis):
        mock_kpis.return_value = {
            'contact_rate_pct': 0,
            'conversion_rate_pct': 0,
            'rpc_pct': 0,
            'aht': 0,
            'asa': 0,
            'abandon_rate_pct': 0,
            'expire_rate_pct': 0,
            'transfer_rate_pct': 0,
            'bot_containment_pct': 0,
            'bot_hours': 0,
        }
        self.client.login(username=self.admin.username, password=PASSWORD)
        response = self.client.get(self.url_kpis)
        self.assertEqual(response.status_code, 200)
        mock_kpis.assert_called_once()

    def test_agente_no_puede_obtener_kpis(self):
        self.client.login(username=self.agente_user.username, password=PASSWORD)
        response = self.client.get(self.url_kpis)
        self.assertEqual(response.status_code, 403)

    @patch('api_app.views.reports_centro_contacto.get_omnichannel_share_data')
    def test_admin_puede_obtener_omnichannel_share(self, mock_share):
        mock_share.return_value = {
            'total_volume': 0,
            'chart_data': [],
            'shares': [],
        }
        self.client.login(username=self.admin.username, password=PASSWORD)
        response = self.client.get(self.url_share)
        self.assertNotEqual(response.status_code, 403)
        mock_share.assert_called_once()

    def test_agente_no_puede_obtener_omnichannel_share(self):
        self.client.login(username=self.agente_user.username, password=PASSWORD)
        response = self.client.get(self.url_share)
        self.assertEqual(response.status_code, 403)

    @patch('api_app.views.reports_centro_contacto.obtener_kpis_centro_contacto')
    def test_supervisor_kpis_campaign_id_ajeno_403_y_propio_200(self, mock_kpis):
        mock_kpis.return_value = {
            'contact_rate_pct': 0,
            'conversion_rate_pct': 0,
            'rpc_pct': 0,
            'aht': 0,
            'asa': 0,
            'abandon_rate_pct': 0,
            'expire_rate_pct': 0,
            'transfer_rate_pct': 0,
            'bot_containment_pct': 0,
            'bot_hours': 0,
        }
        supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        campana_propia = CampanaFactory.create(estado=Campana.ESTADO_ACTIVA)
        campana_ajena = CampanaFactory.create(estado=Campana.ESTADO_ACTIVA)
        campana_propia.supervisors.add(supervisor.user)

        self.client.login(username=supervisor.user.username, password=PASSWORD)
        res_ajena = self.client.get(
            self.url_kpis, {'campaign_id': campana_ajena.pk})
        self.assertEqual(res_ajena.status_code, 403)
        mock_kpis.assert_not_called()

        res_propia = self.client.get(
            self.url_kpis, {'campaign_id': campana_propia.pk})
        self.assertEqual(res_propia.status_code, 200)
        mock_kpis.assert_called_once()
        self.assertEqual(
            mock_kpis.call_args.kwargs['allowed_campaigns'], [campana_propia.pk])

    @patch('api_app.views.reports_centro_contacto.get_omnichannel_share_data')
    def test_supervisor_omnichannel_share_filtra_campanas_y_rechaza_ajena(
            self, mock_share):
        mock_share.return_value = {
            'total_volume': 0,
            'chart_data': {},
            'shares': {},
        }
        supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        campana_propia = CampanaFactory.create(estado=Campana.ESTADO_ACTIVA)
        campana_ajena = CampanaFactory.create(estado=Campana.ESTADO_ACTIVA)
        campana_propia.supervisors.add(supervisor.user)

        self.client.login(username=supervisor.user.username, password=PASSWORD)
        res_ajena = self.client.get(
            self.url_share, {'campaign_id': campana_ajena.pk})
        self.assertEqual(res_ajena.status_code, 403)
        mock_share.assert_not_called()

        res_global = self.client.get(self.url_share)
        self.assertEqual(res_global.status_code, 200)
        mock_share.assert_called_once()
        self.assertEqual(
            mock_share.call_args.kwargs['allowed_campaigns'], [campana_propia.pk])


class PageConfigurationPermisoTest(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(PageConfigurationPermisoTest, self).setUp()
        self.admin = self.crear_administrador()
        self.agente_user = self.crear_user_agente(username='agente_fb')
        self.crear_agente_profile(self.agente_user)
        self.url = reverse('facebook:page-configuration-list')

    def test_agente_no_puede_listar_page_configuration(self):
        self.client.login(username=self.agente_user.username, password=PASSWORD)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_administrador_puede_listar_page_configuration(self):
        self.client.login(username=self.admin.username, password=PASSWORD)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)


class CoberturaPermisosUrlsTest(OMLBaseTest):
    """Regresión: todas las URLs tienen PermisoOML, alternativo válido o están en lista blanca."""

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(CoberturaPermisosUrlsTest, self).setUp()
        self.admin = self.crear_administrador()
        self.supervisor = self.crear_supervisor_profile(rol=User.SUPERVISOR)
        self.agente_user = self.crear_user_agente(username='agente_cobertura')
        self.crear_agente_profile(self.agente_user)
        self.factory = RequestFactory()
        self.permission = TienePermisoOML()

    def test_verificar_permisos_en_urls_sin_faltantes(self):
        from io import StringIO
        from django.core.management import call_command
        call_command('verificar_permisos_en_urls', stdout=StringIO(), stderr=StringIO())

    def test_instagram_sub_endpoints_respetan_namespace_alternativo(self):
        for view_name in ('instagram:account-campaigns-list', 'instagram:account-schedules-list'):
            url = reverse(view_name)
            request_admin = self.factory.get(url)
            request_admin.user = self.admin
            self.assertTrue(self.permission.has_permission(request_admin, MagicMock(basename=None)))

            request_agente = self.factory.get(url)
            request_agente.user = self.agente_user
            self.assertFalse(
                self.permission.has_permission(request_agente, MagicMock(basename=None))
            )

    def test_agents_kpis_v2_y_webhooks_y_health_check_roles(self):
        # agents_kpis_v2 hereda reportes_agents_activity_v2 (Supervisor OK, Agente 403)
        url_kpis = reverse('agents_kpis_v2')
        req_sup = self.factory.get(url_kpis)
        req_sup.user = self.supervisor.user
        self.assertTrue(self.permission.has_permission(req_sup, MagicMock(basename=None)))

        req_ag = self.factory.get(url_kpis)
        req_ag.user = self.agente_user
        self.assertFalse(self.permission.has_permission(req_ag, MagicMock(basename=None)))

        # health check y webhooks: solo Administrador por defecto
        for url_name in (
            'api_health_check',
            'api_verloop_webhook',
            'api_voicebot_webhook',
            'api_voicebot_agenda_webhook',
        ):
            url = reverse(url_name)
            req_adm = self.factory.get(url)
            req_adm.user = self.admin
            self.assertTrue(
                self.permission.has_permission(req_adm, MagicMock(basename=None)),
                msg=f'Admin debería tener permiso en {url_name}',
            )
            req_sup_wh = self.factory.get(url)
            req_sup_wh.user = self.supervisor.user
            self.assertFalse(
                self.permission.has_permission(req_sup_wh, MagicMock(basename=None)),
                msg=f'Supervisor no debería tener permiso en {url_name}',
            )
            req_ag_wh = self.factory.get(url)
            req_ag_wh.user = self.agente_user
            self.assertFalse(
                self.permission.has_permission(req_ag_wh, MagicMock(basename=None)),
                msg=f'Agente no debería tener permiso en {url_name}',
            )

    def test_agente_dashboard_v2_reutiliza_agente_dashboard(self):
        from ominicontacto_app.middleware.permiso_oml import PermisoOMLMiddleware
        from django.core.exceptions import PermissionDenied

        middleware = PermisoOMLMiddleware(lambda r: None)
        url = reverse('agente_dashboard_v2')

        req_ag = self.factory.get(url)
        req_ag.user = self.agente_user
        middleware.verificar_permiso(req_ag)

        req_adm = self.factory.get(url)
        req_adm.user = self.admin
        with self.assertRaises(PermissionDenied):
            middleware.verificar_permiso(req_adm)
