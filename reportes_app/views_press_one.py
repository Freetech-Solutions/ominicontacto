# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions
#
# This file is part of OMniLeads

"""Reporte de respuestas Press-One (historial DTMF append-only)."""

from __future__ import unicode_literals

import csv

from django.contrib import messages
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import redirect
from django.utils.translation import gettext as _
from django.views.generic import TemplateView, View

from ominicontacto_app.models import Campana, PressOneRespuesta


def _campanas_visibles(user):
    asignadas = Campana.objects.all()
    if not user.get_is_administrador():
        supervisor = user.get_supervisor_profile()
        asignadas = supervisor.campanas_asignadas_actuales()
    return asignadas


class CampanaReportePressOneView(TemplateView):
    """Listado reciente + conteos por pregunta/DTMF."""

    template_name = 'reporte_press_one_campana.html'
    limit = 200

    def dispatch(self, request, *args, **kwargs):
        try:
            self.campana = _campanas_visibles(request.user).select_related(
                'queue_campana').get(pk=kwargs['pk_campana'])
        except Campana.DoesNotExist:
            messages.warning(request, _('Usted no puede acceder a esta campaña.'))
            return redirect('index')
        queue = getattr(self.campana, 'queue_campana', None)
        if queue is None or not getattr(queue, 'es_press_one', False):
            messages.warning(request, _('La campaña no es Press-One.'))
            return redirect('index')
        return super(CampanaReportePressOneView, self).dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return (
            PressOneRespuesta.objects
            .filter(campana=self.campana)
            .select_related(
                'pregunta', 'opcion', 'opcion_calificacion', 'contacto')
            .order_by('-created_at')
        )

    def get_context_data(self, **kwargs):
        context = super(CampanaReportePressOneView, self).get_context_data(**kwargs)
        qs = self.get_queryset()
        context['campana'] = self.campana
        context['total_respuestas'] = qs.count()
        context['respuestas'] = list(qs[:self.limit])
        context['conteo_por_pregunta'] = list(
            qs.values('pregunta_id', 'pregunta__nombre')
            .annotate(total=Count('id'))
            .order_by('-total')
        )
        context['conteo_por_dtmf'] = list(
            qs.values('dtmf')
            .annotate(total=Count('id'))
            .order_by('dtmf')
        )
        return context


class ExportaCampanaReportePressOneView(View):
    """CSV de respuestas Press-One de la campaña."""

    def get(self, request, *args, **kwargs):
        try:
            campana = _campanas_visibles(request.user).select_related(
                'queue_campana').get(pk=kwargs['pk_campana'])
        except Campana.DoesNotExist:
            messages.warning(request, _('Usted no puede acceder a esta campaña.'))
            return redirect('index')
        queue = getattr(campana, 'queue_campana', None)
        if queue is None or not getattr(queue, 'es_press_one', False):
            messages.warning(request, _('La campaña no es Press-One.'))
            return redirect('index')

        qs = (
            PressOneRespuesta.objects
            .filter(campana=campana)
            .select_related(
                'pregunta', 'opcion', 'opcion_calificacion', 'contacto')
            .order_by('-created_at')
        )

        response = HttpResponse(content_type='text/csv')
        filename = 'press_one_campana_{0}.csv'.format(campana.pk)
        response['Content-Disposition'] = 'attachment; filename="{0}"'.format(filename)
        writer = csv.writer(response)
        writer.writerow([
            'created_at',
            'callid',
            'contacto_id',
            'pregunta',
            'dtmf',
            'calificacion',
            'accion',
        ])
        for row in qs.iterator(chunk_size=500):
            pregunta_nombre = row.pregunta.nombre if row.pregunta_id else ''
            calif = ''
            if row.opcion_calificacion_id:
                calif = row.opcion_calificacion.nombre
            accion = ''
            if row.opcion_id:
                accion = row.opcion.get_accion_display()
            writer.writerow([
                row.created_at.isoformat() if row.created_at else '',
                row.callid,
                row.contacto_id or '',
                pregunta_nombre,
                row.dtmf,
                calif,
                accion,
            ])
        return response
