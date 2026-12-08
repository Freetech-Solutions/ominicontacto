/* Copyright (C) 2018 Freetech Solutions

 This file is part of OMniLeads

 This program is free software: you can redistribute it and/or modify
 it under the terms of the GNU Lesser General Public License version 3, as published by
 the Free Software Foundation.

 This program is distributed in the hope that it will be useful,
 but WITHOUT ANY WARRANTY; without even the implied warranty of
 MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 GNU Lesser General Public License for more details.

 You should have received a copy of the GNU Lesser General Public License
 along with this program.  If not, see http://www.gnu.org/licenses/.

*/
/* global gettext interpolate */
/* global OMLAPI */
/* global tableToDataTable */
/* global OmnidialerStats */

var oml_api = undefined;
var campana_list_reload_interval = undefined;
var wombat_reloader = undefined;
var stats = undefined;
var wombat_enabled = undefined;
var campaigns_data = undefined;
var hidden_campaigns = {};
var campaignInModal = undefined;
var pacingPollInterval = undefined;
var manager = undefined;
var status_names = {};

const STATUS_FINALIZED = '3';

const PACING_POLL_MS = 5000;

$(function(){
    campaigns_data = JSON.parse($('#campaigns_data').prop('innerText'));
    status_names = JSON.parse($('#status_names').prop('innerText'));
    wombat_enabled = JSON.parse($('#wombat_enabled').prop('innerText'));
    oml_api = new OMLAPI();
    manager = new CampaignButtonManager();
    configure_campaign_actions_links();

    if (wombat_enabled){
        if ($('#wombat_state').length > 0)
            wombat_reloader = new WombatReloader();
    }
    else {
        var notifications = new NotificationSocket();
        notifications.startNotificationSocket();
        stats = new OmnidialerStatsUpdater(notifications);
    }
    $('#modal_ventana').on('hidden.bs.modal', function(e) {
        stopPacingPoll();
        campaignInModal = undefined;
    });

    tableToDataTable(
        [
            null,
            { orderable: false },
            { orderable: false },
            { orderable: false },
            { orderable: false },
            { orderable: false },
            { orderable: false },
            { orderable: false },
        ]
    );

});

$(function(){

    if (wombat_enabled) {
        startWindowRefresh();
    }
    $('.btn-submit').click(function (){
        var campana_id = $(this).attr('id');
        var action = $(this).attr('name');
        submit_form(campana_id, action);
    });

    function submit_form(campana_id, action){
        $('#campana_id').val(campana_id);
        $('#form_estados_campanas').attr('action', action);
        $('#form_estados_campanas').submit();
    }
});

function startWindowRefresh() {
    campana_list_reload_interval = setInterval(function() {
        window.location.reload(true);
    }, 180000);
}

function stopWindowRefresh() {
    if (campana_list_reload_interval != undefined) {
        clearInterval(campana_list_reload_interval);
        campana_list_reload_interval = undefined;
    }
}

function mostrar_detalle_campana(pk_campana) {
    stopPacingPoll();
    if ($('#modal_ventana').attr('first-time') == 'true'){
        $('#modal_ventana').attr('first-time', 'false');
    }
    else{
        $('#modal_ventana').fadeOut('slow');
    }
    $('#modal_ventana').html('');

    oml_api.getDialerCampaignDetails(pk_campana, function(data) {
        campaignInModal = pk_campana;
        $('#modal_ventana').html(data);
        $('#modal_ventana').fadeIn('slow');
        startPacingPoll(pk_campana);
    });
}

function stopPacingPoll() {
    if (pacingPollInterval != undefined) {
        clearInterval(pacingPollInterval);
        pacingPollInterval = undefined;
    }
}

function startPacingPoll(pk_campana) {
    stopPacingPoll();
    if ($('#id_PACING_MODE').length === 0) {
        return;
    }
    pacingPollInterval = setInterval(function() {
        if (campaignInModal != pk_campana) {
            return;
        }
        oml_api.getDialerCampaignPacing(pk_campana, function(data) {
            if (campaignInModal != pk_campana) {
                return;
            }
            updatePacingDom(data && data.pacing);
        });
    }, PACING_POLL_MS);
}

function _pacingDash(value) {
    if (value === null || value === undefined || value === '') {
        return '—';
    }
    return value;
}

function _pacingRatioPct(value) {
    if (value === null || value === undefined || value === '') {
        return '—';
    }
    return (Number(value) * 100).toFixed(1) + '%';
}

function _pacingFloat(value, digits) {
    if (value === null || value === undefined || value === '') {
        return '—';
    }
    return Number(value).toFixed(digits);
}

function updatePacingDom(pacing) {
    if ($('#id_PACING_MODE').length === 0) {
        return;
    }
    if (!pacing) {
        $('#id_PACING_EMPTY').show();
        return;
    }
    $('#id_PACING_EMPTY').hide();
    $('#id_PACING_MODE').text(_pacingDash(pacing.MODE));
    $('#id_PACING_REASON').text(_pacingDash(pacing.REASON));
    $('#id_PACING_GAMMA').text(_pacingFloat(pacing.GAMMA, 3));
    $('#id_PACING_C_DIAL').text(_pacingDash(pacing.C_DIAL));
    $('#id_PACING_P_HIT').text(_pacingRatioPct(pacing.P_HIT));
    $('#id_PACING_DROP_RATE').text(_pacingRatioPct(pacing.DROP_RATE));
    $('#id_PACING_A_FREE').text(_pacingFloat(pacing.A_FREE, 2));
    $('#id_PACING_A_EXPECTED').text(_pacingFloat(pacing.A_EXPECTED, 2));
    $('#id_PACING_C_RINGING').text(_pacingDash(pacing.C_RINGING));
    $('#id_PACING_THROTTLE_STREAK').text(_pacingDash(pacing.THROTTLE_STREAK));
    if (pacing.THROTTLE_LATCHED === null || pacing.THROTTLE_LATCHED === undefined ||
            pacing.THROTTLE_LATCHED === '') {
        $('#id_PACING_THROTTLE_LATCHED').text('—');
    } else {
        $('#id_PACING_THROTTLE_LATCHED').text(
            Number(pacing.THROTTLE_LATCHED) ? gettext('sí') : gettext('no'));
    }
    $('#id_PACING_EVENT').text(pacing.EVENT ? pacing.EVENT : '—');
    $('#id_PACING_TS').text(_pacingDash(pacing.TS));
}

function mostrar_campanas_dialer_ocultas() {
    oml_api.getHiddenDialerCampaigns(function (data) {
        $('#campaign_block_4').replaceWith(data);
        hidden_campaigns = JSON.parse($('#hidden_campaigns').prop('innerText'));
        for (let camp_id in hidden_campaigns){
            manager.setCampaignButtons(camp_id, '4');
        }
    });
}

function configure_campaign_actions_links(){
    for (let camp_id in campaigns_data){
        manager.setCampaignButtons(camp_id, campaigns_data[camp_id].status);
    }
    $('.action_for_campaign').on('click', submit_action_for_campaign);
}

function submit_action_for_campaign() {
    let url = $(this).attr('value');
    $('#option_dialer').attr('action', url);
    let campaign_id = $(this).attr('camp-id');
    if (campaign_id != undefined)
        $('#campana_pk').val(campaign_id);
    else
        $('#campana_pk').val('');
    $('#option_dialer').submit();
}


const STATE_DOWN = 'DOWN';
const STATE_STARTING = 'STARTING';
const STATE_READY = 'READY';

class WombatReloader {

    constructor() {
        this.wombat_state = $('#wombat_state').val();
        this.setUp();
    }

    setUp() {
        if (this.wombat_state != undefined) {
            var self = this;
            $('#submit_restart_wombat').click(function() {self.reload_wombat();});
            $('#submit_stop_wombat').click(function() {self.stop_wombat();});
            $('#submit_start_wombat').click(function() {self.start_wombat();});
            $('#submit_sync_wombat').click(function() {self.getWombatState();});
            this.configureButtons();
        }
    }

    configureButtons() {
        if (this.wombat_state == STATE_READY) {
            this.enableReload();
        }
        else {
            this.disableReload();
            let delta = $('#wombat_uptime').html();
            delta = delta.replaceAll(new RegExp('[${():}]', 'gi'), '');
            delta = delta.replace(/^.*,(?=[^,]*$)/, '');
            if (delta > 30){
                $('#submit_restart_wombat').prop('disabled', false);
            }
        }
    }

    reload_wombat() {
        stopWindowRefresh();
        var self = this;
        this.disableReload();
        oml_api.restartWombatDialer(
            function(data) { self.reloadingStart(data); },
            function(data) { self.reloadError(data); }
        );
    }

    reloadingStart(data) {
        var self = this;
        this.wombat_state = data['OML-state'];
        setTimeout(function() { self.getReloadState(); }, 10000);
    }

    reloadError(data) {
        var self = this;
        if (data===undefined) {
            $.growl.error({
                'title': gettext('Error de conexión'),
                'message': gettext('No fue posible refrescar.'),
                'duration': 5000});
            startWindowRefresh();
        }
        else {
            this.wombat_state = data['OML-state'];
            console.log(data['message']);
            setTimeout(function() { self.getReloadState(); }, 10000);
        }
    }

    getReloadState() {
        var self = this;
        oml_api.getWombatState(
            function(data) { self.checkReloadState(data); },
            function(data) { self.reloadError(data); }
        );
    }

    checkReloadState(data) {
        if (data['OML-state'] == STATE_READY) {
            this.wombat_state = data['OML-state'];
            $('#wombat_uptime').html('(' + data['uptime'] + ')');
            this.reloaded();
        }
        else {
            var self = this;
            setTimeout(function() { self.getReloadState(); }, 16000);
        }
    }

    getWombatState() {
        var self = this;
        oml_api.getWombatState(
            function(data) { self.updateState(data); },
            function(data) { self.commandError(data); }
        );
    }

    stop_wombat() {
        var self = this;
        oml_api.stopWombatDialer(
            function(data) { self.updateState(data); },
            function(data) { self.commandError(data); }
        );
    }

    start_wombat() {
        var self = this;
        oml_api.startWombatDialer(
            function(data) { self.updateState(data); },
            function(data) { self.commandError(data); }
        );
    }

    updateState(data) {
        console.log('UPDATE STATE:');
        console.log(data);
        console.log(data['state']);
        $('#wombat_uptime').html('(' + data['uptime'] + ')');
        if (data['state'] == 'READY'){
            this.enableReload();
            $('#submit_stop_wombat').prop('disabled', false);
            $('#submit_start_wombat').prop('disabled', true);
        }
        else if (data['state'] == 'DOWN'){
            this.disableReload();
            $('#wombat_state_label').html(gettext('Detenido'));
            $('#submit_stop_wombat').prop('disabled', true);
            $('#submit_start_wombat').prop('disabled', false);
        }
        else {
            this.disableReload();
            $('#wombat_state_label').html(data['state']);
            $('#submit_stop_wombat').prop('disabled', false);
            $('#submit_start_wombat').prop('disabled', false);
        }

    }

    commandError(error) {
        $.growl.error({
            'title': gettext('Error en el comando'),
            'message': gettext('Fallo en la ejecución del comando.'),
            'duration': 5000});
    }


    reloaded(data) {
        this.enableReload();
        startWindowRefresh();
    }

    enableReload() {
        $('#wombat_state_label').html(gettext('Listo'));
        $('#wombat_state_label').css('color', 'green');
        $('#submit_restart_wombat').prop('disabled', false);

    }

    disableReload() {
        $('#wombat_state_label').html(gettext('Refrescando'));
        $('#wombat_state_label').css('color', 'red');
        $('#submit_restart_wombat').prop('disabled', true);
    }

}


class NotificationSocket {
    constructor() {
        /* eventsCallbacks */
        this.eventsCallbacks = {
            onNotification: $.Callbacks(),
        };
    }

    startNotificationSocket() {
        const url = 'wss://' + window.location.host + '/channels/omnidialer';
        const rws = new ReconnectingWebSocket(url, [], {
            connectionTimeout: 10000,
            maxReconnectionDelay: 3000,
            minReconnectionDelay: 1000,
        });

        rws.onopen = () => {
            console.log('Websocket Connected');
            rws.send(JSON.stringify({
                action: 'subscribe',
                payload: { service: 'dialer_stats' }
            }));
        };

        var self = this;
        rws.addEventListener('message', function(e) {
            const event_data = JSON.parse(e.data);
            if (event_data.type == 'stats')
                self.eventsCallbacks.onNotification.fire(event_data.args);
        });
    }
}

class OmnidialerStatsUpdater {
    constructor(notifications) {
        let self = this;
        this.notifications = notifications;
        this.notifications.eventsCallbacks.onNotification.add(function(event_data){
            switch (event_data.type) {
            case 'STATS':
                self.updateStats(event_data.camp_id, event_data);
                break;
            case 'CALLS':
                self.updateOpenPstnChannels(event_data.camp_id, event_data.calls);
                break;
            case 'EXPIRATION':
                self.notifyExpiration(event_data.camp_id);
                break;
            case 'CONTACTS_CONSUMED':
                self.notifyContactsConsumed(event_data.camp_id);
                break;
            case 'ALMOST_NO_CONTACTS':
                self.notifyAlmostNoContacts(event_data.camp_id);
                break;
            case 'STATUSCHANGE':
                self.notifyStatusChange(event_data.camp_id, event_data.status);
                break;
            // case 'EVENT':
            //     self.notifyEvent(event_data.camp_id);
            //     break;
            // default:
            //     console.log('Irrelevant type: ', event_data.type);
            //     break;
            }
        });
    }

    updateOpenPstnChannels(camp_id, calls){
        if (Number(campaignInModal) === Number(camp_id)){
            $('#id_OPEN_PSTN_CHANNELS').html(Number(calls));
        }
    }

    notifyExpiration(camp_id){
        $.growl.notice({
            'title': campaigns_data[camp_id]['name'],
            message: gettext('La campaña ha expirado'),
            duration: 5000
        });
    }

    notifyContactsConsumed(camp_id){
        $.growl.notice({
            'title': campaigns_data[camp_id]['name'],
            message: gettext('Se han consumido todos los contactos de la campaña'),
            duration: 5000
        });
    }

    notifyAlmostNoContacts(camp_id){
        $.growl.warning({
            'title': campaigns_data[camp_id]['name'],
            message: gettext('Pocos contactos por llamar'),
            duration: 5000
        });
    }

    notifyStatusChange(camp_id, status){
        // # 'type': 'STATUSCHANGE', 'camp_id': id_campaign, 'status': new_status
        let campaign = campaigns_data[camp_id];
        let previous_status = campaign === undefined ? undefined : campaign.status;
        let message = interpolate(gettext('Nuevo estado: %s'),
            [status_names[status] || status]);

        let $row = $('#camp-data-' + camp_id);
        let $target_tbody = $('#campaign_table_' + status + ' tbody');
        if ($row.length > 0 && $target_tbody.length > 0) {
            let $source_tbody = $row.parent();
            $('#empty-' + status).closest('tr').remove();
            $row.appendTo($target_tbody);
            if ($source_tbody.children('tr').length == 0)
                $source_tbody.append(this.emptyTableRow($source_tbody));
            manager.setCampaignButtons(camp_id, status);
        }
        else if ($row.length == 0 && previous_status == STATUS_FINALIZED) {
            // Las finalizadas están paginadas: la fila puede no estar en la página actual
            message += '. ' + gettext('Refresque la página para verla');
        }

        if (campaign !== undefined)
            campaign.status = status;

        $.growl.notice({
            'title': campaign === undefined ? interpolate(gettext('Campaña %s'), [camp_id])
                : campaign.name,
            message: message,
            duration: 5000
        });
    }

    emptyTableRow($tbody) {
        // Igual a la fila {% empty %} de campana_list_table.html
        let $table = $tbody.closest('table');
        let state = $table.attr('id').replace('campaign_table_', '');
        let $td = $('<td>')
            .attr('id', 'empty-' + state)
            .attr('colspan', $table.find('thead th').length)
            .text(gettext('No existen campañas'));
        return $('<tr>').append($td);
    }

    updateStats(camp_id, stats_data){
        if (campaignInModal == camp_id){
            if (Object.hasOwn(stats_data, 'ATTEMPTED_CALLS')){
                $('#id_ATTEMPTED_CALLS').html(stats_data.ATTEMPTED_CALLS);
            }
            if (Object.hasOwn(stats_data, 'CONTACTED SUCCESSFULLY')){
                let finalized_ok = Number(stats_data['CONTACTED SUCCESSFULLY']);
                $('#id_CONTACTED_SUCCESSFULLY').val(finalized_ok);
                let finalized = finalized_ok + Number($('#id_FINALIZED_WITH_NO_CONTACT').val());
                $('#id_FINALIZED').html(finalized);
            }
            if (Object.hasOwn(stats_data, 'FINALIZED WITH NO CONTACT')){
                let finalized_no = Number(stats_data['FINALIZED WITH NO CONTACT']);
                $('#id_FINALIZED_WITH_NO_CONTACT').val(finalized_no);
                let finalized = finalized_no + Number($('#id_CONTACTED_SUCCESSFULLY').val());
                $('#id_FINALIZED').html(finalized);
            }
            if (Object.hasOwn(stats_data, 'PENDING_INITIAL_CONTACT_ATTEMPTS')){
                let pending_initial = Number(stats_data['PENDING_INITIAL_CONTACT_ATTEMPTS']);
                $('#id_PENDING_INITIAL_CONTACT_ATTEMPTS').val(pending_initial);
                let pending_attempts = Number($('#id_NO_CONTACTS_WITH_PENDING_ATTEMPTS').html());
                let pending = pending_initial + pending_attempts;
                $('#id_PENDING').html(pending);
            }
            if (Object.hasOwn(stats_data, 'NO CONTACTS WITH PENDING ATTEMPTS')){
                let pending_attempts = Number(stats_data['NO CONTACTS WITH PENDING ATTEMPTS']);
                $('#id_NO_CONTACTS_WITH_PENDING_ATTEMPTS').html(pending_attempts);
                let pending_initial = Number($('#id_PENDING_INITIAL_CONTACT_ATTEMPTS').val());
                let pending = pending_attempts + pending_initial;
                $('#id_PENDING').html(pending);
            }
            // Contactos llamados = success + no-contact + reintentos abiertos
            if (Object.hasOwn(stats_data, 'CONTACTED SUCCESSFULLY') ||
                Object.hasOwn(stats_data, 'FINALIZED WITH NO CONTACT') ||
                Object.hasOwn(stats_data, 'NO CONTACTS WITH PENDING ATTEMPTS')){
                let contacts_called = Number($('#id_CONTACTED_SUCCESSFULLY').val()) +
                    Number($('#id_FINALIZED_WITH_NO_CONTACT').val()) +
                    Number($('#id_NO_CONTACTS_WITH_PENDING_ATTEMPTS').html());
                $('#id_CONTACTS_CALLED').html(contacts_called);
            }
        }
    }

    notifyEvent(camp_id, event_data){
        // # 'type': 'EVENT', 'camp_id': id_campaign, 'data': ari_event_data
    }

}

class CampaignButtonManager {
    /* Sets campaign controls according to Campaign State */
    setCampaignButtons(camp_id, camp_status){
        let visible_items = STATE_ITEMS[camp_status];
        ITEMS.forEach(item => {
            if (visible_items.indexOf(item) == -1) {
                $('#camp-' + camp_id + '-' + item).hide();
            }
            else {
                $('#camp-' + camp_id + '-' + item).show();
            }
            // For deleted campaigns
            if (item == 'hide'){
                let hidden = Object.hasOwn(hidden_campaigns, camp_id) && hidden_campaigns[camp_id];
                if (hidden){
                    $('#camp-' + camp_id + '-hide').hide();
                }
            }
            if (item == 'show'){
                let hidden = Object.hasOwn(hidden_campaigns, camp_id) && hidden_campaigns[camp_id];
                if (!hidden){
                    $('#camp-' + camp_id + '-show').hide();
                }
            }
        });
    }
}

const ITEMS = [
    'name', 'detail', 'database', 'start', 'activate', 'edit', 'anis', 'queue', 'pause', 'recycle',
    'end', 'grant', 'add-one', 'add-many', 'block', 'agendas', 'incidence', 'config', 'delete',
    'show', 'hide'];

const STATE_ITEMS = {
    // Active
    '2': [
        'detail', 'edit', 'anis', 'queue', 'pause', 'end', 'grant', 'add-one', 'add-many',
        'block', 'agendas', 'incidence', 'config', 'delete'
    ],
    // Paused
    '5': ['detail', 'activate', 'edit', 'anis', 'queue', 'recycle', 'end', 'grant', 'incidence',
        'config', 'delete'
    ],
    // Inactive
    '6': ['name', 'database', 'start', 'edit', 'anis', 'queue', 'end', 'grant', 'incidence',
        'config', 'delete'
    ],
    // Ended
    '3': ['detail', 'database', 'start', 'recycle', 'grant', 'delete'
    ],
    // Deleted
    '4': ['name', 'incidence', 'config', 'delete', 'show', 'hide'
    ],
};
