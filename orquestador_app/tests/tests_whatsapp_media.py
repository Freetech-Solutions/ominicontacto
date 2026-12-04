# -*- coding: utf-8 -*-

import asyncio
import os
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, MagicMock, patch

from django.test import SimpleTestCase, override_settings

from orquestador_app.core.whatsapp.media_management import (
    MediaNoPermitida,
    gupshup_get_media_content,
    gupshup_get_media_template,
    meta_get_media_content,
    meta_get_media_template,
)
from orquestador_app.core.whatsapp.message_handler import handle_gupshup_message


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


class GupshupMediaDownloadTests(SimpleTestCase):

    def _linea_gupshup(self):
        linea = MagicMock()
        linea.id = 42
        linea.configuracion = {'app_id': 'gs-app-1'}
        linea.proveedor.configuracion = {'api_key': 'gs-api-key'}
        return linea

    def test_gupshup_rechaza_host_ajeno(self):
        with patch(
            'orquestador_app.core.whatsapp.media_management.SesionSegura'
        ) as sesion:
            with self.assertRaises(MediaNoPermitida):
                gupshup_get_media_content(
                    self._linea_gupshup(),
                    'image',
                    {'url': 'https://evil.example/xss.html', 'contentType': 'image/jpeg'},
                )
        sesion.assert_not_called()

    def test_gupshup_rechaza_credenciales_y_puerto_en_url(self):
        with patch(
            'orquestador_app.core.whatsapp.media_management.SesionSegura'
        ) as sesion:
            with self.assertRaises(MediaNoPermitida):
                gupshup_get_media_content(
                    self._linea_gupshup(),
                    'image',
                    {'url': 'https://user@filemanager.gupshup.io/wa/a/wa/media/1'},
                )
            with self.assertRaises(MediaNoPermitida):
                gupshup_get_media_content(
                    self._linea_gupshup(),
                    'image',
                    {'url': 'https://filemanager.gupshup.io:8443/wa/a/wa/media/1'},
                )
        sesion.assert_not_called()

    def test_gupshup_rechaza_redirect_y_html(self):
        redirect_resp = _respuesta(status=302, redirect=True)
        with patch(
            'orquestador_app.core.whatsapp.media_management.SesionSegura'
        ) as sesion:
            sesion.return_value.get.return_value = redirect_resp
            with self.assertRaises(MediaNoPermitida):
                gupshup_get_media_content(
                    self._linea_gupshup(),
                    'image',
                    {'url': 'https://filemanager.gupshup.io/wa/a/wa/media/1'},
                )
        redirect_resp.iter_content.assert_not_called()

        html_resp = _respuesta(headers={'Content-Type': 'text/html; charset=utf-8'})
        with patch(
            'orquestador_app.core.whatsapp.media_management.SesionSegura'
        ) as sesion:
            sesion.return_value.get.return_value = html_resp
            with self.assertRaises(MediaNoPermitida):
                gupshup_get_media_content(
                    self._linea_gupshup(),
                    'document',
                    {'url': 'https://filemanager.gupshup.io/wa/a/wa/media/2'},
                )
        html_resp.iter_content.assert_not_called()

    def test_gupshup_descarga_y_guarda_local_con_nombre_de_servidor(self):
        archivo = _respuesta(
            headers={'Content-Type': 'image/jpeg'},
            chunks=[b'\xff\xd8\xff'],
        )
        with TemporaryDirectory() as tempdir:
            with patch(
                'orquestador_app.core.whatsapp.media_management.SesionSegura'
            ) as sesion, patch(
                'orquestador_app.core.whatsapp.media_management.default_storage.open',
                side_effect=_abrir,
            ), override_settings(MEDIA_ROOT=tempdir, MEDIA_URL='/media/'):
                sesion.return_value.get.return_value = archivo
                datos = gupshup_get_media_content(
                    self._linea_gupshup(),
                    'image',
                    {
                        'url': 'https://filemanager.gupshup.io/wa/gs-app-1/wa/media/99?download=false',
                        'contentType': 'image/jpeg',
                        'name': '../../evil.html',
                        'caption': 'comprobante',
                    },
                )
            self.assertTrue(datos['filename'].startswith('gs-'))
            self.assertTrue(datos['filename'].endswith('.jpg'))
            self.assertNotIn('..', datos['filename'])
            self.assertEqual(
                datos['url'], '/media/archivos_whatsapp/' + datos['filename']
            )
            self.assertEqual(datos['previewUrl'], datos['url'])
            self.assertEqual(datos['originalUrl'], datos['url'])
            self.assertEqual(datos['caption'], 'comprobante')
            self.assertTrue(os.path.isfile(
                os.path.join(tempdir, 'archivos_whatsapp', datos['filename'])
            ))

    def test_gupshup_template_descarga_local_y_rechaza_svg(self):
        svg_resp = _respuesta(headers={'Content-Type': 'image/svg+xml'})
        with patch(
            'orquestador_app.core.whatsapp.media_management.SesionSegura'
        ) as sesion:
            sesion.return_value.get.return_value = svg_resp
            with self.assertRaises(MediaNoPermitida):
                gupshup_get_media_template(
                    self._linea_gupshup(),
                    'https://filemanager.gupshup.io/wa/gs-app-1/wa/media/tpl1',
                )

        png_resp = _respuesta(headers={'Content-Type': 'image/png'}, chunks=[b'\x89PNG'])
        with TemporaryDirectory() as tempdir:
            with patch(
                'orquestador_app.core.whatsapp.media_management.SesionSegura'
            ) as sesion, patch(
                'orquestador_app.core.whatsapp.media_management.default_storage.open',
                side_effect=_abrir,
            ), override_settings(MEDIA_ROOT=tempdir, MEDIA_URL='/media/'):
                sesion.return_value.get.return_value = png_resp
                nombre = gupshup_get_media_template(
                    self._linea_gupshup(),
                    'https://filemanager.gupshup.io/wa/gs-app-1/wa/media/tpl2',
                )
            self.assertTrue(nombre.startswith('gs-tpl-'))
            self.assertTrue(nombre.endswith('.png'))

    def test_handle_gupshup_message_no_persiste_url_externa_y_descarta_media_invalida(self):
        linea = self._linea_gupshup()
        evento_valido = {
            'timestamp': 1700000000000,
            'type': 'message',
            'payload': {
                'id': 'gs-msg-1',
                'source': '5491112345678',
                'type': 'file',
                'sender': {'name': 'Cliente'},
                'payload': {
                    'url': 'https://filemanager.gupshup.io/wa/gs-app-1/wa/media/abc',
                    'contentType': 'application/pdf',
                    'caption': 'factura',
                },
            },
        }
        pdf_resp = _respuesta(
            headers={'Content-Type': 'application/pdf'}, chunks=[b'%PDF-1.4']
        )
        with TemporaryDirectory() as tempdir:
            with patch(
                'orquestador_app.core.whatsapp.media_management.SesionSegura'
            ) as sesion, patch(
                'orquestador_app.core.whatsapp.media_management.default_storage.open',
                side_effect=_abrir,
            ), patch(
                'orquestador_app.core.whatsapp.message_handler.inbound_chat_event',
                new_callable=AsyncMock,
            ) as mock_inbound, override_settings(MEDIA_ROOT=tempdir, MEDIA_URL='/media/'):
                sesion.return_value.get.return_value = pdf_resp
                asyncio.run(handle_gupshup_message(linea, evento_valido))

            mock_inbound.assert_awaited_once()
            persisted_content = mock_inbound.await_args.args[4]
            self.assertTrue(
                persisted_content['url'].startswith('/media/archivos_whatsapp/gs-')
            )
            self.assertNotIn('gupshup.io', persisted_content['url'])
            self.assertEqual(persisted_content['caption'], 'factura')

        evento_malicioso = {
            'timestamp': 1700000000000,
            'type': 'message',
            'payload': {
                'id': 'gs-msg-2',
                'source': '5491112345678',
                'type': 'image',
                'sender': {'name': 'Atacante'},
                'payload': {
                    'url': 'https://evil.attacker.example/payload.html',
                    'contentType': 'text/html',
                },
            },
        }
        with patch(
            'orquestador_app.core.whatsapp.message_handler.inbound_chat_event',
            new_callable=AsyncMock,
        ) as mock_inbound:
            asyncio.run(handle_gupshup_message(linea, evento_malicioso))
            mock_inbound.assert_not_awaited()
