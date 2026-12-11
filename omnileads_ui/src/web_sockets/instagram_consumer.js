import {
    INSTAGRAM_EVENTS,
    notificationEvent,
    NOTIFICATION
} from '@/globals/agent/instagram';
import STORE from '@/store';
import i18n from '@/i18n';
import { fireNotification } from '@/helpers/sweet_alerts_helper';
const $t = i18n.global.t.bind(i18n.global);
const MAX_RECONNECT_ATTEMPTS = 5;
const TIME_TO_RETRY = 15; // Segs
const TIME_WAITING_CONNECTION = 5; // Segs

export class InstagramConsumer {
    static #instance = null;

    constructor (
        url = `wss://${window.location.host}/channels/agent-console-whatsapp`
    ) {
        this.url = url;
        this.reconnectIntent = 0;
        this.consumer = null;
        this.open();
    }

    static getInstance ({
        url = `wss://${window.location.host}/channels/agent-console-whatsapp`
    }) {
        if (!InstagramConsumer.#instance) {
            InstagramConsumer.#instance = new InstagramConsumer(url);
        }
        return InstagramConsumer.#instance;
    }

    isConnected () {
        return this.consumer && this.consumer.readyState === WebSocket.OPEN;
    }

    async consumerCloseNotification () {
        await fireNotification({
            title: 'Error',
            text: 'Instagram Socket: Connection could not be established, please reload the page',
            icon: 'error',
            footer: 'If the problem persists, contact the administrator'
        });
    }

    setBaseSocketEvents () {
        return new Promise((resolve) => {
            try {
                if (this.consumer) {
                    this.consumer.onopen = () => {
                        console.log('Instagram Consumer OPEN: Connection established OK');
                    };
                    this.consumer.onclose = (event) => {
                        this.close();
                        if (event?.wasClean) {
                            console.log(
                                'Instagram Consumer CLOSE: Conection closed cleanly'
                            );
                        } else {
                            console.error(
                                `Instagram Consumer CLOSE: Conection closed uncleanly (code: ${event?.code}), trying connect again...`
                            );
                            console.error(event?.reason);
                            this.handleReconnect();
                        }
                    };
                    this.consumer.onmessage = (event) => {
                        const { type, args } = JSON.parse(event.data);
                        this.handleEventByType(type, args);
                    };
                    this.consumer.onerror = (error) => {
                        console.error('Instagram Consumer ERROR:');
                        console.error(error);
                    };
                    resolve(true);
                }
            } catch (error) {
                console.error('Instagram Consumer Error on set base socket events');
                console.error(error?.message);
                resolve(false);
            }
        });
    }

    open () {
        try {
            if (!this.consumer || this.consumer.readyState === WebSocket.CLOSED) {
                this.consumer = new WebSocket(this.url);
                console.log('Instagram Consumer: Waiting connection...');
                setTimeout(async () => {
                    if (this.consumer && this.consumer.readyState === WebSocket.OPEN) {
                        console.log('Instagram Consumer: Connection established OK');
                        await this.setBaseSocketEvents();
                    } else {
                        console.error(
                            'Instagram Consumer: Connection could not be established, trying again...'
                        );
                        this.handleReconnect();
                    }
                }, TIME_WAITING_CONNECTION * 1000);
            } else {
                console.log('Instagram Consumer: Already exists a connection, using it...');
                setTimeout(async () => {
                    if (this.consumer && this.consumer.readyState === WebSocket.OPEN) {
                        console.log('Instagram Consumer: Connection established OK');
                        await this.setBaseSocketEvents();
                    } else {
                        console.error(
                            'Instagram Consumer: Connection could not be established, trying again...'
                        );
                        this.handleReconnect();
                    }
                }, TIME_WAITING_CONNECTION * 1000);
            }
        } catch (error) {
            console.error('Instagram Consumer OPEN ERROR');
            console.error(error?.message);
            this.handleReconnect();
        }
    }

    close () {
        if (this.consumer && this.consumer.readyState !== WebSocket.CLOSED) {
            this.consumer.close();
            this.consumer = null;
            if (this.reconnectIntent >= MAX_RECONNECT_ATTEMPTS) {
                console.warn('Instagram Consumer MAX_RECONNECT_ATTEMPTS');
            }
            console.log('Instagram Consumer CLOSE: Connection closed');
        } else {
            console.log('Instagram Consumer CLOSE: Not exists a connection to close');
        }
    }

    handleEventByType (type, args) {
        switch (type) {
        case INSTAGRAM_EVENTS.NEW_MESSAGE:
            this.handleNewMessageEvent(args);
            break;
        case INSTAGRAM_EVENTS.MESSAGE_STATUS:
            this.handleMessageStatusEvent(args);
            break;
        case INSTAGRAM_EVENTS.NEW_CHAT:
            this.handleNewChatEvent(args);
            break;
        case INSTAGRAM_EVENTS.CHAT_ATTENDED:
            this.handleChatAttendedEvent(args);
            break;
        case INSTAGRAM_EVENTS.CHAT_TRANSFERED:
            this.handleChatTransferedEvent(args);
            break;
        case INSTAGRAM_EVENTS.CHAT_EXPIRED:
            this.handleChatExpiredEvent(args);
            break;
        default:
            break;
        }
    }

    handleReconnect () {
        this.consumerCloseNotification();
        if (this.reconnectIntent < MAX_RECONNECT_ATTEMPTS) {
            this.reconnectIntent++;
            setTimeout(() => {
                this.open();
            }, TIME_TO_RETRY * 1000);
        } else {
            this.close();
        }
    }

    handleNewMessageEvent (data = null) {
        console.log('Instagram Consumer: New Message Event received');
        if (data) STORE.dispatch('agtInstagramConversationReciveMessage', data);
    }

    handleMessageStatusEvent (data = null) {
        if (data) STORE.dispatch('agtInstagramSendMessageStatus', data);
    }

    async handleNewChatEvent (data = null) {
        await notificationEvent(
            NOTIFICATION.TITLES.INSTAGRAM_NEW_CHAT,
            $t('globals.chat_notifications.new_chat_waiting'),
            NOTIFICATION.ICONS.INFO
        );
        if (data) STORE.dispatch('agtInstagramReceiveNewChat', data);
    }

    async handleChatAttendedEvent (data) {
        await notificationEvent(
            NOTIFICATION.TITLES.INSTAGRAM_CHAT_ATTENDED,
            $t('globals.chat_notifications.chat_attended', { campaign: data.campaign_name }),
            NOTIFICATION.ICONS.INFO
        );
        if (data) STORE.dispatch('agtInstagramChatsListInit', data);
    }

    async handleChatTransferedEvent (data) {
        await notificationEvent(
            NOTIFICATION.TITLES.INSTAGRAM_CHAT_TRANSFERED,
            $t('globals.chat_notifications.chat_transferred', {
                agent: data.transfer_agent,
                from: data.from
            }),
            NOTIFICATION.ICONS.INFO
        );
        if (data) STORE.dispatch('agtInstagramReceiveNewChat', data);
    }

    async handleChatExpiredEvent (data = null) {
        await STORE.dispatch('agtInstagramRestartExpiredCoversation', {
            conversationId:
                data && data.conversation_id ? data.conversation_id : null,
            expire: data && data.expire ? data.expire : null
        });
        await notificationEvent(
            NOTIFICATION.TITLES.SUCCESS,
            $t('globals.chat_notifications.chat_reactivated'),
            NOTIFICATION.ICONS.INFO
        );
    }
}
