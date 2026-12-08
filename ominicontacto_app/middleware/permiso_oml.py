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

from django.core.exceptions import PermissionDenied
from django.urls import resolve

from ominicontacto_app.permisos import permisos_alternativos_de_url


class PermisoOMLMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response
        # One-time configuration and initialization.

    def __call__(self, request):
        # Code to be executed for each request before
        # the view (and later middleware) are called.
        self.verificar_permiso(request)
        response = self.get_response(request)

        # Code to be executed for each request/response after
        # the view is called.

        return response

    def verificar_permiso(self, request):
        # Si el agente no esta loggeado dejo que se encargue login_required
        if request.user.is_authenticated:
            resolver_match = resolve(request.path_info)
            if request.user.tiene_permiso_oml_en_url(resolver_match):
                return
            permisos_alternativos = permisos_alternativos_de_url(resolver_match)
            if any(request.user.tiene_permiso_oml(p) for p in permisos_alternativos):
                return
            raise PermissionDenied
