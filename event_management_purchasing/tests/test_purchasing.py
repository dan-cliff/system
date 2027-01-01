from odoo.tests import tagged

from odoo.addons.event_management.tests.common import EventCase


@tagged('post_install', '-at_install')
class TestPurchasing(EventCase):

    def test_purchase_from_event(self):
        product = self.env['product.product'].create({'name': 'Marquee', 'supplier_taxes_id': False})
        order = self.env['purchase.order'].with_context(self.event.action_em_new_purchase()['context']).create({
            'partner_id': self.env['res.partner'].create({'name': 'Hire Co'}).id,
            'order_line': [(0, 0, {'product_id': product.id, 'product_qty': 2, 'price_unit': 75})]})
        self.assertEqual(order.em_event_id, self.event)
        self.assertEqual((self.event.em_purchase_count, self.event.em_purchase_total), (1, 0))
        order.state = 'purchase'
        self.event.invalidate_recordset()
        self.assertEqual(self.event.em_purchase_total, 150)

    def test_hidden_without_purchase_rights(self):
        event = self.event.with_user(self._user('u', 'event_view_all'))
        self.assertEqual((event.em_purchase_count, event.em_purchase_total), (0, 0))
