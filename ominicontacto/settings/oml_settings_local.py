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
import os
from urllib.parse import quote

from django.core.exceptions import ImproperlyConfigured

AMI_USER = os.getenv('AMI_USER')
AMI_PASSWORD = os.getenv('AMI_PASSWORD')
ASTERISK_LOCATION = os.getenv('ASTERISK_LOCATION')
EPHEMERAL_USER_TTL = int(os.getenv('EPHEMERAL_USER_TTL'))
INSTALL_PREFIX = os.getenv('INSTALL_PREFIX', '/opt/omnileads/ominicontacto/')
KAMAILIO_HOSTNAME = os.getenv('KAMAILIO_HOSTNAME')
KAMAILIO_PORT = os.getenv('KAMAILIO_PORT')
OML_OMNILEADS_HOSTNAME = os.getenv('OMNILEADS_HOSTNAME')
POSTGRES_HOST = os.getenv('PGHOST')
POSTGRES_DATABASE = os.getenv('PGDATABASE')
POSTGRES_USER = os.getenv('PGUSER')
POSTGRES_PORT = os.getenv('PGPORT')
REDIS_HOSTNAME = os.getenv('REDIS_HOSTNAME')
REDIS_USERNAME = os.getenv('REDIS_USERNAME', 'omnileads')
REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', '')
SESSION_COOKIE_AGE = int(os.getenv('SESSION_COOKIE_AGE'))
STORAGE_PRESIGNED_URL_TTL = int(
    os.getenv('STORAGE_PRESIGNED_URL_TTL', SESSION_COOKIE_AGE)
)
TIME_ZONE = os.getenv('TZ')
# Configuración de Gearman
GEARMAN_JOB_SERVERS = os.getenv('GEARMAN_JOB_SERVERS', '').split('|') if os.getenv('GEARMAN_JOB_SERVERS') else []
GEARMAN_QUEUE_CALL = os.getenv('GEARMAN_QUEUE_CALL', 'acd-call-processor')
if 'TOKEN_EXPIRED_AFTER_SECONDS' in os.environ:
    TOKEN_EXPIRED_AFTER_SECONDS = int(os.getenv('TOKEN_EXPIRED_AFTER_SECONDS'))
# Settings para version de OML
OML_BRANCH = os.getenv('OML_BRANCH', '')
OML_COMMIT = os.getenv('OML_COMMIT', '')
OML_BUILD_DATE = os.getenv('OML_BUILD_DATE', '')
OML_PUBLIC_MEDIA_BASE_URL = os.getenv('OML_PUBLIC_MEDIA_BASE_URL')
if 'OML_SIGNED_MEDIA_URL_EXPIRE_SECONDS' in os.environ:
    OML_SIGNED_MEDIA_URL_EXPIRE_SECONDS = int(os.getenv('OML_SIGNED_MEDIA_URL_EXPIRE_SECONDS'))
LOG_LEVEL = os.getenv('DJANGO_LOG_LEVEL', 'INFO')
if 'WHATSAPP_WEBHOOK_STREAM_MAXLEN' in os.environ:
    WHATSAPP_WEBHOOK_STREAM_MAXLEN = int(os.getenv('WHATSAPP_WEBHOOK_STREAM_MAXLEN'))
ORCHESTRATOR_SLAVE_STREAM_FROMID = os.getenv('ORCHESTRATOR_SLAVE_STREAM_FROMID', '$')

# Credenciales para wombat API
OML_DIALER_ENGINE = os.getenv('OML_DIALER_ENGINE') or 'omnidialer'
if OML_DIALER_ENGINE == 'wombat':
    DIALER_HOSTNAME = 'wombat'
    OML_WOMBAT_USER = 'demoadmin'
    OML_WOMBAT_PASSWORD = 'demo'
    OML_WOMBAT_TIMEOUT = '600'
else:
    DIALER_HOSTNAME = os.getenv('OMNIDIALER_HOST')

OML_INTERNAL_SECRET = os.getenv('OML_INTERNAL_SECRET')


def _split_env_list(value):
    return [item.strip() for item in value.split(',') if item.strip()]


_allowed_hosts_raw = os.getenv('DJANGO_ALLOWED_HOSTS', '')
ALLOWED_HOSTS = _split_env_list(_allowed_hosts_raw)

_csrf_origins_raw = os.getenv('DJANGO_CSRF_TRUSTED_ORIGINS', '')
if _csrf_origins_raw:
    CSRF_TRUSTED_ORIGINS = _split_env_list(_csrf_origins_raw)
else:
    CSRF_TRUSTED_ORIGINS = [
        'https://{}'.format(host) for host in ALLOWED_HOSTS
        if host not in ('127.0.0.1', 'localhost') and not host[0].isdigit()
    ]

SALT_KEY = os.getenv("SALT_KEY", "0123456789abcdefghijklmnopqrstuvwxyz")
if SALT_KEY_FALLBACKS := os.getenv("SALT_KEY_FALLBACKS", []):
    SALT_KEY_FALLBACKS = SALT_KEY_FALLBACKS.split(",")

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv('SECRET_KEY')
if SECRET_KEY_FALLBACKS := os.getenv("SECRET_KEY_FALLBACKS", []):
    SECRET_KEY_FALLBACKS = SECRET_KEY_FALLBACKS.split(",")

SIP_SECRET_KEY = os.getenv('SIP_SECRET_KEY')

DATABASE_REPLICA_ENABLED = os.getenv("PGHOSTHA") == "True"
DATABASE_REPLICA_HOST = os.getenv("PGHOSTRO")
if DATABASE_REPLICA_ENABLED and DATABASE_REPLICA_HOST is None:
    raise ImproperlyConfigured(
        "DATABASE_REPLICA_HOST is required when DATABASE_REPLICA_ENABLED is True")

# Datos de conexión de base db postgresql
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'HOST': POSTGRES_HOST,
        'PORT': POSTGRES_PORT,
        'NAME': POSTGRES_DATABASE,
        'USER': POSTGRES_USER,
        'CONN_MAX_AGE': 60,
        'CONN_HEALTH_CHECKS': True,
        'ATOMIC_REQUESTS': True,
        'OPTIONS': {
            'application_name': 'omlapp-uwsgi',
        },
    },
    'replica': {
        'ENGINE': 'django.db.backends.postgresql',
        'HOST': DATABASE_REPLICA_HOST if DATABASE_REPLICA_ENABLED else POSTGRES_HOST,
        'PORT': POSTGRES_PORT,
        'NAME': POSTGRES_DATABASE,
        'USER': POSTGRES_USER,
        'CONN_MAX_AGE': 60,
        'CONN_HEALTH_CHECKS': True,
        'ATOMIC_REQUESTS': True,
        'OPTIONS': {
            'application_name': 'omlapp-uwsgi-replica',
        },
    }
}

_CHANNEL_REDIS_HOST = {"host": REDIS_HOSTNAME, "port": 6379, "db": 4}
if REDIS_PASSWORD:
    _CHANNEL_REDIS_HOST["username"] = REDIS_USERNAME
    _CHANNEL_REDIS_HOST["password"] = REDIS_PASSWORD

CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {
            "hosts": [_CHANNEL_REDIS_HOST],
            "prefix": "",
            "expiry": 120,
            "group_expiry": 86400,
            "capacity": 500,
        },
    },
}

# Ubicaciones de staticos y media
STATIC_ROOT = "{0}/static".format(INSTALL_PREFIX)
MEDIA_ROOT = "{0}/media_root".format(INSTALL_PREFIX)


# URL externas
OML_WOMBAT_URL = "http://{0}:8080/wombat".format(DIALER_HOSTNAME)

# ==============================================================================
# DEPRECATED: Los siguientes settings están deprecados y ya no se utilizan.
# Se mantienen únicamente por compatibilidad hacia atrás con despliegues
# antiguos. Estos archivos de configuración ya no se generan ni se envían
# a través del stream Redis `asterisk_conf_updater`:
# - `oml_pjsip_agents.conf` (endpoints SIP de agentes)
# - `oml_queues.conf` (colas)
# - `oml_extensions_outr.conf` (rutas salientes)
#
# La funcionalidad de agentes SIP, colas y rutas salientes ahora se maneja
# mediante otros mecanismos (Kamailio, ARI/ACD, dialer).
# ==============================================================================
OML_SIP_FILENAME = "{0}/etc/asterisk/oml_pjsip_agents.conf".format(ASTERISK_LOCATION)
OML_QUEUES_FILENAME = "{0}/etc/asterisk/oml_queues.conf".format(ASTERISK_LOCATION)
OML_RUTAS_SALIENTES_FILENAME = "{0}/etc/asterisk/oml_extensions_outr.conf".format(ASTERISK_LOCATION)
OML_ASTERISK_REMOTEPATH = "{0}/etc/asterisk/".format(ASTERISK_LOCATION)
OML_WOMBAT_FILENAME = "{0}/wombat-json/".format(INSTALL_PREFIX)

OML_KAMAILIO_HOSTNAME = "root@{0}".format(KAMAILIO_HOSTNAME)

# Credenciales de AMI
ASTERISK = {
    'AMI_USERNAME': AMI_USER,  # Usuario para AMI
    'AMI_PASSWORD': AMI_PASSWORD,  # Password para usuario para AMI
}

# Seteo de logging
# _logging_output_file = os.environ.get("OML_LOGFILE", "django.log")
# assert os.path.split(_logging_output_file)[0] == "",\
#     "La variable de entorno OML_LOGFILE solo debe contener " +\
#     "el nombre del archivo, SIN directorios."

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
        },
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
        },
        'background-tasks': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
        # Necesario para que se vean los logs INFO de los views/servicios de
        # api_app (por ejemplo, el dump de payload del webhook de Verloop
        # cuando VERLOOP_DEBUG_PAYLOAD=True). Sin este bloque caen al
        # lastResort de Python, que solo deja pasar WARNING+ y descarta los INFO.
        'api_app': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
        # Sin este bloque, los INFO de supervision_events_listener (un evento
        # por mensaje de stream, con el payload completo) caen al lastResort
        # de Python y se descartan.
        'supervision_app.management.commands.supervision_events_listener': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
        # Addon enterprise_app (si está instalado): sin este bloque se descartan sus INFO.
        'enterprise_app': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
    },
}

# Defender variables
DEFENDER_BEHIND_REVERSE_PROXY = True
DEFENDER_LOGIN_FAILURE_LIMIT = int(os.getenv('LOGIN_FAILURE_LIMIT'))
DEFENDER_DISABLE_IP_LOCKOUT = True
DURACION_ASIGNACION_CONTACTO_PREVIEW = 30
if REDIS_PASSWORD:
    DEFENDER_REDIS_URL = "redis://{user}:{password}@{host}:6379/0".format(
        user=quote(REDIS_USERNAME, safe=''),
        password=quote(REDIS_PASSWORD, safe=''),
        host=REDIS_HOSTNAME,
    )
else:
    DEFENDER_REDIS_URL = "redis://{0}:6379/0".format(REDIS_HOSTNAME)

# Comando y paths de audios del sistema
TMPL_OML_AUDIO_CONVERSOR = ["sox", "-t", "wav", "<INPUT_FILE>",
                            "-r", "8k", "-c", "1", "-e", "signed-integer",
                            "-t", "wav", "<OUTPUT_FILE>"]
TMPL_OML_AUDIO_CONVERSOR_EXTENSION = ".wav"
ASTERISK_AUDIO_PATH = "{0}/var/lib/asterisk/sounds/".format(ASTERISK_LOCATION)
OML_AUDIO_FOLDER = "oml/"
OML_PLAYLIST_FOLDER = 'moh/'

# Formato de grabaciones
MONITORFORMAT = os.getenv('MONITORFORMAT', 'mp3')
# Calificacion de agenda
CALIFICACION_REAGENDA = os.getenv('CALIFICACION_REAGENDA', 'Agenda')

CONSTANCE_REDIS_CONNECTION = {
    'host': REDIS_HOSTNAME,
    'port': 6379,
    'db': 0,
}
if REDIS_PASSWORD:
    CONSTANCE_REDIS_CONNECTION['username'] = REDIS_USERNAME
    CONSTANCE_REDIS_CONNECTION['password'] = REDIS_PASSWORD

# configuraciones de django_sendfile para grabaciones
SENDFILE_ROOT = '/opt/omnileads/asterisk/var/spool/asterisk/monitor'
SENDFILE_URL = '/grabaciones'
SENDFILE_BACKEND = 'django_sendfile.backends.nginx'

# email settings
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "no-reply@{}".format(OML_OMNILEADS_HOSTNAME))
# EMAIL_BACKEND = django.core.mail.backends.console.EmailBackend
#   Used for development, email gets printed to console. Other EMAIL_ settings are ignored.
# EMAIL_BACKEND = django.core.mail.backends.smtp.EmailBackend
#   Used for real send using SMTP, requires EMAIL_* settings.
EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.getenv("EMAIL_HOST", "localhost")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", 25))
EMAIL_SSL_CERTFILE = os.getenv("EMAIL_SSL_CERTFILE", None)
EMAIL_SSL_KEYFILE = os.getenv("EMAIL_SSL_KEYFILE", None)
EMAIL_USE_SSL = os.getenv("EMAIL_USE_SSL", False) == "True"
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", False) == "True"

# Configuración para webhook de Verloop
# Nota: La calificación "Gestion Bot" se crea automáticamente cuando es necesaria
# No se requiere configuración adicional

# Activación on-demand del debug de payload para el webhook de Verloop.
# Cuando VERLOOP_DEBUG_PAYLOAD=True el view loggea (a nivel INFO) el body
# JSON recibido y los headers (Authorization enmascarado).
VERLOOP_DEBUG_PAYLOAD = os.getenv('VERLOOP_DEBUG_PAYLOAD', 'False') == 'True'

# Activación on-demand del debug de payload para el webhook genérico de voicebot.
VOICEBOT_DEBUG_PAYLOAD = os.getenv('VOICEBOT_DEBUG_PAYLOAD', 'False') == 'True'
