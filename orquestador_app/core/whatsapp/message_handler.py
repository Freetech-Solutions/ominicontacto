from django.utils import timezone
from datetime import datetime
from whatsapp_app.models import Linea as Line
from orquestador_app.core.whatsapp.outbound_chat_event_management import outbound_chat_event
from orquestador_app.core.whatsapp.inbound_chat_event_management import inbound_chat_event
from orquestador_app.core.whatsapp.media_management import (
    MediaNoPermitida,
    gupshup_get_media_content,
    meta_get_media_content,
)
import logging as _logging

logger = _logging.getLogger(__name__)

_GUPSHUP_MEDIA_TYPES = frozenset({'video', 'image', 'document', 'file', 'audio', 'sticker'})
_META_MEDIA_TYPES = frozenset({'video', 'image', 'document', 'audio'})


def _extract_forward_flags(*candidates):
    flags = {}
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        if candidate.get("forwarded") is True or candidate.get("isForwarded") is True:
            flags["forwarded"] = True
        if (
            candidate.get("frequently_forwarded") is True
            or candidate.get("frequentlyForwarded") is True
        ):
            flags["frequently_forwarded"] = True
    return flags


def _copy_meta_media_caption(content, media_payload):
    if not isinstance(content, dict) or not isinstance(media_payload, dict):
        return content
    caption = media_payload.get("caption")
    if caption:
        content["caption"] = caption
    return content


async def handle_gupshup_message(line: Line, event: dict):
    try:
        event_timestamp = datetime.fromtimestamp(
            event["timestamp"] / 1000,
            timezone.get_current_timezone(),
        )
        # salientes
        if event["type"] == "message-event" and not event["payload"]["type"] == "enqueued":
            error_ex = None
            expire = None
            if event["payload"]["type"] == "failed":
                logger.error(event["payload"]["payload"]["reason"])
                error_ex = event["payload"]["payload"]
            if event["payload"]["type"] == "sent":
                expire = datetime.fromtimestamp(
                    event["payload"]["conversation"]["expiresAt"],
                    timezone.get_current_timezone(),
                )
            await outbound_chat_event(
                event_timestamp,
                event["payload"]["gsId"],
                event["payload"]["type"],
                expire=expire,
                destination=event["payload"]["destination"],
                error_ex=error_ex,
            )
        # entrante

        elif event["type"] == "message":
            raw_type = event["payload"]["type"]
            type = raw_type
            context = event["payload"]["context"] if 'context' in event["payload"] else {}
            payload_content = event["payload"].get("payload")

            if raw_type in _GUPSHUP_MEDIA_TYPES:
                try:
                    content = gupshup_get_media_content(line, raw_type, payload_content)
                except MediaNoPermitida as exc:
                    logger.warning(
                        "handle_gupshup_message: adjunto rechazado para linea=%s: %s",
                        getattr(line, 'id', None),
                        exc,
                    )
                    return
                if context and raw_type in ("video", "image", "document"):
                    type = "reply_" + raw_type
            else:
                if raw_type == "text" and context:
                    type = "reply_text"
                if raw_type == "quick_reply" and isinstance(payload_content, dict):
                    type = payload_content.get("type", raw_type)
                content = dict(payload_content) if isinstance(payload_content, dict) else payload_content

            forward_flags = _extract_forward_flags(
                event["payload"],
                payload_content,
                context,
            )
            if isinstance(content, dict):
                content.update(forward_flags)

            await inbound_chat_event(
                line,
                event_timestamp,
                event["payload"]["id"],
                event["payload"]["source"],
                content,
                event["payload"]["sender"],
                context,
                type,
            )
    except Exception:
        logger.exception("handle_gupshup_message event=%r", event)


async def handle_meta_messages(line: Line, event: dict):
    try:
        if event.get("object") != "whatsapp_business_account":
            logger.error("Not whatsapp_business_account by line: %s", line.id)
            logger.error("Event: %s", event)
        value_object = event["entry"][0]["changes"][0]["value"]
        if "statuses" in value_object:
            status_object = value_object["statuses"][0]
            event_timestamp = datetime.fromtimestamp(
                int(status_object["timestamp"]),
                timezone.get_current_timezone(),
            )
            status = status_object["status"]
            expire = None
            error_ex = {}
            if "errors" in status_object:
                error_ex = status_object["errors"][0]
            expiration_timestamp = status_object.get(
                "conversation", {}
            ).get("expiration_timestamp")
            if status == "sent" and expiration_timestamp:
                expire = datetime.fromtimestamp(
                    int(expiration_timestamp),
                    timezone.get_current_timezone(),
                )
            await outbound_chat_event(
                event_timestamp,
                status_object["id"],
                status,
                expire=expire,
                destination=status_object["recipient_id"],
                error_ex=error_ex,
            )
        if "messages" in value_object:
            message = value_object["messages"][0]
            event_timestamp = datetime.fromtimestamp(
                int(message["timestamp"]),
                timezone.get_current_timezone(),
            )
            type = message["type"]
            context = None
            forward_flags = _extract_forward_flags(message, message.get(type))
            if type == "text":
                content = {
                    type: message[type]["body"]
                }
                content.update(forward_flags)
                if 'context' in message:
                    context = message["context"]
                    type = "reply_text"

            if type in _META_MEDIA_TYPES:
                try:
                    content = meta_get_media_content(line, type, message)
                except MediaNoPermitida as exc:
                    logger.warning(
                        "handle_meta_messages: adjunto rechazado para linea=%s: %s",
                        getattr(line, 'id', None),
                        exc,
                    )
                    return
                _copy_meta_media_caption(content, message.get(type))
                content.update(forward_flags)
                if 'context' in message:
                    context = message["context"]
                    if type in ("video", "image", "document"):
                        type = "reply_" + type

            if type == "interactive":
                context = message.get("context")
                if "list_reply" in message["interactive"]:
                    type = "list_reply"
                    content = message["interactive"]["list_reply"]
                    content.update(forward_flags)
            if type == "button":
                context = message.get("context")
                type = "button"
                content = message["button"]
                content.update(forward_flags)
            sender = value_object["contacts"][0]
            await inbound_chat_event(
                line,
                event_timestamp,
                message["id"],
                message["from"],
                content,
                sender,
                context,
                type,
            )
    except Exception:
        logger.exception("handle_meta_messages event=%r", event)
