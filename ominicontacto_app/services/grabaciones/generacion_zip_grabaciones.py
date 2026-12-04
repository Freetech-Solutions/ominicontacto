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
Servicio para generar reporte csv de las reportes de los agentes
"""
from __future__ import unicode_literals

import os
import zipfile
from django.conf import settings
import redis
from math import ceil
import io
import csv
import logging

from api_app.services.storage_service import StorageService
from ominicontacto_app.models import Contacto
from ominicontacto_app.services.grabaciones.autorizacion import (
    obtener_interaccion_grabacion,
    parsear_filename_grabacion,
    path_zip_canonico,
)
from ominicontacto_app.services.redis.connection import create_redis_connection

logger = logging.getLogger(__name__)


def _datos_contacto_de_grabacion(rel_archivo):
    """
    Resuelve PII del contacto desde InteractionsSummary de la grabación.
    Ignora cualquier contacto_id enviado por el cliente.
    """
    parsed = parsear_filename_grabacion(rel_archivo)
    if parsed is None:
        return {}
    _, interaction_id = parsed
    interaction = obtener_interaccion_grabacion(interaction_id)
    if interaction is None or not interaction.customer_id or interaction.customer_id == -1:
        return {}
    try:
        contacto = Contacto.objects.get(pk=interaction.customer_id)
    except Contacto.DoesNotExist:
        return {}
    return contacto.obtener_datos()


class GeneracionZipGrabaciones:
    def __init__(self, listado_archivos, zip_path, key_task, username, mostrar_datos_contacto):
        self.listado_archivos = listado_archivos
        self.key_task = key_task
        self.username = username
        self.zip_path = zip_path
        self.mostrar_datos_contacto = mostrar_datos_contacto
        if not os.path.exists(self.zip_path):
            os.makedirs(self.zip_path, mode=0o755)
        self.zip_name = os.path.join(self.zip_path, self._generar_zip_name(self.username))

        self.redis_connection = create_redis_connection()

    def genera_zip(self):
        compression = zipfile.ZIP_DEFLATED
        zf = zipfile.ZipFile(self.zip_name, mode="w")
        in_memory_csv = io.StringIO()
        csv_writer = csv.writer(in_memory_csv)

        nombres_columnas = ['Fecha', 'Tipo de llamada', 'Teléfono cliente',
                            'Agente', 'Campaña', 'Calificación', 'Nombre grabación']
        if self.mostrar_datos_contacto:
            nombres_columnas.extend(['Agente Username', 'Datos de contacto'])

        csv_writer.writerows([nombres_columnas])
        progreso = 0
        cantidad_archivos = len(self.listado_archivos)
        self.redis_connection.publish(self.key_task, progreso)
        i = 1

        s3_handler = StorageService()

        for archivo in self.listado_archivos:
            obs = ''
            rel_archivo = (archivo.get('archivo') or '').lstrip('/')
            archivo_path = path_zip_canonico(rel_archivo)
            if archivo_path is None:
                logger.error('Path de grabación inválido para ZIP: %s', archivo.get('archivo'))
                obs = ' (ERROR EN DESCARGA)'
            else:
                s3_handler.download_file(rel_archivo, settings.SENDFILE_ROOT)
                try:
                    zf.write(archivo_path, rel_archivo, compress_type=compression)
                except Exception as e:
                    logger.error(f'Error guardando en ZIP {e.__str__()}')
                    obs = ' (ERROR EN DESCARGA)'

            progreso = ceil(i / cantidad_archivos * 100)
            self.redis_connection.publish(self.key_task, progreso)
            i += 1
            csv_line = [[
                archivo['fecha'],
                archivo['tipo_llamada'],
                archivo['telefono_cliente'],
                archivo['agente'],
                archivo['campana'],
                archivo['calificacion'],
                rel_archivo + obs
            ]]
            if self.mostrar_datos_contacto:
                datos_contacto = _datos_contacto_de_grabacion(rel_archivo)
                csv_line[0].extend([archivo.get('agente_username', ''), datos_contacto])
            csv_writer.writerows(csv_line)
        in_memory_csv.seek(0)
        zf.writestr('datos.csv', in_memory_csv.getvalue(), compress_type=compression)
        zf.close()

        self.redis_connection.publish(self.key_task, self._generar_zip_name(self.username))

    # En un futuro ver si es neesario generar un nombre acorde a un patrón
    def _generar_zip_name(self, username):
        return f'{username}-grabaciones.zip'
