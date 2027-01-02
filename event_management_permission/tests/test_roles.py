from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestRoles(TransactionCase):

    def _groups(self, role):
        return self.env.ref(f'event_management_permission.role_em_{role}').line_ids.group_id

    def test_administrator_has_every_permission(self):
        privileges = self.env['res.groups.privilege'].search(
            [('category_id', '=', self.env.ref('event_management.module_category_event_management').id)])
        self.assertEqual(self._groups('admin').privilege_id, privileges)

    def test_other_roles_never_delete(self):
        for role in ('manager', 'employee', 'registrations', 'door'):
            groups = self._groups(role)
            self.assertTrue(groups)
            self.assertFalse([p.name for p in groups.privilege_id if 'Delete' in p.name])
