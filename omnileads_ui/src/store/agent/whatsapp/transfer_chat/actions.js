/* eslint-disable no-unused-vars */
import WhatsappTransferChatService from '@/services/agent/whatsapp/transfer_service';
import { HTTP_STATUS } from '@/globals';
import i18n from '@/i18n';
const $t = i18n.global.t.bind(i18n.global);
const transferService = new WhatsappTransferChatService();

export default {
    async agtWhatsTransferChatInitData (
        { commit },
        { campaingId = null, conversationId = null }
    ) {
        try {
            if (!campaingId || !conversationId) {
                await commit('agtWhatsTransferChatInitAgents', []);
                await commit('agtWhatsTransferChatInitCampaigns', []);
                return {
                    status: HTTP_STATUS.ERROR,
                    message: $t('globals.chat_errors.transfer_data_error')
                };
            }
            const [agentsResponse, campaignsResponse] = await Promise.all([
                transferService.getActiveAgents({ campaingId }),
                transferService.getActiveCampaigns({ conversationId })
            ]);
            const { status, data } = agentsResponse;
            await commit(
                'agtWhatsTransferChatInitAgents',
                status === HTTP_STATUS.SUCCESS ? data : []
            );
            await commit(
                'agtWhatsTransferChatInitCampaigns',
                campaignsResponse.status === HTTP_STATUS.SUCCESS ? campaignsResponse.data : []
            );
            return agentsResponse;
        } catch (error) {
            console.error('agtWhatsTransferChatInitData');
            console.error(error);
            await commit('agtWhatsTransferChatInitAgents', []);
            await commit('agtWhatsTransferChatInitCampaigns', []);
        }
    },
    async agtWhatsTransferChatSend ({ commit }, postData) {
        const serviceResponse = postData.targetType === 'campaign'
            ? await transferService.transferToCampaign(postData)
            : await transferService.transferToagent(postData);
        const { status } = serviceResponse;
        if (status === HTTP_STATUS.SUCCESS) {
            return {
                status: HTTP_STATUS.SUCCESS,
                message: postData.targetType === 'campaign'
                    ? $t('globals.chat_errors.transfer_campaign_success')
                    : $t('globals.chat_errors.transfer_success')
            };
        } else {
            return {
                status: HTTP_STATUS.ERROR,
                message: postData.targetType === 'campaign'
                    ? $t('globals.chat_errors.transfer_campaign_error')
                    : $t('globals.chat_errors.transfer_error')
            };
        }
    }
};
