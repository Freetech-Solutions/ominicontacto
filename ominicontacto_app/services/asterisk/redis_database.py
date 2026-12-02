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

import json
import sys
from collections import defaultdict

from django.conf import settings
from django.db import models
from django.utils.translation import gettext as _

from ominicontacto_app.models import (
    AgenteProfile, Pausa, Campana, Blacklist, ConfiguracionDeAgentesDeCampana, QueueMember,
    CampanaAni, PressOneConfig, )
from ominicontacto_app.utiles import convert_audio_asterisk_path_astdb
from reportes_app.services.redis.call_data_generation import CallDataGenerator
from reportes_app.services.redis.disposition_cache import CampaignDispositionsCache
from configuracion_telefonia_app.models import (
    RutaSaliente, IVR, DestinoEntrante, ValidacionFechaHora, GrupoHorario, IdentificadorCliente,
    TroncalSIP, RutaEntrante, DestinoPersonalizado, AmdConf, EsquemaGrabaciones
)

import logging as _logging
from redis.exceptions import RedisError, ConnectionError
from ominicontacto_app.services.redis.connection import create_redis_connection

logger = _logging.getLogger(__name__)


class AbstractRedisFamily(object):
    redis_connection = None

    def __init__(self, redis_connection=None):
        self.redis_connection = redis_connection

    def get_redis_connection(self):
        if not self.redis_connection:
            self.redis_connection = create_redis_connection()
        return self.redis_connection

    def _create_family(self, family_member):
        redis_connection = self.get_redis_connection()
        family = self._get_nombre_family(family_member)
        variables = self._create_dict(family_member)
        try:
            redis_crea_family = redis_connection.hset(family, mapping=variables)
            return redis_crea_family
        except RedisError as e:
            raise e
        except ConnectionError as e:
            logger.exception(e)
            sys.exit(1)

    def _create_families(self, modelo=None, modelos=None):
        """ Crea familys en Redis """
        if modelos:
            pass
        elif modelo:
            modelos = [modelo]
        else:
            modelos = self._obtener_todos()

        for familia_member in modelos:
            self._create_family(familia_member)

    def delete_family(self, family_member):
        redis_connection = self.get_redis_connection()
        try:
            family = self._get_nombre_family(family_member)
            redis_connection.delete(family)
        except RedisError as e:
            raise e
        except ConnectionError as e:
            logger.exception(e)
            sys.exit(1)

    def _get_families_pattern(self):
        """ Devuelve un pattern que haga match con todas las familias del tipo """
        # TODO: deberia levantar raise (NotImplementedError())
        #       pero por defecto se utilizaba este valor
        return self.get_nombre_families() + ':*'

    def _delete_tree_family(self):
        """Elimina todos los objetos de la family """

        families_pattern = self._get_families_pattern()
        finalizado = False
        index = 0
        while not finalizado:
            redis_connection = self.get_redis_connection()
            try:
                result = redis_connection.scan(index, families_pattern)
                index = result[0]
                keys = result[1]
                for key in keys:
                    redis_connection.delete(key)
                if index == 0:
                    finalizado = True
            except (RedisError, ConnectionError) as e:
                logger.exception(_("Error al intentar Eliminar families de {0}. Error: {1}".format(
                    families_pattern, e)))
                sys.exit(1)

    def _create_dict(self, family_member):
        raise (NotImplementedError())

    def _obtener_todos(self):
        raise (NotImplementedError())

    def _get_nombre_family(self, family_member):
        raise (NotImplementedError())

    def get_nombre_families(self):
        raise (NotImplementedError())

    def regenerar_families(self):
        """regenera la family"""
        self._delete_tree_family()
        self._create_families()

    def regenerar_family(self, family_member):
        """regenera una family"""
        self.delete_family(family_member)
        self._create_family(family_member)


class AbstractRedisChanelPublisher(AbstractRedisFamily):
    def _create_family(self, family_member):
        redis_connection = self.get_redis_connection()
        family = self._get_nombre_family(family_member)
        variables = self._create_dict(family_member)
        variables_json = json.dumps(variables)
        try:
            redis_crea_family = redis_connection.publish(family, variables_json)
            return redis_crea_family
        except RedisError as e:
            raise e
        except ConnectionError as e:
            logger.exception(e)
            sys.exit(1)

    def regenerar_family(self, family_member):
        """regenera una family"""
        self._create_family(family_member)


class CampanaFamily(AbstractRedisFamily):

    def delete_family(self, family_member):
        """Elimina OML:CAMP:{id}, :STATUS y :ANIS de Redis."""
        redis_connection = self.get_redis_connection()
        try:
            family = self._get_nombre_family(family_member)
            redis_connection.delete(family)
            status_key = f'{family}:STATUS'
            redis_connection.delete(status_key)
            anis_key = f'{family}:ANIS'
            redis_connection.delete(anis_key)
        except RedisError as e:
            raise e
        except ConnectionError as e:
            logger.exception(e)
            sys.exit(1)

    def _create_family(self, family_member):
        result = super(CampanaFamily, self)._create_family(family_member)
        # Republicar lista de ANIs para que regenerar_asterisk no deje hash y lista desfasados.
        try:
            from ominicontacto_app.services.campana_ani import CampanaAniService
            CampanaAniService().publish_redis(
                family_member, redis_connection=self.get_redis_connection())
        except Exception as e:
            logger.exception(
                'Error publicando pool ANI de campaña %s: %s', family_member.id, e)
        return result

    def _create_dict(self, campana):

        dict_campana = {
            'QNAME': campana.get_queue_id_name(),
            'TYPE': campana.type,
            'REC': str(campana.queue_campana.auto_grabacion),
            'AMD': str(campana.queue_campana.detectar_contestadores),
            'CALLAGENTACTION': campana.tipo_interaccion,
            # ACD lee STRATEGY desde OML:CAMP:{id}; sin este campo cae en fewestcalls.
            'STRATEGY': campana.queue_campana.strategy,
            'RINGTIME': "",
            'QUEUETIME': campana.queue_campana.wait,
            'MAXQCALLS': campana.queue_campana.maxlen,
            'SL': campana.queue_campana.servicelevel,
            'WEIGHT': campana.queue_campana.weight,
            'OUTR': "",
            'OUTCID': "",
            'TC': "",  # a partir de esta variable no se usan las siguientes variables:
            'IDJSON': "",
            'PERMITOCCULT': "",
            'MAXCALLS': "",
            'VIDEOCALL': str(campana.videocall_habilitada),
            'SHOWDID': str(campana.mostrar_did),
            'SHOWINROUTENAME': str(campana.mostrar_nombre_ruta_entrante),
            'SHOWCAMPNAME': campana.nombre if campana.mostrar_nombre else "",
            'TRANSCRIPTION_PER': campana.queue_campana.transcription_percentage,
            'RESUME_PER': campana.queue_campana.summarize_percentage,
        }

        if campana.queue_campana.timeout:
            ring_time = campana.queue_campana.timeout
            dict_campana.update({'RINGTIME': ring_time})

        if campana.outr_id:
            outr = campana.outr_id
            dict_campana.update({'OUTR': outr})

        if campana.outcid:
            outcid = campana.outcid
            dict_campana.update({'OUTCID': outcid})

        if CampanaAni.objects.filter(campana_id=campana.id).exists():
            dict_campana['ANIPOOL'] = '1'

        if campana.queue_campana.audio_para_contestadores:
            dict_campana.update({'AMDPLAY': "{0}{1}".format(
                settings.OML_AUDIO_FOLDER,
                campana.queue_campana.audio_para_contestadores.get_filename_audio_asterisk())})

        if campana.queue_campana.audio_de_ingreso:
            dict_campana.update({'WELCOMEPLAY': "{0}{1}".format(
                settings.OML_AUDIO_FOLDER,
                campana.queue_campana.audio_de_ingreso.get_filename_audio_asterisk())})

        if campana.sitio_externo:
            dict_campana.update({'IDEXTERNALURL': campana.sitio_externo.pk})
        else:
            dict_campana.update({'IDEXTERNALURL': ""})

        if campana.queue_campana.destino_failover:
            dst = "{0},{1}".format(campana.queue_campana.destino_failover.tipo,
                                   campana.queue_campana.destino_failover.object_id)
            dict_campana.update({'FAILOVER': 1, 'FAILOVERDST': dst})
        else:
            dict_campana.update({'FAILOVER': str(0)})

        if campana.queue_campana.destino_dialer:
            destino_dialer = campana.queue_campana.destino_dialer
            # Si el destino es REMOTE_AGENT, usar CUSTOMDIALERDST=2 y EXTERNAL_AG_HOST
            if destino_dialer.tipo == DestinoEntrante.REMOTE_AGENT:
                # Obtener el nombre del troncal SIP desde el content_object
                try:
                    troncal_sip = destino_dialer.content_object
                    if isinstance(troncal_sip, TroncalSIP):
                        dict_campana.update({
                            'CUSTOMDIALERDST': '1',
                            'EXTERNAL_AG_HOST': troncal_sip.nombre
                        })
                    else:
                        logger.warning(
                            f"Destino REMOTE_AGENT {destino_dialer.id} no tiene un TroncalSIP como content_object")  # noqa: E501
                        dict_campana.update({'CUSTOMDIALERDST': str(0)})
                except Exception as e:
                    logger.error(f"Error al obtener troncal SIP para destino_dialer {destino_dialer.id}: {e}")  # noqa: E501
                    dict_campana.update({'CUSTOMDIALERDST': str(0)})
            else:
                # Para otros tipos de destino (SURVEY, etc.), mantener comportamiento original
                dst = "{0},{1}".format(destino_dialer.tipo, destino_dialer.object_id)
                dict_campana.update({'CUSTOMDIALERDST': '1', 'DIALERDST': dst})
        else:
            dict_campana.update({'CUSTOMDIALERDST': str(0)})

        if getattr(campana.queue_campana, 'es_press_one', False):
            dict_campana['PRESSONE'] = '1'
        else:
            dict_campana['PRESSONE'] = '0'

        if campana.queue_campana.ivr_breakdown:
            dict_campana.update(
                {'IVRBREAKOUTID': campana.queue_campana.ivr_breakdown.object_id})

        if campana.queue_campana.musiconhold:
            dict_campana.update({'MOH': campana.queue_campana.musiconhold.nombre})

        # Wrapup post-llamada (ACD cooldown); siempre desde la cola de la campaña.
        wrapuptime = getattr(campana.queue_campana, 'wrapuptime', None)
        if wrapuptime is not None:
            dict_campana['WRAPUPTIME'] = int(wrapuptime)

        try:
            configuracion_de_agentes = campana.configuracion_de_agentes
            if campana.type == Campana.TYPE_ENTRANTE:
                if configuracion_de_agentes.set_auto_attend_inbound:
                    attend_inbound = str(configuracion_de_agentes.auto_attend_inbound)
                    dict_campana['AUTO_ATTEND_INBOUND'] = attend_inbound
            if campana.type == Campana.TYPE_DIALER:
                if configuracion_de_agentes.set_auto_attend_dialer:
                    attend_dialer = str(configuracion_de_agentes.auto_attend_dialer)
                    dict_campana['AUTO_ATTEND_DIALER'] = attend_dialer
            if configuracion_de_agentes.set_obligar_calificacion:
                obligar_calificacion = str(configuracion_de_agentes.obligar_calificacion)
                dict_campana['FORCE_DISPOSITION'] = obligar_calificacion
            if configuracion_de_agentes.set_auto_unpause:
                dict_campana['AUTO_UNPAUSE'] = configuracion_de_agentes.auto_unpause
        except ConfiguracionDeAgentesDeCampana.DoesNotExist:
            pass

        # VOICEBOT: True si hay al menos un agente tipo voicebot asignado a la campaña
        has_voicebot = campana.obtener_agentes().filter(voicebot=True).exists()
        dict_campana['VOICEBOT'] = 'True' if has_voicebot else 'False'

        if hasattr(campana, 'encuestas') and campana.encuestas.filter(activa=True):
            encuesta_camp = campana.encuestas.get(activa=True)
            dict_campana.update({'SURVEY': str(encuesta_camp.encuesta_id)})

        return dict_campana

    def _obtener_todos(self):
        """Devuelve las campanas para generar .
        """
        return Campana.objects.obtener_actuales()

    def _get_nombre_family(self, campana):
        return "{0}:{1}".format(self.get_nombre_families(), campana.id)

    def get_nombre_families(self):
        return "OML:CAMP"

    def set_redis_value_field(self, nombre_family, field, value):
        nombre_family = self._get_nombre_family(nombre_family)
        redis_connection = self.get_redis_connection()
        redis_connection.hset(nombre_family, field, value)

    def del_redis_field(self, nombre_family, field):
        nombre_family = self._get_nombre_family(nombre_family)
        redis_connection = self.get_redis_connection()
        redis_connection.hdel(nombre_family, field)


class AgenteFamily(AbstractRedisFamily):

    KEY_PREFIX = "OML:AGENT:{0}"
    # Metadata de fan-out de supervisión: no debe perderse al regenerar el hash.
    FANOUT_PRESERVE_FIELDS = (
        'STREAMS',
        'VOICEBOT_STREAMS',
        'CAMPANAS',
        'GROUP',
    )
    # Campos runtime que el wipe antiguo borraba; no son fan-out.
    RUNTIME_CLEAR_FIELDS = (
        'CALLID',
        'BRIDGE_ID',
        'NODE_ID',
        'CAMPAIGN',
        'CONTACT_NUMBER',
        'AGENT_CHANNEL_ID',
        'PSTN_CHANNEL_ID',
        'PAUSE_ID',
    )
    VOICEBOT_FIELDS = ('VOICEBOT', 'VOICEBOT_ADDR', 'VOICEBOT_TRANSPORT')

    def _create_dict(self, agente, status='', timestamp=''):
        dict_agente = {
            'NAME': agente.user.get_full_name().replace("'", "'"),
            'SIP': agente.sip_extension,
            'STATUS': status,
            'TIMESTAMP': timestamp
        }
        # Agregar key VOICEBOT si el agente es voicebot
        if agente.voicebot:
            transport = (
                getattr(agente, 'voicebot_transport', None)
                or AgenteProfile.VOICEBOT_TRANSPORT_SIP
            )
            dict_agente['VOICEBOT'] = '1'
            dict_agente['VOICEBOT_TRANSPORT'] = transport
            if (
                transport == AgenteProfile.VOICEBOT_TRANSPORT_SIP
                and agente.voicebot_trunk
                and agente.voicebot_extension is not None
            ):
                dict_agente['VOICEBOT_ADDR'] = (
                    "{0}@{1}".format(agente.voicebot_extension, agente.voicebot_trunk.nombre)
                )
        return dict_agente

    def _obtener_todos(self):
        """Obtengo todos los agentes activos"""
        return AgenteProfile.objects.obtener_activos()

    def _get_nombre_family(self, agente):
        return "{0}:{1}".format(self.get_nombre_families(), agente.id)

    def get_nombre_families(self):
        return "OML:AGENT"

    def _create_family(self, family_member, status='', timestamp=''):
        redis_connection = self.get_redis_connection()
        family = self._get_nombre_family(family_member)
        variables = self._create_dict(family_member, status=status, timestamp=timestamp)
        try:
            redis_crea_family = redis_connection.hset(family, mapping=variables)
            return redis_crea_family
        except RedisError as e:
            raise e
        except ConnectionError as e:
            logger.exception(e)
            sys.exit(1)

    def _fanout_fields_from_hash(self, agent_hash):
        """Extrae campos de fan-out presentes en un hash OML:AGENT."""
        agent_hash = agent_hash or {}
        preserved = {}
        for field in self.FANOUT_PRESERVE_FIELDS:
            value = agent_hash.get(field)
            if value is not None and value != '':
                preserved[field] = value
        return preserved

    def _publish_agent_after_regenerar(self, redis_connection, agente_id, preserved):
        """Republica al stream si quedó STREAMS (sin Gears el HSET no dispara XADD)."""
        if not preserved.get('STREAMS'):
            return
        try:
            from supervision_app.services.supervision_stream_service import (
                SupervisionStreamService,
            )
            SupervisionStreamService(conn=redis_connection).publish_agent_to_streams(
                agente_id)
        except Exception:
            logger.exception(
                'Error en fan-out tras regenerar agente %s', agente_id)

    def _merge_agent_identity(self, redis_connection, family, agente, mapping):
        """HSET de identidad sin borrar el hash (R1: sin ventana delete vs ACD)."""
        try:
            redis_connection.hset(family, mapping=mapping)
            if not agente.voicebot:
                redis_connection.hdel(family, *self.VOICEBOT_FIELDS)
            elif 'VOICEBOT_ADDR' not in mapping:
                # AudioSocket (o SIP sin troncal): limpiar dirección SIP residual.
                redis_connection.hdel(family, 'VOICEBOT_ADDR')
        except (RedisError, ConnectionError) as e:
            logger.exception(
                'Error en merge in-place de agente en %s: %s', family, e)
            raise

    def regenerar_family(self, agente, preservar_status=False):
        """
        Regenera una family de Agente con merge in-place (R1).

        No hace DELETE del hash: evita la race donde ACD escribe STATUS/CALLID
        mientras la key no existe o se recrea sin STREAMS. Los campos de fan-out
        nunca se tocan. Con preservar_status=True solo se actualiza identidad
        (NAME/SIP/VOICEBOT*); con False se resetea STATUS/TIMESTAMP y se limpian
        campos runtime de llamada (paridad con el wipe anterior).
        """
        redis_connection = self.get_redis_connection()
        family = self._get_nombre_family(agente)
        previo = {}
        try:
            previo = redis_connection.hgetall(family) or {}
        except (RedisError, ConnectionError) as e:
            logger.exception(
                'Error leyendo hash previo de agente %s: %s', agente.id, e)

        if preservar_status:
            # No pisar STATUS/TIMESTAMP/call fields concurrentes del ACD.
            variables = self._create_dict(agente, status='', timestamp='')
            mapping = {
                'NAME': variables['NAME'],
                'SIP': variables['SIP'],
            }
            if 'VOICEBOT' in variables:
                mapping['VOICEBOT'] = variables['VOICEBOT']
            if 'VOICEBOT_TRANSPORT' in variables:
                mapping['VOICEBOT_TRANSPORT'] = variables['VOICEBOT_TRANSPORT']
            if 'VOICEBOT_ADDR' in variables:
                mapping['VOICEBOT_ADDR'] = variables['VOICEBOT_ADDR']
            self._merge_agent_identity(redis_connection, family, agente, mapping)
        else:
            variables = self._create_dict(agente, status='', timestamp='')
            self._merge_agent_identity(redis_connection, family, agente, variables)
            try:
                redis_connection.hdel(family, *self.RUNTIME_CLEAR_FIELDS)
            except (RedisError, ConnectionError) as e:
                logger.exception(
                    'Error limpiando campos runtime de agente %s: %s',
                    agente.id, e)

        try:
            actual = redis_connection.hgetall(family) or {}
        except (RedisError, ConnectionError):
            actual = previo
        preserved = self._fanout_fields_from_hash(actual)
        self._publish_agent_after_regenerar(redis_connection, agente.id, preserved)

    def regenerar_families(self):
        """
        Regenera OML:AGENT:* sin wipe ciego del árbol (R1/R2).

        Merge in-place por agente activo; solo DELETE de huérfanos (ids que ya
        no están activos). Así no se abre una ventana global sin hashes.
        """
        redis_connection = self.get_redis_connection()
        activos = list(self._obtener_todos())
        active_ids = {str(agente.id) for agente in activos}

        try:
            for key in redis_connection.scan_iter(match=self._get_families_pattern()):
                agent_id = str(key).rsplit(':', 1)[-1]
                if agent_id not in active_ids:
                    try:
                        redis_connection.delete(key)
                    except (RedisError, ConnectionError) as e:
                        logger.exception(
                            'Error borrando OML:AGENT huérfano %s: %s', key, e)
        except (RedisError, ConnectionError) as e:
            logger.exception(
                'Error escaneando OML:AGENT:* en regenerar_families: %s', e)

        for agente in activos:
            self.regenerar_family(agente, preservar_status=False)


class RutaSalienteFamily(AbstractRedisFamily):
    ROUTES_INDEX_KEY = "OML:OUTR:INDEX"

    def _create_dict(self, ruta):

        dict_ruta = {
            'NAME': ruta.nombre,
            'RINGTIME': ruta.ring_time,
            'OPTIONS': ruta.dial_options,
            'TRUNKS': len(ruta.secuencia_troncales.all()),
            'ORDEN': ruta.orden,
        }

        patrones = self._obtener_patrones_ordenados(ruta)
        dict_ruta.update({'DP-COUNT': len(patrones)})
        for orden, patron in patrones:
            # PREFIJO: se almacena la longitud del prefijo, como ya se hacía
            if patron.prefix:
                len_prefix = len(str(patron.prefix))
                prefix_value = str(patron.prefix)
            else:
                len_prefix = ''
                prefix_value = ''
            clave_prefix = "PREFIX-{0}".format(orden)
            clave_prepend = "PREPEND-{0}".format(orden)
            clave_caller_id = "ROUTECID-{0}".format(orden)
            prepend = patron.prepend if patron.prepend is not None else ''
            caller_id = patron.caller_id if patron.caller_id is not None else ''
            # Nuevas claves específicas del patrón para consumo desde el dialer
            clave_dp_prefix = "DP-{0}-PREFIX".format(orden)
            clave_dp_prepend = "DP-{0}-PREPEND".format(orden)
            clave_dp_match = "DP-{0}-MATCH".format(orden)
            match_pattern = patron.match_pattern if patron.match_pattern is not None else ''

            dict_ruta.update({
                clave_prefix: len_prefix,
                clave_prepend: prepend,
                clave_caller_id: caller_id,
                clave_dp_prefix: prefix_value,
                clave_dp_prepend: prepend,
                clave_dp_match: match_pattern,
            })

        troncales = self._obtener_troncales_ordenados(ruta)
        for orden, troncal in troncales:
            dict_ruta.update({"TRUNK-{0}".format(orden): troncal.troncal.id})

        return dict_ruta

    def _add_to_routes_index(self, redis_connection, ruta):
        redis_connection.zadd(
            self.ROUTES_INDEX_KEY,
            {str(ruta.id): float(ruta.orden)}
        )

    def _remove_from_routes_index(self, redis_connection, ruta):
        redis_connection.zrem(self.ROUTES_INDEX_KEY, str(ruta.id))

    def _create_family(self, family_member):
        redis_connection = self.get_redis_connection()
        family = self._get_nombre_family(family_member)
        variables = self._create_dict(family_member)
        try:
            redis_crea_family = redis_connection.hset(family, mapping=variables)
            self._add_to_routes_index(redis_connection, family_member)
            return redis_crea_family
        except RedisError as e:
            raise e
        except ConnectionError as e:
            logger.exception(e)
            sys.exit(1)

    def delete_family(self, family_member):
        redis_connection = self.get_redis_connection()
        try:
            family = self._get_nombre_family(family_member)
            redis_connection.delete(family)
            self._remove_from_routes_index(redis_connection, family_member)
        except RedisError as e:
            raise e
        except ConnectionError as e:
            logger.exception(e)
            sys.exit(1)

    def regenerar_families(self):
        self._delete_tree_family()
        redis_connection = self.get_redis_connection()
        redis_connection.delete(self.ROUTES_INDEX_KEY)
        self._create_families()

    def _obtener_todos(self):
        """Obtengo todos las rutas salientes para generar family"""
        return RutaSaliente.objects.all()

    def _obtener_patrones_ordenados(self, ruta):
        """ devuelve patrones ordenados con enumerate"""
        return list(enumerate(ruta.patrones_de_discado.all(), start=1))

    def _obtener_troncales_ordenados(self, ruta):
        """ devuelve troncales ordenados con enumerate"""
        return list(enumerate(ruta.secuencia_troncales.all().order_by("orden"), start=1))

    def _get_nombre_family(self, ruta):
        return "{0}:{1}".format(self.get_nombre_families(), ruta.id)

    def get_nombre_families(self):
        return "OML:OUTR"


class PressOneFamily(AbstractRedisFamily):
    """Hash OML:PRESSONE:{campana_id} con un único field JSON."""

    def _create_dict(self, config):
        from ominicontacto_app.services.press_one.redis_payload import (
            build_press_one_redis_payload)
        payload = build_press_one_redis_payload(config)
        return {'JSON': json.dumps(payload, ensure_ascii=False)}

    def _obtener_todos(self):
        return PressOneConfig.objects.filter(
            campana__in=Campana.objects.obtener_actuales(),
            campana__queue_campana__es_press_one=True,
        ).select_related(
            'campana', 'campana__queue_campana', 'audio_inicial', 'audio_final',
            'pregunta_raiz',
        ).prefetch_related(
            'preguntas', 'preguntas__audio', 'preguntas__opciones',
            'preguntas__opciones__opcion_calificacion',
        )

    def _get_nombre_family(self, config):
        campana_id = config.campana_id if hasattr(config, 'campana_id') else config
        return "{0}:{1}".format(self.get_nombre_families(), campana_id)

    def get_nombre_families(self):
        return "OML:PRESSONE"

    def sincronizar_campana(self, campana):
        """
        Publica o elimina OML:PRESSONE:{campana_id} según es_press_one + config.
        """
        family_key_member = type('PressOneKey', (), {'campana_id': campana.id})()
        try:
            queue = campana.queue_campana
        except Exception:
            self.delete_family(family_key_member)
            return None

        if not getattr(queue, 'es_press_one', False):
            self.delete_family(family_key_member)
            return None

        try:
            config = campana.press_one_config
        except PressOneConfig.DoesNotExist:
            self.delete_family(family_key_member)
            return None

        # Genera WAV TTS faltantes en segmentos fijos antes de publicar paths a Redis.
        try:
            from ominicontacto_app.services.press_one.materialize_tts import (
                materialize_press_one_config_tts)
            n = materialize_press_one_config_tts(config)
            if n:
                logger.info(
                    'PressOneFamily: materializados %s audios TTS campana=%s',
                    n, campana.id)
            config.refresh_from_db()
        except Exception:
            logger.exception(
                'PressOneFamily: error materializando TTS campana=%s', campana.id)

        self.regenerar_family(config)
        return config


class IVRFamily(AbstractRedisFamily):

    def _create_dict(self, ivr):
        destinos_siguientes = self._obtener_destinos_siguientes(ivr)
        ivr_audio = convert_audio_asterisk_path_astdb(ivr.audio_principal.audio_asterisk)

        timeout_audio = 'NONE'
        if ivr.time_out_audio:
            timeout_audio = convert_audio_asterisk_path_astdb(ivr.time_out_audio.audio_asterisk)

        invalid_audio = 'NONE'
        if ivr.invalid_audio:
            invalid_audio = convert_audio_asterisk_path_astdb(ivr.invalid_audio.audio_asterisk)

        dict_ivr = {
            'NAME': ivr.nombre,
            'AUDIO': ivr_audio,
            'TIMEOUT': ivr.time_out,
            'TORETRY': ivr.time_out_retries,
            'TOAUDIO': timeout_audio,
            'INVRETRY': ivr.invalid_retries,
            'INVAUDIO': invalid_audio,
            'OPTIONS': len(destinos_siguientes) - 2
        }

        contador_orden = 0
        for opcion in destinos_siguientes:
            # cambiar por contante de la clase ivr
            dst = "{0},{1}".format(
                opcion.destino_siguiente.tipo, opcion.destino_siguiente.object_id)
            if opcion.valor == IVR.VALOR_TIME_OUT:
                dict_ivr.update({'DEFAULTTODST': dst})
            elif opcion.valor == IVR.VALOR_DESTINO_INVALIDO:
                dict_ivr.update({'DEFAULTINVDST': dst})
            else:
                contador_orden += 1
                clave_dst = "OPTIONDST-{0}".format(contador_orden)
                clave_dmtf = "OPTIONDTMF-{0}".format(contador_orden)
                dict_ivr.update({clave_dst: dst})
                dict_ivr.update({clave_dmtf: opcion.valor})

        return dict_ivr

    def _obtener_todos(self):
        """Obtengo todos los ivr para generar family"""
        return IVR.objects.all()

    def _obtener_destinos_siguientes(self, ivr):
        return DestinoEntrante.get_nodo_ruta_entrante(ivr).destinos_siguientes.all()

    def _get_nombre_family(self, ivr):
        return "{0}:{1}".format(self.get_nombre_families(), ivr.id)

    def get_nombre_families(self):
        return "OML:IVR"


class ValidacionFechaHoraFamily(AbstractRedisFamily):

    def _create_dict(self, family_member):
        nodo = DestinoEntrante.get_nodo_ruta_entrante(family_member)
        dict_tc = {
            'NAME': family_member.nombre,
            'TGID': family_member.grupo_horario.id,
        }

        for opcion in nodo.destinos_siguientes.all():
            dst = "{0},{1}".format(
                opcion.destino_siguiente.tipo, opcion.destino_siguiente.object_id)
            if opcion.valor == ValidacionFechaHora.DESTINO_MATCH:
                dict_tc.update({'TRUEDST': dst})
            elif opcion.valor == ValidacionFechaHora.DESTINO_NO_MATCH:
                dict_tc.update({'FALSEDST': dst})

        return dict_tc

    def _obtener_todos(self):
        """Obtengo todas las ValidacionFechaHora para generar family"""
        return ValidacionFechaHora.objects.all()

    def _get_nombre_family(self, family_member):
        return "{0}:{1}".format(self.get_nombre_families(), family_member.id)

    def get_nombre_families(self):
        return "OML:TC"


class GrupoHorarioFamily(AbstractRedisFamily):

    def _create_dict(self, grupo):

        validaciones_tiempo = grupo.validaciones_tiempo.all()
        dict_grupo = {
            'NAME': grupo.nombre,
            'ENTRIES': len(validaciones_tiempo)
        }

        contador_orden = 0
        for validacion in validaciones_tiempo:
            contador_orden += 1
            entry = "-{0}".format(contador_orden)
            dict_validacion = {
                'ENTRYHOURF' + entry: validacion.tiempo_inicial.strftime('%H:%M'),
                'ENTRYHOURT' + entry: validacion.tiempo_final.strftime('%H:%M'),
                'ENTRYDAYF' + entry: validacion.dia_semana_inicial_str,
                'ENTRYDAYT' + entry: validacion.dia_semana_final_str,
                'ENTRYDAYNUMF' + entry: validacion.dia_mes_inicio_str,
                'ENTRYDAYNUMT' + entry: validacion.dia_mes_final_str,
                'ENTRYMONTHF' + entry: validacion.mes_inicio_str,
                'ENTRYMONTHT' + entry: validacion.mes_final_str,
            }
            dict_grupo.update(dict_validacion)

        return dict_grupo

    def _obtener_todos(self):
        """Obtengo todos los grupos horarios para generar family"""
        return GrupoHorario.objects.all()

    def _get_nombre_family(self, family_member):
        return "{0}:{1}".format(self.get_nombre_families(), family_member.id)

    def get_nombre_families(self):
        return "OML:TG"


class IdentificadorClienteFamily(AbstractRedisFamily):
    def _create_dict(self, family_member):
        nodo = DestinoEntrante.get_nodo_ruta_entrante(family_member)
        externalurl = family_member.url if family_member.url is not None else ''
        longitud_id_esperado = ''
        if family_member.longitud_id_esperado is not None:
            longitud_id_esperado = family_member.longitud_id_esperado
        dict_identificador_cliente = {
            'NAME': family_member.nombre,
            'TYPE': family_member.tipo_interaccion,
            'EXTERNALURL': externalurl,
            'AUDIO': convert_audio_asterisk_path_astdb(family_member.audio.audio_asterisk),
            'LENGTH': longitud_id_esperado,
            'TIMEOUT': family_member.timeout,
            'RETRIES': family_member.intentos,
        }
        for opcion in nodo.destinos_siguientes.all():
            dst = "{0},{1}".format(
                opcion.destino_siguiente.tipo, opcion.destino_siguiente.object_id)
            if opcion.valor == IdentificadorCliente.DESTINO_MATCH:
                dict_identificador_cliente.update({'TRUEDST': dst})
            elif opcion.valor == IdentificadorCliente.DESTINO_NO_MATCH:
                dict_identificador_cliente.update({'FALSEDST': dst})
        return dict_identificador_cliente

    def _obtener_todos(self):
        """Obtengo todas las ValidacionFechaHora para generar family"""
        return IdentificadorCliente.objects.all()

    def _get_nombre_family(self, family_member):
        return "{0}:{1}".format(self.get_nombre_families(), family_member.id)

    def get_nombre_families(self):
        return "OML:CUSTOMERID"


class PausaFamily(AbstractRedisFamily):

    def _create_dict(self, pausa):

        dict_pausa = {
            'NAME': pausa.nombre,
        }
        return dict_pausa

    def _obtener_todos(self):
        """Obtener todas pausas"""
        return Pausa.objects.activas()

    def _get_nombre_family(self, family_member):
        return "{0}:{1}".format(self.get_nombre_families(), family_member.id)

    def get_nombre_families(self):
        return "OML:PAUSE"


class AmdConfFamily(AbstractRedisFamily):

    def _create_dict(self, amd_conf):

        dict_amd_conf = {
            'NAME': 'GLOBAL_AMD',
            'INITIAL_SILENCE': amd_conf.initial_silence,
            'GREETING': amd_conf.greeting,
            'AFTER_GREETING_SILENCE': amd_conf.after_greeting_silence,
            'TOTAL_ANALYSIS_TIME': amd_conf.total_analysis_time,
            'MIN_WORD_LENGTH': amd_conf.min_word_length,
            'BETWEEN_WORDS_SILENCE': amd_conf.between_words_silence,
            'MAXIMUM_NUMBER_OF_WORDS': amd_conf.maximum_number_of_words,
            'MAXIMUM_WORD_LENGTH': amd_conf.maximum_word_length,
            'SILENCE_THRESHOLD': amd_conf.silence_threshold,
        }
        return dict_amd_conf

    def _obtener_todos(self):
        """Obtener todas pausas"""
        return AmdConf.objects.all()

    def _get_nombre_family(self, family_member):
        return "{0}:{1}".format(self.get_nombre_families(), family_member.id)

    def get_nombre_families(self):
        return "OML:AMD_CONF"


class EsquemaGrabacionesFamily(AbstractRedisFamily):

    def _create_dict(self, esquema_grabaciones):

        dict_amd_conf = {
            'NAME': 'RECORDS_SCHEME',
            'ID_CONTACTO': str(esquema_grabaciones.id_contacto),
            'DATE': str(esquema_grabaciones.fecha),
            'TELEFONO_CONTACTO': str(esquema_grabaciones.telefono_contacto),
            'ID_CAMPANA': str(esquema_grabaciones.id_campana),
            'ID_EXTERNO_CONTACTO': str(esquema_grabaciones.id_externo_contacto),
            'ID_EXTERNO_CAMPANA': str(esquema_grabaciones.id_externo_campana),
            'ID_AGENTE': str(esquema_grabaciones.id_agente),
        }
        return dict_amd_conf

    def _obtener_todos(self):
        """Obtener todas pausas"""
        return EsquemaGrabaciones.objects.all()

    def _get_nombre_family(self, family_member):
        return "{0}:{1}".format(self.get_nombre_families(), family_member.id)

    def get_nombre_families(self):
        return "OML:RECORDS_SCHEME"


class TrunkFamily(AbstractRedisFamily):

    def _create_dict(self, trunk):

        dict_trunk = {
            'TECH': trunk.tecnologia_astdb,
            'NAME': trunk.nombre,
            'CHANNELS': trunk.canales_maximos,
            'CALLERID': trunk.caller_id if trunk.caller_id is not None else '',
        }

        return dict_trunk

    def _obtener_todos(self):
        """Obtengo todos los troncales sip para generar family"""
        return TroncalSIP.objects.all()

    def _get_nombre_family(self, family_member):
        return "{0}:{1}".format(self.get_nombre_families(), family_member.id)

    def get_nombre_families(self):
        return "OML:TRUNK"


class RutaEntranteFamily(AbstractRedisFamily):

    def _create_dict(self, ruta):

        dst = "{0},{1}".format(ruta.destino.tipo, ruta.destino.object_id)
        dict_ruta = {
            "NAME": ruta.nombre,
            "DST": dst,
            "ID": ruta.id,
            "LANG": ruta.idioma.paquete_idioma,
        }
        return dict_ruta

    def _obtener_todos(self):
        """Obtengo todas las rutas entrantes para generar family"""
        return RutaEntrante.objects.all()

    def _get_nombre_family(self, family_member):
        return "{0}:{1}".format(self.get_nombre_families(), family_member.telefono)

    def get_nombre_families(self):
        return "OML:INR"


class DestinoPersonalizadoFamily(AbstractRedisFamily):
    def _create_dict(self, family_member):
        nodo = DestinoEntrante.get_nodo_ruta_entrante(family_member)
        dict_destino_personalizado = {
            'NAME': family_member.nombre,
            'DST': family_member.custom_destination,
        }
        # sólo tendría un destino siguiente (FAILOVER)
        opcion_destino_failover = nodo.destinos_siguientes.first()
        dst = "{0},{1}".format(
            opcion_destino_failover.destino_siguiente.tipo,
            opcion_destino_failover.destino_siguiente.object_id)
        dict_destino_personalizado.update({'FAILOVER': dst})
        return dict_destino_personalizado

    def _obtener_todos(self):
        """Obtengo todas las ValidacionFechaHora para generar family"""
        return DestinoPersonalizado.objects.all()

    def _get_nombre_family(self, family_member):
        return "{0}:{1}".format(self.get_nombre_families(), family_member.id)

    def get_nombre_families(self):
        return "OML:CUSTOMDST"


class BlacklistFamily(object):
    BLACKLIST_KEY = 'OML:BLACKLIST'

    def __init__(self, redis_connection=None):
        self.redis_connection = redis_connection

    def get_redis_connection(self):
        try:
            if not self.redis_connection:
                self.redis_connection = create_redis_connection()
        except RedisError as e:
            raise e
        except ConnectionError as e:
            logger.exception(e)
            sys.exit(1)

    def regenerar_families(self, blacklist=None):
        self.get_redis_connection()
        self.redis_connection.delete(self.BLACKLIST_KEY)

        if blacklist is None:
            blacklist = Blacklist.objects.first()
            if blacklist is None:
                return

        # Armo batchs de tamaño manejable usando un iterator
        qs = blacklist.contactosblacklist.order_by('id').values_list(
            'telefono', flat=True).iterator(chunk_size=10000)

        pipeline = self.redis_connection.pipeline()
        batch = []
        batch_size = 10000

        for telefono in qs:
            batch.append(telefono)
            if len(batch) >= batch_size:
                pipeline.sadd(self.BLACKLIST_KEY, *batch)
                batch.clear()

        # Última carga
        if batch:
            pipeline.sadd(self.BLACKLIST_KEY, *batch)

        # Ejecutar todo en Redis
        pipeline.execute()

    def delete_family(self):
        self.get_redis_connection()
        self.redis_connection.delete(self.BLACKLIST_KEY)


class CampanasDeAgenteFamily(object):
    """ Mantiene información de a que campañas está asociado cada agente """

    def __init__(self, redis_connection=None) -> None:
        self.redis_connection = redis_connection

    def get_redis_connection(self):
        if not self.redis_connection:
            self.redis_connection = create_redis_connection()

    def get_agentes_keys(self):
        return 'OML:AGENT-CAMPAIGNS:'

    def get_agente_key(self, agente_id):
        return "{0}{1}".format(self.get_agentes_keys(), agente_id)

    def eliminar_datos_de_agentes(self):
        self.get_redis_connection()
        keys = self.redis_connection.keys(self.get_agentes_keys() + '*')
        if keys:
            self.redis_connection.delete(*keys)

    def eliminar_datos_de_agente(self, agente_id):
        self.get_redis_connection()
        key = self.get_agente_key(agente_id)
        self.redis_connection.delete(key)

    def regenerar_datos_de_agentes(self):
        self.eliminar_datos_de_agentes()
        self.registrar_campanas_para_agentes()

    def registrar_campanas_para_agentes(self):
        """ Registra Todas las campanas en todos los agentes """
        campanas_por_agente = {}
        for member in QueueMember.objects.all():
            agente_id = member.member.id
            campana_id = str(member.id_campana).split('_')[0]
            try:
                campanas_por_agente[agente_id].add(campana_id)
            except KeyError:
                campanas_por_agente[agente_id] = set((campana_id, ))
        for agente_id, campanas_ids in campanas_por_agente.items():
            self.registrar_campanas_a_agente(agente_id, campanas_ids)

    def registrar_campanas_a_agente(self, agente_id, campanas_ids):
        """ Registra N campanas ids a un agente """
        if not campanas_ids:
            return
        self.get_redis_connection()
        key = self.get_agente_key(agente_id)
        self.redis_connection.sadd(key, *campanas_ids)

    def registrar_agentes_en_campana(self, campana_id, agentes_ids):
        for agente_id in agentes_ids:
            self.registrar_agente_en_campana(campana_id, agente_id)

    def registrar_agente_en_campana(self, campana_id, agente_id):
        self.get_redis_connection()
        key = self.get_agente_key(agente_id)
        self.redis_connection.sadd(key, campana_id)

    def borrar_agente_de_campana(self, campana_id, agente_id):
        self.get_redis_connection()
        key = self.get_agente_key(agente_id)
        self.redis_connection.srem(key, campana_id)

    def borrar_agente_de_campanas(self, campanas_ids, agente_id):
        """ Elimina N campanas ids de un agente """
        self.get_redis_connection()
        key = self.get_agente_key(agente_id)
        self.redis_connection.srem(key, *campanas_ids)


class CampaignAgentsFamily(object):
    """ Mantiene información de que agentes están asociados a cada campaña.

    - OML:CAMPAIGN-AGENTS:{id}: SET de agent_ids (membership).
    - OML:CAMP:{id}:MEMBER-PENALTY: HASH agent_id → QueueMember.penalty (por membresía).
    """

    KEY_PREFIX = "OML:CAMPAIGN-AGENTS:{0}"
    PENALTY_KEY_PREFIX = "OML:CAMP:{0}:MEMBER-PENALTY"

    def __init__(self, redis_connection=None) -> None:
        self.redis_connection = redis_connection

    def _get_redis_connection(self):
        if not self.redis_connection:
            self.redis_connection = create_redis_connection()

    def _penalty_key(self, campana_id):
        return self.PENALTY_KEY_PREFIX.format(campana_id)

    def _create_families(self):
        self._get_redis_connection()
        queryset = QueueMember.objects.annotate(
            campana_id=models.Func(
                models.F("id_campana"),
                models.Value("_"),
                models.Value(1),
                function="split_part",
                output_field=models.IntegerField(),
            )
        ).values_list("campana_id", "member_id", "penalty")
        data = defaultdict(set)
        penalties_by_campana = defaultdict(dict)
        for campana_id, agente_id, penalty in queryset:
            data[self.KEY_PREFIX.format(campana_id)].add(agente_id)
            penalties_by_campana[campana_id][str(agente_id)] = int(penalty)
        for campana_id_key, agente_ids in data.items():
            self.redis_connection.sadd(campana_id_key, *agente_ids)
        for campana_id, mapping in penalties_by_campana.items():
            if mapping:
                self.redis_connection.hset(
                    self._penalty_key(campana_id), mapping=mapping)

    def _delete_families(self):
        self._get_redis_connection()
        pattern = self.KEY_PREFIX.format("*")
        keys = self.redis_connection.keys(pattern)
        if keys:
            self.redis_connection.delete(*keys)
        penalty_pattern = self.PENALTY_KEY_PREFIX.format("*")
        penalty_keys = self.redis_connection.keys(penalty_pattern)
        if penalty_keys:
            self.redis_connection.delete(*penalty_keys)

    def regenerar_families(self):
        self._delete_families()
        self._create_families()

    def eliminar_datos_de_agente(self, agent_id):
        self._get_redis_connection()
        pattern = self.KEY_PREFIX.format("*")
        keys = self.redis_connection.keys(pattern)
        for key in keys:
            self.redis_connection.srem(key, agent_id)
        penalty_pattern = self.PENALTY_KEY_PREFIX.format("*")
        penalty_keys = self.redis_connection.keys(penalty_pattern)
        for key in penalty_keys:
            self.redis_connection.hdel(key, agent_id)

    def borrar_agente_de_campana(self, campana_id, agente_id):
        self._get_redis_connection()
        key = self.KEY_PREFIX.format(campana_id)
        self.redis_connection.srem(key, agente_id)
        self.redis_connection.hdel(self._penalty_key(campana_id), agente_id)

    def registrar_agentes_en_campana(self, campana_id, agente_ids, penalties=None):
        """Registra agentes en la campaña.

        ``penalties`` es un dict opcional ``{agent_id: penalty}``. Si no se
        pasa, se proyecta penalty 0 para cada id en ``agente_ids``.
        """
        if penalties is not None:
            if not penalties:
                return
            agente_ids = list(penalties.keys())
            penalty_map = {
                str(agent_id): int(penalties.get(agent_id, 0))
                for agent_id in agente_ids
            }
        else:
            if not agente_ids:
                return
            agente_ids = list(agente_ids)
            penalty_map = {str(agent_id): 0 for agent_id in agente_ids}
        self._get_redis_connection()
        key = self.KEY_PREFIX.format(campana_id)
        self.redis_connection.sadd(key, *agente_ids)
        self.redis_connection.hset(self._penalty_key(campana_id), mapping=penalty_map)

    def registrar_campanas_a_agente(self, campana_ids, agente_id, penalty=0):
        self._get_redis_connection()
        for campana_id in campana_ids:
            key = self.KEY_PREFIX.format(campana_id)
            self.redis_connection.sadd(key, agente_id)
            self.redis_connection.hset(
                self._penalty_key(campana_id), str(agente_id), int(penalty))


class RegenerarAsteriskFamilysOML(object):
    """
    Regenera las Families en Asterisk para los objetos que no tienen un Sincronizador como los de
    configuracion_telefonia_app.regeneracion_configuracion_telefonia.AbstractConfiguracionAsterisk
    """

    def __init__(self):
        redis_connection = create_redis_connection()
        redis_calldata_connection = create_redis_connection(2)
        self.campana_family = CampanaFamily(redis_connection=redis_connection)
        self.press_one_family = PressOneFamily(redis_connection=redis_connection)
        self.agente_family = AgenteFamily(redis_connection=redis_connection)
        self.pausa_family = PausaFamily(redis_connection=redis_connection)
        self.blacklist_family = BlacklistFamily(redis_connection=redis_connection)
        # TODO: Separar datos de Redis pertinentes a Asterisk de los que no.
        self.campanas_de_agente_family = CampanasDeAgenteFamily(redis_connection=redis_connection)
        self.agentes_de_campana_family = CampaignAgentsFamily(redis_connection=redis_connection)
        self.call_data_generator = CallDataGenerator(redis_connection=redis_calldata_connection)
        self.disposition_cache = CampaignDispositionsCache(redis_calldata_connection)

    def regenerar_asterisk(self):
        self.campana_family.regenerar_families()
        self.press_one_family.regenerar_families()
        self.agente_family.regenerar_families()
        self.pausa_family.regenerar_families()
        self.blacklist_family.regenerar_families()
        self.campanas_de_agente_family.regenerar_datos_de_agentes()
        self.agentes_de_campana_family.regenerar_families()
        self.call_data_generator.regenerar()
        self.disposition_cache.regenerar()
