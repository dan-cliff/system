from datetime import date

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestVineyardInventory(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.site = cls.env['vineyard.vineyard'].create({'name': 'Home', 'code': 'HV'})
        cls.block = cls.env['vineyard.block'].create({
            'name': 'North', 'code': 'B1', 'vineyard_id': cls.site.id, 'area': 1,
            'variety_id': cls.env.ref('vineyard_management.variety_shiraz').id})
        cls.user = new_test_user(cls.env, login='vy_inv', groups=(
            'base.group_user,vineyard_management.group_harvest_edit_all,'
            'vineyard_management.group_harvest_complete,vineyard_management.group_block_view_all'))
        cls.harvest = cls.env['vineyard.harvest'].create({
            'block_id': cls.block.id, 'date_planned': date(2027, 3, 1), 'pick_ids': [
                (0, 0, {'gross_weight': 1100, 'tare_weight': 100}),
                (0, 0, {'gross_weight': 500}),
                (0, 0, {'gross_weight': 50, 'grade_id': cls.env.ref('vineyard_management.grade_reject').id})]})

    def test_receive_and_reopen(self):
        """A picker with no Inventory rights completes the harvest; the grapes arrive as lots."""
        self.harvest.with_user(self.user).action_complete()
        picks = self.harvest.pick_ids
        self.assertEqual(picks.mapped('in_stock'), [True, True, False])
        self.assertEqual(picks[0].lot_id.name, picks[0].name)
        self.assertEqual(picks[0].lot_id.product_id.name, 'Shiraz Grapes')
        self.assertEqual(picks[0].stock_quantity, 1000)
        self.assertEqual(picks[0].lot_id.product_id.qty_available, 1500)
        self.assertFalse(self.harvest.to_receive)
        # Correct a weight: the grapes leave stock and come back.
        self.harvest.with_user(self.user).action_reopen()
        self.assertEqual(picks[0].lot_id.product_id.qty_available, 0)
        picks[0].gross_weight = 1200
        lot = picks[0].lot_id
        self.harvest.with_user(self.user).action_complete()
        self.assertEqual(picks[0].lot_id, lot)
        self.assertEqual(picks[0].stock_quantity, 1100)

    def test_used_grapes_cannot_be_reopened(self):
        self.harvest.action_complete()
        pick = self.harvest.pick_ids[0]
        self.env['stock.quant']._update_available_quantity(
            pick.lot_id.product_id, pick.stock_move_id.location_dest_id, -10, lot_id=pick.lot_id)
        with self.assertRaises(UserError):
            self.harvest.action_reopen()

    def test_receive_by_hand(self):
        self.env.company.vineyard_receive_on_complete = False
        self.harvest.action_complete()
        self.assertFalse(any(self.harvest.pick_ids.mapped('in_stock')))
        self.assertTrue(self.harvest.to_receive)
        self.harvest.with_user(self.user).action_receive()
        self.assertEqual(self.harvest.received_count, 2)
        self.assertFalse(self.harvest.to_receive)
