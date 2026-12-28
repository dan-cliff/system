from odoo.addons.point_of_sale.tests.common import TestPoSCommon
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged('post_install', '-at_install')
class TestVineyardPos(TestPoSCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids += cls.env.ref('vineyard_management.group_vineyard_admin')

    def test_cellar_door_sales(self):
        wine = self.env['vineyard.wine'].create({'name': 'Rosé'})
        with self.assertRaises(UserError):
            wine.sell_cellar_door = True
        wine.action_create_product()
        self.assertFalse(wine.sell_cellar_door)
        wine.sell_cellar_door = True
        product = wine.bottle_product_id
        self.assertTrue(product.available_in_pos)
        product.write({'lst_price': 25, 'taxes_id': [(5, 0, 0)]})
        allocation = wine.allocation_ids.filtered(lambda a: a.channel_id.code == 'cellar_door')
        allocation.bottles = 10
        self.config = self.basic_config
        self.open_new_session()
        self.env['pos.order'].sync_from_ui([
            self.create_ui_order_data([(product, 3)]), self.create_ui_order_data([(product, 1)])])
        self.env.invalidate_all()
        self.assertEqual(allocation.sold, 4)
        self.assertEqual(allocation.remaining, 6)
