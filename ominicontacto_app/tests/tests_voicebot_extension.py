# -*- coding: utf-8 -*-
# Copyright (C) 2026 Freetech Solutions

from unittest.mock import MagicMock

from django.forms import Form
from django.test import SimpleTestCase

from ominicontacto_app.forms.base import (
    VOICEBOT_TRANSPORT_SIP,
    _clean_voicebot_transport_fields,
    _disable_voicebot_fields,
)
from ominicontacto_app.models import User
from ominicontacto_app.views_user_profiles import _can_manage_voicebot


class VoicebotExtensionValidationTests(SimpleTestCase):
    def _clean(self, extension):
        form = Form()
        cleaned_data = {
            'voicebot': True,
            'voicebot_transport': VOICEBOT_TRANSPORT_SIP,
            'voicebot_trunk': MagicMock(pk=1),
            'voicebot_extension': extension,
        }
        _clean_voicebot_transport_fields(form, cleaned_data)
        return form, cleaned_data

    def test_accepts_e164_and_internal_extension(self):
        for valid in ('+13236578238', '+5491112345678', '1066', '123456789012345'):
            form, cleaned = self._clean(valid)
            self.assertEqual(form.errors, {}, f'Debería aceptar {valid}')
            self.assertEqual(cleaned['voicebot_extension'], valid)

    def test_strips_whitespace_around_extension(self):
        form, cleaned = self._clean('  +13236578238  ')
        self.assertEqual(form.errors, {})
        self.assertEqual(cleaned['voicebot_extension'], '+13236578238')

    def test_rejects_invalid_characters_and_length(self):
        invalid_values = (
            '+132365782382378462378462',  # > 15 dígitos
            '1066@evil.com',              # metacaracter SIP
            '+1323;transport=tcp',        # metacaracter SIP
            'abc123',                     # letras
            '++13236578238',              # doble +
            '+',                          # sin dígitos
            '',                           # vacío
        )
        for invalid in invalid_values:
            form, _ = self._clean(invalid)
            self.assertIn('voicebot_extension', form.errors, f'Debería rechazar {invalid!r}')


class VoicebotPermissionsTests(SimpleTestCase):
    def _mock_user(self, is_superuser=False, is_admin=False, is_gerente=False):
        user = MagicMock()
        user.is_authenticated = True
        user.is_superuser = is_superuser
        user.get_is_administrador.return_value = is_admin
        user.groups.filter.return_value.exists.return_value = is_gerente
        return user

    def test_admin_and_gerente_can_manage_voicebot(self):
        self.assertTrue(_can_manage_voicebot(self._mock_user(is_admin=True)))
        self.assertTrue(_can_manage_voicebot(self._mock_user(is_gerente=True)))
        self.assertTrue(_can_manage_voicebot(self._mock_user(is_superuser=True)))

    def test_supervisor_cannot_manage_voicebot(self):
        supervisor = self._mock_user(is_admin=False, is_gerente=False)
        self.assertFalse(_can_manage_voicebot(supervisor))
        supervisor.groups.filter.assert_called_once_with(name=User.GERENTE)

    def test_disable_voicebot_fields_disables_all_four_fields(self):
        form = Form()
        for name in ('voicebot', 'voicebot_transport', 'voicebot_trunk', 'voicebot_extension'):
            form.fields[name] = MagicMock(disabled=False)
        _disable_voicebot_fields(form)
        for name in ('voicebot', 'voicebot_transport', 'voicebot_trunk', 'voicebot_extension'):
            self.assertTrue(form.fields[name].disabled)
