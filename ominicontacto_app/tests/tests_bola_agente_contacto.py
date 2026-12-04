# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions
#
# This file is part of OMniLeads

"""Regresión IDOR/BOLA: agente solo actúa sobre campañas/contactos/agendas propias."""

from __future__ import unicode_literals

from unittest.mock import patch

from django.urls import reverse
from django.utils import timezone

from ominicontacto_app.models import AgendaContacto, Campana, OpcionCalificacion, User
from ominicontacto_app.tests.factories import (
    AgendaContactoFactory, CalificacionClienteFactory, CampanaFactory,
    ContactoFactory, OpcionCalificacionFactory, QueueFactory,
    QueueMemberFactory, RespuestaFormularioGestionFactory,
)
from ominicontacto_app.tests.utiles import OMLBaseTest, PASSWORD


class BolaAgenteContactoTests(OMLBaseTest):

    ejecutar_actualizar_permisos = True

    def setUp(self):
        super(BolaAgenteContactoTests, self).setUp()
        self.agente = self.crear_agente_profile()
        self.otro_agente = self.crear_agente_profile()

        self.campana = CampanaFactory.create(
            type=Campana.TYPE_MANUAL, estado=Campana.ESTADO_ACTIVA)
        self.queue = QueueFactory.create(campana=self.campana)
        QueueMemberFactory.create(
            member=self.agente, queue_name=self.queue,
            id_campana=self.campana.get_queue_id_name())
        self.contacto = ContactoFactory.create(bd_contacto=self.campana.bd_contacto)

        self.campana_ajena = CampanaFactory.create(
            type=Campana.TYPE_MANUAL, estado=Campana.ESTADO_ACTIVA)
        QueueFactory.create(campana=self.campana_ajena)
        self.contacto_ajeno = ContactoFactory.create(
            bd_contacto=self.campana_ajena.bd_contacto)

        self.client.login(username=self.agente.user.username, password=PASSWORD)

    def test_nuevo_contacto_campana_ajena_404(self):
        url = reverse('nuevo_contacto_campana', args=[self.campana_ajena.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_telefonos_repetidos_campana_ajena_404(self):
        url = reverse(
            'campana_contactos_telefono_repetido',
            args=[self.campana_ajena.pk, self.contacto_ajeno.telefono, 'false'],
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_contacto_update_pk_ajeno_en_campana_propia_404(self):
        url = reverse(
            'contacto_update',
            args=[self.campana.pk, self.contacto_ajeno.pk],
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_contacto_update_propio_ok(self):
        url = reverse(
            'contacto_update',
            args=[self.campana.pk, self.contacto.pk],
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    @patch(
        'ominicontacto_app.views_agente.ReporteAgenteService'
        '.obtener_url_reporte_csv_descargar',
        return_value='/media/fake.csv',
    )
    def test_exporta_calificaciones_ignora_pk_agente_ajeno(self, mock_url):
        url = reverse(
            'exporta_reporte_calificaciones',
            kwargs={'pk_agente': self.otro_agente.pk},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        mock_url.assert_called_once_with(self.agente)

    def test_agenda_detalle_campana_ajena_404(self):
        agenda_ajena = AgendaContactoFactory(
            agente=self.otro_agente,
            contacto=self.contacto_ajeno,
            campana=self.campana_ajena,
            tipo_agenda=AgendaContacto.TYPE_PERSONAL,
        )
        url = reverse('agenda_contacto_detalle', kwargs={'pk': agenda_ajena.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_agenda_create_campana_ajena_404(self):
        url = reverse(
            'agenda_contacto_create',
            kwargs={
                'pk_campana': self.campana_ajena.pk,
                'pk_contacto': self.contacto_ajeno.pk,
            },
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_agenda_update_ignora_campana_y_contacto_del_post(self):
        agenda_propia = AgendaContactoFactory(
            agente=self.agente,
            contacto=self.contacto,
            campana=self.campana,
            tipo_agenda=AgendaContacto.TYPE_PERSONAL,
        )
        agenda_ajena = AgendaContactoFactory(
            agente=self.otro_agente,
            contacto=self.contacto_ajeno,
            campana=self.campana_ajena,
            tipo_agenda=AgendaContacto.TYPE_PERSONAL,
            observaciones='original-ajena',
        )
        url = reverse('agenda_contacto_update', kwargs={'pk': agenda_propia.pk})
        fecha = timezone.now().date().strftime('%Y-%m-%d')
        response = self.client.post(
            url,
            data={
                'campana': self.campana_ajena.pk,
                'contacto': self.contacto_ajeno.pk,
                'agente': self.otro_agente.pk,
                'fecha': fecha,
                'hora': '10:30:00',
                'telefono': self.contacto.telefono,
                'tipo_agenda': AgendaContacto.TYPE_PERSONAL,
                'observaciones': 'tampered',
            },
        )
        self.assertEqual(response.status_code, 302)
        agenda_ajena.refresh_from_db()
        self.assertEqual(agenda_ajena.agente_id, self.otro_agente.id)
        self.assertEqual(agenda_ajena.observaciones, 'original-ajena')
        agenda_propia.refresh_from_db()
        self.assertEqual(agenda_propia.campana_id, self.campana.id)
        self.assertEqual(agenda_propia.contacto_id, self.contacto.id)
        self.assertEqual(agenda_propia.observaciones, 'tampered')

    def test_agenda_create_ignora_campana_y_contacto_del_post(self):
        url = reverse(
            'agenda_contacto_create',
            kwargs={
                'pk_campana': self.campana.pk,
                'pk_contacto': self.contacto.pk,
            },
        )
        fecha = timezone.now().date().strftime('%Y-%m-%d')
        response = self.client.post(
            url,
            data={
                'campana': self.campana_ajena.pk,
                'contacto': self.contacto_ajeno.pk,
                'agente': self.otro_agente.pk,
                'fecha': fecha,
                'hora': '11:00:00',
                'telefono': self.contacto.telefono,
                'tipo_agenda': AgendaContacto.TYPE_PERSONAL,
                'observaciones': 'tampered-create',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            AgendaContacto.objects.filter(
                campana=self.campana_ajena, contacto=self.contacto_ajeno
            ).exists()
        )
        agenda = AgendaContacto.objects.get(
            campana=self.campana, contacto=self.contacto
        )
        self.assertEqual(agenda.agente_id, self.agente.id)

    def test_agenda_personal_de_otro_agente_en_misma_campana_404(self):
        QueueMemberFactory.create(
            member=self.otro_agente, queue_name=self.queue,
            id_campana=self.campana.get_queue_id_name())
        agenda_companero = AgendaContactoFactory(
            agente=self.otro_agente,
            contacto=self.contacto,
            campana=self.campana,
            tipo_agenda=AgendaContacto.TYPE_PERSONAL,
        )
        url_detalle = reverse(
            'agenda_contacto_detalle', kwargs={'pk': agenda_companero.pk})
        url_update = reverse(
            'agenda_contacto_update', kwargs={'pk': agenda_companero.pk})
        self.assertEqual(self.client.get(url_detalle).status_code, 404)
        self.assertEqual(self.client.get(url_update).status_code, 404)

    def test_agenda_global_de_otro_agente_en_misma_campana_200(self):
        agenda_global = AgendaContactoFactory(
            agente=self.otro_agente,
            contacto=self.contacto,
            campana=self.campana,
            tipo_agenda=AgendaContacto.TYPE_GLOBAL,
        )
        url_detalle = reverse(
            'agenda_contacto_detalle', kwargs={'pk': agenda_global.pk})
        self.assertEqual(self.client.get(url_detalle).status_code, 200)

    def test_respuesta_formulario_detalle_campana_ajena_404(self):
        opcion_ajena = OpcionCalificacionFactory(
            campana=self.campana_ajena, tipo=OpcionCalificacion.GESTION)
        calificacion_ajena = CalificacionClienteFactory(
            opcion_calificacion=opcion_ajena,
            agente=self.otro_agente,
            contacto=self.contacto_ajeno,
        )
        respuesta_ajena = RespuestaFormularioGestionFactory(
            calificacion=calificacion_ajena)
        url = reverse('formulario_detalle', kwargs={'pk': respuesta_ajena.pk})
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_respuesta_formulario_detalle_otro_agente_misma_campana_404(self):
        opcion = OpcionCalificacionFactory(
            campana=self.campana, tipo=OpcionCalificacion.GESTION)
        calificacion_otro = CalificacionClienteFactory(
            opcion_calificacion=opcion,
            agente=self.otro_agente,
            contacto=self.contacto,
        )
        respuesta_otro = RespuestaFormularioGestionFactory(
            calificacion=calificacion_otro)
        url = reverse('formulario_detalle', kwargs={'pk': respuesta_otro.pk})
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_respuesta_formulario_detalle_propia_200(self):
        opcion = OpcionCalificacionFactory(
            campana=self.campana, tipo=OpcionCalificacion.GESTION)
        calificacion_propia = CalificacionClienteFactory(
            opcion_calificacion=opcion,
            agente=self.agente,
            contacto=self.contacto,
        )
        respuesta_propia = RespuestaFormularioGestionFactory(
            calificacion=calificacion_propia)
        url = reverse('formulario_detalle', kwargs={'pk': respuesta_propia.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.contacto.telefono)

    @patch('ominicontacto_app.services.click2call.Click2CallOriginator.call_originate')
    def test_llamar_contacto_campana_ajena_bloqueado(self, mock_originate):
        response = self.client.post(
            reverse('agente_llamar_contacto'),
            data={
                'pk_campana': self.campana_ajena.pk,
                'pk_contacto': self.contacto_ajeno.pk,
                '404_on_error': 'true',
            },
        )
        self.assertEqual(response.status_code, 404)
        mock_originate.assert_not_called()

    @patch('ominicontacto_app.services.click2call.Click2CallOriginator.call_originate')
    def test_llamar_contacto_de_otra_bd_bloqueado(self, mock_originate):
        response = self.client.post(
            reverse('agente_llamar_contacto'),
            data={
                'pk_campana': self.campana.pk,
                'pk_contacto': self.contacto_ajeno.pk,
                '404_on_error': 'true',
            },
        )
        self.assertEqual(response.status_code, 404)
        mock_originate.assert_not_called()

    @patch('ominicontacto_app.services.click2call.Click2CallOriginator.call_originate')
    def test_llamar_contacto_propio_en_campana_asignada_ok(self, mock_originate):
        response = self.client.post(
            reverse('agente_llamar_contacto'),
            data={
                'pk_campana': self.campana.pk,
                'pk_contacto': self.contacto.pk,
                '404_on_error': 'true',
            },
        )
        self.assertEqual(response.status_code, 302)
        mock_originate.assert_called_once()

    @patch('ominicontacto_app.services.click2call.Click2CallOriginator.call_originate')
    def test_llamar_contacto_manual_menos_uno_con_telefono_ok(self, mock_originate):
        response = self.client.post(
            reverse('agente_llamar_contacto'),
            data={
                'pk_campana': self.campana.pk,
                'pk_contacto': '-1',
                'telefono': '1144556677',
                '404_on_error': 'true',
            },
        )
        self.assertEqual(response.status_code, 302)
        mock_originate.assert_called_once()

    @patch('ominicontacto_app.services.click2call.Click2CallOriginator.call_originate')
    def test_llamar_contacto_telefono_invalido_bloqueado(self, mock_originate):
        response = self.client.post(
            reverse('agente_llamar_contacto'),
            data={
                'pk_campana': self.campana.pk,
                'pk_contacto': '-1',
                'telefono': '1144556677@evil',
                '404_on_error': 'true',
            },
        )
        self.assertEqual(response.status_code, 404)
        mock_originate.assert_not_called()

    @patch('ominicontacto_app.services.click2call.Click2CallOriginator.call_external')
    def test_llamar_fuera_campana_external_sin_permiso_403(self, mock_call_external):
        self.agente.grupo.call_off_camp = False
        self.agente.grupo.save()
        response = self.client.post(
            reverse('agente_llamar_sin_campana'),
            data={'tipo_destino': 'EXTERNAL', 'destino': '1144556677'},
        )
        self.assertEqual(response.status_code, 403)
        mock_call_external.assert_not_called()

    @patch('ominicontacto_app.services.click2call.Click2CallOriginator.call_agent')
    def test_llamar_fuera_campana_agent_sin_permiso_403(self, mock_call_agent):
        self.agente.grupo.call_another_agent = False
        self.agente.grupo.save()
        response = self.client.post(
            reverse('agente_llamar_sin_campana'),
            data={'tipo_destino': 'AGENT', 'destino': str(self.otro_agente.pk)},
        )
        self.assertEqual(response.status_code, 403)
        mock_call_agent.assert_not_called()

    @patch('ominicontacto_app.services.click2call.Click2CallOriginator.call_external')
    def test_llamar_fuera_campana_external_destino_invalido_bloqueado(self, mock_call_external):
        self.agente.grupo.call_off_camp = True
        self.agente.grupo.save()
        response = self.client.post(
            reverse('agente_llamar_sin_campana'),
            data={'tipo_destino': 'EXTERNAL', 'destino': '1144556677@evil'},
        )
        self.assertEqual(response.status_code, 302)
        mock_call_external.assert_not_called()

    @patch('ominicontacto_app.services.click2call.Click2CallOriginator.call_external')
    def test_llamar_fuera_campana_external_con_permiso_ok(self, mock_call_external):
        self.agente.grupo.call_off_camp = True
        self.agente.grupo.save()
        mock_call_external.return_value = None
        response = self.client.post(
            reverse('agente_llamar_sin_campana'),
            data={'tipo_destino': 'EXTERNAL', 'destino': '1144556677'},
        )
        self.assertEqual(response.status_code, 302)
        mock_call_external.assert_called_once_with(self.agente, '1144556677')

    def test_api_agenda_create_no_puede_robar_agenda_personal_de_otro_agente(self):
        QueueMemberFactory.create(
            member=self.otro_agente, queue_name=self.queue,
            id_campana=self.campana.get_queue_id_name())
        agenda_companero = AgendaContactoFactory(
            agente=self.otro_agente,
            contacto=self.contacto,
            campana=self.campana,
            tipo_agenda=AgendaContacto.TYPE_PERSONAL,
            observaciones='agenda privada del companero',
        )
        fecha = timezone.now().date().strftime('%Y-%m-%d')
        response = self.client.post(
            reverse('api_agenda_contacto_create'),
            data={
                'campaign_id': self.campana.pk,
                'contact_id': self.contacto.pk,
                'date': fecha,
                'time': '12:30:00',
                'phone': self.contacto.telefono,
                'schedule_type': AgendaContacto.TYPE_PERSONAL,
                'observations': 'intento robo',
            },
        )
        self.assertEqual(response.status_code, 403)
        agenda_companero.refresh_from_db()
        self.assertEqual(agenda_companero.agente_id, self.otro_agente.id)
        self.assertEqual(agenda_companero.observaciones, 'agenda privada del companero')

    def test_api_agenda_create_actualiza_personal_propia_y_global_de_misma_campana(self):
        # 1. Personal propia: puede actualizar
        agenda_propia = AgendaContactoFactory(
            agente=self.agente,
            contacto=self.contacto,
            campana=self.campana,
            tipo_agenda=AgendaContacto.TYPE_PERSONAL,
            observaciones='original',
        )
        fecha = timezone.now().date().strftime('%Y-%m-%d')
        res_propia = self.client.post(
            reverse('api_agenda_contacto_create'),
            data={
                'campaign_id': self.campana.pk,
                'contact_id': self.contacto.pk,
                'date': fecha,
                'time': '14:00:00',
                'phone': self.contacto.telefono,
                'schedule_type': AgendaContacto.TYPE_PERSONAL,
                'observations': 'actualizada por dueno',
            },
        )
        self.assertEqual(res_propia.status_code, 200)
        agenda_propia.refresh_from_db()
        self.assertEqual(agenda_propia.agente_id, self.agente.id)
        self.assertEqual(agenda_propia.observaciones, 'actualizada por dueno')

        # 2. Global de otro agente en misma campaña Dialer: puede actualizar
        campana_dialer = CampanaFactory.create(
            estado=Campana.ESTADO_ACTIVA,
            type=Campana.TYPE_DIALER,
            bd_contacto=self.campana.bd_contacto,
        )
        queue_dialer = QueueFactory.create(campana=campana_dialer)
        QueueMemberFactory.create(
            member=self.agente, queue_name=queue_dialer,
            id_campana=campana_dialer.get_queue_id_name())
        QueueMemberFactory.create(
            member=self.otro_agente, queue_name=queue_dialer,
            id_campana=campana_dialer.get_queue_id_name())
        agenda_global = AgendaContactoFactory(
            agente=self.otro_agente,
            contacto=self.contacto,
            campana=campana_dialer,
            tipo_agenda=AgendaContacto.TYPE_GLOBAL,
            observaciones='global original',
        )
        res_global = self.client.post(
            reverse('api_agenda_contacto_create'),
            data={
                'campaign_id': campana_dialer.pk,
                'contact_id': self.contacto.pk,
                'date': fecha,
                'time': '15:00:00',
                'phone': self.contacto.telefono,
                'schedule_type': AgendaContacto.TYPE_GLOBAL,
                'observations': 'global actualizada',
            },
        )
        self.assertEqual(res_global.status_code, 200)
        agenda_global.refresh_from_db()
        self.assertEqual(agenda_global.observaciones, 'global actualizada')

    def test_agenda_create_view_no_filtra_pk_de_agenda_personal_ajena(self):
        QueueMemberFactory.create(
            member=self.otro_agente, queue_name=self.queue,
            id_campana=self.campana.get_queue_id_name())
        AgendaContactoFactory(
            agente=self.otro_agente,
            contacto=self.contacto,
            campana=self.campana,
            tipo_agenda=AgendaContacto.TYPE_PERSONAL,
        )
        url = reverse(
            'agenda_contacto_create',
            kwargs={
                'pk_campana': self.campana.pk,
                'pk_contacto': self.contacto.pk,
            },
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_respuesta_formulario_venta_otro_agente_misma_campana_404(self):
        opcion = OpcionCalificacionFactory(
            campana=self.campana, tipo=OpcionCalificacion.GESTION)
        calificacion_otro = CalificacionClienteFactory(
            opcion_calificacion=opcion,
            agente=self.otro_agente,
            contacto=self.contacto,
        )
        respuesta_otro = RespuestaFormularioGestionFactory(
            calificacion=calificacion_otro,
            metadata='{"nota": "original"}',
        )
        url = reverse('formulario_venta', kwargs={'pk_calificacion': calificacion_otro.pk})
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.post(url, data={'nota': 'tampered'}).status_code,
            404,
        )
        respuesta_otro.refresh_from_db()
        self.assertEqual(respuesta_otro.metadata, '{"nota": "original"}')

    def test_respuesta_formulario_venta_inexistente_404(self):
        url = reverse('formulario_venta', kwargs={'pk_calificacion': 99999999})
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_respuesta_formulario_venta_propia_200(self):
        opcion = OpcionCalificacionFactory(
            campana=self.campana, tipo=OpcionCalificacion.GESTION)
        calificacion_propia = CalificacionClienteFactory(
            opcion_calificacion=opcion,
            agente=self.agente,
            contacto=self.contacto,
        )
        url = reverse('formulario_venta', kwargs={'pk_calificacion': calificacion_propia.pk})
        self.assertEqual(self.client.get(url).status_code, 200)
