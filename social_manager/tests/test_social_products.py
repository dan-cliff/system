import json
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import Form, tagged

from odoo.addons.social_manager.models.social_post import SocialPost
from odoo.addons.social_manager.providers.base import SocialProvider

from .common import SocialCommon

SHOP = 'https://shop.example.com/shop/'


def fake_url(self, product, company):
    """Only the mug has a page in the shop."""
    return SHOP + 'mug' if product.name == 'Mug (Large)' else False


@tagged('post_install', '-at_install')
class TestSocialProducts(SocialCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.mug, cls.hat, cls.glue = cls.env['product.template'].create([
            {'name': 'Mug (Large)', 'sale_ok': True, 'default_code': 'MUG'},
            {'name': 'Hat', 'sale_ok': True},
            {'name': 'Glue', 'sale_ok': False}])
        cls.image = cls.env['ir.attachment'].create({'name': 'a.png', 'mimetype': 'image/png', 'raw': b'x'})

    def _channel(self, code):
        platform = self.env.ref('social_manager.platform_%s' % code)
        account = self.env['social.account'].create({
            'name': code, 'platform_id': platform.id, 'external_id': 'acc', 'access_token': 'user-token'})
        return self.env['social.channel'].create({
            'name': code, 'platform_id': platform.id, 'account_id': account.id, 'external_id': 'ig',
            'access_token': 'page-token'})

    def _post(self, channel, **vals):
        return self.env['social.post'].create(dict({
            'name': 'Hello', 'message': 'Look', 'channel_ids': [(6, 0, channel.ids)],
            'product_ids': [(6, 0, (self.mug | self.hat).ids)]}, **vals))

    def _publish(self, post, answer=None, channel=None):
        """Publish with the platform's API stubbed; returns the requests made."""
        calls = []

        def request(provider, method, path, token=None, **kwargs):
            data = kwargs.get('data') or kwargs.get('json') or {}
            calls.append((method, path, data, kwargs.get('params') or {}, token))
            return (answer and answer(method, path, data, kwargs.get('params') or {})) or {'id': 'x%s' % len(calls)}
        with patch.object(SocialProvider, '_request', request), patch.object(SocialPost, '_product_url', fake_url):
            channel = channel or post.channel_ids
            channel._get_provider().publish(post, channel)
        return calls

    # ------------------------------------------------------------------
    def test_listed_in_the_text(self):
        calls = self._publish(self._post(self.page_a))
        text = calls[0][2]['message']
        self.assertTrue(text.startswith('Look\n\nFeatured products:\n'))
        self.assertIn('• Mug (Large): %smug' % SHOP, text)
        self.assertEqual(text.splitlines().count('• Hat'), 1)
        # The Link to Share goes separately; a product linked in the content isn't repeated.
        post = self._post(self.page_a, message='Get it: %smug' % SHOP, link_url='https://example.com',
                          product_ids=[(6, 0, self.mug.ids)])
        data = self._publish(post)[0][2]
        self.assertEqual((data['message'], data['link']), ('Get it: %smug' % SHOP, 'https://example.com'))
        # Another product whose address merely starts the same is.
        post.message = 'Get it: %smug-2' % SHOP
        self.assertIn('Featured product:', self._publish(post)[0][2]['message'])

    def test_linkedin_escapes_names(self):
        channel = self._channel('linkedin')
        post = self._post(channel)
        with patch.object(SocialPost, '_product_url', fake_url):
            text = channel._get_provider()._post_text(post, channel)
        self.assertIn(r'Mug \(Large\): ' + SHOP, text)

    def test_length_limits(self):
        channel = self._channel('twitter')
        provider = channel._get_provider()
        post = self._post(channel, message='a' * 150)
        with patch.object(SocialPost, '_product_url', lambda *a: 'https://shop.example.com/' + 'b' * 200):
            provider.check_post(post, channel)  # links count as 23 characters
            post.message = 'a' * 270
            with self.assertRaises(UserError):
                provider.check_post(post, channel)
            text = provider._post_text(post, channel, limit=600)
        self.assertEqual(len(text), 600)
        self.assertIn('Hat', text)

    def test_only_products_sold_can_be_chosen(self):
        post = self._post(self.page_a)
        info = post.fields_get(['product_ids'])['product_ids']
        self.assertIn("('sale_ok', '=', True)", info['domain'])

    def test_user_picks_products(self):
        with Form(self.env['social.post'].with_user(self.drafter)) as form:
            form.name = 'By a drafter'
            form.channel_ids.add(self.page_a.with_user(self.drafter))
            form.product_ids.add(self.hat.with_user(self.drafter))
            self.assertEqual(form.product_preview, 'Hat')
        post = form.record
        # Products alone are enough to post.
        post.action_submit()
        self.assertEqual(post.state, 'pending')

    def test_products_of_a_company_that_is_not_switched_on(self):
        other = self.env['res.company'].create({'name': 'Other'})
        theirs = self.env['product.template'].create({'name': 'Theirs', 'company_id': other.id})
        post = self._post(self.page_a, company_ids=[(6, 0, (self.env.company | other).ids)],
                          product_ids=[(6, 0, (self.hat | theirs).ids)])
        self.env.flush_all()
        self.env.invalidate_all()
        post = post.with_user(self.drafter)
        post.message = 'Changed'
        data = post.web_read({'message': {}, 'product_preview': {}, 'product_ids': {'fields': {'display_name': {}}}})[0]
        self.assertEqual(data['product_preview'], 'Hat')
        self.assertIn('Theirs', self._publish(post.sudo())[0][2]['message'])

    def test_merge_keeps_all_products(self):
        keep = self._post(self.page_a, state='proposed', product_ids=[(6, 0, self.mug.ids)])
        other = self._post(self.page_a, state='proposed', product_ids=[(6, 0, self.hat.ids)])
        keep._merge_proposals(other)
        self.assertEqual(keep.product_ids, self.mug | self.hat)

    # ------------------------------------------------------------------
    def _instagram(self, media=1, refuse_tags=False, eligible=True):
        channel = self._channel('instagram')
        channel.platform_id.tag_products = True
        post = self._post(channel, attachment_ids=[(6, 0, (self.image | self.image.copy() if media == 2
                                                           else self.image).ids)])

        def answer(method, path, data, params):
            if params.get('fields') == 'shopping_product_tag_eligibility':
                return {'shopping_product_tag_eligibility': eligible}
            if path.endswith('available_catalogs'):
                return {'data': [{'catalog_id': 'c1'}]}
            if path.endswith('catalog_product_search'):
                return {'data': [
                    {'product_id': 7, 'retailer_id': 'MUG', 'product_name': 'Big mug', 'review_status': 'approved'},
                    {'product_id': 8, 'retailer_id': 'H', 'product_name': 'hat', 'review_status': 'pending'}]}
            if refuse_tags and data.get('product_tags'):
                raise UserError('No')
            return None
        calls = self._publish(post, answer)
        return [c[2] for c in calls if c[0] == 'POST' and c[1] == 'ig/media'], calls

    def test_instagram_tags(self):
        (data,), calls = self._instagram()
        self.assertEqual(json.loads(data['product_tags']), [{'product_id': '7', 'x': 0.5, 'y': 0.75}])
        # The tagged product isn't in the caption; the one that isn't approved is.
        self.assertEqual(data['caption'], 'Look\n\nFeatured product:\n• Hat')
        self.assertEqual({c[4] for c in calls if 'catalog' in c[1]}, {'user-token'})

    def test_instagram_carousel_tags(self):
        containers, _calls = self._instagram(media=2)
        self.assertEqual([bool(c.get('product_tags')) for c in containers], [True, False, False])
        self.assertNotIn('Mug', containers[-1]['caption'])

    def test_instagram_falls_back_to_the_caption(self):
        for kwargs in ({'refuse_tags': True}, {'eligible': False}):
            with self.subTest(**kwargs):
                data = self._instagram(**kwargs)[0][-1]
                self.assertNotIn('product_tags', data)
                self.assertIn('• Mug (Large): %smug' % SHOP, data['caption'])

    def test_instagram_scopes_only_when_on(self):
        provider = self._channel('instagram')._get_provider()
        provider.platform.tag_products = False
        self.assertNotIn('catalog_management', provider._scopes())
        provider.platform.tag_products = True
        self.assertIn('catalog_management', provider._scopes())

    # ------------------------------------------------------------------
    def test_shop_address(self):
        """With eCommerce: the page in the shop of the Page / Channel's company, when published."""
        Post = self.env['social.post']
        company = self.env.company
        if 'website_url' not in self.mug._fields:
            self.assertFalse(Post._product_url(self.mug, company))
            return
        website = company.website_id or self.env['website'].search([], limit=1)
        website.domain = 'https://crafts.example.com'
        other = self.env['res.company'].create({'name': 'Wildlife'})
        self.env['website'].create({
            'name': 'Wildlife', 'company_id': other.id, 'domain': 'https://wildlife.example.com'})
        other.invalidate_recordset()
        self.mug.is_published = False
        self.assertFalse(Post._product_url(self.mug, company))
        self.mug.is_published = True
        self.assertEqual(Post._product_url(self.mug, company),
                         'https://crafts.example.com' + self.mug.website_url)
        self.assertTrue(Post._product_url(self.mug, other).startswith('https://wildlife.example.com/shop/'))
        post = self._post(self.page_a)
        self.assertIn('Mug (Large): https://crafts.example.com/shop/', post.product_preview)
        self.assertIn('Hat', post.product_preview.splitlines())
