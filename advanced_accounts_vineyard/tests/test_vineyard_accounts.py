from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestVineyardAccounts(TransactionCase):

    def test_nursery_is_an_account(self):
        nursery = self.env['advanced.account'].create({'name': 'Vine Nursery'})
        site = self.env['vineyard.vineyard'].create({'name': 'Home', 'code': 'HV'})
        block = self.env['vineyard.block'].create({'name': 'North', 'code': 'B1', 'vineyard_id': site.id})
        with Form(self.env['vineyard.planting']) as form:
            form.block_id = block
            form.quantity = 10
            form.adv_supplier_id = nursery
        self.assertEqual(form.record.supplier_id, nursery.partner_id)
