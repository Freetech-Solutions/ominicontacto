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
OML-3494 (2.x): recorte de streams de supervisión de RedisGears.

En 2.x esta migración daba de baja los eventos de supervisión registrados en RedisGears y
vaciaba los streams de supervisores. En 3.0 la supervisión no usa RedisGears: el vaciado y
la depuración de suscripciones los hace SupervisionStreamService al registrar cada stream y
en reconciliar_streams_membership. La migración se conserva, sin operaciones, para que el
grafo de migraciones sea el mismo en instalaciones que vienen de 2.x (donde ya fue aplicada).
"""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = []

    operations = []
