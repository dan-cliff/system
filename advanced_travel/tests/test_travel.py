from base64 import b64decode
from datetime import date, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged

G = 'advanced_travel.group_'


class TravelCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.au, cls.nz = cls.env.ref('base.au'), cls.env.ref('base.nz')
        cls.env.company.country_id = cls.au
        # The database's own rules and approvers stay out of the way.
        cls.env['travel.rule'].search([]).active = False
        cls.rules = {}
        for name, vals in {
            'standard': {'amount_to': 1500, 'manager_level': '1'},
            'higher': {'amount_from': 1500, 'amount_to': 5000, 'manager_level': '2'},
            'high': {'amount_from': 5000, 'manager_level': '3'},
            'international': {'trip_type': 'international', 'manager_level': '2'},
            'upgrade': {'upgrades_only': True, 'manager_level': '2'},
        }.items():
            cls.rules[name] = cls.env['travel.rule'].create({'name': name, 'outcome': 'manager', **vals})

        def person(login, groups, parent=None, **vals):
            user = new_test_user(cls.env, login, groups=groups)
            employee = cls.env['hr.employee'].create({
                'name': login, 'user_id': user.id, 'parent_id': parent.id if parent else False,
                'address_id': cls.env.company.partner_id.id, **vals})
            return user, employee

        manager = f'{G}trip_edit_team,{G}trip_approve'
        cls.top_user, cls.top = person('tr_top', manager)
        cls.mid_user, cls.mid = person('tr_mid', manager, cls.top)
        cls.low_user, cls.low = person('tr_low', manager, cls.mid)
        cls.worker_user, cls.worker = person('tr_worker', f'{G}trip_edit_own', cls.low)
        cls.mate_user, cls.mate = person('tr_mate', f'{G}trip_edit_own', cls.low)
        cls.stranger = new_test_user(cls.env, 'tr_stranger', groups=f'{G}trip_edit_own')
        cls.any_user = new_test_user(cls.env, 'tr_any', groups=f'{G}trip_approve_any')
        cls.admin_user = new_test_user(cls.env, 'tr_admin', groups=f'{G}travel_admin')
        cls.portal_user, cls.volunteer = person('tr_portal', 'base.group_portal', cls.low, employee_type='volunteer')
        cls.desk_user = new_test_user(cls.env, 'tr_desk', groups=f'{G}trip_book')
        cls.purpose = cls.env.ref('advanced_travel.travel_purpose_meeting')

    @classmethod
    def _booking(cls, kind='flight', cost=500, **vals):
        return (0, 0, {'booking_type': kind, 'origin': 'Melbourne', 'destination': 'Sydney', 'country_id': cls.au.id,
                       'date_from': date(2027, 3, 1), 'date_to': date(2027, 3, 3), 'estimated_cost': cost, **vals})

    def _trip(self, user=None, bookings=None, travellers=None, **vals):
        return self.env['travel.trip'].with_user(user or self.worker_user).create({
            'name': 'Visit', 'purpose_id': self.purpose.id, 'destination': 'Sydney', 'country_id': self.au.id,
            'date_from': date(2027, 3, 1), 'date_to': date(2027, 3, 3),
            'traveller_ids': [(6, 0, (travellers or self.worker).ids)],
            'booking_ids': bookings or [self._booking()], **vals})

    def _submit(self, *args, **kwargs):
        trip = self._trip(*args, **kwargs)
        trip.action_submit()
        return trip

    def _approved(self, *args, **kwargs):
        trip = self._submit(*args, **kwargs)
        while trip.state == 'submitted':
            trip.with_user(trip.sudo().approval_ids.filtered(lambda a: a.state == 'pending')[0].approver_id).action_approve()
        return trip

    def _desk(self, trip):
        return self.env['travel.booking'].with_user(self.desk_user).search([('trip_id', '=', trip.id)])

    def _book(self, trip, cost=500, **vals):
        for booking in self._desk(trip).filtered(lambda b: b.state in ('to_book', 'change')):
            booking.write({'supplier': 'Qantas', 'reference': 'ABC123', 'actual_cost': cost, **vals})
            booking.action_book()

    def _approvers(self, trip):
        return trip.sudo().approval_ids.approver_id


@tagged('post_install', '-at_install')
class TestTravel(TravelCommon):

    def test_starting_rules(self):
        ref = lambda key: self.env.ref('advanced_travel.travel_rule_' + key)  # noqa: E731
        self.assertEqual((ref('standard').amount_to, ref('higher').amount_to, ref('high').amount_from),
                         (1500, 5000, 5000))
        self.assertEqual(ref('international').manager_level, '2')

    def test_cost_levels(self):
        for cost, approver in ((1500, self.low_user), (1500.01, self.mid_user), (5000, self.mid_user),
                               (5000.01, self.top_user)):
            self.assertEqual(self._approvers(self._submit(bookings=[self._booking(cost=cost)])), approver, cost)

    def test_edited_rule_applies(self):
        self.rules['standard'].with_user(self.admin_user).amount_to = 400
        self.rules['higher'].with_user(self.admin_user).amount_from = 400
        self.assertEqual(self._approvers(self._submit()), self.mid_user)
        with self.assertRaises(AccessError):
            self.rules['standard'].with_user(self.low_user).amount_to = 9000

    def test_international_and_upgrade(self):
        abroad = self._submit(country_id=self.nz.id, bookings=[self._booking(country_id=self.nz.id)])
        self.assertEqual(abroad.trip_type, 'international')
        self.assertEqual(self._approvers(abroad), self.mid_user)
        business = self.env.ref('advanced_travel.travel_cabin_business')
        upgrade = self._submit(bookings=[self._booking(cabin_class_id=business.id)])
        self.assertEqual(upgrade.trip_type, 'domestic')
        self.assertEqual(self._approvers(upgrade), self.mid_user)

    def test_named_people_and_blocked(self):
        self.env['travel.rule'].create({
            'name': 'Cars', 'match_car': True, 'outcome': 'people', 'approver_ids': [(6, 0, self.any_user.ids)]})
        trip = self._submit(bookings=[self._booking(), self._booking('car', 100)])
        self.assertEqual(self._approvers(trip), self.low_user | self.any_user)
        trip.with_user(self.low_user).action_approve()
        self.assertEqual(trip.state, 'submitted')
        trip.with_user(self.any_user).action_approve()
        self.assertEqual(trip.state, 'approved')
        self.env['travel.rule'].create({'name': 'No NZ', 'country_ids': [(6, 0, self.nz.ids)], 'outcome': 'blocked'})
        with self.assertRaisesRegex(UserError, 'No NZ'):
            self._submit(bookings=[self._booking(country_id=self.nz.id)])
        portal = new_test_user(self.env, 'tr_outsider', groups='base.group_portal')
        with self.assertRaises(ValidationError):
            self.env['travel.rule'].create({'name': 'x', 'outcome': 'people', 'approver_ids': [(6, 0, portal.ids)]})

    def _party(self, **vals):
        return self.env['travel.rule'].create({
            'name': 'Christmas Party', 'is_exception': True, 'outcome': 'none', 'match_flight': True,
            'destination': 'sydney', 'date_from': date(2027, 3, 1), 'date_to': date(2027, 3, 3), **vals})

    def test_exception(self):
        self._party(amount_to=600, per_traveller=True)
        self.assertEqual(self._submit().state, 'approved')
        both = self._submit(bookings=[self._booking(cost=1200)], travellers=self.worker | self.mate)
        self.assertEqual(both.state, 'approved')
        for reason, vals in {
            'over the limit': {'bookings': [self._booking(cost=700)]},
            'has a hotel': {'bookings': [self._booking(cost=100), self._booking('hotel', 100)]},
            'leaves a day later': {'date_to': date(2027, 3, 4),
                                   'bookings': [self._booking(date_to=date(2027, 3, 4))]},
            'trip is longer than the flight': {'date_to': date(2027, 3, 4)},
            'other destination': {'bookings': [self._booking(destination='Perth')]},
        }.items():
            self.assertEqual(self._submit(**vals).state, 'submitted', reason)

    def test_exception_checks(self):
        with self.assertRaises(ValidationError):
            self._party(date_to=False)
        self._party(employee_type='volunteer')
        self.assertEqual(self._submit().state, 'submitted')
        self.assertEqual(self._submit(self.low_user, travellers=self.volunteer).state, 'approved')

    def test_no_rule_still_needs_approval(self):
        for rule in self.rules.values():
            rule.active = False
        self.assertEqual(self._approvers(self._submit()), self.low_user)

    def test_nobody_approves_their_own(self):
        # Requested by the manager who would approve it: goes one up.
        trip = self._submit(self.low_user)
        self.assertEqual(self._approvers(trip), self.mid_user)
        with self.assertRaises(UserError):
            trip.with_user(self.low_user).action_approve()
        # The top of the chart: anyone with Approve Any, except themselves.
        own = self._submit(self.admin_user, travellers=self.top)
        self.assertFalse(self._approvers(own))
        with self.assertRaises(UserError):
            own.with_user(self.admin_user).action_approve()
        self.env.company.travel_admin_self_approval = True
        own.with_user(self.admin_user).action_approve()
        self.assertEqual(own.state, 'approved')

    def test_nobody_can_approve(self):
        group = self.env.ref(G + 'trip_approve_any')
        for user in self.env['res.users'].with_context(active_test=False).search([('all_group_ids', 'in', group.ids)]):
            user.write({'group_ids': [(3, group.id), (3, self.env.ref(G + 'travel_admin').id)]})
        trip = self._trip(self.top_user, travellers=self.top)
        with self.assertRaisesRegex(UserError, 'Nobody can approve'):
            trip.action_submit()

    def test_refuse_change_cancel(self):
        trip = self._submit()
        self.assertEqual(trip.sudo().activity_ids.user_id, self.low_user)
        trip.with_user(self.low_user)._do_refuse('Too dear')
        self.assertEqual((trip.state, trip.refused_reason), ('refused', 'Too dear'))
        self.assertFalse(trip.sudo().activity_ids)
        trip.booking_ids.estimated_cost = 300
        trip.action_submit()
        trip.with_user(self.low_user).action_approve()
        self.assertEqual(trip.state, 'approved')
        with self.assertRaises(UserError):
            trip.destination = 'Perth'
        with self.assertRaises(UserError):
            trip.booking_ids.estimated_cost = 9000
        with self.assertRaises(UserError):
            trip.unlink()
        trip.action_change()
        trip.booking_ids.estimated_cost = 2000
        trip.action_submit()
        self.assertEqual(self._approvers(trip), self.mid_user)
        trip.action_cancel()
        self.assertEqual(trip.state, 'cancelled')

    def test_workflow_cannot_be_bypassed(self):
        trip = self._trip(state='approved')
        self.assertEqual(trip.state, 'draft')
        with self.assertRaises(AccessError):
            trip.state = 'approved'
        with self.assertRaises(AccessError):
            self.env['travel.approval'].with_user(self.worker_user).create({'trip_id': trip.id, 'route': 'x'})
        trip.action_submit()
        with self.assertRaises(AccessError):
            trip.approval_ids.with_user(self.low_user).state = 'approved'
        with self.assertRaises(UserError):
            trip.with_user(self.worker_user).action_approve()

    def test_booking_checks(self):
        with self.assertRaises(ValidationError):
            self._trip(bookings=[self._booking(date_to=date(2027, 3, 9))])
        with self.assertRaises(ValidationError):
            self._trip(bookings=[self._booking('hotel', date_to=False)])
        with self.assertRaises(UserError):
            self._submit(bookings=[self._booking(cost=0)])

    def test_involvement(self):
        Trip = self.env['travel.trip']
        trip = self._submit(self.low_user, travellers=self.worker)

        def sees(user):
            return bool(Trip.with_user(user).search([('id', '=', trip.id)]))

        self.assertTrue(sees(self.worker_user))
        self.assertTrue(sees(self.mid_user))
        self.assertFalse(sees(self.stranger))
        self.assertFalse(sees(self.mate_user))
        self.assertFalse(sees(self.portal_user))
        self.assertFalse(self.env['travel.booking'].with_user(self.stranger).search([('trip_id', '=', trip.id)]))
        # Files on the trip follow it.
        file = self.env['ir.attachment'].create({
            'name': 'ticket.txt', 'raw': b'x', 'res_model': 'travel.trip', 'res_id': trip.id})
        self.assertEqual(file.with_user(self.worker_user).raw, b'x')
        with self.assertRaises(AccessError):
            file.with_user(self.stranger).read(['raw'])
        trip.involved_user_ids = self.stranger
        self.assertTrue(sees(self.stranger))
        self.assertEqual(file.with_user(self.stranger).raw, b'x')
        # Travelling on a trip doesn't let you change it.
        with self.assertRaises(AccessError):
            trip.with_user(self.worker_user).action_cancel()
        with self.assertRaises(AccessError):
            trip.with_user(self.worker_user).note = 'x'

    def test_create_only(self):
        user = new_test_user(self.env, 'tr_create', groups=f'{G}trip_create_only')
        trip = self._trip(user)
        with self.assertRaises(AccessError):
            trip.name = 'Other'
        self.env.cr.execute("UPDATE travel_trip SET create_date = create_date - interval '1 day' WHERE id = %s", trip.ids)
        trip.invalidate_recordset()
        with self.assertRaises(AccessError):
            self.env['travel.booking'].with_user(user).create({**self._booking()[2], 'trip_id': trip.id})
        trip.action_submit()
        self.assertEqual(trip.state, 'submitted')

    def test_form_preview(self):
        form = Form(self.env['travel.trip'].with_user(self.worker_user))
        form.name = 'Visit'
        form.purpose_id = self.purpose
        form.destination = 'Sydney'
        form.date_from = date(2027, 3, 1)
        form.date_to = date(2027, 3, 3)
        with form.booking_ids.new() as booking:
            self.assertEqual(booking.destination, 'Sydney')
            booking.origin = 'Melbourne'
            booking.estimated_cost = 2000
        self.assertIn('tr_mid', form.policy_preview)
        self.assertEqual(form.trip_type, 'domestic')
        self.assertEqual(form.save().estimated_cost, 2000)


@tagged('post_install', '-at_install')
class TestBookingDesk(TravelCommon):

    def _file(self, user):
        return self.env['ir.attachment'].with_user(user).create({
            'name': 'ticket.pdf', 'raw': b'ticket', 'res_model': 'travel.booking', 'res_id': 0})

    def test_book_and_tickets(self):
        trip = self._submit()
        self.assertFalse(self._desk(trip))
        trip.with_user(self.low_user).action_approve()
        booking = self._desk(trip)
        with self.assertRaisesRegex(UserError, 'supplier'):
            booking.action_book()
        ticket = self._file(self.desk_user)
        booking.write({'supplier': 'Qantas', 'reference': 'ABC123', 'actual_cost': 550, 'time_from': 9.5,
                       'ticket_ids': [(4, ticket.id)]})
        booking.action_book()
        self.assertEqual((booking.state, trip.state, booking.booked_by_id), ('booked', 'booked', self.desk_user))
        for user in (self.worker_user, self.low_user, self.desk_user):
            self.assertEqual(ticket.with_user(user).raw, b'ticket')
            self.assertEqual(trip.with_user(user).ticket_ids, ticket)
        with self.assertRaises(AccessError):
            ticket.with_user(self.stranger).read(['raw'])
        self.env['travel.trip'].search([('id', '=', trip.id)]).flush_recordset()
        trip.sudo().write({'date_from': date(2020, 3, 1)})
        self.env.cr.execute("UPDATE travel_trip SET date_to = '2020-03-03' WHERE id = %s", trip.ids)
        trip.invalidate_recordset()
        self.env['travel.trip']._cron_complete()
        self.assertEqual(trip.state, 'completed')
        self.assertEqual(ticket.with_user(self.worker_user).raw, b'ticket')
        with self.assertRaises(UserError):
            trip.action_cancel()

    def test_desk_limits(self):
        trip = self._approved()
        booking = self._desk(trip)
        with self.assertRaises(AccessError):
            booking.estimated_cost = 9000
        with self.assertRaises(AccessError):
            booking.state = 'booked'
        with self.assertRaises(UserError):
            booking.trip_id.name = 'x'
        with self.assertRaises(AccessError):
            booking.trip_id.note = 'x'
        # The requester can't fill in the desk's part, at any time.
        for record in (trip, self._trip(bookings=[self._booking(supplier='x', actual_cost=5)])):
            self.assertFalse(record.booking_ids.supplier)
            with self.assertRaises(AccessError):
                record.booking_ids.supplier = 'Qantas'
            with self.assertRaises(AccessError):
                record.booking_ids.action_book()
        # A file of something the desk can't open is not taken over.
        private = self.env['ir.attachment'].create({
            'name': 'x', 'raw': b'x', 'res_model': 'travel.trip', 'res_id': self._trip().id})
        with self.assertRaises(AccessError):
            booking.ticket_ids = [(4, private.id)]

    def test_price_rise(self):
        trip = self._approved(bookings=[self._booking(cost=1400), self._booking('hotel', 100)])
        flight, hotel = self._desk(trip).sorted('booking_type')
        hotel.write({'supplier': 'Hilton', 'actual_cost': 200})
        hotel.action_book()  # 1600 is within 10% of 1500
        self.assertEqual((hotel.state, trip.state), ('booked', 'approved'))
        flight.write({'supplier': 'Qantas', 'actual_cost': 1451})
        self.assertEqual(flight.action_book()['tag'], 'display_notification')
        self.assertEqual((flight.state, trip.state, trip.estimated_cost), ('to_book', 'submitted', 1651))
        self.assertEqual(self._approvers(trip), self.mid_user)
        trip.with_user(self.mid_user).action_approve()
        flight.action_book()
        self.assertEqual(trip.state, 'booked')
        # The percentage is a setting.
        self.env.company.travel_price_rise_percent = 0
        other = self._approved()
        self._book(other, 501)
        self.assertEqual(other.state, 'submitted')

    def test_change_and_cancel_booked(self):
        trip = self._approved()
        self._book(trip)
        self.assertEqual(trip.state, 'booked')
        with self.assertRaises(UserError):
            self._desk(trip).actual_cost = 900
        trip.action_change()
        with self.assertRaises(UserError):
            trip.booking_ids.unlink()
        # Submitted again as it was: still booked.
        trip.action_submit()
        trip.with_user(self.low_user).action_approve()
        self.assertEqual(trip.state, 'booked')
        trip.action_change()
        trip.booking_ids.date_to = date(2027, 3, 2)
        self.assertEqual(trip.booking_ids.state, 'change')
        trip.action_submit()
        trip.with_user(self.low_user).action_approve()
        self.assertEqual(trip.state, 'approved')
        self._book(trip)
        trip.action_change()
        trip.traveller_ids = self.worker | self.mate
        self.assertEqual(trip.booking_ids.state, 'change')
        trip.action_cancel()
        self.assertEqual(trip.booking_ids.state, 'to_cancel')
        with self.assertRaises(UserError):
            trip.sudo().unlink()
        self._desk(trip).action_cancel_booking()
        self.assertEqual(trip.booking_ids.state, 'cancelled')
        trip.action_change()
        self.assertEqual((trip.booking_ids.state, trip.estimated_cost), ('to_book', 500))

    def test_traveller_details(self):
        self.worker.write({'passport_id': 'PA1234567', 'birthday': date(1990, 5, 4),
                           'passport_expiration_date': date(2027, 1, 1)})
        trip = self._approved()
        details = self._desk(trip).traveller_details
        for text in ('PA1234567', '04/05/1990', 'expires before'):
            self.assertIn(text, details)
        for user in (self.low_user, self.any_user, self.worker_user):
            with self.assertRaises(AccessError):
                trip.booking_ids.with_user(user).read(['traveller_details'])
        # Not before the trip is approved, even on the desk's own trip.
        self.desk_user.group_ids += self.env.ref(G + 'trip_edit_own')
        self.assertFalse(self._trip(self.desk_user).booking_ids.traveller_details)

    def test_presence(self):
        today = fields.Date.today()
        day = lambda n: today + timedelta(days=n)  # noqa: E731
        Location, Work = self.env['hr.employee.location'], self.env['hr.work.location']
        address = self.env.company.partner_id.id
        sydney, perth, home = Work.create([
            {'name': name, 'address_id': address, 'location_type': kind}
            for name, kind in (('Sydney', 'office'), ('Perth', 'office'), ('Home', 'home'))])
        Location.create({'employee_id': self.worker.id, 'date': day(1), 'work_location_id': home.id})

        def places():
            return {place.date: place.work_location_id for place in Location.search(
                [('employee_id', '=', self.worker.id)])}

        dates = {'date_from': today, 'date_to': day(2)}
        trip = self._approved(bookings=[self._booking(
            **dates, destination_type='company', work_location_id=sydney.id)], **dates)
        self._book(trip)
        self.assertEqual(places(), {day(1): home})  # off by default
        self.env.company.travel_presence = True
        self.assertEqual(places(), {today: sydney, day(1): sydney, day(2): sydney})
        self.assertEqual(self.worker.work_location_name, 'Sydney')
        # The booking desk moves the days, someone picks another place on one.
        booking = self._desk(trip)
        booking.stay_to = day(1)
        self.assertEqual(places(), {today: sydney, day(1): sydney})
        booking.work_location_id = perth
        self.assertEqual(places(), {today: perth, day(1): perth})
        Location.search([('employee_id', '=', self.worker.id), ('date', '=', today)]).work_location_id = home
        # A later arrival wins; cancelling puts back what was there.
        later = self._approved(bookings=[self._booking(date_from=day(1), date_to=day(1), destination_type='company',
                                                       work_location_id=sydney.id)], date_from=day(1), date_to=day(1))
        self._book(later)
        self.assertEqual(places(), {today: home, day(1): sydney})
        later.action_cancel()
        self.assertEqual(places(), {today: home, day(1): perth})
        self.env.company.travel_presence = False
        self.assertEqual(places(), {today: home, day(1): home})
        self.assertFalse(self.env['travel.presence'].search([('employee_id', '=', self.worker.id)]))
        with self.assertRaises(ValidationError):
            self._trip(bookings=[self._booking(destination_type='company')])

    def test_presence_travelling(self):
        self.env.company.travel_presence = True
        # A usual working location doesn't hide it.
        office = self.env['hr.work.location'].create({'name': 'HQ', 'address_id': self.env.company.partner_id.id})
        today = fields.Date.today()
        self.mate[self.env['hr.employee']._get_current_day_location_field()] = office
        dates = {'date_from': today, 'date_to': today + timedelta(days=1)}
        trip = self._approved(self.mate_user, travellers=self.mate, bookings=[self._booking(**dates)], **dates)
        self._book(trip)
        self.mate.invalidate_recordset()
        self.assertEqual(self.mate.hr_icon_display, 'presence_travel')
        public = self.env['hr.employee.public'].with_user(self.stranger).browse(self.mate.id)
        self.assertEqual(public.hr_icon_display, 'presence_travel')
        self.assertEqual(self.mate.work_location_name, 'HQ')
        trip.action_cancel()
        self.mate.invalidate_recordset()
        self.assertNotEqual(self.mate.hr_icon_display, 'presence_travel')

    def test_sabre_connection(self):
        settings = self.env['res.config.settings'].create({
            'sabre_user': '1234', 'sabre_password': 'secret', 'sabre_pcc': 'AB12', 'sabre_domain': 'AA'})
        request = settings._sabre_token_request()
        self.assertEqual(request['url'], 'https://api.cert.platform.sabre.com/v2/auth/token')
        pair = b64decode(request['headers']['Authorization'].split()[1]).decode().split(':')
        self.assertEqual([b64decode(part) for part in pair], [b'V1:1234:AB12:AA', b'secret'])
        post = 'odoo.addons.advanced_travel.models.res_config_settings.requests.post'
        with patch(post) as mock:
            mock.return_value.status_code = 200
            mock.return_value.json.return_value = {'access_token': 'T1'}
            self.assertEqual(settings.action_test_sabre()['params']['type'], 'success')
            mock.return_value.status_code = 401
            mock.return_value.json.return_value = {'error_description': 'Wrong clientID or clientSecret'}
            with self.assertRaisesRegex(UserError, 'Wrong clientID'):
                settings.action_test_sabre()
            settings.sabre_password = False
            with self.assertRaisesRegex(UserError, 'Enter the User ID'):
                settings.action_test_sabre()


@tagged('post_install', '-at_install')
class TestTravelPortal(TravelCommon, HttpCase):

    def _post(self, **vals):
        from odoo import http
        return self.url_open('/my/trips/new', data={
            'csrf_token': http.Request.csrf_token(self), 'name': 'Volunteer day', 'destination': 'Sydney',
            'purpose_id': self.purpose.id, 'country_id': self.au.id, 'date_from': '2027-03-01', 'date_to': '2027-03-03',
            'flight': '1', 'flight_origin': 'Melbourne', 'flight_from': '2027-03-01', 'flight_to': '2027-03-03',
            'flight_cost': '350', 'flight_cabin': self.env.ref('advanced_travel.travel_cabin_economy').id, **vals})

    def test_portal(self):
        other = self._trip()
        self.portal_user.password = 'tr_portal_pw'
        self.authenticate('tr_portal', 'tr_portal_pw')
        self.assertIn('/my/trips', self.url_open('/my/home').text)
        self.assertEqual(self.url_open('/my/trips/new').status_code, 200)
        page = self._post(flight_cost='0')
        self.assertIn('estimated cost', page.text)
        Trip = self.env['travel.trip']
        self.assertFalse(Trip.search([('requester_id', '=', self.portal_user.id)]))
        page = self._post()
        trip = Trip.search([('requester_id', '=', self.portal_user.id)])
        self.assertEqual((trip.state, trip.traveller_ids, self._approvers(trip)),
                         ('submitted', self.volunteer, self.low_user))
        self.assertTrue(page.url.endswith('/my/trips/%d' % trip.id))
        self.assertIn('01/03/2027', page.text)
        self.assertIn(trip.reference, self.url_open('/my/trips').text)
        self.assertEqual(self.url_open('/my/trips/%d' % other.id).status_code, 404)
        self.env.company.travel_portal_requests = False
        self.assertEqual(self.url_open('/my/trips/new').status_code, 404)

    def test_portal_tickets_and_details(self):
        trip = self._approved(self.low_user, travellers=self.volunteer)
        ticket = self.env['ir.attachment'].with_user(self.desk_user).create({'name': 'ticket.txt', 'raw': b'boarding'})
        self._book(trip, ticket_ids=[(4, ticket.id)])
        self.portal_user.password = 'tr_portal_pw'
        self.authenticate('tr_portal', 'tr_portal_pw')
        url = '/my/trips/%d/tickets/%d' % (trip.id, ticket.id)
        page = self.url_open('/my/trips/%d' % trip.id).text
        self.assertIn(url, page)
        self.assertIn('ABC123', page)
        self.assertEqual(self.url_open(url).content, b'boarding')
        from odoo import http
        page = self.url_open('/my/trips/details', data={
            'csrf_token': http.Request.csrf_token(self), 'legal_name': 'Val Portal', 'birthday': '1990-05-04',
            'country_id': self.au.id, 'passport_id': 'PA7654321', 'passport_expiration_date': '2030-01-02'})
        self.assertIn('Saved.', page.text)
        self.assertEqual((self.volunteer.passport_id, self.volunteer.legal_name, self.volunteer.birthday),
                         ('PA7654321', 'Val Portal', date(1990, 5, 4)))
        self.assertIn('PA7654321', self._desk(trip).traveller_details)
        new_test_user(self.env, 'tr_nosy', groups='base.group_portal', password='tr_nosy_pw')
        self.authenticate('tr_nosy', 'tr_nosy_pw')
        self.assertNotEqual(self.url_open(url).content, b'boarding')
        self.assertEqual(self.url_open('/my/trips/details').status_code, 404)
