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

from collections import ChainMap
from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.contrib.auth.models import Permission
from django.db import models


class PermisoOMLManager(models.Manager):
    def get_queryset(self):
        return super(PermisoOMLManager, self).\
            get_queryset().filter(content_type__model='permiso_oml')


class PermisoOML(Permission):
    """No esta asociado a ningun Model"""

    objects = PermisoOMLManager()

    class Meta:
        proxy = True
        verbose_name = "permiso_oml"
        app_label = "permiso_oml"

    def save(self, *args, **kwargs):
        ct, created = ContentType.objects.get_or_create(
            model=self._meta.verbose_name, app_label=self._meta.app_label,
        )
        self.content_type = ct
        super(PermisoOML, self).save(*args, **kwargs)

    @property
    def descripcion(self):
        return DESCRIPCIONES.get(self.codename, self.codename)

    @property
    def version(self):
        return VERSIONES.get(self.codename, '1.0.0')

    def __str__(self):
        return self.codename


def cargar_descripciones():
    # Iterar por todas las apps instaladas.
    descripciones_de_apps = []
    for app in apps.get_app_configs():
        if hasattr(app, 'descripciones'):
            descripciones_de_apps.append(app.descripciones)
    return dict(ChainMap(*descripciones_de_apps))


def cargar_descripciones_y_versiones():
    # Iterar por todas las apps instaladas.
    descripciones = {}
    versiones = {}
    for app in apps.get_app_configs():
        if hasattr(app, 'informacion_de_permisos'):
            for nombre, informacion in app.informacion_de_permisos.items():
                descripciones[nombre] = informacion.get('descripcion', nombre)
                versiones[nombre] = informacion.get('version', '1.0.0')
    return descripciones, versiones


DESCRIPCIONES, VERSIONES = cargar_descripciones_y_versiones()


# URLs accesibles con permisos alternativos (misma regla en middleware y DRF).
URL_PERMISOS_ALTERNATIVOS = {
    'api_interaction_transfers_centro_contacto': ('grabacion_buscar',),
    # Endpoints JSON y sub-vistas del Panel General de supervisión.
    'supervision_contact_center_campaign': ('supervision_contact_center',),
    'supervision_contact_center_data': ('supervision_contact_center',),
    'supervision_contact_center_agentes': ('supervision_contact_center',),
    'supervision_contact_center_agentes_lista': ('supervision_contact_center',),
    'supervision_contact_center_bots_campana': ('supervision_contact_center',),
    'supervision_contact_center_llamadas': ('supervision_contact_center',),
    # Endpoint JSON de llamadas de voicebot en Supervisión de Agentes.
    'supervision_voicebot_llamadas': ('supervision_agentes',),
    # Panel Dialer reutiliza el permiso de Panel General (sin ítem de menú propio).
    'supervision_panel_dialer': ('supervision_contact_center',),
    'supervision_panel_dialer_campaign': ('supervision_contact_center',),
    'supervision_panel_dialer_estado': ('supervision_contact_center',),
    # APIs JSON del reporte de centro de contacto (pantalla reporte_centro_de_contacto).
    'api_reporte_centro_de_contacto': ('reporte_centro_de_contacto',),
    'api_reporte_omnichannel_share': ('reporte_centro_de_contacto',),
    # Spy / 3-way / hangup voicebot de supervisión reutilizan el permiso de acción sobre agente.
    'api_call_spy': ('api_accion_sobre_agente',),
    'api_three_way_conf': ('api_accion_sobre_agente',),
    'api_call_voicebot_hangup': ('api_accion_sobre_agente',),
    # Consola de agente v2 reutiliza el permiso de agente_dashboard.
    'agente_dashboard_v2': ('agente_dashboard',),
    # API JSON consumida por la pantalla reportes_agents_activity_v2.
    'agents_kpis_v2': ('reportes_agents_activity_v2',),
    # Sub-endpoints de campañas y horarios de configuración de cuentas Instagram.
    'instagram:account-campaigns-list': ('instagram:account-configuration-list',),
    'instagram:account-schedules-list': ('instagram:account-configuration-list',),
    # Descarga de archivos en MEDIA_ROOT (la vista aplica además control por prefijo y objeto).
    'media_serve': (
        'campana_reporte_grafico',
        'campana_reporte_grafico_pdf',
        'reporte_de_resultados',
        'reporte_centro_de_contacto',
        'reportes_agents_activity_v2',
        'reportes_agentes_exporta',
        'exporta_reporte_calificaciones',
        'exporta_reporte_formularios',
        'buscar_auditorias_gestion',
        'lista_base_datos_contacto',
        'lista_archivo_audio',
        'edita_archivo_audio',
        'lista_playlist',
        'editar_playlist',
    ),
}


# Política de permisos sobre URLs: Deny-by-Default.
# Toda URL a la que accede un usuario autenticado debe estar registrada como PermisoOML
# (ver `configuraciones_de_permisos` de cada AppConfig) y el usuario debe tener ese permiso.
# Las únicas excepciones son las URLs de esta lista blanca, que debe mantenerse mínima.
# Se compara contra el nombre completo de la URL (con namespace, si lo tuviera).
PUBLIC_URL_NAMES = frozenset([
    # Autenticación y navegación común a todos los roles
    'index',
    'login',
    'logout',
    'acerca',
    'view_blanco',
    'javascript-catalog',
    'set_language',
    # Identidad del usuario para el frontend webui (lo usan todas sus pantallas)
    'email:api:v1:self-login',
    'email:api:v1:self-payload',
    # Endpoints sin usuario OML o con autenticación propia (firma, token, AllowAny)
    'api_login',
    'api_notify_attended_multinum_call',  # secret interno (X-OML-INTERNAL-SECRET)
    'api_notify_call_blocked',  # secret interno (X-OML-INTERNAL-SECRET)
    'api_press_one_tts',  # secret interno (X-OML-INTERNAL-SECRET)
    'api_press_one_tts_cleanup',  # secret interno (X-OML-INTERNAL-SECRET)
    'api_press_one_respuesta',  # secret interno (X-OML-INTERNAL-SECRET)
    'signed_whatsapp_media',
    'webhook-meta',
    'webhook-gupshup',
    'webhook-facebook-messenger',
    'webhook-instagram',
    'confirmar_turno',
    'cancelar_turno',
    # Vistas de django-defender bajo /admin/ (exigen is_staff)
    'defender_blocks_view',
    'defender_unblock_ip_view',
    'defender_unblock_username_view',
])

# Namespaces con control de acceso propio, excluidos del chequeo de PermisoOML.
PUBLIC_URL_NAMESPACES = frozenset([
    'admin',    # Django admin: exige is_staff
    'djdt',     # Django Debug Toolbar: sólo disponible con DEBUG
])


def es_url_publica(resolver_match):
    if resolver_match.namespaces and resolver_match.namespaces[0] in PUBLIC_URL_NAMESPACES:
        return True
    return resolver_match.view_name in PUBLIC_URL_NAMES


def nombres_de_permiso_de_url(resolver_match, basename=None):
    """ Nombres con los que puede estar registrado el PermisoOML de una URL:
        nombre con namespace, nombre de la URL y basename (rutas de routers de DRF) """
    if basename is None:
        basename = getattr(resolver_match.func, 'initkwargs', {}).get('basename')
    nombres = (resolver_match.view_name, resolver_match.url_name, basename)
    return set(nombre for nombre in nombres if nombre)


def permisos_alternativos_de_url(resolver_match):
    """Devuelve los permisos alternativos configurados para la URL (con o sin namespace)."""
    permisos = []
    for clave in (resolver_match.view_name, resolver_match.url_name):
        if clave and clave in URL_PERMISOS_ALTERNATIVOS:
            for permiso in URL_PERMISOS_ALTERNATIVOS[clave]:
                if permiso not in permisos:
                    permisos.append(permiso)
    return tuple(permisos)
