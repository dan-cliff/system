from odoo import fields, models


class EmEvent(models.Model):
    _inherit = 'em.event'

    em_pos_session_ids = fields.One2many('pos.session', 'em_event_id', string='Point of Sale Sessions',
                                         groups='point_of_sale.group_pos_user')
    em_pos_session_count = fields.Integer('POS Session Count', compute='_compute_em_pos')
    em_pos_total = fields.Monetary('Point of Sale Income', compute='_compute_em_pos',
                                   help='What the linked Point of Sale sessions sold, tax included.')

    def _compute_em_pos(self):
        self._em_link_count('pos.session', 'em_pos_session_count')
        totals = {}
        if self.env['pos.session'].has_access('read') and self.env['pos.order'].has_access('read'):
            for session, total in self.env['pos.order']._read_group(
                    [('session_id.em_event_id', 'in', self.ids), ('state', 'in', ('paid', 'done', 'invoiced'))],
                    ['session_id'], ['amount_total:sum']):
                event = session.em_event_id
                total = session.currency_id._convert(total, event.currency_id, event.company_id, event.date_start.date())
                totals[event.id] = totals.get(event.id, 0.0) + total
        for event in self:
            event.em_pos_total = totals.get(event.id, 0.0)

    def action_view_em_pos_sessions(self):
        action = self._em_link_action('pos.session', self.env._('Point of Sale Sessions'))
        action['context'] = {'create': False}
        return action
