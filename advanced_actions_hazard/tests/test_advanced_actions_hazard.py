from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestAdvancedActionsHazard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.employee = new_test_user(
            cls.env, login='hazard_action_employee',
            groups='base.group_user,hazard_management.group_hazard_edit_own')
        cls.other = new_test_user(
            cls.env, login='hazard_action_other', groups='base.group_user,hazard_management.group_hazard_edit_own')
        cls.hazard = cls.env['hazard.report'].with_user(cls.employee).create({'name': 'Wet floor by the sink'})

    def test_actions_raised_in_actions_app(self):
        actions = self.hazard.with_user(self.employee)._create_hazard_actions([{
            'name': 'Fix the leaking tap', 'days': 3,
            'control_type_id': self.env.ref('hazard_management.control_type_eliminate').id,
        }])
        self.assertEqual(actions._name, 'advanced.action')
        self.assertEqual(actions.source_app, 'hazard')
        self.assertEqual(actions.hazard_id, self.hazard)
        self.assertEqual(actions.user_ids, self.employee)
        self.assertEqual(actions.hazard_control_type_id.name, 'Eliminate')
        self.assertTrue(actions.date_deadline)
        self.assertEqual(self.hazard.action_ids, actions)
        self.assertEqual(self.hazard.action_open_count, 1)
        self.assertEqual(self.hazard.action_open_actions()['res_model'], 'advanced.action')

    def test_actions_follow_the_hazard(self):
        action = self.hazard._create_hazard_actions([{'name': 'Put out a wet floor sign', 'user_id': self.employee.id}])
        action.with_user(self.employee).read(['name'])
        with self.assertRaises(AccessError):
            action.with_user(self.other).read(['name'])

    def test_transfer_back_and_forth(self):
        """The uninstall hook moves hazard actions back to Hazards' own model,
        and the install hook moves them into Actions again."""
        from odoo.addons.advanced_actions_hazard import post_init_hook
        Action = self.env['advanced.action']
        action = self.hazard._create_hazard_actions([{'name': 'Mop the floor', 'user_id': self.employee.id}])
        mapping = Action._transfer_records(action, 'hazard.action', lambda a: {
            'name': a.name, 'hazard_id': a.hazard_id.id, 'user_id': a.user_ids[:1].id, 'state': a.state})
        own = self.env['hazard.action'].browse(list(mapping.values()))
        self.assertEqual(own.name, 'Mop the floor')
        post_init_hook(self.env)
        self.assertFalse(own.exists())
        moved = Action.search([('hazard_id', '=', self.hazard.id)])
        self.assertEqual(moved.name, 'Mop the floor')
        self.assertEqual(moved.user_ids, self.employee)

    def test_hazard_action_permissions_in_actions_app(self):
        viewer = new_test_user(
            self.env, login='hazard_action_viewer_aa',
            groups='base.group_user,hazard_management.group_hazard_action_view_all')
        action = self.hazard._create_hazard_actions([{'name': 'Dry the floor', 'user_id': self.employee.id}])
        self.assertEqual(action.with_user(viewer).read(['name'])[0]['name'], 'Dry the floor')
        with self.assertRaises(AccessError):
            action.with_user(viewer).write({'name': 'Changed'})
