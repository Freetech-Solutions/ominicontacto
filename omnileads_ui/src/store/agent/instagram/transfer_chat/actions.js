/* eslint-disable no-unused-vars */
import InstagramTransferChatService from '@/services/agent/instagram/transfer_service';
import { HTTP_STATUS } from '@/globals';
import i18n from '@/i18n';
const $t = i18n.global.t.bind(i18n.global);
const transferService = new InstagramTransferChatService();

export default {
    async agtInstagramTransferChatInitData ({ commit }, { campaingId = null }) {
        try {
            if (!campaingId) {
                await commit('agtInstagramTransferChatInitAgents', []);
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
                'agtInstagramTransferChatInitAgents',
                status === HTTP_STATUS.SUCCESS ? data : []
            );
            return response;
        } catch (error) {
            console.error('agtInstagramTransferChatInitData');
            console.error(error);
            await commit('agtInstagramTransferChatInitAgents', []);
        }
    },
    async agtInstagramTransferChatSend ({ commit }, postData) {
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
