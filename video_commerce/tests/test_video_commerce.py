from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged


class VideoCommerceCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env['website'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.bowl, cls.spoon, cls.other = cls.env['product.template'].create([
            {'name': name, 'list_price': price, 'standard_price': cost, 'is_published': True, 'type': 'consu',
             'taxes_id': False}
            for name, price, cost in (('Walnut Bowl', 100, 40), ('Oak Spoon', 20, 5), ('Soap', 10, 2))])
        cls.partner = cls.env['res.partner'].create({'name': 'Buyer'})
        cls.video = cls.env['video.commerce'].create({
            'name': 'Turning a Bowl', 'link_code': 'walnut-bowl', 'website_id': cls.website.id,
            'youtube_url': 'https://www.youtube.com/watch?app=desktop&v=dQw4w9WgXcQ&t=3s',
            'product_line_ids': [(0, 0, {'product_tmpl_id': cls.bowl.id, 'timestamp': '2:15'}),
                                 (0, 0, {'product_tmpl_id': cls.spoon.id})],
        })

    def _order(self, products, **values):
        return self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {'product_id': p.product_variant_id.id, 'product_uom_qty': qty})
                           for p, qty in products],
            **values})

    def _discount(self, **values):
        self.video.write({'discount_code': 'BOWL10', 'discount_percent': 10, **values})
        self.video.action_create_discount()

    def _apply_code(self, order):
        rewards = order._try_apply_code('BOWL10')
        self.assertNotIn('error', rewards)
        for coupon, reward in rewards.items():
            order._apply_program_reward(reward, coupon)


@tagged('post_install', '-at_install')
class TestVideoCommerce(VideoCommerceCommon):

    def test_youtube_id(self):
        self.assertEqual(self.video.youtube_video_id, 'dQw4w9WgXcQ')
        for url in ('https://youtu.be/dQw4w9WgXc_?si=x', 'https://youtube.com/shorts/dQw4w9WgXc_',
                    'https://m.youtube.com/live/dQw4w9WgXc_'):
            self.video.youtube_url = url
            self.assertEqual(self.video.youtube_video_id, 'dQw4w9WgXc_')
        with self.assertRaises(ValidationError):
            self.video.youtube_url = 'https://youtube.com/@channel'

    def test_url_follows_the_production(self):
        production = self.env['video.production'].create({'name': 'Spoon'})
        video = self.env['video.commerce'].create({'name': 'Spoon', 'production_id': production.id})
        self.assertFalse(video.youtube_url)
        self.env['video.metadata'].create({
            'production_id': production.id, 'youtube_title': 'Spoon', 'youtube_url': 'https://www.tiktok.com/@us/video/1'})
        self.assertFalse(video.youtube_url)
        self.env['video.metadata'].create({
            'production_id': production.id, 'youtube_title': 'Spoon', 'youtube_url': 'https://youtu.be/aaaaaaaaaaa'})
        self.assertEqual(video.youtube_video_id, 'aaaaaaaaaaa')

    def test_results(self):
        order = self._order([(self.bowl, 2), (self.other, 1)], video_commerce_id=self.video.id)
        self.assertEqual(order.video_commerce_source, 'manual')
        self.assertEqual(self.video.order_count, 0)
        order.action_confirm()
        self.video.write({'other_cost': 30, 'other_income': 8})
        self.assertEqual(self.video.order_count, 1)
        self.assertEqual(self.video.sales_total, 210)
        self.assertEqual(self.video.featured_sales_total, 200)
        self.assertEqual(self.video.cost_of_goods, 82)
        self.assertEqual(self.video.net_result, 210 + 8 - 82 - 30)
        line = self.video.product_line_ids[0]
        self.assertEqual((line.quantity_sold, line.sales_total), (2, 200))
        order._action_cancel()
        self.assertEqual((self.video.order_count, self.video.sales_total), (0, 0))

    def test_production_cost(self):
        production = self.env['video.production'].create({'name': 'Bowl'})
        self.video.production_id = production
        order = self.env['purchase.order'].create({
            'partner_id': self.partner.id, 'video_production_id': production.id,
            'order_line': [(0, 0, {'product_id': self.other.product_variant_id.id, 'product_qty': 1,
                                   'price_unit': 70, 'tax_ids': False})]})
        self.assertEqual(self.video.purchase_cost, 0)
        order.button_confirm()
        self.assertEqual(self.video.purchase_cost, 70)
        self.assertEqual(self.video.net_result, -70)

    def test_description_block(self):
        self._discount(discount_until=fields.Date.today() + timedelta(days=5))
        block = self.video.description_block
        self.assertIn('/v/walnut-bowl\n', block)
        self.assertIn(f'Walnut Bowl (2:15): {self.video.product_line_ids[0].link_url}', block)
        self.assertIn(self.video.discount_until.strftime('until %d/%m/%Y'), block)
        first = self.video._merge_description('Intro')
        self.video.product_line_ids[1].unlink()
        second = self.video._merge_description(first + '\n\nOutro')
        self.assertNotIn('Oak Spoon', second)
        self.assertEqual(second.count('Walnut Bowl'), 1)
        self.assertTrue(second.startswith('Intro\n\n') and second.endswith('\n\nOutro'))
        with self.assertRaises(UserError):
            self.video._merge_description('x' * 4990)

    def test_add_to_metadata(self):
        production = self.env['video.production'].create({'name': 'Bowl'})
        self.video.production_id = production
        self.video.action_add_to_metadata()
        self.assertIn('/v/walnut-bowl', production.metadata_ids.youtube_description)
        self.video.action_add_to_metadata()
        self.assertEqual(len(production.metadata_ids), 1)
        self.assertEqual(production.metadata_ids.youtube_description, self.video.description_block)

    def test_discount_code_wins(self):
        self._discount()
        clicked = self.env['video.commerce'].create({'name': 'Another'})
        order = self._order([(self.bowl, 1)], video_commerce_id=clicked.id, video_commerce_source='link')
        self._apply_code(order)
        self.assertEqual((order.video_commerce_id, order.video_commerce_source), (self.video, 'code'))
        self.assertEqual(order.amount_untaxed, 90)
        order.action_confirm()
        self.assertEqual(self.video.sales_total, 90)

    def test_discount_only_on_featured_products(self):
        self.video.product_line_ids[1].unlink()
        self._discount(discount_featured_only=True)

        def total():
            order = self._order([(self.bowl, 1), (self.spoon, 1), (self.other, 1)])
            self._apply_code(order)
            return order.amount_untaxed

        self.assertEqual(total(), 130 - 10)
        self.video.product_line_ids = [(0, 0, {'product_tmpl_id': self.spoon.id})]
        self.assertEqual(total(), 130 - 12)
        # Emptying the video must not turn it into a discount on everything.
        self.video.product_line_ids.unlink()
        self.assertEqual(total(), 130 - 12)

    def test_stop_discount(self):
        self._discount()
        program = self.video.loyalty_program_id
        with self.assertRaises(UserError):
            self.video.discount_percent = 50
        self.video.action_stop_discount()
        self.assertFalse(program.active)
        self.assertNotIn('BOWL10', self.video.description_block)
        self.assertIn('error', self._order([(self.bowl, 1)])._try_apply_code('BOWL10'))
        self._discount(discount_percent=20)
        self.assertEqual(self.video.loyalty_program_id.reward_ids.discount, 20)
        program = self.video.loyalty_program_id
        self.video.unlink()
        self.assertFalse(program.active)

    def test_permissions(self):
        def user(login, *groups):
            return new_test_user(self.env, login, groups=','.join(
                ['base.group_user'] + [f'video_commerce.group_video_commerce_{g}' for g in groups]))

        nobody, creator, owner = user('vc_none', 'user'), user('vc_create', 'create_only'), user('vc_own', 'edit_own')
        viewer, deleter = user('vc_view', 'view_all'), user('vc_delete', 'delete_own', 'edit_own')
        Video = self.env['video.commerce']
        self.assertFalse(Video.with_user(nobody).search([]))
        with self.assertRaises(AccessError):
            Video.with_user(nobody).create({'name': 'No'})
        values = {'name': 'Mine', 'product_line_ids': [(0, 0, {'product_tmpl_id': self.bowl.id})]}
        mine = Video.with_user(creator).create(values)
        self.assertEqual(mine.product_line_ids.product_tmpl_id, self.bowl)
        with self.assertRaises(AccessError):
            mine.name = 'Changed'
        mine = Video.with_user(owner).create(values)
        mine.name = 'Changed'
        mine.product_line_ids.unlink()
        self.assertEqual(Video.with_user(owner).search([]), mine)
        with self.assertRaises(AccessError):
            mine.unlink()
        mine.discount_code = 'MINE'
        with self.assertRaises(AccessError):
            mine.action_create_discount()
        with self.assertRaises(AccessError):
            mine.loyalty_program_id = self.env['loyalty.program'].search([], limit=1).id
        self.assertIn(self.video, Video.with_user(viewer).search([]))
        with self.assertRaises(AccessError):
            self.video.with_user(viewer).name = 'Changed'
        Video.with_user(deleter).create(values).unlink()
        with self.assertRaises(AccessError):
            self.video.with_user(deleter).unlink()
        # The whole form opens without access to Video Production or Sales.
        with Form(self.video.with_user(viewer)) as form:
            self.assertEqual(form.name, 'Turning a Bowl')


@tagged('post_install', '-at_install')
class TestVideoCommerceWebsite(HttpCase, VideoCommerceCommon):

    def setUp(self):
        super().setUp()
        self.website.domain = False
        # The test client would count as a bot.
        self.startPatcher(patch.object(self.env.registry['ir.http'], 'is_a_bot', lambda *args: False))

    def _add_to_cart(self, product):
        return self.make_jsonrpc_request('/shop/cart/add', {
            'product_template_id': product.id, 'product_id': product.product_variant_id.id, 'quantity': 1})

    def _last_order(self):
        return self.env['sale.order'].search([], order='id desc', limit=1)

    def test_video_page(self):
        self.spoon.is_published = False
        self._discount()
        response = self.url_open('/v/walnut-bowl')
        self.assertEqual(response.status_code, 200)
        self.assertIn('youtube-nocookie.com/embed/dQw4w9WgXcQ', response.text)
        self.assertIn('Walnut Bowl', response.text)
        self.assertIn('/coupon/BOWL10?r=/shop"', response.text)
        self.assertNotIn('Oak Spoon', response.text)
        self.assertEqual(self.video.click_count, 1)

    def test_links_never_break(self):
        def path(url):
            return self.url_open(url).url.split('?')[0].replace(self.base_url(), '')

        self.assertTrue(path(f'/v/walnut-bowl/{self.bowl.id}').startswith('/shop/'))
        self.assertEqual(path(f'/v/walnut-bowl/{self.other.id}'), '/v/walnut-bowl')
        self.bowl.is_published = False
        self.assertEqual(path(f'/v/walnut-bowl/{self.bowl.id}'), '/v/walnut-bowl')
        self.video.active = False
        self.assertEqual(path('/v/walnut-bowl'), '/shop')
        self.assertEqual(path('/v/nothing'), '/shop')

    def test_clicks_add_up(self):
        for _i in range(3):
            self.url_open(f'/v/walnut-bowl/{self.bowl.id}', allow_redirects=False)
        self.env.invalidate_all()
        self.assertEqual(self.video.visit_ids.count, 3)
        self.assertEqual(self.video.product_line_ids[0].click_count, 3)

    def test_order_after_a_click(self):
        self.url_open(f'/v/walnut-bowl/{self.bowl.id}')
        self._add_to_cart(self.bowl)
        order = self._last_order()
        self.assertEqual((order.video_commerce_id, order.video_commerce_source), (self.video, 'link'))
        # The last video clicked counts, also for a cart that already exists.
        second = self.env['video.commerce'].create({
            'name': 'Second', 'link_code': 'second', 'website_id': self.website.id})
        self.url_open('/v/second')
        self.env.invalidate_all()
        self.assertEqual(order.video_commerce_id, second)

    def test_code_from_the_page(self):
        self._discount()
        self.url_open('/v/walnut-bowl')
        self.url_open('/coupon/BOWL10?r=/shop')
        self._add_to_cart(self.bowl)
        self.url_open('/shop/cart')
        self.env.invalidate_all()
        order = self._last_order()
        self.assertEqual((order.video_commerce_id, order.video_commerce_source), (self.video, 'code'))
        self.assertEqual(order.amount_untaxed, 90)
        self.assertIn('/coupon/BOWL10?r=/shop/cart', self.url_open('/v/walnut-bowl').text)

    def test_order_without_a_click(self):
        self._add_to_cart(self.bowl)
        self.assertFalse(self._last_order().video_commerce_id)

    def test_old_click_does_not_count(self):
        self.url_open('/v/walnut-bowl')
        with patch.object(self.env.registry['video.commerce'], '_attribution_days', lambda *args: -1):
            self._add_to_cart(self.bowl)
        self.assertFalse(self._last_order().video_commerce_id)

    def test_video_on_product_page(self):
        url = self.bowl.website_url
        self.assertIn('embed/dQw4w9WgXcQ', self.url_open(url).text)
        self.video.show_on_product_pages = False
        self.assertNotIn('embed/dQw4w9WgXcQ', self.url_open(url).text)
