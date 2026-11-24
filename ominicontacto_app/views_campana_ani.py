# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions

# This file is part of OMniLeads

# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License version 3, as published by
# the Free Software Foundation.

# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.

# You should have received a copy of the GNU Lesser General Public License
# along with this program.  If not, see http://www.gnu.org/licenses/.
#

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.generic import TemplateView

from ominicontacto_app.forms.base import CampanaAniAddForm, CampanaAniCsvForm
from ominicontacto_app.models import ANI_POOL_MAX, Campana, CampanaAni
from ominicontacto_app.services.campana_ani import CampanaAniError, CampanaAniService


class CampanaAsignarAnisView(TemplateView):
    """Gestión del pool de ANIs rotativos de una campaña saliente."""

    template_name = 'campanas/campana_anis.html'
    paginate_by = 50

    def dispatch(self, request, *args, **kwargs):
        self.campana = get_object_or_404(Campana, pk=kwargs['pk_campana'])
        if not CampanaAniService.campana_soporta_pool(self.campana):
            raise Http404
        self.service = CampanaAniService()
        return super(CampanaAsignarAnisView, self).dispatch(request, *args, **kwargs)

    def get_list_url(self):
        if self.campana.es_dialer:
            return reverse('campana_dialer_list')
        if self.campana._es_manual:
            return reverse('campana_manual_list')
        return reverse('campana_preview_list')

    def get_context_data(self, **kwargs):
        context = super(CampanaAsignarAnisView, self).get_context_data(**kwargs)
        qs = CampanaAni.objects.filter(campana=self.campana).order_by('id')
        paginator = Paginator(qs, self.paginate_by)
        page_number = self.request.GET.get('page') or 1
        page_obj = paginator.get_page(page_number)
        total = paginator.count
        context.update({
            'campana': self.campana,
            'anis': page_obj,
            'page_obj': page_obj,
            'is_paginated': page_obj.has_other_pages(),
            'pages': page_obj.paginator.page_range,
            'total_anis': total,
            'ani_pool_max': ANI_POOL_MAX,
            'add_form': kwargs.get('add_form') or CampanaAniAddForm(),
            'csv_form': kwargs.get('csv_form') or CampanaAniCsvForm(),
            'list_url': self.get_list_url(),
        })
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action')
        if action == 'add':
            return self._handle_add(request)
        if action == 'delete':
            return self._handle_delete(request)
        if action == 'clear':
            return self._handle_clear(request)
        if action == 'csv':
            return self._handle_csv(request)
        messages.error(request, _('Acción no reconocida.'))
        return redirect(self._self_url())

    def _self_url(self):
        return reverse('campana_asignar_anis', kwargs={'pk_campana': self.campana.pk})

    def _handle_add(self, request):
        form = CampanaAniAddForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(add_form=form))
        try:
            self.service.add_one(self.campana, form.cleaned_data['numero'])
            messages.success(request, _('ANI agregado correctamente.'))
        except CampanaAniError as exc:
            messages.error(request, str(exc))
        return redirect(self._self_url())

    def _handle_delete(self, request):
        ani_id = request.POST.get('ani_id')
        try:
            self.service.remove_one(self.campana, ani_id)
            messages.success(request, _('ANI eliminado correctamente.'))
        except CampanaAniError as exc:
            messages.error(request, str(exc))
        return redirect(self._self_url())

    def _handle_clear(self, request):
        self.service.clear(self.campana)
        messages.success(request, _('Se vació el pool de ANIs.'))
        return redirect(self._self_url())

    def _handle_csv(self, request):
        form = CampanaAniCsvForm(request.POST, request.FILES)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(csv_form=form))
        archivo = form.cleaned_data['archivo_csv']
        if not archivo.name.lower().endswith('.csv'):
            messages.error(request, _('El archivo debe ser CSV.'))
            return redirect(self._self_url())
        stats = self.service.import_csv(self.campana, archivo)
        messages.success(
            request,
            _('CSV procesado: {agregados} agregados, {duplicados} duplicados, '
              '{invalidos} inválidos, {rechazados_tope} rechazados por tope.').format(**stats)
        )
        return redirect(self._self_url())
