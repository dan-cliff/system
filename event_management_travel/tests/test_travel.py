from odoo.tests import tagged

from odoo.addons.event_management.tests.common import EventCase


@tagged('post_install', '-at_install')
class TestTravel(EventCase):

    def test_trip_from_event(self):
        self.event.venue_id = self.env['em.venue'].create(
            {'name': 'Hall', 'city': 'Ballarat', 'country_id': self.env.ref('base.au').id})
        context = self.event.action_em_new_trip()['context']
        employee = self.env['hr.employee'].create({'name': 'Kim'})
        trip = self.env['travel.trip'].with_context(context).create({
            'traveller_ids': employee.ids,
            'booking_ids': [(0, 0, {
                'booking_type': 'hotel', 'destination': 'Ballarat', 'country_id': self.env.ref('base.au').id,
                'date_from': self.event._em_days()[0], 'date_to': self.event._em_days()[0]})],
        })
        self.assertEqual(trip.em_event_id, self.event)
        self.assertEqual(trip.destination, 'Ballarat')
        self.assertEqual(trip.date_from, self.event._em_days()[0])
        self.assertEqual((self.event.em_trip_count, self.event.em_travel_booking_count), (1, 1))
