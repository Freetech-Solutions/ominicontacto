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

"""Vista para generar un objecto campana de tipo dialer"""

from __future__ import unicode_literals
import json
from functools import partial

from django.db import transaction
from django.utils.translation import gettext as _
from django.contrib import messages
from django.urls import reverse
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from ominicontacto_app.forms.base import (CampanaConfiguracionMetaFacebookForm,
                                          CampanaConfiguracionInstagramForm, QueueDialerForm,
                                          PressOneConfigForm,
                                          SincronizaDialerForm, ActuacionVigenteForm,
                                          ReglasIncidenciaFormSet, CampanaDialerForm,
                                          OpcionCalificacionFormSet,
                                          CampaignEmailAccountForm,
                                          ParametrosCrmFormSet, CampanaSupervisorUpdateForm,
                                          QueueMemberFormset, CampanaConfiguracionWhatsappForm)
from ominicontacto_app.models import Campana, Queue

from ominicontacto_app.services.dialer import get_dialer_service, wombat_habilitado
from ominicontacto_app.services.campaign_redis_status import set_campaign_status_redis

from formtools.wizard.views import SessionWizardView

from ominicontacto_app.views_campana_creacion import (
    CampanaWizardMixin,
    mostrar_form_parametros_crm_form,
    mostrar_form_configuracion_whatsapp_form,
    mostrar_form_configuracion_meta_facebook_form,
    mostrar_form_configuracion_instagram_form,
    mostrar_form_configuracion_email_form,
)

import logging as logging_

logger = logging_.getLogger(__name__)


def mostrar_form_press_one(wizard):
    # COLA step key is '1'. No llamar get_cleaned_data_for_step si el paso
    # aún no tiene data: eso instancia QueueDialerForm y rompe get_form_initial
    # (necesita el paso INICIAL ya completado).
    if not wizard.storage.get_step_data('1'):
        return False
    cleaned_data = wizard.get_cleaned_data_for_step('1') or {}
    return cleaned_data.get('tipo_destino_dialer') == Queue.DESTINO_DIALER_PRESS_ONE


class CampanaDialerMixin(CampanaWizardMixin):
    INICIAL = '0'
    COLA = '1'
    PRESS_ONE = 'press-one'
    CONFIGURACION_WHATSAPP = '2'
    CONFIGURACION_META_FACEBOOK = '3'
    CONFIGURACION_INSTAGRAM = 'instagram'
    CONFIGURACION_EMAIL = 'email-channel'
    OPCIONES_CALIFICACION = '4'
    PARAMETROS_CRM = '5'
    ACTUACION_VIGENTE = '6'
    REGLAS_INCIDENCIA = '7'
    ADICION_SUPERVISORES = '8'
    ADICION_AGENTES = '9'
    SINCRONIZAR = '10'

    FORMS = [(INICIAL, CampanaDialerForm),
             (COLA, QueueDialerForm),
             (CONFIGURACION_WHATSAPP, CampanaConfiguracionWhatsappForm),
             (CONFIGURACION_META_FACEBOOK, CampanaConfiguracionMetaFacebookForm),
             (CONFIGURACION_INSTAGRAM, CampanaConfiguracionInstagramForm),
             (CONFIGURACION_EMAIL, CampaignEmailAccountForm),
             (OPCIONES_CALIFICACION, OpcionCalificacionFormSet),
             (PRESS_ONE, PressOneConfigForm),
             (PARAMETROS_CRM, ParametrosCrmFormSet),
             (ACTUACION_VIGENTE, ActuacionVigenteForm),
             (REGLAS_INCIDENCIA, ReglasIncidenciaFormSet),
             (ADICION_SUPERVISORES, CampanaSupervisorUpdateForm),
             (ADICION_AGENTES, QueueMemberFormset),
             (SINCRONIZAR, SincronizaDialerForm)]

    TEMPLATES = {INICIAL: 'campanas/campana_dialer/nueva_edita_campana.html',
                 COLA: 'campanas/campana_dialer/create_update_queue.html',
                 PRESS_ONE: 'campanas/campana_dialer/press_one_config.html',
                 CONFIGURACION_WHATSAPP: "campanas/campana_dialer/configuracion_whatsapp.html",
                 CONFIGURACION_META_FACEBOOK:
                 "campanas/campana_dialer/configuracion_meta_facebook.html",
                 CONFIGURACION_INSTAGRAM:
                 "campanas/campana_dialer/configuracion_instagram.html",
                 CONFIGURACION_EMAIL: "campanas/campana_dialer/configuracion_email.html",
                 OPCIONES_CALIFICACION: 'campanas/campana_dialer/opcion_calificacion.html',
                 PRESS_ONE: 'campanas/campana_dialer/press_one_config.html',
                 PARAMETROS_CRM: 'campanas/campana_dialer/parametros_crm_sitio_externo.html',
                 ACTUACION_VIGENTE: 'campanas/campana_dialer/actuacion_vigente_campana.html',
                 REGLAS_INCIDENCIA: 'campanas/campana_dialer/reglas_incidencia.html',
                 ADICION_SUPERVISORES: "campanas/campana_dialer/adicionar_supervisores.html",
                 ADICION_AGENTES: "campanas/campana_dialer/adicionar_agentes.html",
                 SINCRONIZAR: 'campanas/campana_dialer/sincronizar_lista.html'}

    form_list = FORMS
    condition_dict = {
        PRESS_ONE: mostrar_form_press_one,
        PARAMETROS_CRM: mostrar_form_parametros_crm_form,
        CONFIGURACION_WHATSAPP: mostrar_form_configuracion_whatsapp_form,
        CONFIGURACION_META_FACEBOOK: mostrar_form_configuracion_meta_facebook_form,
        CONFIGURACION_INSTAGRAM: mostrar_form_configuracion_instagram_form,
        CONFIGURACION_EMAIL: mostrar_form_configuracion_email_form,
    }

    def _apply_press_one_queue_flags(self, queue_form):
        tipo = queue_form.cleaned_data.get('tipo_destino_dialer')
        if tipo == Queue.DESTINO_DIALER_PRESS_ONE:
            queue_form.instance.es_press_one = True
            queue_form.instance.destino_dialer = None
        else:
            queue_form.instance.es_press_one = False

    def _save_press_one(self, form_dict, campana):
        from ominicontacto_app.models import PressOneConfig
        from ominicontacto_app.services.asterisk.redis_database import (
            CampanaFamily, PressOneFamily)

        if not campana.queue_campana.es_press_one:
            PressOneConfig.objects.filter(campana=campana).delete()
            try:
                PressOneFamily().sincronizar_campana(campana)
                CampanaFamily().regenerar_family(campana)
            except Exception:
                logger.exception(
                    'Error sincronizando Redis Press-One al desactivar campana %s',
                    campana.id)
            return None
        press_one_form = form_dict.get(self.PRESS_ONE)
        if press_one_form is None:
            return None
        config = press_one_form.save(campana)
        try:
            PressOneFamily().sincronizar_campana(campana)
            CampanaFamily().regenerar_family(campana)
        except Exception:
            logger.exception(
                'Error sincronizando Redis Press-One para campana %s', campana.id)
        return config

    def _calificaciones_nombres_para_press_one(self):
        """Nombres de calificación del paso previo (wizard) o de la campaña en edición."""
        nombres = []
        try:
            data = self.get_cleaned_data_for_step(self.OPCIONES_CALIFICACION) or []
        except Exception:
            data = []
        for item in data:
            if not item or item.get('DELETE'):
                continue
            nombre = (item.get('nombre') or '').strip()
            if nombre and nombre not in nombres:
                nombres.append(nombre)
        if nombres:
            return nombres
        pk = self.kwargs.get('pk_campana') or self.kwargs.get('pk_campana_template')
        if pk:
            from ominicontacto_app.models import OpcionCalificacion
            return list(
                OpcionCalificacion.objects.filter(campana_id=pk)
                .order_by('id')
                .values_list('nombre', flat=True))
        return []

    def _campos_contacto_para_press_one(self):
        """Columnas de la BD de contactos (teléfono + extras) para placeholders TTS."""
        bd = None
        try:
            inicial = self.get_cleaned_data_for_step(self.INICIAL) or {}
            bd = inicial.get('bd_contacto')
        except Exception:
            bd = None
        if bd is None:
            pk = self.kwargs.get('pk_campana') or self.kwargs.get('pk_campana_template')
            if pk:
                from ominicontacto_app.models import Campana
                try:
                    campana = Campana.objects.select_related('bd_contacto').get(pk=pk)
                    bd = campana.bd_contacto
                except Campana.DoesNotExist:
                    bd = None
        if not bd:
            return []
        try:
            return list(bd.get_metadata().nombres_de_columnas or [])
        except Exception:
            return []

    def _add_press_one_template_context(self, context):
        from ominicontacto_app.forms.audio import ArchivoDeAudioForm
        from ominicontacto_app.models import ArchivoDeAudio, PressOneConfig, PressOneOpcion
        from ominicontacto_app.services.tts.generador import (
            ESPEAK_ID, GTTS_ID, PICOTTS_ID)
        audios = list(ArchivoDeAudio.objects.all().values_list('id', 'descripcion'))
        context['audios_choices_json'] = json.dumps(
            [{'id': a[0], 'descripcion': a[1]} for a in audios])
        calificaciones = self._calificaciones_nombres_para_press_one()
        context['calificaciones_choices_json'] = json.dumps(calificaciones)
        context['acciones_press_one'] = [
            c for c in PressOneOpcion.ACCION_CHOICES
            if c[0] != PressOneOpcion.ACCION_SIGUIENTE
        ]
        campos = self._campos_contacto_para_press_one()
        context['campos_contacto_press_one'] = campos
        context['campos_contacto_json'] = json.dumps(campos)
        context['press_one_modo_archivo'] = PressOneConfig.MODO_ARCHIVO
        context['press_one_modo_tts'] = PressOneConfig.MODO_TTS
        tts_form = ArchivoDeAudioForm()
        context['tts_voice_choices'] = tts_form.fields['tts_voice'].choices
        context['tts_services'] = (
            (GTTS_ID, 'gTTS'),
            (ESPEAK_ID, 'ESPeak-NG'),
            (PICOTTS_ID, 'PicoTTS'),
        )
        context['tts_voice_choices_json'] = json.dumps([
            {'value': value, 'label': str(label)}
            for value, label in context['tts_voice_choices']
        ])
        context['tts_services_json'] = json.dumps([
            {'value': value, 'label': label}
            for value, label in context['tts_services']
        ])


class CampanaDialerCreateView(CampanaDialerMixin, SessionWizardView):
    """
    Esta vista crea una campaña de tipo dialer
    """

    def get_form_initial(self, step):
        initial = super(CampanaDialerCreateView, self).get_form_initial(step)
        if step == self.COLA:
            step_initial_cleaned_data = self.get_cleaned_data_for_step(self.INICIAL)
            if step_initial_cleaned_data:
                initial['name'] = step_initial_cleaned_data['nombre']
        return initial

    def _save_campana(self, campana_form, estado):
        campana_form.instance.type = Campana.TYPE_DIALER
        campana_form.instance.reported_by = self.request.user
        campana_form.instance.estado = estado
        campana_form.save()
        return campana_form.instance

    def _save_queue(self, queue_form):
        queue_form.instance.eventmemberstatus = True
        queue_form.instance.eventwhencalled = True
        queue_form.instance.ringinuse = True
        queue_form.instance.setinterfacevar = True
        if queue_form.instance.initial_boost_factor is None:
            queue_form.instance.initial_boost_factor = 1.0
        self._apply_press_one_queue_flags(queue_form)
        queue_form.save()
        return queue_form.instance

    def _sincronizar_campana(self, sincronizar_form, campana, campana_creada=False):
        evitar_duplicados = sincronizar_form.cleaned_data.get('evitar_duplicados')
        evitar_sin_telefono = sincronizar_form.cleaned_data.get('evitar_sin_telefono')
        prefijo_discador = sincronizar_form.cleaned_data.get('prefijo_discador')

        dialer_service = get_dialer_service()
        dialer_service.crear_campana(campana,
                                     evitar_duplicados, evitar_sin_telefono, prefijo_discador)

    def _safe_sincronizar_campana(self, sincronizar_form, campana, campana_creada=False):
        try:
            self._sincronizar_campana(sincronizar_form, campana, campana_creada)
        except Exception as e:
            logger.error(e)
            messages.add_message(
                self.request,
                messages.ERROR,
                _('<strong>¡ATENCIÓN!</strong> Error al sincronizar con el servicio Discador. '
                  'Por favor contacte un administrador.'))

    def _save_forms(self, form_dict, estado):
        campana_form = form_dict[self.INICIAL]
        queue_form = form_dict[self.COLA]
        campana = self._save_campana(campana_form, estado)
        if campana.whatsapp_habilitado:
            self._save_configuracion_whatsapp(
                form_dict.get(self.CONFIGURACION_WHATSAPP), campana)
        if campana.meta_facebook_habilitado:
            self._save_configuracion_meta_facebook(
                form_dict.get(self.CONFIGURACION_META_FACEBOOK), campana)
        if campana.instagram_habilitado:
            self._save_configuracion_instagram(
                form_dict.get(self.CONFIGURACION_INSTAGRAM), campana)
        if campana.email_habilitado:
            configuracion_email_form = form_dict.get(self.CONFIGURACION_EMAIL)
            if configuracion_email_form.is_valid():
                configuracion_email_form.instance.campaign = campana
                configuracion_email_form.instance.save()

        opciones_calificacion_formset = form_dict[self.OPCIONES_CALIFICACION]
        if campana.tiene_interaccion_con_sitio_externo:
            parametros_crm_formset = form_dict[self.PARAMETROS_CRM]
            parametros_crm_formset.instance = campana
            parametros_crm_formset.save()

        actuacion_vigente_form = form_dict[self.ACTUACION_VIGENTE]
        reglas_incidencia_form = form_dict[self.REGLAS_INCIDENCIA]
        queue_form.instance.campana = campana
        self._save_queue(queue_form)
        opciones_calificacion_formset.instance = campana
        opciones_calificacion_formset.save()
        self._save_press_one(form_dict, campana)

        actuacion_vigente_form.instance.campana = campana
        actuacion_vigente_form.save()

        reglas_incidencia_form.instance = campana
        reglas_incidencia_form.save()

        return campana

    def get_form_instance(self, step):
        if step == self.PRESS_ONE:
            pk = self.kwargs.get('pk_campana')
            if not pk:
                return None
            from ominicontacto_app.models import PressOneConfig
            return PressOneConfig.objects.filter(campana_id=pk).first()
        return super(CampanaDialerCreateView, self).get_form_instance(step)

    def get_form(self, step=None, data=None, files=None):
        if step is None:
            step = self.steps.current
        if step == self.PRESS_ONE:
            form_class = self.form_list[step]
            kwargs = {
                'data': data,
                'files': files,
                'prefix': self.get_form_prefix(step, form_class),
                'initial': self.get_form_initial(step),
                'instance': self.get_form_instance(step),
                'calificaciones_choices': self._calificaciones_nombres_para_press_one(),
                'campos_contacto': self._campos_contacto_para_press_one(),
            }
            return form_class(**kwargs)
        return super(CampanaDialerCreateView, self).get_form(step=step, data=data, files=files)

    def get_context_data(self, form, *args, **kwargs):
        context = super(CampanaDialerCreateView, self).get_context_data(form, *args, **kwargs)
        current_step = self.steps.current
        context['create'] = True
        context['press_one_habilitado'] = False
        if current_step != self.INICIAL:
            try:
                cola_data = self.get_cleaned_data_for_step(self.COLA) or {}
                context['press_one_habilitado'] = (
                    cola_data.get('tipo_destino_dialer') == Queue.DESTINO_DIALER_PRESS_ONE)
            except Exception:
                context['press_one_habilitado'] = False
        if current_step == self.INICIAL:
            context['canales_en_uso'] = Campana.objects.obtener_canales_dialer_en_uso()
        elif current_step == self.REGLAS_INCIDENCIA and form.forms == []:
            new_formset = ReglasIncidenciaFormSet()
            new_formset.prefix = form.prefix
            context['wizard']['form'] = new_formset
        elif current_step == self.ADICION_AGENTES:
            try:
                cola_data = self.get_cleaned_data_for_step(self.COLA)
                if cola_data:
                    from configuracion_telefonia_app.models import DestinoEntrante
                    tipo_destino_dialer = cola_data.get('tipo_destino_dialer')
                    context['tipo_destino_dialer'] = tipo_destino_dialer
                    context['is_remote_agent'] = (
                        tipo_destino_dialer and
                        str(tipo_destino_dialer) == str(DestinoEntrante.REMOTE_AGENT))
            except (KeyError, AttributeError):
                context['tipo_destino_dialer'] = None
                context['is_remote_agent'] = False
        elif current_step == self.PRESS_ONE:
            self._add_press_one_template_context(context)
        return context

    def done(self, form_list, form_dict, **kwargs):
        success = False
        campana = None
        sincronizar_form = None
        form_list = list(form_list)
        try:
            with transaction.atomic():
                campana = self._save_forms(form_dict, Campana.ESTADO_INACTIVA)

                # Validar que haya al menos un voicebot si tipo_destino_dialer es REMOTE_AGENT
                queue_form = form_dict[self.COLA]
                from configuracion_telefonia_app.models import DestinoEntrante
                tipo_destino_dialer = queue_form.cleaned_data.get('tipo_destino_dialer')
                if tipo_destino_dialer and str(tipo_destino_dialer) == str(DestinoEntrante.REMOTE_AGENT):  # noqa: E501
                    agentes_formset = form_dict[self.ADICION_AGENTES]
                    voicebots_count = 0
                    for form in agentes_formset.forms:
                        if form.cleaned_data.get('DELETE', False):
                            continue
                        member = form.cleaned_data.get('member')
                        if member and hasattr(member, 'voicebot') and member.voicebot:
                            voicebots_count += 1
                    if voicebots_count == 0:
                        messages.add_message(
                            self.request,
                            messages.ERROR,
                            _('Cuando el destino de llamada Dialer es "Agente Remoto", '
                              'debe asignarse al menos un agente voicebot a la campaña.'))
                        return HttpResponseRedirect(reverse('campana_dialer_list'))

                sincronizar_form = form_dict[self.SINCRONIZAR]
                # Intento crear la campaña en wombat como parte de la transaccion
                if wombat_habilitado():
                    self._sincronizar_campana(sincronizar_form, campana)
                self.save_supervisores(form_dict)
                self.save_agentes(form_dict)
                # sincronizar hash OML:CAMP (incl. VOICEBOT) después de tener los agentes en la cola
                self._insert_queue_asterisk(campana.queue_campana)
                if not wombat_habilitado():
                    set_campaign_status_redis(campana.id, 'created')
                self.alertas_por_sistema_externo(campana)
                success = True

        except Exception as e:
            logger.error(e)
            success = False

        # Creo la campaña en OMniDialer una vez que ya existe en base
        if (not wombat_habilitado() and success and
                sincronizar_form is not None and campana is not None):
            transaction.on_commit(partial(self._safe_sincronizar_campana,
                                          sincronizar_form, campana))

        if success:
            messages.add_message(
                self.request,
                messages.SUCCESS,
                _('Se ha creado la nueva campaña.'))
        else:
            messages.add_message(
                self.request,
                messages.ERROR,
                _('<strong>¡ATENCIÓN!</strong> El servicio Discador no se encuentra disponible. '
                  'No se pudo crear la campaña. Por favor contacte un administrador.'))
        if campana:
            self.alertas_por_sistema_externo(campana)
        return HttpResponseRedirect(reverse('campana_dialer_list'))


class CampanaDialerUpdateView(CampanaDialerMixin, SessionWizardView):
    """
    Esta vista modifica una campaña de tipo dialer
    """
    INICIAL = '0'
    COLA = '1'
    PRESS_ONE = 'press-one'
    CONFIGURACION_WHATSAPP = '2'
    CONFIGURACION_META_FACEBOOK = '3'
    CONFIGURACION_INSTAGRAM = 'instagram'
    CONFIGURACION_EMAIL = 'email-channel'
    OPCIONES_CALIFICACION = '4'
    PARAMETROS_CRM = '5'
    ACTUACION_VIGENTE = '6'

    FORMS = [(INICIAL, CampanaDialerForm),
             (COLA, QueueDialerForm),
             (CONFIGURACION_WHATSAPP, CampanaConfiguracionWhatsappForm),
             (CONFIGURACION_META_FACEBOOK, CampanaConfiguracionMetaFacebookForm),
             (CONFIGURACION_INSTAGRAM, CampanaConfiguracionInstagramForm),
             (CONFIGURACION_EMAIL, CampaignEmailAccountForm),
             (OPCIONES_CALIFICACION, OpcionCalificacionFormSet),
             (PRESS_ONE, PressOneConfigForm),
             (PARAMETROS_CRM, ParametrosCrmFormSet),
             (ACTUACION_VIGENTE, ActuacionVigenteForm), ]

    TEMPLATES = {INICIAL: 'campanas/campana_dialer/nueva_edita_campana.html',
                 COLA: 'campanas/campana_dialer/create_update_queue.html',
                 CONFIGURACION_WHATSAPP: "campanas/campana_dialer/configuracion_whatsapp.html",
                 CONFIGURACION_META_FACEBOOK:
                 "campanas/campana_dialer/configuracion_meta_facebook.html",
                 CONFIGURACION_INSTAGRAM:
                 "campanas/campana_dialer/configuracion_instagram.html",
                 CONFIGURACION_EMAIL: "campanas/campana_dialer/configuracion_email.html",
                 OPCIONES_CALIFICACION: 'campanas/campana_dialer/opcion_calificacion.html',
                 PRESS_ONE: 'campanas/campana_dialer/press_one_config.html',
                 PARAMETROS_CRM: 'campanas/campana_dialer/parametros_crm_sitio_externo.html',
                 ACTUACION_VIGENTE: 'campanas/campana_dialer/actuacion_vigente_campana.html', }

    form_list = FORMS

    def _get_instance_from_campana(self, pk, step):
        if step == self.PRESS_ONE:
            from ominicontacto_app.models import PressOneConfig
            return PressOneConfig.objects.filter(campana_id=pk).first()
        instance = super(CampanaDialerUpdateView, self)._get_instance_from_campana(pk, step)
        if step == self.ACTUACION_VIGENTE:
            campana = get_object_or_404(Campana, pk=pk)
            instance = campana.actuacionvigente
        return instance

    def get_form(self, step=None, data=None, files=None):
        if step is None:
            step = self.steps.current
        if step == self.PRESS_ONE:
            form_class = self.form_list[step]
            kwargs = {
                'data': data,
                'files': files,
                'prefix': self.get_form_prefix(step, form_class),
                'initial': self.get_form_initial(step),
                'instance': self.get_form_instance(step),
                'calificaciones_choices': self._calificaciones_nombres_para_press_one(),
                'campos_contacto': self._campos_contacto_para_press_one(),
            }
            return form_class(**kwargs)
        return super(CampanaDialerUpdateView, self).get_form(step=step, data=data, files=files)

    def get_context_data(self, form, *args, **kwargs):
        context = super(CampanaDialerUpdateView, self).get_context_data(form, *args, **kwargs)
        current_step = self.steps.current
        context['press_one_habilitado'] = False
        if current_step != self.INICIAL:
            try:
                cola_data = self.get_cleaned_data_for_step(self.COLA) or {}
                context['press_one_habilitado'] = (
                    cola_data.get('tipo_destino_dialer') == Queue.DESTINO_DIALER_PRESS_ONE)
            except Exception:
                pk = self.kwargs.get('pk_campana')
                if pk:
                    queue = get_object_or_404(Campana, pk=pk).queue_campana
                    context['press_one_habilitado'] = bool(queue.es_press_one)
        if current_step == self.PRESS_ONE:
            self._add_press_one_template_context(context)
        return context

    def _save_queue(self, queue_form):
        if queue_form.instance.initial_boost_factor is None:
            queue_form.instance.initial_boost_factor = 1.0
        self._apply_press_one_queue_flags(queue_form)
        return queue_form.save()

    def _update_dialer(self, campana):
        dialer_service = get_dialer_service()
        dialer_service.editar_campana(campana)

    def _safe_update_dialer(self, campana):
        try:
            self._update_dialer(campana)
        except Exception as e:
            logger.error(e)
            messages.add_message(
                self.request,
                messages.ERROR,
                _('<strong>¡ATENCIÓN!</strong> Error al sincronizar con el servicio Discador. '
                  'Por favor contacte un administrador.'))

    def done(self, form_list, form_dict, **kwargs):
        success = False
        try:
            with transaction.atomic():
                campana_form = form_dict[self.INICIAL]
                queue_form = form_dict[self.COLA]
                campana = campana_form.save()
                if campana.whatsapp_habilitado:
                    self._save_configuracion_whatsapp(
                        form_dict.get(self.CONFIGURACION_WHATSAPP), campana)
                if campana.meta_facebook_habilitado:
                    self._save_configuracion_meta_facebook(
                        form_dict.get(self.CONFIGURACION_META_FACEBOOK), campana)
                if campana.instagram_habilitado:
                    self._save_configuracion_instagram(
                        form_dict.get(self.CONFIGURACION_INSTAGRAM), campana)
                if campana.email_habilitado:
                    configuracion_email_form = form_dict.get(self.CONFIGURACION_EMAIL)
                    if configuracion_email_form.is_valid():
                        if configuracion_email_form.instance.pk is None:
                            configuracion_email_form.instance.campaign = campana
                        configuracion_email_form.instance.save()

                opciones_calificacion_formset = form_dict[self.OPCIONES_CALIFICACION]

                queue = self._save_queue(queue_form)
                opciones_calificacion_formset.save()
                self._save_press_one(form_dict, campana)

                if campana.tiene_interaccion_con_sitio_externo:
                    parametros_crm_formset = form_dict[self.PARAMETROS_CRM]
                    parametros_crm_formset.save()

                actuacion_vigente_form = form_dict[self.ACTUACION_VIGENTE]
                actuacion_vigente_form.save()

                self._insert_queue_asterisk(queue)
                # Intento editar la campaña en wombat como parte de la transaccion
                if wombat_habilitado():
                    self._update_dialer(campana)

                if campana.email_habilitado:
                    configuracion_email_form = form_dict.get(self.CONFIGURACION_EMAIL)
                    if configuracion_email_form.is_valid():
                        configuracion_email_form.instance.campaign = campana
                        configuracion_email_form.instance.save()

                # Actualizo en OMniDialer una vez que ya se modifico en la base de datos
                if not wombat_habilitado():
                    transaction.on_commit(partial(self._safe_update_dialer, campana))

            success = True

        except Exception as e:
            logger.error(e)
            success = False

        if success:
            messages.add_message(
                self.request,
                messages.SUCCESS,
                _('Se ha modificado la campaña.'))
        else:
            messages.add_message(
                self.request,
                messages.ERROR,
                _('<strong>¡ATENCIÓN!</strong> El servicio Discador no se encuentra disponible. '
                  'No se pudo modificar la campaña. Por favor contacte un administrador.'))

        return HttpResponseRedirect(reverse('campana_dialer_list'))
