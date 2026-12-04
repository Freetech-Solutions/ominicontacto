# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions
#
# This file is part of OMniLeads

"""Helpers de autorización supervisor → agente (anti-IDOR)."""

from __future__ import unicode_literals


def supervisor_puede_actuar_sobre_agente(user, agente_profile):
    """
    Administrador: cualquier agente.
    Gerente/Supervisor: campaña en común o creador del agente.
    """
    if user.get_is_administrador():
        return True
    supervisor = user.get_supervisor_profile()
    if supervisor is None:
        return False
    return (
        user.tiene_agente_asignado(agente_profile)
        or supervisor.es_creador_de_agente(agente_profile)
    )
