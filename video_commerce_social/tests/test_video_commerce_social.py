from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.social_manager.providers.youtube import YouTubeProvider


@tagged('post_install', '-at_install')
class TestVideoCommerceSocial(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.channel = cls.env['social.channel'].create({
            'name': 'Our Channel', 'platform_id': cls.env.ref('social_manager.platform_youtube').id,
            'is_monetised': True})
        cls.channel.sudo().write({'external_id': 'UC1', 'access_token': 'token'})
        product = cls.env['product.template'].create({'name': 'Walnut Bowl', 'list_price': 50})
        cls.video = cls.env['video.commerce'].create({
            'name': 'Bowl', 'youtube_url': 'https://youtu.be/abcdefghi-_', 'other_income': 5,
            'social_channel_id': cls.channel.id, 'product_line_ids': [(0, 0, {'product_tmpl_id': product.id})]})

    def _import(self, youtube_id, amount, day='2026-12-01'):
        self.env['social.income']._import_rows(self.channel, [{
            'ref': f'yt-{youtube_id}-{day}', 'date': day, 'amount': amount, 'publication_external_id': youtube_id}])

    def test_income_counts_for_its_video(self):
        self._import('abcdefghi-_', 12)
        self._import('abcdefghi-_', 3, '2026-12-02')
        self._import('zzzzzzzzzzz', 100)
        self.assertEqual(self.video.ad_revenue, 15)
        self.assertEqual(self.video.net_result, 20)

    def test_income_imported_before_the_video(self):
        self._import('zzzzzzzzzzz', 100)
        later = self.env['video.commerce'].create({'name': 'Later'})
        self.assertEqual(later.ad_revenue, 0)
        later.youtube_url = 'https://www.youtube.com/shorts/zzzzzzzzzzz'
        self.assertEqual(later.ad_revenue, 100)
        later.youtube_url = False
        self.assertEqual(later.ad_revenue, 0)
        created = self.env['video.commerce'].create({'name': 'New', 'youtube_url': 'https://youtu.be/zzzzzzzzzzz'})
        self.assertEqual(created.ad_revenue, 100)

    def test_update_on_youtube(self):
        snippet = {'title': 'Bowl', 'categoryId': '26', 'tags': ['wood'], 'channelId': 'UC1',
                   'description': 'My intro\n\nSubscribe!', 'thumbnails': {}}
        sent = []

        def _request(provider, method, path, **kwargs):
            if method == 'GET':
                return {'items': [{'snippet': snippet}]}
            sent.append(kwargs['json'])
            return {}

        with patch.object(YouTubeProvider, '_request', _request):
            self.video.action_update_youtube()
            self.assertEqual(sent[0]['id'], 'abcdefghi-_')
            new = sent[0]['snippet']
            self.assertEqual((new['title'], new['categoryId'], new['tags']), ('Bowl', '26', ['wood']))
            self.assertTrue(new['description'].startswith('My intro\n\nSubscribe!\n\n'))
            self.assertIn(self.video.product_line_ids.link_url, new['description'])
            # Nothing to change: nothing is sent.
            snippet['description'] = new['description']
            self.video.action_update_youtube()
            self.assertEqual(len(sent), 1)
            snippet['channelId'] = 'other'
            with self.assertRaises(UserError):
                self.video.action_update_youtube()

    def test_update_needs_the_permission(self):
        user = new_test_user(self.env, 'yt_viewer', groups='video_commerce.group_video_commerce_edit_all')
        with self.assertRaises(AccessError):
            self.video.with_user(user).action_update_youtube()
