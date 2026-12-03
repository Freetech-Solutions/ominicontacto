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
task_id de las exportaciones CSV del reporte de centro de contacto y de agents activity v2.

El task_id lo genera el navegador. Para que dos usuarios no puedan ver ni pisar la tarea del
otro, el backend lo separa siempre por usuario:

- canal de progreso en Redis: OML:STATUS_CSV_REPORT:<CLAVE>:<user_id>:<task_id>
- archivo CSV: <prefijo>_<user_id>_<task_id>.csv, que solo se resuelve con el usuario de la
  sesión al descargar.
"""
import re

TASK_ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}$')


def task_id_valido(task_id):
    """ Solo letras, dígitos, '_' y '-': se usa en claves de Redis y en nombres de archivo """
    return isinstance(task_id, str) and bool(TASK_ID_RE.match(task_id))


def id_archivo(user_id, task_id):
    """ Identificador del archivo de la tarea, separado por usuario """
    return '{0}_{1}'.format(int(user_id), task_id)
