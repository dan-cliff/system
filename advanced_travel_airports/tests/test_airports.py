import csv
import io
from datetime import timedelta
from unittest.mock import patch

import requests

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

from ..models import travel_airport

COLUMNS = [
    'id', 'ident', 'type', 'name', 'latitude_deg', 'longitude_deg', 'elevation_ft', 'continent', 'iso_country',
    'iso_region', 'municipality', 'scheduled_service', 'icao_code', 'iata_code', 'gps_code', 'local_code',
    'home_link', 'wikipedia_link', 'keywords',
]


def airport(number, **values):
    return {
        'id': str(number), 'ident': 'YMML', 'type': 'large_airport', 'name': 'Melbourne Airport',
        'latitude_deg': '-37.673302', 'longitude_deg': '144.843002', 'elevation_ft': '434', 'continent': 'OC',
        'iso_country': 'AU', 'iso_region': 'AU-VIC', 'municipality': 'Melbourne', 'scheduled_service': 'yes',
        'icao_code': 'YMML', 'iata_code': 'MEL', 'keywords': 'Tullamarine, "Tulla"', **values}


def answer(rows=(), status=200, body=None, columns=COLUMNS):
    if body is None:
        file = io.StringIO()
        writer = csv.DictWriter(file, columns, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
        body = file.getvalue().encode()
    response = requests.Response()
    response.status_code, response.reason = status, 'Reason'
    response.url = travel_airport.AIRPORTS_URL
    response.headers['ETag'] = '"abc"'
    response.raw = io.BytesIO(body)
    response.elapsed = timedelta(seconds=1)
    return response


@tagged('post_install', '-at_install')
class TestAirports(TransactionCase):

    def setUp(self):
        super().setUp()
        self.env['travel.airport'].with_context(active_test=False).search([]).unlink()
        self.env['travel.airport.call'].search([]).unlink()
        self.registry_enter_test_mode()

    def _load(self, *answers):
        """Load with these answers; return the calls logged, oldest first."""
        before = self.env['travel.airport.call'].search([])
        with patch.object(travel_airport.requests, 'get', side_effect=answers) as get, \
                patch.object(travel_airport.time, 'sleep'), self._quiet():
            self.env['travel.airport']._cron_load()
        self.assertEqual(get.call_count, len(answers))
        self.env.invalidate_all()
        return (self.env['travel.airport.call'].search([]) - before).sorted('id')

    def _quiet(self):
        return patch.object(travel_airport._logger, 'warning')

    def test_load(self):
        call = self._load(answer([airport(1), airport(2, name='Field', iata_code='', iso_country='ZZ')]))
        Airport = self.env['travel.airport']
        mel, field = Airport.search([], order='source_id')
        self.assertEqual((mel.display_name, mel.country_id, mel.scheduled_service, mel.airport_type, mel.latitude),
                         ('Melbourne Airport (MEL)', self.env.ref('base.au'), True, 'Large airport', -37.673302))
        self.assertEqual((field.display_name, field.country_id.id, field.country_code), ('Field', False, 'ZZ'))
        self.assertEqual(
            (call.state, call.status_code, call.rows_read, call.rows_created, call.attempt), ('success', 200, 2, 2, 1))
        self.assertEqual((call.method, call.url), ('GET', travel_airport.AIRPORTS_URL))
        self.assertIn('User-Agent', call.request_headers)
        self.assertIn('ETag: "abc"', call.response_headers)
        self.assertIn('id,ident,type', call.response_start)
        self.assertTrue(call.finished_at and call.response_size)
        for step in ('GET https://', 'HTTP 200', 'Received', 'Read 2 rows', 'Added batch 1', 'ZZ', 'Succeeded'):
            self.assertIn(step, call.details)
        # Unchanged the next night.
        again = self._load(answer([airport(1), airport(2, name='Field', iata_code='', iso_country='ZZ')]))
        self.assertEqual((again.rows_created, again.rows_updated, again.rows_archived), (0, 0, 0))

    def test_changes(self):
        rows = [airport(number) for number in range(1, 11)]
        self._load(answer(rows))
        rows[0]['name'] = 'Tullamarine'
        call = self._load(answer(rows[:9] + [airport(11), airport('x'), airport(12, name=' ')]))
        self.assertEqual((call.rows_created, call.rows_updated, call.rows_archived, call.rows_skipped), (1, 1, 1, 2))
        self.assertIn("name from 'Melbourne Airport' to 'Tullamarine'", call.details)
        gone = self.env['travel.airport'].with_context(active_test=False).search([('source_id', '=', 10)])
        self.assertFalse(gone.active)
        self._load(answer(rows))
        self.assertTrue(gone.active)

    def test_bad_answers_change_nothing(self):
        self._load(answer([airport(number) for number in range(1, 11)]))
        for bad, error in (
            (answer([airport(1)]), 'incomplete'),
            (answer([]), 'incomplete'),
            (answer(body=b'<html>Sorry</html>'), 'misses these columns'),
            (answer(body=b'\xff\xfe\x00'), 'not a readable CSV'),
            (answer(status=404, body=b'gone'), 'HTTP 404'),
        ):
            call = self._load(bad)
            self.assertEqual(call.state, 'failed')
            self.assertIn(error, call.error)
            self.assertEqual(self.env['travel.airport'].search_count([]), 10)

    def test_retries_are_logged(self):
        calls = self._load(requests.ConnectionError('no route'), answer(status=503, body=b'busy'), answer([airport(1)]))
        self.assertEqual(calls.mapped('state'), ['failed', 'failed', 'success'])
        self.assertEqual(calls.mapped('attempt'), [1, 2, 3])
        self.assertIn('no route', calls[0].error)
        self.assertEqual((calls[1].status_code, calls[1].response_start), (503, 'busy'))
        self.assertEqual(len(self._load(*[requests.Timeout('slow')] * 3)), 3)

    def test_error_keeps_the_log(self):
        with patch.object(type(self.env['travel.airport']), '_store', side_effect=ZeroDivisionError('oops')):
            call = self._load(answer([airport(1)]))
        self.assertEqual((call.state, call.status_code), ('failed', 200))
        self.assertIn('Traceback', call.error)
        # One stopped half way is not left running.
        call.started_at = '2027-01-31 10:05:00'
        self.assertEqual(call.with_context(tz='UTC').display_name, '31/01/2027 10:05:00')
        call.state = 'running'
        self.env.flush_all()
        self._load(answer([airport(1)]))
        self.assertEqual(call.state, 'failed')

    def test_administrators_only(self):
        self._load(answer([airport(1)]))
        traveller = new_test_user(self.env, 'air_travel', groups='advanced_travel.group_travel_admin')
        admin = new_test_user(self.env, 'air_admin', groups='base.group_system')
        menus = self.env.ref('advanced_travel_airports.menu_airports') | self.env.ref(
            'advanced_travel_airports.menu_airports_list') | self.env.ref('advanced_travel_airports.menu_airports_log')
        self.assertFalse(menus.with_user(traveller)._filter_visible_menus())
        self.assertEqual(menus.with_user(admin)._filter_visible_menus(), menus)
        # Also under Travel > Configuration, still for system administrators only.
        both = new_test_user(self.env, 'air_both', groups='advanced_travel.group_travel_admin,base.group_system')
        in_travel = self.env.ref('advanced_travel_airports.menu_travel_airports_list') | self.env.ref(
            'advanced_travel_airports.menu_travel_airports_log')
        shown = self.env['ir.ui.menu'].with_user(both).load_menus(False)
        config = shown[self.env.ref('advanced_travel.menu_travel_config').id]
        self.assertLessEqual(set(in_travel.ids), set(config['children']))
        self.assertFalse(in_travel.with_user(traveller)._filter_visible_menus())
        # Travellers can pick an airport on a trip, nothing more.
        self.assertTrue(self.env['travel.airport'].with_user(traveller).search([]))
        with self.assertRaises(AccessError):
            self.env['travel.airport'].with_user(traveller).search([]).name = 'x'
        with self.assertRaises(AccessError):
            self.env['travel.airport.call'].with_user(traveller).search([])
        for model in ('travel.airport', 'travel.airport.call'):
            self.assertTrue(self.env[model].with_user(admin).search([]))
            with self.assertRaises(AccessError):
                self.env[model].with_user(admin).search([]).unlink()
        with self.assertRaises(AccessError):
            self.env['travel.airport'].with_user(traveller).action_load_now()
        trigger = self.env['ir.cron.trigger'].search_count([])
        self.env['travel.airport'].with_user(admin).action_load_now()
        self.assertEqual(self.env['ir.cron.trigger'].search_count([]), trigger + 1)

    def test_every_night(self):
        cron = self.env.ref('advanced_travel_airports.ir_cron_load_airports')
        self.assertTrue(cron.active)
        self.assertEqual((cron.interval_number, cron.interval_type, cron.nextcall.strftime('%H:%M')),
                         (1, 'days', '15:30'))

    def test_trip_airport(self):
        nz = {'iso_country': 'NZ', 'iso_region': 'NZ-AUK'}
        self._load(answer([
            airport(1), airport(2, name='Camel Field', iata_code='CAM'), airport(3, name='Farm Strip', iata_code=''),
            airport(4, name='Auckland Airport', iata_code='AKL', **nz)]))
        Airport = self.env['travel.airport']
        mel, auckland = Airport.search([('iata_code', '=', 'MEL')]), Airport.search([('iata_code', '=', 'AKL')])
        self.assertEqual([item[0] for item in Airport.name_search('mel')][0], mel.id)
        user = new_test_user(self.env, 'air_worker', groups='advanced_travel.group_trip_edit_own')
        employee = self.env['hr.employee'].create({'name': 'Air Worker', 'user_id': user.id})
        form = Form(self.env['travel.trip'].with_user(user))
        form.name, form.destination = 'Visit', 'Melbourne'
        form.purpose_id = self.env.ref('advanced_travel.travel_purpose_meeting')
        form.country_id = self.env.ref('base.au')
        form.date_from = form.date_to = '2027-03-01'
        form.airport_id = mel
        trip = form.save()
        self.assertEqual((trip.airport_id, trip.traveller_ids), (mel, employee))
        node = self.env['travel.trip'].with_user(user).get_view(view_type='form')['arch']
        self.assertIn("('country_id', '=', country_id)", node)
        with self.assertRaises(ValidationError):
            trip.airport_id = auckland
        # Another country: its airport has to be chosen again.
        trip.country_id = self.env.ref('base.nz')
        self.assertFalse(trip.airport_id)
        trip.airport_id = auckland
        trip.sudo().state = 'approved'
        with self.assertRaises(UserError):
            trip.airport_id = False
        # An airport that closes stays on the trip.
        auckland.sudo().active = False
        self.assertEqual(trip.airport_id.display_name, 'Auckland Airport (AKL)')

    def test_flight_airports(self):
        self.env.company.country_id = self.env.ref('base.au')
        user = new_test_user(self.env, 'air_worker', groups='advanced_travel.group_trip_edit_own')
        self.env['hr.employee'].create({'name': 'Air Worker', 'user_id': user.id,
                                        'address_id': self.env.company.partner_id.id})
        au, nz = self.env.ref('base.au'), self.env.ref('base.nz')
        form = Form(self.env['travel.trip'].with_user(user))
        form.name, form.destination, form.country_id = 'Visit', 'NZ', nz
        form.purpose_id = self.env.ref('advanced_travel.travel_purpose_meeting')
        form.date_from = form.date_to = '2027-03-01'
        # Before the airports are loaded the places are text.
        with form.booking_ids.new() as flight:
            self.assertFalse(flight.use_airports)
            flight.origin = 'Melbourne'
        form.booking_ids.remove(0)
        self._load(answer([airport(1), airport(2, name='Auckland Airport', iata_code='AKL', municipality='Auckland',
                                               iso_country='NZ')]))
        mel, akl = self.env['travel.airport'].search([], order='source_id')
        form.airport_id = akl
        with form.booking_ids.new() as flight:
            self.assertTrue(flight.use_airports)
            self.assertEqual((flight.origin_country_id, flight.country_id, flight.airport_id), (au, nz, akl))
            flight.origin_airport_id = mel
            flight.estimated_cost = 500
        with form.booking_ids.new() as hotel:
            hotel.booking_type = 'hotel'
            self.assertFalse(hotel.use_airports or hotel.airport_id or hotel.origin_country_id)
            hotel.date_to = '2027-03-01'
            hotel.estimated_cost = 100
        trip = form.save()
        flight, hotel = trip.booking_ids.sorted('booking_type')
        self.assertEqual((flight.origin, flight.destination), ('Melbourne (MEL)', 'Auckland (AKL)'))
        self.assertEqual((hotel.destination, trip.trip_type), ('NZ', 'international'))
        # The Approval Rules find the city and the code.
        rule = self.env['travel.rule'].new({'destination': 'auckland'})
        self.assertTrue(rule._matches_destination(flight.destination, nz))
        with self.assertRaises(ValidationError):
            flight.airport_id = mel
        flight.country_id = au
        self.assertFalse(flight.airport_id)
        flight.airport_id = mel
        self.assertEqual(flight.destination, 'Melbourne (MEL)')
        # Another airport on something booked has to go back to the booking desk.
        flight.sudo().write({'country_id': nz.id, 'airport_id': akl.id})
        flight.sudo().state = 'booked'
        flight.write({'country_id': au.id, 'airport_id': mel.id})
        self.assertEqual(flight.state, 'change')
