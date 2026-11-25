# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions

# This file is part of OMniLeads

from __future__ import unicode_literals

from io import BytesIO
from unittest.mock import MagicMock, patch

from ominicontacto_app.models import ANI_POOL_MAX, Campana, CampanaAni
from ominicontacto_app.services.campana_ani import CampanaAniError, CampanaAniService
from ominicontacto_app.tests.factories import CampanaFactory, QueueFactory
from ominicontacto_app.tests.utiles import OMLBaseTest


class CampanaAniServiceTest(OMLBaseTest):

    def setUp(self):
        super(CampanaAniServiceTest, self).setUp()
        self.campana = CampanaFactory(type=Campana.TYPE_DIALER)
        QueueFactory(campana=self.campana)
        self.service = CampanaAniService()

    def test_normalize_accepts_valid_numbers(self):
        self.assertEqual(self.service.normalize_numero(' +5491112345678 '), '+5491112345678')
        self.assertEqual(self.service.normalize_numero('541112345678'), '541112345678')

    def test_normalize_rejects_invalid_numbers(self):
        self.assertIsNone(self.service.normalize_numero('123'))  # too short
        self.assertIsNone(self.service.normalize_numero('abc1234567'))
        self.assertIsNone(self.service.normalize_numero(''))
        self.assertIsNone(self.service.normalize_numero(None))

    @patch('ominicontacto_app.services.campana_ani.create_redis_connection')
    def test_add_one_and_reject_duplicate(self, mock_redis_factory):
        redis = MagicMock()
        mock_redis_factory.return_value = redis
        ani = self.service.add_one(self.campana, '541112345678')
        self.assertEqual(ani.numero, '541112345678')
        self.assertEqual(CampanaAni.objects.filter(campana=self.campana).count(), 1)
        with self.assertRaises(CampanaAniError):
            self.service.add_one(self.campana, '541112345678')

    @patch('ominicontacto_app.services.campana_ani.create_redis_connection')
    def test_add_one_rejects_invalid(self, mock_redis_factory):
        with self.assertRaises(CampanaAniError):
            self.service.add_one(self.campana, '12')

    @patch('ominicontacto_app.services.campana_ani.create_redis_connection')
    def test_add_one_respects_max(self, mock_redis_factory):
        redis = MagicMock()
        mock_redis_factory.return_value = redis
        with patch.object(CampanaAniService, 'count', return_value=ANI_POOL_MAX):
            with self.assertRaises(CampanaAniError):
                self.service.add_one(self.campana, '541112345678')

    @patch('ominicontacto_app.services.campana_ani.create_redis_connection')
    def test_import_csv_appends_and_skips_duplicates_invalid(self, mock_redis_factory):
        redis = MagicMock()
        mock_redis_factory.return_value = redis
        self.service.add_one(self.campana, '541111111111')
        csv_content = b"ani\n541111111111\n541122222222\nbad\n541133333333\n12\n"
        stats = self.service.import_csv(self.campana, BytesIO(csv_content))
        self.assertEqual(stats['agregados'], 2)
        self.assertEqual(stats['duplicados'], 1)
        self.assertEqual(stats['invalidos'], 2)
        self.assertEqual(stats['rechazados_tope'], 0)
        numeros = set(
            CampanaAni.objects.filter(campana=self.campana).values_list('numero', flat=True)
        )
        self.assertEqual(numeros, {'541111111111', '541122222222', '541133333333'})

    @patch('ominicontacto_app.services.campana_ani.ANI_POOL_MAX', 3)
    @patch('ominicontacto_app.services.campana_ani.create_redis_connection')
    def test_import_csv_rejects_over_max(self, mock_redis_factory):
        redis = MagicMock()
        mock_redis_factory.return_value = redis
        CampanaAni.objects.create(campana=self.campana, numero='541111111111')
        CampanaAni.objects.create(campana=self.campana, numero='541122222222')
        csv_content = b"541133333333\n541144444444\n"
        stats = self.service.import_csv(self.campana, BytesIO(csv_content))
        self.assertEqual(stats['agregados'], 1)
        self.assertEqual(stats['rechazados_tope'], 1)
        self.assertEqual(CampanaAni.objects.filter(campana=self.campana).count(), 3)

    @patch('ominicontacto_app.services.campana_ani.create_redis_connection')
    def test_publish_redis_sets_list_and_anipool(self, mock_redis_factory):
        redis = MagicMock()
        mock_redis_factory.return_value = redis
        CampanaAni.objects.create(campana=self.campana, numero='541111111111')
        CampanaAni.objects.create(campana=self.campana, numero='541122222222')
        self.service.publish_redis(self.campana)
        camp_key = f'OML:CAMP:{self.campana.id}'
        list_key = f'{camp_key}:ANIS'
        redis.rpush.assert_called()
        redis.rename.assert_called()
        redis.hset.assert_called_with(camp_key, 'ANIPOOL', '1')
        # tmp key then rename to list_key
        rename_args = redis.rename.call_args[0]
        self.assertEqual(rename_args[1], list_key)

    @patch('ominicontacto_app.services.campana_ani.create_redis_connection')
    def test_publish_redis_clears_when_empty(self, mock_redis_factory):
        redis = MagicMock()
        mock_redis_factory.return_value = redis
        self.service.publish_redis(self.campana)
        camp_key = f'OML:CAMP:{self.campana.id}'
        redis.delete.assert_called_with(f'{camp_key}:ANIS')
        redis.hdel.assert_called_with(camp_key, 'ANIPOOL')

    @patch('ominicontacto_app.services.campana_ani.create_redis_connection')
    def test_clear_removes_all(self, mock_redis_factory):
        redis = MagicMock()
        mock_redis_factory.return_value = redis
        CampanaAni.objects.create(campana=self.campana, numero='541111111111')
        self.service.clear(self.campana)
        self.assertEqual(CampanaAni.objects.filter(campana=self.campana).count(), 0)

    def test_campana_family_includes_anipool_when_pool_exists(self):
        from ominicontacto_app.services.asterisk.redis_database import CampanaFamily
        CampanaAni.objects.create(campana=self.campana, numero='541111111111')
        family = CampanaFamily()
        data = family._create_dict(self.campana)
        self.assertEqual(data.get('ANIPOOL'), '1')

    def test_campana_family_omits_anipool_when_empty(self):
        from ominicontacto_app.services.asterisk.redis_database import CampanaFamily
        family = CampanaFamily()
        data = family._create_dict(self.campana)
        self.assertNotIn('ANIPOOL', data)
