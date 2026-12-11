/* eslint-disable no-unused-vars */
import Service from '@/services/agent/facebook/disposition_chat_service';
import { HTTP_STATUS } from '@/globals';
import i18n from '@/i18n';
const $t = i18n.global.t.bind(i18n.global);
export default {
    async agtFacebookDispositionChatHistoryInit ({ commit }, { id = null }) {
        try {
            if (!id) {
                await commit('agtFacebookDispositionChatHistoryInit', []);
                return {
                    status: HTTP_STATUS.ERROR,
                    message: $t('globals.chat_errors.get_disposition_history_error')
                };
            }
            const response = await Service.history({
                id
            });
            const { status, data } = response;
            await commit(
                'agtFacebookDispositionChatHistoryInit',
                status === HTTP_STATUS.SUCCESS ? data : []
            );
            return response;
        } catch (error) {
            console.error('===> ERROR al obtener historial de calificaciones');
            console.error(error);
            await commit('agtFacebookDispositionChatHistoryInit', []);
            return {
                status: HTTP_STATUS.ERROR,
                message: $t('globals.chat_errors.get_disposition_history_error')
            };
        }
    },
    async agtFacebookDispositionChatOptionsInit ({ commit }, { campaignId = null }) {
        try {
            if (!campaignId) {
                await commit('agtFacebookDispositionChatOptionsInit', []);
                return {
                    status: HTTP_STATUS.ERROR,
                    message: $t('globals.chat_errors.get_disposition_options_error')
                };
            }
            const response = await Service.options({
                campaignId
            });
            const { status, data } = response;
            await commit(
                'agtFacebookDispositionChatOptionsInit',
                status === HTTP_STATUS.SUCCESS ? data : []
            );
            return response;
        } catch (error) {
            console.error('===> ERROR al obtener opciones de calificacion');
            console.error(error);
            await commit('agtFacebookDispositionChatOptionsInit', []);
            return {
                status: HTTP_STATUS.ERROR,
                message: $t('globals.chat_errors.get_disposition_options_error')
            };
        }
    },
    async agtFacebookDispositionChatDetailInit ({ commit }, { id = null }) {
        try {
            if (!id) {
                await commit('agtFacebookDispositionChatDetailInit', null);
                return {
                    status: HTTP_STATUS.ERROR,
                    message: $t('globals.chat_errors.get_disposition_detail_error')
                };
            }
            const response = await Service.detail({
                id
            });
            const { status, data } = response;
            await commit(
                'agtFacebookDispositionChatDetailInit',
                status === HTTP_STATUS.SUCCESS ? data : null
            );
            return response;
        } catch (error) {
            console.error('===> ERROR al obtener el detalle de la calificacion');
            console.error(error);
            await commit('agtFacebookDispositionChatDetailInit', null);
            return {
                status: HTTP_STATUS.ERROR,
                message: $t('globals.chat_errors.get_disposition_detail_error')
            };
        }
    },
    async agtFacebookDispositionChatCreate (
        { commit },
        { data }
    ) {
        try {
            return await Service.create({
                data
            });
        } catch (error) {
            console.error('===> ERROR al crear calificacion');
            console.error(error);
            return {
                status: HTTP_STATUS.ERROR,
                message: $t('globals.chat_errors.create_disposition_error')
            };
        }
    },
    async agtFacebookDispositionChatUpdate (
        { commit },
        { id = null, data }
    ) {
        try {
            if (!id) {
                return {
                    status: HTTP_STATUS.ERROR,
                    message: $t('globals.chat_errors.update_disposition_error')
                };
            }
            return await Service.update({
                id,
                data
            });
        } catch (error) {
            console.error('===> ERROR al actualizar calificacion');
            console.error(error);
            return {
                status: HTTP_STATUS.ERROR,
                message: $t('globals.chat_errors.update_disposition_error')
            };
        }
    },
    agtFacebookDispositionChatSetFormFlag (
        { commit },
        flag = true
    ) {
        commit('agtFacebookDispositionChatSetFormFlag', flag);
    }
};
