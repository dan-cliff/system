from datetime import date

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
