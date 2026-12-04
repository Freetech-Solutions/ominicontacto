# -*- coding: utf-8 -*-

import os
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings

from orquestador_app.core.whatsapp.media_management import (
    MediaNoPermitida,
    meta_get_media_content,
    meta_get_media_template,
)


def _linea():
    linea = MagicMock()
    linea.numero = '549111'
    linea.proveedor.configuracion = {'access_token': 'tok'}
    return linea


def _abrir(ruta, modo='rb'):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    return open(ruta, modo)


def _respuesta(status=200, redirect=False, headers=None, payload=None, chunks=None):
    respuesta = MagicMock()
    respuesta.status_code = status
    respuesta.is_redirect = redirect
    respuesta.headers = headers or {}
    respuesta.json.return_value = payload or {}
    respuesta.iter_content.return_value = iter(chunks or [b'bin'])
    respuesta.raise_for_status.return_value = None
    return respuesta


class WhatsappMediaDownloadTests(SimpleTestCase):

    def test_no_descarga_un_host_ajeno(self):
        with patch(
            'orquestador_app.core.whatsapp.media_management.SesionSegura'
        ) as sesion:
            with self.assertRaises(MediaNoPermitida):
                meta_get_media_template(_linea(), 'https://evil.example/a.html')
        sesion.assert_not_called()

    def test_no_descarga_url_con_usuario(self):
        with patch(
            'orquestador_app.core.whatsapp.media_management.SesionSegura'
        ) as sesion:
            with self.assertRaises(MediaNoPermitida):
                meta_get_media_template(
                    _linea(), 'https://tok@lookaside.fbsbx.com/a.jpg')
        sesion.assert_not_called()

    def test_rechaza_html_de_plantilla(self):
        respuesta = _respuesta(headers={'Content-Type': 'text/html; charset=utf-8'})
        with patch(
            'orquestador_app.core.whatsapp.media_management.SesionSegura'
        ) as sesion:
            sesion.return_value.get.return_value = respuesta
            with self.assertRaises(MediaNoPermitida):
                meta_get_media_template(
                    _linea(), 'https://lookaside.fbsbx.com/adjunto')
        respuesta.iter_content.assert_not_called()

    def test_ignora_el_nombre_del_content_disposition(self):
        respuesta = _respuesta(
            headers={
                'Content-Type': 'image/jpeg',
                'Content-Disposition': 'attachment; filename="../../x.html"',
            },
            chunks=[b'\xff\xd8'],
        )
        with TemporaryDirectory() as tempdir:
            with patch(
                'orquestador_app.core.whatsapp.media_management.SesionSegura'
            ) as sesion, patch(
                'orquestador_app.core.whatsapp.media_management.default_storage.open',
                side_effect=_abrir,
            ), override_settings(MEDIA_ROOT=tempdir, MEDIA_URL='/media/'):
                sesion.return_value.get.return_value = respuesta
                nombre = meta_get_media_template(
                    _linea(), 'https://lookaside.fbsbx.com/adjunto')
            self.assertTrue(nombre.endswith('.jpg'))
            self.assertNotIn('/', nombre)
            self.assertNotIn('..', nombre)
            self.assertTrue(os.path.isfile(
                os.path.join(tempdir, 'archivos_whatsapp', nombre)))

    def test_no_sigue_un_redirect(self):
        respuesta = _respuesta(status=302, redirect=True)
        with patch(
            'orquestador_app.core.whatsapp.media_management.SesionSegura'
        ) as sesion:
            sesion.return_value.get.return_value = respuesta
            with self.assertRaises(MediaNoPermitida):
                meta_get_media_template(
                    _linea(), 'https://lookaside.fbsbx.com/adjunto')
        respuesta.iter_content.assert_not_called()

    def test_mensaje_html_no_se_guarda(self):
        meta = _respuesta(payload={
            'url': 'https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1',
            'mime_type': 'text/html',
            'id': '99',
        })
        with patch(
            'orquestador_app.core.whatsapp.media_management.SesionSegura'
        ) as sesion:
            sesion.return_value.get.return_value = meta
            with self.assertRaises(MediaNoPermitida):
                meta_get_media_content(
                    _linea(), 'document', {'document': {'id': '99'}})
        self.assertEqual(sesion.return_value.get.call_count, 1)

    def test_id_invalido_no_consulta_meta(self):
        with patch(
            'orquestador_app.core.whatsapp.media_management.SesionSegura'
        ) as sesion:
            vacio = meta_get_media_content(
                _linea(), 'document', {'document': {'id': '../x'}})
        self.assertEqual(vacio, {})
        sesion.assert_not_called()

    def test_imagen_entrante_guarda_extension_fija(self):
        meta = _respuesta(payload={
            'url': 'https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1',
            'mime_type': 'image/jpeg',
            'id': '99',
        })
        archivo = _respuesta(headers={'Content-Type': 'image/jpeg'}, chunks=[b'\xff\xd8'])
        with TemporaryDirectory() as tempdir:
            with patch(
                'orquestador_app.core.whatsapp.media_management.SesionSegura'
            ) as sesion, patch(
                'orquestador_app.core.whatsapp.media_management.default_storage.open',
                side_effect=_abrir,
            ), override_settings(MEDIA_ROOT=tempdir, MEDIA_URL='/media/'):
                sesion.return_value.get.side_effect = [meta, archivo]
                datos = meta_get_media_content(
                    _linea(), 'image', {'image': {'id': '99'}})
            self.assertEqual(datos['filename'], '99.jpg')
            self.assertTrue(os.path.isfile(
                os.path.join(tempdir, 'archivos_whatsapp', '99.jpg')))
            headers = sesion.return_value.get.call_args_list[1].kwargs['headers']
            self.assertEqual(headers['Authorization'], 'Bearer tok')
            self.assertEqual(
                sesion.return_value.get.call_args_list[1].args[0],
                'https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1',
            )
