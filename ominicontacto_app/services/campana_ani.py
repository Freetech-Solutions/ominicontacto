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

import codecs
import csv
import logging
import uuid

from django.db import IntegrityError, transaction
from django.utils.translation import gettext as _

from ominicontacto_app.models import ANI_NUMBER_REGEX, ANI_POOL_MAX, Campana, CampanaAni
from ominicontacto_app.services.redis.connection import create_redis_connection

logger = logging.getLogger(__name__)


class CampanaAniError(Exception):
    """Error de negocio al gestionar el pool de ANIs."""


class CampanaAniService(object):
    """Alta, baja, vaciado e importación CSV del pool de ANIs por campaña."""

    BATCH_SIZE = 500

    def normalize_numero(self, valor):
        if valor is None:
            return None
        numero = str(valor).strip()
        if not numero:
            return None
        if not ANI_NUMBER_REGEX.match(numero):
            return None
        return numero

    def count(self, campana):
        return CampanaAni.objects.filter(campana=campana).count()

    def publish_redis(self, campana, redis_connection=None):
        """Republica la lista Redis desde Postgres (orden por id)."""
        redis_connection = redis_connection or create_redis_connection()
        camp_key = f'OML:CAMP:{campana.id}'
        list_key = f'OML:CAMP:{campana.id}:ANIS'
        numeros = list(
            CampanaAni.objects.filter(campana=campana)
            .order_by('id')
            .values_list('numero', flat=True)
        )
        if not numeros:
            redis_connection.delete(list_key)
            redis_connection.hdel(camp_key, 'ANIPOOL')
            return

        tmp_key = f'{list_key}:TMP:{uuid.uuid4().hex}'
        try:
            for offset in range(0, len(numeros), self.BATCH_SIZE):
                batch = numeros[offset:offset + self.BATCH_SIZE]
                redis_connection.rpush(tmp_key, *batch)
            redis_connection.rename(tmp_key, list_key)
            redis_connection.hset(camp_key, 'ANIPOOL', '1')
        except Exception:
            redis_connection.delete(tmp_key)
            raise

    def add_one(self, campana, numero_raw):
        numero = self.normalize_numero(numero_raw)
        if not numero:
            raise CampanaAniError(_('Número ANI inválido.'))
        if self.count(campana) >= ANI_POOL_MAX:
            raise CampanaAniError(
                _('El pool de ANIs ya alcanzó el máximo de {0}.').format(ANI_POOL_MAX)
            )
        try:
            with transaction.atomic():
                ani = CampanaAni.objects.create(campana=campana, numero=numero)
        except IntegrityError:
            raise CampanaAniError(_('El número ANI ya existe en esta campaña.'))
        self.publish_redis(campana)
        return ani

    def remove_one(self, campana, ani_id):
        deleted, _ = CampanaAni.objects.filter(campana=campana, pk=ani_id).delete()
        if not deleted:
            raise CampanaAniError(_('El ANI indicado no existe.'))
        self.publish_redis(campana)

    def clear(self, campana):
        CampanaAni.objects.filter(campana=campana).delete()
        self.publish_redis(campana)

    def import_csv(self, campana, file_obj):
        """
        Suma ANIs desde CSV (primera columna). UTF-8, encabezado opcional.
        Retorna dict con agregados/duplicados/invalidos/rechazados_tope.
        """
        stats = {
            'agregados': 0,
            'duplicados': 0,
            'invalidos': 0,
            'rechazados_tope': 0,
        }
        existing = set(
            CampanaAni.objects.filter(campana=campana).values_list('numero', flat=True)
        )
        current_count = len(existing)
        to_create = []
        seen_in_file = set()

        text_stream = codecs.iterdecode(file_obj, 'utf-8', errors='ignore')
        reader = csv.reader(text_stream, skipinitialspace=True)
        for row_idx, row in enumerate(reader):
            if not row:
                continue
            raw = row[0]
            # Encabezado opcional en la primera fila
            if row_idx == 0 and raw and raw.strip().lower() in (
                    'ani', 'anis', 'numero', 'número', 'callerid', 'cid', 'telefono', 'teléfono'):
                continue
            numero = self.normalize_numero(raw)
            if not numero:
                stats['invalidos'] += 1
                continue
            if numero in existing or numero in seen_in_file:
                stats['duplicados'] += 1
                continue
            if current_count + len(to_create) >= ANI_POOL_MAX:
                stats['rechazados_tope'] += 1
                continue
            seen_in_file.add(numero)
            to_create.append(CampanaAni(campana=campana, numero=numero))

        if to_create:
            with transaction.atomic():
                CampanaAni.objects.bulk_create(to_create, ignore_conflicts=True)
            stats['agregados'] = len(to_create)
            self.publish_redis(campana)
        return stats

    @staticmethod
    def campana_soporta_pool(campana):
        return campana.type in (
            Campana.TYPE_DIALER,
            Campana.TYPE_MANUAL,
            Campana.TYPE_PREVIEW,
        )
