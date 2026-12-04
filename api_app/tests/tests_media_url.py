# -*- coding: utf-8 -*-

import os
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth.models import AnonymousUser
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase
from django.test.utils import override_settings

from api_app.services.media_url import (
    build_public_media_url,
    build_signed_whatsapp_attachment_url,
    is_whatsapp_media_url,
    normalize_whatsapp_media_subpath,
    sign_outbound_whatsapp_attachment_content,
    sign_whatsapp_content_media_urls,
    sign_whatsapp_media_url,
    validate_whatsapp_media_signature,
)
from api_app.views.media import AuthenticatedMediaServeView, SignedWhatsappMediaView
from ominicontacto_app.permisos import PUBLIC_URL_NAMES, URL_PERMISOS_ALTERNATIVOS


def _mock_user(
    user_id=10,
    is_admin=False,
    is_agente=False,
    agente_id=None,
    permisos=(),
    campanas_asignadas=(),
):
    user = MagicMock()
    user.id = user_id
    user.is_authenticated = True
    user.is_superuser = False
    user.get_is_administrador.return_value = is_admin
    user.get_is_agente.return_value = is_agente
    user.tiene_permiso_oml.side_effect = lambda permiso: is_admin or permiso in permisos

    if is_agente:
        agente = MagicMock()
        agente.id = agente_id if agente_id is not None else user_id
        user.get_agente_profile.return_value = agente
        user.get_supervisor_profile.return_value = None
    else:
        user.get_agente_profile.return_value = None
        supervisor = MagicMock()
        qs = MagicMock()
        qs.filter.side_effect = lambda **kw: MagicMock(
            exists=MagicMock(return_value=kw.get('pk') in campanas_asignadas)
        )
        supervisor.campanas_asignadas.return_value = qs
        user.get_supervisor_profile.return_value = supervisor

    return user


class MediaUrlServiceTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    @override_settings(OML_PUBLIC_MEDIA_BASE_URL='https://media.example.test')
    def test_build_public_media_url_uses_configured_public_base_url(self):
        request = self.factory.get('/', HTTP_HOST='app.example.test')

        media_url = build_public_media_url(
            request, '/media/archivos_whatsapp/archivo.pdf')
        self.assertEqual(
            media_url,
            'https://media.example.test/media/archivos_whatsapp/archivo.pdf'
        )

    @override_settings(OML_PUBLIC_MEDIA_BASE_URL=None, ALLOWED_HOSTS=['app.example.test'])
    def test_build_public_media_url_falls_back_to_request_host(self):
        request = self.factory.get('/', HTTP_HOST='app.example.test')

        media_url = build_public_media_url(
            request, '/media/archivos_whatsapp/archivo.pdf')
        self.assertEqual(
            media_url,
            'http://app.example.test/media/archivos_whatsapp/archivo.pdf'
        )

    @override_settings(ALLOWED_HOSTS=['app.example.test'])
    def test_build_signed_whatsapp_attachment_url_adds_signature_and_expiration(self):
        request = self.factory.get('/', HTTP_HOST='app.example.test')
        media_url = build_signed_whatsapp_attachment_url(
            request, '/media/archivos_whatsapp/archivo.pdf'
        )
        parsed = urlparse(media_url)
        query = parse_qs(parsed.query)

        self.assertEqual(parsed.scheme, 'http')
        self.assertEqual(parsed.netloc, 'app.example.test')
        self.assertEqual(parsed.path, '/media/archivos_whatsapp/archivo.pdf')
        self.assertIn('expires', query)
        self.assertIn('signature', query)

    @override_settings(ALLOWED_HOSTS=['app.example.test'])
    def test_sign_outbound_whatsapp_attachment_content_replaces_media_urls(self):
        request = self.factory.get('/', HTTP_HOST='app.example.test')
        content = sign_outbound_whatsapp_attachment_content({
            'previewUrl': 'https://old-public-host/media/archivos_whatsapp/archivo.pdf',
            'originalUrl': '/media/archivos_whatsapp/archivo.pdf',
            'url': '/media/archivos_whatsapp/archivo.pdf',
        }, '/media/archivos_whatsapp/archivo.pdf', request=request)

        self.assertTrue(content['previewUrl'].startswith(
            'http://app.example.test/media/archivos_whatsapp/archivo.pdf?'
        ))
        self.assertTrue(content['originalUrl'].startswith(
            'http://app.example.test/media/archivos_whatsapp/archivo.pdf?'
        ))
        self.assertTrue(content['url'].startswith(
            'http://app.example.test/media/archivos_whatsapp/archivo.pdf?'
        ))

    @override_settings(OML_PUBLIC_MEDIA_BASE_URL=None, ALLOWED_HOSTS=['app.example.test'])
    def test_sign_whatsapp_content_media_urls_signs_inbound_and_nested_context(self):
        request = self.factory.get('/', HTTP_HOST='app.example.test')
        content = {
            'url': 'https://old-host/media/archivos_whatsapp/inbound_123.jpg',
            'previewUrl': '/media/archivos_whatsapp/inbound_123.jpg',
            'originalUrl': 'https://cdn.external.example/img.png',
            'context': {
                'previewUrl': '/media/archivos_whatsapp/quoted_456.pdf',
            },
        }
        signed = sign_whatsapp_content_media_urls(content, request=request)

        self.assertIn('signature=', signed['url'])
        self.assertIn('expires=', signed['url'])
        self.assertIn('signature=', signed['previewUrl'])
        # URLs externas ajenas a /media/archivos_whatsapp/ no se alteran
        self.assertEqual(signed['originalUrl'], 'https://cdn.external.example/img.png')
        self.assertIn('signature=', signed['context']['previewUrl'])

    def test_is_whatsapp_media_url_and_sign_whatsapp_media_url(self):
        self.assertTrue(is_whatsapp_media_url('/media/archivos_whatsapp/tpl.png'))
        self.assertTrue(is_whatsapp_media_url('https://oml.test/media/archivos_whatsapp/tpl.png'))
        self.assertFalse(is_whatsapp_media_url('/media/reporte_campana/1-r.csv'))
        self.assertFalse(is_whatsapp_media_url('https://cdn.meta.example/tpl.png'))
        self.assertEqual(
            sign_whatsapp_media_url('https://cdn.meta.example/tpl.png'),
            'https://cdn.meta.example/tpl.png',
        )
        signed = sign_whatsapp_media_url('/media/archivos_whatsapp/tpl.png')
        self.assertIn('signature=', signed)
        self.assertIn('expires=', signed)


class SignedWhatsappMediaViewTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_validate_whatsapp_media_signature_reports_expired_reason(self):
        with self.settings(OML_SIGNED_MEDIA_URL_EXPIRE_SECONDS=-1):
            signed_url = build_signed_whatsapp_attachment_url(
                None, '/media/archivos_whatsapp/archivo.txt'
            )
        parsed = urlparse(signed_url)
        request = self.factory.get('{}?{}'.format(parsed.path, parsed.query))

        is_valid, details = validate_whatsapp_media_signature(
            request, '/media/archivos_whatsapp/archivo.txt'
        )

        self.assertFalse(is_valid)
        self.assertEqual(details['reason'], 'expired')

    def test_signed_media_view_returns_file_when_signature_is_valid(self):
        with TemporaryDirectory() as tempdir:
            whatsapp_dir = os.path.join(tempdir, 'archivos_whatsapp')
            os.makedirs(whatsapp_dir)
            absolute_path = os.path.join(whatsapp_dir, 'archivo.txt')
            with open(absolute_path, 'wb') as media_file:
                media_file.write(b'contenido')

            with self.settings(MEDIA_ROOT=tempdir, OML_PUBLIC_MEDIA_BASE_URL=None):
                signed_url = build_signed_whatsapp_attachment_url(
                    None, '/media/archivos_whatsapp/archivo.txt'
                )
                parsed = urlparse(signed_url)
                request = self.factory.get('{}?{}'.format(parsed.path, parsed.query))

                response = SignedWhatsappMediaView.as_view()(request, path='archivo.txt')

            self.assertEqual(response.status_code, 200)
            self.assertEqual(b''.join(response.streaming_content), b'contenido')
            self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
            self.assertIn('attachment', response['Content-Disposition'])

    def test_signed_media_view_rejects_unsigned_requests_fail_closed(self):
        """Incluso archivos entrantes sin MensajeWhatsapp.file deben exigir firma."""
        with TemporaryDirectory() as tempdir:
            whatsapp_dir = os.path.join(tempdir, 'archivos_whatsapp')
            os.makedirs(whatsapp_dir)
            absolute_path = os.path.join(whatsapp_dir, 'inbound_media_id.jpg')
            with open(absolute_path, 'wb') as media_file:
                media_file.write(b'\xff\xd8')

            with self.settings(MEDIA_ROOT=tempdir):
                request = self.factory.get('/media/archivos_whatsapp/inbound_media_id.jpg')
                with self.assertLogs('api_app.views.media', level='WARNING') as logs:
                    response = SignedWhatsappMediaView.as_view()(
                        request, path='inbound_media_id.jpg'
                    )

            self.assertEqual(response.status_code, 403)
            self.assertIn('reason=missing_signature_params', logs.output[0])

    def test_html_no_se_ejecuta_en_el_origen(self):
        with TemporaryDirectory() as tempdir:
            whatsapp_dir = os.path.join(tempdir, 'archivos_whatsapp')
            os.makedirs(whatsapp_dir)
            with open(os.path.join(whatsapp_dir, 'nota.html'), 'wb') as media_file:
                media_file.write(b'<script>alert(1)</script>')

            with self.settings(MEDIA_ROOT=tempdir, OML_PUBLIC_MEDIA_BASE_URL=None):
                signed_url = build_signed_whatsapp_attachment_url(
                    None, '/media/archivos_whatsapp/nota.html'
                )
                parsed = urlparse(signed_url)
                request = self.factory.get('{}?{}'.format(parsed.path, parsed.query))
                response = SignedWhatsappMediaView.as_view()(request, path='nota.html')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/octet-stream')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertNotIn('text/html', response['Content-Type'])

    def test_imagen_se_sirve_inline_con_firma_valida(self):
        with TemporaryDirectory() as tempdir:
            whatsapp_dir = os.path.join(tempdir, 'archivos_whatsapp')
            os.makedirs(whatsapp_dir)
            with open(os.path.join(whatsapp_dir, 'foto.jpg'), 'wb') as media_file:
                media_file.write(b'\xff\xd8')

            with self.settings(MEDIA_ROOT=tempdir, OML_PUBLIC_MEDIA_BASE_URL=None):
                signed_url = build_signed_whatsapp_attachment_url(
                    None, '/media/archivos_whatsapp/foto.jpg'
                )
                parsed = urlparse(signed_url)
                request = self.factory.get('{}?{}'.format(parsed.path, parsed.query))
                response = SignedWhatsappMediaView.as_view()(request, path='foto.jpg')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertIn('inline', response['Content-Disposition'])

    def test_normalize_whatsapp_media_subpath_collapses_dot_segments(self):
        self.assertEqual(normalize_whatsapp_media_subpath('./archivo.pdf'), 'archivo.pdf')
        self.assertEqual(normalize_whatsapp_media_subpath('x/../archivo.pdf'), 'archivo.pdf')

    def test_normalize_whatsapp_media_subpath_rejects_escape(self):
        with self.assertRaises(ValueError):
            normalize_whatsapp_media_subpath('../reporte_campana/1.csv')
        with self.assertRaises(ValueError):
            normalize_whatsapp_media_subpath('/etc/passwd')

    def test_dot_segment_path_still_requires_signature(self):
        """./archivo no debe saltar el check de firma."""
        with TemporaryDirectory() as tempdir:
            whatsapp_dir = os.path.join(tempdir, 'archivos_whatsapp')
            os.makedirs(whatsapp_dir)
            with open(os.path.join(whatsapp_dir, 'archivo.txt'), 'wb') as media_file:
                media_file.write(b'contenido')

            with self.settings(MEDIA_ROOT=tempdir):
                request = self.factory.get('/media/archivos_whatsapp/./archivo.txt')
                with self.assertLogs('api_app.views.media', level='WARNING'):
                    response = SignedWhatsappMediaView.as_view()(
                        request, path='./archivo.txt'
                    )

            self.assertEqual(response.status_code, 403)

    def test_path_escape_to_other_media_returns_404(self):
        with TemporaryDirectory() as tempdir:
            os.makedirs(os.path.join(tempdir, 'archivos_whatsapp'))
            os.makedirs(os.path.join(tempdir, 'reporte_campana'))
            with open(os.path.join(tempdir, 'reporte_campana', '1.csv'), 'wb') as f:
                f.write(b'secret')

            with self.settings(MEDIA_ROOT=tempdir):
                request = self.factory.get(
                    '/media/archivos_whatsapp/../reporte_campana/1.csv'
                )
                with self.assertRaises(Http404):
                    SignedWhatsappMediaView.as_view()(
                        request, path='../reporte_campana/1.csv'
                    )


class AuthenticatedMediaServeViewTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def _request_media(self, tempdir, user, rel_path, content=b'dato'):
        full_path = os.path.join(tempdir, rel_path)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, 'wb') as media_file:
            media_file.write(content)
        request = self.factory.get('/media/{}'.format(rel_path))
        request.user = user
        with self.settings(MEDIA_ROOT=tempdir):
            return AuthenticatedMediaServeView.as_view()(request, path=rel_path)

    def test_media_serve_is_not_public_and_has_alternative_permissions(self):
        self.assertNotIn('media_serve', PUBLIC_URL_NAMES)
        self.assertIn('media_serve', URL_PERMISOS_ALTERNATIVOS)

    def test_anonymous_user_is_redirected_to_login(self):
        request = self.factory.get('/media/reporte_campana/1-reporte.csv')
        request.user = AnonymousUser()
        response = AuthenticatedMediaServeView.as_view()(
            request, path='reporte_campana/1-reporte.csv'
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_dot_prefix_whatsapp_path_delegates_to_signed_view(self):
        request = self.factory.get('/media/./archivos_whatsapp/archivo.txt')
        request.user = _mock_user(is_admin=True)
        mock_view = MagicMock(return_value=MagicMock(status_code=403))
        with patch(
            'api_app.views.media.SignedWhatsappMediaView.as_view',
            return_value=mock_view,
        ):
            AuthenticatedMediaServeView.as_view()(
                request, path='./archivos_whatsapp/archivo.txt'
            )
        mock_view.assert_called_once()
        _args, kwargs = mock_view.call_args
        self.assertEqual(kwargs.get('path'), 'archivo.txt')

    def test_archivos_importacion_always_denied_even_for_admin(self):
        admin = _mock_user(is_admin=True)
        with TemporaryDirectory() as tempdir:
            with self.assertLogs('api_app.views.media', level='WARNING'):
                response = self._request_media(
                    tempdir, admin, 'archivos_importacion/contactos_sensibles.csv'
                )
        self.assertEqual(response.status_code, 403)

    def test_unknown_dir_and_root_file_denied_even_for_admin(self):
        admin = _mock_user(is_admin=True)
        with TemporaryDirectory() as tempdir:
            with self.assertLogs('api_app.views.media', level='WARNING'):
                resp_unknown = self._request_media(
                    tempdir, admin, 'directorio_no_permitido/secreto.txt'
                )
            with self.assertLogs('api_app.views.media', level='WARNING'):
                resp_root = self._request_media(tempdir, admin, 'secreto.txt')
        self.assertEqual(resp_unknown.status_code, 403)
        self.assertEqual(resp_root.status_code, 403)

    def test_agente_only_accesses_own_reporte_agente_and_never_other_dirs(self):
        agente = _mock_user(
            user_id=7,
            is_agente=True,
            agente_id=7,
            permisos=('exporta_reporte_calificaciones', 'exporta_reporte_formularios'),
        )
        with TemporaryDirectory() as tempdir:
            ok_resp = self._request_media(
                tempdir, agente, 'reporte_agente/7-reporte_calificacion.csv', b'col1,col2'
            )
            self.assertEqual(ok_resp.status_code, 200)
            self.assertEqual(b''.join(ok_resp.streaming_content), b'col1,col2')
            self.assertEqual(ok_resp['X-Content-Type-Options'], 'nosniff')
            self.assertIn('attachment', ok_resp['Content-Disposition'])

            for forbidden_path in (
                'reporte_agente/8-reporte_calificacion.csv',
                'reporte_agente/2026-12-04-tiempos_agentes.csv',
                'reporte_campana/10-llamados_contactados.csv',
                'reporte_resultados_de_base_campana/10-resultados.csv',
                'reporte_centro_contacto/canalidades_por_campana_7_task1.csv',
                'reporte_agents_activity_v2/agents_activity_listado_7_task1.csv',
                'reporte_auditoria/auditoria.csv',
                'base_datos_contacto/1-contactos.csv',
                'audios_reproduccion/bienvenida.wav',
                'musicas_originales/hold.mp3',
            ):
                with self.assertLogs('api_app.views.media', level='WARNING'):
                    resp = self._request_media(tempdir, agente, forbidden_path)
                self.assertEqual(resp.status_code, 403, msg=forbidden_path)

    def test_supervisor_campaign_report_enforces_assigned_campaign(self):
        supervisor = _mock_user(
            user_id=20,
            permisos=('campana_reporte_grafico', 'reporte_de_resultados'),
            campanas_asignadas=(10,),
        )
        with TemporaryDirectory() as tempdir:
            resp_ok = self._request_media(
                tempdir, supervisor, 'reporte_campana/10-llamados_contactados.csv'
            )
            self.assertEqual(resp_ok.status_code, 200)
            resp_ok.close()

            resp_res_ok = self._request_media(
                tempdir, supervisor, 'reporte_resultados_de_base_campana/10-resultados.csv'
            )
            self.assertEqual(resp_res_ok.status_code, 200)
            resp_res_ok.close()

            with self.assertLogs('api_app.views.media', level='WARNING'):
                resp_other = self._request_media(
                    tempdir, supervisor, 'reporte_campana/99-llamados_contactados.csv'
                )
            self.assertEqual(resp_other.status_code, 403)

            with self.assertLogs('api_app.views.media', level='WARNING'):
                resp_res_other = self._request_media(
                    tempdir, supervisor, 'reporte_resultados_de_base_campana/99-resultados.csv'
                )
            self.assertEqual(resp_res_other.status_code, 403)

    def test_supervisor_user_scoped_reports_enforce_owner_user_id(self):
        supervisor = _mock_user(
            user_id=42,
            permisos=('reporte_centro_de_contacto', 'reportes_agents_activity_v2'),
        )
        with TemporaryDirectory() as tempdir:
            ok_cc = self._request_media(
                tempdir,
                supervisor,
                'reporte_centro_contacto/canalidades_por_campana_42_task_abc-1.csv',
            )
            self.assertEqual(ok_cc.status_code, 200)
            ok_cc.close()

            ok_act = self._request_media(
                tempdir,
                supervisor,
                'reporte_agents_activity_v2/agents_activity_listado_42_task_abc-1.csv',
            )
            self.assertEqual(ok_act.status_code, 200)
            ok_act.close()

            with self.assertLogs('api_app.views.media', level='WARNING'):
                forbid_cc = self._request_media(
                    tempdir,
                    supervisor,
                    'reporte_centro_contacto/canalidades_por_campana_99_task_abc-1.csv',
                )
            self.assertEqual(forbid_cc.status_code, 403)

            with self.assertLogs('api_app.views.media', level='WARNING'):
                forbid_act = self._request_media(
                    tempdir,
                    supervisor,
                    'reporte_agents_activity_v2/agents_activity_listado_99_task_abc-1.csv',
                )
            self.assertEqual(forbid_act.status_code, 403)

    def test_audios_and_playlists_require_permission_and_serve_inline_safe(self):
        sup_audio = _mock_user(
            user_id=30, permisos=('lista_archivo_audio', 'lista_playlist')
        )
        sup_sin_permiso = _mock_user(user_id=31, permisos=('campana_reporte_grafico',))
        with TemporaryDirectory() as tempdir:
            resp_wav = self._request_media(
                tempdir, sup_audio, 'audios_reproduccion/bienvenida.wav', b'RIFF'
            )
            self.assertEqual(resp_wav.status_code, 200)
            self.assertEqual(resp_wav['Content-Type'], 'audio/wav')
            self.assertEqual(resp_wav['X-Content-Type-Options'], 'nosniff')
            self.assertIn('inline', resp_wav['Content-Disposition'])
            resp_wav.close()

            resp_mp3 = self._request_media(
                tempdir, sup_audio, 'musicas_originales/hold.mp3', b'ID3'
            )
            self.assertEqual(resp_mp3.status_code, 200)
            self.assertEqual(resp_mp3['Content-Type'], 'audio/mpeg')
            self.assertIn('inline', resp_mp3['Content-Disposition'])
            resp_mp3.close()

            with self.assertLogs('api_app.views.media', level='WARNING'):
                forbid_wav = self._request_media(
                    tempdir, sup_sin_permiso, 'audios_reproduccion/bienvenida.wav'
                )
            self.assertEqual(forbid_wav.status_code, 403)

            with self.assertLogs('api_app.views.media', level='WARNING'):
                forbid_mp3 = self._request_media(
                    tempdir, sup_sin_permiso, 'musicas_originales/hold.mp3'
                )
            self.assertEqual(forbid_mp3.status_code, 403)

    def test_admin_can_access_authorized_report_and_contact_db_dirs(self):
        admin = _mock_user(user_id=1, is_admin=True)
        with TemporaryDirectory() as tempdir:
            for allowed_path in (
                'reporte_campana/99-llamados_contactados.csv',
                'reporte_centro_contacto/canalidades_por_campana_42_task1.csv',
                'reporte_agents_activity_v2/agents_activity_listado_42_task1.csv',
                'reporte_agente/7-reporte_calificacion.csv',
                'reporte_auditoria/auditoria.csv',
                'base_datos_contacto/1-bd.csv',
            ):
                resp = self._request_media(tempdir, admin, allowed_path)
                self.assertEqual(resp.status_code, 200, msg=allowed_path)
                resp.close()


class WhatsappMediaSerializationTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    @override_settings(OML_PUBLIC_MEDIA_BASE_URL=None, ALLOWED_HOSTS=['app.example.test'])
    def test_mensaje_list_serializer_signs_inbound_media_without_file_field(self):
        from whatsapp_app.api.v1.conversacion import MensajeListSerializer

        request = self.factory.get('/', HTTP_HOST='app.example.test')
        obj = MagicMock()
        obj.type = 'image'
        obj.file = None
        obj.content = {
            'url': 'https://old-host/media/archivos_whatsapp/inbound_abc.jpg',
            'previewUrl': '/media/archivos_whatsapp/inbound_abc.jpg',
            'originalUrl': '/media/archivos_whatsapp/inbound_abc.jpg',
            'caption': 'hola',
        }

        serializer = MensajeListSerializer(context={'request': request})
        result = serializer.get_content(obj)

        for key in ('url', 'previewUrl', 'originalUrl'):
            self.assertIn('/media/archivos_whatsapp/inbound_abc.jpg?', result[key])
            self.assertIn('signature=', result[key])
            self.assertIn('expires=', result[key])

    @override_settings(OML_PUBLIC_MEDIA_BASE_URL=None, ALLOWED_HOSTS=['app.example.test'])
    def test_template_whatsapp_list_serializer_signs_local_link_media(self):
        from whatsapp_app.api.v1.template_whatsapp import ListSerializer as TemplateListSerializer

        request = self.factory.get('/', HTTP_HOST='app.example.test')
        tpl = MagicMock()
        tpl.link_media = 'https://old-host/media/archivos_whatsapp/template_banner.png'

        serializer = TemplateListSerializer(context={'request': request})
        signed_url = serializer.get_link_media(tpl)

        self.assertIn('/media/archivos_whatsapp/template_banner.png?', signed_url)
        self.assertIn('signature=', signed_url)
        self.assertIn('expires=', signed_url)
