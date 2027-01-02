from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.social_manager.providers.facebook import FacebookProvider

from .common import SocialCommon


@tagged('post_install', '-at_install')
class TestSocialAi(SocialCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        params = cls.env['ir.config_parameter'].sudo()
        params.set_param('claude_ai_settings.api_key', 'sk-test')
        params.set_param('social_manager.ai_analysis', 'True')
        params.set_param('social_manager.ai_recommendations', 'True')
        cls.post = cls.env['social.post'].create({
            'name': 'Launch', 'message': 'New range', 'channel_ids': [(6, 0, cls.page_a.ids)]})
        with patch.object(FacebookProvider, 'publish', lambda s, p, c: {'external_id': 'x1'}):
            cls.post.action_publish_now()
        cls.comment = cls.env['social.comment'].create({
            'publication_id': cls.post.publication_ids.id, 'external_id': 'c1',
            'author_name': 'Troll', 'message': 'You are all idiots'})

    def test_analysis_flags_comment(self):
        answer = {'comments': [{'id': self.comment.id, 'sentiment': 'Negative', 'score': -0.9,
                                'needs_moderation': True, 'moderation_reason': 'Abusive',
                                'recommended_action': 'Hide', 'suggested_reply': ''}]}
        with patch('odoo.addons.social_manager.models.social_comment.ai_request_json', return_value=answer):
            result = self.comment.ai_job_analyse()
        self.assertEqual(result['type'], 'warning')
        self.assertTrue(self.comment.needs_moderation)
        self.assertEqual(self.comment.sentiment_id, self.env.ref('social_manager.sentiment_negative'))
        self.assertEqual(self.comment.ai_recommended_action, 'Hide')

    def test_analysis_respects_setting(self):
        self.env['ir.config_parameter'].sudo().set_param('social_manager.ai_analysis', 'False')
        with self.assertRaises(UserError):
            self.comment.action_ai_analyse()

    def test_job_steps_name_the_work(self):
        steps = self.comment.get_ai_job_steps('ai_job_analyse')
        self.assertIn('Claude', steps[1])
        self.assertIn('Launch', steps[0])

    def test_recommendations_create_proposals(self):
        event = self.env['social.event'].create({
            'name': 'Spring release', 'date_start': fields.Date.add(fields.Date.today(), days=10)})
        self.post.sudo().engagement_score = 50
        captured = {}

        def fake(env, prompt, **kwargs):
            captured['prompt'] = prompt
            return {'proposals': [{
                'title': 'Spring is here', 'content': 'Our spring range lands soon!',
                'channel_ids': [self.page_a.id, 999999], 'event_id': event.id,
                'suggested_date': '20/10/2026', 'rationale': 'Builds on Launch',
                'action_items': ['Take photos', 'Write link']}]}
        with patch('odoo.addons.social_manager.models.social_post.ai_request_json', side_effect=fake):
            result = self.env['social.post'].ai_job_recommend(self.env.company.id)
        self.assertEqual(result['type'], 'success')
        proposal = self.env['social.post'].search([('state', '=', 'proposed'), ('name', '=', 'Spring is here'),
                                                   ('company_ids', 'in', self.env.company.ids)])
        self.assertEqual(len(proposal), 1)
        self.assertEqual(proposal.channel_ids, self.page_a)
        self.assertEqual(proposal.event_id, event)
        self.assertEqual(proposal.ai_suggested_date, fields.Date.to_date('2026-10-20'))
        self.assertIn('- Take photos', proposal.ai_action_items)
        self.assertIn('Spring release', captured['prompt'])
        self.assertIn('best_performing_posts', captured['prompt'])
        self.assertIn('Launch', captured['prompt'])
        proposal.action_accept_proposal()
        self.assertEqual(proposal.state, 'draft')

    def _second_company(self):
        """A company of the user's with its own channel, not switched on in the company switcher."""
        company = self.env['res.company'].create({'name': 'Country Crafts'})
        channel = self.env['social.channel'].create({
            'name': 'Crafts Page', 'platform_id': self.platform.id, 'external_id': 'pc',
            'company_id': company.id})
        return company, channel

    def _fake_ai(self, prompts, fail_for=None):
        """Proposes one post to every channel there is, whichever company was asked about."""
        channel_ids = self.env['social.channel'].sudo().search([]).ids

        def fake(env, prompt, **kwargs):
            prompts.append(prompt)
            if fail_for and 'manager for %s.' % fail_for in prompt:
                raise UserError('AI is down')
            return {'proposals': [{'title': 'AI idea', 'content': 'Hi', 'channel_ids': channel_ids}]}
        return patch('odoo.addons.social_manager.models.social_post.ai_request_json', side_effect=fake)

    def test_recommendations_per_company(self):
        home = self.env.company
        crafts, crafts_page = self._second_company()
        empty = self.env['res.company'].create({'name': 'No Channels'})
        user = new_test_user(
            self.env, 'sm_multi', groups='base.group_user,social_manager.group_social_manager',
            company_id=empty.id, company_ids=[(6, 0, (home | crafts | empty).ids)])
        Event = self.env['social.event']
        tomorrow = fields.Date.add(fields.Date.today(), days=1)
        Event.create([
            {'name': 'Home fair', 'date_start': tomorrow, 'company_id': home.id},
            {'name': 'Crafts fair', 'date_start': tomorrow, 'company_id': crafts.id},
            {'name': 'Shared fair', 'date_start': tomorrow, 'company_id': empty.id,
             'channel_ids': [(6, 0, crafts_page.ids)]}])
        Post = self.env['social.post'].with_user(user).with_context(allowed_company_ids=empty.ids)
        action = Post.action_ai_recommend()
        batches = action['params']['batches']
        self.assertEqual({batch[0] for batch in batches}, {home.id, crafts.id})
        steps = Post.get_ai_job_steps('ai_job_recommend')
        self.assertEqual(len(steps), len(batches) + 2)
        for step, (company_id,) in zip(steps[1:], batches):
            self.assertIn(self.env['res.company'].browse(company_id).name, step)

        prompts = []
        with self._fake_ai(prompts):
            results = [Post.ai_job_recommend(*batch) for batch in batches]
        self.assertEqual({result['type'] for result in results}, {'success'})
        self.assertIn('company switcher', results[0]['message'])
        proposals = self.env['social.post'].search([('name', '=', 'AI idea')])
        self.assertEqual(len(proposals), 2)
        by_company = {post.company_ids: post.channel_ids for post in proposals}
        self.assertEqual(by_company[crafts], crafts_page)
        self.assertEqual(by_company[home] & (self.page_a | self.page_b), self.page_a | self.page_b)
        self.assertEqual(by_company[home].company_id, home)
        crafts_prompt = next(p for p in prompts if 'manager for Country Crafts.' in p)
        home_prompt = next(p for p in prompts if p != crafts_prompt)
        for text in ('Crafts Page', 'Crafts fair', 'Shared fair'):
            self.assertIn(text, crafts_prompt)
            self.assertNotIn(text, home_prompt)
        for text in ('Page A', 'Home fair', 'Launch'):
            self.assertIn(text, home_prompt)
            self.assertNotIn(text, crafts_prompt)

    def test_recommendations_only_for_own_companies(self):
        crafts, _page = self._second_company()
        user = new_test_user(
            self.env, 'sm_single', groups='base.group_user,social_manager.group_social_manager')
        Post = self.env['social.post'].with_user(user)
        self.assertNotIn([crafts.id], Post.action_ai_recommend()['params']['batches'])
        with self._fake_ai([]) as ai:
            self.assertEqual(Post.ai_job_recommend(crafts.id)['type'], 'warning')
        ai.assert_not_called()

    def test_cron_covers_every_company(self):
        """One company's failure doesn't stop the others."""
        crafts, crafts_page = self._second_company()
        with self._fake_ai([], fail_for=self.env.company.name), \
                self.assertLogs('odoo.addons.social_manager.models.social_post', 'WARNING'):
            self.env['social.post']._cron_ai_recommendations()
        proposals = self.env['social.post'].search([('name', '=', 'AI idea')])
        self.assertNotIn(self.env.company, proposals.company_id)
        post = proposals.filtered(lambda p: p.company_id == crafts)
        self.assertEqual(post.channel_ids, crafts_page)

    def test_rank(self):
        answer = {'ranking': [{'id': self.post.id, 'rank': 1, 'insight': 'Great image'}], 'what_works': 'Images'}
        with patch('odoo.addons.social_manager.models.social_post.ai_request_json', return_value=answer):
            self.env['social.post'].ai_job_rank()
        self.assertEqual(self.post.ai_performance_rank, 1)
        self.assertEqual(self.env['ir.config_parameter'].sudo().get_param('social_manager.ai_what_works'), 'Images')
