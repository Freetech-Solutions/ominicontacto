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
import datetime
import time
import json
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync, sync_to_async
from notification_app.consumers import (
    AgentConsole, AgentConsoleWhatsapp, AgentConsoleEmail,
    DialerStatsConsumer, SupervisionConsumer, )
from api_app.services.media_url import sign_whatsapp_content_media_urls
from ominicontacto_app.services.redis.redis_streams import RedisStreams
MESSAGE_SENDERS = {
    'AGENT': 0,
    'CLIENT': 1
}
MESSAGE_STATUS = {
    'SENDING': 0,
    'SENT': 1,
    'DELIVERED': 2,
    'READ': 3,
    'ERROR': 4
}


class AgentNotifier:

    TYPE_UNPAUSE = 'unpause'
    TYPE_PAUSE = 'pause'
    TYPE_CONTACT_SAVED = 'contact_saved'
    TYPE_SUPERVISOR_SEND_MESSAGE = 'supervisor_send_message'
    TYPE_EXTERNAL_SITE_INTERACTION_ERROR = 'external_site_interaction_error'
    TYPE_END_TRANSFERRED_CALL = 'end_transferred_call'
    TYPE_ATTENDED_MULTINUM_CALL = 'attended_multinum_call'
    TYPE_CALL_BLOCKED = 'call_blocked'
    TYPE_WHATSAPP_NEW_CHAT = 'whatsapp_new_chat'
    TYPE_WHATSAPP_CHAT_ATTENDED = 'whatsapp_chat_attended'
    TYPE_WHATSAPP_CHAT_TRANSFERED = 'whatsapp_chat_transfered'
    TYPE_WHATSAPP_NEW_MESSAGE = 'whatsapp_new_message'
    TYPE_WHATSAPP_MESSAGE_STATUS = 'whatsapp_message_status'
    TYPE_WHATSAPP_CHAT_EXPIRED = 'whatsapp_chat_expired'
    TYPE_FACEBOOK_NEW_CHAT = 'facebook_new_chat'
    TYPE_FACEBOOK_CHAT_ATTENDED = 'facebook_chat_attended'
    TYPE_FACEBOOK_CHAT_TRANSFERED = 'facebook_chat_transfered'
    TYPE_FACEBOOK_NEW_MESSAGE = 'facebook_new_message'
    TYPE_INSTAGRAM_NEW_CHAT = 'instagram_new_chat'
    TYPE_INSTAGRAM_CHAT_ATTENDED = 'instagram_chat_attended'
    TYPE_INSTAGRAM_CHAT_TRANSFERED = 'instagram_chat_transfered'
    TYPE_INSTAGRAM_NEW_MESSAGE = 'instagram_new_message'
    TYPE_EMAIL_NEW_CONVERSATION = 'email_new_conversation'
    TYPE_EMAIL_NEW_MESSAGE = 'email_new_message'
    TYPE_EMAIL_CONVERSATION_ATTENDED = 'email_conversation_attended'
    TYPE_EMAIL_CONVERSATION_TRANSFERED = 'email_conversation_transfered'

    def get_group_name(self, user_id=None, whatsapp_event=False):
        if user_id is not None:
            if whatsapp_event:
                return AgentConsoleWhatsapp.GROUP_USER_OBJ.format(user_id=user_id)
            return AgentConsole.GROUP_USER_OBJ.format(user_id=user_id)
        else:
            if whatsapp_event:
                return AgentConsoleWhatsapp.GROUP_USER_CLS
            return AgentConsole.GROUP_USER_CLS

    def notify_pause(self, user_id, pause_id, pause_name):
        message = {
            'id': pause_id,
            'name': pause_name
        }
        self.send_message(self.TYPE_PAUSE, message, user_id=user_id)

    def notify_unpause(self, user_id, pause_id):
        message = {
            'id': pause_id,
        }
        self.send_message(self.TYPE_UNPAUSE, message, user_id=user_id)

    def notify_dispositioned(self, user_id, call_id, dispositioned):
        message = {
            'id': call_id,
            'dispositioned': dispositioned
        }
        self.send_message(self.TYPE_UNPAUSE, message, user_id=user_id)

    def notify_end_transferred_call(self, user_id):
        message = {
            'end_transferred_call': True
        }
        self.send_message(self.TYPE_END_TRANSFERRED_CALL, message, user_id=user_id)

    def notify_contact_saved(self, user_id, call_id, contact_id):
        message = {
            "id": call_id,
            "contact_id": contact_id
        }
        self.send_message(self.TYPE_CONTACT_SAVED, message, user_id=user_id)

    def notify_supervisor_send_message(self, user_id, msg, supervisor):
        message = {
            'msg': msg,
            'supervisor': supervisor
        }
        self.send_message(
            self.TYPE_SUPERVISOR_SEND_MESSAGE,
            message,
            user_id=user_id
        )

    def notify_external_site_interaction_error(self, user_id, error_msg):
        message = {
            'error_msg': error_msg
        }
        self.send_message(
            self.TYPE_EXTERNAL_SITE_INTERACTION_ERROR,
            message,
            user_id=user_id
        )

    def notify_attended_multinum_call(self, user_id, phone):
        message = {
            'phone': phone
        }
        self.send_message(
            self.TYPE_ATTENDED_MULTINUM_CALL,
            message,
            user_id=user_id
        )

    def notify_call_blocked(self, user_id, phone_number, campaign_id, reason):
        """
        Notifica al agente que una llamada fue bloqueada.

        Args:
            user_id: ID del usuario agente
            phone_number: Número de teléfono que se intentó llamar
            campaign_id: ID de la campaña
            reason: Razón del bloqueo
        """
        message = {
            'phone_number': phone_number,
            'campaign_id': campaign_id,
            'reason': reason
        }
        self.send_message(
            self.TYPE_CALL_BLOCKED,
            message,
            user_id=user_id
        )

    async def notify_whatsapp_new_chat(self, user_id, **kwargs):
        conversation = kwargs.get('conversation', None)
        if conversation:
            message = {
                'chat_id': conversation.id,
                'campaing_id': conversation.campana.id,
                'campaing_name': conversation.campana.nombre,
                'number_messages': await sync_to_async(conversation.mensajes.count)(),
                'from': conversation.client_alias
                if conversation.client_alias else conversation.destination,
                'contact_data': conversation.client.obtener_datos()
                if conversation.client else "",
                'expire': conversation.expire.isoformat(),
                'timestamp': conversation.timestamp.isoformat(),
            }
            await self.send_message_async(
                self.TYPE_WHATSAPP_NEW_CHAT, message, user_id=user_id)

    def notify_whatsapp_chat_attended(self, user_id, message):
        self.send_message(
            self.TYPE_WHATSAPP_CHAT_ATTENDED, message, user_id=user_id, whatsapp_event=True)

    def notify_whatsapp_chat_transfered(self, transfer_agent, user_id, conversation):
        if conversation:
            message = {
                'chat_id': conversation.id,
                'campaing_id': conversation.campana.id,
                'campaing_name': conversation.campana.nombre,
                'number_messages': conversation.mensajes.count(),
                'from': conversation.destination,
                'contact_data': conversation.client.obtener_datos()
                if conversation.client else "",
                'expire': conversation.expire.isoformat(),
                'timestamp': conversation.timestamp.isoformat(),
                'transfer_agent': transfer_agent
            }
        self.send_message(
            self.TYPE_WHATSAPP_CHAT_TRANSFERED, message, user_id=user_id, whatsapp_event=True)

    async def notify_whatsapp_new_message(self, user_id, **kwargs):
        message = kwargs.get('message', None)
        line = kwargs.get('line', None)
        if message:
            signed_content = sign_whatsapp_content_media_urls(
                message.content,
                fallback_media_path=message.file.url if message.file else None,
            )
            message_json = {
                'chat_id': message.conversation.id,
                'campaing_id': message.conversation.campana.id
                if message.conversation.campana else "",
                'contact_data': message.conversation.client.obtener_datos()
                if message.conversation.client else "",
                'message_id': message.id,
                'content': signed_content,
                'origin': message.origen,
                'timestamp': message.timestamp.isoformat(),
                'sender': message.sender,
                'type': message.type,
                'line_phone': line.numero if line else ''
            }
            print(self.TYPE_WHATSAPP_NEW_MESSAGE, message_json, user_id)
            await self.send_message_async(
                self.TYPE_WHATSAPP_NEW_MESSAGE, message_json, user_id=user_id)

    async def notify_whatsapp_message_status(self, user_id, **kwargs):
        message = kwargs.get('message', None)
        if message:
            message_json = {
                'chat_id': message.conversation.id,
                'message_id': message.id,
                'status': message.status,
                'fail_reason': message.fail_reason,
                'date': message.timestamp.isoformat()
            }
            await self.send_message_async(
                self.TYPE_WHATSAPP_MESSAGE_STATUS,
                message_json,
                user_id=user_id)

    async def notify_whatsapp_chat_expired(self, user_id, **kwargs):
        conversation = kwargs.get('conversation', None)
        if conversation:
            message = {
                "conversation_id": conversation.id,
                "expire": conversation.expire.isoformat(),
                "is_active": conversation.is_active
            }
            await self.send_message_async(
                self.TYPE_WHATSAPP_CHAT_EXPIRED, message, user_id=user_id)

    async def notify_facebook_new_chat(self, user_id, **kwargs):
        conversation = kwargs.get('conversation', None)
        if conversation:
            message = {
                'chat_id': conversation.id,
                'campaing_id': conversation.campana.id,
                'campaing_name': conversation.campana.nombre,
                'number_messages': conversation.messages.count(),
                'from': conversation.client_alias
                if conversation.client_alias else conversation.page_client_id,
                'contact_data': conversation.client.obtener_datos()
                if conversation.client else "",
                'expire': conversation.expire.isoformat(),
                'timestamp': conversation.timestamp.isoformat(),
            }
            await self.send_message_async(
                self.TYPE_FACEBOOK_NEW_CHAT, message, user_id=user_id)

    def notify_facebook_chat_attended(self, user_id, message):
        self.send_message(
            self.TYPE_FACEBOOK_CHAT_ATTENDED, message, user_id=user_id, whatsapp_event=True)

    def notify_facebook_chat_transfered(self, transfer_agent, user_id, conversation):
        if conversation:
            message = {
                'chat_id': conversation.id,
                'campaing_id': conversation.campana.id,
                'campaing_name': conversation.campana.nombre,
                'number_messages': conversation.messages.count(),
                'from': conversation.destination,
                'contact_data': conversation.client.obtener_datos()
                if conversation.client else "",
                'expire': conversation.expire.isoformat(),
                'timestamp': conversation.timestamp.isoformat(),
                'transfer_agent': transfer_agent
            }
        self.send_message(
            self.TYPE_FACEBOOK_CHAT_TRANSFERED, message, user_id=user_id, whatsapp_event=True)

    async def notify_facebook_new_message(self, user_id, **kwargs):
        message = kwargs.get('message', None)
        page = kwargs.get('page', None)
        if message:
            message_json = {
                'chat_id': message.conversation.id,
                'campaing_id': message.conversation.campana.id
                if message.conversation.campana else "",
                'contact_data': message.conversation.client.obtener_datos()
                if message.conversation.client else "",
                'message_id': message.id,
                'content': message.content,
                'origin': message.origen,
                'timestamp': message.timestamp.isoformat(),
                'sender': message.sender,
                'type': message.type,
                'page': page.page_id if page else ''
            }
            await self.send_message_async(
                self.TYPE_FACEBOOK_NEW_MESSAGE, message_json, user_id=user_id)

    async def notify_facebook_message_status(self, user_id, **kwargs):
        message = kwargs.get('message', None)
        if message:
            message_json = {
                'chat_id': message.conversation.id,
                'message_id': message.id,
                'status': message.status,
                'fail_reason': message.fail_reason,
                'date': message.timestamp.isoformat()
            }
            await self.send_message_async(
                self.TYPE_FACEBOOK_MESSAGE_STATUS,
                message_json,
                user_id=user_id)

    async def notify_facebook_chat_expired(self, user_id, **kwargs):
        conversation = kwargs.get('conversation', None)
        if conversation:
            message = {
                "conversation_id": conversation.id,
                "expire": conversation.expire.isoformat(),
                "is_active": conversation.is_active
            }
            await self.send_message_async(
                self.TYPE_WHATSAPP_CHAT_EXPIRED, message, user_id=user_id)

    async def notify_instagram_new_chat(self, user_id, **kwargs):
        conversation = kwargs.get('conversation', None)
        if conversation:
            message = {
                'chat_id': conversation.id,
                'campaing_id': conversation.campana.id,
                'campaing_name': conversation.campana.nombre,
                'number_messages': conversation.messages.count(),
                'from': conversation.client_alias
                if conversation.client_alias else conversation.ig_scoped_id,
                'contact_data': conversation.client.obtener_datos()
                if conversation.client else "",
                'expire': conversation.expire.isoformat(),
                'timestamp': conversation.timestamp.isoformat(),
            }
            await self.send_message_async(
                self.TYPE_INSTAGRAM_NEW_CHAT, message, user_id=user_id)

    def notify_instagram_chat_attended(self, user_id, message):
        self.send_message(
            self.TYPE_INSTAGRAM_CHAT_ATTENDED, message, user_id=user_id, whatsapp_event=True)

    def notify_instagram_chat_transfered(self, transfer_agent, user_id, conversation):
        if conversation:
            message = {
                'chat_id': conversation.id,
                'campaing_id': conversation.campana.id,
                'campaing_name': conversation.campana.nombre,
                'number_messages': conversation.messages.count(),
                'from': conversation.ig_scoped_id,
                'contact_data': conversation.client.obtener_datos()
                if conversation.client else "",
                'expire': conversation.expire.isoformat(),
                'timestamp': conversation.timestamp.isoformat(),
                'transfer_agent': transfer_agent
            }
        self.send_message(
            self.TYPE_INSTAGRAM_CHAT_TRANSFERED, message, user_id=user_id, whatsapp_event=True)

    async def notify_instagram_new_message(self, user_id, **kwargs):
        message = kwargs.get('message', None)
        account = kwargs.get('account', None)
        if message:
            message_json = {
                'chat_id': message.conversation.id,
                'campaing_id': message.conversation.campana.id
                if message.conversation.campana else "",
                'contact_data': message.conversation.client.obtener_datos()
                if message.conversation.client else "",
                'message_id': message.id,
                'content': message.content,
                'origin': message.origen,
                'timestamp': message.timestamp.isoformat(),
                'sender': message.sender,
                'type': message.type,
                'page_id': account.ig_user_id if account else ''
            }
            await self.send_message_async(
                self.TYPE_INSTAGRAM_NEW_MESSAGE, message_json, user_id=user_id)

    def get_email_group_name(self, user_id=None):
        if user_id is not None:
            return AgentConsoleEmail.GROUP_USER_OBJ.format(user_id=user_id)
        return AgentConsoleEmail.GROUP_USER_CLS

    def send_email_message(self, type, message, user_id=None):
        # si user_id=None se envia mensaje a todos los agentes conectados
        async_to_sync(get_channel_layer().group_send)(
            self.get_email_group_name(user_id), {
                'type': 'broadcast',
                'payload': {'type': type, 'args': message}
            })

    async def send_email_message_async(self, type, message, user_id=None):
        await get_channel_layer().group_send(
            self.get_email_group_name(user_id), {
                'type': 'broadcast',
                'payload': {'type': type, 'args': message}
            })

    async def notify_email_new_conversation(self, user_id, **kwargs):
        conversation = kwargs.get('conversation', None)
        if conversation:
            message = {
                'conversation_id': conversation.id,
                'campaign_id': conversation.campana_id,
                'subject': conversation.subject,
                'from': conversation.client_name or conversation.client_mail,
                'timestamp': conversation.timestamp.isoformat(),
            }
            await self.send_email_message_async(
                self.TYPE_EMAIL_NEW_CONVERSATION, message, user_id=user_id)

    async def notify_email_new_message(self, user_id, conversation):
        """Push an ``email_new_message`` event to the agent that owns an already
        assigned conversation when the client replies, so their open thread /
        assigned tab updates and the unread badge grows."""
        message = {
            'conversation_id': conversation.id,
            'campaign_id': conversation.campana_id,
            'subject': conversation.subject,
            'from': conversation.client_name or conversation.client_mail,
        }
        await self.send_email_message_async(
            self.TYPE_EMAIL_NEW_MESSAGE, message, user_id=user_id)

    def notify_email_conversation_attended(self, user_id, message):
        self.send_email_message(
            self.TYPE_EMAIL_CONVERSATION_ATTENDED, message, user_id=user_id)

    def send_message(self, type, message, user_id=None, whatsapp_event=False):
        # si user_id=None se envia mensaje a todos los agentes conectados
        async_to_sync(
            get_channel_layer().group_send)(self.get_group_name(user_id, whatsapp_event), {
                'type': 'broadcast',
                'payload': {
                    'type': type,
                    'args': message
                }
            }
        )

    async def send_message_async(self, type, message, user_id=None):
        # si user_id=None se envia mensaje a todos los agentes conectados
        await get_channel_layer().group_send(
            self.get_group_name(user_id, whatsapp_event=True),
            {
                'type': 'broadcast',
                'payload': {
                    'type': type,
                    'args': message
                }
            })


class RedisStreamNotifier:

    def __init__(self):
        self.redis_stream = RedisStreams()

    def send(self, type_event, actives=None):
        if type_event == 'auth_event':
            stream_name = 'auth_event_{}'.format(str(datetime.date.today()))
        elif type_event == 'calification':
            stream_name = 'calification_event_{}'.format(str(datetime.date.today()))
        content = {
            'event': type_event,
            'timestamp': time.time(),
            'actives': actives
        }
        self.redis_stream.write_stream(stream_name, json.dumps(content), max_stream_length=100000)
        self.redis_stream.expire(stream_name)


class DialerStatsNotifier:

    def get_group_name(self, user_id=None):
        if user_id is not None:
            return DialerStatsConsumer.GROUP_USER_OBJ.format(user_id=user_id)
        else:
            # si user_id=None se envia mensaje a todos los supervisores conectados
            return DialerStatsConsumer.GROUP_USER_CLS

    # SYNC
    def send_message(self, type, message, user_id=None):
        # si user_id=None se envia mensaje a todos los supervisores conectados
        async_to_sync(
            get_channel_layer().group_send)(self.get_group_name(user_id), {
                'type': 'broadcast',
                'payload': {
                    'type': type,
                    'args': message
                }
            }
        )

    async def async_send_message(self, type, message, user_id=None):
        # si user_id=None se envia mensaje a todos los supervisores conectados
        await get_channel_layer().group_send(
            self.get_group_name(user_id),
            {
                'type': 'broadcast',
                'payload': {
                    'type': type,
                    'args': message
                }
            })

    async def notify(self, event_data, user_id):
        return await self.async_send_message(type='stats', message=event_data, user_id=user_id)


class SupervisionNotifier:

    def get_group_name(self, user_id=None):
        if user_id is not None:
            return SupervisionConsumer.GROUP_USER_OBJ.format(user_id=user_id)
        else:
            return SupervisionConsumer.GROUP_USER_CLS

    async def send_message(self, type, message, user_id=None):
        await get_channel_layer().group_send(
            self.get_group_name(user_id),
            {
                'type': 'broadcast',
                'payload': {
                    'type': type,
                    'args': message
                }
            })

    def sync_send_message(self, type, message, user_id=None):
        async_to_sync(
            get_channel_layer().group_send)(
                self.get_group_name(user_id),
                {
                    'type': 'broadcast',
                    'payload': {
                        'type': type,
                        'args': message
                    }
                })
