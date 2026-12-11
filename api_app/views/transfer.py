# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions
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

import os
import logging
import re
import json
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.renderers import JSONRenderer
from rest_framework.authentication import SessionAuthentication

from api_app.authentication import ExpiringTokenAuthentication
from api_app.views.permissions import TienePermisoOML
from api_app.views.supervisor_access import supervisor_puede_actuar_sobre_agente
from ominicontacto_app.models import AgenteProfile
from supervision_app.services.voicebot_calls import get_voicebot_call_from_hash
from reportes_app.agent_activity_dual_write import write_hold_activity_event_v2
from reportes_app.models import AgentActivityEventV2
from ominicontacto_app.services.redis.connection import create_redis_connection

logger = logging.getLogger(__name__)

# NODE_ID lógico de este nodo (DEBE matchear con el NODE_ID del acd.py)
NODE_ID = os.getenv('NODE_ID', 'acd01')
# Canal Pub/Sub para este nodo
CHANNEL_KEY = f"acd:commands:{NODE_ID}"
# Base para canales de broadcast o específicos
BASE_CHANNEL_KEY = "acd:commands"


def _get_redis_client():
    """
    Obtiene una conexión a Redis.
    """
    try:
        r_client = create_redis_connection(db=0)
        r_client.ping()
        return r_client
    except Exception as e:
        logger.error(f"Error conectando a Redis: {e}")
        return None


def _safe_int(value, default=0):
    """Convierte un valor a int de forma segura."""
    try:
        return int(value) if value else default
    except (ValueError, TypeError):
        return default


def _normalize_redis_str(value):
    """Normaliza valor Redis (bytes/str) a str; None si vacío."""
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    value = str(value).strip()
    return value or None


def _publish_acd_command(r_client, channel, payload):
    """
    Publica comando ACD por Pub/Sub.

    Si Subscribers=0 el mensaje se pierde (no hay cola). Devuelve
    (subscribers, None) en éxito, o (0, Response 503) si nadie escucha.
    """
    subscribers = r_client.publish(channel, json.dumps(payload))
    if not subscribers:
        logger.error(
            "ACD command action=%s published to %s with Subscribers=0 (message lost)",
            payload.get("action"),
            channel,
        )
        return 0, Response(
            {
                "error": _("Ningún ACD suscripto al canal de comandos"),
                "channel": channel,
                "subscribers": 0,
                "node_id": NODE_ID,
            },
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return subscribers, None


def _resolve_channel(r_client, agent_id=None):
    """
    Resuelve el canal de Redis al cual enviar el comando.

    Si se proporciona agent_id, intenta buscar en qué nodo (NODE_ID)
    está logueado el agente y devuelve el canal específico de ese nodo.

    Si no se encuentra el agente o no tiene NODE_ID, devuelve el canal
    configurado localmente (CHANNEL_KEY).
    """
    if not agent_id:
        return CHANNEL_KEY

    try:
        # Buscar NODE_ID del agente
        # El hash OML:AGENT:{id} contiene un campo NODE_ID si está logueado
        agent_key = f"OML:AGENT:{agent_id}"
        agent_node = _normalize_redis_str(r_client.hget(agent_key, "NODE_ID"))

        if agent_node:
            target_channel = f"{BASE_CHANNEL_KEY}:{agent_node}"
            logger.debug(f"🎯 Agente {agent_id} en nodo {agent_node} -> Canal {target_channel}")
            return target_channel

    except Exception as e:
        logger.warning(f"⚠️ Error resolviendo nodo para agente {agent_id}: {e}")

    # Fallback al canal local si no se encuentra
    logger.debug(f"⚠️ Agente {agent_id} no tiene NODE_ID o error -> Fallback local {CHANNEL_KEY}")
    return CHANNEL_KEY


def _normalize_id(value):
    """
    Sanitiza IDs para evitar errores de búsqueda.
    Elimina caracteres no válidos (solo permite alfanuméricos, puntos, guiones, guiones bajos).
    Ej: 12345 -> "12345", " 1001 " -> "1001", None -> ""
    """
    if value is None:
        return ""
    cleaned = str(value).strip()
    # Eliminar caracteres no válidos (solo permitir alfanuméricos, puntos, guiones, guiones bajos)
    cleaned = re.sub(r'[^a-zA-Z0-9._-]', '', cleaned)
    return cleaned


def _get_session_agente_or_response(request):
    """Obtiene el AgenteProfile de la sesión o Response 403."""
    try:
        agente = request.user.get_agente_profile()
    except Exception:
        agente = None
    if not agente:
        return None, Response(
            {"error": _("Usuario sin perfil de agente")},
            status=status.HTTP_403_FORBIDDEN,
        )
    return agente, None


def _resolve_owned_call_id(r_client, agente, call_id_from_request=None):
    """
    Resuelve el call_id de la llamada activa del agente autenticado.

    Si el cliente envía call_id/callid, debe coincidir con OML:AGENT:{id}:CALLID.
    Si no envía call_id, se usa el CALLID de Redis.
    """
    agent_key = f"OML:AGENT:{agente.id}"
    active_call_id = _normalize_redis_str(r_client.hget(agent_key, "CALLID"))
    if not active_call_id:
        return None, Response(
            {"error": _("El agente no tiene llamada activa")},
            status=status.HTTP_400_BAD_REQUEST,
        )

    requested = _normalize_id(call_id_from_request) if call_id_from_request else ""
    if requested and requested != _normalize_id(active_call_id):
        return None, Response(
            {"error": _("call_id no pertenece a la llamada activa del agente")},
            status=status.HTTP_403_FORBIDDEN,
        )
    return active_call_id, None


# Destinos externos: solo número telefónico puro (sin PJSIP/, SIP/, Local/, IAX2/, @ ni /).
_ENDPOINT_PHONE_RE = re.compile(r'^\+?[0-9*#]{2,32}$')
_BLACKLIST_REDIS_KEY = 'OML:BLACKLIST'


def _validate_transfer_endpoint_or_response(endpoint):
    """
    Valida endpoint externo de transferencia/3way.

    Acepta únicamente números telefónicos puros (incluidos códigos internos como 098*).
    Rechaza protocolos SIP/PJSIP/Local/IAX2, troncales explícitas (@trunk/@ip), URIs
    y metacaracteres de dialstring.
    """
    if endpoint is None:
        return None, Response(
            {"error": _("Faltan parámetros: endpoint")},
            status=status.HTTP_400_BAD_REQUEST,
        )
    value = str(endpoint).strip()
    if not value or not _ENDPOINT_PHONE_RE.match(value):
        return None, Response(
            {"error": _("endpoint inválido")},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return value, None


def _is_phone_blacklisted(r_client, phone_number):
    """
    Consulta OML:BLACKLIST en Redis (fail-closed si Redis falla o responde inválido).
    """
    member = r_client.sismember(_BLACKLIST_REDIS_KEY, phone_number)
    if isinstance(member, bool):
        return member
    if isinstance(member, (int, float)):
        return member != 0
    if isinstance(member, bytes):
        return member.decode('utf-8', errors='ignore').strip() in ('1', 'true', 'True')
    if isinstance(member, str):
        return member.strip() in ('1', 'true', 'True')
    raise ValueError(f"Respuesta inesperada de sismember: {member!r}")


def _authorize_external_transfer_or_response(r_client, agente, phone_number):
    """
    Valida permiso call_off_camp del grupo del agente y DNC (OML:BLACKLIST)
    antes de publicar una transferencia hacia un número externo.
    """
    grupo = getattr(agente, 'grupo', None)
    if not grupo or not getattr(grupo, 'call_off_camp', False):
        logger.warning(
            "Transferencia externa rechazada: call_off_camp deshabilitado (agente=%s, num=%s)",
            getattr(agente, 'id', None),
            phone_number,
        )
        return Response(
            {"error": _("El agente no tiene permiso para transferir a números externos")},
            status=status.HTTP_403_FORBIDDEN,
        )

    try:
        blacklisted = _is_phone_blacklisted(r_client, phone_number)
    except Exception as exc:
        logger.error(
            "Error verificando OML:BLACKLIST en transferencia (agente=%s, num=%s): %s",
            getattr(agente, 'id', None),
            phone_number,
            exc,
        )
        return Response(
            {"error": _("No se pudo verificar lista Robinson (blacklist)")},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if blacklisted:
        logger.warning(
            "Transferencia externa bloqueada por OML:BLACKLIST (agente=%s, num=%s)",
            getattr(agente, 'id', None),
            phone_number,
        )
        return Response(
            {
                "error": _(
                    "El número está en la lista Robinson (blacklist) y no puede ser llamado"
                )
            },
            status=status.HTTP_403_FORBIDDEN,
        )
    return None


def _get_campaign_cfg(r_client, camp_id):
    """Recupera la configuración de la campaña desde Redis."""
    data = r_client.hgetall(f"OML:CAMP:{camp_id}") or {}

    return {
        "strategy": data.get("STRATEGY", "random"),
        "queuetime": _safe_int(data.get("QUEUETIME"), 30),
        "ringtime": _safe_int(data.get("RINGTIME"), 15),
    }


def _get_sorted_agents(r_client, camp_id, strategy, exclude_set):
    """
    Obtiene agentes READY de la campaña ordenados según la estrategia.
    Retorna lista de dicts con 'id', 'sip', 'calls', 'last_change'.
    """
    import random

    # Obtener agentes de la campaña desde Redis
    key_members = f"OML:CAMPAIGN-AGENTS:{camp_id}"
    agent_ids = list(r_client.smembers(key_members))

    if not agent_ids:
        logger.debug(f"⚠️ No hay agentes asignados en {key_members}")
        return []

    # Filtrar agentes excluidos
    valid_query_ids = [aid for aid in agent_ids if aid not in exclude_set]

    if not valid_query_ids:
        return []

    # Usar pipeline para obtener múltiples valores eficientemente
    pipe = r_client.pipeline()
    for aid in valid_query_ids:
        key = f"OML:AGENT:{aid}"
        pipe.hget(key, "STATUS")
        pipe.hget(key, "SIP")
        pipe.hget(key, "sys_class")
        pipe.hget(key, "calls_count")
        pipe.hget(key, "last_state_change")

    results = pipe.execute()
    candidates = []
    step = 5

    for i, aid in enumerate(valid_query_ids):
        base = i * step
        status_val = results[base]
        sip_val = results[base + 1]
        sys_class_val = results[base + 2]
        calls_count = results[base + 3]
        last_change = results[base + 4]

        # Usar SIP o sys_class como fallback
        sip = sip_val if sip_val else sys_class_val

        if status_val == "READY" and sip:
            candidates.append({
                'id': aid,
                'sip': sip,
                'calls': _safe_int(calls_count, 0),
                'last_change': float(last_change) if last_change else 0.0
            })

    if not candidates:
        return []

    # Aplicar estrategia de ordenamiento
    if strategy == 'random' or strategy == 'ringall':
        random.shuffle(candidates)
    elif strategy == 'fewestcalls':
        candidates.sort(key=lambda x: x['calls'])
    elif strategy == 'leastrecent':
        candidates.sort(key=lambda x: x['last_change'])
    elif strategy == 'rrmemory':
        candidates.sort(key=lambda x: int(x['id']))
        last_agent_id = r_client.get(f"OML:CAMP:{camp_id}:RR_PTR")
        if last_agent_id:
            try:
                last_id = int(last_agent_id)
                rotated = []
                found = False
                for idx, cand in enumerate(candidates):
                    if int(cand['id']) > last_id:
                        rotated = candidates[idx:] + candidates[:idx]
                        found = True
                        break
                if found:
                    candidates = rotated
            except ValueError:
                pass

    return candidates


def _find_ready_agent_in_campaign(r_client, camp_id, exclude_agent_id=None):
    """
    Busca un agente READY en la campaña usando la estrategia configurada.
    Retorna el ID del agente seleccionado o None si no hay disponibles.
    """
    cfg = _get_campaign_cfg(r_client, camp_id)
    strategy = cfg.get("strategy", "random")

    exclude_set = set()
    if exclude_agent_id:
        exclude_set.add(str(exclude_agent_id))

    candidates = _get_sorted_agents(r_client, camp_id, strategy, exclude_set)

    if not candidates:
        return None

    # Retornar el primer candidato (ya está ordenado según la estrategia)
    return candidates[0]['id']


class TransferBlindAgentView(APIView):
    """
    Blind transfer hacia un agente lógico (target_agent_id).
    El endpoint SIP/PJSIP se resolverá del lado del ACD usando Redis
    (OML:AGENT:STATUS:<target_agent_id>).

    Espera:
      - call_id: OMLUNIQUEID (debe ser la llamada activa del agente autenticado)
      - target_agent_id: ID lógico del agente destino
    El iniciador (agent_id) se toma siempre de la sesión autenticada.
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            agente, err = _get_session_agente_or_response(request)
            if err:
                return err

            data = request.data
            unique_id, err = _resolve_owned_call_id(r_client, agente, data.get("call_id"))
            if err:
                return err

            target_agent_id = data.get("target_agent_id")
            if not target_agent_id:
                return Response(
                    {"error": _("Faltan parámetros: target_agent_id")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            agent_id = str(agente.id)
            payload = {
                "action": "blind_to_agent",
                "call_id": str(unique_id),
                "target_agent_id": str(target_agent_id),
                "agent_id": agent_id,
            }

            channel = _resolve_channel(r_client, agent_id)
            subscribers, err = _publish_acd_command(r_client, channel, payload)
            if err:
                return err

            logger.info(
                f"📨 Blind transfer ({unique_id} -> agent {target_agent_id}) enviado a {channel}. "
                f"Agent initiator: {agent_id}. Subscribers: {subscribers}"
            )

            return Response({
                "status": "queued",
                "message": _("Comando recibido"),
                "subscribers": subscribers,
                "channel": channel,
                "node_id": NODE_ID
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en blind-agent: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class TransferBlindEndpointView(APIView):
    """
    Blind transfer hacia un endpoint SIP/PJSIP, para la llamada identificada
    por call_id (OMLUNIQUEID).
    Este API side-car SIEMPRE publica en el stream del NODE_ID local.
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            agente, err = _get_session_agente_or_response(request)
            if err:
                return err

            data = request.data
            unique_id, err = _resolve_owned_call_id(r_client, agente, data.get("call_id"))
            if err:
                return err

            endpoint, err = _validate_transfer_endpoint_or_response(data.get("endpoint"))
            if err:
                return err

            err = _authorize_external_transfer_or_response(r_client, agente, endpoint)
            if err:
                return err

            agent_id = str(agente.id)
            payload = {
                "action": "blind_to_endpoint",
                "call_id": str(unique_id),
                "endpoint": endpoint,
                "agent_id": agent_id,
            }

            channel = _resolve_channel(r_client, agent_id)
            subscribers, err = _publish_acd_command(r_client, channel, payload)
            if err:
                return err

            logger.info(
                f"📨 Transferencia {unique_id}->{endpoint} enviada a {channel}. "
                f"Agent initiator: {agent_id}. Subscribers: {subscribers}"
            )

            return Response({
                "status": "queued",
                "message": _("Comando recibido"),
                "subscribers": subscribers,
                "channel": channel,
                "node_id": NODE_ID
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en blind-endpoint: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class TransferBlindCampaignView(APIView):
    """
    Blind transfer hacia otra campaña (re-encolar).
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            agente, err = _get_session_agente_or_response(request)
            if err:
                return err

            data = request.data
            unique_id, err = _resolve_owned_call_id(r_client, agente, data.get("call_id"))
            if err:
                return err

            target_camp = data.get("target_campaign_id")
            if not target_camp:
                return Response(
                    {"error": _("Faltan parámetros: target_campaign_id")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            agent_id = str(agente.id)
            payload = {
                "action": "blind_to_campaign",
                "call_id": str(unique_id),
                "target_campaign_id": str(target_camp),
                "agent_id": agent_id,
            }

            channel = _resolve_channel(r_client, agent_id)
            subscribers, err = _publish_acd_command(r_client, channel, payload)
            if err:
                return err

            logger.info(
                f"📨 Transferencia a Campaña {target_camp} enviada a {channel} "
                f"para {unique_id}. Agent: {agent_id} Subscribers: {subscribers}"
            )

            return Response({
                "status": "queued",
                "subscribers": subscribers,
                "channel": channel,
                "node_id": NODE_ID
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en blind-campaign: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class TransferBlindCampaignAgentView(APIView):
    """
    Blind transfer a cualquier agente READY de la propia campaña.

    Busca automáticamente un agente disponible en la campaña de la llamada
    usando la estrategia configurada (random, fewestcalls, leastrecent, rrmemory).

    Si no se proporciona campaign_id, intentará obtenerlo de la llamada activa
    (requiere que la información esté disponible en Redis).

    Espera:
      - call_id: OMLUNIQUEID de la llamada (obligatorio)
      - campaign_id: ID de la campaña (opcional, se intentará obtener automáticamente)
      - agent_id: (opcional) ID del agente que inicia la transferencia (se excluirá de la búsqueda)
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            agente, err = _get_session_agente_or_response(request)
            if err:
                return err

            data = request.data
            unique_id, err = _resolve_owned_call_id(r_client, agente, data.get("call_id"))
            if err:
                return err
            unique_id = _normalize_id(unique_id)
            campaign_id = _normalize_id(data.get("campaign_id"))
            agent_id = str(agente.id)

            if not campaign_id:
                return Response(
                    {"error": _("campaign_id es requerido.")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Buscar un agente READY en la campaña (excluir al iniciador)
            target_agent_id = _find_ready_agent_in_campaign(
                r_client,
                campaign_id,
                exclude_agent_id=agent_id
            )

            if not target_agent_id:
                return Response(
                    {
                        "error": _(
                            "No hay agentes READY disponibles en la campaña %(campaign_id)s"
                        ) % {"campaign_id": campaign_id},
                        "campaign_id": campaign_id
                    },
                    status=status.HTTP_404_NOT_FOUND
                )

            # Normalizar target_agent_id para asegurar consistencia con Flask
            target_agent_id = _normalize_id(target_agent_id)

            payload = {
                "action": "blind_to_agent",
                "call_id": unique_id,
                "target_agent_id": target_agent_id,
                "agent_id": agent_id
            }

            channel = _resolve_channel(r_client, agent_id)
            subscribers, err = _publish_acd_command(r_client, channel, payload)
            if err:
                return err

            logger.info(
                f"📨 Blind transfer a agente de campaña: {unique_id} -> agent {target_agent_id} "
                f"(campaña {campaign_id}). Enviado a {channel}. Subscribers: {subscribers}"
            )

            return Response({
                "status": "queued",
                "message": _("Comando recibido"),
                "subscribers": subscribers,
                "channel": channel,
                "node_id": NODE_ID,
                "target_agent_id": target_agent_id,
                "campaign_id": campaign_id
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en blind-campaign-agent: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class Transfer3WayView(APIView):
    """
    Agrega un tercer participante (3-way conference) a la llamada.
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            agente, err = _get_session_agente_or_response(request)
            if err:
                return err

            data = request.data
            unique_id, err = _resolve_owned_call_id(r_client, agente, data.get("call_id"))
            if err:
                return err

            endpoint, err = _validate_transfer_endpoint_or_response(data.get("endpoint"))
            if err:
                return err

            err = _authorize_external_transfer_or_response(r_client, agente, endpoint)
            if err:
                return err

            agent_id = str(agente.id)
            payload = {
                "action": "add_third_party",
                "call_id": str(unique_id),
                "endpoint": endpoint,
                "agent_id": agent_id,
            }

            channel = _resolve_channel(r_client, agent_id)
            subscribers, err = _publish_acd_command(r_client, channel, payload)
            if err:
                return err

            logger.info(
                f"📨 3-Way {unique_id}+{endpoint} enviada a {channel}. "
                f"Agent: {agent_id}. Subscribers: {subscribers}"
            )

            return Response({
                "status": "queued",
                "subscribers": subscribers,
                "channel": channel,
                "node_id": NODE_ID
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en 3way: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class HangupLegView(APIView):
    """
    Cuelga la llamada activa del agente autenticado.

    Parámetros opcionales:
    - call_id / asterisk_id / unique_id: deben coincidir con OML:AGENT:{id}:CALLID
    - channel_id solo se acepta junto a un call_id propio (no cuelga canales ajenos)
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            agente, err = _get_session_agente_or_response(request)
            if err:
                return err

            data = request.data
            # Solo se permite colgar la llamada activa del agente autenticado.
            # channel_id arbitrario se ignora: no hay forma segura de atarlo a ownership.
            requested_call_id = (
                data.get("call_id") or data.get("asterisk_id") or data.get("unique_id")
            )
            unique_id, err = _resolve_owned_call_id(r_client, agente, requested_call_id)
            if err:
                return err

            if data.get("channel_id") and not requested_call_id:
                return Response(
                    {
                        "error": _(
                            "channel_id requiere call_id de la llamada activa del agente"
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            payload = {
                "action": "hangup_call",
                "unique_id": str(unique_id),
                "agent_id": str(agente.id),
            }

            channel = _resolve_channel(r_client, agente.id)
            subscribers, err = _publish_acd_command(r_client, channel, payload)
            if err:
                return err

            logger.info(
                f"📨 Hangup call {unique_id} enviada. "
                f"Agent: {agente.id}. Subscribers: {subscribers} Channel: {channel}"
            )

            return Response({
                "status": "queued",
                "message": _("Comando recibido"),
                "subscribers": subscribers,
                "channel": channel,
                "node_id": NODE_ID,
                "target_id": unique_id,
                "mode": "owned_call",
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en hangup-leg: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


def _decode_redis_value(value):
    """Decodifica valor de Redis (bytes o str) a str."""
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)


class SpyChannelView(APIView):
    """
    Endpoint para iniciar channel spy (monitoreo de llamadas de agentes por supervisores).

    Publica en Redis Pub/Sub en el canal acd:commands:{NODE_ID}, donde NODE_ID
    se obtiene del hash OML:AGENT:{id_agente} del agente a espiar (debe estar ONCALL).

    El mensaje enviado al ACD sigue el formato:
    {"action": "spy", "supervisor_sip": "<sip_number>", "callid": "<callid>", "whisper": "none"}

    Parámetros:
    - agent_id (obligatorio): ID del agente a espiar (debe estar en llamada ONCALL)
    - whisper (opcional): Modo whisper ('none', 'out', 'both', 'in'). Default: 'none'
    El supervisor se toma siempre de la sesión autenticada (se ignora supervisor_id del body).
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            data = request.data
            agent_id = data.get("agent_id")
            call_id_param = data.get("call_id")
            whisper = data.get("whisper", "none")

            supervisor = request.user.get_supervisor_profile()
            if supervisor is None:
                return Response(
                    {"error": "Wrong user profile"},
                    status=status.HTTP_403_FORBIDDEN
                )

            if not agent_id:
                return Response(
                    {"error": _("Falta parámetro obligatorio: agent_id")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Validar que whisper sea uno de los valores permitidos
            valid_whisper_modes = ['none', 'out', 'both', 'in']
            whisper_str = str(whisper).strip() if whisper else "none"
            if whisper_str not in valid_whisper_modes:
                return Response(
                    {
                        "error": _(
                            "whisper debe ser uno de: %(modes)s"
                        ) % {"modes": ", ".join(valid_whisper_modes)},
                        "received": whisper
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Normalizar agent_id para consistencia
            agent_id_normalized = _normalize_id(agent_id)
            try:
                agente_profile = AgenteProfile.objects.get(id=int(agent_id_normalized))
            except (AgenteProfile.DoesNotExist, ValueError, TypeError):
                return Response(
                    {"error": _("Agente no encontrado")},
                    status=status.HTTP_404_NOT_FOUND
                )
            if not supervisor_puede_actuar_sobre_agente(request.user, agente_profile):
                return Response(
                    {"error": "Forbidden agent"},
                    status=status.HTTP_403_FORBIDDEN
                )

            supervisor_id_str = str(supervisor.id)
            supervisor_sip = str(supervisor.sip_extension)

            call_id = None
            node_id = None
            status_val = None

            if call_id_param:
                voicebot_call = get_voicebot_call_from_hash(
                    r_client, agent_id_normalized, call_id_param,
                )
                if not voicebot_call:
                    return Response(
                        {"error": _("La llamada voicebot no está activa")},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                call_id = voicebot_call.get('call_id')
                node_id = voicebot_call.get('node_id')
                status_val = voicebot_call.get('status')
            else:
                # Leer OML:AGENT:{agent_id} para obtener CALLID, NODE_ID y validar ONCALL
                agent_key = f"OML:AGENT:{agent_id_normalized}"
                agent_data = r_client.hgetall(agent_key)
                if not agent_data:
                    return Response(
                        {"error": _("El agente no está en llamada")},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Soporte para claves/valores en bytes (Redis sin decode_responses)
                def _get_agent_field(name):
                    raw = agent_data.get(name)
                    if raw is None and isinstance(name, str):
                        raw = agent_data.get(name.encode("utf-8"))
                    return _decode_redis_value(raw)

                status_val = _get_agent_field("STATUS")
                call_id = _get_agent_field("CALLID")
                node_id = _get_agent_field("NODE_ID")

            if call_id is not None:
                call_id = call_id.strip()
            if node_id is not None:
                node_id = node_id.strip()

            if not call_id:
                return Response(
                    {"error": _("El agente no está en llamada")},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if not node_id:
                return Response(
                    {"error": _("No hay llamada activa gestionada por el ACD")},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if status_val and status_val.upper() != "ONCALL":
                return Response(
                    {"error": _("El agente no está en llamada")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Canal acd:commands:{NODE_ID}
            channel = f"{BASE_CHANNEL_KEY}:{node_id}"

            # Payload estándar esperado por el ACD CommandDispatcher: action, supervisor_sip,
            # callid, whisper
            payload = {
                "action": "spy",
                "supervisor_sip": supervisor_sip,
                "callid": call_id,
                "whisper": whisper_str
            }

            subscribers = r_client.publish(channel, json.dumps(payload))

            logger.info(
                f"📨 Spy channel enviado: supervisor_sip={supervisor_sip}, callid={call_id}, "
                f"whisper={whisper_str}. Canal: {channel} Subscribers: {subscribers}"
            )

            return Response({
                "status": "queued",
                "message": _("Comando recibido"),
                "subscribers": subscribers,
                "channel": channel,
                "node_id": node_id,
                "callid": call_id,
                "supervisor_id": supervisor_id_str,
                "supervisor_sip": supervisor_sip,
                "whisper": whisper_str
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en spy-channel: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class VoicebotHangupView(APIView):
    """
    Cuelga una llamada voicebot específica resolviendo node_id desde
    OML:VOICEBOT-ACTIVE-CALLS:{agent_id}.
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            data = request.data
            agent_id = data.get("agent_id")
            call_id = data.get("call_id")

            supervisor = request.user.get_supervisor_profile()
            if supervisor is None:
                return Response(
                    {"error": "Wrong user profile"},
                    status=status.HTTP_403_FORBIDDEN
                )

            if not agent_id or not call_id:
                return Response(
                    {"error": _("Faltan parámetros obligatorios: agent_id, call_id")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            agent_id_normalized = _normalize_id(agent_id)
            try:
                agente_profile = AgenteProfile.objects.get(id=int(agent_id_normalized))
            except (AgenteProfile.DoesNotExist, ValueError, TypeError):
                return Response(
                    {"error": _("Agente no encontrado")},
                    status=status.HTTP_404_NOT_FOUND
                )
            if not supervisor_puede_actuar_sobre_agente(request.user, agente_profile):
                return Response(
                    {"error": "Forbidden agent"},
                    status=status.HTTP_403_FORBIDDEN
                )

            voicebot_call = get_voicebot_call_from_hash(
                r_client, agent_id_normalized, call_id,
            )
            if not voicebot_call:
                return Response(
                    {"error": _("La llamada voicebot no está activa")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            resolved_call_id = voicebot_call.get('call_id')
            node_id = voicebot_call.get('node_id')
            status_val = voicebot_call.get('status')

            if not resolved_call_id or not node_id:
                return Response(
                    {"error": _("No hay llamada activa gestionada por el ACD")},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if status_val and status_val.upper() != "ONCALL":
                return Response(
                    {"error": _("La llamada voicebot no está activa")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            channel = f"{BASE_CHANNEL_KEY}:{node_id}"
            payload = {
                "action": "HANGUP",
                "callid": resolved_call_id,
            }
            subscribers, err = _publish_acd_command(r_client, channel, payload)
            if err:
                return err

            logger.info(
                "Voicebot hangup enviado: agent_id=%s callid=%s canal=%s subscribers=%s",
                agent_id_normalized,
                resolved_call_id,
                channel,
                subscribers,
            )

            return Response({
                "status": "queued",
                "message": _("Comando recibido"),
                "subscribers": subscribers,
                "channel": channel,
                "node_id": node_id,
                "callid": resolved_call_id,
                "agent_id": agent_id_normalized,
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en voicebot-hangup: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class HoldCallView(APIView):
    """
    Endpoint para hold/unhold de la llamada actual del agente.

    Registra el evento hold/unhold solo en AgentActivityEventV2 y publica comando
    hold/unhold en Redis (acd:commands:{NODE_ID}) para que el ACD inicie/detenga MOH en el bridge.
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        agente, err = _get_session_agente_or_response(request)
        if err:
            return err

        data = getattr(request, 'data', None) or request.POST
        call_id, err = _resolve_owned_call_id(
            r_client, agente, data.get('callid') or data.get('call_id'))
        if err:
            return err

        last_hold = AgentActivityEventV2.objects.filter(
            agente_id=agente.id,
            metadata__callid=call_id,
            event_type__in=[
                AgentActivityEventV2.EventType.STATE_ON_HOLD,
                AgentActivityEventV2.EventType.STATE_OFF_HOLD,
            ],
        ).order_by('-ts').first()

        if last_hold and last_hold.event_type == AgentActivityEventV2.EventType.STATE_ON_HOLD:
            action = 'unhold'
            hold_event_type = AgentActivityEventV2.EventType.STATE_OFF_HOLD
        else:
            action = 'hold'
            hold_event_type = AgentActivityEventV2.EventType.STATE_ON_HOLD

        ts = timezone.now()
        write_hold_activity_event_v2(
            agente_id=agente.id,
            ts=ts,
            event_type=hold_event_type,
            callid=call_id,
        )

        channel = _resolve_channel(r_client, agent_id=agente.id)
        payload = {"action": action, "call_id": call_id}
        subscribers = r_client.publish(channel, json.dumps(payload))

        logger.info(
            f"Hold call: action={action} call_id={call_id} agente={agente.id} "
            f"channel={channel} subscribers={subscribers}"
        )

        return Response({
            "status": "queued",
            "subscribers": subscribers,
            "channel": channel,
            "node_id": NODE_ID,
        }, status=status.HTTP_202_ACCEPTED)


class ThreeWayConfView(APIView):
    """
    Endpoint para solicitar conferencia 3-way (añadir supervisor como tercer participante).

    Publica en Redis Pub/Sub en el canal acd:commands:{NODE_ID}, donde NODE_ID
    se obtiene del hash OML:AGENT:{id_agente} del agente en llamada (debe estar ONCALL).

    El mensaje enviado al ACD sigue el formato:
    {"action": "three_way_conf", "call_id": "<callid>", "sip_number": "<sip_supervisor>"}

    Parámetros:
    - agent_id (obligatorio): ID del agente en llamada (debe estar ONCALL)
    El supervisor se toma siempre de la sesión autenticada (se ignora supervisor_id del body).
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            data = request.data
            agent_id = data.get("agent_id")

            supervisor = request.user.get_supervisor_profile()
            if supervisor is None:
                return Response(
                    {"error": "Wrong user profile"},
                    status=status.HTTP_403_FORBIDDEN
                )

            if not agent_id:
                return Response(
                    {"error": _("Falta parámetro obligatorio: agent_id")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            agent_id_normalized = _normalize_id(agent_id)
            try:
                agente_profile = AgenteProfile.objects.get(id=int(agent_id_normalized))
            except (AgenteProfile.DoesNotExist, ValueError, TypeError):
                return Response(
                    {"error": _("Agente no encontrado")},
                    status=status.HTTP_404_NOT_FOUND
                )
            if not supervisor_puede_actuar_sobre_agente(request.user, agente_profile):
                return Response(
                    {"error": "Forbidden agent"},
                    status=status.HTTP_403_FORBIDDEN
                )

            supervisor_sip = str(supervisor.sip_extension)

            agent_key = f"OML:AGENT:{agent_id_normalized}"
            agent_data = r_client.hgetall(agent_key)
            if not agent_data:
                return Response(
                    {"error": _("El agente no está en llamada")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            def _get_agent_field(name):
                raw = agent_data.get(name)
                if raw is None and isinstance(name, str):
                    raw = agent_data.get(name.encode("utf-8"))
                return _decode_redis_value(raw)

            status_val = _get_agent_field("STATUS")
            call_id = _get_agent_field("CALLID")
            node_id = _get_agent_field("NODE_ID")

            if call_id is not None:
                call_id = call_id.strip()
            if node_id is not None:
                node_id = node_id.strip()

            if not call_id:
                return Response(
                    {"error": _("El agente no está en llamada")},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if not node_id:
                return Response(
                    {"error": _("No hay llamada activa gestionada por el ACD")},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if status_val and status_val.upper() != "ONCALL":
                return Response(
                    {"error": _("El agente no está en llamada")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            channel = f"{BASE_CHANNEL_KEY}:{node_id}"
            payload = {
                "action": "three_way_conf",
                "call_id": call_id,
                "sip_number": supervisor_sip
            }

            subscribers = r_client.publish(channel, json.dumps(payload))

            logger.info(
                f"Three-way-conf enviado: call_id={call_id}, sip_number={supervisor_sip}, "
                f"canal={channel}, subscribers={subscribers}"
            )

            return Response({
                "status": "queued",
                "message": _("Comando recibido"),
                "subscribers": subscribers,
                "channel": channel,
                "node_id": node_id,
                "call_id": call_id,
                "sip_number": supervisor_sip
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en three-way-conf: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class TransferConsultStartView(APIView):
    """
    Inicia una transferencia consultativa.

    El agente A inicia una consulta con el agente B mientras el cliente queda en hold.
    El agente A y B hablan en un bridge privado, y luego el agente A puede confirmar
    o cancelar la transferencia.

    Espera:
      - call_id: OMLUNIQUEID de la llamada (obligatorio)
      - endpoint: Endpoint SIP/PJSIP del agente destino (opcional si se proporciona target_agent_id)
      - target_agent_id: ID lógico del agente destino (opcional si se proporciona endpoint)
      - agent_id: (opcional) ID del agente que inicia la transferencia
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            agente, err = _get_session_agente_or_response(request)
            if err:
                return err

            data = request.data
            unique_id, err = _resolve_owned_call_id(r_client, agente, data.get("call_id"))
            if err:
                return err

            endpoint_raw = data.get("endpoint")
            target_agent_id = _normalize_id(data.get("target_agent_id"))

            if not endpoint_raw and not target_agent_id:
                return Response(
                    {"error": _("Debe proporcionar endpoint o target_agent_id")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if endpoint_raw and target_agent_id:
                return Response(
                    {
                        "error": _(
                            "No puede especificar endpoint y target_agent_id simultáneamente"
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            endpoint = None
            if endpoint_raw:
                endpoint, err = _validate_transfer_endpoint_or_response(endpoint_raw)
                if err:
                    return err
                err = _authorize_external_transfer_or_response(r_client, agente, endpoint)
                if err:
                    return err

            if target_agent_id:
                try:
                    AgenteProfile.objects.get(id=int(target_agent_id))
                except (AgenteProfile.DoesNotExist, ValueError, TypeError):
                    return Response(
                        {"error": _("Agente destino no encontrado")},
                        status=status.HTTP_404_NOT_FOUND
                    )

            agent_id = str(agente.id)
            payload = {
                "action": "consult_start",
                "call_id": str(unique_id),
                "agent_id": agent_id,
            }

            if endpoint:
                payload["endpoint"] = endpoint
            if target_agent_id:
                payload["target_agent_id"] = target_agent_id

            channel = _resolve_channel(r_client, agent_id)
            subscribers, err = _publish_acd_command(r_client, channel, payload)
            if err:
                return err

            logger.info(
                f"📨 Consult start {unique_id} enviada a {channel}. "
                f"endpoint={endpoint}, target_agent_id={target_agent_id}, "
                f"Subscribers: {subscribers}"
            )

            return Response({
                "status": "queued",
                "message": _("Comando recibido"),
                "subscribers": subscribers,
                "channel": channel,
                "node_id": NODE_ID
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en consult-start: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class TransferConsultCompleteView(APIView):
    """
    Completa una transferencia consultativa (Agente A confirma).

    El agente A confirma la transferencia después de consultar con el agente B.
    El agente A se cuelga y el agente B queda con el cliente.

    Espera:
      - call_id: OMLUNIQUEID de la llamada (obligatorio)
      - agent_id: (opcional) ID del agente que confirma la transferencia
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            agente, err = _get_session_agente_or_response(request)
            if err:
                return err

            data = request.data
            unique_id, err = _resolve_owned_call_id(r_client, agente, data.get("call_id"))
            if err:
                return err

            agent_id = str(agente.id)
            payload = {
                "action": "consult_complete",
                "call_id": str(unique_id),
                "agent_id": agent_id,
            }

            channel = _resolve_channel(r_client, agent_id)
            subscribers, err = _publish_acd_command(r_client, channel, payload)
            if err:
                return err

            logger.info(
                f"📨 Consult complete {unique_id} enviada a {channel}. "
                f"Subscribers: {subscribers}"
            )

            return Response({
                "status": "queued",
                "message": _("Comando recibido"),
                "subscribers": subscribers,
                "channel": channel,
                "node_id": NODE_ID
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en consult-complete: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class TransferConsultCancelView(APIView):
    """
    Cancela una transferencia consultativa (Agente A cancela).

    El agente A cancela la transferencia después de consultar con el agente B.
    El agente B se cuelga y el agente A vuelve con el cliente.

    Espera:
      - call_id: OMLUNIQUEID de la llamada (obligatorio)
      - agent_id: (opcional) ID del agente que cancela la transferencia
    """
    permission_classes = (TienePermisoOML,)
    authentication_classes = (SessionAuthentication, ExpiringTokenAuthentication,)
    renderer_classes = (JSONRenderer,)
    http_method_names = ['post']

    def post(self, request):
        r_client = _get_redis_client()
        if not r_client:
            return Response(
                {"error": _("Redis no inicializado")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            agente, err = _get_session_agente_or_response(request)
            if err:
                return err

            data = request.data
            unique_id, err = _resolve_owned_call_id(r_client, agente, data.get("call_id"))
            if err:
                return err

            agent_id = str(agente.id)
            payload = {
                "action": "consult_cancel",
                "call_id": str(unique_id),
                "agent_id": agent_id,
            }

            channel = _resolve_channel(r_client, agent_id)
            subscribers, err = _publish_acd_command(r_client, channel, payload)
            if err:
                return err

            logger.info(
                f"📨 Consult cancel {unique_id} enviada a {channel}. "
                f"Subscribers: {subscribers}"
            )

            return Response({
                "status": "queued",
                "message": _("Comando recibido"),
                "subscribers": subscribers,
                "channel": channel,
                "node_id": NODE_ID
            }, status=status.HTTP_202_ACCEPTED)

        except Exception as e:
            logger.error(f"API Error en consult-cancel: {e}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
