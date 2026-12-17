from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_move_count = fields.Integer('Bills Count', compute='_compute_contractor_move_count')

    def _compute_contractor_move_count(self):
        self._contractor_link_count('account.move', 'contractor_move_count')

    def action_view_contractor_move(self):
        return self._contractor_link_action('account.move', self.env._('Bills'), 'account.action_move_in_invoice_type')
