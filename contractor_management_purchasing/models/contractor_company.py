from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_purchase_count = fields.Integer('Purchases Count', compute='_compute_contractor_purchase_count')

    def _compute_contractor_purchase_count(self):
        self._contractor_link_count('purchase.order', 'contractor_purchase_count')

    def action_view_contractor_purchase(self):
        return self._contractor_link_action('purchase.order', self.env._('Purchases'), 'purchase.purchase_form_action')
