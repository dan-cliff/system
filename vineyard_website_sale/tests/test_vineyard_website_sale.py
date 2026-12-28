from odoo.exceptions import ValidationError
from odoo.http import root
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestVineyardWebsiteSale(HttpCase):

    def setUp(self):
        super().setUp()
        self.wine = self.env['vineyard.wine'].create({'name': 'Shiraz'})
        self.wine.action_create_product()
        self.wine.list_price = 30
        self.wine.sell_online = True
        self.website = self.env['website'].search([], limit=1)
        self.website.account_on_checkout = 'optional'
        self.website.company_id.vineyard_liquor_licence = '36123456'
        self.order = self.env['sale.order'].create({
            'website_id': self.website.id, 'partner_id': self.website.user_id.partner_id.id,
            'order_line': [(0, 0, {'product_id': self.wine.bottle_product_id.id, 'product_uom_qty': 2})]})
        session = self.authenticate(None, None)
        session['sale_order_id'] = self.order.id
        root.session_store.save(session)

    def test_age_check(self):
        self.assertTrue(self.wine.bottle_product_id.is_published)
        self.assertEqual(self.order.vineyard_channel_id.code, 'online')
        self.assertFalse(self.order._allow_express_checkout())
        with self.assertRaises(ValidationError):
            self.order._check_cart_is_ready_to_be_paid()
        page = self.url_open('/shop/checkout')
        self.assertTrue(page.url.endswith('/shop/age'), page.url)
        self.assertIn('36123456', page.text)
        # The box is not ticked: still held back.
        token = page.text.split('name="csrf_token" value="')[1].split('"')[0]
        page = self.url_open('/shop/age/confirm', data={'csrf_token': token})
        self.assertIn('/shop/age', page.url)
        self.assertFalse(self.order.vineyard_age_confirmed_at)
        page = self.url_open('/shop/age/confirm', data={'csrf_token': token, 'over_18': '1'})
        self.assertNotIn('/shop/age', page.url)
        self.assertTrue(self.order.vineyard_age_confirmed_at)

    def test_no_wine_no_age_check(self):
        self.order.order_line.product_id = self.env['product.product'].create({'name': 'Mug', 'list_price': 5})
        self.assertNotIn('/shop/age', self.url_open('/shop/checkout').url)
