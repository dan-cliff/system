from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

G = 'social_manager.group_social_post_'


@tagged('post_install', '-at_install')
class TestAdvancedActionsSocialManager(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.editor = new_test_user(cls.env, 'aas_editor', groups=G + 'edit_all')
        cls.author = new_test_user(cls.env, 'aas_author', groups=G + 'edit_own')
        cls.other = new_test_user(cls.env, 'aas_other', groups=G + 'edit_own')

    def test_actions_follow_the_post(self):
        post = self.env['social.post'].with_user(self.author).create({'name': 'Spring range'})
        action = post.action_open_actions()
        follow_up = self.env['advanced.action'].with_user(self.author).with_context(action['context']).create(
            {'name': 'Take photos'})
        self.assertEqual(follow_up.source_app, 'social')
        self.assertEqual(follow_up.social_post_id, post)
        self.assertEqual(follow_up.company_id, post.company_id)
        self.assertEqual(post.action_count, 1)
        with self.assertRaises(AccessError):
            follow_up.with_user(self.other).read(['name'])
        follow_up.with_user(self.editor).write({'name': 'Take more photos'})

    def test_merging_proposals_moves_their_actions(self):
        keep, other = self.env['social.post'].create([
            {'name': 'Keep', 'state': 'proposed'}, {'name': 'Other', 'state': 'proposed'}])
        action = self.env['advanced.action'].create({'name': 'Take photos', 'social_post_id': other.id})
        keep._merge_proposals(other)
        self.assertFalse(other.exists())
        self.assertEqual(action.social_post_id, keep)

    def test_action_company_of_a_multi_company_post(self):
        second = self.env['res.company'].create({'name': 'Second'})
        post = self.env['social.post'].create({
            'name': 'Shared', 'company_ids': [(6, 0, (self.env.company | second).ids)]})
        action = self.env['advanced.action'].with_company(second).create(
            {'name': 'Take photos', 'social_post_id': post.id})
        self.assertEqual(action.company_id, second)

    def test_progressing_a_proposal_creates_its_actions_once(self):
        post = self.env['social.post'].sudo().create({
            'name': 'Easter', 'state': 'proposed', 'is_ai_proposal': True, 'ai_suggested_date': '2027-03-20',
            'ai_action_items': '- Take photos\n\n2) Prepare the link'}).with_user(self.editor)
        post.action_accept_proposal()
        actions = post.action_ids
        self.assertEqual(set(actions.mapped('name')), {'Take photos', 'Prepare the link'})
        self.assertEqual(actions.user_ids, self.editor)
        self.assertEqual(actions[0]._deadline_to_date(actions[0].date_deadline).strftime('%d/%m/%Y'), '20/03/2027')
        post._create_actions_from_items()
        self.assertEqual(len(post.action_ids), 2)
