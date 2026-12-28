from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestVineyardSale(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.wine = cls.env['vineyard.wine'].create({'name': 'Shiraz', 'alcohol': 14})
        cls.wine.action_create_product()
        cls.shop = cls.env['res.partner'].create({'name': 'Bottle Shop', 'vineyard_reseller': True})
        cls.buyer = cls.env['res.partner'].create({'name': 'Wanda'})

    def _allocation(self, code):
        return self.wine.allocation_ids.filtered(lambda a: a.channel_id.code == code)

    def _order(self, partner, bottles, uom=None):
        return self.env['sale.order'].create({'partner_id': partner.id, 'order_line': [(0, 0, {
            'product_id': self.wine.bottle_product_id.id, 'product_uom_qty': bottles,
            **({'product_uom_id': uom.id} if uom else {})})]})

    def test_channels_and_allocations(self):
        self._allocation('reseller').bottles = 100
        order = self._order(self.shop, 5, self.env.ref('uom.product_uom_dozen'))
        self.assertTrue(order.vineyard_has_wine)
        self.assertEqual(order.vineyard_channel_id.code, 'reseller')
        self.assertIn('licence', order.vineyard_warning)
        self.shop.vineyard_liquor_licence = '32123456'
        self.env.invalidate_all()
        self.assertFalse(order.vineyard_warning)
        self.assertEqual(self._allocation('reseller').sold, 0)
        order.action_confirm()
        self.env.invalidate_all()
        self.assertEqual(self._allocation('reseller').sold, 60)
        self.assertEqual(self._allocation('reseller').remaining, 40)
        self.assertIn('40', self._order(self.shop, 41).vineyard_warning)
        self._order(self.buyer, 6).action_confirm()
        self.env.invalidate_all()
        self.assertEqual(self._allocation('direct').sold, 6)
        self.assertEqual(self._allocation('direct').remaining, 0)
        self.assertIn(order, self.env['sale.order'].search([('vineyard_has_wine', '=', True)]))

    def test_other_orders(self):
        product = self.env['product.product'].create({'name': 'Mug'})
        order = self.env['sale.order'].create({
            'partner_id': self.buyer.id, 'order_line': [(0, 0, {'product_id': product.id})]})
        self.assertFalse(order.vineyard_has_wine)
        self.assertNotIn(order, self.env['sale.order'].search([('vineyard_has_wine', '=', True)]))
        with Form(self.env['sale.order']) as form:
            form.partner_id = self.shop
        self.assertEqual(form.record.vineyard_channel_id.code, 'reseller')
