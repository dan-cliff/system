from ast import literal_eval

from odoo.exceptions import UserError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestVideoSync(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_param('social_manager.video_production', 'False')
        cls.crafts, cls.wildlife = cls.env['res.company'].create([{'name': 'Crafts'}, {'name': 'Wildlife'}])
        cls.youtube = cls.env.ref('social_manager.platform_youtube')
        cls.facebook = cls.env.ref('social_manager.platform_facebook')
        Channel = cls.env['social.channel']
        cls.crafts_tube = Channel.create({
            'name': 'Crafts Tube', 'platform_id': cls.youtube.id, 'external_id': 'UC1', 'company_id': cls.crafts.id})
        cls.wildlife_tube = Channel.create({
            'name': 'Wildlife Tube', 'platform_id': cls.youtube.id, 'external_id': 'UC2',
            'company_id': cls.wildlife.id})
        cls.crafts_page = Channel.create({
            'name': 'Crafts Page', 'platform_id': cls.facebook.id, 'company_id': cls.crafts.id})
        cls.VideoChannel = cls.env['video.platform.channel']
        cls.not_pursued = cls.env.ref('video_production.video_idea_stage_archived')

    def _enable(self, enabled=True):
        self.env['res.config.settings'].create({'social_video_production': enabled}).execute()

    def _video(self, channel):
        return self.VideoChannel.search([('social_channel_id', 'in', channel.ids)])

    def _proposal(self, channels=None, **vals):
        return self.env['social.post'].create({
            'name': 'Autumn', 'message': 'Leaves\nand more', 'state': 'proposed',
            'channel_ids': [(6, 0, (channels or self.crafts_tube | self.crafts_page).ids)], **vals})

    def _idea(self, channels=None, **vals):
        return self.env['video.idea'].create({
            'name': 'Winter', 'description': '<p>Snow</p>',
            'channel_ids': [(6, 0, self._video(channels or self.crafts_tube).ids)], **vals})

    # ------------------------------------------------------------------
    def test_nothing_happens_while_off(self):
        post = self._proposal()
        self.assertFalse(post.video_idea_id)
        self.assertFalse(self._video(self.crafts_tube))

    def test_channels_follow_social_manager(self):
        platform = self.env['video.platform'].search([('name', '=ilike', 'youtube')], limit=1) or \
            self.env['video.platform'].create({'name': 'youtube'})
        by_hand = self.VideoChannel.create({'name': 'crafts tube', 'platform_id': platform.id})
        self._enable()
        self.assertEqual(platform.name, 'YouTube')
        self.assertEqual(self._video(self.crafts_tube), by_hand, 'A matching Channel is adopted')
        self.assertEqual(by_hand.reference_id, 'UC1')
        self.assertFalse(self._video(self.crafts_page))
        new = self.env['social.channel'].create({'name': 'Third', 'platform_id': self.youtube.id})
        self.assertEqual(self._video(new).platform_id, platform)
        new.name = 'Renamed'
        self.assertEqual(self._video(new).name, 'Renamed')
        video = self._video(new)
        new.unlink()
        self.assertFalse(video.exists())

    def test_synced_ones_cannot_be_deleted(self):
        self._enable()
        video = self._video(self.crafts_tube)
        platform = video.platform_id
        manager = new_test_user(self.env, 'vs_manager', groups='video_production.group_video_production_manager')
        with self.assertRaises(UserError):
            video.with_user(manager).unlink()
        with self.assertRaises(UserError):
            platform.with_user(manager).unlink()
        own_channel = self.VideoChannel.with_user(manager).create({'name': 'Mine', 'platform_id': platform.id})
        own_platform = self.env['video.platform'].with_user(manager).create({'name': 'Vimeo'})
        own_channel.unlink()
        own_platform.unlink()
        self._enable(False)
        video.with_user(manager).unlink()

    def test_deleted_page_in_use_becomes_an_ordinary_channel(self):
        self._enable()
        video = self._video(self.wildlife_tube)
        self.env['video.platform.playlist'].create({
            'name': 'P', 'platform_id': video.platform_id.id, 'channel_id': video.id})
        self.wildlife_tube.unlink()
        self.assertTrue(video.exists())
        self.assertFalse(video.is_social_synced)

    def test_enabling_pairs_existing_proposals(self):
        post = self._proposal()
        other = self._proposal(self.crafts_page)
        self._enable()
        self.assertEqual(post.video_idea_id.name, 'Autumn')
        self.assertFalse(other.video_idea_id)
        self._enable(False)
        post.name = 'Changed while off'
        self.assertEqual(post.video_idea_id.name, 'Autumn')
        self.assertFalse(post.is_video_synced)

    def test_proposal_to_idea(self):
        self._enable()
        post = self._proposal()
        idea = post.video_idea_id
        self.assertTrue(post.is_video_synced and idea.is_social_synced)
        self.assertEqual(idea.channel_ids, self._video(self.crafts_tube))
        self.assertEqual(idea._social_message(), 'Leaves\nand more')
        post.write({'name': 'Autumn 2', 'message': 'New copy'})
        self.assertEqual((idea.name, idea._social_message()), ('Autumn 2', 'New copy'))
        post.action_dismiss_proposal()
        self.assertEqual(idea.stage_id, self.not_pursued)
        post.action_accept_proposal()
        self.assertNotEqual(idea.stage_id, self.not_pursued)
        # Progressed: linked, but each on its own now.
        self.assertFalse(post.is_video_synced or idea.is_social_synced)
        self.assertEqual(idea.social_post_id, post)
        post.name = 'Final'
        idea.name = 'Other'
        self.assertEqual((idea.name, post.name), ('Other', 'Final'))
        post.unlink()
        self.assertTrue(idea.exists())

    def test_idea_to_proposal(self):
        self._enable()
        idea = self._idea()
        post = idea.social_post_id
        self.assertEqual((post.state, post.name, post.message), ('proposed', 'Winter', 'Snow'))
        self.assertEqual((post.channel_ids, post.company_ids), (self.crafts_tube, self.crafts))
        # Listed under Proposed Posts, although the AI didn't write it.
        action = self.env.ref('social_manager.action_social_post_proposed')
        self.assertIn(post, self.env['social.post'].search(literal_eval(action.domain)))
        # Channels the idea doesn't know of stay on the post, and the other way round.
        post.channel_ids = [(4, self.crafts_page.id)]
        by_hand = self.VideoChannel.create({'name': 'Mine', 'platform_id': idea.channel_ids.platform_id.id})
        idea.channel_ids = [(4, by_hand.id), (4, self._video(self.wildlife_tube).id)]
        self.assertEqual(post.channel_ids, self.crafts_tube | self.wildlife_tube | self.crafts_page)
        self.assertEqual(post.company_ids, self.crafts | self.wildlife)
        post.channel_ids = [(3, self.crafts_tube.id)]
        self.assertEqual(idea.channel_ids, by_hand | self._video(self.wildlife_tube))
        idea.stage_id = self.not_pursued
        self.assertEqual(post.state, 'dismissed')
        idea.stage_id = self.env.ref('video_production.video_idea_stage_exploring')
        self.assertEqual(post.state, 'proposed')
        # An idea's formatting survives changes that don't touch its text.
        idea.description = '<p><em>Snow</em> again</p>'
        post.name = 'Winter 2'
        self.assertIn('<em>', idea.description)

    def test_idea_gets_the_companies_of_its_post(self):
        self._enable()
        post = self._proposal()
        idea = post.video_idea_id
        self.assertEqual(idea.company_ids, self.crafts)
        post.write({'company_ids': [(4, self.wildlife.id)], 'channel_ids': [(4, self.wildlife_tube.id)]})
        self.assertEqual(idea.company_ids, self.crafts | self.wildlife)
        # Shared with every company: stays that way.
        idea.company_ids = False
        post.company_ids = [(4, self.env.company.id)]
        self.assertFalse(idea.company_ids)

    def test_idea_gets_its_channel_later(self):
        self._enable()
        idea = self.env['video.idea'].create({'name': 'No channel'})
        self.assertFalse(idea.social_post_id)
        idea.channel_ids = self._video(self.crafts_tube)
        self.assertEqual(idea.social_post_id.name, 'No channel')

    def test_archive_and_delete_follow(self):
        self._enable()
        post = self._proposal()
        idea = post.video_idea_id
        post.action_archive()
        self.assertFalse(idea.active)
        idea.action_unarchive()
        self.assertTrue(post.active)
        idea.action_archive()
        self.assertFalse(post.active)
        post.unlink()
        self.assertFalse(idea.exists())
        idea = self._idea()
        post = idea.social_post_id
        idea.unlink()
        self.assertFalse(post.exists())
        # An idea that became a production is kept.
        idea = self._idea()
        idea.action_promote_to_production()
        idea.social_post_id.unlink()
        self.assertTrue(idea.exists())

    def test_users_of_one_app_only(self):
        self._enable()
        video_user = new_test_user(self.env, 'vs_video', groups='video_production.group_video_production_user')
        idea = self.env['video.idea'].with_user(video_user).create({
            'name': 'Mine', 'channel_ids': [(6, 0, self._video(self.crafts_tube).ids)]})
        self.env.flush_all()
        self.env.invalidate_all()
        idea.web_read({'name': {}, 'is_social_synced': {}, 'social_post_status': {},
                       'social_post_id': {'fields': {'display_name': {}}}, 'channel_ids': {'fields': {'display_name': {}}}})
        idea.name = 'Mine 2'
        post = idea.sudo().social_post_id
        self.assertEqual(post.name, 'Mine 2')
        social_user = new_test_user(
            self.env, 'vs_social', groups='social_manager.group_social_post_edit_all,social_manager.group_social_channel_view_all',
            company_id=self.crafts.id, company_ids=[(6, 0, self.crafts.ids)])
        self.env.flush_all()
        self.env.invalidate_all()
        post = post.with_user(social_user).with_company(self.crafts)
        data = post.web_read({'name': {}, 'is_video_synced': {}, 'video_idea_id': {'fields': {'display_name': {}}}})[0]
        self.assertTrue(data['is_video_synced'])
        post.name = 'Mine 3'
        self.assertEqual(idea.name, 'Mine 3')
        # Proposals can be added by hand too.
        with Form(post.browse().with_context(social_new_proposal=True)) as form:
            form.name = 'By hand'
            form.channel_ids.add(self.crafts_tube.with_user(social_user))
        self.assertEqual(form.record.state, 'proposed')
        self.assertEqual(form.record.sudo().video_idea_id.name, 'By hand')

    def test_merge(self):
        self._enable()
        keep, first, second = self._proposal(self.crafts_page), self._proposal(name='One'), self._proposal(
            self.wildlife_tube, name='Two')
        idea_one, idea_two = first.video_idea_id, second.video_idea_id
        idea_two.keywords = 'snow leopard'
        keep._merge_proposals(first | second)
        self.assertEqual(keep.video_idea_id, idea_one)
        self.assertFalse(idea_two.exists())
        self.assertEqual(idea_one.name, 'Autumn')
        self.assertEqual(idea_one.channel_ids, self._video(self.crafts_tube | self.wildlife_tube))
        self.assertTrue(any('snow leopard' in (m.body or '') for m in idea_one.message_ids))
