from odoo import fields, models


class EmEvent(models.Model):
    _inherit = 'em.event'

    em_trip_count = fields.Integer('Trip Count', compute='_compute_em_travel')
    em_travel_booking_count = fields.Integer('Travel Booking Count', compute='_compute_em_travel')

    def _compute_em_travel(self):
        self._em_link_count('travel.trip', 'em_trip_count')
        self._em_link_count('travel.booking', 'em_travel_booking_count')

    def _em_trip_defaults(self):
        self.ensure_one()
        purpose = self.env.ref('advanced_travel.travel_purpose_event', raise_if_not_found=False)
        days = self._em_days()
        venue = self.venue_id
        return {
            'default_name': self.name,
            'default_purpose_id': purpose.id if purpose and purpose.sudo().active else False,
            'default_destination': venue.city or venue.name,
            'default_country_id': (venue.country_id or self.company_id.country_id).id,
            'default_date_from': fields.Date.to_string(days[0]),
            'default_date_to': fields.Date.to_string(days[-1]),
        }

    def action_em_new_trip(self):
        return self._em_new_action('travel.trip', self.env._('Travel Request'), self._em_trip_defaults())

    def action_view_em_trips(self):
        return self._em_link_action('travel.trip', self.env._('Trips'), 'advanced_travel.action_trip_all',
                                    self._em_trip_defaults())

    def action_view_em_travel_bookings(self):
        action = self._em_link_action('travel.booking', self.env._('Travel Bookings'))
        action['context'] = {'create': False}
        return action
