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

from __future__ import unicode_literals

import json
import logging
import re
import time

from django.utils.translation import gettext as _
from django.contrib.auth import logout
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import View
from django.utils import timezone
from django.apps import apps
from django.conf import settings

from rest_framework import viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import PermissionDenied
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.status import HTTP_400_BAD_REQUEST, HTTP_403_FORBIDDEN

from api_app.authentication import ExpiringTokenAuthentication
from api_app.forms import Click2CallOMLParametersForm, Click2CallExternalSiteParametersForm
from api_app.serializers.base import (
    OpcionCalificacionSerializer, CalificacionClienteSerializer,
    CalificacionClienteNuevoContactoSerializer)
from api_app.serializers.agents import AgentesParaTransferenciaSerializer
from api_app.views.permissions import TienePermisoOML
from api_app.views.transfer import (
    _get_redis_client,
    _get_session_agente_or_response,
    _resolve_channel,
    _resolve_owned_call_id,
)

from ominicontacto_app.models import (
    Campana, SistemaExterno, CalificacionCliente, Contacto, AuditoriaCalificacion, AgenteProfile)
from reportes_app.models import LlamadaLog
from reportes_app.agent_activity_dual_write import write_hold_activity_event_v2
from reportes_app.models import AgentActivityEventV2
from ominicontacto_app.services.asterisk.agent_activity import AgentActivityAmiManager
from ominicontacto_app.services.agent.presence import AgentPresenceManager
from ominicontacto_app.services.click2call import (
    Click2CallOriginator, validar_telefono_click2call,
)

from ominicontacto_app.services.kamailio_service import KamailioService
from api_app.services.calificacion_llamada import CalificacionLLamada
from ominicontacto_app.services.asterisk.supervisor_activity import (
    SupervisorActivityAmiManager)

from notification_app.notification import AgentNotifier
from ominicontacto_app.services.redis.connection import create_redis_connection

if apps.is_installed("enterprise_app"):
    from enterprise_app.services import conference_mute


class ObtenerCredencialesSIPAgenteView(APIView):
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['get', ]

    def get(self, request):
        usuario_agente = request.user
        agente_profile = usuario_agente.get_agente_profile()
        kamailio_service = KamailioService()
        sip_user = kamailio_service.generar_sip_user(agente_profile.sip_extension)
        sip_password = kamailio_service.generar_sip_password(sip_user)

        if sip_password is None:
            return Response(data={
                'status': 'ERROR',
                'message': _('Error al generar sip password'),
            })
        return Response(data={
            'status': 'OK',
            'sip_user': sip_user,
            'sip_password': sip_password,
        })


class OpcionesCalificacionViewSet(viewsets.ModelViewSet):
    """Servicio que devuelve las opciones de calificación de una campaña
    """
    serializer_class = OpcionCalificacionSerializer
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    http_method_names = ['get']

    def _validar_parametros(self, pk_campana, pk_sistema_externo):
        # Validamos que los ids de campaña y sistema externo tengan consistencia
        # esto es, si se pasa el parámetro 'pk_sistema_externo' entonces el
        # parámetro 'pk_campana' podría ser cualquier cadena pero 'pk_sistema_externo'
        # debe ser entero. En caso de que no se pase parámetro de sistema externo
        # entonces 'pk_campana' debe ser un entero que corresponde a un id de campaña
        # de OML
        if pk_sistema_externo is not None:
            try:
                int(pk_sistema_externo)
            except ValueError:
                raise Http404
        else:
            try:
                int(pk_campana)
            except ValueError:
                raise Http404

    def get_queryset(self):
        pk_campana = self.kwargs.get('campaign')
        pk_sistema_externo = self.kwargs.get('externalSystem')
        self._validar_parametros(pk_campana, pk_sistema_externo)
        if pk_sistema_externo:
            sistema_externo = get_object_or_404(SistemaExterno, pk=pk_sistema_externo)
            campana = sistema_externo.campanas.filter(id_externo=pk_campana).first()
        else:
            campana = get_object_or_404(Campana, pk=pk_campana)
        if campana is not None:
            agente = self.request.user.get_agente_profile()
            if agente is None or not agente.esta_asignado_a_campana(campana):
                raise PermissionDenied('Agent is not assigned to this campaign')
            queryset = campana.opciones_calificacion.all()
            return queryset
        else:
            raise Http404


class ApiCalificacionClienteView(viewsets.ModelViewSet):
    """Vista que permite gestionar calificaciones """

    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    serializer_class = CalificacionClienteSerializer
    http_method_names = ['get', 'post', 'put']

    def get_queryset(self):
        agente = self.request.user.agenteprofile
        calificaciones_agente = CalificacionCliente.objects.filter(agente=agente)
        return calificaciones_agente

    def perform_create(self, serializer):
        """Actualizar resumen después de crear calificación"""
        calificacion = serializer.save()
        _post_calificacion_api_hooks(calificacion)

    def perform_update(self, serializer):
        """Actualizar resumen después de actualizar calificación"""
        calificacion = serializer.save()
        try:
            from reportes_app.services.llamada_resumen import LlamadaResumenService
            LlamadaResumenService().actualizar_desde_calificacion(calificacion)
        except Exception:
            # No fallar la calificación si falla la actualización del resumen
            pass


def _post_calificacion_api_hooks(calificacion):
    """Resumen + CallContactCache (handoff voicebot con id_contacto=-1)."""
    try:
        from reportes_app.services.llamada_resumen import LlamadaResumenService
        LlamadaResumenService().actualizar_desde_calificacion(calificacion)
    except Exception:
        pass
    try:
        from ominicontacto_app.services.redis.call_contact_cache import CallContactCache
        callid = getattr(calificacion, 'callid', None)
        contacto = getattr(calificacion, 'contacto', None)
        if callid and contacto is not None:
            CallContactCache.link_call_to_contact(callid, contacto.id)
    except Exception:
        pass


class ApiCalificacionClienteCreateView(viewsets.ModelViewSet):
    """Vista que permite crear una calificación"""
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    serializer_class = CalificacionClienteNuevoContactoSerializer
    http_method_names = ['post']

    def perform_create(self, serializer):
        """Guardar calificación, resumen y vínculo callid→contacto."""
        calificacion = serializer.save()
        _post_calificacion_api_hooks(calificacion)


class API_ObtenerContactosCampanaView(APIView):

    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )

    def _get_qualified_contacts(self, campana):
        return list(
            campana.obtener_calificaciones().values_list(
                'contacto__pk', flat=True))

    def _procesar_api(self, request, campana):
        search = request.GET['search[value]']
        contactos_calificados_ids = self._get_qualified_contacts(campana)
        if search != '':
            contactos = Contacto.objects.contactos_by_filtro_bd_contacto(
                campana.bd_contacto, filtro=search)
            contactos = contactos.exclude(pk__in=contactos_calificados_ids)
        else:
            contactos = campana.bd_contacto.contactos.exclude(
                pk__in=contactos_calificados_ids)

        return contactos

    def _procesar_contactos_salida(
        self, request, campana, contactos_filtrados
    ):
        total_contactos = campana.bd_contacto.contactos.count()
        total_contactos_filtrados = contactos_filtrados.count()
        start = int(request.GET['start'])
        length = int(request.GET['length'])
        draw = int(request.GET['draw'])
        data = []
        bd_metadata = campana.bd_contacto.get_metadata()
        pos_primer_telefono = bd_metadata.columnas_con_telefono[0]
        nombre_de_columna_telefono = bd_metadata.nombres_de_columnas[pos_primer_telefono]
        for contact in contactos_filtrados:
            contact_data = []
            contact_data.append(contact.pk)
            contact_data.append(contact.telefono)
            for (k, v) in contact.obtener_datos().items():
                if k != nombre_de_columna_telefono:
                    if v:
                        contact_data.append(v)
                    else:
                        contact_data.append('---')
            contact_data.append('')
            data.append(contact_data)
        result_dict = {
            'draw': draw,
            'recordsTotal': total_contactos,
            'recordsFiltered': total_contactos_filtrados,
            'data': data[start:(start + length)],
        }
        return result_dict

    def _get_campana_del_agente(self, request, pk_campana):
        """ Devuelve la campaña sólo si el agente autenticado es miembro de ella.
            Si no lo es (o no existe) se responde 404 para no revelar su existencia.
        """
        agente = request.user.get_agente_profile()
        if agente is None:
            raise Http404
        campanas_del_agente = Campana.objects.filter(
            queue_campana__queuemember__member=agente).distinct()
        return get_object_or_404(campanas_del_agente, pk=pk_campana)

    def get(self, request, *args, **kwargs):
        pk_campana = kwargs.get('pk_campana')
        campana = self._get_campana_del_agente(request, pk_campana)
        contactos = self._procesar_api(request, campana)
        result_dict = self._procesar_contactos_salida(
            request, campana, contactos)
        return Response(result_dict)


class Click2CallView(APIView):
    """
        Vista para ejecutar un click2call desde un sistema externo
        Params:
        - idExternalSystem (opcional)
        - idCampaign, idContact, phone
        El agente se obtiene del usuario autenticado
    """
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )

    def post(self, request):
        agente = request.user.get_agente_profile()
        if agente is None:
            return Response(data={
                'status': 'ERROR',
                'message': _('Usted no tiene permiso para realizar esta acción'),
            }, status=HTTP_403_FORBIDDEN)

        self.sistema_externo = None
        if 'idExternalSystem' in request.data:
            try:
                id_external_system = request.data['idExternalSystem']
                self.sistema_externo = SistemaExterno.objects.get(id=id_external_system)
            except SistemaExterno.DoesNotExist:
                return Response(data={
                    'status': 'ERROR',
                    'message': _('Hubo errores en los datos recibidos'),
                    'errors': {'idExternalSystem': [_('Sistema externo inexistente.')]}
                })
            form = Click2CallExternalSiteParametersForm(agente=agente,
                                                        sistema_externo=self.sistema_externo,
                                                        data=request.data)
        else:
            form = Click2CallOMLParametersForm(agente=agente, data=request.data)

        if form.is_valid():
            campana = form.get_campana()
            contacto_id = form.get_contacto_id()
            telefono = form.cleaned_data.get('phone')
            click2call_type = 'contactos'       # TODO: Consultar con Fabian

            originator = Click2CallOriginator()
            error = originator.call_originate(
                agente, campana.id, str(campana.type), contacto_id, telefono, click2call_type)
            if error is None:
                return Response(data={
                    'status': 'OK',
                })
            else:
                return Response(data={
                    'status': 'ERROR',
                    'message': _('Error al ejecutar la llamada'),
                    'errors': [error]
                })
            return Response(data={
                'status': 'OK',
            })
        else:
            return Response(data={
                'status': 'ERROR',
                'message': _('Hubo errores en los datos recibidos'),
                'errors': form.errors
            })


class Click2CallOutsideCampaign(APIView):
    """
        Ejecutar un click2call fuera de campaña
        Params:
        - destination_type [AGENT o EXTERNAL]
        - destination, idAgent, idContact, phone
    """
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )

    def post(self, request):
        agente = self.request.user.get_agente_profile()
        if not agente:
            return Response(data={
                'status': 'ERROR',
                'message': _('Usted no tiene permiso para realizar esta acción'),
            }, status=HTTP_403_FORBIDDEN)

        tipo_destino = request.data.get('destination_type')
        destino = request.data.get('destination', '')

        originator = Click2CallOriginator()
        if tipo_destino == Click2CallOriginator.AGENT:
            if not agente.grupo.call_another_agent:
                return Response(data={
                    'status': 'ERROR',
                    'message': _('Usted no tiene permiso para realizar esta acción'),
                }, status=HTTP_403_FORBIDDEN)
            try:
                agente_destino = AgenteProfile.objects.get(id=int(destino))
            except (AgenteProfile.DoesNotExist, ValueError, TypeError):
                return Response(data={
                    'status': 'ERROR',
                    'message': _('Valor de destination inválido'),
                }, status=HTTP_400_BAD_REQUEST)
            error = originator.call_agent(agente, agente_destino)
        elif tipo_destino == Click2CallOriginator.EXTERNAL:
            if not agente.grupo.call_off_camp:
                return Response(data={
                    'status': 'ERROR',
                    'message': _('Usted no tiene permiso para realizar esta acción'),
                }, status=HTTP_403_FORBIDDEN)
            destino, phone_error = validar_telefono_click2call(destino)
            if phone_error:
                return Response(data={
                    'status': 'ERROR',
                    'message': phone_error,
                }, status=HTTP_400_BAD_REQUEST)
            error = originator.call_external(agente, destino)
        else:
            return Response(data={
                'status': 'ERROR',
                'message': _('Valor de destination_type inválido'),
            }, status=HTTP_400_BAD_REQUEST)

        if isinstance(error, str) and error:
            return Response(data={
                'status': 'ERROR',
                'message': error,
            }, status=HTTP_400_BAD_REQUEST)

        return Response(data={
            'status': 'OK',
            'message': _('Llamada fuera de campaña iniciada'),
        })


logger = logging.getLogger(__name__)
HEARTBEAT_ID_PATTERN = re.compile(r'^[A-Za-z0-9._:-]{1,128}$')


class HangUpCallView(APIView):
    """
    Vista para ejecutar hangup de la llamada actual del agente.

    Si el agente tiene una llamada gestionada por el ACD (CALLID en OML:AGENT)
    y Redis está disponible, publica un comando HANGUP por Redis Pub/Sub para
    que CommandDispatcher ejecute _handle_hangup (colgar canales, destruir
    bridge, unregister). Si no hay CALLID o Redis no está disponible, devuelve
    ERROR (sin fallback a AMI).
    """
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )

    def post(self, request):
        agente_profile = self.request.user.get_agente_profile()
        r_client = _get_redis_client()
        if r_client:
            agent_key = "OML:AGENT:{}".format(agente_profile.id)
            call_id = r_client.hget(agent_key, "CALLID")
            if call_id and str(call_id).strip():
                channel = _resolve_channel(r_client, agent_id=agente_profile.id)
                payload = {
                    "action": "HANGUP",
                    "call_id": str(call_id).strip(),
                }
                r_client.publish(channel, json.dumps(payload))
                logger.info(
                    "HangUpCallView: comando HANGUP publicado para call_id=%s (agente=%s), canal=%s",  # noqa: E501
                    call_id, agente_profile.id, channel,
                )
                return Response(data={"status": "OK"})
        # Sin CALLID o Redis no disponible: no hay fallback a AMI
        return Response(data={"status": "ERROR"})


class AgentPresenceHeartbeatView(APIView):
    """
    Heartbeat de presencia de la consola del agente.
    Actualiza una key con TTL para detectar timeout de browser.
    """
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    def _validate_id(self, value, field_name):
        value = str(value or '').strip()
        if not HEARTBEAT_ID_PATTERN.match(value):
            raise ValueError(_('Valor inválido para %(field)s') % {'field': field_name})
        return value

    def post(self, request):
        agente_profile = self.request.user.get_agente_profile()
        if agente_profile is None:
            return Response(
                data={'status': 'ERROR', 'message': _('Usuario sin perfil de agente')},
                status=HTTP_403_FORBIDDEN
            )

        data = request.data if request.data else request.POST
        try:
            browser_id = self._validate_id(data.get('browser_id'), 'browser_id')
            tab_id = self._validate_id(data.get('tab_id'), 'tab_id')
        except ValueError as e:
            return Response(data={'status': 'ERROR', 'message': str(e)}, status=HTTP_400_BAD_REQUEST)  # noqa: E501

        ui_state = str(data.get('ui_state') or '')[:64]
        sent_at_ms = data.get('sent_at_ms')
        try:
            sent_at_ms = int(sent_at_ms) if sent_at_ms is not None and sent_at_ms != '' else None
        except (TypeError, ValueError):
            sent_at_ms = None

        interval_sec = int(getattr(settings, 'PRESENCE_HEARTBEAT_INTERVAL_SEC', 15))
        timeout_sec = int(getattr(settings, 'PRESENCE_HEARTBEAT_TIMEOUT_SEC', 60))
        server_ts_ms = int(time.time() * 1000)
        hb_key = AgentPresenceManager.get_heartbeat_key(agente_profile.id, browser_id)

        mapping = {
            'agent_id': str(agente_profile.id),
            'browser_id': browser_id,
            'tab_id': tab_id,
            'ui_state': ui_state,
            'sent_at_ms': str(sent_at_ms) if sent_at_ms is not None else '',
            'server_ts_ms': str(server_ts_ms),
        }

        try:
            redis_conn = create_redis_connection()
            redis_conn.hset(hb_key, mapping=mapping)
            redis_conn.expire(hb_key, timeout_sec)
        except Exception as e:
            logger.warning(
                "presence_heartbeat: error writing redis for agent_id=%s: %s",
                agente_profile.id, e
            )
            return Response(
                data={'status': 'ERROR', 'message': _('Error al actualizar heartbeat')},
                status=503
            )

        return Response(data={
            'status': 'OK',
            'server_ts_ms': server_ts_ms,
            'next_heartbeat_sec': interval_sec,
        })


class AgentLoginAsterisk(APIView):
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    """
        Vista para ejecutar el login de agente Redis
    """

    def post(self, request):
        agente_profile = self.request.user.get_agente_profile()
        agent_login_manager = AgentActivityAmiManager()
        error = agent_login_manager.login_agent(agente_profile, manage_connection=True)
        if error:
            return Response(data={
                'status': 'ERROR',
            })
        else:
            return Response(data={
                'status': 'OK',
            })


class AgentReadyAsterisk(APIView):
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    """
        Vista para establecer el estado del agente en READY sin ejecutar
        acciones de login/logout en Asterisk.
    """

    def post(self, request, *args, **kwargs):
        agente_profile = self.request.user.get_agente_profile()
        agent_activity_manager = AgentActivityAmiManager()
        error = agent_activity_manager.set_agent_as_ready(agente_profile)
        if error:
            return Response(data={
                'status': 'ERROR',
            })
        else:
            return Response(data={
                'status': 'OK',
            })


class AgentLogoutAsterisk(APIView):
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']
    """
        Vista para ejecutar el logout de agente a asterisk, realizando las acciones
        que solia hacer la extension 066LOGOUT
    """

    def post(self, request, *args, **kwargs):
        agente_profile = self.request.user.get_agente_profile()
        agent_login_manager = AgentActivityAmiManager()
        queue_remove_error, insert_redis_error = agent_login_manager.logout_agent(
            agente_profile, manage_connection=True)
        if insert_redis_error or queue_remove_error:
            return Response(data={
                'status': 'ERROR',
            })
        else:
            return Response(data={
                'status': 'OK',
            })


class AgentRingingAsterisk(APIView):
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    def post(self, request, *args, **kwargs):
        agente_profile = self.request.user.get_agente_profile()
        agent_login_manager = AgentActivityAmiManager()
        ringing = request.POST.get('ringing') == 'true'
        insert_redis_error = agent_login_manager.set_agent_ringing(
            agente_profile, ringing)
        if insert_redis_error:
            return Response(data={
                'status': 'ERROR',
            })
        else:
            return Response(data={
                'status': 'OK',
            })


class AgentRejectCallAsterisk(APIView):
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    def post(self, request, *args, **kwargs):
        try:
            agente_profile = self.request.user.get_agente_profile()
            reject_call = LlamadaLog.objects.filter(agente_id=agente_profile.id,
                                                    event__in=LlamadaLog.EVENTOS_REJECT).last()
            reject_call.agente_extra_id = agente_profile.id
            reject_call.save()
            return Response(data={
                'status': 'OK',
            })
        except Exception as e:
            print(e)
            return Response(data={
                'status': 'ERROR',
            })


class AgentLogoutView(View):
    """
        Vista para ejecutar el logout del agente a OML
    """

    def dispatch(self, request, *args, **kwargs):
        agente_profile = self.request.user.get_agente_profile()
        agent_login_manager = AgentActivityAmiManager()
        agent_login_manager.logout_agent(agente_profile, manage_connection=True)
        # TODO: Todo el logout deberia manejarse desde AgentPresenceManager.logout
        presence_manager = AgentPresenceManager()
        presence_manager.logout(agente_profile)
        logout(request)
        return redirect('login')


class AgentPauseAsterisk(APIView):
    """
        Vista para ejecutar la pausa de agente a asterisk, realizando las acciones
        que solia hacer la extension 0077X
    """
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    def post(self, request):
        agent_login_manager = AgentActivityAmiManager()
        pause_id = request.data.get('pause_id')
        agente_profile = self.request.user.get_agente_profile()
        queue_pause_error, insert_redis_error = agent_login_manager.pause_agent(
            agente_profile, pause_id, manage_connection=True)

        if queue_pause_error or insert_redis_error:
            return Response(data={
                'status': 'ERROR',
            })
        else:
            # TODO: Todo el proceso de pausa deberia manejarse desde AgentPresenceManager.pause
            presence_manager = AgentPresenceManager()
            presence_manager.pause(agente_profile, pause_id)
            return Response(data={
                'status': 'OK',
            })


class AgentUnpauseAsterisk(APIView):
    """
        Vista para ejecutar la despausa de agente a asterisk, realizando las acciones
        que solia hacer la extension 0077UNPAUSE
    """
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    def post(self, request):
        agent_login_manager = AgentActivityAmiManager()
        pause_id = request.data.get('pause_id')
        agente_profile = self.request.user.get_agente_profile()
        queue_pause_error, insert_redis_error = agent_login_manager.unpause_agent(
            agente_profile, pause_id, manage_connection=True)
        if queue_pause_error or insert_redis_error:
            return Response(data={
                'status': 'ERROR',
            })
        else:
            # TODO: Todo el proceso de pausa deberia manejarse desde AgentPresenceManager.pause
            presence_manager = AgentPresenceManager()
            presence_manager.unpause(agente_profile, pause_id)
            return Response(data={
                'status': 'OK',
            })


class AgentDisabledAsterisk(APIView):
    """
        Vista para poner al agente como deshabilitado
    """
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    def post(self, request):
        agent_login_manager = AgentActivityAmiManager()
        agente_profile = self.request.user.get_agente_profile()
        agent_login_manager.set_agent_as_disabled(agente_profile)
        return Response(data={'status': 'OK'})


class NotifyEndTransferredCall(APIView):

    permission_classes = (TienePermisoOML, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    def post(self, request):
        agent_id = request.data.get('agent_id')
        agente = AgenteProfile.objects.get(id=agent_id)
        AgentNotifier().notify_end_transferred_call(agente.user_id)
        return Response(data={'status': 'OK'})


class SetEstadoRevisionAuditoria(APIView):
    """ Vista para marcar si una auditoria fue revisada """
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    def post(self, request):
        auditoria_id = request.data.get('audit_id')
        status = request.data.get('revised') == 'true'
        agente_profile = self.request.user.get_agente_profile()
        try:
            auditoria = AuditoriaCalificacion.objects.get(id=auditoria_id)
        except AuditoriaCalificacion.DoesNotExist:
            return Response(data={
                'status': 'ERROR',
                'message': _('Auditoría inexistente'),
            })
        if not auditoria.calificacion.agente == agente_profile:
            return Response(data={
                'status': 'ERROR',
                'message': _('No tiene permiso para modificar la auditoría'),
            })

        auditoria.revisada = status
        auditoria.save()

        return Response(data={
            'status': 'OK',
            'audit_status': status
        })


class ApiStatusCalificacionLlamada(APIView):
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    def post(self, request):
        redis_data = CalificacionLLamada()
        agente = self.request.user.get_agente_profile()
        datos_llamada = redis_data.get_family(agente)
        call_data = datos_llamada.get('CALLDATA')
        id_calificacion = datos_llamada.get('IDCALIFICACION')
        if not datos_llamada:
            return Response(data={
                'calificada': 'True',
            })
        if datos_llamada['CALIFICADA'] == 'TRUE':
            return Response(data={
                'calificada': 'True',
            })
        elif datos_llamada['GESTION'] == 'TRUE':
            return Response(data={
                'calldata': call_data,
                'gestion': 'True',
                'id_calificacion': id_calificacion,
            })
        elif not call_data:
            return Response(data={
                'calificada': 'True',
            })
        else:
            return Response(data={
                'calificada': 'False',
                'calldata': call_data,
            })


class ApiEventoHold(APIView):
    """
    Endpoint alternativo para hold/unhold. Registra solo en AgentActivityEventV2.
    """
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    def post(self, request):
        agente = self.request.user.get_agente_profile()
        callid = self.request.POST.get('callid', None)
        if not callid:
            return Response(data={'status': 'ERROR'})

        last_hold = AgentActivityEventV2.objects.filter(
            agente_id=agente.id,
            metadata__callid=callid,
            event_type__in=[
                AgentActivityEventV2.EventType.STATE_ON_HOLD,
                AgentActivityEventV2.EventType.STATE_OFF_HOLD,
            ],
        ).order_by('-ts').first()

        if last_hold and last_hold.event_type == AgentActivityEventV2.EventType.STATE_ON_HOLD:
            hold_event_type = AgentActivityEventV2.EventType.STATE_OFF_HOLD
        else:
            hold_event_type = AgentActivityEventV2.EventType.STATE_ON_HOLD

        ts = timezone.now()
        write_hold_activity_event_v2(
            agente_id=agente.id,
            ts=ts,
            event_type=hold_event_type,
            callid=callid,
        )
        return Response(data={'status': 'OK'})


class ApiAgentesParaTransferencia(viewsets.ModelViewSet):
    """Servicio que devuelve las opciones de calificación de una campaña
    """
    serializer_class = AgentesParaTransferenciaSerializer
    permission_classes = (TienePermisoOML, )
    http_method_names = ['get']

    def get_queryset(self):
        return SupervisorActivityAmiManager().obtener_agentes_activos()


class ApiConsultativeConferHold(APIView):
    permission_classes = (TienePermisoOML, )
    authentication_classes = (SessionAuthentication, )
    renderer_classes = (JSONRenderer, )
    http_method_names = ['post']

    def post(self, request):
        agente, err = _get_session_agente_or_response(request)
        if err:
            return err

        r_client = _get_redis_client()
        if not r_client:
            return Response(data={
                'status': 'ERROR',
                'message': _('Redis no inicializado'),
            }, status=503)

        callid_req = self.request.POST.get('callid') or self.request.data.get('callid')
        callid, err = _resolve_owned_call_id(r_client, agente, callid_req)
        if err:
            return err

        action = self.request.POST.get('action') or self.request.data.get('action')
        if not action:
            return Response(data={'status': 'ERROR',
                                  'message': _('Campo requerido: "{0}"').format('action')})
        if action not in ['hold', 'unhold']:
            return Response(data={'status': 'ERROR',
                                  'message': _('Valor inválido para el campo: "{0}"').format(
                                      'action')})
        target = self.request.POST.get('target') or self.request.data.get('target')
        if not target:
            return Response(data={'status': 'ERROR',
                                  'message': _('Campo requerido: "{0}"').format('target')})
        if target not in ['client', 'consultant']:
            return Response(data={'status': 'ERROR',
                                  'message': _('Valor inválido para el campo: "{0}"').format(
                                      'target')})

        if not apps.is_installed("enterprise_app"):
            data = {'status': 'ERROR', 'message': _('Permiso denegado')}
            return Response(data=data)

        result = conference_mute(callid, action, target)
        if result == 'OK':
            data = {'status': 'OK'}
            return Response(data=data)
        if result == 'DENIED':
            data = {'status': 'ERROR', 'message': _('Permiso denegado')}
            return Response(data=data)
        else:
            data = {'status': 'ERROR', 'message': result}
            return Response(data=data)
