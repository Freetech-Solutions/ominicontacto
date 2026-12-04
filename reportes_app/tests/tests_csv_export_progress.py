# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions

from __future__ import unicode_literals

from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from reportes_app.reportes.reporte_llamados_contactados_csv import (
    ExportacionCampanaCSV,
    ReporteCSV,
)


class ReporteCSVProgresoTests(SimpleTestCase):

    @patch.object(ReporteCSV, 'redis_connection', new_callable=MagicMock)
    def test_publicar_progreso_nunca_envia_100(self, redis_conn):
        ReporteCSV.publicar_progreso('key', 100)
        ReporteCSV.publicar_progreso('key', 150)
        calls = [c[0][1] for c in redis_conn.publish.call_args_list]
        self.assertEqual(calls, [99, 99])

    @patch.object(ReporteCSV, 'redis_connection', new_callable=MagicMock)
    @patch('reportes_app.reportes.reporte_llamados_contactados_csv.time.sleep')
    def test_publicar_completado_envia_100(self, _sleep, redis_conn):
        ReporteCSV.publicar_completado('key')
        redis_conn.publish.assert_called_once_with('key', 100)


class ExportacionCampanaCSVDescargaTests(SimpleTestCase):

    @patch(
        'reportes_app.reportes.reporte_llamados_contactados_csv.ArchivoDeReporteCsv'
    )
    def test_obtener_url_sin_archivo_retorna_none(self, mock_archivo_cls):
        mock_archivo = MagicMock()
        mock_archivo.ya_existe.return_value = False
        mock_archivo.ruta = '/tmp/missing.csv'
        mock_archivo_cls.return_value = mock_archivo
        campana = MagicMock()
        campana.nombre = 'CAMP'

        url = ExportacionCampanaCSV().obtener_url_reporte_csv_descargar(campana, 'contactados')
        self.assertIsNone(url)

    @patch(
        'reportes_app.reportes.reporte_llamados_contactados_csv.ArchivoDeReporteCsv'
    )
    def test_obtener_url_con_archivo_retorna_url(self, mock_archivo_cls):
        mock_archivo = MagicMock()
        mock_archivo.ya_existe.return_value = True
        mock_archivo.url_descarga = '/media/reporte_campana/1-contactados.csv'
        mock_archivo_cls.return_value = mock_archivo

        url = ExportacionCampanaCSV().obtener_url_reporte_csv_descargar(
            MagicMock(), 'contactados')
        self.assertEqual(url, '/media/reporte_campana/1-contactados.csv')
