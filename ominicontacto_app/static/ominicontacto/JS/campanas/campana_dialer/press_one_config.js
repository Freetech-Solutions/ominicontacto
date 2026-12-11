/* Copyright (C) 2026 Freetech Solutions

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

/* global PRESS_ONE_AUDIOS, PRESS_ONE_CALIFICACIONES, PRESS_ONE_ACCIONES,
          PRESS_ONE_CAMPOS, PRESS_ONE_MODO_ARCHIVO, PRESS_ONE_MODO_TTS,
          PRESS_ONE_TTS_SERVICES, PRESS_ONE_TTS_VOICES, PRESS_ONE_TTS_URL,
          gettext */

(function ($) {
    'use strict';

    var MODO_ARCHIVO = window.PRESS_ONE_MODO_ARCHIVO || 1;
    var MODO_TTS = window.PRESS_ONE_MODO_TTS || 2;
    var preguntaSeq = 0;
    var PLACEHOLDER_RE = /\{\{\s*([A-Za-z_][\w]*)\s*\}\}/g;

    function escapeHtml(text) {
        return $('<div>').text(text == null ? '' : String(text)).html();
    }

    function audioOptionsHtml(selectedId) {
        var html = '<option value="">---------</option>';
        (PRESS_ONE_AUDIOS || []).forEach(function (audio) {
            var selected = String(audio.id) === String(selectedId) ? ' selected' : '';
            html += '<option value="' + audio.id + '"' + selected + '>' +
                escapeHtml(audio.descripcion) + '</option>';
        });
        return html;
    }

    function calificacionesOptionsHtml(selected) {
        var html = '<option value="">---------</option>';
        (PRESS_ONE_CALIFICACIONES || []).forEach(function (nombre) {
            var sel = String(nombre) === String(selected) ? ' selected' : '';
            html += '<option value="' + escapeHtml(nombre) + '"' + sel + '>' +
                escapeHtml(nombre) + '</option>';
        });
        return html;
    }

    function accionesOptionsHtml(selected) {
        var html = '';
        (PRESS_ONE_ACCIONES || []).forEach(function (accion) {
            var sel = String(accion.value) === String(selected) ? ' selected' : '';
            html += '<option value="' + accion.value + '"' + sel + '>' +
                escapeHtml(accion.label) + '</option>';
        });
        return html;
    }

    function camposOptionsHtml(selected) {
        var html = '<option value="">---------</option>';
        (PRESS_ONE_CAMPOS || []).forEach(function (campo) {
            var sel = String(campo) === String(selected) ? ' selected' : '';
            html += '<option value="' + escapeHtml(campo) + '"' + sel + '>' +
                escapeHtml(campo) + '</option>';
        });
        return html;
    }

    function isWordChar(ch) {
        return !!ch && /[\wáéíóúüñÁÉÍÓÚÜÑ]/u.test(ch);
    }

    function normalizeEspaciosSegmentos(segmentos) {
        var result = (segmentos || []).map(function (seg) {
            return $.extend({}, seg);
        });
        result.forEach(function (seg, i) {
            if (seg.tipo !== 'fijo') {
                return;
            }
            var texto = seg.texto == null ? '' : String(seg.texto);
            var prevDyn = i > 0 && result[i - 1].tipo === 'dinamico';
            var nextDyn = i + 1 < result.length && result[i + 1].tipo === 'dinamico';
            if (prevDyn && texto && isWordChar(texto.charAt(0)) && !/\s/.test(texto.charAt(0))) {
                texto = ' ' + texto;
            }
            if (nextDyn && texto && isWordChar(texto.charAt(texto.length - 1)) &&
                    !/\s/.test(texto.charAt(texto.length - 1))) {
                texto = texto + ' ';
            }
            seg.texto = texto;
        });
        return result;
    }

    function parsePlantilla(texto) {
        var segmentos = [];
        var last = 0;
        var match;
        var re = new RegExp(PLACEHOLDER_RE.source, 'g');
        texto = texto || '';
        while ((match = re.exec(texto)) !== null) {
            var fijo = texto.slice(last, match.index);
            if (fijo) {
                segmentos.push({tipo: 'fijo', texto: fijo, audio_id: null});
            }
            segmentos.push({tipo: 'dinamico', campo: match[1]});
            last = re.lastIndex;
        }
        var resto = texto.slice(last);
        if (resto) {
            segmentos.push({tipo: 'fijo', texto: resto, audio_id: null});
        }
        return normalizeEspaciosSegmentos(segmentos);
    }

    function segmentosToPlantilla(segmentos) {
        return (segmentos || []).map(function (seg) {
            if (seg.tipo === 'dinamico') {
                return '{{ ' + (seg.campo || '') + ' }}';
            }
            return seg.texto || '';
        }).join('');
    }

    function readSegmentosFromEditor($editor) {
        var segmentos = [];
        $editor.find('.seg-row').each(function () {
            var $row = $(this);
            var tipo = $row.find('.seg-tipo').val();
            if (tipo === 'dinamico') {
                segmentos.push({
                    tipo: 'dinamico',
                    campo: $row.find('.seg-campo').val() || ''
                });
            } else {
                var audioId = $row.find('.seg-audio-id').val();
                segmentos.push({
                    tipo: 'fijo',
                    texto: $row.find('.seg-texto').val() || '',
                    audio_id: audioId ? parseInt(audioId, 10) : null
                });
            }
        });
        return normalizeEspaciosSegmentos(segmentos);
    }

    function buildSegmentRow(seg) {
        seg = seg || {tipo: 'fijo', texto: '', audio_id: null};
        var isDyn = seg.tipo === 'dinamico';
        var $row = $('<div class="seg-row border rounded p-2 mb-2"></div>');
        $row.append(
            '<div class="form-row align-items-end">' +
            '<div class="col-md-2"><label class="small">' + escapeHtml(gettext('Tipo')) + '</label>' +
            '<select class="form-control form-control-sm seg-tipo">' +
            '<option value="fijo"' + (!isDyn ? ' selected' : '') + '>' + escapeHtml(gettext('Fijo')) + '</option>' +
            '<option value="dinamico"' + (isDyn ? ' selected' : '') + '>' + escapeHtml(gettext('Dinámico')) + '</option>' +
            '</select></div>' +
            '<div class="col-md-7 seg-fijo-wrap"' + (isDyn ? ' style="display:none"' : '') + '>' +
            '<label class="small">' + escapeHtml(gettext('Texto fijo')) + '</label>' +
            '<input type="text" class="form-control form-control-sm seg-texto" value="' +
            escapeHtml(seg.texto || '') + '">' +
            '<input type="hidden" class="seg-audio-id" value="' +
            escapeHtml(seg.audio_id || '') + '">' +
            '</div>' +
            '<div class="col-md-7 seg-dyn-wrap"' + (!isDyn ? ' style="display:none"' : '') + '>' +
            '<label class="small">' + escapeHtml(gettext('Campo BD')) + '</label>' +
            '<select class="form-control form-control-sm seg-campo">' +
            camposOptionsHtml(seg.campo || '') + '</select></div>' +
            '<div class="col-md-3 text-right">' +
            '<button type="button" class="btn btn-sm btn-outline-danger seg-remove">×</button>' +
            '</div></div>'
        );
        return $row;
    }

    function syncSegTipo($row) {
        var tipo = $row.find('.seg-tipo').val();
        if (tipo === 'dinamico') {
            $row.find('.seg-fijo-wrap').hide();
            $row.find('.seg-dyn-wrap').show();
        } else {
            $row.find('.seg-fijo-wrap').show();
            $row.find('.seg-dyn-wrap').hide();
        }
    }

    function buildSecuenciaEditor(segmentos) {
        var $wrap = $(
            '<div class="secuencia-editor mt-2">' +
            '<label class="small d-block">' + escapeHtml(gettext('Plantilla (opcional, con {{ campo }})')) + '</label>' +
            '<textarea class="form-control form-control-sm seg-plantilla mb-2" rows="2"></textarea>' +
            '<button type="button" class="btn btn-sm btn-outline-secondary seg-aplicar-plantilla mb-2">' +
            escapeHtml(gettext('Aplicar plantilla')) + '</button>' +
            '<div class="seg-list"></div>' +
            '<div class="mt-2">' +
            '<button type="button" class="btn btn-sm btn-outline-primary seg-add-fijo">' +
            escapeHtml(gettext('+ Fijo')) + '</button> ' +
            '<button type="button" class="btn btn-sm btn-outline-primary seg-add-dyn">' +
            escapeHtml(gettext('+ Dinámico')) + '</button>' +
            '</div></div>'
        );
        var list = segmentos && segmentos.length ? segmentos : [{tipo: 'fijo', texto: '', audio_id: null}];
        list.forEach(function (seg) {
            $wrap.find('.seg-list').append(buildSegmentRow(seg));
        });
        $wrap.find('.seg-plantilla').val(segmentosToPlantilla(list));
        return $wrap;
    }

    function syncModoVisibility($slot) {
        var modo = parseInt($slot.find('.audio-modo-select').val(), 10);
        if (modo === MODO_TTS) {
            $slot.find('.modo-archivo-wrap').hide();
            $slot.find('.modo-tts-wrap').show();
        } else {
            $slot.find('.modo-archivo-wrap').show();
            $slot.find('.modo-tts-wrap').hide();
        }
    }

    function initCampaignAudioSlot($slot) {
        if ($slot.data('slot-ready')) {
            return;
        }
        var selectId = $slot.data('select-id');
        var modoInputId = $slot.data('modo-input');
        var ttsInputId = $slot.data('tts-input');
        var $select = $('#' + selectId);
        var $modoHidden = $('#' + modoInputId);
        var $ttsHidden = $('#' + ttsInputId);
        var modo = parseInt($modoHidden.val(), 10) || MODO_ARCHIVO;
        var segmentos = [];
        try {
            segmentos = JSON.parse($ttsHidden.val() || '[]');
        } catch (e) {
            segmentos = [];
        }

        var $modoSelect = $(
            '<select class="form-control form-control-sm audio-modo-select mb-2">' +
            '<option value="' + MODO_ARCHIVO + '">' + escapeHtml(gettext('Archivo (bitácora)')) + '</option>' +
            '<option value="' + MODO_TTS + '">' + escapeHtml(gettext('Secuencia TTS')) + '</option>' +
            '</select>'
        );
        $modoSelect.val(String(modo));

        var $archivoWrap = $('<div class="modo-archivo-wrap"></div>');
        $select.detach().appendTo($archivoWrap);

        var $ttsWrap = $('<div class="modo-tts-wrap"></div>');
        $ttsWrap.append(buildSecuenciaEditor(segmentos));

        $slot.find('label').first().after($modoSelect);
        $modoSelect.after($archivoWrap);
        $archivoWrap.after($ttsWrap);

        $slot.data('slot-ready', true);
        $slot.data('$modoHidden', $modoHidden);
        $slot.data('$ttsHidden', $ttsHidden);
        $slot.data('$select', $select);
        syncModoVisibility($slot);
        persistCampaignSlot($slot);
    }

    function persistCampaignSlot($slot) {
        var $modoHidden = $slot.data('$modoHidden');
        var $ttsHidden = $slot.data('$ttsHidden');
        if (!$modoHidden) {
            return;
        }
        var modo = parseInt($slot.find('.audio-modo-select').val(), 10) || MODO_ARCHIVO;
        $modoHidden.val(modo);
        if (modo === MODO_TTS) {
            var segs = readSegmentosFromEditor($slot.find('.secuencia-editor'));
            $ttsHidden.val(JSON.stringify(segs));
            $slot.data('$select').val('');
        } else {
            $ttsHidden.val('[]');
        }
    }

    function buildOpcionRow(preguntaTempId, opcion) {
        opcion = opcion || {};
        var $row = $('<tr class="opcion-row"></tr>');
        $row.append(
            '<td><input type="text" class="form-control opcion-dtmf" maxlength="2" ' +
            'placeholder="1-99" value="' + escapeHtml(opcion.dtmf || '') + '"></td>'
        );
        $row.append(
            '<td><select class="form-control opcion-calificacion">' +
            calificacionesOptionsHtml(opcion.calificacion_nombre || '') +
            '</select></td>'
        );
        $row.append(
            '<td><select class="form-control opcion-accion">' +
            accionesOptionsHtml(opcion.accion || 1) + '</select></td>'
        );
        $row.append(
            '<td><button type="button" class="btn btn-sm btn-outline-danger btn-remove-opcion">' +
            '×</button></td>'
        );
        return $row;
    }

    function buildPreguntaCard(pregunta) {
        pregunta = pregunta || {};
        preguntaSeq += 1;
        var tempId = pregunta.temp_id || ('q' + preguntaSeq);
        var nombre = pregunta.nombre || (gettext('Pregunta') + ' ' + preguntaSeq);
        var modo = parseInt(pregunta.audio_modo, 10) || MODO_ARCHIVO;
        var secuencia = pregunta.audio_secuencia || [];

        var $card = $('<article class="pregunta-card border p-3 mb-3"></article>');
        $card.attr('data-temp-id', tempId);
        $card.append(
            '<div class="mb-2">' +
            '<label>' + escapeHtml(gettext('Nombre')) + '</label>' +
            '<input type="text" class="form-control pregunta-nombre" value="' +
            escapeHtml(nombre) + '">' +
            '</div>'
        );

        var $audio = $(
            '<fieldset class="border p-3 mb-3 pregunta-audio-fieldset">' +
            '<legend class="w-auto px-2">' + escapeHtml(gettext('Audio pregunta')) + '</legend>' +
            '<label class="small">' + escapeHtml(gettext('Modo')) + '</label>' +
            '<select class="form-control form-control-sm pregunta-audio-modo mb-2">' +
            '<option value="' + MODO_ARCHIVO + '">' + escapeHtml(gettext('Archivo (bitácora)')) + '</option>' +
            '<option value="' + MODO_TTS + '">' + escapeHtml(gettext('Secuencia TTS')) + '</option>' +
            '</select>' +
            '<div class="pregunta-modo-archivo">' +
            '<label>' + escapeHtml(gettext('Audio')) + '</label>' +
            '<select class="form-control pregunta-audio-id">' +
            audioOptionsHtml(pregunta.audio_id) +
            '</select></div>' +
            '<div class="pregunta-modo-tts"></div>' +
            '<div class="form-row mt-2">' +
            '<div class="col-md-6"><label>' + escapeHtml(gettext('Timeout (seg)')) + '</label>' +
            '<input type="number" min="1" class="form-control pregunta-timeout" value="' +
            escapeHtml(pregunta.timeout || 5) + '"></div>' +
            '<div class="col-md-6"><label>' + escapeHtml(gettext('Reintentos')) + '</label>' +
            '<input type="number" min="0" class="form-control pregunta-reintentos" value="' +
            escapeHtml(pregunta.max_reintentos || 2) + '"></div>' +
            '</div></fieldset>'
        );
        $audio.find('.pregunta-audio-modo').val(String(modo));
        $audio.find('.pregunta-modo-tts').append(buildSecuenciaEditor(secuencia));
        if (modo === MODO_TTS) {
            $audio.find('.pregunta-modo-archivo').hide();
            $audio.find('.pregunta-modo-tts').show();
        } else {
            $audio.find('.pregunta-modo-archivo').show();
            $audio.find('.pregunta-modo-tts').hide();
        }
        $card.append($audio);

        var $table = $(
            '<table class="table table-sm"><thead><tr>' +
            '<th>DTMF</th><th>' + escapeHtml(gettext('Calificación')) + '</th><th>' +
            escapeHtml(gettext('Acción')) + '</th><th></th>' +
            '</tr></thead><tbody class="opciones-body"></tbody></table>'
        );
        var opciones = pregunta.opciones && pregunta.opciones.length ? pregunta.opciones : [{}];
        opciones.forEach(function (opcion) {
            $table.find('.opciones-body').append(buildOpcionRow(tempId, opcion));
        });
        $card.append($table);
        $card.append(
            '<button type="button" class="btn btn-sm btn-outline-secondary btn-add-opcion">' +
            '+ DTMF</button>'
        );
        return $card;
    }

    function collectTree() {
        var preguntas = [];
        $('#preguntas-root .pregunta-card').each(function (idx) {
            var $card = $(this);
            var tempId = $card.data('temp-id');
            var modo = parseInt($card.find('.pregunta-audio-modo').val(), 10) || MODO_ARCHIVO;
            var opciones = [];
            $card.find('.opcion-row').each(function () {
                var $row = $(this);
                opciones.push({
                    dtmf: $.trim($row.find('.opcion-dtmf').val() || ''),
                    etiqueta: '',
                    calificacion_nombre: $.trim($row.find('.opcion-calificacion').val() || ''),
                    accion: parseInt($row.find('.opcion-accion').val(), 10),
                    siguiente_temp_id: null
                });
            });
            var audioId = null;
            var secuencia = [];
            if (modo === MODO_ARCHIVO) {
                audioId = $card.find('.pregunta-audio-id').val() || null;
                if (audioId) {
                    audioId = parseInt(audioId, 10);
                }
            } else {
                secuencia = readSegmentosFromEditor($card.find('.secuencia-editor'));
            }
            preguntas.push({
                temp_id: tempId,
                nombre: $.trim($card.find('.pregunta-nombre').val() || ''),
                orden: idx + 1,
                audio_modo: modo,
                audio_id: audioId,
                audio_secuencia: secuencia,
                timeout: parseInt($card.find('.pregunta-timeout').val(), 10) || 5,
                max_reintentos: parseInt($card.find('.pregunta-reintentos').val(), 10) || 0,
                opciones: opciones
            });
        });
        // MVP: una sola pregunta
        if (preguntas.length > 1) {
            preguntas = [preguntas[0]];
        }
        return {
            pregunta_raiz_temp_id: preguntas.length ? preguntas[0].temp_id : null,
            preguntas: preguntas
        };
    }

    function syncHiddenJson() {
        $('.press-one-audio-slot').each(function () {
            persistCampaignSlot($(this));
        });
        var $hidden = $('#id_press-one-arbol_json, input[name$="arbol_json"]').first();
        if ($hidden.length) {
            $hidden.val(JSON.stringify(collectTree()));
        }
    }

    function loadFromHidden() {
        var $hidden = $('#id_press-one-arbol_json, input[name$="arbol_json"]').first();
        var data = null;
        if ($hidden.length && $hidden.val()) {
            try {
                data = JSON.parse($hidden.val());
            } catch (e) {
                data = null;
            }
        }
        $('#preguntas-root').empty();
        if (data && data.preguntas && data.preguntas.length) {
            var raizId = data.pregunta_raiz_temp_id;
            var pregunta = null;
            data.preguntas.forEach(function (p) {
                if (raizId && String(p.temp_id) === String(raizId)) {
                    pregunta = p;
                }
            });
            if (!pregunta) {
                pregunta = data.preguntas[0];
            }
            var num = parseInt(String(pregunta.temp_id || '').replace(/\D/g, ''), 10);
            if (!isNaN(num) && num > preguntaSeq) {
                preguntaSeq = num;
            }
            $('#preguntas-root').append(buildPreguntaCard(pregunta));
        } else {
            $('#preguntas-root').append(buildPreguntaCard({
                temp_id: 'q1',
                nombre: gettext('Pregunta') + ' 1',
                audio_modo: MODO_ARCHIVO,
                opciones: [{dtmf: '1', accion: 2, calificacion_nombre: ''}]
            }));
        }
        syncHiddenJson();
    }

    function filterTtsVoicesByService(preserveSelection) {
        var $service = $('#id_tts_service');
        var $voice = $('#id_tts_voice');
        if (!$service.length || !$voice.length) {
            return;
        }
        var service = $service.val() || '';
        var current = preserveSelection ? $voice.val() : null;
        var firstVisible = null;
        $voice.find('option').each(function () {
            var val = $(this).val() || '';
            var match = service && val.indexOf(service + '_') === 0;
            $(this).toggle(match);
            if (match && firstVisible === null) {
                firstVisible = val;
            }
        });
        if (current && $voice.find('option[value="' + current + '"]').is(':visible')) {
            $voice.val(current);
        } else if (firstVisible) {
            $voice.val(firstVisible);
        }
    }

    $(function () {
        filterTtsVoicesByService(true);
        $('#id_tts_service').on('change', function () {
            filterTtsVoicesByService(false);
        });

        $('.press-one-audio-slot').each(function () {
            initCampaignAudioSlot($(this));
        });

        $(document).on('change', '.audio-modo-select', function () {
            var $slot = $(this).closest('.press-one-audio-slot');
            syncModoVisibility($slot);
            persistCampaignSlot($slot);
        });

        $(document).on('change', '.pregunta-audio-modo', function () {
            var $fs = $(this).closest('.pregunta-audio-fieldset');
            var modo = parseInt($(this).val(), 10);
            if (modo === MODO_TTS) {
                $fs.find('.pregunta-modo-archivo').hide();
                $fs.find('.pregunta-modo-tts').show();
            } else {
                $fs.find('.pregunta-modo-archivo').show();
                $fs.find('.pregunta-modo-tts').hide();
            }
            syncHiddenJson();
        });

        $(document).on('change', '.seg-tipo', function () {
            syncSegTipo($(this).closest('.seg-row'));
            syncHiddenJson();
        });

        $(document).on('click', '.seg-add-fijo', function () {
            $(this).closest('.secuencia-editor').find('.seg-list').append(
                buildSegmentRow({tipo: 'fijo', texto: '', audio_id: null})
            );
            syncHiddenJson();
        });

        $(document).on('click', '.seg-add-dyn', function () {
            $(this).closest('.secuencia-editor').find('.seg-list').append(
                buildSegmentRow({tipo: 'dinamico', campo: ''})
            );
            syncHiddenJson();
        });

        $(document).on('click', '.seg-remove', function () {
            var $list = $(this).closest('.seg-list');
            if ($list.find('.seg-row').length <= 1) {
                return;
            }
            $(this).closest('.seg-row').remove();
            syncHiddenJson();
        });

        $(document).on('click', '.seg-aplicar-plantilla', function () {
            var $ed = $(this).closest('.secuencia-editor');
            var segs = parsePlantilla($ed.find('.seg-plantilla').val());
            if (!segs.length) {
                segs = [{tipo: 'fijo', texto: '', audio_id: null}];
            }
            var $list = $ed.find('.seg-list').empty();
            segs.forEach(function (seg) {
                $list.append(buildSegmentRow(seg));
            });
            syncHiddenJson();
        });

        $(document).on('click', '.btn-add-opcion', function () {
            var $card = $(this).closest('.pregunta-card');
            $card.find('.opciones-body').append(buildOpcionRow($card.data('temp-id')));
            syncHiddenJson();
        });

        $(document).on('click', '.btn-remove-opcion', function () {
            var $body = $(this).closest('tbody');
            if ($body.find('.opcion-row').length <= 1) {
                return;
            }
            $(this).closest('.opcion-row').remove();
            syncHiddenJson();
        });

        $(document).on(
            'change keyup',
            '#preguntas-root input, #preguntas-root select, #preguntas-root textarea, ' +
            '.press-one-audio-slot input, .press-one-audio-slot select, .press-one-audio-slot textarea',
            function () {
                syncHiddenJson();
            }
        );

        $('#wizardForm').on('submit', function () {
            syncHiddenJson();
        });

        loadFromHidden();
    });
})(jQuery);
