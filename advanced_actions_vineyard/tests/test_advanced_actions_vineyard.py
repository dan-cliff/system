from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestAdvancedActionsVineyard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        groups = ('base.group_user,vineyard_management.group_inspection_edit_own,'
                  'vineyard_management.group_observation_edit_own,vineyard_management.group_block_view_all,'
                  'vineyard_management.group_vineyard_view_all')
        cls.inspector = new_test_user(cls.env, login='vy_inspector', groups=groups)
        cls.other = new_test_user(cls.env, login='vy_other', groups=groups)
        site = cls.env['vineyard.vineyard'].create({'name': 'Home', 'code': 'HV'})
        cls.block = cls.env['vineyard.block'].create({'name': 'North', 'code': 'B1', 'vineyard_id': site.id})

    def test_actions_follow_their_inspection(self):
        inspection = self.env['vineyard.inspection'].with_user(self.inspector).create({
            'block_id': self.block.id, 'action_ids': [(0, 0, {'name': 'Fix the wire'})]})
        action = inspection.action_ids
        self.assertEqual(action.source_app, 'vineyard')
        self.assertEqual(action.vineyard_block_id, self.block)
        self.assertEqual(action.company_id, inspection.company_id)
        self.assertEqual(inspection.action_open_count, 1)
        with self.assertRaises(AccessError):
            action.with_user(self.other).read(['name'])

    def test_actions_follow_their_observation(self):
        observation = self.env['vineyard.observation'].with_user(self.inspector).create({
            'name': 'Birds', 'block_id': self.block.id, 'action_ids': [(0, 0, {'name': 'Put up nets'})]})
        self.assertEqual(observation.action_ids.source_app, 'vineyard')
        self.assertEqual(observation.action_open_actions()['domain'], [('vineyard_observation_id', '=', observation.id)])
