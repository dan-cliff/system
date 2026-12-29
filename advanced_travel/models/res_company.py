from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = 'res.company'

    travel_admin_self_approval = fields.Boolean(
        string='Administrators Approve Their Own Trips',
        help='Let Travel Administrators approve trips they requested or travel on. '
             'Off: someone else always has to approve.')
    travel_portal_requests = fields.Boolean(
        string='Requests from the Portal', default=True,
        help='People with a portal login linked to their employee can request trips on the portal.')
    travel_price_rise_percent = fields.Float(
        string='Price Rise Allowed (%)', default=10,
        help='When booking takes a trip more than this above its approved cost, it goes through the Approval '
             'Rules again before it is booked.')
    travel_presence = fields.Boolean(
        string='Update Presence and Working Location',
        help='Show where travelling workers are, from their bookings, for the days they are there.')

    @api.constrains('travel_price_rise_percent')
    def _check_travel_price_rise_percent(self):
        if any(company.travel_price_rise_percent < 0 for company in self):
            raise ValidationError(_('The price rise allowed cannot be negative.'))

    def write(self, vals):
        changed = self.filtered(
            lambda company: company.travel_presence != bool(vals['travel_presence'])) if 'travel_presence' in vals else None
        result = super().write(vals)
        if changed:
            self.env['travel.booking'].sudo().search(
                [('company_id', 'in', changed.ids), ('state', '=', 'booked')])._sync_presence()
        return result
