from datetime import datetime, timezone
import unittest
from unittest.mock import patch
from app.auth import admin_auth
from app.ops import demo_installation
from app.core import db_auth
import _env  # noqa: E402


class DemoDoctorSecurityTests(unittest.TestCase):
    def security(self, identity, demo):
        with _env.patched_env({'TURNOS_DEMO_MODE': '1' if demo else '0'}), \
             patch.object(admin_auth, 'account_totp_secret', return_value=''), \
             patch.object(db_auth, 'admin_security_ensure_deadline', return_value={'totp_deadline': datetime(2020, 1, 1, tzinfo=timezone.utc)}):
            return admin_auth.account_security(identity, ensure_deadline=True)

    def test_shared_demo_doctor_does_not_require_private_factor(self):
        who = {'usuario': demo_installation.demo_doctor_user(), 'rol': 'medico'}
        self.assertFalse(self.security(who, True)['2fa_vencido'])
        self.assertTrue(self.security(who, False)['2fa_vencido'])

    def test_other_staff_and_wrong_roles_still_require_factor(self):
        self.assertTrue(self.security({'usuario': 'another-doctor', 'rol': 'medico'}, True)['2fa_vencido'])
        self.assertTrue(self.security({'usuario': demo_installation.demo_doctor_user(), 'rol': 'admin'}, True)['2fa_vencido'])

    def test_the_zoonosis_demo_accounts_are_read_only_and_ask_for_no_factor(self):
        from app.core import permissions
        for who in ({'usuario': demo_installation.demo_zoonosis_user(), 'rol': 'zoonosis_admin'},
                    {'usuario': demo_installation.demo_vet_user(), 'rol': 'medico'}):
            with self.subTest(who=who):
                self.assertFalse(self.security(who, True)['2fa_vencido'])
                self.assertTrue(self.security(who, False)['2fa_vencido'])
                # the same name under another role is an ordinary account
                self.assertTrue(self.security(dict(who, rol='admin'), True)['2fa_vencido'])
                with _env.patched_env({'TURNOS_DEMO_MODE': '1'}), \
                        patch.object(admin_auth, '_verify_token', return_value=who), \
                        patch.object(admin_auth, 'account_security', return_value={}), \
                        patch.object(admin_auth, 'zoo_path_denied', return_value=False), \
                        patch.object(permissions, 'access_for', return_value={
                            'slug': who['rol'], 'state': 'ok', 'permissions': permissions.ALL}):
                    path = '/api/admin/requests/1/approve'
                    self.assertTrue(admin_auth.evaluate_admin_gate(
                        'token', 'GET', '/api/mi/foto', permitir_medico=True).ok)
                    for method in ('POST', 'PUT', 'PATCH', 'DELETE'):
                        gate = admin_auth.evaluate_admin_gate(
                            'token', method, path, permitir_medico=True)
                        self.assertEqual(gate.status, 403)
                        self.assertEqual(gate.body['error'], 'demo_solo_lectura')
                    # signing out is a write the read-only rule lets through
                    salida = admin_auth.evaluate_admin_gate(
                        'token', 'POST', '/api/admin/logout', permitir_medico=True)
                    self.assertNotEqual((salida.body or {}).get('error'), 'demo_solo_lectura')

    def test_shared_demo_doctor_is_read_only_for_every_mutating_verb(self):
        from app.core import permissions
        who = {'usuario': demo_installation.demo_doctor_user(), 'rol': 'medico'}
        with _env.patched_env({'TURNOS_DEMO_MODE': '1'}), \
             patch.object(admin_auth, '_verify_token', return_value=who), \
             patch.object(admin_auth, 'account_security', return_value={}), \
             patch.object(permissions, 'access_for', return_value={
                 'slug': 'medico', 'state': 'ok', 'permissions': permissions.ALL}):
            self.assertTrue(admin_auth.evaluate_admin_gate('token', 'GET', '/api/mi/foto', permitir_medico=True).ok)
            for method in ('POST', 'PUT', 'PATCH', 'DELETE'):
                gate = admin_auth.evaluate_admin_gate('token', method, '/api/mi/foto', permitir_medico=True)
                self.assertEqual(gate.status, 403)
                self.assertEqual(gate.body['error'], 'demo_solo_lectura')

    def test_shared_demo_doctor_saves_only_its_own_schedule(self):
        # The one write the demo doctor keeps: the PUT of the doctor linked to
        # the account, while «Los médicos editan su agenda» is on.
        from app.core import db_operators, doctor_schedule_edit, permissions
        who = {'usuario': demo_installation.demo_doctor_user(), 'rol': 'medico'}
        own = '/api/admin/content/doctors/own-doctor'

        def gate(method, path, identity=who, on=True):
            with _env.patched_env({'TURNOS_DEMO_MODE': '1'}), \
                 patch.object(admin_auth, '_verify_token', return_value=identity), \
                 patch.object(admin_auth, 'account_security', return_value={}), \
                 patch.object(admin_auth, 'zoo_path_denied', return_value=False), \
                 patch.object(doctor_schedule_edit, 'enabled', return_value=on), \
                 patch.object(db_operators, 'operator_doctor_id', return_value='own-doctor'), \
                 patch.object(permissions, 'access_for', return_value={
                     'slug': identity['rol'], 'state': 'ok', 'permissions': permissions.ALL}):
                return admin_auth.evaluate_admin_gate('token', method, path, permitir_medico=True)

        def read_only(result):
            return result.status == 403 and (result.body or {}).get('error') == 'demo_solo_lectura'

        self.assertFalse(read_only(gate('PUT', own)))
        self.assertTrue(read_only(gate('PUT', '/api/admin/content/doctors/another-doctor')))
        self.assertTrue(read_only(gate('PUT', own + '/photo')))
        self.assertTrue(read_only(gate('PUT', '/api/admin/content/services/own-doctor')))
        for method in ('POST', 'PATCH', 'DELETE'):
            self.assertTrue(read_only(gate(method, own)), method)
        # the switch off: the session is read-only again
        self.assertTrue(read_only(gate('PUT', own, on=False)))
        # the demo zoonosis administrator is not a doctor: no exception
        zoo = {'usuario': demo_installation.demo_zoonosis_user(), 'rol': 'zoonosis_admin'}
        self.assertFalse(gate('PUT', own, identity=zoo).ok)
        self.assertFalse(admin_auth._demo_schedule_write(zoo, 'PUT', own))

    def test_shared_demo_doctor_submits_a_visit_and_nothing_else(self):
        # 2026-11-30: the demo shows a doctor closing a visit; «Submit» ended in
        # the read-only refusal. Exactly the confirm POST, the showcase doctor only.
        from app.core import permissions
        who = {'usuario': demo_installation.demo_doctor_user(), 'rol': 'medico'}
        confirm = '/api/admin/intake/consult/744/confirm'

        def gate(method, path, identity=who, demo=True):
            with _env.patched_env({'TURNOS_DEMO_MODE': '1' if demo else '0'}), \
                 patch.object(admin_auth, '_verify_token', return_value=identity), \
                 patch.object(admin_auth, 'account_security', return_value={}), \
                 patch.object(admin_auth, 'zoo_path_denied', return_value=False), \
                 patch.object(permissions, 'access_for', return_value={
                     'slug': identity['rol'], 'state': 'ok', 'permissions': permissions.ALL}):
                return admin_auth.evaluate_admin_gate('token', method, path, permitir_medico=True)

        def read_only(result):
            return result.status == 403 and (result.body or {}).get('error') == 'demo_solo_lectura'

        self.assertTrue(gate('POST', confirm).ok)
        for method in ('PUT', 'PATCH', 'DELETE'):
            self.assertTrue(read_only(gate(method, confirm)), method)
        for path in ('/api/admin/intake/consult/744/confirm/x', '/api/admin/intake/consult/x/confirm',
                     '/api/admin/intake/consult/744', '/api/admin/intake/interviews/744/analyze',
                     '/api/admin/patient-summary', '/api/admin/requests/1/approve', '/api/mi/foto'):
            self.assertTrue(read_only(gate('POST', path)), path)
        # the other one-click accounts stay read-only on the same path
        for other in ({'usuario': demo_installation.demo_vet_user(), 'rol': 'medico'},
                      {'usuario': demo_installation.demo_zoonosis_user(), 'rol': 'zoonosis_admin'},
                      {'usuario': demo_installation.demo_user(), 'rol': 'admin'}):
            self.assertFalse(gate('POST', confirm, identity=other).ok, other)
            self.assertFalse(admin_auth._demo_visit_write(other, 'POST', confirm), other)
        # the same name under another role is not the sandbox session
        self.assertFalse(admin_auth._demo_visit_write(dict(who, rol='admin'), 'POST', confirm))
        # off the demo the rule does not exist: the gate decides as for any account
        self.assertFalse(read_only(gate('POST', confirm, demo=False)))
        with _env.patched_env({'TURNOS_DEMO_MODE': '0'}):
            self.assertFalse(admin_auth._demo_visit_write(who, 'POST', confirm))
