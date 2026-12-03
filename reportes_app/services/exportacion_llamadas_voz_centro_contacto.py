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

"""
Servicio para exportar la tabla "Llamadas de voz por campaña" (Ingresos/Voz) del reporte
centro de contacto a CSV. Usa Redis para notificar progreso vía WebSocket.
"""

from __future__ import unicode_literals

import csv
import logging
import os

import redis

from django.conf import settings
from django.utils.encoding import force_str
from django.utils.translation import gettext as _

logger = logging.getLogger(__name__)

DIRECTORIO_REPORTE = 'reporte_centro_contacto'
PREFIJO_ARCHIVO = 'llamadas_voz_por_campana'
KEY_TASK_TEMPLATE = 'OML:STATUS_CSV_REPORT:LLAMADAS_VOZ_CC:{user_id}:{task_id}'


def _to_str(value):
    if value is None:
        return ''
    return force_str(value)


def _format_seconds(value):
    """Formato de segundos para CSV (equivalente a format_seconds_int en template)."""
    if value is None:
        return ''
    try:
        sec = int(round(float(value)))
        return str(sec)
    except (TypeError, ValueError):
        return ''


def generar_csv_llamadas_voz_centro_contacto(
    key_task,
    task_id,
    start_date=None,
    end_date=None,
    allowed_campaigns=None,
    visible_campaigns=None,
    allowed_agent_ids=None,
    customer_id=None,
    address_query=None,
    callid=None,
    hora_desde=None,
    hora_hasta=None,
    duracion_agente_min=None,
    duracion_bot_min=None,
):
    """
    Genera el archivo CSV de Llamadas de voz por campaña (Ingresos) y publica
    progreso en Redis (0 y 100). key_task debe ser OML:STATUS_CSV_REPORT:LLAMADAS_VOZ_CC:{user_id}:{task_id}.  # noqa: E501
    """
    from api_app.views.reports_centro_contacto import obtener_llamadas_por_campana

    redis_conn = redis.Redis(
        host=settings.REDIS_HOSTNAME,
        port=settings.CONSTANCE_REDIS_CONNECTION['port'],
        decode_responses=True,
    )

    try:
        redis_conn.publish(key_task, 0)
    except Exception as e:
        logger.warning("Redis publish(0) llamadas voz CC: %s", e)

    try:
        rows = obtener_llamadas_por_campana(
            start_date=start_date,
            end_date=end_date,
            allowed_campaigns=allowed_campaigns,
            visible_campaigns=visible_campaigns,
            allowed_agent_ids=allowed_agent_ids,
            customer_id=customer_id,
            address_query=address_query,
            callid=callid,
            direction_filter='INBOUND',
            channel_filter='VOICE',
            hora_desde=hora_desde,
            hora_hasta=hora_hasta,
            duracion_agente_min=duracion_agente_min,
            duracion_bot_min=duracion_bot_min,
        )
    except Exception as e:
        logger.exception("Error obteniendo llamadas de voz por campaña: %s", e)
        try:
            redis_conn.publish(key_task, 100)
        except Exception:
            pass
        return

    totals = None
    if rows:
        total_received = sum(r['received'] for r in rows)
        total_effective_received = sum(r.get('effective_received', r['received']) for r in rows)
        total_answered = sum(r['answered'] for r in rows)
        total_expired = sum(r['expired'] for r in rows)
        total_abandoned = sum(r['abandoned'] for r in rows)
        total_transfer_in_count = sum(r.get('transfer_in_count', 0) for r in rows)
        total_transfer_out_count = sum(r.get('transfer_out_count', 0) for r in rows)
        total_overflow_in_count = sum(r.get('overflow_in_count', 0) for r in rows)
        total_overflow_out_count = sum(r.get('overflow_out_count', 0) for r in rows)
        total_overflow_dialplan_out_count = sum(
            r.get('overflow_dialplan_out_count', 0) for r in rows
        )
        pct_answered = (
            (100.0 * total_answered / total_effective_received)
            if total_effective_received else 0.0
        )
        pct_expired = (
            (100.0 * total_expired / total_effective_received)
            if total_effective_received else 0.0
        )
        pct_abandoned = (
            (100.0 * total_abandoned / total_effective_received)
            if total_effective_received else 0.0
        )
        totals = {
            'received': total_received,
            'answered': total_answered,
            'expired': total_expired,
            'abandoned': total_abandoned,
            'transfer_in_count': total_transfer_in_count,
            'transfer_out_count': total_transfer_out_count,
            'overflow_in_count': total_overflow_in_count,
            'overflow_out_count': total_overflow_out_count,
            'overflow_dialplan_out_count': total_overflow_dialplan_out_count,
            'pct_answered': round(pct_answered, 2),
            'pct_expired': round(pct_expired, 2),
            'pct_abandoned': round(pct_abandoned, 2),
        }

    dir_abs = os.path.join(settings.MEDIA_ROOT, DIRECTORIO_REPORTE)
    if not os.path.exists(dir_abs):
        os.makedirs(dir_abs, mode=0o755)
    filename = '{0}_{1}.csv'.format(PREFIJO_ARCHIVO, task_id)
    ruta = os.path.join(dir_abs, filename)

    header = [
        _('Campaña'),
        _('Recibidas'),
        _('Respondidas'),
        _('Expiradas'),
        _('Abandonadas'),
        _('Transfer In'),
        _('Transfer Out'),
        _('Desborde In'),
        _('Desborde Out'),
        _('Desborde Dialplan'),
        _('Espera prom.'),
        _('Habla prom.'),
        _('% Respondidas'),
        _('% Expiradas'),
        _('% Abandonadas'),
    ]

    with open(ruta, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for row in rows:
            writer.writerow([
                _to_str(row.get('campaign_name')),
                _to_str(row.get('received')),
                _to_str(row.get('answered')),
                _to_str(row.get('expired')),
                _to_str(row.get('abandoned')),
                _to_str(row.get('transfer_in_count', 0)),
                _to_str(row.get('transfer_out_count', 0)),
                _to_str(row.get('overflow_in_count', 0)),
                _to_str(row.get('overflow_out_count', 0)),
                _to_str(row.get('overflow_dialplan_out_count', 0)),
                _format_seconds(row.get('avg_wait_seconds')),
                _format_seconds(row.get('avg_talk_seconds')),
                _to_str(row.get('pct_answered')),
                _to_str(row.get('pct_expired')),
                _to_str(row.get('pct_abandoned')),
            ])
        if totals:
            writer.writerow([
                _('Total'),
                _to_str(totals.get('received')),
                _to_str(totals.get('answered')),
                _to_str(totals.get('expired')),
                _to_str(totals.get('abandoned')),
                _to_str(totals.get('transfer_in_count')),
                _to_str(totals.get('transfer_out_count')),
                _to_str(totals.get('overflow_in_count')),
                _to_str(totals.get('overflow_out_count')),
                _to_str(totals.get('overflow_dialplan_out_count')),
                '',  # Espera prom. total
                '',  # Habla prom. total
                _to_str(totals.get('pct_answered')),
                _to_str(totals.get('pct_expired')),
                _to_str(totals.get('pct_abandoned')),
            ])

    try:
        redis_conn.publish(key_task, 100)
    except Exception as e:
        logger.warning("Redis publish(100) llamadas voz CC: %s", e)


def obtener_url_descarga_llamadas_voz(task_id):
    """
    Retorna la URL relativa a MEDIA_URL del CSV generado para task_id,
    o None si no existe.
    """
    filename = '{0}_{1}.csv'.format(PREFIJO_ARCHIVO, task_id)
    ruta = os.path.join(settings.MEDIA_ROOT, DIRECTORIO_REPORTE, filename)
    if os.path.exists(ruta):
        return os.path.join(settings.MEDIA_URL, DIRECTORIO_REPORTE, filename)
    return None
