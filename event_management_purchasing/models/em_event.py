from odoo import fields, models


class EmEvent(models.Model):
    _inherit = 'em.event'

    em_purchase_count = fields.Integer('Purchase Count', compute='_compute_em_purchases')
    em_purchase_total = fields.Monetary('Purchases', compute='_compute_em_purchases',
                                        help='The total of the confirmed purchase orders, tax included.')

    def _compute_em_purchases(self):
        self._em_link_count('purchase.order', 'em_purchase_count', [('state', '!=', 'cancel')])
        totals = {}
        if self.env['purchase.order'].has_access('read'):
            totals = dict(self.env['purchase.order']._read_group(
                [('em_event_id', 'in', self.ids), ('state', '=', 'purchase')], ['em_event_id'], ['amount_total_cc:sum']))
        for event in self:
            event.em_purchase_total = totals.get(event, 0.0)

    def action_em_new_purchase(self):
        return self._em_new_action('purchase.order', self.env._('New Purchase'))

    def action_view_em_purchases(self):
        return self._em_link_action('purchase.order', self.env._('Purchases'), 'purchase.purchase_rfq')
