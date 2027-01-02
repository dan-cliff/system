from odoo import fields, models


class EmEvent(models.Model):
    _inherit = 'em.event'

    em_invoice_count = fields.Integer('Invoice Count', compute='_compute_em_invoice_count')

    def _compute_em_invoice_count(self):
        self._em_link_count('account.move', 'em_invoice_count')

    def action_view_em_invoices(self):
        return self._em_link_action('account.move', self.env._('Invoices'), context={'default_move_type': 'out_invoice'})
