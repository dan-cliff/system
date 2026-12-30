from unittest.mock import patch

from lxml import etree

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.social_manager.models.social_ai import ai_credentials
from odoo.addons.social_manager.providers.facebook import FacebookProvider

from .common import SocialCommon
from .test_social_post import fake_publish

G = 'social_manager.group_social_'
PRIMARY = ('post', 'event', 'channel', 'income', 'invoice')
PERMISSIONS = ('create_only', 'edit_own', 'edit_team', 'edit_all', 'view_all', 'delete_own', 'delete_all')


@tagged('post_install', '-at_install')
class TestSocialPermissions(SocialCommon):

    def _user(self, login, *groups):
        return new_test_user(self.env, 'smp_%s' % login, groups=','.join(G + group for group in groups))

    def _post(self, user, **vals):
        return self.env['social.post'].with_user(user).create(dict({
            'name': 'Hello', 'message': 'Hi', 'channel_ids': [(6, 0, self.page_a.ids)]}, **vals))

    def test_administrator_implies_every_permission(self):
        implied = self.env.ref(G + 'manager').all_implied_ids
        for model in PRIMARY:
            for permission in PERMISSIONS:
                self.assertIn(self.env.ref('%s%s_%s' % (G, model, permission)), implied)
        for workflow in ('post_publish', 'post_approve', 'comment_moderate'):
            self.assertIn(self.env.ref(G + workflow), implied)
        self.assertFalse(self.env.ref(G + 'user').privilege_id)

    def test_base_group_opens_nothing(self):
        user = self._user('base', 'user')
        self._post(self.env.user)
        for model in ('social.post', 'social.event', 'social.channel', 'social.income', 'social.invoice',
                      'social.comment', 'social.post.publication', 'social.invoice.line'):
            self.assertFalse(self.env[model].with_user(user).search([]), model)
        with self.assertRaises(AccessError):
            self._post(user, channel_ids=False)
        with self.assertRaises(AccessError):
            self.env['social.post'].with_user(user).ai_job_recommend()

    def test_other_permissions_open_no_posts(self):
        post = self._post(self.env.user)
        proposal = self.env['social.post'].sudo().create({'name': 'Idea', 'state': 'proposed', 'is_ai_proposal': True})
        user = self._user('income', 'income_view_all')
        self.assertFalse(self.env['social.post'].with_user(user).search([]))
        # A Page permission still opens that Page's posts, and proposals without a Page yet.
        self.assertTrue(post | proposal <= self.env['social.post'].with_user(self.drafter).search([]))
        self.assertNotIn(post, self.env['social.post'].with_user(self.outsider).search([]))

    def test_create_only(self):
        user = self._user('create', 'post_create_only')
        post = self._post(user)
        self.assertTrue(post.can_submit)
        self.assertFalse(post.can_edit)
        with self.assertRaises(AccessError):
            post.write({'name': 'Changed'})
        with self.assertRaises(AccessError):
            post.unlink()
        post.action_submit()
        self.assertEqual(post.state, 'pending')

    def test_edit_own_and_all(self):
        author = self._user('own', 'post_edit_own')
        editor = self._user('all', 'post_edit_all')
        viewer = self._user('view', 'post_view_all')
        post = self._post(author)
        post.name = 'Better'
        self.assertFalse(self.env['social.post'].with_user(self._user('own2', 'post_edit_own')).search(
            [('id', '=', post.id)]))
        post.with_user(editor).name = 'Best'
        self.assertEqual(post.with_user(viewer).name, 'Best')
        self.assertFalse(post.with_user(viewer).can_edit)
        for action in ('action_submit', 'action_publish_now', 'action_ai_recommend'):
            with self.assertRaises(AccessError):
                getattr(post.with_user(viewer), action)()
        with self.assertRaises(AccessError):
            post.with_user(viewer).name = 'No'
        with self.assertRaises(AccessError):
            post.with_user(editor).unlink()
        post.with_user(self._user('del', 'post_edit_own', 'post_delete_all')).unlink()

    def test_edit_team(self):
        manager = self._user('boss', 'post_edit_team', 'event_edit_team')
        author = self._user('report', 'post_edit_own', 'event_edit_own')
        stranger = self._user('stranger', 'post_edit_own')
        boss = self.env['hr.employee'].create({'name': 'Boss', 'user_id': manager.id})
        self.env['hr.employee'].create({'name': 'Report', 'user_id': author.id, 'parent_id': boss.id})
        post = self._post(author)
        event = self.env['social.event'].with_user(author).create({'name': 'Fair', 'date_start': fields.Date.today()})
        post.with_user(manager).name = 'Reviewed'
        event.with_user(manager).name = 'Big Fair'
        self.assertNotIn(self._post(stranger), self.env['social.post'].with_user(manager).search([]))

    def test_workflow_permissions(self):
        author = self._user('wf_author', 'post_edit_own')
        approver = self._user('wf_approver', 'post_approve')
        publisher = self._user('wf_publisher', 'post_publish')
        moderator = self._user('wf_moderator', 'comment_moderate')
        post = self._post(author)
        self.assertFalse(post.can_publish)
        with self.assertRaises(AccessError):
            post.action_publish_now()
        post.action_submit()
        self.assertIn(approver.partner_id, post.message_partner_ids)
        with self.assertRaises(AccessError):
            post.with_user(publisher).action_approve()
        with self.assertRaises(AccessError):
            post.with_user(approver).write({'message': 'Edited'})
        with patch.object(FacebookProvider, 'publish', fake_publish):
            post.with_user(approver).action_approve()
            other = self._post(author)
            other.with_user(publisher).action_publish_now()
        self.assertEqual((post | other).mapped('state'), ['posted', 'posted'])
        # Published posts need Publish to be edited, even their author's.
        with self.assertRaises(AccessError):
            post.write({'message': 'Changed'})
        with self.assertRaises(UserError):
            post.with_user(approver)._reject('Too late')
        comment = self.env['social.comment'].create({
            'publication_id': post.publication_ids.id, 'external_id': 'c1', 'message': 'Hi', 'author_name': 'Ann'})
        self.assertEqual(comment.with_user(author).message, 'Hi')
        with self.assertRaises(AccessError):
            comment.with_user(author).action_mark_reviewed()
        with patch.object(FacebookProvider, 'hide_comment', lambda *args: None), \
                patch.object(FacebookProvider, 'reply_comment', lambda *args: {'external_id': 'r1'}):
            comment.with_user(moderator).action_hide()
            comment.with_user(moderator)._send_reply('Hello')
        self.assertTrue(comment.is_hidden)
        self.assertTrue(comment.replied)

    def test_page_level_must_cover_every_page(self):
        """A post on Page A and B isn't editable with a permission on Page A alone, although
        Page B is invisible to that user."""
        post = self._post(self.env.user, channel_ids=[(6, 0, (self.page_a | self.page_b).ids)])
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            post.with_user(self.drafter).write({'message': 'Changed'})
        with self.assertRaises(AccessError):
            post.with_user(self.drafter).action_submit()

    def test_ai_keys_in_order(self):
        params = self.env['ir.config_parameter'].sudo()
        keys = ['claude_ai_settings.api_key', 'ai.anthropic_key', 'claude_ai_settings.gemini_api_key', 'ai.google_key']
        for key in keys:
            params.set_param(key, key)
        for key, provider in zip(keys, ('claude', 'claude', 'gemini', 'gemini')):
            self.assertEqual(ai_credentials(self.env), (provider, key))
            params.set_param(key, False)
        self.assertEqual(ai_credentials(self.env), (None, ''))

    def test_ai_buttons_hidden_without_ai(self):
        params = self.env['ir.config_parameter'].sudo()
        for key in ('claude_ai_settings.api_key', 'ai.anthropic_key', 'claude_ai_settings.gemini_api_key', 'ai.google_key'):
            params.set_param(key, False)
        params.set_param('social_manager.ai_analysis', 'True')

        def buttons():
            views = (self.env.ref('social_manager.view_social_post_list'), self.env.ref('social_manager.view_social_comment_list'))
            return {b.get('name') for view in views for b in etree.fromstring(
                self.env[view.model].get_view(view.id, 'list')['arch']).xpath('./header/button')}
        self.assertFalse({'action_ai_rank', 'action_ai_analyse'} & buttons())
        self.assertIn('action_mark_reviewed', buttons())
        params.set_param('ai.anthropic_key', 'sk-test')
        self.assertTrue({'action_ai_rank', 'action_ai_analyse'} <= buttons())
        params.set_param('ai.anthropic_key', False)
        with self.assertRaisesRegex(UserError, 'No AI is set up'):
            self.env['social.post'].action_ai_rank()

    def test_list_views_follow_the_house_rules(self):
        views = self.env['ir.ui.view'].search([('model', '=like', 'social.%'), ('type', 'in', ('list', 'form'))])
        for view in views.filtered(lambda v: v.xml_id.startswith('social_manager.')):
            for node in etree.fromstring(view.arch).iter('list'):
                columns = [n.get('name') for n in node.findall('field') if n.get('widget') != 'handle']
                self.assertEqual(columns[0], 'id', view.xml_id)
                self.assertFalse(node.get('editable'), view.xml_id)
