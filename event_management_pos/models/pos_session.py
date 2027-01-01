from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError


class PosSession(models.Model):
    _name = 'pos.session'
    _inherit = ['pos.session', 'em.event.link.mixin']

    @api.model
    def _em_event_choices(self, company):
        """The events a register can be opened for: on now, just finished or
        coming up soon."""
        now = fields.Datetime.now()
        return self.env['em.event'].sudo().search([
            ('company_id', '=', company.id), ('state', 'in', ('confirmed', 'done')),
            ('date_start', '<=', now + timedelta(days=14)), ('date_end', '>=', now - timedelta(days=2)),
        ], order='date_start')

    def em_get_events(self):
        """For the opening popup: names only, so cashiers need no Events permission."""
        self.ensure_one()
        self.check_access('read')
        return {
            'events': [{'id': event.id, 'name': event.name, 'dates': event._em_dates_label()}
                       for event in self._em_event_choices(self.company_id)],
            'current': self.sudo().em_event_id.id,
        }

    def em_set_event(self, event_id):
        self.ensure_one()
        self.check_access('write')
        event = self._em_event_choices(self.company_id).filtered(lambda e: e.id == event_id)
        if event_id and not event and self.sudo().em_event_id.id != event_id:
            raise UserError(self.env._('This event can no longer be picked.'))
        self.sudo().em_event_id = event_id or False
        return True
