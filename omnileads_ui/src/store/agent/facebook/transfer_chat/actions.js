/* eslint-disable no-unused-vars */
import FacebookTransferChatService from '@/services/agent/facebook/transfer_service';
import { HTTP_STATUS } from '@/globals';
import i18n from '@/i18n';
const $t = i18n.global.t.bind(i18n.global);
const transferService = new FacebookTransferChatService();

export default {
    async agtFacebookTransferChatInitData ({ commit }, { campaingId = null }) {
        try {
            if (!campaingId) {
                await commit('agtFacebookTransferChatInitAgents', []);
                return {
                    status: HTTP_STATUS.ERROR,
                    message: $t('globals.chat_errors.transfer_agent_error')
                };
            }
            const response = await transferService.getActiveAgents({
                campaingId
            });
            const { status, data } = response;
            await commit(
                'agtFacebookTransferChatInitAgents',
                status === HTTP_STATUS.SUCCESS ? data : []
            );
            return response;
        } catch (error) {
            console.error('agtFacebookTransferChatInitData');
            console.error(error);
            await commit('agtFacebookTransferChatInitAgents', []);
        }
    },
    async agtFacebookTransferChatSend ({ commit }, postData) {
        const { status } = await transferService.transferToagent(postData);
        if (status === HTTP_STATUS.SUCCESS) {
            return {
                status: HTTP_STATUS.SUCCESS,
                message: $t('globals.chat_errors.transfer_success')
            };
        } else {
            return {
                status: HTTP_STATUS.ERROR,
                message: $t('globals.chat_errors.transfer_error')
            };
        }
    }
};
