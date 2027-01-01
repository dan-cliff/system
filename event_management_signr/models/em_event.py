from odoo import fields, models


class EmEvent(models.Model):
    _inherit = 'em.event'

    em_sign_request_count = fields.Integer('Sign Request Count', compute='_compute_em_sign_requests')
    em_signed_count = fields.Integer('Signed Count', compute='_compute_em_sign_requests')

    def _em_sign_request_domain(self):
        self.ensure_one()
        registrations = self.env['em.registration'].sudo().search([('event_id', '=', self.id)])
        return [('res_model', '=', 'em.registration'), ('res_id', 'in', registrations.ids)]

    def _compute_em_sign_requests(self):
        Request = self.env['signr.request']
        allowed = Request.has_access('read')
        for event in self:
            counts = dict(Request._read_group(
                event._em_sign_request_domain() + [('state', '!=', 'cancelled')], ['state'], ['__count'])) if allowed and event.id else {}
            event.em_sign_request_count = sum(counts.values())
            event.em_signed_count = counts.get('signed', 0)

    def action_em_request_signatures(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Request Signatures'),
            'res_model': 'em.signature.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_event_id': self.id, 'default_audience': 'vendor' if self.show_vendors else 'attendee'},
        }

    def action_view_em_sign_requests(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('signr.action_signr_request')
        action.update(domain=self._em_sign_request_domain(), context={'create': False})
        return action
