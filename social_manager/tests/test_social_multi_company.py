from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, new_test_user, tagged

from odoo.addons.social_manager.providers.facebook import FacebookProvider

from .common import SocialCommon


@tagged('post_install', '-at_install')
class TestSocialMultiCompany(SocialCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.home = cls.env.company
        cls.crafts = cls.env['res.company'].create({'name': 'Country Crafts'})
        cls.both = cls.home | cls.crafts
        cls.crafts_page = cls.env['social.channel'].create({
            'name': 'Crafts Page', 'platform_id': cls.platform.id, 'account_id': cls.account.id,
            'external_id': 'pc', 'access_token': 'tc', 'company_id': cls.crafts.id})
        cls.manager = new_test_user(
            cls.env, 'sm_multi', company_id=cls.home.id, company_ids=[(6, 0, cls.both.ids)],
            groups='base.group_user,base.group_multi_company,social_manager.group_social_manager')
        cls.Post = cls.env['social.post'].with_user(cls.manager).with_context(allowed_company_ids=cls.both.ids)

    def _proposals(self):
        return self.env['social.post'].create([
            {'name': 'Keep', 'message': 'Kept copy', 'state': 'proposed', 'channel_ids': [(6, 0, self.page_a.ids)]},
            {'name': 'Crafts idea', 'message': 'Crafts copy', 'state': 'proposed',
             'channel_ids': [(6, 0, self.crafts_page.ids)]},
            {'name': 'Home idea', 'state': 'proposed', 'channel_ids': [(6, 0, (self.page_a | self.page_b).ids)]},
        ])

    def test_company_follows_channels(self):
        post = self.Post.create({'name': 'Crafts', 'channel_ids': [(6, 0, self.crafts_page.ids)]})
        self.assertEqual(post.company_ids, self.crafts)
        self.assertEqual(post.company_id, self.crafts)
        form = Form(self.Post.with_context(default_channel_ids=self.crafts_page.ids))
        self.assertEqual(form.company_ids[:], self.crafts)
        with self.assertRaises(ValidationError):
            self.Post.create({'name': 'Wrong', 'company_ids': [(6, 0, self.home.ids)],
                              'channel_ids': [(6, 0, self.crafts_page.ids)]})
        with self.assertRaises(ValidationError):
            post.company_ids = False

    def test_manual_multi_company_post(self):
        with Form(self.Post) as form:
            form.name = 'Shared'
            form.message = 'Hello'
            form.company_ids.add(self.crafts)
            form.channel_ids.add(self.page_a)
            form.channel_ids.add(self.crafts_page)
        post = form.record
        self.assertEqual(post.company_ids, self.both)
        with patch.object(FacebookProvider, 'publish', lambda s, p, c: {'external_id': c.external_id}):
            post.action_publish_now()
        self.assertEqual(post.state, 'posted')
        for publication in post.publication_ids:
            self.assertEqual(publication.company_id, publication.channel_id.company_id)
        self.assertEqual(post.publication_ids.company_id, self.both)
        # Each company sees the post, with its own publications only.
        for company in self.both:
            seen = self.Post.with_context(allowed_company_ids=company.ids).search([('id', '=', post.id)])
            self.assertEqual(len(seen), 1)
            publications = seen.env['social.post.publication'].search([('post_id', '=', post.id)])
            self.assertEqual(publications.company_id, company)

    def test_removing_a_company_removes_its_channels(self):
        post = self.Post.create({
            'name': 'Shared', 'channel_ids': [(6, 0, (self.page_a | self.crafts_page).ids)]})
        with Form(post) as form:
            form.company_ids.remove(self.crafts.id)
        self.assertEqual(post.channel_ids, self.page_a)
        self.assertEqual(post.company_ids, self.home)

    def test_editing_keeps_companies_the_user_does_not_see(self):
        post = self.Post.create({
            'name': 'Shared', 'channel_ids': [(6, 0, (self.page_a | self.crafts_page).ids)]})
        self.env.flush_all()
        self.env.invalidate_all()
        user = new_test_user(
            self.env, 'sm_home', groups='base.group_user,base.group_multi_company,social_manager.group_social_manager')
        post = post.with_user(user).with_context(allowed_company_ids=self.home.ids)
        spec = {'name': {}, 'company_ids': {'fields': {'display_name': {}}},
                'channel_ids': {'fields': {'display_name': {}}}, 'can_publish': {}}
        # One request each, so each starts with an empty cache.
        data = post.web_read(spec)[0]
        self.assertEqual([c['id'] for c in data['company_ids']], self.home.ids)
        self.assertEqual([c['id'] for c in data['channel_ids']], self.page_a.ids)
        self.env.invalidate_all()
        post.onchange({'channel_ids': [(4, self.page_b.id)]}, ['channel_ids'], spec)
        self.env.invalidate_all()
        main = post.sudo().company_id
        self.env.invalidate_all()
        post.company_ids.mapped('name')  # only what the user sees is cached now
        post.web_save({'name': 'Renamed', 'channel_ids': [(4, self.page_b.id)],
                       'company_ids': [(4, self.home.id)]}, spec)
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(post.sudo().name, 'Renamed')
        self.assertEqual(post.sudo().company_id, main)
        self.assertEqual(post.sudo().company_ids, self.both)
        self.assertEqual(post.sudo().channel_ids, self.page_a | self.page_b | self.crafts_page)
        # Publishing covers the Pages / Channels the user doesn't see too.
        self.env.invalidate_all()
        post.channel_ids.mapped('name')
        post.message = 'Hello'
        with patch.object(FacebookProvider, 'publish', lambda s, p, c: {'external_id': c.external_id}):
            post.action_publish_now()
        self.assertEqual(len(post.sudo().publication_ids), 3)

    def test_page_permission_on_one_company(self):
        """Someone with a permission on Page A only can open and edit a post it shares."""
        post = self.env['social.post'].create({
            'name': 'Shared', 'channel_ids': [(6, 0, (self.page_a | self.crafts_page).ids)]})
        self.drafter.group_ids = [(4, self.env.ref('social_manager.group_social_post_edit_all').id)]
        spec = {'name': {}, 'channel_ids': {'fields': {'display_name': {}}}}
        post = post.with_user(self.drafter).with_context(allowed_company_ids=self.home.ids)
        self.env.flush_all()
        self.env.invalidate_all()
        post.onchange({'name': 'New name'}, ['name'], spec)
        self.env.invalidate_all()
        data = post.web_save({'name': 'New name'}, spec)[0]
        self.assertEqual([c['id'] for c in data['channel_ids']], self.page_a.ids)
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(post.sudo().channel_ids, self.page_a | self.crafts_page)

    def test_single_company_user(self):
        user = new_test_user(self.env, 'sm_one', groups='base.group_user,social_manager.group_social_manager')
        with Form(self.env['social.post'].with_user(user)) as form:
            form.name = 'Mine'
            form.channel_ids.add(self.page_a)
        self.assertEqual(form.record.company_ids, self.home)

    def test_income_in_the_main_company_currency(self):
        currency = self.env['res.currency'].create({
            'name': 'TST', 'symbol': 'T',
            'rate_ids': [(0, 0, {'name': '2020-01-01', 'rate': 2.0, 'company_id': self.home.id})]})
        self.crafts.currency_id = currency
        post = self.env['social.post'].create({
            'name': 'Shared', 'channel_ids': [(6, 0, (self.page_a | self.crafts_page).ids)]})
        for channel in self.page_a | self.crafts_page:
            publication = self.env['social.post.publication'].create({
                'post_id': post.id, 'channel_id': channel.id})
            self.env['social.income'].create({
                'name': 'Ads', 'date': fields.Date.today(), 'amount': 10, 'channel_id': channel.id,
                'publication_id': publication.id, 'company_id': channel.company_id.id})
        main = post.company_id
        other = self.both - main
        self.assertAlmostEqual(post.income_total, 10 + other.currency_id._convert(
            10, main.currency_id, main, fields.Date.today()), 2)

    def test_merge_from_the_list(self):
        keep, crafts_idea, home_idea = posts = self._proposals()
        attachment = self.env['ir.attachment'].create({
            'name': 'photo.png', 'raw': b'x', 'res_model': 'social.post', 'res_id': crafts_idea.id})
        activity = crafts_idea.activity_schedule('mail.mail_activity_data_todo', summary='Check')
        action = self.Post.browse(posts.ids).action_open_merge_wizard()
        form = Form(self.env[action['res_model']].with_env(self.Post.env).with_context(**action['context']))
        self.assertEqual(len(form.post_ids), 3)
        form.target_post_id = keep.with_env(self.Post.env)
        self.assertEqual(form.company_ids[:], self.both)
        wizard = form.save()
        result = wizard.action_merge()
        self.assertEqual(result['res_id'], keep.id)
        self.assertEqual(posts.exists(), keep)
        self.assertEqual(keep.channel_ids, self.page_a | self.page_b | self.crafts_page)
        self.assertEqual(keep.company_ids, self.both)
        self.assertEqual((keep.name, keep.message, keep.state), ('Keep', 'Kept copy', 'proposed'))
        note = keep.message_ids.filtered(lambda m: 'Crafts copy' in (m.body or ''))
        self.assertIn('Home idea', note.body)
        self.assertEqual(attachment.exists().res_id, keep.id)
        self.assertEqual(activity.exists().res_id, keep.id)

    def test_merge_one_from_the_form(self):
        keep, crafts_idea, home_idea = self._proposals()
        action = self.Post.browse(keep.id).with_context(merge_into_this=True).action_open_merge_wizard()
        form = Form(self.env[action['res_model']].with_env(self.Post.env).with_context(**action['context']))
        self.assertEqual(form.target_post_id, keep)
        form.post_ids.add(crafts_idea)
        form.save().action_merge()
        self.assertFalse(crafts_idea.exists())
        self.assertTrue(home_idea.exists())
        self.assertEqual(keep.company_ids, self.both)

    def test_merge_checks(self):
        keep, crafts_idea, home_idea = self._proposals()
        with self.assertRaises(UserError):
            keep._merge_proposals(keep)
        home_idea.action_accept_proposal()
        with self.assertRaises(UserError):
            keep._merge_proposals(home_idea)
        # The drafter may edit Page A's posts only.
        self.drafter.write({'company_ids': [(4, self.crafts.id)]})
        with self.assertRaises(AccessError):
            keep.with_user(self.drafter).with_context(allowed_company_ids=self.both.ids)._merge_proposals(
                crafts_idea.with_user(self.drafter).with_context(allowed_company_ids=self.both.ids))
        self.assertTrue(crafts_idea.exists())
