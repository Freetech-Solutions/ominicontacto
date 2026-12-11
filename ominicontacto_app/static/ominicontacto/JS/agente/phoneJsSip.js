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

/* Requirements:  * /
    - config.js
/* ----------------*/
/* globals JsSIP phone_logger OMLAPI gettext */

/**********   Constants   **********/
var UNPAUSE_CODE = '0077UNPAUSE';
var LOGIN_CODE = '0077LOGIN';
var SPECIAL_CODE_PREFIX = '0077';

var DIRECT_TRANSFER = '1';
var CONSULTATIVE_TRANSFER = '2';
var CAMPAIGN_TRANSFER = '3';

var ORIGIN_INBOUND = 'INBOUND';
var ORIGIN_DIALER = 'DIALER';
var ORIGIN_CLICK2CALL = 'MANUAL';
var ORIGIN_CLICK2CALL_PREVIEW = 'MANUAL';
var ORIGIN_MANUAL = 'MANUAL';
var ORIGIN_OFF_CAMPAIGN = 'OUTCAMPAIGN';
var ORIGIN_AGENT_CALL = 'AGENT';

/* TODO: Revisar utilidad y borrar
var ORIGIN_IDS = {};
ORIGIN_IDS[ORIGIN_MANUAL] = 1;
ORIGIN_IDS[ORIGIN_DIALER] = 2;
ORIGIN_IDS[ORIGIN_INBOUND] = 3;
ORIGIN_IDS[ORIGIN_CLICK2CALL_PREVIEW] = 4;
ORIGIN_IDS[ORIGIN_CLICK2CALL] = 6;

ORIGIN_IDS[ORIGIN_OFF_CAMPAIGN] = 5?;    // NOTA: Ver cual es el codigo que tendran
ORIGIN_IDS[ORIGIN_AGENT_CALL] = 5?;    // NOTA: Ver cual es el codigo que tendran
/**/

var DESTINATION_AGENT = 1;
var DESTINATION_EXTERNAL = 2;

class PhoneJS {
    constructor(agent_id, sipExtension, sipSecret, KamailioHost, WebSocketPort, WebSocketHost, local_audio, remote_audio) {
        /* Config */
        this.agent_id = agent_id;
        this.sipExtension = sipExtension;
        this.sipSecret = sipSecret;
        this.KamailioHost = KamailioHost;
        this.WebSocketPort = WebSocketPort;
        this.WebSocketHost = WebSocketHost;

        /* Components / Colaborators */
        this.userAgent = undefined;
        this.currentSession = undefined;

        this.local_audio = local_audio;
        this.remote_audio = remote_audio;

        /* Local Variables */
        this.callTimeoutHandler = undefined;
        this.transferTimeoutHandler = undefined;

        /* eventsCallbacks */
        this.eventsCallbacks = {
            onUserAgentRegistered: $.Callbacks(),
            onUserAgentUnregistered: $.Callbacks(),
            onUserAgentDisconnect: $.Callbacks(),
            onUserAgentRegisterFail: $.Callbacks(),
            onAgentLoginFail: $.Callbacks(),

            onAgentPaused: $.Callbacks(),
            onAgentPauseFail: $.Callbacks(),
            onAgentUnpaused: $.Callbacks(),
            onAgentUnPauseFail: $.Callbacks(),

            onCallConnected:  $.Callbacks(),
            onOutCallFailed: $.Callbacks(),
            onCallEnded: $.Callbacks(),

            onCallReceipt: $.Callbacks(),
            onTransferReceipt: $.Callbacks(),

            onTransferDialed: $.Callbacks(),

            onSessionFailed: $.Callbacks(),

            onRingingEnd: $.Callbacks(),

            onUserDeniedMediaAccess: $.Callbacks(),

        };
    }

    startSipSession() {
        var socket = new JsSIP.WebSocketInterface('wss://' + this.WebSocketHost + ':' + this.WebSocketPort + '/ws' );
        var config = {
            sockets: [ socket ],
            uri: 'sip:' + this.sipExtension + '@' + this.KamailioHost,
            password: this.sipSecret,
            realm: this.KamailioHost,
            hack_ip_in_contact: true,
            session_timers: false,
            register_expires: 120
            // JsSIP 3.x ignores UA-level pcConfig; pass it in session.answer()/connect() options.
        };

        // Inicializar Sesion de Websocket con Kamailio  'Hacer Login'
        if (this.sipExtension && this.sipSecret) {
            this.userAgent = new JsSIP.UA(config);
            this.userAgent.start();
            this.subscribeToUserAgentEvents();
        }
    }

    logout() {
        var options = {
            all: true
        };
        this.userAgent.terminateSessions();
        this.userAgent.unregister(options);
    }

    hangUp(play_stop_sound=true) {
        if (play_stop_sound) {
            this.Sounds('', 'stop');
        }
        this.userAgent.terminateSessions();
    }

    /******  Eventos User Agent  *******/
    subscribeToUserAgentEvents() {
        var self = this;
        /* -- SIP registration events -- */
        //Connects to the WebSocket server
        this.userAgent.on('registered', function(e) { // cuando se registra la entidad SIP
            phone_logger.log('User Agent: registered');
            self.eventsCallbacks.onUserAgentRegistered.fire();
        });
        this.userAgent.on('registrationFailed', function(e) { // cuando falla la registracion
            phone_logger.log('User Agent: registrationFailed');
            self.eventsCallbacks.onUserAgentRegisterFail.fire();
        });
        this.userAgent.on('unregistered', function(e) {
            phone_logger.log('User Agent: unregistered');
            self.eventsCallbacks.onUserAgentUnregistered.fire();
        });

        /* -- WebSocket connection events -- */
        this.userAgent.on('disconnected', function(e) {
            phone_logger.log('User Agent: disconnected');
            self.eventsCallbacks.onUserAgentDisconnect.fire();
        });
        this.userAgent.on('connected', function(e) {phone_logger.log('User Agent: connected');});

        /*      --  New incoming or outgoing call event  --
           La sesion se crea al: Llamar, recibir llamada, des/Pausar, Hacer Login
           Si el originator es 'local': Llamar, des/pausar, login
           Si es 'remote': Puede ser recibir llamada, click2Call, Recibir transferencia
        */
        this.userAgent.on('newRTCSession', function(e) {
            phone_logger.log('newRTCSession');
            // Si cae una nueva session mientras hay otra activa se la rechaza.
            if (self.currentSession !== undefined){
                e.session.terminate();
                return;
            }


            self.invite_request = e.request;
            self.currentSession = e.session;
            self.session_data = new SessionData(self.currentSession,
                self.local_call,
                self.invite_request,
                e.originator);

            // Session Events
            self.currentSession.on('failed', function(e) {
                phone_logger.log('session: failed');
                self.Sounds('', 'stop');
                if (e.cause == 'User Denied Media Access') {
                    self.eventsCallbacks.onUserDeniedMediaAccess.fire();
                    return;
                }
                phone_logger.log(`Error: ${e.cause}`);
                if (self.session_data.is_call) {
                    self.eventsCallbacks.onSessionFailed.fire();
                    self.eventsCallbacks.onRingingEnd.fire();
                }
            });

            self.currentSession.on('confirmed', function(e) {
                // Aca si puedo decir que esta establecida
                phone_logger.log('session: confirmed');
                if (self.session_data.is_call) {
                    var phone_number = self.session_data.is_remote?
                        self.session_data.from :
                        self.local_call.numberToCall;
                    self.eventsCallbacks.onCallConnected.fire(phone_number);
                }
            });

            self.currentSession.on('accepted', function() { // cuando se establece una llamada
                phone_logger.log('session: accepted');
                self.Sounds('', 'stop');
            });

            // Llamada puede ser por: REGISTER - LOGIN, (UN)PAUSA, Manual
            //                        IN, Dialer, Preview, Click2Call, Transfer.
            self.currentSession.on('ended', function() { // Cuando Finaliza la llamada
                phone_logger.log('session: ended');
                // Verificar que session_data existe antes de acceder a sus propiedades
                // Esto puede ocurrir si la sesión ya fue limpiada previamente (ej: en transferencia asistida)
                if (self.session_data && self.session_data.is_call){
                    phone_logger.log('PhoneJS: onCallEnded');
                    self.eventsCallbacks.onCallEnded.fire();
                }
                else {
                    self.cleanLastCallData();
                }
            });
            // TODO: SACAR ESTO, SOLO ESTA PARA DEBUG
            self.currentSession.on('succeeded', function() {phone_logger.log('session: succeeded');});

            if (self.session_data.is_remote) {
                self.Sounds('In', 'play');
                if (self.session_data.is_transfered) {
                    self.eventsCallbacks.onTransferReceipt.fire(self.session_data); // Pasar un TransferData?
                }
                else {
                    self.eventsCallbacks.onCallReceipt.fire(self.session_data); // Pasar un ReceivedCallData?
                }
            }

        });
    }

    getPcConfig() {
        // No STUN/TURN: media is always browser <-> RTPengine (no P2P).
        // Empty iceServers keeps ICE gathering fast so JsSIP can send 200 OK
        // before Asterisk cancels the INVITE.
        return { iceServers: [] };
    }

    subscribeToSessionConnectionEvents() {
        var self = this;
        var pc = this.currentSession && this.currentSession.connection;
        if (!pc) {
            return;
        }

        var attachRemoteStream = function(stream) {
            if (stream) {
                self.remote_audio.srcObject = stream;
            }
        };

        // Prefer RTCPeerConnection 'track' (WebRTC modern). 'addstream' is removed in
        // Firefox and deprecated in Chromium — without it remote audio never attaches.
        if (typeof pc.addEventListener === 'function' && 'ontrack' in pc) {
            pc.addEventListener('track', function(event) {
                phone_logger.log('currentSession.connection: track');
                if (event.streams && event.streams[0]) {
                    attachRemoteStream(event.streams[0]);
                } else if (event.track) {
                    attachRemoteStream(new MediaStream([event.track]));
                }
            });
        } else {
            pc.addEventListener('addstream', function(event) {
                phone_logger.log('currentSession.connection: addstream');
                attachRemoteStream(event.stream);
            });
        }

        // Cover a race where track already fired during answer() before we subscribed.
        if (typeof pc.getReceivers === 'function') {
            var tracks = [];
            pc.getReceivers().forEach(function(receiver) {
                if (receiver.track) {
                    tracks.push(receiver.track);
                }
            });
            if (tracks.length) {
                attachRemoteStream(new MediaStream(tracks));
            }
        } else if (typeof pc.getRemoteStreams === 'function') {
            var remoteStreams = pc.getRemoteStreams();
            if (remoteStreams && remoteStreams[0]) {
                attachRemoteStream(remoteStreams[0]);
            }
        }
    }

    /* FUNCTIONS */

    putOnHold() {
        phone_logger.log('----------\nset Hold');
        this.currentSession.hold();
    }

    releaseHold() {
        phone_logger.log('----------\nrelease Hold');
        this.currentSession.unhold();
    }

    dialTransfer(transfer) {
        var self = this;
        if (transfer.is_blind) {
            // Validar que hay una sesión activa
            if (!this.currentSession) {
                phone_logger.log('Error: No hay una sesión activa para realizar la transferencia');
                var error_message = gettext('No hay una llamada activa para transferir.');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
                return;
            }

            // Validar que tenemos los datos necesarios
            if (!transfer.destination) {
                phone_logger.log('Error: transfer.destination no está definido');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: gettext('No se especificó el destino de la transferencia.')
                    });
                } else {
                    alert(gettext('No se especificó el destino de la transferencia.'));
                }
                return;
            }

            // Validar que session_data existe
            if (!this.session_data) {
                phone_logger.log('Error: session_data no está definido');
                var error_message = gettext('No se pudo obtener la información de la sesión para la transferencia.');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
                return;
            }

            // Validar que remote_call existe
            if (!this.session_data.remote_call) {
                phone_logger.log('Error: session_data.remote_call no está definido');
                var error_message = gettext('No se pudo obtener la información de la llamada para la transferencia.');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
                return;
            }

            // Obtener call_id de la sesión actual
            var call_id = this.session_data.remote_call.call_id;

            if (!call_id) {
                phone_logger.log('Error: call_id no está disponible en session_data.remote_call');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: gettext('No se pudo obtener el ID de la llamada para la transferencia.')
                    });
                } else {
                    alert(gettext('No se pudo obtener el ID de la llamada para la transferencia.'));
                }
                return;
            }

            // Validar que agent_id existe
            var agent_id = this.agent_id;
            if (!agent_id) {
                phone_logger.log('Error: agent_id no está definido');
                var error_message = gettext('No se pudo obtener el ID del agente para la transferencia.');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
                return;
            }

            // Crear instancia de OMLAPI
            var oml_api = new OMLAPI();

            // Callbacks
            var callback_ok = function() {
                phone_logger.log('Transferencia ciega iniciada exitosamente');
                self.eventsCallbacks.onTransferDialed.fire(transfer);
            };

            var callback_error = function(error_info) {
                phone_logger.log('Error al iniciar la transferencia ciega');
                var error_message = gettext('No se pudo iniciar la transferencia. Intente nuevamente.');
                
                // Si hay información adicional del error, intentar usarla
                if (error_info && error_info.message) {
                    error_message = error_info.message;
                } else if (error_info && typeof error_info === 'string') {
                    error_message = error_info;
                }
                
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
            };

            // Validar que el tipo de transferencia es válido
            var transfer_type_valid = transfer.is_to_agent || transfer.is_to_campaign || 
                                      transfer.is_to_number || transfer.is_quick_contact;
            if (!transfer_type_valid) {
                phone_logger.log('Error: Tipo de transferencia no válido');
                var error_message = gettext('El tipo de transferencia especificado no es válido.');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
                return;
            }

            // Llamar al método de API correspondiente según el tipo de transferencia
            if (transfer.is_to_agent) {
                oml_api.transferBlindAgent(call_id, transfer.destination, agent_id, callback_ok, callback_error);
            } else if (transfer.is_to_campaign) {
                oml_api.transferBlindCampaign(call_id, transfer.destination, agent_id, callback_ok, callback_error);
            } else if (transfer.is_to_number || transfer.is_quick_contact) {
                oml_api.transferBlindEndpoint(call_id, transfer.destination, agent_id, callback_ok, callback_error);
            }
        } else if (transfer.is_consultative) {
            // Validar que hay una sesión activa
            if (!this.currentSession) {
                phone_logger.log('Error: No hay una sesión activa para realizar la transferencia consultativa');
                var error_message = gettext('No hay una llamada activa para transferir.');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
                return;
            }

            // Validar que tenemos los datos necesarios
            if (!transfer.destination) {
                phone_logger.log('Error: transfer.destination no está definido');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: gettext('No se especificó el destino de la transferencia.')
                    });
                } else {
                    alert(gettext('No se especificó el destino de la transferencia.'));
                }
                return;
            }

            // Validar que session_data existe
            if (!this.session_data) {
                phone_logger.log('Error: session_data no está definido');
                var error_message = gettext('No se pudo obtener la información de la sesión para la transferencia.');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
                return;
            }

            // Validar que remote_call existe
            if (!this.session_data.remote_call) {
                phone_logger.log('Error: session_data.remote_call no está definido');
                var error_message = gettext('No se pudo obtener la información de la llamada para la transferencia.');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
                return;
            }

            // Obtener call_id de la sesión actual
            var call_id = this.session_data.remote_call.call_id;

            if (!call_id) {
                phone_logger.log('Error: call_id no está disponible en session_data.remote_call');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: gettext('No se pudo obtener el ID de la llamada para la transferencia.')
                    });
                } else {
                    alert(gettext('No se pudo obtener el ID de la llamada para la transferencia.'));
                }
                return;
            }

            // Validar que agent_id existe
            var agent_id = this.agent_id;
            if (!agent_id) {
                phone_logger.log('Error: agent_id no está definido');
                var error_message = gettext('No se pudo obtener el ID del agente para la transferencia.');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
                return;
            }

            // Crear instancia de OMLAPI
            var oml_api = new OMLAPI();

            // Callbacks
            var callback_ok = function() {
                phone_logger.log('Transferencia consultativa iniciada exitosamente');
                self.eventsCallbacks.onTransferDialed.fire(transfer);
            };

            var callback_error = function(error_info) {
                phone_logger.log('Error al iniciar la transferencia consultativa');
                var error_message = gettext('No se pudo iniciar la transferencia. Intente nuevamente.');
                
                // Si hay información adicional del error, intentar usarla
                if (error_info && error_info.message) {
                    error_message = error_info.message;
                } else if (error_info && typeof error_info === 'string') {
                    error_message = error_info;
                }
                
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
            };

            // Validar que el tipo de transferencia es válido
            var transfer_type_valid = transfer.is_to_agent || transfer.is_to_campaign || 
                                      transfer.is_to_number || transfer.is_quick_contact;
            if (!transfer_type_valid) {
                phone_logger.log('Error: Tipo de transferencia consultativa no válido');
                var error_message = gettext('El tipo de transferencia especificado no es válido.');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
                return;
            }

            // Llamar al método de API correspondiente según el tipo de transferencia
            if (transfer.is_to_agent) {
                // Para transferencia a agente, pasar target_agent_id (el backend resuelve el endpoint)
                oml_api.transferConsultStart(call_id, null, transfer.destination, agent_id, callback_ok, callback_error);
            } else if (transfer.is_to_campaign) {
                // Transferencia consultativa a campaña no está soportada aún
                phone_logger.log('Error: Transferencia consultativa a campaña no está soportada');
                var error_message = gettext('Transferencia consultativa a campaña no está soportada aún.');
                if (typeof $.growl !== 'undefined') {
                    $.growl.error({
                        title: gettext('Error'),
                        message: error_message
                    });
                } else {
                    alert(error_message);
                }
            } else if (transfer.is_to_number || transfer.is_quick_contact) {
                // Para transferencia a número, pasar endpoint directamente
                oml_api.transferConsultStart(call_id, transfer.destination, null, agent_id, callback_ok, callback_error);
            }
        }
    }

    cancelDialTransfer() {
        clearTimeout(this.transferTimeoutHandler);
    }

    endTransfer () {
        this.currentSession.sendDTMF('*');
        this.currentSession.sendDTMF('1');
    }

    confer () {
        this.currentSession.sendDTMF('*');
        this.currentSession.sendDTMF('3');
    }

    acceptCall() {
        var options = {
            'mediaConstraints': {
                'audio': true,
                'video': false
            },
            'pcConfig': this.getPcConfig()
        };
        this.currentSession.answer(options);
        this.subscribeToSessionConnectionEvents();
        this.Sounds('', 'stop');
        this.Sounds('Beep', 'play');
    }

    refuseCall() {
        this.hangUp(false);
        this.Sounds('', 'stop');
    }

    ///----------

    playBeep() {
        try {
            var AudioCtx = window.AudioContext || window.webkitAudioContext;
            if (!AudioCtx) {
                return;
            }
            if (!this.audioCtx) {
                this.audioCtx = new AudioCtx();
            }
            var self = this;
            var startBeep = function() {
                // Doble beep corto, más agudo y fuerte para que se note al conectar.
                var toneMs = 0.14;
                var gapMs = 0.08;
                var peak = 0.38;
                var freq = 880;
                var scheduleTone = function(startAt) {
                    var oscillator = self.audioCtx.createOscillator();
                    var gainNode = self.audioCtx.createGain();
                    oscillator.type = 'sine';
                    oscillator.frequency.setValueAtTime(freq, startAt);
                    gainNode.gain.setValueAtTime(0.001, startAt);
                    gainNode.gain.linearRampToValueAtTime(peak, startAt + 0.012);
                    gainNode.gain.exponentialRampToValueAtTime(0.001, startAt + toneMs);
                    oscillator.connect(gainNode);
                    gainNode.connect(self.audioCtx.destination);
                    oscillator.start(startAt);
                    oscillator.stop(startAt + toneMs + 0.01);
                };
                var now = self.audioCtx.currentTime;
                scheduleTone(now);
                scheduleTone(now + toneMs + gapMs);
            };
            if (this.audioCtx.state === 'suspended') {
                this.audioCtx.resume().then(startBeep).catch(function(e) {
                    phone_logger.log('Error reanudando AudioContext para beep: ' + e);
                });
            } else {
                startBeep();
            }
        } catch (e) {
            phone_logger.log('Error reproduciendo beep: ' + e);
        }
    }

    Sounds(callType, action) {
        // Los 'catch' son por si se da el caso de que el agente no haya interactuado con la pagina.
        var ring = null;
        if (action === 'play') {
            if (callType === 'In') {
                ring = document.getElementById('RingIn');
                ring.play().catch(function() { });
                ring.onended = function() {
                    ring.play().catch(function() { });
                };
            } else if (callType === 'Out') {
                ring = document.getElementById('RingOut');
                ring.play().catch(function() { });
                ring.onended = function() {
                    ring.play().catch(function() { });
                };
            } else if (callType === 'Welcome') {
                ring = document.getElementById('Welcome');
                ring.play().catch(function() { });
                ring.onended = function() {
                    ring.pause();
                };
            } else if (callType === 'Beep') {
                this.playBeep();
            }
            else {
                ring = document.getElementById('RingBusy');
                ring.play().catch(function() { });
            }
        } else {
            ring = document.getElementById('RingIn');
            ring.pause();
            ring = document.getElementById('RingOut');
            ring.pause();
            ring = document.getElementById('RingBusy');
            ring.pause();
        }
    }

    cleanLastCallData() {
        this.currentSession = undefined;
        this.session_data = undefined;
        this.local_call = undefined;
    }

}

class LocalCall {
    constructor (numberToCall) {
        this.numberToCall = numberToCall;
        this.is_unpause = numberToCall == UNPAUSE_CODE;
        this.is_login = numberToCall == LOGIN_CODE;
        this.is_pause = !this.is_unpause && !this.is_login &&
                        numberToCall.startsWith(SPECIAL_CODE_PREFIX);

        // NOTA: En caso de que se agreguen maneras locales de generar llamadas podria ser asi
        // this.is_other_internal_call = !numberToCall.startsWith(SPECIAL_CODE_PREFIX);
    }
}

/* TODO: Esta SessionData es muy especifica para el PhoneJsController de OML.
 *       Ver de generalizarla y extenderla para cada Controller particular
/**/
class SessionData {
    constructor (session, local_call, invite_request, originator) {
        this.RTCSession = session;
        this.local_call = local_call;
        this.invite_request = invite_request;
        this.originator = originator;
        if (this.is_remote) {
            this.remote_call = this.setRemoteCallInfo(invite_request);
        }
    }

    setRemoteCallInfo(invite_request) {
        var call_data = {};
        if (invite_request.headers['X-Oml-Campid'])
            call_data.id_campana = invite_request.headers['X-Oml-Campid'][0].raw;
        if (invite_request.headers.Omlcamptype)
            call_data.campana_type = invite_request.headers.Omlcamptype[0].raw;
        if (invite_request.headers['X-Oml-Phonenumber'])
            call_data.telefono = invite_request.headers['X-Oml-Phonenumber'][0].raw;
        if (this.is_remote && invite_request.headers['X-Oml-Callid']) {
            call_data.call_id = invite_request.headers['X-Oml-Callid'][0].raw;
        }
        if (invite_request.headers['X-Oml-Calltype'])
            call_data.call_type = invite_request.headers['X-Oml-Calltype'][0].raw;
        if (invite_request.headers['X-Oml-Customerid'])
            call_data.id_contacto = invite_request.headers['X-Oml-Customerid'][0].raw;
        else
            call_data.id_contacto = '';
        if (invite_request.headers.Omlrecfilename)
            call_data.rec_filename = invite_request.headers.Omlrecfilename[0].raw;
        else
            call_data.rec_filename = '';
        if (invite_request.headers.Omlcallwaitduration)
            call_data.call_wait_duration = invite_request.headers.Omlcallwaitduration[0].raw;
        else
            call_data.call_wait_duration = '';
        if (invite_request.headers.Omldialerid)
            call_data.dialer_id = invite_request.headers.Omldialerid[0].raw;

        // ACD Node header
        if (invite_request.headers['X-Oml-Acdnode'])
            call_data.acd_node = invite_request.headers['X-Oml-Acdnode'][0].raw;

        // Agent ID header
        if (invite_request.headers['X-Oml-Agentid'])
            call_data.agent_id = invite_request.headers['X-Oml-Agentid'][0].raw;

        // For outside campaign calls
        if (invite_request.headers.withoutCamp)
            call_data.outside_campaign = true;

        // Extra ICS Headers.
        if (invite_request.headers.Ics)
            call_data.ics = invite_request.headers.Ics[0].raw;
        if (invite_request.headers.Idcontactics)
            call_data.id_contacto_ics = invite_request.headers.Idcontactics[0].raw;
        if (invite_request.headers.Namecontactics)
            call_data.nombre_contacto_ics = invite_request.headers.Namecontactics[0].raw;

        if (invite_request.headers.Omlvideo){
            call_data.video_channel = invite_request.headers.Omlvideo[0].raw;
        }

        if (invite_request.headers.Omldid)
            call_data.Omldid = invite_request.headers.Omldid[0].raw;

        // SIP.js normaliza X-OML-CampName → X-Oml-Campname (igual que Campid, Agentid, etc.)
        if (invite_request.headers['X-Oml-Campname'])
            call_data.Omlcampname = invite_request.headers['X-Oml-Campname'][0].raw;

        if (invite_request.headers.Omlinroutename)
            call_data.Omlinroutename = invite_request.headers.Omlinroutename[0].raw;

        // Campaign agent behaviour configuration
        if (invite_request.headers['Force-Disposition']){
            call_data.force_disposition = invite_request.headers['Force-Disposition'][0].raw;
        }
        if (invite_request.headers['Auto-Unpause']){
            call_data.auto_unpause = invite_request.headers['Auto-Unpause'][0].raw;
        }
        if (this.is_inbound && invite_request.headers['Auto-Attend-Inbound']){
            call_data.auto_attend = invite_request.headers['Auto-Attend-Inbound'][0].raw;
        }
        if (this.is_dialer && invite_request.headers['Auto-Attend-Dialer']){
            call_data.auto_attend = invite_request.headers['Auto-Attend-Dialer'][0].raw;
        }
        if (this.is_click2call && invite_request.headers['Auto-Attend-Manual']){
            call_data.auto_attend = invite_request.headers['Auto-Attend-Manual'][0].raw;
        }
        if (invite_request.headers['Oml-Retrieve-Crm-Data']){
            call_data.CRM_contact_data = invite_request.headers['Oml-Retrieve-Crm-Data'][0].raw;
        }

        this.setDialplanCallData(invite_request.headers, call_data);
        return call_data;
    }

    setDialplanCallData(headers, call_data){
        for (var header in headers) {
            if (header.startsWith('Omlcrm')) {
                var value = headers[header][0].raw;
                call_data[header] = value;
            }
        }
    }

    get is_remote () {
        return this.originator == 'remote';
    }

    get is_transfered () {
        return false || this.invite_request.headers.Transfer;
    }

    get transfer_type () {
        // Directa, asistida, campaña
        return this.invite_request.headers.Transfer[0].raw;
    }

    get is_consultative_transfer () {
        return this.is_transfered && this.transfer_type == CONSULTATIVE_TRANSFER;
    }

    get is_campaign_transfer () {
        return this.is_transfered && this.transfer_type == CAMPAIGN_TRANSFER;
    }

    get transfer_type_str () {
        switch (this.transfer_type) {
        case DIRECT_TRANSFER:
            return gettext('Transf. directa');
        case CONSULTATIVE_TRANSFER:
            return gettext('Transf. asistida');
        case CAMPAIGN_TRANSFER:
            return gettext('Transf. a campaña');
        default:
            return undefined;
        }
    }

    get from_agent_name() {
        if (this.invite_request.headers.Omlfromagent)
            return this.invite_request.headers.Omlfromagent[0].raw;
        return '';
    }

    get origin() {
        // IN, DIALER-FORM, CLICK2CALLPREVIEW, CLICK2CALL
        if (this.invite_request.headers['X-Oml-Origin']) {
            return this.invite_request.headers['X-Oml-Origin'][0].raw;
        }
        else
            return undefined;
    }

    get is_dialer() {
        return this.origin != undefined && this.origin.indexOf('DIALER') == 0;
    }
    get is_click2call() {
        return this.origin != undefined && this.origin.indexOf('MANUAL') == 0;
    }
    get is_inbound() {
        return this.origin == 'IN';
    }

    get is_off_campaign() {
        if (this.origin == ORIGIN_OFF_CAMPAIGN)
            return true;
        if (this.campaign_id == '0' || this.remote_call.campana_type == '0')
            return true;
        return false;
    }

    get is_from_agent(){
        return this.origin == ORIGIN_AGENT_CALL;
    }

    get contact_id() {
        if (this.invite_request.headers['X-Oml-Customerid']) {
            return this.invite_request.headers['X-Oml-Customerid'][0].raw;
        }
        else
            return undefined;
    }

    get campaign_id() {
        if (this.invite_request.headers['X-Oml-Campid']) {
            return this.invite_request.headers['X-Oml-Campid'][0].raw;
        }
        else
            return undefined;
    }

    get from() {
        if (this.is_from_agent) {
            var from_agent_name = this.from_agent_name;
            if (from_agent_name)
                return from_agent_name;
        }
        return this.remote_call.telefono;
    }

    get is_call() {
        return this.is_off_campaign || this.is_remote;
    }

    get survey() {
        if (this.invite_request.headers.Omlsurvey){
            return this.invite_request.headers.Omlsurvey[0].raw;
        }
        return false;
    }

    get is_multinum() {
        // Intentando conectar a multiples números.
        // Todavía no atendió.
        if (this.remote_call.telefono){
            return this.remote_call.telefono.indexOf('_') != -1;
        }
        return false;
    }
}
