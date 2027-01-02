from odoo import fields, models
from odoo.exceptions import UserError


class EmEvent(models.Model):
    _inherit = 'em.event'

    onsite_location_id = fields.Many2one(
        'hr.work.location', string='On Site Location', tracking=True, ondelete='set null', check_company=True,
        help='Tickets of this event are scanned at the kiosks of this location.')
    onsite_kiosk_ids = fields.Many2many('advanced.attendance.kiosk', string='Kiosks', compute='_compute_onsite_kiosk_ids',
                                        groups='advanced_attendance.group_onsite_user')

    def _compute_onsite_kiosk_ids(self):
        Kiosk = self.env['advanced.attendance.kiosk']
        kiosks = Kiosk.search([('work_location_id', 'in', self.onsite_location_id.ids)]) \
            if self.onsite_location_id and Kiosk.has_access('read') else Kiosk
        for event in self:
            event.onsite_kiosk_ids = kiosks.filtered(
                lambda k, event=event: event.onsite_location_id and k.work_location_id == event.onsite_location_id)

    def action_em_create_onsite_location(self):
        """A Work Location at the event's venue, with a kiosk to scan tickets at."""
        self.ensure_one()
        self.check_access('write')
        if self.onsite_location_id:
            raise UserError(self.env._('This event already has an On Site Location.'))
        # sudo: part of planning the event, which the user may do.
        event = self.sudo()
        venue = event.venue_id
        address = event.company_id.partner_id
        if venue.street or venue.city:
            address = address.create({
                'name': venue.name, 'type': 'other', 'parent_id': address.id, 'street': venue.street,
                'street2': venue.street2, 'city': venue.city, 'state_id': venue.state_id.id, 'zip': venue.zip,
                'country_id': venue.country_id.id,
            })
        location = self.env['hr.work.location'].sudo().create({
            'name': event.name, 'company_id': event.company_id.id, 'address_id': address.id, 'location_type': 'other'})
        # Scanning only (camera and handheld scanner): the public uses this
        # kiosk, so it must not list our employees' names.
        self.env['advanced.attendance.kiosk'].sudo().create({
            'name': event.name, 'company_id': event.company_id.id, 'work_location_id': location.id, 'tz': event.tz,
            'identify_badge': True, 'identify_reader': True, 'identify_name': False,
            'welcome_message': self.env._('Scan the code on your ticket to sign in.'),
        })
        event.onsite_location_id = location

    def action_view_onsite_kiosks(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('advanced_attendance.action_attendance_kiosk')
        action.update(domain=[('work_location_id', '=', self.onsite_location_id.id)],
                      context={'default_work_location_id': self.onsite_location_id.id,
                               'default_company_id': self.company_id.id, 'default_name': self.name})
        return action

    def _em_series_values(self):
        return {**super()._em_series_values(), 'onsite_location_id': self.onsite_location_id.id}
